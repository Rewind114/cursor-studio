"""Reference checks and quick-mode geometry, using only synthetic art."""
import math

import numpy as np
import pytest
from PIL import Image, ImageDraw

from cursor_studio.core.portrait import inspect_reference, validate_pair
from cursor_studio.core.quick_variants import synthesize_17_quick_variants
from cursor_studio.schema import ProjectManifest, load_default_states
from cursor_studio.services import StudioService
from cursor_studio.services.library import backup, restore


def fixture():
    im = Image.new("RGB", (640, 360), "#2b6eae")
    pen = ImageDraw.Draw(im)
    for x in range(0, 640, 48):
        pen.rectangle((x, 0, x+20, 359), fill="#aaf1dc")
    pen.ellipse((136, 48, 302, 263), fill="#40305d")
    pen.ellipse((152, 76, 288, 220), fill="#ffdfc8")
    for x in (190, 250):
        pen.ellipse((x-10, 127, x+10, 151), fill="#362339")
        pen.ellipse((x-6, 132, x-2, 136), fill="white")
    return im


def test_busy_illustration_and_automated_location():
    image = fixture()
    report, crop = inspect_reference(image)
    assert {"background", "small"} <= set(report["issues"])
    assert report["recommend"] and crop.size == (512,512)
    for p, x in zip(report["eyes"], (190,250)):
        assert math.dist((p[0]*640,p[1]*360), (x,139)) < 12
    assert crop.getpixel((0,0)) == (0,0,0,0)
    assert crop.getpixel((256,244))[3] == 255


def test_manual_marks_high_dpi_and_reversed_order():
    image = fixture()
    original = image.tobytes()
    pair = [[250/640,139/360],[190/640,139/360]]
    report, crop = inspect_reference(image, pair)
    assert report["eyes"] == pair[::-1]
    assert image.tobytes() == original
    assert report["confidence"] == "manual"
    for x,y in report["mapped"]:
        assert crop.getpixel((round(512*x),round(512*y)))[0]<100
    again, _ = inspect_reference(image.resize((1280,720)), pair)
    assert report["mapped"] == again["mapped"]


@pytest.mark.parametrize("marks", [
    [], [[.1,.2]], [[0,0],[1,2]], [[True,.5],[.6,.5]],
    [[.2,.5],[float("nan"),.5]], [[.4,.3],[.4,.3]], [[.4,.2],[.41,.7]],
])
def test_refuse_bad_eye_marks(marks):
    with pytest.raises(ValueError):
        validate_pair(marks, (640,360))


def test_no_fabricated_eyes():
    texture = Image.fromarray(np.random.default_rng(41).integers(0,256,(220,400,3),dtype=np.uint8))
    for image in [Image.new("RGB",(88,88),"white"), texture]:
        report, preview = inspect_reference(image)
        assert not report["recommend"] and "eyes" in report["issues"]
        assert preview is None and not report["eyes"]
    with pytest.raises(ValueError):
        inspect_reference(Image.new("RGBA",(200,200)))


def test_clean_transparency_keeps_original():
    image = Image.new("RGBA",(256,256))
    ImageDraw.Draw(image).ellipse((12,12,244,244),fill="gold")
    report, _ = inspect_reference(image)
    assert "background" not in report["issues"] and not report["recommend"]


def test_geometry_matches_visible_pupils_for_all_states():
    pair = [[.39,.47],[.61,.39]]
    base = Image.new("RGBA",(512,512))
    pen = ImageDraw.Draw(base)
    for x,y in pair:
        u,v = x*512,y*512
        pen.ellipse((u-7,v-7,u+7,v+7),fill="black")
    mapped = {}
    variants = synthesize_17_quick_variants(base,load_default_states(),{},
                                           portrait_eyes=pair,mapped_eyes=mapped)
    assert len(mapped) == len(variants) == 17
    for key, eyes in mapped.items():
        for x,y,rx,ry in eyes:
            assert variants[key].getpixel((round(2*x),round(2*y)))[3]>220
            assert rx>ry>0


def test_prepared_portrait_roundtrip_and_gates(tmp_path):
    svc = StudioService(tmp_path/"projects")
    report, art = inspect_reference(fixture(),[[.3,.38],[.39,.38]])
    source = tmp_path/"profile.png"
    art.save(source)
    svc.run_quick_single_image(source,"test",portrait_eyes=report["mapped"])
    m = ProjectManifest.load(svc.project_dir("test"))
    assert m.stage=="init" and not any(m.gate_approvals.values())
    restore(svc,"copy",backup(svc,"test"))
    folder=svc.project_dir("copy")
    m = ProjectManifest.load(folder)
    assert m.portrait_eyes==report["mapped"]
    for gate in ("planned","pilot_approved"):
        svc.approve_stage("copy",gate,confirmed=True)
        svc.advance_quick("copy")
    m = ProjectManifest.load(folder)
    assert len(m.eye_overrides)==17 and m.stage=="static_ready"
    assert not m.is_gate_valid("static_approved",folder)
    m.portrait_eyes[0][0]+=.02
    assert not m.is_gate_valid("planned", folder)
