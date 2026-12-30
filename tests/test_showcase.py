"""Offline gallery contracts, using only generated artwork in temporary folders."""
import hashlib
import json

import pytest
from PIL import Image

from cursor_studio.schema import ProjectManifest
from cursor_studio.services import StudioService, showcase


@pytest.fixture
def gallery(tmp_path):
    svc = StudioService(tmp_path)
    directory = tmp_path / ".showcase"
    source = StudioService(directory)
    source.run_offline_demo("sample")
    folder = directory / "sample"
    (folder / "cards").mkdir()
    (folder / "stickers_static").mkdir(exist_ok=True)
    for key, state in showcase.STATES.items():
        img = Image.new("RGBA", (512, 512))
        img.paste((120, 50, 255, 255), (120, 85, 300, 400))
        img.save(folder / "cards" / (key + ".png"))
        img.save(source._sticker_path(folder, state))
    data = b"fixture"
    (folder / "windows.zip").write_bytes(data)
    package = {"size":len(data), "sha256":hashlib.sha256(data).hexdigest()}
    (folder / "edition.json").write_text(json.dumps({"title":"Sample", "packages":{"windows":package}}))
    return svc, folder


def test_restricted_gallery_and_changed_download(gallery):
    svc, folder = gallery
    assert not svc.list_projects()
    assert showcase.catalog(svc) == [{"id":"sample", "title":"Sample", "platforms":["windows"]}]
    assert showcase.asset(svc, "sample", "windows")[0] == b"fixture"
    for slug, key in [("sample", "project.json"), ("..", "Normal"), ("sample", "macos")]:
        with pytest.raises((ValueError, FileNotFoundError)):
            showcase.asset(svc, slug, key)
    (folder / "windows.zip").write_bytes(b"changed")
    with pytest.raises(ValueError, match="integrity"):
        showcase.asset(svc, "sample", "windows")


def test_edit_is_staged_and_isolated(gallery):
    svc, folder = gallery
    draft = {"state":"Help", "layout":{"character":80}, "title":"Sample copy"}
    assert showcase.customize(svc, "sample", draft, None, save=False)["image"]
    for invalid in ({"state":"../Normal"}, {"state":"Normal","layout":{"gap":200}}):
        with pytest.raises(ValueError):
            showcase.customize(svc, "sample", invalid, None, save=True)
    assert not svc.list_projects()
    result = showcase.customize(svc, "sample", draft, None, save=True)
    copy = svc.project_dir(result["project_name"])
    manifest = ProjectManifest.load(copy)
    assert not manifest.gate_approvals and manifest.stage == "init"
    assert manifest.display_title == "Sample copy"
    assert manifest.style_anchor and (copy / manifest.style_anchor).exists()
    assert not (copy / "windows.zip").exists()
    for state in manifest.states:
        assert state.get("layout") == ({"character":80} if state["key"] == "Help" else {})
        assert svc._sticker_path(copy, state).read_bytes() == svc._sticker_path(folder, state).read_bytes()
    assert not ProjectManifest.load(folder).states[1].get("layout")



def test_optional_motion_and_restricted_preview(gallery):
    svc, folder = gallery
    motion = folder / "motion"
    motion.mkdir()
    assert not showcase.catalog(svc)[0].get("animated")
    for key in showcase.STATES:
        frame = Image.new("RGBA", (8, 8), "red")
        frame.save(motion / (key + ".gif"), save_all=True, duration=50, loop=0,
                   append_images=[Image.new("RGBA", (8, 8), "blue")])
    assert showcase.catalog(svc)[0]["animated"]
    data, filename = showcase.asset(svc, "sample", "playBusy")
    assert filename is None and data.startswith(b"GIF")
    with pytest.raises(ValueError):
        showcase.asset(svc, "sample", "play../project")


def test_showcase_copy_preserves_twelve_poses(gallery):
    svc, folder = gallery
    path = folder / "raw/poses_Help.png"
    path.parent.mkdir(exist_ok=True)
    Image.new("RGBA", (6144, 512), "purple").save(path)
    m = ProjectManifest.load(folder)
    m.states[1].update(motion_mode="poses", pose_engine="rife20")
    m.save(folder)
    result = showcase.customize(svc, "sample", {"state":"Help", "layout":{"gap":-10}}, None, save=True)
    copy = svc.project_dir(result["project_name"])
    assert (copy / "raw/poses_Help.png").read_bytes() == path.read_bytes()
    assert ProjectManifest.load(copy).states[1]["pose_engine"] == "rife20"
    Image.new("RGBA", (6656, 512), "blue").save(path)
    with pytest.raises(ValueError, match="Invalid pose strip"):
        showcase.customize(svc, "sample", {"state":"Help"}, None, save=True)
    assert len(svc.list_projects()) == 1


def test_portable_catalog_merges_and_prefers_local_editions(gallery, monkeypatch):
    import shutil
    svc, folder = gallery
    monkeypatch.setattr(showcase, "is_frozen_portable", lambda: True)
    monkeypatch.setattr(showcase, "get_portable_app_dir", lambda: svc.projects_root)
    assert showcase.catalog(svc)
    folder.parent.rename(svc.projects_root / "showcase")
    assert showcase.catalog(svc)
    (svc.projects_root / ".showcase").mkdir()
    assert showcase.catalog(svc)[0]["id"] == "sample"
    bundled = svc.projects_root / "showcase" / "sample"
    shutil.copytree(bundled, folder)
    shutil.copytree(bundled, bundled.with_name("other"))
    meta = json.loads((folder / "edition.json").read_bytes())
    meta["title"] = "Local"
    (folder / "edition.json").write_text(json.dumps(meta))
    assert [item["title"] for item in showcase.catalog(svc)] == ["Sample", "Local"]
    assert showcase._edition(svc, "sample") == folder


@pytest.mark.parametrize("status", ["missing", "ready"])
def test_portable_copy_works_without_optional_model(gallery, monkeypatch, status):
    from cursor_studio.core import rife
    svc, folder = gallery
    monkeypatch.setattr(showcase, "is_frozen_portable", lambda: True)
    monkeypatch.setattr(showcase, "get_portable_app_dir", lambda: svc.projects_root)
    monkeypatch.setattr(rife, "status", lambda: status)
    strip = folder / "raw/poses_Help.png"
    strip.parent.mkdir(exist_ok=True)
    Image.new("RGBA", (1024, 512), "blue").save(strip)
    m = ProjectManifest.load(folder)
    m.states[1].update(motion_mode="poses", pose_engine="rife20")
    m.save(folder)
    result = showcase.customize(svc, "sample", {"state":"Normal"}, None, save=True)
    copy = svc.project_dir(result["project_name"])
    assert ProjectManifest.load(copy).states[1]["pose_engine"] == ("standard" if status == "missing" else "rife20")
    assert bool(result.get("standard_interpolation")) == (status == "missing")
    assert ProjectManifest.load(folder).states[1]["pose_engine"] == "rife20"
    assert strip.read_bytes() == (copy / "raw/poses_Help.png").read_bytes()


def test_portable_export_excludes_private_inputs_and_rejects_damage(gallery, monkeypatch):
    from pathlib import Path
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    from build_portable import stage_showcase
    svc, folder = gallery
    (folder / "private.txt").write_text("private")
    motion = folder / "motion"
    motion.mkdir()
    for key in showcase.STATES:
        Image.new("RGB", (8, 8), "red").save(motion / (key + ".gif"), save_all=True, loop=0,
                                              append_images=[Image.new("RGB", (8, 8), "blue")])
    output = svc.projects_root / "release"
    assert stage_showcase(folder, output) == "Sample"
    theme = output / folder.name
    assert {p.name for p in theme.iterdir()} == {
        "cards", "motion", "stickers_static", "project.json", "edition.json", "windows.zip"}
    assert ProjectManifest.load(theme).source_image == "stickers_static/01_Normal.png"
    (folder / "windows.zip").write_bytes(b"altered")
    with pytest.raises(ValueError, match="Corrupt download"):
        stage_showcase(folder, svc.projects_root / "damaged")
