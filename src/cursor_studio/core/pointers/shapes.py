"""
Sculpted Vector Shapes for All 12 RC15 Pointer Styles Across All 17 Cursor States (`core/pointers/shapes.py`).

Rendered at 512x512 (2x supersampled) with mathematically locked click hotspots matching
`POINTER_HOTSPOTS_256 * 2`:
- Normal:      (44, 28)   -> 256px (22, 14)
- Help:        (36, 28)   -> 256px (18, 14)
- Working:     (32, 28)   -> 256px (16, 14)
- HandWriting: (28, 28)   -> 256px (14, 14)
- Centered:    (256, 256) -> 256px (128, 128) for Busy, Precision, Text, Unavailable, Resize, Move
- Alternate:   (256, 28)  -> 256px (128, 14)
- Link/Pin/Person: (208, 32) / (168, 32) / (160, 32)
"""

from __future__ import annotations

import math
from typing import Dict, List, Tuple

from PIL import Image, ImageDraw

from .motifs import draw_motif

RGBA = Tuple[int, int, int, int]
Pt = Tuple[float, float]


def _mix(c1: RGBA, c2: RGBA, t: float) -> RGBA:
    t = max(0.0, min(1.0, t))
    return (
        int(round(c1[0] * (1.0 - t) + c2[0] * t)),
        int(round(c1[1] * (1.0 - t) + c2[1] * t)),
        int(round(c1[2] * (1.0 - t) + c2[2] * t)),
        int(round(c1[3] * (1.0 - t) + c2[3] * t)),
    )


def _rot(px: float, py: float, cx: float, cy: float, angle_deg: float) -> Pt:
    rad = math.radians(angle_deg)
    ca, sa = math.cos(rad), math.sin(rad)
    dx, dy = px - cx, py - cy
    return (cx + dx * ca - dy * sa, cy + dx * sa + dy * ca)


def _bezier(p0: Pt, p1: Pt, p2: Pt, steps: int = 12) -> List[Pt]:
    out = []
    for i in range(steps + 1):
        t = i / float(steps)
        u = 1.0 - t
        out.append((
            u * u * p0[0] + 2 * u * t * p1[0] + t * t * p2[0],
            u * u * p0[1] + 2 * u * t * p1[1] + t * t * p2[1],
        ))
    return out


def _capsule(draw: ImageDraw.ImageDraw, p1: Pt, p2: Pt, width: float, fill: RGBA) -> None:
    draw.line([p1, p2], fill=fill, width=max(1, int(round(width))))
    r = width * 0.5
    for p in (p1, p2):
        draw.ellipse([p[0] - r, p[1] - r, p[0] + r, p[1] + r], fill=fill)


def _thick_poly(draw: ImageDraw.ImageDraw, pts: List[Pt], width: float, fill: RGBA, closed: bool = True) -> None:
    if len(pts) < 2:
        return
    w = max(1, int(round(width)))
    r = w * 0.5
    seq = pts + [pts[0]] if closed else pts
    for i in range(len(seq) - 1):
        draw.line([seq[i], seq[i + 1]], fill=fill, width=w)
    for p in pts:
        draw.ellipse([p[0] - r, p[1] - r, p[0] + r, p[1] + r], fill=fill)


def _outlined_poly(draw: ImageDraw.ImageDraw, pts: List[Pt], fill: RGBA, outline: RGBA, stroke: float) -> None:
    _thick_poly(draw, pts, stroke * 1.9, outline, closed=True)
    draw.polygon(pts, fill=fill)
    _thick_poly(draw, pts, stroke * 0.95, outline, closed=True)


def _star_pts(cx: float, cy: float, r_out: float, r_in: float, points: int = 5, start_deg: float = -90.0) -> List[Pt]:
    pts = []
    for k in range(points * 2):
        r = r_out if k % 2 == 0 else r_in
        ang = math.radians(start_deg + k * (180.0 / points))
        pts.append((cx + r * math.cos(ang), cy + r * math.sin(ang)))
    return pts


def _sparkle(draw: ImageDraw.ImageDraw, cx: float, cy: float, r: float, color: RGBA) -> None:
    draw.polygon(_star_pts(cx, cy, r, r * 0.28, points=4, start_deg=-90.0), fill=color)


def _map_local(pts: List[Pt], tx: float, ty: float, sc: float, angle_deg: float = 0.0) -> List[Pt]:
    """Map local coordinates (origin at click tip (0,0), pointing along +45 deg diagonal) to canvas."""
    out = []
    rad = math.radians(angle_deg)
    ca, sa = math.cos(rad), math.sin(rad)
    for x, y in pts:
        rx = (x * ca - y * sa) * sc
        ry = (x * sa + y * ca) * sc
        out.append((tx + rx, ty + ry))
    return out


# ==============================================================================
# 12 GENUINELY DISTINCT SCULPTED PRIMARY POINTER SILHOUETTES (Normal / Help / Working)
# Local space: tip = (0, 0), body extends down-right along +x/+y within ~[0..380]
# ==============================================================================

def draw_sculpted_primary(
    draw: ImageDraw.ImageDraw,
    shape: str,
    *,
    tip: Pt,
    scale: float,
    stroke: float,
    outline: RGBA,
    fill: RGBA,
    accent: RGBA,
    accent_dark: RGBA,
    hi: RGBA,
    motif: str,
) -> None:
    """Draw one of the 12 genuinely distinct sculpted primary pointers anchored precisely at `tip`."""
    tx, ty = tip
    sc = scale
    st = max(4.0, stroke * sc)

    def P(x: float, y: float) -> Pt:
        return (tx + x * sc, ty + y * sc)

    # ---- 01. STARLIGHT WAND (星辉魔杖) ----
    if shape == "star_wand":
        # Slender ornate wand shaft extending diagonally down-right from star finial
        shaft = [P(102, 92), P(358, 344), P(344, 376), P(314, 360), P(86, 118)]
        _outlined_poly(draw, shaft, fill, outline, st * 0.95)
        # Decorative golden wand rings along shaft
        for d in (175, 252, 315):
            _capsule(draw, P(d - 16, d + 16), P(d + 16, d - 16), st * 1.15, outline)
            _capsule(draw, P(d - 13, d + 13), P(d + 13, d - 13), st * 0.65, accent)
        # Winged fairy collar behind star head
        for wing in (
            [P(92, 108), P(176, 56), P(214, 72), P(178, 108), P(122, 126)],
            [P(104, 118), P(52, 198), P(68, 232), P(108, 194), P(126, 134)],
        ):
            _outlined_poly(draw, wing, hi, outline, st * 0.85)
        # Sculpted 4-point star head whose TOP-LEFT ray IS the razor-sharp click tip at P(0,0)!
        star_head = [
            P(0, 0),      # LOCKED CLICK TIP!
            P(102, 56),
            P(168, 24),
            P(136, 98),
            P(194, 152),
            P(116, 146),
            P(78, 206),
            P(68, 122),
            P(20, 108),
            P(58, 74),
        ]
        _outlined_poly(draw, star_head, accent, outline, st * 1.05)
        # Inner bright gem core
        inner = _star_pts(*P(94, 94), 46 * sc, 18 * sc, points=4, start_deg=-45.0)
        draw.polygon(inner, fill=hi)
        if motif != "none":
            draw_motif(draw, motif, *P(94, 94), scale=0.88 * sc, color=outline, highlight=hi, outline=outline)
        # Small orbiting sparkles along wand
        _sparkle(draw, *P(204, 132), 18 * sc, accent)
        _sparkle(draw, *P(138, 234), 15 * sc, hi)
        return

    # ---- 02. FEATHER QUILL (羽毛笔) ----
    if shape == "quill_pen":
        # Sweeping sculpted plume contour with 3 authentic notched feather splits!
        plume = (
            [P(68, 68)]
            + _bezier(P(68, 68), P(130, 18), P(218, 42), 10)
            + [P(182, 82), P(254, 62)]  # Notch 1
            + _bezier(P(254, 62), P(314, 96), P(348, 166), 8)
            + [P(296, 174), P(362, 204)]  # Notch 2
            + _bezier(P(362, 204), P(378, 286), P(348, 354), 10)
            + _bezier(P(348, 354), P(264, 344), P(198, 294), 8)
            + [P(198, 250), P(162, 264)]  # Notch 3 on underside
            + _bezier(P(162, 264), P(96, 204), P(68, 92), 10)
        )
        _outlined_poly(draw, plume, fill, outline, st * 1.0)
        # Soft shaded lower-half feather vane
        vane_lo = [P(94, 94), P(332, 336), P(246, 316), P(162, 248), P(92, 152)]
        draw.polygon(vane_lo, fill=_mix(fill, accent, 0.38))
        # Metallic fountain ink nib strictly anchored at click tip P(0,0)!
        nib = [P(0, 0), P(96, 54), P(112, 92), P(92, 112), P(54, 96)]
        _outlined_poly(draw, nib, accent, outline, st * 0.95)
        # Crisp ink slit + breather hole on nib
        _capsule(draw, P(10, 10), P(66, 66), max(2.5, st * 0.34), outline)
        r_h = 8 * sc
        draw.ellipse([P(68, 68)[0] - r_h, P(68, 68)[1] - r_h, P(68, 68)[0] + r_h, P(68, 68)[1] + r_h], fill=outline)
        # Golden central feather rachis shaft curving through plume
        rachis = _bezier(P(86, 86), P(228, 204), P(342, 346), 12)
        _thick_poly(draw, rachis, st * 0.85, outline, closed=False)
        _thick_poly(draw, rachis, st * 0.45, hi, closed=False)
        if motif != "none":
            draw_motif(draw, motif, *P(244, 186), scale=1.05 * sc, color=accent_dark, highlight=hi, outline=outline)
        return

    # ---- 03. ICE CRYSTAL (水晶冰棱) ----
    if shape == "ice_crystal":
        # Twin side crystal spurs
        spur_r = [P(102, 74), P(274, 114), P(318, 178), P(226, 198), P(122, 126)]
        spur_l = [P(74, 102), P(114, 274), P(178, 318), P(198, 226), P(126, 122)]
        _outlined_poly(draw, spur_r, _mix(fill, accent, 0.45), outline, st * 0.9)
        _outlined_poly(draw, spur_l, _mix(accent, accent_dark, 0.30), outline, st * 0.9)
        # Primary elongated multi-faceted icicle shard clicking at P(0,0)!
        shard = [P(0, 0), P(192, 92), P(364, 340), P(340, 364), P(92, 192)]
        _outlined_poly(draw, shard, fill, outline, st * 1.05)
        # Crisp prism bevel facets (bright ice left, accent right, diamond core)
        draw.polygon([P(8, 8), P(186, 98), P(346, 338), P(198, 198)], fill=hi)
        draw.polygon([P(8, 8), P(198, 198), P(334, 350), P(98, 186)], fill=_mix(fill, accent, 0.55))
        draw.polygon([P(108, 108), P(206, 134), P(278, 278), P(134, 206)], fill=accent)
        # Internal facet ridge lines
        _capsule(draw, P(16, 16), P(344, 344), max(2.2, st * 0.36), outline)
        _capsule(draw, P(104, 188), P(188, 104), max(2.0, st * 0.30), hi)
        if motif != "none":
            draw_motif(draw, motif, *P(198, 198), scale=1.02 * sc, color=hi, highlight=hi, outline=outline)
        _sparkle(draw, *P(78, 78), 20 * sc, hi)
        return

    # ---- 04. CAT PAW GUMMY (猫爪软糖) ----
    if shape == "cat_paw":
        # Smooth plump directional front-toe curving seamlessly from locked tip P(0,0) into the paw!
        tip_toe = (
            [P(0, 0)]
            + _bezier(P(0, 0), P(96, 18), P(158, 92), 10)
            + [P(136, 136), P(92, 158)]
            + _bezier(P(92, 158), P(18, 96), P(0, 0), 10)
        )
        # 3 adorable rounded outer cat-paw toes hugging the main palm
        toes = [(192, 92, 48), (274, 154, 46), (92, 192, 48)]
        _thick_poly(draw, tip_toe, st * 1.9, outline, closed=True)
        for bx, by, rr in toes:
            c = P(bx, by)
            r_o = rr * sc + st * 0.92
            draw.ellipse([c[0] - r_o, c[1] - r_o, c[0] + r_o, c[1] + r_o], fill=outline)
        # Main plump circular palm
        pc = P(206, 224)
        pr_o = 114 * sc + st * 0.95
        draw.ellipse([pc[0] - pr_o, pc[1] - pr_o, pc[0] + pr_o, pc[1] + pr_o], fill=outline)
        # Fill all toes + palm + curved tip smoothly in warm gummy fill
        for bx, by, rr in toes:
            c = P(bx, by)
            r_i = rr * sc
            draw.ellipse([c[0] - r_i, c[1] - r_i, c[0] + r_i, c[1] + r_i], fill=fill)
        pr_i = 114 * sc
        draw.ellipse([pc[0] - pr_i, pc[1] - pr_i, pc[0] + pr_i, pc[1] + pr_i], fill=fill)
        draw.polygon(tip_toe, fill=fill)
        # Seamlessly merge tip_toe flesh into palm (no internal seam notch!)
        mc = P(122, 122)
        mr = 44 * sc
        draw.ellipse([mc[0] - mr, mc[1] - mr, mc[0] + mr, mc[1] + mr], fill=fill)
        # Pink/accent jelly toe beans!
        for bx, by, rr in [(78, 78, 22), (192, 92, 26), (274, 154, 25), (92, 192, 26)]:
            c = P(bx, by)
            r_b = rr * sc
            draw.ellipse([c[0] - r_b, c[1] - r_b, c[0] + r_b, c[1] + r_b], fill=accent)
            draw.ellipse([c[0] - r_b * 0.45, c[1] - r_b * 0.55, c[0] - r_b * 0.05, c[1] - r_b * 0.15], fill=hi)
        # Heart-shaped squishy main paw pad in center of palm
        pad_pts = [P(204, 174), P(256, 188), P(268, 244), P(228, 276), P(178, 272), P(146, 232), P(156, 186)]
        draw.polygon(pad_pts, fill=accent)
        _capsule(draw, P(178, 200), P(208, 192), max(4, 12 * sc), hi)
        if motif != "none":
            draw_motif(draw, motif, *P(208, 232), scale=0.88 * sc, color=hi, highlight=hi, outline=outline)
        return

    # ---- 05. RIBBON BOW (蝴蝶结) ----
    if shape == "ribbon_bow":
        # Two fluttering notched silk ribbon tails trailing behind the bow
        tail_l = [P(168, 182), P(192, 356), P(148, 326), P(114, 368), P(112, 194)]
        tail_r = [P(182, 168), P(356, 192), P(326, 148), P(368, 114), P(194, 112)]
        _outlined_poly(draw, tail_l, _mix(accent, fill, 0.25), outline, st * 0.92)
        _outlined_poly(draw, tail_r, _mix(accent, fill, 0.25), outline, st * 0.92)
        # Crisp directional arrow tip at P(0,0)!
        head = [P(0, 0), P(196, 86), P(146, 146), P(86, 196)]
        _outlined_poly(draw, head, fill, outline, st * 1.05)
        draw.polygon([P(18, 18), P(174, 92), P(134, 134)], fill=hi)
        # Sculpted double-loop silk bow right at the waist (P(176,176))
        loop_tr = [P(176, 176)] + _bezier(P(176, 176), P(254, 72), P(314, 126), 10) + _bezier(P(314, 126), P(328, 204), P(186, 194), 10)
        loop_bl = [P(176, 176)] + _bezier(P(176, 176), P(72, 254), P(126, 314), 10) + _bezier(P(126, 314), P(204, 328), P(194, 186), 10)
        _outlined_poly(draw, loop_tr, accent, outline, st * 0.95)
        _outlined_poly(draw, loop_bl, accent, outline, st * 0.95)
        # Inner bow fold pleats
        _capsule(draw, P(196, 168), P(274, 142), max(3, st * 0.42), accent_dark)
        _capsule(draw, P(168, 196), P(142, 274), max(3, st * 0.42), accent_dark)
        # Central silk knot jewel
        kc = P(178, 178)
        kr = 32 * sc
        draw.ellipse([kc[0] - kr - st * 0.8, kc[1] - kr - st * 0.8, kc[0] + kr + st * 0.8, kc[1] + kr + st * 0.8], fill=outline)
        draw.ellipse([kc[0] - kr, kc[1] - kr, kc[0] + kr, kc[1] + kr], fill=hi)
        if motif != "none":
            draw_motif(draw, motif, *P(178, 178), scale=0.82 * sc, color=accent_dark, highlight=hi, outline=outline)
        return

    # ---- 06. PETAL ELF (花瓣精灵) ----
    if shape == "petal_elf":
        # Curled botanical vine sprout trailing behind
        vine = _bezier(P(210, 210), P(312, 266), P(348, 344), 10) + _bezier(P(348, 344), P(322, 378), P(286, 346), 8)
        _thick_poly(draw, vine, st * 1.1, outline, closed=False)
        _thick_poly(draw, vine, st * 0.55, accent_dark, closed=False)
        # Flanking blossom petals
        p_up = _bezier(P(90, 90), P(178, 22), P(292, 108), 10) + _bezier(P(292, 108), P(264, 198), P(154, 174), 10)
        p_dn = _bezier(P(90, 90), P(22, 178), P(108, 292), 10) + _bezier(P(108, 292), P(198, 264), P(174, 154), 10)
        _outlined_poly(draw, p_up, _mix(fill, accent, 0.42), outline, st * 0.92)
        _outlined_poly(draw, p_dn, _mix(fill, accent, 0.42), outline, st * 0.92)
        # Main pointed botanical leaf spear clicking precisely at P(0,0)!
        leaf = _bezier(P(0, 0), P(162, 38), P(266, 266), 12) + _bezier(P(266, 266), P(38, 162), P(0, 0), 12)
        _outlined_poly(draw, leaf, fill, outline, st * 1.05)
        # Delicate central leaf vein & accent dew heart
        _capsule(draw, P(24, 24), P(246, 246), max(2.5, st * 0.40), accent_dark)
        _capsule(draw, P(118, 118), P(168, 92), max(2.0, st * 0.30), accent_dark)
        _capsule(draw, P(118, 118), P(92, 168), max(2.0, st * 0.30), accent_dark)
        if motif != "none":
            draw_motif(draw, motif, *P(168, 168), scale=1.05 * sc, color=accent, highlight=hi, outline=outline)
        return

    # ---- 07. KNIGHT DAGGER (骑士短剑) ----
    if shape == "knight_dagger":
        # Wrapped sword hilt & round jeweled pommel at lower-right
        hilt = [P(238, 214), P(344, 318), P(318, 344), P(214, 238)]
        _outlined_poly(draw, hilt, accent_dark, outline, st * 0.95)
        pc = P(344, 344)
        pr = 32 * sc
        draw.ellipse([pc[0] - pr - st * 0.85, pc[1] - pr - st * 0.85, pc[0] + pr + st * 0.85, pc[1] + pr + st * 0.85], fill=outline)
        draw.ellipse([pc[0] - pr, pc[1] - pr, pc[0] + pr, pc[1] + pr], fill=accent)
        # Forged blade with razor tip locked at P(0,0)!
        blade = [P(0, 0), P(118, 42), P(252, 186), P(186, 252), P(42, 118)]
        _outlined_poly(draw, blade, fill, outline, st * 1.05)
        # Split metallic fuller ridge (bright steel upper edge, shadowed lower edge!)
        draw.polygon([P(10, 10), P(112, 48), P(234, 180), P(192, 192)], fill=hi)
        draw.polygon([P(10, 10), P(192, 192), P(180, 234), P(48, 112)], fill=_mix(fill, outline, 0.22))
        _capsule(draw, P(16, 16), P(206, 206), max(2.2, st * 0.34), outline)
        # Sculpted winged knight crossguard perpendicular to the blade!
        guard = [P(136, 294), P(194, 212), P(212, 194), P(294, 136), P(314, 162), P(248, 224), P(224, 248), P(162, 314)]
        _outlined_poly(draw, guard, accent, outline, st * 0.98)
        # Inset crest gem at crossguard center
        gc = P(224, 224)
        gr = 24 * sc
        draw.polygon([(gc[0], gc[1] - gr), (gc[0] + gr, gc[1]), (gc[0], gc[1] + gr), (gc[0] - gr, gc[1])], fill=hi, outline=outline)
        if motif != "none":
            draw_motif(draw, motif, *P(132, 132), scale=0.88 * sc, color=accent_dark, highlight=hi, outline=outline)
        return

    # ---- 08. CRESCENT STARLIGHT (新月星空) ----
    if shape == "crescent_star":
        # Sculpted golden crescent moon cradling the pointer waist!
        outer_arc = [P(176 + 148 * math.cos(math.radians(a)), 176 + 148 * math.sin(math.radians(a))) for a in range(-40, 146, 10)]
        inner_arc = [P(142 + 124 * math.cos(math.radians(a)), 142 + 124 * math.sin(math.radians(a))) for a in range(138, -32, -10)]
        moon_poly = outer_arc + inner_arc
        _outlined_poly(draw, moon_poly, accent, outline, st * 0.96)
        # Sleek celestial dart arrow clicking sharply at P(0,0)!
        dart = [P(0, 0), P(244, 106), P(166, 166), P(106, 244)]
        _outlined_poly(draw, dart, fill, outline, st * 1.05)
        draw.polygon([P(16, 16), P(220, 108), P(158, 158)], fill=hi)
        # Companion floating starlight accents inside crescent curve
        _sparkle(draw, *P(266, 266), 34 * sc, hi)
        _sparkle(draw, *P(266, 266), 24 * sc, accent)
        _sparkle(draw, *P(324, 212), 18 * sc, hi)
        _sparkle(draw, *P(212, 324), 16 * sc, hi)
        if motif != "none":
            draw_motif(draw, motif, *P(122, 122), scale=0.88 * sc, color=accent_dark, highlight=hi, outline=outline)
        return

    # ---- 09. ORIENTAL FOLDING FAN (东方折扇) ----
    if shape == "folding_fan":
        # Traditional pleated Eastern folding fan (ZERO top-edge clipping!):
        # Pivot at P(286, 294); top guard rib clicks precisely at P(0,0); fan opens gracefully
        # downward-left -> right-arc spanning cleanly inside [0..375, 0..375]!
        piv_x, piv_y = 266.0, 292.0
        # Hanging silk tassel & knot below the wooden pivot
        _capsule(draw, P(piv_x, piv_y + 10), P(piv_x + 48, piv_y + 72), st * 0.92, outline)
        _capsule(draw, P(piv_x, piv_y + 10), P(piv_x + 48, piv_y + 72), st * 0.48, accent)
        # Compute 7 evenly spaced pleated fan ribs strictly inside canvas bounds!
        # Leading rib #0 aims straight to click tip P(0,0); rib #6 aims cleanly to P(348, 92) (always >= 24px margin!)
        # Arc sweeps gently from P(0,0) through P(115, 8) -> P(248, 26) -> P(348, 92) -> down to pivot!
        # Wait: verify y_min: P(0,0) is at y=28, and all other ribs have y >= 12 -> NEVER clips y=0!
        n_ribs = 6
        tip_pts = [
            P(0, 0),       # Rib 0: LOCKED CLICK TIP!
            P(82, 12),     # Rib 1
            P(162, 32),    # Rib 2
            P(238, 64),    # Rib 3
            P(304, 108),   # Rib 4
            P(354, 164),   # Rib 5
            P(384, 228),   # Rib 6 (trailing bamboo guard rib)
        ]
        fan_inner = []
        for k in range(n_ribs, -1, -1):
            vx = tip_pts[k][0] - P(piv_x, piv_y)[0]
            vy = tip_pts[k][1] - P(piv_x, piv_y)[1]
            ln = max(1.0, math.hypot(vx, vy))
            fan_inner.append((P(piv_x, piv_y)[0] + vx / ln * (92.0 * sc), P(piv_x, piv_y)[1] + vy / ln * (92.0 * sc)))
        # Bamboo wooden ribs converging cleanly at the pivot
        for k in range(n_ribs + 1):
            _capsule(draw, P(piv_x, piv_y), tip_pts[k], st * (1.12 if k in (0, n_ribs) else 0.70), outline)
            _capsule(draw, P(piv_x, piv_y), tip_pts[k], st * (0.55 if k in (0, n_ribs) else 0.32), accent_dark)
        # Pleated paper fan leaf
        _outlined_poly(draw, tip_pts + fan_inner, fill, outline, st * 0.92)
        # Gilded outer rim accent trim along curved fan crown
        _thick_poly(draw, tip_pts, st * 0.88, accent, closed=False)
        _thick_poly(draw, tip_pts, st * 0.42, outline, closed=False)
        # Subtle inner pleat fold lines
        for k in range(1, n_ribs):
            p_in = fan_inner[n_ribs - k]
            p_out = tip_pts[k]
            draw.line([p_in, (p_out[0] * 0.96 + p_in[0] * 0.04, p_out[1] * 0.96 + p_in[1] * 0.04)],
                      fill=_mix(outline, fill, 0.58), width=max(2, int(round(st * 0.28))))
        # Pivot rivet pin
        pr = 18 * sc
        pc = P(piv_x, piv_y)
        draw.ellipse([pc[0] - pr - st * 0.6, pc[1] - pr - st * 0.6, pc[0] + pr + st * 0.6, pc[1] + pr + st * 0.6], fill=outline)
        draw.ellipse([pc[0] - pr, pc[1] - pr, pc[0] + pr, pc[1] + pr], fill=accent)
        if motif != "none":
            draw_motif(draw, motif, *P(222, 138), scale=0.96 * sc, color=accent_dark, highlight=hi, outline=outline)
        return

    # ---- 10. MECHA DRONE (机械浮游) ----
    if shape == "mecha_drone":
        # Detached floating upper & lower armored fin-funnels with mechanical gap!
        fin_top = [P(76, 36), P(314, 94), P(368, 162), P(268, 166), P(112, 88)]
        fin_bot = [P(36, 76), P(88, 112), P(166, 268), P(162, 368), P(94, 314)]
        _outlined_poly(draw, fin_top, fill, outline, st * 0.95)
        _outlined_poly(draw, fin_bot, fill, outline, st * 0.95)
        # Mechanical panel line accents on fins
        _capsule(draw, P(162, 74), P(292, 128), max(3, st * 0.45), accent)
        _capsule(draw, P(74, 162), P(128, 292), max(3, st * 0.45), accent)
        # Sharp armored nose cone anchored at P(0,0)!
        nose = [P(0, 0), P(146, 54), P(108, 108), P(54, 146)]
        _outlined_poly(draw, nose, accent, outline, st * 1.0)
        draw.polygon([P(16, 16), P(126, 62), P(96, 96)], fill=hi)
        # Floating hexagonal energy core suspended in the center gap!
        cc = P(214, 214)
        hex_o = [(cc[0] + 66 * sc * math.cos(math.radians(k * 60 + 15)), cc[1] + 66 * sc * math.sin(math.radians(k * 60 + 15))) for k in range(6)]
        hex_i = [(cc[0] + 38 * sc * math.cos(math.radians(k * 60 + 15)), cc[1] + 38 * sc * math.sin(math.radians(k * 60 + 15))) for k in range(6)]
        _outlined_poly(draw, hex_o, _mix(outline, accent_dark, 0.35), outline, st * 0.9)
        draw.polygon(hex_i, fill=accent)
        # Inner core glow
        if motif != "none":
            draw_motif(draw, motif, *cc, scale=0.82 * sc, color=hi, highlight=hi, outline=outline)
        else:
            draw.ellipse([cc[0] - 18 * sc, cc[1] - 18 * sc, cc[0] + 18 * sc, cc[1] + 18 * sc], fill=hi)
        # Rear thruster chevron
        thr = [P(286, 256), P(358, 358), P(256, 286), P(284, 284)]
        _outlined_poly(draw, thr, accent, outline, st * 0.85)
        return

    # ---- 11. SPIRIT FLAME (幽灵火焰) ----
    if shape == "ghost_flame":
        # Flowing S-curved ethereal wisp flame with LOCKED directional tip at P(0,0) and twin licking tongues!
        outer_f = (
            [P(0, 0)]
            + _bezier(P(0, 0), P(138, 10), P(214, 104), 10)
            + _bezier(P(214, 104), P(286, 108), P(344, 184), 8)  # Upper licking flame tongue
            + _bezier(P(344, 184), P(274, 198), P(292, 246), 6)
            + _bezier(P(292, 246), P(358, 286), P(352, 358), 8)  # Main curling tail tip
            + _bezier(P(352, 358), P(264, 344), P(228, 294), 8)
            + _bezier(P(228, 294), P(206, 352), P(154, 346), 6)  # Lower licking flame tongue
            + _bezier(P(154, 346), P(124, 274), P(104, 212), 8)
            + _bezier(P(104, 212), P(10, 138), P(0, 0), 10)
        )
        _outlined_poly(draw, outer_f, accent, outline, st * 1.02)
        # Luminous inner spirit fire core
        inner_f = (
            [P(34, 34)]
            + _bezier(P(34, 34), P(140, 54), P(192, 134), 8)
            + _bezier(P(192, 134), P(268, 178), P(266, 266), 8)
            + _bezier(P(266, 266), P(178, 268), P(132, 192), 8)
            + _bezier(P(132, 192), P(54, 140), P(34, 34), 8)
        )
        draw.polygon(inner_f, fill=fill)
        # Bright hot-white teardrop heart inside flame
        heart_f = _bezier(P(76, 76), P(162, 112), P(196, 196), 8) + _bezier(P(196, 196), P(112, 162), P(76, 76), 8)
        draw.polygon(heart_f, fill=hi)
        # Floating spirit ember droplets
        for ex, ey, er in [(334, 126, 18), (118, 326, 15)]:
            ec = P(ex, ey)
            r = er * sc
            draw.ellipse([ec[0] - r - st * 0.5, ec[1] - r - st * 0.5, ec[0] + r + st * 0.5, ec[1] + r + st * 0.5], fill=outline)
            draw.ellipse([ec[0] - r, ec[1] - r, ec[0] + r, ec[1] + r], fill=hi)
        if motif != "none":
            draw_motif(draw, motif, *P(176, 176), scale=0.92 * sc, color=accent_dark, highlight=hi, outline=outline)
        return

    # ---- 12. CANDY CREAM (糖果奶油) ----
    if shape == "candy_cream":
        # Rounded sugar-cone confection pointer anchored at P(0,0)!
        cone = (
            [P(0, 0)]
            + _bezier(P(0, 0), P(168, 34), P(314, 164), 10)
            + _bezier(P(314, 164), P(358, 248), P(284, 314), 10)
            + _bezier(P(284, 314), P(228, 358), P(158, 306), 10)
            + _bezier(P(158, 306), P(34, 168), P(0, 0), 10)
        )
        _outlined_poly(draw, cone, accent, outline, st * 1.02)
        # Scalloped dripping whipped-cream frosting draped cleanly across upper-left body!
        icing = (
            [P(0, 0)]
            + _bezier(P(0, 0), P(154, 32), P(264, 128), 8)
            + _bezier(P(264, 128), P(254, 178), P(214, 164), 6)  # Drip 1
            + _bezier(P(214, 164), P(218, 224), P(178, 214), 6)  # Drip 2
            + _bezier(P(178, 214), P(162, 266), P(122, 246), 6)  # Drip 3
            + _bezier(P(122, 246), P(36, 152), P(0, 0), 8)
        )
        draw.polygon(icing, fill=fill)
        _thick_poly(draw, icing, st * 0.72, outline, closed=True)
        # Cute candy sprinkles & glossy sugar pearl!
        sprinkles = [
            (P(96, 72), P(124, 86), accent),
            (P(158, 114), P(182, 102), accent_dark),
            (P(76, 128), P(96, 152), accent_dark),
            (P(238, 228), P(264, 246), hi),
        ]
        for s1, s2, col in sprinkles:
            _capsule(draw, s1, s2, max(4, 12 * sc), col)
        # Sugar pearl ornament near base
        pc = P(248, 266)
        pr = 26 * sc
        draw.ellipse([pc[0] - pr - st * 0.6, pc[1] - pr - st * 0.6, pc[0] + pr + st * 0.6, pc[1] + pr + st * 0.6], fill=outline)
        draw.ellipse([pc[0] - pr, pc[1] - pr, pc[0] + pr, pc[1] + pr], fill=hi)
        if motif != "none":
            draw_motif(draw, motif, *P(136, 136), scale=0.86 * sc, color=accent_dark, highlight=hi, outline=outline)
        return


# ==============================================================================
# UNIFIED 17-STATE FUNCTIONAL CURSOR RENDERER FOR ALL 12 NEW SHAPES (Task A4)
# Keeps Text, Precision, Resize, Move, Unavailable, Link, Pin, Person razor-clear
# while carrying each shape's authentic design language across the entire set!
# ==============================================================================

def draw_sculpted_state(
    img: Image.Image,
    state_key: str,
    shape: str,
    *,
    stroke: float,
    outline: RGBA,
    fill: RGBA,
    accent: RGBA,
    accent_dark: RGBA,
    hi: RGBA,
    motif: str,
    spinner_angle_deg: float = 15.0,
) -> Image.Image:
    """Render any of the 17 states on the 512x512 master canvas in the chosen shape's design language."""
    draw = ImageDraw.Draw(img)
    S = 512

    def _draw_spinner(cx: float, cy: float, r_out: float, r_in: float, angle: float) -> None:
        # Themed spinner ring for Working & Busy!
        if shape in ("star_wand", "crescent_star"):
            # Rotating arcane magic circle with orbiting star points!
            draw.ellipse([cx - r_out - stroke * 0.6, cy - r_out - stroke * 0.6, cx + r_out + stroke * 0.6, cy + r_out + stroke * 0.6],
                         outline=outline, width=int(stroke * 1.1))
            draw.ellipse([cx - r_out, cy - r_out, cx + r_out, cy + r_out], outline=accent, width=int(stroke * 0.62))
            draw.ellipse([cx - r_in, cy - r_in, cx + r_in, cy + r_in], outline=outline, width=int(stroke * 0.55))
            # Rotating inscribed hexagram/triangle + orbiting stars
            pts_tri = [(cx + r_out * 0.92 * math.cos(math.radians(angle + k * 120)),
                        cy + r_out * 0.92 * math.sin(math.radians(angle + k * 120))) for k in range(3)]
            _thick_poly(draw, pts_tri, stroke * 0.45, accent, closed=True)
            for k in range(6):
                a = math.radians(angle + k * 60)
                sx, sy = cx + r_out * math.cos(a), cy + r_out * math.sin(a)
                _sparkle(draw, sx, sy, max(12, r_out * 0.22), hi if k % 2 == 0 else accent)
            if motif != "none":
                draw_motif(draw, motif, cx, cy, scale=r_in / 42.0, color=accent_dark, highlight=hi, outline=outline)
            return

        if shape == "ice_crystal":
            # Rotating 6-point hexagonal frost crystal ring!
            pts = [(cx + r_out * math.cos(math.radians(angle + k * 60)),
                    cy + r_out * math.sin(math.radians(angle + k * 60))) for k in range(6)]
            _outlined_poly(draw, pts, fill, outline, stroke * 0.85)
            inner = [(cx + r_in * 0.82 * math.cos(math.radians(angle + 30 + k * 60)),
                      cy + r_in * 0.82 * math.sin(math.radians(angle + 30 + k * 60))) for k in range(6)]
            draw.polygon(inner, fill=hi)
            for k in range(6):
                a = math.radians(angle + k * 60)
                _capsule(draw, (cx, cy), (cx + r_out * 0.92 * math.cos(a), cy + r_out * 0.92 * math.sin(a)), stroke * 0.35, accent)
            draw_motif(draw, "snowflake", cx, cy, scale=r_out / 58.0, color=accent_dark, highlight=hi, outline=outline)
            return

        if shape == "mecha_drone":
            # Rotating segmented cyber turbine brackets!
            for k in range(4):
                a0 = angle + k * 90
                arc = [(cx + r_out * math.cos(math.radians(a)), cy + r_out * math.sin(math.radians(a))) for a in range(int(a0), int(a0 + 62), 6)]
                arc_in = [(cx + r_in * math.cos(math.radians(a)), cy + r_in * math.sin(math.radians(a))) for a in range(int(a0 + 62), int(a0) - 1, -6)]
                _outlined_poly(draw, arc + arc_in, accent if k % 2 == 0 else fill, outline, stroke * 0.65)
            h_core = [(cx + r_in * 0.58 * math.cos(math.radians(-angle + k * 60)),
                       cy + r_in * 0.58 * math.sin(math.radians(-angle + k * 60))) for k in range(6)]
            _outlined_poly(draw, h_core, hi, outline, stroke * 0.6)
            return

        if shape == "folding_fan":
            # Rotating pleated 8-petal Eastern fan wheel!
            for k in range(8):
                a = math.radians(angle + k * 45)
                a2 = math.radians(angle + k * 45 + 34)
                p = [(cx, cy), (cx + r_out * math.cos(a), cy + r_out * math.sin(a)),
                     (cx + r_out * math.cos(a2), cy + r_out * math.sin(a2))]
                _outlined_poly(draw, p, fill if k % 2 == 0 else accent, outline, stroke * 0.55)
            draw.ellipse([cx - r_in * 0.48, cy - r_in * 0.48, cx + r_in * 0.48, cy + r_in * 0.48], fill=hi, outline=outline, width=int(stroke * 0.6))
            return

        if shape == "knight_dagger":
            # Rotating 4-blade cross-sword shield compass!
            draw.ellipse([cx - r_in * 1.12, cy - r_in * 1.12, cx + r_in * 1.12, cy + r_in * 1.12], fill=fill, outline=outline, width=int(stroke * 0.9))
            for k in range(4):
                a = math.radians(angle + k * 90)
                a_l = math.radians(angle + k * 90 - 16)
                a_r = math.radians(angle + k * 90 + 16)
                blade = [
                    (cx + r_in * 0.55 * math.cos(a_l), cy + r_in * 0.55 * math.sin(a_l)),
                    (cx + r_out * 1.04 * math.cos(a), cy + r_out * 1.04 * math.sin(a)),
                    (cx + r_in * 0.55 * math.cos(a_r), cy + r_in * 0.55 * math.sin(a_r)),
                ]
                _outlined_poly(draw, blade, accent if k % 2 == 0 else hi, outline, stroke * 0.55)
            draw.polygon([(cx, cy - r_in * 0.42), (cx + r_in * 0.42, cy), (cx, cy + r_in * 0.42), (cx - r_in * 0.42, cy)], fill=hi, outline=outline)
            return

        if shape == "quill_pen":
            # Orbiting calligraphy ink-swirl & twin feather arcs!
            for k in range(2):
                a0 = angle + k * 180
                outer_a = [(cx + r_out * math.cos(math.radians(a)), cy + r_out * math.sin(math.radians(a))) for a in range(int(a0), int(a0 + 132), 10)]
                inner_a = [(cx + (r_in + (r_out - r_in) * (0.2 + 0.5 * ((a - a0) / 132.0))) * math.cos(math.radians(a)),
                            cy + (r_in + (r_out - r_in) * (0.2 + 0.5 * ((a - a0) / 132.0))) * math.sin(math.radians(a))) for a in range(int(a0 + 132), int(a0) - 1, -10)]
                _outlined_poly(draw, outer_a + inner_a, fill if k == 0 else accent, outline, stroke * 0.6)
            draw_motif(draw, "feather", cx, cy, scale=r_in / 44.0, color=accent_dark, highlight=hi, outline=outline)
            return

        if shape == "cat_paw":
            # Orbiting squishy cat-paw ring with 5 plump jelly toe-beans!
            draw.ellipse([cx - r_out * 0.86, cy - r_out * 0.86, cx + r_out * 0.86, cy + r_out * 0.86], outline=outline, width=int(stroke * 1.05))
            for k in range(5):
                a = math.radians(angle + k * 72)
                px, py = cx + (r_out * 0.82) * math.cos(a), cy + (r_out * 0.82) * math.sin(a)
                pr = (r_out - r_in) * (0.52 if k == 0 else 0.42)
                draw.ellipse([px - pr - stroke * 0.5, py - pr - stroke * 0.5, px + pr + stroke * 0.5, py + pr + stroke * 0.5], fill=outline)
                draw.ellipse([px - pr, py - pr, px + pr, py + pr], fill=accent if k % 2 == 0 else fill)
            draw_motif(draw, "paw", cx, cy, scale=r_in / 38.0, color=accent, highlight=hi, outline=outline)
            return

        if shape == "ribbon_bow":
            # Twirling 4-loop silk ribbon rosette!
            for k in range(4):
                a = math.radians(angle + k * 90)
                p_tip = (cx + r_out * math.cos(a), cy + r_out * math.sin(a))
                p_l = (cx + r_out * 0.72 * math.cos(a - 0.52), cy + r_out * 0.72 * math.sin(a - 0.52))
                p_r = (cx + r_out * 0.72 * math.cos(a + 0.52), cy + r_out * 0.72 * math.sin(a + 0.52))
                loop = [(cx, cy)] + _bezier((cx, cy), p_l, p_tip, 6) + _bezier(p_tip, p_r, (cx, cy), 6)
                _outlined_poly(draw, loop, accent if k % 2 == 0 else fill, outline, stroke * 0.58)
            draw.ellipse([cx - r_in * 0.38, cy - r_in * 0.38, cx + r_in * 0.38, cy + r_in * 0.38], fill=hi, outline=outline, width=int(stroke * 0.6))
            return

        if shape == "petal_elf":
            # Rotating 5-petal sakura/clover blossom wreath!
            for k in range(5):
                a = math.radians(angle + k * 72)
                p1 = (cx + r_in * 0.35 * math.cos(a), cy + r_in * 0.35 * math.sin(a))
                pt = (cx + r_out * math.cos(a), cy + r_out * math.sin(a))
                pl = (cx + r_out * 0.76 * math.cos(a - 0.44), cy + r_out * 0.76 * math.sin(a - 0.44))
                pr = (cx + r_out * 0.76 * math.cos(a + 0.44), cy + r_out * 0.76 * math.sin(a + 0.44))
                pet = [p1] + _bezier(p1, pl, pt, 6) + _bezier(pt, pr, p1, 6)
                _outlined_poly(draw, pet, fill if k % 2 == 0 else _mix(fill, accent, 0.55), outline, stroke * 0.58)
            draw.ellipse([cx - r_in * 0.40, cy - r_in * 0.40, cx + r_in * 0.40, cy + r_in * 0.40], fill=accent, outline=outline, width=int(stroke * 0.55))
            return

        if shape == "ghost_flame":
            # Swirling 3-wisp ethereal fire vortex!
            for k in range(3):
                a = math.radians(angle + k * 120)
                p0 = (cx + r_in * 0.45 * math.cos(a), cy + r_in * 0.45 * math.sin(a))
                pm = (cx + r_out * 0.96 * math.cos(a + 0.45), cy + r_out * 0.96 * math.sin(a + 0.45))
                pt = (cx + r_out * 0.82 * math.cos(a + 1.15), cy + r_out * 0.82 * math.sin(a + 1.15))
                pi = (cx + r_in * 0.52 * math.cos(a + 0.75), cy + r_in * 0.52 * math.sin(a + 0.75))
                wisp = _bezier(p0, pm, pt, 8) + _bezier(pt, pi, p0, 8)
                _outlined_poly(draw, wisp, accent if k % 2 == 0 else fill, outline, stroke * 0.58)
            draw.ellipse([cx - r_in * 0.36, cy - r_in * 0.36, cx + r_in * 0.36, cy + r_in * 0.36], fill=hi, outline=outline, width=int(stroke * 0.5))
            return

        # candy_cream: scalloped frosted candy wheel with sprinkles & leading pearl comet!
        n_seg = 8
        for k in range(n_seg):
            a = math.radians(angle + k * (360.0 / n_seg))
            px = cx + (r_out + r_in) * 0.5 * math.cos(a)
            py = cy + (r_out + r_in) * 0.5 * math.sin(a)
            dot_r = (r_out - r_in) * (0.56 if k == 0 else (0.46 if k % 2 == 0 else 0.36))
            draw.ellipse([px - dot_r - stroke * 0.5, py - dot_r - stroke * 0.5,
                          px + dot_r + stroke * 0.5, py + dot_r + stroke * 0.5], fill=outline)
            draw.ellipse([px - dot_r, py - dot_r, px + dot_r, py + dot_r], fill=accent if k % 2 == 0 else fill)
            draw.ellipse([px - dot_r * 0.42, py - dot_r * 0.48, px - dot_r * 0.05, py - dot_r * 0.12], fill=hi)
        draw_motif(draw, "bell" if motif == "none" else motif, cx, cy, scale=r_in / 40.0, color=accent_dark, highlight=hi, outline=outline)

    def _draw_themed_arrow_head(p_tip: Pt, angle_deg: float, head_len: float, head_w: float) -> None:
        """Draw 12 genuinely distinct sculpted arrowheads pointing cleanly to p_tip along angle_deg."""
        rad = math.radians(angle_deg)
        ca, sa = math.cos(rad), math.sin(rad)

        def L(x: float, y: float) -> Pt:
            return (p_tip[0] + x * ca - y * sa, p_tip[1] + x * sa + y * ca)

        if shape == "star_wand":
            # Star-flared magical arrow tip with twin sparkle barbs
            pts = [L(0, 0), L(-head_len * 0.58, -head_w * 0.48), L(-head_len, -head_w * 1.05),
                   L(-head_len * 0.72, -head_w * 0.18), L(-head_len * 0.92, 0),
                   L(-head_len * 0.72, head_w * 0.18), L(-head_len, head_w * 1.05), L(-head_len * 0.58, head_w * 0.48)]
            _outlined_poly(draw, pts, accent, outline, stroke * 0.85)
            _sparkle(draw, *L(-head_len * 0.44, 0), head_w * 0.28, hi)
        elif shape == "quill_pen":
            # Split ink-nib arrow tip with crisp central nib slit!
            pts = [L(0, 0), L(-head_len * 0.65, -head_w * 0.92), L(-head_len, -head_w * 0.56),
                   L(-head_len * 0.84, 0), L(-head_len, head_w * 0.56), L(-head_len * 0.65, head_w * 0.92)]
            _outlined_poly(draw, pts, fill, outline, stroke * 0.85)
            _capsule(draw, L(-8, 0), L(-head_len * 0.58, 0), max(2.5, stroke * 0.36), outline)
        elif shape == "ice_crystal":
            # Razor-faceted diamond ice spear with prism highlight!
            pts = [L(0, 0), L(-head_len * 0.62, -head_w * 0.92), L(-head_len * 1.04, 0), L(-head_len * 0.62, head_w * 0.92)]
            _outlined_poly(draw, pts, fill, outline, stroke * 0.88)
            draw.polygon([L(-6, 0), L(-head_len * 0.60, -head_w * 0.76), L(-head_len * 0.88, 0)], fill=hi)
            draw.polygon([L(-6, 0), L(-head_len * 0.88, 0), L(-head_len * 0.60, head_w * 0.76)], fill=accent)
        elif shape == "cat_paw":
            # Plump rounded jelly arrow with cute twin cat-ear bulges & accent pad!
            pts = (_bezier(L(0, 0), L(-head_len * 0.42, -head_w * 1.05), L(-head_len * 0.96, -head_w * 0.82), 6)
                   + [L(-head_len * 0.84, 0)]
                   + _bezier(L(-head_len * 0.96, head_w * 0.82), L(-head_len * 0.42, head_w * 1.05), L(0, 0), 6))
            _outlined_poly(draw, pts, fill, outline, stroke * 0.88)
            pc = L(-head_len * 0.52, 0)
            rr = head_w * 0.30
            draw.ellipse([pc[0] - rr, pc[1] - rr, pc[0] + rr, pc[1] + rr], fill=accent)
        elif shape == "ribbon_bow":
            # Ribbon-collared spearhead with fluttering twin silk loops behind base!
            pts = [L(0, 0), L(-head_len * 0.88, -head_w * 0.88), L(-head_len * 0.76, 0), L(-head_len * 0.88, head_w * 0.88)]
            _outlined_poly(draw, pts, fill, outline, stroke * 0.85)
            # Small bow wings at base of head
            _outlined_poly(draw, [L(-head_len * 0.76, 0), L(-head_len * 1.15, -head_w * 0.82), L(-head_len * 1.02, -head_w * 0.20)], accent, outline, stroke * 0.65)
            _outlined_poly(draw, [L(-head_len * 0.76, 0), L(-head_len * 1.15, head_w * 0.82), L(-head_len * 1.02, head_w * 0.20)], accent, outline, stroke * 0.65)
        elif shape == "petal_elf":
            # Pointed botanical leaf-petal spear with central vein!
            pts = (_bezier(L(0, 0), L(-head_len * 0.46, -head_w * 0.98), L(-head_len * 0.98, -head_w * 0.26), 6)
                   + [L(-head_len * 0.84, 0)]
                   + _bezier(L(-head_len * 0.98, head_w * 0.26), L(-head_len * 0.46, head_w * 0.98), L(0, 0), 6))
            _outlined_poly(draw, pts, accent, outline, stroke * 0.85)
            _capsule(draw, L(-16, 0), L(-head_len * 0.76, 0), max(2.2, stroke * 0.34), hi)
        elif shape == "knight_dagger":
            # Forged sword tip with perpendicular metallic crossguard!
            pts = [L(0, 0), L(-head_len * 0.78, -head_w * 0.76), L(-head_len * 0.96, -head_w * 0.40),
                   L(-head_len * 0.96, head_w * 0.40), L(-head_len * 0.78, head_w * 0.76)]
            _outlined_poly(draw, pts, fill, outline, stroke * 0.85)
            _capsule(draw, L(-head_len * 0.96, -head_w * 1.02), L(-head_len * 0.96, head_w * 1.02), stroke * 1.55, outline)
            _capsule(draw, L(-head_len * 0.96, -head_w * 0.94), L(-head_len * 0.96, head_w * 0.94), stroke * 0.82, accent)
        elif shape == "crescent_star":
            # Sleek dart nestled in a curved golden crescent collar!
            cres = (_bezier(L(-head_len * 0.62, -head_w * 1.06), L(-head_len * 1.18, 0), L(-head_len * 0.62, head_w * 1.06), 8)
                    + _bezier(L(-head_len * 0.62, head_w * 1.06), L(-head_len * 0.88, 0), L(-head_len * 0.62, -head_w * 1.06), 8))
            _outlined_poly(draw, cres, accent, outline, stroke * 0.72)
            pts = [L(0, 0), L(-head_len * 0.86, -head_w * 0.72), L(-head_len * 0.70, 0), L(-head_len * 0.86, head_w * 0.72)]
            _outlined_poly(draw, pts, fill, outline, stroke * 0.85)
        elif shape == "folding_fan":
            # Pleated miniature folding-fan arrowhead with gilded rim!
            pts = [L(0, 0), L(-head_len * 0.90, -head_w * 1.02), L(-head_len * 1.04, -head_w * 0.36),
                   L(-head_len * 1.04, head_w * 0.36), L(-head_len * 0.90, head_w * 1.02)]
            _outlined_poly(draw, pts, fill, outline, stroke * 0.85)
            _thick_poly(draw, pts[1:], stroke * 0.75, accent, closed=False)
            draw.line([L(-18, 0), L(-head_len * 0.96, -head_w * 0.34)], fill=outline, width=max(2, int(stroke * 0.25)))
            draw.line([L(-18, 0), L(-head_len * 0.96, head_w * 0.34)], fill=outline, width=max(2, int(stroke * 0.25)))
        elif shape == "mecha_drone":
            # Angular detached cyber chevron thruster!
            pts = [L(0, 0), L(-head_len * 0.96, -head_w * 1.04), L(-head_len * 1.08, -head_w * 0.60),
                   L(-head_len * 0.56, 0), L(-head_len * 1.08, head_w * 0.60), L(-head_len * 0.96, head_w * 1.04)]
            _outlined_poly(draw, pts, accent, outline, stroke * 0.88)
            draw.polygon([L(-14, 0), L(-head_len * 0.56, -head_w * 0.36), L(-head_len * 0.42, 0), L(-head_len * 0.56, head_w * 0.36)], fill=hi)
        elif shape == "ghost_flame":
            # Flowing double-licking flame arrowhead!
            pts = (_bezier(L(0, 0), L(-head_len * 0.42, -head_w * 0.62), L(-head_len * 1.06, -head_w * 0.98), 6)
                   + [L(-head_len * 0.78, -head_w * 0.24), L(-head_len * 1.12, 0), L(-head_len * 0.78, head_w * 0.24)]
                   + _bezier(L(-head_len * 1.06, head_w * 0.98), L(-head_len * 0.42, head_w * 0.62), L(0, 0), 6))
            _outlined_poly(draw, pts, accent, outline, stroke * 0.85)
            draw.polygon([L(-16, 0), L(-head_len * 0.66, -head_w * 0.34), L(-head_len * 0.72, 0), L(-head_len * 0.66, head_w * 0.34)], fill=hi)
        else:
            # candy_cream: rounded frosted sugar-cone arrow with scalloped cream edge!
            pts = (_bezier(L(0, 0), L(-head_len * 0.52, -head_w * 0.94), L(-head_len * 0.92, -head_w * 0.80), 6)
                   + [L(-head_len * 0.98, -head_w * 0.35), L(-head_len * 0.82, 0), L(-head_len * 0.98, head_w * 0.35)]
                   + _bezier(L(-head_len * 0.92, head_w * 0.80), L(-head_len * 0.52, head_w * 0.94), L(0, 0), 6))
            _outlined_poly(draw, pts, accent, outline, stroke * 0.85)
            draw.polygon([L(-8, 0), L(-head_len * 0.64, -head_w * 0.56), L(-head_len * 0.54, 0), L(-head_len * 0.64, head_w * 0.56)], fill=fill)

    def _draw_center_theme_hub(cx: float, cy: float, r_hub: float = 34.0) -> None:
        """Draw distinct signature theme hub in center of Move & Resize shafts (zero duplicates!)."""
        _hub_motif = {
            "star_wand": "star", "quill_pen": "feather", "ice_crystal": "snowflake", "cat_paw": "paw",
            "ribbon_bow": "bow", "petal_elf": "clover", "knight_dagger": "gem", "crescent_star": "moon",
            "folding_fan": "sakura", "mecha_drone": "diamond", "ghost_flame": "flame", "candy_cream": "bell",
        }.get(shape, motif)
        if shape in ("ice_crystal", "mecha_drone"):
            n_v = 6
            pts = [(cx + r_hub * math.cos(math.radians(k * 60 + 30)), cy + r_hub * math.sin(math.radians(k * 60 + 30))) for k in range(n_v)]
            _outlined_poly(draw, pts, hi, outline, stroke * 0.72)
        elif shape == "knight_dagger":
            pts = [(cx, cy - r_hub * 1.08), (cx + r_hub * 1.08, cy), (cx, cy + r_hub * 1.08), (cx - r_hub * 1.08, cy)]
            _outlined_poly(draw, pts, accent, outline, stroke * 0.72)
        else:
            draw.ellipse([cx - r_hub, cy - r_hub, cx + r_hub, cy + r_hub], fill=outline)
            draw.ellipse([cx - r_hub + stroke * 0.65, cy - r_hub + stroke * 0.65,
                          cx + r_hub - stroke * 0.65, cy + r_hub - stroke * 0.65], fill=hi)
        if _hub_motif and _hub_motif != "none":
            draw_motif(draw, _hub_motif, cx, cy, scale=r_hub / 44.0, color=accent_dark, highlight=hi, outline=outline)

    def _draw_double_resize(angle_deg: float, single_up: bool = False) -> None:
        cx, cy = 256.0, 256.0
        half = 212.0
        p1 = _rot(cx - half, cy, cx, cy, angle_deg)
        p2 = _rot(cx + half, cy, cx, cy, angle_deg)
        s1 = _rot(cx - half * 0.56, cy, cx, cy, angle_deg)
        s2 = _rot(cx + half * 0.56, cy, cx, cy, angle_deg)
        _capsule(draw, s1, s2, stroke * 3.1, outline)
        _capsule(draw, s1, s2, stroke * 1.65, fill)
        _draw_themed_arrow_head(p2, angle_deg, 108.0, 74.0)
        if not single_up:
            _draw_themed_arrow_head(p1, angle_deg + 180.0, 108.0, 74.0)
            _draw_center_theme_hub(cx, cy, 32.0)
        else:
            # Theme-tailored base finial on Alternate up-arrow!
            _capsule(draw, (cx - 64, cy + 166), (cx + 64, cy + 166), stroke * 1.45, outline)
            _capsule(draw, (cx - 56, cy + 166), (cx + 56, cy + 166), stroke * 0.78, accent)
            _draw_center_theme_hub(cx, cy + 78.0, 34.0)

    def _draw_pointing_hand(ox: float, oy: float, sc: float = 1.0) -> None:
        # Clean themed pointing hand (for Link, Pin, Person) anchored at fingertip (208, 32) / (168, 32)
        def hp(x: float, y: float) -> Pt:
            return (ox + x * sc, oy + y * sc)

        # Signature themed wrist cuff silhouette per style!
        if shape == "knight_dagger":
            cuff = [hp(116, 354), hp(338, 354), hp(326, 442), hp(228, 460), hp(128, 442)]
        elif shape == "mecha_drone":
            cuff = [hp(122, 366), hp(150, 344), hp(304, 344), hp(332, 366), hp(320, 444), hp(134, 444)]
        elif shape == "folding_fan":
            cuff = [hp(112, 372), hp(342, 372), hp(356, 446), hp(98, 446)]
        elif shape == "ribbon_bow":
            cuff = [hp(126, 364), hp(328, 364), hp(346, 448), hp(280, 424), hp(228, 448), hp(176, 424), hp(108, 448)]
        else:
            cuff = [hp(132, 366), hp(322, 366), hp(314, 436), hp(142, 436)]
        _outlined_poly(draw, cuff, accent, outline, stroke * 0.9 * sc)
        # Palm + thumb + curled fingers
        palm = [hp(156, 206), hp(336, 206), hp(344, 336), hp(308, 382), hp(160, 382), hp(122, 304)]
        _outlined_poly(draw, palm, fill, outline, stroke * 0.9 * sc)
        # Extended index finger pointing crisply upward at hotspot!
        _capsule(draw, hp(192, 44), hp(192, 226), 68 * sc + stroke * 1.4 * sc, outline)
        _capsule(draw, hp(192, 44), hp(192, 226), 62 * sc, fill)
        # Curled fingers & thumb
        for fx, fy0, fy1 in [(248, 178, 250), (294, 194, 260), (332, 220, 274)]:
            _capsule(draw, hp(fx, fy0), hp(fx, fy1), 54 * sc + stroke * 1.1 * sc, outline)
            _capsule(draw, hp(fx, fy0), hp(fx, fy1), 48 * sc, fill)
        _capsule(draw, hp(106, 228), hp(158, 294), 56 * sc + stroke * 1.1 * sc, outline)
        _capsule(draw, hp(106, 228), hp(158, 294), 50 * sc, fill)
        # Distinct signature theme ornament on palm & cuff (zero generic clones across 12 themes!)
        if shape == "cat_paw":
            draw.ellipse([hp(226, 278)[0] - 38 * sc, hp(226, 278)[1] - 30 * sc,
                          hp(226, 278)[0] + 38 * sc, hp(226, 278)[1] + 30 * sc], fill=accent)
            for bx, by in [(192, 102), (248, 202), (294, 214)]:
                draw.ellipse([hp(bx, by)[0] - 14 * sc, hp(bx, by)[1] - 14 * sc,
                              hp(bx, by)[0] + 14 * sc, hp(bx, by)[1] + 14 * sc], fill=accent)
        elif shape == "star_wand":
            _sparkle(draw, *hp(228, 302), 34 * sc, accent)
            _sparkle(draw, *hp(228, 302), 18 * sc, hi)
            _sparkle(draw, *hp(192, 118), 18 * sc, accent)
        elif shape == "quill_pen":
            draw_motif(draw, "feather", *hp(228, 304), scale=1.08 * sc, color=accent_dark, highlight=hi, outline=outline)
        elif shape == "ice_crystal":
            draw_motif(draw, "snowflake", *hp(228, 302), scale=1.05 * sc, color=accent, highlight=hi, outline=outline)
        elif shape == "ribbon_bow":
            draw_motif(draw, "bow", *hp(228, 392), scale=1.22 * sc, color=hi, highlight=hi, outline=outline)
        elif shape == "petal_elf":
            draw_motif(draw, "clover", *hp(228, 302), scale=1.08 * sc, color=accent, highlight=hi, outline=outline)
        elif shape == "knight_dagger":
            draw_motif(draw, "gem", *hp(228, 396), scale=1.05 * sc, color=hi, highlight=hi, outline=outline)
            _capsule(draw, hp(150, 368), hp(306, 368), stroke * 0.55 * sc, hi)
        elif shape == "crescent_star":
            draw_motif(draw, "moon", *hp(228, 302), scale=1.08 * sc, color=accent, highlight=hi, outline=outline)
        elif shape == "folding_fan":
            draw_motif(draw, "sakura", *hp(228, 302), scale=1.08 * sc, color=accent_dark, highlight=hi, outline=outline)
            _capsule(draw, hp(122, 412), hp(332, 412), stroke * 0.45 * sc, hi)
        elif shape == "mecha_drone":
            draw_motif(draw, "diamond", *hp(228, 302), scale=1.05 * sc, color=accent, highlight=hi, outline=outline)
            _capsule(draw, hp(160, 212), hp(316, 212), stroke * 0.42 * sc, outline)
        elif shape == "ghost_flame":
            draw_motif(draw, "flame", *hp(228, 302), scale=1.08 * sc, color=accent, highlight=hi, outline=outline)
        elif shape == "candy_cream":
            # Scalloped icing rim across wrist cuff + sweet pearl
            for k in range(5):
                sx = 148 + k * 40
                draw.ellipse([hp(sx, 366)[0] - 20 * sc, hp(sx, 366)[1] - 16 * sc,
                              hp(sx, 366)[0] + 20 * sc, hp(sx, 366)[1] + 18 * sc], fill=hi, outline=outline, width=max(2, int(stroke * 0.35)))
            draw_motif(draw, "bell", *hp(228, 296), scale=0.98 * sc, color=accent_dark, highlight=hi, outline=outline)

    # ---------------- DISPATCH ALL 17 CURSOR STATES ----------------
    if state_key == "Normal":
        draw_sculpted_primary(draw, shape, tip=(44.0, 28.0), scale=1.12, stroke=stroke,
                              outline=outline, fill=fill, accent=accent, accent_dark=accent_dark, hi=hi, motif=motif)

    elif state_key == "Help":
        draw_sculpted_primary(draw, shape, tip=(36.0, 28.0), scale=0.84, stroke=stroke,
                              outline=outline, fill=fill, accent=accent, accent_dark=accent_dark, hi=hi, motif=motif)
        # Bold themed question badge at bottom-right
        q_pts = _bezier((308, 262), (344, 210), (402, 218), 8) + _bezier((402, 218), (452, 240), (416, 296), 8) + [(378, 328), (378, 366)]
        _thick_poly(draw, q_pts, stroke * 3.1, outline, closed=False)
        _thick_poly(draw, q_pts, stroke * 1.75, accent, closed=False)
        dr = stroke * 1.5
        draw.ellipse([378 - dr, 424 - dr, 378 + dr, 424 + dr], fill=outline)
        dr2 = stroke * 0.85
        draw.ellipse([378 - dr2, 424 - dr2, 378 + dr2, 424 + dr2], fill=hi)

    elif state_key == "Working":
        draw_sculpted_primary(draw, shape, tip=(32.0, 28.0), scale=0.78, stroke=stroke,
                              outline=outline, fill=fill, accent=accent, accent_dark=accent_dark, hi=hi, motif=motif)
        _draw_spinner(372.0, 368.0, 108.0, 56.0, spinner_angle_deg)

    elif state_key == "Busy":
        _draw_spinner(256.0, 256.0, 198.0, 108.0, spinner_angle_deg)

    elif state_key == "Precision":
        # Ultra-crisp open-center crosshair with distinct theme geometry per style & subtle rotating ticks!
        cx, cy = 256.0, 256.0
        r_ring = 136.0
        if shape == "mecha_drone":
            pts = [(cx + r_ring * math.cos(math.radians(k * 45 + 22.5)), cy + r_ring * math.sin(math.radians(k * 45 + 22.5))) for k in range(8)]
            _thick_poly(draw, pts, stroke * 1.45, outline, closed=True)
            _thick_poly(draw, pts, stroke * 0.72, accent, closed=True)
            for bx, by in [(-1, -1), (1, -1), (1, 1), (-1, 1)]:
                _capsule(draw, (cx + bx * 142, cy + by * 112), (cx + bx * 164, cy + by * 164), stroke * 1.1, outline)
        elif shape == "ice_crystal":
            pts = [(cx + r_ring * 1.04 * math.cos(math.radians(k * 60 + 30)), cy + r_ring * 1.04 * math.sin(math.radians(k * 60 + 30))) for k in range(6)]
            _thick_poly(draw, pts, stroke * 1.45, outline, closed=True)
            _thick_poly(draw, pts, stroke * 0.72, accent, closed=True)
        elif shape == "knight_dagger":
            pts = [(cx, cy - r_ring * 1.08), (cx + r_ring * 1.08, cy), (cx, cy + r_ring * 1.08), (cx - r_ring * 1.08, cy)]
            _thick_poly(draw, pts, stroke * 1.50, outline, closed=True)
            _thick_poly(draw, pts, stroke * 0.78, accent, closed=True)
        else:
            ring_scale = {
                "star_wand": 1.02, "quill_pen": 0.96, "cat_paw": 1.04, "ribbon_bow": 0.98,
                "petal_elf": 1.00, "crescent_star": 1.06, "folding_fan": 0.94,
                "ghost_flame": 1.05, "candy_cream": 0.97,
            }.get(shape, 1.0)
            rr = r_ring * ring_scale
            draw.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], outline=outline, width=int(stroke * 1.35))
            draw.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], outline=accent, width=int(stroke * 0.65))
        for k in range(4):
            a_tick = math.radians(spinner_angle_deg + k * 90.0 + 45.0)
            tx = cx + (r_ring + 24.0) * math.cos(a_tick)
            ty = cy + (r_ring + 24.0) * math.sin(a_tick)
            tr = 11.0 if k % 2 == 0 else 8.0
            draw.ellipse([tx - tr - 3.5, ty - tr - 3.5, tx + tr + 3.5, ty + tr + 3.5], fill=outline)
            draw.ellipse([tx - tr, ty - tr, tx + tr, ty + tr], fill=hi if k % 2 == 0 else accent)
        _shape_emblem = {
            "star_wand": "star", "quill_pen": "feather", "ice_crystal": "snowflake", "cat_paw": "paw",
            "ribbon_bow": "bow", "petal_elf": "clover", "knight_dagger": "gem", "crescent_star": "moon",
            "folding_fan": "sakura", "mecha_drone": "diamond", "ghost_flame": "flame", "candy_cream": "bell",
        }.get(shape, motif)
        if _shape_emblem and _shape_emblem != "none":
            draw_motif(draw, _shape_emblem, cx + 148.0, cy + 148.0, scale=0.82, color=accent, highlight=hi, outline=outline)
        for p1, p2 in [((cx, 38), (cx, 196)), ((cx, 316), (cx, 474)), ((38, cy), (196, cy)), ((316, cy), (474, cy))]:
            _capsule(draw, p1, p2, stroke * 1.85, outline)
            _capsule(draw, p1, p2, stroke * 0.95, fill)
        draw.ellipse([cx - 16, cy - 16, cx + 16, cy + 16], fill=outline)
        draw.ellipse([cx - 9, cy - 9, cx + 9, cy + 9], fill=accent)

    elif state_key == "Text":
        # Functional razor-clear vertical I-beam with 12 genuinely distinct themed finials (ZERO duplicates!)
        cx = 256.0
        # Top & bottom crossbars (slightly styled per theme while keeping crisp readable I-beam silhouette)
        if shape == "mecha_drone":
            # Angular tech brackets at top and bottom
            top_b = [(cx - 96, 98), (cx - 72, 66), (cx + 72, 66), (cx + 96, 98)]
            bot_b = [(cx - 96, 414), (cx - 72, 446), (cx + 72, 446), (cx + 96, 414)]
            _thick_poly(draw, top_b, stroke * 2.1, outline, closed=False)
            _thick_poly(draw, top_b, stroke * 1.05, accent, closed=False)
            _thick_poly(draw, bot_b, stroke * 2.1, outline, closed=False)
            _thick_poly(draw, bot_b, stroke * 1.05, accent, closed=False)
        elif shape == "knight_dagger":
            # Crossguard hilt top + pointed blade serif bottom
            _capsule(draw, (cx - 102, 78), (cx + 102, 78), stroke * 2.25, outline)
            _capsule(draw, (cx - 94, 78), (cx + 94, 78), stroke * 1.15, accent)
            _capsule(draw, (cx - 70, 444), (cx + 70, 444), stroke * 2.0, outline)
            _capsule(draw, (cx - 62, 444), (cx + 62, 444), stroke * 1.05, fill)
        else:
            for y_bar in (72.0, 440.0):
                _capsule(draw, (cx - 86, y_bar), (cx + 86, y_bar), stroke * 2.1, outline)
                _capsule(draw, (cx - 80, y_bar), (cx + 80, y_bar), stroke * 1.1, accent)
        # Slender crisp center stem (never obstructs text reading line!)
        _capsule(draw, (cx, 74), (cx, 438), stroke * 1.9, outline)
        _capsule(draw, (cx, 74), (cx, 438), stroke * 0.95, fill)

        # Signature themed top & bottom finials for ALL 12 sculpted themes!
        if shape == "star_wand":
            for sy in (66.0, 446.0):
                _outlined_poly(draw, _star_pts(cx, sy, 42.0, 17.0, points=4, start_deg=-90.0), accent, outline, stroke * 0.65)
                _sparkle(draw, cx, sy, 22.0, hi)
        elif shape == "quill_pen":
            # Feathered plume crest curving right off top serif + nib diamond bottom
            pl = _bezier((cx - 8, 72), (cx + 42, 16), (cx + 114, 34), 8) + _bezier((cx + 114, 34), (cx + 66, 86), (cx - 8, 72), 8)
            _outlined_poly(draw, pl, fill, outline, stroke * 0.75)
            _outlined_poly(draw, [(cx, 474), (cx + 28, 440), (cx, 408), (cx - 28, 440)], accent, outline, stroke * 0.65)
        elif shape == "ice_crystal":
            for sx in (cx - 88, cx + 88):
                for sy in (72, 440):
                    _outlined_poly(draw, [(sx, sy - 26), (sx + 22, sy), (sx, sy + 26), (sx - 22, sy)], hi, outline, stroke * 0.55)
            _outlined_poly(draw, [(cx, 32), (cx + 26, 72), (cx, 108), (cx - 26, 72)], accent, outline, stroke * 0.62)
        elif shape == "cat_paw":
            # Cute cat ears on top serif + round paw beans on bottom serif!
            _outlined_poly(draw, [(cx - 72, 72), (cx - 56, 26), (cx - 24, 68)], accent, outline, stroke * 0.65)
            _outlined_poly(draw, [(cx + 24, 68), (cx + 56, 26), (cx + 72, 72)], accent, outline, stroke * 0.65)
            for bx in (cx - 82, cx, cx + 82):
                draw.ellipse([bx - 18, 424, bx + 18, 460], fill=outline)
                draw.ellipse([bx - 11, 431, bx + 11, 453], fill=hi)
        elif shape == "ribbon_bow":
            draw_motif(draw, "bow", cx, 66, scale=1.35, color=accent, highlight=hi, outline=outline)
            _outlined_poly(draw, [(cx - 82, 440), (cx - 112, 466), (cx - 88, 438), (cx - 112, 416)], accent, outline, stroke * 0.55)
            _outlined_poly(draw, [(cx + 82, 440), (cx + 112, 466), (cx + 88, 438), (cx + 112, 416)], accent, outline, stroke * 0.55)
        elif shape == "petal_elf":
            # Twin botanical leaves sprouting from top bar + vine buds at bottom
            lf_l = _bezier((cx, 70), (cx - 54, 18), (cx - 96, 46), 6) + _bezier((cx - 96, 46), (cx - 52, 86), (cx, 70), 6)
            lf_r = _bezier((cx, 70), (cx + 54, 18), (cx + 96, 46), 6) + _bezier((cx + 96, 46), (cx + 52, 86), (cx, 70), 6)
            _outlined_poly(draw, lf_l, accent, outline, stroke * 0.62)
            _outlined_poly(draw, lf_r, fill, outline, stroke * 0.62)
            draw_motif(draw, "clover", cx, 440, scale=0.88, color=accent, highlight=hi, outline=outline)
        elif shape == "knight_dagger":
            # Pommel gem at top + forged diamond tip at bottom
            _outlined_poly(draw, [(cx, 28), (cx + 28, 72), (cx, 108), (cx - 28, 72)], hi, outline, stroke * 0.68)
            _outlined_poly(draw, [(cx - 24, 432), (cx + 24, 432), (cx, 480)], accent, outline, stroke * 0.68)
        elif shape == "crescent_star":
            # Golden crescent moon cradle crowning top serif + twin star dots at bottom
            cr = [(cx + 46 * math.cos(math.radians(a)), 62 + 46 * math.sin(math.radians(a))) for a in range(15, 170, 15)] + \
                 [(cx + 34 * math.cos(math.radians(a)), 50 + 34 * math.sin(math.radians(a))) for a in range(165, 20, -15)]
            _outlined_poly(draw, cr, accent, outline, stroke * 0.60)
            _sparkle(draw, cx - 78, 440, 22, hi)
            _sparkle(draw, cx + 78, 440, 22, hi)
        elif shape == "folding_fan":
            # Mini pleated fan crown on top serif + tassel drop below bottom serif
            fan_pts = [(cx, 82)] + [(cx + 68 * math.cos(math.radians(a)), 82 + 68 * math.sin(math.radians(a))) for a in range(-155, -24, 18)]
            _outlined_poly(draw, fan_pts, fill, outline, stroke * 0.65)
            _thick_poly(draw, fan_pts[1:], stroke * 0.6, accent, closed=False)
            _capsule(draw, (cx, 442), (cx + 26, 476), stroke * 0.9, outline)
            _capsule(draw, (cx, 442), (cx + 26, 476), stroke * 0.45, accent)
        elif shape == "mecha_drone":
            hex_t = [(cx + 26 * math.cos(math.radians(k * 60)), 66 + 26 * math.sin(math.radians(k * 60))) for k in range(6)]
            _outlined_poly(draw, hex_t, hi, outline, stroke * 0.62)
            hex_b = [(cx + 24 * math.cos(math.radians(k * 60)), 446 + 24 * math.sin(math.radians(k * 60))) for k in range(6)]
            _outlined_poly(draw, hex_b, accent, outline, stroke * 0.62)
        elif shape == "ghost_flame":
            fl = _bezier((cx, 18), (cx + 42, 46), (cx + 26, 86), 6) + [(cx, 96), (cx - 26, 86)] + _bezier((cx - 26, 86), (cx - 42, 46), (cx, 18), 6)
            _outlined_poly(draw, fl, accent, outline, stroke * 0.65)
            draw.ellipse([cx - 12, 428, cx + 12, 452], fill=hi, outline=outline, width=4)
        elif shape == "candy_cream":
            # Scalloped whipped-cream pearls along top & bottom crossbars!
            for sx in (cx - 72, cx - 24, cx + 24, cx + 72):
                draw.ellipse([sx - 20, 52, sx + 20, 92], fill=fill, outline=outline, width=max(3, int(stroke * 0.42)))
            draw.ellipse([cx - 22, 418, cx + 22, 462], fill=hi, outline=outline, width=max(3, int(stroke * 0.45)))

    elif state_key == "HandWriting":
        if shape in ("quill_pen", "star_wand"):
            draw_sculpted_primary(draw, shape, tip=(28.0, 28.0), scale=1.18, stroke=stroke,
                                  outline=outline, fill=fill, accent=accent, accent_dark=accent_dark, hi=hi, motif=motif)
        else:
            ang = math.radians(45.0)
            ca, sa = math.cos(ang), math.sin(ang)

            def pen(u: float, v: float) -> Pt:
                return (28.0 + u * ca - v * sa, 28.0 + u * sa + v * ca)

            w_body = {"folding_fan": 44, "knight_dagger": 46, "ice_crystal": 48, "mecha_drone": 52,
                      "cat_paw": 60, "candy_cream": 62, "ribbon_bow": 54, "petal_elf": 50,
                      "crescent_star": 50, "ghost_flame": 56}.get(shape, 54)
            nib = [pen(0, 0), pen(128, -w_body), pen(128, w_body)]
            body = [pen(128, -w_body), pen(476, -w_body), pen(528, 0), pen(476, w_body), pen(128, w_body)]
            _outlined_poly(draw, body, accent, outline, stroke * 0.95)
            _outlined_poly(draw, nib, fill, outline, stroke * 0.95)
            draw.polygon([pen(0, 0), pen(52, -w_body * 0.42), pen(52, w_body * 0.42)], fill=outline)
            _capsule(draw, pen(164, -w_body * 0.4), pen(420, -w_body * 0.4), stroke * 0.65, hi)
            _hw_emblem = {
                "ice_crystal": "snowflake", "cat_paw": "paw", "ribbon_bow": "bow",
                "petal_elf": "clover", "knight_dagger": "gem", "crescent_star": "moon",
                "folding_fan": "sakura", "mecha_drone": "diamond", "ghost_flame": "flame",
                "candy_cream": "bell",
            }.get(shape, motif)
            if _hw_emblem and _hw_emblem != "none":
                draw_motif(draw, _hw_emblem, *pen(312, 0), scale=1.18, color=fill, highlight=hi, outline=outline)
        ph = math.radians(spinner_angle_deg)
        sx = 156.0 + 26.0 * math.cos(ph)
        sy = 336.0 + 18.0 * math.sin(ph)
        _sparkle(draw, sx, sy, 22.0 + 6.0 * math.sin(ph), accent)
        _sparkle(draw, sx, sy, 12.0 + 3.0 * math.sin(ph), hi)

    elif state_key == "Unavailable":
        # Universal prohibition ring + slash with 12 genuinely distinct sculpted theme frames (ZERO duplicates!)
        cx, cy, ro, ri = 256.0, 256.0, 194.0, 126.0
        pad = stroke * 0.65

        if shape == "ice_crystal":
            # Hexagonal faceted frost prohibition shield
            outer_p = [(cx + (ro + 10) * math.cos(math.radians(k * 60 + 30)), cy + (ro + 10) * math.sin(math.radians(k * 60 + 30))) for k in range(6)]
            inner_p = [(cx + (ri - 4) * math.cos(math.radians(k * 60 + 30)), cy + (ri - 4) * math.sin(math.radians(k * 60 + 30))) for k in range(6)]
            _outlined_poly(draw, outer_p, fill, outline, stroke * 1.0)
            hm = Image.new("L", (S, S), 255)
            ImageDraw.Draw(hm).polygon(inner_p, fill=0)
            img.putalpha(Image.composite(img.getchannel("A"), Image.new("L", (S, S), 0), hm))
            draw = ImageDraw.Draw(img)
            _thick_poly(draw, inner_p, stroke * 0.9, outline, closed=True)
        elif shape == "mecha_drone":
            # Octagonal cyber caution frame
            outer_p = [(cx + (ro + 8) * math.cos(math.radians(k * 45 + 22.5)), cy + (ro + 8) * math.sin(math.radians(k * 45 + 22.5))) for k in range(8)]
            inner_p = [(cx + (ri - 4) * math.cos(math.radians(k * 45 + 22.5)), cy + (ri - 4) * math.sin(math.radians(k * 45 + 22.5))) for k in range(8)]
            _outlined_poly(draw, outer_p, fill, outline, stroke * 1.0)
            hm = Image.new("L", (S, S), 255)
            ImageDraw.Draw(hm).polygon(inner_p, fill=0)
            img.putalpha(Image.composite(img.getchannel("A"), Image.new("L", (S, S), 0), hm))
            draw = ImageDraw.Draw(img)
            _thick_poly(draw, inner_p, stroke * 0.9, outline, closed=True)
        elif shape == "knight_dagger":
            # Heraldic knight shield prohibition crest
            outer_p = [(cx - 178, cy - 176), (cx + 178, cy - 176), (cx + 186, cy + 28), (cx + 112, cy + 148), (cx, cy + 216), (cx - 112, cy + 148), (cx - 186, cy + 28)]
            inner_p = [(cx - 112, cy - 112), (cx + 112, cy - 112), (cx + 116, cy + 18), (cx + 68, cy + 92), (cx, cy + 136), (cx - 68, cy + 92), (cx - 116, cy + 18)]
            _outlined_poly(draw, outer_p, fill, outline, stroke * 1.0)
            hm = Image.new("L", (S, S), 255)
            ImageDraw.Draw(hm).polygon(inner_p, fill=0)
            img.putalpha(Image.composite(img.getchannel("A"), Image.new("L", (S, S), 0), hm))
            draw = ImageDraw.Draw(img)
            _thick_poly(draw, inner_p, stroke * 0.9, outline, closed=True)
        else:
            # Base crisp prohibition ring
            draw.ellipse([cx - ro - pad, cy - ro - pad, cx + ro + pad, cy + ro + pad], fill=outline)
            draw.ellipse([cx - ro, cy - ro, cx + ro, cy + ro], fill=fill)
            draw.ellipse([cx - ri - pad, cy - ri - pad, cx + ri + pad, cy + ri + pad], fill=outline)
            hm = Image.new("L", (S, S), 255)
            ImageDraw.Draw(hm).ellipse([cx - ri + pad * 0.6, cy - ri + pad * 0.6, cx + ri - pad * 0.6, cy + ri - pad * 0.6], fill=0)
            img.putalpha(Image.composite(img.getchannel("A"), Image.new("L", (S, S), 0), hm))
            draw = ImageDraw.Draw(img)
            draw.ellipse([cx - ro - pad, cy - ro - pad, cx + ro + pad, cy + ro + pad], outline=outline, width=int(stroke))

        # Diagonal prohibition slash
        p1 = _rot(cx - ri - 36, cy, cx, cy, 45)
        p2 = _rot(cx + ri + 36, cy, cx, cy, 45)
        _capsule(draw, p1, p2, stroke * 4.0, outline)
        _capsule(draw, p1, p2, stroke * 2.2, accent)

        # Signature perimeter theme accents unique to EVERY single one of the 12 styles!
        if shape == "star_wand":
            for a_d in (-90, 0, 90, 180):
                px, py = cx + (ro + 16) * math.cos(math.radians(a_d)), cy + (ro + 16) * math.sin(math.radians(a_d))
                _outlined_poly(draw, _star_pts(px, py, 34, 14, 4, -90), accent, outline, stroke * 0.55)
        elif shape == "quill_pen":
            # Feather plume crest tucked gracefully onto top-right rim
            pl = _bezier((cx + 96, cy - 160), (cx + 186, cy - 224), (cx + 224, cy - 122), 8) + _bezier((cx + 224, cy - 122), (cx + 180, cy - 78), (cx + 116, cy - 124), 8)
            _outlined_poly(draw, pl, accent, outline, stroke * 0.72)
        elif shape == "cat_paw":
            # Twin cute cat ears rising from upper rim!
            _outlined_poly(draw, [(cx - 134, cy - 132), (cx - 166, cy - 226), (cx - 56, cy - 182)], fill, outline, stroke * 0.85)
            _outlined_poly(draw, [(cx + 134, cy - 132), (cx + 166, cy - 226), (cx + 56, cy - 182)], fill, outline, stroke * 0.85)
            draw.polygon([(cx - 124, cy - 144), (cx - 146, cy - 196), (cx - 76, cy - 172)], fill=accent)
            draw.polygon([(cx + 124, cy - 144), (cx + 146, cy - 196), (cx + 76, cy - 172)], fill=accent)
        elif shape == "ribbon_bow":
            draw_motif(draw, "bow", cx - 122, cy - 128, scale=1.55, color=accent, highlight=hi, outline=outline)
        elif shape == "petal_elf":
            # Paired leaves on top-right & bottom-left rim!
            for sx, sy, sgn in [(cx + 136, cy - 136, 1), (cx - 136, cy + 136, -1)]:
                lf = _bezier((sx, sy), (sx + sgn * 66, sy - sgn * 24), (sx + sgn * 82, sy - sgn * 78), 6) + _bezier((sx + sgn * 82, sy - sgn * 78), (sx + sgn * 24, sy - sgn * 66), (sx, sy), 6)
                _outlined_poly(draw, lf, accent, outline, stroke * 0.65)
        elif shape == "crescent_star":
            draw_motif(draw, "moon", cx + 136, cy - 136, scale=1.45, color=hi, highlight=hi, outline=outline)
            _sparkle(draw, cx - 146, cy + 146, 30, accent)
        elif shape == "folding_fan":
            # 12 radial bamboo pleat notches around the medallion rim + bottom tassel
            for k in range(12):
                a = math.radians(k * 30)
                draw.line([(cx + (ri + 8) * math.cos(a), cy + (ri + 8) * math.sin(a)),
                           (cx + (ro - 6) * math.cos(a), cy + (ro - 6) * math.sin(a))], fill=outline, width=max(2, int(stroke * 0.28)))
            _capsule(draw, (cx, cy + ro), (cx + 34, cy + ro + 48), stroke * 0.9, outline)
            _capsule(draw, (cx, cy + ro), (cx + 34, cy + ro + 48), stroke * 0.45, accent)
        elif shape == "ghost_flame":
            # Rising flame licks along outer top & bottom edges
            for ang_d in (-110, -70, 70, 110):
                a = math.radians(ang_d)
                p_b1 = (cx + (ro - 8) * math.cos(a - 0.16), cy + (ro - 8) * math.sin(a - 0.16))
                p_b2 = (cx + (ro - 8) * math.cos(a + 0.16), cy + (ro - 8) * math.sin(a + 0.16))
                p_t = (cx + (ro + 48) * math.cos(a), cy + (ro + 48) * math.sin(a))
                _outlined_poly(draw, [p_b1, p_t, p_b2], accent, outline, stroke * 0.55)
        elif shape == "candy_cream":
            # Scalloped frosted donut pearls circling rim!
            for k in range(8):
                a = math.radians(k * 45 + 22.5)
                px, py = cx + (ro - 12) * math.cos(a), cy + (ro - 12) * math.sin(a)
                draw.ellipse([px - 22, py - 22, px + 22, py + 22], fill=hi, outline=outline, width=max(3, int(stroke * 0.4)))

    elif state_key == "Vertical":
        _draw_double_resize(90.0)
    elif state_key == "Horizontal":
        _draw_double_resize(0.0)
    elif state_key == "Diagonal1":
        _draw_double_resize(45.0)
    elif state_key == "Diagonal2":
        _draw_double_resize(-45.0)
    elif state_key == "Alternate":
        _draw_double_resize(-90.0, single_up=True)

    elif state_key == "Move":
        cx, cy = 256.0, 256.0
        half = 214.0
        _capsule(draw, (cx - half * 0.56, cy), (cx + half * 0.56, cy), stroke * 2.8, outline)
        _capsule(draw, (cx, cy - half * 0.56), (cx, cy + half * 0.56), stroke * 2.8, outline)
        _capsule(draw, (cx - half * 0.56, cy), (cx + half * 0.56, cy), stroke * 1.5, fill)
        _capsule(draw, (cx, cy - half * 0.56), (cx, cy + half * 0.56), stroke * 1.5, fill)
        for ang, pt in [(0.0, (cx + half, cy)), (180.0, (cx - half, cy)), (90.0, (cx, cy + half)), (-90.0, (cx, cy - half))]:
            _draw_themed_arrow_head(pt, ang, 94.0, 68.0)
        _draw_center_theme_hub(cx, cy, 34.0)

    elif state_key == "Link":
        _draw_pointing_hand(22.0, 12.0, 0.98)

    elif state_key == "Pin":
        _draw_pointing_hand(-12.0, 22.0, 0.88)
        pcx, pcy = 414.0, 126.0
        if shape in ("ice_crystal", "knight_dagger", "mecha_drone"):
            pts = [(pcx, pcy - 78), (pcx + 56, pcy - 22), (pcx, pcy + 88), (pcx - 56, pcy - 22)]
            _outlined_poly(draw, pts, accent, outline, stroke * 0.95)
            draw.polygon([(pcx, pcy - 44), (pcx + 22, pcy - 20), (pcx, pcy + 4), (pcx - 22, pcy - 20)], fill=hi, outline=outline)
        else:
            pts = [(pcx + 56 * math.cos(math.radians(d)), pcy - 20 + 56 * math.sin(math.radians(d))) for d in range(155, 386, 12)] + [(pcx, pcy + 84)]
            _outlined_poly(draw, pts, accent, outline, stroke * 0.95)
            draw.ellipse([pcx - 24, pcy - 44, pcx + 24, pcy + 4], fill=outline)
            draw.ellipse([pcx - 14, pcy - 34, pcx + 14, pcy - 6], fill=hi)
        # Theme topper on Pin badge
        if shape == "star_wand":
            _sparkle(draw, pcx, pcy - 86, 26, hi)
        elif shape == "cat_paw":
            _outlined_poly(draw, [(pcx - 42, pcy - 54), (pcx - 52, pcy - 98), (pcx - 12, pcy - 74)], accent, outline, stroke * 0.55)
            _outlined_poly(draw, [(pcx + 12, pcy - 74), (pcx + 52, pcy - 98), (pcx + 42, pcy - 54)], accent, outline, stroke * 0.55)
        elif shape == "ribbon_bow":
            draw_motif(draw, "bow", pcx, pcy - 76, scale=0.88, color=hi, highlight=hi, outline=outline)
        elif shape == "crescent_star":
            draw_motif(draw, "moon", pcx + 42, pcy - 74, scale=0.72, color=hi, highlight=hi, outline=outline)

    elif state_key == "Person":
        _draw_pointing_hand(-18.0, 22.0, 0.88)
        pcx, pcy, pad = 414.0, 126.0, int(round(stroke * 0.85))
        draw.ellipse([int(pcx - 36 - pad), int(pcy - 80 - pad), int(pcx + 36 + pad), int(pcy - 8 + pad)], fill=outline)
        draw.rounded_rectangle([int(pcx - 62 - pad), int(pcy + 4 - pad), int(pcx + 62 + pad), int(pcy + 78 + pad)], radius=32, fill=outline)
        draw.ellipse([int(pcx - 36), int(pcy - 80), int(pcx + 36), int(pcy - 8)], fill=accent)
        draw.rounded_rectangle([int(pcx - 62), int(pcy + 4), int(pcx + 62), int(pcy + 78)], radius=28, fill=accent)
        draw.rounded_rectangle([int(pcx - 18), int(pcy + 30), int(pcx + 18), int(pcy + 64)], radius=8, fill=hi)
        # Signature theme crown/accent atop Person badge!
        if shape == "star_wand":
            _sparkle(draw, pcx, pcy - 94, 24, hi)
        elif shape == "cat_paw":
            _outlined_poly(draw, [(pcx - 32, pcy - 68), (pcx - 40, pcy - 104), (pcx - 8, pcy - 80)], accent, outline, stroke * 0.5)
            _outlined_poly(draw, [(pcx + 8, pcy - 80), (pcx + 40, pcy - 104), (pcx + 32, pcy - 68)], accent, outline, stroke * 0.5)
        elif shape == "knight_dagger":
            _outlined_poly(draw, [(pcx - 28, pcy - 76), (pcx, pcy - 108), (pcx + 28, pcy - 76)], hi, outline, stroke * 0.55)
        elif shape == "ribbon_bow":
            draw_motif(draw, "bow", pcx, pcy - 84, scale=0.82, color=hi, highlight=hi, outline=outline)
        elif shape == "petal_elf":
            draw_motif(draw, "clover", pcx, pcy - 88, scale=0.72, color=hi, highlight=hi, outline=outline)

    else:
        draw_sculpted_primary(draw, shape, tip=(44.0, 28.0), scale=1.12, stroke=stroke,
                              outline=outline, fill=fill, accent=accent, accent_dark=accent_dark, hi=hi, motif=motif)

    return img
