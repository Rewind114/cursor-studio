"""RC3 packaging regression tests: cross-version incremental INF & ZIP refresh without re-encoding unchanged ANIs."""

from __future__ import annotations

from pathlib import Path
import zipfile

from cursor_studio.core.quick_variants import generate_demo_mascot_image
from cursor_studio.core.win_packager import build_install_inf, bundle_preset_zip
from cursor_studio.schema import ProjectManifest
from cursor_studio.services import StudioService


def _legacy_rc1_inf(ascii_name: str, scheme_name: str, folder_slug: str, states) -> str:
    """Simulate an older Install.inf template missing the RC2 admin/no-backup/no-rollback notice."""
    current = build_install_inf(ascii_name, scheme_name, folder_slug, states)
    notice = (
        "; Note: INF installs into %SystemRoot%\\Cursors and registers a HKLM RunOnce entry (requires administrator approval,\n"
        "; does NOT create an automatic backup or automatic rollback). Use install_cursors.ps1 / CLI for zero-admin backup & rollback.\n"
    )
    assert notice in current
    return current.replace(notice, "")


def test_incremental_repackage_refreshes_legacy_inf_and_zip_reusing_all_34_ani(tmp_path: Path, monkeypatch, finish_static_quick):
    svc = StudioService(projects_root=tmp_path)
    mascot = generate_demo_mascot_image(tmp_path / "m.png", size=128)
    svc.run_quick_single_image(
        mascot,
        "rc3_inf_upgrade",
        presets=["C"],
        platforms=["windows"],
        animated=False,
        include_pointer_only=True,
    )
    finish_static_quick(svc, "rc3_inf_upgrade")

    pdir = svc.project_dir("rc3_inf_upgrade")
    m = ProjectManifest.load(pdir)
    win_root = pdir / "dist" / "windows"
    slugs = [
        (f"{m.ascii_name}_Static_C", f"{m.ascii_name} Static C"),
        (f"{m.ascii_name}_PointerOnly", f"{m.ascii_name} PointerOnly"),
    ]

    # Simulate historical RC1 package state on disk (old INF template in both dir & ZIP, recorded in project.json)
    ani_hashes_before = {}
    for slug, scheme_name in slugs:
        sdir = win_root / slug
        inf_p = sdir / "Install.inf"
        zip_p = win_root / f"{slug}.zip"
        old_inf_bytes = _legacy_rc1_inf(m.ascii_name, scheme_name, slug, m.states).replace("\n", "\r\n").encode("utf-8")
        inf_p.write_bytes(old_inf_bytes)
        bundle_preset_zip(sdir, zip_p)
        m.record_output(pdir, inf_p)
        m.record_output(pdir, zip_p)
        for st in m.states:
            ani_hashes_before[(slug, st["file"])] = (sdir / st["file"]).read_bytes()
    m.save(pdir)

    # Guard: normal cross-version incremental repackage MUST NOT re-encode ANY of the 34 unchanged .ani files!
    def forbid_ani_reencode(*args, **kwargs):
        raise AssertionError("Unchanged .ani file was unexpectedly re-encoded during INF/ZIP template refresh!")

    monkeypatch.setattr("cursor_studio.services.studio_service.encode_ani_from_frames", forbid_ani_reencode)

    # First normal repackage (NO force=True): updates INF + ZIP + hashes, reuses all 34 ANIs
    res1 = svc.package_project(
        "rc3_inf_upgrade",
        presets=["C"],
        platforms=["windows"],
        mode="static",
        include_pointer_only=True,
    )
    assert res1["packaged_count"] == 0
    assert res1["cached_count"] == 34
    assert set(res1["refreshed_bundles"]) == {slug for slug, _ in slugs}

    for slug, scheme_name in slugs:
        sdir = win_root / slug
        inf_p = sdir / "Install.inf"
        zip_p = win_root / f"{slug}.zip"
        expected_inf = build_install_inf(m.ascii_name, scheme_name, slug, m.states).replace("\n", "\r\n").encode("utf-8")
        dir_inf = inf_p.read_bytes()
        assert dir_inf == expected_inf
        assert b"does NOT create an automatic backup" in dir_inf
        with zipfile.ZipFile(zip_p, "r") as zf:
            assert zf.testzip() is None
            zip_inf = zf.read(f"{slug}/Install.inf")
            assert zip_inf == dir_inf
        for st in m.states:
            assert (sdir / st["file"]).read_bytes() == ani_hashes_before[(slug, st["file"])]

    assert svc.verify_project("rc3_inf_upgrade")["overall_passed"] is True

    # Second normal repackage immediately after: 100% cache hit (zero bundles refreshed!)
    res2 = svc.package_project(
        "rc3_inf_upgrade",
        presets=["C"],
        platforms=["windows"],
        mode="static",
        include_pointer_only=True,
    )
    assert res2["packaged_count"] == 0
    assert res2["cached_count"] == 34
    assert res2["refreshed_bundles"] == []


def test_incremental_repackage_refreshes_zip_when_only_zip_inf_is_stale(tmp_path: Path, monkeypatch, finish_static_quick):
    svc = StudioService(projects_root=tmp_path)
    mascot = generate_demo_mascot_image(tmp_path / "m.png", size=128)
    svc.run_quick_single_image(
        mascot,
        "rc3_zip_only_stale",
        presets=["C"],
        platforms=["windows"],
        animated=False,
        include_pointer_only=False,
    )
    finish_static_quick(svc, "rc3_zip_only_stale")

    pdir = svc.project_dir("rc3_zip_only_stale")
    m = ProjectManifest.load(pdir)
    win_root = pdir / "dist" / "windows"
    slug = f"{m.ascii_name}_Static_C"
    sdir = win_root / slug
    inf_p = sdir / "Install.inf"
    zip_p = win_root / f"{slug}.zip"
    fresh_inf = inf_p.read_bytes()

    # Put stale INF ONLY inside the ZIP (while leaving directory Install.inf fresh!) and record ZIP hash
    old_inf_bytes = _legacy_rc1_inf(m.ascii_name, f"{m.ascii_name} Static C", slug, m.states).replace("\n", "\r\n").encode("utf-8")
    inf_p.write_bytes(old_inf_bytes)
    bundle_preset_zip(sdir, zip_p)
    inf_p.write_bytes(fresh_inf)
    m.record_output(pdir, inf_p)
    m.record_output(pdir, zip_p)
    m.save(pdir)

    monkeypatch.setattr(
        "cursor_studio.services.studio_service.encode_ani_from_frames",
        lambda *a, **kw: (_ for _ in ()).throw(AssertionError("ANI should not be re-encoded")),
    )

    res = svc.package_project("rc3_zip_only_stale", presets=["C"], platforms=["windows"], mode="static", include_pointer_only=False)
    assert res["packaged_count"] == 0 and res["cached_count"] == 17
    assert res["refreshed_bundles"] == [slug]
    with zipfile.ZipFile(zip_p, "r") as zf:
        assert zf.read(f"{slug}/Install.inf") == fresh_inf
    assert svc.verify_project("rc3_zip_only_stale")["overall_passed"] is True


def test_invalid_plan_parameters_rejected_in_init_and_update_plan(tmp_path: Path):
    import pytest

    svc = StudioService(projects_root=tmp_path)
    mascot = generate_demo_mascot_image(tmp_path / "m.png", size=128)

    for bad_kwargs in (
        {"fps": 0},
        {"fps": -5},
        {"fps": True},
        {"n_frames": 0},
        {"n_frames": 100},
        {"n_frames": False},
        {"pointer_style": "nonexistent"},
        {"motif": "nonexistent"},
    ):
        with pytest.raises(ValueError):
            svc.init_project("bad_init", mascot, **bad_kwargs)

    svc.init_project("good_plan", mascot, fps=12, n_frames=6)
    before_bytes = (svc.project_dir("good_plan") / "project.json").read_bytes()
    for bad_update in (
        {"fps": 0},
        {"fps": True},
        {"n_frames": 0},
        {"n_frames": 61},
        {"pointer_style": "bad_style"},
        {"motif": "bad_motif"},
        {"default_presets": ["Z"]},
        {"platforms": ["plan9"]},
    ):
        with pytest.raises(ValueError):
            svc.update_plan("good_plan", bad_update)
    assert (svc.project_dir("good_plan") / "project.json").read_bytes() == before_bytes


def test_decreasing_n_frames_cleans_stale_anim_cache_and_atomic_outputs_leave_no_tmp(tmp_path: Path, finish_static_quick):
    svc = StudioService(projects_root=tmp_path)
    mascot = generate_demo_mascot_image(tmp_path / "m.png", size=128)
    svc.run_quick_single_image(
        mascot,
        "rc3_anim_cache",
        presets=["C"],
        platforms=["windows", "macos"],
        animated=False,
        include_pointer_only=False,
    )
    svc.update_plan("rc3_anim_cache", {"n_frames": 6, "fps": 12})
    finish_static_quick(svc, "rc3_anim_cache")

    # Build 6-frame animation
    r6 = svc.build_animated("rc3_anim_cache")
    assert len(r6["rendered_states"]) == 17
    fdir = svc.project_dir("rc3_anim_cache") / "previews" / "anim_frames_c" / "Normal"
    assert len(list(fdir.glob("f_*.png"))) == 6

    # Lower n_frames to 4 -> stale f_04.png & f_05.png MUST be removed so subsequent run hits 17/17 cache!
    svc.update_plan("rc3_anim_cache", {"n_frames": 4})
    r4_first = svc.build_animated("rc3_anim_cache")
    assert len(r4_first["rendered_states"]) == 17
    assert len(list(fdir.glob("f_*.png"))) == 4

    r4_second = svc.build_animated("rc3_anim_cache")
    assert r4_second["rendered_states"] == [] and len(r4_second["cached_states"]) == 17

    # Approve and package both platforms + export task pack -> zero leftover temp files anywhere!
    svc.approve_stage("rc3_anim_cache", "animated_approved", confirmed=True)
    svc.package_project("rc3_anim_cache", presets=["C"], platforms=["windows", "macos"], mode="animated")
    svc.export_task_pack("rc3_anim_cache")
    pdir = svc.project_dir("rc3_anim_cache")
    assert not list(pdir.rglob("*.tmp.*"))
    assert svc.verify_project("rc3_anim_cache")["overall_passed"] is True
