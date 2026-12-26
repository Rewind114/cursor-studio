"""RC6 pre-release convergence regressions:
1. Cross-version animation approval invalidation & deadlock-free stage rollback (animated_approved / packaged / applied)
2. Stale & incomplete sticker pack ZIP and dist/ cursor export blocking (service + HTTP 409 + UI manifest)
3. Unified eye readiness summary / inspector / renderer parity (IoU rejection, 1-eye override, 256px/320px parity)
"""

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from pathlib import Path
from PIL import Image, ImageDraw
import pytest

from cursor_studio.core.live2d_animator import animate_sprite_frames, resolve_blink_plan
from cursor_studio.core.quick_variants import generate_demo_mascot_image
from cursor_studio.paths import get_web_static_dir
from cursor_studio.schema import ProjectManifest, StageTransitionError, sha256_dict, sha256_file
from cursor_studio.services import StudioService
from cursor_studio.web.server import create_server


def _legacy_v1_animated_revision(m: ProjectManifest, pdir: Path) -> str:
    """Compute exact RC1-RC4 animated revision (before RC5/RC6 eye_detector=v2 & blink_frames)."""
    srev = m.compute_static_revision(pdir)
    bframe_hashes = {}
    anim_specs = {}
    for st in m.states:
        k = str(st["key"])
        bp = pdir / "raw" / f"bframe_{k}.png"
        bframe_hashes[k] = sha256_file(bp) if bp.is_file() else ""
        anim_specs[k] = {
            "motion": st.get("motion_preset"),
            "particle": st.get("particle"),
            "blink": bool(st.get("blink", False)),
            "eye_override": m.eye_overrides.get(k),
        }
    return sha256_dict({
        "static_rev": srev,
        "fps": m.fps,
        "n_frames": m.n_frames,
        "transparent_stickers": bool(m.transparent_stickers),
        "bframes": bframe_hashes,
        "anim_specs": anim_specs,
    })


def test_cross_version_animation_approval_and_rollback_across_all_stages(tmp_path: Path, finish_static_quick):
    svc = StudioService(projects_root=tmp_path)
    mascot = generate_demo_mascot_image(tmp_path / "m.png", size=128)
    svc.run_quick_single_image(
        mascot,
        "rc6_anim_upgrade",
        presets=["C"],
        platforms=["windows"],
        animated=False,
        include_pointer_only=False,
    )
    svc.update_plan("rc6_anim_upgrade", {"n_frames": 4, "fps": 12})
    finish_static_quick(svc, "rc6_anim_upgrade")
    svc.build_animated("rc6_anim_upgrade")
    svc.approve_stage("rc6_anim_upgrade", "animated_approved", confirmed=True)
    svc.package_project("rc6_anim_upgrade", presets=["C"], platforms=["windows"], mode="animated")

    pdir = svc.project_dir("rc6_anim_upgrade")

    # No-op build_animated on an ALREADY fresh packaged project MUST NOT downgrade stage!
    noop = svc.build_animated("rc6_anim_upgrade", force=False)
    assert noop["rendered_states"] == []
    assert noop["stage"] == "packaged"
    assert svc.verify_project("rc6_anim_upgrade")["overall_passed"] is True

    # Simulate legacy RC1-RC4 animated project across ALL 3 post-animation stages:
    # animated_approved, packaged, and applied (without raw/blink_Normal.png!)
    for legacy_stage in ("animated_approved", "packaged", "applied"):
        m = ProjectManifest.load(pdir)
        old_rev = _legacy_v1_animated_revision(m, pdir)
        assert old_rev != m.compute_animated_revision(pdir)
        m.stage = legacy_stage
        m.artifact_versions["animated_built"] = old_rev
        m.gate_versions["animated_approved"] = old_rev
        m.gate_approvals["animated_approved"] = "2026-01-01T00:00:00Z"
        for k, meta in list(m.package_artifact_revisions.items()):
            if meta.get("mode") == "animated":
                meta["revision"] = old_rev
        m.save(pdir)

        # 1. Legacy animated_approved gate is invalid & blocks unreviewed animated packaging!
        st = svc.get_project_status("rc6_anim_upgrade")
        assert st["valid_gates"]["animated_approved"] is False
        assert st["valid_gates"]["static_approved"] is True
        with pytest.raises(StageTransitionError, match="animated_approved"):
            svc.package_project("rc6_anim_upgrade", presets=["C"], platforms=["windows"], mode="animated")
        assert svc.verify_project("rc6_anim_upgrade")["freshness"]["status"] == "stale"

        # 2. Rebuilding animation MUST cleanly roll back from animated_approved/packaged/applied -> animated_ready!
        res = svc.build_animated("rc6_anim_upgrade", force=False)
        assert res["stage"] == "animated_ready", f"Failed rollback from {legacy_stage}: got {res['stage']}"
        m_after = ProjectManifest.load(pdir)
        assert m_after.is_gate_valid("static_approved", pdir) is True
        assert m_after.is_gate_valid("animated_approved", pdir) is False
        assert "package_animated" in m_after.stale_artifacts

        # 3. Re-approving Gate 4 & repackaging MUST succeed with zero deadlock and pass verify!
        svc.approve_stage("rc6_anim_upgrade", "animated_approved", confirmed=True)
        svc.package_project("rc6_anim_upgrade", presets=["C"], platforms=["windows"], mode="animated")
        v = svc.verify_project("rc6_anim_upgrade")
        assert v["overall_passed"] is True
        assert v["freshness"]["status"] == "passed"


def test_stale_stickers_and_incomplete_or_stale_exports_blocked(tmp_path: Path, finish_static_quick):
    svc = StudioService(projects_root=tmp_path)
    mascot = generate_demo_mascot_image(tmp_path / "m.png", size=128)
    svc.run_quick_single_image(
        mascot,
        "rc6_exports",
        presets=["C"],
        platforms=["windows", "macos"],
        animated=False,
        include_pointer_only=False,
    )
    svc.update_plan("rc6_exports", {"n_frames": 4, "fps": 12})
    finish_static_quick(svc, "rc6_exports")
    svc.build_animated("rc6_exports")
    svc.approve_stage("rc6_exports", "animated_approved", confirmed=True)
    svc.package_project("rc6_exports", presets=["C"], platforms=["windows", "macos"], mode="animated")

    pdir = svc.project_dir("rc6_exports")
    server = create_server("127.0.0.1", 0, projects_root=tmp_path)
    port = server.server_address[1]
    th = threading.Thread(target=server.serve_forever, daemon=True)
    th.start()
    base = f"http://127.0.0.1:{port}"
    try:
        # 0. Fresh baseline: everything ready & HTTP 200
        with urllib.request.urlopen(f"{base}/api/projects/rc6_exports") as r:
            st0 = json.loads(r.read().decode("utf-8"))
        exp0 = st0["exports"]
        assert exp0["static_stickers_ready"] is True and exp0["animated_stickers_ready"] is True
        assert exp0["stale_exports"] == []
        assert all(z["fresh"] for z in exp0["windows_zips"])
        assert all(i["fresh"] for i in exp0["windows_installers"])
        assert all(c["fresh"] for c in exp0["macos_capes"])

        # 1. Incomplete animated stickers (16/17 GIFs) -> marked incomplete & HTTP 409!
        gif17 = pdir / "stickers_animated" / "17_Person.gif"
        gif17_bak = gif17.read_bytes()
        gif17.unlink()
        st1 = svc.get_project_status("rc6_exports")
        assert st1["exports"]["animated_stickers_ready"] is False
        assert st1["exports"]["animated_stickers_status"] == "incomplete"
        with pytest.raises(urllib.error.HTTPError) as e_inc:
            urllib.request.urlopen(f"{base}/api/projects/rc6_exports/download/stickers-animated.zip")
        assert e_inc.value.code == 409
        gif17.write_bytes(gif17_bak)

        # 2. Stale animated build (edit fps 12 -> 10) -> animated stickers + animated cursor exports blocked 409,
        #    while untouched static exports remain fresh & HTTP 200!
        svc.update_plan("rc6_exports", {"fps": 10})
        st2 = svc.get_project_status("rc6_exports")
        exp2 = st2["exports"]
        assert exp2["animated_stickers_ready"] is False and exp2["animated_stickers_status"] == "stale"
        assert exp2["static_stickers_ready"] is True and exp2["static_stickers_status"] == "ready"
        anim_zip = next(z for z in exp2["windows_zips"] if "_Animated_" in z["name"])
        stat_zip = next(z for z in exp2["windows_zips"] if "_Static_" in z["name"])
        anim_inst = next(i for i in exp2["windows_installers"] if i["name"] == "install_cursors_animated.ps1")
        stat_inst = next(i for i in exp2["windows_installers"] if i["name"] == "install_cursors_static.ps1")
        assert anim_zip["fresh"] is False and anim_zip["status"] == "stale"
        assert stat_zip["fresh"] is True and stat_zip["status"] == "ready"
        assert anim_inst["fresh"] is False and stat_inst["fresh"] is True

        for blocked_url in (
            f"{base}/api/projects/rc6_exports/download/stickers-animated.zip",
            f"{base}/files/rc6_exports/{anim_zip['rel']}",
            f"{base}/files/rc6_exports/{anim_inst['rel']}",
        ):
            with pytest.raises(urllib.error.HTTPError) as eb:
                urllib.request.urlopen(blocked_url)
            assert eb.value.code == 409, f"Expected 409 for stale export {blocked_url}, got {eb.value.code}"

        # Static exports are still untouched and downloadable!
        with urllib.request.urlopen(f"{base}/api/projects/rc6_exports/download/stickers-static.zip") as r:
            assert r.status == 200 and r.read(2) == b"PK"
        with urllib.request.urlopen(f"{base}/files/rc6_exports/{stat_zip['rel']}") as r:
            assert r.status == 200 and r.read(2) == b"PK"

        # 3. Corrupt/incomplete static cursor package (truncate 1 .ani) -> marked incomplete & HTTP 409!
        ani_p = pdir / "dist" / "windows" / "rc6_exports_Static_C" / "Normal.ani"
        ani_p.write_bytes(b"")
        st3 = svc.get_project_status("rc6_exports")
        stat_zip3 = next(z for z in st3["exports"]["windows_zips"] if "_Static_" in z["name"])
        assert stat_zip3["fresh"] is False and stat_zip3["status"] == "incomplete"
        with pytest.raises(urllib.error.HTTPError) as e_corrupt:
            urllib.request.urlopen(f"{base}/files/rc6_exports/{stat_zip3['rel']}")
        assert e_corrupt.value.code == 409

        # 4. Incomplete static stickers (16/17 PNGs) -> HTTP 409!
        (pdir / "stickers_static" / "17_Person.png").unlink()
        with pytest.raises(urllib.error.HTTPError) as e_st_inc:
            urllib.request.urlopen(f"{base}/api/projects/rc6_exports/download/stickers-static.zip")
        assert e_st_inc.value.code == 409
    finally:
        server.shutdown()
        server.server_close()


def test_unified_eye_readiness_matches_actual_renderer_decision(tmp_path: Path, finish_static_quick):
    svc = StudioService(projects_root=tmp_path)
    mascot = generate_demo_mascot_image(tmp_path / "m.png", size=192)
    svc.run_quick_single_image(
        mascot,
        "rc6_eyes",
        presets=["C"],
        platforms=["windows"],
        animated=False,
        include_pointer_only=False,
    )
    finish_static_quick(svc, "rc6_eyes")
    pdir = svc.project_dir("rc6_eyes")

    # Helper: featureless circle sprite (zero auto-detectable eyes)
    blank_face = Image.new("RGBA", (512, 512), (0, 0, 0, 0))
    ImageDraw.Draw(blank_face).ellipse([96, 96, 416, 416], fill=(248, 232, 218, 255), outline=(30, 34, 56, 255), width=6)

    # Misaligned tiny corner blob for blink_Normal.png (IoU < 0.80 -> MUST be rejected!)
    misaligned = Image.new("RGBA", (512, 512), (0, 0, 0, 0))
    ImageDraw.Draw(misaligned).ellipse([12, 12, 92, 92], fill=(248, 232, 218, 255))

    # Case 1: Mismatched blink_Normal.png + sprite WITH auto-detectable eyes -> falls back to "auto" (NOT "blink_sprite"!)
    (pdir / "raw" / "blink_Normal.png").parent.mkdir(parents=True, exist_ok=True)
    misaligned.save(pdir / "raw" / "blink_Normal.png", "PNG")
    info1 = svc.get_state_eye_info("rc6_eyes", "Normal")
    sum1 = svc.get_all_states_eye_summary("rc6_eyes")
    norm1 = next(s for s in sum1["states"] if s["key"] == "Normal")
    assert info1["blink_sprite_exists"] is True
    assert info1["blink_sprite_usable"] is False
    assert info1["blink_sprite_rejected"] is True
    assert info1["status"] == "auto" and norm1["status"] == "auto" and norm1["will_blink"] is True

    # Case 2: Mismatched blink_Normal.png + featureless sprite (no auto eyes) -> MUST report missing_eyes (NOT ready!)
    blank_face.save(pdir / "stickers_static" / "01_Normal.png", "PNG")
    info2 = svc.get_state_eye_info("rc6_eyes", "Normal")
    sum2 = svc.get_all_states_eye_summary("rc6_eyes")
    norm2 = next(s for s in sum2["states"] if s["key"] == "Normal")
    assert info2["status"] == "missing_eyes" and info2["will_blink"] is False
    assert info2["blink_sprite_usable"] is False and info2["blink_sprite_rejected"] is True
    assert norm2["status"] == "missing_eyes" and norm2["will_blink"] is False
    assert "Normal" in sum2["missing_blink_states"]
    assert sum2["blink_ready"] == sum2["blink_total"] - 1

    # Verify 256px vs 320px parity of resolve_blink_plan!
    m = ProjectManifest.load(pdir)
    st_norm = next(s for s in m.states if s["key"] == "Normal")
    p256 = resolve_blink_plan(blank_face.resize((256, 256)), st_norm, m.palette, blink_sprite=misaligned)
    p320 = resolve_blink_plan(blank_face.resize((320, 320)), st_norm, m.palette, blink_sprite=misaligned)
    assert p256["status"] == p320["status"] == "missing_eyes"
    assert p256["will_blink"] is False and p320["will_blink"] is False

    # Case 3: Single-eye override is rejected by update_plan AND ignored consistently if present in legacy manifest!
    with pytest.raises(ValueError, match="2 valid"):
        svc.update_plan("rc6_eyes", {"eye_overrides": {"Normal": [[100, 110, 10, 10]]}})
    m.eye_overrides["Normal"] = [[100, 110, 10, 10]]
    m.save(pdir)
    info3 = svc.get_state_eye_info("rc6_eyes", "Normal")
    sum3 = svc.get_all_states_eye_summary("rc6_eyes")
    norm3 = next(s for s in sum3["states"] if s["key"] == "Normal")
    assert info3["partial_override"] is True and info3["status"] == "missing_eyes" and info3["will_blink"] is False
    assert norm3["partial_override"] is True and norm3["status"] == "missing_eyes" and norm3["will_blink"] is False

    # Case 4: Valid aligned blink_Normal.png (IoU >= 0.80) on featureless sprite -> usable & ready across summary + renderer!
    m.eye_overrides.pop("Normal", None)
    m.save(pdir)
    aligned_blink = blank_face.copy()
    ImageDraw.Draw(aligned_blink).line([(170, 220), (220, 220)], fill=(25, 30, 55, 255), width=8)
    ImageDraw.Draw(aligned_blink).line([(292, 220), (342, 220)], fill=(25, 30, 55, 255), width=8)
    aligned_blink.save(pdir / "raw" / "blink_Normal.png", "PNG")
    info4 = svc.get_state_eye_info("rc6_eyes", "Normal")
    sum4 = svc.get_all_states_eye_summary("rc6_eyes")
    norm4 = next(s for s in sum4["states"] if s["key"] == "Normal")
    assert info4["status"] == "blink_sprite" and info4["blink_sprite_usable"] is True and info4["will_blink"] is True
    assert norm4["status"] == "blink_sprite" and norm4["will_blink"] is True
    assert "Normal" not in sum4["missing_blink_states"]

    frames_out = animate_sprite_frames(blank_face.resize((256, 256)), st_norm, m.palette, n_frames=8, blink_sprite=aligned_blink)
    assert len(frames_out) == 8

    # Web UI contracts for RC6 fixes
    html = (get_web_static_dir() / "index.html").read_text(encoding="utf-8")
    for token in (
        "validEyes.length < 2",
        "info.blink_sprite_usable",
        "info.blink_sprite_rejected",
        "stale_exports",
        "exp.static_stickers_ready",
        "exp.animated_stickers_ready",
        "ga.animated_approved && !vg.animated_approved",
    ):
        assert token in html, f"Expected RC6 Web UX guard missing: {token}"
