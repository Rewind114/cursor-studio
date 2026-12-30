"""Synthetic tests for the reference -> approved stickers -> action library path."""
import base64
import io
import zipfile

import numpy as np
import pytest
from PIL import Image, ImageDraw

from cursor_studio.core.doll_motion import generate, LIBRARY, suggest
from cursor_studio.core.doll_parts import DollParts
from cursor_studio.core.motion import checked_motion
from cursor_studio.prompts.engine import build_all_task_cards
from cursor_studio.schema import ProjectManifest
from cursor_studio.services import StudioService


def puppet():
    pic = Image.new("RGBA",(256,256))
    pen = ImageDraw.Draw(pic)
    pen.ellipse((43,12,210,180),fill="#984772")
    pen.ellipse((62,52,192,162),fill="#fbeccd")
    pen.rectangle((60,157,195,232),fill="#309987")
    for x in [91,157]:
        pen.ellipse((x-6,90,x+6,102),fill="#342052")
    return pic


def test_catalog_and_reference_roles():
    m = ProjectManifest()
    assert len({suggest({"key":s["key"]}) for s in m.states})==17
    assert {s["key"] for s in m.states} == {v[0] for v in LIBRARY.values() if v[0]}
    c = build_all_task_cards(m)
    assert "原图只确定角色身份" in c["analysis"]["prompt_zh"]
    for card in c["sheets"].values():
        assert "独立静态动作" in card["prompt_zh"]
        assert "independent static pose" in card["prompt_en"]
    assert suggest({"key":"Busy","pose_prompt":"抬手拨弦"})=="strum"


@pytest.mark.parametrize("preset",["idle_breathe","strum","tap_beat","pin_hop","hand_wave"])
def test_drawings_start_with_approved_sprite(preset):
    base = puppet().resize((512,512),Image.Resampling.LANCZOS)
    keys = generate(base, {"motion_mode":"doll","motion_preset":preset,"blink":False},{})
    assert len(keys)==8 and keys[0].tobytes()==base.tobytes()
    assert len(set(f.tobytes() for f in keys))>=5
    assert all(f.mode=="RGBA" and f.getpixel((0,0))[3]==0 for f in keys)


def test_visible_pixels_reassembled_and_brush_overrides():
    base = puppet()
    masks = {k:[{"points":[[.5,.75]],"radius":.06}] for k in ["body","prop","fixed"]}
    s = checked_motion({},{"rig_masks":masks})
    parts = DollParts(base, [(91,96),(157,96)], s)
    merged = Image.new("RGBA",base.size)
    with zipfile.ZipFile(io.BytesIO(parts.archive(base))) as archive:
        assert {"left_eye.png","right_eye.png","fixed.png"} <= set(archive.namelist())
        for entry in archive.namelist():
            layer = Image.open(io.BytesIO(archive.read(entry)))
            assert (layer.getpixel((128,192))[3]>0)==(entry=="fixed.png")
            merged.alpha_composite(layer)
    assert np.array_equal(np.asarray(merged),np.asarray(base))


def test_only_confirmed_stickers_can_supply_poses(tmp_path):
    p = tmp_path/"reference.png"
    puppet().save(p)
    svc = StudioService(tmp_path/"projects")
    svc.init_project("demo14",p)
    with pytest.raises(Exception,match="static_approved"):
        svc.preview_doll("demo14","Normal",{})
    with pytest.raises(ValueError):
        generate(puppet(),{"motion_preset":"not-present"},{})


def test_reference_never_drives_a_doll(tmp_path):
    source = tmp_path/"ref.png"
    Image.new("RGBA",(256,256),"red").save(source)
    svc = StudioService(tmp_path/"p")
    name = "doll14"
    svc.init_project(name,source)
    # Only disposable automated fixtures simulate stage approvals.
    svc.approve_stage(name,"planned",confirmed=True)
    folder = tmp_path/"sprites"
    folder.mkdir()
    for i in range(17):
        im = puppet()
        ImageDraw.Draw(im).ellipse((30+i,156,60+i,191),fill="#ffc034")
        im.save(folder/f"{i+1:02d}.png")
    svc.import_existing_17_sprites(name,folder,also_prepare_pilot=True)
    svc.approve_stage(name,"pilot_approved",confirmed=True)
    svc.build_static(name)
    svc.approve_stage(name,"static_approved",confirmed=True)
    before = (svc.project_dir(name)/"project.json").read_bytes()
    settings = svc.recommend_settings(name,"dolls",{"Text":{"motion_locked":True}})
    assert settings["Text"]["motion_locked"]
    assert settings["Normal"]["motion_mode"]=="doll"
    response = svc.preview_doll(name,"Normal",settings["Normal"])
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(response["zip"]))) as z:
        assert len(z.namelist())==8
        with Image.open(io.BytesIO(z.read("01.png"))) as img:
            with Image.open(svc.project_dir(name)/"stickers_static/01_Normal.png") as sticker:
                assert img.tobytes()==sticker.convert("RGBA").resize((512,512),Image.Resampling.LANCZOS).tobytes()
    assert before==(svc.project_dir(name)/"project.json").read_bytes()
