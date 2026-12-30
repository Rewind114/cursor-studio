"""
RC15 Unified Eye Animation Architecture (`cursor_studio.core.eyes`).

Single source of truth for:
- Semantic anime/chibi eye detection, landmark fitting, and hair/brow/prop occlusion analysis
- Confidence-gated 4-tier fallback (1: user keyframe -> 2: layered EyeRig -> 3: verified warp -> 4: preserve original)
- Gradient-preserving local skin reconstruction (zero flat peach ovals)
- Continuous eyelid-sweep rendering & 14 natural eye expressions
- Independent non-linear EyeTimeline decoupled from body keyposes
- External AI closed/half-closed eye keyframe prompt pack, registration, validation & local fusion
- 12 automated visual quality checks
"""

from .rig import (
    EYE_PIPELINE_VERSION,
    EyeUnit,
    EyeLayers,
    EyeRig,
    get_cached_eye_rig,
    clear_eye_rig_cache,
)
from .detector import analyze_eye_rig, detect_eyes_rc15
from .eyelid import render_eye_frame, EYE_EXPRESSIONS, normalize_eye_expression
from .timeline import (
    EyeFrameState,
    build_eye_timeline,
    compute_natural_cycle_multiplier,
    EYE_EXPRESSION_LABELS,
)
from .compositor import (
    resolve_unified_eye_plan,
    render_eye_sequence_for_sprite,
    recommend_state_eye_expression,
)
from .keyframes import (
    EYE_KEYFRAME_TEMPLATES,
    MOTION_KEYFRAME_TYPES,
    MOTION_KEYFRAME_LABELS,
    build_eye_keyframe_prompt,
    build_eye_keyframe_pack_zip,
    validate_and_fuse_eye_keyframe,
    load_project_eye_keyframes,
    build_motion_keyframe_prompt,
    build_motion_keyframe_pack_zip,
    validate_and_fuse_motion_keyframe,
    render_motion_keyframe_sequence,
    load_project_motion_keyframes,
)
from .quality import (
    audit_eye_animation,
    audit_body_and_prop_stability,
    audit_pointer_uniqueness_and_hotspot,
    run_negative_control_suite,
)

__all__ = [
    "EYE_PIPELINE_VERSION",
    "EyeUnit",
    "EyeLayers",
    "EyeRig",
    "get_cached_eye_rig",
    "clear_eye_rig_cache",
    "analyze_eye_rig",
    "detect_eyes_rc15",
    "render_eye_frame",
    "EYE_EXPRESSIONS",
    "EYE_EXPRESSION_LABELS",
    "normalize_eye_expression",
    "EyeFrameState",
    "build_eye_timeline",
    "resolve_unified_eye_plan",
    "render_eye_sequence_for_sprite",
    "recommend_state_eye_expression",
    "EYE_KEYFRAME_TEMPLATES",
    "build_eye_keyframe_prompt",
    "build_eye_keyframe_pack_zip",
    "validate_and_fuse_eye_keyframe",
    "load_project_eye_keyframes",
    "audit_eye_animation",
]
