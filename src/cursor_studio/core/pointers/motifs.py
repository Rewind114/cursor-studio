"""
23 Original Vector Motifs (`core/pointers/motifs.py`):
- 6 legacy motifs: star, wheat, paw, petal, diamond, dot
- 16 new RC15 motifs: moon, snowflake, butterfly, wings, feather, clover, heart, bow,
  sakura, bell, crown, flame, gem, music_note, cloud, star_ring
- 1 empty option: none

All motifs draw strictly within a local bounding radius `~24 * scale` around `(cx, cy)`
so they auto-adapt inside any pointer silhouette without ever blocking the click tip.
"""

from __future__ import annotations

import math
from typing import Dict, List, Tuple

from PIL import ImageDraw

VALID_MOTIFS: Tuple[str, ...] = (
    "none",
    "star",
    "wheat",
    "paw",
    "petal",
    "diamond",
    "dot",
    "moon",
    "snowflake",
    "butterfly",
    "wings",
    "feather",
    "clover",
    "heart",
    "bow",
    "sakura",
    "bell",
    "crown",
    "flame",
    "gem",
    "music_note",
    "cloud",
    "star_ring",
)

MOTIF_LABELS: Dict[str, Tuple[str, str]] = {
    "none":       ("无装饰", "None"),
    "star":       ("星芒", "Star"),
    "wheat":      ("稻穗", "Wheat"),
    "paw":        ("猫爪", "Paw"),
    "petal":      ("花瓣", "Petal"),
    "diamond":    ("菱晶", "Diamond"),
    "dot":        ("圆点", "Dot"),
    "moon":       ("月亮", "Moon"),
    "snowflake":  ("雪花", "Snowflake"),
    "butterfly":  ("蝴蝶", "Butterfly"),
    "wings":      ("翅膀", "Wings"),
    "feather":    ("羽毛", "Feather"),
    "clover":     ("四叶草", "Clover"),
    "heart":      ("爱心", "Heart"),
    "bow":        ("蝴蝶结", "Ribbon Bow"),
    "sakura":     ("樱花", "Sakura"),
    "bell":       ("铃铛", "Bell"),
    "crown":      ("皇冠", "Crown"),
    "flame":      ("火焰", "Flame"),
    "gem":        ("宝石", "Gem"),
    "music_note": ("音符", "Music Note"),
    "cloud":      ("云朵", "Cloud"),
    "star_ring":  ("星环", "Star Ring"),
}


def _rot(px: float, py: float, cx: float, cy: float, angle_deg: float) -> Tuple[float, float]:
    rad = math.radians(angle_deg)
    ca, sa = math.cos(rad), math.sin(rad)
    dx, dy = px - cx, py - cy
    return (cx + dx * ca - dy * sa, cy + dx * sa + dy * ca)


def _capsule(draw: ImageDraw.ImageDraw, p1: Tuple[float, float], p2: Tuple[float, float], width: float, fill) -> None:
    draw.line([p1, p2], fill=fill, width=max(1, int(round(width))))
    r = width * 0.5
    for p in (p1, p2):
        draw.ellipse([p[0] - r, p[1] - r, p[0] + r, p[1] + r], fill=fill)


def _rot_poly(pts: List[Tuple[float, float]], cx: float, cy: float, scale: float, angle_deg: float = 0.0) -> List[Tuple[float, float]]:
    out = []
    for ux, uy in pts:
        px, py = cx + ux * scale, cy + uy * scale
        out.append(_rot(px, py, cx, cy, angle_deg) if angle_deg else (px, py))
    return out


def draw_motif(
    draw: ImageDraw.ImageDraw,
    motif: str,
    cx: float,
    cy: float,
    scale: float,
    color: Tuple[int, int, int, int],
    *,
    angle_deg: float = -40.0,
    highlight: Tuple[int, int, int, int] = (255, 255, 255, 235),
    outline: Tuple[int, int, int, int] = (29, 32, 56, 220),
) -> None:
    """Draw any of the 23 vector motifs centered at (cx, cy) within radius ~22*scale."""
    m = (motif or "star").strip().lower()
    if m == "none" or scale <= 0.05:
        return

    if m == "wheat":
        stem = 46 * scale
        p0 = _rot(cx - stem * 0.5, cy, cx, cy, angle_deg)
        p1 = _rot(cx + stem * 0.45, cy, cx, cy, angle_deg)
        _capsule(draw, p0, p1, max(2, 3.8 * scale), color)
        for i in range(3):
            t = -0.22 + i * 0.28
            gx = cx + stem * t
            for side in (-1, 1):
                gcx, gcy = gx + 2.5 * scale, cy + side * 8.5 * scale
                rx, ry = 8.0 * scale, 4.2 * scale
                la = math.radians(side * 34.0)
                ca, sa = math.cos(la), math.sin(la)
                poly = []
                for k in range(10):
                    a = 2 * math.pi * k / 10
                    ux, uy = rx * math.cos(a), ry * math.sin(a)
                    poly.append(_rot(gcx + ux * ca - uy * sa, gcy + ux * sa + uy * ca, cx, cy, angle_deg))
                draw.polygon(poly, fill=color)
        tip = [_rot(cx + stem * 0.52 + 8.5 * scale * math.cos(2 * math.pi * k / 10),
                    cy + 4.2 * scale * math.sin(2 * math.pi * k / 10), cx, cy, angle_deg) for k in range(10)]
        draw.polygon(tip, fill=color)

    elif m == "paw":
        rm = 11.5 * scale
        draw.ellipse([cx - rm, cy - rm * 0.55 + 4 * scale, cx + rm, cy + rm * 0.95 + 4 * scale], fill=color)
        for ox, oy in [(-14, -7), (-5, -15), (6, -15), (14, -7)]:
            rt = 5.0 * scale
            draw.ellipse([cx + ox * scale - rt, cy + oy * scale - rt, cx + ox * scale + rt, cy + oy * scale + rt], fill=color)

    elif m == "petal":
        for k in range(5):
            px, py = _rot(cx + 11.5 * scale, cy, cx, cy, k * 72.0 - 90.0)
            r = 7.2 * scale
            draw.ellipse([px - r, py - r, px + r, py + r], fill=color)
        draw.ellipse([cx - 4.8 * scale, cy - 4.8 * scale, cx + 4.8 * scale, cy + 4.8 * scale], fill=highlight)

    elif m == "diamond":
        r = 20 * scale
        draw.polygon([(cx, cy - r), (cx + r * 0.70, cy), (cx, cy + r), (cx - r * 0.70, cy)], fill=color)

    elif m == "dot":
        r = 12 * scale
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=color)

    elif m == "moon":
        # Crisp crescent moon via outer arc + offset inner notch
        pts_out = [(cx + 18 * scale * math.cos(math.radians(a)), cy + 18 * scale * math.sin(math.radians(a))) for a in range(35, 326, 12)]
        pts_in = [(cx + 6.5 * scale + 14.5 * scale * math.cos(math.radians(a)), cy - 1.5 * scale + 14.5 * scale * math.sin(math.radians(a))) for a in range(315, 44, -12)]
        draw.polygon(pts_out + pts_in, fill=color)
        # Tiny companion star dot
        sr = 3.6 * scale
        sx, sy = cx + 11 * scale, cy - 8 * scale
        draw.polygon([(sx, sy - sr), (sx + sr * 0.35, sy - sr * 0.35), (sx + sr, sy), (sx + sr * 0.35, sy + sr * 0.35),
                      (sx, sy + sr), (sx - sr * 0.35, sy + sr * 0.35), (sx - sr, sy), (sx - sr * 0.35, sy - sr * 0.35)], fill=color)

    elif m == "snowflake":
        arm = 20 * scale
        lw = max(2, int(round(3.4 * scale)))
        for k in range(6):
            ang = k * 60.0
            p1 = _rot(cx + arm, cy, cx, cy, ang)
            _capsule(draw, (cx, cy), p1, lw, color)
            mid = _rot(cx + arm * 0.56, cy, cx, cy, ang)
            for s in (-1, 1):
                b = _rot(cx + arm * 0.84, cy + s * arm * 0.28, cx, cy, ang)
                _capsule(draw, mid, b, max(1.5, lw * 0.72), color)
        cr = 4.5 * scale
        draw.ellipse([cx - cr, cy - cr, cx + cr, cy + cr], fill=highlight)

    elif m == "butterfly":
        for side in (-1, 1):
            # Upper wing
            up = _rot_poly([(2, -2), (10, -16), (22, -13), (19, 1), (4, 3)], cx, cy, scale * side if False else scale)
            up = [(cx + side * ux * scale, cy + uy * scale) for ux, uy in [(2, -2), (9, -16), (21, -12), (18, 2), (3, 3)]]
            lo = [(cx + side * ux * scale, cy + uy * scale) for ux, uy in [(2, 2), (15, 4), (16, 15), (7, 17), (2, 8)]]
            draw.polygon(up, fill=color)
            draw.polygon(lo, fill=color)
            # Wing highlight spot
            draw.ellipse([cx + side * 11 * scale - 2.6 * scale, cy - 6 * scale - 2.6 * scale,
                          cx + side * 11 * scale + 2.6 * scale, cy - 6 * scale + 2.6 * scale], fill=highlight)
        _capsule(draw, (cx, cy - 11 * scale), (cx, cy + 13 * scale), max(2, 4.2 * scale), outline)

    elif m == "wings":
        for side in (-1, 1):
            wpts = [(cx + side * ux * scale, cy + uy * scale) for ux, uy in [
                (2, 2), (10, -14), (24, -12), (20, -4), (23, 0), (16, 4), (18, 9), (9, 10), (2, 7)
            ]]
            draw.polygon(wpts, fill=color)
        draw.ellipse([cx - 4.2 * scale, cy - 4.2 * scale, cx + 4.2 * scale, cy + 4.2 * scale], fill=highlight)

    elif m == "feather":
        # Slanted notched plume
        pts = _rot_poly([(-20, 0), (-10, -8), (0, -9), (4, -4), (8, -9), (19, -5), (22, 0), (14, 8), (-6, 9), (-16, 5)],
                        cx, cy, scale, angle_deg)
        draw.polygon(pts, fill=color)
        _capsule(draw, _rot(cx - 22 * scale, cy + 2 * scale, cx, cy, angle_deg),
                 _rot(cx + 18 * scale, cy - 1 * scale, cx, cy, angle_deg), max(1.8, 2.8 * scale), highlight)

    elif m == "clover":
        for ang in (-45, 45, 135, 225):
            px, py = _rot(cx + 9.5 * scale, cy, cx, cy, ang)
            r = 8.2 * scale
            draw.ellipse([px - r, py - r, px + r, py + r], fill=color)
        _capsule(draw, (cx, cy + 6 * scale), (cx + 5 * scale, cy + 20 * scale), max(2, 3.2 * scale), color)
        draw.ellipse([cx - 3.2 * scale, cy - 3.2 * scale, cx + 3.2 * scale, cy + 3.2 * scale], fill=highlight)

    elif m == "heart":
        pts = []
        for k in range(36):
            t = 2 * math.pi * k / 36
            hx = 16 * (math.sin(t) ** 3)
            hy = -(13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t))
            pts.append((cx + hx * 1.15 * scale, cy + hy * 1.15 * scale))
        draw.polygon(pts, fill=color)
        draw.ellipse([cx - 9 * scale, cy - 9 * scale, cx - 3 * scale, cy - 3 * scale], fill=highlight)

    elif m == "bow":
        for side in (-1, 1):
            loop = [(cx + side * ux * scale, cy + uy * scale) for ux, uy in [(2, 0), (18, -12), (22, 0), (18, 11), (2, 3)]]
            tail = [(cx + side * ux * scale, cy + uy * scale) for ux, uy in [(1, 2), (12, 18), (6, 16), (2, 20), (0, 6)]]
            draw.polygon(loop, fill=color)
            draw.polygon(tail, fill=color)
        r = 5.5 * scale
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=highlight, outline=color, width=max(1, int(2 * scale)))

    elif m == "sakura":
        for k in range(5):
            ang = k * 72.0 - 90.0
            # Notched sakura petal
            p = _rot_poly([(0, 0), (-6, -10), (-4, -19), (0, -15), (4, -19), (6, -10)], cx, cy, scale, ang)
            draw.polygon(p, fill=color)
        r = 4.2 * scale
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=highlight)

    elif m == "bell":
        r = 14.5 * scale
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=color)
        # Crown loop & bell slit
        draw.ellipse([cx - 5 * scale, cy - r - 4 * scale, cx + 5 * scale, cy - r + 4 * scale], fill=color)
        _capsule(draw, (cx - 12 * scale, cy + 4 * scale), (cx + 12 * scale, cy + 4 * scale), max(2, 3.0 * scale), outline)
        draw.ellipse([cx - 3.6 * scale, cy + 2 * scale, cx + 3.6 * scale, cy + 9 * scale], fill=outline)
        draw.ellipse([cx - 8 * scale, cy - 8 * scale, cx - 2 * scale, cy - 2 * scale], fill=highlight)

    elif m == "crown":
        pts = _rot_poly([(-18, 12), (-20, -8), (-9, 2), (0, -14), (9, 2), (20, -8), (18, 12)], cx, cy, scale)
        draw.polygon(pts, fill=color)
        for bx, by in [(-20, -9), (0, -15), (20, -9)]:
            draw.ellipse([cx + (bx - 3) * scale, cy + (by - 3) * scale, cx + (bx + 3) * scale, cy + (by + 3) * scale], fill=highlight)

    elif m == "flame":
        outer = _rot_poly([(0, -22), (10, -8), (16, 4), (11, 16), (0, 20), (-12, 16), (-16, 3), (-8, -7), (-5, -14)], cx, cy, scale)
        inner = _rot_poly([(0, -8), (7, 4), (5, 14), (0, 16), (-6, 13), (-7, 3)], cx, cy, scale)
        draw.polygon(outer, fill=color)
        draw.polygon(inner, fill=highlight)

    elif m == "gem":
        outer = _rot_poly([(-12, -16), (12, -16), (20, -4), (0, 20), (-20, -4)], cx, cy, scale)
        top_f = _rot_poly([(-10, -14), (10, -14), (14, -4), (-14, -4)], cx, cy, scale)
        draw.polygon(outer, fill=color)
        draw.polygon(top_f, fill=highlight)

    elif m == "music_note":
        draw.ellipse([cx - 14 * scale, cy + 4 * scale, cx - 2 * scale, cy + 16 * scale], fill=color)
        draw.ellipse([cx + 4 * scale, cy + 0 * scale, cx + 16 * scale, cy + 12 * scale], fill=color)
        _capsule(draw, (cx - 3.5 * scale, cy + 9 * scale), (cx - 3.5 * scale, cy - 13 * scale), max(2, 3.8 * scale), color)
        _capsule(draw, (cx + 14.5 * scale, cy + 5 * scale), (cx + 14.5 * scale, cy - 17 * scale), max(2, 3.8 * scale), color)
        _capsule(draw, (cx - 3.5 * scale, cy - 13 * scale), (cx + 14.5 * scale, cy - 17 * scale), max(2.5, 5.2 * scale), color)

    elif m == "cloud":
        for ox, oy, rr in [(-11, 4, 8.5), (0, -3, 11.0), (11, 4, 8.5), (0, 6, 9.5)]:
            draw.ellipse([cx + (ox - rr) * scale, cy + (oy - rr) * scale, cx + (ox + rr) * scale, cy + (oy + rr) * scale], fill=color)
        draw.ellipse([cx - 6 * scale, cy - 8 * scale, cx + 1 * scale, cy - 2 * scale], fill=highlight)

    elif m == "star_ring":
        # Tilted planetary orbit ellipse + central 4-point star
        ring = [_rot(cx + 21 * scale * math.cos(math.radians(a)), cy + 7 * scale * math.sin(math.radians(a)), cx, cy, -24.0)
                for a in range(0, 361, 15)]
        draw.line(ring, fill=color, width=max(2, int(round(3.4 * scale))))
        r = 12.5 * scale
        ir = r * 0.34
        draw.polygon([(cx, cy - r), (cx + ir, cy - ir), (cx + r, cy), (cx + ir, cy + ir),
                      (cx, cy + r), (cx - ir, cy + ir), (cx - r, cy), (cx - ir, cy - ir)], fill=highlight, outline=color)

    else:  # "star" default
        r = 21 * scale
        ir = r * 0.34
        pts = [
            (cx, cy - r), (cx + ir, cy - ir),
            (cx + r, cy), (cx + ir, cy + ir),
            (cx, cy + r), (cx - ir, cy + ir),
            (cx - r, cy), (cx - ir, cy - ir),
        ]
        draw.polygon(pts, fill=color)
