"""Local motion regression fixtures. No real project or OS settings are involved."""
from io import BytesIO
import math

import numpy as np
import pytest
from PIL import Image, ImageDraw

from cursor_studio.core.layout_engine import compose_cursor_frame
from cursor_studio.core.live2d_animator import animate_sprite_frames, warp_rgba_premul
from cursor_studio.core.motion import MOTIONS, MotionRig, checked_motion, motion_settings
from cursor_studio.core.quick_variants import generate_demo_mascot_image
from cursor_studio.schema import ProjectManifest
from cursor_studio.services import StudioService


def test_grounded_periodic_motion_and_direction():
    fields = {}
    for name in MOTIONS:
        opts = checked_motion({}, {"motion_preset": name, "motion_strength": 150})
        rig = MotionRig((128, 128), (8, 6, 120, 122), [], opts)
        start = rig.field(0)
        end = rig.field(math.tau)
        np.testing.assert_allclose(start, end, atol=1e-5)
        x, y = rig.field(math.pi/2)
        assert np.array_equal(x[120:], rig.xx[120:]) and np.array_equal(y[120:], rig.yy[120:])
        fields[name] = (x, y)
    assert fields["diagonal_left"][0][49,64] > 64 > fields["diagonal_right"][0][49,64]
    assert fields["vertical_stretch"][1][49,64] > 49
    assert motion_settings({"key":"Diagonal2", "motion_preset":"serene_rest"})["motion_preset"] == "diagonal_right"
    assert np.allclose(fields["still"][0], rig.xx)


def test_particle_cannot_shift_cursor_and_transparency_stays_clean():
    body = Image.new("RGBA", (128,128))
    ImageDraw.Draw(body).ellipse((36,12,94,114), fill=(245,166,60,255))
    blank = Image.new("RGBA", (128,128))
    with_spark = body.copy()
    with_spark.putpixel((125,125), (255,255,255,255))
    a, ha = compose_cursor_frame(blank, (24,24), body, anchor_box=body.getbbox())
    b, hb = compose_cursor_frame(blank, (24,24), with_spark, anchor_box=body.getbbox())
    assert ha == hb
    assert a.crop((0,0,256,230)).tobytes() == b.crop((0,0,256,230)).tobytes()
    y,x = np.mgrid[:128,:128].astype(np.float32)
    rgb = np.array(warp_rgba_premul(body,x+.5,y+.5))
    edges = rgb[(rgb[:,:,3]>0)&(rgb[:,:,3]<255)]
    assert len(edges) and (edges[:,:3] == [245,166,60]).all()
    frames = animate_sprite_frames(body, {"motion_strength":0,"particle":"none"}, {}, n_frames=4)
    assert all(frame.tobytes()==body.tobytes() for frame in frames)


def test_motion_trial_does_not_edit_and_changes_only_one_animation(tmp_path):
    svc = StudioService(projects_root=tmp_path)
    name = "motion"
    svc.run_quick_single_image(generate_demo_mascot_image(tmp_path / "robot.png",size=128),name)
    svc.update_plan(name, {"n_frames":4,"fps":12})
    for gate in ("planned","pilot_approved"):
        svc.approve_stage(name,gate,confirmed=True)
        svc.advance_quick(name)
    svc.approve_stage(name,"static_approved",confirmed=True)
    svc.build_animated(name)
    svc.approve_stage(name,"animated_approved",confirmed=True)
    base = tmp_path / name
    before = (base/"project.json").read_bytes()
    patch = {"motion_preset":"bow","motion_strength":72,"follow_through":False,"particle":"none","blink":False}
    with Image.open(BytesIO(svc.preview_motion(name,"Busy",patch))) as trial:
        assert trial.n_frames == 4 and trial.size == (256,256)
        first = trial.convert("RGBA").tobytes()
    for bad in ({"motion_preset":"unknown"},{"motion_strength":-1},{"blink":"true"},{"particle":"weird"},{"key":"Normal"}):
        with pytest.raises(ValueError):
            svc.update_plan(name,{"motion_changes":{"Busy":bad}})
    assert before == (base/"project.json").read_bytes()
    svc.update_plan(name,{"motion_changes":{"Busy":patch}})
    valid = svc.get_project_status(name)["valid_gates"]
    assert valid["static_approved"] and not valid["animated_approved"]
    assert ProjectManifest.load(base).compute_static_revision(base)
    result = svc.build_animated(name)
    assert result["rendered_states"] == ["Busy"] and len(result["cached_states"]) == 16
    with Image.open(base/"previews/anim_frames_c/Busy/f_00.png") as frame:
        assert frame.convert("RGBA").tobytes() == first


def test_staggered_blinks_have_open_loop_boundaries():
    body = Image.new("RGBA", (128, 128), (255, 215, 201, 255))
    eyes = [[92, 106, 10, 8], [158, 106, 10, 8]]
    timings = set()
    for i in (1, 2, 6, 7, 9, 13, 16):
        spec = {"id": i, "motion_preset": "still", "particle": "none", "blink": True}
        frames = animate_sprite_frames(body, spec, {}, eye_override=eyes)
        closed = tuple(j for j, frame in enumerate(frames) if frame.tobytes() != body.tobytes())
        assert len(closed) == 4 and min(closed) > 0 and max(closed) < 23
        timings.add(closed)
    assert len(timings) >= 5


def test_state_patch_validates_motion_and_short_bframe_keeps_loop_seam(tmp_path):
    svc = StudioService(projects_root=tmp_path)
    img = generate_demo_mascot_image(tmp_path / "m.png", size=128)
    svc.run_quick_single_image(img, "patch_val")
    for bad in ({"key": "Busy", "motion_preset": "nonexistent"}, {"key": "Busy", "particle": "bogus"}, {"key": "Busy", "blink": "yes"}):
        with pytest.raises(ValueError):
            svc.update_plan("patch_val", {"state_patch": bad})
    svc.update_plan("patch_val", {"state_patch": {"key": "Busy", "motion_preset": "bow", "blink": False}})
    st = next(s for s in svc.get_project_status("patch_val")["manifest"]["states"] if s["key"] == "Busy")
    assert st["motion_preset"] == "bow" and st["blink"] is False

    # Short animation with B-frame must keep frame 0 open (no abrupt shut->open seam jump)
    body = Image.new("RGBA", (128, 128), (255, 215, 201, 255))
    bframe = Image.new("RGBA", (128, 128), (200, 230, 255, 255))
    eyes = [[92, 106, 10, 8], [158, 106, 10, 8]]
    frames = animate_sprite_frames(
        body, {"id": 1, "motion_preset": "still", "particle": "none", "blink": True}, {},
        n_frames=8, eye_override=eyes, b_frame_sprite=bframe,
    )
    assert frames[0].tobytes() == body.tobytes()
    assert frames[-1].tobytes() != apply_eye_blink_bytes(body, eyes)


def apply_eye_blink_bytes(body: Image.Image, eyes: list[list[float]]) -> bytes:
    from cursor_studio.core.live2d_animator import apply_eye_blink
    return apply_eye_blink(body, eyes, 1.0).tobytes()
