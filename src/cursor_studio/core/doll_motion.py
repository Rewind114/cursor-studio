"""Eight authored beats per action. All geometry comes from an approved sticker."""
from __future__ import annotations

import math
import numpy as np
from PIL import Image

from .doll_parts import DollParts
from .eyes import render_eye_sequence_for_sprite, resolve_unified_eye_plan
from .motion import MotionRig

# The first drawing is always the approved still. Tracks are phase samples,
# not frame-by-frame switches. Values are signed fractions of each excursion.
TRACKS = {
    "breath": (0,.30,.83,1,.85,.43,.12,.02),
    "ask": (0,-.08,.37,.96,1,.74,.20,.03),
    "work": (0,-.17,.93,.28,.10,.75,.15,.04),
    "beat": (0,-.35,1,.17,-.13,.76,.23,.02),
    "focus": (0,.17,.80,1,.86,.95,.37,.06),
    "scan": (0,-.45,-.95,-.48,.43,.90,.70,.16),
    "refuse": (0,-.63,.82,-.94,.63,-.27,.09,0),
    "reach": (0,-.20,.22,.89,1,.53,.12,.02),
    "present": (0,-.23,.66,1,.91,.70,.19,-.05),
    "wave": (0,.32,1,-.34,.88,-.24,.43,.11),
    "lift": (0,-.28,-.14,.64,1,.88,.62,.08),
    "tap": (0,-.34,.73,1,.18,.52,.11,.02),
}
# Target state, Chinese and English titles, track, tilt in degrees, lift,
# horizontal travel, active wrist offset (percent of visible subject size).
LIBRARY = {
    "idle_breathe": ("Normal","放松呼吸","Breathe","breath",.8,1.6,0,0,0),
    "curious_tilt": ("Help","歪头思考","Wonder","ask",5,.6,1.3,0,-.8),
    "work_bob": ("Working","低头忙碌","Work","work",1.2,-1.4,0,1.5,2.6),
    "busy_wiggle": ("Busy","慌张张望","Fluster","scan",3.6,.9,2.8,.7,-1.4),
    "inspect": ("Precision","凑近端详","Inspect","focus",-2.6,-1.7,-1.4,.7,-1),
    "calm_read": ("Text","逐行阅读","Read","scan",-1.6,-.6,.75,0,0),
    "write_stroke": ("HandWriting","落笔书写","Write","work",.8,-.6,.3,3.8,1.2),
    "no_shake": ("Unavailable","摇头拒绝","Refuse","refuse",3.2,.1,1.8,0,0),
    "vertical_stretch": ("Vertical","向上托举","Reach up","reach",-.7,2.1,0,0,-4),
    "wind_wave": ("Horizontal","向外拉开","Pull apart","reach",.4,.4,0,-3.8,0),
    "diagonal_left": ("Diagonal1","左上伸展","Reach left","reach",-2.3,1.2,-1.4,-3,-3),
    "diagonal_right": ("Diagonal2","右上伸展","Reach right","reach",2.3,1.2,1.4,3,-3),
    "hoist": ("Move","抱起重物","Lift","lift",-1.0,1.9,0,0,-3.2),
    "cheer_bounce": ("Alternate","开心欢呼","Cheer","beat",2.2,3.4,.7,0,-3),
    "peer_lean": ("Link","向前递出","Offer","present",1,-1.5,1,0,-1.8),
    "pin_hop": ("Pin","轻点地图","Point","tap",1.1,-1.3,.3,-.7,3.2),
    "hand_wave": ("Person","挥手招呼","Wave","wave",1,1,.7,4.6,-1.4),
    "strum": ("","节奏拨弦","Strum","beat",3.4,-1.2,1.4,-1.3,4.1),
    "tap_beat": ("","敲击回弹","Strike","beat",-1.4,-2.2,.2,1,4.9),
    "turn_page": ("","轻翻书页","Turn page","ask",-.9,-1,.3,-4,-1.5),
    "eat_scoop": ("","送到嘴边","Nibble","present",2,-1.3,.1,1.5,-3.9),
}


def suggest(state):
    pose = str(state.get("pose_prompt","")).casefold()
    for tokens, key in (
        (("弹琴","拨弦","吉他","strum","guitar","ukulele"),"strum"),
        (("击鼓","敲击","hammer","drum"),"tap_beat"),
        (("翻页","turn a page","turning a page"),"turn_page"),
        (("吃一口","嘴边","bite","nibble"),"eat_scoop"),
        (("挥手","招手","wave hello","waving"),"hand_wave"),
    ):
        if any(token in pose for token in tokens):
            return key
    return next((k for k,v in LIBRARY.items() if v[0]==state.get("key")), "idle_breathe")


def _periodic_track_eval(beats: tuple[float, ...], phase_01: float) -> float:
    """Smooth periodic Catmull-Rom cubic interpolation through the 8 authored beats (exact at i/8)."""
    n = len(beats)
    pos = (phase_01 % 1.0) * n
    i1 = int(math.floor(pos)) % n
    u = pos - math.floor(pos)
    p0 = beats[(i1 - 1) % n]
    p1 = beats[i1]
    p2 = beats[(i1 + 1) % n]
    p3 = beats[(i1 + 2) % n]
    u2 = u * u
    u3 = u2 * u
    return 0.5 * (
        (2.0 * p1)
        + (-p0 + p2) * u
        + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * u2
        + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * u3
    )


def _prepare_doll_warp_context(im: Image.Image, state: dict, palette: dict, eye_override=None):
    """Precompute shared body mesh weights & rig once per state (Task H performance)."""
    from .motion import checked_motion

    key = state.get("motion_preset")
    if key not in LIBRARY:
        raise ValueError("Select an action from the doll library")
    if not im.getbbox() or im.width != im.height:
        raise ValueError("Use a visible square sticker")

    settings = checked_motion(state, {})
    small = im.resize((256, 256), Image.Resampling.LANCZOS)
    plan = resolve_unified_eye_plan(small, state_spec=dict(state, blink=True), palette=palette, eye_override=eye_override)
    eyes = plan["effective_eyes"]
    sc = im.width / 256.0
    parts = DollParts(small, eyes, settings)
    rig = MotionRig(
        im.size,
        im.getbbox(),
        [tuple(v * sc for v in p) for p in eyes],
        dict(settings, motion_mode="performance"),
        sprite=im,
    )
    _, _, _, track, tilt, lift, sway, wx, wy = LIBRARY[key]
    beats = TRACKS[track]
    strength = settings["motion_strength"] / 100.0
    grid = rig.grid.shape[0]
    x, y = rig.grid[..., 0], rig.grid[..., 1]
    unit = rig.unit / 100.0

    def region(*names):
        weights = parts.weight(names, grid)
        for _ in range(3):
            pad = np.pad(weights, 1, mode="edge")
            weights = (4 * weights + pad[1:-1, :-2] + pad[1:-1, 2:] + pad[:-2, 1:-1] + pad[2:, 1:-1]) / 8
        return weights

    hair = region("hair_left", "hair_right", "fringe")
    prop = region("prop")
    protected = region("protect")
    fixed = np.maximum(region("fixed"), rig.brush.get("fixed", 0))
    arms = []
    for side in ("left", "right"):
        shoulder = np.array(parts.points[side + "_shoulder"]) * im.width
        wrist = np.array(parts.points[side + "_hand"]) * im.width
        vx, vy = wrist - shoulder
        along = np.clip(((x - shoulder[0]) * vx + (y - shoulder[1]) * vy) / max(1, vx * vx + vy * vy), 0, 1)
        sleeve = region(side + "_sleeve")
        hand = region(side + "_hand")
        influence = np.maximum(hand, sleeve * (0.18 + 0.82 * along))
        if side + "_hand" in settings["rig_points"]:
            influence = np.maximum(influence, np.exp(-((x - wrist[0]) ** 2 + (y - wrist[1]) ** 2) / max(1, 11 * unit) ** 2))
        arms.append(influence * (1 - rig.face))
    active = 1 if key in ("diagonal_right", "write_stroke", "hand_wave", "pin_hop") else 0
    words = str(state.get("pose_prompt", "")).lower()
    if "画面左" in words or "viewer’s left" in words:
        active = 0
    elif "画面右" in words or "viewer’s right" in words:
        active = 1
    anchor = rig.body
    moving = region("move")
    support = rig.edge * (1 - fixed) * strength
    if "base" in settings["rig_points"]:
        support *= rig.support

    return {
        "key": key,
        "settings": settings,
        "rig": rig,
        "track": track,
        "beats": beats,
        "tilt": tilt,
        "lift": lift,
        "sway": sway,
        "wx": wx,
        "wy": wy,
        "unit": unit,
        "grid": grid,
        "hair": hair,
        "prop": prop,
        "protected": protected,
        "arms": arms,
        "active": active,
        "anchor": anchor,
        "moving": moving,
        "support": support,
        "size": im.width,
    }


def _build_doll_mesh(ctx: dict, phase_01: float) -> list:
    """Compute inverse mesh warp for any continuous phase in [0, 1)."""
    beats = ctx["beats"]
    rig = ctx["rig"]
    settings = ctx["settings"]
    key = ctx["key"]
    unit = ctx["unit"]
    grid = ctx["grid"]
    size = ctx["size"]

    hit = _periodic_track_eval(beats, phase_01)
    follow = _periodic_track_eval(beats, phase_01 - 0.125) if settings["follow_through"] else hit
    lead = 0.62 * hit + 0.38 * follow
    breath = _periodic_track_eval(TRACKS["breath"], phase_01)
    angle = -math.radians(ctx["tilt"] * lead)
    ca, sa = math.cos(angle), math.sin(angle)
    dx = ((ca - 1) * rig.x - sa * rig.y) * rig.head - unit * ctx["sway"] * lead * ctx["anchor"]
    dy = (sa * rig.x + (ca - 1) * rig.y) * rig.head + unit * (ctx["lift"] * lead + 0.53 * breath) * ctx["anchor"]
    if key in ("inspect", "peer_lean"):
        dx -= 0.026 * lead * rig.x * rig.head
        dy -= 0.026 * lead * rig.y * rig.head
    if settings["follow_through"]:
        prev2 = _periodic_track_eval(beats, phase_01 - 0.25)
        echo = follow - 0.25 * prev2 - 0.75 * hit
        dx += unit * 2.7 * echo * ctx["hair"]
        dy += unit * 0.98 * echo * rig.hem
    for j, arm in enumerate(ctx["arms"]):
        if j != ctx["active"] and key not in ("wind_wave", "hoist", "cheer_bounce", "peer_lean"):
            continue
        dx -= unit * ctx["wx"] * hit * arm * (1 if j == ctx["active"] else -1)
        dy -= unit * ctx["wy"] * hit * arm
    dx -= unit * hit * 2 * ctx["moving"]
    for role, mask in (("prop", ctx["prop"]), ("protect", ctx["protected"])):
        if role in rig.brush:
            mask = np.maximum(mask, rig.brush[role])
        if mask.max() < 0.05:
            continue
        for d in (dx, dy):
            rigid = float((d * mask).sum()) / max(0.001, float(mask.sum()))
            if role == "prop" and key in ("strum", "tap_beat", "calm_read", "write_stroke"):
                rigid *= 0.12
            d += (rigid - d) * mask
    dx *= ctx["support"]
    dy *= ctx["support"]
    peak = sum(float(np.max(np.hypot(np.diff(dx, axis=axis), np.diff(dy, axis=axis)))) ** 2 for axis in (0, 1)) ** 0.5
    scale = min(1.0, 0.60 * size / (grid - 1) / max(0.01, peak))
    nodes = rig.grid + np.stack([dx, dy], axis=-1) * scale
    corners = np.concatenate((nodes[:-1, :-1], nodes[1:, :-1], nodes[1:, 1:], nodes[:-1, 1:]), axis=-1)
    return list(zip(rig.boxes, corners.reshape(-1, 8).tolist()))


def generate_frames(
    sticker: Image.Image,
    state: dict,
    palette: dict,
    *,
    n_frames: int = 24,
    fps: int = 12,
    out_size: int = 256,
    eye_override=None,
    blink_sprite: Image.Image | None = None,
    half_blink_sprite: Image.Image | None = None,
    seq_eye_sprites: list[Image.Image] | None = None,
    natural_blink_cycle: bool = False,
) -> list[Image.Image]:
    """
    RC16 Hierarchical Doll Animation Pipeline (Tasks B4, D2, E1-E6, F):
    Delegates to `performance_director.render_coordinated_doll_frames` for:
    - 8-beat phased head/shoulder/arm/prop coordination with inter-part lag
    - Analytical periodic damped-spring hair, accessory & hem secondary motion (zero loop seam)
    - Rigid hand-prop attachment (books, pens, maps, magnifying glass, food, heavy box)
    - Continuous EyeTimeline rendered in original static coordinates BEFORE body mesh warp
    - Optional decoupled multi-second natural blink cycles (`natural_blink_cycle=True`)
    """
    from .performance_director import render_coordinated_doll_frames

    key = state.get("motion_preset")
    perf_rec = state.get("performance_recipe")
    if not perf_rec and key not in LIBRARY:
        raise ValueError("Select an action from the doll library")
    if not sticker.getbbox() or sticker.width != sticker.height:
        raise ValueError("Use a visible square sticker")

    return render_coordinated_doll_frames(
        sticker,
        state,
        palette,
        n_frames=n_frames,
        fps=fps,
        out_size=out_size,
        eye_override=eye_override,
        blink_sprite=blink_sprite,
        half_blink_sprite=half_blink_sprite,
        seq_eye_sprites=seq_eye_sprites,
        natural_blink_cycle=bool(natural_blink_cycle or state.get("natural_blink_cycle", False)),
    )


def generate(sticker, state, palette, eye_override=None):
    """Render 8 editable 512px body key drawings (with optional unified RC15 eyes, zero peach ovals)."""
    im = sticker.convert("RGBA").resize((512, 512), Image.Resampling.LANCZOS)
    if state.get("performance_recipe"):
        return generate_frames(im, dict(state, natural_blink_cycle=False), palette,
                               n_frames=8, fps=6, out_size=512, eye_override=eye_override)
    ctx = _prepare_doll_warp_context(im, state, palette, eye_override=eye_override)
    eye_frames, _, _ = render_eye_sequence_for_sprite(
        im,
        state_spec=state,
        palette=palette,
        n_frames=8,
        fps=6,
        eye_override=eye_override,
    )
    frames = [im.copy()]
    for i in range(1, 8):
        mesh = _build_doll_mesh(ctx, i / 8.0)
        frames.append(eye_frames[i].transform(im.size, Image.Transform.MESH, mesh, Image.Resampling.BICUBIC))
    return frames
