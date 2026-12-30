"""
Core data structures and thread-safe LRU cache for RC15 EyeRig analysis.
All geometric coordinates are stored in the analyzed canvas space (typically 256x256)
and scaled cleanly when compositing at higher resolutions (e.g. 512x512).
"""

from __future__ import annotations

import hashlib
import json
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image

EYE_PIPELINE_VERSION = "v6"


@dataclass
class EyeUnit:
    """Detailed anatomical & semantic geometry for one eye."""
    side: str  # "left" or "right" (viewer's perspective)
    cx: float
    cy: float
    rx: float
    ry: float
    tilt_deg: float = 0.0
    inner_corner: Tuple[float, float] = (0.0, 0.0)
    outer_corner: Tuple[float, float] = (0.0, 0.0)
    upper_lid_pts: List[Tuple[float, float]] = field(default_factory=list)
    lower_lid_pts: List[Tuple[float, float]] = field(default_factory=list)
    iris_center: Tuple[float, float] = (0.0, 0.0)
    iris_radius: float = 0.0
    iris_rgb: Tuple[int, int, int] = (48, 36, 68)
    eyelash_rgb: Tuple[int, int, int] = (52, 38, 56)
    eyelash_thickness: float = 2.0
    has_sclera: bool = False
    has_highlight: bool = False
    has_iris: bool = False
    open_state: str = "open"  # "open" | "closed" | "occluded" | "uncertain"
    occlusion_ratio: float = 0.0
    confidence: float = 0.0
    source: str = "auto"  # "manual" | "auto" | "keyframe"

    def as_tuple(self) -> Tuple[float, float, float, float]:
        return (round(self.cx, 2), round(self.cy, 2), round(self.rx, 2), round(self.ry, 2))

    def to_public_dict(self) -> Dict[str, Any]:
        return {
            "side": self.side,
            "cx": round(self.cx, 2),
            "cy": round(self.cy, 2),
            "rx": round(self.rx, 2),
            "ry": round(self.ry, 2),
            "tilt_deg": round(self.tilt_deg, 2),
            "inner_corner": [round(self.inner_corner[0], 2), round(self.inner_corner[1], 2)],
            "outer_corner": [round(self.outer_corner[0], 2), round(self.outer_corner[1], 2)],
            "open_state": self.open_state,
            "occlusion_ratio": round(self.occlusion_ratio, 3),
            "confidence": round(self.confidence, 3),
            "source": self.source,
            "eyelash_rgb": list(self.eyelash_rgb),
        }


@dataclass
class EyeLayers:
    """Compact ROI-cropped semantic masks & gradient-reconstructed eyelid skin for one eye."""
    roi: Tuple[int, int, int, int]  # (x0, y0, x1, y1) inclusive-exclusive
    orbit_mask: np.ndarray          # float32 [0..1] exact interior between upper & lower lid
    sclera_mask: np.ndarray         # float32 [0..1]
    iris_mask: np.ndarray           # float32 [0..1]
    pupil_mask: np.ndarray          # float32 [0..1]
    highlight_mask: np.ndarray      # float32 [0..1]
    eyelash_mask: np.ndarray        # float32 [0..1] original upper eyelash pixels
    eyebrow_mask: np.ndarray        # float32 [0..1] strictly protected
    hair_occlusion_mask: np.ndarray # float32 [0..1] strictly protected
    fg_occlusion_mask: np.ndarray   # float32 [0..1] glasses/hand/prop strictly protected
    face_skin_mask: np.ndarray      # float32 [0..1] valid skin pixels around the eye
    protect_mask: np.ndarray        # float32 [0..1] union of hair + brow + fg protection
    editable_mask: np.ndarray       # float32 [0..1] orbit_mask * (1 - protect_mask) * opaque
    reconstructed_skin: np.ndarray  # uint8 (H, W, 3) smooth harmonic skin reconstruction
    sclera_rgb: Tuple[int, int, int] = (248, 248, 252)
    upper_lid_y: Optional[np.ndarray] = None  # float32 (W,) local ROI y of upper lid
    lower_lid_y: Optional[np.ndarray] = None  # float32 (W,) local ROI y of lower lid


@dataclass
class EyeRig:
    """Complete eye analysis result for a single static chibi sprite."""
    size: Tuple[int, int]
    eyes: List[EyeUnit] = field(default_factory=list)
    layers: List[EyeLayers] = field(default_factory=list)
    head_tilt_deg: float = 0.0
    face_box: Tuple[int, int, int, int] = (0, 0, 0, 0)
    face_skin_rgb: Tuple[float, float, float] = (242.0, 214.0, 196.0)
    is_human_skin: bool = True
    open_state: str = "uncertain"  # "open" | "closed" | "wink_left" | "wink_right" | "occluded" | "uncertain" | "no_face"
    confidence: float = 0.0
    fallback_tier: int = 4  # 1=user keyframe, 2=layered EyeRig, 3=verified warp, 4=safe preserve
    reason_code: str = "low_confidence"
    can_animate: bool = False
    can_gaze: bool = False
    degraded: bool = True
    has_user_keyframes: bool = False
    eyes_detected: bool = False
    suitable_for_blink: bool = False
    suitable_for_gaze: bool = False
    suggest_manual_adjust: bool = False
    scale_consensus: float = 0.0
    diagnostics: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.eyes_detected and len(self.eyes) >= 2:
            self.eyes_detected = True
        if not self.suitable_for_blink and self.can_animate and not self.degraded:
            self.suitable_for_blink = True
        if not self.suitable_for_gaze and self.can_gaze and self.suitable_for_blink:
            self.suitable_for_gaze = True

    def eye_tuples(self) -> List[Tuple[float, float, float, float]]:
        return [e.as_tuple() for e in self.eyes]

    def scaled_to(self, target_size: Tuple[int, int]) -> "EyeRig":
        """Scale EyeUnit coordinates proportionally (layers are rebuilt on demand at target size)."""
        if target_size == self.size:
            return self
        sx = target_size[0] / float(max(1, self.size[0]))
        sy = target_size[1] / float(max(1, self.size[1]))
        scaled_eyes: List[EyeUnit] = []
        for e in self.eyes:
            scaled_eyes.append(EyeUnit(
                side=e.side,
                cx=e.cx * sx,
                cy=e.cy * sy,
                rx=e.rx * sx,
                ry=e.ry * sy,
                tilt_deg=e.tilt_deg,
                inner_corner=(e.inner_corner[0] * sx, e.inner_corner[1] * sy),
                outer_corner=(e.outer_corner[0] * sx, e.outer_corner[1] * sy),
                upper_lid_pts=[(px * sx, py * sy) for px, py in e.upper_lid_pts],
                lower_lid_pts=[(px * sx, py * sy) for px, py in e.lower_lid_pts],
                iris_center=(e.iris_center[0] * sx, e.iris_center[1] * sy),
                iris_radius=e.iris_radius * 0.5 * (sx + sy),
                iris_rgb=e.iris_rgb,
                eyelash_rgb=e.eyelash_rgb,
                eyelash_thickness=max(1.2, e.eyelash_thickness * sy),
                has_sclera=e.has_sclera,
                has_highlight=e.has_highlight,
                has_iris=e.has_iris,
                open_state=e.open_state,
                occlusion_ratio=e.occlusion_ratio,
                confidence=e.confidence,
                source=e.source,
            ))
        fx0, fy0, fx1, fy1 = self.face_box
        return EyeRig(
            size=target_size,
            eyes=scaled_eyes,
            layers=[],
            head_tilt_deg=self.head_tilt_deg,
            face_box=(int(round(fx0 * sx)), int(round(fy0 * sy)), int(round(fx1 * sx)), int(round(fy1 * sy))),
            face_skin_rgb=self.face_skin_rgb,
            is_human_skin=self.is_human_skin,
            open_state=self.open_state,
            confidence=self.confidence,
            fallback_tier=self.fallback_tier,
            reason_code=self.reason_code,
            can_animate=self.can_animate,
            can_gaze=self.can_gaze,
            degraded=self.degraded,
            has_user_keyframes=self.has_user_keyframes,
            eyes_detected=self.eyes_detected,
            suitable_for_blink=self.suitable_for_blink,
            suitable_for_gaze=self.suitable_for_gaze,
            suggest_manual_adjust=self.suggest_manual_adjust,
            scale_consensus=self.scale_consensus,
            diagnostics=dict(self.diagnostics),
        )


# ------------------------------------------------------------------
# Thread-safe Bounded LRU Cache for EyeRig (Task H Performance)
# ------------------------------------------------------------------
_CACHE_LOCK = threading.Lock()
_RIG_CACHE: "OrderedDict[str, EyeRig]" = OrderedDict()
_MAX_CACHE_ENTRIES = 192


def _sprite_digest(sprite: Image.Image) -> str:
    h = hashlib.sha256()
    h.update(f"{sprite.width}x{sprite.height}:{sprite.mode}".encode("ascii"))
    h.update(sprite.tobytes())
    return h.hexdigest()[:24]


def clear_eye_rig_cache() -> None:
    with _CACHE_LOCK:
        _RIG_CACHE.clear()


def get_cached_eye_rig(
    sprite: Image.Image,
    *,
    eye_hint_rgb: Optional[List[int]] = None,
    eye_override: Optional[List[Any]] = None,
    rig_points: Optional[Dict[str, Any]] = None,
    build_layers: bool = True,
) -> EyeRig:
    """Return cached EyeRig for exact sprite pixels + overrides (thread-safe, memory bounded)."""
    from .detector import analyze_eye_rig

    im = sprite if sprite.mode == "RGBA" else sprite.convert("RGBA")
    key_payload = json.dumps(
        {
            "v": EYE_PIPELINE_VERSION,
            "img": _sprite_digest(im),
            "hint": eye_hint_rgb,
            "ovr": eye_override,
            "rp": rig_points,
            "layers": bool(build_layers),
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    with _CACHE_LOCK:
        hit = _RIG_CACHE.get(key_payload)
        if hit is not None:
            _RIG_CACHE.move_to_end(key_payload)
            return hit

    rig = analyze_eye_rig(
        im,
        eye_hint_rgb=eye_hint_rgb,
        eye_override=eye_override,
        rig_points=rig_points,
        build_layers=build_layers,
    )

    with _CACHE_LOCK:
        _RIG_CACHE[key_payload] = rig
        _RIG_CACHE.move_to_end(key_payload)
        while len(_RIG_CACHE) > _MAX_CACHE_ENTRIES:
            _RIG_CACHE.popitem(last=False)
    return rig
