"""
Comprehensive regression test suite covering every V1.0 Beta remediation item (P0-1 through P1-11).
All tests run 100% offline with zero paid external API calls and zero host OS cursor modifications.
"""

from __future__ import annotations

import base64
import io
import json
import os
import struct
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any, Dict, List
from PIL import Image
import pytest

from cursor_studio.config import load_dotenv_files, parse_dotenv_lines, require_strict_bool_true
from cursor_studio.core.preview_builder import compute_gif_frame_durations_ms, save_animated_gif
from cursor_studio.core.quick_variants import generate_demo_mascot_image
from cursor_studio.core.verifier import verify_ani_structure, verify_cape_structure
from cursor_studio.core.win_applier import (
    _WinRegBackend,
    apply_windows_cursor_folder,
    set_softcursor_mode,
)
from cursor_studio.core.win_packager import encode_ani_from_frames
from cursor_studio.providers.base import (
    GenerationResult,
    ImageProvider,
    PaidConfirmationRequiredError,
    ProviderAPIError,
    ProviderCapabilities,
)
from cursor_studio.providers.comfyui import ComfyUIProvider
from cursor_studio.providers.openai_compat import OpenAICompatProvider
from cursor_studio.schema import ProjectManifest, StageTransitionError, ascii_slug
from cursor_studio.services import StudioService
from cursor_studio.services.task_manager import TaskManager
from cursor_studio.web.server import create_server


def _make_3x2_sheet(src_img: Path, out_path: Path, bg=(255, 0, 255, 255)) -> Path:
    im = Image.open(src_img).convert("RGBA").resize((160, 160), Image.Resampling.LANCZOS)
    sheet = Image.new("RGBA", (600, 400), bg)
    for r in range(2):
        for c in range(3):
            cell = im if (r + c) % 2 == 0 else im.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
            sheet.paste(cell, (c * 200 + 20, r * 200 + 20), cell)
    sheet.save(out_path, "PNG")
    return out_path


def _make_2x1_sheet(src_img: Path, out_path: Path) -> Path:
    im = Image.open(src_img).convert("RGBA").resize((180, 180), Image.Resampling.LANCZOS)
    sheet = Image.new("RGBA", (440, 220), (255, 0, 255, 255))
    sheet.paste(im, (20, 20), im)
    sheet.paste(im.transpose(Image.Transpose.FLIP_LEFT_RIGHT), (240, 20), im.transpose(Image.Transpose.FLIP_LEFT_RIGHT))
    sheet.save(out_path, "PNG")
    return out_path


def _http_json(url: str, method: str = "GET", payload: Any = None, timeout: Optional[float] = None):
    eff_timeout = timeout if timeout is not None else float(os.environ.get("CURSOR_STUDIO_TEST_HTTP_TIMEOUT", "60"))
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"} if data is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=eff_timeout) as r:
        return r.status, json.loads(r.read().decode("utf-8"))


def _wait_for_job(base_url: str, job_id: str, timeout_s: Optional[float] = None, poll_interval: float = 0.08) -> Dict[str, Any]:
    """P1-5: Dynamic monotonic-deadline polling with configurable timeout (replaces brittle fixed-count sleeps)."""
    limit = timeout_s if timeout_s is not None else float(os.environ.get("CURSOR_STUDIO_TEST_TIMEOUT", "120"))
    deadline = time.monotonic() + limit
    last_snap: Dict[str, Any] = {}
    while time.monotonic() < deadline:
        _, snap = _http_json(f"{base_url}/api/jobs/{job_id}")
        last_snap = snap
        if snap.get("status") in ("completed", "failed", "cancelled"):
            return snap
        time.sleep(poll_interval)
    raise TimeoutError(f"Job {job_id} did not finish within {limit:.1f}s (last snapshot: {last_snap})")


# =====================================================================
# P0-1: Strict 5-Stage State Machine, Gates, and Prerequisite Checks
# =====================================================================
def test_p0_1_strict_state_machine_gates_and_prerequisites(tmp_path: Path):
    svc = StudioService(projects_root=tmp_path)
    mascot = generate_demo_mascot_image(tmp_path / "m.png", size=192)
    svc.init_project("sm_proj", mascot, n_frames=6)
    pdir = svc.project_dir("sm_proj")

    # Cannot jump stages illegally
    for bad in ("pilot_approved", "static_approved", "animated_approved", "packaged"):
        with pytest.raises(StageTransitionError):
            svc.approve_stage("sm_proj", bad)

    # Cannot run pilot before Gate 1 (planned)
    with pytest.raises(StageTransitionError):
        svc.run_pilot("sm_proj")

    # Truthy string / non-True confirmation MUST be rejected at Gate 1
    for bad_confirm in (False, "false", "true", 1, None):
        with pytest.raises(StageTransitionError):
            svc.approve_stage("sm_proj", "planned", confirmed=bad_confirm)

    # Missing prerequisite artifact blocks Gate 1
    plan_md = pdir / "design_plan.md"
    saved_plan = plan_md.read_text(encoding="utf-8")
    plan_md.unlink()
    with pytest.raises(StageTransitionError, match="design_plan.md"):
        svc.approve_stage("sm_proj", "planned", confirmed=True)
    plan_md.write_text(saved_plan, encoding="utf-8")

    # Legal Gate 1
    svc.approve_stage("sm_proj", "planned", confirmed=True)

    # Cannot jump directly to static_build or animate before pilot_approved
    with pytest.raises(StageTransitionError):
        svc.build_static("sm_proj")
    with pytest.raises(StageTransitionError):
        svc.build_animated("sm_proj")
    with pytest.raises(StageTransitionError):
        svc.package_project("sm_proj")

    # Import pilot -> pilot_ready; removing style_anchor blocks Gate 2
    ps = _make_2x1_sheet(mascot, tmp_path / "ps.png")
    svc.import_pilot_sheet("sm_proj", ps)
    anchor = pdir / "pilot" / "style_anchor.png"
    anchor_bytes = anchor.read_bytes()
    anchor.unlink()
    with pytest.raises(StageTransitionError, match="style_anchor.png"):
        svc.approve_stage("sm_proj", "pilot_approved", confirmed=True)
    anchor.write_bytes(anchor_bytes)
    svc.approve_stage("sm_proj", "pilot_approved", confirmed=True)


# =====================================================================
# P0-3: Auto-Slicing After Auto-Generation AND Checkpoint Resume
# =====================================================================
def test_p0_3_static_sheet_auto_slicing_after_generation_and_resume(tmp_path: Path, monkeypatch):
    svc = StudioService(projects_root=tmp_path)
    mascot = generate_demo_mascot_image(tmp_path / "m.png", size=192)
    svc.init_project("slice_proj", mascot, n_frames=6)
    svc.approve_stage("slice_proj", "planned", confirmed=True)
    svc.import_pilot_sheet("slice_proj", _make_2x1_sheet(mascot, tmp_path / "p.png"))
    svc.approve_stage("slice_proj", "pilot_approved", confirmed=True)

    # Mock provider that generates 3x2 chroma sheets directly into raw/sheet1..3.png
    class FakeAutoSheetProvider(ImageProvider):
        def capabilities(self) -> ProviderCapabilities:
            return ProviderCapabilities(
                name="comfyui",
                display_name="Mock Local Auto-Generator",
                available=True,
                is_paid_api=False,
                supports_reference_image=True,
                supports_batch_grid=True,
                requires_network=False,
                reference_mode="mock",
                reason="Mock local auto-generator",
            )

        def generate(self, prompt, output_path, reference_images=None, aspect_ratio="3:2", confirm_paid=False, prompt_save_path=None):
            if prompt_save_path:
                prompt_save_path.parent.mkdir(parents=True, exist_ok=True)
                prompt_save_path.write_text(prompt, encoding="utf-8")
            output_path.parent.mkdir(parents=True, exist_ok=True)
            _make_3x2_sheet(mascot, output_path)
            return GenerationResult(provider_used="comfyui", status="generated", output_path=output_path, prompt_file=prompt_save_path)

    monkeypatch.setattr(
        "cursor_studio.services.studio_service.resolve_provider",
        lambda name, allow_fallback=True: (FakeAutoSheetProvider(), "", ""),
    )

    # Case 1: Auto-generation immediately slices ALL 17 stickers!
    prep1 = svc.prepare_static_sheets("slice_proj", provider_override="comfyui")
    pdir = svc.project_dir("slice_proj")
    assert len(prep1["sheets"]["sheet1"]["sliced_states"]) == 6
    assert len(prep1["sheets"]["sheet2"]["sliced_states"]) == 6
    assert len(prep1["sheets"]["sheet3"]["sliced_states"]) == 5
    assert len(list((pdir / "stickers_static").glob("*.png"))) == 17

    # Case 2: Checkpoint resume when raw/sheet1.png exists but stickers were wiped -> prepare_static_sheets slices it!
    (pdir / "stickers_static" / "01_Normal.png").unlink()
    prep2 = svc.prepare_static_sheets("slice_proj", provider_override="comfyui")
    assert prep2["sheets"]["sheet1"]["status"] == "already_exists"
    assert "Normal" in prep2["sheets"]["sheet1"]["sliced_states"]
    assert (pdir / "stickers_static" / "01_Normal.png").is_file()

    # Case 3: User drops updated raw/sheet2.png manually & runs build_static directly -> auto-slices!
    (pdir / "stickers_static" / "07_HandWriting.png").unlink()
    b_res = svc.build_static("slice_proj")
    assert (pdir / "stickers_static" / "07_HandWriting.png").is_file()
    assert b_res["stage"] == "static_ready"


# =====================================================================
# P0-4 & P1-11: OpenAI Compatible Multipart Reference Upload & Errors
# =====================================================================
def test_p0_4_openai_compat_multipart_ref_upload_capabilities_and_errors(tmp_path: Path, monkeypatch):
    ref_img = generate_demo_mascot_image(tmp_path / "ref.png", size=128)
    ref_bytes = ref_img.read_bytes()
    out_png_buf = io.BytesIO()
    Image.new("RGBA", (64, 64), (100, 180, 220, 255)).save(out_png_buf, "PNG")
    out_png_b64 = base64.b64encode(out_png_buf.getvalue()).decode("ascii")

    captured: List[Dict[str, Any]] = []
    mode = {"status": 200}

    class MockOpenAIHandler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            return

        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            captured.append({
                "path": self.path,
                "content_type": self.headers.get("Content-Type", ""),
                "body": raw,
            })
            st = mode["status"]
            if st != 200:
                err = json.dumps({"error": {"message": f"Mock HTTP {st}"}}).encode("utf-8")
                self.send_response(st)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(err)))
                self.end_headers()
                self.wfile.write(err)
                return
            resp = json.dumps({"data": [{"b64_json": out_png_b64}]}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(resp)))
            self.end_headers()
            self.wfile.write(resp)

    srv = HTTPServer(("127.0.0.1", 0), MockOpenAIHandler)
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        monkeypatch.setenv("IMAGE_API_KEY", "sk-local-mock")
        monkeypatch.setenv("IMAGE_API_BASE", f"http://127.0.0.1:{port}/v1")
        monkeypatch.setenv("IMAGE_SUPPORTS_EDITS", "true")

        prov = OpenAICompatProvider()
        cap = prov.capabilities()
        assert cap.available is True
        assert cap.supports_reference_image is True
        assert cap.reference_mode == "multipart_edits"

        # Strict confirmation rejects "false"
        with pytest.raises(PaidConfirmationRequiredError):
            prov.generate("draw mascot", tmp_path / "o1.png", reference_images=[ref_img], confirm_paid="false")

        # Real multipart /images/edits upload with actual reference bytes!
        res = prov.generate("draw mascot", tmp_path / "o1.png", reference_images=[ref_img], confirm_paid=True)
        assert res.status == "generated"
        assert res.reference_images_sent == 1
        assert (tmp_path / "o1.png").is_file()
        assert captured[-1]["path"] == "/v1/images/edits"
        assert "multipart/form-data" in captured[-1]["content_type"]
        assert ref_bytes in captured[-1]["body"]

        anchor = generate_demo_mascot_image(tmp_path / "anchor.png", size=160)
        dual = prov.generate("draw mascot", tmp_path / "dual.png", [ref_img, anchor], confirm_paid=True)
        assert dual.reference_images_sent == 2 and captured[-1]["path"] == "/v1/images/edits"
        body = captured[-1]["body"]
        assert body.count(b'name="image[]"') == 2
        assert body.index(ref_bytes) < body.index(anchor.read_bytes())

        # Honest capability declaration when IMAGE_SUPPORTS_EDITS=false
        monkeypatch.setenv("IMAGE_SUPPORTS_EDITS", "false")
        cap2 = prov.capabilities()
        assert cap2.supports_reference_image is False
        assert cap2.reference_mode == "none"
        res2 = prov.generate("draw mascot", tmp_path / "o2.png", reference_images=[ref_img], confirm_paid=True)
        assert res2.reference_images_sent == 0
        assert captured[-1]["path"] == "/v1/images/generations"

        # Structured error classification: 401 auth_error, 429 rate_limited, 500 upstream_5xx
        for code, expected_code, retryable in [(401, "auth_error", False), (429, "rate_limited", True), (500, "upstream_5xx", True)]:
            mode["status"] = code
            with pytest.raises(ProviderAPIError) as ei:
                prov.generate("draw mascot", tmp_path / "err.png", confirm_paid=True)
            assert ei.value.code == expected_code
            assert ei.value.http_status == code
            assert ei.value.retryable is retryable
            assert ei.value.to_dict()["code"] == expected_code
    finally:
        srv.shutdown()
        srv.server_close()


# =====================================================================
# P0-4: ComfyUI Real /upload/image + Workflow Placeholder Inspection
# =====================================================================
def test_p0_4_comfyui_real_upload_placeholder_and_honest_capability(tmp_path: Path, monkeypatch):
    ref1 = generate_demo_mascot_image(tmp_path / "ref1.png", size=96)
    ref2 = generate_demo_mascot_image(tmp_path / "ref2.png", size=96)
    out_buf = io.BytesIO()
    Image.new("RGBA", (64, 64), (240, 200, 120, 255)).save(out_buf, "PNG")
    out_bytes = out_buf.getvalue()

    uploads: List[bytes] = []
    submitted_prompts: List[Dict[str, Any]] = []

    class MockComfyHandler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            return

        def do_GET(self):
            if self.path == "/system_stats":
                b = b'{"system":{"os":"mock"}}'
                self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
            elif self.path.startswith("/history/"):
                pid = self.path.split("/")[-1]
                payload = {pid: {"outputs": {"9": {"images": [{"filename": "result.png", "subfolder": "", "type": "output"}]}}}}
                b = json.dumps(payload).encode("utf-8")
                self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
            elif self.path.startswith("/view"):
                self.send_response(200); self.send_header("Content-Type", "image/png"); self.send_header("Content-Length", str(len(out_bytes))); self.end_headers(); self.wfile.write(out_bytes)
            else:
                self.send_response(404); self.end_headers()

        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            if self.path == "/upload/image":
                uploads.append(raw)
                name = f"uploaded_{len(uploads)}.png"
                b = json.dumps({"name": name, "subfolder": "", "type": "input"}).encode("utf-8")
                self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
            elif self.path == "/prompt":
                submitted_prompts.append(json.loads(raw.decode("utf-8")))
                b = json.dumps({"prompt_id": "pid_mock_001"}).encode("utf-8")
                self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
            else:
                self.send_response(404); self.end_headers()

    srv = HTTPServer(("127.0.0.1", 0), MockComfyHandler)
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        monkeypatch.setenv("COMFYUI_URL", f"http://127.0.0.1:{port}")

        # 1. Workflow WITHOUT ref placeholder -> honestly declares supports_reference_image=False
        wf_no_ref = tmp_path / "wf_noref.json"
        wf_no_ref.write_text(json.dumps({"1": {"inputs": {"text": "__CURSOR_STUDIO_PROMPT__"}}}), encoding="utf-8")
        monkeypatch.setenv("COMFYUI_WORKFLOW_PATH", str(wf_no_ref))
        prov = ComfyUIProvider()
        cap_no = prov.capabilities()
        assert cap_no.available is True
        assert cap_no.supports_reference_image is False
        assert cap_no.reference_mode == "none"

        # 2. Workflow WITH ref + anchor placeholders -> honestly declares True AND uploads both images!
        wf_ref = tmp_path / "wf_ref.json"
        wf_ref.write_text(json.dumps({
            "1": {"inputs": {"text": "__CURSOR_STUDIO_PROMPT__"}},
            "2": {"inputs": {"image": "__CURSOR_STUDIO_REF_IMAGE__"}},
            "3": {"inputs": {"image": "__CURSOR_STUDIO_ANCHOR_IMAGE__"}},
        }), encoding="utf-8")
        monkeypatch.setenv("COMFYUI_WORKFLOW_PATH", str(wf_ref))
        cap_yes = prov.capabilities()
        assert cap_yes.supports_reference_image is True
        assert cap_yes.reference_mode == "upload_placeholder"

        out_p = tmp_path / "comfy_out.png"
        res = prov.generate("cute starfox", out_p, reference_images=[ref1, ref2])
        assert res.status == "generated"
        assert res.reference_images_sent == 2
        assert out_p.is_file()
        assert len(uploads) == 2
        assert ref1.read_bytes() in uploads[0]
        assert ref2.read_bytes() in uploads[1]
        sent_wf = submitted_prompts[-1]["prompt"]
        assert sent_wf["2"]["inputs"]["image"] == "uploaded_1.png"
        assert sent_wf["3"]["inputs"]["image"] == "uploaded_2.png"
    finally:
        srv.shutdown()
        srv.server_close()


# =====================================================================
# P0-5: Strict Bool Confirmation & Transactional Windows Apply/Rollback
# =====================================================================
def test_p0_5_strict_bool_confirmations_and_transactional_win_apply(tmp_path: Path, monkeypatch, finish_static_quick):
    # Redirect user state dir to tmp_path so mocked backup tests NEVER touch real user home!
    state_dir = tmp_path / "user_state"
    state_dir.mkdir()
    monkeypatch.setattr("cursor_studio.core.win_applier.get_user_state_dir", lambda: state_dir)

    # 1. Strict boolean helper rejects truthy strings & integers
    for bad in ("false", "true", "1", 1, 0, False, None, []):
        with pytest.raises(PermissionError):
            require_strict_bool_true(bad, "confirm_system", PermissionError)
    require_strict_bool_true(True, "confirm_system", PermissionError)

    # 2. Build a real packaged cursor folder in tmp_path (zero OS changes!)
    svc = StudioService(projects_root=tmp_path)
    mascot = generate_demo_mascot_image(tmp_path / "m.png", size=128)
    svc.run_quick_single_image(mascot, "win_tx", presets=["C"], platforms=["windows"], animated=False)
    finish_static_quick(svc, "win_tx")
    pdir = svc.project_dir("win_tx")
    m = ProjectManifest.load(pdir)
    src_folder = pdir / "dist" / "windows" / f"{m.ascii_name}_Static_C"

    # Mock registry backend (pure in-memory dict — NEVER touches Windows Registry!)
    class InMemoryRegBackend(_WinRegBackend):
        def __init__(self, fail_refresh_first: bool = False, fail_on_write_once: bool = False):
            self.fail_refresh_first = fail_refresh_first
            self.fail_on_write_once = fail_on_write_once
            self.scheme_name = "Windows Default"
            self.scheme_source = 2
            self.cursors: Dict[str, str] = {str(st["win_reg"]): f"C:\\Orig\\{st['win_reg']}.ani" for st in m.states}
            self.schemes: Dict[str, str] = {}
            self.refreshes = 0

        def read_current(self, states):
            return {"SchemeName": self.scheme_name, "SchemeSource": self.scheme_source, "Cursors": dict(self.cursors)}

        def write_scheme(self, scheme_name, scheme_source, cursors, ordered_paths=None):
            if self.fail_on_write_once:
                self.fail_on_write_once = False
                # Partially mutate before failing to prove rollback restores everything!
                self.scheme_name = "PARTIAL_CORRUPT"
                self.cursors["Arrow"] = "C:\\PARTIAL\\broken.ani"
                raise OSError("Simulated mid-apply registry write failure")
            self.scheme_name = scheme_name
            self.scheme_source = scheme_source
            self.cursors = dict(cursors)
            if ordered_paths is not None and scheme_name:
                self.schemes[scheme_name] = ",".join(ordered_paths)

        def refresh_cursors(self) -> bool:
            self.refreshes += 1
            if self.fail_refresh_first:
                self.fail_refresh_first = False
                return False
            return True

    # 2a. Mid-apply failure triggers AUTOMATIC transactional rollback!
    fail_reg = InMemoryRegBackend(fail_on_write_once=True)
    orig_snapshot = dict(fail_reg.cursors)
    with pytest.raises(RuntimeError, match=r"automatic rollback executed \(rollback_ok=True"):
        apply_windows_cursor_folder(
            source_folder=src_folder,
            scheme_name="win_tx Static C",
            install_subdir="win_tx_Static_C",
            states=m.states,
            confirm_system=True,
            install_root=tmp_path / "installed_fail",
            backend=fail_reg,
            check_os_runtime=False,
        )
    assert fail_reg.scheme_name == "Windows Default"
    assert fail_reg.cursors == orig_snapshot
    assert fail_reg.refreshes >= 1

    # 2b. Pre-flight blocks corrupt .ani BEFORE modifying registry!
    corrupt_dir = tmp_path / "corrupt_pack"
    corrupt_dir.mkdir()
    for f in src_folder.iterdir():
        (corrupt_dir / f.name).write_bytes(f.read_bytes())
    (corrupt_dir / str(m.states[0]["file"])).write_bytes(b"NOT_A_VALID_ANI")
    clean_reg = InMemoryRegBackend()
    with pytest.raises(RuntimeError, match="Pre-flight check failed"):
        apply_windows_cursor_folder(
            source_folder=corrupt_dir,
            scheme_name="bad",
            install_subdir="bad_sub",
            states=m.states,
            confirm_system=True,
            install_root=tmp_path / "installed_bad",
            backend=clean_reg,
            check_os_runtime=False,
        )
    assert clean_reg.cursors == orig_snapshot

    # 2c. Successful mocked apply passes preflight, backup, install & post-apply read-back verification!
    ok_reg = InMemoryRegBackend()
    res = apply_windows_cursor_folder(
        source_folder=src_folder,
        scheme_name="win_tx Static C",
        install_subdir="win_tx_Static_C",
        states=m.states,
        confirm_system=True,
        install_root=tmp_path / "installed_ok",
        backend=ok_reg,
        check_os_runtime=False,
    )
    assert res["applied"] is True
    assert res["preflight"]["ok"] is True
    assert res["post_verify"]["ok"] is True
    assert res["post_verify"]["matched_slots"] == 17
    assert Path(res["backup_file"]).is_file()

    # 2d. Mocked SoftCursor backup & restore (zero OS mutation!)
    trails_state = {"val": 0}
    with pytest.raises(PermissionError):
        set_softcursor_mode("enable", confirm_system="false")
    en = set_softcursor_mode(
        "enable",
        confirm_system=True,
        get_trails_fn=lambda: trails_state["val"],
        set_trails_fn=lambda v: (trails_state.__setitem__("val", v) or True),
    )
    assert en["ok"] is True and trails_state["val"] == -1 and Path(en["backup_file"]).is_file()
    rs = set_softcursor_mode(
        "restore",
        confirm_system=True,
        get_trails_fn=lambda: trails_state["val"],
        set_trails_fn=lambda v: (trails_state.__setitem__("val", v) or True),
    )
    assert rs["ok"] is True and trails_state["val"] == 0

    # 3. Web API MUST reject confirm_system="false" and confirm_paid="false" with HTTP 403!
    server = create_server("127.0.0.1", 0, projects_root=tmp_path)
    port = server.server_address[1]
    th = threading.Thread(target=server.serve_forever, daemon=True)
    th.start()
    base = f"http://127.0.0.1:{port}"
    try:
        for ep, body in [
            (f"{base}/api/projects/win_tx/apply", {"preset": "C", "mode": "static", "confirm_system": "false"}),
            (f"{base}/api/system/restore", {"confirm_system": "false"}),
            (f"{base}/api/system/softcursor", {"action": "enable", "confirm_system": 1}),
        ]:
            req = urllib.request.Request(ep, data=json.dumps(body).encode("utf-8"), headers={"Content-Type": "application/json"}, method="POST")
            with pytest.raises(urllib.error.HTTPError) as ei:
                urllib.request.urlopen(req)
            assert ei.value.code == 403
    finally:
        server.shutdown()
        server.server_close()


# =====================================================================
# P0-6: Duplicate Project Overwrite Protection & Chinese ASCII Uniqueness
# =====================================================================
def test_p0_6_duplicate_project_protection_and_chinese_ascii_uniqueness(tmp_path: Path):
    svc = StudioService(projects_root=tmp_path)
    mascot = generate_demo_mascot_image(tmp_path / "m.png", size=128)

    r1 = svc.init_project("same_name", mascot)
    assert r1["project_name"] == "same_name"

    # Duplicate without overwrite=True MUST raise FileExistsError
    with pytest.raises(FileExistsError):
        svc.init_project("same_name", mascot)

    # Explicit overwrite=True succeeds cleanly
    r2 = svc.init_project("same_name", mascot, display_title="Updated", overwrite=True)
    assert r2["manifest"]["display_title"] == "Updated"

    # Distinct Chinese project names MUST produce distinct pure-ASCII identifiers!
    zh1 = svc.init_project("黍", mascot)
    zh2 = svc.init_project("龙", mascot)
    assert zh1["ascii_name"] != zh2["ascii_name"]
    assert all(ord(c) < 128 for c in zh1["ascii_name"])
    assert all(ord(c) < 128 for c in zh2["ascii_name"])
    assert ascii_slug("黍") != ascii_slug("龙")


# =====================================================================
# P1-7: Full-Frame, All-Tier PNG Decode & Chunk CRC32 Verification
# =====================================================================
def test_p1_7_ani_full_frame_all_tier_png_decode_and_crc32_verification(tmp_path: Path, finish_static_quick):
    # Create a valid 6-frame .ani with distinct colored frames
    frames = [Image.new("RGBA", (256, 256), (40 * i, 120, 200, 255)) for i in range(6)]
    ani_bytes = encode_ani_from_frames(frames, (16.0, 16.0), fps=12)
    ani_p = tmp_path / "good.ani"
    ani_p.write_bytes(ani_bytes)

    ok, info = verify_ani_structure(ani_p)
    assert ok is True
    assert info["frames_checked"] == 6
    assert info["tiers_checked"] == 6 * 7  # ALL 6 frames x ALL 7 size tiers!
    assert info["png_chunks_verified"] >= 6 * 7 * 3

    # Corrupt a single CRC byte inside MIDDLE frame (frame index 3 of 6) -> MUST FAIL!
    ba = bytearray(ani_bytes)
    # Locate the 4th 'icon' chunk inside LIST:fram (0-indexed frame 3)
    search_pos = 0
    for _ in range(4):
        idx = ba.find(b"icon", search_pos)
        assert idx != -1
        search_pos = idx + 4
    # Inside frame 3's icon payload, find the first 'IHDR' chunk and flip 1 bit in its CRC32
    ihdr_idx = ba.find(b"IHDR", search_pos)
    assert ihdr_idx != -1
    # IHDR length is 13 bytes -> CRC starts at ihdr_idx + 4 + 13 = ihdr_idx + 17
    ba[ihdr_idx + 17] ^= 0xFF
    bad_p = tmp_path / "corrupt_frame3.ani"
    bad_p.write_bytes(bytes(ba))

    ok2, info2 = verify_ani_structure(bad_p)
    assert ok2 is False
    assert "Frame 3" in info2["error"]
    assert "CRC32" in info2["error"]

    # Also test macOS .cape PNG chunk CRC32 corruption detection
    svc = StudioService(projects_root=tmp_path)
    mascot = generate_demo_mascot_image(tmp_path / "m.png", size=128)
    svc.run_quick_single_image(mascot, "cape_crc", presets=["C"], platforms=["macos"], animated=False)
    finish_static_quick(svc, "cape_crc")
    cape_p = next((svc.project_dir("cape_crc") / "dist" / "macos").glob("*.cape"))
    ok_c, info_c = verify_cape_structure(cape_p)
    assert ok_c is True and info_c["png_chunks_verified"] > 0

    cape_ba = bytearray(cape_p.read_bytes())
    c_ihdr = cape_ba.find(b"IHDR")
    assert c_ihdr != -1
    cape_ba[c_ihdr + 17] ^= 0xFF
    bad_cape = tmp_path / "bad.cape"
    bad_cape.write_bytes(bytes(cape_ba))
    ok_c2, info_c2 = verify_cape_structure(bad_cape)
    assert ok_c2 is False and "CRC32" in info_c2["error"]


# =====================================================================
# P1-8: Incremental Packaging Cache & Rework Downstream Invalidation
# =====================================================================
def test_p1_8_incremental_packaging_cache_and_rework_invalidation(tmp_path: Path):
    svc = StudioService(projects_root=tmp_path)
    mascot = generate_demo_mascot_image(tmp_path / "m.png", size=160)
    svc.init_project("inc_pkg", mascot, n_frames=6, fps=12)
    svc.approve_stage("inc_pkg", "planned", confirmed=True)
    svc.import_pilot_sheet("inc_pkg", _make_2x1_sheet(mascot, tmp_path / "p.png"))
    svc.approve_stage("inc_pkg", "pilot_approved", confirmed=True)

    pdir = svc.project_dir("inc_pkg")
    m = ProjectManifest.load(pdir)
    for st in m.states:
        Image.open(mascot).convert("RGBA").resize((192, 192)).save(pdir / "stickers_static" / f"{st['id']:02d}_{st['key']}.png")

    svc.build_static("inc_pkg")
    svc.approve_stage("inc_pkg", "static_approved", confirmed=True)
    svc.build_animated("inc_pkg")
    svc.approve_stage("inc_pkg", "animated_approved", confirmed=True)

    # First package: 17 Windows .ani + 1 macOS .cape = 18 items built, 0 cached
    p1 = svc.package_project("inc_pkg", presets=["C"], platforms=["windows", "macos"], mode="animated")
    assert p1["packaged_count"] == 18
    assert p1["cached_count"] == 0

    # Second package with no changes: 0 built, 18 cached!
    p2 = svc.package_project("inc_pkg", presets=["C"], platforms=["windows", "macos"], mode="animated")
    assert p2["packaged_count"] == 0
    assert p2["cached_count"] == 18

    # Rework ONLY #2 Help -> downstream invalidated & stage rolls back to static_ready
    alt = Image.open(mascot).convert("RGBA").transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    alt_p = tmp_path / "alt_help.png"
    alt.save(alt_p)
    rep = svc.replace_single_state("inc_pkg", "Help", alt_p)
    assert rep["stage"] == "static_ready"

    # Incremental static -> animated -> package rebuilds ONLY Help (+ macOS cape)!
    bs = svc.build_static("inc_pkg")
    assert bs["rendered_states"] == ["Help"] and len(bs["cached_states"]) == 16
    svc.approve_stage("inc_pkg", "static_approved", confirmed=True)

    ba = svc.build_animated("inc_pkg")
    assert ba["rendered_states"] == ["Help"] and len(ba["cached_states"]) == 16
    svc.approve_stage("inc_pkg", "animated_approved", confirmed=True)

    p3 = svc.package_project("inc_pkg", presets=["C"], platforms=["windows", "macos"], mode="animated")
    assert p3["packaged_count"] == 2
    assert set(p3["packaged_items"]) == {"win:animated:C:Help", "mac:animated:C"}
    assert p3["cached_count"] == 16


# =====================================================================
# P1-9: Exact GIF Loop Duration & Transparent Background Option
# =====================================================================
def test_p1_9_exact_gif_loop_duration_and_transparent_export(tmp_path: Path):
    # Exact centisecond distribution: 24 frames @ 12 FPS == exact 2000 ms (NOT 1920 ms!)
    durs = compute_gif_frame_durations_ms(24, 12)
    assert len(durs) == 24
    assert sum(durs) == 2000
    assert all(d % 10 == 0 for d in durs)

    # Create RGBA frames with transparent corners and a colored center square
    frames = []
    for i in range(24):
        fr = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        for y in range(16, 48):
            for x in range(16, 48):
                fr.putpixel((x, y), (220, 120 + i * 3, 60, 255))
        frames.append(fr)

    # 1. Transparent GIF
    t_gif = tmp_path / "sticker_transparent.gif"
    save_animated_gif(frames, t_gif, size=64, fps=12, transparent=True)
    im_t = Image.open(t_gif)
    assert im_t.n_frames == 24
    assert "transparency" in im_t.info
    total_ms = 0
    for i in range(im_t.n_frames):
        im_t.seek(i)
        total_ms += int(im_t.info.get("duration", 0))
    assert total_ms == 2000
    im_t.seek(0)
    rgba0 = im_t.convert("RGBA")
    assert rgba0.getpixel((0, 0))[3] == 0  # Transparent background!
    assert rgba0.getpixel((32, 32))[3] == 255  # Opaque subject!

    # 2. Opaque GIF
    o_gif = tmp_path / "sticker_opaque.gif"
    save_animated_gif(frames, o_gif, size=64, fps=12, transparent=False)
    im_o = Image.open(o_gif)
    im_o.seek(0)
    assert im_o.convert("RGBA").getpixel((0, 0))[3] == 255


# =====================================================================
# P1-10: Web Eye Annotator, Hotspot Preview, Async Progress & Cancel
# =====================================================================
def test_p1_10_web_eye_annotator_hotspot_preview_and_async_jobs_cancel(tmp_path: Path):
    # 1. Cooperative TaskManager cancellation unit test
    tm = TaskManager()
    started = threading.Event()

    def slow_job(cb, ev):
        started.set()
        for i in range(50):
            cb(i, 50, f"Step {i}")
            time.sleep(0.02)
        return {"done": True}

    j = tm.submit("test_slow", "p", slow_job)
    assert started.wait(timeout=10.0)
    tm.cancel(j["job_id"])
    deadline = time.monotonic() + float(os.environ.get("CURSOR_STUDIO_TEST_TIMEOUT", "30"))
    snap = tm.get(j["job_id"])
    while time.monotonic() < deadline and snap["status"] not in ("cancelled", "completed", "failed"):
        time.sleep(0.05)
        snap = tm.get(j["job_id"])
    assert snap["status"] == "cancelled"

    # 2. Web API endpoints: async /api/jobs, /eyes/<state>, /hotspot/<state>, /hotspot-image/<state>
    server = create_server("127.0.0.1", 0, projects_root=tmp_path)
    port = server.server_address[1]
    th = threading.Thread(target=server.serve_forever, daemon=True)
    th.start()
    base = f"http://127.0.0.1:{port}"
    try:
        mascot = generate_demo_mascot_image(tmp_path / "w.png", size=160)
        b64 = "data:image/png;base64," + base64.b64encode(mascot.read_bytes()).decode("ascii")
        st, job = _http_json(
            f"{base}/api/jobs",
            method="POST",
            payload={
                "kind": "quick",
                "project_name": "web_p10",
                "image_b64": b64,
                "filename": "w.png",
                "presets": ["C"],
                "platforms": ["windows"],
                "animated": False,
                "pointer_only": False,
            },
        )
        assert st == 202 and job["job_id"]

        # P1-5: Dynamic monotonic-deadline polling (configurable via CURSOR_STUDIO_TEST_TIMEOUT)
        final_snap = _wait_for_job(base, job["job_id"])
        assert final_snap["status"] == "completed", f"Quick job failed: {final_snap}"
        assert final_snap["progress"] == 100
        assert final_snap["result"]["awaiting_approval"] == "planned"
        for gate in ("planned", "pilot_approved", "static_approved"):
            _http_json(f"{base}/api/projects/web_p10/approve", method="POST", payload={"stage": gate, "confirmed": True})
            _, step = _http_json(f"{base}/api/jobs", method="POST", payload={"kind": "quick_next", "project_name": "web_p10"})
            assert _wait_for_job(base, step["job_id"])["status"] == "completed"

        # Eye annotator GET & override save (test BOTH 3-element [x,y,r] compatibility AND real animate execution!)
        _, eye_info = _http_json(f"{base}/api/projects/web_p10/eyes/Normal")
        assert eye_info["sticker_exists"] is True
        assert isinstance(eye_info["auto_eyes_256"], list)

        _http_json(f"{base}/api/projects/web_p10/plan", method="POST", payload={"fps": 12, "n_frames": 4, "eye_overrides": {"Normal": [[96, 110, 10], [156, 110, 10]]}})
        _, eye_info2 = _http_json(f"{base}/api/projects/web_p10/eyes/Normal")
        assert eye_info2["override_eyes_256"] == [[96, 110, 10], [156, 110, 10]]

        # Running animate with 3-element eye_overrides MUST succeed without IndexError!
        st_a, job_a = _http_json(f"{base}/api/jobs", method="POST", payload={"kind": "animate", "project_name": "web_p10", "force": False})
        assert st_a == 202
        anim_snap = _wait_for_job(base, job_a["job_id"])
        assert anim_snap["status"] == "completed", f"Animate with eye override failed: {anim_snap}"

        # Hotspot preview JSON + dynamic 256x256 PNG for preset E
        _, hs = _http_json(f"{base}/api/projects/web_p10/hotspot/Normal?preset=E")
        assert hs["preset"] == "E" and hs["pointer_box_256"] == 164
        with urllib.request.urlopen(f"{base}/api/projects/web_p10/hotspot-image/Normal?preset=E") as r:
            im = Image.open(io.BytesIO(r.read()))
            assert im.size == (256, 256)
    finally:
        server.shutdown()
        server.server_close()


# =====================================================================
# P1-11: Pure-Stdlib .env Loader
# =====================================================================
def test_p1_11_dotenv_loader_and_non_override(tmp_path: Path, monkeypatch):
    parsed = parse_dotenv_lines(
        '# comment\n'
        'export CURSOR_TEST_A="hello world"\n'
        "CURSOR_TEST_B='single'\n"
        "CURSOR_TEST_C=plain # inline comment\n"
    )
    assert parsed == {
        "CURSOR_TEST_A": "hello world",
        "CURSOR_TEST_B": "single",
        "CURSOR_TEST_C": "plain",
    }

    env_file = tmp_path / ".env"
    env_file.write_text("CS_DOTENV_X=from_file\nCS_DOTENV_KEEP=from_file\n", encoding="utf-8")
    monkeypatch.delenv("CS_DOTENV_X", raising=False)
    monkeypatch.setenv("CS_DOTENV_KEEP", "already_exported")

    loaded = load_dotenv_files(extra_dirs=[tmp_path], override=False)
    assert loaded.get("CS_DOTENV_X") == "from_file"
    assert "CS_DOTENV_KEEP" not in loaded
    assert Path(env_file).is_file()


def test_p0_2_gemini_capabilities_safe_without_google_namespace_package(monkeypatch):
    """In a clean venv without `google`, importlib.util.find_spec('google.genai') raises ModuleNotFoundError."""
    from cursor_studio.providers.gemini import GeminiProvider

    def _raise_missing(name: str):
        raise ModuleNotFoundError("No module named 'google'")

    monkeypatch.setattr("importlib.util.find_spec", _raise_missing)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    cap = GeminiProvider().capabilities()
    assert cap.available is False
    assert "google-genai" in cap.reason
