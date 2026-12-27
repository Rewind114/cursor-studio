"""
100% offline local image validation & AI generation quality checker (Req 8 & 9).
Inspects uploaded/pasted images for resolution, aspect ratio, flat background purity,
cutout spill, edge clipping, subject occupancy, and grid cell count — and produces
targeted bilingual rework prompts directly addressing every detected flaw.
"""

from __future__ import annotations

from collections import deque
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import numpy as np
from PIL import Image

from cursor_studio.core.chroma_extractor import remove_background
from cursor_studio.core.palette import hex_to_rgba
from cursor_studio.sheets import SHEETS

ALLOWED_IMAGE_FORMATS = {"PNG", "JPEG", "WEBP", "BMP", "GIF"}
MAX_IMAGE_BYTES = 32 * 1024 * 1024  # 32 MB file size safety cap
MAX_IMAGE_PIXELS = 40_000_000       # 40 MP decompression-bomb pixel safety cap


class ImageValidationError(ValueError):
    """Raised when an uploaded/imported file fails image format, integrity, or dimension validation."""

    def __init__(self, message: str, qa_report: Optional[Dict[str, Any]] = None):
        super().__init__(message)
        self.qa_report = qa_report
        self.rework_card: Optional[Dict[str, Any]] = None


def validate_image_file(
    image_path: Path,
    min_width: int = 64,
    min_height: int = 64,
    max_aspect: float = 10.0,
) -> Dict[str, Any]:
    """
    Strictly validate an image file before ingestion (Req 9):
    - Exists, non-empty, <= 32 MB
    - Supported raster format (PNG/JPEG/WEBP/BMP/GIF)
    - Full pixel decode (`im.load()`) succeeds without truncation/corruption
    - Reasonable dimensions and aspect ratio
    """
    p = Path(image_path)
    if not p.is_file():
        raise ImageValidationError(f"Image file not found: {p}")
    size_bytes = p.stat().st_size
    if size_bytes <= 0:
        raise ImageValidationError(f"Image file is empty (0 bytes): {p.name}")
    if size_bytes > MAX_IMAGE_BYTES:
        raise ImageValidationError(f"Image file '{p.name}' ({size_bytes // (1024*1024)} MB) exceeds 32 MB safety limit.")

    try:
        with Image.open(p) as im:
            fmt = (im.format or "").upper()
            if fmt not in ALLOWED_IMAGE_FORMATS:
                raise ImageValidationError(
                    f"Unsupported image format '{fmt or 'unknown'}' for '{p.name}'. Allowed: {sorted(ALLOWED_IMAGE_FORMATS)}."
                )
            w, h = im.size
            if w <= 0 or h <= 0 or (w * h) > MAX_IMAGE_PIXELS:
                raise ImageValidationError(
                    f"Image '{p.name}' pixel count ({w}x{h} = {w * h:,} px) exceeds safety limit ({MAX_IMAGE_PIXELS:,} px)."
                )
            im.load()  # Force full decompression to catch truncated/corrupt files
            mode = im.mode
    except ImageValidationError:
        raise
    except Image.DecompressionBombError as exc:
        raise ImageValidationError(f"Image '{p.name}' rejected by pixel safety limit: {exc}") from exc
    except Exception as exc:
        raise ImageValidationError(f"Corrupted or unreadable image file '{p.name}': {exc}") from exc

    if w < min_width or h < min_height:
        raise ImageValidationError(
            f"Image '{p.name}' dimensions ({w}x{h}) are below minimum required ({min_width}x{min_height})."
        )
    aspect = max(w / float(h), h / float(w))
    if aspect > max_aspect:
        raise ImageValidationError(
            f"Image '{p.name}' has extreme aspect ratio ({w}x{h}, {aspect:.1f}:1 > {max_aspect:.1f}:1)."
        )

    return {"format": fmt, "width": w, "height": h, "mode": mode, "bytes": size_bytes}


def _count_major_components(alpha: np.ndarray, min_area_ratio: float = 0.012) -> int:
    """Fast downsampled connected-component count to detect merged/missing sprites in sheets."""
    h, w = alpha.shape
    step = max(1, max(h, w) // 240)
    small = alpha[::step, ::step] > 32
    sh, sw = small.shape
    min_area = max(8, int(sh * sw * min_area_ratio))
    vis = np.zeros((sh, sw), dtype=bool)
    count = 0
    for y in range(sh):
        row = small[y]
        vrow = vis[y]
        for x in range(sw):
            if row[x] and not vrow[x]:
                q = deque([(y, x)])
                vis[y, x] = True
                area = 0
                while q:
                    cy, cx = q.popleft()
                    area += 1
                    for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
                        if 0 <= ny < sh and 0 <= nx < sw and small[ny, nx] and not vis[ny, nx]:
                            vis[ny, nx] = True
                            q.append((ny, nx))
                if area >= min_area:
                    count += 1
    return count


def inspect_generation_quality(
    image_path: Path,
    kind: str = "single_sprite",  # "pilot" | "static_sheet" | "single_sprite" | "bframe"
    palette: Optional[Dict[str, Any]] = None,
    state_label: str = "",
    *, cleanup="standard", clean_green=False, cuts=None,
) -> Dict[str, Any]:
    """
    Run offline local quality diagnostics on an AI-generated or imported image, returning:
      - score (0..100), grade ("good" | "warn" | "needs_rework"), passed (bool)
      - metrics dict
      - issues list (each with code, severity, title_zh, detail_zh, fix_hint_zh, fix_hint_en)
      - targeted rework_prompt_zh & rework_prompt_en
    """
    meta = validate_image_file(image_path)
    w, h = meta["width"], meta["height"]
    with Image.open(image_path) as _src_im:
        im = _src_im.convert("RGBA")
    arr = np.array(im)

    pal = palette or {}
    outline_rgb = hex_to_rgba(str(pal.get("outline", "#1D2038")))[:3]
    chroma_bg = str(pal.get("chroma_bg", "#FF00FF")).upper()

    issues: List[Dict[str, Any]] = []

    def add_issue(code: str, severity: str, title_zh: str, detail_zh: str, fix_zh: str, fix_en: str) -> None:
        issues.append({
            "code": code,
            "severity": severity,  # "error" | "warning"
            "title_zh": title_zh,
            "detail_zh": detail_zh,
            "fix_hint_zh": fix_zh,
            "fix_hint_en": fix_en,
        })

    # 1. Resolution & aspect ratio checks by task kind
    expected_specs = {
        "pilot": (512, 256, 2.0, 0.55, 2),
        "static_sheet": (720, 480, 1.5, 0.45, 6),
        "single_sprite": (256, 256, 1.0, 0.45, 1),
        "bframe": (256, 256, 1.0, 0.45, 1),
    }
    min_w, min_h, target_ar, ar_tol, expected_sprites = expected_specs.get(kind, (256, 256, 1.0, 0.45, 1))
    spec = SHEETS.get(state_label) if kind == "static_sheet" else None
    if spec:
        min_w, min_h = 240 * spec.cols, 240 * spec.rows
        target_ar, expected_sprites = spec.cols / spec.rows, spec.cols * spec.rows
        ar_tol = 0.15 * target_ar
    actual_ar = w / float(h)

    if w < min_w or h < min_h:
        add_issue(
            "low_resolution",
            "warning",
            "分辨率偏低",
            f"当前尺寸 {w}×{h}px 低于推荐清晰度（建议 ≥ {min_w}×{min_h}px），缩放至 256px 光标后可能发糊。",
            f"请输出更高清晰度原图（建议宽度至少 {max(min_w * 2, 1024)}px），保持线条锐利无模糊。",
            f"Output a higher-resolution crisp illustration (at least {max(min_w * 2, 1024)}px wide) with sharp anti-aliased outlines.",
        )

    if abs(actual_ar - target_ar) > ar_tol:
        add_issue(
            "bad_aspect_ratio",
            "error" if spec else "warning",
            "图片比例不对",
            (f"请用 {spec.cols} 列 × {spec.rows} 行、比例 {spec.aspect} 的拼图，例如 {spec.cols*512}×{spec.rows*512} 像素。" if spec else f"请按 {target_ar:.2f}:1 的比例绘制。"),
            (f"请按 {spec.aspect} 画幅，画 {spec.cols} 列 × {spec.rows} 行，共 {expected_sprites} 个动作。" if spec else f"请严格按 {target_ar:.1f}:1 比例构图。"),
            (f"Use a {spec.aspect} sheet, {spec.cols} columns by {spec.rows} rows with {expected_sprites} poses." if spec else f"Use a {target_ar:.1f}:1 aspect ratio."),
        )

    # 2. Background purity & transparency check
    border_pixels = np.concatenate([arr[0, :, :], arr[-1, :, :], arr[:, 0, :], arr[:, -1, :]], axis=0)
    transparent_border_ratio = float(np.mean(border_pixels[:, 3] < 30))
    bg_std = 0.0
    if transparent_border_ratio < 0.70:
        bg_std = float(np.mean(np.std(border_pixels[:, :3].astype(np.float32), axis=0)))
        if bg_std > 28.0:
            add_issue(
                "non_uniform_background",
                "error",
                "背景非纯色（存在渐变/杂物/阴影）",
                f"四周边缘色差标准差高达 {bg_std:.1f}（纯色背景应 < 15），可能导致自动抠图残留噪点或背景块。",
                f"背景必须为完全纯平、无任何渐变、无阴影、无场景杂物的纯色 {chroma_bg}。",
                f"Background MUST be 100% SOLID, FLAT, UNIFORM {chroma_bg} with ZERO gradients, ZERO shadows, and ZERO scenery.",
            )

    # 3. Run local cutout & inspect foreground integrity
    cut = remove_background(im, outline_rgb=outline_rgb, cleanup=cleanup,
                            clean_green=clean_green, cells=expected_sprites)
    cut_arr = np.array(cut)
    alpha = cut_arr[:, :, 3]
    fg_ratio = float(np.mean(alpha > 40))

    if fg_ratio < 0.04:
        add_issue(
            "subject_empty_or_too_small",
            "error",
            "前景主体几乎为空或过小",
            f"抠图后有效主体仅占画布 {fg_ratio * 100:.1f}%，可能角色主色与背景撞色被误抠，或生成空白。",
            f"角色请居中放大占画布 70%-80%，使用深色闭合外描边，并确保背景纯色 {chroma_bg} 与角色衣服/头发颜色完全不冲突。",
            f"Make the character larger (70-80% of frame) with thick dark closed outlines on a solid {chroma_bg} background contrasting strongly with the character.",
        )
    elif fg_ratio > 0.90:
        add_issue(
            "background_not_removed",
            "error",
            "背景未能自动分离",
            f"抠图后不透明区域高达 {fg_ratio * 100:.1f}%，说明背景与主体色过于接近或无明显纯色背景。",
            f"请务必将整个背景替换为纯平高亮色键背景 {chroma_bg}，不要使用与皮肤/服装相近的白色或米色背景。",
            f"Replace the background with a vivid solid flat chroma-key background ({chroma_bg}); do NOT use white/cream backgrounds close to skin or clothes.",
        )

    # 4. Edge clipping check (subject touching image boundary)
    edge_fg = float(
        np.mean(
            np.concatenate([alpha[0, :] > 60, alpha[-1, :] > 60, alpha[:, 0] > 60, alpha[:, -1] > 60])
        )
    )
    if edge_fg > 0.06 and fg_ratio <= 0.90:
        add_issue(
            "subject_clipped_at_edge",
            "warning",
            "主体贴边或存在裁切风险",
            f"有 {edge_fg * 100:.1f}% 的画布边界像素紧贴角色主体，耳朵、头发或道具可能被画框裁断。",
            "请缩小角色比例并在画布四边保留至少 10% 纯色安全留白，保证耳朵、头发和道具完整入画。",
            "Leave at least 10% empty background margin on all four edges so ears, hair, and props are never clipped.",
        )

    # 5. Multi-cell sprite sheet count check (for pilot 2x1 & static_sheet 3x2)
    detected_comps = _count_major_components(alpha, min_area_ratio=0.048 / expected_sprites if spec else 0.02)
    guides = None
    if expected_sprites > 1 and fg_ratio >= 0.04 and fg_ratio <= 0.90:
        rows, cols = (spec.rows, spec.cols) if spec else ((1, 2) if expected_sprites == 2 else (2, 3))
        from cursor_studio.core.materials import grid_boxes, grid_risks
        boxes, guides = grid_boxes(alpha, cols, rows, cuts)
        cells = [alpha[y0:y1,x0:x1] for x0,y0,x1,y1 in boxes]
        empty_cell = any(np.mean(cell > 40) < .035 for cell in cells)
        risks = grid_risks(alpha, boxes)
        if cuts is not None and risks["split"]:
            names = ", ".join(map(str, risks["split"]))
            add_issue("unsafe_cut", "error", "分割线穿过前景", f"请复核第 {names} 格并移动分割线。",
                      f"调整第 {names} 格留白，确保分割线不穿过角色或道具。",
                      f"Leave a clear gap around cells {names} so guides miss every limb and prop.")
        for risk, zh, en in (
            ("offset", "重心偏移，请将角色移向格内中心", "Center the body within its cell"),
            ("small", "留白较多，请将角色放大到格宽约 75%", "Scale the bust to about 75% of cell width"),
            ("frame", "疑似有边框或跨格线条，请去除边框并留白", "Remove possible grid lines or borders and leave margins"),
            ("mark", "角落疑似有数字或散落物，请去除编号并保留必要道具", "Check corners for possible labels, remove numbers and keep intentional props"),
        ):
            if risks[risk]:
                names = ", ".join(map(str, risks[risk]))
                add_issue("grid_" + risk, "warning", zh, f"第 {names} 格",
                          f"第 {names} 格{zh}。", f"Cells {names}: {en}.")
        if detected_comps < expected_sprites or empty_cell:
            add_issue(
                "grid_count_mismatch",
                "error",
                f"分镜缺少独立主体或存在空格（检出 {detected_comps} / 预期 {expected_sprites}）",
                f"可能存在相邻角色粘连、重叠、缺少动作格，或 AI 绘制了贯穿画布的网格线/边框导致主体合并。",
                f"严格输出 {expected_sprites} 个彼此完全分离的角色半身像，绝不画任何网格线、方框或连线，角色之间留足纯色 {chroma_bg} 空白。",
                f"Ensure all {expected_sprites} busts are completely separated with generous empty {chroma_bg} gaps and ZERO grid lines, borders, or overlapping parts.",
            )

    # Score & grade calculation
    err_count = sum(1 for x in issues if x["severity"] == "error")
    warn_count = sum(1 for x in issues if x["severity"] == "warning")
    score = max(0, 100 - err_count * 35 - warn_count * 15)
    grade = "needs_rework" if err_count > 0 else ("warn" if warn_count > 0 else "good")
    passed = err_count == 0

    # Targeted rework prompts synthesized from detected issues
    if issues:
        tag = f"（{state_label}）" if state_label else ""
        tag_en = tag.strip("（）")
        if spec:
            ids = ", ".join(f"{i:02d}" for i in spec.ids)
            tag = f"（{spec.cols} 列 × {spec.rows} 行，按顺序画 {ids}" + ("，末格普通闭眼" if spec.blink_cell else "") + "）"
            tag_en = f"{spec.cols} columns × {spec.rows} rows, in order {ids}" + (", then Normal blink" if spec.blink_cell else "")
        rework_zh = (
            f"请基于参考图重新生成{tag}，保留满意的脸型、发色、服装和画风，重点修正以下问题：\n"
            + "\n".join(f"{i+1}. {it['fix_hint_zh']}" for i, it in enumerate(issues))
        )
        rework_en = (
            f"Please regenerate{' (' + tag_en + ')' if tag_en else ''} from the reference. Keep the face, hair, clothes and style. Correct these issues:\n"
            + "\n".join(f"{i+1}. {it['fix_hint_en']}" for i, it in enumerate(issues))
        )
    else:
        rework_zh = ""
        rework_en = ""

    return {
        "kind": kind,
        "state_label": state_label,
        "passed": passed,
        "score": score,
        "grade": grade,
        "processing": {"cleanup": cleanup, "clean_green": clean_green, "cuts": guides if cuts is not None else None},
        "metrics": {
            "width": w,
            "height": h,
            "aspect_ratio": round(actual_ar, 3),
            "transparent_border_ratio": round(transparent_border_ratio, 3),
            "background_std": round(bg_std, 2),
            "foreground_coverage": round(fg_ratio, 3),
            "edge_touch_ratio": round(edge_fg, 3),
            "detected_components": detected_comps,
            "expected_components": expected_sprites,
        },
        "issues": issues,
        "rework_prompt_zh": rework_zh,
        "rework_prompt_en": rework_en,
    }
