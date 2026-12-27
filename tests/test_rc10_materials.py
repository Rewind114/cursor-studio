"""RC10 E/F. Only synthetic drawings and simulated gates inside pytest tmp_path."""
from base64 import b64decode
from io import BytesIO
import json
from zipfile import ZipFile

import numpy as np
from PIL import Image, ImageDraw
import pytest

from cursor_studio.core.chroma_extractor import remove_background, extract_sprite_sheet
from cursor_studio.core.materials import audit_materials, material_preview, grid_boxes, save_materials
from cursor_studio.prompts.engine import build_all_task_cards
from cursor_studio.prompts.poses import POSES, prompt_draft
from cursor_studio.prompts.quality_checker import ImageValidationError, inspect_generation_quality
from cursor_studio.schema import ProjectManifest
from cursor_studio.services import StudioService
from cursor_studio.sheets import SHEETS


def test_cli_material_options_round_trip(tmp_path):
    from cursor_studio.cli import build_parser
    parser = build_parser()
    for key in SHEETS:
        args = parser.parse_args(["static-import","synthetic","--sheet",str(tmp_path/"synthetic.png"),
                                  "--sheet-key",key,"--cleanup","gentle","--cuts","auto","--clean-green"])
        assert args.sheet_key == key and args.cuts == "auto" and args.cleanup == "gentle" and args.clean_green
        assert parser.parse_args(["qa","synthetic","--kind",key]).kind == key


def test_audit_reports_color_and_scale_outliers(tmp_path):
    files = {}
    for i in range(1,6):
        files[i] = tmp_path/f"{i}.png"
        sample = Image.new("RGBA",(96,96))
        xy = (26,15,74,84) if i < 5 else (5,5,36,43)
        ImageDraw.Draw(sample).rectangle(xy, "orange" if i<5 else "blue")
        sample.save(files[i])
    reports = audit_materials(files)["issues"]
    assert {"scale","color"} <= {r["kind"] for r in reports if r["id"] == 5}


def _sheet(path, cols, rows, ids):
    sheet = Image.new("RGBA", (cols * 96, rows * 96))
    draw = ImageDraw.Draw(sheet)
    for n, value in enumerate(ids):
        x, y = 96 * (n % cols), 96 * (n // cols)
        draw.rectangle((x+17, y+13, x+79, y+83), (value*12, 103, 61, 255))
    sheet.save(path)
    return path


@pytest.fixture
def synthetic(tmp_path):
    svc = StudioService(projects_root=tmp_path)
    svc.init_project("synthetic", _sheet(tmp_path/"ref.png", 1, 1, [1]))
    svc.approve_stage("synthetic", "planned", confirmed=True)
    svc.import_pilot_sheet("synthetic", _sheet(tmp_path/"pair.png", 2, 1, [1, 4]))
    svc.approve_stage("synthetic", "pilot_approved", confirmed=True)
    return svc


@pytest.mark.parametrize("layout", ["panorama", "quad", "dozen"])
def test_new_layout_import_qa_recovery_and_rework(synthetic, tmp_path, layout):
    svc, name = synthetic, "synthetic"
    root = svc.project_dir(name)
    batch = {k: v for k,v in SHEETS.items() if v.layout == layout}
    assert batch
    for key, spec in reversed(list(batch.items())):
        ids = list(spec.ids) + ([18] if spec.blink_cell else [])
        path = _sheet(tmp_path/f"{key}.png", spec.cols, spec.rows, ids)
        result = svc.import_static_sheet(name, key, path, cuts="auto", cleanup="gentle")
        qa = result["qa_report"]
        assert qa["passed"] and qa["metrics"]["expected_components"] == len(ids)
        assert svc.inspect_quality(name, target_kind=key)["qa_report"]["processing"] == qa["processing"]
    m = ProjectManifest.load(root)
    assert m.sheet_layout == layout and set(m.raw_sheets) == set(batch)
    assert m.uses_blink_file("Normal") == (layout == "panorama")
    assert m.is_gate_valid("pilot_approved", root) and not m.is_gate_valid("static_approved", root)
    for state in m.states:
        with Image.open(svc._sticker_path(root, state)) as im:
            assert im.getpixel((256, 256))[0] == state["id"]*12
    svc.replace_single_state(name, "Help", _sheet(tmp_path/"redo.png", 1, 1, [20]))
    repair = svc._sticker_path(root, m.states[1])
    before = repair.read_bytes()
    absent = svc._sticker_path(root, m.states[2])
    absent.unlink()
    blink = root / "raw/blink_Normal.png"
    if layout == "panorama":
        blink.unlink()
    svc._ensure_static_sprites_from_sheets(root, ProjectManifest.load(root))
    assert absent.is_file() and repair.read_bytes() == before
    if layout == "panorama":
        with Image.open(blink) as im:
            assert im.getpixel((256, 256))[0] == 18*12


def test_invalid_guides_and_missing_cells_preserve_previous_batch(synthetic, tmp_path):
    name = "synthetic"
    root = synthetic.project_dir(name)
    good = _sheet(tmp_path/"ok.png", 2, 2, [2, 3, 5, 6])
    bad = _sheet(tmp_path/"bad.png", 2, 2, [1, 2, 3])
    synthetic.import_static_sheet(name, "quad1", good, cuts="fixed")
    def stored():
        return {p: p.read_bytes() for p in root.rglob("*") if p.suffix in (".png", ".json")}
    before = stored()
    with pytest.raises(ImageValidationError) as err:
        synthetic.import_static_sheet(name, "quad1", good, cuts={"x":[.35], "y":[.5]})
    assert "unsafe_cut" in {i["code"] for i in err.value.qa_report["issues"]}
    for path, guides in ((good, {"x":[.3,.3], "y":[.5]}), (good, {"x":[float("nan")], "y":[.5]}),
                         (good, {"x":[.01], "y":[.5]}), (bad, "auto")):
        with pytest.raises(ValueError):
            synthetic.import_static_sheet(name, "quad1", path, cuts=guides)
    assert stored() == before


def test_manifest_save_error_rolls_back_batch(tmp_path, monkeypatch):
    m = ProjectManifest()
    first, second = tmp_path/"a.png", tmp_path/"b.png"
    first.write_bytes(b"original")
    def fail(_):
        raise OSError("simulated storage error")
    monkeypatch.setattr(m, "save", fail)
    with pytest.raises(OSError):
        save_materials(tmp_path, m, {p: Image.new("RGBA",(64,64),"red") for p in (first,second)})
    assert first.read_bytes() == b"original" and not second.exists()
    assert not list(tmp_path.glob(".materials-*"))


def test_offset_gutters_preview_and_corner_mark(tmp_path):
    f = tmp_path/"offset.png"
    sheet = Image.new("RGBA",(240,240))
    draw = ImageDraw.Draw(sheet)
    for y in (15,135):
        for x in (25,161):
            draw.rectangle((x,y,min(x+105,230),y+73),"orange")
    draw.rectangle((3,3,7,13),"black")
    sheet.save(f)
    preview = material_preview(f, {}, "quad1", "standard", False)
    assert .55 < preview["cuts"]["x"][0] < .65
    with Image.open(BytesIO(b64decode(preview["image"]))) as im:
        assert im.size == sheet.size
    qa = inspect_generation_quality(f, "static_sheet", state_label="quad1", cuts=preview["cuts"])
    assert qa["passed"] and "grid_mark" in [i["code"] for i in qa["issues"]]
    assert len(extract_sprite_sheet(f, rows=2, cols=2, cuts="auto")) == 4
    with pytest.raises(ValueError):
        extract_sprite_sheet(f, rows=2, cols=2, cuts="fixed")
    with pytest.raises(ValueError):
        grid_boxes(np.zeros((64,64)), 3, 1, {"x":[.7,.6], "y":[]})


@pytest.mark.parametrize("bg", ["#00ff00","#0000ff","#ff00ff","#ffffff","#000000"])
def test_cleanup_keeps_original_and_fine_edges(bg, tmp_path):
    im = Image.new("RGBA",(96,96),bg)
    d = ImageDraw.Draw(im)
    d.rectangle((17,17,78,78),"#ed9c3c")
    d.line((23,19,23,4),"#ed9c3c",1)
    d.rectangle((25,50,32,61),(255,180,74,110))
    d.rectangle((40,40,44,44),bg)
    raw = im.tobytes()
    for mode in ("gentle","standard","strong"):
        out = remove_background(im,cleanup=mode)
        assert out.getpixel((0,0))[3] == 0
        assert out.getpixel((23,6))[3] == 255
        assert out.getpixel((26,51))[3] == 110
        if bg not in ("#ffffff","#000000"):
            assert out.getpixel((42,42))[3] == (255 if mode == "gentle" else 0)
    assert im.tobytes() == raw
    im.convert("RGB").save(tmp_path/"photo.jpg", quality=80)
    with Image.open(tmp_path/"photo.jpg") as src:
        out = remove_background(src,cleanup="strong")
        assert out.getpixel((2,2))[3] == 0 and out.getpixel((55,55))[3] == 255


def test_cleanup_near_key_and_alpha():
    im = Image.new("RGB", (96,96), "#0000ff")
    d = ImageDraw.Draw(im)
    d.rectangle((15,15,80,80),"#c87825")
    d.rectangle((30,30,50,50),"#4342d0")
    assert remove_background(im,cleanup="gentle").getpixel((40,40))[3] == 255
    assert remove_background(im,cleanup="strong").getpixel((40,40))[3] == 0
    with pytest.raises(ValueError):
        remove_background(im,cleanup="invalid")


def test_audit_advises_without_mutation(tmp_path):
    base = Image.new("RGBA", (112,112))
    draw = ImageDraw.Draw(base)
    draw.ellipse((30,8,85,58),"orange")
    draw.rectangle((36,50,73,101),"orange")
    draw.rectangle((12,55,45,68),"orange")
    for i, kind in enumerate(("identical","mirror","rotation","expression","prop"), 2):
        candidate = base.copy()
        if kind == "mirror":
            candidate = base.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        elif kind == "rotation":
            candidate = base.rotate(14,Image.Resampling.BICUBIC)
        elif kind in ("expression","prop"):
            y = 39 if kind == "expression" else 75
            ImageDraw.Draw(candidate).rectangle((45,y,63,y+6),"black")
        files = {1:tmp_path/"a.png",i:tmp_path/"b.png"}
        base.save(files[1])
        candidate.save(files[i])
        before = {p:p.read_bytes() for p in files.values()}
        issues = audit_materials(files)["issues"]
        assert [(item["kind"],item["id"],item["other"]) for item in issues] == [(kind,i,1)]
        assert issues[0]["fix_zh"] and issues[0]["fix_en"]
        assert {p:p.read_bytes() for p in files.values()} == before


def test_all_pose_drafts_and_new_sheet_task_pack(synthetic):
    assert len(POSES) == 17
    for lang in ("zh","en"):
        variants = [getattr(p,lang) for poses in POSES.values() for p in poses]
        assert len(set(variants)) == len(variants) >= 68
        assert all(len(x) <= 400 for x in variants)
        choices = {key:3 for key in POSES}
        draft = prompt_draft(ProjectManifest(), choices)
        cards = build_all_task_cards(draft)["remaining_sheets"]
        pack = synthetic.export_task_pack("synthetic", language=lang, pose_choices=choices)
        with ZipFile(pack["absolute_path"]) as z:
            for key, spec in SHEETS.items():
                if spec.layout not in ("quad","dozen","panorama"):
                    continue
                text = z.read(f"remaining/{key}.md").decode()
                assert cards[key]["extra"]["ids"] == list(spec.ids)
                assert spec.aspect in text
                assert all(getattr(POSES[draft.states[i-1]["key"]][3],lang) in text for i in spec.ids)
            assert len(json.loads(z.read("manifest_summary.json"))["states"]) == 17
