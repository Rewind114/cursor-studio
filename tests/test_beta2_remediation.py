"""
Cursor Studio V1 Beta 2 Third-Round Remediation Regression Suite:
Covers every P0 (1-4) and P1 (5-10) item using isolated temporary workspaces and
mocked system backends (ZERO real Windows registry changes, ZERO paid API calls).
"""

from __future__ import annotations

import base64
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, Optional
from PIL import Image
import pytest

from cursor_studio.core.layout_engine import WIN_SIZES
from cursor_studio.core.quick_variants import generate_demo_mascot_image
from cursor_studio.core.verifier import verify_ani_windows_runtime
from cursor_studio.core.win_applier import _WinRegBackend, apply_windows_cursor_folder
from cursor_studio.core.win_packager import encode_ani_from_frames
from cursor_studio.paths import get_repo_root, get_web_static_dir
from cursor_studio.schema import ProjectManifest, StageTransitionError
from cursor_studio.services import StudioService
from cursor_studio.services.task_manager import ProjectBusyError, TaskManager
from cursor_studio.web.server import create_server


def _http_json(url: str, method: str = "GET", payload: Any = None, timeout: float = 60.0):
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"} if data is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, json.loads(r.read().decode("utf-8"))


def _wait_for_job(base_url: str, job_id: str, timeout_s: Optional[float] = None) -> Dict[str, Any]:
    limit = timeout_s if timeout_s is not None else float(os.environ.get("CURSOR_STUDIO_TEST_TIMEOUT", "120"))
    deadline = time.monotonic() + limit
    last: Dict[str, Any] = {}
    while time.monotonic() < deadline:
        _, snap = _http_json(f"{base_url}/api/jobs/{job_id}")
        last = snap
        if snap.get("status") in ("completed", "failed", "cancelled"):
            return snap
        time.sleep(0.08)
    raise TimeoutError(f"Job {job_id} timed out after {limit:.1f}s (last={last})")


# =====================================================================
# P0-1: Unified Overwrite Protection Across init / quick / demo / Web API
# =====================================================================
def test_b2_p0_1_quick_and_demo_duplicate_name_protection(tmp_path: Path):
    svc = StudioService(projects_root=tmp_path)
    mascot = generate_demo_mascot_image(tmp_path / "m.png", size=128)

    # 1. Quick creates project cleanly the first time
    svc.run_quick_single_image(mascot, "dup_quick", presets=["C"], platforms=["windows"], animated=False, include_pointer_only=False)
    sentinel = svc.project_dir("dup_quick") / "user_notes.txt"
    sentinel.write_text("KEEP_ME", encoding="utf-8")

    # Default overwrite=False AND truthy non-bools MUST refuse overwrite & preserve files!
    for bad_ow in (False, "false", "true", 1, None):
        with pytest.raises(FileExistsError):
            svc.run_quick_single_image(mascot, "dup_quick", presets=["C"], platforms=["windows"], animated=False, overwrite=bad_ow)
    assert sentinel.read_text(encoding="utf-8") == "KEEP_ME"

    # Explicit overwrite=True replaces project cleanly
    svc.run_quick_single_image(mascot, "dup_quick", presets=["C"], platforms=["windows"], animated=False, include_pointer_only=False, overwrite=True)
    assert not sentinel.exists()

    # 2. Demo default overwrite=False refuses to clobber existing project
    svc.init_project("dup_demo", mascot)
    demo_marker = svc.project_dir("dup_demo") / "custom_work.txt"
    demo_marker.write_text("DO_NOT_DELETE", encoding="utf-8")
    with pytest.raises(FileExistsError):
        svc.run_offline_demo(project_name="dup_demo", presets=["C"], platforms=["windows"], include_pointer_only=False)
    assert demo_marker.read_text(encoding="utf-8") == "DO_NOT_DELETE"

    # 3. Never recursively delete a non-project directory even with overwrite=True!
    non_proj = tmp_path / "random_folder"
    non_proj.mkdir()
    important_file = non_proj / "precious.txt"
    important_file.write_text("SACRED", encoding="utf-8")
    with pytest.raises(PermissionError):
        svc.init_project("random_folder", mascot, overwrite=True)
    assert important_file.read_text(encoding="utf-8") == "SACRED"

    # 4. Web API /api/projects/quick, /api/demo, and /api/jobs MUST default to overwrite=False (409 Conflict)
    server = create_server("127.0.0.1", 0, projects_root=tmp_path)
    port = server.server_address[1]
    th = threading.Thread(target=server.serve_forever, daemon=True)
    th.start()
    base = f"http://127.0.0.1:{port}"
    try:
        b64 = "data:image/png;base64," + base64.b64encode(mascot.read_bytes()).decode("ascii")
        for ep, body in [
            (f"{base}/api/projects/quick", {"project_name": "dup_quick", "image_b64": b64, "filename": "m.png", "animated": False}),
            (f"{base}/api/projects/quick", {"project_name": "dup_quick", "image_b64": b64, "filename": "m.png", "animated": False, "overwrite": "false"}),
            (f"{base}/api/demo", {"project_name": "dup_demo", "presets": ["C"], "platforms": ["windows"]}),
            (f"{base}/api/jobs", {"kind": "demo", "project_name": "dup_demo", "presets": ["C"], "platforms": ["windows"]}),
            (f"{base}/api/jobs", {"kind": "quick", "project_name": "dup_quick", "image_b64": b64, "filename": "m.png", "overwrite": "true"}),
        ]:
            req = urllib.request.Request(ep, data=json.dumps(body).encode("utf-8"), headers={"Content-Type": "application/json"}, method="POST")
            with pytest.raises(urllib.error.HTTPError) as ei:
                urllib.request.urlopen(req)
            assert ei.value.code == 409, f"Expected 409 Conflict for {ep}, got {ei.value.code}"
    finally:
        server.shutdown()
        server.server_close()


# =====================================================================
# P0-2: Static-Packaged Project MUST Reject Unapproved Animated Packaging
# =====================================================================
def test_b2_p0_2_static_packaged_rejects_unapproved_animated_package(tmp_path: Path, finish_static_quick):
    svc = StudioService(projects_root=tmp_path)
    mascot = generate_demo_mascot_image(tmp_path / "m.png", size=128)

    # Complete static-only flow -> reaches stage == "packaged" with static_approved ONLY
    res = svc.run_quick_single_image(
        mascot,
        "static_only_proj",
        presets=["C"],
        platforms=["windows"],
        animated=False,
        include_pointer_only=False,
    )
    assert res["awaiting_approval"] == "planned"
    res = finish_static_quick(svc, "static_only_proj")
    assert res["verification"]["overall_passed"] is True
    st = svc.get_project_status("static_only_proj")
    assert st["manifest"]["stage"] == "packaged"
    assert st["valid_gates"]["static_approved"] is True
    assert st["valid_gates"]["animated_approved"] is False

    # Attempting animated packaging while stage == "packaged" MUST be rejected!
    with pytest.raises(StageTransitionError, match="animated_approved"):
        svc.package_project("static_only_proj", presets=["C"], platforms=["windows"], mode="animated")

    # Even after running build_animated (now animated_ready), still MUST reject before Gate 4 approval!
    svc.update_plan("static_only_proj", {"n_frames": 4, "fps": 12})
    svc.build_animated("static_only_proj")
    assert svc.get_project_status("static_only_proj")["manifest"]["stage"] == "animated_ready"
    with pytest.raises(StageTransitionError, match="animated_approved"):
        svc.package_project("static_only_proj", presets=["C"], platforms=["windows"], mode="animated")

    # After explicit Gate 4 approval, animated packaging succeeds cleanly!
    svc.approve_stage("static_only_proj", "animated_approved", confirmed=True)
    pkg = svc.package_project("static_only_proj", presets=["C"], platforms=["windows"], mode="animated")
    assert pkg["stage"] == "packaged" and pkg["mode"] == "Animated"


# =====================================================================
# P0-3: Windows Readback 0/17 MUST Fail + Rollback Preserves Old Files Byte-for-Byte
# =====================================================================
def test_b2_p0_3_windows_readback_0_of_17_fails_and_rolls_back_registry_and_files(tmp_path: Path, monkeypatch, finish_static_quick):
    state_dir = tmp_path / "user_state"
    state_dir.mkdir()
    monkeypatch.setattr("cursor_studio.core.win_applier.get_user_state_dir", lambda: state_dir)

    svc = StudioService(projects_root=tmp_path)
    mascot = generate_demo_mascot_image(tmp_path / "m.png", size=128)
    svc.run_quick_single_image(mascot, "win_rb", presets=["C"], platforms=["windows"], animated=False, include_pointer_only=False)
    finish_static_quick(svc, "win_rb")
    pdir = svc.project_dir("win_rb")
    m = ProjectManifest.load(pdir)
    src_folder = pdir / "dist" / "windows" / f"{m.ascii_name}_Static_C"

    install_root = tmp_path / "installed_root"
    install_subdir = "win_rb_Static_C"
    dst_dir = install_root / install_subdir
    dst_dir.mkdir(parents=True)

    # Pre-populate destination with distinct original files to verify byte-exact file rollback!
    original_files: Dict[str, bytes] = {}
    for st in m.states:
        fname = str(st["file"])
        old_payload = f"ORIGINAL_CURSOR_CONTENT_{st['id']:02d}_{fname}".encode("utf-8")
        (dst_dir / fname).write_bytes(old_payload)
        original_files[fname] = old_payload

    class ZeroReadbackBackend(_WinRegBackend):
        """Simulates writes appearing to succeed, while post-apply readback returns 0/17 matching slots!"""
        def __init__(self):
            self.scheme_name = "Windows Default"
            self.scheme_source = 2
            self.cursors = {str(st["win_reg"]): f"C:\\Old\\{st['win_reg']}.ani" for st in m.states}
            self.writes = 0
            self.refreshes = 0
            self.read_calls = 0

        def read_current(self, states):
            self.read_calls += 1
            # Return pre-existing snapshot before write_scheme,
            # then return completely empty/stale slots on post-apply readback (writes == 1 -> 0/17)!
            if self.writes == 1:
                return {"SchemeName": "WRONG_SCHEME", "SchemeSource": 2, "Cursors": {str(st["win_reg"]): "" for st in states}}
            return {"SchemeName": self.scheme_name, "SchemeSource": self.scheme_source, "Cursors": dict(self.cursors)}

        def write_scheme(self, scheme_name, scheme_source, cursors, ordered_paths=None):
            self.writes += 1
            self.scheme_name = scheme_name
            self.scheme_source = scheme_source
            self.cursors = dict(cursors)

        def refresh_cursors(self) -> bool:
            self.refreshes += 1
            return True

    reg = ZeroReadbackBackend()
    orig_reg_cursors = dict(reg.cursors)

    # MUST fail on 0/17 readback and roll back BOTH registry AND every overwritten file!
    with pytest.raises(RuntimeError, match="0/17"):
        apply_windows_cursor_folder(
            source_folder=src_folder,
            scheme_name="win_rb Static C",
            install_subdir=install_subdir,
            states=m.states,
            confirm_system=True,
            install_root=install_root,
            backend=reg,
            check_os_runtime=False,
        )

    # Registry MUST be restored back to Windows Default + original paths!
    assert reg.scheme_name == "Windows Default"
    assert reg.cursors == orig_reg_cursors
    assert reg.writes == 2  # 1 apply write + 1 rollback restore write

    # Every single pre-existing file in dst_dir MUST be byte-for-byte identical to before apply!
    for fname, expected_bytes in original_files.items():
        actual = (dst_dir / fname).read_bytes()
        assert actual == expected_bytes, f"File {fname} was NOT restored to its original content after rollback!"

    # Also test rollback when dst_dir did NOT exist beforehand -> no orphan files left behind!
    fresh_subdir = "win_rb_fresh_sub"
    reg2 = ZeroReadbackBackend()
    with pytest.raises(RuntimeError, match="0/17"):
        apply_windows_cursor_folder(
            source_folder=src_folder,
            scheme_name="win_rb Static C",
            install_subdir=fresh_subdir,
            states=m.states,
            confirm_system=True,
            install_root=install_root,
            backend=reg2,
            check_os_runtime=False,
        )
    assert not (install_root / fresh_subdir).exists()


# =====================================================================
# P0-4: Single-State Rework Marks Old Packages Stale & Blocks Unrebuilt Approvals
# =====================================================================
def test_b2_p0_4_rework_marks_old_package_stale_and_blocks_unrebuilt_confirm(tmp_path: Path):
    svc = StudioService(projects_root=tmp_path)
    mascot = generate_demo_mascot_image(tmp_path / "m.png", size=144)

    # Build a complete animated + packaged project (fast 4-frame pack)
    svc.init_project("stale_test", mascot, n_frames=4, fps=12)
    svc.approve_stage("stale_test", "planned", confirmed=True)
    pdir = svc.project_dir("stale_test")

    pilot = Image.new("RGBA", (320, 160), (255, 0, 255, 255))
    im_s = Image.open(mascot).convert("RGBA").resize((120, 120))
    pilot.paste(im_s, (20, 20), im_s)
    pilot.paste(im_s.transpose(Image.Transpose.FLIP_LEFT_RIGHT), (180, 20), im_s.transpose(Image.Transpose.FLIP_LEFT_RIGHT))
    pilot_p = tmp_path / "pilot.png"
    pilot.save(pilot_p)
    svc.import_pilot_sheet("stale_test", pilot_p)
    svc.approve_stage("stale_test", "pilot_approved", confirmed=True)

    m = ProjectManifest.load(pdir)
    for st in m.states:
        im_s.save(pdir / "stickers_static" / f"{st['id']:02d}_{st['key']}.png")

    svc.build_static("stale_test")
    svc.approve_stage("stale_test", "static_approved", confirmed=True)
    svc.build_animated("stale_test")
    svc.approve_stage("stale_test", "animated_approved", confirmed=True)
    svc.package_project("stale_test", presets=["C"], platforms=["windows", "macos"], mode="animated")

    # Baseline verification MUST pass with freshness == "passed"
    v_ok = svc.verify_project("stale_test")
    assert v_ok["overall_passed"] is True
    assert v_ok["freshness"]["status"] == "passed"

    # Single-state rework on #2 Help while old previews & dist packages still sit on disk!
    alt_p = tmp_path / "alt_help.png"
    im_s.transpose(Image.Transpose.FLIP_LEFT_RIGHT).save(alt_p)
    rep = svc.replace_single_state("stale_test", "Help", alt_p)
    assert "static" in rep["stale_artifacts"]
    assert "animated" in rep["stale_artifacts"]
    assert "package_animated" in rep["stale_artifacts"]

    # 1. Old package in dist/ MUST be explicitly marked stale and FAIL verification!
    v_stale = svc.verify_project("stale_test")
    assert v_stale["overall_passed"] is False
    assert v_stale["freshness"]["status"] == "stale"
    assert len(v_stale["freshness"]["stale_packages"]) >= 2

    # 2. Cannot confirm static_approved WITHOUT rebuilding static previews first!
    with pytest.raises(StageTransitionError, match="rebuild required|stale"):
        svc.approve_stage("stale_test", "static_approved", confirmed=True)

    # 3. Cannot apply stale package to Windows!
    with pytest.raises(StageTransitionError):
        svc.apply_project("stale_test", preset="C", mode="animated", confirm_system=True)

    # 4. Rebuild static -> static_approved now passes, BUT animated_approved STILL blocked until build_animated!
    svc.build_static("stale_test")
    svc.approve_stage("stale_test", "static_approved", confirmed=True)
    with pytest.raises(StageTransitionError):
        svc.approve_stage("stale_test", "animated_approved", confirmed=True)

    # 5. Rebuild animated -> edit eye_overrides -> animated_approved STILL blocked until re-animated!
    svc.build_animated("stale_test")
    svc.update_plan("stale_test", {"eye_overrides": {"Normal": [[90, 110, 10, 10], [160, 110, 10, 10]]}})
    with pytest.raises(StageTransitionError, match="rebuild required|stale"):
        svc.approve_stage("stale_test", "animated_approved", confirmed=True)

    # 6. Rebuild animated -> approve Gate 4 -> repackage -> verification passes fresh!
    svc.build_animated("stale_test")
    svc.approve_stage("stale_test", "animated_approved", confirmed=True)
    svc.package_project("stale_test", presets=["C"], platforms=["windows", "macos"], mode="animated")
    v_fresh = svc.verify_project("stale_test")
    assert v_fresh["overall_passed"] is True
    assert v_fresh["freshness"]["status"] == "passed"


# =====================================================================
# P1-7: Per-Project Mutual Exclusion for Concurrent Background Writes
# =====================================================================
def test_b2_p1_7_per_project_mutex_blocks_concurrent_background_writes(tmp_path: Path):
    tm = TaskManager()
    gate = threading.Event()
    started = threading.Event()

    def blocker(cb, ev):
        started.set()
        gate.wait(timeout=10.0)
        return {"ok": True}

    j1 = tm.submit("animate", "proj_a", blocker)
    assert started.wait(timeout=5.0)

    # Second concurrent job on SAME project MUST raise ProjectBusyError!
    with pytest.raises(ProjectBusyError):
        tm.submit("package", "proj_a", lambda cb, ev: {"ok": True})

    # Concurrent job on a DIFFERENT project MUST succeed!
    j_other = tm.submit("animate", "proj_b", lambda cb, ev: {"ok": True})
    assert j_other["job_id"] != j1["job_id"]

    # Release first job -> wait completion -> subsequent job on proj_a now succeeds!
    gate.set()
    deadline = time.monotonic() + 10.0
    while time.monotonic() < deadline and tm.get(j1["job_id"])["status"] not in ("completed", "failed"):
        time.sleep(0.02)
    assert tm.get(j1["job_id"])["status"] == "completed"

    j2 = tm.submit("package", "proj_a", lambda cb, ev: {"ok": True})
    assert j2["job_id"]


# =====================================================================
# P1-8: Atomic project.json Write & Corruption Auto-Recovery
# =====================================================================
def test_b2_p1_8_atomic_project_json_and_corruption_recovery(tmp_path: Path):
    pdir = tmp_path / "atomic_proj"
    pdir.mkdir()
    m = ProjectManifest(project_name="atomic_proj", ascii_name="atomic_proj", display_title="V1")
    m.save(pdir)

    m.display_title = "V2_Stable"
    m.save(pdir)  # First backup created from V1; now save V3 so .bak holds V2_Stable!
    m.display_title = "V3_Latest"
    m.save(pdir)

    assert (pdir / "project.json").is_file()
    assert (pdir / "project.json.bak").is_file()
    # Zero leftover temp files
    assert not list(pdir.glob(".project.json.tmp.*"))

    # Simulate abrupt crash / power-loss truncating project.json!
    (pdir / "project.json").write_text('{"project_name": "atomic_proj", "broken": ', encoding="utf-8")

    recovered = ProjectManifest.load(pdir)
    assert recovered.project_name == "atomic_proj"
    assert recovered.display_title == "V2_Stable"
    assert any(ev.get("action") == "recovered_manifest" for ev in recovered.history)
    # Quarantined corrupt file preserved & primary project.json healed!
    assert list(pdir.glob("project.json.corrupt.*"))
    assert json.loads((pdir / "project.json").read_text(encoding="utf-8"))["display_title"] == "V2_Stable"


# =====================================================================
# P1-9: Windows In-Memory Cursor Hotspot Verification (GetIconInfo)
# =====================================================================
def test_b2_p1_9_windows_in_memory_hotspot_verification(tmp_path: Path):
    frames = [Image.new("RGBA", (256, 256), (40, 160, 220, 255)) for _ in range(4)]
    ani_p = tmp_path / "hs_probe.ani"
    # 256px hotspot (40.0, 72.0) -> 32px=(5, 9), 48px=(8, 14), 64px=(10, 18)
    ani_p.write_bytes(encode_ani_from_frames(frames, (40.0, 72.0), fps=12))

    st, msg = verify_ani_windows_runtime(ani_p)
    if sys.platform == "win32":
        assert st == "passed", f"Expected Windows GetIconInfo hotspot verification to pass, got: {st} ({msg})"
        assert "GetIconInfo OK" in msg and "hotspot=" in msg

        # Deliberately pass mismatched expected hotspot -> MUST detect mismatch & fail!
        wrong_map = {sz: (0, 0) for sz in WIN_SIZES}
        st_bad, msg_bad = verify_ani_windows_runtime(ani_p, expected_hotspots_by_size=wrong_map)
        assert st_bad == "failed"
        assert "In-memory hotspot" in msg_bad
    else:
        assert st == "skipped"


# =====================================================================
# P1-6 & P1-10: Static-Only Mode Default & No Unbenchmarked Timing Hype
# =====================================================================
def test_b2_p1_6_and_p1_10_static_only_ui_and_no_unbenchmarked_timing_claims():
    html = (get_web_static_dir() / "index.html").read_text(encoding="utf-8")
    assert "approveGate('static_approved', 4, 'static')" in html
    assert "syncPackageModeFromGates" in html

    root = get_repo_root()
    checked_docs = [
        root / "README.md",
        root / "docs" / "WORKFLOW.md",
        root / "AGENTS.md",
        get_web_static_dir() / "index.html",
    ]
    forbidden_hype = ("5 秒", "5秒", "10 秒", "10秒", "秒级")
    for fp in checked_docs:
        txt = fp.read_text(encoding="utf-8")
        for phrase in forbidden_hype:
            assert phrase not in txt, f"Unbenchmarked performance claim '{phrase}' still found in {fp.name}"
