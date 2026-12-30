"""Offline tests for the artist breakdown track."""
import numpy as np
import pytest
from PIL import Image, ImageDraw
from cursor_studio.core import breakdowns, keyposes, layered, motion


def poses():
    result=[]
    for i in range(12):
        im=Image.new("RGBA",(128,128))
        ImageDraw.Draw(im).rectangle((32+i,30,84+i,90),fill=(180,30+i*10,50,255))
        result.append(im)
    return result


def test_order(tmp_path):
    paths=[]
    for i,im in enumerate(poses()):
        path=tmp_path/f"{i:02}.png"
        im.save(path)
        paths.append(path)
    result=keyposes.unpack(keyposes.pack(paths),128)
    assert [p.getpixel((64,64))[1] for p in result]==list(range(30,150,10))
    with pytest.raises(ValueError):
        keyposes.pack(paths+paths[:1])


def test_exposures():
    for count in (12,24,32,96):
        steps=breakdowns.exposures(poses(),count)
        assert min(steps)>=1 and sum(steps)==count
        values=list(breakdowns.timeline(poses(),count))
        assert len(values)==count and all(0<=t<1 for i,t in values)
        assert [i for i,t in values if t==0]==list(range(12))
    assert steps[-1]>steps[0]


def test_short():
    with pytest.raises(ValueError):
        breakdowns.exposures(poses(),11)


def test_mode():
    old={"motion_mode":"poses","pose_engine":"rife19"}
    new=motion.checked_motion(old,{"pose_engine":"rife20"})
    assert motion.render_settings(old)!=motion.render_settings(new)


def test_exact_drawings(monkeypatch):
    class Net:
        def run(self,names,feed):
            t=feed["timestep"]
            return [feed["img0"]*(1-t)+feed["img1"]*t]
    monkeypatch.setattr(layered,"session",Net)
    images=poses()
    out=layered.render(images,32,20,{"pose_engine":"rife20","motion_strength":0})
    for frame,(i,t) in zip(out,breakdowns.timeline(images,32)):
        if not t:
            assert frame.tobytes()==images[i].tobytes()
        assert frame.getpixel((0,0))[3]==0


def test_loop():
    frames=poses()
    a=breakdowns.exposures(frames,96)
    assert np.array_equal(a,breakdowns.exposures(frames,96))
    assert len(list(breakdowns.timeline(frames,96)))==96
