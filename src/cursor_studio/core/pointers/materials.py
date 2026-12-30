"""
Material Surface Finish Shaders (`core/pointers/materials.py`).

Applies crisp surface finishes strictly inside the existing pointer alpha mask
(ZERO hotspot displacement, ZERO blurry outline decay):
- matte: clean cel-shaded vector finish
- glossy: plump candy/glass diagonal specular sheen + soft rim depth
- crystal: sharp geometric facet refraction contrast + crisp sparkle highlights
- metallic: cool directional brushed-metal reflection gradient + bright edge sheen
- neon_glow: obsidian contrast backing + luminous colored outer bloom
- watercolor: warm soft paper-pigment tonal wash + gentle hand-painted edge warmth
- pixel: crisp stepped retro pixel-art quantization
"""

from __future__ import annotations

from typing import Dict, Tuple

import numpy as np
from PIL import Image, ImageFilter

VALID_MATERIALS: Tuple[str, ...] = (
    "matte",
    "glossy",
    "crystal",
    "metallic",
    "neon_glow",
    "watercolor",
    "pixel",
)

MATERIAL_LABELS: Dict[str, Tuple[str, str]] = {
    "matte":      ("雾面赛璐璐", "Matte Cel"),
    "glossy":     ("糖果亮面", "Glossy Jelly"),
    "crystal":    ("冰晶折射", "Crystal Prism"),
    "metallic":   ("锻造金属", "Metallic"),
    "neon_glow":  ("霓虹辉光", "Neon Glow"),
    "watercolor": ("水彩手绘", "Watercolor"),
    "pixel":      ("像素颗粒", "Pixel Crisp"),
}


def apply_material_finish(
    img: Image.Image,
    material: str,
    *,
    accent_rgba: Tuple[int, int, int, int] = (224, 178, 76, 255),
    highlight_rgba: Tuple[int, int, int, int] = (255, 251, 240, 255),
) -> Image.Image:
    """Apply material shading on the 512x512 master canvas before final downsampling."""
    mat = (material or "matte").strip().lower()
    if mat in ("matte", "pixel"):
        # Pixel quantization is performed at the final out_size resize stage to stay ultra-crisp
        return img

    arr = np.asarray(img.convert("RGBA"), dtype=np.float32)
    h, w = arr.shape[:2]
    a = arr[:, :, 3]
    opaque = a > 180
    if not np.any(opaque):
        return img

    yy, xx = np.mgrid[:h, :w].astype(np.float32)
    u = xx / float(max(1, w - 1))
    v = yy / float(max(1, h - 1))
    lum = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]
    # Keep dark structural outlines crisp! Apply sheen mainly on body interior (lum > 68)
    interior = (a > 210) & (lum > 68.0)

    if mat == "glossy":
        # Diagonal jelly-gloss top-left specular band + subtle lower inner bounce
        diag = u * 0.72 + v * 0.68
        sheen = np.exp(-((diag - 0.34) / 0.11) ** 2) * 0.30
        bounce = np.exp(-((diag - 0.82) / 0.14) ** 2) * 0.12
        w_spec = np.where(interior, sheen + bounce, 0.0)[:, :, None]
        arr[:, :, :3] = arr[:, :, :3] * (1.0 - w_spec) + 255.0 * w_spec
        return Image.fromarray(np.clip(np.rint(arr), 0, 255).astype(np.uint8))

    if mat == "crystal":
        # Crisp multi-plane prism bevel: bright upper-left facet, cool prism tint lower-right
        diag1 = u - v
        facet_hi = np.where(interior & (diag1 > -0.02) & (diag1 < 0.26), 0.24, 0.0)
        facet_lo = np.where(interior & (diag1 < -0.10), 0.14, 0.0)
        cool_tint = np.array([min(255.0, accent_rgba[0] * 0.65 + 70), min(255.0, accent_rgba[1] * 0.75 + 75), 255.0], dtype=np.float32)
        arr[:, :, :3] = arr[:, :, :3] * (1.0 - facet_hi[:, :, None]) + 255.0 * facet_hi[:, :, None]
        arr[:, :, :3] = arr[:, :, :3] * (1.0 - facet_lo[:, :, None]) + cool_tint[None, None, :] * facet_lo[:, :, None]
        return Image.fromarray(np.clip(np.rint(arr), 0, 255).astype(np.uint8))

    if mat == "metallic":
        # Brushed-metal anisotropic specular bands + crisp shadow contrast
        band = np.sin((u * 0.85 + v * 0.85) * 14.0) * 0.5 + 0.5
        hi_streak = (band ** 3) * 0.34
        dark_valley = ((1.0 - band) ** 2) * 0.16
        arr[:, :, :3] = np.where(
            interior[:, :, None],
            arr[:, :, :3] * (1.0 - dark_valley[:, :, None]) + 255.0 * hi_streak[:, :, None] * 0.85,
            arr[:, :, :3],
        )
        return Image.fromarray(np.clip(np.rint(arr), 0, 255).astype(np.uint8))

    if mat == "watercolor":
        # Soft translucent inner pigment wash & subtle warm highlight bloom (keeps outline legible!)
        grad = np.clip(0.5 + 0.45 * (v - u), 0.0, 1.0)
        hi_col = np.asarray(highlight_rgba[:3], dtype=np.float32)[None, None, :]
        ac_col = np.asarray(accent_rgba[:3], dtype=np.float32)[None, None, :]
        wash = hi_col * (1.0 - grad[:, :, None]) + ac_col * grad[:, :, None]
        w_m = np.where(interior, 0.18, 0.0)[:, :, None]
        arr[:, :, :3] = arr[:, :, :3] * (1.0 - w_m) + wash * w_m
        return Image.fromarray(np.clip(np.rint(arr), 0, 255).astype(np.uint8))

    if mat == "neon_glow":
        # Crisp dark outer backing halo + vibrant accent neon bloom (pops on BOTH light & dark desktops!)
        dark_halo = Image.new("RGBA", (w, h), (12, 16, 30, 0))
        dark_a = img.getchannel("A").filter(ImageFilter.MaxFilter(size=9))
        dark_halo.putalpha(dark_a.point(lambda val: min(255, int(val * 0.86))))
        glow = Image.new("RGBA", (w, h), (accent_rgba[0], accent_rgba[1], accent_rgba[2], 0))
        glow_a = img.getchannel("A").filter(ImageFilter.GaussianBlur(radius=11)).point(lambda val: min(255, int(val * 0.52)))
        glow.putalpha(glow_a)
        glow.alpha_composite(dark_halo)
        glow.alpha_composite(img)
        return glow

    return img
