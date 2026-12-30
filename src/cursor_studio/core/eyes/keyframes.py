"""
Task C — External AI Assisted Eye Keyframe Workflow (`core/eyes/keyframes.py`).

Provides:
1. Localized precision local-edit prompts (ZH + EN) for 4 task templates:
   - closed (自然闭眼)
   - happy_closed (开心闭眼)
   - wink (单眼眨眼)
   - half_closed (半闭眼)
2. Local mask + original sprite + 4x zoomed eye crop + instructions ZIP pack exporter
3. Strict import validation & constrained rigid registration:
   - Aligns subtle AI canvas shift (dx, dy)
   - Verifies silhouette & non-eye preservation (hair, bangs, hat, body, hands, props)
   - Rejects heavily drifted full-body redraws clearly
   - Extracts ONLY trusted local eye delta and fuses cleanly back onto original static pixels!
4. Multi-keyframe smooth eyelid-sweep interpolation (Open+Closed, Open+Half+Closed, Sequential)
"""

from __future__ import annotations

import io
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image, ImageDraw

from .landmarks import box_blur_float, dilate_mask
from .rig import EyeRig, get_cached_eye_rig

EYE_KEYFRAME_TEMPLATES = ("closed", "happy_closed", "wink", "half_closed")


@dataclass
class KeyframeValidationResult:
    valid: bool
    reason_code: str
    message_zh: str
    message_en: str
    iou: float = 0.0
    non_eye_mae: float = 0.0
    eye_delta_mae: float = 0.0
    shift_xy: Tuple[int, int] = (0, 0)
    fused_image: Optional[Image.Image] = None
    diagnostics: Dict[str, Any] = field(default_factory=dict)

    def to_public_dict(self) -> Dict[str, Any]:
        return {
            "valid": self.valid,
            "reason_code": self.reason_code,
            "message_zh": self.message_zh,
            "message_en": self.message_en,
            "iou": round(self.iou, 4),
            "non_eye_mae": round(self.non_eye_mae, 2),
            "eye_delta_mae": round(self.eye_delta_mae, 2),
            "shift_xy": list(self.shift_xy),
            "diagnostics": self.diagnostics,
        }


def build_eye_keyframe_prompt(
    manifest: Any,
    state_key: str,
    template: str = "closed",
) -> Dict[str, Any]:
    """Generate localized (ZH + EN) precision local-edit eye keyframe prompts (Task C2)."""
    tpl = template if template in EYE_KEYFRAME_TEMPLATES else "closed"
    st = next((s for s in manifest.states if s["key"] == state_key), manifest.states[0])
    notes = (manifest.character_notes or "").strip()
    eye_rgb = (manifest.palette or {}).get("eye_hint_rgb")
    eye_color_hint = f"RGB({eye_rgb[0]}, {eye_rgb[1]}, {eye_rgb[2]})" if isinstance(eye_rgb, list) and len(eye_rgb) == 3 else "原画瞳色"

    tpl_goal = {
        "closed": (
            "生成同一个角色**自然闭眼**时的图片。让上眼睑自然向下闭合，闭眼后不保留虹膜、瞳孔、眼白和眼部高光。",
            "Generate the exact same character with **both eyes naturally closed**. Let the upper eyelids close downward naturally with ZERO visible iris, pupil, sclera, or eye highlights.",
        ),
        "happy_closed": (
            "生成同一个角色**开心弯眼闭眼（柔和的向上弧线 ^ ^）**的图片。保留原有睫毛颜色与粗细，闭眼后不保留虹膜、瞳孔、眼白和眼部高光。",
            "Generate the exact same character with **happy gently arched closed eyes (^ ^)**. Keep the original eyelash color and line weight with ZERO visible iris, pupil, sclera, or eye highlights.",
        ),
        "wink": (
            "生成同一个角色**单眼自然眨眼（画面左侧眼睛自然闭合，画面右侧眼睛完全保持原画睁眼不变）**的图片。",
            "Generate the exact same character **winking gently (viewer's left eye naturally closed, viewer's right eye completely unchanged from the original open eye)**.",
        ),
        "half_closed": (
            "生成同一个角色**自然半闭眼（上眼睑向下遮住约 50% 的眼球与上半部分虹膜，只露出下半部分眼睛）**的图片。严禁出现两套眼睛或悬浮黑线。",
            "Generate the exact same character with **natural half-closed eyes (upper eyelids lowered halfway covering the top ~50% of the irises)**. NEVER draw double eyes or floating black arcs.",
        ),
    }
    goal_zh, goal_en = tpl_goal[tpl]
    char_line_zh = f"角色特征参考：{notes}（瞳色参考：{eye_color_hint}）。\n" if notes else ""
    char_line_en = f"Character traits: {notes}.\n" if notes else ""

    prompt_zh = f"""你将对我提供的 Q 版透明背景角色图片（#{st['id']:02d} {st['cn']} / {st['key']}）进行极小范围的局部编辑。

任务目标：{goal_zh}
{char_line_zh}
必须严格保持以下内容完全一致（逐像素不改变）：
- 角色身份、头部位置、头部角度、身体姿势与角色比例
- 画布尺寸、画面构图与背景透明度（纯透明背景，不加背景色）
- 头发和刘海（尤其覆盖在眼睛上方的刘海发丝必须原封不动）
- 发饰、帽子、服装、双手位置、所有手持道具
- 角色外轮廓、线稿颜色、原画风格、光照与腮红阴影

局部编辑铁律：
1. 仅允许编辑角色原本眼睛所在的局部区域。
2. 保留原有睫毛的颜色、粗细、眼角位置和角色本身的表情特点。
3. 不得新增第二双眼睛，不得在额头画出多余黑线。
4. 不得改变眉毛和额头，不得擦除、重绘或移动覆盖眼睛的刘海。
5. 不得使用明显的纯色肤色补丁覆盖眼睛，眼皮过渡必须保留原画细腻肤色与阴影。
6. 不得改变嘴巴、脸型或身体动作。
7. 请输出能够与原图准确重叠的编辑版本，只交付修改后的单张透明背景 PNG 图片。"""

    prompt_en = f"""Perform a tiny, strictly localized edit on the attached transparent-background chibi character sprite (#{st['id']:02d} {st['en']} / {st['key']}).

TASK: {goal_en}
{char_line_en}
KEEP ALL OF THE FOLLOWING 100% PIXEL-IDENTICAL:
- Character identity, head position, head tilt, body pose, and proportions
- Canvas dimensions, framing, and transparent alpha background (do NOT add a solid background)
- Hair and forehead bangs (especially strands overlapping the upper eyes MUST stay untouched)
- Accessories, hat, clothing, hand positions, and all handheld props
- Outer silhouette, linework color, art style, shading, and cheek blush

STRICT LOCAL-EDIT RULES:
1. Modify ONLY the immediate interior region of the character's existing eyes.
2. Preserve the original eyelash color, stroke thickness, eye corner positions, and expression mood.
3. NEVER add a second pair of eyes or draw floating dark arcs on the forehead.
4. NEVER alter the eyebrows or forehead, and NEVER erase, repaint, or shift bangs crossing the eyes.
5. NEVER cover the eye with a flat solid peach patch; blend the closed eyelid naturally with the original skin shading.
6. NEVER change the mouth, face contour, or body posture.
7. Return ONE transparent PNG image aligned pixel-for-pixel with the original sprite."""

    return {
        "state_key": st["key"],
        "state_id": st["id"],
        "template": tpl,
        "title_zh": f"#{st['id']:02d} {st['cn']} · 眼部关键图局部编辑 ({tpl})",
        "title_en": f"#{st['id']:02d} {st['en']} · Eye Keyframe Local Edit ({tpl})",
        "prompt_zh": prompt_zh,
        "prompt_en": prompt_en,
    }


def _make_edit_mask_image(sprite: Image.Image, rig: EyeRig) -> Image.Image:
    """Create black-and-white inpaint mask: WHITE = allowed eye edit area, BLACK = protected."""
    w, h = sprite.size
    mask = np.zeros((h, w), dtype=np.float32)
    if rig.size != sprite.size and rig.eyes:
        eye_ovr_256 = [
            [e.cx * 256.0 / max(1, rig.size[0]), e.cy * 256.0 / max(1, rig.size[1]),
             e.rx * 256.0 / max(1, rig.size[0]), e.ry * 256.0 / max(1, rig.size[1])]
            for e in rig.eyes
        ]
        rig = get_cached_eye_rig(sprite, eye_override=eye_ovr_256, build_layers=True)

    if rig.layers:
        for layer in rig.layers:
            x0, y0, x1, y1 = layer.roi
            ed = np.clip(layer.editable_mask * 1.25, 0.0, 1.0)
            mask[y0:y1, x0:x1] = np.maximum(mask[y0:y1, x0:x1], ed)
    elif rig.eyes:
        yy, xx = np.mgrid[:h, :w].astype(np.float32)
        for e in rig.eyes:
            ell = ((xx - e.cx) / max(2.0, e.rx * 1.12)) ** 2 + ((yy - e.cy) / max(2.0, e.ry * 1.12)) ** 2
            mask = np.maximum(mask, (ell <= 1.0).astype(np.float32))
    else:
        # Fallback face upper-mid hint region
        fx0, fy0, fx1, fy1 = rig.face_box
        if fx1 > fx0 and fy1 > fy0:
            ey0 = fy0 + int((fy1 - fy0) * 0.20)
            ey1 = fy0 + int((fy1 - fy0) * 0.62)
            mask[ey0:ey1, fx0:fx1] = 0.85

    return Image.fromarray(np.clip(np.rint(mask * 255.0), 0, 255).astype(np.uint8))


def _make_zoomed_eye_preview(sprite: Image.Image, rig: EyeRig) -> Image.Image:
    """Create 4x zoomed crop of the eye area with a light guide for user/AI reference."""
    w, h = sprite.size
    if rig.eyes:
        xs = [e.cx - e.rx * 1.8 for e in rig.eyes] + [e.cx + e.rx * 1.8 for e in rig.eyes]
        ys = [e.cy - e.ry * 2.0 for e in rig.eyes] + [e.cy + e.ry * 1.8 for e in rig.eyes]
        sx = w / float(max(1, rig.size[0]))
        sy = h / float(max(1, rig.size[1]))
        cx0 = max(0, int(round(min(xs) * sx)))
        cx1 = min(w, int(round(max(xs) * sx)))
        cy0 = max(0, int(round(min(ys) * sy)))
        cy1 = min(h, int(round(max(ys) * sy)))
    else:
        fx0, fy0, fx1, fy1 = rig.face_box
        if fx1 > fx0 and fy1 > fy0:
            cx0, cy0, cx1, cy1 = fx0, fy0, fx1, fy1
        else:
            cx0, cy0, cx1, cy1 = int(w * 0.2), int(h * 0.15), int(w * 0.8), int(h * 0.65)
    if cx1 - cx0 < 16 or cy1 - cy0 < 16:
        cx0, cy0, cx1, cy1 = 0, 0, w, h
    crop = sprite.crop((cx0, cy0, cx1, cy1))
    zoom = crop.resize((max(256, crop.width * 4), max(256, crop.height * 4)), Image.Resampling.NEAREST)
    return zoom


def build_eye_keyframe_pack_zip(
    project_dir: Path,
    manifest: Any,
    state_keys: List[str],
    template: str = "closed",
    language: str = "zh",
) -> bytes:
    """
    Task C3: Export self-contained local-edit asset pack (original sprite, white/black eye edit mask,
    4x eye zoom, instructions & bilingual prompt) for one or multiple states.
    """
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        readme_lines = [
            "Cursor Studio — Eye Keyframe Local-Edit Pack (RC15)" if language == "en" else "Cursor Studio — 眼部关键图局部编辑素材包 (RC15)",
            "=" * 56,
            "",
            "How to use:" if language == "en" else "使用方法：",
            "1. Upload `01_original.png` (and optionally `02_eye_edit_mask.png` if your AI supports inpainting masks) to your preferred AI." if language == "en"
            else "1. 将各目录下的 `01_original.png`（若您的 AI 支持局部重绘遮罩，可同时上传 `02_eye_edit_mask.png`）发送给您常用的 AI。",
            "2. Copy the prompt from `04_prompt_en.txt` / `04_prompt_zh.txt`." if language == "en"
            else "2. 复制 `04_prompt_zh.txt`（或英文版 `04_prompt_en.txt`）中的精准局部编辑提示词。",
            "3. White in `02_eye_edit_mask.png` = editable eye area; Black = strictly preserved hair, bangs, eyebrows, body, and props." if language == "en"
            else "3. `02_eye_edit_mask.png` 中白色区域 = 允许编辑的眼睛内部；黑色区域 = 必须严格保留的刘海、眉毛、身体与道具。",
            "4. Import the generated image back into Cursor Studio -> Step 4 -> Make Blinking More Natural." if language == "en"
            else "4. 将 AI 生成的闭眼/半闭眼图片导入 Cursor Studio 第 4 步「让眨眼更自然」，工作台会自动校验轮廓并仅融合眼部局部变化！",
            "",
        ]
        zf.writestr("README.txt", "\n".join(readme_lines).encode("utf-8"))

        for sk in state_keys:
            st = next((s for s in manifest.states if s["key"] == sk), None)
            if not st:
                continue
            sp = project_dir / "stickers_static" / f"{st['id']:02d}_{sk}.png"
            if not sp.is_file():
                continue
            with Image.open(sp) as im_raw:
                sprite = im_raw.convert("RGBA")
            rig = get_cached_eye_rig(
                sprite,
                eye_hint_rgb=(manifest.palette or {}).get("eye_hint_rgb"),
                eye_override=(manifest.eye_overrides or {}).get(sk),
                rig_points=st.get("rig_points"),
                build_layers=True,
            )
            prefix = f"{st['id']:02d}_{sk}/"

            orig_b = io.BytesIO()
            sprite.save(orig_b, "PNG")
            zf.writestr(prefix + "01_original.png", orig_b.getvalue())

            mask_b = io.BytesIO()
            _make_edit_mask_image(sprite, rig).save(mask_b, "PNG")
            zf.writestr(prefix + "02_eye_edit_mask.png", mask_b.getvalue())

            zoom_b = io.BytesIO()
            _make_zoomed_eye_preview(sprite, rig).save(zoom_b, "PNG")
            zf.writestr(prefix + "03_eye_zoom_4x.png", zoom_b.getvalue())

            pr = build_eye_keyframe_prompt(manifest, sk, template=template)
            zf.writestr(prefix + "04_prompt_zh.txt", pr["prompt_zh"].encode("utf-8"))
            zf.writestr(prefix + "04_prompt_en.txt", pr["prompt_en"].encode("utf-8"))

    return buf.getvalue()


def _shift_rgba(arr: np.ndarray, dx: int, dy: int) -> np.ndarray:
    """Shift an (H, W, 4) uint8 array by integer (dx, dy) with transparent zero fill."""
    if dx == 0 and dy == 0:
        return arr
    h, w = arr.shape[:2]
    out = np.zeros_like(arr)
    sx0 = max(0, -dx)
    sx1 = min(w, w - dx)
    sy0 = max(0, -dy)
    sy1 = min(h, h - dy)
    dx0 = max(0, dx)
    dx1 = dx0 + (sx1 - sx0)
    dy0 = max(0, dy)
    dy1 = dy0 + (sy1 - sy0)
    if sx1 > sx0 and sy1 > sy0:
        out[dy0:dy1, dx0:dx1] = arr[sy0:sy1, sx0:sx1]
    return out


def validate_and_fuse_eye_keyframe(
    orig_sprite: Image.Image,
    candidate_img: Image.Image,
    rig: Optional[EyeRig] = None,
    *,
    eye_hint_rgb: Optional[List[int]] = None,
    eye_override: Optional[List[Any]] = None,
    preserve_hair_protection: bool = True,
) -> KeyframeValidationResult:
    """
    Task C4: Strict AI eye keyframe import validator & local delta fusion.
    1. Aligns candidate to original sprite via constrained rigid shift search
    2. Checks silhouette IoU (>= 0.85) and non-eye preservation (hair, body, hands, props)
    3. Rejects mismatched/redrawn characters or identical no-op images clearly
    4. Extracts ONLY trusted local eye delta and fuses cleanly onto the original untouched sprite!
    """
    orig = orig_sprite.convert("RGBA")
    cand = candidate_img.convert("RGBA")
    if cand.size != orig.size:
        cand = cand.resize(orig.size, Image.Resampling.LANCZOS)

    w, h = orig.size
    o_arr = np.asarray(orig, dtype=np.uint8)
    c_arr = np.asarray(cand, dtype=np.uint8)

    # Check if candidate has transparent background; if solid bg, auto-matte outside original silhouette check
    o_alpha = o_arr[:, :, 3] > 128
    c_alpha = c_arr[:, :, 3] > 128
    cand_has_alpha = float((c_arr[:, :, 3] < 40).mean()) > 0.05

    if rig is None or rig.size != orig.size or not rig.layers:
        rig = get_cached_eye_rig(orig, eye_hint_rgb=eye_hint_rgb, eye_override=eye_override, build_layers=True)

    # Build full-canvas eye ROI mask & protection mask
    eye_roi_mask = np.zeros((h, w), dtype=np.float32)
    protect_full = np.zeros((h, w), dtype=np.float32)
    if rig.layers:
        for layer in rig.layers:
            x0, y0, x1, y1 = layer.roi
            # Slightly generous local fusion feather around the orbit (still respecting protect_mask!)
            soft_orbit = box_blur_float(dilate_mask(layer.orbit_mask > 0.12, 2).astype(np.float32), radius=2, passes=1)
            eye_roi_mask[y0:y1, x0:x1] = np.maximum(eye_roi_mask[y0:y1, x0:x1], soft_orbit)
            protect_full[y0:y1, x0:x1] = np.maximum(protect_full[y0:y1, x0:x1], layer.protect_mask)
    elif rig.eyes:
        yy, xx = np.mgrid[:h, :w].astype(np.float32)
        for e in rig.eyes:
            ell = ((xx - e.cx) / max(3.0, e.rx * 1.25)) ** 2 + ((yy - e.cy) / max(3.0, e.ry * 1.25)) ** 2
            eye_roi_mask = np.maximum(eye_roi_mask, np.clip((1.15 - ell) / 0.25, 0.0, 1.0))
    else:
        # Fallback: upper-mid face box ONLY
        fx0, fy0, fx1, fy1 = rig.face_box
        if fx1 > fx0 and fy1 > fy0:
            ey0 = fy0 + int((fy1 - fy0) * 0.18)
            ey1 = fy0 + int((fy1 - fy0) * 0.65)
            eye_roi_mask[ey0:ey1, fx0:fx1] = 1.0
            eye_roi_mask = box_blur_float(eye_roi_mask, radius=2, passes=1)

    non_eye_opaque = o_alpha & (eye_roi_mask < 0.10)
    if int(non_eye_opaque.sum()) < 32:
        non_eye_opaque = o_alpha

    # Step 1: Constrained rigid alignment search on downsampled proxy (fast & exact!)
    scale = max(1, w // 128)
    o_small = o_arr[::scale, ::scale]
    c_small = c_arr[::scale, ::scale]
    ne_small = non_eye_opaque[::scale, ::scale]
    oa_small = o_alpha[::scale, ::scale]
    best_shift = (0, 0)
    best_cost = 1e18

    max_s = max(2, min(6, int(round(6 / scale)) + 1))
    for dy_s in range(-max_s, max_s + 1):
        for dx_s in range(-max_s, max_s + 1):
            sh = _shift_rgba(c_small, dx_s, dy_s)
            rgb_diff = np.abs(o_small[:, :, :3].astype(np.float32) - sh[:, :, :3].astype(np.float32)).mean(axis=2)
            cost = float(rgb_diff[ne_small].mean()) if np.any(ne_small) else 999.0
            if cand_has_alpha:
                sa = sh[:, :, 3] > 128
                inter = int((oa_small & sa).sum())
                union = max(1, int((oa_small | sa).sum()))
                iou_s = inter / float(union)
                cost += (1.0 - iou_s) * 90.0
            if cost < best_cost:
                best_cost = cost
                best_shift = (dx_s * scale, dy_s * scale)

    # Fine 1px refinement around best_shift at native resolution
    bx, by = best_shift
    best_fine = (bx, by)
    best_fine_cost = 1e18
    for dy in range(by - 2, by + 3):
        for dx in range(bx - 2, bx + 3):
            sh = _shift_rgba(c_arr, dx, dy)
            rgb_diff = np.abs(o_arr[:, :, :3].astype(np.float32) - sh[:, :, :3].astype(np.float32)).mean(axis=2)
            cost = float(rgb_diff[non_eye_opaque].mean())
            if cost < best_fine_cost:
                best_fine_cost = cost
                best_fine = (dx, dy)

    aligned = _shift_rgba(c_arr, best_fine[0], best_fine[1])

    # Step 2: Silhouette IoU & Non-Eye Drift Validation
    if cand_has_alpha:
        al_alpha = aligned[:, :, 3] > 128
        inter = int((o_alpha & al_alpha).sum())
        union = max(1, int((o_alpha | al_alpha).sum()))
        iou = inter / float(union)
    else:
        # Solid background AI output: validate alignment purely via non-eye RGB consistency inside o_alpha
        iou = 1.0

    rgb_abs = np.abs(o_arr[:, :, :3].astype(np.float32) - aligned[:, :, :3].astype(np.float32)).mean(axis=2)
    non_eye_mae = float(rgb_abs[non_eye_opaque].mean())
    non_eye_changed_frac = float((rgb_abs[non_eye_opaque] > 28.0).mean())

    eye_region_bool = o_alpha & (eye_roi_mask > 0.30)
    eye_delta_mae = float(rgb_abs[eye_region_bool].mean()) if np.any(eye_region_bool) else float(rgb_abs[o_alpha].mean())

    if iou < 0.84:
        return KeyframeValidationResult(
            valid=False,
            reason_code="silhouette_mismatch",
            message_zh=f"导入图片的外轮廓与原人偶不一致（重合度 {iou*100:.0f}%），已拒绝自动替换以保护原画。请使用原图局部重绘。",
            message_en=f"Imported image silhouette does not match original sprite (IoU {iou*100:.0f}%). Auto-apply rejected to protect original art.",
            iou=iou,
            non_eye_mae=non_eye_mae,
            eye_delta_mae=eye_delta_mae,
            shift_xy=best_fine,
            diagnostics={"non_eye_changed_frac": round(non_eye_changed_frac, 3)},
        )

    if non_eye_mae > 26.0 or non_eye_changed_frac > 0.34:
        return KeyframeValidationResult(
            valid=False,
            reason_code="body_hair_drifted",
            message_zh=f"导入图片改变了眼睛以外的头发、服装或姿势（非眼部差异 {non_eye_mae:.1f}），已拒绝自动应用。建议附带编辑遮罩仅重绘眼睛。",
            message_en=f"Imported image altered hair, clothing, or pose outside the eyes (non-eye diff {non_eye_mae:.1f}). Auto-apply rejected.",
            iou=iou,
            non_eye_mae=non_eye_mae,
            eye_delta_mae=eye_delta_mae,
            shift_xy=best_fine,
            diagnostics={"non_eye_changed_frac": round(non_eye_changed_frac, 3)},
        )

    if eye_delta_mae < 2.2:
        return KeyframeValidationResult(
            valid=False,
            reason_code="no_eye_change",
            message_zh="导入图片的眼睛区域与原图几乎没有变化（似乎仍为睁眼），请确认 AI 是否已将眼睛闭合。",
            message_en="No meaningful change detected in the eye region compared to the original sprite.",
            iou=iou,
            non_eye_mae=non_eye_mae,
            eye_delta_mae=eye_delta_mae,
            shift_xy=best_fine,
        )

    # Step 3: Local Eye-Only Delta Fusion onto Original Sprite!
    # NEVER replace whole image — keep 100% of original hair, bangs, body, hands, props, and alpha!
    fusion_mask = eye_roi_mask.copy()
    if preserve_hair_protection:
        fusion_mask *= (1.0 - protect_full * 0.92)
    fusion_mask = np.clip(fusion_mask, 0.0, 1.0)
    # Only fuse inside original opaque area
    fusion_mask *= (o_arr[:, :, 3].astype(np.float32) / 255.0)

    fused = o_arr.copy()
    m3 = fusion_mask[:, :, None]
    fused_rgb = o_arr[:, :, :3].astype(np.float32) * (1.0 - m3) + aligned[:, :, :3].astype(np.float32) * m3
    fused[:, :, :3] = np.clip(np.rint(fused_rgb), 0, 255).astype(np.uint8)
    # Keep exact original alpha
    fused[:, :, 3] = o_arr[:, :, 3]

    return KeyframeValidationResult(
        valid=True,
        reason_code="fused_ok",
        message_zh="眼部关键图校验通过，已精准融合眼睛局部变化并完整保留原图刘海与身体。",
        message_en="Eye keyframe verified! Local eye changes fused cleanly while preserving original hair and body.",
        iou=iou,
        non_eye_mae=non_eye_mae,
        eye_delta_mae=eye_delta_mae,
        shift_xy=best_fine,
        fused_image=Image.fromarray(fused),
        diagnostics={"non_eye_changed_frac": round(non_eye_changed_frac, 3)},
    )


def render_keyframe_eye_sweep(
    orig_sprite: Image.Image,
    rig: EyeRig,
    *,
    closed_fused: Optional[Image.Image] = None,
    half_fused: Optional[Image.Image] = None,
    seq_fused: Optional[List[Image.Image]] = None,
    left_openness: float = 1.0,
    right_openness: float = 1.0,
) -> Image.Image:
    """
    Task C5: Multi-keyframe smooth eyelid-sweep interpolation (NEVER whole-image naive crossfade!).
    Uses the eye's vertical lid geometry so the upper eyelid sweeps downward smoothly revealing
    the fused closed/half-closed artwork while keeping hair bangs and body 100% untouched.
    """
    orig = orig_sprite.convert("RGBA")
    avg_open = 0.5 * (left_openness + right_openness)
    if avg_open >= 0.999:
        return orig.copy()

    # Case D: Sequential eye keyframes (ordered from open -> closed)
    if seq_fused and len(seq_fused) >= 2:
        close = float(np.clip(1.0 - avg_open, 0.0, 1.0))
        pos = close * (len(seq_fused) - 1)
        idx = int(min(len(seq_fused) - 1, round(pos)))
        target = seq_fused[idx]
        return target.resize(orig.size, Image.Resampling.LANCZOS) if target.size != orig.size else target.copy()

    if closed_fused is None and half_fused is None:
        return orig.copy()

    w, h = orig.size
    o_arr = np.asarray(orig, dtype=np.uint8)

    def _prep(im: Optional[Image.Image]) -> Optional[np.ndarray]:
        if im is None:
            return None
        im2 = im.convert("RGBA")
        if im2.size != orig.size:
            im2 = im2.resize(orig.size, Image.Resampling.LANCZOS)
        return np.asarray(im2, dtype=np.uint8)

    c_arr = _prep(closed_fused)
    h_arr = _prep(half_fused)

    # Case C: Open + Half-Closed + Closed (two-segment sweep!)
    if h_arr is not None and c_arr is not None:
        if avg_open >= 0.50:
            # Interpolate between Open (1.0) and Half (0.5)
            local_close = float(np.clip((1.0 - avg_open) / 0.50, 0.0, 1.0))
            src_a, src_b = o_arr, h_arr
        else:
            # Interpolate between Half (0.5) and Closed (0.0)
            local_close = float(np.clip((0.50 - avg_open) / 0.50, 0.0, 1.0))
            src_a, src_b = h_arr, c_arr
    elif c_arr is not None:
        # Case B: Open + Closed
        local_close = float(np.clip(1.0 - avg_open, 0.0, 1.0))
        src_a, src_b = o_arr, c_arr
    else:
        # Only half-closed provided
        local_close = float(np.clip((1.0 - avg_open) * 1.4, 0.0, 1.0))
        src_a, src_b = o_arr, h_arr  # type: ignore[assignment]

    # Eyelid-sweep directional blend inside each eye's ROI (upper lid descends smoothly!)
    if rig.size == orig.size and rig.layers:
        out = src_a.copy()
        open_pair = (left_openness, right_openness)
        for idx, layer in enumerate(rig.layers[:2]):
            x0, y0, x1, y1 = layer.roi
            rh, rw = y1 - y0, x1 - x0
            yy = np.arange(rh, dtype=np.float32)[:, None]
            up_y = layer.upper_lid_y
            lo_y = layer.lower_lid_y
            eye_close = float(np.clip(1.0 - open_pair[idx], 0.0, 1.0))
            if h_arr is not None and c_arr is not None:
                eye_close = local_close
            if up_y is not None and lo_y is not None:
                # Sweep threshold descends from upper lid to lower lid as eye_close goes 0 -> 1
                sweep_y = up_y[None, :] + eye_close * (lo_y[None, :] - up_y[None, :] + 3.0)
                sweep_m = np.clip((sweep_y - yy) / 2.2 + 0.5, 0.0, 1.0)
                # At full closure (>0.92), show 100% of closed keyframe in eye ROI
                if eye_close > 0.92:
                    sweep_m = np.maximum(sweep_m, (eye_close - 0.92) / 0.08)
                w_m = np.clip(sweep_m * layer.editable_mask, 0.0, 1.0)[:, :, None]
            else:
                w_m = np.clip(eye_close * layer.editable_mask, 0.0, 1.0)[:, :, None]
            ra = src_a[y0:y1, x0:x1, :3].astype(np.float32)
            rb = src_b[y0:y1, x0:x1, :3].astype(np.float32)
            blended = ra * (1.0 - w_m) + rb * w_m
            out[y0:y1, x0:x1, :3] = np.clip(np.rint(blended), 0, 255).astype(np.uint8)
        out[:, :, 3] = o_arr[:, :, 3]
        return Image.fromarray(out)

    # Fallback when no EyeRig layers exist (e.g. heavily stylized face where user supplied verified keyframe):
    # Blend ONLY pixels that actually differ between fused src_a and src_b (which are already restricted to eye ROI!)
    diff = np.abs(src_a[:, :, :3].astype(np.float32) - src_b[:, :, :3].astype(np.float32)).max(axis=2)
    active = np.clip((diff - 3.0) / 10.0, 0.0, 1.0) * local_close
    m3 = active[:, :, None]
    out = o_arr.copy()
    out[:, :, :3] = np.clip(np.rint(src_a[:, :, :3].astype(np.float32) * (1.0 - m3) + src_b[:, :, :3].astype(np.float32) * m3), 0, 255).astype(np.uint8)
    out[:, :, 3] = o_arr[:, :, 3]
    return Image.fromarray(out)


def load_project_eye_keyframes(project_dir: Path, manifest: Any, state_key: str) -> Dict[str, Any]:
    """Load optional closed, half-closed, and sequential eye keyframes stored under project `raw/`."""
    raw_dir = project_dir / "raw"
    out: Dict[str, Any] = {"closed": None, "half": None, "sequence": []}
    blink_p = raw_dir / f"blink_{state_key}.png"
    if manifest.uses_blink_file(state_key) and blink_p.is_file():
        with Image.open(blink_p) as im:
            out["closed"] = im.convert("RGBA")
    half_p = raw_dir / f"halfblink_{state_key}.png"
    if half_p.is_file():
        with Image.open(half_p) as im:
            out["half"] = im.convert("RGBA")
    seq_files = sorted(raw_dir.glob(f"eyeseq_{state_key}_*.png"))
    for sf in seq_files[:8]:
        with Image.open(sf) as im:
            out["sequence"].append(im.convert("RGBA"))
    return out


# ==============================================================================
# RC16 TASK G: EXTERNAL AI ASSISTED MOTION KEYFRAMES WORKFLOW
# ("让动作更丰富" — Prep / Peak / Recover / Special Expr / Hand / Prop Keyframes)
# ==============================================================================
MOTION_KEYFRAME_TYPES = (
    "pose_prep",
    "pose_peak",
    "pose_recover",
    "expr_special",
    "hand_action",
    "prop_action",
)

MOTION_KEYFRAME_LABELS: Dict[str, Tuple[str, str]] = {
    "pose_prep":    ("准备姿势（蓄力帧）", "Anticipation Pose"),
    "pose_peak":    ("动作最大幅度姿势（高潮帧）", "Peak Action Pose"),
    "pose_recover": ("恢复与收尾姿势（回弹帧）", "Recovery / Settle Pose"),
    "expr_special": ("特殊表情图（嘴型/眉眼）", "Special Facial Expression"),
    "hand_action":  ("手部动作变化图（挥手/指点/翻页）", "Hand & Arm Action"),
    "prop_action":  ("道具变化图（翻页/发光/摆动）", "Prop Action Variant"),
}


@dataclass
class MotionKeyframeValidationResult:
    valid: bool
    kf_type: str
    reason_code: str
    message_zh: str
    message_en: str
    iou: float = 0.0
    proportion_ratio: float = 1.0
    non_target_mae: float = 0.0
    target_delta_mae: float = 0.0
    shift_xy: Tuple[int, int] = (0, 0)
    rework_prompt_zh: str = ""
    rework_prompt_en: str = ""
    fused_image: Optional[Image.Image] = None
    diagnostics: Dict[str, Any] = field(default_factory=dict)

    def to_public_dict(self) -> Dict[str, Any]:
        return {
            "valid": self.valid,
            "kf_type": self.kf_type,
            "reason_code": self.reason_code,
            "message_zh": self.message_zh,
            "message_en": self.message_en,
            "iou": round(self.iou, 4),
            "proportion_ratio": round(self.proportion_ratio, 3),
            "non_target_mae": round(self.non_target_mae, 2),
            "target_delta_mae": round(self.target_delta_mae, 2),
            "shift_xy": list(self.shift_xy),
            "rework_prompt_zh": self.rework_prompt_zh,
            "rework_prompt_en": self.rework_prompt_en,
            "diagnostics": self.diagnostics,
        }


def build_motion_keyframe_prompt(
    manifest: Any,
    state_key: str,
    kf_type: str = "pose_peak",
    language: str = "zh",
) -> Dict[str, Any]:
    """Task G3: Generate single-language or bilingual precision motion-keyframe edit prompts."""
    kt = kf_type if kf_type in MOTION_KEYFRAME_TYPES else "pose_peak"
    st = next((s for s in manifest.states if s["key"] == state_key), manifest.states[0])
    notes = (manifest.character_notes or "").strip()
    pose_desc = str(st.get("pose_prompt") or st.get("cn") or state_key).strip()
    lbl_zh, lbl_en = MOTION_KEYFRAME_LABELS[kt]

    goal_map = {
        "pose_prep": (
            "生成该动作的**准备蓄力姿势**：轻微下沉重心或微幅反向蓄力，幅度克制自然（约 6%-10% 位移），为接下来的发力做好衔接。",
            "Generate the subtle **anticipation pose** right before the main motion: gentle weight gather or slight opposite lean (~6-10% shift) ready to spring into action.",
        ),
        "pose_peak": (
            "生成该动作的**最大幅度高潮姿势**：在保持双脚/重心位置、头像比例与服装完全一致的前提下，将主动作推进到最生动清晰的关键幅度。",
            "Generate the **peak apex pose** of this action while keeping character scale, face identity, and outfit 100% locked.",
        ),
        "pose_recover": (
            "生成该动作的**轻微回弹恢复姿势**：动作即将回到初始原画前的柔和收尾姿态，头发与衣角带有轻微惯性余韵。",
            "Generate the gentle **settle / recovery pose** returning smoothly toward the original artwork with subtle trailing hair/hem inertia.",
        ),
        "expr_special": (
            "仅局部修改角色的**面部表情（嘴型、眉眼情绪或颊边腮红）**，保持头部位置、发型、刘海、身体、双手与道具 100% 原封不动。",
            "Modify ONLY the **facial expression (mouth shape, brows, or eye emotion)** while keeping head position, hair, bangs, body, hands, and props 100% pixel-identical.",
        ),
        "hand_action": (
            "仅调整角色**正在动作的那一只手腕与前臂**（如挥手向外摆动、轻点地图或翻页），保持头像、发型、身体、另一只手与肩膀连接自然完整、手指数量准确。",
            "Adjust ONLY the **active wrist and forearm** (e.g. waving outward, tapping map, or turning a page). Keep head, hair, torso, other hand, shoulder joint, and exact finger count intact.",
        ),
        "prop_action": (
            "仅微调角色**手持道具的状态**（如翻起一页书、纸张微动、折扇微展或道具轻亮），保持人物全身、面部、头发、手指握持位置完全不变。",
            "Subtly animate ONLY the **held prop** (e.g. turning a page, gentle glow, fan angle) while keeping the character's head, face, hair, body, and hand grip 100% unchanged.",
        ),
    }
    goal_zh, goal_en = goal_map[kt]
    char_zh = f"角色特征锁定：{notes}\n" if notes else ""
    char_en = f"Locked character identity: {notes}\n" if notes else ""

    prompt_zh = f"""请对我提供的 Q 版透明背景人偶（#{st['id']:02d} {st['cn']} / {st['key']}，原姿势参考：{pose_desc}）进行精准局部动作编辑。

目标关键帧：{lbl_zh}
具体要求：{goal_zh}
{char_zh}
必须严格保持完全一致（禁止重画角色）：
- 同一角色、同一五官画风、同一发型与刘海、同一套服装与头饰
- 相同镜头视角、相同构图、相同画布尺寸、相同人物大小与站位
- 纯透明背景（不要添加任何背景色、阴影地板、文字或无关新道具）
- 严禁出现多余手臂、多余手指、断肩、脸型变形或人物整体缩放偏移
- 仅在允许变化的局部区域完成自然过渡，非目标区域保持与原图高度一致

请只输出修改后的单张透明背景 PNG 图片，能够与原图准确重叠衔接。"""

    prompt_en = f"""Perform a tightly constrained motion-keyframe edit on the attached transparent-background chibi sprite (#{st['id']:02d} {st['en']} / {st['key']}, original pose: {pose_desc}).

TARGET KEYFRAME: {lbl_en}
GOAL: {goal_en}
{char_en}
STRICT CONSISTENCY RULES (DO NOT REDESIGN THE CHARACTER):
- Exact same character identity, art style, line weight, hair/bangs, outfit, and accessories
- Exact same camera angle, framing, canvas dimensions, character scale, and center position
- Pure transparent alpha background (do NOT add background colors, drop shadows, text, or new props)
- NEVER add extra arms or fingers, detach shoulders, distort the face, or rescale the character
- Limit edits strictly to the intended moving part; keep non-target regions aligned with the original sprite

Return ONE transparent PNG image ready to align cleanly over the original sprite."""

    active_lang = "en" if str(language).lower().startswith("en") else "zh"
    return {
        "state_key": st["key"],
        "state_id": st["id"],
        "kf_type": kt,
        "title_zh": f"#{st['id']:02d} {st['cn']} · {lbl_zh}",
        "title_en": f"#{st['id']:02d} {st['en']} · {lbl_en}",
        "prompt_zh": prompt_zh,
        "prompt_en": prompt_en,
        "prompt": prompt_en if active_lang == "en" else prompt_zh,
    }


def _make_motion_edit_mask(sprite: Image.Image, kf_type: str, rig: EyeRig) -> Image.Image:
    """Create a white=editable, black=protected local mask tailored to the motion keyframe type."""
    w, h = sprite.size
    arr = np.asarray(sprite.convert("RGBA"), dtype=np.uint8)
    alpha = arr[:, :, 3] > 80
    mask = np.zeros((h, w), dtype=np.float32)
    fx0, fy0, fx1, fy1 = rig.face_box
    fh = max(16, fy1 - fy0)
    fw = max(16, fx1 - fx0)

    if kf_type == "expr_special":
        # Allow lower-mid face (eyes + mouth + cheeks) while protecting hair & body
        y0 = max(0, fy0 + int(fh * 0.16))
        y1 = min(h, fy1 + int(fh * 0.10))
        x0 = max(0, fx0 - int(fw * 0.05))
        x1 = min(w, fx1 + int(fw * 0.05))
        mask[y0:y1, x0:x1] = 1.0
    elif kf_type in ("hand_action", "prop_action"):
        # Protect upper head/face; allow lower torso / arm / prop zone
        neck_y = min(h - 1, fy1 + int(fh * 0.06))
        mask[neck_y:h, :] = 0.95
        # Dilate around silhouette so lifted hand/prop has editing room
        mask = np.clip(box_blur_float(dilate_mask((mask > 0.2) & alpha, max(6, w // 24)).astype(np.float32), radius=3, passes=1), 0.0, 1.0)
        # Keep face strictly black (protected!)
        mask[max(0, fy0 - int(fh * 0.35)):min(h, fy1), max(0, fx0 - int(fw * 0.12)):min(w, fx1 + int(fw * 0.12))] = 0.0
    else:
        # Full-pose keyframe: allow character + gentle motion halo around silhouette
        mask = dilate_mask(alpha, max(8, w // 20)).astype(np.float32)

    return Image.fromarray(np.clip(np.rint(mask * 255.0), 0, 255).astype(np.uint8))


def build_motion_keyframe_pack_zip(
    project_dir: Path,
    manifest: Any,
    state_key: str,
    kf_type: str = "pose_peak",
    language: str = "zh",
) -> bytes:
    """Task G2/G3: Export self-contained motion-keyframe edit pack ZIP."""
    kt = kf_type if kf_type in MOTION_KEYFRAME_TYPES else "pose_peak"
    st = next((s for s in manifest.states if s["key"] == state_key), None)
    if not st:
        raise KeyError(f"Unknown state: {state_key}")
    sp = project_dir / "stickers_static" / f"{st['id']:02d}_{state_key}.png"
    if not sp.is_file():
        raise FileNotFoundError(f"Missing static sprite for {state_key}")

    with Image.open(sp) as im_raw:
        sprite = im_raw.convert("RGBA")
    rig = get_cached_eye_rig(
        sprite,
        eye_hint_rgb=(manifest.palette or {}).get("eye_hint_rgb"),
        eye_override=(manifest.eye_overrides or {}).get(state_key),
        rig_points=st.get("rig_points"),
        build_layers=False,
    )
    pr = build_motion_keyframe_prompt(manifest, state_key, kt, language=language)
    is_en = str(language).lower().startswith("en")

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        readme = (
            f"Cursor Studio — Motion Keyframe Edit Pack ({st['id']:02d}_{state_key} / {kt})\n"
            + "=" * 60 + "\n\n"
            + ("1. Upload 01_original.png (and 02_motion_edit_mask.png if your AI supports masks).\n"
               "2. Copy 03_prompt.txt into your preferred AI image editor.\n"
               "3. Import the returned transparent PNG back into Step 4 -> Make Motion Richer.\n"
               if is_en else
               "1. 将 01_original.png（若所用 AI 支持局部遮罩可同时附带 02_motion_edit_mask.png）发给常用 AI。\n"
               "2. 复制 03_prompt.txt 中的动作编辑提示词。\n"
               "3. 将 AI 输出的透明背景 PNG 导入第 4 步「让动作更丰富」，工作台会自动校验比例与对齐。\n")
        )
        zf.writestr("README.txt", readme.encode("utf-8"))
        b_orig = io.BytesIO()
        sprite.save(b_orig, "PNG")
        zf.writestr("01_original.png", b_orig.getvalue())
        b_mask = io.BytesIO()
        _make_motion_edit_mask(sprite, kt, rig).save(b_mask, "PNG")
        zf.writestr("02_motion_edit_mask.png", b_mask.getvalue())
        zf.writestr("03_prompt.txt", pr["prompt"].encode("utf-8"))
    return buf.getvalue()


def validate_and_fuse_motion_keyframe(
    orig_sprite: Image.Image,
    candidate_img: Image.Image,
    kf_type: str = "pose_peak",
    *,
    eye_hint_rgb: Optional[List[int]] = None,
    eye_override: Optional[List[Any]] = None,
) -> MotionKeyframeValidationResult:
    """
    Task G4: Automatic motion keyframe validator checking:
    - Transparent background integrity
    - Rigid canvas alignment & character proportion consistency (height/width ratio)
    - Face/head identity preservation (especially for hand_action / prop_action)
    - Non-target stability & actual motion delta
    Generates targeted plain-language rework prompts whenever rejected!
    """
    kt = kf_type if kf_type in MOTION_KEYFRAME_TYPES else "pose_peak"
    orig = orig_sprite.convert("RGBA")
    cand = candidate_img.convert("RGBA")
    if cand.size != orig.size:
        cand = cand.resize(orig.size, Image.Resampling.LANCZOS)

    w, h = orig.size
    o_arr = np.asarray(orig, dtype=np.uint8)
    c_arr = np.asarray(cand, dtype=np.uint8)
    o_alpha = o_arr[:, :, 3] > 128
    c_alpha = c_arr[:, :, 3] > 128

    # 1. Transparent background check
    if float((c_arr[:, :, 3] < 40).mean()) < 0.05:
        return MotionKeyframeValidationResult(
            valid=False, kf_type=kt, reason_code="no_transparency",
            message_zh="导入图片带有不透明背景，请要求 AI 输出纯透明背景 PNG 或先去背后再导入。",
            message_en="Imported image has a solid background. Please export a transparent PNG first.",
            rework_prompt_zh="请保持人物动作不变，将背景修改为完全透明的 PNG（不要白底、灰底或阴影地板）。",
            rework_prompt_en="Keep the character exactly as drawn, but output on a 100% pure transparent alpha background with no backdrop or floor shadow.",
        )

    # 2. Proportion & scale check
    ob = orig.getbbox()
    cb = cand.getbbox()
    if not ob or not cb:
        return MotionKeyframeValidationResult(
            valid=False, kf_type=kt, reason_code="empty_image",
            message_zh="导入图片内容为空，无法使用。",
            message_en="Imported image is empty.",
        )
    oh, ow = max(1, ob[3] - ob[1]), max(1, ob[2] - ob[0])
    ch, cw = max(1, cb[3] - cb[1]), max(1, cb[2] - cb[0])
    prop_ratio = float(ch) / float(oh)
    w_ratio = float(cw) / float(ow)
    if not (0.82 <= prop_ratio <= 1.22 and 0.78 <= w_ratio <= 1.28):
        return MotionKeyframeValidationResult(
            valid=False, kf_type=kt, reason_code="proportion_mismatch",
            message_zh=f"导入图片的人物缩放比例与原画偏差较大（高度比 {prop_ratio:.2f}），请保持画布与人物大小一致。",
            message_en=f"Character scale differs too much from original sprite (height ratio {prop_ratio:.2f}).",
            proportion_ratio=prop_ratio,
            rework_prompt_zh="请严格保持人物在画布中的原始大小、头身比与站位中心不变，不要放大、缩小或拉近镜头，仅微调目标动作部位。",
            rework_prompt_en="Keep the exact original character scale, head-to-body ratio, and canvas framing without zooming in or out; only adjust the target moving limb/part.",
        )

    # 3. Rigid alignment search around silhouette center
    rig = get_cached_eye_rig(orig, eye_hint_rgb=eye_hint_rgb, eye_override=eye_override, build_layers=False)
    fx0, fy0, fx1, fy1 = rig.face_box
    head_zone = np.zeros((h, w), dtype=bool)
    head_zone[max(0, fy0 - int((fy1 - fy0) * 0.25)):min(h, fy1), max(0, fx0):min(w, fx1)] = True
    head_ref = o_alpha & head_zone
    if int(head_ref.sum()) < 32:
        head_ref = o_alpha

    scale = max(1, w // 128)
    o_s = o_arr[::scale, ::scale]
    c_s = c_arr[::scale, ::scale]
    hr_s = head_ref[::scale, ::scale]
    oa_s = o_alpha[::scale, ::scale]
    best_shift = (0, 0)
    best_cost = 1e18
    max_s = max(3, min(8, int(round(10 / scale))))
    for dy in range(-max_s, max_s + 1):
        for dx in range(-max_s, max_s + 1):
            sh = _shift_rgba(c_s, dx, dy)
            sa = sh[:, :, 3] > 128
            iou_s = int((oa_s & sa).sum()) / float(max(1, int((oa_s | sa).sum())))
            diff_h = np.abs(o_s[:, :, :3].astype(np.float32) - sh[:, :, :3].astype(np.float32)).mean(axis=2)
            cost = float(diff_h[hr_s].mean()) * 0.65 + (1.0 - iou_s) * 110.0
            if cost < best_cost:
                best_cost = cost
                best_shift = (dx * scale, dy * scale)

    aligned = _shift_rgba(c_arr, best_shift[0], best_shift[1])
    al_alpha = aligned[:, :, 3] > 128
    iou = int((o_alpha & al_alpha).sum()) / float(max(1, int((o_alpha | al_alpha).sum())))

    # Thresholds tailored to keyframe scope
    min_iou = 0.80 if kt in ("expr_special", "hand_action", "prop_action") else 0.64
    if iou < min_iou:
        return MotionKeyframeValidationResult(
            valid=False, kf_type=kt, reason_code="silhouette_drifted",
            message_zh=f"导入图片与原人偶位置或主体轮廓偏差过大（重合度 {iou*100:.0f}%），建议附上原图和局部遮罩重画。",
            message_en=f"Silhouette alignment too low ({iou*100:.0f}%). Please regenerate using the original sprite and edit mask.",
            iou=iou, proportion_ratio=prop_ratio, shift_xy=best_shift,
            rework_prompt_zh="请保持人物站位、发型轮廓、衣服与另一只手完全与原图重合，不要重新构图或整体移动人物，仅小幅改动指定动作部位。",
            rework_prompt_en="Keep the silhouette, hair outline, outfit, and non-moving limbs strictly overlapping the original sprite without shifting composition.",
        )

    rgb_diff = np.abs(o_arr[:, :, :3].astype(np.float32) - aligned[:, :, :3].astype(np.float32)).mean(axis=2)
    face_mae = float(rgb_diff[head_ref].mean()) if np.any(head_ref) else 0.0
    global_mae = float(rgb_diff[o_alpha | al_alpha].mean())

    # For hand/prop keyframes, face MUST stay consistent (prevents AI redrawing the character's face!)
    if kt in ("hand_action", "prop_action") and face_mae > 24.0:
        return MotionKeyframeValidationResult(
            valid=False, kf_type=kt, reason_code="face_altered",
            message_zh=f"检测到面部或刘海发生了较大改变（差异 {face_mae:.1f}），手部/道具关键图应保持人物脸部完全不变。",
            message_en=f"Face or bangs changed noticeably (diff {face_mae:.1f}) in a {kt} keyframe.",
            iou=iou, proportion_ratio=prop_ratio, non_target_mae=face_mae, target_delta_mae=global_mae, shift_xy=best_shift,
            rework_prompt_zh="请完全保留原图的脸部五官、眼睛、表情与刘海发丝一像素不改，只修改手部或道具的局部动作。",
            rework_prompt_en="Keep the original face, eyes, expression, and bangs 100% untouched; edit ONLY the active hand or prop.",
        )

    if global_mae < 1.2:
        return MotionKeyframeValidationResult(
            valid=False, kf_type=kt, reason_code="no_motion_change",
            message_zh="导入图片与原静态人偶几乎完全相同，未检测到明显动作变化。",
            message_en="Imported keyframe is nearly identical to the original sprite with no visible motion change.",
            iou=iou, proportion_ratio=prop_ratio, non_target_mae=face_mae, target_delta_mae=global_mae, shift_xy=best_shift,
            rework_prompt_zh="请让目标部位（如手腕、头部或道具）产生清晰可见但自然连贯的动作位移，不要直接返回未修改的原图。",
            rework_prompt_en="Apply a clear, natural pose adjustment to the intended part rather than returning the unchanged original image.",
        )

    # Step 4: For localized hand/prop/expr keyframes, preserve untouched head/body pixels cleanly!
    fused = aligned.copy()
    if kt in ("hand_action", "prop_action") and np.any(head_ref):
        # Lock face/head back to pixel-exact original with soft 3px feather!
        lock_m = box_blur_float(head_ref.astype(np.float32), radius=2, passes=1)[:, :, None]
        fused[:, :, :3] = np.clip(np.rint(aligned[:, :, :3].astype(np.float32) * (1.0 - lock_m) + o_arr[:, :, :3].astype(np.float32) * lock_m), 0, 255).astype(np.uint8)
        fused[:, :, 3] = np.clip(np.rint(aligned[:, :, 3].astype(np.float32) * (1.0 - lock_m[:, :, 0]) + o_arr[:, :, 3].astype(np.float32) * lock_m[:, :, 0]), 0, 255).astype(np.uint8)

    return MotionKeyframeValidationResult(
        valid=True,
        kf_type=kt,
        reason_code="motion_kf_ok",
        message_zh="动作关键图校验通过，轮廓对齐与角色一致性良好，可直接参与流畅插值。",
        message_en="Motion keyframe verified! Silhouette alignment and character consistency look great.",
        iou=iou,
        proportion_ratio=prop_ratio,
        non_target_mae=face_mae,
        target_delta_mae=global_mae,
        shift_xy=best_shift,
        fused_image=Image.fromarray(fused),
    )


def render_motion_keyframe_sequence(
    orig_sprite: Image.Image,
    keyframes_by_type: Dict[str, Image.Image],
    n_frames: int = 24,
) -> List[Image.Image]:
    """
    Task G5: Regional occlusion-aware / optical-flow-assisted keyframe sequence synthesis!
    Uses constrained bidirectional flow warping (`core/keyposes.interpolate`) + static-region
    pixel locking so untouched background limbs/faces stay crisp and moving limbs NEVER suffer
    double-hand / double-eye alpha crossfade ghosting!
    """
    from cursor_studio.core.keyposes import interpolate

    orig = orig_sprite.convert("RGBA")
    ordered_keys = ["pose_prep", "pose_peak", "hand_action", "prop_action", "expr_special", "pose_recover"]
    drawings: List[Image.Image] = [orig]
    for k in ordered_keys:
        im = keyframes_by_type.get(k)
        if im is not None:
            im2 = im.convert("RGBA")
            if im2.size != orig.size:
                im2 = im2.resize(orig.size, Image.Resampling.LANCZOS)
            drawings.append(im2)
    if len(drawings) < 2:
        return [orig.copy() for _ in range(max(1, int(n_frames)))]

    # Compute union of truly static pixels across all keyframes so untouched areas stay razor-sharp!
    o_arr = np.asarray(orig, dtype=np.uint8)
    max_delta = np.zeros(o_arr.shape[:2], dtype=np.float32)
    for d in drawings[1:]:
        da = np.asarray(d, dtype=np.uint8)
        diff = np.abs(da.astype(np.float32) - o_arr.astype(np.float32)).max(axis=2)
        max_delta = np.maximum(max_delta, diff)
    moving_mask = box_blur_float(dilate_mask(max_delta > 12.0, 3).astype(np.float32), radius=2, passes=1)
    m3 = moving_mask[:, :, None]

    # Bidirectional motion-compensated flow interpolation (zero naive crossfade ghosting!)
    raw_seq = interpolate(drawings, max(2, int(n_frames)))
    out: List[Image.Image] = [orig.copy()]
    for fr in raw_seq[1:]:
        fa = np.asarray(fr.convert("RGBA"), dtype=np.uint8)
        comp = o_arr.astype(np.float32) * (1.0 - m3) + fa.astype(np.float32) * m3
        out.append(Image.fromarray(np.clip(np.rint(comp), 0, 255).astype(np.uint8)))
    return out


def load_project_motion_keyframes(project_dir: Path, state_key: str) -> Dict[str, Image.Image]:
    """Load any stored RC16 motion keyframes (`raw/motionkf_<State>_<type>.png`)."""
    raw_dir = project_dir / "raw"
    out: Dict[str, Image.Image] = {}
    if not raw_dir.is_dir():
        return out
    for kt in MOTION_KEYFRAME_TYPES:
        p = raw_dir / f"motionkf_{state_key}_{kt}.png"
        if p.is_file():
            with Image.open(p) as im:
                out[kt] = im.convert("RGBA")
    return out
