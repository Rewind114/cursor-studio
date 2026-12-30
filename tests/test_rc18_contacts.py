"""Synthetic motion tests without external weights."""
import numpy as np
from PIL import Image, ImageDraw
from cursor_studio.core import motion, contact_motion as cm


def poses():
    frames = []
    for x in [0, 2, 4, 3, 1, 0, -1, -1]:
        im = Image.new("RGBA", (64, 64))
        ImageDraw.Draw(im).rectangle((30+x, 26, 36+x, 38), fill="orange")
        frames.append(im)
    return frames


def test_periodic_timing():
    for n in (8, 17, 32, 96):
        clock = list(cm.timeline(poses(), n, "Busy"))
        assert len(clock) == n
        assert sum(t == 0 for _,t in clock) == 8
        assert all(0 <= t < 1 for _,t in clock)
        assert all(i+u < j+v for (i,u),(j,v) in zip(clock,clock[1:]))


def test_contact_search():
    path = cm.contacts(poses(), {"left_hand":[.5,.5]})[0]
    assert path[0][2] and np.allclose(path[0][1]*64,[2,0])
    assert not cm.contacts(poses(), {"left_hand":[0,0]})[0][0][2]


def test_chain_lag_and_stability():
    a = np.sin(np.arange(96)*np.pi/24)
    x = cm.chain(a,20,1.8)
    assert x.shape == (96,3) and np.max(abs(x)) < 5
    assert np.std(x[:,2]) > np.std(x[:,0])
    assert not np.allclose(x, cm.chain(a,20,2.6))
    assert np.allclose(cm.chain(a*0,20,2),0)
    assert np.max(abs(x[0]-x[-1])) < .4


def test_engine_revision():
    legacy = {"motion_mode":"poses","pose_engine":"rife"}
    new = motion.checked_motion(legacy, {"pose_engine":"rife18"})
    assert motion.render_settings(new) != motion.render_settings(legacy)


def test_rig_render(monkeypatch):
    class Linear:
        def run(self, outputs, inputs):
            t = inputs["timestep"]
            return [inputs["img0"]*(1-t)+inputs["img1"]*t]
    monkeypatch.setattr(cm,"session",Linear)
    frames = cm.render(poses(),19,20,{"rig_points":{"left_hand":[.5,.5]}})
    assert len(frames)==19
    assert all(f.getbbox() and f.getpixel((0,0))[3]==0 for f in frames)
