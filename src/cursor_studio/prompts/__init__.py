"""
Independent AI Prompt Engine, Character Analysis JSON Validator, Local Quality Checker,
and Self-Contained Task Pack ZIP Exporter.

Designed for Cursor Studio's open, AI-platform-agnostic philosophy:
"Use whatever AI you already have — zero mandatory API keys, zero IDE/Agent lock-in."
"""

from cursor_studio.prompts.engine import (
    TaskCard,
    build_all_task_cards,
    build_bframe_card,
    build_character_analysis_card,
    build_pilot_card,
    build_single_rework_card,
    build_static_sheet_cards,
)
from cursor_studio.prompts.analysis_validator import (
    AnalysisValidationError,
    extract_json_payload,
    validate_character_analysis_json,
)
from cursor_studio.prompts.quality_checker import (
    ImageValidationError,
    inspect_generation_quality,
    validate_image_file,
)
from cursor_studio.prompts.task_pack import export_project_task_pack_zip

__all__ = [
    "TaskCard",
    "build_all_task_cards",
    "build_bframe_card",
    "build_character_analysis_card",
    "build_pilot_card",
    "build_single_rework_card",
    "build_static_sheet_cards",
    "AnalysisValidationError",
    "extract_json_payload",
    "validate_character_analysis_json",
    "ImageValidationError",
    "inspect_generation_quality",
    "validate_image_file",
    "export_project_task_pack_zip",
]
