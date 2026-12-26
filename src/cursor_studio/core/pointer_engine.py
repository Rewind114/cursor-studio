"""
Parameterized multi-style 17-state vector pointer renderer.
Supports 4 built-in styles (chibi_bold, flat_clean, tech_sharp, pixel_retro),
arbitrary theme palettes, 6 embedded motifs (star, wheat, paw, petal, diamond, dot),
and smooth clockwise spinner rotation for Working (#3) and Busy (#4).
"""

from __future__ import annotations

import math
from typing import Dict, List, Tuple
from PIL import Image, ImageDraw

from cursor_studio.core.palette import hex_to_rgba

MASTER_PTR = 256  # Pointer rendered tightly inside a 256x256 local coordinate box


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


def render_pointer_icon(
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
        "chibi_bold":  (1.00, 1.00, 0),
        "flat_clean":  (0.65, 0.75, 0),
        "tech_sharp":  (0.75, 0.20, 0),
        "pixel_retro": (0.95, 0.30, 26),
    }.get(style_name, (1.00, 1.00, 0))
    stroke_mul, roundness, pixel_grid = style_cfg

    outline = hex_to_rgba(str(palette.get("outline", "#1D2038")))
    fill = hex_to_rgba(str(palette.get("fill", "#FAF2D6")))
    accent = hex_to_rgba(str(palette.get("accent", "#E0B24C")))
    accent_dark = hex_to_rgba(str(palette.get("accent_dark", "#C48E2E")))
    hi = hex_to_rgba(str(palette.get("highlight", "#FFFBF0")))

    # Draw at 512x512 (2x of 256 local box) for crisp anti-aliasing
    S = 512
    stroke = max(6, int(round(18 * stroke_mul)))
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    def draw_arrow(ox=0.0, oy=0.0, sc=1.0):
        verts = [(ox + x * sc, oy + y * sc) for x, y in [(44, 28), (398, 256), (210, 294), (62, 434)]]
        poly = _rounded_poly(verts, [20 * sc, 36 * sc, 54 * sc, 36 * sc], roundness)
        draw.polygon(poly, fill=outline)
        _draw_thick_poly(draw, poly, int(stroke * 1.9 * sc), outline, closed=True)
        draw.polygon(poly, fill=fill)
        # Inner accent bevel along bottom edge
        bevel = _rounded_poly(
            [(ox + x * sc, oy + y * sc) for x, y in [(78, 392), (206, 272), (356, 248), (356, 266), (210, 294), (72, 416)]],
            [16 * sc] * 6,
            roundness,
        )
        draw.polygon(bevel, fill=accent)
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
        half, sh, hh, hl = 216.0, 34.0, 88.0, 102.0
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
        draw_ring(256, 256, 206, 136, spinner_angle_deg, 135.0, 2.55, stroke)
    elif state_key == "Precision":
        cx, cy, half, ah, pad = 256, 256, 210, 48, stroke * 0.95
        r_c = int(34 * max(0.25, roundness))
        draw.rounded_rectangle([cx - ah - pad, cy - half - pad, cx + ah + pad, cy + half + pad], radius=int(r_c + pad * 0.5), fill=outline)
        draw.rounded_rectangle([cx - half - pad, cy - ah - pad, cx + half + pad, cy + ah + pad], radius=int(r_c + pad * 0.5), fill=outline)
        draw.rounded_rectangle([cx - ah, cy - half, cx + ah, cy + half], radius=r_c, fill=fill)
        draw.rounded_rectangle([cx - half, cy - ah, cx + half, cy + ah], radius=r_c, fill=fill)
        cap = 66
        for box in [
            [cx - ah, cy - half, cx + ah, cy - half + cap],
            [cx - ah, cy + half - cap, cx + ah, cy + half],
            [cx - half, cy - ah, cx - half + cap, cy + ah],
            [cx + half - cap, cy - ah, cx + half, cy + ah],
        ]:
            draw.rounded_rectangle(box, radius=max(4, r_c - 6), fill=accent)
        draw.rectangle([cx - ah, cy - ah, cx + ah, cy + ah], fill=accent)
    elif state_key == "Text":
        cx, cy, hh, sw, fw, fh, pad = 256, 256, 212, 36, 114, 62, stroke * 0.95
        r_c = int(26 * max(0.25, roundness))
        draw.rounded_rectangle([cx - sw - pad, cy - hh - pad, cx + sw + pad, cy + hh + pad], radius=r_c, fill=outline)
        draw.rounded_rectangle([cx - fw - pad, cy - hh - pad, cx + fw + pad, cy - hh + fh + pad], radius=r_c, fill=outline)
        draw.rounded_rectangle([cx - fw - pad, cy + hh - fh - pad, cx + fw + pad, cy + hh + pad], radius=r_c, fill=outline)
        draw.rectangle([cx - sw, cy - hh + fh - 6, cx + sw, cy + hh - fh + 6], fill=fill)
        draw.rounded_rectangle([cx - fw, cy - hh, cx + fw, cy - hh + fh], radius=max(4, r_c - 6), fill=accent)
        draw.rounded_rectangle([cx - fw, cy + hh - fh, cx + fw, cy + hh], radius=max(4, r_c - 6), fill=accent)
    elif state_key == "HandWriting":
        cx, cy, ang, hw = 256.0, 256.0, 45.0, 68.0
        raw = [(-268, 0), (-140, -hw), (252, -hw), (252, hw), (-140, hw)]
        verts = [_rot(cx + x, cy + y, cx, cy, ang) for x, y in raw]
        poly = _rounded_poly(verts, [12, 16, 44, 44, 16], roundness)
        draw.polygon(poly, fill=outline)
        _draw_thick_poly(draw, poly, int(stroke * 1.85), outline, closed=True)
        draw.polygon(poly, fill=fill)
        barrel = _rounded_poly([_rot(cx + x, cy + y, cx, cy, ang) for x, y in [(-140, -hw), (252, -hw), (252, hw), (-140, hw)]], [4, 44, 44, 4], roundness)
        draw.polygon(barrel, fill=accent)
        draw.polygon([_rot(cx + x, cy + y, cx, cy, ang) for x, y in [(-268, 0), (-210, -32), (-210, 32)]], fill=outline)
        draw.polygon([_rot(cx + x, cy + y, cx, cy, ang) for x, y in [(140, -hw), (190, -hw), (190, hw), (140, hw)]], fill=outline)
        _draw_capsule(draw, _rot(cx - 140, cy - hw, cx, cy, ang), _rot(cx - 140, cy + hw, cx, cy, ang), stroke * 0.7, outline)
        _draw_thick_poly(draw, poly, int(stroke * 1.1), outline, closed=True)
        _draw_motif(draw, motif, cx, cy, scale=1.6, color=hi, angle_deg=ang + 180)
    elif state_key == "Unavailable":
        cx, cy, ro, ri, pad = 256, 256, 200, 134, stroke * 0.55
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

    if pixel_grid > 0:
        # Authentic crisp pixel-art quantization for pixel_retro style
        small = img.resize((pixel_grid, pixel_grid), Image.Resampling.NEAREST)
        img = small.resize((out_size, out_size), Image.Resampling.NEAREST)
    else:
        img = img.resize((out_size, out_size), Image.Resampling.LANCZOS)

    hx256, hy256 = POINTER_HOTSPOTS_256.get(state_key, (16.0, 16.0))
    scale_hs = out_size / float(MASTER_PTR)
    return img, (hx256 * scale_hs, hy256 * scale_hs)
