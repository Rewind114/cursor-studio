"""
Platform-agnostic bilingual (ZH + EN) AI Prompt Engine for Cursor Studio.
Generates self-contained task cards for:
  1. Character visual analysis (structured JSON extraction by any multimodal AI)
  2. Stage 1 style pilot (2x1 sheet: #01 Normal + #04 Busy)
  3. Stage 2 static 3x2 sprite sheets (sheet1: 01-06, sheet2: 07-12, sheet3: 13-17 + blink)
  4. Single-state targeted rework (incorporating local QA issue diagnostics & user feedback)
  5. Stage 3 enhanced action B-frame generation (mid-cycle swap frames for vivid 24-frame animation)
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional

from cursor_studio.schema import ProjectManifest

VALID_STYLES = ("chibi_bold", "flat_clean", "tech_sharp", "pixel_retro")
VALID_MOTIFS = ("star", "wheat", "paw", "petal", "diamond", "dot")


@dataclass
class TaskCard:
    card_id: str
    kind: str  # "character_analysis" | "pilot" | "static_sheet" | "single_rework" | "bframe"
    title_zh: str
    title_en: str
    recommended_aspect: str
    attachments: List[str]
    prompt_zh: str
    prompt_en: str
    expected_output_hint: str
    state_key: str = ""
    extra: Dict[str, Any] = field(default_factory=dict)

    def to_markdown(self) -> str:
        att_txt = ", ".join(f"`{a}`" for a in self.attachments) if self.attachments else "（无需附带参考图）"
        return (
            f"# {self.title_zh} / {self.title_en}\n\n"
            f"- **任务卡 ID**：`{self.card_id}`\n"
            f"- **建议画幅/输出**：`{self.recommended_aspect}` → `{self.expected_output_hint}`\n"
            f"- **建议上传给 AI 的参考图**：{att_txt}\n\n"
            f"## 中文提示词（可直接复制发送给任意 AI）\n"
            f"```text\n{self.prompt_zh}\n```\n\n"
            f"## English Prompt (Copy & Paste to Any AI)\n"
            f"```text\n{self.prompt_en}\n```\n"
        )

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["markdown"] = self.to_markdown()
        return d


def _state_by_ref(manifest: ProjectManifest, state_ref: str) -> Dict[str, Any]:
    ref = str(state_ref).strip().lower()
    for st in manifest.states:
        if str(st["id"]) == ref or str(st["key"]).lower() == ref or str(st["cn"]).lower() == ref:
            return st
    raise ValueError(f"Unknown state reference '{state_ref}'. Use 1..17 or state key (e.g. Normal, Busy, Unavailable).")


def build_character_analysis_card(manifest: ProjectManifest) -> TaskCard:
    """Task Card 0: Ask ANY multimodal AI to analyze source_ref and output validated design JSON."""
    state_keys_list_zh = ", ".join(f"{st['id']:02d}:{st['key']}({st['cn']})" for st in manifest.states)
    state_keys_list_en = ", ".join(f"{st['id']:02d}:{st['key']}({st['en']})" for st in manifest.states)
    schema_example_zh = json.dumps(
        {
            "character_summary": "橘白配色星狐吉祥物，尖耳、蓝色大眼、蓝绿胸甲与星芒饰品",
            "character_notes": "保持橘黄耳尖、白色脸颊、深蓝粗描边与蓝宝石色大眼，Q版二头身半身像风格",
            "recommended_pointer_style": "chibi_bold",
            "recommended_motif": "star",
            "palette": {
                "outline": "#1D2038",
                "fill": "#FAF2D6",
                "accent": "#E0B24C",
                "accent_dark": "#C48E2E",
                "highlight": "#FFFBF0",
                "chroma_bg": "#00FF00",
                "eye_hint_rgb": [45, 115, 210],
            },
            "state_pose_overrides": {
                "Normal": "relaxed cheerful smile holding a tiny glowing star charm",
                "Busy": "dizzy swirling eyes with tiny floating sweat drop, clutching forehead",
            },
        },
        ensure_ascii=False,
        indent=2,
    )
    schema_example_en = json.dumps(
        {
            "character_summary": "Orange-and-white star fox mascot with pointed ears, big sapphire eyes, teal chest trim, and star ornament",
            "character_notes": "Keep orange ear tips, white cheeks, thick dark-navy outlines, and bright sapphire eyes in cohesive 1:1 chibi bust style",
            "recommended_pointer_style": "chibi_bold",
            "recommended_motif": "star",
            "palette": {
                "outline": "#1D2038",
                "fill": "#FAF2D6",
                "accent": "#E0B24C",
                "accent_dark": "#C48E2E",
                "highlight": "#FFFBF0",
                "chroma_bg": "#00FF00",
                "eye_hint_rgb": [45, 115, 210],
            },
            "state_pose_overrides": {
                "Normal": "relaxed cheerful smile holding a tiny glowing star charm",
                "Busy": "dizzy swirling eyes with tiny floating sweat drop, clutching forehead",
            },
        },
        ensure_ascii=False,
        indent=2,
    )

    prompt_zh = f"""请仔细观察我上传的角色/头像参考图，为它定制一套 17 态 Q 版个性鼠标与表情包视觉设定方案。

要求：
1. 仅输出**合法的纯 JSON 对象**（可用 ```json 代码块包裹，但不要修改字段名或添加注释）。
2. `recommended_pointer_style` 必须从以下 4 项选一：{', '.join(VALID_STYLES)}。
3. `recommended_motif` 必须从以下 6 项选一：{', '.join(VALID_MOTIFS)}。
4. `palette.chroma_bg` 必须避开角色自身主色，仅允许从 `#FF00FF`（品红）、`#00FF00`（纯绿）、`#00FFFF`（纯青）中选一。
5. `palette` 颜色必须为标准 `#RRGGBB` 十六进制；`eye_hint_rgb` 为 `[R, G, B]` 0-255 整数数组，代表角色瞳孔主色。
6. `state_pose_overrides` 可选，仅填写你希望结合角色特色定制的动作（合法状态键：{state_keys_list_zh}）。

请严格按以下 JSON 结构输出：
{schema_example_zh}"""

    prompt_en = f"""Analyze the attached character/avatar reference image and design a cohesive 17-state chibi cursor & sticker art plan.

REQUIREMENTS:
1. Output ONLY a **valid JSON object** (you may wrap it in a ```json code block, no comments or trailing commas).
2. `recommended_pointer_style` MUST be one of: {', '.join(VALID_STYLES)}.
3. `recommended_motif` MUST be one of: {', '.join(VALID_MOTIFS)}.
4. `palette.chroma_bg` MUST avoid the character's main colors and MUST be one of `#FF00FF`, `#00FF00`, or `#00FFFF`.
5. All hex colors MUST be valid `#RRGGBB`; `eye_hint_rgb` MUST be an `[R, G, B]` integer array (0-255) matching the iris color.
6. `state_pose_overrides` is optional; keys MUST come from the 17 standard states ({state_keys_list_en}).

Strictly follow this JSON schema:
{schema_example_en}"""

    attachments = [manifest.source_image] if manifest.source_image else []
    return TaskCard(
        card_id="analysis",
        kind="character_analysis",
        title_zh="Stage 0 · 角色视觉分析与设计方案 JSON 任务卡",
        title_en="Stage 0 · Character Visual Analysis JSON Card",
        recommended_aspect="JSON",
        attachments=attachments,
        prompt_zh=prompt_zh,
        prompt_en=prompt_en,
        expected_output_hint="粘贴外部 AI 返回的 JSON 到工作台「导入视觉分析 JSON」",
    )


def build_pilot_card(manifest: ProjectManifest) -> TaskCard:
    """Task Card 1: Stage 1 style pilot 2x1 sheet (#01 Normal + #04 Busy)."""
    pal = manifest.palette
    bg = pal.get("chroma_bg", "#FF00FF")
    outline = pal.get("outline", "#1D2038")
    st1 = manifest.states[0]
    st4 = manifest.states[3]
    notes = manifest.character_notes or "严格保持与参考图一致的角色发型、配饰、配色与面部神态。"
    notes_en = manifest.character_notes or "Keep character identity, colors, accessories, and facial features 100% faithful to the reference image."

    prompt_zh = f"""请根据我上传的角色参考图，生成一张高清 **2×1 横版（2:1 宽屏，左 1 右 1 共 2 个形态）** Q 版半身像风格试水图，用于确认鼠标表情包的统一画风。

核心构图与抠图规范（务必严格遵守）：
- 背景：整张画布必须为**完全纯平、均匀、无渐变**的纯色 `{bg}`。严禁任何渐变、网格线、边框、文字标注、鼠标箭头或投影。
- 画风：精致赛璐璐厚涂/Q版二头身半身像（胸部/腰部圆润收口），统一粗细闭合的 `{outline}` 深色外描边，左右两个角色头身比例完全一致，中间留足 `{bg}` 空白，互不粘连。
- 角色还原：{notes}

从左到右 2 个试水动作：
1. 【左侧 — #{st1['id']:02d} {st1['cn']} ({st1['key']})】：{st1['pose_prompt']}。
2. 【右侧 — #{st4['id']:02d} {st4['cn']} ({st4['key']})】：{st4['pose_prompt']}。"""

    prompt_en = f"""Generate a crisp high-resolution **2x1 landscape (2:1 aspect ratio, 2 columns x 1 row, 2 distinct poses)** chibi character style-pilot sprite sheet based on the attached reference image.

CRITICAL REQUIREMENTS:
- Background: Completely SOLID, FLAT, UNIFORM `{bg}` across the entire canvas. ZERO gradients, ZERO grid lines, ZERO frames, ZERO text/labels, ZERO cursor arrows, ZERO drop shadows.
- Art Style: Polished anime/chibi upper-body bust illustration (approx. 1:1 head-to-torso ratio, tidy rounded bottom edge around waist/lap), thick uniform closed `{outline}` outer outline, crisp cel-shading, consistent head size across both cells, generous empty `{bg}` margin between the two characters.
- Character Fidelity: {notes_en}

THE 2 PILOT POSES (left-to-right):
1. [Left — #{st1['id']:02d} {st1['cn']} / {st1['en']}]: {st1['pose_prompt']}.
2. [Right — #{st4['id']:02d} {st4['cn']} / {st4['en']}]: {st4['pose_prompt']}."""

    attachments = [manifest.source_image] if manifest.source_image else []
    return TaskCard(
        card_id="pilot",
        kind="pilot",
        title_zh="Stage 1 · 2×1 风格试水锚点任务卡",
        title_en="Stage 1 · 2x1 Style Pilot Anchor Card",
        recommended_aspect="2:1 (2x1)",
        attachments=attachments,
        prompt_zh=prompt_zh,
        prompt_en=prompt_en,
        expected_output_hint="pilot/pilot_sheet.png",
    )


def build_static_sheet_cards(manifest: ProjectManifest) -> Dict[str, TaskCard]:
    """Task Cards 2-4: Three 3x2 static sprite sheets covering all 17 states + blink reference."""
    pal = manifest.palette
    bg = pal.get("chroma_bg", "#FF00FF")
    outline = pal.get("outline", "#1D2038")
    notes = manifest.character_notes or "严格复刻参考图与试水锚点图的画风、描边粗细、头身比例与配色。"
    notes_en = manifest.character_notes or "Match the exact character design, lineweight, shading, bust proportions, and colors of the reference & style anchor image."

    attachments: List[str] = []
    if manifest.source_image:
        attachments.append(manifest.source_image)
    if manifest.style_anchor:
        attachments.append(manifest.style_anchor)
    else:
        attachments.append("pilot/style_anchor.png")

    batches = [
        ("sheet1", manifest.states[0:6], "形态 01–06", "Poses 01-06"),
        ("sheet2", manifest.states[6:12], "形态 07–12", "Poses 07-12"),
        ("sheet3", manifest.states[12:17], "形态 13–17 + #01 眨眼帧", "Poses 13-17 + Blink of #01"),
    ]
    slots_zh = ["第1行第1列", "第1行第2列", "第1行第3列", "第2行第1列", "第2行第2列", "第2行第3列"]
    slots_en = ["Row 1, Col 1", "Row 1, Col 2", "Row 1, Col 3", "Row 2, Col 1", "Row 2, Col 2", "Row 2, Col 3"]

    cards: Dict[str, TaskCard] = {}
    for key, subset, title_zh, title_en in batches:
        lines_zh = []
        lines_en = []
        for i, st in enumerate(subset):
            lines_zh.append(f"{i+1}. 【{slots_zh[i]} — #{st['id']:02d} {st['cn']} ({st['key']})】：{st['pose_prompt']}。")
            lines_en.append(f"{i+1}. [{slots_en[i]} — #{st['id']:02d} {st['cn']} / {st['en']}]: {st['pose_prompt']}.")
        if key == "sheet3":
            st1 = manifest.states[0]
            lines_zh.append(f"6. 【{slots_zh[5]} — #01 {st1['cn']} 眨眼参考帧】：动作与 #01（{st1['pose_prompt']}）完全一致，仅双眼温柔弯弯闭起呈开心眨眼状。")
            lines_en.append(f"6. [{slots_en[5]} — Blink Frame of #01 {st1['cn']}]: EXACT same pose, hands, and props as #01 ({st1['pose_prompt']}), EXCEPT both eyes gently closed in a soft curved happy blink.")

        prompt_zh = f"""请同时参考我上传的角色原图与试水锚点图，生成一张高清 **3×2 六宫格横版（3:2 画幅，3 列 × 2 行，共 6 个独立角色半身像）** 表情包分镜图（{title_zh}）。

核心构图与抠图规范（务必严格遵守）：
- 背景：整张画布为**完全纯平、均匀、无渐变**的 `{bg}` 纯色背景。严禁任何背景渐变、分割线、方框、编号文字、阴影或鼠标指针。
- 间距：隐形 3×2 整齐排版，6 个角色大小与比例一致，彼此之间以及与画布四边都保留充足 `{bg}` 空白，绝对不要粘连或裁切头部。
- 画风与描边：与试水锚点图完全统一的 `{outline}` 粗闭合描边、赛璐璐上色与圆润腰部半身像收口。
- 角色还原：{notes}

6 个形态逐格说明：
{chr(10).join(lines_zh)}"""

        prompt_en = f"""Generate a crisp high-resolution **3x2 chibi character sprite sheet (landscape 3:2 aspect ratio, 3 columns by 2 rows, 6 distinct busts)** matching the EXACT character design, art style, head-to-body ratio, lineweight, and colors of the attached reference & style anchor images ({title_en}).

CRITICAL REQUIREMENTS:
- Background: Completely SOLID, FLAT, UNIFORM `{bg}` across the entire canvas. ZERO gradients, ZERO grid lines, ZERO frames, ZERO text/labels, ZERO cursor arrows, ZERO drop shadows.
- Spacing: Clean invisible 3x2 grid with generous empty `{bg}` margin separating all 6 busts and all outer edges so none touch, overlap, or get clipped.
- Style & Outline: Thick closed `{outline}` outer contour, clean cel-shading, tidy rounded bust bottom edge.
- Character Fidelity: {notes_en}

THE 6 POSES:
{chr(10).join(lines_en)}"""

        cards[key] = TaskCard(
            card_id=key,
            kind="static_sheet",
            title_zh=f"Stage 2 · 六宫格批次 {key}（{title_zh}）",
            title_en=f"Stage 2 · 3x2 Static Sheet {key} ({title_en})",
            recommended_aspect="3:2 (3x2)",
            attachments=list(attachments),
            prompt_zh=prompt_zh,
            prompt_en=prompt_en,
            expected_output_hint=f"raw/{key}.png",
        )
    return cards


def build_single_rework_card(
    manifest: ProjectManifest,
    state_ref: str,
    qa_issues: Optional[List[Dict[str, Any]]] = None,
    user_feedback: str = "",
) -> TaskCard:
    """Dedicated 1x1 single-state rework card incorporating automated local QA fix instructions."""
    st = _state_by_ref(manifest, state_ref)
    pal = manifest.palette
    bg = pal.get("chroma_bg", "#FF00FF")
    outline = pal.get("outline", "#1D2038")
    notes = manifest.character_notes or "严格保持与角色原图和试水锚点图一致的画风、配色与描边粗细。"
    notes_en = manifest.character_notes or "Match the exact design, palette, lineweight, and proportions of the reference & style anchor image."

    fix_zh_lines: List[str] = []
    fix_en_lines: List[str] = []
    for iss in qa_issues or []:
        if iss.get("fix_hint_zh"):
            fix_zh_lines.append(f"- 【质检定向修复 · {iss.get('title_zh', iss.get('code', ''))}】：{iss['fix_hint_zh']}")
        if iss.get("fix_hint_en"):
            fix_en_lines.append(f"- [QA Fix · {iss.get('code', '')}]: {iss['fix_hint_en']}")
    if user_feedback.strip():
        fix_zh_lines.append(f"- 【用户补充修改要求】：{user_feedback.strip()}")
        fix_en_lines.append(f"- [User Feedback]: {user_feedback.strip()}")

    fix_block_zh = ("\n\n重点返修项（请务必修正以下上一版问题）：\n" + "\n".join(fix_zh_lines)) if fix_zh_lines else ""
    fix_block_en = ("\n\nTARGETED REWORK FIXES (must resolve these issues from previous attempt):\n" + "\n".join(fix_en_lines)) if fix_en_lines else ""

    prompt_zh = f"""请参考上传的角色原图与风格锚点图，单独重绘以下 **1 张正方形（1:1 单人居中）** Q 版半身像表情素材：

目标形态：**#{st['id']:02d} {st['cn']} (`{st['key']}`)**
动作与表情：{st['pose_prompt']}。

构图与抠图要求：
- 仅画这 1 个角色，居中占据画面约 72%–82%，头部、耳朵、道具与画布四边保持充足留白，严禁裁切边缘。
- 背景为完全纯平、均匀、无渐变的 `{bg}` 纯色（或原生透明 PNG），严禁文字、边框、阴影与鼠标箭头。
- 统一粗细闭合 `{outline}` 深色描边，赛璐璐干净上色，腰部圆润半身像收口。
- 角色一致性：{notes}{fix_block_zh}"""

    prompt_en = f"""Re-generate a single crisp **1:1 square centered** chibi character bust sprite matching the attached reference & style anchor images:

TARGET STATE: **#{st['id']:02d} {st['cn']} / {st['en']} (`{st['key']}`)**
POSE & EXPRESSION: {st['pose_prompt']}.

REQUIREMENTS:
- Single centered character occupying ~72%-82% of canvas with generous empty margin on all four edges (ZERO clipping of ears, hair, or props).
- Completely SOLID, FLAT, UNIFORM `{bg}` background (or clean transparent PNG). ZERO gradients, ZERO text, ZERO frames, ZERO drop shadows, ZERO cursor arrows.
- Thick closed `{outline}` outer outline, clean cel-shading, tidy rounded bust bottom edge.
- Character Fidelity: {notes_en}{fix_block_en}"""

    attachments = [a for a in (manifest.source_image, manifest.style_anchor) if a]
    return TaskCard(
        card_id=f"rework:{st['key']}",
        kind="single_rework",
        title_zh=f"单态返修任务卡 · #{st['id']:02d} {st['cn']} ({st['key']})",
        title_en=f"Single-State Rework Card · #{st['id']:02d} {st['en']} ({st['key']})",
        recommended_aspect="1:1 (1x1)",
        attachments=attachments,
        prompt_zh=prompt_zh,
        prompt_en=prompt_en,
        expected_output_hint=f"stickers_static/{st['id']:02d}_{st['key']}.png",
        state_key=str(st["key"]),
        extra={"qa_issues_count": len(qa_issues or [])},
    )


def build_bframe_card(manifest: ProjectManifest, state_ref: str) -> TaskCard:
    """Dedicated Stage 3 Enhanced Action B-Frame task card (mid-cycle swap pose)."""
    st = _state_by_ref(manifest, state_ref)
    pal = manifest.palette
    bg = pal.get("chroma_bg", "#FF00FF")
    outline = pal.get("outline", "#1D2038")
    sticker_rel = f"stickers_static/{st['id']:02d}_{st['key']}.png"
    motion = str(st.get("motion_preset", "idle_breathe"))

    bframe_action_hints = {
        "busy_wiggle": ("头轻微向另一侧摇晃，双手举起摆动，表情更焦急可爱", "tilt head slightly to opposite side with wiggly hands and extra-flustered cute expression"),
        "write_stroke": ("握笔的手向前划出一笔，表情专注微眨眼", "move the writing hand forward mid-stroke with focused playful blink"),
        "no_shake": ("双手交叉摇摆至另一侧，鼓嘴拒绝动作幅度更明显", "shift crossed arms to the opposite sway with puffed cheeks"),
        "cheer_bounce": ("开心向上轻跳起一点，双手高举欢呼、笑容绽放", "small joyful upward hop with hands raised higher and brighter beam"),
        "eat_scoop": ("张嘴正准备吃掉/舀起小道具，眼睛亮晶晶", "open mouth happily mid-scoop with sparkling eyes"),
        "carry_waddle": ("迈步摇摆到另一侧，怀里抱紧姿势微微前倾", "waddle lean to opposite side while hugging props tightly"),
    }
    hint_zh, hint_en = bframe_action_hints.get(
        motion,
        ("保持与 A 帧完全相同的站位、头身比例与描边，仅将手势/道具和神态微调至循环动作的另一极点（如轻晃、换手势或微眨眼）",
         "keep the EXACT same silhouette scale, head center, and outline weight as Frame A, shifting only the hands/props and facial expression to the opposite peak of the looping motion"),
    )

    prompt_zh = f"""请严格以我上传的 **A 帧静态立绘（`{sticker_rel}`）** 为基准，绘制它的 **动作增强 B 帧（1:1 单人居中）**，用于与 A 帧交替合成更生动的 24 帧循环动效！

目标形态：**#{st['id']:02d} {st['cn']} (`{st['key']}`)**（动效预设：`{motion}`）
B 帧动作变化要点：{hint_zh}。

像素对齐与抠图规范（极其重要）：
- **强锚定不变项**：角色整体大小、头身位置、底部收口高度、服装颜色与 `{outline}` 描边粗细必须与上传的 A 帧完全重合，确保两帧切换流畅不跳帧。
- **仅变化项**：手部姿势、表情细节与小道具摆动方向，使其与 A 帧形成自然循环往返。
- **背景**：完全纯平无渐变的 `{bg}` 纯色（或透明 PNG），四周留白充足，无文字/阴影/指针。"""

    prompt_en = f"""Using the attached **Frame A static sprite (`{sticker_rel}`)** as an EXACT visual anchor, draw its matching **Enhanced Action Frame B (1:1 square centered)** for vivid mid-cycle animation swapping!

TARGET STATE: **#{st['id']:02d} {st['cn']} / {st['en']} (`{st['key']}`)** (motion preset: `{motion}`)
FRAME B MOTION DELTA: {hint_en}.

STRICT ALIGNMENT & CUTOUT RULES:
- **LOCKED ANCHOR**: Overall character scale, head center position, waist cutoff height, costume colors, and `{outline}` outline thickness MUST stay tightly registered with Frame A so A↔B transitions never jitter.
- **ANIMATED DELTA ONLY**: Shift hand pose, prop angle, and facial expression to form a charming looping counterpoint to Frame A.
- **BACKGROUND**: Completely SOLID, FLAT, UNIFORM `{bg}` (or clean transparent PNG), generous outer margins, ZERO text, ZERO shadows, ZERO cursor arrows."""

    attachments = [sticker_rel]
    if manifest.style_anchor:
        attachments.append(manifest.style_anchor)
    return TaskCard(
        card_id=f"bframe:{st['key']}",
        kind="bframe",
        title_zh=f"Stage 3 · 动作增强 B 帧任务卡 · #{st['id']:02d} {st['cn']} ({st['key']})",
        title_en=f"Stage 3 · Action B-Frame Card · #{st['id']:02d} {st['en']} ({st['key']})",
        recommended_aspect="1:1 (1x1)",
        attachments=attachments,
        prompt_zh=prompt_zh,
        prompt_en=prompt_en,
        expected_output_hint=f"raw/bframe_{st['key']}.png",
        state_key=str(st["key"]),
    )


def build_all_task_cards(
    manifest: ProjectManifest,
    rework_state: str = "Normal",
    bframe_state: str = "Busy",
    qa_issues: Optional[List[Dict[str, Any]]] = None,
    user_feedback: str = "",
) -> Dict[str, Any]:
    """Return the complete catalog of structured bilingual task cards for UI & CLI."""
    sheets = build_static_sheet_cards(manifest)
    return {
        "analysis": build_character_analysis_card(manifest).to_dict(),
        "pilot": build_pilot_card(manifest).to_dict(),
        "sheets": {k: v.to_dict() for k, v in sheets.items()},
        "rework": build_single_rework_card(manifest, rework_state, qa_issues=qa_issues, user_feedback=user_feedback).to_dict(),
        "bframe": build_bframe_card(manifest, bframe_state).to_dict(),
    }
