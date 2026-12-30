"""
Pure-NumPy geometric, connected-component, face-skin, and hair-topology helpers
for anime & chibi eye analysis. Zero external CV dependencies required.
"""

from __future__ import annotations

from collections import deque
from typing import List, Optional, Tuple

import numpy as np


def connected_components_4(mask: np.ndarray) -> Tuple[np.ndarray, int]:
    """Fast pure-NumPy/Python 4-connected labeling on small 2D boolean masks (<= 256x256)."""
    h, w = mask.shape
    labels = np.zeros((h, w), dtype=np.int32)
    ys, xs = np.nonzero(mask)
    if len(ys) == 0:
        return labels, 0

    # Iterative BFS only over True pixels; very fast on sparse masks (~200-8000 px)
    cur_label = 0
    m = mask.astype(bool)
    for y0, x0 in zip(ys.tolist(), xs.tolist()):
        if labels[y0, x0] != 0:
            continue
        cur_label += 1
        labels[y0, x0] = cur_label
        q = deque([(y0, x0)])
        while q:
            y, x = q.popleft()
            if y > 0 and m[y - 1, x] and labels[y - 1, x] == 0:
                labels[y - 1, x] = cur_label
                q.append((y - 1, x))
            if y + 1 < h and m[y + 1, x] and labels[y + 1, x] == 0:
                labels[y + 1, x] = cur_label
                q.append((y + 1, x))
            if x > 0 and m[y, x - 1] and labels[y, x - 1] == 0:
                labels[y, x - 1] = cur_label
                q.append((y, x - 1))
            if x + 1 < w and m[y, x + 1] and labels[y, x + 1] == 0:
                labels[y, x + 1] = cur_label
                q.append((y, x + 1))
    return labels, cur_label


def dilate_mask(mask: np.ndarray, radius: int = 1) -> np.ndarray:
    """Fast separable box dilation of a boolean mask using NumPy slices."""
    if radius <= 0:
        return mask.astype(bool)
    out = mask.astype(bool).copy()
    for _ in range(radius):
        p = np.pad(out, 1, mode="constant", constant_values=False)
        out = p[1:-1, 1:-1] | p[:-2, 1:-1] | p[2:, 1:-1] | p[1:-1, :-2] | p[1:-1, 2:] | p[:-2, :-2] | p[:-2, 2:] | p[2:, :-2] | p[2:, 2:]
    return out


def erode_mask(mask: np.ndarray, radius: int = 1) -> np.ndarray:
    """Fast separable box erosion of a boolean mask."""
    if radius <= 0:
        return mask.astype(bool)
    return ~dilate_mask(~mask.astype(bool), radius)


def box_blur_float(arr: np.ndarray, radius: int = 1, passes: int = 2) -> np.ndarray:
    """Fast separable box blur on 2D float32 arrays (Gaussian approximation)."""
    if arr.size == 0 or radius <= 0 or passes <= 0:
        return arr.astype(np.float32, copy=True)
    out = arr.astype(np.float32, copy=True)
    k = 2 * radius + 1
    for _ in range(passes):
        # Horizontal
        p = np.pad(out, ((0, 0), (radius, radius)), mode="edge")
        cs = np.cumsum(np.pad(p, ((0, 0), (1, 0)), mode="constant"), axis=1)
        out = (cs[:, k:] - cs[:, :-k]) / float(k)
        # Vertical
        p = np.pad(out, ((radius, radius), (0, 0)), mode="edge")
        cs = np.cumsum(np.pad(p, ((1, 0), (0, 0)), mode="constant"), axis=0)
        out = (cs[k:, :] - cs[:-k, :]) / float(k)
    return out


def rgb_to_lum_sat(rgb: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return (luminance [0..255], saturation [0..1], chroma [0..255])."""
    r = rgb[:, :, 0]
    g = rgb[:, :, 1]
    b = rgb[:, :, 2]
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    mx = np.maximum(np.maximum(r, g), b)
    mn = np.minimum(np.minimum(r, g), b)
    chroma = mx - mn
    sat = chroma / np.maximum(mx, 1.0)
    return lum, sat, chroma


def locate_face_skin_region(
    arr: np.ndarray,
) -> Tuple[np.ndarray, Tuple[int, int, int, int], Tuple[float, float, float], bool]:
    """
    Locate the character's primary face region even under large hats, hoods, or heavy bangs.
    Returns:
      - face_skin_mask (H, W) bool: contiguous face skin (or mascot face surface)
      - face_box (fx0, fy0, fx1, fy1): tight bounding box of the detected face
      - face_skin_rgb (R, G, B): median face skin color
      - is_human_skin (bool): True if warm/pale/tan anime skin; False if mascot/colored face
    """
    h, w = arr.shape[:2]
    alpha = arr[:, :, 3]
    opaque = alpha > 160
    ys_all, xs_all = np.nonzero(opaque)
    if len(ys_all) < 64:
        return np.zeros((h, w), dtype=bool), (0, 0, w, h), (242.0, 214.0, 196.0), True

    top, bot = int(ys_all.min()), int(ys_all.max())
    left, right = int(xs_all.min()), int(xs_all.max())
    bh = max(1, bot - top + 1)
    bw = max(1, right - left + 1)

    rgb = arr[:, :, :3].astype(np.float32)
    r, g, b = rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2]
    lum, sat, chroma = rgb_to_lum_sat(rgb)

    # 1) Anime / chibi skin detector (covers pale porcelain, peach, blush, warm & tan skin,
    #    while rejecting cool silver-white hair where B >= R and pure white sclera!)
    # Notice: silver/lavender hair has B >= R - 3 or cool bluish cast; skin has R > B + 6 (or blush R > G + 4)
    warm_skin = (
        opaque
        & (r >= 150.0)
        & (g >= 105.0)
        & (b >= 80.0)
        & (r - b >= 7.0)
        & (r >= g - 4.0)
        & (g - b >= -12.0)
        & (sat <= 0.48)
        & (lum >= 135.0)
        & (lum <= 253.0)
    )
    # Exclude very saturated yellow/gold bows/hair (G close to R and B very low -> R - B > 95 & G - B > 75)
    not_gold = ~((r - b > 88.0) & (g - b > 68.0) & (sat > 0.38))
    skin_cand = warm_skin & not_gold

    # Restrict search to upper-to-middle head zone (handles tall witch hats up to 40% of sprite height!)
    zone = np.zeros((h, w), dtype=bool)
    zy0 = max(0, top + int(bh * 0.05))
    zy1 = min(h, top + int(bh * 0.72))
    zx0 = max(0, left + int(bw * 0.06))
    zx1 = min(w, right - int(bw * 0.06) + 1)
    zone[zy0:zy1, zx0:zx1] = True
    skin_cand &= zone

    # Pick best face-like connected component: prefer compact central upper-half region (avoid tiny hands/neck)
    labels, n_cc = connected_components_4(skin_cand)
    best_mask = np.zeros((h, w), dtype=bool)
    best_score = -1.0
    sub_cx = 0.5 * (left + right)

    for cid in range(1, n_cc + 1):
        comp = labels == cid
        area = int(comp.sum())
        if area < max(40, int(0.004 * bw * bh)):
            continue
        cy_pts, cx_pts = np.nonzero(comp)
        x0, x1 = int(cx_pts.min()), int(cx_pts.max())
        y0, y1 = int(cy_pts.min()), int(cy_pts.max())
        cw = x1 - x0 + 1
        ch = y1 - y0 + 1
        if cw < max(12, int(bw * 0.12)) or ch < max(10, int(bh * 0.07)):
            continue
        mx_c = float(cx_pts.mean())
        my_c = float(cy_pts.mean())
        # Prefer horizontally centered components in the UPPER head zone (avoids beige scrolls/books on chest!)
        center_pen = abs(mx_c - sub_cx) / max(1.0, bw * 0.5)
        vert_rel = (my_c - top) / float(bh)
        # Strong preference for upper-head band (0.12..0.48), softer up to 0.56 (big witch hats), heavy penalty below 0.58
        if 0.12 <= vert_rel <= 0.48:
            vert_w = 1.65
        elif vert_rel <= 0.56:
            vert_w = 1.15
        elif vert_rel <= 0.64:
            vert_w = 0.40
        else:
            vert_w = 0.10
        # Real anime skin is typically bright warm peach/porcelain (R > 222, R-G >= 10),
        # whereas parchment scrolls/wooden props are duller (R < 220, R-G < 18, lower redness).
        comp_r = float(np.median(r[comp]))
        comp_g = float(np.median(g[comp]))
        comp_b = float(np.median(b[comp]))
        warmth_w = 1.45 if (comp_r >= 225.0 and (comp_r - comp_b) >= 16.0 and (comp_r - comp_g) >= 8.0) else 0.72
        aspect = cw / float(max(1, ch))
        aspect_w = 1.0 if 0.65 <= aspect <= 2.3 else 0.55
        # Cap effective area dominance so a giant chest scroll cannot outweigh a compact chibi face
        eff_area = min(float(area), float(bw * bh) * 0.14)
        score = eff_area * vert_w * warmth_w * aspect_w * max(0.25, 1.0 - 0.65 * center_pen)
        if score > best_score:
            best_score = score
            best_mask = comp

    if best_score > 0:
        # Include immediately adjacent skin fragments separated ONLY by thin bangs (e.g. upper cheek/forehead)
        by, bx = np.nonzero(best_mask)
        fx0, fy0, fx1, fy1 = int(bx.min()), int(by.min()), int(bx.max()), int(by.max())
        med_rgb = tuple(float(np.median(rgb[best_mask, c])) for c in range(3))
        # Expand gently upward to include skin visible between bangs above the cheek
        pad_x = max(4, int((fx1 - fx0) * 0.12))
        pad_up = max(6, int((fy1 - fy0) * 0.35))
        near_box = np.zeros((h, w), dtype=bool)
        near_box[max(top, fy0 - pad_up):min(bot + 1, fy1 + 3), max(left, fx0 - pad_x):min(right + 1, fx1 + pad_x + 1)] = True
        color_dist = np.sqrt(
            (rgb[:, :, 0] - med_rgb[0]) ** 2
            + (rgb[:, :, 1] - med_rgb[1]) ** 2
            + (rgb[:, :, 2] - med_rgb[2]) ** 2
        )
        face_skin = (best_mask | (skin_cand & near_box & (color_dist < 38.0)))
        by2, bx2 = np.nonzero(face_skin)
        face_box = (int(bx2.min()), int(by2.min()), int(bx2.max()) + 1, int(by2.max()) + 1)
        med_rgb = tuple(float(np.median(rgb[face_skin, c])) for c in range(3))
        return face_skin, face_box, med_rgb, True

    # 2) Non-human / mascot fallback (orange fox, green leaf sprite, blue robot, white bunny):
    # Sample dominant non-outline color inside upper-central head zone
    head_zone = np.zeros((h, w), dtype=bool)
    hy0 = top + int(bh * 0.16)
    hy1 = top + int(bh * 0.62)
    hx0 = left + int(bw * 0.18)
    hx1 = right - int(bw * 0.18)
    head_zone[hy0:hy1, hx0:hx1] = True
    head_px = opaque & head_zone & (lum > 75.0)
    if int(head_px.sum()) >= 32:
        med_rgb = tuple(float(np.median(rgb[head_px, c])) for c in range(3))
        cd = np.sqrt(
            (rgb[:, :, 0] - med_rgb[0]) ** 2
            + (rgb[:, :, 1] - med_rgb[1]) ** 2
            + (rgb[:, :, 2] - med_rgb[2]) ** 2
        )
        face_skin = opaque & head_zone & (cd < 42.0)
        if int(face_skin.sum()) >= 32:
            by2, bx2 = np.nonzero(face_skin)
            face_box = (int(bx2.min()), int(by2.min()), int(bx2.max()) + 1, int(by2.max()) + 1)
            return face_skin, face_box, med_rgb, False

    return opaque & zone, (zx0, zy0, zx1, zy1), (240.0, 215.0, 198.0), False


def detect_hair_occlusion_map(
    arr: np.ndarray,
    face_skin: np.ndarray,
    face_box: Tuple[int, int, int, int],
    face_skin_rgb: Tuple[float, float, float],
    eye_cores_mask: Optional[np.ndarray] = None,
) -> np.ndarray:
    """
    Topologically trace hair & bangs hanging down from the crown/temples into the face box.
    Works for EVERY hair color — including silver/white bangs, dark blue bangs,
    black hair, pink hair, and shaded hair locks — because bangs are connected to hair ABOVE/BESIDE
    the face whereas eye sclera/iris are enclosed inside the eye socket!
    """
    h, w = arr.shape[:2]
    opaque = arr[:, :, 3] > 150
    rgb = arr[:, :, :3].astype(np.float32)
    lum, sat, chroma = rgb_to_lum_sat(rgb)
    fx0, fy0, fx1, fy1 = face_box
    fw = max(1, fx1 - fx0)
    fh = max(1, fy1 - fy0)

    # Seed region: opaque non-skin pixels in a collar immediately ABOVE and BESIDE the upper face
    # (bangs root zone!). Exclude pixels too far up (like hat top) so we sample actual hair colors.
    sr, sg, sb = face_skin_rgb
    skin_dist = np.sqrt((rgb[:, :, 0] - sr) ** 2 + (rgb[:, :, 1] - sg) ** 2 + (rgb[:, :, 2] - sb) ** 2)
    is_skin_like = face_skin | (
        (skin_dist < 26.0)
        & (rgb[:, :, 0] - rgb[:, :, 2] >= 6.0)
        & (lum > 140.0)
    )

    seed_band = np.zeros((h, w), dtype=bool)
    sy0 = max(0, fy0 - max(8, int(fh * 0.45)))
    sy1 = min(h, fy0 + max(3, int(fh * 0.08)))
    sx0 = max(0, fx0 - max(6, int(fw * 0.20)))
    sx1 = min(w, fx1 + max(6, int(fw * 0.20)))
    seed_band[sy0:sy1, sx0:sx1] = True
    # Also side temple strips left and right of upper face
    side_y1 = min(h, fy0 + int(fh * 0.65))
    seed_band[fy0:side_y1, max(0, fx0 - max(6, int(fw * 0.16))):max(0, fx0 + 2)] = True
    seed_band[fy0:side_y1, min(w, fx1 - 2):min(w, fx1 + max(6, int(fw * 0.16)))] = True

    seeds = opaque & seed_band & (~is_skin_like)
    if eye_cores_mask is not None:
        seeds &= (~dilate_mask(eye_cores_mask, 2))
    # Exclude very dark outer hat/linework from hair color prototype sampling, keep actual hair body
    seed_non_black = seeds & (lum > 35.0)
    if int(seed_non_black.sum()) < 16:
        seed_non_black = seeds
    if int(seed_non_black.sum()) < 8:
        return np.zeros((h, w), dtype=bool)

    # Build up to 3 color prototypes of hair (bright highlight, mid hair, shaded hair) via luminance quantiles
    seed_rgb = rgb[seed_non_black]
    seed_lum = lum[seed_non_black]
    seed_sat = sat[seed_non_black]
    q_lo, q_hi = np.percentile(seed_lum, [30, 70])
    protos: List[np.ndarray] = []
    for sub in (seed_lum <= q_lo, (seed_lum > q_lo) & (seed_lum < q_hi), seed_lum >= q_hi):
        if int(sub.sum()) >= 4:
            protos.append(np.median(seed_rgb[sub], axis=0))
    if not protos:
        protos.append(np.median(seed_rgb, axis=0))

    med_hair_lum = float(np.median(seed_lum))
    med_hair_sat = float(np.median(seed_sat))

    # Candidate hair pixels inside & around face: match any hair prototype closely AND not skin AND not eye iris core!
    face_ext = np.zeros((h, w), dtype=bool)
    ey0 = max(0, fy0 - max(10, int(fh * 0.50)))
    ey1 = min(h, fy1 + max(4, int(fh * 0.12)))
    ex0 = max(0, fx0 - max(8, int(fw * 0.25)))
    ex1 = min(w, fx1 + max(8, int(fw * 0.25)))
    face_ext[ey0:ey1, ex0:ex1] = True

    min_d = np.full((h, w), 999.0, dtype=np.float32)
    for pr in protos:
        d = np.sqrt((rgb[:, :, 0] - pr[0]) ** 2 + (rgb[:, :, 1] - pr[1]) ** 2 + (rgb[:, :, 2] - pr[2]) ** 2)
        min_d = np.minimum(min_d, d)

    # Tight color match prevents silver/white hair prototypes from leaking into purple/blue irises
    # or dark eyelashes! If hair is light/low-sat (silver/white/blonde), block darker/saturated pixels.
    max_hair_dist = 34.0 if med_hair_lum > 175.0 else 42.0
    hair_cand = opaque & face_ext & (~is_skin_like) & (min_d < max_hair_dist)
    if med_hair_lum > 170.0 and med_hair_sat < 0.22:
        # Silver / white hair: NEVER let dark lashes or saturated colored irises match as hair!
        hair_cand &= (lum > 148.0) & (sat < 0.26)
    elif med_hair_lum < 145.0:
        # Dark / colored hair (blue/black/brown): avoid swallowing bright white sclera inside eye
        hair_cand &= (lum < 218.0) | (min_d < 22.0)
    if eye_cores_mask is not None:
        # Block flood-fill from leaking into confirmed iris/sclera interior
        hair_cand &= (~eye_cores_mask)

    # First flood-fill pure hair body strictly from seeds ABOVE/BESIDE the face
    top_seeds = seeds & hair_cand
    if not np.any(top_seeds):
        return np.zeros((h, w), dtype=bool)

    hair_connected = np.zeros((h, w), dtype=bool)
    sy_i, sx_i = np.nonzero(top_seeds)
    q = deque()
    for yy, xx in zip(sy_i.tolist(), sx_i.tolist()):
        hair_connected[yy, xx] = True
        q.append((yy, xx))

    # Restrict downward propagation so bangs can't wrap underneath the chin
    max_bang_y = min(h - 1, fy0 + int(fh * 0.78))
    while q:
        y, x = q.popleft()
        for ny, nx in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
            if 0 <= ny <= max_bang_y and 0 <= nx < w and not hair_connected[ny, nx] and hair_cand[ny, nx]:
                hair_connected[ny, nx] = True
                q.append((ny, nx))

    # Protect ONLY 1px hair-strand contour flanked by hair_connected AND photometrically plausible as
    # hair outline (never hijacking a much darker eyelash or saturated iris that happens to graze light hair!).
    p_h = np.pad(hair_connected.astype(np.uint8), 1, mode="constant", constant_values=0)
    neigh_hair = (
        p_h[:-2, 1:-1] + p_h[2:, 1:-1] + p_h[1:-1, :-2] + p_h[1:-1, 2:]
        + p_h[:-2, :-2] + p_h[:-2, 2:] + p_h[2:, :-2] + p_h[2:, 2:]
    )
    hair_edge = (neigh_hair >= 2) & opaque & (~is_skin_like)
    if med_hair_lum > 165.0 and med_hair_sat < 0.24:
        # Light/silver/white hair: keep soft grey hair linework (lum > 118, low sat), NOT dark lashes or colored iris!
        hair_edge &= (lum > 118.0) & (sat < 0.28)
    if eye_cores_mask is not None:
        hair_edge &= (~eye_cores_mask)

    return hair_connected | hair_edge
