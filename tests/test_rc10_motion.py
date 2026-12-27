"""Synthetic RC10 checks. All inputs are generated in memory."""
import json
import math

import numpy as np
import pytest
from PIL import Image, ImageDraw

from cursor_studio.core.live2d_animator import (
    animate_sprite_frames, detect_eyes_universal, render_particles, resolve_blink_plan,
)
from cursor_studio.core.motion import (
    EYE_STYLES, MOTIONS, PARTICLES, MotionRig, checked_motion, motion_settings,
    recommend_motion, render_settings,
)
from cursor_studio.core.rig import analyze
from cursor_studio.schema import load_default_states


def face(color="#CFBAF2", skin="#FFE4CC", single=False):
    sprite = Image.new("RGBA",(256,256))
    pen = ImageDraw.Draw(sprite)
    pen.rectangle((42,18,214,238), fill=skin)
    for x in ([100] if single else [100,156]):
        pen.ellipse((x-10,99,x+10,119),fill=color)
    return sprite


def test_rig_landmark_confidence_and_new_eye_fallbacks():
    for sprite in [face(),face("#FFD832","#588EBC")]:
        eyes = detect_eyes_universal(sprite)
        assert len(eyes)==2 and abs(eyes[0][0]-100)<2
        data = analyze(sprite,eyes)
        assert len(json.loads(json.dumps(data))["points"]) == 10
        assert all(0 <= v <= 1 for p in data["points"].values() for v in p)
        assert data["confidence"]["left_eye"] > .5
    one = face(single=True)
    assert detect_eyes_universal(one)==[]
    assert analyze(one)["confidence"]["left_eye"]==0
    marks = {"left_eye":[.35,.4],"right_eye":[.65,.4]}
    plan = resolve_blink_plan(one, {"rig_points":marks,"blink":True}, {})
    assert plan["status"]=="override"
    assert plan["effective_eyes"][0][0] == pytest.approx(.35*256)


@pytest.mark.parametrize("patch",[
    {"rig_points":{"neck":[.4,float("nan")]}},
    {"rig_points":{"invalid":[.45,.5]}},
    {"rig_masks":{"fixed":[{"radius":.01,"points":[[0.,0.]]*4097}]}},
    {"rig_masks":{"hair":[{"radius":1.0,"points":[[0.,0.]]}]}},
    {"rig_masks":{"hair":[{"radius":.1,"points":[[True,0.]]}]}},
    {"motion_mode":"loud"},
    {"motion_locked":1},
])
def test_invalid_rig_rejected(patch):
    with pytest.raises(ValueError):
        checked_motion({},patch)


def test_recommendations_and_non_render_lock():
    states = load_default_states()
    assert len(states)==17
    for state in states:
        for mode in ("natural","lively","quiet","expressive","auto","eyes","reduce","reset"):
            checked_motion(state, recommend_motion(state,mode))
            locked = {**state,"motion_locked":True}
            assert recommend_motion(locked,mode) == {}
            assert render_settings(locked)==render_settings(state)
        reduced = recommend_motion({**state,"motion_strength":70},"reduce")
        assert reduced["motion_strength"]<70
    quiet = recommend_motion({"key":"Precision","confidence":{"face":.1}},"auto")
    assert quiet["motion_preset"]=="rest" and not quiet["blink"]


def test_all_fields_keep_orientation_under_extreme_settings():
    assert len(MOTIONS)>=40
    fingerprints = set()
    for key in MOTIONS:
        st=checked_motion({},{"motion_preset":key,"motion_mode":"expressive","motion_strength":150})
        track=[]
        rig=MotionRig((96,96),(3,6,94,91),[],st)
        for t in (.13,.33,.57,.82):
            mx,my=rig.field(math.tau*t)
            vx,ux=np.gradient(mx)
            vy,uy=np.gradient(my)
            assert (ux*vy-vx*uy).min()>.1
            assert np.array_equal(my[89:],rig.yy[89:])
            track.extend((mx[::8,::8].round(2).tobytes(),my[::8,::8].round(2).tobytes()))
        fingerprints.add(tuple(track))
    assert len(fingerprints)==len(MOTIONS)


def test_painted_fixed_patch_beats_other_controls():
    mark=[{"radius":.16,"points":[[.48,.37],[.52,.37]]}]
    rig=MotionRig((256,256),(32,10,224,245),[],motion_settings({
        "rig_masks":{name:mark for name in ("move","prop","hair","protect","fixed")}}))
    x,y=rig.field(math.pi/2)
    assert y[94,128]==94 and x[94,128]==128
    assert abs(y[40,128]-40)>.4


def test_distinct_eyes_and_wink_sides():
    img=face()
    marks=[[100,109,10,10],[156,109,10,10]]
    outputs={}
    for eye in EYE_STYLES:
        frames=animate_sprite_frames(img,{"motion_preset":"still","blink":True,"eye_style":eye},
                                     {},eye_override=marks)
        changed=[i for i,f in enumerate(frames) if f.tobytes()!=img.tobytes()]
        assert changed and 0 not in changed
        outputs[eye]=changed
        if eye=="wink_right":
            assert frames[17].crop((0,0,128,256)).tobytes()==img.crop((0,0,128,256)).tobytes()
    assert len(outputs["double"])>len(outputs["blink"])
    assert len(outputs["glance"])>len(outputs["double"])


def test_decorations_and_independent_opacity():
    assert len(PARTICLES)-1>=24
    eyes=[(50,54,5,5),(78,54,5,5)]
    layers=set()
    for name in PARTICLES:
        if name=="none":
            continue
        layer=render_particles(name,128,(8,8,120,120),.31,{},eyes)
        assert layer.getbbox() is not None,name
        layers.add(layer.tobytes())
    assert len(layers)==len(PARTICLES)-1
    img=face()
    spec={"motion_preset":"still","particle":"idea","layout":{"effect":0}}
    assert all(f.tobytes()==img.tobytes() for f in animate_sprite_frames(img,spec,{},4))
