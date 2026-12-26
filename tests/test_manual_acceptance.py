"""Independent offline acceptance cases. All artwork and approvals are test fixtures."""

import zipfile

import pytest
from PIL import Image

from cursor_studio.core.quick_variants import generate_demo_mascot_image
from cursor_studio.prompts import AnalysisValidationError, ImageValidationError
from cursor_studio.prompts.task_pack import KEY_BFRAME_STATES
from cursor_studio.schema import ProjectManifest, StageTransitionError
from cursor_studio.services import StudioService


@pytest.fixture
def project(tmp_path):
    svc = StudioService(tmp_path)
    image = generate_demo_mascot_image(tmp_path / "ref.png", size=144)
    svc.init_project("sample", image, n_frames=4)
    return svc, svc.project_dir("sample"), image


def pilot(tmp_path, ref, swapped=False):
    sheet = Image.new("RGBA", (320, 160))
    with Image.open(ref) as im:
        poses = [im, im.transpose(Image.Transpose.FLIP_LEFT_RIGHT)]
        if swapped:
            poses.reverse()
        for i, pose in enumerate(poses):
            sheet.alpha_composite(pose, (8 + 160 * i, 8))
    path = tmp_path / "trial.png"
    sheet.save(path)
    return path


def test_quick_and_demo_wait_for_explicit_approval(project):
    svc, _, ref = project
    for result in (svc.run_offline_demo(), svc.run_quick_single_image(ref, "quick")):
        name = result["project_name"]
        assert result["awaiting_approval"] == "planned"
        assert not svc.get_project_status(name)["manifest"]["gate_approvals"]
        with pytest.raises(StageTransitionError):
            svc.approve_stage(name, "planned")
        with pytest.raises(StageTransitionError):
            svc.advance_quick(name)
        assert not (svc.project_dir(name) / "pilot/pilot_preview.png").exists()


def test_analysis_rejects_empty_objects_and_arrays_without_mutation(project):
    svc, folder, _ = project
    before = (folder / "project.json").read_bytes()
    for bad in ('[{"recommended_motif":"star"}]', '{"palette":{"foo":"bar"}}',
                '{"character_notes":null}', '{"palette":{"eye_hint_rgb":[1,2.5,3]}}',
                '{"state_pose_overrides":{}}', '{}'):
        with pytest.raises(AnalysisValidationError):
            svc.import_character_analysis("sample", bad)
    assert (folder / "project.json").read_bytes() == before


def test_import_rejection_leaves_original_files_and_approvals_untouched(project, tmp_path):
    svc, folder, ref = project
    svc.approve_stage("sample", "planned", confirmed=True)
    svc.import_pilot_sheet("sample", pilot(tmp_path, ref))
    svc.approve_stage("sample", "pilot_approved", confirmed=True)
    sprite = folder / "stickers_static/01_Normal.png"
    sprite.write_bytes(ref.read_bytes())
    prior = (folder / "project.json").read_bytes()
    blank = tmp_path / "bad.png"
    Image.new("RGBA", (256, 256)).save(blank)
    with pytest.raises(ImageValidationError) as exc:
        svc.replace_single_state("sample", "Normal", blank)
    assert exc.value.qa_report["passed"] is False
    assert exc.value.rework_card["extra"]["qa_issues_count"] > 0
    with pytest.raises(ImageValidationError):
        svc.import_pilot_sheet("sample", blank)
    with pytest.raises(ImageValidationError):
        svc.import_static_sheet("sample", "sheet1", ref)
    files = {f"{i}.png": ref for i in range(1, 17)}
    for last in ({"01_Normal.png": ref}, {"17.png": blank}, {"17.png": ref, "18.png": ref}):
        with pytest.raises(ImageValidationError):
            svc.import_existing_17_sprites("sample", {**files, **last})
    assert (folder / "project.json").read_bytes() == prior
    assert list(sprite.parent.iterdir()) == [sprite]
    assert sprite.read_bytes() == ref.read_bytes()
    assert svc.get_project_status("sample")["valid_gates"]["pilot_approved"]


def test_reimport_pilot_revokes_downstream_and_invalidates_dist(project, tmp_path):
    svc, folder, ref = project
    svc.approve_stage("sample", "planned", confirmed=True)
    svc.import_pilot_sheet("sample", pilot(tmp_path, ref))
    svc.approve_stage("sample", "pilot_approved", confirmed=True)
    for st in ProjectManifest.load(folder).states:
        dst = folder / "stickers_static" / f"{st['id']:02d}_{st['key']}.png"
        dst.write_bytes(ref.read_bytes())
    svc.build_static("sample")
    svc.approve_stage("sample", "static_approved", confirmed=True)
    svc.package_project("sample", presets=["C"], platforms=["windows"], mode="static")
    assert svc.verify_project("sample")["overall_passed"]

    with zipfile.ZipFile(svc.export_task_pack("sample")["absolute_path"]) as pack:
        assert pack.testzip() is None
        for key in KEY_BFRAME_STATES:
            frame = svc.get_task_cards("sample", bframe_state=key)["bframe"]["attachments"][0]
            assert pack.read(frame) == (folder / frame).read_bytes()

    svc.import_pilot_sheet("sample", pilot(tmp_path, ref, swapped=True))
    status = svc.get_project_status("sample")
    assert status["manifest"]["stage"] == "pilot_ready"
    assert set(status["stale_artifacts"]) == {"static", "package_static"}
    assert [k for k, v in status["valid_gates"].items() if v] == ["planned"]
    assert svc.verify_project("sample")["freshness"]["status"] == "stale"
    with pytest.raises(StageTransitionError):
        svc.package_project("sample", mode="static")
    svc.approve_stage("sample", "pilot_approved", confirmed=True)
    svc.build_static("sample")
    assert svc.get_project_status("sample")["manifest"]["stage"] == "static_ready"


def test_plan_changes_and_missing_pilot_fingerprint(project, tmp_path):
    svc, folder, ref = project
    svc.approve_stage("sample", "planned", confirmed=True)
    svc.import_pilot_sheet("sample", pilot(tmp_path, ref))
    svc.approve_stage("sample", "pilot_approved", confirmed=True)
    m = ProjectManifest.load(folder)
    m.gate_versions.pop("pilot_approved")
    assert not m.is_gate_valid("pilot_approved", folder)
    svc.update_plan("sample", {"fps": 16, "palette": {"outline": m.palette["outline"].lower()}})
    assert svc.get_project_status("sample")["valid_gates"]["pilot_approved"]
    result = svc.import_character_analysis("sample", {"character_notes": "Different design"})
    assert result["stage"] == "init"
    assert not result["manifest"]["gate_approvals"]
    assert not svc.get_task_cards("sample")["references"]["style_anchor_exists"]
