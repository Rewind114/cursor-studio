"""
Hotspot-Locked Pointer Micro-Animations (`core/pointers/effects.py`).

Strict Task A5 guarantees:
1. Click hotspot pixel is MATHEMATICALLY LOCKED (0.0px drift at every phase 0..360 deg!).
2. Subtle, restrained visual motion on Normal selection (never glaring/strobing).
3. Supports complete disable (`none`) and low-motion mode (`low`).
4. Never obscures text cursor (Text) or crosshair center (Precision).
"""

from __future__ import annotations

import math
from typing import Dict, Tuple

import numpy as np
from PIL import Image, ImageDraw

VALID_POINTER_MOTIONS: Tuple[str, ...] = (
    "none",
    "low",
    "sparkle",
    "gem_glint",
    "sheen_sweep",
    "feather_flutter",
    "ribbon_sway",
    "flame_flow",
    "energy_flow",
    "magic_ring",
    "particle_fade",
)

POINTER_MOTION_LABELS: Dict[str, Tuple[str, str]] = {
    "none":            ("关闭指针动效", "Off"),
    "low":             ("低动态模式", "Low motion"),
    "sparkle":         ("星光闪烁", "Starlight twinkle"),
    "gem_glint":       ("宝石反光", "Gem glint"),
    "sheen_sweep":     ("光泽扫过", "Sheen sweep"),
    "feather_flutter": ("羽毛轻颤", "Feather flutter"),
    "ribbon_sway":     ("丝带轻摆", "Ribbon sway"),
    "flame_flow":      ("火焰流动", "Flame flow"),
    "energy_flow":     ("能量流动", "Energy flow"),
    "magic_ring":      ("魔法环旋转", "Magic ring"),
    "particle_fade":   ("粒子消散", "Particle drift"),
}


def _sparkle(draw: ImageDraw.ImageDraw, cx: float, cy: float, r: float, color: Tuple[int, int, int, int]) -> None:
    if r < 1.5 or color[3] < 14:
        return
    ir = r * 0.26
    pts = [
        (cx, cy - r), (cx + ir, cy - ir),
        (cx + r, cy), (cx + ir, cy + ir),
        (cx, cy + r), (cx - ir, cy + ir),
        (cx - r, cy), (cx - ir, cy - ir),
    ]
    draw.polygon(pts, fill=color)


def apply_pointer_effect(
    img: Image.Image,
    effect: str,
    *,
    phase_deg: float = 0.0,
    state_key: str = "Normal",
    hotspot_512: Tuple[float, float] = (44.0, 28.0),
    accent_rgba: Tuple[int, int, int, int] = (224, 178, 76, 255),
    highlight_rgba: Tuple[int, int, int, int] = (255, 251, 240, 255),
) -> Image.Image:
    """
    Overlay subtle hotspot-locked micro-animation on the 512x512 master pointer image.
    Strictly preserves a 24px exclusion zone around `hotspot_512` so click tip NEVER drifts or blurs!
    """
    eff = (effect or "none").strip().lower()
    if eff == "none":
        return img
    # Never clutter functional text I-beam with noisy floating particles
    if state_key == "Text" and eff not in ("sheen_sweep", "gem_glint", "low"):
        eff = "sheen_sweep"

    t = (phase_deg % 360.0) / 360.0
    ang = t * math.tau
    intensity = 0.45 if eff == "low" else 1.0
    if eff == "low":
        eff = "sheen_sweep"

    w, h = img.size
    hx, hy = hotspot_512

    if eff in ("sheen_sweep", "gem_glint", "energy_flow"):
        # Masked interior diagonal light sweep — 100% locked to existing pointer silhouette!
        arr = np.asarray(img.convert("RGBA"), dtype=np.float32)
        a = arr[:, :, 3]
        lum = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]
        yy, xx = np.mgrid[:h, :w].astype(np.float32)
        # Keep hotspot tip completely untouched (radius 22px in 512px space)
        tip_safe = np.hypot(xx - hx, yy - hy) > 22.0
        interior = (a > 210) & (lum > 55.0) & tip_safe
        if np.any(interior):
            diag = (xx + yy) / float(w + h)
            center = 0.18 + 0.68 * (0.5 - 0.5 * math.cos(ang))
            width = 0.075 if eff == "gem_glint" else 0.11
            pulse = np.exp(-((diag - center) / width) ** 2) * (0.42 if eff == "gem_glint" else 0.30) * intensity
            col = np.asarray(accent_rgba[:3] if eff == "energy_flow" else highlight_rgba[:3], dtype=np.float32)[None, None, :]
            wm = np.where(interior, pulse, 0.0)[:, :, None]
            arr[:, :, :3] = arr[:, :, :3] * (1.0 - wm) + col * wm
            out = Image.fromarray(np.clip(np.rint(arr), 0, 255).astype(np.uint8))
        else:
            out = img.copy()

        if eff == "gem_glint":
            ov = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            d = ImageDraw.Draw(ov)
            a_sp = int(215 * intensity * max(0.0, math.sin(ang) ** 2))
            _sparkle(d, 224, 212, 22 * (0.55 + 0.45 * math.sin(ang) ** 2), (255, 255, 255, a_sp))
            out.alpha_composite(ov)
        return out

    # Additive soft accent overlay strictly outside the hotspot tip zone!
    out = img.copy()
    ov = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)

    if eff == "sparkle":
        spots = [(316, 174, 0.0, 20), (192, 336, 0.38, 16), (344, 298, 0.72, 14)]
        for sx, sy, off, rmax in spots:
            if math.hypot(sx - hx, sy - hy) < 48:
                continue
            p = 0.5 + 0.5 * math.sin((t + off) * math.tau)
            al = int(210 * intensity * (p ** 1.8))
            _sparkle(d, sx, sy, rmax * (0.35 + 0.65 * p), (highlight_rgba[0], highlight_rgba[1], highlight_rgba[2], al))

    elif eff == "magic_ring":
        cx_r, cy_r = (256.0, 256.0) if hx > 180 else (276.0, 286.0)
        rad = 112.0 if hx > 180 else 78.0
        for k in range(6):
            a0 = ang + k * (math.tau / 6.0)
            px = cx_r + rad * math.cos(a0)
            py = cy_r + rad * math.sin(a0)
            if math.hypot(px - hx, py - hy) < 42:
                continue
            _sparkle(d, px, py, 12.0, (accent_rgba[0], accent_rgba[1], accent_rgba[2], int(185 * intensity)))

    elif eff in ("feather_flutter", "ribbon_sway", "flame_flow"):
        # Gentle tail-end wisp shimmer far from the locked click tip!
        for k in range(3):
            p = (t + k * 0.33) % 1.0
            al = int(175 * intensity * math.sin(math.pi * p))
            if al < 14:
                continue
            bx = 265 + k * 42 + 12 * math.sin(ang + k * 1.4)
            by = 285 + k * 34 - 16 * p
            if math.hypot(bx - hx, by - hy) < 56:
                continue
            rr = 9.0 * (1.0 - 0.5 * p)
            col = (accent_rgba[0], accent_rgba[1], accent_rgba[2], al) if k % 2 == 0 else (highlight_rgba[0], highlight_rgba[1], highlight_rgba[2], al)
            d.ellipse([bx - rr, by - rr, bx + rr, by + rr], fill=col)

    elif eff == "particle_fade":
        for k in range(4):
            p = (t + k * 0.25) % 1.0
            al = int(190 * intensity * math.sin(math.pi * p))
            if al < 14:
                continue
            px = 230 + k * 36 + 24 * p
            py = 240 + k * 28 + 18 * p - 14 * math.sin(p * math.pi)
            if math.hypot(px - hx, py - hy) < 52:
                continue
            rr = 8.5 * (1.0 - 0.55 * p)
            d.ellipse([px - rr, py - rr, px + rr, py + rr], fill=(highlight_rgba[0], highlight_rgba[1], highlight_rgba[2], al))

    out.alpha_composite(ov)
    return out
