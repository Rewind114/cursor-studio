"""Periodic, grounded motion for one cut-out. Coordinates follow the visible subject."""
from __future__ import annotations

import math
import numpy as np
from PIL import Image


# Stable project keys, bilingual menu labels. Old projects retain their original keys on disk.
MOTIONS = {
    "idle_breathe": ("自然呼吸", "Breathe"),
    "rest": ("安静微动", "Gentle rest"),
    "nod": ("轻轻点头", "Soft nod"),
    "curious_tilt": ("歪头思考", "Curious tilt"),
    "peer_lean": ("凑近观察", "Lean closer"),
    "calm_read": ("低头阅读", "Read"),
    "work_bob": ("专心忙碌", "Working"),
    "write_stroke": ("小幅书写", "Write"),
    "no_shake": ("摇头拒绝", "Shake head"),
    "busy_wiggle": ("慌张左右看", "Flustered"),
    "warm_sway": ("左右轻摆", "Sway"),
    "carry_waddle": ("负重小步", "Carry"),
    "cheer_bounce": ("开心回弹", "Cheer"),
    "pin_hop": ("俯身轻点", "Point down"),
    "eat_scoop": ("小口品尝", "Nibble"),
    "vertical_stretch": ("上下伸展", "Vertical stretch"),
    "wind_wave": ("左右拉伸", "Horizontal stretch"),
    "diagonal_left": ("向左上伸展", "Reach up left"),
    "diagonal_right": ("向右上伸展", "Reach up right"),
    "bow": ("鞠躬致意", "Bow"),
    "settle": ("蓄力回弹", "Spring back"),
    "startle": ("惊呼弹跳", "Startled bounce"),
    "tremble": ("紧张微颤", "Nervous tremor"),
    "doze": ("打瞌睡", "Sleepy nod"),
    "playful": ("俏皮眨眼摇摆", "Winking sway"),
    "tuft": ("头饰回弹", "Springy tuft"),
    "still": ("身体不动", "Still body"),
}
EYE_STYLES = ("blink", "wink", "sleepy", "glint")
PARTICLES = ("none", "sweat", "question", "sleep", "heart", "note", "exclaim", "tears", "sparkle", "steam", "droplet", "fall_item", "wind_ribbon",
             "lens_glint", "cross_pop", "beacon_ring")


def motion_settings(state):
    preset = state.get("motion_preset")
    if preset == "diag_shiver":
        preset = "diagonal_left"
    elif preset == "serene_rest":
        preset = "diagonal_right" if state.get("key") == "Diagonal2" else "rest"
    return {
        "motion_preset": preset if preset in MOTIONS else "idle_breathe",
        "motion_strength": state.get("motion_strength", 100),
        "follow_through": state.get("follow_through", True),
        "particle": state.get("particle", "none"),
        "blink": bool(state.get("blink")),
        "eye_style": state.get("eye_style", "blink"),
        "use_bframe": state.get("use_bframe", True),
    }


def checked_motion(state, changes):
    settings = motion_settings(state)
    if not isinstance(changes, dict) or changes.keys() - settings.keys():
        raise ValueError("Invalid animation settings")
    settings.update(changes)
    amount = settings["motion_strength"]
    if (type(amount) is not int or not 0 <= amount <= 150
            or not isinstance(settings["motion_preset"], str) or settings["motion_preset"] not in MOTIONS
            or settings["eye_style"] not in EYE_STYLES
            or settings["particle"] not in PARTICLES
            or any(type(settings[k]) is not bool for k in ("blink", "follow_through", "use_bframe"))):
        raise ValueError("Invalid motion, strength or effect")
    return settings


def _ease(x):
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)


class MotionRig:
    """A sparse inverse displacement field. The face moves as one piece around the neck.

    The side zones approximate loose hair or cloth, not a segmentation of the character.
    A smooth falloff to zero at the support keeps the pose planted.
    """

    def __init__(self, size, bounds, eyes, settings):
        self.size, self.settings = size, settings
        w, h = size
        left, top, right, bottom = bounds
        bw, bh = right - left, bottom - top
        cx, eye_y = (left + right - 1) / 2, top + .41 * bh
        if len(eyes) == 2:
            ex, ey = [(a+b)/2 for a, b in zip(eyes[0][:2], eyes[1][:2])]
            if left + .24*bw < ex < right - .24*bw and top + .2*bh < ey < top + .64*bh:
                cx, eye_y = ex, ey
        self.unit = min(bh, 1.4*bw)
        self.yy, self.xx = np.mgrid[:h, :w].astype(np.float32)
        grid = 33
        y, x = np.mgrid[:grid, :grid].astype(np.float32)
        # Sample cell centers so bilinear enlargement maps zero displacement to identity.
        x = (x + .5) * (w / grid) - .5
        y = (y + .5) * (h / grid) - .5
        u, v = (x - cx) / bw, (y - top) / bh
        self.x, self.y = x - cx, y - (eye_y + .21*bh)
        self.head = 1 - _ease((self.y / bh + .12) / .27)
        self.body = 1 - _ease((v - .38) / .6)
        self.crown = (1 - _ease((v - .045) / .18)) * self.head
        self.sides = _ease((np.abs(u) - .21) / .23) * _ease((v - .36) / .32)
        self.torso = np.exp(-((v - .71) / .16)**2) * (1 - self.head)
        self.hand = np.exp(-((u + .13) / .21)**2 - ((v - .76) / .13)**2) * (1 - self.head)
        self.support = 1 - _ease((v - .77) / .18)
        self.edge = _ease(np.minimum.reduce([x, w-1-x, y, h-1-y]) / max(1., .06*self.unit))
        self.base_row = max(0, bottom - 2)

    def field(self, phase):
        """Inverse map with smooth periodic drives and a delayed side response."""
        s, c = math.sin(phase), math.cos(phase)
        fast, double = math.sin(2*phase), math.cos(2*phase)
        lift, sway, tilt, zoom = .012*s, 0., .65*math.sin(phase-.35), 0.
        arm_x = arm_y = stretch = 0.
        mode = self.settings["motion_preset"]
        if mode == "rest":
            lift, tilt = .006*s, 0.
        elif mode == "nod":
            lift, tilt = -.021*(1-c)/2, .35*s
        elif mode == "curious_tilt":
            tilt, sway = 3.4*(1-c)/2, .006*s
        elif mode == "peer_lean":
            zoom, lift, tilt = .022*(1-c)/2, -.009*(1-c)/2, .35*s
        elif mode == "calm_read":
            lift, sway, tilt = .008*fast, .006*s, .35*s
        elif mode == "work_bob":
            lift, tilt, arm_y = .009*fast, .5*s, .009*math.sin(2*phase-.5)
        elif mode == "write_stroke":
            arm_x, arm_y, tilt = .021*fast, .009*math.sin(4*phase), .5*s
        elif mode == "busy_wiggle":
            sway, tilt, lift = .018*fast, 1.2*fast, -.008*(1-double)
        elif mode == "no_shake":
            sway, tilt, lift = .024*fast, -1.4*fast, .005*s
        elif mode == "warm_sway":
            sway, tilt = .021*s, 1.6*math.sin(phase-.38)
        elif mode == "carry_waddle":
            sway, lift, tilt = .017*s, -.012*double, -1.4*math.sin(phase-.4)
        elif mode == "cheer_bounce":
            lift, tilt = .026*s - .006*double, 1.3*math.sin(phase-.5)
        elif mode == "pin_hop":
            lift, tilt, arm_y = -.013*(1-c)/2, .5*s, .014*(1-double)/2
        elif mode == "eat_scoop":
            lift, tilt, arm_y = -.008*(1-double), 1.1*s, -.012*(1-math.cos(phase+.4))/2
        elif mode == "vertical_stretch":
            lift, tilt = .025*s, 0.
        elif mode == "wind_wave":
            lift, stretch, tilt = .004*c, .049*s, 0.
        elif mode in ("diagonal_left", "diagonal_right"):
            direction = -1 if mode == "diagonal_left" else 1
            lift, sway, tilt = .016*s, direction*.019*s, direction*.85*s
        elif mode == "bow":
            bow = ((1-c)/2)**2
            lift, zoom, tilt = -.035*bow, -.012*bow, 0.
        elif mode == "settle":
            lift, tilt = .024*s - .011*fast, 0.
        elif mode == "startle":
            # Brief anticipation, rapid lift, then a smaller landing compression.
            lift = .050*((1-c)/2)**5 - .014*s*s
            tilt, arm_y = 1.6*s, -lift*.37
        elif mode == "tremble":
            sway = .008 * math.sin(5*phase) * (.7 - .3*c)
            tilt, lift = -.42*math.sin(5*phase-.4), .004*double
        elif mode == "doze":
            dip = ((1-c)/2)**2
            lift, tilt, zoom = -.038*dip, 3.4*dip, -.014*dip
        elif mode == "playful":
            sway, tilt, lift = .026*s, 3.8*math.sin(phase-.32), -.009*double
        elif mode == "tuft":
            lift, tilt = .012*s, 1.1*s
        elif mode == "still":
            return self.xx, self.yy

        angle = math.radians(-tilt)
        ca, sa = math.cos(angle), math.sin(angle)
        # Rigid head, smaller chest response, opposite stretch across the torso.
        dx = ((ca-1-zoom)*self.x - sa*self.y) * self.head
        dy = (sa*self.x + (ca-1-zoom)*self.y) * self.head
        dx -= self.unit*(sway*self.body + arm_x*self.hand)
        dy += self.unit*(lift*self.body - arm_y*self.hand)
        dx += self.x*(.65*lift - stretch)*self.torso
        if mode == "tuft":
            # Delayed secondary motion fades out above the eyes.
            dx -= self.unit*.025*math.sin(phase-.85)*self.crown
            dy += self.unit*.014*math.sin(2*phase-1.2)*self.crown
        if self.settings["follow_through"]:
            lag = math.sin(phase - .68) - s
            if mode in ("busy_wiggle", "no_shake"):
                lag = math.sin(2*phase - 1.2) - fast
            dx -= self.unit * (.005 if mode in ("rest", "wind_wave", "vertical_stretch") else .013) * lag * self.sides
        strength = self.settings["motion_strength"] / 100
        weight = self.support * self.edge * strength

        def expand(offset):
            delta = np.asarray(Image.fromarray((weight*offset).astype(np.float32)).resize(
                self.size, Image.Resampling.BILINEAR)).copy()
            delta[self.base_row:] = 0
            return delta

        return self.xx + expand(dx), self.yy + expand(dy)
