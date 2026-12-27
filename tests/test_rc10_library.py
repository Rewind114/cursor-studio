"""Only generated fixtures in an isolated library. Never act on installed cursors."""
from io import BytesIO
from zipfile import ZipFile

import pytest
from PIL import Image

from cursor_studio.core.layout_engine import checked_layout, compose_cursor_frame
from cursor_studio.core.pointer_engine import render_pointer_icon
from cursor_studio.schema import ProjectManifest, load_pointer_styles
from cursor_studio.services import StudioService
from cursor_studio.services.gallery import export_gallery
from cursor_studio.services.library import backup, restore, thumbnail


def _sample(tmp_path):
    svc = StudioService(tmp_path / "测试 John's work")
    svc.run_offline_demo("sample")
    svc.update_plan("sample", {"n_frames": 4, "fps": 10})
    return svc


def _advance(svc, name, gates):
    for gate in gates:
        svc.approve_stage(name, gate, confirmed=True)
        svc.advance_quick(name)


@pytest.mark.parametrize("name", ["../bad", "a/b", "C:\\bad", "NUL", " "])
def test_invalid_restore_name(tmp_path, name):
    svc = StudioService(tmp_path)
    with pytest.raises(ValueError):
        restore(svc, name, b"invalid")
    assert not list(tmp_path.iterdir())


def test_backup_rejects_untrusted_members_and_keeps_original(tmp_path):
    svc = _sample(tmp_path)
    payload = backup(svc, "sample")
    existing = svc.project_dir("sample") / "project.json"
    before = existing.read_bytes()
    with pytest.raises(FileExistsError):
        restore(svc, "sample", payload)
    stream = BytesIO(payload)
    with ZipFile(stream, "a") as z:
        z.writestr("../outside", "never extract")
    with pytest.raises(ValueError, match="Unexpected"):
        restore(svc, "copy", stream.getvalue())
    assert not svc.project_dir("copy").exists()
    assert not (svc.projects_root / "outside").exists()
    assert existing.read_bytes() == before
    assert not list(svc.projects_root.glob(".restore-*"))


def test_round_trip_masks_layout_eyes_without_approvals(tmp_path):
    svc = _sample(tmp_path)
    _advance(svc, "sample", ["planned", "pilot_approved"])
    svc.update_plan("sample", {"layout_changes": {"Normal": {"pointer": 111, "x": 35}}})
    result = svc.build_static("sample")
    assert result["rendered_states"] == ["Normal"]
    svc.approve_stage("sample", "static_approved", confirmed=True)
    edit = {"rig_points": {"neck": [.52, .58]},
            "rig_masks": {"prop": [{"radius": .08, "points": [[.4, .74], [.52, .8]]}]},
            "motion_locked": True}
    eyes = [[94, 95, 5, 6], [131, 95, 5, 6]]
    svc.update_plan("sample", {"motion_changes": {"Normal": edit},
                               "eye_overrides": {"Normal": eyes}})
    assert Image.open(BytesIO(thumbnail(svc, "sample"))).width <= 144
    restore(svc, "副本", backup(svc, "sample"))
    other = svc.project_dir("副本")
    manifest = ProjectManifest.load(other)
    assert manifest.stage == "init" and not any(manifest.gate_approvals.values())
    assert manifest.eye_overrides["Normal"] == eyes
    for key, val in edit.items():
        assert manifest.states[0][key] == val
    assert manifest.states[0]["layout"] == {"pointer": 111, "x": 35}
    assert len(list((other / "stickers_static").glob("*.png"))) == 17
    assert manifest.ascii_name != ProjectManifest.load(svc.project_dir("sample")).ascii_name
    _advance(svc, "副本", ["planned", "pilot_approved"])
    assert ProjectManifest.load(other).stage == "static_ready"
    for path in (other / "stickers_static").glob("*.png"):
        assert path.read_bytes() == (svc.project_dir("sample") / "stickers_static" / path.name).read_bytes()


def test_gallery_sanitizes_title_and_only_shares_approved_assets(tmp_path):
    svc = _sample(tmp_path)
    svc.update_plan("sample", {"display_title": "</script><script>alert(1)</script>"})
    _advance(svc, "sample", ["planned", "pilot_approved"])
    with pytest.raises(ValueError):
        export_gallery(svc, "sample")
    svc.approve_stage("sample", "static_approved", confirmed=True)
    (svc.project_dir("sample") / "preview.html").write_text("UNTRUSTED")
    with ZipFile(BytesIO(export_gallery(svc, "sample"))) as z:
        html = z.read("index.html")
        assert b"<script>alert" not in html and b"UNTRUSTED" not in html
        assert b"const available = false" in html
        assert len(z.namelist()) == 86
        assert all(p == "index.html" or p.endswith(".png") for p in z.namelist())


def test_cached_trial_matches_unchanged_frame_and_separates_edits(tmp_path):
    svc = _sample(tmp_path)
    _advance(svc, "sample", ["planned", "pilot_approved"])
    svc.approve_stage("sample", "static_approved", confirmed=True)
    first = svc.preview_motion("sample", "Normal", {}, atlas=True)
    assert svc.preview_motion("sample", "Normal", {"motion_locked": True}, atlas=True) == first
    assert svc.preview_motion("sample", "Normal", {"motion_preset": "still"}, atlas=True) != first
    assert len(svc._preview_cache) == 2
    assert Image.open(BytesIO(first[1])).size == (256, 1024)


def test_layout_hotspot_and_limits():
    sprite = Image.new("RGBA", (96, 96), "white")
    for invalid in ({"pointer": 150}, {"gap": True}, {"y": -1}, {"wrong": 1}):
        with pytest.raises(ValueError):
            checked_layout(invalid)
    for style in load_pointer_styles()["styles"]:
        for key in ("Normal", "Text", "HandWriting", "Precision", "Busy", "Link"):
            icon, point = render_pointer_icon(key, {}, style_name=style)
            _, a = compose_cursor_frame(icon, point, sprite, layout={"x": 0, "y": 0})
            _, b = compose_cursor_frame(icon, point, sprite, layout={"x": 100, "gap": 20})
            assert a == b
