"""
Self-contained Task Pack ZIP exporter (Req 4 & 6).
Bundles bilingual (ZH + EN) prompt cards for analysis, pilot, 3 static batches,
17 single-state rework templates, key B-frame cards, plus reference images into
a single portable ZIP users can carry to ANY AI platform.
"""

from __future__ import annotations

import json
import os
import threading
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional

from cursor_studio.prompts.engine import (
    build_bframe_card,
    build_character_analysis_card,
    build_pilot_card,
    build_single_rework_card,
    build_static_sheet_cards,
)
from cursor_studio.prompts.poses import pose_text
from cursor_studio.schema import ProjectManifest

KEY_BFRAME_STATES = ("Normal", "Working", "Busy", "HandWriting", "Unavailable", "Move", "Link", "Person")


def export_project_task_pack_zip(
    project_dir: Path, manifest: ProjectManifest, out_zip: Path, language: Optional[str] = None,
) -> Dict[str, Any]:
    """Export a complete portable creative task pack ZIP for any external AI or artist."""
    out_zip.parent.mkdir(parents=True, exist_ok=True)
    entries: List[str] = []

    analysis_card = build_character_analysis_card(manifest)
    pilot_card = build_pilot_card(manifest)
    sheet_cards = build_static_sheet_cards(manifest)

    guide_md = f"""# {manifest.display_title} — Cursor Studio 通用 AI 创作任务包

> **理念：「你有什么 AI，就用什么 AI」**  
> 本任务包不绑定任何特定 AI 平台、IDE 或 API Key。你可以使用 ChatGPT、Gemini、Claude、即梦、可灵、Midjourney、通义万相、豆包、Flux、ComfyUI 或手绘完成创作，然后将图片拖回或粘贴到 Cursor Studio 本地工作台即可离线完成抠图、动效与双平台打包。

## 推荐创作顺序
1. **（可选）角色视觉分析**：将 `references/{manifest.source_image}` 与 `00_character_analysis_prompt.md` 发给任意多模态 AI，把返回的 JSON 粘贴回工作台「导入视觉分析 JSON」。
2. **Stage 1 风格试水**：将参考图 + `01_pilot_2x1_prompt.md` 发给任意生图 AI，产出 2×1 试水图并导入工作台锁定画风锚点 `style_anchor.png`。
3. **Stage 2 静态全套（3 批六宫格）**：附带原图与试水锚点图，依次发送 `02_static_sheet1_prompt.md`、`03_static_sheet2_prompt.md`、`04_static_sheet3_prompt.md`，产出 3 张 3×2 六宫格图导回工作台（或直接导入你已有的 17 态素材）。
4. **局部单态返修**：若某个形态不满意，使用 `05_rework_prompts/` 下对应单态返修提示词重绘单张 1:1 图片替换。
5. **（可选）Stage 3 动作增强 B 帧**：使用 `06_bframe_prompts/` 为关键动作生成 B 帧，导入后可获得更丰富的 24 帧循环动效。

任务包只包含导出时已有的素材。完成试水后请重新导出以带上风格锚点，完成静态导入后再次导出以带上 `stickers_static/` 中的 A 帧。原图和锚点均位于 `references/`。

## 关键配色与规范
- **安全纯色背景**：`{manifest.palette.get('chroma_bg', '#FF00FF')}`
- **外描边颜色**：`{manifest.palette.get('outline', '#1D2038')}`
- **指针风格 / 纹样**：`{manifest.pointer_style}` / `{manifest.motif}`
"""

    if language == "en":
        guide_md = f"""# {manifest.display_title} — Cursor Studio task pack

1. For an optional character plan, use the original picture and `00_character_analysis_prompt.md`. Import the returned JSON into the workbench.
2. Use `01_pilot_2x1_prompt.md` with the same picture. Import the two-pose sheet and review it.
3. Send prompts 02, 03 and 04 separately with the original and the approved style anchor. Import the three sheets in order.
4. Use `05_rework_prompts/` for a single replacement or `06_bframe_prompts/` for optional animation frames.

Only existing images are included. Export again after the pilot to include the style anchor in `references/` and after the static step to include the original frames in `stickers_static/`.

- Background · `{manifest.palette.get('chroma_bg', '#FF00FF')}`
- Outline · `{manifest.palette.get('outline', '#1D2038')}`
- Style and motif · `{manifest.pointer_style}` / `{manifest.motif}`
"""

    guide_md += ("\nOther layouts in remaining/: quad1–4 (4+4+4+3) or dozen1–2 (12+3) reuse pilot poses. all17 uses 6×3 cells for all 17 poses plus the Normal blink at the end. No empty cells.\n"
                 if language == "en" else "\nremaining/ 中的其他可选方案：quad1–4（4+4+4+3）、dozen1–2（12+3）保留试做动作，all17 用 6×3 重画全部 17 态加普通选择闭眼帧。不要留空格。\n")
    guide_md += ("\nAlternative after pilot approval: use remaining/rest15.md (5×3) or remaining/rest9.md (3×3) then remaining/rest6.md (3×2). These reuse poses 01 and 04. Choose one layout only.\n"
                 if language == "en" else "\n确认试做后也可以保留 01 和 04，改用 remaining/rest15.md 一张画完（5×3），或按顺序用 remaining/rest9.md（3×3）和 remaining/rest6.md（3×2）。只选其中一种方案。\n")

    summary_json = json.dumps(
        {
            "project_name": manifest.project_name,
            "display_title": manifest.display_title,
            "pointer_style": manifest.pointer_style,
            "motif": manifest.motif,
            "palette": manifest.palette,
            "character_notes": manifest.character_notes,
            "states": [
                {"id": st["id"], "key": st["key"], "cn": st["cn"], "en": st["en"], "pose_prompt": pose_text(st, language) if language else st["pose_prompt"]}
                for st in manifest.states
            ],
        },
        ensure_ascii=False,
        indent=2,
    )

    tmp = out_zip.parent / f".{out_zip.name}.tmp.{os.getpid()}.{threading.get_ident()}"
    try:
        with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=5) as zf:
            def _add_text(arcname: str, content: str) -> None:
                zf.writestr(arcname, content.encode("utf-8"))
                entries.append(arcname)

            _add_text("README_TASK_PACK.md", guide_md)
            for key, card in build_static_sheet_cards(manifest, remaining=True).items():
                _add_text(f"remaining/{key}.md", card.to_markdown(language))
            _add_text("manifest_summary.json", summary_json)
            _add_text("00_character_analysis_prompt.md", analysis_card.to_markdown(language))
            _add_text("01_pilot_2x1_prompt.md", pilot_card.to_markdown(language))
            _add_text("02_static_sheet1_prompt.md", sheet_cards["sheet1"].to_markdown(language))
            _add_text("03_static_sheet2_prompt.md", sheet_cards["sheet2"].to_markdown(language))
            _add_text("04_static_sheet3_prompt.md", sheet_cards["sheet3"].to_markdown(language))

            for st in manifest.states:
                rcard = build_single_rework_card(manifest, str(st["key"]))
                _add_text(f"05_rework_prompts/{st['id']:02d}_{st['key']}_rework.md", rcard.to_markdown(language))

            for bk in KEY_BFRAME_STATES:
                bcard = build_bframe_card(manifest, bk)
                _add_text(f"06_bframe_prompts/bframe_{bk}.md", bcard.to_markdown(language))
                for rel in bcard.attachments:
                    if rel.startswith("stickers_static/") and (project_dir / rel).is_file():
                        zf.write(project_dir / rel, arcname=rel)
                        entries.append(rel)

            # Include reference image & style anchor (if available)
            if manifest.source_image:
                src_p = project_dir / manifest.source_image
                if src_p.is_file():
                    arc = f"references/{src_p.name}"
                    zf.write(src_p, arcname=arc)
                    entries.append(arc)
            if manifest.style_anchor:
                anc_p = project_dir / manifest.style_anchor
                if anc_p.is_file():
                    arc = f"references/{anc_p.name}"
                    zf.write(anc_p, arcname=arc)
                    entries.append(arc)
        os.replace(tmp, out_zip)
    except Exception:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise

    return {
        "zip_path": out_zip.relative_to(project_dir).as_posix() if str(out_zip.resolve()).startswith(str(project_dir.resolve())) else str(out_zip),
        "bytes": out_zip.stat().st_size,
        "entry_count": len(entries),
        "entries": entries,
    }
