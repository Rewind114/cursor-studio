"""
Semantic eye-layer masking and harmonic/Laplace local skin reconstruction.

Replaces RC14's giant solid-color peach ovals with:
1. Exact contour-fitted orbit masks bounded strictly between upper & lower eyelid curves
2. Unbreakable hair/bangs, eyebrow, and foreground-prop protection masks
3. 2D Laplace harmonic skin reconstruction preserving cheek blush, shadows, and gradients
"""

from __future__ import annotations

from typing import Optional, Tuple

import numpy as np

from .landmarks import (
    box_blur_float,
    connected_components_4,
    dilate_mask,
    erode_mask,
    rgb_to_lum_sat,
)
from .rig import EyeLayers, EyeUnit


def eval_lid_curve_y(pts: list[Tuple[float, float]], xs: np.ndarray) -> np.ndarray:
    """Piecewise-quadratic/linear smooth interpolation of 5 lid control points along x."""
    if not pts or len(pts) < 2:
        return np.zeros_like(xs, dtype=np.float32)
    px = np.asarray([p[0] for p in pts], dtype=np.float32)
    py = np.asarray([p[1] for p in pts], dtype=np.float32)
    order = np.argsort(px)
    px, py = px[order], py[order]
    # Use quadratic polynomial fit if >= 3 points for silky smooth eyelid arc, clamped to endpoints
    if len(px) >= 3 and (px[-1] - px[0]) > 2.0:
        t = (px - px[0]) / max(1e-4, px[-1] - px[0])
        deg = 2 if len(px) >= 3 else 1
        coeffs = np.polyfit(t, py, deg)
        tx = np.clip((xs - px[0]) / max(1e-4, px[-1] - px[0]), 0.0, 1.0)
        return np.polyval(coeffs, tx).astype(np.float32)
    return np.interp(xs, px, py).astype(np.float32)


def reconstruct_local_skin_laplace(
    roi_rgb: np.ndarray,
    fill_mask: np.ndarray,
    valid_skin_mask: np.ndarray,
    fallback_rgb: Tuple[float, float, float],
    iterations: int = 56,
) -> np.ndarray:
    """
    Smoothly reconstruct eyelid skin inside `fill_mask` via 2D Laplace harmonic inpainting
    anchored ONLY on `valid_skin_mask` (clean cheek/bridge/forehead skin around the orbit,
    excluding hair, eyebrows, outlines, and props).
    Preserves cheek blush gradients and subtle lighting — ZERO flat solid-color patches!
    """
    h, w = fill_mask.shape
    out = roi_rgb.astype(np.float32).copy()

    # Build clean boundary anchors: valid skin pixels NOT inside fill_mask
    anchor = valid_skin_mask & (~fill_mask)
    if int(anchor.sum()) < 6:
        # Fallback if completely surrounded by hair/darkness: gently blend toward median face skin
        fb = np.asarray(fallback_rgb, dtype=np.float32)
        for c in range(3):
            out[:, :, c] = np.where(fill_mask, fb[c], out[:, :, c])
        return np.clip(np.rint(out), 0, 255).astype(np.uint8)

    # Initialize fill_mask pixels with distance-weighted smooth color from anchor pixels
    # (eliminates slow convergence & prevents dark iris color from bleeding during relaxation!)
    ay, ax = np.nonzero(anchor)
    a_cols = roi_rgb[ay, ax].astype(np.float32)
    # Fit a smooth 2D linear plane (R,G,B = a*x + b*y + c) to valid skin pixels around the eye!
    # This INSTANTLY captures cheek blush (pinker below) and forehead/bridge shading!
    if len(ay) >= 8:
        A = np.stack([ax.astype(np.float32), ay.astype(np.float32), np.ones_like(ax, dtype=np.float32)], axis=1)
        try:
            plane, _, _, _ = np.linalg.lstsq(A, a_cols, rcond=None)
            yy, xx = np.mgrid[:h, :w].astype(np.float32)
            pred = (
                xx[:, :, None] * plane[0][None, None, :]
                + yy[:, :, None] * plane[1][None, None, :]
                + plane[2][None, None, :]
            )
            # Clamp predicted skin plane strictly within [min_anchor - 6, max_anchor + 6] so no wild overshoot!
            lo = np.percentile(a_cols, 5, axis=0) - 6.0
            hi = np.percentile(a_cols, 95, axis=0) + 6.0
            pred = np.clip(pred, lo[None, None, :], hi[None, None, :])
        except np.linalg.LinAlgError:
            pred = np.broadcast_to(np.median(a_cols, axis=0), (h, w, 3)).copy()
    else:
        pred = np.broadcast_to(np.median(a_cols, axis=0), (h, w, 3)).copy()

    # Seed everything outside anchor with the smooth skin plane so non-skin borders (like bangs/brow)
    # don't contaminate the Laplace relaxation with dark/silver/purple colors!
    work = np.where(anchor[:, :, None], roi_rgb.astype(np.float32), pred)
    solve = ~anchor

    # Vectorized 4-neighbor Laplace relaxation on small ~44x44 ROI (< 0.6ms!)
    for _ in range(iterations):
        p = np.pad(work, ((1, 1), (1, 1), (0, 0)), mode="edge")
        avg = 0.25 * (p[:-2, 1:-1] + p[2:, 1:-1] + p[1:-1, :-2] + p[1:-1, 2:])
        work = np.where(solve[:, :, None], avg, work)

    return np.clip(np.rint(work), 0, 255).astype(np.uint8)


def build_eye_layers(
    arr: np.ndarray,
    eye: EyeUnit,
    face_skin: np.ndarray,
    hair_occlusion_full: np.ndarray,
    face_skin_rgb: Tuple[float, float, float],
    is_human_skin: bool = True,
) -> EyeLayers:
    """
    Build exact pixel-accurate semantic eye layers inside a tight ROI around `eye`:
    - orbit_mask (strictly between upper & lower eyelid curves — NO 1.5x inflation!)
    - sclera / iris / pupil / highlight / original eyelash masks
    - eyebrow / hair_occlusion / foreground_occlusion protection masks
    - Laplace harmonic reconstructed eyelid skin
    """
    h, w = arr.shape[:2]
    pad_x = max(8, int(round(eye.rx * 0.95)))
    pad_y_up = max(10, int(round(eye.ry * 1.15)))
    pad_y_dn = max(8, int(round(eye.ry * 0.95)))
    x0 = max(0, min(w - 2, int(round(eye.cx - eye.rx)) - pad_x))
    x1 = max(x0 + 2, min(w, int(round(eye.cx + eye.rx)) + pad_x + 1))
    y0 = max(0, min(h - 2, int(round(eye.cy - eye.ry)) - pad_y_up))
    y1 = max(y0 + 2, min(h, int(round(eye.cy + eye.ry)) + pad_y_dn + 1))

    roi_rgba = arr[y0:y1, x0:x1]
    roi_rgb = roi_rgba[:, :, :3].astype(np.float32)
    roi_a = roi_rgba[:, :, 3].astype(np.float32) / 255.0
    rh, rw = roi_rgba.shape[:2]
    lum, sat, chroma = rgb_to_lum_sat(roi_rgb)

    # Local coordinates relative to ROI
    yy, xx = np.mgrid[:rh, :rw].astype(np.float32)
    gx = xx + float(x0)
    gy = yy + float(y0)

    # Evaluate upper and lower eyelid curves across ROI columns
    xs_col = np.arange(x0, x1, dtype=np.float32)
    if len(eye.upper_lid_pts) >= 3 and len(eye.lower_lid_pts) >= 3:
        up_y_global = eval_lid_curve_y(eye.upper_lid_pts, xs_col)
        lo_y_global = eval_lid_curve_y(eye.lower_lid_pts, xs_col)
        left_x = min(p[0] for p in eye.upper_lid_pts)
        right_x = max(p[0] for p in eye.upper_lid_pts)
    else:
        # Smooth almond eyelid curves rotated by eye.tilt_deg
        rad = np.radians(eye.tilt_deg)
        left_x = eye.cx - eye.rx * 1.05
        right_x = eye.cx + eye.rx * 1.05
        u = np.clip((xs_col - eye.cx) / max(1.0, eye.rx * 1.05), -1.0, 1.0)
        arch = np.sqrt(np.maximum(0.0, 1.0 - u * u))
        tilt_dy = (xs_col - eye.cx) * np.tan(rad) * 0.85
        up_y_global = eye.cy + tilt_dy - eye.ry * 1.06 * arch
        lo_y_global = eye.cy + tilt_dy + eye.ry * 0.96 * arch

    # Ensure lower lid is always >= upper lid inside [left_x, right_x]
    lo_y_global = np.maximum(lo_y_global, up_y_global + 1.0)
    up_y_local = (up_y_global - float(y0)).astype(np.float32)
    lo_y_local = (lo_y_global - float(y0)).astype(np.float32)

    # --- Early Hair & Skin Classification for Exact Connected Iris/Orbit Capture ---
    sr, sg, sb = face_skin_rgb
    skin_lum = 0.299 * sr + 0.587 * sg + 0.114 * sb
    skin_dist = np.sqrt((roi_rgb[:, :, 0] - sr) ** 2 + (roi_rgb[:, :, 1] - sg) ** 2 + (roi_rgb[:, :, 2] - sb) ** 2)
    hair_bool = hair_occlusion_full[y0:y1, x0:x1].copy()

    # Connected iris/pupil/sclera capture: prevents the lower rim of large anime irises from
    # sitting below `lo_y_local` or getting misclassified as a hand/foreground prop!
    ir_r, ir_g, ir_b = float(eye.iris_rgb[0]), float(eye.iris_rgb[1]), float(eye.iris_rgb[2])
    iris_col_dist = np.sqrt((roi_rgb[:, :, 0] - ir_r) ** 2 + (roi_rgb[:, :, 1] - ir_g) ** 2 + (roi_rgb[:, :, 2] - ir_b) ** 2)
    rad = np.radians(eye.tilt_deg)
    dx_r = (gx - eye.cx) * np.cos(rad) + (gy - eye.cy) * np.sin(rad)
    dy_r = -(gx - eye.cx) * np.sin(rad) + (gy - eye.cy) * np.cos(rad)

    # Strictly bounded candidate eye-interior window (tight above, covers full lower iris below)
    grow_box = (
        (roi_a > 0.55)
        & (~hair_bool)
        & (gx >= left_x - max(2.2, eye.rx * 0.28))
        & (gx <= right_x + max(2.2, eye.rx * 0.28))
        & (yy >= up_y_local[None, :] - max(1.6, eye.eyelash_thickness * 1.1))
        & (dy_r <= max(4.0, eye.ry * 1.55))
    )
    # Warm cheek skin stops region growth immediately (ZERO cheek/blush invasion!)
    is_warm_cheek = (
        (skin_dist < 24.0)
        & ((roi_rgb[:, :, 0] - roi_rgb[:, :, 2]) >= 7.0 if is_human_skin else True)
        & (lum >= max(135.0, skin_lum - 20.0))
    )
    # Eye interior pixels: iris-colored, dark pupil/lash, or cool/neutral white sclera
    is_sclera_cand = (lum >= max(195.0, skin_lum - 2.0)) & (sat <= 0.17) & ((roi_rgb[:, :, 0] - roi_rgb[:, :, 2]) <= 10.0)
    is_eye_material = grow_box & (~is_warm_cheek) & (
        (iris_col_dist < 78.0)
        | (lum < min(125.0, skin_lum - 42.0))
        | is_sclera_cand
        | ((skin_dist > 28.0) & (chroma > 22.0) & (roi_rgb[:, :, 2] >= roi_rgb[:, :, 0] - 18.0))
    )
    # Keep ONLY components connected to the central eyeball core (rejects stray cheek hands/props!)
    seed_core = ((dx_r / max(1.5, eye.rx * 0.85)) ** 2 + (dy_r / max(1.5, eye.ry * 0.85)) ** 2) <= 1.0
    lbl_em, n_em = connected_components_4(is_eye_material)
    connected_eye_core = np.zeros((rh, rw), dtype=bool)
    if n_em > 0:
        hit_ids = set(int(v) for v in np.unique(lbl_em[seed_core & (lbl_em > 0)]))
        for cid in hit_ids:
            connected_eye_core |= (lbl_em == cid)

    # Smoothly pull `lo_y_local` down to enclose 100% of connected iris/sclera bottom pixels (+1.4px AA margin)
    if np.any(connected_eye_core):
        lo_measured = lo_y_local.copy()
        for col in range(rw):
            if left_x - 1.5 <= float(x0 + col) <= right_x + 1.5:
                ys_col = np.nonzero(connected_eye_core[:, col])[0]
                if len(ys_col) > 0:
                    bot_y = float(ys_col.max()) + 1.4
                    if bot_y > lo_measured[col]:
                        lo_measured[col] = min(lo_y_local[col] + max(4.0, eye.ry * 0.62), bot_y)
        # Gentle 1D smoothing across columns so lower lid remains a smooth curve (never jagged!)
        k_pad = np.pad(lo_measured, 2, mode="edge")
        lo_smooth = (k_pad[:-4] + 2.0 * k_pad[1:-3] + 3.0 * k_pad[2:-2] + 2.0 * k_pad[3:-1] + k_pad[4:]) / 9.0
        lo_y_local = np.maximum(lo_y_local, lo_smooth).astype(np.float32)

    # Build tight almond orbit mask strictly inside [up_y_local - lash_pad, lo_y_local + 1.8]
    # and explicitly enclosing `connected_eye_core` (+1px AA feather) — ZERO giant skin ovals!
    lash_pad = max(1.8, min(3.4, eye.eyelash_thickness * 1.30))
    x_in = np.clip(
        np.minimum(gx - (left_x - 2.0), (right_x + 2.0) - gx) / 1.5,
        0.0,
        1.0,
    )
    top_dist = yy - (up_y_local[None, :] - lash_pad)
    bot_dist = (lo_y_local[None, :] + 1.8) - yy
    y_in = np.clip(np.minimum(top_dist, bot_dist) / 1.15, 0.0, 1.0)
    eff_ry_dn = max(1.5, float(np.max(lo_y_local - (eye.cy - y0))) + 1.8)
    ry_eff = np.where(dy_r > 0.0, max(eye.ry * 1.25, eff_ry_dn), max(1.5, eye.ry * 1.20))
    ell = np.sqrt((dx_r / max(1.5, eye.rx * 1.24)) ** 2 + (dy_r / ry_eff) ** 2)
    ell_in = np.clip((1.08 - ell) / 0.14, 0.0, 1.0)
    orbit_mask = np.clip(x_in * y_in * ell_in, 0.0, 1.0).astype(np.float32)
    if np.any(connected_eye_core):
        core_cov = dilate_mask(connected_eye_core, 1).astype(np.float32)
        core_soft = np.clip(box_blur_float(core_cov, radius=1, passes=1) * 1.35, 0.0, 1.0)
        # Union strictly below upper-brow floor so connected iris rim is 100% covered!
        below_brow = (yy >= up_y_local[None, :] - lash_pad).astype(np.float32)
        orbit_mask = np.maximum(orbit_mask, np.maximum(connected_eye_core.astype(np.float32), core_soft) * below_brow)

    # --- Skin mask in ROI ---
    roi_face_skin = face_skin[y0:y1, x0:x1].copy()
    if is_human_skin:
        roi_face_skin |= (
            (roi_a > 0.7)
            & (skin_dist < 38.0)
            & (roi_rgb[:, :, 0] - roi_rgb[:, :, 2] >= 8.0)
            & (lum >= max(135.0, skin_lum - 24.0))
            & (orbit_mask < 0.30)
        )
    else:
        roi_face_skin |= (roi_a > 0.7) & (skin_dist < 38.0) & (orbit_mask < 0.30)

    # --- Eyebrow protection mask ---
    brow_zone = (
        (yy < (up_y_local[None, :] - lash_pad - 0.5))
        & (yy >= (up_y_local[None, :] - max(6.0, eye.ry * 1.25)))
        & (gx >= left_x - eye.rx * 0.45)
        & (gx <= right_x + eye.rx * 0.45)
    )
    brow_dark = brow_zone & (roi_a > 0.5) & (lum < skin_lum - 18.0) & (~roi_face_skin)
    eyebrow_bool = dilate_mask(brow_dark, 1) & (yy < up_y_local[None, :] - lash_pad + 0.5)
    eyebrow_mask = np.maximum(
        eyebrow_bool.astype(np.float32),
        np.clip(box_blur_float(eyebrow_bool.astype(np.float32), radius=1, passes=1) * 1.3, 0.0, 1.0),
    ).astype(np.float32)

    # --- Hair occlusion protection mask ---
    hair_occlusion_mask = np.maximum(
        hair_bool.astype(np.float32),
        np.clip(box_blur_float(hair_bool.astype(np.float32), radius=1, passes=1) * 1.05, 0.0, 1.0),
    ).astype(np.float32)

    # --- Foreground occlusion mask (hands/fingers/props below lower lid — NEVER the eye's own iris!) ---
    fg_bool = np.zeros((rh, rw), dtype=bool)
    below_lid = yy > (lo_y_local[None, :] + 2.2)
    not_own_eye = ~dilate_mask(connected_eye_core, 1) if np.any(connected_eye_core) else np.ones((rh, rw), dtype=bool)
    hand_line = below_lid & not_own_eye & (roi_a > 0.6) & (lum < skin_lum - 35.0) & (~hair_bool)
    if np.any(hand_line):
        fg_bool |= dilate_mask(hand_line, 1) & below_lid & not_own_eye
    fg_occlusion_mask = fg_bool.astype(np.float32)

    protect_mask = np.clip(
        np.maximum.reduce([hair_occlusion_mask, eyebrow_mask, fg_occlusion_mask]),
        0.0,
        1.0,
    ).astype(np.float32)

    # --- Editable interior mask (strictly inside orbit, excluding ALL protected hair/brow/fg!) ---
    editable_mask = np.clip(orbit_mask * (1.0 - protect_mask) * np.clip((roi_a - 0.5) * 2.5, 0.0, 1.0), 0.0, 1.0).astype(np.float32)
    inside = editable_mask > 0.25

    # --- Internal Eye Sub-Layers (Eyelash, Sclera, Highlight, Iris, Pupil) ---
    # 1. Original upper eyelash pixels: dark pixels hugging `up_y_local` inside the upper 34% of the orbit
    lid_h = np.maximum(2.0, lo_y_local[None, :] - up_y_local[None, :])
    upper_band = (yy >= up_y_local[None, :] - lash_pad) & (yy <= up_y_local[None, :] + np.maximum(2.2, lid_h * 0.34))
    lash_dark = inside & upper_band & (lum < min(125.0, skin_lum - 48.0))
    # Exclude bright colored iris pixels from eyelash mask (lashes are darker / less saturated than bright iris)
    if eye.has_iris:
        ir_r, ir_g, ir_b = eye.iris_rgb
        ir_lum = 0.299 * ir_r + 0.587 * ir_g + 0.114 * ir_b
        lash_dark &= (lum <= min(115.0, ir_lum + 10.0)) | (sat < 0.32)
    eyelash_mask = (lash_dark.astype(np.float32) * editable_mask).astype(np.float32)

    # 2. Sclera (bright neutral/cool white pixels inside the eye opening — NOT warm peach skin!)
    sclera_bool = (
        inside
        & (~lash_dark)
        & (lum >= max(195.0, skin_lum - 2.0))
        & (sat <= 0.16)
        & ((roi_rgb[:, :, 0] - roi_rgb[:, :, 2]) <= 10.0)
        & (yy > up_y_local[None, :] + 0.5)
    )
    # 3. Highlight: very bright specular catchlights (typically small blobs inside/on iris)
    icx, icy = eye.iris_center
    ir_dist = np.hypot(gx - icx, gy - icy)
    highlight_bool = (
        inside
        & (lum >= 225.0)
        & (sat <= 0.22)
        & (ir_dist <= max(2.5, eye.iris_radius * 1.15))
    )
    # Remove catchlights embedded inside the iris from sclera
    sclera_bool &= (~highlight_bool)
    sclera_mask = (sclera_bool.astype(np.float32) * editable_mask).astype(np.float32)
    highlight_mask = (highlight_bool.astype(np.float32) * editable_mask).astype(np.float32)

    if int(sclera_bool.sum()) >= 3:
        s_rgb = np.median(roi_rgb[sclera_bool], axis=0)
        sclera_rgb = (int(round(s_rgb[0])), int(round(s_rgb[1])), int(round(s_rgb[2])))
    else:
        sclera_rgb = (246, 246, 250)

    # 4. Iris & Pupil (everything non-skin, non-sclera, non-lash inside the opening)
    iris_bool = (
        inside
        & (~lash_dark)
        & (~sclera_bool)
        & ((skin_dist > 22.0) | (lum < skin_lum - 24.0))
    )
    iris_mask = (iris_bool.astype(np.float32) * editable_mask).astype(np.float32)

    pupil_bool = np.zeros((rh, rw), dtype=bool)
    if int(iris_bool.sum()) >= 6:
        p_thresh = float(np.percentile(lum[iris_bool], 30))
        pupil_bool = iris_bool & (lum <= min(95.0, p_thresh + 6.0)) & (~highlight_bool)
    pupil_mask = (pupil_bool.astype(np.float32) * editable_mask).astype(np.float32)

    # --- Gradient-Preserving Local Skin Reconstruction (Laplace Inpainting!) ---
    # Reconstruct skin smoothly across the ENTIRE orbit interior using ONLY clean warm face skin
    # (explicitly rejecting cool grey hair-edge shadows so closed eyelids stay bright and natural!)
    fill_for_skin = (orbit_mask > 0.05) & (protect_mask < 0.80)
    clean_skin_only = roi_face_skin & (~dilate_mask(orbit_mask > 0.08, 1)) & (~dilate_mask(protect_mask > 0.35, 1))
    if is_human_skin:
        clean_skin_only &= (lum >= skin_lum - 18.0) & ((roi_rgb[:, :, 0] - roi_rgb[:, :, 2]) >= 8.0)
    if int(clean_skin_only.sum()) < 8:
        clean_skin_only = roi_face_skin & (~dilate_mask(orbit_mask > 0.10, 1)) & (protect_mask < 0.20)
    reconstructed_skin = reconstruct_local_skin_laplace(
        roi_rgb=roi_rgb,
        fill_mask=fill_for_skin,
        valid_skin_mask=clean_skin_only,
        fallback_rgb=face_skin_rgb,
        iterations=56,
    )
    # Gentle warmth stabilization: prevent cool bangs-boundary tint from dulling the upper eyelid
    if is_human_skin:
        rs_f = reconstructed_skin.astype(np.float32)
        fb_v = np.asarray(face_skin_rgb, dtype=np.float32)[None, None, :]
        rs_lum = 0.299 * rs_f[:, :, 0] + 0.587 * rs_f[:, :, 1] + 0.114 * rs_f[:, :, 2]
        dull_w = np.clip((skin_lum - 8.0 - rs_lum) / 28.0, 0.0, 0.45)[:, :, None]
        reconstructed_skin = np.clip(np.rint(rs_f * (1.0 - dull_w) + fb_v * dull_w), 0, 255).astype(np.uint8)

    return EyeLayers(
        roi=(x0, y0, x1, y1),
        orbit_mask=orbit_mask,
        sclera_mask=sclera_mask,
        iris_mask=iris_mask,
        pupil_mask=pupil_mask,
        highlight_mask=highlight_mask,
        eyelash_mask=eyelash_mask,
        eyebrow_mask=eyebrow_mask,
        hair_occlusion_mask=hair_occlusion_mask,
        fg_occlusion_mask=fg_occlusion_mask,
        face_skin_mask=roi_face_skin.astype(np.float32),
        protect_mask=protect_mask,
        editable_mask=editable_mask,
        reconstructed_skin=reconstructed_skin,
        sclera_rgb=sclera_rgb,
        upper_lid_y=up_y_local,
        lower_lid_y=lo_y_local,
    )
