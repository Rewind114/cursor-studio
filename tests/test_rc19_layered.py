"""Local layer, contact, motion and compatibility checks."""
import numpy as np
from PIL import Image, ImageDraw
from cursor_studio.core import layered as engine, motion


def doll():
    pic = Image.new("RGBA",(128,128))
    draw = ImageDraw.Draw(pic)
    draw.rectangle((10,15,116,110),fill="#82432f")
    draw.rectangle((40,45,90,105),fill="#ffd2aa")
    return pic


def test_layer_extraction():
    im = doll()
    base, layers = engine.split_layers(im,engine.hair_sample([im]),{},0)
    assert len(layers)==6 and base.getpixel((14,72))[3]==0
    assert base.getpixel((64,64))==im.getpixel((64,64))
    for _,_,lock in layers:
        base = Image.alpha_composite(base,lock)
    assert base.tobytes()==im.tobytes()


def test_guard_and_paint():
    im = doll()
    mask = np.zeros((128,128))
    mask[56:110,12:28] = 1
    _,layers = engine.split_layers(im,None,{"hair":mask},0)
    assert layers and all(lock.getbbox()[2]<=28 for _,_,lock in layers)
    base, layers = engine.split_layers(im,None,{"hair":mask},mask)
    assert not layers and base.tobytes()==im.tobytes()


def test_independent_bend():
    im = doll()
    _,layers=engine.split_layers(im,engine.hair_sample([im]),{},0)
    a,b=layers[0][2],layers[1][2]
    raw=b.tobytes()
    bent=engine._bend(a,np.array([.01,.03,.08]),-1)
    assert bent.tobytes()!=a.tobytes() and raw==b.tobytes()


def test_direction():
    assert len(engine.BEATS)==17
    clock,angles,rise=engine.direction([doll()]*8,96,{"key":"Busy"})
    assert len(clock)==96 and min(angles)<0<max(angles)
    assert np.ptp(rise)>5 and abs(angles[-1]-angles[0])<1


def test_grips():
    paths=engine.contacts([doll()]*3,{"left_hand":[.31,.65],"right_hand":[.7,.65]})
    assert len(paths)==6 and all(len(path)==3 for path in paths)


def test_interpolation(monkeypatch):
    class Mock:
        def run(self,names,inputs):
            t=inputs["timestep"]
            return [inputs["img0"]*(1-t)+inputs["img1"]*t]
    monkeypatch.setattr(engine,"session",Mock)
    frames=engine.render([doll(),doll()],9,20,{"key":"Move","rig_points":{"left_hand":[.32,.6]}})
    assert len(frames)==9 and len({frame.tobytes() for frame in frames})>5
    assert all(f.mode=="RGBA" and f.getpixel((0,0))[3]==0 for f in frames)


def test_cache_isolation():
    st={"motion_mode":"poses","pose_engine":"rife18"}
    other=motion.checked_motion(st,{"pose_engine":"rife19"})
    assert motion.render_settings(st)!=motion.render_settings(other)
