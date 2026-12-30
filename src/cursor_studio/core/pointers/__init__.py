"""
RC15 Modular Pointer Art System (`cursor_studio.core.pointers`).

Decouples pointer design into composable artistic layers:
- Shape (8 legacy + 12 genuinely distinct sculpted geometric silhouettes across all 17 states)
- Material (matte, glossy, crystal, metallic, neon_glow, watercolor, pixel)
- Motif (none + 6 legacy + 16 brand-new vector emblems)
- Palette (outline, fill, accent, accent_dark, highlight)
- Motion (hotspot-locked pointer micro-animations, with complete disable & low-motion modes)
- Themes (20 curated ready-to-use presets organized by category for effortless one-click selection)
"""

from .motifs import VALID_MOTIFS, MOTIF_LABELS, draw_motif
from .materials import VALID_MATERIALS, MATERIAL_LABELS, apply_material_finish
from .effects import VALID_POINTER_MOTIONS, POINTER_MOTION_LABELS, apply_pointer_effect
from .themes import (
    VALID_POINTER_STYLES,
    LEGACY_POINTER_STYLES,
    NEW_RC15_POINTER_STYLES,
    POINTER_CATEGORIES,
    POINTER_THEME_PRESETS,
    resolve_pointer_spec,
    build_pointer_styles_catalog,
)
from .renderer import render_modular_pointer
from .matcher import (
    LAYOUT_MODES,
    extract_character_traits,
    generate_harmonious_palettes,
    recommend_pointer_themes_for_character,
)

__all__ = [
    "VALID_MOTIFS",
    "MOTIF_LABELS",
    "draw_motif",
    "VALID_MATERIALS",
    "MATERIAL_LABELS",
    "apply_material_finish",
    "VALID_POINTER_MOTIONS",
    "POINTER_MOTION_LABELS",
    "apply_pointer_effect",
    "VALID_POINTER_STYLES",
    "LEGACY_POINTER_STYLES",
    "NEW_RC15_POINTER_STYLES",
    "POINTER_CATEGORIES",
    "POINTER_THEME_PRESETS",
    "resolve_pointer_spec",
    "build_pointer_styles_catalog",
    "render_modular_pointer",
    "LAYOUT_MODES",
    "extract_character_traits",
    "generate_harmonious_palettes",
    "recommend_pointer_themes_for_character",
]
