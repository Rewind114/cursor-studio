"""Cross-platform end-to-end tests for Cursor Studio core engine, providers, CLI, and Web UI."""

from __future__ import annotations

import base64
import json
import os
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path
from PIL import Image
import pytest

from cursor_studio.core.quick_variants import generate_demo_mascot_image
from cursor_studio.providers import resolve_provider
from cursor_studio.providers.base import PaidConfirmationRequiredError
from cursor_studio.schema import StageTransitionError
from cursor_studio.services import StudioService
from cursor_studio.web.server import create_server


def _make_2x1_pilot_sheet(src_img: Path, out_path: Path) -> Path:
    im = Image.open(src_img).convert("RGBA").resize((256, 256), Image.Resampling.LANCZOS)
    sheet = Image.new("RGBA", (600, 300), (255, 0, 255, 255))
    sheet.paste(im, (22, 22))
    sheet.paste(im.transpose(Image.Transpose.FLIP_LEFT_RIGHT), (322, 22))
    sheet.save(out_path, "PNG")
    return out_path


def test_provider_capabilities_fallback_and_paid_guard(tmp_path: Path, monkeypatch):
    # Ensure no API keys in test env
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("IMAGE_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    svc = StudioService(projects_root=tmp_path)
    provs = {p["name"]: p for p in svc.list_providers()}
    assert set(provs.keys()) == {"manual", "gemini", "openai_compat", "comfyui"}
    assert provs["manual"]["available"] is True
    assert provs["manual"]["is_paid_api"] is False
    assert provs["gemini"]["is_paid_api"] is True

    # Unavailable provider gracefully downgrades to manual
    prov, down_from, reason = resolve_provider("gemini", allow_fallback=True)
    assert prov.capabilities().name == "manual"
    assert down_from == "gemini"
    assert "unavailable" in reason.lower()

    # Paid provider with key MUST block when confirm_paid=False
    monkeypatch.setenv("IMAGE_API_KEY", "sk-test-dummy")
    paid_prov, down_from2, _ = resolve_provider("openai_compat", allow_fallback=False)
    assert paid_prov.capabilities().name == "openai_compat"
    assert down_from2 == ""
    with pytest.raises(PaidConfirmationRequiredError):
        paid_prov.generate("test prompt", tmp_path / "out.png", confirm_paid=False)


def test_system_confirmation_guards_and_experimental_softcursor(tmp_path: Path):
    svc = StudioService(projects_root=tmp_path)
    sc = svc.softcursor("status")
    assert sc["experimental"] is True
    assert sc["default_enabled"] is False

    # Every system mutation MUST reject without confirm_system=True
    with pytest.raises(PermissionError):
        svc.softcursor("enable", confirm_system=False)
    with pytest.raises(PermissionError):
        svc.restore_system_cursors(confirm_system=False)


def test_five_stage_workflow_rollback_rework_and_incremental_rendering(tmp_path: Path):
    svc = StudioService(projects_root=tmp_path)
    mascot = generate_demo_mascot_image(tmp_path / "mascot.png", size=256)

    # Stage 0: init & plan update
    init_res = svc.init_project("test_fox", mascot, pointer_style="tech_sharp", motif="diamond", n_frames=6, fps=12)
    assert init_res["stage"] == "init"
    assert init_res["palette"]["chroma_bg"] in ("#FF00FF", "#00FF00", "#00FFFF")

    svc.update_plan("test_fox", {"character_notes": "Cute star fox test", "motif": "star"})
    svc.approve_stage("test_fox", "planned", confirmed=True)

    # Stage 1: pilot export (manual) + import
    p_res = svc.run_pilot("test_fox")
    assert p_res["status"] == "awaiting_manual"
    pilot_sheet = _make_2x1_pilot_sheet(mascot, tmp_path / "pilot_in.png")
    imp_res = svc.import_pilot_sheet("test_fox", pilot_sheet)
    assert imp_res["stage"] == "pilot_ready"
    svc.approve_stage("test_fox", "pilot_approved", confirmed=True)

    # Test Rollback (preserves files & logs history, and strict state machine blocks skipping pilot_ready)
    rb = svc.rollback_stage("test_fox", "planned", reason="test rollback")
    assert rb["stage"] == "planned"
    assert (svc.project_dir("test_fox") / "pilot" / "pilot_preview.png").is_file()
    with pytest.raises(StageTransitionError):
        svc.approve_stage("test_fox", "pilot_approved", confirmed=True)
    svc.import_pilot_sheet("test_fox", pilot_sheet)
    svc.approve_stage("test_fox", "pilot_approved", confirmed=True)

    # Stage 2: seed 17 stickers via quick variants, test incremental static build + single-state rework
    pdir = svc.project_dir("test_fox")
    # Prepare static prompts (resumable checkpoint)
    prep = svc.prepare_static_sheets("test_fox")
    assert set(prep["sheets"].keys()) == {"sheet1", "sheet2", "sheet3"}

    from cursor_studio.core.chroma_extractor import extract_single_sprite
    from cursor_studio.core.quick_variants import synthesize_17_quick_variants
    m = svc.get_project_status("test_fox")["manifest"]
    base_sp = extract_single_sprite(mascot, target_size=256)
    variants = synthesize_17_quick_variants(base_sp, m["states"], m["palette"])
    for st in m["states"]:
        variants[st["key"]].save(pdir / "stickers_static" / f"{st['id']:02d}_{st['key']}.png")

    b1 = svc.build_static("test_fox")
    assert len(b1["rendered_states"]) == 17
    assert len(b1["cached_states"]) == 0

    # Second call hits 100% cache!
    b2 = svc.build_static("test_fox")
    assert len(b2["rendered_states"]) == 0
    assert len(b2["cached_states"]) == 17

    # Single-state rework replaces ONLY #8 Unavailable -> incremental render rebuilds ONLY 1 state!
    alt_img = Image.open(mascot).convert("RGBA").transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    alt_p = tmp_path / "fix_08.png"
    alt_img.save(alt_p)
    svc.replace_single_state("test_fox", "Unavailable", alt_p)
    b3 = svc.build_static("test_fox")
    assert b3["rendered_states"] == ["Unavailable"]
    assert len(b3["cached_states"]) == 16
    svc.approve_stage("test_fox", "static_approved", confirmed=True)

    # Stage 3: incremental 6-frame animation (fast for unit test)
    a1 = svc.build_animated("test_fox")
    assert len(a1["rendered_states"]) == 17
    a2 = svc.build_animated("test_fox")
    assert len(a2["rendered_states"]) == 0
    assert len(a2["cached_states"]) == 17
    svc.approve_stage("test_fox", "animated_approved", confirmed=True)

    # Stage 4: dual-platform packaging (Windows cuRs 7-tier .ani + macOS 44-ID .cape) & 3-tier verification
    pkg = svc.package_project("test_fox", presets=["C"], platforms=["windows", "macos"], mode="animated")
    assert len(pkg["windows"]) == 1
    assert len(pkg["macos"]) == 1

    ver = svc.verify_project("test_fox")
    assert ver["overall_passed"] is True
    assert ver["generation"]["status"] == "passed"
    assert ver["structure"]["status"] == "passed"
    assert ver["structure"]["ani_checked"] == 17 and ver["structure"]["ani_passed"] == 17
    assert ver["structure"]["cape_checked"] == 1 and ver["structure"]["cape_passed"] == 1
    if sys.platform == "win32":
        assert ver["os_runtime"]["status"] == "passed"
        assert ver["os_runtime"]["ani_passed"] == 17
    else:
        assert ver["os_runtime"]["status"] == "skipped"

    # Applying without confirm_system=True MUST raise PermissionError
    with pytest.raises(PermissionError):
        svc.apply_project("test_fox", preset="C", mode="animated", confirm_system=False)


def test_web_workbench_api_and_security_guards(tmp_path: Path, finish_static_quick):
    server = create_server("127.0.0.1", 0, projects_root=tmp_path)
    port = server.server_address[1]
    th = threading.Thread(target=server.serve_forever, daemon=True)
    th.start()
    base = f"http://127.0.0.1:{port}"
    try:
        # 1. HTML index serves cleanly (zero Node.js)
        with urllib.request.urlopen(f"{base}/") as r:
            html = r.read().decode("utf-8")
            assert r.status == 200 and "Cursor Studio" in html

        # 2. Metadata endpoint lists 4 providers & styles
        with urllib.request.urlopen(f"{base}/api/meta") as r:
            meta = json.loads(r.read().decode("utf-8"))
            assert len(meta["providers"]) == 4

        # 3. Single-image quick mode via JSON + base64
        mascot = generate_demo_mascot_image(tmp_path / "web_mascot.png", size=192)
        b64 = "data:image/png;base64," + base64.b64encode(mascot.read_bytes()).decode("ascii")
        req = urllib.request.Request(
            f"{base}/api/projects/quick",
            data=json.dumps({
                "project_name": "web_quick",
                "image_b64": b64,
                "filename": "web_mascot.png",
                "presets": ["C"],
                "platforms": ["windows"],
                "animated": False,
            }).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=60) as r:
            qres = json.loads(r.read().decode("utf-8"))
            assert qres["awaiting_approval"] == "planned"
            req_no_confirm = urllib.request.Request(
                f"{base}/api/projects/web_quick/approve",
                data=b'{"stage":"planned"}', headers={"Content-Type": "application/json"},
            )
            with pytest.raises(urllib.error.HTTPError) as missing:
                urllib.request.urlopen(req_no_confirm)
            assert missing.value.code == 409
            qres = finish_static_quick(StudioService(projects_root=tmp_path), "web_quick")
            assert qres["verification"]["overall_passed"] is True

        # 4. System apply without confirm_system=True returns 403 Forbidden
        req_ap = urllib.request.Request(
            f"{base}/api/projects/web_quick/apply",
            data=json.dumps({"preset": "C", "mode": "static", "confirm_system": False}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as ei:
            urllib.request.urlopen(req_ap)
        assert ei.value.code == 403

        # 5. Path traversal protection returns 403
        with pytest.raises(urllib.error.HTTPError) as ei2:
            urllib.request.urlopen(f"{base}/files/web_quick/../../pyproject.toml")
        assert ei2.value.code in (403, 404)
    finally:
        server.shutdown()
        server.server_close()
