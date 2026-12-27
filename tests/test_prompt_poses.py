"""Exercise bilingual prompt choices without approving or altering real projects."""

import json
import zipfile

import pytest

from cursor_studio.core.quick_variants import generate_demo_mascot_image
from cursor_studio.paths import get_web_static_dir
from cursor_studio.prompts.analysis_validator import validate_character_analysis_json
from cursor_studio.prompts.engine import build_all_task_cards
from cursor_studio.prompts.poses import POSES, pose_menu, prompt_draft
from cursor_studio.schema import ProjectManifest
from cursor_studio.services import StudioService


def test_all_poses_have_distinct_bilingual_choices_and_consistent_cards():
    manifest = ProjectManifest()
    assert list(POSES) == [s["key"] for s in manifest.states]
    assert len(POSES) == 17
    for variant in range(4):
        choices = {k: min(variant, len(v) - 1) for k, v in POSES.items()}
        draft = prompt_draft(manifest, choices)
        cards = build_all_task_cards(draft, rework_state="Busy")
        for lang in ("zh", "en"):
            field = "prompt_" + lang
            raw = cards["analysis"][field]
            schema = json.loads(raw[raw.index("{"):])
            record, _ = validate_character_analysis_json(schema, list(POSES))
            poses = record["state_pose_overrides"]
            assert len(set(poses.values())) == 17
            for i, (key, options) in enumerate(POSES.items()):
                assert len(options) >= 4
                text = getattr(options[choices[key]], lang)
                assert poses[key] == text
                assert text in cards["sheets"][f"sheet{i // 6 + 1}"][field]
                if key in {"Normal", "Busy"}:
                    assert text in cards["pilot"][field]
                    for j, alt in enumerate(options):
                        if j != choices[key]:
                            assert getattr(alt, lang) not in cards["pilot"][field]
            assert poses["Normal"] in cards["sheets"]["sheet3"][field]
            assert poses["Busy"] in cards["rework"][field]
            assert "48" in cards["pilot"][field]


@pytest.mark.parametrize("bad", [{"Fake": 1}, {"Normal": True}, {"Busy": -1}, {"Working": len(POSES["Working"])},
                                 {"Busy": None}, {"Help": "1"}, ["Busy"]])
def test_invalid_pose_choices_are_rejected(bad):
    with pytest.raises(ValueError):
        prompt_draft(ProjectManifest(), bad)


def test_pose_selection_is_a_draft_and_respects_imported_projects(tmp_path):
    svc = StudioService(projects_root=tmp_path)
    svc.init_project("test_pose", generate_demo_mascot_image(tmp_path / "ref.png", size=144))
    custom = "hold an emerald umbrella"
    svc.import_character_analysis("test_pose", {"state_pose_overrides": {"Busy": custom}})
    pdir = svc.project_dir("test_pose")
    before = ProjectManifest.load(pdir)
    assert pose_menu(before.states[3])[0]["zh"] == custom
    choices = {"Normal": 1, "Busy": 2}
    cards = svc.get_task_cards("test_pose", pose_choices=choices)
    assert custom not in cards["pilot"]["prompt_en"]
    assert len(cards["pose_options"]["Busy"]) == 1 + len(POSES["Busy"])  # Imported pose plus four presets
    pack = svc.export_task_pack("test_pose", pose_choices=choices)
    with zipfile.ZipFile(pack["absolute_path"]) as z:
        for key, path in (("pilot", "01_pilot_2x1_prompt.md"), ("analysis", "00_character_analysis_prompt.md")):
            assert z.read(path).decode() == cards[key]["markdown"]
        assert json.loads(z.read("manifest_summary.json"))["states"][3]["pose_prompt"] == POSES["Busy"][2].en
    after = ProjectManifest.load(pdir)
    assert before.states == after.states and before.stage == after.stage == "init"
    assert before.gate_versions == after.gate_versions
    assert custom in svc.get_task_cards("test_pose")["pilot"]["prompt_zh"]


@pytest.mark.parametrize("language", ["zh", "en"])
def test_single_language_web_export_and_pilot(tmp_path, language):
    svc = StudioService(projects_root=tmp_path)
    svc.init_project("sample", generate_demo_mascot_image(tmp_path / "ref.png", size=144))
    choices = {"Normal": 2, "Busy": 1}
    cards = svc.get_task_cards("sample", pose_choices=choices)
    other = "zh" if language == "en" else "en"
    pack = svc.export_task_pack("sample", pose_choices=choices, language=language)
    with zipfile.ZipFile(pack["absolute_path"]) as z:
        for card, name in [(cards["analysis"], "00_character_analysis_prompt.md"),
                           (cards["pilot"], "01_pilot_2x1_prompt.md"),
                           (cards["sheets"]["sheet1"], "02_static_sheet1_prompt.md"),
                           (cards["remaining_sheets"]["rest15"], "remaining/rest15.md"),
                           (cards["remaining_sheets"]["rest9"], "remaining/rest9.md"),
                           (cards["remaining_sheets"]["rest6"], "remaining/rest6.md")]:
            doc = z.read(name).decode()
            assert card["prompt_" + language] in doc and card["prompt_" + other] not in doc
        assert json.loads(z.read("manifest_summary.json"))["states"][3]["pose_prompt"] == getattr(POSES["Busy"][1], language)
        for name in z.namelist():
            if name.endswith(".md"):
                assert "## English Prompt" not in z.read(name).decode()
                assert "## 中文提示词" not in z.read(name).decode()
        pilot_text = z.read("01_pilot_2x1_prompt.md").decode()
    with pytest.raises(ValueError):
        svc.export_task_pack("sample", language="../bad")
    svc.approve_stage("sample", "planned", confirmed=True)
    svc.run_pilot("sample", pose_choices=choices, prompt_language=language)
    assert (svc.project_dir("sample") / "pilot/prompt_pilot.md").read_text("utf8") == pilot_text


def test_workbench_has_one_language_and_one_project_export():
    html = (get_web_static_dir() / "index.html").read_text(encoding="utf-8")
    assert html.count('id="btn-lang-toggle"') == 1
    assert "setCardLang(" not in html and "CARD_LANG" not in html
    assert html.count('data-i18n="hdr.task_pack"') == 1 and 'data-i18n="dl.pack"' not in html
    assert html.count('id="btn-copy-') == 5
    for slot in ("analysis", "pilot", "sheet", "rework", "bframe"):
        assert html.count(f'id="btn-copy-{slot}"') == 1
    assert "L(card.prompt_zh, card.prompt_en)" in html
    for slot in ("static-preview-area", "static-qa-box", "pilot-review", "static-review", "sheet-progress"):
        assert html.count(f'id="{slot}"') == 1
    for slot in ("pilot-upload", "sheet-upload", "batch17-upload", "bframe-upload"):
        element = html.split(f'id="{slot}"', 1)[1].split(">", 1)[0]
        assert "this.value=''" in element  # A retry with the same file must fire change again.
    # Saving eye markers must not silently commit unsaved motion slider edits.
    assert "await buildAnimatedAsync(false, false);" in html
    # Pose choices persist across tabs via localStorage.
    studio_js = (get_web_static_dir() / "studio.js").read_text(encoding="utf-8")
    assert "localStorage.setItem(poseStorageKey()" in studio_js


def test_imported_pose_plan_and_picture_are_separate(tmp_path):
    from PIL import Image

    svc = StudioService(projects_root=tmp_path)
    picture = generate_demo_mascot_image(tmp_path / "ref.png", size=144)
    name = "artwork"
    svc.run_quick_single_image(picture, name)
    svc.import_character_analysis(name, {"state_pose_overrides": {"Normal": "holding a basket", "Busy": "hands on head"}})
    status = svc.get_project_status(name)
    assert status["has_character_analysis"] and status["counts"]["static_stickers"] == 0
    assert not status["assets"]["pilot_preview_exists"]
    svc.approve_stage(name, "planned", confirmed=True)
    svc.advance_quick(name)
    assert svc.get_project_status(name)["qa_reports"]["pilot"]["artwork_source"] == "quick"
    sheet = Image.new("RGBA", (320, 160))
    with Image.open(picture) as im:
        sheet.alpha_composite(im, (8, 8))
        sheet.alpha_composite(im.transpose(Image.Transpose.FLIP_LEFT_RIGHT), (168, 8))
    path = tmp_path / "drawing.png"
    sheet.save(path)
    svc.import_pilot_sheet(name, path)
    status = svc.get_project_status(name)
    assert status["qa_reports"]["pilot"]["artwork_source"] == "import"
    assert not status["valid_gates"]["pilot_approved"]
    assert status["counts"]["static_stickers"] == 0
    svc.inspect_quality(name, target_kind="pilot")
    assert svc.get_project_status(name)["qa_reports"]["pilot"]["artwork_source"] == "import"


@pytest.mark.parametrize("batches", [("rest15",), ("rest9", "rest6"), ("rest6", "rest9")])
def test_remaining_sheets_use_approved_pair_and_map_every_cell(tmp_path, batches):
    from PIL import Image, ImageDraw
    from cursor_studio.prompts.quality_checker import ImageValidationError

    svc = StudioService(projects_root=tmp_path)
    name = "grid"
    ref = generate_demo_mascot_image(tmp_path / "ref.png", size=144)
    svc.run_quick_single_image(ref, name)
    svc.approve_stage(name, "planned", confirmed=True)

    def fixture(key, cols, rows, ids):
        image = Image.new("RGBA", (cols * 144, rows * 144))
        draw = ImageDraw.Draw(image)
        for n, value in enumerate(ids):
            x, y = 144 * (n % cols), 144 * (n // cols)
            draw.rectangle((x + 28, y + 28, x + 114, y + 114), (value * 12, 103, 61, 255))
        path = tmp_path / f"{key}.png"
        image.save(path)
        return path

    svc.import_pilot_sheet(name, fixture("pilot", 2, 1, [1, 4]))
    svc.approve_stage(name, "pilot_approved", confirmed=True)
    cards = svc.get_task_cards(name)["remaining_sheets"]
    rest = [2, 3, *range(5, 18)]
    base = tmp_path / name
    svc.import_static_sheet(name, "sheet1", fixture("old", 3, 2, [7] * 6))
    before = (base / "project.json").read_bytes()
    with pytest.raises(ImageValidationError):
        svc.import_static_sheet(name, "rest15", fixture("wrong", 3, 3, rest[:9]))
    assert before == (base / "project.json").read_bytes()
    for key in batches:
        spec = cards[key]["extra"]
        ids = {"rest15": rest, "rest9": rest[:9], "rest6": rest[9:]}[key]
        assert spec["ids"] == ids
        for lang in ("zh", "en"):
            text = cards[key]["prompt_" + lang]
            assert "#01 " not in text and "#04 " not in text
            assert all(f"#{i:02d} " in text for i in ids)
        path = fixture(key, spec["cols"], spec["rows"], ids)
        result = svc.import_static_sheet(name, key, path)
        assert result["qa_report"]["metrics"]["expected_components"] == len(ids)
    status = svc.get_project_status(name)
    assert set(status["raw_sheets_imported"]) == set(batches)
    assert status["counts"]["static_stickers"] == 17
    assert (base / "raw/sheet1.png").is_file()
    assert status["valid_gates"]["pilot_approved"] and not status["valid_gates"]["static_approved"]
    svc._ensure_static_sprites_from_sheets(base, ProjectManifest.load(base))
    for i in range(1, 18):
        with Image.open(next((base / "stickers_static").glob(f"{i:02d}_*.png"))) as sprite:
            assert sprite.getpixel((256, 256))[0] == i * 12
