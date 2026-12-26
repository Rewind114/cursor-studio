"""A-E five-tier geometric layout compositor and hotspot mapper for Windows & macOS."""

from __future__ import annotations

from typing import Dict, List, Optional, Tuple
from PIL import Image

from cursor_studio.schema import load_pointer_styles

WIN_SIZES = (32, 48, 64, 80, 96, 128, 256)
MAC_SIZES = (32, 64, 160, 256, 320)


def get_ratio_preset(preset_letter: str) -> Dict[str, object]:
    styles = load_pointer_styles()
    presets = styles["ratio_presets"]
    key = preset_letter.upper()
    if key not in presets:
        raise ValueError(f"Unknown ratio preset '{preset_letter}'. Expected one of {list(presets.keys())}")
    return presets[key]


def compose_cursor_frame(
    pointer_img: Image.Image,
    pointer_hs_local: Tuple[float, float],
    chibi_img: Image.Image,
    preset_letter: str = "C",
    canvas_size: int = 256,
    anchor_box: Optional[Tuple[int, int, int, int]] = None,
) -> Tuple[Image.Image, Tuple[float, float]]:
    """
    Composite a pointer icon (top-left sub-box [0..P, 0..P]) ON TOP of a character sprite
    anchored in the bottom-right according to the reverse-engineered A-E ratio presets.
    Returns (composed_rgba, hotspot_in_canvas_px).
    """
    preset = get_ratio_preset(preset_letter)
    sc = canvas_size / 256.0
    ptr_box = max(16, int(round(int(preset["pointer_px_256"]) * sc)))
    chi_h_target = max(32, int(round(int(preset["chibi_max_h_256"]) * sc)))
    anchor_x = float(preset["chibi_anchor_256"][0]) * sc
    anchor_bottom = float(preset["chibi_anchor_256"][1]) * sc

    canvas = Image.new("RGBA", (canvas_size, canvas_size), (0, 0, 0, 0))

    # 1. Place character cleanly inside bottom-right anchor
    # Across a loop use the unanimated artwork. A drifting particle must not move the pivot.
    bbox = anchor_box or chibi_img.getbbox()
    if bbox:
        # Preserve consistent square scale using sprite's inner usable box (90% of square)
        src_sz = chibi_img.size[0]
        chi_scale = chi_h_target / (src_sz * 0.90)
        nw = max(1, int(round(src_sz * chi_scale)))
        nh = max(1, int(round(src_sz * chi_scale)))
        scaled = chibi_img.resize((nw, nh), Image.Resampling.LANCZOS)
        # Align bottom-center of visible bbox to (anchor_x, anchor_bottom)
        b_cx = (bbox[0] + bbox[2]) * 0.5 * chi_scale
        b_bot = bbox[3] * chi_scale
        px = int(round(anchor_x - b_cx))
        py = int(round(anchor_bottom - b_bot))
        # Clamp mildly inside canvas bounds while preserving smooth motion headroom
        sx0 = max(0, -px)
        sy0 = max(0, -py)
        dx0 = max(0, px)
        dy0 = max(0, py)
        cw = min(nw - sx0, canvas_size - dx0)
        ch = min(nh - sy0, canvas_size - dy0)
        if cw > 0 and ch > 0:
            canvas.alpha_composite(scaled, dest=(dx0, dy0), source=(sx0, sy0, sx0 + cw, sy0 + ch))

    # 2. Place pointer strictly at top-left [0..ptr_box, 0..ptr_box] ON TOP
    ptr_resized = pointer_img if pointer_img.size == (ptr_box, ptr_box) else pointer_img.resize((ptr_box, ptr_box), Image.Resampling.LANCZOS)
    canvas.alpha_composite(ptr_resized, (0, 0))

    # 3. Compute exact scaled hotspot inside `canvas_size`
    ps_x = ptr_box / float(pointer_img.size[0])
    ps_y = ptr_box / float(pointer_img.size[1])
    hx = max(0.0, min(canvas_size - 1.0, pointer_hs_local[0] * ps_x))
    hy = max(0.0, min(canvas_size - 1.0, pointer_hs_local[1] * ps_y))
    return canvas, (hx, hy)


def compose_pointer_only_frame(
    pointer_img: Image.Image,
    pointer_hs_local: Tuple[float, float],
    state_key: str,
    canvas_size: int = 256,
) -> Tuple[Image.Image, Tuple[float, float]]:
    """Render standalone pointer-only variant scaled comfortably for everyday desktop use."""
    pad = int(round(canvas_size * 0.10))
    box = canvas_size - 2 * pad
    scaled = pointer_img.resize((box, box), Image.Resampling.LANCZOS)
    canvas = Image.new("RGBA", (canvas_size, canvas_size), (0, 0, 0, 0))
    if state_key in ("Normal", "Help", "Working", "HandWriting", "Link", "Pin", "Person"):
        ox, oy = int(round(canvas_size * 0.04)), int(round(canvas_size * 0.04))
    else:
        ox = oy = pad
    canvas.alpha_composite(scaled, (ox, oy))
    return canvas, pointer_only_hotspot(pointer_hs_local, state_key, canvas_size, pointer_img.width)


def pointer_only_hotspot(hotspot, state_key, canvas_size=256, pointer_width=256):
    pad = round(canvas_size*.1)
    offset = round(canvas_size*.04) if state_key in ("Normal", "Help", "Working", "HandWriting", "Link", "Pin", "Person") else pad
    scale = (canvas_size - 2*pad)/pointer_width
    return tuple(max(0., min(canvas_size-1., offset + c*scale)) for c in hotspot)


def build_win_hotspot_map(hs_256: Tuple[float, float]) -> Dict[int, Tuple[int, int]]:
    out: Dict[int, Tuple[int, int]] = {}
    for sz in WIN_SIZES:
        hx = max(0, min(sz - 1, int(round(hs_256[0] * sz / 256.0))))
        hy = max(0, min(sz - 1, int(round(hs_256[1] * sz / 256.0))))
        out[sz] = (hx, hy)
    return out
