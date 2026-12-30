"""Offline fixtures for regional motion and registered key poses."""
import io
import math
import zipfile

import numpy as np
import pytest
from PIL import Image, ImageDraw

from cursor_studio.core import keyposes, performance
from cursor_studio.core.motion import MotionRig, checked_motion, recommend_motion
from cursor_studio.core.live2d_animator import animate_sprite_frames
from cursor_studio.core.rig import analyze
from cursor_studio.services import StudioService


def sprite(x=0):
    im = Image.new("RGBA", (128,128))
    pen = ImageDraw.Draw(im)
    pen.ellipse((16+x,9,104+x,83), fill="#e79464")
    pen.rectangle((25,71,94,116), fill="#ffedab")
    pen.ellipse((25+x,36,32+x,43), fill="#231832")
    pen.ellipse((71+x,36,78+x,43), fill="#231832")
    return im


def rig(mode="strum", follow=True):
    st = checked_motion({}, {"motion_preset": mode, "motion_mode":"performance",
                             "follow_through":follow})
    base = sprite()
    return MotionRig(base.size, base.getbbox(), [(28,40),(75,40)], st, sprite=base)


def test_layer_alpha_partitions_reassemble():
    base = sprite()
    result = Image.new("RGBA", base.size)
    with zipfile.ZipFile(io.BytesIO(rig().layers.archive(base))) as z:
        assert {"head.png", "body.png", "left.png", "right.png"} <= set(z.namelist())
        for filename in z.namelist():
            result.alpha_composite(Image.open(io.BytesIO(z.read(filename))))
    assert result.tobytes() == base.tobytes()


@pytest.mark.parametrize("action", ["strum", "tap_beat", "clap", "hoist", "turn_page"])
def test_weighted_joint_bounds_and_seams(action):
    model = rig(action)
    for t in np.linspace(0,1,18):
        x, y = model.field(t*math.tau)
        vx, ux = np.gradient(x)
        vy, uy = np.gradient(y)
        assert (ux*vy-uy*vx).min() > .1
        assert np.allclose(y[116:], model.yy[116:])
    assert np.allclose(model.field(0), model.field(math.tau), atol=1e-4)
    assert not np.allclose(model.field(1.33), rig(action, False).field(1.33))


def test_text_and_silhouette_recommendation():
    st = {"key":"Busy", "pose_prompt":"抱着吉他拨弦"}
    suggestion = performance.recommend(st, sprite(), analyze(sprite()), recommend_motion(st, "auto"))
    assert suggestion["motion_preset"] == "strum"
    assert suggestion["motion_mode"] == "performance"


def test_registered_png_loop(tmp_path):
    paths = []
    for i in range(3):
        path = tmp_path/f"{i}.png"
        sprite(i*4).save(path)
        paths.append(path)
    sheet = keyposes.pack(paths)
    keys = keyposes.unpack(sheet,128)
    frames = keyposes.interpolate(keys,25)
    assert len(frames)==25
    for i in range(3):
        assert frames[round(i*25/3)].tobytes()==keys[i].tobytes()
    assert frames[4].tobytes() not in [k.tobytes() for k in keys]
    assert all(f.getpixel((0,0))[3]==0 for f in frames)
    with pytest.raises(ValueError):
        keyposes.interpolate(keys,2)


def test_reject_empty_opaque_or_misaligned_poses(tmp_path):
    for size,alpha in (((64,64),255),((64,96),0),((64,64),0)):
        f = tmp_path/"test.png"
        Image.new("RGBA",size,(20,10,5,alpha)).save(f)
        with pytest.raises(ValueError):
            keyposes.pack([f,f])
    with pytest.raises(ValueError):
        keyposes.unpack(sprite(),128)


def test_performance_only_interpolates_opt_in_b_frames():
    state = {"motion_mode":"performance", "motion_preset":"still"}
    frames = animate_sprite_frames(sprite(),state,{},n_frames=16,b_frame_sprite=sprite(9))
    assert frames[0].tobytes()==sprite().tobytes()
    assert frames[8].tobytes()==sprite(9).tobytes()
    assert len({f.tobytes() for f in frames})>5


def test_import_requires_static_review(tmp_path):
    service = StudioService(tmp_path/"work")
    path=tmp_path/"a.png"
    sprite().save(path)
    service.init_project("rabbit",path)
    with pytest.raises(Exception, match="static_approved"):
        service.import_poses("rabbit","Normal",[path,path])
    assert not (service.project_dir("rabbit")/"raw"/"poses_Normal.png").exists()


def test_large_occlusion_does_not_duplicate_the_subject():
    poses = []
    for x in (15, 100):
        im = Image.new("RGBA", (128,128))
        ImageDraw.Draw(im).ellipse((x,30,x+12,42),fill="orange")
        poses.append(im)
    middle = keyposes.interpolate(poses,8)[2]
    assert middle.getbbox()[0]>65
    assert middle.getchannel("A").getextrema()[1]==255
