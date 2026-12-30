"""
Regression tests for Cursor Studio's open, AI-platform-agnostic product direction:
  - Default recommended offline `manual` mode + external adapters collapsed in Advanced Settings
  - Bilingual (ZH + EN) AI Prompt Engine across all 5 card families (analysis, pilot, sheets, rework, bframe)
  - Self-contained portable Task Pack ZIP export & reference downloads
  - External AI Character Visual Analysis JSON strict validation & import (including markdown fence stripping)
  - Direct 17-state existing sprite batch import (directory & Web multi-file) + B-frame import
  - Offline local image validation & generation quality checker + targeted rework prompt synthesis
  - Strict rejection of corrupt files, malformed JSON, and zero unapproved network/API calls
"""

from __future__ import annotations

import base64
import io
import json
import threading
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Any
import numpy as np
from PIL import Image
import pytest

from cursor_studio.core.quick_variants import generate_demo_mascot_image
from cursor_studio.paths import get_web_static_dir
from cursor_studio.prompts import (
    AnalysisValidationError,
    ImageValidationError,
    inspect_generation_quality,
    validate_character_analysis_json,
    validate_image_file,
)
from cursor_studio.providers import get_default_provider_name
from cursor_studio.schema import ProjectManifest, StageTransitionError
from cursor_studio.services import StudioService
from cursor_studio.web.server import create_server


def _http_json(url: str, method: str = "GET", payload: Any = None, timeout: float = 60.0):
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"} if data is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, json.loads(r.read().decode("utf-8"))


def _img_to_b64(path: Path) -> str:
    return "data:image/png;base64," + base64.b64encode(path.read_bytes()).decode("ascii")


def test_req_1_2_10_12_default_manual_and_offline_workbench_ui(monkeypatch):
    monkeypatch.delenv("CURSOR_STUDIO_PROVIDER", raising=False)
    assert get_default_provider_name() == "manual"

    static_dir = get_web_static_dir()
    html = (static_dir / "index.html").read_text(encoding="utf-8")
    js = (static_dir / "studio.js").read_text(encoding="utf-8")
    # Web Workbench is pure local offline: external API connector UI removed
    assert 'id="advanced-providers-drawer"' not in html
    assert 'id="new-provider"' not in html
    assert 'id="run-pilot"' not in html
    assert "advanced-providers-drawer" not in js
    assert 'provider: "manual"' in html
    assert "默认在本机处理" in html
    assert "dragover" in html and "paste" in html
    # Plain-language verification cards + collapsed technical details + interactive hotspot backdrop/click
    assert "verify.files_title" in html and "verify-tech" in html
    assert "toggleHotspotBackdrop()" in html and "onHotspotPadClick(" in html


def test_req_3_4_6_bilingual_prompt_engine_and_task_pack_zip(tmp_path: Path):
    svc = StudioService(projects_root=tmp_path)
    mascot = generate_demo_mascot_image(tmp_path / "m.png", size=256)
    svc.init_project("ai_open", mascot)
    svc.approve_stage("ai_open", "planned", confirmed=True)

    # Import pilot so style_anchor is also bundled in Task Pack ZIP
    pilot = Image.new("RGBA", (600, 300), (255, 0, 255, 255))
    im = Image.open(mascot).convert("RGBA").resize((220, 220))
    pilot.paste(im, (40, 40), im)
    pilot.paste(im.transpose(Image.Transpose.FLIP_LEFT_RIGHT), (340, 40), im.transpose(Image.Transpose.FLIP_LEFT_RIGHT))
    pilot_p = tmp_path / "pilot_2x1.png"
    pilot.save(pilot_p)
    svc.import_pilot_sheet("ai_open", pilot_p)

    cards = svc.get_task_cards("ai_open", rework_state="Unavailable", bframe_state="Busy", user_feedback="放大汗滴表情")
    # All 5 task card families exist with BOTH ZH & EN prompts
    for key in ("analysis", "pilot", "rework", "bframe"):
        assert cards[key]["prompt_zh"].strip()
        assert cards[key]["prompt_en"].strip()
        assert cards[key]["markdown"].strip()
    assert set(cards["sheets"].keys()) == {"sheet1", "sheet2", "sheet3"}
    for sk in ("sheet1", "sheet2", "sheet3"):
        assert cards["sheets"][sk]["prompt_zh"].strip()
        assert cards["sheets"][sk]["prompt_en"].strip()
    assert "放大汗滴表情" in cards["rework"]["prompt_zh"]
    assert cards["bframe"]["state_key"] == "Busy"
    assert cards["references"]["source_exists"] is True
    assert cards["references"]["style_anchor_exists"] is True

    # Export full portable Task Pack ZIP & verify contents
    pack = svc.export_task_pack("ai_open")
    zp = Path(pack["absolute_path"])
    assert zp.is_file() and pack["bytes"] > 0
    with zipfile.ZipFile(zp, "r") as zf:
        names = set(zf.namelist())
    for req_entry in [
        "README_TASK_PACK.md",
        "manifest_summary.json",
        "00_character_analysis_prompt.md",
        "01_pilot_2x1_prompt.md",
        "02_static_sheet1_prompt.md",
        "03_static_sheet2_prompt.md",
        "04_static_sheet3_prompt.md",
        "05_rework_prompts/01_Normal_rework.md",
        "05_rework_prompts/17_Person_rework.md",
        "06_bframe_prompts/bframe_Busy.md",
        "references/source_ref.png",
        "references/style_anchor.png",
    ]:
        assert req_entry in names, f"Task pack ZIP missing {req_entry}"


def test_req_5_9_character_analysis_json_validation_and_import(tmp_path: Path):
    svc = StudioService(projects_root=tmp_path)
    mascot = generate_demo_mascot_image(tmp_path / "m.png", size=192)
    svc.init_project("json_test", mascot)

    # 1. Valid fenced markdown JSON returned by any external chat AI
    ai_reply = """好的，这是为你分析的角色设计方案 JSON：
```json
{
  "character_summary": "星狐小队长，蓝白配色与金色星标",
  "character_notes": "保留尖耳与星形发饰，深蓝粗描边",
  "recommended_pointer_style": "tech_sharp",
  "recommended_motif": "diamond",
  "palette": {
    "outline": "#1A2238",
    "fill": "#F4F8FF",
    "accent": "#4DA3FF",
    "chroma_bg": "#00FF00",
    "eye_hint_rgb": [52, 128, 235]
  },
  "state_pose_overrides": {
    "Normal": "confident smile holding a glowing blue diamond crystal",
    "Busy": "cute dizzy spiral eyes juggling tiny blue stars"
  }
}
```
希望能帮到你！"""

    res = svc.import_character_analysis("json_test", ai_reply)
    assert res["manifest"]["pointer_style"] == "tech_sharp"
    assert res["manifest"]["motif"] == "diamond"
    assert res["manifest"]["palette"]["chroma_bg"] == "#00FF00"
    assert res["manifest"]["palette"]["eye_hint_rgb"] == [52, 128, 235]
    normal_st = next(st for st in res["manifest"]["states"] if st["key"] == "Normal")
    assert "diamond crystal" in normal_st["pose_prompt"]
    assert res["validated_analysis"]["character_summary"].startswith("星狐小队长")

    # 2. Strict rejection of malformed / invalid external AI JSON
    valid_keys = [st["key"] for st in res["manifest"]["states"]]
    bad_payloads = [
        "",
        "not json at all",
        '["array_not_object"]',
        '{"unrelated_key": 123}',
        '{"recommended_pointer_style": "invalid_style"}',
        '{"recommended_motif": "rocket"}',
        '{"palette": {"outline": "not-a-hex"}}',
        '{"palette": {"chroma_bg": "#FFFFFF"}}',
        '{"palette": {"eye_hint_rgb": [300, -1, 0]}}',
        '{"state_pose_overrides": {"FakeState": "hello"}}',
    ]
    for bad in bad_payloads:
        with pytest.raises(AnalysisValidationError):
            validate_character_analysis_json(bad, valid_keys)


def test_req_8_local_quality_checker_and_targeted_rework_prompts(tmp_path: Path):
    # 1. Clean high-res flat-chroma centered sprite -> passes QA cleanly
    mascot = generate_demo_mascot_image(tmp_path / "good_m.png", size=384)
    clean_sheet = Image.new("RGBA", (512, 512), (255, 0, 255, 255))
    m_im = Image.open(mascot).convert("RGBA").resize((360, 360))
    clean_sheet.paste(m_im, (76, 76), m_im)
    good_p = tmp_path / "good_sprite.png"
    clean_sheet.save(good_p)

    qa_good = inspect_generation_quality(good_p, kind="single_sprite", palette={"outline": "#1D2038", "chroma_bg": "#FF00FF"})
    assert qa_good["passed"] is True
    assert qa_good["grade"] == "good"
    assert qa_good["score"] == 100
    assert qa_good["issues"] == []

    # 2. Flawed image: low resolution + noisy gradient background + clipped to edge -> flags issues & generates targeted rework prompt!
    grad = np.zeros((160, 160, 4), dtype=np.uint8)
    for y in range(160):
        for x in range(160):
            grad[y, x] = [int(x * 1.5) % 255, int(y * 1.5) % 255, int((x + y) * 0.7) % 255, 255]
    bad_p = tmp_path / "noisy_lowres.png"
    Image.fromarray(grad).save(bad_p)

    qa_bad = inspect_generation_quality(bad_p, kind="single_sprite", palette={"outline": "#1D2038", "chroma_bg": "#00FF00"}, state_label="#08 不可用")
    codes = {i["code"] for i in qa_bad["issues"]}
    assert "low_resolution" in codes
    assert "non_uniform_background" in codes
    assert qa_bad["passed"] is False
    assert qa_bad["grade"] == "needs_rework"
    assert "#00FF00" in qa_bad["rework_prompt_zh"]
    assert "#00FF00" in qa_bad["rework_prompt_en"]

    # 3. 3x2 sheet with only 1 centered blob -> flags grid_count_mismatch!
    bad_sheet = Image.new("RGBA", (900, 600), (255, 0, 255, 255))
    bad_sheet.paste(m_im, (270, 120), m_im)
    bad_sheet_p = tmp_path / "bad_sheet.png"
    bad_sheet.save(bad_sheet_p)
    qa_sheet = inspect_generation_quality(bad_sheet_p, kind="static_sheet", palette={"chroma_bg": "#FF00FF"})
    assert any(i["code"] == "grid_count_mismatch" for i in qa_sheet["issues"])
    assert "6" in qa_sheet["rework_prompt_zh"]


def test_req_7_9_direct_17_sprites_bframe_and_web_validation(tmp_path: Path):
    svc = StudioService(projects_root=tmp_path)
    mascot = generate_demo_mascot_image(tmp_path / "m.png", size=192)

    # 1. Corrupt file & tiny image MUST fail strict validation
    corrupt_p = tmp_path / "corrupt.png"
    corrupt_p.write_bytes(b"THIS_IS_NOT_A_PNG_FILE")
    with pytest.raises(ImageValidationError):
        validate_image_file(corrupt_p)
    with pytest.raises(ImageValidationError):
        svc.init_project("bad_init", corrupt_p)

    tiny_p = tmp_path / "tiny.png"
    Image.new("RGBA", (32, 32), (255, 0, 0, 255)).save(tiny_p)
    with pytest.raises(ImageValidationError):
        validate_image_file(tiny_p)

    # 2. Direct 17-state existing sprite folder import (with also_prepare_pilot=True while still respecting Gate 2 & Gate 3!)
    svc.init_project("direct17", mascot, n_frames=4, fps=12)
    svc.approve_stage("direct17", "planned", confirmed=True)
    m = ProjectManifest.load(svc.project_dir("direct17"))

    sprites_dir = tmp_path / "my_17_stickers"
    sprites_dir.mkdir()
    base_im = Image.open(mascot).convert("RGBA").resize((192, 192))
    for st in m.states:
        tile = Image.new("RGBA", (256, 256), (255, 0, 255, 255))
        tile.paste(base_im, (32, 32), base_im)
        tile.save(sprites_dir / f"{st['id']:02d}_{st['key']}.png")

    imp = svc.import_existing_17_sprites("direct17", sprites_dir, also_prepare_pilot=True)
    assert imp["imported_count"] == 17
    assert imp["stage"] == "pilot_ready"
    # Gate 2 is STILL strictly required before build_static!
    with pytest.raises(StageTransitionError):
        svc.build_static("direct17")
    svc.approve_stage("direct17", "pilot_approved", confirmed=True)
    svc.build_static("direct17")
    svc.approve_stage("direct17", "static_approved", confirmed=True)

    # 3. Enhanced Action B-frame import + animation build
    bf_img = tmp_path / "bframe_busy.png"
    tile_bf = Image.new("RGBA", (256, 256), (255, 0, 255, 255))
    tile_bf.paste(base_im.transpose(Image.Transpose.FLIP_LEFT_RIGHT), (32, 32), base_im.transpose(Image.Transpose.FLIP_LEFT_RIGHT))
    tile_bf.save(bf_img)

    bf_res = svc.import_bframe_state("direct17", "Busy", bf_img)
    assert bf_res["state"] == "Busy"
    assert (svc.project_dir("direct17") / "raw" / "bframe_Busy.png").is_file()
    assert bf_res["qa_report"]["passed"] is True
    assert "Busy" in svc.get_project_status("direct17")["bframes_present"]

    a_res = svc.build_animated("direct17")
    assert a_res["stage"] == "animated_ready"

    # 4. Web API verification: task-cards, task-pack.zip, reference download, analysis/import (422 on bad JSON), import-bframe (422 on corrupt)
    server = create_server("127.0.0.1", 0, projects_root=tmp_path)
    port = server.server_address[1]
    th = threading.Thread(target=server.serve_forever, daemon=True)
    th.start()
    base = f"http://127.0.0.1:{port}"
    try:
        st_c, cards_j = _http_json(f"{base}/api/projects/direct17/task-cards?rework_state=Normal&bframe_state=Busy")
        assert st_c == 200 and cards_j["analysis"]["prompt_zh"] and cards_j["bframe"]["prompt_en"]

        with urllib.request.urlopen(f"{base}/api/projects/direct17/task-pack.zip") as r:
            zbytes = r.read()
            assert r.status == 200 and zbytes[:2] == b"PK"

        with urllib.request.urlopen(f"{base}/api/projects/direct17/download/reference") as r:
            assert r.status == 200 and r.read()[:8] == b"\x89PNG\r\n\x1a\n"

        # Invalid analysis JSON returns HTTP 422
        req_bad_json = urllib.request.Request(
            f"{base}/api/projects/direct17/analysis/import",
            data=json.dumps({"raw": '{"recommended_pointer_style": "bogus"}'}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as ei:
            urllib.request.urlopen(req_bad_json)
        assert ei.value.code == 422

        # Corrupt B-frame image returns HTTP 422
        req_bad_img = urllib.request.Request(
            f"{base}/api/projects/direct17/import-bframe",
            data=json.dumps({"state": "Normal", "image_b64": base64.b64encode(b"bad_bytes").decode("ascii"), "filename": "bad.png"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as ei2:
            urllib.request.urlopen(req_bad_img)
        assert ei2.value.code == 422
    finally:
        server.shutdown()
        server.server_close()


def test_eight_pointer_styles_distinct_and_live_preview_api(tmp_path: Path):
    from cursor_studio.core.pointer_engine import POINTER_HOTSPOTS_256, render_pointer_icon
    from cursor_studio.prompts.engine import VALID_STYLES

    expected = {
        "chibi_bold",
        "flat_clean",
        "tech_sharp",
        "pixel_retro",
        "pastel_bubble",
        "ink_brush",
        "neon_cyber",
        "crystal_gem",
    }
    assert expected <= set(VALID_STYLES) and len(VALID_STYLES) == 20

    # All 8 styles render non-empty, visually distinct Normal cursors and valid 17-state icons
    pal = {"outline": "#1D2038", "fill": "#FAF2D6", "accent": "#E0B24C", "accent_dark": "#C48E2E", "highlight": "#FFFBF0"}
    normal_arrays = {}
    for style in VALID_STYLES:
        im, hs = render_pointer_icon("Normal", pal, style_name=style, motif="star", out_size=96)
        assert im.size == (96, 96) and im.mode == "RGBA"
        arr = np.asarray(im)
        assert int((arr[:, :, 3] > 20).sum()) > 400
        assert hs == pytest.approx((POINTER_HOTSPOTS_256["Normal"][0] * 96 / 256.0, POINTER_HOTSPOTS_256["Normal"][1] * 96 / 256.0))
        normal_arrays[style] = arr
        # Spot-check additional states including non-arrow shapes
        for st_key in ("Help", "Busy", "HandWriting", "Move", "Link"):
            im2, hs2 = render_pointer_icon(st_key, pal, style_name=style, motif="star", out_size=64)
            assert im2.size == (64, 64) and int((np.asarray(im2)[:, :, 3] > 20).sum()) > 120
            assert hs2 == pytest.approx((POINTER_HOTSPOTS_256[st_key][0] * 64 / 256.0, POINTER_HOTSPOTS_256[st_key][1] * 64 / 256.0))

    # Every pair of the 8 styles must differ meaningfully in pixels
    keys = list(VALID_STYLES)
    for i in range(len(keys)):
        for j in range(i + 1, len(keys)):
            diff = np.abs(normal_arrays[keys[i]].astype(np.int16) - normal_arrays[keys[j]].astype(np.int16))
            changed = int((diff.max(axis=2) > 12).sum())
            assert changed > 40, f"Styles {keys[i]} and {keys[j]} look too similar ({changed} differing px)"

    # Web UI + locales expose all 8 styles
    static_dir = get_web_static_dir()
    html = (static_dir / "index.html").read_text(encoding="utf-8")
    for style in VALID_STYLES:
        assert style in html
    for loc_name in ("zh-CN.json", "en-US.json"):
        loc = json.loads((static_dir / "locales" / loc_name).read_text(encoding="utf-8"))
        for idx in range(len(VALID_STYLES)):
            assert loc.get(f"new-style.{idx}"), f"Missing new-style.{idx} in {loc_name}"

    # HTTP /api/meta catalog + /api/style-preview PNG rendering
    server = create_server(host="127.0.0.1", port=0, projects_root=tmp_path)
    port = server.server_address[1]
    th = threading.Thread(target=server.serve_forever, daemon=True)
    th.start()
    base = f"http://127.0.0.1:{port}"
    try:
        st_m, meta = _http_json(f"{base}/api/meta")
        assert st_m == 200
        styles_map = meta["styles"]["styles"]
        assert expected <= set(styles_map.keys()) and len(styles_map) == 20
        for st_key, meta_entry in styles_map.items():
            assert meta_entry.get("name") and meta_entry.get("name_en")
            assert meta_entry.get("description") and meta_entry.get("description_en")
        for style in VALID_STYLES:
            with urllib.request.urlopen(f"{base}/api/style-preview?style={style}&motif=star&size=64") as r:
                raw = r.read()
                assert r.status == 200 and raw[:8] == b"\x89PNG\r\n\x1a\n"
                im = Image.open(io.BytesIO(raw))
                assert im.size == (64, 64)
        # Invalid style/color safely falls back instead of 500
        with urllib.request.urlopen(f"{base}/api/style-preview?style=unknown&outline=bad&size=64") as r:
            assert r.status == 200 and r.read()[:8] == b"\x89PNG\r\n\x1a\n"
    finally:
        server.shutdown()
        server.server_close()
