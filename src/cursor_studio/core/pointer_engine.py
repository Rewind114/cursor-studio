"""
Parameterized multi-style 17-state vector pointer renderer.
Supports 8 built-in styles (chibi_bold, flat_clean, tech_sharp, pixel_retro,
pastel_bubble, ink_brush, neon_cyber, crystal_gem), arbitrary theme palettes,
6 embedded motifs (star, wheat, paw, petal, diamond, dot),
and smooth clockwise spinner rotation for Working (#3) and Busy (#4).
"""

from __future__ import annotations

import math
from functools import lru_cache
from typing import Dict, List, Tuple
from PIL import Image, ImageDraw, ImageFilter

from cursor_studio.core.palette import hex_to_rgba

MASTER_PTR = 256  # Pointer rendered tightly inside a 256x256 local coordinate box


def _mix_rgba(c1: Tuple[int, int, int, int], c2: Tuple[int, int, int, int], t: float) -> Tuple[int, int, int, int]:
    t = max(0.0, min(1.0, t))
    return (
        int(round(c1[0] * (1.0 - t) + c2[0] * t)),
        int(round(c1[1] * (1.0 - t) + c2[1] * t)),
        int(round(c1[2] * (1.0 - t) + c2[2] * t)),
        int(round(c1[3] * (1.0 - t) + c2[3] * t)),
    )


def _draw_sparkle(draw: ImageDraw.ImageDraw, cx: float, cy: float, r: float, color: Tuple[int, int, int, int]) -> None:
    ir = r * 0.24
    pts = [
        (cx, cy - r), (cx + ir, cy - ir),
        (cx + r, cy), (cx + ir, cy + ir),
        (cx, cy + r), (cx - ir, cy + ir),
        (cx - r, cy), (cx - ir, cy - ir),
    ]
    draw.polygon(pts, fill=color)


def _rot(px: float, py: float, cx: float, cy: float, angle_deg: float) -> Tuple[float, float]:
    rad = math.radians(angle_deg)
    ca, sa = math.cos(rad), math.sin(rad)
    dx, dy = px - cx, py - cy
    return (cx + dx * ca - dy * sa, cy + dx * sa + dy * ca)


def _draw_capsule(draw: ImageDraw.ImageDraw, p1: Tuple[float, float], p2: Tuple[float, float], width: float, fill):
    draw.line([p1, p2], fill=fill, width=max(1, int(round(width))))
    r = width * 0.5
    for p in (p1, p2):
        draw.ellipse([p[0] - r, p[1] - r, p[0] + r, p[1] + r], fill=fill)


def _draw_thick_poly(draw: ImageDraw.ImageDraw, pts: List[Tuple[float, float]], width: int, fill, closed: bool = True):
    if len(pts) < 2:
        return
    all_pts = pts + [pts[0]] if closed else pts
    r = width * 0.5
    for i in range(len(all_pts) - 1):
        draw.line([all_pts[i], all_pts[i + 1]], fill=fill, width=max(1, width))
    for p in pts:
        draw.ellipse([p[0] - r, p[1] - r, p[0] + r, p[1] + r], fill=fill)


def _bezier_quad(p0, p1, p2, steps=10):
    pts = []
    for i in range(steps + 1):
        t = i / steps
        u = 1.0 - t
        pts.append((
            u * u * p0[0] + 2 * u * t * p1[0] + t * t * p2[0],
            u * u * p0[1] + 2 * u * t * p1[1] + t * t * p2[1],
        ))
    return pts


def _rounded_poly(vertices: List[Tuple[float, float]], radii: List[float], roundness: float = 1.0) -> List[Tuple[float, float]]:
    if roundness <= 0.08:
        return vertices
    n = len(vertices)
    out = []
    for i in range(n):
        p_prev = vertices[(i - 1) % n]
        p_curr = vertices[i]
        p_next = vertices[(i + 1) % n]
        r = radii[i] * roundness
        v1 = (p_prev[0] - p_curr[0], p_prev[1] - p_curr[1])
        v2 = (p_next[0] - p_curr[0], p_next[1] - p_curr[1])
        l1 = max(1e-3, math.hypot(*v1))
        l2 = max(1e-3, math.hypot(*v2))
        d1 = min(r, l1 * 0.42)
        d2 = min(r, l2 * 0.42)
        a = (p_curr[0] + v1[0] / l1 * d1, p_curr[1] + v1[1] / l1 * d1)
        b = (p_curr[0] + v2[0] / l2 * d2, p_curr[1] + v2[1] / l2 * d2)
        out.extend(_bezier_quad(a, p_curr, b, 8))
    return out


def _draw_motif(draw: ImageDraw.ImageDraw, motif: str, cx: float, cy: float, scale: float, color, angle_deg: float = -40.0):
    """Draw theme emblem inside Arrow / Spinner / Pencil."""
    if motif == "wheat":
        stem = 46 * scale
        p0 = _rot(cx - stem * 0.5, cy, cx, cy, angle_deg)
        p1 = _rot(cx + stem * 0.45, cy, cx, cy, angle_deg)
        _draw_capsule(draw, p0, p1, max(2, 3.8 * scale), color)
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
        tip = []
        for k in range(10):
            a = 2 * math.pi * k / 10
            tip.append(_rot(cx + stem * 0.52 + 8.5 * scale * math.cos(a), cy + 4.2 * scale * math.sin(a), cx, cy, angle_deg))
        draw.polygon(tip, fill=color)
    elif motif == "paw":
        r_main = 12 * scale
        draw.ellipse([cx - r_main, cy - r_main * 0.6 + 4 * scale, cx + r_main, cy + r_main * 1.0 + 4 * scale], fill=color)
        for ox, oy in [(-14, -8), (-5, -16), (6, -16), (14, -8)]:
            rt = 5.2 * scale
            draw.ellipse([cx + ox * scale - rt, cy + oy * scale - rt, cx + ox * scale + rt, cy + oy * scale + rt], fill=color)
    elif motif == "petal":
        for k in range(5):
            ang = k * 72.0 - 90.0
            px, py = _rot(cx + 12 * scale, cy, cx, cy, ang)
            r = 7.5 * scale
            draw.ellipse([px - r, py - r, px + r, py + r], fill=color)
        draw.ellipse([cx - 5 * scale, cy - 5 * scale, cx + 5 * scale, cy + 5 * scale], fill=(255, 255, 255, 240))
    elif motif == "diamond":
        r = 20 * scale
        pts = [(cx, cy - r), (cx + r * 0.72, cy), (cx, cy + r), (cx - r * 0.72, cy)]
        draw.polygon(pts, fill=color)
    elif motif == "dot":
        r = 12 * scale
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=color)
    else:  # "star" default
        r = 22 * scale
        ir = r * 0.34
        pts = [
            (cx, cy - r), (cx + ir, cy - ir),
            (cx + r, cy), (cx + ir, cy + ir),
            (cx, cy + r), (cx - ir, cy + ir),
            (cx - r, cy), (cx - ir, cy - ir),
        ]
        draw.polygon(pts, fill=color)


# Normalized hotspots inside the [0..256, 0..256] local pointer box (will be scaled by P/256!)
POINTER_HOTSPOTS_256: Dict[str, Tuple[float, float]] = {
    "Normal":      (22.0, 14.0),
    "Help":        (18.0, 14.0),
    "Working":     (16.0, 14.0),
    "Busy":        (128.0, 128.0),
    "Precision":   (128.0, 128.0),
    "Text":        (128.0, 128.0),
    "HandWriting": (14.0, 14.0),
    "Unavailable": (128.0, 128.0),
    "Vertical":    (128.0, 128.0),
    "Horizontal":  (128.0, 128.0),
    "Diagonal1":   (128.0, 128.0),
    "Diagonal2":   (128.0, 128.0),
    "Move":        (128.0, 128.0),
    "Alternate":   (128.0, 14.0),
    "Link":        (104.0, 16.0),
    "Pin":         (84.0, 16.0),
    "Person":      (80.0, 16.0),
}


POINTER_VERSION = 3


def pointer_revision(key, style, layout=None):
    if layout:
        return {"pointer_version": POINTER_VERSION, "layout": layout}
    if key == "Text" and style == "chibi_bold":
        return {}
    return {"pointer_version": POINTER_VERSION}


def pointer_moves(state):
    return state["key"] in ("HandWriting", "Precision") or bool(state.get("animated_pointer"))


def render_pointer_icon(state_key, palette, style_name="chibi_bold", motif="star",
                        spinner_angle_deg=15.0, out_size=256):
    # Only paint inputs belong in this bounded cache. Never cache a user's artwork.
    colors = tuple((k, str(palette[k])) for k in ("outline","fill","accent","accent_dark","highlight") if k in palette)
    image, hs = _cached_icon(state_key, colors, style_name, motif, spinner_angle_deg % 360, out_size)
    return image.copy(), hs


@lru_cache(maxsize=144)
def _cached_icon(key, colors, style, motif, angle, size):
    return _render_icon(key, dict(colors), style, motif, angle, size)


def _render_icon(
    state_key: str,
    palette: Dict[str, object],
    style_name: str = "chibi_bold",
    motif: str = "star",
    spinner_angle_deg: float = 15.0,
    out_size: int = 256,
) -> Tuple[Image.Image, Tuple[float, float]]:
    """
    Render one of the 17 vector pointer icons on a 2x-supersampled canvas, returning:
    - RGBA PIL Image of size (out_size, out_size)
    - exact hotspot (hx, hy) in `out_size` pixel coordinates
    """
    style_cfg = {
        "chibi_bold":    (1.00, 1.00, 0),
        "flat_clean":    (0.65, 0.75, 0),
        "tech_sharp":    (0.75, 0.18, 0),
        "pixel_retro":   (0.95, 0.30, 26),
        "pastel_bubble": (0.92, 1.32, 0),
        "ink_brush":     (0.85, 0.34, 0),
        "neon_cyber":    (0.84, 0.22, 0),
        "crystal_gem":   (0.78, 0.10, 0),
    }.get(style_name, (1.00, 1.00, 0))
    stroke_mul, roundness, pixel_grid = style_cfg

    outline = hex_to_rgba(str(palette.get("outline", "#1D2038")))
    fill = hex_to_rgba(str(palette.get("fill", "#FAF2D6")))
    accent = hex_to_rgba(str(palette.get("accent", "#E0B24C")))
    accent_dark = hex_to_rgba(str(palette.get("accent_dark", "#C48E2E")))
    hi = hex_to_rgba(str(palette.get("highlight", "#FFFBF0")))

    # Style-specific palette treatments for rich visual distinction
    neon_rim = accent
    if style_name == "pastel_bubble":
        outline = _mix_rgba(outline, accent_dark, 0.36)
        fill = _mix_rgba(fill, (255, 255, 255, 255), 0.42)
        accent = _mix_rgba(accent, (255, 240, 248, 255), 0.26)
        hi = (255, 255, 255, 245)
    elif style_name == "ink_brush":
        outline = _mix_rgba((24, 24, 34, 255), outline, 0.55)
        fill = _mix_rgba((250, 246, 236, 255), fill, 0.55)
        # Preserve the character's chosen accent & accent_dark hues cleanly (no muddy hue mixing);
        # gilded antique-gold is applied separately to the inner calligraphy hairline trim.
        ink_gold = (204, 164, 82, 255)
    elif style_name == "neon_cyber":
        neon_rim = _mix_rgba(accent, (110, 245, 255, 255), 0.34)
        outline = neon_rim
        fill = (22, 26, 46, 255)
        accent = _mix_rgba(neon_rim, (255, 255, 255, 255), 0.16)
        accent_dark = _mix_rgba(neon_rim, (255, 255, 255, 255), 0.42)
        hi = (36, 42, 72, 255)
    elif style_name == "crystal_gem":
        fill = _mix_rgba(fill, (236, 246, 255, 255), 0.45)
        hi = (255, 255, 255, 245)

    # Draw at 512x512 (2x of 256 local box) for crisp anti-aliasing
    S = 512
    stroke = max(6, int(round(18 * stroke_mul)))
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    def draw_arrow(ox=0.0, oy=0.0, sc=1.0):
        if style_name == "ink_brush":
            raw_verts = [(40, 22), (414, 238), (222, 274), (176, 326), (78, 446)]
            raw_radii = [10, 22, 26, 28, 16]
        elif style_name == "crystal_gem":
            raw_verts = [(42, 24), (406, 244), (220, 286), (66, 438)]
            raw_radii = [8, 12, 14, 10]
        elif style_name == "pastel_bubble":
            raw_verts = [(52, 34), (392, 254), (218, 302), (74, 428)]
            raw_radii = [34, 48, 66, 48]
        else:
            raw_verts = [(44, 28), (398, 256), (210, 294), (62, 434)]
            raw_radii = [20, 36, 54, 36]
        verts = [(ox + x * sc, oy + y * sc) for x, y in raw_verts]
        poly = _rounded_poly(verts, [r * sc for r in raw_radii], roundness)
        draw.polygon(poly, fill=outline)
        _draw_thick_poly(draw, poly, int(stroke * 1.9 * sc), outline, closed=True)
        draw.polygon(poly, fill=fill)

        if style_name == "crystal_gem":
            # Two-tone crystalline split facet along the main diagonal spine
            tip = (ox + 42 * sc, oy + 24 * sc)
            right_v = (ox + 406 * sc, oy + 244 * sc)
            mid_v = (ox + 220 * sc, oy + 286 * sc)
            bot_v = (ox + 66 * sc, oy + 438 * sc)
            light_facet = _mix_rgba(fill, (255, 255, 255, 255), 0.55)
            gem_facet = _mix_rgba(fill, accent, 0.42)
            deep_facet = _mix_rgba(accent, accent_dark, 0.35)
            draw.polygon([tip, right_v, mid_v], fill=light_facet)
            draw.polygon([tip, mid_v, bot_v], fill=gem_facet)
            draw.polygon([(ox + 78 * sc, oy + 412 * sc), mid_v, right_v, (ox + 356 * sc, oy + 244 * sc), (ox + 216 * sc, oy + 272 * sc)], fill=deep_facet)
            draw.line([tip, mid_v], fill=(255, 255, 255, 235), width=max(3, int(7 * sc)))
            _draw_thick_poly(draw, poly, int(stroke * 1.1 * sc), outline, closed=True)
            _draw_motif(draw, motif, ox + 158 * sc, oy + 228 * sc, scale=1.95 * sc, color=accent_dark)
            _draw_sparkle(draw, ox + 106 * sc, oy + 106 * sc, 24 * sc, (255, 255, 255, 250))
        elif style_name == "neon_cyber":
            # Dark obsidian core + bright neon bevel + luminous rim + crisp white inner hairline
            inner_bevel = _rounded_poly(
                [(ox + x * sc, oy + y * sc) for x, y in [(78, 392), (206, 272), (356, 248), (356, 266), (210, 294), (72, 416)]],
                [14 * sc] * 6,
                roundness,
            )
            draw.polygon(inner_bevel, fill=_mix_rgba(fill, neon_rim, 0.42))
            _draw_thick_poly(draw, poly, int(stroke * 1.25 * sc), neon_rim, closed=True)
            _draw_thick_poly(draw, poly, max(3, int(stroke * 0.36 * sc)), (240, 252, 255, 255), closed=True)
            _draw_motif(draw, motif, ox + 165 * sc, oy + 225 * sc, scale=2.1 * sc, color=neon_rim)
        elif style_name == "ink_brush":
            # Gilded double hairline inside Xuan-paper blade + vibrant character accent motif
            inset = [(ox + x * sc, oy + y * sc) for x, y in [(76, 68), (354, 234), (214, 260), (168, 304), (96, 392)]]
            _draw_thick_poly(draw, _rounded_poly(inset, [8 * sc] * 5, roundness), max(3, int(7 * sc)), ink_gold, closed=True)
            _draw_thick_poly(draw, poly, int(stroke * 1.15 * sc), outline, closed=True)
            _draw_motif(draw, motif, ox + 162 * sc, oy + 222 * sc, scale=2.05 * sc, color=accent)
        elif style_name == "pastel_bubble":
            # Soft candy inner blush + glossy bubble pill highlight
            bevel = _rounded_poly(
                [(ox + x * sc, oy + y * sc) for x, y in [(84, 386), (212, 278), (346, 252), (346, 272), (218, 302), (82, 412)]],
                [24 * sc] * 6,
                roundness,
            )
            draw.polygon(bevel, fill=accent)
            _draw_capsule(draw, (ox + 102 * sc, oy + 96 * sc), (ox + 186 * sc, oy + 146 * sc), 18 * sc, (255, 255, 255, 235))
            r_dot = 10 * sc
            draw.ellipse([ox + 216 * sc - r_dot, oy + 166 * sc - r_dot, ox + 216 * sc + r_dot, oy + 166 * sc + r_dot], fill=(255, 255, 255, 235))
            _draw_thick_poly(draw, poly, int(stroke * 1.15 * sc), outline, closed=True)
            _draw_motif(draw, motif, ox + 164 * sc, oy + 236 * sc, scale=2.0 * sc, color=accent_dark)
        else:
            # Inner accent bevel along bottom edge (classic chibi_bold / flat_clean / tech_sharp / pixel_retro)
            bevel = _rounded_poly(
                [(ox + x * sc, oy + y * sc) for x, y in [(78, 392), (206, 272), (356, 248), (356, 266), (210, 294), (72, 416)]],
                [16 * sc] * 6,
                roundness,
            )
            draw.polygon(bevel, fill=accent)
            if style_name == "tech_sharp":
                draw.line([(ox + 68 * sc, oy + 62 * sc), (ox + 266 * sc, oy + 186 * sc)], fill=hi, width=max(3, int(8 * sc)))
            _draw_thick_poly(draw, poly, int(stroke * 1.15 * sc), outline, closed=True)
            _draw_motif(draw, motif, ox + 165 * sc, oy + 225 * sc, scale=2.1 * sc, color=accent_dark)

    def draw_ring(cx, cy, ro, ri, start_deg, span_deg, m_scale, ow):
        draw.ellipse([cx - ro - ow * 0.5, cy - ro - ow * 0.5, cx + ro + ow * 0.5, cy + ro + ow * 0.5], fill=outline)
        draw.ellipse([cx - ro, cy - ro, cx + ro, cy + ro], fill=fill)
        steps = max(24, int(span_deg / 3))
        po, pi = [], []
        for i in range(steps + 1):
            a = math.radians(start_deg + span_deg * (i / steps))
            po.append((cx + ro * math.cos(a), cy + ro * math.sin(a)))
            pi.append((cx + ri * math.cos(a), cy + ri * math.sin(a)))
        draw.polygon(po + list(reversed(pi)), fill=accent)
        mid_r, cap_r = (ro + ri) * 0.5, (ro - ri) * 0.5
        for deg in (start_deg, start_deg + span_deg):
            a = math.radians(deg)
            ex, ey = cx + mid_r * math.cos(a), cy + mid_r * math.sin(a)
            draw.ellipse([ex - cap_r, ey - cap_r, ex + cap_r, ey + cap_r], fill=accent)
        draw.ellipse([cx - ro - ow * 0.5, cy - ro - ow * 0.5, cx + ro + ow * 0.5, cy + ro + ow * 0.5], outline=outline, width=ow)
        draw.ellipse([cx - ri - ow * 0.45, cy - ri - ow * 0.45, cx + ri + ow * 0.45, cy + ri + ow * 0.45], fill=outline)
        ric = max(2.0, ri - ow * 0.38)
        draw.ellipse([cx - ric, cy - ric, cx + ric, cy + ric], fill=hi)
        _draw_motif(draw, motif, cx, cy, scale=m_scale, color=accent_dark)

    def draw_dbl_arrow(angle_deg, single_up=False):
        cx, cy = 256.0, 256.0
        # Preserve the tip coordinates and differentiate the neck and head profiles.
        half = 216.
        sh, hh, hl = {
            "flat_clean": (24, 92, 86), "tech_sharp": (30, 100, 142),
            "pixel_retro": (40, 80, 112), "pastel_bubble": (49, 96, 109),
            "ink_brush": (20, 68, 145), "neon_cyber": (32, 107, 132),
            "crystal_gem": (26, 84, 124)
        }.get(style_name, (34, 88, 102))
        if single_up:
            raw = [(half, 0), (half - hl, -hh), (half - hl, -sh), (-half, -sh), (-half, sh), (half - hl, sh), (half - hl, hh)]
            rad = [16, 16, 6, 26, 26, 6, 16]
        else:
            raw = [
                (half, 0), (half - hl, -hh), (half - hl, -sh), (-half + hl, -sh), (-half + hl, -hh),
                (-half, 0), (-half + hl, hh), (-half + hl, sh), (half - hl, sh), (half - hl, hh),
            ]
            rad = [16, 16, 6, 6, 16, 16, 16, 6, 6, 16]
        verts = [_rot(cx + x, cy + y, cx, cy, angle_deg) for x, y in raw]
        poly = _rounded_poly(verts, rad, roundness)
        draw.polygon(poly, fill=outline)
        _draw_thick_poly(draw, poly, int(stroke * 1.85), outline, closed=True)
        draw.polygon(poly, fill=fill)
        h1 = _rounded_poly([_rot(cx + x, cy + y, cx, cy, angle_deg) for x, y in [(half, 0), (half - hl, -hh), (half - hl, hh)]], [16, 16, 16], roundness)
        draw.polygon(h1, fill=accent)
        if not single_up:
            h2 = _rounded_poly([_rot(cx + x, cy + y, cx, cy, angle_deg) for x, y in [(-half, 0), (-half + hl, -hh), (-half + hl, hh)]], [16, 16, 16], roundness)
            draw.polygon(h2, fill=accent)
        _draw_thick_poly(draw, poly, int(stroke * 1.1), outline, closed=True)

    def draw_hand(ox=0.0, oy=0.0, sc=1.0):
        def body(col, pad):
            draw.rounded_rectangle([ox + 112 * sc - pad, oy + 206 * sc - pad, ox + 344 * sc + pad, oy + 382 * sc + pad], radius=int(82 * sc * max(0.3, roundness) + pad), fill=col)
            _draw_capsule(draw, (ox + 186 * sc, oy + 64 * sc), (ox + 186 * sc, oy + 248 * sc), 74 * sc + 2 * pad, col)
            _draw_capsule(draw, (ox + 104 * sc, oy + 228 * sc), (ox + 150 * sc, oy + 306 * sc), 68 * sc + 2 * pad, col)
            for fx, ft, fb in [(248, 184, 264), (298, 198, 276), (344, 222, 296)]:
                _draw_capsule(draw, (ox + fx * sc, oy + ft * sc), (ox + fx * sc, oy + fb * sc), 56 * sc + 2 * pad, col)
        body(outline, stroke * 1.05 * sc)
        body(fill, 0)
        lw = max(4, int(stroke * 0.72 * sc))
        _draw_capsule(draw, (ox + 222 * sc, oy + 166 * sc), (ox + 222 * sc, oy + 252 * sc), lw, outline)
        _draw_capsule(draw, (ox + 274 * sc, oy + 178 * sc), (ox + 274 * sc, oy + 258 * sc), lw, outline)
        _draw_capsule(draw, (ox + 320 * sc, oy + 200 * sc), (ox + 320 * sc, oy + 266 * sc), lw, outline)
        pad = stroke * 0.95 * sc
        cx0, cx1, cy0, cy1 = ox + 130 * sc, ox + 322 * sc, oy + 368 * sc, oy + 448 * sc
        draw.rounded_rectangle([cx0 - pad, cy0 - pad, cx1 + pad, cy1 + pad], radius=int(24 * sc + pad * 0.4), fill=outline)
        draw.rounded_rectangle([cx0, cy0, cx1, cy1], radius=int(18 * sc), fill=fill)
        sr = 18 * sc
        for sx in (ox + 184 * sc, ox + 268 * sc):
            sy = (cy0 + cy1) * 0.5
            draw.rounded_rectangle([sx - sr - 5 * sc, sy - sr - 5 * sc, sx + sr + 5 * sc, sy + sr + 5 * sc], radius=int(8 * sc), fill=outline)
            draw.rounded_rectangle([sx - sr, sy - sr, sx + sr, sy + sr], radius=int(6 * sc), fill=accent)

        # A recognizable cuff or palm detail away from the fingertip.
        def at(x, y):
            return ox + x*sc, oy + y*sc
        if style_name in ("tech_sharp","neon_cyber"):
            draw.line([at(142,288),at(205,348),at(256,348),at(311,294)], accent, int(24*sc))
        elif style_name == "pastel_bubble":
            for x,y,r in ((228,325,34),(177,286,16),(228,273,16),(279,286,16)):
                draw.ellipse([at(x-r,y-r),at(x+r,y+r)], fill=accent)
        elif style_name == "crystal_gem":
            draw.polygon([at(224,262),at(275,311),at(224,360),at(173,311)], fill=accent, outline=outline, width=9)
        elif style_name == "ink_brush":
            draw.rectangle([at(192,273),at(261,345)], fill=accent)
            draw.line([at(206,288),at(243,288),at(243,327),at(215,327)], fill=fill,width=9)

    if state_key == "Normal":
        draw_arrow(0, 0, 1.0)
    elif state_key == "Help":
        draw_arrow(-10, 0, 0.94)
        # Question mark badge at upper-right
        qcx, qcy = 420.0, 126.0
        pts = [(qcx + 40 * math.cos(math.radians(d)), qcy - 34 + 40 * math.sin(math.radians(d))) for d in range(195, 400, 14)]
        pts += [(qcx + 14, qcy + 10), (qcx, qcy + 26), (qcx, qcy + 44)]
        _draw_thick_poly(draw, pts, int(stroke * 2.7), outline, closed=False)
        draw.ellipse([qcx - 24, qcy + 66, qcx + 24, qcy + 114], fill=outline)
        _draw_thick_poly(draw, pts, int(stroke * 1.4), accent, closed=False)
        draw.ellipse([qcx - 13, qcy + 77, qcx + 13, qcy + 103], fill=accent)
    elif state_key == "Working":
        draw_arrow(-14, 0, 0.90)
        draw_ring(410, 128, 86, 56, spinner_angle_deg, 130.0, 1.05, max(5, int(stroke * 0.7)))
    elif state_key == "Busy":
        # The center stays registered while the outer indicator travels.
        segments = {"tech_sharp": 8, "pixel_retro": 12, "neon_cyber": 3,
                    "crystal_gem": 6, "pastel_bubble": 9}.get(style_name)
        if segments:
            draw.ellipse((97, 97, 415, 415), fill=fill, outline=outline, width=stroke)
            for i in range(segments):
                angle = spinner_angle_deg + i*360/segments
                color = accent if i < max(1, segments//3) else fill
                if style_name in ("tech_sharp", "neon_cyber"):
                    for width, ink in ((64, outline), (38, color)):
                        inset = 52 + (64-width)//2
                        draw.arc((inset, inset, S-inset, S-inset), angle, angle+316/segments,
                                 fill=ink, width=width)
                else:
                    x, y = _rot(440, 256, 256, 256, angle)
                    size = 43 if i == 0 else 33
                    if style_name == "crystal_gem":
                        poly = [(x-size,y),(x,y-size),(x+size,y),(x,y+size)]
                        draw.polygon(poly, fill=color, outline=outline, width=10)
                    else:
                        draw.rounded_rectangle((x-size,y-size,x+size,y+size),
                                               1 if pixel_grid else size, color, outline, 11)
            _draw_motif(draw, motif, 256, 256, scale=2.2, color=accent_dark)
        elif style_name == "ink_brush":
            for j in range(90):
                x, y = _rot(429, 256, 256, 256, spinner_angle_deg+j*3.8)
                radius = 4 + .42*j
                draw.ellipse((x-radius,y-radius,x+radius,y+radius), fill=outline if j<74 else accent)
            _draw_motif(draw, motif, 256, 256, scale=2.4, color=ink_gold)
        elif style_name == "flat_clean":
            draw.arc((54,54,458,458), spinner_angle_deg, spinner_angle_deg+285, outline, 58)
            draw.arc((64,64,448,448), spinner_angle_deg+3, spinner_angle_deg+282, accent, 38)
        else:
            draw_ring(256, 256, 206, 136, spinner_angle_deg, 135.0, 2.55, stroke)
    elif state_key == "Precision":
        pulse = math.sin(math.radians(spinner_angle_deg-15))
        for angle in range(0, 360, 90):
            def axis(u, v):
                return _rot(256+u, 256+v, 256, 256, angle)

            reach = 190 + 21*pulse
            if style_name in ("tech_sharp", "neon_cyber"):
                edge = reach*.81
                pts = [axis(edge, 48), axis(edge, edge), axis(48, edge)]
                for width, color in ((58, outline), (31, fill)):
                    draw.line(pts, fill=color, width=width, joint="curve")
                if style_name == "neon_cyber":
                    draw.line([axis(65,0),axis(reach,0)], fill=accent, width=22)
            elif style_name in ("ink_brush", "crystal_gem"):
                pts = [axis(46,0),axis(reach*.72,-44),axis(reach+18,0),axis(reach*.72,44)]
                draw.polygon(pts, fill=accent, outline=outline, width=12)
                draw.line([axis(68,0),axis(reach-9,0)], fill=hi, width=9)
                if style_name == "ink_brush":
                    draw.arc((118,118,394,394), angle+12, angle+70, ink_gold, 16)
            else:
                width = 48 if style_name == "flat_clean" else 81
                for thickness, color in ((width+2*stroke, outline), (width, fill)):
                    draw.line([axis(36,0),axis(reach,0)], color, thickness)
                x,y = axis(reach-22,0)
                rad = 46 if style_name == "pastel_bubble" else width//2
                draw.rounded_rectangle((x-rad,y-rad,x+rad,y+rad),
                                       rad if roundness >= 1 else 1, accent, outline, 10)
        draw.ellipse((226,226,286,286), fill=accent, outline=outline, width=11)
    elif state_key == "Text":
        cx, cy, hh, pad = 256, 256, 212, stroke * .95
        sw, fw, fh = {"flat_clean": (22,100,39), "ink_brush": (20,138,48),
                      "pastel_bubble": (45,115,83), "pixel_retro": (38,97,60),
                      "tech_sharp": (28,145,42), "neon_cyber": (24,124,54),
                      "crystal_gem": (33,98,70)}.get(style_name, (36,114,62))
        r_c = int(26 * max(0.25, roundness))
        draw.rounded_rectangle([cx - sw - pad, cy - hh - pad, cx + sw + pad, cy + hh + pad], radius=r_c, fill=outline)
        draw.rounded_rectangle([cx - fw - pad, cy - hh - pad, cx + fw + pad, cy - hh + fh + pad], radius=r_c, fill=outline)
        draw.rounded_rectangle([cx - fw - pad, cy + hh - fh - pad, cx + fw + pad, cy + hh + pad], radius=r_c, fill=outline)
        draw.rectangle([cx - sw, cy - hh + fh - 6, cx + sw, cy + hh - fh + 6], fill=fill)
        draw.rounded_rectangle([cx - fw, cy - hh, cx + fw, cy - hh + fh], radius=max(4, r_c - 6), fill=accent)
        draw.rounded_rectangle([cx - fw, cy + hh - fh, cx + fw, cy + hh], radius=max(4, r_c - 6), fill=accent)
    elif state_key == "HandWriting":
        # In the 2x drawing space the nib is always at (28,28). Only the barrel glints.
        def pen(u, v):
            return _rot(28+u, 28+v, 28, 28, 45)

        def shape(vertices, color):
            draw.polygon([pen(u,v) for u,v in vertices], fill=color, outline=outline, width=stroke)

        radius = {"flat_clean": 46, "tech_sharp": 58, "pixel_retro": 78,
                  "pastel_bubble": 89, "ink_brush": 49, "neon_cyber": 62,
                  "crystal_gem": 76}.get(style_name, 72)
        if style_name == "ink_brush":
            hair = _bezier_quad(pen(0,0), pen(185,-166), pen(240,0))
            hair += _bezier_quad(pen(240,0), pen(115,145), pen(0,0))
            draw.polygon(hair, fill=outline)
            draw.line([pen(80,-18),pen(136,-42),pen(188,-26)], fill=ink_gold, width=13)
            start = 190
        else:
            start = 131
            shape([(0,0),(start,-radius),(start,radius)], fill)
            draw.polygon([pen(0,0),pen(60,-31),pen(60,31)], fill=outline)
        if style_name in ("tech_sharp","neon_cyber","crystal_gem"):
            shape([(start,0),(start+53,-radius),(484,-radius),(584,0),(484,radius),
                   (start+53,radius)], fill)
            shape([(start+24,0),(274,-radius),(540,0),(274,radius)], accent)
            if style_name == "crystal_gem":
                draw.polygon([pen(256,0),pen(280,-46),pen(460,0)], fill=hi)
            else:
                for offset in (350,405,460):
                    draw.line([pen(offset,-radius),pen(offset-44,radius)], fill=outline, width=18)
        else:
            shape([(start,-radius),(562,-radius),(562,radius),(start,radius)], accent)
            draw.line([pen(465,-radius),pen(465,radius)], fill=outline, width=28)
            if style_name == "pastel_bubble":
                _draw_capsule(draw, pen(504,0), pen(526,0), 185, outline)
                _draw_capsule(draw, pen(504,0), pen(526,0), 155, fill)
            if style_name == "chibi_bold":
                _draw_motif(draw, motif, *pen(310,8), scale=1.65, color=fill)
        shine = 335 + 86*math.sin(math.radians(spinner_angle_deg-15))
        _draw_capsule(draw, pen(shine-41,-radius*.48), pen(shine+41,-radius*.48), 21,
                      (255,255,255,245))
    elif state_key == "Unavailable":
        cx, cy, ro, pad = 256, 256, 200, stroke * .55
        ri = {"flat_clean": 153, "ink_brush": 161, "tech_sharp": 119,
              "pastel_bubble": 112, "crystal_gem": 124}.get(style_name, 134)
        draw.ellipse([cx - ro - pad, cy - ro - pad, cx + ro + pad, cy + ro + pad], fill=outline)
        draw.ellipse([cx - ro, cy - ro, cx + ro, cy + ro], fill=fill)
        draw.ellipse([cx - ri - pad, cy - ri - pad, cx + ri + pad, cy + ri + pad], fill=outline)
        hm = Image.new("L", (S, S), 255)
        ImageDraw.Draw(hm).ellipse([cx - ri + pad * 0.6, cy - ri + pad * 0.6, cx + ri - pad * 0.6, cy + ri - pad * 0.6], fill=0)
        img.putalpha(Image.composite(img.getchannel("A"), Image.new("L", (S, S), 0), hm))
        draw = ImageDraw.Draw(img)
        p1 = _rot(cx - ri - 34, cy, cx, cy, 45)
        p2 = _rot(cx + ri + 34, cy, cx, cy, 45)
        _draw_capsule(draw, p1, p2, stroke * 4.2, outline)
        _draw_capsule(draw, p1, p2, stroke * 2.4, accent)
        draw.ellipse([cx - ro - pad, cy - ro - pad, cx + ro + pad, cy + ro + pad], outline=outline, width=stroke)
    elif state_key == "Vertical":
        draw_dbl_arrow(90.0)
    elif state_key == "Horizontal":
        draw_dbl_arrow(0.0)
    elif state_key == "Diagonal1":
        draw_dbl_arrow(45.0)
    elif state_key == "Diagonal2":
        draw_dbl_arrow(-45.0)
    elif state_key == "Move":
        cx, cy, half, sh, hh, hl = 256, 256, 214, 34, 78, 92
        raw = [
            (0, -half), (hh, -half + hl), (sh, -half + hl), (sh, -sh),
            (half - hl, -sh), (half - hl, -hh), (half, 0), (half - hl, hh), (half - hl, sh), (sh, sh),
            (sh, half - hl), (hh, half - hl), (0, half), (-hh, half - hl), (-sh, half - hl), (-sh, sh),
            (-half + hl, sh), (-half + hl, hh), (-half, 0), (-half + hl, -hh), (-half + hl, -sh), (-sh, -sh),
            (-sh, -half + hl), (-hh, -half + hl),
        ]
        poly = _rounded_poly([(cx + x, cy + y) for x, y in raw], [14] * len(raw), roundness)
        draw.polygon(poly, fill=outline)
        _draw_thick_poly(draw, poly, int(stroke * 1.8), outline, closed=True)
        draw.polygon(poly, fill=fill)
        for tri in [
            [(0, -half), (hh, -half + hl), (-hh, -half + hl)],
            [(0, half), (hh, half - hl), (-hh, half - hl)],
            [(half, 0), (half - hl, -hh), (half - hl, hh)],
            [(-half, 0), (-half + hl, -hh), (-half + hl, hh)],
        ]:
            draw.polygon(_rounded_poly([(cx + x, cy + y) for x, y in tri], [14, 12, 12], roundness), fill=accent)
        _draw_thick_poly(draw, poly, int(stroke * 1.05), outline, closed=True)
    elif state_key == "Alternate":
        draw_dbl_arrow(-90.0, single_up=True)
    elif state_key == "Link":
        draw_hand(22, 12, 0.98)
    elif state_key == "Pin":
        draw_hand(-12, 22, 0.88)
        pcx, pcy = 414.0, 126.0
        pts = [(pcx + 56 * math.cos(math.radians(d)), pcy - 20 + 56 * math.sin(math.radians(d))) for d in range(155, 386, 12)]
        pts.append((pcx, pcy + 84))
        _draw_thick_poly(draw, pts, int(stroke * 1.7), outline, closed=True)
        draw.polygon(pts, fill=accent)
        _draw_thick_poly(draw, pts, int(stroke * 0.95), outline, closed=True)
        draw.ellipse([pcx - 26, pcy - 46, pcx + 26, pcy + 6], fill=outline)
        draw.ellipse([pcx - 15, pcy - 35, pcx + 15, pcy - 5], fill=fill)
    elif state_key == "Person":
        draw_hand(-18, 22, 0.88)
        pcx, pcy, pad = 414.0, 126.0, stroke * 0.85
        draw.ellipse([pcx - 36 - pad, pcy - 80 - pad, pcx + 36 + pad, pcy - 8 + pad], fill=outline)
        draw.rounded_rectangle([pcx - 62 - pad, pcy + 4 - pad, pcx + 62 + pad, pcy + 78 + pad], radius=46, fill=outline)
        draw.ellipse([pcx - 36, pcy - 80, pcx + 36, pcy - 8], fill=accent)
        draw.rounded_rectangle([pcx - 62, pcy + 4, pcx + 62, pcy + 78], radius=38, fill=accent)
        draw.rounded_rectangle([pcx - 18, pcy + 30, pcx + 18, pcy + 64], radius=8, fill=fill)
    else:
        draw_arrow(0, 0, 1.0)

    if style_name == "neon_cyber":
        # Crisp dark outer halo + vibrant neon glow so cyber icons pop on BOTH light and dark desktops
        dark_halo = Image.new("RGBA", (S, S), (12, 16, 30, 0))
        dark_a = img.getchannel("A").filter(ImageFilter.MaxFilter(size=9))
        dark_halo.putalpha(dark_a.point(lambda v: min(255, int(v * 0.85))))
        glow_src = Image.new("RGBA", (S, S), (neon_rim[0], neon_rim[1], neon_rim[2], 0))
        glow_a = img.getchannel("A").filter(ImageFilter.GaussianBlur(radius=11)).point(lambda v: min(255, int(v * 0.52)))
        glow_src.putalpha(glow_a)
        glow_src.alpha_composite(dark_halo)
        glow_src.alpha_composite(img)
        img = glow_src
    elif style_name == "crystal_gem" and state_key in ("Busy", "Precision", "Move"):
        _draw_sparkle(draw, 256, 256, 20, (255, 255, 255, 235))
    elif style_name == "pastel_bubble" and state_key in ("Busy", "Unavailable"):
        _draw_capsule(draw, (148, 126), (192, 102), 14, (255, 255, 255, 215))

    if pixel_grid > 0:
        # Authentic crisp pixel-art quantization for pixel_retro style
        small = img.resize((pixel_grid, pixel_grid), Image.Resampling.NEAREST)
        img = small.resize((out_size, out_size), Image.Resampling.NEAREST)
    else:
        img = img.resize((out_size, out_size), Image.Resampling.LANCZOS)

    hx256, hy256 = POINTER_HOTSPOTS_256.get(state_key, (16.0, 16.0))
    scale_hs = out_size / float(MASTER_PTR)
    # A rounded tip or a coarse pixel grid can erase the last bit of paint at the
    # nominal contact. Extend only the outside contour, never relocate the hotspot.
    if ((style_name == "pixel_retro" and state_key in ("Pin", "Person"))
            or (style_name == "pastel_bubble" and state_key in ("Normal", "Help", "Working"))):
        x, y = round(hx256 * scale_hs), round(hy256 * scale_hs)
        radius = max(1, round(6 * scale_hs))
        tip = Image.new("RGBA", img.size)
        brush = ImageDraw.Draw(tip)
        if pixel_grid:
            brush.rectangle((x-radius, y, x+radius, y+2*radius), fill=outline)
        else:
            brush.polygon([(x-1, y-1), (x+radius*2, y+radius), (x, y+2*radius)], fill=outline)
        tip.alpha_composite(img)
        img = tip
    return img, (hx256 * scale_hs, hy256 * scale_hs)
