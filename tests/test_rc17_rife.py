"""Offline tests. No weights or user artwork required."""
import numpy as np
import pytest
from PIL import Image, ImageDraw
from cursor_studio.core import keyposes, motion, rife


def test_registered_sheet(tmp_path):
    sheet = Image.new("RGBA", (256, 128))
    draw = ImageDraw.Draw(sheet)
    for i in range(8):
        x, y = 64*(i%4), 64*(i//4)
        draw.rectangle((x+5, y+3, x+45, y+54), (25*i, 40, 90, 255))
    path = tmp_path/"sheet.png"
    sheet.save(path)
    poses = keyposes.unpack(keyposes.pack_sheet(path), 128)
    assert [p.getpixel((64, 64))[0] for p in poses] == [25*i for i in range(8)]
    for bad in (sheet.convert("RGB"), sheet.crop((0,0,128,128)), Image.new("RGBA",sheet.size)):
        bad.save(path)
        with pytest.raises(ValueError):
            keyposes.pack_sheet(path)


def test_rife_opt_in():
    assert "pose_engine" not in motion.render_settings({})
    assert motion.render_settings({"motion_mode":"poses","pose_engine":"rife"})["pose_engine"] == "rife"
    with pytest.raises(ValueError):
        motion.checked_motion({}, {"pose_engine":"external"})


def test_rife_missing_invalid(monkeypatch, tmp_path):
    path = tmp_path/"fake.onnx"
    monkeypatch.setattr(rife, "model_path", lambda: path)
    assert rife.status() == "missing"
    path.write_bytes(b"wrong")
    assert rife.status() == "invalid"
    with pytest.raises(ValueError):
        rife.session()


def test_rife_timing_and_alpha(monkeypatch):
    class Net:
        def run(self, names, feed):
            t = feed["timestep"]
            return [feed["img0"]*(1-t)+feed["img1"]*t]
    monkeypatch.setattr(rife, "session", Net)
    p = Image.new("RGBA", (128,128))
    ImageDraw.Draw(p).ellipse((25,25,100,100), fill="red")
    frames = rife.render([p,p], 12, 20, {"rig_points":{"left_hand":[.4,.6]}})
    assert len(frames) == 12 and frames[0].tobytes() == p.tobytes()
    assert all(f.getpixel((0,0))[3] == 0 and f.getpixel((60,60))[3] == 255 for f in frames)
    assert np.max(abs(rife._spring(np.sin(np.arange(64)/10),20))) > .01
