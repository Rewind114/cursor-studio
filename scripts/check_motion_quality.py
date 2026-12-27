"""Local synthetic motion benchmark. Run once per checkout with its src on PYTHONPATH.

Use a new --output directory per run. Pass --baseline with an earlier run
to make a side-by-side strip. No projects, approvals or OS access are needed.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from cursor_studio.core.live2d_animator import (
    ANIMATION_ENGINE_VERSION, animate_sprite_frames, detect_eyes_universal,
)
from cursor_studio.core.motion import MotionRig, motion_settings

CASES = ("bust", "full_body", "pale", "dark", "closed", "animal", "robot",
         "braids", "hat", "book", "asymmetric", "translucent", "occluded", "earrings")


def fixture(kind):
    """Analytic eye centers provide ground truth independent of the detector."""
    image = Image.new("RGBA", (256,256))
    d = ImageDraw.Draw(image)
    ink, blue, cream = "#252747", "#6886D8", "#FFE4CC"
    short = kind == "full_body"
    cy, cx = (81,128) if short else (111, 114 if kind=="asymmetric" else 128)
    span, radius, head = (15,5,44) if short else (27,10,75)
    if kind == "translucent":
        for radius_ in range(107,85,-2):
            d.ellipse((128-radius_,112-radius_,128+radius_,112+radius_),fill=(77,201,229,215-radius_))
    d.rounded_rectangle((cx-42,cy+20,cx+42,236),radius=22,fill=blue,outline=ink,width=4)
    if short:
        for side in (-1,1):
            x = cx+side*20
            d.rounded_rectangle((x-17,195,x+17,244),radius=10,fill=ink)
    if kind == "animal":
        for x in (cx-45,cx+45):
            d.polygon([(x-22,79),(x+22,79),(x,14)],fill=ink)
            d.polygon([(x-13,73),(x+13,73),(x,32)],fill="#FFAF68")
    if kind == "braids":
        for side in (-1,1):
            for row in range(5):
                x,y = cx+side*(58+4*row),115+row*20
                d.ellipse((x-15,y-14,x+15,y+14),fill="#AA624D",outline=ink,width=3)
    headbox = (cx-head,cy-head,cx+head,cy+head)
    if kind == "robot":
        d.rounded_rectangle(headbox,radius=30,fill="#588EBC",outline=ink,width=6)
    else:
        d.ellipse(headbox,fill=cream,outline=ink,width=5)
    if kind=="hat":
        d.rounded_rectangle((cx-51,14,cx+51,69),radius=18,fill=blue,outline=ink,width=5)
        d.rounded_rectangle((cx-84,51,cx+84,71),radius=10,fill=blue,outline=ink,width=4)
    if kind=="book":
        d.rectangle((58,171,198,223),fill="#A44E42",outline=ink,width=5)
        d.line((128,173,128,220),fill="#FFD529",width=4)
        d.rectangle((72,183,111,210),outline=cream,width=3)
    iris = {"pale":"#CDBCF3","robot":"#FFD832","dark":"#221B28"}.get(kind,"#7845A3")
    target = []
    for side in (-1,1):
        x, y = cx+side*span, cy+(side*6 if kind=="asymmetric" else 0)
        if kind in ("closed","earrings") or (kind=="occluded" and side == 1):
            d.line((x-radius,y,x+radius,y),fill=ink,width=3)
            if kind == "earrings":
                e = cx+side*66
                d.ellipse((e-8,cy+28,e+8,cy+44),fill=ink)
            continue
        target.append((x,y))
        d.ellipse((x-radius,y-radius,x+radius,y+radius),fill=iris,
                  outline=ink if kind!="pale" else iris, width=2)
        d.ellipse((x-2,y-3,x+1,y),fill="white")
    d.arc((cx-9,cy+13,cx+9,cy+24),0,180,fill=ink,width=3)
    if kind=="asymmetric":
        d.polygon([(154,181),(226,103),(237,114),(175,222)],fill=blue,outline=ink)
    return image, target if len(target)==2 else []


def metrics(name, image, known, output):
    spec = {"id":1,"key":"Normal","motion_preset":"curious_tilt",
            "motion_strength":125,"blink":True,"particle":"none"}
    if name == "book":
        spec["rig_masks"] = {"prop":[{"radius":.13,"points":[[.275,.764],[.725,.764]]}]}
    eyes = detect_eyes_universal(image)
    frames = animate_sprite_frames(image,spec,{},n_frames=24)
    sheet = Image.new("RGB",(128*6,128),"#f5f6fa")
    for i,j in enumerate((0,6,12,17,20,23)):
        tile = frames[j].resize((128,128), Image.Resampling.LANCZOS)
        sheet.paste((28,32,51) if i%2 else (245,246,250),(128*i,0,128*i+128,128))
        sheet.paste(tile,(128*i,0),tile)
    sheet.save(output/(name+".png"))
    rig = MotionRig(image.size,image.getbbox(),eyes,motion_settings(spec))
    if ANIMATION_ENGINE_VERSION == "v5":
        rig = MotionRig(image.size,image.getbbox(),eyes,motion_settings(spec),sprite=image)
    min_area, max_area, distances, book, travel = 1.,1.,[],[],[]
    centroid, border = [],0
    for i, frame in enumerate(frames):
        mx,my = rig.field(math.tau*i/24)
        vx,ux = np.gradient(mx)
        vy,uy = np.gradient(my)
        area = ux*vy-vx*uy
        min_area = min(min_area,float(area.min()))
        max_area = max(max_area,float(area.max()))
        if known:
            distances.append(math.dist(*[(float(mx[y,x]),float(my[y,x])) for x,y in known]))
        if name == "book":
            book.append(math.dist((mx[195,75],my[195,75]),(mx[195,183],my[195,183])))
        travel.append(float(np.hypot(mx-rig.xx,my-rig.yy).max()))
        alpha = np.asarray(frame.getchannel("A"))
        border += int(np.any(alpha[[0,-1],:]) or np.any(alpha[:,[0,-1]]))
        centroid.append(np.nonzero(alpha>64))
    positions = np.array([[y.mean(),x.mean()] for y,x in centroid])
    return {"eyes":len(eyes),"expected":len(known),
            "max_eye_error_px":max((math.dist(p[:2],q) for p,q in zip(eyes,known)),default=None),
            "area_range":[min_area,max_area],"eye_spacing_range_px":float(np.ptp(distances)) if distances else None,
            "book_width_range_px":float(np.ptp(book)) if book else None,
            "max_motion_px":max(travel),"border_frames":border,
            "seam_center_px":math.dist(positions[-1],positions[0]),
            "max_center_shift_px":float(np.linalg.norm(positions-positions[0],axis=1).max())}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--baseline",type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True,exist_ok=False)
    result = {key:metrics(key,*fixture(key),args.output) for key in CASES}
    report = {"engine":ANIMATION_ENGINE_VERSION,"cases":result}
    (args.output/"metrics.json").write_text(json.dumps(report,indent=2),encoding="utf8")
    if args.baseline:
        for idx in range(0,len(CASES),4):
            keys = CASES[idx:idx+4]
            board = Image.new("RGB",(842,len(keys)*260),"#F3F5FA")
            draw = ImageDraw.Draw(board)
            for row,name in enumerate(keys):
                for j,directory in enumerate((args.baseline,args.output)):
                    y = row*260+j*128
                    draw.text((4,y+12),name,fill="#13294e")
                    draw.text((4,y+45),"new" if j else "base",fill="#13294e")
                    with Image.open(directory/(name+".png")) as strip:
                        board.paste(strip,(74,y))
            board.save(args.output/("compare-%02d.png"%idx))
    print(ANIMATION_ENGINE_VERSION,len(result),"fixtures")


if __name__ == "__main__":
    main()
