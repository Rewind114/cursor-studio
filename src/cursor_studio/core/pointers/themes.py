"""
20 Curated Pointer Style Presets & 8 Categories (`core/pointers/themes.py`).

Preserves ALL 8 legacy RC14 styles verbatim for 100% backward compatibility,
and adds 12 brand-new genuinely distinct sculpted silhouettes (Task A1):
01. star_wand     - 星辉魔杖 (Starlight Wand)
02. quill_pen     - 羽毛笔 (Feather Quill)
03. ice_crystal   - 水晶冰棱 (Ice Crystal)
04. cat_paw       - 猫爪软糖 (Cat Paw Gummy)
05. ribbon_bow    - 蝴蝶结 (Ribbon Bow)
06. petal_elf     - 花瓣精灵 (Petal Elf)
07. knight_dagger - 骑士短剑 (Knight Dagger)
08. crescent_star - 新月星空 (Crescent Star)
09. folding_fan   - 东方折扇 (Oriental Folding Fan)
10. mecha_drone   - 机械浮游 (Mecha Drone)
11. ghost_flame   - 幽灵火焰 (Spirit Flame)
12. candy_cream   - 糖果奶油 (Candy Cream)
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

LEGACY_POINTER_STYLES: Tuple[str, ...] = (
    "chibi_bold",
    "flat_clean",
    "tech_sharp",
    "pixel_retro",
    "pastel_bubble",
    "ink_brush",
    "neon_cyber",
    "crystal_gem",
)

NEW_RC15_POINTER_STYLES: Tuple[str, ...] = (
    "star_wand",
    "quill_pen",
    "ice_crystal",
    "cat_paw",
    "ribbon_bow",
    "petal_elf",
    "knight_dagger",
    "crescent_star",
    "folding_fan",
    "mecha_drone",
    "ghost_flame",
    "candy_cream",
)

VALID_POINTER_STYLES: Tuple[str, ...] = LEGACY_POINTER_STYLES + NEW_RC15_POINTER_STYLES

POINTER_CATEGORIES: List[Dict[str, str]] = [
    {"id": "recommended", "name": "推荐", "name_en": "Featured"},
    {"id": "cute",        "name": "可爱", "name_en": "Cute"},
    {"id": "magic",       "name": "魔法", "name_en": "Magic"},
    {"id": "nature",      "name": "自然", "name_en": "Nature"},
    {"id": "fantasy",     "name": "幻想", "name_en": "Fantasy"},
    {"id": "tech",        "name": "科技", "name_en": "Tech"},
    {"id": "minimal",     "name": "极简", "name_en": "Minimal"},
    {"id": "all",         "name": "全部", "name_en": "All"},
]

POINTER_THEME_PRESETS: Dict[str, Dict[str, Any]] = {
    # --- 8 Legacy Presets (100% backward compatible) ---
    "chibi_bold": {
        "name": "可爱粗描边",
        "name_en": "Chibi Bold",
        "description": "圆润粗深色外描边、温暖底色与主题强调色，百搭二次元/萌宠/Q版角色",
        "description_en": "Rounded bold outline with warm fill and accent motif — fits chibi, anime & mascots.",
        "category": "cute",
        "recommended": True,
        "shape": "classic_chibi",
        "material": "matte",
        "motif": "star",
        "pointer_motion": "none",
        "stroke_ratio": 1.0,
        "corner_roundness": 1.0,
    },
    "flat_clean": {
        "name": "简约扁平",
        "name_en": "Flat Clean",
        "description": "纤细利落描边与清爽现代圆角，适合极简插画、头像与日常办公",
        "description_en": "Crisp thin stroke with clean modern corners — great for minimal art & everyday desktop use.",
        "category": "minimal",
        "recommended": False,
        "shape": "classic_flat",
        "material": "matte",
        "motif": "dot",
        "pointer_motion": "none",
        "stroke_ratio": 0.65,
        "corner_roundness": 0.75,
    },
    "tech_sharp": {
        "name": "锐利机甲",
        "name_en": "Tech Sharp",
        "description": "硬朗折角与几何金属高光，适合机甲、科幻、电竞或冷色调角色",
        "description_en": "Sharp angular silhouette with geometric highlights — ideal for sci-fi, mecha & esports themes.",
        "category": "tech",
        "recommended": False,
        "shape": "classic_tech",
        "material": "metallic",
        "motif": "diamond",
        "pointer_motion": "sheen_sweep",
        "stroke_ratio": 0.75,
        "corner_roundness": 0.18,
    },
    "pixel_retro": {
        "name": "复古像素",
        "name_en": "Pixel Retro",
        "description": "阶梯像素化轮廓与硬朗颗粒质感，适合像素风角色与复古游戏同人",
        "description_en": "Crisp stepped pixel-art edges — matches retro games and pixel-art sprites.",
        "category": "minimal",
        "recommended": False,
        "shape": "classic_pixel",
        "material": "pixel",
        "motif": "star",
        "pointer_motion": "none",
        "stroke_ratio": 0.95,
        "corner_roundness": 0.3,
        "pixelate_grid": 26,
    },
    "pastel_bubble": {
        "name": "奶油软糖",
        "name_en": "Pastel Bubble",
        "description": "圆鼓鼓软萌轮廓配奶油柔光高光点，适合少女、甜系、毛绒与萌宠角色",
        "description_en": "Plump marshmallow contour with glossy bubble speculars — soft pastel & cute themes.",
        "category": "cute",
        "recommended": False,
        "shape": "classic_pastel",
        "material": "glossy",
        "motif": "petal",
        "pointer_motion": "none",
        "stroke_ratio": 0.92,
        "corner_roundness": 1.35,
    },
    "ink_brush": {
        "name": "国风墨韵",
        "name_en": "Ink Brush",
        "description": "修长剑锋折角、浓墨外框与宣纸描金细节，适合古风、仙侠、汉服与国漫角色",
        "description_en": "Slender calligraphic blade with ink contour and gilded trim — ideal for traditional ink & xianxia themes.",
        "category": "fantasy",
        "recommended": False,
        "shape": "classic_ink",
        "material": "watercolor",
        "motif": "wheat",
        "pointer_motion": "none",
        "stroke_ratio": 0.85,
        "corner_roundness": 0.35,
    },
    "neon_cyber": {
        "name": "霓虹电光",
        "name_en": "Neon Cyber",
        "description": "深邃暗夜内核搭配双层荧光霓虹描边，适合暗色桌面、赛博与电竞风格",
        "description_en": "Obsidian core with luminous neon rim glow — stands out sharply on both dark and light screens.",
        "category": "tech",
        "recommended": False,
        "shape": "classic_neon",
        "material": "neon_glow",
        "motif": "diamond",
        "pointer_motion": "energy_flow",
        "stroke_ratio": 0.82,
        "corner_roundness": 0.24,
    },
    "crystal_gem": {
        "name": "晶钻魔法",
        "name_en": "Crystal Gem",
        "description": "多面体宝石明暗切面与星芒高光，适合魔法少女、精灵与华丽幻想角色",
        "description_en": "Two-tone faceted crystal bevels with star sparkle — magical girl, fantasy & fairy vibes.",
        "category": "magic",
        "recommended": False,
        "shape": "classic_crystal",
        "material": "crystal",
        "motif": "star",
        "pointer_motion": "gem_glint",
        "stroke_ratio": 0.78,
        "corner_roundness": 0.12,
    },

    # --- 12 Brand-New RC15 Sculpted Silhouettes (Task A1) ---
    "star_wand": {
        "name": "星辉魔杖",
        "name_en": "Starlight Wand",
        "description": "修长魔法杖身配星芒杖头与羽翼饰件，尖端星尖精准定位，魔法少女与魔女主题首选",
        "description_en": "Slender arcane wand with star-burst finial, winged collar, and crisp radiant click tip.",
        "category": "magic",
        "recommended": True,
        "shape": "star_wand",
        "material": "glossy",
        "motif": "star",
        "pointer_motion": "sparkle",
        "stroke_ratio": 0.88,
        "corner_roundness": 0.65,
    },
    "quill_pen": {
        "name": "羽毛笔",
        "name_en": "Feather Quill",
        "description": "斜向华丽羽毛轮廓与锐利墨水笔尖，自带分叉羽片与金色羽轴，书卷与学院风绝配",
        "description_en": "Angled sculpted feather plume with notched vanes, gilded shaft, and razor-accurate fountain nib.",
        "category": "nature",
        "recommended": True,
        "shape": "quill_pen",
        "material": "watercolor",
        "motif": "feather",
        "pointer_motion": "feather_flutter",
        "stroke_ratio": 0.84,
        "corner_roundness": 0.55,
    },
    "ice_crystal": {
        "name": "水晶冰棱",
        "name_en": "Ice Crystal",
        "description": "多面切割修长冰晶棱锥，锐利晶面高光与冰霜副棱，冰雪/冷系/优雅角色专属",
        "description_en": "Multi-faceted elongated frost shard with prismatic ridges, bevel highlights, and twin crystal spurs.",
        "category": "magic",
        "recommended": True,
        "shape": "ice_crystal",
        "material": "crystal",
        "motif": "snowflake",
        "pointer_motion": "gem_glint",
        "stroke_ratio": 0.78,
        "corner_roundness": 0.10,
    },
    "cat_paw": {
        "name": "猫爪软糖",
        "name_en": "Cat Paw Gummy",
        "description": "圆润软糯的立体猫爪轮廓与粉色肉垫，前端方向尖清晰好点，萌宠与甜系人偶必试",
        "description_en": "Plump gummy cat-paw silhouette with glossy jelly toe beans and an unmistakable directional tip.",
        "category": "cute",
        "recommended": True,
        "shape": "cat_paw",
        "material": "glossy",
        "motif": "heart",
        "pointer_motion": "none",
        "stroke_ratio": 0.92,
        "corner_roundness": 1.20,
    },
    "ribbon_bow": {
        "name": "蝴蝶结",
        "name_en": "Ribbon Bow",
        "description": "精致箭尖搭配立体丝绸蝴蝶结与垂落飘带，兼具萌系层次与干脆点击手感",
        "description_en": "Crisp directional tip adorned with a sculpted double-loop silk bow and fluttering ribbon tails.",
        "category": "cute",
        "recommended": True,
        "shape": "ribbon_bow",
        "material": "glossy",
        "motif": "bow",
        "pointer_motion": "ribbon_sway",
        "stroke_ratio": 0.88,
        "corner_roundness": 0.85,
    },
    "petal_elf": {
        "name": "花瓣精灵",
        "name_en": "Petal Elf",
        "description": "层叠花瓣、嫩叶与卷曲藤芽组成的自然方向造型，清新森系与花仙角色百搭",
        "description_en": "Layered botanical petals, leaf blade tip, and curling sprout — airy nature & fairy aesthetic.",
        "category": "nature",
        "recommended": False,
        "shape": "petal_elf",
        "material": "watercolor",
        "motif": "sakura",
        "pointer_motion": "particle_fade",
        "stroke_ratio": 0.84,
        "corner_roundness": 0.78,
    },
    "knight_dagger": {
        "name": "骑士短剑",
        "name_en": "Knight Dagger",
        "description": "凌厉剑尖、中脊剑身、华丽护手与镶嵌宝石剑柄，奇幻冒险与英气角色首选",
        "description_en": "Forged short blade with split metallic fuller, sculpted crossguard, and jeweled pommel.",
        "category": "fantasy",
        "recommended": True,
        "shape": "knight_dagger",
        "material": "metallic",
        "motif": "gem",
        "pointer_motion": "sheen_sweep",
        "stroke_ratio": 0.82,
        "corner_roundness": 0.14,
    },
    "crescent_star": {
        "name": "新月星空",
        "name_en": "Crescent Starlight",
        "description": "流线箭尖衔接着弯月弧光与点点星尘，浪漫星空与夜魔女风格一目了然",
        "description_en": "Sleek starlight pointer nestled inside a sculpted crescent moon arc with twinkling star dust.",
        "category": "magic",
        "recommended": True,
        "shape": "crescent_star",
        "material": "glossy",
        "motif": "moon",
        "pointer_motion": "sparkle",
        "stroke_ratio": 0.84,
        "corner_roundness": 0.55,
    },
    "folding_fan": {
        "name": "东方折扇",
        "name_en": "Oriental Folding Fan",
        "description": "传统折扇扇骨与扇面结合的东方方向造型，配金边流苏，小尺寸下依旧优雅辨识",
        "description_en": "Pleated Eastern folding fan with bamboo ribs, gilded edge trim, and silk tassel.",
        "category": "fantasy",
        "recommended": True,
        "shape": "folding_fan",
        "material": "watercolor",
        "motif": "cloud",
        "pointer_motion": "sheen_sweep",
        "stroke_ratio": 0.82,
        "corner_roundness": 0.30,
    },
    "mecha_drone": {
        "name": "机械浮游",
        "name_en": "Mecha Drone",
        "description": "分段式机甲翼片与中央悬浮六边形能量核心，未来科幻与机械少女绝佳搭档",
        "description_en": "Segmented sci-fi armor plates flanking a floating hexagonal energy core with tactical precision.",
        "category": "tech",
        "recommended": True,
        "shape": "mecha_drone",
        "material": "neon_glow",
        "motif": "star_ring",
        "pointer_motion": "energy_flow",
        "stroke_ratio": 0.80,
        "corner_roundness": 0.12,
    },
    "ghost_flame": {
        "name": "幽灵火焰",
        "name_en": "Spirit Flame",
        "description": "尖端牢牢锁定的流动幽火造型，双层发光火芯与摇曳火尾，灵异/鬼火/暗黑幻想独特气质",
        "description_en": "Flowing dual-core ethereal spirit flame with locked directional tip and curling ember wisps.",
        "category": "fantasy",
        "recommended": False,
        "shape": "ghost_flame",
        "material": "neon_glow",
        "motif": "flame",
        "pointer_motion": "flame_flow",
        "stroke_ratio": 0.84,
        "corner_roundness": 0.70,
    },
    "candy_cream": {
        "name": "糖果奶油",
        "name_en": "Candy Cream",
        "description": "圆润糖果底托配滴落奶油波浪与彩色糖珠，甜美烘焙与日常治愈系风格",
        "description_en": "Sweet confection cone draped in scalloped dripping cream icing, sugar pearl, and pastel sprinkles.",
        "category": "cute",
        "recommended": False,
        "shape": "candy_cream",
        "material": "glossy",
        "motif": "bell",
        "pointer_motion": "sparkle",
        "stroke_ratio": 0.90,
        "corner_roundness": 1.15,
    },
}


def resolve_pointer_spec(
    style_name: str = "chibi_bold",
    motif: Optional[str] = None,
    pointer_config: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Resolve full modular pointer spec (Shape + Material + Motif + Motion) from preset + optional overrides."""
    st = style_name if style_name in POINTER_THEME_PRESETS else "chibi_bold"
    base = dict(POINTER_THEME_PRESETS[st])
    cfg = pointer_config if isinstance(pointer_config, dict) else {}
    resolved = {
        "style_name": st,
        "shape": str(cfg.get("shape") or base["shape"]),
        "material": str(cfg.get("material") or base["material"]),
        "motif": str(cfg.get("motif") if cfg.get("motif") is not None else (motif if motif is not None else base["motif"])),
        "pointer_motion": str(cfg.get("pointer_motion") or base.get("pointer_motion", "none")),
        "stroke_ratio": float(cfg.get("stroke_ratio") or base.get("stroke_ratio", 0.88)),
        "corner_roundness": float(cfg.get("corner_roundness") or base.get("corner_roundness", 0.7)),
        "pixelate_grid": int(cfg.get("pixelate_grid") or base.get("pixelate_grid", 0)),
    }
    return resolved


def build_pointer_styles_catalog(ratio_presets: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Return full enriched catalog for `/api/meta` and `data/presets/pointer_styles.json`."""
    from .motifs import MOTIF_LABELS
    from .materials import MATERIAL_LABELS
    from .effects import POINTER_MOTION_LABELS

    return {
        "styles": POINTER_THEME_PRESETS,
        "categories": POINTER_CATEGORIES,
        "motifs": {k: {"name": v[0], "name_en": v[1]} for k, v in MOTIF_LABELS.items()},
        "materials": {k: {"name": v[0], "name_en": v[1]} for k, v in MATERIAL_LABELS.items()},
        "pointer_motions": {k: {"name": v[0], "name_en": v[1]} for k, v in POINTER_MOTION_LABELS.items()},
        "ratio_presets": ratio_presets or {
            "A": {"label": "迷你指针 · 最大角色", "pointer_px_256": 48, "chibi_max_h_256": 228, "chibi_anchor_256": [128, 248]},
            "B": {"label": "小指针 · 更大角色", "pointer_px_256": 80, "chibi_max_h_256": 206, "chibi_anchor_256": [146, 244]},
            "C": {"label": "标准指针 · 大角色（推荐）", "pointer_px_256": 112, "chibi_max_h_256": 182, "chibi_anchor_256": [164, 244]},
            "D": {"label": "加大指针 · 中角色", "pointer_px_256": 136, "chibi_max_h_256": 154, "chibi_anchor_256": [180, 248]},
            "E": {"label": "特大指针 · 小角色", "pointer_px_256": 164, "chibi_max_h_256": 126, "chibi_anchor_256": [196, 250]},
        },
    }
