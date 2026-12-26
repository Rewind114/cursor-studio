"""
RC6 Productization, Security, Privacy, One-Click Theme Pack, i18n, Portable Path & Docs Hygiene Tests.
100% isolated temporary directories and mocked network/registry backends — ZERO paid API calls,
ZERO external uploads, and ZERO real OS cursor/registry modifications.
"""

from __future__ import annotations

import http.client
import http.server
import io
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from PIL import Image, ImageDraw
import pytest

from cursor_studio import __version__
from cursor_studio.core.live2d_animator import ANIMATION_ENGINE_VERSION
from cursor_studio.core.quick_variants import generate_demo_mascot_image
from cursor_studio.paths import get_examples_dir, get_web_static_dir
from cursor_studio.prompts.quality_checker import ImageValidationError, MAX_IMAGE_PIXELS, validate_image_file
from cursor_studio.providers.base import (
    ExternalUploadConfirmationRequiredError,
    ProviderAPIError,
    is_loopback_url,
    sanitize_secret_text,
)
from cursor_studio.providers.comfyui import ComfyUIProvider
from cursor_studio.schema import ProjectManifest, StageTransitionError
from cursor_studio.services import StudioService
from cursor_studio.web.server import MAX_REQUEST_BODY_BYTES, create_server

REPO_ROOT = Path(__file__).resolve().parents[1]


# =====================================================================
# 1. Cross-Version Animation Engine, Non-Render Edits & Static Reuse
# =====================================================================
def test_animation_engine_version_non_render_edits_and_last_applied(tmp_path: Path, finish_static_quick):
    assert ANIMATION_ENGINE_VERSION == "v4"
    svc = StudioService(projects_root=tmp_path)
    mascot = generate_demo_mascot_image(tmp_path / "m.png", size=128)
    svc.run_quick_single_image(mascot, "rc6_nonrender", presets=["C"], platforms=["windows"], animated=False, include_pointer_only=False)
    svc.update_plan("rc6_nonrender", {"n_frames": 4, "fps": 12})
    finish_static_quick(svc, "rc6_nonrender")
    svc.build_animated("rc6_nonrender")
    svc.approve_stage("rc6_nonrender", "animated_approved", confirmed=True)
    svc.package_project("rc6_nonrender", presets=["C"], platforms=["windows"], mode="animated")

    pdir = svc.project_dir("rc6_nonrender")
    m0 = ProjectManifest.load(pdir)
    rev_before = m0.compute_animated_revision(pdir)

    # Non-render config changes MUST NOT invalidate Gate 3/4 or animation revision!
    svc.update_plan("rc6_nonrender", {"display_title": "Renamed Display", "provider": "manual", "default_presets": ["B", "C"]})
    m1 = ProjectManifest.load(pdir)
    assert m1.compute_animated_revision(pdir) == rev_before
    assert m1.is_gate_valid("static_approved", pdir) is True
    assert m1.is_gate_valid("animated_approved", pdir) is True

    # Repeat build on same version hits 100% cache
    rep_static = svc.build_static("rc6_nonrender", force=False)
    rep_anim = svc.build_animated("rc6_nonrender", force=False)
    rep_pkg = svc.package_project("rc6_nonrender", presets=["C"], platforms=["windows"], mode="animated", force=False)
    assert rep_static["rendered_states"] == [] and len(rep_static["cached_states"]) == 17
    assert rep_anim["rendered_states"] == [] and len(rep_anim["cached_states"]) == 17
    assert rep_pkg["packaged_count"] == 0 and rep_pkg["cached_count"] == 17

    # Simulate an applied project that had historical `last_applied` metadata + legacy animated revision
    m1.stage = "applied"
    m1.last_applied = {"preset": "C", "mode": "animated", "scheme_name": "rc6_nonrender Animated C", "applied_at": "2026-01-01T00:00:00Z"}
    m1.gate_versions["animated_approved"] = "legacy_v1_hash"
    m1.artifact_versions["animated_built"] = "legacy_v1_hash"
    m1.save(pdir)

    rb = svc.build_animated("rc6_nonrender")
    assert rb["stage"] == "animated_ready"
    m2 = ProjectManifest.load(pdir)
    # Historical last_applied metadata is preserved separately from active design stage!
    assert m2.last_applied["scheme_name"] == "rc6_nonrender Animated C"
    assert m2.is_gate_valid("static_approved", pdir) is True
    assert m2.is_gate_valid("animated_approved", pdir) is False


# =====================================================================
# 2. Sticker Pack Integrity: Stray Exclusion, Corruption, Draft vs Formal
# =====================================================================
def test_sticker_pack_excludes_stray_files_blocks_corrupt_and_separates_draft(tmp_path: Path, finish_static_quick):
    svc = StudioService(projects_root=tmp_path)
    mascot = generate_demo_mascot_image(tmp_path / "m.png", size=128)
    svc.run_quick_single_image(mascot, "rc6_stickers", presets=["C"], platforms=["windows"], animated=False, include_pointer_only=False)
    svc.update_plan("rc6_stickers", {"n_frames": 4, "fps": 12})
    finish_static_quick(svc, "rc6_stickers")
    svc.build_animated("rc6_stickers")

    pdir = svc.project_dir("rc6_stickers")
    # Inject stray draft & unrelated image files into BOTH sticker folders!
    (pdir / "stickers_static" / "draft.png").write_bytes((pdir / "stickers_static" / "01_Normal.png").read_bytes())
    (pdir / "stickers_static" / "random_junk.png").write_bytes((pdir / "stickers_static" / "01_Normal.png").read_bytes())
    (pdir / "stickers_animated" / "draft.gif").write_bytes((pdir / "stickers_animated" / "01_Normal.gif").read_bytes())

    # 1. Static is approved -> formal ZIP has EXACTLY 17 files, ZERO stray/draft files!
    fn_s, z_s = svc.build_stickers_zip_bytes("rc6_stickers", kind="static")
    assert fn_s.endswith("_stickers_static.zip")
    with zipfile.ZipFile(io.BytesIO(z_s), "r") as zf:
        names = zf.namelist()
        assert len(names) == 17
        assert all("draft" not in n and "random_junk" not in n for n in names)

    # 2. Animated is built but NOT yet Gate 4 approved -> formal blocked, explicit draft allowed!
    with pytest.raises(StageTransitionError, match="before approval"):
        svc.build_stickers_zip_bytes("rc6_stickers", kind="animated", allow_draft=False)
    fn_d, z_d = svc.build_stickers_zip_bytes("rc6_stickers", kind="animated", allow_draft=True)
    assert fn_d.endswith("_DRAFT_unapproved.zip")
    with zipfile.ZipFile(io.BytesIO(z_d), "r") as zf:
        names = zf.namelist()
        assert "DRAFT_NOTICE.txt" in names
        gif_names = [n for n in names if n.endswith(".gif")]
        assert len(gif_names) == 17 and all("draft.gif" not in n for n in gif_names)

    # 3. Approve Gate 4 -> formal animated ZIP succeeds and excludes draft.gif
    svc.approve_stage("rc6_stickers", "animated_approved", confirmed=True)
    fn_a, z_a = svc.build_stickers_zip_bytes("rc6_stickers", kind="animated")
    assert fn_a.endswith("_stickers_animated.zip")
    with zipfile.ZipFile(io.BytesIO(z_a), "r") as zf:
        names = zf.namelist()
        assert len(names) == 17 and all("draft.gif" not in n for n in names)

    # 4. Corrupt 1 PNG and 1 GIF -> both MUST be rejected as corrupted!
    p1 = pdir / "stickers_static" / "01_Normal.png"
    g1 = pdir / "stickers_animated" / "01_Normal.gif"
    orig_p1, orig_g1 = p1.read_bytes(), g1.read_bytes()
    p1.write_bytes(b"\x89PNG\r\n\x1a\nCORRUPT")
    g1.write_bytes(b"GIF89aCORRUPT")

    st_c = svc.get_project_status("rc6_stickers")
    assert st_c["exports"]["static_stickers_status"] == "corrupted"
    assert st_c["exports"]["animated_stickers_status"] == "corrupted"
    with pytest.raises(StageTransitionError, match="corrupted"):
        svc.build_stickers_zip_bytes("rc6_stickers", kind="static")
    with pytest.raises(StageTransitionError, match="corrupted"):
        svc.build_stickers_zip_bytes("rc6_stickers", kind="animated")

    # Restore valid bytes -> ready again!
    p1.write_bytes(orig_p1)
    g1.write_bytes(orig_g1)
    fn_ok, _ = svc.build_stickers_zip_bytes("rc6_stickers", kind="animated")
    assert fn_ok.endswith("_stickers_animated.zip")


# =====================================================================
# 3. Eye Reason Codes, 3 Mascots & Memoization Cache
# =====================================================================
def test_eye_summary_reason_codes_and_cache_invalidation(tmp_path: Path, finish_static_quick):
    svc = StudioService(projects_root=tmp_path)
    mascot = generate_demo_mascot_image(tmp_path / "m.png", size=192)
    svc.run_quick_single_image(mascot, "rc6_eye_codes", presets=["C"], platforms=["windows"], animated=False, include_pointer_only=False)
    finish_static_quick(svc, "rc6_eye_codes")

    s1 = svc.get_all_states_eye_summary("rc6_eye_codes")
    norm1 = next(x for x in s1["states"] if x["key"] == "Normal")
    busy1 = next(x for x in s1["states"] if x["key"] == "Busy")
    assert norm1["reason_code"] == "auto_detected" and norm1["will_blink"] is True
    assert busy1["reason_code"] == "no_blink" and busy1["will_blink"] is False

    # Second call uses cache and produces identical result
    s2 = svc.get_all_states_eye_summary("rc6_eye_codes")
    assert s2 == s1

    # Adding manual override invalidates cache immediately and flips reason_code to manual_override
    svc.update_plan("rc6_eye_codes", {"eye_overrides": {"Normal": [[98, 120, 10, 10], [156, 120, 10, 10]]}})
    s3 = svc.get_all_states_eye_summary("rc6_eye_codes")
    norm3 = next(x for x in s3["states"] if x["key"] == "Normal")
    assert norm3["reason_code"] == "manual_override" and norm3["will_blink"] is True


# =====================================================================
# 4. One-Click Complete Windows Cursor Theme Pack + Mock-Registry PS1 Test
# =====================================================================
def test_complete_windows_theme_pack_zip_and_isolated_installer_simulation(tmp_path: Path, finish_static_quick):
    svc = StudioService(projects_root=tmp_path)
    mascot = generate_demo_mascot_image(tmp_path / "m.png", size=128)
    svc.run_quick_single_image(mascot, "pack_demo", presets=["C"], platforms=["windows"], animated=False, include_pointer_only=True)
    svc.update_plan("pack_demo", {"n_frames": 4, "fps": 12})
    finish_static_quick(svc, "pack_demo")
    svc.build_animated("pack_demo")
    svc.approve_stage("pack_demo", "animated_approved", confirmed=True)
    svc.package_project("pack_demo", presets=["C"], platforms=["windows"], mode="animated", include_pointer_only=True)

    fn, zbytes, summary = svc.build_windows_theme_pack_zip("pack_demo")
    assert fn == "pack_demo_Cursor_Pack.zip"
    assert len(summary["schemes"]) == 3  # Animated_C, Static_C, PointerOnly

    extract_root = tmp_path / "中文 目录'测试" / "unpacked"
    extract_root.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(zbytes), "r") as zf:
        assert zf.testzip() is None
        names = set(zf.namelist())
        for req in (
            "pack_demo_Cursor_Pack/Install.bat",
            "pack_demo_Cursor_Pack/Restore.bat",
            "pack_demo_Cursor_Pack/README.txt",
            "pack_demo_Cursor_Pack/Preview.png",
            "pack_demo_Cursor_Pack/SHA256SUMS",
            "pack_demo_Cursor_Pack/scripts/installer.ps1",
            "pack_demo_Cursor_Pack/cursors/Animated_C/Normal.ani",
            "pack_demo_Cursor_Pack/cursors/Static_C/Normal.ani",
            "pack_demo_Cursor_Pack/cursors/PointerOnly/Normal.ani",
        ):
            assert req in names, f"Missing expected pack entry: {req}"
        zf.extractall(extract_root)

    pack_dir = extract_root / "pack_demo_Cursor_Pack"
    # Verify SHA256SUMS matches EVERY file in the extracted pack
    import hashlib
    for line in (pack_dir / "SHA256SUMS").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        digest, rel = line.split("  ", 1)
        assert hashlib.sha256((pack_dir / rel).read_bytes()).hexdigest() == digest

    # If animated becomes stale (fps change), Animated_C MUST be excluded from theme pack (Static_C + PointerOnly kept!)
    svc.update_plan("pack_demo", {"fps": 10})
    _, zbytes2, sum2 = svc.build_windows_theme_pack_zip("pack_demo")
    ids2 = {s["id"] for s in sum2["schemes"]}
    assert "Animated_C" not in ids2
    assert "Static_C" in ids2

    # On Windows, execute PowerShell AST check + isolated in-memory mock-registry install/rollback/persistent-backup/restore!
    if sys.platform == "win32":
        ps_exe = shutil.which("powershell.exe") or shutil.which("powershell")
        assert ps_exe is not None
        installer_ps1 = pack_dir / "scripts" / "installer.ps1"
        backup_path = tmp_path / "persistent_state" / "backup_previous_cursors.json"
        install_base = tmp_path / "mock_install_root"

        def _ps_q(p: Path) -> str:
            return str(p).replace("'", "''")

        harness = f"""
$ErrorActionPreference = 'Stop'
$tokens = $null; $errs = $null
[void][System.Management.Automation.Language.Parser]::ParseFile('{_ps_q(installer_ps1)}', [ref]$tokens, [ref]$errs)
if ($errs.Count -gt 0) {{ throw ("AST parse errors: " + ($errs | Out-String)) }}

. '{_ps_q(installer_ps1)}' -LoadOnly -BackupPath '{_ps_q(backup_path)}' -InstallBase '{_ps_q(install_base)}'

# Pure in-memory registry fake (ZERO real HKCU writes!)
$script:MockReg = @{{
    "Control Panel\\Cursors" = @{{
        "" = @{{ exists = $true; type = 1; value = "Windows Original" }}
        "Scheme Source" = @{{ exists = $true; type = 4; value = 2L }}
        "Arrow" = @{{ exists = $true; type = 2; value = "%SystemRoot%\\cursors\\aero_arrow.cur" }}
    }}
    "Control Panel\\Cursors\\Schemes" = @{{}}
}}
$script:FailRefresh = $false

function Get-CursorRegEntry([string]$SubKey, [string]$Name) {{
    if (-not $script:MockReg.ContainsKey($SubKey)) {{ return [ordered]@{{ exists = $false }} }}
    $b = $script:MockReg[$SubKey]
    if (-not $b.ContainsKey($Name)) {{ return [ordered]@{{ exists = $false }} }}
    $e = $b[$Name]
    return [ordered]@{{ exists = $true; type = [int]$e.type; value = $e.value }}
}}
function Set-CursorRegEntry([string]$SubKey, [string]$Name, [int]$RegType, $Value) {{
    if (-not $script:MockReg.ContainsKey($SubKey)) {{ $script:MockReg[$SubKey] = @{{}} }}
    $script:MockReg[$SubKey][$Name] = @{{ exists = $true; type = $RegType; value = $Value }}
}}
function Remove-CursorRegEntry([string]$SubKey, [string]$Name) {{
    if ($script:MockReg.ContainsKey($SubKey)) {{ $script:MockReg[$SubKey].Remove($Name) }}
}}
function Invoke-RefreshCursors {{ return (-not $script:FailRefresh) }}

# 1. Install Scheme 1 (Animated_C) -> creates persistent backup & writes 17 verified files
Install-Scheme "Animated_C" -ErrorAction Stop
if (-not (Test-Path -LiteralPath '{_ps_q(backup_path)}')) {{ throw "Persistent backup was not created!" }}
$bakBefore = [System.IO.File]::ReadAllText('{_ps_q(backup_path)}')

# 2. Repeat install (Static_C) MUST NOT overwrite the original initial backup!
Install-Scheme "Static_C" -ErrorAction Stop
$bakAfter = [System.IO.File]::ReadAllText('{_ps_q(backup_path)}')
if ($bakBefore -cne $bakAfter) {{ throw "Repeat install overwrote initial backup!" }}

# 3. Simulated refresh failure triggers rollback to Static_C cleanly
$script:FailRefresh = $true
$failed = $false
try {{ Install-Scheme "Animated_C" }} catch {{ $failed = $true }}
if (-not $failed) {{ throw "Expected failure when refresh returns false" }}
if ($script:MockReg["Control Panel\\Cursors"][""].value -cne "pack_demo Static C") {{ throw "Rollback failed to restore pre-install scheme!" }}

# 4. Tampered ANI file fails SHA-256 preflight BEFORE touching mock registry!
$script:FailRefresh = $false
$tamperTarget = Join-Path '{_ps_q(pack_dir)}' "cursors\\Animated_C\\Normal.ani"
[System.IO.File]::WriteAllBytes($tamperTarget, [byte[]](1..80))
$tamperBlocked = $false
try {{ Install-Scheme "Animated_C" }} catch {{ $tamperBlocked = $true }}
if (-not $tamperBlocked) {{ throw "Tampered ANI was not rejected!" }}

# 5. Restore from persistent backup succeeds even after cursors/ is tampered
Restore-Cursors
if ($script:MockReg["Control Panel\\Cursors"][""].value -cne "Windows Original") {{ throw "Restore failed!" }}
if ($script:MockReg["Control Panel\\Cursors"]["Arrow"].value -cne "%SystemRoot%\\cursors\\aero_arrow.cur") {{ throw "Restore Arrow failed!" }}

# Exercise the actual v1 branch using the same in-memory registry.
$legacy = [ordered]@{{ SchemeName='Legacy'; SchemeSource=1; Cursors=@{{}} }}
foreach ($it in $CursorMap) {{ $legacy.Cursors[$it.Reg] = 'original-' + $it.Reg }}
function Read-CursorBackup($file) {{ return [pscustomobject]$legacy }}
$script:writeMock = (Get-Item Function:Set-CursorRegEntry).ScriptBlock
function Set-CursorRegEntry($key,$slot,$kind,$value) {{
    if ($value -like 'original-*' -and $slotsToSkip -contains $slot) {{ return }}
    & $script:writeMock $key $slot $kind $value
}}
$script:restoreMock = (Get-Item Function:Restore-CursorRegistrySnapshot).ScriptBlock
function Restore-CursorRegistrySnapshot($snap) {{
    if ($failRollback) {{ throw "Simulated rollback failure" }}
    & $script:restoreMock $snap
}}
foreach ($case in @(17,1,-1,0)) {{
    $miss = [Math]::Abs($case)
    $slotsToSkip = @($CursorMap | Select-Object -First $miss | ForEach-Object {{ $_.Reg }})
    $failRollback = $case -lt 0
    $before = Get-CursorRegistrySnapshot
    $failure = ""
    try {{ Restore-Cursors }} catch {{ $failure = $_.Exception.Message }}
    if ($miss -eq 0) {{
        if ($failure) {{ throw $failure }}
        $after = Get-CursorRegistrySnapshot
        foreach ($it in $CursorMap) {{
            if ($after.Cursors[$it.Reg] -cne $legacy.Cursors[$it.Reg]) {{ throw "Missing slot" }}
        }}
    }} else {{
        $ok = -not $failRollback
        if (!$failure.Contains("rollback_ok=$ok")) {{ throw "Wrong rollback outcome: $failure" }}
        if ($ok -and !(Test-RegistrySnapshotEqual (Get-CursorRegistrySnapshot) $before)) {{ throw "Wrong rollback state" }}
    }}
}}
Write-Output "PACK_SIM_OK"
"""
        harness_script = tmp_path / "run_pack_sim.ps1"
        harness_script.write_text(harness.replace('Install-Scheme "Animated_C" -ErrorAction Stop', '$ConfirmSystem = $true; Install-Scheme "Animated_C"').replace('Install-Scheme "Static_C" -ErrorAction Stop', 'Install-Scheme "Static_C"'), encoding="utf-8-sig")
        proc = subprocess.run([ps_exe, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(harness_script)], capture_output=True, text=True, timeout=60)
        assert proc.returncode == 0, f"PS1 simulation failed:\nSTDOUT:{proc.stdout}\nSTDERR:{proc.stderr}"
        assert "PACK_SIM_OK" in proc.stdout


# =====================================================================
# 5. Local Web Server Security, CSRF Token, Host, Size & Pixel Caps
# =====================================================================
def test_web_server_security_hardening_and_limits(tmp_path: Path):
    # 1. Refuses non-loopback bind without allow_remote=True
    with pytest.raises(PermissionError, match="allow_remote"):
        create_server(host="0.0.0.0", port=0, projects_root=tmp_path)

    # 2. Start loopback server and verify Host, Origin, Sec-Fetch-Site, Token, Headers, 413
    server = create_server(host="127.0.0.1", port=0, projects_root=tmp_path)
    port = server.server_address[1]
    token = server.session_token
    th = threading.Thread(target=server.serve_forever, daemon=True)
    th.start()
    try:
        # GET /api/meta returns version, session_token, security headers, and NO permissive CORS
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        conn.request("GET", "/api/meta")
        resp = conn.getresponse()
        body = json.loads(resp.read().decode("utf-8"))
        assert resp.status == 200
        assert body["version"] == __version__
        assert body["session_token"] == token
        assert resp.getheader("Access-Control-Allow-Origin") is None
        assert resp.getheader("X-Content-Type-Options") == "nosniff"
        assert resp.getheader("X-Frame-Options") == "DENY"
        assert resp.getheader("Referrer-Policy") == "no-referrer"
        conn.close()

        # DNS-rebinding Host header rejected with 403
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        conn.request("GET", "/api/meta", headers={"Host": "evil.example.com"})
        r_host = conn.getresponse()
        r_host.read()
        assert r_host.status == 403
        conn.close()

        # Cross-origin POST rejected with 403
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        conn.request("POST", "/api/demo", body=b"{}", headers={
            "Content-Type": "application/json",
            "Origin": "https://evil.example.com",
            "X-Cursor-Studio-Token": token,
        })
        r_orig = conn.getresponse()
        r_orig.read()
        assert r_orig.status == 403
        conn.close()

        # Browser POST with same-origin Origin but MISSING token rejected with 403
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        conn.request("POST", "/api/demo", body=b"{}", headers={
            "Content-Type": "application/json",
            "Origin": f"http://127.0.0.1:{port}",
            "Sec-Fetch-Site": "same-origin",
        })
        r_notok = conn.getresponse()
        r_notok.read()
        assert r_notok.status == 403
        conn.close()

        # Browser POST with wrong token rejected with 403
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        conn.request("POST", "/api/demo", body=b"{}", headers={
            "Content-Type": "application/json",
            "Origin": f"http://127.0.0.1:{port}",
            "X-Cursor-Studio-Token": "wrong-token",
        })
        r_badtok = conn.getresponse()
        r_badtok.read()
        assert r_badtok.status == 403
        conn.close()

        # Browser POST with valid same-origin + valid token succeeds!
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        conn.request("POST", "/api/demo", body=json.dumps({"project_name": "sec_ok_demo"}).encode("utf-8"), headers={
            "Content-Type": "application/json",
            "Origin": f"http://127.0.0.1:{port}",
            "Sec-Fetch-Site": "same-origin",
            "X-Cursor-Studio-Token": token,
        })
        r_ok = conn.getresponse()
        r_ok.read()
        assert r_ok.status == 200
        conn.close()

        # Oversized Content-Length rejected with 413 before reading body
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        conn.putrequest("POST", "/api/projects/init")
        conn.putheader("Host", f"127.0.0.1:{port}")
        conn.putheader("Content-Type", "application/json")
        conn.putheader("Content-Length", str(MAX_REQUEST_BODY_BYTES + 1024))
        conn.endheaders()
        r_big = conn.getresponse()
        r_big.read()
        assert r_big.status == 413
        conn.close()

        # Static path traversal rejected
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        conn.request("GET", "/static/../../schema.py")
        r_trav = conn.getresponse()
        r_trav.read()
        assert r_trav.status == 404
        conn.close()

        # Static locale JSON served cleanly
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        conn.request("GET", "/static/locales/en-US.json")
        r_loc = conn.getresponse()
        loc_data = json.loads(r_loc.read().decode("utf-8"))
        assert r_loc.status == 200 and "app.title" in loc_data
        conn.close()
    finally:
        server.shutdown()
        server.server_close()

    # 3. Pixel decompression-bomb cap (40 MP)
    # Create a tiny valid PNG header claiming 7000x7000 (49 MP > 40 MP) — Pillow reads header size before decoding!
    bomb_png = tmp_path / "bomb.png"
    Image.new("1", (6500, 6500), 0).save(bomb_png, "PNG")
    assert 6500 * 6500 > MAX_IMAGE_PIXELS
    with pytest.raises(ImageValidationError, match="pixel count"):
        validate_image_file(bomb_png)

    # 4. Secret redaction helper
    redacted = sanitize_secret_text("Bearer sk-proj-supersecret1234567890 AIzaSyDummyKeyValue123456789012345")
    assert "supersecret" not in redacted and "AIzaSyDummy" not in redacted


# =====================================================================
# 6. ComfyUI Local vs Remote Privacy & Same-Origin Redirect Guard
# =====================================================================
def test_comfyui_remote_privacy_no_passive_probe_and_redirect_guard(tmp_path: Path, monkeypatch):
    # Loopback classification checks
    assert is_loopback_url("http://127.0.0.1:8188")[0] is True
    assert is_loopback_url("http://localhost:8188")[0] is True
    assert is_loopback_url("http://[::1]:8188")[0] is True
    assert is_loopback_url("http://0.0.0.0:8188")[0] is False
    assert is_loopback_url("http://192.168.1.50:8188")[0] is False
    assert is_loopback_url("https://comfy.example.com")[0] is False

    wf = tmp_path / "wf.json"
    wf.write_text(json.dumps({"1": {"prompt": "__CURSOR_STUDIO_PROMPT__", "ref": "__CURSOR_STUDIO_REF_IMAGE__"}}), encoding="utf-8")
    monkeypatch.setenv("COMFYUI_URL", "https://remote-comfy.example.invalid:8188")
    monkeypatch.setenv("COMFYUI_WORKFLOW_PATH", str(wf))

    # Spy on urllib opener to prove ZERO passive outbound requests happen during capabilities() or generate() without consent!
    called = []

    def _forbid_open(*args, **kwargs):
        called.append(args)
        raise AssertionError("Unexpected network call to remote ComfyUI!")

    monkeypatch.setattr(urllib.request.OpenerDirector, "open", _forbid_open)
    prov = ComfyUIProvider()
    caps = prov.capabilities()
    assert caps.is_remote is True
    assert caps.requires_network is True
    assert caps.requires_upload_confirmation is True
    assert caps.target_host == "remote-comfy.example.invalid:8188"
    assert called == []

    # Even confirm_paid=True or truthy string MUST NOT bypass confirm_external_upload=True!
    ref = generate_demo_mascot_image(tmp_path / "ref.png", size=128)
    for bad_val in (None, False, "true", 1):
        with pytest.raises(ExternalUploadConfirmationRequiredError):
            prov.generate("draw", tmp_path / "out.png", reference_images=[ref], confirm_paid=True, confirm_external_upload=bad_val)
    assert called == []

    # Restore opener and test local redirect -> remote host is blocked!
    monkeypatch.undo()
    monkeypatch.setenv("COMFYUI_WORKFLOW_PATH", str(wf))

    class _RedirectHandler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            return
        def do_GET(self):
            self.send_response(302)
            self.send_header("Location", "http://evil.example.invalid/system_stats")
            self.end_headers()

    srv = http.server.HTTPServer(("127.0.0.1", 0), _RedirectHandler)
    rport = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        monkeypatch.setenv("COMFYUI_URL", f"http://127.0.0.1:{rport}")
        with pytest.raises(ProviderAPIError) as exc_info:
            ComfyUIProvider().capabilities()
        assert exc_info.value.code == "unsafe_redirect"
    finally:
        srv.shutdown()
        srv.server_close()


# =====================================================================
# 7. Bilingual i18n Parity, Resource Sync, Portable Paths & Doc Links
# =====================================================================
def test_i18n_locale_parity_and_complete_coverage():
    loc_dir = get_web_static_dir() / "locales"
    zh = json.loads((loc_dir / "zh-CN.json").read_text(encoding="utf-8"))
    en = json.loads((loc_dir / "en-US.json").read_text(encoding="utf-8"))
    assert set(zh.keys()) == set(en.keys()), f"Locale key mismatch: {set(zh) ^ set(en)}"
    assert all(isinstance(v, str) and v.strip() for v in zh.values())
    assert all(isinstance(v, str) and v.strip() for v in en.values())
    # All 17 states and 7 eye reason codes covered in both languages
    for st_key in ("Normal", "Help", "Working", "Busy", "Precision", "Text", "HandWriting", "Unavailable",
                   "Vertical", "Horizontal", "Diagonal1", "Diagonal2", "Move", "Alternate", "Link", "Pin", "Person"):
        assert f"state.{st_key}" in zh and f"state.{st_key}" in en
    for r_code in ("manual_override", "blink_sprite_valid", "auto_detected", "blink_sprite_fallback_auto", "missing_eyes", "no_blink", "no_sticker"):
        assert f"eye.reason.{r_code}" in zh and f"eye.reason.{r_code}" in en
    from cursor_studio.core.motion import MOTIONS, PARTICLES
    for m_key in MOTIONS:
        assert f"motion.{m_key}" in zh and f"motion.{m_key}" in en
    for p_key in PARTICLES:
        assert f"particle.{p_key}" in zh and f"particle.{p_key}" in en


def test_canonical_resources_synced_and_three_mascots_present():
    ex_dir = get_examples_dir()
    for rel in ("demo_mascot/mascot_ref.png", "demo_robo/robo_ref.png", "demo_sprite/sprite_ref.png"):
        assert (ex_dir / rel).is_file(), f"Missing bundled original demo mascot: {rel}"

    sync_script = REPO_ROOT / "scripts" / "sync_resources.py"
    if sync_script.is_file():
        proc = subprocess.run([sys.executable, str(sync_script), "--check"], capture_output=True, text=True)
        assert proc.returncode == 0, f"Resource mirror drift:\n{proc.stderr}\n{proc.stdout}"


def test_portable_frozen_path_resolution_and_cli_check_resources(tmp_path: Path, monkeypatch):
    import cursor_studio.paths as paths_mod

    fake_meipass = tmp_path / "meipass"
    (fake_meipass / "cursor_studio" / "data" / "presets").mkdir(parents=True)
    (fake_meipass / "cursor_studio" / "data" / "examples").mkdir(parents=True)
    (fake_meipass / "cursor_studio" / "web" / "static").mkdir(parents=True)
    state_dir = tmp_path / "user_state"

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(fake_meipass), raising=False)
    monkeypatch.delenv("CURSOR_STUDIO_PROJECTS_DIR", raising=False)
    monkeypatch.setenv("CURSOR_STUDIO_STATE_DIR", str(state_dir))

    assert paths_mod.is_frozen_portable() is True
    assert paths_mod.get_package_root() == (fake_meipass / "cursor_studio").resolve()
    assert paths_mod.get_presets_dir() == (fake_meipass / "cursor_studio" / "data" / "presets").resolve()
    # Projects root is cleanly separated from _MEIPASS/runtime so upgrades never overwrite user projects!
    proj_root = paths_mod.get_default_projects_root()
    assert proj_root == (state_dir / "projects").resolve()
    assert not proj_root.is_relative_to(fake_meipass)


def test_public_docs_internal_links_valid():
    if not (REPO_ROOT / "README.md").is_file():
        pytest.skip("Not running inside source repository checkout")

    public_md_files = [
        REPO_ROOT / "README.md",
        REPO_ROOT / "README.zh-CN.md",
        REPO_ROOT / "CONTRIBUTING.md",
        REPO_ROOT / "PRIVACY.md",
        REPO_ROOT / "SECURITY.md",
        REPO_ROOT / "ASSETS_LICENSE.md",
        REPO_ROOT / "THIRD_PARTY_NOTICES.md",
        REPO_ROOT / "ROADMAP.md",
        REPO_ROOT / "CHANGELOG.md",
        REPO_ROOT / "docs" / "ARCHITECTURE.md",
        REPO_ROOT / "docs" / "FAQ.md",
        REPO_ROOT / "docs" / "WORKFLOW.md",
        REPO_ROOT / "docs" / "FORMAT_SPECS.md",
        REPO_ROOT / "docs" / "INSTALL_WINDOWS.md",
        REPO_ROOT / "docs" / "INSTALL_MACOS.md",
        REPO_ROOT / "docs" / "TROUBLESHOOTING.md",
    ]
    link_re = re.compile(r"(?:href=\"([^\"]+)\"|\[[^\]]+\]\(([^)]+)\))")
    missing_links = []
    for md in public_md_files:
        assert md.is_file(), f"Missing public doc: {md.name}"
        text = md.read_text(encoding="utf-8")
        for m in link_re.finditer(text):
            target = (m.group(1) or m.group(2) or "").strip()
            if not target or target.startswith(("http://", "https://", "mailto:", "#")):
                continue
            target_no_anchor = target.split("#", 1)[0]
            if not target_no_anchor:
                continue
            resolved = (md.parent / target_no_anchor).resolve()
            # Allow screenshots generated during browser QA step (checked explicitly after browser QA)
            if "docs/assets/screenshots/" in target_no_anchor:
                continue
            if not resolved.exists():
                missing_links.append(f"{md.relative_to(REPO_ROOT).as_posix()} -> {target}")
    assert not missing_links, f"Broken internal links in public docs: {missing_links}"
