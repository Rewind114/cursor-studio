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
from cursor_studio.sheets import SHEETS
from cursor_studio.prompts.poses import pose_text
from cursor_studio.core.pointers import VALID_POINTER_STYLES, VALID_MOTIFS as _VALID_MOTIFS

VALID_STYLES = VALID_POINTER_STYLES
VALID_MOTIFS = _VALID_MOTIFS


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

    def to_markdown(self, language: Optional[str] = None) -> str:
        """Web downloads follow the UI language. CLI callers can still request both."""
        if language is not None:
            if language not in ("zh", "en"):
                raise ValueError("Unsupported prompt language")
            title, text = (self.title_zh, self.prompt_zh) if language == "zh" else (self.title_en, self.prompt_en)
            label = "参考素材" if language == "zh" else "References"
            refs = ", ".join(f"`{a}`" for a in self.attachments)
            files = f"{label} · {refs}\n\n" if refs else ""
            return f"# {title}\n\n{files}{text}\n"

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


_IDENTITY_ZH = ("锁定发型与发色、眼型与瞳色、脸型、服装、配饰位置、标志特征、头身比例、描边与上色。"
                "只改变情绪与表情、朝向、手势、姿态及指定手持物。")
_IDENTITY_EN = ("Preserve hairstyle and color, eye shape and iris color, facial geometry, clothes, accessory placement, "
                "signature features, proportions, linework and shading. Only vary emotion, expression, direction, gestures, pose and designated handheld props.")


def build_character_analysis_card(manifest: ProjectManifest) -> TaskCard:
    """Task Card 0: Ask ANY multimodal AI to analyze source_ref and output validated design JSON."""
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
            "state_pose_overrides": {st["key"]: pose_text(st, "zh") for st in manifest.states},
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
            "state_pose_overrides": {st["key"]: pose_text(st, "en") for st in manifest.states},
        },
        ensure_ascii=False,
        indent=2,
    )

    prompt_zh = f"""原图只确定角色身份。请把可复用的发型、服饰、配色和标志物与原场景、构图、姿势分开。先分析参考图，只返回角色设计 JSON，本步不画图。为同一角色设计 17 个缩小到 48 像素仍能区分的半身动作。

要求：
1. 仅输出**合法的纯 JSON 对象**（可用 ```json 代码块包裹，但不要修改字段名或添加注释）。
2. `recommended_pointer_style` 必须从以下 {len(VALID_STYLES)} 项选一：{', '.join(VALID_STYLES)}。
3. `recommended_motif` 必须从以下 6 项选一：{', '.join(VALID_MOTIFS)}。
4. `palette.chroma_bg` 必须避开角色自身主色，仅允许从 `#FF00FF`（品红）、`#00FF00`（纯绿）、`#00FFFF`（纯青）中选一。
5. `palette` 颜色必须为标准 `#RRGGBB` 十六进制；`eye_hint_rgb` 为 `[R, G, B]` 0-255 整数数组，代表角色瞳孔主色。
6. 先识别参考图中最有辨识度的三个特征，写进 `character_notes`。{_IDENTITY_ZH}下面的星狐只是格式示例，按实际参考图改写角色和色板。
7. `state_pose_overrides` 按下方 17 个英文键逐项填写。每项只写一个确定动作，沿用所选姿势，写清身体方向、双手位置、视线、嘴形和道具。道具可替换为角色自己的物品。没有手的角色用已有肢体或躯干表现动作，不增添肢体。
8. 优先大头半身胸像，头部约占角色高度的 60%，胸下收口，双手和关键道具留在画内。瞳孔与睫毛清楚分开，眼角留白。情绪反差剧本：普通放松微笑，忙碌瞪眼惊呼；帮助偏头疑惑，精准眯眼专注；不可用皱眉拒绝，候选开怀庆祝。其余动作也用不同的眉形、视线和身体重心。尊重指定动作和原本闭眼的表情。
9. 先检查 Normal（普通）和 Busy（忙碌）。两者至少在身体倾角、手臂外轮廓、眼神、嘴形四项中有三项不同。遮住道具和汗滴也要能认出忙碌。其余动作逐一排查，禁止只换道具、镜像或只改表情。

请严格按以下 JSON 结构输出：
{schema_example_zh}"""

    prompt_en = f"""Use the reference only for identity. Separate permanent features from the scene and pose. Analyze the attached character. Return a design JSON only. Do not draw yet. Plan 17 distinct bust poses readable at 48 pixels.

REQUIREMENTS:
1. Output ONLY a **valid JSON object** (you may wrap it in a ```json code block, no comments or trailing commas).
2. `recommended_pointer_style` MUST be one of: {', '.join(VALID_STYLES)}.
3. `recommended_motif` MUST be one of: {', '.join(VALID_MOTIFS)}.
4. `palette.chroma_bg` MUST avoid the character's main colors and MUST be one of `#FF00FF`, `#00FF00`, or `#00FFFF`.
5. All hex colors MUST be valid `#RRGGBB`; `eye_hint_rgb` MUST be an `[R, G, B]` integer array (0-255) matching the iris color.
6. Record three visible identity traits in `character_notes`. {_IDENTITY_EN} The star fox mascot below is only a format example. Replace its details and palette with those of the reference.
7. Fill all 17 keys in `state_pose_overrides`. Give exactly one action per key. Follow the selected poses below, describing body angle, hands, gaze, mouth and prop. Adapt props to the character and use only its existing limbs.
8. Prefer a large head (60% of subject height) and a chest-up crop. Keep hands and key props visible. Separate irises from lashes with a clear eye contour. Contrast emotions across poses. Normal smiles calmly, Busy gasps wide-eyed. Help tilts in doubt, Precision squints in focus. Unavailable frowns in refusal, Alternate beams in triumph. Vary brows, gaze and weight. Respect chosen actions and intentionally closed eyes.
9. Compare Normal and Busy first. Change at least three of body angle, arm silhouette, gaze and mouth. Busy must read even without props or sweat. Check every other pose too. Avoid duplicates with just a new prop, a mirror flip or a facial change.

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
    notes = _IDENTITY_ZH + (manifest.character_notes or "")
    notes_en = _IDENTITY_EN + " " + (manifest.character_notes or "")

    prompt_zh = f"""仅保留参考角色的身份和标志性特征。重新设计一个大头小身的 Q 版人偶，左右两格沿用同一张脸和服装。请根据我上传的角色参考图，生成一张高清 **2×1 横版（2:1 宽屏，左 1 右 1 共 2 个形态）** Q 版半身像风格试水图，用于确认鼠标表情包的统一画风。

核心构图与抠图规范（务必严格遵守）：
- 建议 1024×512 像素，两格都画满指定动作，中间留出安全间距以免手臂相碰。
- 背景：整张画布必须为**完全纯平、均匀、无渐变**的纯色 `{bg}`。严禁任何渐变、网格线、边框、文字标注、鼠标箭头或投影。
- 画风：精致赛璐璐厚涂/Q版二头身半身像（胸部/腰部圆润收口），统一粗细闭合的 `{outline}` 深色外描边，左右两个角色头身比例完全一致，中间留足 `{bg}` 空白，互不粘连。
- 角色还原：{notes}
- 保持物种和肢体数量。无手角色用身体、尾巴或翅膀表达意图，机器人用已有机械臂或指示灯，禁止额外手指或悬空道具。
- 优先大头半身胸像，头部约占角色高度的 60%，胸下收口，双手和关键道具留在画内。瞳孔与睫毛清楚分开，眼角留白。
- 参考图只用来识别人物。去掉原来的场景、天空和地面。每格按下方动作重新画上身和双手，只保留该格指定的手持物。严禁把原图缩小、旋转后贴进格子。

左格平静，右格惊慌，眉眼、嘴形与手势同时改变。两格独立构图。左格中心在画宽的 25%，右格中心在 75%，各占一个正方形。每格只画一个角色，含手臂的轮廓不超过格宽的 82%，四周留空。左右以观众视角为准。没有手的角色用已有肢体和身体倾角表达动作，不添加肢体。

从左到右分别画：
1. 【左侧 — #{st1['id']:02d} {st1['cn']} ({st1['key']})】：{pose_text(st1, 'zh')}。
2. 【右侧 — #{st4['id']:02d} {st4['cn']} ({st4['key']})】：{pose_text(st4, 'zh')}。

交图前检查：左格放松，右格紧张。身体倾角、手臂轮廓、眼神、嘴形至少三项明显不同。缩小到 48 像素，遮住道具和汗滴，仍应一眼分清。若两格相似，保留左格，重新设计右格的身体和手势。禁止复制、镜像或只加特效。只交一张横图。"""

    prompt_en = f"""Use the source for identity only. Redesign the character as a large-headed chibi with identical facial design and clothes in both cells. Generate a crisp high-resolution **2x1 landscape (2:1 aspect ratio, 2 columns x 1 row, 2 distinct poses)** chibi character style-pilot sprite sheet based on the attached reference image.

CRITICAL REQUIREMENTS:
- Aim for 1024×512 px. Fill both cells and leave enough space between them to keep arms apart.
- Background: Completely SOLID, FLAT, UNIFORM `{bg}` across the entire canvas. ZERO gradients, ZERO grid lines, ZERO frames, ZERO text/labels, ZERO cursor arrows, ZERO drop shadows.
- Art Style: Polished anime/chibi upper-body bust illustration (head slightly larger than torso, tidy rounded bottom edge around waist/lap), thick uniform closed `{outline}` outer outline, crisp cel-shading, consistent head size across both cells, generous empty `{bg}` margin between the two characters.
- Character Fidelity: {notes_en}
- Preserve species and limb count. Adapt gestures to existing paws, wings, tails, robotic arms or lights. No extra fingers or floating props.
- Prefer a large head (60% of subject height) and a chest-up crop. Keep hands and key props visible. Separate irises from lashes with a clear eye contour.
- Use the reference for identity only. Remove all scenery, sky and ground. Draw a fresh torso and hands for each pose, keeping only the handheld props specified for that cell. Never paste or rotate a copy of the original.

Show calm on the left and panic on the right. Vary brows, mouth and gestures together. Center the busts at 25% and 75% of canvas width, one character per square. Keep each silhouette including arms within 82% of its cell width. Leave clear space on all sides. Directions are from the viewer’s perspective. Use only the character’s existing limbs.

THE 2 PILOT POSES (left-to-right):
1. [Left — #{st1['id']:02d} {st1['en']}]: {pose_text(st1, 'en')}.
2. [Right — #{st4['id']:02d} {st4['en']}]: {pose_text(st4, 'en')}.

Check before delivery. Left reads calm, right reads frantic. Vary at least three of torso angle, arm silhouette, gaze and mouth. They must be distinct at 48 px even without props or sweat. If similar, keep the left and redraw the right torso and gestures. No clones, mirror flips or effect-only edits. Return one landscape image."""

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


def build_static_sheet_cards(manifest: ProjectManifest, *, remaining: bool = False) -> Dict[str, TaskCard]:
    """Build the original three sheets or alternatives reusing the approved pilot pair."""
    pal = manifest.palette
    bg = pal.get("chroma_bg", "#FF00FF")
    outline = pal.get("outline", "#1D2038")
    notes = _IDENTITY_ZH + (manifest.character_notes or "")
    notes_en = _IDENTITY_EN + " " + (manifest.character_notes or "")

    attachments: List[str] = []
    if manifest.source_image:
        attachments.append(manifest.source_image)
    if manifest.style_anchor:
        attachments.append(manifest.style_anchor)
    else:
        attachments.append("pilot/style_anchor.png")

    cards: Dict[str, TaskCard] = {}
    states = {st["id"]: st for st in manifest.states}
    for key, spec in SHEETS.items():
        if (spec.layout != "classic") != remaining:
            continue
        subset = [states[i] for i in spec.ids]
        cols, rows = spec.cols, spec.rows
        count = cols * rows
        suffix = " + #01 眨眼帧" if spec.blink_cell else ""
        title_zh = "形态 " + "、".join(f"{i:02d}" for i in spec.ids) + suffix
        title_en = "Poses " + ", ".join(f"{i:02d}" for i in spec.ids) + (" + Blink of #01" if suffix else "")
        slots_zh = [f"第{i//cols+1}行第{i%cols+1}列" for i in range(count)]
        slots_en = [f"Row {i//cols+1}, Col {i%cols+1}" for i in range(count)]
        size = f"{cols*512}×{rows*512}"
        reuse_zh = "已保留试做图的两个动作，不再绘制它们。只画下面列出的动作，编号仅供阅读，不要画在图中。" if spec.reuse_pilot else ""
        reuse_en = "The two pilot poses are already saved. Do not redraw them. Draw only the listed poses, with no labels." if spec.reuse_pilot else ""
        if spec.layout == "panorama":
            reuse_zh = "本图重绘所有动作，最后一格为普通选择闭眼参考图。请使用 3072×1536 或更高分辨率避免拥挤。"
            reuse_en = "Redraw all poses. End with the blink reference. Use at least 3072×1536 to avoid crowding."
        elif spec.layout == "classic":
            reuse_zh = "全套分三批重绘，试做图只作风格参考。"
            reuse_en = "Redraw the full set in three batches. Use the pilot as a style reference only."
        reuse_zh += "原图只供辨认角色。严格沿用试画的 Q 版人偶头身比、脸型、发饰和服装。每格是一幅独立静态动作，不是连续动画。只画该动作需要的道具，双手分清握持点，活动手与脸之间留空，不用速度线、重影或重复肢体。"
        reuse_en += " Use the source for identity only. Match the approved chibi proportions, face, accessories and costume. Each cell is an independent static pose. Draw only its specified prop with a clear grip. Separate the moving hand from the face. No motion streaks, ghosting or extra limbs."
        if count >= 9:
            reuse_zh += "格数较多，易拥挤。按格独立构图，别为容纳道具缩小人物。"
            reuse_en += " Crowding risk is high. Compose each cell separately and keep the character large."
        reuse_zh += "不要留空格。左右按观众视角。"
        reuse_en += " Leave no cells blank. Use the viewer’s left and right."
        lines_zh = []
        lines_en = []
        for i, st in enumerate(subset):
            lines_zh.append(f"{i+1}. 【{slots_zh[i]} — #{st['id']:02d} {st['cn']}】：{pose_text(st, 'zh')}。")
            lines_en.append(f"{i+1}. [{slots_en[i]} — #{st['id']:02d} {st['en']}]: {pose_text(st, 'en')}.")
        if spec.blink_cell:
            st1 = manifest.states[0]
            lines_zh.append(f"{count}. 【{slots_zh[-1]} — #01 {st1['cn']} 眨眼参考帧】：保持 #01 的姿势、手势、道具和嘴形（{pose_text(st1, 'zh')}），双眼改为闭合，忽略前述睁眼要求。")
            lines_en.append(f"{count}. [{slots_en[-1]} — Blink Frame of #01]: EXACT same pose, hands, and props as #01 ({pose_text(st1, 'en')}), EXCEPT both eyes gently closed in a soft curved happy blink.")

        prompt_zh = f"""请同时参考我上传的角色原图与试水锚点图，生成一张高清 **{cols}×{rows} 拼图（{spec.aspect} 画幅，{cols} 列 × {rows} 行，共 {count} 个独立角色半身像，建议 {size} 像素）**（{title_zh}）。{reuse_zh}

核心构图与抠图规范（务必严格遵守）：
- 背景：整张画布为**完全纯平、均匀、无渐变**的 `{bg}` 纯色背景。严禁任何背景渐变、分割线、方框、编号文字、阴影或鼠标指针。
- 间距：按从左到右、从上到下的顺序排满 {rows} 行，每行恰好 {cols} 个。每格一个角色，居中占格宽和格高的 70% 到 80%，所有角色大小与比例一致，彼此之间以及与画布四边都保留充足 `{bg}` 空白，绝对不要粘连或裁切头部。
- 情绪反差剧本：普通放松微笑，忙碌瞪眼惊呼；帮助偏头疑惑，精准眯眼专注；不可用皱眉拒绝，候选开怀庆祝。其余动作也用不同的眉形、视线和身体重心。尊重指定动作和原本闭眼的表情。
- 画风与描边：与试水锚点图完全统一的 `{outline}` 粗闭合描边、赛璐璐上色与圆润腰部半身像收口。
- 角色还原：{notes}
- 保持物种和肢体数量。无手角色用身体、尾巴或翅膀表达意图，机器人用已有机械臂或指示灯，禁止额外手指或悬空道具。
- 优先大头半身胸像，头部约占角色高度的 60%，胸下收口，双手和关键道具留在画内。瞳孔与睫毛清楚分开，眼角留白。
- 参考图只用来识别人物。去掉原来的场景、天空和地面。每格按下方动作重新画上身和双手，只保留该格指定的手持物。严禁把原图缩小、旋转后贴进格子。

每格依次独立构图，锚点只用于统一画风。每个动作须靠姿态和手势辨认，禁止重复同一姿势只换道具。{"眨眼参考帧除外。" if suffix else ""}
{chr(10).join(lines_zh)}"""

        prompt_en = f"""Generate a crisp high-resolution **{cols}x{rows} chibi character sprite sheet ({spec.aspect} aspect ratio, {cols} columns by {rows} rows, {count} distinct busts, suggested {size} px)** matching the EXACT character design, art style, head-to-body ratio, lineweight, and colors of the attached reference & style anchor images ({title_en}). {reuse_en}

CRITICAL REQUIREMENTS:
- Background: Completely SOLID, FLAT, UNIFORM `{bg}` across the entire canvas. ZERO gradients, ZERO grid lines, ZERO frames, ZERO text/labels, ZERO cursor arrows, ZERO drop shadows.
- Spacing: Fill the {cols}x{rows} grid left to right, then top to bottom. Center one bust in each cell at 70-80% size, with generous empty `{bg}` margin separating all {count} busts and all outer edges so none touch, overlap, or get clipped.
- Contrast emotions across poses. Normal smiles calmly, Busy gasps wide-eyed. Help tilts in doubt, Precision squints in focus. Unavailable frowns in refusal, Alternate beams in triumph. Vary brows, gaze and weight. Respect chosen actions and intentionally closed eyes.
- Style & Outline: Thick closed `{outline}` outer contour, clean cel-shading, tidy rounded bust bottom edge.
- Character Fidelity: {notes_en}
- Preserve species and limb count. Adapt gestures to existing paws, wings, tails, robotic arms or lights. No extra fingers or floating props.
- Prefer a large head (60% of subject height) and a chest-up crop. Keep hands and key props visible. Separate irises from lashes with a clear eye contour.
- Use the reference for identity only. Remove all scenery, sky and ground. Draw a fresh torso and hands for each pose, keeping only the handheld props specified for that cell. Never paste or rotate a copy of the original.

Use the anchor for style. Give each cell a distinct silhouette and gesture. Do not repeat a pose with a different prop.{" Only the designated blink frame repeats a pose." if suffix else ""}
{chr(10).join(lines_en)}"""

        cards[key] = TaskCard(
            card_id=key,
            kind="static_sheet",
            title_zh=f"{cols}×{rows} 拼图（{title_zh}）",
            title_en=f"{cols}x{rows} Static Sheet ({title_en})",
            recommended_aspect=f"{spec.aspect} ({cols}x{rows})",
            extra={"ids": list(spec.ids), "cols": cols, "rows": rows, "layout": spec.layout},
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
    notes = _IDENTITY_ZH + (manifest.character_notes or "")
    notes_en = _IDENTITY_EN + " " + (manifest.character_notes or "")

    fix_zh_lines: List[str] = []
    fix_en_lines: List[str] = []
    for iss in qa_issues or []:
        if iss.get("fix_hint_zh"):
            fix_zh_lines.append(f"- 【质检定向修复 · {iss.get('title_zh', iss.get('code', ''))}】：{iss['fix_hint_zh']}")
        if iss.get("fix_hint_en"):
            fix_en_lines.append(f"- {iss['fix_hint_en']}")
    if user_feedback.strip():
        fix_zh_lines.append(f"- 【用户补充修改要求】：{user_feedback.strip()}")
        fix_en_lines.append(f"- [User Feedback]: {user_feedback.strip()}")

    fix_block_zh = ("\n\n重点返修项（请务必修正以下上一版问题）：\n" + "\n".join(fix_zh_lines)) if fix_zh_lines else ""
    fix_block_en = ("\n\nTARGETED REWORK FIXES (must resolve these issues from previous attempt):\n" + "\n".join(fix_en_lines)) if fix_en_lines else ""

    prompt_zh = f"""请参考上传的角色原图与风格锚点图，单独重绘以下 **1 张正方形（1:1 单人居中）** Q 版半身像表情素材：

目标形态：**#{st['id']:02d} {st['cn']}**，建议 512×512 像素。
动作与表情：{pose_text(st, 'zh')}。

构图与抠图要求：
- 保持脸型、发色、服装及配饰，按已有肢体表现动作。无手角色使用身体或尾巴，机器人只用已有结构。检查握持关系，不能凭空长出额外手指。
- 仅画这 1 个角色，居中占据画面约 72%–82%，头部、耳朵、道具与画布四边保持充足留白，严禁裁切边缘。
- 背景为完全纯平、均匀、无渐变的 `{bg}` 纯色（或原生透明 PNG），严禁文字、边框、阴影与鼠标箭头。
- 统一粗细闭合 `{outline}` 深色描边，赛璐璐干净上色，腰部圆润半身像收口。
- 角色一致性：{notes}{fix_block_zh}"""

    prompt_en = f"""Re-generate a single crisp **1:1 square centered** chibi character bust sprite matching the attached reference & style anchor images:

TARGET STATE: **#{st['id']:02d} {st['en']}** at 512×512 px.
POSE & EXPRESSION: {pose_text(st, 'en')}.

REQUIREMENTS:
- Preserve facial geometry, hair, clothing, ornaments and limb count. Adapt to existing paws, tail or mechanical parts. Check grip and finger count.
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

TARGET STATE: **#{st['id']:02d} {st['en']} (`{st['key']}`)** (motion preset: `{motion}`)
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
        "remaining_sheets": {k: v.to_dict() for k, v in build_static_sheet_cards(manifest, remaining=True).items()},
        "rework": build_single_rework_card(manifest, rework_state, qa_issues=qa_issues, user_feedback=user_feedback).to_dict(),
        "bframe": build_bframe_card(manifest, bframe_state).to_dict(),
    }
