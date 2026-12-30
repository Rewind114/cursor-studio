"""
Single-image offline quick-mode variant generator & original royalty-free demo mascot artwork.
Allows anyone to test the full 5-stage workflow or generate a complete 17-state cursor pack
from a single image with ZERO external API keys.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Dict, List
from PIL import Image, ImageDraw

from cursor_studio.core.palette import hex_to_rgba


def generate_demo_mascot_image(out_path: Path, size: int = 512) -> Path:
    """
    Procedurally draw an adorable, crisp, 100% original royalty-free Star-Fox chibi mascot
    on a flat #FF00FF chroma background so the offline demo has zero copyright or network deps.
    """
    S = size * 2
    img = Image.new("RGBA", (S, S), (255, 0, 255, 255))
    d = ImageDraw.Draw(img)

    navy = (29, 34, 62, 255)
    cream = (255, 248, 232, 255)
    cream_sh = (242, 228, 200, 255)
    gold = (242, 186, 74, 255)
    teal = (86, 178, 212, 255)
    blush = (255, 174, 184, 210)
    eye_blue = (54, 108, 208, 255)
    eye_hi = (255, 255, 255, 255)

    cx, cy = S * 0.5, S * 0.52
    sw = int(S * 0.018)

    # Fox ears (outer navy + cream + gold inner)
    for side in (-1, 1):
        ear = [(cx + side * S * 0.24, cy - S * 0.16), (cx + side * S * 0.34, cy - S * 0.42), (cx + side * S * 0.08, cy - S * 0.28)]
        d.polygon(ear, fill=cream, outline=navy)
        d.line(ear + [ear[0]], fill=navy, width=sw)
        inner = [(cx + side * S * 0.22, cy - S * 0.20), (cx + side * S * 0.29, cy - S * 0.36), (cx + side * S * 0.13, cy - S * 0.27)]
        d.polygon(inner, fill=gold)

    # Cozy teal cape / bust body
    body_box = [cx - S * 0.24, cy + S * 0.10, cx + S * 0.24, cy + S * 0.39]
    d.rounded_rectangle(body_box, radius=int(S * 0.12), fill=teal, outline=navy, width=sw)
    # Gold scarf collar
    scarf = [cx - S * 0.20, cy + S * 0.10, cx + S * 0.20, cy + S * 0.20]
    # Pillow 10.0 can invert the inner fill when adjacent corners meet on fractional pixels.
    d.rounded_rectangle(tuple(map(round, scarf)), radius=int(S * 0.05), fill=gold, outline=navy, width=sw)
    # Little star brooch
    sr = S * 0.036
    sy = cy + S * 0.15
    star = [(cx, sy - sr), (cx + sr * 0.32, sy - sr * 0.32), (cx + sr, sy), (cx + sr * 0.32, sy + sr * 0.32),
            (cx, sy + sr), (cx - sr * 0.32, sy + sr * 0.32), (cx - sr, sy), (cx - sr * 0.32, sy - sr * 0.32)]
    d.polygon(star, fill=cream, outline=navy)

    # Fluffy round chibi head
    head_box = [cx - S * 0.27, cy - S * 0.29, cx + S * 0.27, cy + S * 0.17]
    d.ellipse(head_box, fill=cream, outline=navy, width=sw)

    # Cute fluffy gold hair tuft on forehead
    tuft = [(cx - S * 0.06, cy - S * 0.28), (cx + S * 0.02, cy - S * 0.15), (cx + S * 0.09, cy - S * 0.27)]
    d.polygon(tuft, fill=gold)
    d.line(tuft, fill=navy, width=max(4, sw // 2))

    # Big sparkling blue eyes (automatically detectable by universal eye detector!)
    for side in (-1, 1):
        ex = cx + side * S * 0.105
        ey = cy - S * 0.04
        erx, ery = S * 0.050, S * 0.056
        d.ellipse([ex - erx, ey - ery, ex + erx, ey + ery], fill=navy)
        d.ellipse([ex - erx * 0.82, ey - ery * 0.78, ex + erx * 0.82, ey + ery * 0.84], fill=eye_blue)
        d.ellipse([ex - erx * 0.45, ey - ery * 0.35, ex + erx * 0.45, ey + ery * 0.45], fill=navy)
        # Catchlights
        d.ellipse([ex - erx * 0.55, ey - ery * 0.55, ex - erx * 0.08, ey - ery * 0.08], fill=eye_hi)
        d.ellipse([ex + erx * 0.12, ey + ery * 0.18, ex + erx * 0.40, ey + ery * 0.46], fill=eye_hi)

    # Soft rosy cheeks
    for side in (-1, 1):
        bx = cx + side * S * 0.165
        by = cy + S * 0.035
        d.ellipse([bx - S * 0.042, by - S * 0.022, bx + S * 0.042, by + S * 0.022], fill=blush)

    # Warm happy 'w' smile
    d.arc([cx - S * 0.045, cy + S * 0.015, cx, cy + S * 0.065], start=15, end=175, fill=navy, width=max(4, sw // 2))
    d.arc([cx, cy + S * 0.015, cx + S * 0.045, cy + S * 0.065], start=5, end=165, fill=navy, width=max(4, sw // 2))

    # Little paws resting on scarf
    for side in (-1, 1):
        px = cx + side * S * 0.12
        py = cy + S * 0.25
        d.ellipse([px - S * 0.052, py - S * 0.042, px + S * 0.052, py + S * 0.042], fill=cream_sh, outline=navy, width=max(5, sw * 2 // 3))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.resize((size, size), Image.Resampling.LANCZOS).save(out_path, "PNG")
    return out_path


def _draw_mini_badge(draw: ImageDraw.ImageDraw, kind: str, cx: float, cy: float, r: float, palette: Dict[str, object]):
    outline = hex_to_rgba(str(palette.get("outline", "#1D2038")))
    fill = hex_to_rgba(str(palette.get("fill", "#FAF2D6")))
    accent = hex_to_rgba(str(palette.get("accent", "#E0B24C")))
    w = max(3, int(r * 0.20))

    if kind == "question":
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=fill, outline=outline, width=w)
        draw.arc([cx - r * 0.45, cy - r * 0.58, cx + r * 0.45, cy + r * 0.12], start=190, end=45, fill=accent, width=w + 2)
        draw.line([(cx, cy + r * 0.05), (cx, cy + r * 0.30)], fill=accent, width=w + 2)
        draw.ellipse([cx - w * 0.6, cy + r * 0.45, cx + w * 0.6, cy + r * 0.45 + w * 1.2], fill=accent)
    elif kind == "sweat":
        pts = [(cx, cy - r), (cx + r * 0.65, cy + r * 0.25), (cx, cy + r * 0.85), (cx - r * 0.65, cy + r * 0.25)]
        draw.polygon(pts, fill=(102, 198, 255, 255))
        draw.line(pts + [pts[0]], fill=outline, width=w)
    elif kind == "magnifier":
        draw.line([(cx + r * 0.45, cy + r * 0.45), (cx + r * 1.15, cy + r * 1.15)], fill=outline, width=w + 4)
        draw.line([(cx + r * 0.45, cy + r * 0.45), (cx + r * 1.10, cy + r * 1.10)], fill=accent, width=w)
        draw.ellipse([cx - r * 0.72, cy - r * 0.72, cx + r * 0.72, cy + r * 0.72], fill=(210, 240, 255, 225), outline=outline, width=w + 2)
        draw.ellipse([cx - r * 0.56, cy - r * 0.56, cx + r * 0.56, cy + r * 0.56], outline=accent, width=max(2, w - 1))
    elif kind == "book":
        draw.rounded_rectangle([cx - r, cy - r * 0.68, cx + r, cy + r * 0.68], radius=int(r * 0.2), fill=outline, outline=outline, width=w)
        draw.rectangle([cx - r * 0.82, cy - r * 0.52, cx - r * 0.06, cy + r * 0.50], fill=fill)
        draw.rectangle([cx + r * 0.06, cy - r * 0.52, cx + r * 0.82, cy + r * 0.50], fill=fill)
    elif kind == "pen":
        draw.line([(cx - r * 0.8, cy + r * 0.8), (cx + r * 0.8, cy - r * 0.8)], fill=outline, width=w + 6)
        draw.line([(cx - r * 0.6, cy + r * 0.6), (cx + r * 0.7, cy - r * 0.7)], fill=accent, width=w + 1)
    elif kind == "no_cross":
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(255, 232, 232, 245), outline=outline, width=w)
        draw.line([(cx - r * 0.48, cy - r * 0.48), (cx + r * 0.48, cy + r * 0.48)], fill=(232, 82, 74, 255), width=w + 2)
        draw.line([(cx - r * 0.48, cy + r * 0.48), (cx + r * 0.48, cy - r * 0.48)], fill=(232, 82, 74, 255), width=w + 2)
    elif kind == "cup":
        draw.rounded_rectangle([cx - r * 0.75, cy - r * 0.55, cx + r * 0.75, cy + r * 0.68], radius=int(r * 0.32), fill=fill, outline=outline, width=w)
        draw.ellipse([cx - r * 0.55, cy - r * 0.52, cx + r * 0.55, cy - r * 0.25], fill=(138, 198, 134, 255))
    elif kind == "star":
        ir = r * 0.32
        pts = [(cx, cy - r), (cx + ir, cy - ir), (cx + r, cy), (cx + ir, cy + ir), (cx, cy + r), (cx - ir, cy + ir), (cx - r, cy), (cx - ir, cy - ir)]
        draw.polygon(pts, fill=accent)
        draw.line(pts + [pts[0]], fill=outline, width=max(2, w - 1))
    elif kind == "zzz":
        draw.line([(cx - r * 0.5, cy - r * 0.4), (cx + r * 0.4, cy - r * 0.4), (cx - r * 0.5, cy + r * 0.4), (cx + r * 0.4, cy + r * 0.4)], fill=accent, width=w + 1)
    elif kind == "pin":
        pts = [(cx, cy + r * 0.9), (cx - r * 0.6, cy - r * 0.1), (cx, cy - r * 0.8), (cx + r * 0.6, cy - r * 0.1)]
        draw.polygon(pts, fill=accent)
        draw.ellipse([cx - r * 0.6, cy - r * 0.85, cx + r * 0.6, cy + r * 0.25], fill=accent, outline=outline, width=w)
        draw.ellipse([cx - r * 0.24, cy - r * 0.48, cx + r * 0.24, cy], fill=fill)
    elif kind == "bowl":
        draw.pieslice([cx - r * 0.9, cy - r * 0.35, cx + r * 0.9, cy + r * 0.95], start=0, end=180, fill=fill, outline=outline, width=w)
        draw.ellipse([cx - r * 0.72, cy - r * 0.65, cx + r * 0.72, cy + r * 0.22], fill=(255, 255, 255, 255), outline=outline, width=max(2, w - 1))


def synthesize_17_quick_variants(
    base_sprite: Image.Image,
    states: List[Dict[str, object]],
    palette: Dict[str, object],
    *, portrait_eyes=None, mapped_eyes=None,
) -> Dict[str, Image.Image]:
    """
    Create 17 charming, distinct sticker poses from ONE single transparent sprite (0 AI cost!)
    via tailored pose tilt, squash/stretch, and crisp theme-colored prop badges.
    """
    S = base_sprite.size[0]
    pose_recipe = {
        "Normal":      (0.0,  1.00, 1.00, "star",      (0.20, 0.74)),
        "Help":        (-7.5, 1.00, 1.00, "question",  (0.82, 0.26)),
        "Working":     (4.0,  1.02, 0.97, "star",      (0.78, 0.76)),
        "Busy":        (-5.0, 0.97, 1.03, "sweat",     (0.80, 0.32)),
        "Precision":   (5.0,  1.00, 1.00, "magnifier", (0.76, 0.72)),
        "Text":        (2.0,  1.00, 0.98, "book",      (0.50, 0.82)),
        "HandWriting": (-4.5, 1.00, 1.00, "pen",       (0.24, 0.78)),
        "Unavailable": (6.5,  1.04, 0.96, "no_cross",  (0.22, 0.34)),
        "Vertical":    (0.0,  0.94, 1.05, "star",      (0.50, 0.16)),
        "Horizontal":  (-8.0, 1.06, 0.95, None,        (0.20, 0.50)),
        "Diagonal1":   (-9.5, 1.00, 0.98, "sweat",     (0.78, 0.34)),
        "Diagonal2":   (7.5,  1.02, 0.97, "zzz",       (0.80, 0.24)),
        "Move":        (-5.5, 1.03, 0.97, "bowl",      (0.50, 0.82)),
        "Alternate":   (4.5,  0.98, 1.03, "star",      (0.80, 0.30)),
        "Link":        (-2.5, 1.00, 1.00, "cup",       (0.50, 0.82)),
        "Pin":         (4.0,  1.00, 1.00, "pin",       (0.80, 0.72)),
        "Person":      (-3.0, 1.02, 0.98, "bowl",      (0.52, 0.82)),
    }

    out: Dict[str, Image.Image] = {}
    for st in states:
        key = str(st["key"])
        rot, sx, sy, badge, (bx_r, by_r) = pose_recipe.get(key, (0.0, 1.0, 1.0, None, (0.8, 0.8)))
        nw, nh = max(1, int(round(S * sx))), max(1, int(round(S * sy)))
        im = base_sprite.resize((nw, nh), Image.Resampling.LANCZOS)
        if abs(rot) > 0.1:
            im = im.rotate(rot, resample=Image.Resampling.BICUBIC, expand=True)
        canvas = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        # Fit nicely back onto SxS preserving baseline
        rw, rh = im.size
        scale_back = min((S * 0.94) / max(1, im.width), (S * 0.94) / max(1, im.height), 1.0)
        fw, fh = max(1, int(round(im.width * scale_back))), max(1, int(round(im.height * scale_back)))
        if (fw, fh) != im.size:
            im = im.resize((fw, fh), Image.Resampling.LANCZOS)
        ox = (S - fw) // 2
        oy = int(S * 0.96) - fh
        canvas.alpha_composite(im, (ox, max(0, oy)))

        if portrait_eyes and mapped_eyes is not None:
            # Follow the same stretch, expanded rotation and baseline as the artwork.
            angle = math.radians(rot)
            c, s = math.cos(angle), math.sin(angle)
            points = []
            for ex, ey in portrait_eyes:
                dx, dy = (ex-.5)*nw, (ey-.5)*nh
                x = ox + (.5+(c*dx+s*dy)/rw)*fw
                y = max(0,oy) + (.5+(c*dy-s*dx)/rh)*fh
                points.append([round(256*x/S, 3),round(256*y/S, 3)])
            distance = math.dist(*points)
            mapped_eyes[key] = [pt+[round(distance*.18,2),round(distance*.14,2)] for pt in points]

        if badge:
            draw = ImageDraw.Draw(canvas)
            _draw_mini_badge(draw, badge, S * bx_r, S * by_r, S * 0.11, palette)
        out[key] = canvas
    return out
