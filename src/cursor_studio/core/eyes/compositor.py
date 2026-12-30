"""
Unified Eye Rendering Pipeline & Smart 17-State Expression Matching (`core/eyes/compositor.py`).

Single entry point shared by:
- Normal / Performance animation mode (`live2d_animator.py`)
- Doll animation mode (`doll_motion.py`)
- Web trial preview (`preview_motion`), GIF export, Windows `.ani`, macOS `.cape`
- Web 17-state eye readiness summary (`get_all_states_eye_summary`)

Guarantees:
- What the user previews is 100% identical to what gets exported.
- Priority order (Task B7):
  Tier 1: User-supplied validated eye keyframe(s) (closed / half-closed / sequence)
  Tier 2: Reliable EyeRig semantic layers (manual or high-confidence auto)
  Tier 3: Verified local deformation
  Tier 4: Safe protection mode (keep original eyes untouched, body motion still works!)
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from PIL import Image

from .eyelid import normalize_eye_expression, render_eye_frame
from .keyframes import render_keyframe_eye_sweep, validate_and_fuse_eye_keyframe
from .rig import EyeRig, get_cached_eye_rig
from .timeline import EyeFrameState, build_eye_timeline


# Task D: Smart 17-state default eye expression recommendations (ALWAYS yields to actual sprite pixels!)
_STATE_SMART_EYE_EXPR: Dict[str, Tuple[bool, str]] = {
    "Normal":      (True,  "natural"),      # natural breath, occasional blink, subtle gaze
    "Help":        (True,  "slight_gaze"),  # slight head tilt, curious gaze
    "Working":     (True,  "slow"),         # focused, less frequent gentle blink
    "Busy":        (True,  "look_lr"),      # flustered scanning left-right
    "Precision":   (True,  "focus"),        # stay focused, protect magnifying glass / occluded eyes
    "Text":        (True,  "look_lr"),      # gentle left-right reading gaze
    "HandWriting": (True,  "focus"),        # downward focus on writing
    "Unavailable": (True,  "squint"),       # frown / refusal squint (never bright happy blink!)
    "Vertical":    (True,  "slight_gaze"),  # slight upward glance
    "Horizontal":  (True,  "look_lr"),      # left-right horizontal scan
    "Diagonal1":   (True,  "slight_gaze"),  # diagonal glance
    "Diagonal2":   (True,  "slight_gaze"),  # diagonal glance
    "Move":        (True,  "focus"),        # effortful carry, avoid frequent blinking
    "Alternate":   (True,  "happy_closed"), # cheerful expression (auto-protects if already closed!)
    "Link":        (True,  "natural"),      # friendly slight forward lean
    "Pin":         (True,  "slight_gaze"),  # glance toward map/target
    "Person":      (True,  "natural"),      # matches wave/eat/greet (auto-protects if already closed!)
}


def recommend_state_eye_expression(
    state_spec: Dict[str, Any],
    rig: Optional[EyeRig] = None,
) -> Dict[str, Any]:
    """
    Task D: Recommend smart eye settings combining 17-state semantics AND actual sprite pixel analysis.
    NEVER enables blinking on already-closed, winking, or occluded artwork!
    """
    key = str(state_spec.get("key") or "Normal")
    pose = str(state_spec.get("pose_prompt") or "").casefold()
    text_closed = any(tok in pose for tok in ("闭眼", "眯成线", "双眼紧闭", "closed eyes", "eyes closed"))
    default_blink, default_expr = _STATE_SMART_EYE_EXPR.get(key, (True, "natural"))

    if text_closed:
        return {"blink": False, "eye_style": "original", "reason": "pose_closed_text"}

    if rig is not None:
        if rig.open_state in ("closed", "wink_left", "wink_right", "occluded"):
            return {"blink": False, "eye_style": "original", "reason": rig.reason_code}
        if not rig.can_animate or rig.degraded:
            return {"blink": False, "eye_style": "original", "reason": rig.reason_code}
        # If gaze expression requested but rig lacks clean sclera/iris, safely fall back to natural/focus
        if default_expr in ("look_lr", "slight_gaze") and not rig.can_gaze:
            default_expr = "natural" if key != "Precision" else "focus"

    return {"blink": default_blink, "eye_style": default_expr, "reason": "smart_state_match"}


def _plain_language_reason(reason_code: str, lang: str = "zh") -> str:
    zh_map = {
        "manual_override": "已使用手动眼部调整",
        "keyframe_valid": "已使用专属闭眼关键图",
        "auto_detected": "已自动识别眼睛，可自然眨眼",
        "already_closed": "原画已经是闭眼表情，已保留原表情",
        "single_wink_original": "原画已经是单眼眨眼表情，已保留原表情",
        "hair_occluded": "眼睛被刘海遮挡较多，已保留原表情",
        "prop_occluded": "眼睛附近有遮挡物，已保留原表情",
        "eyes_too_small": "眼睛区域较小，已保留原表情",
        "single_eye_only": "这张图的眼睛不太容易识别，已保留原表情",
        "low_confidence": "这张图的眼睛不太容易识别，已保留原表情",
        "no_face_detected": "这张图的眼睛不太容易识别，已保留原表情",
        "no_sticker": "尚未导入对应素材",
        "no_blink": "当前动作已设为保持原表情",
        "keyframe_rejected_auto": "闭眼图与原图不匹配，已自动使用自然眨眼",
        "keyframe_rejected_preserved": "闭眼图与原图不匹配，已保留原表情",
    }
    en_map = {
        "manual_override": "Using manual eye adjustment",
        "keyframe_valid": "Using dedicated closed-eye artwork",
        "auto_detected": "Eyes detected — natural blink ready",
        "already_closed": "Eyes are already closed — keeping original expression",
        "single_wink_original": "Already winking — keeping original expression",
        "hair_occluded": "Eyes are covered by hair — keeping original expression",
        "prop_occluded": "Eyes are covered by a prop — keeping original expression",
        "eyes_too_small": "Eyes are too small to animate cleanly — keeping original expression",
        "single_eye_only": "Eyes are hard to detect here — keeping original expression",
        "low_confidence": "Eyes are hard to detect here — keeping original expression",
        "no_face_detected": "Eyes are hard to detect here — keeping original expression",
        "no_sticker": "Static artwork not imported yet",
        "no_blink": "Set to keep original expression",
        "keyframe_rejected_auto": "Closed-eye image did not match — using automatic blink",
        "keyframe_rejected_preserved": "Closed-eye image did not match — keeping original expression",
    }
    return (zh_map if lang == "zh" else en_map).get(reason_code, zh_map["low_confidence"] if lang == "zh" else en_map["low_confidence"])


def resolve_unified_eye_plan(
    sprite: Image.Image,
    *,
    state_spec: Optional[Dict[str, Any]] = None,
    palette: Optional[Dict[str, Any]] = None,
    eye_override: Optional[List[Any]] = None,
    blink_sprite: Optional[Image.Image] = None,
    half_blink_sprite: Optional[Image.Image] = None,
    seq_eye_sprites: Optional[List[Image.Image]] = None,
) -> Dict[str, Any]:
    """
    Single canonical resolver used by BOTH Web UI readiness summary AND the actual animation renderer!
    Enforces the exact 4-tier priority hierarchy (Task B7):
      Tier 1: Validated user-provided eye keyframe(s)
      Tier 2: Valid EyeRig (manual override OR high-confidence auto layered rig)
      Tier 4: Safe protection mode (preserve original pixels)
    """
    st = state_spec or {}
    blink_on = bool(st.get("blink", False))
    expr = normalize_eye_expression(effective_expression(st), blink_enabled=blink_on)
    if expr == "original":
        blink_on = False

    eye_hint = (palette or {}).get("eye_hint_rgb")
    rig_points = st.get("rig_points") if isinstance(st.get("rig_points"), dict) else None
    valid_ovr = [
        e for e in (eye_override or [])
        if isinstance(e, (list, tuple)) and len(e) >= 2
    ]
    partial_ovr = len(valid_ovr) == 1

    # Always compute EyeRig at working sprite resolution (cached!)
    rig = get_cached_eye_rig(
        sprite,
        eye_hint_rgb=eye_hint,
        eye_override=valid_ovr if len(valid_ovr) >= 2 else None,
        rig_points=rig_points,
        build_layers=True,
    )

    # Also compute pure auto eyes for UI overlay comparison
    if len(valid_ovr) >= 2 or (rig_points and {"left_eye", "right_eye"}.issubset(rig_points.keys())):
        auto_rig = get_cached_eye_rig(sprite, eye_hint_rgb=eye_hint, eye_override=None, rig_points=None, build_layers=False)
    else:
        auto_rig = rig

    # Scale coordinates to canonical 256px for UI compatibility
    sx256 = 256.0 / float(max(1, sprite.width))
    sy256 = 256.0 / float(max(1, sprite.height))
    auto_eyes_256 = [
        [round(e.cx * sx256, 1), round(e.cy * sy256, 1), round(e.rx * sx256, 1), round(e.ry * sy256, 1)]
        for e in (auto_rig.eyes if auto_rig.can_animate else [])
    ]
    eff_eyes_256 = [
        [round(e.cx * sx256, 1), round(e.cy * sy256, 1), round(e.rx * sx256, 1), round(e.ry * sy256, 1)]
        for e in (rig.eyes if rig.can_animate else [])
    ]

    # Tier 1 check: User-provided eye keyframes (closed / half / sequential)
    fused_closed: Optional[Image.Image] = None
    fused_half: Optional[Image.Image] = None
    fused_seq: List[Image.Image] = []
    kf_usable = False
    kf_rejected = False
    kf_diag: Dict[str, Any] = {}

    if blink_on:
        if blink_sprite is not None:
            vres = validate_and_fuse_eye_keyframe(
                sprite, blink_sprite, rig=rig, eye_hint_rgb=eye_hint, eye_override=valid_ovr if len(valid_ovr) >= 2 else None
            )
            kf_diag["closed"] = vres.to_public_dict()
            if vres.valid and vres.fused_image is not None:
                fused_closed = vres.fused_image
                kf_usable = True
            else:
                kf_rejected = True

        if half_blink_sprite is not None:
            vres_h = validate_and_fuse_eye_keyframe(
                sprite, half_blink_sprite, rig=rig, eye_hint_rgb=eye_hint, eye_override=valid_ovr if len(valid_ovr) >= 2 else None
            )
            kf_diag["half"] = vres_h.to_public_dict()
            if vres_h.valid and vres_h.fused_image is not None:
                fused_half = vres_h.fused_image
                kf_usable = True
            else:
                kf_rejected = True

        if seq_eye_sprites:
            for idx, sq in enumerate(seq_eye_sprites):
                if idx == 0:
                    fused_seq.append(sprite.convert("RGBA"))
                    continue
                vres_s = validate_and_fuse_eye_keyframe(
                    sprite, sq, rig=rig, eye_hint_rgb=eye_hint, eye_override=valid_ovr if len(valid_ovr) >= 2 else None
                )
                if vres_s.valid and vres_s.fused_image is not None:
                    fused_seq.append(vres_s.fused_image)
            if len(fused_seq) >= 2:
                kf_usable = True

    # Determine final tier, status, reason_code, and will_blink
    if not blink_on:
        tier = 4
        status = "no_blink"
        reason_code = "no_blink"
        will_blink = False
    elif len(valid_ovr) >= 2 and not kf_usable:
        tier = 2
        status = "override"
        reason_code = "manual_override"
        will_blink = True
    elif kf_usable:
        tier = 1
        status = "blink_sprite"
        reason_code = "keyframe_valid"
        will_blink = True
    elif rig.can_animate and not rig.degraded and len(rig.eyes) >= 2:
        tier = 2
        status = "override" if rig.reason_code == "manual_override" else "auto"
        reason_code = "keyframe_rejected_auto" if kf_rejected else rig.reason_code
        will_blink = True
    else:
        tier = 4
        status = "missing_eyes"
        reason_code = "keyframe_rejected_preserved" if kf_rejected else rig.reason_code
        will_blink = False

    return {
        "rig": rig,
        "tier": tier,
        "status": status,
        "reason_code": reason_code,
        "message_zh": _plain_language_reason(reason_code, "zh"),
        "message_en": _plain_language_reason(reason_code, "en"),
        "expression": expr,
        "will_blink": will_blink,
        "degraded": (tier == 4 and blink_on),
        "open_state": rig.open_state,
        "confidence": round(float(rig.confidence), 3),
        "can_gaze": bool(rig.can_gaze),
        "auto_eyes_256": auto_eyes_256,
        "override_eyes_256": valid_ovr,
        "effective_eyes": [tuple(e) for e in eff_eyes_256],
        "partial_override": partial_ovr,
        "blink_sprite_usable": kf_usable,
        "blink_sprite_rejected": kf_rejected,
        "fused_closed": fused_closed,
        "fused_half": fused_half,
        "fused_seq": fused_seq,
        "keyframe_diagnostics": kf_diag,
    }


def effective_expression(state, fallback="natural"):
    """Explicit editor choices override legacy input and automatic choreography."""
    for name in ("eye_style", "eye_expression"):
        value = str(state.get(name) or "").strip()
        if value and value != "auto":
            return value
    return fallback


def render_eye_sequence_for_sprite(
    sprite: Image.Image,
    *,
    state_spec: Dict[str, Any],
    palette: Dict[str, Any],
    n_frames: int = 24,
    fps: int = 12,
    eye_override: Optional[List[Any]] = None,
    blink_sprite: Optional[Image.Image] = None,
    half_blink_sprite: Optional[Image.Image] = None,
    seq_eye_sprites: Optional[List[Image.Image]] = None,
    gaze_track=None,
) -> Tuple[List[Image.Image], Dict[str, Any], List[EyeFrameState]]:
    """
    Generate N frames of static-coordinate eye animation BEFORE body mesh warping!
    Guarantees:
      - Unified behavior across normal mode, doll mode, Web preview, GIF, ANI, and Mousecape.
      - Open frames (`is_identity`) return bit-identical original sprite!
      - Degraded / already-closed sprites return exact original sprite for ALL frames!
    """
    im = sprite if sprite.mode == "RGBA" else sprite.convert("RGBA")
    plan = resolve_unified_eye_plan(
        im,
        state_spec=state_spec,
        palette=palette,
        eye_override=eye_override,
        blink_sprite=blink_sprite,
        half_blink_sprite=half_blink_sprite,
        seq_eye_sprites=seq_eye_sprites,
    )
    timeline = build_eye_timeline(
        n_frames=n_frames,
        fps=fps,
        expression=plan["expression"],
        blink_enabled=plan["will_blink"],
        state_key=str(state_spec.get("key") or "Normal"),
        state_id=int(state_spec.get("id", 1)),
    )

    if not plan["will_blink"]:
        return [im.copy() for _ in range(n_frames)], plan, timeline

    rig: EyeRig = plan["rig"]
    tier: int = plan["tier"]
    if tier == 2 and rig.can_gaze and gaze_track and plan["expression"] != "focus":
        from dataclasses import replace

        def follow(frame, offset):
            weight = min(frame.left_openness, frame.right_openness)
            if weight < 0.5:
                return frame
            return replace(
                frame,
                gaze_x=max(-1.0, min(1.0, frame.gaze_x + weight * offset[0])),
                gaze_y=max(-1.0, min(1.0, frame.gaze_y + weight * offset[1])),
            )

        timeline = [follow(fs, gaze_track[i % len(gaze_track)]) for i, fs in enumerate(timeline)]
    frames: List[Image.Image] = []

    for fs in timeline:
        if fs.is_identity:
            frames.append(im.copy())
            continue
        if tier == 1:
            fr = render_keyframe_eye_sweep(
                im,
                rig,
                closed_fused=plan["fused_closed"],
                half_fused=plan["fused_half"],
                seq_fused=plan["fused_seq"] if len(plan["fused_seq"]) >= 2 else None,
                left_openness=fs.left_openness,
                right_openness=fs.right_openness,
            )
            frames.append(fr)
        else:
            fr = render_eye_frame(
                im,
                rig,
                left_openness=fs.left_openness,
                right_openness=fs.right_openness,
                gaze_x=fs.gaze_x,
                gaze_y=fs.gaze_y,
                smile_arch=fs.smile_arch,
                sparkle_boost=fs.sparkle_boost,
            )
            frames.append(fr)

    return frames, plan, timeline
