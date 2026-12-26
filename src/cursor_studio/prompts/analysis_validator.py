"""
Strict validator & sanitizer for external AI character visual analysis JSON responses (Req 5 & 9).
Supports pasting raw JSON or markdown-fenced ```json ... ``` blocks from any AI chat UI,
while rejecting malformed syntax, invalid hex colors, unknown styles/motifs, or unknown state keys.
"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Tuple, Union

from cursor_studio.prompts.engine import VALID_MOTIFS, VALID_STYLES

_HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
_VALID_CHROMA = {"#FF00FF", "#00FF00", "#00FFFF"}


class AnalysisValidationError(ValueError):
    """Raised when external AI character analysis JSON fails syntax or schema validation."""

    def __init__(self, errors: List[str]):
        self.errors = errors
        super().__init__("Invalid character analysis JSON: " + "; ".join(errors))


def extract_json_payload(raw: Union[str, Dict[str, Any]]) -> Dict[str, Any]:
    """Extract a JSON object from either a dict, raw JSON string, or markdown ```json code block."""
    if isinstance(raw, dict):
        return raw
    if not isinstance(raw, str) or not raw.strip():
        raise AnalysisValidationError(["Input is empty; paste the JSON returned by your AI."])

    txt = raw.strip()
    # Try fenced ```json ... ``` or ``` ... ``` block first
    fence_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", txt, flags=re.DOTALL | re.IGNORECASE)
    if fence_match:
        txt = fence_match.group(1).strip()

    try:
        parsed = json.loads(txt)
    except json.JSONDecodeError as exc:
        raise AnalysisValidationError([f"JSON syntax error at line {exc.lineno}, col {exc.colno}: {exc.msg}"]) from exc

    if not isinstance(parsed, dict):
        raise AnalysisValidationError([f"Top-level JSON must be an object/dict, got {type(parsed).__name__}."])
    return parsed


def validate_character_analysis_json(
    raw: Union[str, Dict[str, Any]],
    valid_state_keys: List[str],
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """
    Validate external AI character visual analysis JSON and return:
      `(normalized_analysis_record, plan_updates_dict)`
    Raises `AnalysisValidationError` if any field is invalid or if no recognized field is provided.
    """
    data = extract_json_payload(raw)
    errors: List[str] = []
    plan_updates: Dict[str, Any] = {}
    record: Dict[str, Any] = {}

    recognized_keys = {
        "character_summary",
        "character_notes",
        "recommended_pointer_style",
        "recommended_motif",
        "palette",
        "state_pose_overrides",
    }
    for key, value in data.items():
        if key not in recognized_keys:
            errors.append(f"Unknown analysis field: {key}.")
        elif value is None:
            errors.append(f"`{key}` cannot be null. Omit unused fields.")

    # 1. character_summary / character_notes
    for text_key in ("character_summary", "character_notes"):
        if text_key in data and data[text_key] is not None:
            val = data[text_key]
            if not isinstance(val, str):
                errors.append(f"`{text_key}` must be a string, got {type(val).__name__}.")
            else:
                cleaned = val.strip()
                if not cleaned:
                    errors.append(f"`{text_key}` must not be empty.")
                elif len(cleaned) > 1200:
                    errors.append(f"`{text_key}` exceeds max length of 1200 characters.")
                else:
                    record[text_key] = cleaned

    if record.get("character_notes") or record.get("character_summary"):
        combined = record.get("character_notes") or record.get("character_summary", "")
        if record.get("character_summary") and record.get("character_notes") and record["character_summary"] not in record["character_notes"]:
            summary_clean = record["character_summary"].rstrip("。；;，, ")
            combined = f"{summary_clean}；{record['character_notes']}"
        plan_updates["character_notes"] = combined

    # 2. recommended_pointer_style
    if "recommended_pointer_style" in data and data["recommended_pointer_style"] is not None:
        st_val = str(data["recommended_pointer_style"]).strip()
        if st_val not in VALID_STYLES:
            errors.append(f"`recommended_pointer_style`='{st_val}' is invalid; expected one of {list(VALID_STYLES)}.")
        else:
            record["recommended_pointer_style"] = st_val
            plan_updates["pointer_style"] = st_val

    # 3. recommended_motif
    if "recommended_motif" in data and data["recommended_motif"] is not None:
        mt_val = str(data["recommended_motif"]).strip()
        if mt_val not in VALID_MOTIFS:
            errors.append(f"`recommended_motif`='{mt_val}' is invalid; expected one of {list(VALID_MOTIFS)}.")
        else:
            record["recommended_motif"] = mt_val
            plan_updates["motif"] = mt_val

    # 4. palette
    if "palette" in data and data["palette"] is not None:
        pal = data["palette"]
        if not isinstance(pal, dict):
            errors.append(f"`palette` must be an object, got {type(pal).__name__}.")
        else:
            clean_pal: Dict[str, Any] = {}
            colors = ("outline", "fill", "accent", "accent_dark", "highlight")
            if not pal:
                errors.append("Empty palette.")
            for k, value in pal.items():
                if k not in (*colors, "chroma_bg", "eye_hint_rgb") or value is None:
                    errors.append(f"Unknown or null palette field: {k}.")
            for hex_k in colors:
                if hex_k in pal and pal[hex_k] is not None:
                    hv = str(pal[hex_k]).strip().upper()
                    if not _HEX_RE.match(hv):
                        errors.append(f"`palette.{hex_k}`='{hv}' must be a valid #RRGGBB hex color.")
                    else:
                        clean_pal[hex_k] = hv
            if "chroma_bg" in pal and pal["chroma_bg"] is not None:
                cb = str(pal["chroma_bg"]).strip().upper()
                if cb not in _VALID_CHROMA:
                    errors.append(f"`palette.chroma_bg`='{cb}' must be one of {sorted(_VALID_CHROMA)}.")
                else:
                    clean_pal["chroma_bg"] = cb
            if "eye_hint_rgb" in pal and pal["eye_hint_rgb"] is not None:
                rgb = pal["eye_hint_rgb"]
                if (
                    not isinstance(rgb, list)
                    or len(rgb) != 3
                    or not all(type(c) is int and 0 <= c <= 255 for c in rgb)
                ):
                    errors.append("`palette.eye_hint_rgb` must be a 3-element [R, G, B] list of integers 0..255.")
                else:
                    clean_pal["eye_hint_rgb"] = list(rgb)
            if clean_pal:
                record["palette"] = clean_pal
                plan_updates["palette"] = clean_pal

    # 5. state_pose_overrides
    if "state_pose_overrides" in data and data["state_pose_overrides"] is not None:
        spo = data["state_pose_overrides"]
        if not isinstance(spo, dict):
            errors.append(f"`state_pose_overrides` must be an object mapping state keys to pose strings.")
        else:
            valid_map = {k.lower(): k for k in valid_state_keys}
            clean_poses: Dict[str, str] = {}
            for k, v in spo.items():
                canon = valid_map.get(str(k).strip().lower())
                if not canon:
                    errors.append(f"Unknown state key '{k}' in `state_pose_overrides`.")
                    continue
                if not isinstance(v, str) or not v.strip():
                    errors.append(f"Pose override for '{canon}' must be a non-empty string.")
                    continue
                if len(v.strip()) > 400:
                    errors.append(f"Pose override for '{canon}' exceeds 400 characters.")
                    continue
                clean_poses[canon] = v.strip()
            if clean_poses:
                record["state_pose_overrides"] = clean_poses

    if not record and not errors:
        errors.append("No usable character analysis fields.")
    if errors:
        raise AnalysisValidationError(errors)

    return record, plan_updates
