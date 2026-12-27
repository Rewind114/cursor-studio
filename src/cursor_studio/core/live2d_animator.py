"""
Universal Live2D-style 2D mesh deformer, multi-eye-color blink synthesizer,
and modular 2x-supersampled particle overlay engine.
"""

from __future__ import annotations

import math
from collections import deque
from typing import Dict, List, Optional, Tuple
import numpy as np
from PIL import Image, ImageDraw

from cursor_studio.core.palette import hex_to_rgba
from cursor_studio.core.motion import MotionRig, PARTICLE_LABELS, motion_settings

# Authoritative rendering algorithm version shared across animation preview,
# animation cache, Gate 4 revision fingerprints, packaging cache, and verifier.
# Bump ONLY when rendered frames actually change (never bind blindly to package version).
ANIMATION_ENGINE_VERSION = "v5"
EYE_DETECTOR_VERSION = "v4"


def _detect_eyes_face_enclosed(
    arr: np.ndarray,
    bx0: int,
    by0: int,
    bw: int,
    bh: int,
    eye_hint_rgb: Optional[List[int]] = None,
) -> List[Tuple[float, float, float, float]]:
    """
    Pass 1: Isolate the contiguous bright/warm face interior first so dark-brown/black irises
    NEVER merge into dark bangs, hair, or collars, and require cheek skin directly beneath
    each candidate eye to reject eyebrows and mouths.
    """
    fx0 = bx0 + int(bw * 0.20)
    fx1 = bx0 + int(bw * 0.80)
    fy0 = by0 + int(bh * 0.24)
    fy1 = by0 + int(bh * 0.64)
    if fx1 <= fx0 + 14 or fy1 <= fy0 + 14:
        return []

    sub = arr[fy0:fy1, fx0:fx1]
    r, g, b, a = sub[:, :, 0], sub[:, :, 1], sub[:, :, 2], sub[:, :, 3]
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    mx = np.maximum(np.maximum(r, g), b)
    mn = np.minimum(np.minimum(r, g), b)
    sat = (mx - mn) / np.maximum(mx, 1.0)

    skin = (a > 200) & (lum > 168.0) & (sat < 0.45) & (r >= b - 14.0)
    H, W = skin.shape
    vis = np.zeros((H, W), dtype=bool)
    best_comp: List[Tuple[int, int]] = []
    for y in range(H):
        for x in range(W):
            if skin[y, x] and not vis[y, x]:
                q = deque([(y, x)])
                vis[y, x] = True
                pts = []
                while q:
                    cy, cx = q.popleft()
                    pts.append((cy, cx))
                    for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
                        if 0 <= ny < H and 0 <= nx < W and skin[ny, nx] and not vis[ny, nx]:
                            vis[ny, nx] = True
                            q.append((ny, nx))
                if len(pts) > len(best_comp):
                    best_comp = pts

    if len(best_comp) < max(180, int(bw * bh * 0.035)):
        return []

    ys = [p[0] for p in best_comp]
    xs = [p[1] for p in best_comp]
    sy0, sy1, sx0, sx1 = min(ys), max(ys), min(xs), max(xs)
    fh = max(1, sy1 - sy0 + 1)
    fw = max(1, sx1 - sx0 + 1)

    face_mask = np.zeros((H, W), dtype=bool)
    row_min = np.full(H, W, dtype=int)
    row_max = np.full(H, -1, dtype=int)
    col_max = np.full(W, -1, dtype=int)
    for py, px in best_comp:
        face_mask[py, px] = True
        if px < row_min[py]:
            row_min[py] = px
        if px > row_max[py]:
            row_max[py] = px
        if py > col_max[px]:
            col_max[px] = py

    yy, xx = np.mgrid[0:H, 0:W]
    in_face = (
        (xx >= row_min[:, None])
        & (xx <= row_max[:, None])
        & (yy <= col_max[None, :])
        & (yy >= sy0 + int(fh * 0.06))
        & (yy <= sy0 + int(fh * 0.80))
    )
    skin_lum = float(np.median(lum[face_mask]))
    dark_thresh = min(160.0, skin_lum - 38.0)
    cool_iris = (b-r > 17) & (b-g > 5) & (lum < skin_lum-10)
    cand = in_face & (~face_mask) & (a > 200) & ((lum < dark_thresh) | (sat > 0.36) | cool_iris)

    vis2 = np.zeros((H, W), dtype=bool)
    blobs = []
    min_dim = max(5, int(fw * 0.08))
    max_dim = max(18, int(fw * 0.42))
    for y in range(H):
        for x in range(W):
            if cand[y, x] and not vis2[y, x]:
                q = deque([(y, x)])
                vis2[y, x] = True
                pxs, pys = [], []
                while q:
                    cy, cx = q.popleft()
                    pxs.append(cx)
                    pys.append(cy)
                    for ny in (cy - 1, cy, cy + 1):
                        if 0 <= ny < H:
                            for nx in (cx - 1, cx, cx + 1):
                                if 0 <= nx < W and cand[ny, nx] and not vis2[ny, nx]:
                                    vis2[ny, nx] = True
                                    q.append((ny, nx))
                area = len(pxs)
                if area < 18:
                    continue
                wb = max(pxs) - min(pxs) + 1
                hb = max(pys) - min(pys) + 1
                if not (min_dim <= wb <= max_dim and min_dim <= hb <= max_dim):
                    continue
                aspect = wb / float(max(1, hb))
                if not (0.50 <= aspect <= 2.25):
                    continue
                cx_m = int(round((min(pxs) + max(pxs)) * 0.5))
                y_below = min(H - 1, max(pys) + 2)
                below_patch = face_mask[max(0, y_below - 1) : min(H, y_below + 5), max(0, cx_m - 4) : min(W, cx_m + 5)]
                below_skin = float(np.mean(below_patch)) if below_patch.size else 0.0
                if below_skin < 0.45:
                    continue

                hint_bonus = 1.0
                if eye_hint_rgb and len(eye_hint_rgb) == 3:
                    hr, hg, hb_c = float(eye_hint_rgb[0]), float(eye_hint_rgb[1]), float(eye_hint_rgb[2])
                    br = r[pys, pxs]
                    bg = g[pys, pxs]
                    bb = b[pys, pxs]
                    d_h = float(np.min(np.sqrt((br - hr) ** 2 + (bg - hg) ** 2 + (bb - hb_c) ** 2)))
                    if d_h < 85.0:
                        hint_bonus = 1.25

                cx_abs = fx0 + (min(pxs) + max(pxs)) * 0.5
                cy_abs = fy0 + (min(pys) + max(pys)) * 0.5
                rx = max(wb * 0.5, fw * 0.09)
                ry = max(hb * 0.5, fh * 0.075)
                blobs.append((area * hint_bonus, area, cx_abs, cy_abs, rx, ry, wb, hb))

    face_cx = fx0 + (sx0 + sx1) * 0.5
    best_pair = None
    best_score = -1.0
    for i in range(len(blobs)):
        for j in range(i + 1, len(blobs)):
            b1, b2 = blobs[i], blobs[j]
            dx = abs(b1[2] - b2[2])
            dy = abs(b1[3] - b2[3])
            if not (fw * 0.30 <= dx <= fw * 0.85):
                continue
            if dy > fh * 0.22:
                continue
            size_sim = min(b1[1], b2[1]) / float(max(b1[1], b2[1]))
            h_sim = min(b1[7], b2[7]) / float(max(b1[7], b2[7]))
            w_sim = min(b1[6], b2[6]) / float(max(b1[6], b2[6]))
            if size_sim < 0.42 or h_sim < 0.45 or w_sim < 0.45:
                continue
            mid_x = (b1[2] + b2[2]) * 0.5
            center_pen = abs(mid_x - face_cx) / float(fw)
            if center_pen > 0.30:
                continue
            score = (b1[0] + b2[0]) * size_sim * (0.5 + 0.5 * h_sim) * max(0.25, 1.0 - center_pen * 1.6)
            if score > best_score:
                best_score = score
                best_pair = sorted([b1, b2], key=lambda t: t[2])

    if not best_pair:
        return []
    # Clamp asymmetric vertical radius spikes (e.g. a stray eyelash tip touching one side)
    e0, e1 = best_pair[0], best_pair[1]
    ry0 = min(e0[5], e1[5] * 1.35)
    ry1 = min(e1[5], e0[5] * 1.35)
    return [(e0[2], e0[3], e0[4], ry0), (e1[2], e1[3], e1[4], ry1)]


def _small_eye_pair(arr, bx, by, bw, bh):
    """Look for light irises below dark lashes, with bright cheeks and a nose bridge.

    A connected-component pass can merge pale eyes with hair. Score paired
    windows at head scale instead, allowing mild head roll and off-center faces.
    """
    if bh < 90:
        return []
    x0, y0 = bx + int(.14*bw), by + int(.17*bh)
    roi = arr[y0:by+int(.55*bh), x0:bx+int(.86*bw)]
    r, g, b, alpha = roi.transpose(2, 0, 1)
    opaque = alpha > 200
    lum = .299*r + .587*g + .114*b
    skin = opaque & (lum > 185) & (r >= b-10) & (r >= g-6)
    lash = opaque & (lum < 111)
    iris = opaque & (lum < 210) & (lum > 55) & (np.ptp(roi[:,:,:3], axis=2) > 23)
    scale = bh/235

    def mean(mask, half_x, half_y, offset):
        w, h = max(1,round(half_x*scale)), max(1,round(half_y*scale))
        integral = np.pad(mask, ((h+1,h),(w+1,w))).cumsum(0).cumsum(1)
        span = integral[2*h+1:] - integral[:-2*h-1]
        values = (span[:,2*w+1:] - span[:,:-2*w-1])/((2*w+1)*(2*h+1))
        shift = round(offset*scale)
        result = np.roll(values, -shift, axis=0)
        if shift > 0:
            result[-shift:] = 0
        elif shift < 0:
            result[:-shift] = 0
        return result

    upper = mean(lash, 5, 2, -4)
    lower = mean(skin, 6, 3, 9)
    center = mean(iris, 4, 3, 0)
    bridge = mean(skin, 4, 4, 4)
    scores = .35*upper + .35*lower + .30*center
    ok = (upper > .19) & (lower > .44) & (center > .17)
    yy, xx = np.nonzero(ok & (scores > .48))
    # Bound work even for dense patterned clothing.
    top = np.argsort(scores[yy,xx])[-384:]
    x, y = xx[top], yy[top]
    dx = (x[None,:] - x[:,None])/scale
    dy = abs(y[None,:] - y[:,None])/scale
    i,j = np.nonzero((dx >= 21) & (dx <= 42) & (dy < dx*.34))
    if not len(i):
        return []
    nose = bridge[(y[i]+y[j])//2, (x[i]+x[j])//2]
    confidence = scores[y[i],x[i]] + scores[y[j],x[j]] + .48*nose - .01*dy[i,j]
    confidence[nose < .53] = 0
    best = confidence.argmax()
    if confidence[best] < 1.66:
        return []
    radius = float(.28*dx[i[best],j[best]]*scale)
    return [(float(x0+x[k]), float(y0+y[k]), radius, radius*.86) for k in (i[best], j[best])]


def _credible_pair(pair, arr, bounds):
    """Reject unilateral accessories, thin closed lids and separated silhouettes."""
    if len(pair) != 2:
        return False
    l, t, r, b = bounds
    (x0,y0,rx0,ry0), (x1,y1,rx1,ry1) = pair
    if x1-x0 < 1.75*max(rx0,rx1) or abs(y0-y1) > .42*(x1-x0):
        return False
    if not l+.15*(r-l) < x0 < x1 < r-.15*(r-l):
        return False
    yy = np.linspace(y0,y1,11).round().astype(int)
    xx = np.linspace(x0,x1,11).round().astype(int)
    if np.mean(arr[yy,xx,3] > 155) < .82:
        return False
    signatures = []
    for x,y,rx,ry in pair:
        patch = arr[max(0,int(y-ry)):int(y+ry)+1,max(0,int(x-rx)):int(x+rx)+1]
        if patch.size == 0 or np.mean(patch[:,:,3]>180) < .72:
            return False
        # A thin dark stroke on a flat cheek is more likely a closed lid.
        lum = patch[:,:,:3].mean(axis=-1)
        if (lum.min() < 155 and lum.max() > 150 and (lum < lum.max()-48).mean() < .28
                and np.ptp(patch[:,:,:3],axis=-1).max() < 65):
            return False
        signatures.append(np.median(patch[:,:,:3],axis=(0,1)))
    return bool(np.linalg.norm(signatures[0]-signatures[1]) < 145)


def detect_eyes_universal(
    sprite: Image.Image,
    eye_hint_rgb: Optional[List[int]] = None,
) -> List[Tuple[float, float, float, float]]:
    """
    Detect a symmetric pair of open anime/mascot eyes inside the upper-middle face ROI.
    Pass 1 isolates the bright/warm face interior to robustly detect dark-brown/black/vivid
    irises without merging into dark hair; Pass 2 falls back to a general contrast/chromatic
    detector for colored-skin or dark-furred mascots with strict symmetry guards.
    """
    arr = np.array(sprite.convert("RGBA")).astype(np.float32)
    bbox = sprite.getbbox()
    if not bbox:
        return []
    bx0, by0, bx1, by1 = bbox
    bw, bh = max(1, bx1 - bx0), max(1, by1 - by0)

    # Pass 1: Face-enclosed skin/bright-face interior detection
    face_eyes = _detect_eyes_face_enclosed(arr, bx0, by0, bw, bh, eye_hint_rgb=eye_hint_rgb)
    if _credible_pair(face_eyes, arr, bbox):
        return face_eyes

    small = _small_eye_pair(arr, bx0, by0, bw, bh)
    if _credible_pair(small, arr, bbox):
        return small

    # Pass 2: General dark/chromatic fallback (for colored/dark-skinned/furred mascots)
    fx0 = bx0 + int(bw * 0.24)
    fx1 = bx0 + int(bw * 0.76)
    fy0 = by0 + int(bh * 0.26)
    fy1 = by0 + int(bh * 0.56)
    if fx1 <= fx0 + 10 or fy1 <= fy0 + 10:
        return []

    sub = arr[fy0:fy1, fx0:fx1]
    r, g, b, a = sub[:, :, 0], sub[:, :, 1], sub[:, :, 2], sub[:, :, 3]
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    mx = np.maximum(np.maximum(r, g), b)
    mn = np.minimum(np.minimum(r, g), b)
    sat = (mx - mn) / np.maximum(mx, 1.0)

    # Flat cel-shading can leave a complete pale iris without a dark rim,
    # or a saturated robotic face that merges with the iris in a chroma mask.
    # Use local color contrast only where the surrounding face is nearly uniform.
    pixels = sub[a > 200, :3]
    local_face = np.median(pixels, axis=0) if len(pixels) else None
    cand = (a > 200) & ((lum < 115.0) | (sat > 0.36))
    if local_face is not None:
        contrast = np.linalg.norm(sub[:,:,:3]-local_face,axis=2)
        if np.mean((a > 200) & (contrast < 18)) > .52:
            cand = (a > 200) & (contrast > 47) & (lum < 233)

    if eye_hint_rgb and len(eye_hint_rgb) == 3:
        hr, hg, hb = float(eye_hint_rgb[0]), float(eye_hint_rgb[1]), float(eye_hint_rgb[2])
        hint_lum = 0.299 * hr + 0.587 * hg + 0.114 * hb
        # Only narrow by eye_hint_rgb when hint is chromatic/distinct; avoid merging dark hair
        if hint_lum >= 90.0 or (max(hr, hg, hb) - min(hr, hg, hb)) >= 45.0:
            d_hint = np.sqrt((r - hr) ** 2 + (g - hg) ** 2 + (b - hb) ** 2)
            hint_mask = (a > 200) & (d_hint < 85.0) & (lum < 190.0)
            if np.sum(hint_mask) >= 35:
                cand = hint_mask | ((a > 200) & (lum < 65.0))

    H, W = cand.shape
    vis = np.zeros((H, W), dtype=bool)
    blobs = []
    min_dim = max(6, int(bw * 0.04))
    max_dim = max(18, int(bw * 0.20))

    for y in range(H):
        for x in range(W):
            if cand[y, x] and not vis[y, x]:
                q = deque([(y, x)])
                vis[y, x] = True
                xs, ys = [], []
                while q:
                    cy, cx = q.popleft()
                    xs.append(cx)
                    ys.append(cy)
                    for ny in (cy - 1, cy, cy + 1):
                        if 0 <= ny < H:
                            for nx in (cx - 1, cx, cx + 1):
                                if 0 <= nx < W and cand[ny, nx] and not vis[ny, nx]:
                                    vis[ny, nx] = True
                                    q.append((ny, nx))
                area = len(xs)
                if area < 20:
                    continue
                wb = max(xs) - min(xs) + 1
                hb = max(ys) - min(ys) + 1
                cx_abs = fx0 + (min(xs) + max(xs)) * 0.5
                cy_abs = fy0 + (min(ys) + max(ys)) * 0.5
                if (min_dim <= wb <= max_dim) and (min_dim <= hb <= max_dim):
                    aspect = wb / float(max(1, hb))
                    if 0.50 <= aspect <= 2.1:
                        blobs.append((area, cx_abs, cy_abs, max(wb * 0.5, bw * 0.038), max(hb * 0.5, bh * 0.032), wb, hb))

    best_pair = None
    best_score = -1.0
    for i in range(len(blobs)):
        for j in range(i + 1, len(blobs)):
            b1, b2 = blobs[i], blobs[j]
            dx = abs(b1[1] - b2[1])
            dy = abs(b1[2] - b2[2])
            if not (bw * 0.14 <= dx <= bw * 0.45):
                continue
            if dy > bh * 0.085:
                continue
            size_sim = min(b1[0], b2[0]) / float(max(b1[0], b2[0]))
            w_sim = min(b1[5], b2[5]) / float(max(b1[5], b2[5]))
            h_sim = min(b1[6], b2[6]) / float(max(b1[6], b2[6]))
            if size_sim < 0.42 or w_sim < 0.50 or h_sim < 0.50:
                continue
            mid_x = (b1[1] + b2[1]) * 0.5
            center_pen = abs(mid_x - (bx0 + bx1) * 0.5) / float(bw)
            if center_pen > 0.25:
                continue
            score = (b1[0] + b2[0]) * size_sim * (0.5 + 0.5 * h_sim) * max(0.2, 1.0 - center_pen * 1.5)
            if score > best_score:
                best_score = score
                best_pair = sorted([b1, b2], key=lambda t: t[1])

    if not best_pair:
        return []
    pair = [(e[1], e[2], e[3], e[4]) for e in best_pair]
    return pair if _credible_pair(pair, arr, bbox) else []


def composite_blink_reference(
    base: Image.Image,
    blink_sprite: Image.Image,
    eyes: Optional[List[Tuple[float, float, float, float]]] = None,
    min_iou: float = 0.80,
) -> Optional[Image.Image]:
    """
    Composite ONLY the smooth-feathered eye region from an aligned hand-drawn blink reference
    (e.g. `raw/blink_Normal.png` sliced from sheet3 slot 6) onto `base`.
    Verifies high silhouette overlap (`alpha IoU >= min_iou`) so a reworked/mismatched sprite
    never causes body jitter or prop flicker.
    """
    b_arr = np.array(base.convert("RGBA"), dtype=np.float32)
    s_arr = np.array(blink_sprite.convert("RGBA").resize(base.size, Image.Resampling.LANCZOS), dtype=np.float32)
    a1 = b_arr[:, :, 3] > 64
    a2 = s_arr[:, :, 3] > 64
    union = int(np.sum(a1 | a2))
    if union <= 0:
        return None
    iou = float(np.sum(a1 & a2)) / float(union)
    if iou < min_iou:
        return None

    H, W = b_arr.shape[:2]
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    mask = np.zeros((H, W), dtype=np.float32)
    if eyes and len(eyes) >= 2:
        for ex, ey, rx, ry in eyes[:2]:
            erx = max(rx * 1.85, W * 0.055)
            ery = max(ry * 1.95, H * 0.048)
            d2 = ((xx - ex) / erx) ** 2 + ((yy - ey) / ery) ** 2
            mask = np.maximum(mask, np.clip((1.18 - d2) / 0.35, 0.0, 1.0))
    else:
        bbox = base.getbbox()
        if not bbox:
            return None
        bx0, by0, bx1, by1 = bbox
        bw, bh = max(1, bx1 - bx0), max(1, by1 - by0)
        cx = bx0 + bw * 0.50
        cy = by0 + bh * 0.43
        erx = max(1.0, bw * 0.24)
        ery = max(1.0, bh * 0.095)
        d2 = ((xx - cx) / erx) ** 2 + ((yy - cy) / ery) ** 2
        mask = np.clip((1.15 - d2) / 0.32, 0.0, 1.0)

    mask = mask * (b_arr[:, :, 3] > 180) * (s_arr[:, :, 3] > 180)
    if float(np.sum(mask > 0.5)) < 25:
        return None
    m3 = mask[:, :, None]
    out = b_arr.copy()
    out[:, :, :3] = b_arr[:, :, :3] * (1.0 - m3) + s_arr[:, :, :3] * m3
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8))


def apply_eye_blink(
    sprite: Image.Image,
    eyes: List[Tuple[float, float, float, float]],
    blink_amount: float,
    outline_rgba: Tuple[int, int, int, int] = (29, 32, 56, 255),
    smile_curve: float = 1.0,
    wink: bool = False,
    wink_right: bool = False,
) -> Image.Image:
    if blink_amount <= 0.02 or len(eyes) < 2:
        return sprite

    arr = np.array(sprite.convert("RGBA"), dtype=np.float32)
    H, W = arr.shape[:2]
    out = arr.copy()
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    e1, e2 = eyes[0], eyes[1]
    face_ang = math.atan2(e2[1] - e1[1], e2[0] - e1[0])

    for ex, ey, rx, ry in (eyes[1:] if wink_right else eyes[:1] if wink else eyes):
        sy = min(H - 2, int(round(ey + ry + 5.0)))
        sx = int(round(ex))
        patch = arr[max(0, sy - 3) : min(H, sy + 4), max(0, sx - 5) : min(W, sx + 6)]
        bright = patch[(patch[:, :, 3] > 200) & (0.299 * patch[:, :, 0] + 0.587 * patch[:, :, 1] + 0.114 * patch[:, :, 2] > 160)]
        opaque = patch[patch[:,:,3] > 180]
        if len(opaque) < 3:
            continue
        skin_rgb = np.median((bright if len(bright) >= len(opaque)/2 else opaque)[:,:3], axis=0)

        ca, sa = math.cos(-face_ang), math.sin(-face_ang)
        lx = (xx - ex) * ca - (yy - ey) * sa
        ly = (xx - ex) * sa + (yy - ey) * ca - 1.0
        erx, ery = rx * 1.38, ry * 1.46
        ell = (lx / max(1.0, erx)) ** 2 + (ly / max(1.0, ery)) ** 2

        if blink_amount < 0.85:
            lid_y = -ery + (2.0 * ery) * (blink_amount * 0.94)
            mask = np.clip((1.15 - ell) / 0.25, 0.0, 1.0) * np.clip((lid_y - ly) / 2.4, 0.0, 1.0)
        else:
            mask = np.clip((1.20 - ell) / 0.25, 0.0, 1.0)

        mask = mask * (out[:, :, 3] > 180)
        m3 = mask[:, :, None]
        out[:, :, :3] = out[:, :, :3] * (1.0 - m3) + skin_rgb.reshape(1, 1, 3) * m3

    res = Image.fromarray(np.clip(out, 0, 255).astype(np.uint8))

    # Draw 2x supersampled tapered curved eyelash arcs
    ov2 = Image.new("RGBA", (W * 2, H * 2), (0, 0, 0, 0))
    d2 = ImageDraw.Draw(ov2)
    ca, sa = math.cos(face_ang), math.sin(face_ang)
    sc_w = W / 256.0
    for ex, ey, rx, ry in (eyes[1:] if wink_right else eyes[:1] if wink else eyes):
        lash_y = -ry * 0.62 + ry * 0.95 * blink_amount
        hw = rx * 1.18
        arch = min(.63*ry, (2.4 + 2.6 * blink_amount)*sc_w) * smile_curve
        pts = []
        for k in range(15):
            u = -1.0 + 2.0 * k / 14.0
            lx = u * hw
            ly = lash_y - arch * (1.0 - u * u)
            pts.append(((ex + lx * ca - ly * sa) * 2.0, (ey + lx * sa + ly * ca) * 2.0))
        for k in range(len(pts) - 1):
            um = -1.0 + 2.0 * (k + 0.5) / 14.0
            tw = max(2, int(round((2.6 + 3.0 * (1.0 - um * um)) * sc_w)))
            d2.line([pts[k], pts[k + 1]], fill=(outline_rgba[0], outline_rgba[1], outline_rgba[2], 245), width=tw)

    res.alpha_composite(ov2.resize((W, H), Image.Resampling.LANCZOS), (0, 0))
    res.putalpha(sprite.convert("RGBA").getchannel("A"))
    return res


def warp_rgba_premul(img: Image.Image, src_x: np.ndarray, src_y: np.ndarray) -> Image.Image:
    """Premultiplied-alpha vectorized bilinear inverse warp (zero edge halo)."""
    arr = np.array(img.convert("RGBA"), dtype=np.float32)
    H, W = arr.shape[:2]
    a = arr[:, :, 3:4] / 255.0
    pm = np.concatenate([arr[:, :, :3] * a, arr[:, :, 3:4]], axis=-1)

    x0 = np.floor(src_x).astype(np.int32)
    y0 = np.floor(src_y).astype(np.int32)
    wx = (src_x - x0.astype(np.float32))[:, :, None]
    wy = (src_y - y0.astype(np.float32))[:, :, None]

    def sample(xi, yi):
        valid = (xi >= 0) & (xi < W) & (yi >= 0) & (yi < H)
        return pm[np.clip(yi, 0, H - 1), np.clip(xi, 0, W - 1)] * valid[:, :, None]

    out_pm = (
        sample(x0, y0) * (1.0 - wx) * (1.0 - wy)
        + sample(x0 + 1, y0) * wx * (1.0 - wy)
        + sample(x0, y0 + 1) * (1.0 - wx) * wy
        + sample(x0 + 1, y0 + 1) * wx * wy
    )
    out_a = out_pm[:, :, 3:4]
    out_rgb = np.where(out_a > 0.5, out_pm[:, :, :3] * (255.0 / np.maximum(out_a, 1e-4)), 0.0)
    out = np.rint(np.clip(np.concatenate([out_rgb, out_a], axis=-1), 0, 255)).astype(np.uint8)
    return Image.fromarray(out)


def _draw_sparkle(d: ImageDraw.ImageDraw, cx: float, cy: float, r: float, color_rgba):
    if r < 1.2 or color_rgba[3] < 12:
        return
    ir = r * 0.28
    pts = [(cx, cy - r), (cx + ir, cy - ir), (cx + r, cy), (cx + ir, cy + ir), (cx, cy + r), (cx - ir, cy + ir), (cx - r, cy), (cx - ir, cy - ir)]
    d.polygon(pts, fill=color_rgba)


def _comic_symbol(d, kind, x, y, r, outline, accent):
    """Font-independent paths in a two-unit square."""
    def stroke(points, color, weight=.24):
        pts = [(x+r*u, y+r*v) for u, v in points]
        for size, ink in ((weight+.19, outline), (weight, color)):
            width = max(1, round(r*size))
            d.line(pts, fill=ink, width=width, joint="curve")
            for px, py in pts:
                h = width*.5
                d.ellipse((px-h, py-h, px+h, py+h), fill=ink)

    if kind in ("question", "exclaim"):
        curve = [(-.52,-.49),(-.32,-.8),(.18,-.83),(.5,-.6),(.5,-.22),(0,.12),(0,.25)]
        stroke(curve if kind == "question" else [(0,-.85),(0,.21)], accent, .33)
        stroke([(0,.82)], accent, .35)
    elif kind == "sleep":
        for u, v, s in [(-.63,.51,.21),(-.1,.01,.31),(.57,-.61,.36)]:
            stroke([(u+i*s,v+j*s) for i,j in [(-1,-1),(1,-1),(-1,1),(1,1)]], accent, .14)
    elif kind == "note":
        stroke([(-.18,.55),(-.18,-.85),(.57,-.36)], accent, .29)
        stroke([(-.49,.62),(-.33,.55)], accent, .6)
    elif kind == "heart":
        pts = [(x+r*math.sin(t)**3, y-r*(13*math.cos(t)-5*math.cos(2*t)
               -2*math.cos(3*t)-math.cos(4*t))/18) for t in np.linspace(0, math.tau, 48)]
        d.polygon(pts, fill="#FF6584", outline=outline, width=max(1,int(.12*r)))
    else:
        blue = (102,205,255,255)
        stroke([(0,-.7),(0,.1)], blue, .32)
        stroke([(0,.12),(0,.34)], blue, .86)
        stroke([(-.13,.17)], "white", .18)


def _accent_animation(d, kind, box, size, t, ink, accent, eyes):
    """Local vector decorations, supersampled and independent of system fonts."""
    x0,y0,x1,y1 = box
    width, height = x1-x0, y1-y0
    cx = (x0+x1)/2
    r = min(.083*height, .11*width, .083*size)
    phase = math.tau*t
    px = min(size-1.4*r, x1-.04*width)
    py = max(1.35*r, y0+.15*height-.034*height*math.sin(phase))
    stroke = max(1, round(.18*r))

    def disk(x,y,sz,fill,outline=None):
        d.ellipse((x-sz,y-sz,x+sz,y+sz), fill=fill, outline=outline, width=stroke)

    if kind == "anger":
        for sign in (-1,1):
            for side in (-1,1):
                k = r*(1+.14*math.sin(phase*2))
                ridge = [(px+side*.07*k, py+sign*k),(px+side*.24*k,py+sign*.24*k),
                         (px+side*k,py+sign*.07*k)]
                d.line(ridge, ink, stroke*2, joint="curve")
                d.line(ridge, "#ff6849", stroke, joint="curve")
    elif kind == "idea":
        disk(px,py-.2*r,.73*r,"#ffdc52",ink)
        d.line([(px-.38*r,py+.6*r),(px+.38*r,py+.6*r)],ink,stroke*2)
        d.line([(px-.2*r,py+.92*r),(px+.2*r,py+.92*r)],ink,stroke)
        for a in np.linspace(math.pi,math.tau,5):
            scale = 1.2+.17*math.cos(phase)
            d.line([(px+r*math.cos(a)*k,py-.18*r+r*math.sin(a)*k)
                    for k in (.9,scale)],accent,stroke)
    elif kind == "dizzy":
        cy = max(.8*r,y0+.045*height)
        d.ellipse((cx-.35*width,cy-.43*r,cx+.35*width,cy+.43*r),outline=ink,width=max(1,stroke//2))
        for offset in (0,2.094,4.189):
            a = phase+offset
            _draw_sparkle(d,cx+.35*width*math.cos(a),cy+.43*r*math.sin(a),
                          r*(.5+.19*math.sin(a)),accent)
    elif kind == "blush":
        for i,(ex,ey,rx,ry) in enumerate(eyes):
            x,y = 2*ex+(1 if i else -1)*rx, 2*ey+ry*3.3
            for j in (-1,0,1):
                a = int(155+66*math.sin(phase))
                d.line([(x+rx*j*.65,y),(x+rx*(j*.65+.4),y-ry*.64)],(249,89,118,a),max(1,round(.26*rx)))
    elif kind in ("speed","alarm"):
        for j in range(3):
            if kind == "alarm":
                start = (px+(j-1)*r*.3,py)
                end = (px+(j-1)*r,py-r*(1+.23*math.sin(phase*2+j)))
            else:
                x = max(1.45*r,x0+.07*width)+.34*r*math.sin(phase+j)
                y = y0+.6*height+j*.53*r
                start,end = (x-r,y),(x+r*(1-.22*j),y)
            d.line([start,end],ink,stroke*2)
            d.line([start,end],accent,stroke)
    else:
        for i in range(5):
            p = (t + .2*i)%1
            side = 1 if i%2 else -1
            x = cx+side*width*(.45+.047*math.sin(math.tau*p+i))
            y = y0+height*(.2+.61*(1-p if kind=="bubbles" else p))
            opacity = round(248*math.sin(math.pi*p))
            sr = r*(.32+.19*math.sin(math.pi*p))
            x = min(size-sr,max(sr,x))
            if kind == "bubbles":
                disk(x,y,sr,(112,205,255,opacity//2),(75,154,240,opacity))
                disk(x-.22*sr,y-.27*sr,.17*sr,(255,255,255,opacity))
                continue
            angle = math.tau*p+i
            u,v = math.cos(angle)*sr, math.sin(angle)*sr
            color = {"petals": (250,143,178), "leaves": (91,203,106),
                     "confetti": (accent[:3],(69,195,240),(245,115,128))[i%3]}[kind]
            if kind=="confetti":
                d.line([(x-u,y-v),(x+u,y+v)],(*color,opacity),stroke)
            else:
                points = [(x+u,y+v),(x-.66*v,y+.66*u),(x-u,y-v),(x+.66*v,y-.66*u)]
                d.polygon(points,fill=(*color,opacity),outline=(*ink[:3],opacity))
                if kind=="leaves":
                    d.line([points[0],points[2]],(*ink[:3],opacity),max(1,stroke//3))
                else:
                    disk(x+.3*u,y+.3*v,.47*sr,(*color,opacity))


def render_particles(
    particle_type: str,
    canvas_size: int,
    bbox: Tuple[int, int, int, int],
    t: float,
    palette: Dict[str, object],
    eyes=(),
) -> Image.Image:
    """Modular 2x-supersampled themed vector particle overlays positioned relative to character bbox."""
    if not particle_type or particle_type == "none":
        return Image.new("RGBA", (canvas_size, canvas_size), (0, 0, 0, 0))

    S = canvas_size * 2
    ov2 = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov2)
    bx0, by0, bx1, by1 = [v * 2.0 for v in bbox]
    bw, bh = max(20.0, bx1 - bx0), max(20.0, by1 - by0)
    cx, cy = (bx0 + bx1) * 0.5, (by0 + by1) * 0.5

    accent = hex_to_rgba(str(palette.get("accent", "#E0B24C")))
    hi = hex_to_rgba(str(palette.get("highlight", "#FFFBF0")))
    outline = hex_to_rgba(str(palette.get("outline", "#1D2038")))

    if particle_type in PARTICLE_LABELS:
        _accent_animation(d, particle_type, (bx0,by0,bx1,by1), S, t, outline, accent, eyes)
    elif particle_type == "tears":
        for ex, ey, rx, ry in eyes:
            r = min(rx, ry)*.9
            _comic_symbol(d, particle_type, 2*ex, 2*(ey+ry)+r*(1.4-.65*math.cos(math.tau*t)), r, outline, accent)
    elif particle_type in ("question", "exclaim", "note", "heart", "sleep", "sweat"):
        wave = math.sin(math.tau*t)
        r = min(bh, bw*1.25)*(.092 + .009*wave)
        x = min(S-1.3*r, bx1-.04*bw)
        y = max(1.3*r, by0+bh*(.14-.046*wave))
        _comic_symbol(d, particle_type, x, y, r, outline, accent)
    elif particle_type == "sparkle":
        spots = [(bx0 + bw * 0.14, by0 + bh * 0.34, 0.0, 0.045), (bx1 - bw * 0.12, by0 + bh * 0.26, 0.42, 0.038), (bx0 + bw * 0.24, by0 + bh * 0.18, 0.75, 0.032)]
        for sx, sy, po, r_rel in spots:
            p = (t + po) % 1.0
            a = int(235 * math.sin(math.pi * p))
            r = bw * r_rel * (0.4 + 0.7 * math.sin(math.pi * p))
            _draw_sparkle(d, sx + bw * 0.02 * math.sin(p * 4), sy - bh * 0.09 * p, r, (accent[0], accent[1], accent[2], a))

    elif particle_type == "steam":
        for ox_r, po in [(-0.08, 0.0), (0.04, 0.45), (0.12, 0.78)]:
            p = (t + po) % 1.0
            a = int(210 * math.sin(math.pi * p))
            if a < 18:
                continue
            bx = cx + bw * ox_r
            by = by0 + bh * 0.72 - bh * 0.14 * p
            pts = [(bx + bw * 0.03 * math.sin((k / 6.0 * 1.5 + p * 2.2) * math.pi), by - (k / 6.0) * bh * 0.10) for k in range(7)]
            w_line = max(2, int(bw * 0.014))
            for k in range(len(pts) - 1):
                sa = int(a * (1.0 - 0.3 * k / 6.0))
                d.line([pts[k], pts[k + 1]], fill=(140, 160, 190, int(sa * 0.55)), width=w_line + 3)
                d.line([pts[k], pts[k + 1]], fill=(255, 255, 255, sa), width=w_line)

    elif particle_type == "droplet":
        for ox_r, po in [(-0.07, 0.0), (0.07, 0.5)]:
            p = (t * 2.0 + po) % 1.0
            a = int(240 * min(1.0, math.sin(math.pi * p) * 1.4))
            if a < 18:
                continue
            dx = cx + bw * ox_r
            dy = by0 + bh * (0.60 + 0.16 * p)
            r = bw * 0.022
            poly = [(dx, dy - r * 1.6), (dx + r, dy + r * 0.35), (dx, dy + r * 1.1), (dx - r, dy + r * 0.35)]
            d.polygon(poly, fill=(88, 188, 255, a))
            d.line(poly + [poly[0]], fill=(outline[0], outline[1], outline[2], a), width=2)

    elif particle_type == "fall_item":
        for ox_r, po in [(-0.06, 0.0), (0.04, 0.35), (-0.01, 0.70)]:
            p = (t * 2.0 + po) % 1.0
            a = int(235 * min(1.0, math.sin(math.pi * p) * 1.4))
            dx = cx + bw * (ox_r + 0.015 * math.sin(p * math.pi))
            dy = by0 + bh * (0.64 + 0.15 * p)
            rx, ry = bw * 0.016, bw * 0.024
            d.ellipse([dx - rx, dy - ry, dx + rx, dy + ry], fill=(accent[0], accent[1], accent[2], a), outline=(outline[0], outline[1], outline[2], a), width=2)

    elif particle_type == "wind_ribbon":
        for yr, po in [(0.52, 0.0), (0.62, 0.5)]:
            p = (t * 2.0 + po) % 1.0
            a = int(215 * math.sin(math.pi * p))
            if a < 18:
                continue
            x0 = max(6.0, bx0 - bw * 0.08) + (p - 0.5) * bw * 0.18
            y0 = by0 + bh * yr
            pts = [(x0 + (k / 10.0) * bw * 0.22, y0 + bh * 0.022 * math.sin((k / 10.0 * 2.0 - p * 2.0) * math.pi)) for k in range(11)]
            w_l = max(3, int(bw * 0.016))
            for k in range(len(pts) - 1):
                d.line([pts[k], pts[k + 1]], fill=(98, 198, 242, a), width=w_l)

    elif particle_type == "lens_glint":
        p = (t * 2.0) % 1.0
        if p < 0.7:
            u = p / 0.7
            a = int(220 * math.sin(math.pi * u))
            gx = cx + bw * (-0.12 + 0.24 * u)
            gy = by0 + bh * (0.56 + 0.12 * u)
            seg = bw * 0.05
            d.line([(gx - seg, gy + seg), (gx + seg, gy - seg)], fill=(hi[0], hi[1], hi[2], a), width=max(3, int(bw * 0.016)))

    elif particle_type == "cross_pop":
        p = (t * 2.0) % 1.0
        a = int(220 * math.sin(math.pi * p))
        if a > 20:
            px, py = bx0 + bw * 0.18, by0 + bh * 0.42
            r = bw * (0.026 + 0.014 * math.sin(math.pi * p))
            w_l = max(3, int(bw * 0.016))
            d.line([(px - r, py - r), (px + r, py + r)], fill=(238, 106, 92, a), width=w_l)
            d.line([(px - r, py + r), (px + r, py - r)], fill=(238, 106, 92, a), width=w_l)

    elif particle_type == "beacon_ring":
        p = (t * 2.0) % 1.0
        a = int(205 * (1.0 - p))
        if a > 18:
            px, py = bx1 - bw * 0.18, by0 + bh * 0.56
            r = bw * (0.03 + 0.08 * p)
            d.ellipse([px - r, py - r, px + r, py + r], outline=(accent[0], accent[1], accent[2], a), width=max(2, int(bw * 0.012)))

    return ov2.resize((canvas_size, canvas_size), Image.Resampling.LANCZOS)


def _normalize_eye_override_256(
    eye_override: Optional[List[List[float]]],
) -> List[Tuple[float, float, float, float]]:
    """Parse and validate user-provided 256px eye coordinates; requires finite values in [0, 256]."""
    if not eye_override or not isinstance(eye_override, (list, tuple)):
        return []
    out: List[Tuple[float, float, float, float]] = []
    for item in eye_override[:2]:
        if not isinstance(item, (list, tuple)) or len(item) < 2:
            continue
        try:
            x = float(item[0])
            y = float(item[1])
            rx = float(item[2]) if len(item) >= 3 else 10.0
            ry = float(item[3]) if len(item) >= 4 else rx
        except (TypeError, ValueError):
            continue
        if not all(math.isfinite(v) for v in (x, y, rx, ry)):
            continue
        if not (0.0 <= x <= 256.0 and 0.0 <= y <= 256.0 and rx > 0.0 and ry > 0.0):
            continue
        out.append((x, y, rx, ry))
    return sorted(out, key=lambda t: t[0])


def resolve_blink_plan(
    sprite: Image.Image,
    state_spec: Dict[str, object],
    palette: Dict[str, object],
    eye_override: Optional[List[List[float]]] = None,
    blink_sprite: Optional[Image.Image] = None,
) -> Dict[str, object]:
    """
    Single source of truth for blink decision shared by:
      - `animate_sprite_frames` (Windows 256px, Preview 256px, macOS 320px)
      - `StudioService.get_state_eye_info`
      - `StudioService.get_all_states_eye_summary`
    Always detects eyes & evaluates `blink_sprite` IoU in canonical 256x256 space so summary,
    inspector, Windows .ani, and macOS .cape make 100% identical blink decisions.
    """
    base = sprite.convert("RGBA")
    H, W = base.size[1], base.size[0]
    sc = W / 256.0
    want_blink = bool(state_spec.get("blink", False))

    raw_ovr_count = len(eye_override) if isinstance(eye_override, (list, tuple)) else 0
    override_256 = _normalize_eye_override_256(eye_override)
    override_valid = len(override_256) >= 2
    partial_override = (raw_ovr_count > 0) and not override_valid

    base_256 = base if (W, H) == (256, 256) else base.resize((256, 256), Image.Resampling.LANCZOS)
    auto_256: List[Tuple[float, float, float, float]] = []
    if want_blink or override_valid or partial_override:
        auto_256 = detect_eyes_universal(base_256, palette.get("eye_hint_rgb"))

    rig_points = state_spec.get("rig_points", {})
    if "left_eye" in rig_points or "right_eye" in rig_points:
        # Explicitly positioned handles take precedence, preserving annotated radii.
        previous = override_256 if override_valid else auto_256
        if len(previous) == 2 or {"left_eye", "right_eye"} <= rig_points.keys():
            pair = []
            for index, key in enumerate(("left_eye", "right_eye")):
                prior = previous[index] if len(previous) == 2 else (0, 0, 9, 8)
                x, y = rig_points.get(key, (prior[0]/256, prior[1]/256))
                pair.append((x*256, y*256, prior[2], prior[3]))
            if pair[1][0]-pair[0][0] > 4:
                override_256 = pair
                override_valid = True

    blink_present = blink_sprite is not None
    blink_comp_256: Optional[Image.Image] = None
    blink_comp_out: Optional[Image.Image] = None
    blink_rejected = False
    if (want_blink and blink_sprite is not None and not override_valid
            and state_spec.get("eye_style", "blink") in ("blink","auto","double")):
        blink_256 = blink_sprite.convert("RGBA")
        if blink_256.size != (256, 256):
            blink_256 = blink_256.resize((256, 256), Image.Resampling.LANCZOS)
        blink_comp_256 = composite_blink_reference(base_256, blink_256, eyes=auto_256)
        if blink_comp_256 is not None:
            if (W, H) == (256, 256):
                blink_comp_out = blink_comp_256
            else:
                scaled_auto = [(x * sc, y * sc, rx * sc, ry * sc) for x, y, rx, ry in auto_256]
                blink_comp_out = composite_blink_reference(base, blink_sprite, eyes=scaled_auto)
                if blink_comp_out is None:
                    blink_comp_out = blink_comp_256.resize((W, H), Image.Resampling.LANCZOS)
        else:
            blink_rejected = True

    if not want_blink:
        status = "no_blink"
        eff_256: List[Tuple[float, float, float, float]] = []
    elif override_valid:
        status = "override"
        eff_256 = override_256
    elif blink_comp_out is not None:
        status = "blink_sprite"
        eff_256 = auto_256
    elif len(auto_256) >= 2:
        status = "auto"
        eff_256 = auto_256
    else:
        status = "missing_eyes"
        eff_256 = []

    eff_scaled = [(x * sc, y * sc, rx * sc, ry * sc) for x, y, rx, ry in eff_256]
    return {
        "status": status,
        "will_blink": status in ("override", "blink_sprite", "auto"),
        "blink_enabled": want_blink,
        "auto_eyes_256": [[round(v, 1) for v in e] for e in auto_256],
        "override_eyes_256": [[round(v, 1) for v in e] for e in override_256],
        "partial_override": partial_override,
        "effective_eyes": eff_scaled,
        "blink_sprite_exists": blink_present,
        "blink_sprite_usable": blink_comp_out is not None,
        "blink_sprite_rejected": blink_rejected,
        "blink_comp": blink_comp_out,
    }


def animate_sprite_frames(
    sprite: Image.Image,
    state_spec: Dict[str, object],
    palette: Dict[str, object],
    n_frames: int = 24,
    eye_override: Optional[List[List[float]]] = None,
    b_frame_sprite: Optional[Image.Image] = None,
    blink_sprite: Optional[Image.Image] = None,
) -> List[Image.Image]:
    """Generate `n_frames` seamless periodic Live2D frames for any character sprite."""
    base = sprite.convert("RGBA")
    H, W = base.size[1], base.size[0]
    bbox = base.getbbox()
    if not bbox:
        return [base.copy() for _ in range(n_frames)]
    settings = motion_settings(state_spec)
    particle = settings["particle"]
    outline_rgba = hex_to_rgba(str(palette.get("outline", "#1D2038")))

    plan = resolve_blink_plan(
        base,
        state_spec=state_spec,
        palette=palette,
        eye_override=eye_override,
        blink_sprite=blink_sprite,
    )
    eyes = plan["effective_eyes"]
    blink_comp = plan["blink_comp"]
    tear_eyes = eyes
    if particle in ("tears", "blush") and not eyes:
        tear_eyes = resolve_blink_plan(base, {**state_spec, "blink": True}, palette,
                                      eye_override=eye_override)["effective_eyes"]

    eye_style = settings["eye_style"]
    effect = state_spec.get("layout", {}).get("effect", 100)
    img_open = base
    if plan["status"] == "blink_sprite" and blink_comp is not None:
        img_shut = blink_comp
        img_half = apply_eye_blink(base, eyes, 0.48, outline_rgba=outline_rgba) if len(eyes) >= 2 else Image.blend(base, blink_comp, 0.5)
    elif plan["status"] in ("override", "auto") and len(eyes) >= 2:
        if eye_style == "glance":
            # Move only the iris interiors. The lids and silhouette stay put.
            yy, xx = np.mgrid[:H, :W].astype(np.float32)
            shift = np.zeros_like(xx)
            for x, y, rx, ry in eyes:
                radial = ((xx-x)/rx)**2 + ((yy-y)/ry)**2
                shift += .27*rx*np.clip(1-radial/1.34,0,1)
            img_shut = warp_rgba_premul(base, xx-shift, yy)
            img_half = warp_rgba_premul(base, xx+shift, yy)
        elif eye_style == "glint":
            img_shut = base.copy()
            pen = ImageDraw.Draw(img_shut)
            for x, y, rx, ry in eyes:
                _draw_sparkle(pen, x - .18*rx, y - .18*ry, .65*min(rx, ry), (255, 255, 255, 255))
            img_half = Image.blend(base, img_shut, .45)
        else:
            depth = .57 if eye_style == "sleepy" else 1.
            side = {"wink": eye_style == "wink", "wink_right": eye_style == "wink_right"}
            img_half = apply_eye_blink(base, eyes, depth*.58, outline_rgba, **side)
            img_shut = apply_eye_blink(base, eyes, depth, outline_rgba, **side)
    else:
        img_half = img_open
        img_shut = img_open

    rig = MotionRig(base.size, bbox, eyes, settings, sprite=base)
    alternate = None
    if b_frame_sprite is not None and settings["use_bframe"]:
        alternate = b_frame_sprite.convert("RGBA").resize(base.size, Image.Resampling.LANCZOS)
    # Keep the original Normal preview timing. Spread other blinks across the
    # contact sheet, with open frames at the seam and no overlap with a B pose.
    state_id = int(state_spec.get("id", 1))
    blink_center = round(n_frames * .72)
    if n_frames >= 12 and alternate is None and state_id != 1:
        phase = ((state_id - 1) * .61803398875) % 1
        blink_center = 2 + int((n_frames - 5) * phase)
    if alternate is not None:
        blink_center = 2 if n_frames >= 20 else (max(1, min(round(n_frames * .87), n_frames - 3)) if n_frames >= 6 else max(0, n_frames // 2))
    # Fit the complete gesture inside the cycle. Four-frame blinks close quickly
    # and relax through a shallower lid pose. Tiny loops keep both seam frames open.
    if 6 <= n_frames < 12 and alternate is None:
        blink_center = min(blink_center, n_frames-3)
    schedule = {blink_center-1: img_half, blink_center: img_shut,
                blink_center+1: img_shut, blink_center+2: Image.blend(img_open, img_half, .7)}
    if eye_style == "double" and n_frames >= 12 and alternate is None:
        blink_center = min(n_frames-9, max(2, blink_center-3))
        schedule = {j+k: frame for j in (blink_center,blink_center+5)
                    for k,frame in enumerate((img_half,img_shut,img_half),start=-1)}
    elif eye_style == "auto" and n_frames < 10:
        schedule = {}
    if eye_style == "sleepy" and alternate is None and img_shut is not base:
        lids = [img_open] + [apply_eye_blink(base, eyes, .57*k/5, outline_rgba) for k in range(1,6)]
    else:
        lids = None
    frames: List[Image.Image] = []
    for i in range(n_frames):
        t = i / float(n_frames)
        cur_base = img_open
        if alternate is not None and .25 <= t < .75:
            cur_base = alternate
        elif lids is not None:
            depth = (.5 - .5*math.cos(math.tau*t))**2
            cur_base = lids[round(5*depth)]
        elif eye_style == "glance":
            shift = math.tanh(1.7*math.sin(math.tau*t))
            cur_base = Image.blend(base, img_shut if shift > 0 else img_half, abs(shift))
        elif 0 < i < n_frames-1:
            cur_base = schedule.get(i, img_open)

        if settings["motion_preset"] == "still" or not settings["motion_strength"]:
            warped = cur_base.copy()
        else:
            warped = rig.warp(cur_base, 2 * math.pi * t)
        if particle != "none" and effect > 0:
            overlay = render_particles(particle, W, bbox, t, palette, tear_eyes)
            if effect < 100:
                overlay.putalpha(overlay.getchannel("A").point(lambda v: v*effect/100))
            warped.alpha_composite(overlay)
        frames.append(warped)
    return frames
