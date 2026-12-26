"""Automatic theme palette extraction and safe chroma-key color selection from a reference image."""

from __future__ import annotations

from pathlib import Path
from typing import Dict, Tuple
import numpy as np
from PIL import Image


def rgb_to_hex(rgb: Tuple[int, int, int]) -> str:
    return "#{:02X}{:02X}{:02X}".format(
        max(0, min(255, int(rgb[0]))),
        max(0, min(255, int(rgb[1]))),
        max(0, min(255, int(rgb[2]))),
    )


def hex_to_rgba(hex_str: str, alpha: int = 255) -> Tuple[int, int, int, int]:
    s = hex_str.strip().lstrip("#")
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    if len(s) != 6:
        return (29, 32, 56, alpha)
    return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16), alpha)


def _luminance(rgb: np.ndarray) -> np.ndarray:
    return 0.299 * rgb[:, 0] + 0.587 * rgb[:, 1] + 0.114 * rgb[:, 2]


def _saturation(rgb: np.ndarray) -> np.ndarray:
    mx = np.max(rgb, axis=1)
    mn = np.min(rgb, axis=1)
    return np.where(mx > 1e-3, (mx - mn) / np.maximum(mx, 1.0), 0.0)


def extract_palette_from_image(image_path: Path) -> Dict[str, object]:
    """
    Analyze a single reference image and propose:
    - outline: dark harmonious contour color
    - fill: light warm/clean pointer fill color
    - accent / accent_dark: vivid theme accent color from the character
    - highlight: soft specular highlight
    - chroma_bg: safest flat chroma-key color (#FF00FF / #00FF00 / #00FFFF) avoiding subject hues
    - eye_hint_rgb: optional dominant saturated color hint
    """
    with Image.open(image_path) as _src:
        im = _src.convert("RGBA")
    im.thumbnail((192, 192), Image.Resampling.LANCZOS)
    arr = np.array(im, dtype=np.float32)

    # Filter opaque interior pixels (ignore border background if uniform)
    h, w = arr.shape[:2]
    corners = np.concatenate([arr[0, :, :3], arr[-1, :, :3], arr[:, 0, :3], arr[:, -1, :3]], axis=0)
    border_med = np.median(corners, axis=0)
    dist_border = np.sqrt(np.sum((arr[:, :, :3] - border_med.reshape(1, 1, 3)) ** 2, axis=-1))

    fg = (arr[:, :, 3] > 180) & (dist_border > 22.0)
    if np.sum(fg) < 60:
        fg = arr[:, :, 3] > 180
    if np.sum(fg) < 20:
        fg = np.ones((h, w), dtype=bool)

    pixels = arr[fg][:, :3]
    lum = _luminance(pixels)
    sat = _saturation(pixels)

    # 1. Accent color: vivid mid-bright chromatic pixels
    vivid = pixels[(sat > 0.30) & (lum > 70) & (lum < 230)]
    if len(vivid) >= 15:
        # Quantize into 16-level buckets and pick most common vibrant bucket
        q = (vivid // 24).astype(np.int32)
        vals, counts = np.unique(q, axis=0, return_counts=True)
        top_bucket = vals[int(np.argmax(counts))]
        mask_b = np.all(q == top_bucket, axis=1)
        accent_rgb = np.median(vivid[mask_b], axis=0)
    else:
        accent_rgb = np.array([224.0, 178.0, 76.0])

    accent_dark_rgb = np.clip(accent_rgb * 0.80, 0, 255)

    # 2. Outline color: dark harmonious tone derived from dark pixels or tinted navy
    dark = pixels[lum < 85]
    if len(dark) >= 15:
        outline_rgb = np.median(dark, axis=0)
        # Ensure high contrast (luminance <= 58)
        if 0.299 * outline_rgb[0] + 0.587 * outline_rgb[1] + 0.114 * outline_rgb[2] > 60:
            outline_rgb = outline_rgb * 0.65
    else:
        outline_rgb = np.clip(accent_rgb * 0.22 + np.array([18.0, 20.0, 34.0]), 12, 62)

    # 3. Light fill color: soft cream/ivory gently tinted toward accent
    fill_rgb = np.clip(np.array([250.0, 246.0, 236.0]) * 0.90 + accent_rgb * 0.10, 226, 255)
    highlight_rgb = np.clip(fill_rgb * 0.55 + np.array([255.0, 255.0, 255.0]) * 0.45, 240, 255)

    # 4. Safest chroma-key background color: test magenta (#FF00FF), green (#00FF00), cyan (#00FFFF)
    candidates = [
        ("#FF00FF", np.array([255.0, 0.0, 255.0])),
        ("#00FF00", np.array([0.0, 255.0, 0.0])),
        ("#00FFFF", np.array([0.0, 255.0, 255.0])),
    ]
    best_chroma = "#FF00FF"
    best_min_overlap = 1e9
    for hex_c, ref_c in candidates:
        d = np.sqrt(np.sum((pixels - ref_c.reshape(1, 3)) ** 2, axis=-1))
        overlap_ratio = float(np.mean(d < 130.0))
        if overlap_ratio < best_min_overlap - 0.005:
            best_min_overlap = overlap_ratio
            best_chroma = hex_c

    return {
        "outline": rgb_to_hex(tuple(outline_rgb)),
        "fill": rgb_to_hex(tuple(fill_rgb)),
        "accent": rgb_to_hex(tuple(accent_rgb)),
        "accent_dark": rgb_to_hex(tuple(accent_dark_rgb)),
        "highlight": rgb_to_hex(tuple(highlight_rgb)),
        "chroma_bg": best_chroma,
        "eye_hint_rgb": [int(round(accent_rgb[0])), int(round(accent_rgb[1])), int(round(accent_rgb[2]))],
    }
