"""Periodic, grounded motion for one cut-out. Coordinates follow the visible subject."""
from __future__ import annotations

import math
import numpy as np
from PIL import Image

from .rig import analyze, painted_regions, validate_rig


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
    "deep_breath": ("深深吸气", "Deep inhale"),
    "peek_side": ("侧身探头", "Peek around"),
    "look_around": ("左右张望", "Look around"),
    "shy": ("害羞低头", "Bashful dip"),
    "shrug": ("微微耸肩", "Shoulder shrug"),
    "proud": ("挺胸得意", "Proud stance"),
    "slump": ("失落垂头", "Slump"),
    "inspect": ("凝神端详", "Inspect closely"),
    "hoist": ("用力托举", "Lift a weight"),
    "hand_wave": ("手边轻挥", "Wrist wave"),
    "clap": ("双手轻合", "Bring hands closer"),
    "stomp": ("生气顿身", "Stomp in place"),
    "turn_page": ("轻拨书页", "Page gesture"),
    "recoil": ("受惊后仰", "Recoil"),
    "strum": ("拨弦轻摇", "Strum"),
    "tap_beat": ("蓄力敲击", "Strike and rebound"),
    "still": ("身体不动", "Still body"),
}
EYE_LABELS = {
    "auto": ("自动推荐", "Auto recommended"),
    "natural": ("自然眨眼", "Natural blink"),
    "blink": ("自然眨眼", "Natural blink"),
    "slow": ("缓慢眨眼", "Slow blink"),
    "fast": ("快速眨眼", "Quick blink"),
    "double": ("连续两次眨眼", "Double blink"),
    "wink": ("左眼眨眼", "Left wink"),
    "wink_left": ("左眼眨眼", "Left wink"),
    "wink_right": ("右眼眨眼", "Right wink"),
    "happy_closed": ("开心闭眼", "Happy blink"),
    "squint": ("轻微眯眼", "Gentle squint"),
    "sleepy": ("困倦半睁眼", "Drowsy eyes"),
    "drowsy": ("困倦半睁眼", "Drowsy eyes"),
    "glint": ("专注凝视", "Focused gaze"),
    "focus": ("专注凝视", "Focused gaze"),
    "look_lr": ("左右观察", "Look left & right"),
    "glance": ("轻微视线移动", "Subtle gaze"),
    "slight_gaze": ("轻微视线移动", "Subtle gaze"),
    "surprised": ("惊讶睁眼", "Wide-eyed"),
    "original": ("保持原表情", "Keep original"),
}
EYE_STYLES = (
    "blink", "wink", "sleepy", "glint", "auto", "double", "wink_right", "glance",
    "natural", "slow", "fast", "wink_left", "happy_closed", "squint", "drowsy",
    "focus", "look_lr", "slight_gaze", "surprised",
)
MODES = ("doll", "poses", "performance", "natural", "lively", "expressive", "quiet", "custom")
PARTICLE_LABELS = {
    "anger": ("怒气", "Irritation"),
    "petals": ("飘落花瓣", "Petals"),
    "bubbles": ("小气泡", "Bubbles"),
    "speed": ("速度线", "Speed lines"),
    "dizzy": ("晕眩星环", "Dizzy orbit"),
    "idea": ("灵感灯泡", "Bright idea"),
    "blush": ("害羞红晕", "Blush"),
    "leaves": ("落叶", "Leaves"),
    "alarm": ("慌张线", "Alarm lines"),
    "confetti": ("彩纸", "Confetti"),
}
PARTICLES = ("none", "sweat", "question", "sleep", "heart", "note", "exclaim", "tears", "sparkle", "steam", "droplet", "fall_item", "wind_ribbon",
             "lens_glint", "cross_pop", "beacon_ring", *PARTICLE_LABELS)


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
        "rig_points": state.get("rig_points", {}),
        "rig_masks": state.get("rig_masks", {}),
        "motion_mode": state.get("motion_mode", "natural"),
        "motion_locked": state.get("motion_locked", False),
        "performance_recipe": str(state.get("performance_recipe") or ""),
        "pose_engine": state.get("pose_engine", "standard"),
        "natural_blink_cycle": bool(state.get("natural_blink_cycle", False)),
    }


def render_settings(state):
    """The editing lock alone must never invalidate frame caches or approvals."""
    settings = motion_settings(state)
    del settings["motion_locked"]
    if settings["pose_engine"] == "standard" or settings["motion_mode"] != "poses":
        del settings["pose_engine"]
    if not settings.get("performance_recipe"):
        del settings["performance_recipe"]
    if not settings.get("natural_blink_cycle"):
        del settings["natural_blink_cycle"]
    return settings


def checked_motion(state, changes):
    settings = motion_settings(state)
    if not isinstance(changes, dict) or changes.keys() - settings.keys():
        raise ValueError("Invalid animation settings")
    settings.update(changes)
    amount = settings["motion_strength"]
    perf_rec = settings.get("performance_recipe", "")
    if not isinstance(perf_rec, str):
        raise ValueError("Invalid performance recipe")
    if perf_rec:
        from .performance_director import RECIPES_BY_ID
        if perf_rec not in RECIPES_BY_ID:
            raise ValueError(f"Unknown performance recipe: {perf_rec}")
    if (type(amount) is not int or not 0 <= amount <= 150
            or not isinstance(settings["motion_preset"], str) or settings["motion_preset"] not in MOTIONS
            or settings["motion_mode"] not in MODES
            or type(settings["motion_locked"]) is not bool
            or settings["pose_engine"] not in ("standard", "rife", "rife18", "rife19", "rife20")
            or type(settings["natural_blink_cycle"]) is not bool
            or settings["eye_style"] not in (EYE_STYLES + ("original",))
            or settings["particle"] not in PARTICLES
            or any(type(settings[k]) is not bool for k in ("blink", "follow_through", "use_bframe"))):
        raise ValueError("Invalid motion, strength or effect")
    validate_rig(settings["rig_points"], settings["rig_masks"])
    return settings


# Task D: Smart 17-state default reactions (always overridden by real sprite pixel inspection when closed/occluded!)
_REACTIONS = {
    "Normal": ("idle_breathe", "natural", "none"),
    "Help": ("curious_tilt", "slight_gaze", "question"),
    "Working": ("work_bob", "slow", "steam"),
    "Busy": ("busy_wiggle", "look_lr", "sweat"),
    "Precision": ("inspect", "focus", "lens_glint"),
    "Text": ("calm_read", "look_lr", "none"),
    "HandWriting": ("write_stroke", "focus", "none"),
    "Unavailable": ("no_shake", "squint", "anger"),
    "Vertical": ("vertical_stretch", "slight_gaze", "none"),
    "Horizontal": ("wind_wave", "look_lr", "wind_ribbon"),
    "Diagonal1": ("diagonal_left", "slight_gaze", "none"),
    "Diagonal2": ("diagonal_right", "slight_gaze", "none"),
    "Move": ("carry_waddle", "focus", "speed"),
    "Alternate": ("proud", "happy_closed", "confetti"),
    "Link": ("peer_lean", "natural", "heart"),
    "Pin": ("pin_hop", "slight_gaze", "beacon_ring"),
    "Person": ("hand_wave", "natural", "note"),
}


def recommend_motion(state, mode):
    """Propose a patch. Preserve locks, existing manual rig edits and all artwork."""
    current = motion_settings(state)
    if current["motion_locked"]:
        return {}
    if mode == "reset":
        from cursor_studio.schema import load_default_states
        default = next((s for s in load_default_states() if s["key"] == state.get("key")), {})
        return {k: v for k, v in motion_settings(default).items()
                if k not in ("rig_points", "rig_masks", "motion_locked")}
    if mode == "reduce":
        return {"motion_strength": round(current["motion_strength"]*.60), "follow_through": False}
    if mode == "eyes":
        return {"motion_preset": "still", "blink": True, "particle": "none", "use_bframe": False}
    if mode not in ("auto", *MODES):
        raise ValueError("Unknown recommendation mode")
    if mode in MODES:
        return {"motion_mode": mode}

    preset, style, particle = _REACTIONS.get(state.get("key"), _REACTIONS["Normal"])
    pose = str(state.get("pose_prompt", "")).casefold()
    closed = any(t in pose for t in ("eyes closed", "closed eyes", "闭眼", "双眼紧闭", "闭起双眼"))
    prop = any(t in pose for t in ("book", "map", "basket", "fan ", "书", "地图", "篮", "扇"))
    prop = prop or bool(current["rig_masks"].get("prop"))
    bounds = state.get("bounds")
    if bounds is not None:
        l, t, r, b = bounds
        crowded = min(l, t, 1-r, 1-b) < .02 or b-t > 1.5*(r-l)
    else:
        crowded = False
    confident = (state.get("confidence", {}).get("face", 1.) >= .55
                 or {"left_eye","right_eye"} <= current["rig_points"].keys())
    if not confident and preset in ("inspect", "hand_wave", "pin_hop"):
        preset = "rest"
    return {"motion_preset": preset, "blink": not closed and confident,
            "eye_style": style, "particle": particle, "follow_through": not prop,
            "motion_strength": 55 if crowded or not confident else (75 if prop else 100),
            "motion_mode": "natural"}


def _ease(x):
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)


class MotionRig:
    """A sparse inverse displacement field. The face moves as one piece around the neck.

    The side zones approximate loose hair or cloth, not a segmentation of the character.
    A smooth falloff to zero at the support keeps the pose planted.
    """

    def __init__(self, size, bounds, eyes, settings, sprite=None):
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
        auto = analyze(sprite, eyes) if sprite is not None else {}
        manual = settings.get("rig_points", {})
        points = {**auto.get("points", {}), **manual}

        def point(key, default):
            if key not in points:
                return default
            a, b = points[key]
            return a*w, b*h

        face_x, face_y = point("face", (cx, eye_y))
        if "face" in manual and "neck" not in manual:
            cx, neck = face_x, face_y+.2*bh
        else:
            cx, neck = point("neck", (cx, eye_y+.21*bh))
        base_x, base_y = point("base", (cx, bottom-1))
        self.base_row = max(0, bottom - 2)
        self.yy, self.xx = np.mgrid[:h, :w].astype(np.float32)
        grid = max(2, min(33, w+1, h+1))
        self.gx = np.rint(np.linspace(0,w,grid)).astype(int)
        self.gy = np.rint(np.linspace(0,h,grid)).astype(int)
        x, y = np.meshgrid(self.gx.astype(np.float32), self.gy.astype(np.float32))
        self.grid = np.stack((x, y), axis=-1)
        self.boxes = [(int(x0),int(y0),int(x1),int(y1))
                      for y0,y1 in zip(self.gy,self.gy[1:])
                      for x0,x1 in zip(self.gx,self.gx[1:])]
        u, v = (x - face_x) / bw, (y - top) / bh
        self.x, self.y = x - cx, y - neck
        self.head = 1 - _ease((self.y / bh + .07) / .22)
        self.body = 1 - _ease((v - .4) / .55)
        self.crown = (1 - _ease((v - .045) / .18)) * self.head
        self.sides = _ease((np.abs(u) - .21) / .23) * _ease((v - .36) / .32)
        self.hem = np.exp(-((v-.84)/.10)**2) * _ease(np.abs(u)/.28)

        def zone(key, du, dv, ru, rv):
            qx, qy = point(key, (face_x+du*bw, top+dv*bh))
            return np.exp(-((x-qx)/(ru*bw))**2-((y-qy)/(rv*bh))**2)

        self.torso = zone("center",0,.71,.45,.2)*(1-self.head)
        self.shoulders = np.maximum(zone("left_shoulder",-.22,.64,.19,.12),
                                    zone("right_shoulder",.22,.64,.19,.12))
        self.hand = zone("left_hand",-.13,.76,.18,.13)
        self.right_hand = zone("right_hand",.13,.76,.18,.13)
        self.face = 1 - _ease((np.hypot((x-face_x)/bw, (y-face_y)/bh)-.16)/.17)
        self.head = np.maximum(self.head, self.face)
        self.sides *= 1-self.face
        self.support = 1 - _ease((v - .77) / .17)
        if "base" in manual:
            self.support *= _ease((np.hypot(x-base_x,y-base_y)/self.unit-.045)/.17)
        self.edge = _ease(np.minimum.reduce([x, w-x, y, h-y]) / max(1., .07*self.unit))
        self.brush = painted_regions(settings.get("rig_masks", {}), grid)
        self.layers = None
        if settings.get("motion_mode") == "performance" and sprite is not None and auto.get("points"):
            from .performance import Layers
            self.layers = Layers(self, sprite, points)
        self.reliability = 1. if manual or len(eyes)==2 else .76
        self.diagnostics = {"minimum_scale": 1., "landmarks": auto.get("confidence", {})}

    def _offset(self, phase):
        """Inverse map with smooth periodic drives and a delayed side response."""
        t = phase / math.tau
        if self.layers:
            # Short rest after the gesture. The mapping is monotonic and periodic.
            phase -= .48*math.sin(phase)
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
        elif mode == "deep_breath":
            lung = (.5-.5*c)**1.5
            lift, tilt, stretch = .028*lung, 0., .036*lung
        elif mode == "peek_side":
            peek = (.5-.5*c)**2
            sway, tilt, lift = .045*peek, 4*peek, -.007*s
        elif mode == "look_around":
            sway, tilt = .021*math.tanh(2*s), -2.6*math.tanh(2*math.sin(phase-.5))
        elif mode == "shy":
            lift, sway, tilt = -.014*(1-c), -.011*(1-c), -1.2*(1-double)
        elif mode == "shrug":
            lift, tilt = -.007*(1-c), 0.
        elif mode == "proud":
            lift, stretch, tilt = .018*(1-c), .032*s, 1.2*(1-c)
        elif mode == "slump":
            lift, stretch, zoom = -.016*(1-c), -.024*(1-c), -.006*(1-c)
        elif mode == "inspect":
            zoom, sway, tilt = .015*(1-c), .015*fast, -1.8*s
        elif mode == "hoist":
            lift, tilt, arm_y = .022*(1-c)-.018*s*s, -s, -.024*(1-c)
        elif mode == "hand_wave":
            arm_x, arm_y, tilt = .04*math.sin(3*phase), -.02*(1-c), -1.2*s
        elif mode == "clap":
            arm_x, arm_y, lift = .036*(1-double), -.015*(1-c), .007*double
        elif mode == "stomp":
            lift, sway, tilt = -.044*(.5-.5*c)**6+.018*s*s, .009*fast, 1.5*s
        elif mode == "turn_page":
            arm_x, arm_y, sway = -.033*(1-c), -.018*(1-double), -.014*s
        elif mode == "recoil":
            hit = (.5-.5*c)**4
            zoom, lift, sway, tilt = -.03*hit, .034*hit, -.022*hit, -3*hit
        elif mode in ("strum", "tap_beat"):
            from .performance import BEAT, curve
            hit = curve(t, BEAT)
            tilt, lift, sway = 2.8*s, -.022*curve(t-.06, BEAT), .012*s
            if mode == "tap_beat":
                tilt, sway, lift = -1.35*hit, 0., lift*1.35
            if not self.layers:
                arm_y = .035*hit
        elif mode == "still":
            return np.zeros_like(self.x), np.zeros_like(self.y)

        angle = math.radians(-tilt)
        ca, sa = math.cos(angle), math.sin(angle)
        # Rigid head, smaller chest response, opposite stretch across the torso.
        dx = ((ca-1-zoom)*self.x - sa*self.y) * self.head
        dy = (sa*self.x + (ca-1-zoom)*self.y) * self.head
        dx -= self.unit*sway*self.body
        dy += self.unit*lift*self.body
        dx += self.x*(.65*lift - stretch)*self.torso
        right = -1 if mode == "clap" else int(mode == "hoist")
        free = 1-self.face
        dx -= self.unit*arm_x*(self.hand + right*self.right_hand)*free
        dy -= self.unit*arm_y*(self.hand + abs(right)*self.right_hand)*free
        shoulder = (.034 if mode == "shrug" else -.014 if mode == "slump" else .003)
        dy += self.unit*shoulder*(1-c)*self.shoulders*free
        if mode == "tuft":
            dx -= self.unit*.025*math.sin(phase-.85)*self.crown*free
            dy += self.unit*.014*math.sin(2*phase-1.2)*self.crown*free
        if self.layers:
            dx, dy = self.layers.offsets(self, t, mode, dx, dy)
        elif self.settings["follow_through"]:
            # Steady-state response to harmonic forcing of a damped spring.
            # The closed form avoids startup transients at the loop seam.
            harmonic = 2 if mode in ("busy_wiggle","no_shake") else 1
            ratio = harmonic*.54
            damping = .72
            lag = math.atan2(2*damping*ratio, 1-ratio*ratio)
            response = math.sin(harmonic*phase-lag)/math.hypot(1-ratio*ratio,2*damping*ratio)
            length = .005 if mode in ("rest", "wind_wave", "vertical_stretch") else .013
            hair = np.maximum(self.sides, self.brush.get("hair", 0.))
            dx -= self.unit*length*(response-math.sin(harmonic*phase))*hair
            dx -= self.unit*.008*math.sin(phase-lag-.4)*self.hem

        dx -= .013*self.unit*fast*self.brush.get("move",0.)
        strength = self.settings["motion_strength"] / 100
        strength *= {"quiet": .54, "lively": 1.23, "expressive": 1.48}.get(
            self.settings.get("motion_mode"), 1.)
        strength *= self.reliability
        # Props and protected patches follow a single translation across the mask.
        # A fixed patch overrides every other role, including hand-painted movement.
        for role in ("prop", "protect"):
            if role in self.brush:
                mask = self.brush[role]
                for delta in (dx, dy):
                    rigid = np.sum(delta*mask)/max(.001, float(mask.sum()))
                    delta += (rigid-delta)*mask
        weight = self.support*self.edge*strength*(1-self.brush.get("fixed",0.))
        dx,dy = dx*weight,dy*weight
        # A displacement with Lipschitz norm < 1 cannot fold the mesh.
        # Each bilinear cell derivative is bounded by its two edge derivatives.
        # A tighter .48 cap limits local stretch even under contradictory strokes.
        peak = 0.
        for axis, step in ((0,np.diff(self.gy)[:,None]),(1,np.diff(self.gx))):
            slope = np.hypot(np.diff(dx,axis=axis), np.diff(dy,axis=axis))/step
            peak += float(slope.max())**2
        gain = .48/max(.48, math.sqrt(peak))
        self.diagnostics["minimum_scale"] = min(self.diagnostics["minimum_scale"],gain)
        return dx*gain,dy*gain

    def field(self, phase):
        """Dense inverse map for diagnostics, corresponding to the mesh nodes."""
        dx,dy = self._offset(phase)
        def expand(offset):
            delta = np.asarray(Image.fromarray(offset.astype(np.float32)).resize(
                self.size, Image.Resampling.BILINEAR)).copy()
            delta[self.base_row:] = 0
            return delta
        return self.xx + expand(dx), self.yy + expand(dy)

    def warp(self, sprite, phase):
        """Pillow samples contiguous quadrilaterals in premultiplied alpha."""
        dx, dy = self._offset(phase)
        nodes = self.grid + np.stack((dx,dy),axis=-1)
        corners = np.concatenate((nodes[:-1,:-1], nodes[1:,:-1],
                                  nodes[1:,1:], nodes[:-1,1:]),axis=-1)
        mesh = list(zip(self.boxes, corners.reshape(-1,8).tolist()))
        return sprite.transform(self.size, Image.Transform.MESH, mesh, Image.Resampling.BILINEAR)
