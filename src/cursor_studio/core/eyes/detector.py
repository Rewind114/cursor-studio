"""
RC15 Semantic Anime/Chibi Eye Detector & Anatomical Fitter.

Solves every RC14 eye detection defect:
1. Iris-anchored eye center & semi-axes (NEVER merges eyebrows/hair shadow above eye!)
2. Automatic detection of already-closed eyes (^ ^ / - -), single-eye winks, and prop/magnifying-glass occlusion
3. Hair/bangs topological exclusion before & after candidate extraction
4. Strict pair consistency (size ratio, tilt angle, symmetry, minimum pixel size, occlusion ratio)
5. Mandatory confidence gating -> Tier 4 safe protection mode when uncertain!
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image

from .landmarks import (
    connected_components_4,
    detect_hair_occlusion_map,
    dilate_mask,
    erode_mask,
    locate_face_skin_region,
    rgb_to_lum_sat,
)
from .masks import build_eye_layers
from .rig import EyeLayers, EyeRig, EyeUnit


def _sample_lash_and_lid_geometry(
    arr: np.ndarray,
    cx: float,
    cy: float,
    rx: float,
    ry: float,
    tilt_deg: float,
    face_skin: np.ndarray,
    hair_occ: np.ndarray,
    face_skin_rgb: Tuple[float, float, float],
    side: str,
    iris_blob: Optional[np.ndarray] = None,
    source: str = "auto",
) -> EyeUnit:
    """Fit upper/lower eyelid 5-point curves, corners, eyelash RGB/thickness, and eye open/closed cues."""
    h, w = arr.shape[:2]
    rgb = arr[:, :, :3].astype(np.float32)
    alpha = arr[:, :, 3]
    lum, sat, chroma = rgb_to_lum_sat(rgb)
    sr, sg, sb = face_skin_rgb
    skin_lum = 0.299 * sr + 0.587 * sg + 0.114 * sb
    skin_dist = np.sqrt((rgb[:, :, 0] - sr) ** 2 + (rgb[:, :, 1] - sg) ** 2 + (rgb[:, :, 2] - sb) ** 2)

    rad = math.radians(tilt_deg)
    ca, sa = math.cos(rad), math.sin(rad)

    # Search tightly inside the eyeball box to refine true top-of-lash and bottom-of-eye
    bx0 = max(0, int(round(cx - rx * 1.25)))
    bx1 = min(w, int(round(cx + rx * 1.25)) + 1)
    by0 = max(0, int(round(cy - ry * 1.35)))
    by1 = min(h, int(round(cy + ry * 1.25)) + 1)

    sub_rgb = rgb[by0:by1, bx0:bx1]
    sub_lum = lum[by0:by1, bx0:bx1]
    sub_sat = sat[by0:by1, bx0:bx1]
    sub_a = alpha[by0:by1, bx0:bx1] > 150
    sub_sd = skin_dist[by0:by1, bx0:bx1]
    sub_hair = hair_occ[by0:by1, bx0:bx1]
    sub_skin = face_skin[by0:by1, bx0:bx1]

    # Eye interior pixels (non-skin, non-hair, inside opaque face)
    eye_px = sub_a & (~sub_hair) & (~sub_skin) & ((sub_sd > 22.0) | (sub_lum < skin_lum - 24.0))
    sclera_px = sub_a & (~sub_hair) & (sub_lum >= max(195.0, skin_lum + 4.0)) & (sub_sat <= 0.18)

    # Sample eyelash RGB from darkest pixels in the upper third of the eye (strictly non-hair!)
    sh, sw = sub_lum.shape
    ly_grid, lx_grid = np.mgrid[:sh, :sw]
    gy_grid = ly_grid + by0
    gx_grid = lx_grid + bx0
    upper_zone = (gy_grid >= cy - ry * 1.22) & (gy_grid <= cy - ry * 0.10) & (np.abs(gx_grid - cx) <= rx * 1.15)
    lash_cand = eye_px & upper_zone & (sub_lum < min(125.0, skin_lum - 45.0))
    if int(lash_cand.sum()) >= 3:
        l_rgb = np.median(sub_rgb[lash_cand], axis=0)
        eyelash_rgb = (int(round(l_rgb[0])), int(round(l_rgb[1])), int(round(l_rgb[2])))
        # Estimate lash vertical thickness cleanly (median vertical span per column where lash exists)
        col_counts = lash_cand.sum(axis=0)
        nz = col_counts[col_counts > 0]
        eyelash_thickness = float(np.clip(np.median(nz) if len(nz) else 2.0, 1.4, max(2.2, ry * 0.32)))
    else:
        eyelash_rgb = (56, 42, 62)
        eyelash_thickness = float(np.clip(ry * 0.22, 1.5, 3.0))

    # Sample iris RGB & check iris/sclera/highlight presence
    core_zone = (np.abs(gx_grid - cx) <= rx * 0.85) & (np.abs(gy_grid - cy) <= ry * 0.90)
    iris_px = eye_px & core_zone & (~sclera_px) & (~lash_cand)
    if int(iris_px.sum()) < 4:
        iris_px = eye_px & core_zone & (~sclera_px)
    has_iris = int(iris_px.sum()) >= max(6, int(0.14 * math.pi * rx * ry))
    if int(iris_px.sum()) >= 3:
        ir_rgb = np.median(sub_rgb[iris_px], axis=0)
        iris_rgb = (int(round(ir_rgb[0])), int(round(ir_rgb[1])), int(round(ir_rgb[2])))
        iy, ix = np.nonzero(iris_px)
        iris_center = (float(ix.mean() + bx0), float(iy.mean() + by0))
        iris_radius = float(max(2.0, math.sqrt(len(iy) / math.pi)))
    else:
        iris_rgb = eyelash_rgb
        iris_center = (cx, cy)
        iris_radius = float(max(2.0, min(rx, ry) * 0.65))

    has_sclera = int((sclera_px & core_zone).sum()) >= 3
    hl_px = sub_a & (~sub_hair) & core_zone & (sub_lum >= 225.0) & (sub_sat <= 0.22)
    has_highlight = int(hl_px.sum()) >= 1

    # Construct 5 smooth eyelid points along the rotated almond contour, refined by actual eye pixels
    us = [-1.0, -0.5, 0.0, 0.5, 1.0]
    upper_pts: List[Tuple[float, float]] = []
    lower_pts: List[Tuple[float, float]] = []
    for u in us:
        x_loc = u * rx * 1.04
        arch = math.sqrt(max(0.0, 1.0 - min(0.99, u * u)))
        # Nominal rotated points
        ux = cx + x_loc * ca - (-ry * 1.02 * arch) * sa
        uy = cy + x_loc * sa + (-ry * 1.02 * arch) * ca
        lx = cx + x_loc * ca - (ry * 0.94 * arch) * sa
        ly = cy + x_loc * sa + (ry * 0.94 * arch) * ca

        # Gently snap middle 3 points to actual upper lash / lower iris boundary if non-hair pixels agree
        if abs(u) <= 0.55 and sw > 2 and sh > 2:
            col_idx = int(round(ux)) - bx0
            if 0 <= col_idx < sw:
                c0 = max(0, col_idx - 1)
                c1 = min(sw, col_idx + 2)
                col_eye = (eye_px[:, c0:c1] | sclera_px[:, c0:c1]).any(axis=1)
                ys_c = np.nonzero(col_eye)[0] + by0
                # Filter strictly within reasonable window around cy so eyebrows/cheek shadows can't pull it!
                ys_c = ys_c[(ys_c >= cy - ry * 1.28) & (ys_c <= cy + ry * 1.22)]
                if len(ys_c) >= 3:
                    # Only pull upper lid if there's NO skin gap between ys_c.min() and cy (prevents jumping to eyebrow!)
                    top_y = float(ys_c.min())
                    mid_i = int(round(cy)) - by0
                    top_i = int(round(top_y)) - by0
                    if 0 <= top_i < mid_i < sh:
                        gap_skin = sub_skin[top_i:mid_i, col_idx].sum()
                        if gap_skin <= 1:
                            uy = 0.55 * uy + 0.45 * top_y
                    bot_y = float(ys_c.max())
                    ly = 0.60 * ly + 0.40 * bot_y

        upper_pts.append((ux, uy))
        lower_pts.append((lx, ly))

    # Inner vs outer corner (for viewer's left eye, inner is right corner; for viewer's right eye, inner is left corner)
    if side == "left":
        outer_corner = (upper_pts[0][0], 0.5 * (upper_pts[0][1] + lower_pts[0][1]))
        inner_corner = (upper_pts[-1][0], 0.5 * (upper_pts[-1][1] + lower_pts[-1][1]))
    else:
        inner_corner = (upper_pts[0][0], 0.5 * (upper_pts[0][1] + lower_pts[0][1]))
        outer_corner = (upper_pts[-1][0], 0.5 * (upper_pts[-1][1] + lower_pts[-1][1]))

    # Compute hair occlusion fraction inside the eyeball ellipse
    dx_r = (gx_grid - cx) * ca + (gy_grid - cy) * sa
    dy_r = -(gx_grid - cx) * sa + (gy_grid - cy) * ca
    in_ell = ((dx_r / max(1.5, rx)) ** 2 + (dy_r / max(1.5, ry)) ** 2) <= 1.0
    ell_area = max(1, int(in_ell.sum()))
    occlusion_ratio = float((in_ell & sub_hair).sum()) / float(ell_area)

    # Check if this eye is ALREADY CLOSED (thin dark arc with no tall iris core)
    # Measure vertical thickness of non-skin non-hair eye pixels in central columns
    central = eye_px & (np.abs(gx_grid - cx) <= rx * 0.65)
    col_thick = central.sum(axis=0)
    nz_thick = col_thick[col_thick > 0]
    med_thick = float(np.median(nz_thick)) if len(nz_thick) else 0.0
    max_thick = float(nz_thick.max()) if len(nz_thick) else 0.0

    # Open state classification (strictly scale-normalized to 256px canonical units!)
    px_scale = max(0.5, float(min(h, w)) / 256.0)
    med_thick_256 = med_thick / px_scale
    max_thick_256 = max_thick / px_scale
    rx_256 = rx / px_scale
    ry_256 = ry / px_scale
    if source == "manual":
        open_state = "open"
        conf = 0.95
    elif occlusion_ratio > 0.62:
        open_state = "occluded"
        conf = 0.25
    elif (ry / max(1.0, rx) < 0.34) or (med_thick_256 <= 3.0 and max_thick_256 <= 4.1 and not has_sclera and not has_highlight):
        open_state = "closed"
        conf = 0.28
    else:
        open_state = "open"
        # Calibrated, non-saturated confidence reflecting genuine anatomy, clarity, and occlusion!
        # (Replaces RC15's additive 0.52+0.16+0.14+0.10+0.08=1.00 saturation at 0.98.)
        clarity = 0.56
        if has_iris:
            clarity += 0.14
        if has_sclera:
            clarity += 0.10
        if has_highlight:
            clarity += 0.06
        # Size clarity smoothly rewards medium/large clear anime eyes and discounts tiny 4-6px eyes
        size_factor = float(np.clip((min(rx_256, ry_256) - 3.2) / 7.5, 0.0, 1.0))
        clarity += 0.08 * size_factor
        # Depth solidity factor
        depth_factor = float(np.clip((med_thick_256 - 3.2) / max(3.5, ry_256 * 1.15), 0.0, 1.0))
        clarity += 0.04 * depth_factor
        # Smooth bangs/hair occlusion & strong head tilt penalties
        occ_pen = min(0.36, occlusion_ratio * 0.62)
        tilt_pen = min(0.08, abs(tilt_deg) / 140.0)
        conf = float(np.clip(clarity - occ_pen - tilt_pen, 0.0, 0.95))

    return EyeUnit(
        side=side,
        cx=cx,
        cy=cy,
        rx=rx,
        ry=ry,
        tilt_deg=tilt_deg,
        inner_corner=inner_corner,
        outer_corner=outer_corner,
        upper_lid_pts=upper_pts,
        lower_lid_pts=lower_pts,
        iris_center=iris_center,
        iris_radius=iris_radius,
        iris_rgb=iris_rgb,
        eyelash_rgb=eyelash_rgb,
        eyelash_thickness=eyelash_thickness,
        has_sclera=has_sclera,
        has_highlight=has_highlight,
        has_iris=has_iris,
        open_state=open_state,
        occlusion_ratio=occlusion_ratio,
        confidence=conf,
        source=source,
    )


def _find_eye_candidates_in_face(
    arr: np.ndarray,
    face_skin: np.ndarray,
    face_box: Tuple[int, int, int, int],
    face_skin_rgb: Tuple[float, float, float],
    hair_occ: np.ndarray,
    is_human_skin: bool,
    eye_hint_rgb: Optional[List[int]] = None,
) -> List[Dict[str, Any]]:
    """
    Find candidate open-eye iris/eye blobs strictly inside the face box,
    excluding crown-connected hair bangs and thin 1-3px eyebrows/closed-eye lines!
    """
    h, w = arr.shape[:2]
    fx0, fy0, fx1, fy1 = face_box
    fw = max(1, fx1 - fx0)
    fh = max(1, fy1 - fy0)
    rgb = arr[:, :, :3].astype(np.float32)
    alpha = arr[:, :, 3]
    lum, sat, chroma = rgb_to_lum_sat(rgb)
    sr, sg, sb = face_skin_rgb
    skin_lum = 0.299 * sr + 0.587 * sg + 0.114 * sb
    skin_dist = np.sqrt((rgb[:, :, 0] - sr) ** 2 + (rgb[:, :, 1] - sg) ** 2 + (rgb[:, :, 2] - sb) ** 2)

    # Search window inside the face box (above mouth/chin: bottom 22% of face is mouth/chin!)
    search = np.zeros((h, w), dtype=bool)
    sy0 = max(0, fy0 - max(2, int(fh * 0.10)))
    sy1 = min(h, fy0 + int(fh * 0.78))
    sx0 = max(0, fx0 - max(2, int(fw * 0.08)))
    sx1 = min(w, fx1 + max(2, int(fw * 0.08)))
    search[sy0:sy1, sx0:sx1] = True

    opaque = alpha > 160
    # Must be near face skin (within dilated convex neighborhood of face_skin so bangs/hat outside face are ignored)
    face_halo = dilate_mask(face_skin, max(4, int(round(min(fw, fh) * 0.18))))
    in_face = opaque & search & face_halo & (~hair_occ)

    # Non-skin pixels inside the face (iris, pupil, eyelash, eyebrow, sclera, mouth, glasses)
    not_skin = in_face & (~face_skin) & ((skin_dist > 24.0) | (lum < skin_lum - 28.0))
    # Remove white sclera from blob-core clustering so we anchor cleanly on the IRIS/PUPIL mass first!
    # NOTE: Sclera is cool/neutral bright white (R - B <= 10), NOT warm peach face skin!
    is_sclera = in_face & (lum >= max(195.0, skin_lum - 2.0)) & (sat <= 0.16) & ((rgb[:, :, 0] - rgb[:, :, 2]) <= 10.0)
    # Remove warm red/pink mouths (small bright pinkish/red spot centered near bottom of face)
    is_blush_or_mouth = (rgb[:, :, 0] > rgb[:, :, 1] + 22.0) & (rgb[:, :, 0] > rgb[:, :, 2] + 15.0) & (lum > 140.0) & (sat < 0.50)

    # Iris + lash core pixels
    raw_core = not_skin & (~is_sclera) & (~is_blush_or_mouth)

    # Optional eye_hint_rgb boost
    hint_mask = np.zeros((h, w), dtype=bool)
    if eye_hint_rgb and len(eye_hint_rgb) == 3:
        hr, hg, hb = float(eye_hint_rgb[0]), float(eye_hint_rgb[1]), float(eye_hint_rgb[2])
        hd = np.sqrt((rgb[:, :, 0] - hr) ** 2 + (rgb[:, :, 1] - hg) ** 2 + (rgb[:, :, 2] - hb) ** 2)
        hint_mask = in_face & (~face_skin) & (hd < 62.0)
        raw_core |= hint_mask

    # CRITICAL ANTI-EYEBROW / ANTI-CLOSED-LINE FILTER (STRICTLY SCALE-NORMALIZED!):
    # An eyebrow or closed-eye curve is thin (1-3px thick vertically at 256px; 2-6px at 512px)!
    # An open anime eye iris is a SOLID 2D mass (thick both horizontally AND vertically)!
    px_scale = max(0.5, float(min(h, w)) / 256.0)
    erode_r = max(1, int(round(px_scale)))
    solid_core = dilate_mask(erode_mask(raw_core, erode_r), erode_r) & raw_core
    # Also keep bright specular catchlights that sit completely inside solid_core!
    solid_filled = solid_core | (dilate_mask(solid_core, erode_r) & in_face & (lum > 220.0) & (sat < 0.25))

    labels, n_cc = connected_components_4(solid_filled)
    candidates: List[Dict[str, Any]] = []
    min_area = max(int(round(14 * px_scale * px_scale)), int(0.0032 * fw * fh))
    max_area = max(int(round(120 * px_scale * px_scale)), int(0.24 * fw * fh))

    for cid in range(1, n_cc + 1):
        comp = labels == cid
        area = int(comp.sum())
        if area < min_area or area > max_area:
            continue
        ys, xs = np.nonzero(comp)
        x0, x1 = int(xs.min()), int(xs.max())
        y0, y1 = int(ys.min()), int(ys.max())
        cw = x1 - x0 + 1
        ch = y1 - y0 + 1
        if cw < int(round(4 * px_scale)) or ch < int(round(4 * px_scale)):
            continue
        if cw > fw * 0.45 or ch > fh * 0.58:
            continue
        aspect = ch / float(max(1, cw))
        if aspect < 0.38 or aspect > 2.35:
            continue

        # Must have genuine pupil/iris visual substance — NOT a soft grey/brown closed smile line (^ ^)!
        comp_lums = lum[comp]
        comp_chromas = chroma[comp]
        comp_sdist = skin_dist[comp]
        p20_lum = float(np.percentile(comp_lums, 20))
        p80_chroma = float(np.percentile(comp_chromas, 80))
        med_sdist = float(np.median(comp_sdist))
        has_dark_pupil = p20_lum <= min(112.0, skin_lum - 72.0)
        # Supports pale pastel irises (e.g. #CFBAF2 on #FFE4CC) AND glowing mascot/robot eyes (#FFD832 on #588EBC),
        # while still rejecting low-chroma grey-brown closed smile arcs (^ ^ where chroma < 28 & p20_lum > 105)!
        has_colored_iris = (p80_chroma >= 30.0) and (
            (p20_lum <= skin_lum - 26.0) or (med_sdist >= 45.0)
        )
        if not (has_dark_pupil or has_colored_iris):
            continue

        # Must have genuine cheek/face skin BELOW the candidate (rejects nose/mouth/chin/collar)
        below_y0 = min(h - 1, y1 + 1)
        below_y1 = min(h, y1 + max(int(round(4 * px_scale)), int(ch * 0.9)))
        below_skin = float(face_skin[below_y0:below_y1, max(0, x0):min(w, x1 + 1)].mean()) if below_y1 > below_y0 else 0.0
        if below_skin < 0.18:
            continue

        # Check vertical thickness (strictly scale-normalized so 512px closed arcs never pass as open irises!)
        col_h = comp[y0:y1 + 1, x0:x1 + 1].sum(axis=0)
        med_col_h = float(np.median(col_h[col_h > 0])) if np.any(col_h > 0) else 0.0
        med_col_h_256 = med_col_h / px_scale
        fill_ratio = float(area) / float(max(1, cw * ch))
        if med_col_h_256 < 3.4 or fill_ratio < 0.34:
            continue
        # Reject tiny thin closed smile lines on large chibi faces (e.g. ch/fw < 0.115 & low chroma)
        if ch < max(int(round(5 * px_scale)), int(fw * 0.115)) and not has_colored_iris:
            continue

        # Measure bangs grazing around this candidate (used for occlusion-aware asymmetric pair matching!)
        near_ring = dilate_mask(comp, max(2, int(round(2.5 * px_scale)))) & (~comp)
        near_hair_frac = float((near_ring & hair_occ).sum()) / float(max(1, int(near_ring.sum())))

        # Expand horizontally ONLY across immediately adjacent sclera pixels (same row range)
        # so the eye's rx/cx includes sclera on inner & outer corners without jumping to eyebrows!
        sc_win = np.zeros((h, w), dtype=bool)
        sc_win[max(0, y0 - 1):min(h, y1 + 2), max(0, x0 - max(3, int(cw * 0.45))):min(w, x1 + max(3, int(cw * 0.45)) + 1)] = True
        adj_sclera = is_sclera & sc_win
        # Keep only sclera connected to comp (within 2px dilation)
        near_comp = dilate_mask(comp, 2)
        if np.any(adj_sclera & near_comp):
            sc_seed = adj_sclera & near_comp
            # Grow 1 step through adj_sclera
            sc_grow = dilate_mask(sc_seed, 2) & adj_sclera
            full_eye = comp | sc_grow
        else:
            full_eye = comp

        fys, fxs = np.nonzero(full_eye)
        ex0, ex1 = int(fxs.min()), int(fxs.max())
        ey0, ey1 = int(fys.min()), int(fys.max())
        # Cap total horizontal expansion so bright white cheek/hair can never blow up rx
        ew = min(int(cw * 1.65), ex1 - ex0 + 1)
        eh = ey1 - ey0 + 1
        cx = 0.5 * (ex0 + ex1)
        # Keep cy anchored closely to the iris vertical centroid (never pulled up by upper lash spike!)
        cy = 0.65 * float(ys.mean()) + 0.35 * (0.5 * (ey0 + ey1))
        rx = max(3.5, 0.50 * ew)
        ry = max(3.2, 0.52 * eh)

        # Score candidate eye-ness
        has_sc = int((is_sclera & sc_win).sum()) >= 3
        has_hl = int((in_face & (lum > 224.0) & (sat < 0.24) & dilate_mask(comp, 1)).sum()) >= 1
        hint_ratio = float((comp & hint_mask).sum()) / float(max(1, area)) if np.any(hint_mask) else 0.0
        # Eye color saturation / contrast score
        comp_sat = float(np.mean(sat[comp]))
        comp_dark = float(max(0.0, skin_lum - np.mean(lum[comp]))) / 150.0
        # Prefer eyes in the upper-middle 20%..70% of the face box (not at very bottom chin)
        fy_rel = (cy - fy0) / float(max(1, fh))
        pos_w = 1.0 if 0.12 <= fy_rel <= 0.68 else 0.45

        score = (
            (1.2 + 1.5 * comp_dark + 1.1 * comp_sat + 1.4 * hint_ratio)
            * (1.28 if has_sc else 1.0)
            * (1.18 if has_hl else 1.0)
            * pos_w
            * min(1.4, fill_ratio / 0.55)
            * math.sqrt(float(area))
        )
        candidates.append({
            "cx": cx,
            "cy": cy,
            "rx": rx,
            "ry": ry,
            "area": area,
            "cw": cw,
            "ch": ch,
            "med_col_h": med_col_h,
            "fill_ratio": fill_ratio,
            "has_sclera": has_sc,
            "has_highlight": has_hl,
            "has_colored_iris": has_colored_iris,
            "has_dark_pupil": has_dark_pupil,
            "near_hair_frac": near_hair_frac,
            "mean_rgb": tuple(float(np.mean(rgb[comp, c])) for c in range(3)),
            "blob": comp,
            "score": score,
        })

    candidates.sort(key=lambda c: c["score"], reverse=True)
    return candidates[:10]


def _detect_closed_eye_lines(
    arr: np.ndarray,
    face_skin: np.ndarray,
    face_box: Tuple[int, int, int, int],
    face_skin_rgb: Tuple[float, float, float],
    hair_occ: np.ndarray,
) -> int:
    """Count distinct thin dark closed-eye curves (^, u, -) surrounded by skin in the eye band."""
    h, w = arr.shape[:2]
    fx0, fy0, fx1, fy1 = face_box
    fw, fh = max(1, fx1 - fx0), max(1, fy1 - fy0)
    rgb = arr[:, :, :3].astype(np.float32)
    lum, sat, _ = rgb_to_lum_sat(rgb)
    sr, sg, sb = face_skin_rgb
    skin_lum = 0.299 * sr + 0.587 * sg + 0.114 * sb

    eye_band = np.zeros((h, w), dtype=bool)
    eye_band[max(0, fy0 + int(fh * 0.12)):min(h, fy0 + int(fh * 0.66)), fx0:fx1] = True
    dark_thin = (
        (arr[:, :, 3] > 160)
        & eye_band
        & (~hair_occ)
        & (~face_skin)
        & (lum < skin_lum - 36.0)
        & (sat < 0.45)
    )
    # Strip solid tall irises (scale-normalized erosion); keep thin curves!
    px_scale = max(0.5, float(min(h, w)) / 256.0)
    er = max(1, int(round(px_scale)))
    solid = dilate_mask(erode_mask(dark_thin, er), er)
    thin = dark_thin & (~erode_mask(solid, er))
    labels, n_cc = connected_components_4(thin)
    count = 0
    for cid in range(1, n_cc + 1):
        comp = labels == cid
        ys, xs = np.nonzero(comp)
        if len(ys) < max(6, int(round(6 * px_scale * px_scale))):
            continue
        cw = int(xs.max() - xs.min()) + 1
        ch = int(ys.max() - ys.min()) + 1
        if cw < max(int(round(5 * px_scale)), int(fw * 0.10)) or cw > fw * 0.44:
            continue
        if ch > max(int(round(10 * px_scale)), int(fh * 0.28)):
            continue
        # Must have skin directly above AND below (characteristic of closed eye curve on face!)
        y_top = max(0, int(ys.min()) - 3)
        y_bot = min(h, int(ys.max()) + 4)
        x_l, x_r = int(xs.min()), int(xs.max()) + 1
        below_s = float(face_skin[int(ys.max()) + 1:y_bot, x_l:x_r].mean()) if y_bot > int(ys.max()) + 1 else 0.0
        if below_s >= 0.35:
            count += 1
    return count


def _check_prop_or_glasses_ring(
    arr: np.ndarray,
    eye: EyeUnit,
    face_skin: np.ndarray,
    hair_occ: np.ndarray,
    face_skin_rgb: Tuple[float, float, float],
) -> bool:
    """
    Detect magnifying glass rims, heavy glasses frames, or hands overlapping an eye.
    A magnifying glass creates a dark metallic/gray ring extending BEYOND the eyeball onto the cheek/brow!
    """
    h, w = arr.shape[:2]
    rgb = arr[:, :, :3].astype(np.float32)
    lum, sat, _ = rgb_to_lum_sat(rgb)
    sr, sg, sb = face_skin_rgb
    skin_lum = 0.299 * sr + 0.587 * sg + 0.114 * sb

    # Check a lower-outer ring just outside the eyeball (1.25x to 1.85x radius) on the cheek side:
    # A clean cheek has skin there; a magnifying glass / thick rim has a continuous non-skin arc!
    x0 = max(0, int(round(eye.cx - eye.rx * 2.0)))
    x1 = min(w, int(round(eye.cx + eye.rx * 2.0)) + 1)
    y0 = max(0, int(round(eye.cy + eye.ry * 0.8)))
    y1 = min(h, int(round(eye.cy + eye.ry * 2.1)) + 1)
    if x1 <= x0 or y1 <= y0:
        return False
    yy, xx = np.mgrid[y0:y1, x0:x1].astype(np.float32)
    rr = np.hypot((xx - eye.cx) / max(1.0, eye.rx), (yy - eye.cy) / max(1.0, eye.ry))
    ring = (rr >= 1.28) & (rr <= 1.95) & (yy > eye.cy + eye.ry * 0.85)
    if int(ring.sum()) < 10:
        return False
    sub_a = arr[y0:y1, x0:x1, 3] > 160
    sub_dark_non_hair = (
        ring
        & sub_a
        & (~hair_occ[y0:y1, x0:x1])
        & (~face_skin[y0:y1, x0:x1])
        & (lum[y0:y1, x0:x1] < skin_lum - 35.0)
        & (sat[y0:y1, x0:x1] < 0.35)
    )
    return float(sub_dark_non_hair.sum()) / float(max(1, int(ring.sum()))) > 0.24


def _resize_to_target(im: Image.Image, target_dim: int) -> Image.Image:
    w, h = im.size
    m = max(w, h)
    if m == target_dim:
        return im
    scale = float(target_dim) / float(max(1, m))
    nw = max(32, int(round(w * scale)))
    nh = max(32, int(round(h * scale)))
    return im.resize((nw, nh), Image.Resampling.LANCZOS)


def _analyze_single_scale(
    im: Image.Image,
    *,
    eye_hint_rgb: Optional[List[int]] = None,
    build_layers: bool = False,
) -> EyeRig:
    """Run scale-normalized automatic eye detection on a single image scale."""
    orig_size = im.size
    arr = np.asarray(im, dtype=np.uint8)
    h, w = arr.shape[:2]

    face_skin, face_box, face_skin_rgb, is_human_skin = locate_face_skin_region(arr)
    fx0, fy0, fx1, fy1 = face_box
    fw = max(1, fx1 - fx0)
    fh = max(1, fy1 - fy0)
    if fw < max(10, int(w * 0.05)) or fh < max(8, int(h * 0.04)):
        return EyeRig(
            size=orig_size,
            face_box=face_box,
            face_skin_rgb=face_skin_rgb,
            is_human_skin=is_human_skin,
            open_state="no_face",
            confidence=0.0,
            fallback_tier=4,
            reason_code="no_face_detected",
            can_animate=False,
            can_gaze=False,
            degraded=True,
            eyes_detected=False,
            suitable_for_blink=False,
            suitable_for_gaze=False,
            suggest_manual_adjust=False,
        )

    # Pass 1: Preliminary hair occlusion map & scale-normalized candidates
    hair_occ_p1 = detect_hair_occlusion_map(arr, face_skin, face_box, face_skin_rgb, eye_cores_mask=None)
    cands = _find_eye_candidates_in_face(arr, face_skin, face_box, face_skin_rgb, hair_occ_p1, is_human_skin, eye_hint_rgb)

    # Score all pairs with anatomical geometry + occlusion-aware asymmetric relaxation
    best_pair: Optional[Tuple[Dict[str, Any], Dict[str, Any], float, float, float, float]] = None
    face_cx = 0.5 * (fx0 + fx1)
    px_scale = max(0.5, float(min(h, w)) / 256.0)

    for i in range(len(cands)):
        for j in range(i + 1, len(cands)):
            a, b = (cands[i], cands[j]) if cands[i]["cx"] <= cands[j]["cx"] else (cands[j], cands[i])
            dx = b["cx"] - a["cx"]
            dy = b["cy"] - a["cy"]
            dist = math.hypot(dx, dy)
            avg_rx = 0.5 * (a["rx"] + b["rx"])

            # Inter-eye spacing constraints (scale-normalized)
            if dx < max(10.0 * px_scale, avg_rx * 1.50) or dist > max(fw * 0.88, avg_rx * 7.8):
                continue
            # Head tilt constraint (up to 26 deg supports tilted chibi poses)
            tilt = math.degrees(math.atan2(dy, max(1.0, dx)))
            if abs(tilt) > 26.0:
                continue

            rx_ratio = min(a["rx"], b["rx"]) / max(1.0, max(a["rx"], b["rx"]))
            ry_ratio = min(a["ry"], b["ry"]) / max(1.0, max(a["ry"], b["ry"]))
            area_ratio = min(a["area"], b["area"]) / max(1.0, max(a["area"], b["area"]))

            # Iris color similarity (same character's eyes share similar iris hue/luminance)
            c_dist = math.sqrt(sum((a["mean_rgb"][k] - b["mean_rgb"][k]) ** 2 for k in range(3)))
            if c_dist > 82.0:
                continue

            # Occlusion-aware asymmetry relaxation:
            # When bangs graze one eye OR the head is tilted in 3/4 view, perspective & bangs
            # legitimately trim one eye's visible area while both eyes retain matching iris substance.
            bangs_grazed = max(float(a.get("near_hair_frac", 0.0)), float(b.get("near_hair_frac", 0.0))) >= 0.06
            tilted_3q = abs(tilt) >= 4.0
            both_strong_iris = (
                (a.get("has_colored_iris") or a.get("has_dark_pupil"))
                and (b.get("has_colored_iris") or b.get("has_dark_pupil"))
                and c_dist <= 74.0
            )
            if (bangs_grazed or tilted_3q) and both_strong_iris:
                min_rx_r, min_ry_r, min_area_r = 0.50, 0.48, 0.28
            else:
                min_rx_r, min_ry_r, min_area_r = 0.62, 0.58, 0.42

            if rx_ratio < min_rx_r or ry_ratio < min_ry_r or area_ratio < min_area_r:
                continue

            color_w = max(0.35, 1.0 - c_dist / 120.0)

            # Face horizontal symmetry check (rejects extreme side-profile false pairs)
            mid_x = 0.5 * (a["cx"] + b["cx"])
            sym_err = abs(mid_x - face_cx) / max(1.0, fw * 0.5)
            if sym_err > 0.54:
                continue
            sym_w = max(0.45, 1.0 - 0.85 * sym_err)

            pair_score = (
                (a["score"] + b["score"])
                * rx_ratio
                * ry_ratio
                * color_w
                * sym_w
                * (1.0 - abs(tilt) / 55.0)
            )
            if best_pair is None or pair_score > best_pair[2]:
                best_pair = (a, b, pair_score, tilt, rx_ratio, ry_ratio)

    if best_pair is None:
        closed_lines = _detect_closed_eye_lines(arr, face_skin, face_box, face_skin_rgb, hair_occ_p1)
        strong_open_cands = [
            c for c in cands
            if c.get("has_colored_iris") and c["area"] >= int(round(24 * px_scale * px_scale))
        ]
        # Never misclassify >=2 strong colored open irises as "already_closed" just because pairing failed!
        if len(strong_open_cands) >= 2:
            return EyeRig(
                size=orig_size,
                face_box=face_box,
                face_skin_rgb=face_skin_rgb,
                is_human_skin=is_human_skin,
                open_state="uncertain",
                confidence=0.22,
                fallback_tier=4,
                reason_code="low_confidence",
                can_animate=False,
                can_gaze=False,
                degraded=True,
                eyes_detected=False,
                suitable_for_blink=False,
                suitable_for_gaze=False,
                suggest_manual_adjust=True,
                diagnostics={"open_candidates": len(cands), "strong_open": len(strong_open_cands), "closed_lines": closed_lines},
            )
        if len(cands) == 1 and closed_lines >= 1:
            side_open = "left" if cands[0]["cx"] < face_cx else "right"
            return EyeRig(
                size=orig_size,
                face_box=face_box,
                face_skin_rgb=face_skin_rgb,
                is_human_skin=is_human_skin,
                open_state="wink_right" if side_open == "left" else "wink_left",
                confidence=0.25,
                fallback_tier=4,
                reason_code="single_wink_original",
                can_animate=False,
                can_gaze=False,
                degraded=True,
                eyes_detected=False,
                suitable_for_blink=False,
                suitable_for_gaze=False,
                suggest_manual_adjust=False,
                diagnostics={"open_candidates": len(cands), "closed_lines": closed_lines},
            )
        if closed_lines >= 2 or (len(cands) == 0 and closed_lines >= 1):
            return EyeRig(
                size=orig_size,
                face_box=face_box,
                face_skin_rgb=face_skin_rgb,
                is_human_skin=is_human_skin,
                open_state="closed",
                confidence=0.20,
                fallback_tier=4,
                reason_code="already_closed",
                can_animate=False,
                can_gaze=False,
                degraded=True,
                eyes_detected=False,
                suitable_for_blink=False,
                suitable_for_gaze=False,
                suggest_manual_adjust=False,
                diagnostics={"open_candidates": len(cands), "closed_lines": closed_lines},
            )
        reason = "single_eye_only" if len(cands) == 1 else "low_confidence"
        return EyeRig(
            size=orig_size,
            face_box=face_box,
            face_skin_rgb=face_skin_rgb,
            is_human_skin=is_human_skin,
            open_state="uncertain",
            confidence=0.15,
            fallback_tier=4,
            reason_code=reason,
            can_animate=False,
            can_gaze=False,
            degraded=True,
            eyes_detected=False,
            suitable_for_blink=False,
            suitable_for_gaze=False,
            suggest_manual_adjust=True,
            diagnostics={"open_candidates": len(cands), "closed_lines": closed_lines},
        )

    ca, cb, _, tilt, rx_ratio, ry_ratio = best_pair

    # Pass 2: Recompute precise hair occlusion map protecting the confirmed iris cores
    eye_cores = ca["blob"] | cb["blob"]
    hair_occ = detect_hair_occlusion_map(arr, face_skin, face_box, face_skin_rgb, eye_cores_mask=eye_cores)

    eye_l = _sample_lash_and_lid_geometry(
        arr, ca["cx"], ca["cy"], ca["rx"], ca["ry"], tilt, face_skin, hair_occ, face_skin_rgb, side="left", iris_blob=ca["blob"], source="auto"
    )
    eye_r = _sample_lash_and_lid_geometry(
        arr, cb["cx"], cb["cy"], cb["rx"], cb["ry"], tilt, face_skin, hair_occ, face_skin_rgb, side="right", iris_blob=cb["blob"], source="auto"
    )

    min_rx_px = 3.6 * (w / 256.0)
    min_ry_px = 3.1 * (h / 256.0)
    if min(eye_l.rx, eye_r.rx) < min_rx_px or min(eye_l.ry, eye_r.ry) < min_ry_px:
        return EyeRig(
            size=orig_size,
            eyes=[eye_l, eye_r],
            head_tilt_deg=tilt,
            face_box=face_box,
            face_skin_rgb=face_skin_rgb,
            is_human_skin=is_human_skin,
            open_state="uncertain",
            confidence=round(min(eye_l.confidence, eye_r.confidence) * 0.5, 3),
            fallback_tier=4,
            reason_code="eyes_too_small",
            can_animate=False,
            can_gaze=False,
            degraded=True,
            eyes_detected=True,
            suitable_for_blink=False,
            suitable_for_gaze=False,
            suggest_manual_adjust=True,
        )

    if eye_l.open_state == "closed" and eye_r.open_state == "closed":
        return EyeRig(
            size=orig_size,
            eyes=[eye_l, eye_r],
            head_tilt_deg=tilt,
            face_box=face_box,
            face_skin_rgb=face_skin_rgb,
            is_human_skin=is_human_skin,
            open_state="closed",
            confidence=0.25,
            fallback_tier=4,
            reason_code="already_closed",
            can_animate=False,
            can_gaze=False,
            degraded=True,
            eyes_detected=False,
            suitable_for_blink=False,
            suitable_for_gaze=False,
            suggest_manual_adjust=False,
        )
    if eye_l.open_state == "closed" or eye_r.open_state == "closed":
        return EyeRig(
            size=orig_size,
            eyes=[eye_l, eye_r],
            head_tilt_deg=tilt,
            face_box=face_box,
            face_skin_rgb=face_skin_rgb,
            is_human_skin=is_human_skin,
            open_state="wink_left" if eye_l.open_state == "closed" else "wink_right",
            confidence=0.30,
            fallback_tier=4,
            reason_code="single_wink_original",
            can_animate=False,
            can_gaze=False,
            degraded=True,
            eyes_detected=True,
            suitable_for_blink=False,
            suitable_for_gaze=False,
            suggest_manual_adjust=False,
        )
    if max(eye_l.occlusion_ratio, eye_r.occlusion_ratio) > 0.55:
        return EyeRig(
            size=orig_size,
            eyes=[eye_l, eye_r],
            head_tilt_deg=tilt,
            face_box=face_box,
            face_skin_rgb=face_skin_rgb,
            is_human_skin=is_human_skin,
            open_state="occluded",
            confidence=round(min(eye_l.confidence, eye_r.confidence), 3),
            fallback_tier=4,
            reason_code="hair_occluded",
            can_animate=False,
            can_gaze=False,
            degraded=True,
            eyes_detected=True,
            suitable_for_blink=False,
            suitable_for_gaze=False,
            suggest_manual_adjust=True,
        )

    prop_l = _check_prop_or_glasses_ring(arr, eye_l, face_skin, hair_occ, face_skin_rgb)
    prop_r = _check_prop_or_glasses_ring(arr, eye_r, face_skin, hair_occ, face_skin_rgb)
    if prop_l or prop_r:
        return EyeRig(
            size=orig_size,
            eyes=[eye_l, eye_r],
            head_tilt_deg=tilt,
            face_box=face_box,
            face_skin_rgb=face_skin_rgb,
            is_human_skin=is_human_skin,
            open_state="occluded",
            confidence=0.35,
            fallback_tier=4,
            reason_code="prop_occluded",
            can_animate=False,
            can_gaze=False,
            degraded=True,
            eyes_detected=True,
            suitable_for_blink=False,
            suitable_for_gaze=False,
            suggest_manual_adjust=True,
            diagnostics={"prop_left": prop_l, "prop_right": prop_r},
        )

    # Calibrated non-saturated pair confidence (accounts for clarity, L/R symmetry & head tilt)
    lr_sym = 0.78 + 0.22 * min(rx_ratio, ry_ratio)
    tilt_factor = max(0.84, 1.0 - abs(tilt) / 115.0)
    pair_conf = round(float(np.clip(min(eye_l.confidence, eye_r.confidence) * lr_sym * tilt_factor, 0.0, 0.94)), 3)
    if pair_conf < 0.52:
        return EyeRig(
            size=orig_size,
            eyes=[eye_l, eye_r],
            head_tilt_deg=tilt,
            face_box=face_box,
            face_skin_rgb=face_skin_rgb,
            is_human_skin=is_human_skin,
            open_state="uncertain",
            confidence=pair_conf,
            fallback_tier=4,
            reason_code="low_confidence",
            can_animate=False,
            can_gaze=False,
            degraded=True,
            eyes_detected=True,
            suitable_for_blink=False,
            suitable_for_gaze=False,
            suggest_manual_adjust=True,
        )

    layers: List[EyeLayers] = []
    if build_layers:
        for e in (eye_l, eye_r):
            layers.append(build_eye_layers(arr, e, face_skin, hair_occ, face_skin_rgb, is_human_skin))

    can_gaze = all(e.has_iris and e.has_sclera and e.occlusion_ratio < 0.42 for e in (eye_l, eye_r))
    return EyeRig(
        size=orig_size,
        eyes=[eye_l, eye_r],
        layers=layers,
        head_tilt_deg=tilt,
        face_box=face_box,
        face_skin_rgb=face_skin_rgb,
        is_human_skin=is_human_skin,
        open_state="open",
        confidence=pair_conf,
        fallback_tier=2,
        reason_code="auto_detected",
        can_animate=True,
        can_gaze=can_gaze,
        degraded=False,
        eyes_detected=True,
        suitable_for_blink=True,
        suitable_for_gaze=can_gaze,
        suggest_manual_adjust=(pair_conf < 0.66),
        diagnostics={"rx_ratio": round(rx_ratio, 3), "ry_ratio": round(ry_ratio, 3)},
    )


def _eyes_agree_normalized(rig_a: EyeRig, rig_b: EyeRig) -> Tuple[bool, float]:
    """Compare two open EyeRigs across different image scales in normalized coordinates."""
    if not (rig_a.can_animate and rig_b.can_animate and len(rig_a.eyes) == 2 and len(rig_b.eyes) == 2):
        return False, 0.0
    wa, ha = max(1, rig_a.size[0]), max(1, rig_a.size[1])
    wb, hb = max(1, rig_b.size[0]), max(1, rig_b.size[1])
    shifts: List[float] = []
    inter_a = math.hypot(
        (rig_a.eyes[1].cx - rig_a.eyes[0].cx) / wa,
        (rig_a.eyes[1].cy - rig_a.eyes[0].cy) / ha,
    )
    inter_ref = max(0.05, inter_a)
    for ea, eb in zip(rig_a.eyes, rig_b.eyes):
        d = math.hypot(ea.cx / wa - eb.cx / wb, ea.cy / ha - eb.cy / hb)
        shifts.append(d / inter_ref)
    max_shift = max(shifts)
    if max_shift <= 0.28:
        consensus = float(np.clip(1.0 - max_shift * 0.9, 0.72, 1.0))
        return True, consensus
    return False, 0.0


def _finalize_native_rig(
    im: Image.Image,
    chosen: EyeRig,
    *,
    scale_consensus: float,
    scale_diag: Dict[str, Any],
    build_layers: bool,
) -> EyeRig:
    """Map winning multi-scale geometry to native sprite size and build exact native layers."""
    orig_size = im.size
    arr = np.asarray(im, dtype=np.uint8)
    h, w = arr.shape[:2]

    if not chosen.can_animate or len(chosen.eyes) < 2:
        out = chosen.scaled_to(orig_size) if chosen.size != orig_size else chosen
        out.scale_consensus = round(scale_consensus, 3)
        out.diagnostics = {**(out.diagnostics or {}), **scale_diag}
        return out

    # Fast path when semantic pixel layers are not requested (summary / detection-only callers):
    # Scale the winning multi-scale geometry cleanly to native coordinates without redoing native BFS!
    if not build_layers:
        out = chosen.scaled_to(orig_size) if chosen.size != orig_size else chosen
        out.confidence = round(float(np.clip(chosen.confidence * (0.80 + 0.20 * scale_consensus), 0.0, 0.95)), 3)
        out.scale_consensus = round(scale_consensus, 3)
        out.suggest_manual_adjust = (out.confidence < 0.66 or scale_consensus < 0.80)
        out.diagnostics = {**(out.diagnostics or {}), **scale_diag}
        return out

    # Map winning eye boxes to native sprite coordinates
    sx = float(w) / float(max(1, chosen.size[0]))
    sy = float(h) / float(max(1, chosen.size[1]))
    mapped = [[e.cx * sx, e.cy * sy, e.rx * sx, e.ry * sy] for e in chosen.eyes[:2]]
    mapped.sort(key=lambda t: t[0])
    # Anatomical perspective prior: a 3/4 head turn foreshortens horizontal width (rx),
    # NEVER vertical height (ry) by >18%! If bangs grazed the upper edge of one eye, restore
    # its vertical search envelope toward the peer eye's ry while lifting cy upward smoothly.
    ry0, ry1 = mapped[0][3], mapped[1][3]
    if ry0 < ry1 * 0.84:
        delta_ry = min(ry1 * 0.90, ry0 * 1.45) - ry0
        mapped[0][3] += delta_ry
        mapped[0][1] -= delta_ry * 0.55
    elif ry1 < ry0 * 0.84:
        delta_ry = min(ry0 * 0.90, ry1 * 1.45) - ry1
        mapped[1][3] += delta_ry
        mapped[1][1] -= delta_ry * 0.55

    tilt = math.degrees(math.atan2(mapped[1][1] - mapped[0][1], max(1.0, mapped[1][0] - mapped[0][0])))
    tilt = float(np.clip(tilt, -28.0, 28.0))

    face_skin, face_box, face_skin_rgb, is_human_skin = locate_face_skin_region(arr)
    yy, xx = np.mgrid[:h, :w].astype(np.float32)
    eye_cores = np.zeros((h, w), dtype=bool)
    for mx, my, mrx, mry in mapped:
        # Cover iris + sclera + upper eyelash arch so Pass-2 hair flood-fill never swallows the eye's own lash!
        eye_cores |= (((xx - mx) / max(1.5, mrx * 0.95)) ** 2 + ((yy - (my - mry * 0.08)) / max(1.5, mry * 1.04)) ** 2) <= 1.0
    hair_occ = detect_hair_occlusion_map(arr, face_skin, face_box, face_skin_rgb, eye_cores_mask=eye_cores)

    eye_l = _sample_lash_and_lid_geometry(
        arr, mapped[0][0], mapped[0][1], mapped[0][2], mapped[0][3], tilt,
        face_skin, hair_occ, face_skin_rgb, side="left", source="auto"
    )
    eye_r = _sample_lash_and_lid_geometry(
        arr, mapped[1][0], mapped[1][1], mapped[1][2], mapped[1][3], tilt,
        face_skin, hair_occ, face_skin_rgb, side="right", source="auto"
    )

    # Re-verify safety at native resolution (prevents false promotion if native shows occlusion/closed)
    if max(eye_l.occlusion_ratio, eye_r.occlusion_ratio) > 0.56:
        return EyeRig(
            size=orig_size,
            eyes=[eye_l, eye_r],
            head_tilt_deg=tilt,
            face_box=face_box,
            face_skin_rgb=face_skin_rgb,
            is_human_skin=is_human_skin,
            open_state="occluded",
            confidence=round(min(eye_l.confidence, eye_r.confidence), 3),
            fallback_tier=4,
            reason_code="hair_occluded",
            can_animate=False,
            can_gaze=False,
            degraded=True,
            eyes_detected=True,
            suitable_for_blink=False,
            suitable_for_gaze=False,
            suggest_manual_adjust=True,
            scale_consensus=round(scale_consensus, 3),
            diagnostics=scale_diag,
        )
    if _check_prop_or_glasses_ring(arr, eye_l, face_skin, hair_occ, face_skin_rgb) or _check_prop_or_glasses_ring(arr, eye_r, face_skin, hair_occ, face_skin_rgb):
        return EyeRig(
            size=orig_size,
            eyes=[eye_l, eye_r],
            head_tilt_deg=tilt,
            face_box=face_box,
            face_skin_rgb=face_skin_rgb,
            is_human_skin=is_human_skin,
            open_state="occluded",
            confidence=0.35,
            fallback_tier=4,
            reason_code="prop_occluded",
            can_animate=False,
            can_gaze=False,
            degraded=True,
            eyes_detected=True,
            suitable_for_blink=False,
            suitable_for_gaze=False,
            suggest_manual_adjust=True,
            scale_consensus=round(scale_consensus, 3),
            diagnostics=scale_diag,
        )

    # Calibrated final confidence integrating single-scale quality & multi-scale consensus
    native_min = min(eye_l.confidence, eye_r.confidence)
    blended_base = 0.55 * native_min + 0.45 * chosen.confidence
    final_conf = round(float(np.clip(blended_base * (0.78 + 0.22 * scale_consensus), 0.0, 0.95)), 3)

    layers: List[EyeLayers] = []
    if build_layers:
        for e in (eye_l, eye_r):
            layers.append(build_eye_layers(arr, e, face_skin, hair_occ, face_skin_rgb, is_human_skin))

    can_gaze = all(e.has_iris and e.has_sclera and e.occlusion_ratio < 0.42 for e in (eye_l, eye_r))
    return EyeRig(
        size=orig_size,
        eyes=[eye_l, eye_r],
        layers=layers,
        head_tilt_deg=tilt,
        face_box=face_box,
        face_skin_rgb=face_skin_rgb,
        is_human_skin=is_human_skin,
        open_state="open",
        confidence=final_conf,
        fallback_tier=2,
        reason_code="auto_detected",
        can_animate=True,
        can_gaze=can_gaze,
        degraded=False,
        eyes_detected=True,
        suitable_for_blink=True,
        suitable_for_gaze=can_gaze,
        suggest_manual_adjust=(final_conf < 0.66 or scale_consensus < 0.80),
        scale_consensus=round(scale_consensus, 3),
        diagnostics=scale_diag,
    )


def analyze_eye_rig(
    sprite: Image.Image,
    *,
    eye_hint_rgb: Optional[List[int]] = None,
    eye_override: Optional[List[Any]] = None,
    rig_points: Optional[Dict[str, Any]] = None,
    build_layers: bool = True,
) -> EyeRig:
    """
    Master RC16 Multi-Scale EyeRig analyzer.
    Uses multi-scale consensus (256px / 384px / 512px) mapped cleanly to native sprite resolution,
    with calibrated non-saturated confidence and guaranteed Tier-4 safe degradation.
    """
    im = sprite if sprite.mode == "RGBA" else sprite.convert("RGBA")
    orig_size = im.size
    arr = np.asarray(im, dtype=np.uint8)
    h, w = arr.shape[:2]

    # Step 1: Handle explicit manual eye_override or rig_points first (highest geometric authority!)
    has_manual = bool(
        (eye_override and len(eye_override) >= 2)
        or (rig_points and {"left_eye", "right_eye"}.issubset(rig_points.keys()))
    )
    if has_manual:
        face_skin, face_box, face_skin_rgb, is_human_skin = locate_face_skin_region(arr)
        fx0, fy0, fx1, fy1 = face_box
        fw = max(1, fx1 - fx0)
        fh = max(1, fy1 - fy0)

        manual_coords: List[Tuple[float, float, float, float]] = []
        if eye_override and len(eye_override) >= 2:
            scale_x = w / 256.0
            scale_y = h / 256.0
            for pt in eye_override[:2]:
                if isinstance(pt, (list, tuple)) and len(pt) >= 2:
                    mx = float(pt[0]) * scale_x
                    my = float(pt[1]) * scale_y
                    mrx = float(pt[2]) * scale_x if len(pt) >= 3 else max(5.0, fw * 0.14)
                    mry = float(pt[3]) * scale_y if len(pt) >= 4 else mrx * 0.88
                    manual_coords.append((mx, my, max(3.5, mrx), max(3.2, mry)))
            manual_coords.sort(key=lambda e: e[0])
        elif rig_points and {"left_eye", "right_eye"}.issubset(rig_points.keys()):
            pts = [rig_points["left_eye"], rig_points["right_eye"]]
            pts.sort(key=lambda p: float(p[0]))
            ex1, ey1_p = float(pts[0][0]) * w, float(pts[0][1]) * h
            ex2, ey2_p = float(pts[1][0]) * w, float(pts[1][1]) * h
            dist = math.hypot(ex2 - ex1, ey2_p - ey1_p)
            mrx = max(4.0, min(fw * 0.22, dist * 0.24))
            mry = max(3.5, mrx * 0.86)
            manual_coords = [(ex1, ey1_p, mrx, mry), (ex2, ey2_p, mrx, mry)]

        if len(manual_coords) == 2:
            yy, xx = np.mgrid[:h, :w].astype(np.float32)
            eye_cores = np.zeros((h, w), dtype=bool)
            for mx, my, mrx, mry in manual_coords:
                eye_cores |= (((xx - mx) / max(1.5, mrx * 0.82)) ** 2 + ((yy - my) / max(1.5, mry * 0.78)) ** 2) <= 1.0
            hair_occ = detect_hair_occlusion_map(arr, face_skin, face_box, face_skin_rgb, eye_cores_mask=eye_cores)
            tilt = math.degrees(math.atan2(manual_coords[1][1] - manual_coords[0][1], max(1.0, manual_coords[1][0] - manual_coords[0][0])))
            tilt = float(np.clip(tilt, -28.0, 28.0))
            eyes: List[EyeUnit] = []
            for idx, (mx, my, mrx, mry) in enumerate(manual_coords):
                side = "left" if idx == 0 else "right"
                eyes.append(_sample_lash_and_lid_geometry(
                    arr, mx, my, mrx, mry, tilt, face_skin, hair_occ, face_skin_rgb, side=side, source="manual"
                ))
            layers = [build_eye_layers(arr, e, face_skin, hair_occ, face_skin_rgb, is_human_skin) for e in eyes] if build_layers else []
            can_gaze = all(e.has_iris and e.has_sclera and e.occlusion_ratio < 0.45 for e in eyes)
            return EyeRig(
                size=orig_size,
                eyes=eyes,
                layers=layers,
                head_tilt_deg=tilt,
                face_box=face_box,
                face_skin_rgb=face_skin_rgb,
                is_human_skin=is_human_skin,
                open_state="open",
                confidence=0.95,
                fallback_tier=2,
                reason_code="manual_override",
                can_animate=True,
                can_gaze=can_gaze,
                degraded=False,
                eyes_detected=True,
                suitable_for_blink=True,
                suitable_for_gaze=can_gaze,
                suggest_manual_adjust=False,
                scale_consensus=1.0,
            )

    # Step 2: Multi-Scale Consensus Detection (256px + 384px + 512px tie-breaker when needed)
    max_dim = max(w, h)
    im_256 = _resize_to_target(im, 256)
    im_384 = _resize_to_target(im, 384)
    r256 = _analyze_single_scale(im_256, eye_hint_rgb=eye_hint_rgb, build_layers=False)
    r384 = _analyze_single_scale(im_384, eye_hint_rgb=eye_hint_rgb, build_layers=False)

    scale_diag: Dict[str, Any] = {
        "scales": {
            "256": {"reason": r256.reason_code, "conf": r256.confidence, "open": r256.can_animate},
            "384": {"reason": r384.reason_code, "conf": r384.confidence, "open": r384.can_animate},
        }
    }

    # Fast-path consensus when both 256px & 384px agree cleanly!
    # Prefer the higher-detail 384px geometry (cleaner outer lash corners on 3/4 poses).
    if r256.can_animate and r384.can_animate:
        agreed, consensus = _eyes_agree_normalized(r256, r384)
        if agreed:
            chosen = r384
            return _finalize_native_rig(im, chosen, scale_consensus=consensus, scale_diag=scale_diag, build_layers=build_layers)

    # Both 256 & 384 agree on protection (no need to run 512px!)
    if (not r256.can_animate) and (not r384.can_animate):
        if r256.reason_code == r384.reason_code:
            chosen = r384 if max_dim >= 320 else r256
            return _finalize_native_rig(im, chosen, scale_consensus=1.0, scale_diag=scale_diag, build_layers=False)

    # Disagreement between 256px & 384px -> run 512px (or native when >= 448) tie-breaker!
    im_512 = im if max_dim >= 480 else _resize_to_target(im, 512)
    r512 = _analyze_single_scale(im_512, eye_hint_rgb=eye_hint_rgb, build_layers=False)
    scale_diag["scales"]["512"] = {"reason": r512.reason_code, "conf": r512.confidence, "open": r512.can_animate}

    # Check 2-of-3 geometric agreement among open detections (prefer higher-res agreeing pair)
    pairs_to_check = [(r512, r384), (r384, r256), (r512, r256)]
    for hi, lo in pairs_to_check:
        if hi.can_animate and lo.can_animate:
            agreed, pair_cons = _eyes_agree_normalized(hi, lo)
            if agreed:
                # 2 of 3 scales agreed -> moderate-high consensus (0.82..0.92)
                cons = min(0.92, pair_cons * 0.88)
                return _finalize_native_rig(im, hi, scale_consensus=cons, scale_diag=scale_diag, build_layers=build_layers)

    # Otherwise majority is protected -> pick highest-priority specific protected reason
    protected = [r for r in (r512, r384, r256) if not r.can_animate]
    if protected:
        reason_counts: Dict[str, int] = {}
        for r in protected:
            reason_counts[r.reason_code] = reason_counts.get(r.reason_code, 0) + 1
        top_reason = max(reason_counts.items(), key=lambda kv: kv[1])[0]
        chosen = next((r for r in protected if r.reason_code == top_reason), protected[0])
        return _finalize_native_rig(im, chosen, scale_consensus=float(reason_counts[top_reason]) / 3.0, scale_diag=scale_diag, build_layers=False)

    # Rare case: all 3 detected open eyes at completely different places -> unsafe, degrade cleanly!
    ref = r384 if r384.face_box[2] > r384.face_box[0] else r256
    return EyeRig(
        size=orig_size,
        face_box=ref.scaled_to(orig_size).face_box if ref.size != orig_size else ref.face_box,
        face_skin_rgb=ref.face_skin_rgb,
        is_human_skin=ref.is_human_skin,
        open_state="uncertain",
        confidence=0.25,
        fallback_tier=4,
        reason_code="low_confidence",
        can_animate=False,
        can_gaze=False,
        degraded=True,
        eyes_detected=False,
        suitable_for_blink=False,
        suitable_for_gaze=False,
        suggest_manual_adjust=True,
        scale_consensus=0.33,
        diagnostics=scale_diag,
    )


def detect_eyes_rc15(
    sprite: Image.Image,
    eye_hint_rgb: Optional[List[int]] = None,
) -> List[Tuple[float, float, float, float]]:
    """Backward-compatible helper returning [(cx, cy, rx, ry), ...] only when reliable & open."""
    rig = analyze_eye_rig(sprite, eye_hint_rgb=eye_hint_rgb, build_layers=False)
    if not rig.can_animate or len(rig.eyes) < 2:
        return []
    return rig.eye_tuples()
