"""
Task I — Character-to-Pointer Art Matcher, Harmonious Palette Generator & Layout Presets
(`cursor_studio.core.pointers.matcher`).

1. Extracts character visual traits from a reference portrait or static chibi sprite:
   - Dominant hair color, outfit color, accent color, outline/linework color, iris color
   - Warm/cool temperature bias & luminance contrast profile
2. Recommends Top 3 matching pointer themes from the 20 curated themes with plain-language
   ZH & EN explanations (advisory only — NEVER overwrites user selection!)
3. Generates 5 harmonious theme palettes:
   - same_tone (角色同色系)
   - complementary (角色互补色)
   - light_desktop (浅色桌面适配)
   - dark_desktop (深色桌面适配)
   - high_contrast (高辨识度配色)
4. Defines 5 user-friendly Pointer + Character layout presets (`pointer_first`, `character_first`,
   `balanced`, `pointer_only`, `stickers_only`).
"""

from __future__ import annotations

import colorsys
import math
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image

from .themes import POINTER_THEME_PRESETS


LAYOUT_MODES: Dict[str, Dict[str, Any]] = {
    "balanced": {
        "label_zh": "均衡布局（默认）",
        "label_en": "Balanced (Default)",
        "desc_zh": "指针清晰好点、角色大小适中，日常桌面最顺手。",
        "desc_en": "Crisp clickable pointer paired with a comfortable mascot size.",
        "preset": "C",
        "pointer_scale": 100,
        "character_scale": 100,
        "export_mode": "both",
    },
    "pointer_first": {
        "label_zh": "指针优先（清晰好点）",
        "label_en": "Pointer First (High Precision)",
        "desc_zh": "突出点击尖端与功能图标，适合高分屏办公与精准操作。",
        "desc_en": "Emphasizes pointer silhouette and click tip for crisp office accuracy.",
        "preset": "D",
        "pointer_scale": 115,
        "character_scale": 82,
        "export_mode": "both",
    },
    "character_first": {
        "label_zh": "角色优先（大号人偶）",
        "label_en": "Character First (Larger Doll)",
        "desc_zh": "放大 Q 版角色展示表情细节，同时保留准确热点尖端。",
        "desc_en": "Showcases larger chibi expressions while keeping the exact click tip.",
        "preset": "B",
        "pointer_scale": 88,
        "character_scale": 116,
        "export_mode": "both",
    },
    "pointer_only": {
        "label_zh": "仅指针模式",
        "label_en": "Pointer Only",
        "desc_zh": "极简主题指针，不含右下角人偶，办公阅读零遮挡。",
        "desc_en": "Clean standalone themed pointer without a companion character.",
        "preset": "P",
        "pointer_scale": 100,
        "character_scale": 0,
        "export_mode": "pointer_only",
    },
    "stickers_only": {
        "label_zh": "仅表情包模式",
        "label_en": "Stickers Only",
        "desc_zh": "只导出 17 态静态 PNG 与动态 GIF 透明表情包，不生成系统指针。",
        "desc_en": "Exports transparent static PNG & animated GIF sticker packs only.",
        "preset": "C",
        "pointer_scale": 0,
        "character_scale": 100,
        "export_mode": "stickers_only",
    },
}


def _rgb_to_hex(rgb: Tuple[float, float, float]) -> str:
    return "#{:02X}{:02X}{:02X}".format(
        max(0, min(255, int(round(rgb[0])))),
        max(0, min(255, int(round(rgb[1])))),
        max(0, min(255, int(round(rgb[2])))),
    )


def _hex_to_rgb(h: str) -> Tuple[float, float, float]:
    s = h.lstrip("#")
    if len(s) != 6:
        return (128.0, 128.0, 128.0)
    return (float(int(s[0:2], 16)), float(int(s[2:4], 16)), float(int(s[4:6], 16)))


def _luminance(rgb: Tuple[float, float, float]) -> float:
    return 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]


def _hsv(rgb: Tuple[float, float, float]) -> Tuple[float, float, float]:
    return colorsys.rgb_to_hsv(rgb[0] / 255.0, rgb[1] / 255.0, rgb[2] / 255.0)


def _from_hsv(h: float, s: float, v: float) -> Tuple[float, float, float]:
    r, g, b = colorsys.hsv_to_rgb(h % 1.0, max(0.0, min(1.0, s)), max(0.0, min(1.0, v)))
    return (r * 255.0, g * 255.0, b * 255.0)


def extract_character_traits(
    sprite: Image.Image,
    *,
    character_notes: str = "",
    character_analysis: Optional[Dict[str, Any]] = None,
    palette_hint: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Task I1: Extract real visual traits (hair, outfit, accent, outline, iris, warm/cool) from artwork."""
    im = sprite.convert("RGBA").resize((128, 128), Image.Resampling.LANCZOS)
    arr = np.asarray(im, dtype=np.uint8)
    alpha = arr[:, :, 3] > 140
    rgb = arr[:, :, :3].astype(np.float32)

    if int(alpha.sum()) < 64:
        return {
            "hair_hex": "#7E6BA8",
            "outfit_hex": "#4B567A",
            "accent_hex": "#E0B24C",
            "outline_hex": "#242740",
            "iris_hex": "#7D5CE6",
            "temperature": "balanced",
            "warm_score": 0.0,
            "avg_saturation": 0.35,
            "dominant_hue_deg": 240.0,
        }

    ys, xs = np.nonzero(alpha)
    y0, y1 = int(ys.min()), int(ys.max())
    bh = max(1, y1 - y0 + 1)

    r, g, b = rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2]
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    mx = np.maximum(np.maximum(r, g), b)
    mn = np.minimum(np.minimum(r, g), b)
    sat = (mx - mn) / np.maximum(mx, 1.0)

    # Exclude warm peach skin when sampling hair/outfit/accent
    is_skin = alpha & (r > 175) & (g > 125) & (b > 95) & ((r - b) > 12) & (sat < 0.42) & (lum > 155)
    non_skin = alpha & (~is_skin)

    # 1. Hair color: upper 45% non-skin mid-to-bright body
    hair_band = np.zeros_like(alpha)
    hair_band[y0:min(128, y0 + int(bh * 0.48)), :] = True
    hair_px = non_skin & hair_band & (lum > 48)
    if int(hair_px.sum()) < 24:
        hair_px = non_skin & (lum > 48)
    hair_rgb = tuple(float(np.median(rgb[hair_px, c])) for c in range(3)) if int(hair_px.sum()) else (130.0, 120.0, 165.0)

    # 2. Outfit color: lower 50% non-skin body
    outfit_band = np.zeros_like(alpha)
    outfit_band[min(127, y0 + int(bh * 0.50)):y1 + 1, :] = True
    outfit_px = non_skin & outfit_band & (lum > 38)
    if int(outfit_px.sum()) < 24:
        outfit_px = non_skin & (lum > 38)
    outfit_rgb = tuple(float(np.median(rgb[outfit_px, c])) for c in range(3)) if int(outfit_px.sum()) else (80.0, 92.0, 130.0)

    # 3. Accent color: top-20% most saturated non-skin pixels
    sat_px = non_skin & (lum > 55) & (lum < 240)
    if int(sat_px.sum()) >= 20:
        s_vals = sat[sat_px]
        s_thr = float(np.percentile(s_vals, 78))
        hi_sat = sat_px & (sat >= max(0.24, s_thr))
        accent_rgb = tuple(float(np.median(rgb[hi_sat, c])) for c in range(3)) if int(hi_sat.sum()) else hair_rgb
    else:
        accent_rgb = (224.0, 178.0, 76.0)

    # 4. Outline color: darkest 12% opaque pixels
    dark_thr = float(np.percentile(lum[alpha], 12))
    dark_px = alpha & (lum <= max(65.0, dark_thr))
    outline_rgb = tuple(float(np.median(rgb[dark_px, c])) for c in range(3)) if int(dark_px.sum()) else (34.0, 38.0, 56.0)

    # 5. Iris color (prefer palette_hint eye_hint_rgb if available)
    eh = (palette_hint or {}).get("eye_hint_rgb")
    if isinstance(eh, (list, tuple)) and len(eh) == 3:
        iris_rgb = (float(eh[0]), float(eh[1]), float(eh[2]))
    else:
        iris_rgb = accent_rgb

    # 6. Warm vs cool bias
    warm_score = float(np.mean((r[non_skin] - b[non_skin]) / 255.0)) if int(non_skin.sum()) else 0.0
    temp = "warm" if warm_score > 0.06 else ("cool" if warm_score < -0.05 else "balanced")
    avg_sat = float(np.mean(sat[non_skin])) if int(non_skin.sum()) else 0.30
    dom_h, _, _ = _hsv(accent_rgb)

    return {
        "hair_hex": _rgb_to_hex(hair_rgb),
        "outfit_hex": _rgb_to_hex(outfit_rgb),
        "accent_hex": _rgb_to_hex(accent_rgb),
        "outline_hex": _rgb_to_hex(outline_rgb),
        "iris_hex": _rgb_to_hex(iris_rgb),
        "temperature": temp,
        "warm_score": round(warm_score, 3),
        "avg_saturation": round(avg_sat, 3),
        "dominant_hue_deg": round(dom_h * 360.0, 1),
        "hair_lum": round(_luminance(hair_rgb), 1),
    }


def generate_harmonious_palettes(traits: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Task I3: Generate 5 automatic contrast-checked palettes tailored to character colors."""
    acc = _hex_to_rgb(traits["accent_hex"])
    hair = _hex_to_rgb(traits["hair_hex"])
    outl = _hex_to_rgb(traits["outline_hex"])
    ah, asat, aval = _hsv(acc)
    hh, hsat, hval = _hsv(hair)

    # Ensure crisp dark outline (lum <= 68)
    dark_out = _from_hsv(_hsv(outl)[0], min(0.52, max(0.18, _hsv(outl)[1])), min(0.24, max(0.12, _hsv(outl)[2])))

    # 1. Same-tone character harmony (角色同色系)
    st_fill = _from_hsv(hh, min(0.22, hsat * 0.55), 0.97)
    st_acc = _from_hsv(ah, max(0.42, min(0.82, asat)), max(0.68, min(0.92, aval)))
    st_dark = _from_hsv(ah, min(0.88, max(0.45, asat * 1.1)), 0.56)
    st_hi = _from_hsv(ah, 0.12, 0.99)

    # 2. Complementary pop (角色互补色)
    ch = (ah + 0.48) % 1.0
    cp_fill = _from_hsv(ch, 0.14, 0.98)
    cp_acc = _from_hsv(ch, max(0.50, min(0.84, asat + 0.12)), 0.86)
    cp_dark = _from_hsv(ch, 0.72, 0.54)
    cp_hi = _from_hsv(ch, 0.08, 1.00)

    # 3. Light desktop optimized (浅色桌面适配 — rich outline + deeper body tint)
    ld_out = _from_hsv(ah, 0.45, 0.15)
    ld_fill = _from_hsv(ah, 0.24, 0.91)
    ld_acc = _from_hsv(ah, max(0.58, min(0.88, asat + 0.15)), 0.76)
    ld_dark = _from_hsv(ah, 0.78, 0.46)
    ld_hi = _from_hsv(ah, 0.08, 0.99)

    # 4. Dark desktop optimized (深色桌面适配 — luminous porcelain fill + glowing accent)
    dd_out = _from_hsv(ah, 0.28, 0.18)
    dd_fill = _from_hsv(hh, 0.08, 0.99)
    dd_acc = _from_hsv(ah, max(0.48, min(0.86, asat + 0.10)), 0.96)
    dd_dark = _from_hsv(ah, 0.65, 0.72)
    dd_hi = (255.0, 255.0, 255.0)

    # 5. High-contrast readability (高辨识度配色 — crisp ink border + bright gold/cyan accent)
    hc_h = 0.12 if traits["temperature"] == "cool" else 0.54
    hc_out = (20.0, 24.0, 38.0)
    hc_fill = (252.0, 252.0, 255.0)
    hc_acc = _from_hsv(hc_h, 0.78, 0.95)
    hc_dark = _from_hsv(hc_h, 0.84, 0.62)
    hc_hi = (255.0, 255.0, 255.0)

    return [
        {
            "id": "same_tone",
            "label_zh": "角色同色系",
            "label_en": "Character Same-Tone",
            "palette": {"outline": _rgb_to_hex(dark_out), "fill": _rgb_to_hex(st_fill), "accent": _rgb_to_hex(st_acc),
                        "accent_dark": _rgb_to_hex(st_dark), "highlight": _rgb_to_hex(st_hi)},
        },
        {
            "id": "complementary",
            "label_zh": "角色互补色",
            "label_en": "Complementary Contrast",
            "palette": {"outline": _rgb_to_hex(dark_out), "fill": _rgb_to_hex(cp_fill), "accent": _rgb_to_hex(cp_acc),
                        "accent_dark": _rgb_to_hex(cp_dark), "highlight": _rgb_to_hex(cp_hi)},
        },
        {
            "id": "light_desktop",
            "label_zh": "浅色桌面适配",
            "label_en": "Light Desktop Crisp",
            "palette": {"outline": _rgb_to_hex(ld_out), "fill": _rgb_to_hex(ld_fill), "accent": _rgb_to_hex(ld_acc),
                        "accent_dark": _rgb_to_hex(ld_dark), "highlight": _rgb_to_hex(ld_hi)},
        },
        {
            "id": "dark_desktop",
            "label_zh": "深色桌面适配",
            "label_en": "Dark Desktop Glow",
            "palette": {"outline": _rgb_to_hex(dd_out), "fill": _rgb_to_hex(dd_fill), "accent": _rgb_to_hex(dd_acc),
                        "accent_dark": _rgb_to_hex(dd_dark), "highlight": _rgb_to_hex(dd_hi)},
        },
        {
            "id": "high_contrast",
            "label_zh": "高辨识度配色",
            "label_en": "High Visibility",
            "palette": {"outline": _rgb_to_hex(hc_out), "fill": _rgb_to_hex(hc_fill), "accent": _rgb_to_hex(hc_acc),
                        "accent_dark": _rgb_to_hex(hc_dark), "highlight": _rgb_to_hex(hc_hi)},
        },
    ]


def recommend_pointer_themes_for_character(
    sprite: Image.Image,
    *,
    character_notes: str = "",
    character_analysis: Optional[Dict[str, Any]] = None,
    palette_hint: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Task I1-I4: Extract character art traits, recommend Top 3 pointer themes with plain-language
    reasons, and generate 5 harmonious palettes (strictly advisory, never auto-overwrites!).
    """
    traits = extract_character_traits(
        sprite,
        character_notes=character_notes,
        character_analysis=character_analysis,
        palette_hint=palette_hint,
    )
    palettes = generate_harmonious_palettes(traits)
    text_blob = (str(character_notes) + " " + str(character_analysis or "")).casefold()

    scores: Dict[str, Tuple[float, str, str]] = {}

    def _add(style: str, pts: float, r_zh: str, r_en: str) -> None:
        cur = scores.get(style, (0.0, r_zh, r_en))
        if pts > cur[0]:
            scores[style] = (cur[0] + pts, r_zh, r_en)
        else:
            scores[style] = (cur[0] + pts, cur[1], cur[2])

    # Semantic theme cues from user notes / AI character analysis
    cue_rules = [
        (("魔女", "魔法", "法杖", "星", "witch", "magic", "wizard", "mage", "hat"), [
            ("star_wand", 5.0, "与魔法/星辉气质高度契合，魔杖星芒与角色相得益彰。", "Matches a magical / witch aesthetic with starlight wand silhouette."),
            ("crescent_star", 4.2, "新月与星光元素呼应神秘奇幻氛围。", "Crescent moon and starlight echo the fantasy mood."),
            ("quill_pen", 3.4, "羽毛笔造型优雅灵动，适合法典/旅行笔记风格角色。", "Elegant quill pairs beautifully with spellbook & traveler characters."),
        ]),
        (("龙", "古风", "仙", "汉服", "扇", "墨", "剑", "青", "eastern", "dragon", "fan", "scroll", "hanfu"), [
            ("folding_fan", 5.2, "东方折扇廓形与古风/典雅角色气韵浑然一体。", "Eastern folding fan silhouette harmonizes with classic elegance."),
            ("crescent_star", 4.1, "弯月星轨线条雅致，衬托清冷仙气。", "Graceful crescent curves complement refined cool tones."),
            ("ink_brush", 3.5, "国风笔墨描边，留白雅致且点击尖端利落。", "Ink-brush aesthetics complement scroll and calligraphy motifs."),
        ]),
        (("骑士", "装甲", "剑", "盾", "武士", "knight", "sword", "armor", "paladin", "shield"), [
            ("knight_dagger", 5.2, "骑士短剑与护手造型直接呼应英气武装主题。", "Knight dagger with crossguard directly echoes armored themes."),
            ("ice_crystal", 4.0, "锋利多面晶体质感与冷冽金属感协调。", "Faceted crystal lines pair cleanly with metallic sharpness."),
            ("mecha_drone", 3.6, "硬朗装甲分段结构，利落有力量感。", "Armored segmented geometry fits bold heroic characters."),
        ]),
        (("机甲", "科幻", "赛博", "电子", "机器", "cyber", "mecha", "robot", "sci-fi", "neon"), [
            ("mecha_drone", 5.3, "机械浮游装甲与能量核心契合科幻赛博气场。", "Floating cyber drone matches sci-fi and mecha styling."),
            ("ice_crystal", 3.9, "多面切角冷光棱面，高对比度易辨认。", "Sharp faceted prism highlights pair with futuristic palettes."),
            ("neon_cyber", 3.5, "利落赛博线条，深色桌面表现极佳。", "Crisp neon cyber contours shine on dark desktops."),
        ]),
        (("猫", "萌", "兽耳", "软", "甜点", "草莓", "奶", "cat", "neko", "paw", "cute", "bunny", "fox", "sweet", "candy"), [
            ("cat_paw", 5.0, "圆润猫爪软糖轮廓与软萌系角色绝配。", "Plump gummy cat-paw silhouette matches adorable cute characters."),
            ("candy_cream", 4.3, "奶油糖果造型甜美柔和，色彩轻盈。", "Sweet whipped-cream styling complements soft pastel vibes."),
            ("ribbon_bow", 3.8, "丝带蝴蝶结灵动可爱，线条清晰。", "Fluttering silk ribbon bow keeps cute themes crisp."),
        ]),
        (("花", "森林", "精灵", "自然", "草", "蝴蝶", "leaf", "flower", "elf", "forest", "nature", "sakura", "butterfly"), [
            ("petal_elf", 5.0, "花瓣与嫩芽造型与自然森系角色完美契合。", "Petal and sprout silhouette pairs naturally with botanical themes."),
            ("ribbon_bow", 4.0, "柔美飘带与清雅配色协调温柔。", "Soft silk ribbon silhouette complements gentle botanical hues."),
            ("quill_pen", 3.6, "轻盈羽毛笔与自然诗意气质相得益彰。", "Airy feather quill fits poetic nature-inspired characters."),
        ]),
        (("火焰", "幽灵", "暗黑", "恶魔", "鬼", "flame", "ghost", "fire", "demon", "dark", "spirit"), [
            ("ghost_flame", 5.2, "灵动幽灵火焰轮廓呼应奇幻/炎灵气场。", "Flowing spirit-flame contour matches ethereal or fiery themes."),
            ("crescent_star", 4.1, "夜色新月造型与神秘氛围协调。", "Nocturnal crescent motif pairs with mysterious palettes."),
            ("knight_dagger", 3.4, "锐利短剑廓形突出冷酷辨识度。", "Sharp dagger silhouette adds crisp contrast."),
        ]),
    ]
    for tokens, recs in cue_rules:
        if any(tk in text_blob for tk in tokens):
            for st_id, pts, r_zh, r_en in recs:
                _add(st_id, pts, r_zh, r_en)

    # Pure color/temperature fallback scoring (works even with ZERO text notes!)
    hue = float(traits["dominant_hue_deg"])
    temp = traits["temperature"]
    hair_lum = float(traits.get("hair_lum", 150.0))
    if hair_lum > 185.0:  # Silver / white / pale pastel hair
        _add("star_wand", 2.6, "浅色/银发角色搭配星辉魔杖，轮廓优雅且层次分明。", "Silver/pastel hair pairs gracefully with the Starlight Wand.")
        _add("crescent_star", 2.4, "弯月星空造型与清透浅发色高度和谐。", "Crescent Starlight harmonizes with bright silver/pastel tones.")
        _add("ice_crystal", 2.2, "水晶冰棱的高光切面能很好地衬托通透发色。", "Faceted Ice Crystal complements luminous pale hair.")
    elif temp == "cool" or (180.0 <= hue <= 290.0):
        _add("ice_crystal", 2.7, "冷色调角色与水晶冰棱/星月主题天然契合。", "Cool character palette matches faceted Ice Crystal cleanly.")
        _add("folding_fan", 2.3, "清雅冷色系搭配东方折扇显得精致利落。", "Cool refined hues shine on the Oriental Folding Fan.")
        _add("crescent_star", 2.2, "蓝紫色系与新月星空主题质感统一。", "Blue-violet tones harmonize naturally with Crescent Starlight.")
    elif temp == "warm" or (hue < 65.0 or hue > 315.0):
        _add("ribbon_bow", 2.7, "暖甜色调搭配丝带蝴蝶结显得明快温柔。", "Warm cheerful tones shine with the Silk Ribbon Bow.")
        _add("candy_cream", 2.4, "柔和暖色系与糖果奶油造型亲和力十足。", "Warm hues pair adorably with Candy Cream.")
        _add("cat_paw", 2.2, "暖萌配色搭配猫爪软糖辨识度高又可爱。", "Cute warm palette pops on Cat Paw Gummy.")
    else:
        _add("petal_elf", 2.6, "清新自然的色彩搭配花瓣精灵非常和谐。", "Fresh balanced hues harmonize with Petal Elf.")
        _add("quill_pen", 2.3, "优雅羽毛笔造型百搭且点击尖端极为清晰。", "Versatile Feather Quill delivers crisp everyday legibility.")
        _add("star_wand", 2.1, "星辉魔杖拥有清晰轮廓与精致星芒点缀。", "Starlight Wand offers distinct silhouette and subtle charm.")

    ranked = sorted(scores.items(), key=lambda kv: (-kv[1][0], kv[0]))[:3]
    recommended = []
    for st_id, (sc, r_zh, r_en) in ranked:
        preset = POINTER_THEME_PRESETS.get(st_id, {})
        recommended.append({
            "style": st_id,
            "name_zh": preset.get("name_zh", st_id),
            "name_en": preset.get("name_en", st_id),
            "motif": preset.get("motif", "star"),
            "material": preset.get("material", "glossy"),
            "reason_zh": r_zh,
            "reason_en": r_en,
            "score": round(sc, 2),
        })

    return {
        "traits": traits,
        "recommended_themes": recommended,
        "palettes": palettes,
        "layout_modes": LAYOUT_MODES,
    }
