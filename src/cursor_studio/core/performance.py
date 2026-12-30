"""Local, cyclic pose tracks for a single cutout. No inference or network runtime."""
from __future__ import annotations

import math

import numpy as np
from PIL import Image


def curve(t, knots):
    """Ease each interval independently, including the rest at the loop seam."""
    t %= 1
    for (a, va), (b, vb) in zip(knots, knots[1:]):
        if t <= b:
            s = (t-a)/(b-a)
            return va + (vb-va)*s*s*(3-2*s)
    return knots[-1][1]


# Preparation, main stroke, overshoot, weaker second stroke, release and rest.
BEAT = ((0, 0), (.12, -.24), (.23, 1), (.31, .42), (.42, .63),
        (.50, .19), (.59, .82), (.68, .33), (.83, 0), (1, 0))
LOOK = ((0, 0), (.08, 0), (.26, 1), (.42, .93), (.64, -.31), (.86, 0), (1, 0))
BREATH = ((0, 0), (.34, 1), (.41, .96), (.84, 0), (1, 0))


def recommend(state, sprite, info, default):
    """Respect authored descriptions, silhouette, uncertain eyes and manual locks."""
    words = str(state.get("pose_prompt", "")).casefold()
    mode = default["motion_preset"]
    for tokens, suggested in (
        (("拨弦", "吉他", "弹琴", "strum", "guitar", "ukulele"), "strum"),
        (("捣", "敲击", "hammer", "drum", "pound"), "tap_beat"),
        (("挥手", "招手", "waving", "wave hello"), "hand_wave"),
        (("翻页", "turn a page", "turning a page"), "turn_page"),
        (("读书", "阅读", "reading"), "calm_read"),
        (("放大镜", "magnifying glass"), "inspect"),
        (("篮子", "果篮", "basket"), "hoist"),
        (("吃", "品尝", "eating", "bite"), "eat_scoop"),
        (("魔杖", "wand"), "hand_wave"),
    ):
        if any(token in words for token in tokens):
            mode = suggested
            break
    left, top, right, bottom = info["bounds"]
    w, h = sprite.size
    alpha = np.asarray(sprite.getchannel("A")) > 96
    band = alpha[int(h*(top+.56*(bottom-top))):int(h*(top+.86*(bottom-top)))]
    # A silhouette with very little visible torso should not invent a wide gesture.
    coverage = band.mean() / max(.02, right-left) if band.size else 0
    strength = default["motion_strength"]
    if coverage < .28 or bottom-top < .55*(right-left):
        strength = min(strength, 52)
        if mode == "hand_wave":
            mode = "warm_sway"
    if state.get("rig_masks", {}).get("prop") and mode == "busy_wiggle":
        mode = "work_bob"
    return dict(default, motion_mode="performance", motion_preset=mode,
                motion_strength=strength, follow_through=True)


def _bone(x, y, start, end, width):
    ax, ay = start
    dx, dy = end[0]-ax, end[1]-ay
    t = np.clip(((x-ax)*dx+(y-ay)*dy)/max(1, dx*dx+dy*dy), 0, 1)
    weight = np.exp(-((x-ax-t*dx)**2+(y-ay-t*dy)**2)/width**2)
    return t, weight


class Layers:
    """Soft skin weights at mesh nodes. Forearm and upper arm share an elbow."""
    def __init__(self, rig, sprite, points):
        x, y = rig.grid[..., 0], rig.grid[..., 1]
        unit = rig.unit
        def point(name):
            u, v = points[name]
            return u*rig.size[0], v*rig.size[1]
        self.arms = []
        for side, sign in (("left", -1), ("right", 1)):
            shoulder, wrist = point(side+"_shoulder"), point(side+"_hand")
            elbow = ((shoulder[0]+wrist[0])/2+sign*.06*unit,
                     (shoulder[1]+wrist[1])/2+.045*unit)
            u, upper = _bone(x, y, shoulder, elbow, .11*unit)
            v, lower = _bone(x, y, elbow, wrist, .105*unit)
            self.arms.append((upper*u*(1-lower)+lower*(1-v), lower*v, np.maximum(upper, lower)))
        # Hair affinity comes from the crown colour and silhouette, outside the face.
        thumb = np.asarray(sprite.resize(x.shape, Image.Resampling.BILINEAR), dtype=np.float32)
        rgb = thumb[..., :3]
        visible = thumb[..., 3] > 36
        _, fy = point("face")
        left, right = point("left_eye"), point("right_eye")
        gap = max(.055*unit, min(.36*unit, math.dist(left, right)))
        eye_x, eye_y = (left[0]+right[0])/2, (left[1]+right[1])/2
        angle = math.atan2(right[1]-left[1], right[0]-left[0])
        u = (x-eye_x)*math.cos(angle)+(y-eye_y)*math.sin(angle)
        v = (y-eye_y)*math.cos(angle)-(x-eye_x)*math.sin(angle)
        face = np.exp(-((u/(1.2*gap))**4+(v/(1.04*gap))**4))
        crown = visible & (v < -.52*gap) & (v > -1.6*gap) & (np.abs(u) < 1.4*gap)
        hair = rig.sides*.45
        if crown.any():
            tint = np.median(rgb[crown], axis=0)
            affinity = np.exp(-np.sum((rgb-tint)**2, axis=-1)/5500)
            fringe = np.clip((np.hypot(u, v)/gap-.94)/.62, 0, 1)
            hair = np.maximum(hair, fringe*(.58+.42*affinity)*rig.head)*visible
            hair = np.maximum(hair, rig.sides*affinity*visible)
        self.hair = np.maximum(hair, rig.brush.get("hair", 0))*(1-face)
        self.reach = np.clip((y-fy)/unit*1.9, 0, 1)
        self.mouth = np.exp(-(u/max(.34*gap,.022*unit))**2-((v-.47*gap)/max(.21*gap,.021*unit))**2)
        self.weights = {"hair": self.hair*1.6, "head": rig.head*.9, "body": np.maximum(.18, rig.torso),
                        "left": self.arms[0][2], "right": self.arms[1][2],
                        "mouth": self.mouth, "cloth": rig.hem}

        for side in ("left_eye", "right_eye"):
            ex, ey = point(side)
            self.weights[side] = 1.7*np.exp(-((x-ex)/max(.31*gap,.024*unit))**2-((y-ey)/max(.24*gap,.023*unit))**2)
        self.weights["mouth"] *= 1.65
        for role in ("prop", "fixed", "protect", "move"):
            if role in rig.brush:
                self.weights[role] = rig.brush[role]*2.2

    def labels(self, size):
        # Assign every visible pixel to one region, without accumulating alpha
        # at joins. These are control regions, not inferred occluded artwork.
        return np.stack([np.asarray(Image.fromarray(w.astype("float32")).resize(
            size, Image.Resampling.BILINEAR)) for w in self.weights.values()]).argmax(axis=0)

    def archive(self, sprite):
        import io
        import zipfile
        labels = self.labels(sprite.size)
        output = io.BytesIO()
        with zipfile.ZipFile(output, "w") as bundle:
            for i, name in enumerate(self.weights):
                piece = np.array(sprite)
                piece[labels != i] = 0
                if piece[..., 3].any():
                    buf = io.BytesIO()
                    Image.fromarray(piece).save(buf, "PNG")
                    bundle.writestr(name+".png", buf.getvalue())
        return output.getvalue()

    def overlay(self, sprite):
        palette = np.array([[107, 93, 210], [64, 151, 227], [35, 174, 150],
                            [246, 148, 60], [231, 98, 73], [228, 78, 151], [217, 186, 78],
                            [74, 226, 245], [74, 226, 245], [144, 93, 40], [69, 49, 51],
                            [117, 57, 170], [90, 206, 107]])
        layer = Image.fromarray(palette[self.labels(sprite.size)].astype("uint8"))
        layer.putalpha(sprite.getchannel("A").point(lambda v: v*.55))
        return Image.alpha_composite(sprite, layer)

    def offsets(self, rig, t, mode, dx, dy):
        beat, look = curve(t, BEAT), curve(t, LOOK)
        breath = curve(t, BREATH)
        unit = rig.unit
        # A small inhale leads the shoulders. Keep the weight on the support.
        dy += unit*.009*breath*(rig.body+.38*rig.shoulders)
        dx += unit*.005*look*rig.head
        active = mode in ("strum", "tap_beat", "hand_wave", "write_stroke", "turn_page",
                          "hoist", "eat_scoop", "clap", "work_bob")
        if active:
            # A moving wrist leads the elbow and torso. A supporting grip stays planted.
            for index, (elbow, wrist, region) in enumerate(self.arms):
                if index and mode not in ("clap", "hoist"):
                    if mode in ("strum", "tap_beat"):
                        rigid = region*(1-rig.face)
                        dx *= 1-rigid
                        dy *= 1-rigid
                    continue
                sign = 1 if index else -1
                travel = .048 if mode in ("strum", "tap_beat") else .022
                drive = beat*wrist+.48*curve(t-.033, BEAT)*elbow
                dx += sign*unit*(.034 if mode == "hand_wave" else .012)*drive*(1-rig.face)
                dy -= unit*travel*drive*(1-rig.face)
            dy -= unit*.012*curve(t-.05, BEAT)*rig.shoulders
        if mode == "strum":
            dy -= unit*.007*max(0, beat)*self.mouth
        if rig.settings["follow_through"]:
            # Two delayed responses at root and tip with opposite recoil.
            track = BEAT if active else LOOK
            shift = curve(t, track)
            root = curve(t-.048, track)-shift
            tip = 1.18*curve(t-.107, track)-.18*curve(t-.18, track)-shift
            dx += unit*.033*(root+(tip-root)*self.reach)*self.hair
            dy += unit*.018*tip*rig.hem
        return dx, dy
