"""RC4 pre-release audit remediation regressions (P1-1, P1-2, P1-3, P1-4, P2-1, P2-2)."""

from __future__ import annotations

import io
import json
import threading
import urllib.request
from pathlib import Path

from PIL import Image

from cursor_studio.core.quick_variants import generate_demo_mascot_image
from cursor_studio.paths import get_repo_root, get_web_static_dir
from cursor_studio.services import StudioService
from cursor_studio.web.server import create_server


def test_mode_separated_installers_and_partial_preset_preservation(tmp_path: Path, finish_static_quick):
    svc = StudioService(projects_root=tmp_path)
    mascot = generate_demo_mascot_image(tmp_path / "m.png", size=128)
    svc.run_quick_single_image(
        mascot,
        "rc4_dual_mode",
        presets=["A", "C"],
        platforms=["windows"],
        animated=False,
        include_pointer_only=False,
    )
    svc.update_plan("rc4_dual_mode", {"n_frames": 4, "fps": 12})
    finish_static_quick(svc, "rc4_dual_mode")

    # Build & approve animated too so both modes exist in the same project
    svc.build_animated("rc4_dual_mode")
    svc.approve_stage("rc4_dual_mode", "animated_approved", confirmed=True)
    svc.package_project("rc4_dual_mode", presets=["A", "C"], platforms=["windows"], mode="animated")

    win_root = svc.project_dir("rc4_dual_mode") / "dist" / "windows"
    anim_ps1 = win_root / "install_cursors_animated.ps1"
    anim_bat = win_root / "install_cursors_animated.bat"
    stat_ps1 = win_root / "install_cursors_static.ps1"
    stat_bat = win_root / "install_cursors_static.bat"
    def_ps1 = win_root / "install_cursors.ps1"

    assert anim_ps1.is_file() and anim_bat.is_file()
    assert stat_ps1.is_file() and stat_bat.is_file()
    assert def_ps1.is_file()
    assert "%~dp0install_cursors_animated.ps1" in anim_bat.read_text(encoding="utf-8")
    assert "%~dp0install_cursors_static.ps1" in stat_bat.read_text(encoding="utf-8")

    anim_before = anim_ps1.read_text(encoding="utf-8-sig")
    assert '"A" = "rc4_dual_mode_Animated_A"' in anim_before
    assert '"C" = "rc4_dual_mode_Animated_C"' in anim_before

    # Partial single-preset repackage (Animated C only) MUST preserve valid sibling preset A!
    svc.package_project("rc4_dual_mode", presets=["C"], platforms=["windows"], mode="animated")
    anim_after_partial = anim_ps1.read_text(encoding="utf-8-sig")
    assert '"A" = "rc4_dual_mode_Animated_A"' in anim_after_partial
    assert '"C" = "rc4_dual_mode_Animated_C"' in anim_after_partial

    # Repackaging Static C MUST NOT overwrite or alter install_cursors_animated.{ps1,bat}!
    anim_bytes_before = anim_ps1.read_bytes()
    anim_bat_before = anim_bat.read_bytes()
    svc.package_project("rc4_dual_mode", presets=["C"], platforms=["windows"], mode="static")
    assert anim_ps1.read_bytes() == anim_bytes_before
    assert anim_bat.read_bytes() == anim_bat_before
    stat_after = stat_ps1.read_text(encoding="utf-8-sig")
    assert '"A" = "rc4_dual_mode_Static_A"' in stat_after
    assert '"C" = "rc4_dual_mode_Static_C"' in stat_after

    assert svc.verify_project("rc4_dual_mode")["overall_passed"] is True


def test_web_stage4_exports_hotspot_size_and_html_safety(tmp_path: Path, finish_static_quick):
    svc = StudioService(projects_root=tmp_path)
    mascot = generate_demo_mascot_image(tmp_path / "m.png", size=128)
    svc.run_quick_single_image(
        mascot,
        "rc4_web_ux",
        presets=["C"],
        platforms=["windows", "macos"],
        animated=False,
        include_pointer_only=False,
    )
    finish_static_quick(svc, "rc4_web_ux")

    server = create_server("127.0.0.1", 0, projects_root=tmp_path)
    port = server.server_address[1]
    th = threading.Thread(target=server.serve_forever, daemon=True)
    th.start()
    base = f"http://127.0.0.1:{port}"
    try:
        with urllib.request.urlopen(f"{base}/api/projects/rc4_web_ux") as r:
            st = json.loads(r.read().decode("utf-8"))
        exports = st["exports"]
        assert exports["dist_rel"] == "rc4_web_ux/dist"
        assert any(z["name"].endswith(".zip") for z in exports["windows_zips"])
        inst_names = {i["name"] for i in exports["windows_installers"]}
        assert {"install_cursors_static.ps1", "install_cursors_static.bat", "install_cursors.ps1", "install_cursors.bat"} <= inst_names
        assert any(c["name"].endswith(".cape") for c in exports["macos_capes"])

        # Download link returned by exports is directly downloadable via /files/
        cape_rel = exports["macos_capes"][0]["rel"]
        with urllib.request.urlopen(f"{base}/files/rc4_web_ux/{cape_rel}") as r:
            assert r.status == 200 and r.read(8) == b"bplist00"

        # Dynamic 64x64 hotspot preview respects requested preset (E differs from C)
        with urllib.request.urlopen(f"{base}/api/projects/rc4_web_ux/hotspot-image/Normal?preset=C&size=64") as rc:
            bytes_c = rc.read()
        with urllib.request.urlopen(f"{base}/api/projects/rc4_web_ux/hotspot-image/Normal?preset=E&size=64") as re_resp:
            bytes_e = re_resp.read()
        with Image.open(io.BytesIO(bytes_c)) as imc, Image.open(io.BytesIO(bytes_e)) as ime:
            assert imc.size == (64, 64) and ime.size == (64, 64)
        assert bytes_c != bytes_e
    finally:
        server.shutdown()
        server.server_close()

    html = (get_web_static_dir() / "index.html").read_text(encoding="utf-8")
    for token in ("function escapeHtml(", "id=\"exports-box\"", "function renderExports(", "errList(v.generation.errors)", 'data-i18n="preset.preview"', 'data-i18n="preset.pack"', "&size=48", "&size=32"):
        assert token in html, f"Expected Web UX improvement token missing from index.html: {token}"


def test_sdist_manifest_hygiene_gitignore_and_managed_image_opens():
    root = get_repo_root()
    manifest_txt = (root / "MANIFEST.in").read_text(encoding="utf-8")
    assert "recursive-include docs" not in manifest_txt
    assert "prune docs" in manifest_txt
    assert "docs/WORKFLOW.md" in manifest_txt and "docs/FORMAT_SPECS.md" in manifest_txt

    gitignore_txt = (root / ".gitignore").read_text(encoding="utf-8")
    assert "ANTIGRAVITY_*.md" in gitignore_txt

    unmanaged = []
    for p in sorted((root / "src" / "cursor_studio").rglob("*.py")):
        for idx, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
            if "Image.open(" in line and ("with " not in line and "enter_context" not in line):
                unmanaged.append(f"{p.relative_to(root).as_posix()}:{idx}: {line.strip()}")
    assert not unmanaged, f"Unmanaged Image.open() calls found:\n" + "\n".join(unmanaged)
