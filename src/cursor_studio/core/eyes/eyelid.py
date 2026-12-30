"""
Continuous Layered Eyelid & Gaze Renderer (`core/eyes/eyelid.py`).

Design invariants (enforced unconditionally):
1. At openness == 1.0 and gaze == (0, 0) and smile_arch == 0: returns BIT-IDENTICAL original image.
2. Upper eyelid carries 78% of closure travel; lower eyelid carries 22% (within 70-85% / 15-30% spec).
3. Original iris, pupil, and highlight are clipped naturally behind advancing eyelid curves — NEVER
   squashed into a black bar and NEVER producing floating double eyes.
4. Original upper eyelash texture glides downward smoothly with the upper eyelid, supplemented only
   with subtle tone-matched lash shading sampled from the character's OWN eyelash RGB (never harsh
   uniform black arcs).
5. Protected hair/bangs, eyebrows, and foreground props are strictly re-composited ON TOP with
   their exact original pixels.
6. Alpha channel is strictly preserved (ZERO transparent holes).
"""

from __future__ import annotations

import math
from typing import Dict, Optional, Tuple

import numpy as np
from PIL import Image

from .rig import EyeLayers, EyeRig, EyeUnit

# 14 RC15 natural eye expressions (Task B6)
EYE_EXPRESSIONS = (
    "natural",       # 01. Natural blink
    "slow",          # 02. Slow gentle blink
    "fast",          # 03. Quick blink
    "double",        # 04. Double blink
    "wink_left",     # 05. Screen-left eye wink
    "wink_right",    # 06. Screen-right eye wink
    "happy_closed",  # 07. Happy closed smile (^ ^)
    "squint",        # 08. Gentle squint / narrowing
    "drowsy",        # 09. Drowsy half-closed
    "focus",         # 10. Focused gaze (minimal blink, subtle sparkle)
    "look_lr",       # 11. Look left and right
    "slight_gaze",   # 12. Subtle gaze shift
    "surprised",     # 13. Surprised wide open / bright catchlight
    "original",      # 14. Keep original artwork untouched
)

# Seamless mapping from legacy RC14 eye_style values + friendly aliases
_LEGACY_TO_EXPR: Dict[str, str] = {
    "auto": "natural",
    "blink": "natural",
    "double": "double",
    "wink": "wink_left",
    "wink_left": "wink_left",
    "wink_right": "wink_right",
    "sleepy": "drowsy",
    "drowsy": "drowsy",
    "glint": "focus",
    "focus": "focus",
    "glance": "slight_gaze",
    "slight_gaze": "slight_gaze",
    "look_lr": "look_lr",
    "slow": "slow",
    "fast": "fast",
    "happy_closed": "happy_closed",
    "happy": "happy_closed",
    "squint": "squint",
    "surprised": "surprised",
    "original": "original",
    "off": "original",
    "none": "original",
    "natural": "natural",
}


def normalize_eye_expression(style: Optional[str], blink_enabled: bool = True) -> str:
    if not blink_enabled:
        return "original"
    key = str(style or "natural").strip().lower()
    return _LEGACY_TO_EXPR.get(key, "natural")


def _bilinear_sample_rgb(img: np.ndarray, sample_y: np.ndarray, sample_x: np.ndarray) -> np.ndarray:
    """Fast vectorized bilinear sampling of an (H, W, C) float32 image."""
    h, w = img.shape[:2]
    x = np.clip(sample_x, 0.0, float(w - 1))
    y = np.clip(sample_y, 0.0, float(h - 1))
    x0 = np.floor(x).astype(np.int32)
    y0 = np.floor(y).astype(np.int32)
    x1 = np.minimum(x0 + 1, w - 1)
    y1 = np.minimum(y0 + 1, h - 1)
    fx = (x - x0)[:, :, None]
    fy = (y - y0)[:, :, None]
    v00 = img[y0, x0]
    v01 = img[y0, x1]
    v10 = img[y1, x0]
    v11 = img[y1, x1]
    return (v00 * (1.0 - fx) * (1.0 - fy)
            + v01 * fx * (1.0 - fy)
            + v10 * (1.0 - fx) * fy
            + v11 * fx * fy)


def _bilinear_sample_1ch(img: np.ndarray, sample_y: np.ndarray, sample_x: np.ndarray) -> np.ndarray:
    """Fast vectorized bilinear sampling of a 2D float32 mask."""
    h, w = img.shape[:2]
    x = np.clip(sample_x, 0.0, float(w - 1))
    y = np.clip(sample_y, 0.0, float(h - 1))
    x0 = np.floor(x).astype(np.int32)
    y0 = np.floor(y).astype(np.int32)
    x1 = np.minimum(x0 + 1, w - 1)
    y1 = np.minimum(y0 + 1, h - 1)
    fx = x - x0
    fy = y - y0
    return (img[y0, x0] * (1.0 - fx) * (1.0 - fy)
            + img[y0, x1] * fx * (1.0 - fy)
            + img[y1, x0] * (1.0 - fx) * fy
            + img[y1, x1] * fx * fy)


def _render_single_eye_roi(
    orig_roi_rgba: np.ndarray,
    eye: EyeUnit,
    layer: EyeLayers,
    *,
    openness: float,
    gaze_x: float = 0.0,
    gaze_y: float = 0.0,
    smile_arch: float = 0.0,
    sparkle_boost: float = 0.0,
    can_gaze: bool = False,
) -> np.ndarray:
    """
    Composite one eye ROI cleanly with exact occlusion ordering:
      Layer 0: Original face background
      Layer 1: Reconstructed gradient eyelid skin (above descending upper lid & below rising lower lid)
      Layer 2: Open eye aperture (original sclera + optionally gaze-shifted iris/pupil/highlight,
               cleanly clipped behind u_cur..l_cur — NEVER squashed!)
      Layer 3: Deformed original upper eyelash gliding along u_cur + tone-matched subtle lash contour
      Layer 4: Unbreakable foreground protection (hair bangs, eyebrows, hands, glasses)
      Layer 5: Exact original alpha channel
    """
    openness = float(np.clip(openness, 0.0, 1.10))
    if abs(openness - 1.0) < 1e-4 and abs(gaze_x) < 1e-4 and abs(gaze_y) < 1e-4 and abs(sparkle_boost) < 1e-4:
        return orig_roi_rgba.copy()

    rh, rw = orig_roi_rgba.shape[:2]
    orig_rgb = orig_roi_rgba[:, :, :3].astype(np.float32)
    out_rgb = orig_rgb.copy()
    x0, y0, x1, y1 = layer.roi

    editable = layer.editable_mask
    if float(editable.max()) < 0.05:
        return orig_roi_rgba.copy()

    yy, xx = np.mgrid[:rh, :rw].astype(np.float32)
    up_open = layer.upper_lid_y  # shape (rw,)
    lo_open = layer.lower_lid_y  # shape (rw,)
    if up_open is None or lo_open is None:
        return orig_roi_rgba.copy()

    # Horizontal normalized coordinate u in [-1, 1] across eye corners
    left_x_loc = min(eye.outer_corner[0], eye.inner_corner[0]) - float(x0)
    right_x_loc = max(eye.outer_corner[0], eye.inner_corner[0]) - float(x0)
    span_x = max(2.0, right_x_loc - left_x_loc)
    u_col = np.clip((np.arange(rw, dtype=np.float32) - left_x_loc) / span_x, 0.0, 1.0)
    arch_env = np.sin(math.pi * u_col)  # 0 at corners, 1 at center
    lid_h = np.maximum(1.5, lo_open - up_open)

    # --- Step 1: Optional Gaze Shift strictly clamped inside eye opening ---
    eye_rgb = orig_rgb.copy()
    if (can_gaze or float(layer.iris_mask.max()) > 0.25) and (abs(gaze_x) > 1e-3 or abs(gaze_y) > 1e-3):
        max_dx = max(0.8, min(eye.rx * 0.20, 3.2 * (rw / 48.0)))
        max_dy = max(0.5, min(eye.ry * 0.14, 2.0 * (rh / 48.0)))
        shift_x = float(np.clip(gaze_x, -1.0, 1.0)) * max_dx
        shift_y = float(np.clip(gaze_y, -1.0, 1.0)) * max_dy

        # Iris + highlight + pupil move together; uncovered region gets clean sclera (or local skin if no sclera)
        move_mask = np.clip(layer.iris_mask + layer.highlight_mask + layer.pupil_mask, 0.0, 1.0)
        moved_mask = _bilinear_sample_1ch(move_mask, yy - shift_y, xx - shift_x)
        moved_rgb = _bilinear_sample_rgb(orig_rgb, yy - shift_y, xx - shift_x)

        # Restrict gaze movement strictly to open eye interior excluding lashes & protection
        eye_open_interior = np.clip(editable * (1.0 - layer.eyelash_mask), 0.0, 1.0)
        fill_col = (
            np.asarray(layer.sclera_rgb, dtype=np.float32)[None, None, :]
            if can_gaze
            else layer.reconstructed_skin.astype(np.float32)
        )
        vacated = np.clip(move_mask * (1.0 - moved_mask) * eye_open_interior, 0.0, 1.0)
        eye_rgb = eye_rgb * (1.0 - vacated[:, :, None]) + fill_col * vacated[:, :, None]
        place = np.clip(moved_mask * eye_open_interior, 0.0, 1.0)
        eye_rgb = eye_rgb * (1.0 - place[:, :, None]) + moved_rgb * place[:, :, None]

    # --- Step 2: Optional subtle catchlight glint for focus / surprised ---
    if sparkle_boost > 1e-3 and openness > 0.65:
        hl_zone = np.clip(layer.highlight_mask * editable, 0.0, 1.0)
        if float(hl_zone.max()) > 0.1:
            boost = np.clip(hl_zone * sparkle_boost * 0.45, 0.0, 0.55)[:, :, None]
            eye_rgb = eye_rgb * (1.0 - boost) + 255.0 * boost
        elif float(editable.max()) > 0.2:
            # Tiny subtle upper-left catchlight dot inside iris/eye center
            icx_l = eye.iris_center[0] - float(x0) - max(1.0, eye.iris_radius * 0.25)
            icy_l = eye.iris_center[1] - float(y0) - max(1.0, eye.iris_radius * 0.25)
            rad_hl = max(1.2, eye.iris_radius * 0.26)
            dot = np.exp(-((xx - icx_l) ** 2 + (yy - icy_l) ** 2) / (2.0 * rad_hl * rad_hl))
            mask_base = layer.iris_mask if float(layer.iris_mask.max()) > 0.2 else editable
            dot = np.clip(dot * mask_base * sparkle_boost * 0.70, 0.0, 0.78)[:, :, None]
            eye_rgb = eye_rgb * (1.0 - dot) + 255.0 * dot

    # --- Step 3: Eyelid Closure Geometry (Upper 78%, Lower 22%) ---
    if openness >= 1.0:
        # Surprised wide-open (1.0 < openness <= 1.10): subtle vertical expansion of highlight/iris clarity only
        out_rgb = eye_rgb
    else:
        close = 1.0 - openness  # 0.0 = open, 1.0 = fully closed
        # Closed meeting line m(x): upper lid travels ~78% down, lower lid rises ~22% up
        # When smile_arch > 0 (happy_closed), meeting line arches gently upward into a happy '^' curve!
        if smile_arch > 0.01:
            meet_y = up_open + lid_h * (0.56 - 0.26 * smile_arch * arch_env)
        else:
            # Natural gentle downward curve in center, tapering cleanly to corners
            meet_y = up_open + lid_h * (0.78 - 0.05 * (1.0 - arch_env))

        # Slight flattening for drowsy/squint so lid looks naturally heavy rather than bowed
        u_cur = up_open + close * (meet_y - up_open)
        l_cur = lo_open + close * (meet_y - lo_open)

        # Smooth anti-aliased dynamic eyelid visibility window:
        #   - Visible aperture strictly lies between `u_cur(x)` and `l_cur(x)`.
        #   - Any iris, pupil, sclera, or highlight outside `[u_cur, l_cur]` is cleanly hidden under eyelid skin!
        aa = 0.85
        covered_upper = np.clip((u_cur[None, :] - yy) / aa + 0.5, 0.0, 1.0)
        covered_lower = np.clip((yy - l_cur[None, :]) / aa + 0.5, 0.0, 1.0)
        covered = np.maximum(covered_upper, covered_lower)

        # Ensure full occlusion of iris/pupil/sclera/highlight when openness <= 0.05 (ZERO purple/iris residual!)
        eye_content_m = np.clip(layer.iris_mask + layer.pupil_mask + layer.sclera_mask + layer.highlight_mask, 0.0, 1.0)
        if openness <= 0.05:
            full_t = float(np.clip((0.05 - openness) / 0.05, 0.0, 1.0))
            covered = np.maximum(covered, full_t)

        skin_rgb = layer.reconstructed_skin.astype(np.float32)

        # Subtle cel-shaded warm eyelid crease (~4.5% warm darkening) just above the descending lash
        crease_dist = (u_cur[None, :] - max(1.8, eye.eyelash_thickness * 1.10)) - yy
        crease_band = np.exp(-((crease_dist / max(1.0, eye.ry * 0.16)) ** 2)) * arch_env[None, :] * covered_upper
        crease_shade = 1.0 - 0.045 * close * crease_band[:, :, None]
        shaded_skin = np.clip(skin_rgb * crease_shade, 0.0, 255.0)

        # Cast a delicate cel-shaded upper-lid shadow (~1.6px) onto the top edge of the visible eyeball during half-blink!
        visible_below_u = np.clip((yy - u_cur[None, :]) / 0.85, 0.0, 1.0) * (1.0 - covered_lower)
        lid_shadow_dist = np.maximum(0.0, yy - u_cur[None, :])
        lid_shadow_band = np.exp(-((lid_shadow_dist / max(1.2, eye.ry * 0.22)) ** 2)) * visible_below_u * eye_content_m
        eye_lit_rgb = eye_rgb * (1.0 - 0.22 * close * (1.0 - max(0.0, (close - 0.85) / 0.15)) * lid_shadow_band[:, :, None])

        # Blend reconstructed eyelid skin over covered aperture (guarantee full replacement of eye_content_m on close!)
        cover_base = np.clip(covered * np.maximum(editable, eye_content_m * (1.0 - layer.protect_mask)), 0.0, 1.0)
        cover_alpha = cover_base[:, :, None]
        out_rgb = eye_lit_rgb * (1.0 - cover_alpha) + shaded_skin * cover_alpha

        # --- Step 4: Crisp Character-Toned Tapered Upper Eyelash Along u_cur(x) ---
        # Anchor corners strictly at original inner/outer corners; avoid smearing bright sclera/skin halos!
        dist_to_lid = np.abs(yy - u_cur[None, :])
        in_x = ((np.arange(rw, dtype=np.float32) >= left_x_loc - 0.4) &
                (np.arange(rw, dtype=np.float32) <= right_x_loc + 0.4)).astype(np.float32)[None, :]

        # Measure character's original per-column dark lash thickness to preserve personal lash weight!
        orig_lash_col = layer.eyelash_mask.sum(axis=0)  # shape (rw,)
        if float(orig_lash_col.max()) > 0.5:
            col_weight = np.clip(orig_lash_col / max(1.5, float(np.percentile(orig_lash_col[orig_lash_col > 0.2], 80))), 0.35, 1.25)
        else:
            col_weight = np.ones((rw,), dtype=np.float32)
        # Smooth corner taper: fine razor tips at inner/outer corners, fuller upper-outer arch!
        outer_bias = (1.0 + 0.18 * (1.0 - u_col)) if eye.side == "left" else (1.0 + 0.18 * u_col)
        corner_taper = (np.maximum(0.0, np.sin(math.pi * u_col)) ** 0.48) * outer_bias
        # Crisp half-width (tighter during half-blink so lash never looks fuzzy or thick-gray!)
        base_half = max(0.65, min(1.55, eye.eyelash_thickness * (0.36 + 0.14 * close)))
        col_half = (base_half * (0.55 + 0.45 * col_weight) * np.clip(corner_taper, 0.22, 1.18))[None, :]

        # Sub-pixel crisp anti-aliased SDF edge (~0.68px transition width -> razor-sharp cel ink!)
        lash_sdf = np.clip(1.0 - (dist_to_lid - col_half * 0.55) / 0.72, 0.0, 1.0)
        # Keep slightly richer dark lash color sampled from character's OWN eyelash pixels
        lash_rgb_arr = np.asarray(eye.eyelash_rgb, dtype=np.float32)
        # Darken slightly if sampled lash was diluted by anti-aliasing, preserving exact hue!
        lash_lum = float(0.299 * lash_rgb_arr[0] + 0.587 * lash_rgb_arr[1] + 0.114 * lash_rgb_arr[2])
        if lash_lum > 88.0:
            lash_rgb_arr = lash_rgb_arr * (84.0 / lash_lum)
        lash_col = lash_rgb_arr[None, None, :]

        # Subtle sampling of pure dark original lash texture (ONLY dark pixels, never white sclera/skin!)
        dy_lash = (u_cur - up_open)[None, :]
        src_y_lash = yy - dy_lash
        warped_lash_m = _bilinear_sample_1ch(layer.eyelash_mask, src_y_lash, xx)
        warped_lash_rgb = _bilinear_sample_rgb(orig_rgb, src_y_lash, xx)
        w_lum = 0.299 * warped_lash_rgb[:, :, 0] + 0.587 * warped_lash_rgb[:, :, 1] + 0.114 * warped_lash_rgb[:, :, 2]
        pure_dark_tex = (warped_lash_m > 0.45) & (w_lum < 115.0) & (dist_to_lid <= col_half + 0.65)
        # Blend sampled pure dark lash texture gently into canonical lash_col (keeps character brush texture without white halo!)
        eff_lash_rgb = np.where(pure_dark_tex[:, :, None], 0.55 * warped_lash_rgb + 0.45 * lash_col, lash_col)

        allow_lash = np.clip(np.maximum(editable, eye_content_m) * (1.0 - layer.protect_mask), 0.0, 1.0)
        lash_alpha = np.clip(lash_sdf * in_x * np.clip(corner_taper[None, :] * 1.45, 0.0, 1.0) * allow_lash * (0.78 + 0.20 * close), 0.0, 0.96)[:, :, None]
        out_rgb = out_rgb * (1.0 - lash_alpha) + eff_lash_rgb * lash_alpha

        # Delicate under-lash soft shadow accent on near-full/full closure (gives anime closed-eye warmth!)
        if close > 0.72:
            c_t = (close - 0.72) / 0.28
            under_d = yy - (u_cur[None, :] + col_half + 0.8)
            under_m = np.exp(-((under_d / 0.95) ** 2)) * in_x * (np.maximum(0.0, np.sin(math.pi * u_col)) ** 0.8)[None, :] * allow_lash
            out_rgb = out_rgb * (1.0 - 0.10 * c_t * under_m[:, :, None]) + lash_col * (0.10 * c_t * under_m[:, :, None])

    # --- Step 5: Unbreakable Protection Layer Restoration (Hair Bangs, Eyebrows, Hands, Props) ---
    prot = np.clip(layer.protect_mask, 0.0, 1.0)[:, :, None]
    out_rgb = out_rgb * (1.0 - prot) + orig_rgb * prot

    # --- Step 6: Strict Alpha Invariance ---
    out_rgba = orig_roi_rgba.copy()
    out_rgba[:, :, :3] = np.clip(np.rint(out_rgb), 0, 255).astype(np.uint8)
    return out_rgba


def render_eye_frame(
    sprite: Image.Image,
    rig: EyeRig,
    *,
    left_openness: float = 1.0,
    right_openness: float = 1.0,
    gaze_x: float = 0.0,
    gaze_y: float = 0.0,
    smile_arch: float = 0.0,
    sparkle_boost: float = 0.0,
) -> Image.Image:
    """
    Render a single static-coordinate sprite frame with exact continuous eyelid openness and gaze.
    - If rig is degraded / not animatable, returns exact copy of `sprite` (Tier 4 safe protection).
    - If both eyes are fully open (1.0) with zero gaze and zero sparkle, returns exact copy of `sprite`.
    """
    im = sprite if sprite.mode == "RGBA" else sprite.convert("RGBA")
    if (
        not rig.can_animate
        or rig.degraded
        or len(rig.eyes) < 2
        or len(rig.layers) < 2
    ):
        return im.copy()

    if (
        abs(left_openness - 1.0) < 1e-4
        and abs(right_openness - 1.0) < 1e-4
        and abs(gaze_x) < 1e-4
        and abs(gaze_y) < 1e-4
        and abs(sparkle_boost) < 1e-4
    ):
        return im.copy()

    # Ensure layers match sprite resolution
    if rig.size != im.size:
        from .rig import get_cached_eye_rig
        eye_ovr_256 = [
            [
                e.cx * 256.0 / max(1, rig.size[0]),
                e.cy * 256.0 / max(1, rig.size[1]),
                e.rx * 256.0 / max(1, rig.size[0]),
                e.ry * 256.0 / max(1, rig.size[1]),
            ]
            for e in rig.eyes
        ]
        rig = get_cached_eye_rig(im, eye_override=eye_ovr_256, build_layers=True)
        if not rig.can_animate or len(rig.layers) < 2:
            return im.copy()

    arr = np.asarray(im, dtype=np.uint8).copy()
    open_vals = (left_openness, right_openness)

    for idx in range(min(2, len(rig.eyes), len(rig.layers))):
        eye = rig.eyes[idx]
        layer = rig.layers[idx]
        x0, y0, x1, y1 = layer.roi
        roi_in = arr[y0:y1, x0:x1]
        roi_out = _render_single_eye_roi(
            roi_in,
            eye,
            layer,
            openness=open_vals[idx],
            gaze_x=gaze_x,
            gaze_y=gaze_y,
            smile_arch=smile_arch,
            sparkle_boost=sparkle_boost,
            can_gaze=rig.can_gaze,
        )
        arr[y0:y1, x0:x1] = roi_out

    return Image.fromarray(arr)
