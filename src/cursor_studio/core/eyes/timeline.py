"""
Independent Continuous EyeTimeline (`core/eyes/timeline.py`).

Decouples eye animation timing completely from body keyposes (fixes RC14's 1-keypose blink bug).
Calculates continuous per-frame `left_openness`, `right_openness`, `gaze_x`, `gaze_y`,
`smile_arch`, and `sparkle_boost` from real timestamp `t_ms`:
- Natural blink: close 60-100ms (faster), hold 20-60ms, open 100-180ms (gentler ease)
- Non-linear Cubic Bezier / smoothstep easing (ZERO snap-to-closed jumps)
- Supports 24 / 32 / 48 / 60 / arbitrary frames and FPS deterministically & seamlessly
- Frame 0 and Frame N-1 always transition seamlessly at loop boundary
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Dict, List, Tuple

from .eyelid import EYE_EXPRESSIONS, normalize_eye_expression


EYE_EXPRESSION_LABELS: Dict[str, Tuple[str, str]] = {
    "natural":      ("自然眨眼", "Natural blink"),
    "slow":         ("缓慢眨眼", "Slow blink"),
    "fast":         ("快速眨眼", "Quick blink"),
    "double":       ("连续两次眨眼", "Double blink"),
    "wink_left":    ("左眼眨眼", "Left wink"),
    "wink_right":   ("右眼眨眼", "Right wink"),
    "happy_closed": ("开心闭眼", "Happy blink"),
    "squint":       ("轻微眯眼", "Gentle squint"),
    "drowsy":       ("困倦半睁眼", "Drowsy eyes"),
    "focus":        ("专注凝视", "Focused gaze"),
    "look_lr":      ("左右观察", "Look left & right"),
    "slight_gaze":  ("轻微视线移动", "Subtle gaze"),
    "surprised":    ("惊讶睁眼", "Wide-eyed"),
    "original":     ("保持原表情", "Keep original"),
}


@dataclass(frozen=True)
class EyeFrameState:
    frame_index: int
    time_ms: float
    left_openness: float = 1.0
    right_openness: float = 1.0
    gaze_x: float = 0.0
    gaze_y: float = 0.0
    smile_arch: float = 0.0
    sparkle_boost: float = 0.0

    @property
    def avg_openness(self) -> float:
        return 0.5 * (self.left_openness + self.right_openness)

    @property
    def is_identity(self) -> bool:
        return (
            abs(self.left_openness - 1.0) < 1e-4
            and abs(self.right_openness - 1.0) < 1e-4
            and abs(self.gaze_x) < 1e-4
            and abs(self.gaze_y) < 1e-4
            and abs(self.sparkle_boost) < 1e-4
        )


def _cubic_bezier_ease(u: float, p1y: float, p2y: float) -> float:
    """1D smooth Bezier ease on u in [0, 1] with P0=0, P3=1."""
    t = max(0.0, min(1.0, float(u)))
    inv = 1.0 - t
    return 3.0 * inv * inv * t * p1y + 3.0 * inv * t * t * p2y + t * t * t


def _smoothstep(u: float) -> float:
    t = max(0.0, min(1.0, float(u)))
    return t * t * (3.0 - 2.0 * t)


def _eval_blink_envelope(
    t_ms: float,
    start_ms: float,
    close_ms: float,
    hold_ms: float,
    open_ms: float,
    min_open: float = 0.0,
) -> float:
    """
    Evaluate a single asymmetric blink envelope in [min_open, 1.0].
    Close is snappier (Cubic Bezier ease-in-out accelerated), open is gentler ease-out!
    """
    rel = t_ms - start_ms
    total = close_ms + hold_ms + open_ms
    if rel <= 0.0 or rel >= total:
        return 1.0
    if rel < close_ms:
        u = rel / max(1.0, close_ms)
        # Snappy descent (fast close)
        k = _cubic_bezier_ease(u, 0.25, 0.95)
        return 1.0 - (1.0 - min_open) * k
    if rel < close_ms + hold_ms:
        return min_open
    u = (rel - close_ms - hold_ms) / max(1.0, open_ms)
    # Gentle recovery (slower open)
    k = _cubic_bezier_ease(u, 0.08, 0.85)
    return min_open + (1.0 - min_open) * k


def _deterministic_unit(state_id: int, state_key: str, salt: int = 0) -> float:
    """Deterministic repeatable float in [0.0, 1.0) derived strictly from state identity (ZERO randomness)."""
    acc = (int(state_id) * 2654435761 + int(salt) * 40503) & 0xFFFFFFFF
    for ch in str(state_key):
        acc = ((acc * 131) + ord(ch)) & 0xFFFFFFFF
    return float(acc % 10000) / 10000.0


def _state_blink_cadence_profile(state_key: str, expression: str) -> Tuple[float, float, float, float]:
    """
    Return (target_interval_s, close_ms, hold_ms, open_ms) based on animation semantics (Task D1):
    - Idle (Normal, Link, Pin):       3.6 - 5.2s between natural blinks
    - Focused (Text, Precision, Work): 4.4 - 6.8s between calm blinks
    - Lively (Busy, Alternate, Person): 2.6 - 4.2s with brisker tempo
    - Drowsy:                          slower closure, longer resting hold, softer open
    """
    sk = str(state_key or "Normal")
    if expression == "drowsy":
        return (4.0, 185.0, 165.0, 260.0)
    if expression == "slow":
        return (4.8, 145.0, 95.0, 225.0)
    if expression == "fast":
        return (3.0, 62.0, 24.0, 102.0)
    if sk in ("Text", "Precision", "Working", "HandWriting"):
        return (5.0, 92.0, 44.0, 162.0)
    if sk in ("Busy", "Alternate", "Person", "Move"):
        return (3.2, 74.0, 32.0, 132.0)
    return (4.2, 84.0, 38.0, 150.0)


def compute_natural_cycle_multiplier(
    body_frames: int,
    fps: int,
    expression: str = "natural",
    *,
    state_key: str = "Normal",
    blink_enabled: bool = True,
    max_total_frames: int = 96,
) -> int:
    """
    Task D2: Compute integer multiplier M >= 1 so a short 1.2s body loop (e.g. 24f @ 20fps)
    composes seamlessly into a natural 3.6s-4.8s full cycle (e.g. 72f or 96f) where:
    - Body breathes/moves at its crisp natural 1.2s cadence
    - Hair/accessories sway at 2.4s (2x) secondary rhythm
    - Eyes blink naturally ONCE every 3.2-5.0s instead of mechanically every 1.2s!
    """
    body_frames = max(1, int(body_frames))
    fps = max(1, int(fps))
    expr = normalize_eye_expression(expression, blink_enabled=blink_enabled)
    if expr in ("original", "focus", "surprised") or body_frames < 8:
        return 1
    body_dur_s = body_frames / float(fps)
    if body_dur_s >= 2.8:
        return 1
    target_s, _, _, _ = _state_blink_cadence_profile(state_key, expr)
    if expr in ("double", "happy_closed", "wink_left", "wink_right"):
        target_s = max(2.4, target_s * 0.72)
    mult = int(round(target_s / max(0.25, body_dur_s)))
    mult = max(2, min(4, mult))
    while mult > 1 and body_frames * mult > max_total_frames:
        mult -= 1
    return max(1, mult)


def build_eye_timeline(
    n_frames: int,
    fps: int,
    expression: str = "natural",
    *,
    blink_enabled: bool = True,
    state_key: str = "Normal",
    state_id: int = 1,
) -> List[EyeFrameState]:
    """
    Build deterministic, loop-seamless per-frame eye timeline for ANY frame count & FPS.
    Supports both classic single-cycle loops (e.g. 24f) AND decoupled multi-second natural
    cycles (e.g. 72f/96f @ 20 FPS = 3.6s-4.8s) with time-based blink events, deterministic
    subtle tempo variation, faster closure than opening, and bit-identical frame 0.
    """
    n_frames = max(1, int(n_frames))
    fps = max(1, int(fps))
    dt_ms = 1000.0 / float(fps)
    total_ms = n_frames * dt_ms
    expr = normalize_eye_expression(expression, blink_enabled=blink_enabled)

    if expr == "original" or n_frames < 3:
        return [EyeFrameState(i, i * dt_ms) for i in range(n_frames)]

    # Ensure blink occupies enough discrete frames to show smooth intermediate states
    # (never a single isolated closed frame surrounded by 100% open frames!)
    target_s, prof_close, prof_hold, prof_open = _state_blink_cadence_profile(state_key, expr)
    # Subtle deterministic variation (+/- 10%) per state so all 17 states feel organic & repeatable
    jitter_t = (_deterministic_unit(state_id, state_key, 1) - 0.5) * 0.16
    jitter_s = (_deterministic_unit(state_id, state_key, 2) - 0.5) * 0.14
    min_close = max(prof_close * (1.0 + jitter_s), dt_ms * 1.35)
    min_hold = max(prof_hold * (1.0 + jitter_s * 0.6), dt_ms * 0.75)
    min_open = max(prof_open * (1.0 + jitter_s), dt_ms * 2.05)

    frames: List[EyeFrameState] = []

    for i in range(n_frames):
        t_ms = i * dt_ms
        phase = (i / float(n_frames)) * math.tau
        # Keep frame 0 strictly at identity (1.0) so frame 0 == confirmed static art
        if i == 0:
            frames.append(EyeFrameState(0, 0.0))
            continue

        lo = 1.0
        ro = 1.0
        gx = 0.0
        gy = 0.0
        smile = 0.0
        sparkle = 0.0

        if expr == "natural":
            # Natural asymmetric blink (close faster ~75-100ms, hold ~32-55ms, open gentler ~135-180ms).
            # On long cycles (>= 3.6s), place ONE primary blink organically (or two varied blinks if >= 6.4s)
            # instead of mechanical every-second blinking!
            close_ms = min(105.0, min_close)
            hold_ms = min(60.0, min_hold)
            open_ms = min(190.0, min_open)
            dur = close_ms + hold_ms + open_ms
            if dur > total_ms * 0.55:
                scale = (total_ms * 0.52) / max(1.0, dur)
                close_ms, hold_ms, open_ms = close_ms * scale, hold_ms * scale, open_ms * scale
                dur = close_ms + hold_ms + open_ms
            min_start = dt_ms * 1.25
            max_start = max(min_start, total_ms - dt_ms * 1.5 - dur)
            if total_ms >= 2600.0:
                # Decoupled multi-second cycle: place natural blink around 56%..76% deterministically
                frac = float(max(0.42, min(0.78, 0.62 + jitter_t)))
                start = min_start + (max_start - min_start) * frac
                v = _eval_blink_envelope(t_ms, start, close_ms, hold_ms, open_ms, min_open=0.0)
                # On very long cycles (>= 6.2s) or lively states >= 4.8s, add a subtle secondary blink with varied speed
                if total_ms >= max(4700.0, target_s * 1450.0):
                    s2 = max(min_start, total_ms * 0.20 + jitter_t * 180.0)
                    if s2 + dur + 600.0 < start:
                        v2 = _eval_blink_envelope(t_ms, s2, close_ms * 0.90, hold_ms * 0.85, open_ms * 0.92, min_open=0.0)
                        v = min(v, v2)
            else:
                if state_id <= 1:
                    frac = 0.62
                else:
                    frac = ((state_id - 1) * 0.61803398875) % 1.0
                start = min_start + (max_start - min_start) * frac
                v = _eval_blink_envelope(t_ms, start, close_ms, hold_ms, open_ms, min_open=0.0)
            lo = ro = v

        elif expr == "slow":
            close_ms = max(145.0, dt_ms * 2.1)
            hold_ms = max(95.0, dt_ms * 1.35)
            open_ms = max(230.0, dt_ms * 3.1)
            dur = close_ms + hold_ms + open_ms
            if dur > total_ms * 0.72:
                scale = (total_ms * 0.70) / max(1.0, dur)
                close_ms, hold_ms, open_ms = close_ms * scale, hold_ms * scale, open_ms * scale
            start = max(dt_ms * 1.2, (total_ms - (close_ms + hold_ms + open_ms)) * (0.56 + jitter_t * 0.4))
            v = _eval_blink_envelope(t_ms, start, close_ms, hold_ms, open_ms, min_open=0.0)
            lo = ro = v

        elif expr == "fast":
            close_ms = max(60.0, dt_ms * 1.05)
            hold_ms = max(24.0, dt_ms * 0.55)
            open_ms = max(100.0, dt_ms * 1.45)
            start = max(dt_ms * 1.5, total_ms * (0.58 + jitter_t * 0.3))
            if start + close_ms + hold_ms + open_ms > total_ms - dt_ms:
                start = max(dt_ms, total_ms - dt_ms - (close_ms + hold_ms + open_ms))
            v = _eval_blink_envelope(t_ms, start, close_ms, hold_ms, open_ms, min_open=0.0)
            lo = ro = v

        elif expr == "double":
            close_ms = max(65.0, dt_ms * 1.1)
            hold_ms = max(25.0, dt_ms * 0.5)
            open_ms = max(105.0, dt_ms * 1.4)
            dur = close_ms + hold_ms + open_ms
            gap = max(85.0, dt_ms * 1.2)
            if 2 * dur + gap > total_ms * 0.78:
                scale = (total_ms * 0.75) / max(1.0, 2 * dur + gap)
                close_ms, hold_ms, open_ms, gap = close_ms * scale, hold_ms * scale, open_ms * scale, gap * scale
                dur = close_ms + hold_ms + open_ms
            s1 = max(dt_ms * 1.2, total_ms * (0.48 if total_ms >= 2600.0 else 0.34))
            s2 = s1 + dur + gap
            v1 = _eval_blink_envelope(t_ms, s1, close_ms, hold_ms, open_ms, min_open=0.0)
            v2 = _eval_blink_envelope(t_ms, s2, close_ms * 0.92, hold_ms * 0.9, open_ms * 1.08, min_open=0.0)
            lo = ro = min(v1, v2)

        elif expr in ("wink_left", "wink_right"):
            close_ms = max(95.0, dt_ms * 1.6)
            hold_ms = max(180.0, dt_ms * 2.4)
            open_ms = max(145.0, dt_ms * 2.1)
            dur = close_ms + hold_ms + open_ms
            if dur > total_ms * 0.68:
                scale = (total_ms * 0.65) / max(1.0, dur)
                close_ms, hold_ms, open_ms = close_ms * scale, hold_ms * scale, open_ms * scale
                dur = close_ms + hold_ms + open_ms
            start = max(dt_ms * 1.5, min(total_ms - dt_ms * 1.15 - dur, total_ms * 0.71 - (close_ms + hold_ms * 0.5)))
            v = _eval_blink_envelope(t_ms, start, close_ms, hold_ms, open_ms, min_open=0.0)
            smile = (1.0 - v) * 0.55
            if expr == "wink_left":
                lo = v
                ro = 1.0
            else:
                ro = v
                lo = 1.0

        elif expr == "happy_closed":
            close_ms = max(105.0, dt_ms * 1.7)
            hold_ms = max(220.0, dt_ms * 2.8)
            open_ms = max(160.0, dt_ms * 2.2)
            dur = close_ms + hold_ms + open_ms
            if dur > total_ms * 0.72:
                scale = (total_ms * 0.70) / max(1.0, dur)
                close_ms, hold_ms, open_ms = close_ms * scale, hold_ms * scale, open_ms * scale
            start = max(dt_ms * 1.5, (total_ms - (close_ms + hold_ms + open_ms)) * 0.50)
            v = _eval_blink_envelope(t_ms, start, close_ms, hold_ms, open_ms, min_open=0.0)
            lo = ro = v
            smile = 1.0

        elif expr == "squint":
            w_env = _smoothstep(math.sin(math.pi * (i / float(n_frames))))
            lo = ro = 1.0 - 0.40 * w_env

        elif expr == "drowsy":
            u = i / float(n_frames)
            base_drop = 0.44 * _smoothstep(math.sin(math.pi * u))
            dip_start = max(dt_ms * 2.0, total_ms * 0.46)
            dip_v = _eval_blink_envelope(
                t_ms, dip_start, max(165.0, dt_ms * 2.2), max(155.0, dt_ms * 2.0), max(240.0, dt_ms * 3.0), min_open=0.10
            )
            v = min(1.0 - base_drop, dip_v)
            lo = ro = max(0.08, v)

        elif expr == "focus":
            sparkle = 0.5 * (1.0 - math.cos(phase))
            lo = ro = 1.0 - 0.08 * (0.5 - 0.5 * math.cos(phase))

        elif expr == "look_lr":
            # On long cycles, scan smoothly once per ~2.4s instead of vibrating rapidly
            gaze_cycles = 1.0 if total_ms < 3800.0 else 2.0
            gx = 0.80 * math.sin(phase * gaze_cycles)
            if total_ms >= 1400.0:
                v = _eval_blink_envelope(t_ms, total_ms * 0.68, min_close, min_hold, min_open, min_open=0.0)
                lo = ro = v

        elif expr == "slight_gaze":
            gaze_cycles = 1.0 if total_ms < 3800.0 else 2.0
            gx = 0.46 * math.sin(phase * gaze_cycles)
            gy = -0.18 * math.sin(phase * gaze_cycles) if state_key in ("Vertical", "Help") else 0.0
            if total_ms >= 1300.0:
                v = _eval_blink_envelope(t_ms, total_ms * 0.62, min_close, min_hold, min_open, min_open=0.0)
                lo = ro = v

        elif expr == "surprised":
            w_env = _smoothstep(math.sin(math.pi * (i / float(n_frames))))
            lo = ro = 1.0 + 0.06 * w_env
            sparkle = 0.85 * w_env

        frames.append(EyeFrameState(
            frame_index=i,
            time_ms=round(t_ms, 2),
            left_openness=round(float(lo), 4),
            right_openness=round(float(ro), 4),
            gaze_x=round(float(gx), 4),
            gaze_y=round(float(gy), 4),
            smile_arch=round(float(smile), 4),
            sparkle_boost=round(float(sparkle), 4),
        ))

    return frames
