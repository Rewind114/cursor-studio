"""Edge-aware visible regions for approved chibi stickers, in canvas coordinates."""
from __future__ import annotations

import io
import math
import zipfile

import numpy as np
from PIL import Image, ImageDraw

from .rig import analyze

COLORS = {
    "body": "#359c86", "collar": "#68d4aa", "head": "#67aff2",
    "hair_left": "#8170ce", "hair_right": "#9c79df", "fringe": "#7156bb",
    "left_sleeve": "#e39b43", "right_sleeve": "#ed784d",
    "left_hand": "#ffd499", "right_hand": "#ffac89",
    "left_eye": "#5ef1ff", "right_eye": "#48e6ff", "mouth": "#fb79b0",
    "prop": "#ddc14c", "fixed": "#a3233a", "protect": "#86468d", "move": "#81d434",
}


def _stroke(strokes, n):
    canvas = Image.new("1", (n,n))
    pen = ImageDraw.Draw(canvas)
    for stroke in strokes:
        r = max(1, round(stroke["radius"]*n))
        path = [(round(x*(n-1)), round(y*(n-1))) for x,y in stroke["points"]]
        pen.line(path, 1, width=2*r+1, joint="curve")
        for x,y in (path[0], path[-1]):
            pen.ellipse((x-r,y-r,x+r,y+r),1)
    return np.asarray(canvas)


class DollParts:
    """Estimate part ownership, with explicit paint taking precedence over priors."""

    def __init__(self, sprite, eyes, settings):
        sprite = sprite.convert("RGBA")
        if not sprite.getbbox():
            raise ValueError("Empty sticker")
        base = sprite.resize((256,256), Image.Resampling.LANCZOS)
        info = analyze(base, eyes)
        self.points = points = {**info["points"], **settings.get("rig_points", {})}
        self.detected = len(eyes)==2 or {"left_eye","right_eye"} <= settings.get("rig_points", {}).keys()
        n = 192
        thumb = np.asarray(base.resize((n,n)), np.float32)
        rgb, visible = thumb[:,:,:3], thumb[:,:,3]>32
        y,x = (np.mgrid[:n,:n].astype(np.float32)+.5)/n
        l,t,r,b = info["bounds"]
        w,h = max(.05,r-l),max(.05,b-t)
        left,right = points["left_eye"],points["right_eye"]
        cx,cy = [(a+b)/2 for a,b in zip(left,right)]
        angle = math.atan2(right[1]-left[1],right[0]-left[0])
        gap = min(.5*w,max(.09*w,math.dist(left,right)))
        u = ((x-cx)*math.cos(angle)+(y-cy)*math.sin(angle))/gap
        v = ((y-cy)*math.cos(angle)-(x-cx)*math.sin(angle))/gap
        neck = points["neck"][1]
        def patch(a,b,sx,sy):
            return np.exp(-((a/sx)**2+(b/sy)**2))
        def color(mask):
            samples = rgb[mask & visible]
            if not len(samples):
                return np.zeros_like(x)
            median = np.median(samples, axis=0)
            return np.exp(-np.sum((rgb-median)**2,axis=-1)/3600)
        skin = color((abs(u)<.35)&(v>.02)&(v<.37))
        hair = color((abs(u)<.82)&(v<-.58)&(v>-1.14))
        face = patch(u,v-.04,1.14,1.02)
        sides = np.clip((abs(u)-.66)*2,0,1)
        scores = {
            "body": .20+.50*patch((x-cx)/w,(y-b)/h,.41,.37),
            "collar": .84*patch((x-cx)/w,(y-neck)/h,.15,.085),
            "head": .99*face+.33*skin*face,
            "fringe": (.25+.89*hair)*np.clip((-v-.08)*2.7,0,1)*(1-.7*sides),
        }
        for side, sign in (("left",-1),("right",1)):
            ex,ey = points[side+"_eye"]
            scores[side+"_eye"] = 1.82*patch((x-ex)/gap,(y-ey)/gap,.30,.244)
            scores["hair_"+side] = (sign*u>0)*sides*(.23+.9*hair+.31*(v<0))
            ax,ay = points[side+"_shoulder"]
            bx,by = points[side+"_hand"]
            dx,dy = bx-ax,by-ay
            along = np.clip(((x-ax)*dx+(y-ay)*dy)/max(.0001,dx*dx+dy*dy),0,1)
            arm = patch((x-ax-along*dx)/w,(y-ay-along*dy)/h,.135,.123)
            scores[side+"_sleeve"] = arm*(.83+.22*(1-hair))
            scores[side+"_hand"] = (1.09+.77*skin)*patch((x-bx)/w,(y-by)/h,.103,.109)
        scores["mouth"] = 1.66*patch(u,v-.44,.295,.185)
        # A strongly distinct object between the two grips is a candidate prop.
        a,z = points["left_hand"], points["right_hand"]
        width = abs(z[0]-a[0])
        if width>.14*w:
            center = (a[0]+z[0])*.5
            level = (a[1]+z[1])*.5
            cloth = color((abs(x-cx)<w*.22)&(y>b-.1*h))
            prop = color((abs(x-center)<width*.19)&(abs(y-level)<.045*h))
            scores["prop"] = 1.29*prop*(1-cloth)*(1-skin)*patch(x-center,y-level,.62*width,.135*h)
        # Diffuse scores across similar colours only. Never bridge transparent gaps.
        names = list(scores)
        init = np.stack(list(scores.values())).astype(np.float32)*visible
        def affinity(a,b):
            return np.exp(-np.sum((a-b)**2,axis=-1)/1200)
        horizontal = affinity(rgb[:,1:],rgb[:,:-1])*visible[:,1:]*visible[:,:-1]
        vertical = affinity(rgb[1:],rgb[:-1])*visible[1:]*visible[:-1]
        norm = np.full_like(x,.26)
        norm[:,1:] += horizontal
        norm[:,:-1] += horizontal
        norm[1:] += vertical
        norm[:-1] += vertical
        values = init
        for _ in range(8):
            q = .26*init
            q[:,:,1:] += values[:,:,:-1]*horizontal
            q[:,:,:-1] += values[:,:,1:]*horizontal
            q[:,1:] += values[:,:-1]*vertical
            q[:,:-1] += values[:,1:]*vertical
            values = q/norm
        owner = np.argmax(values,axis=0)
        keys = tuple(COLORS)
        self.ids = np.array([keys.index(k) for k in names],np.uint8)[owner]
        self.masks = settings.get("rig_masks", {})
        self.grid = self.labels((n,n))
        self.visible = visible

    def labels(self,size):
        ids = np.array(Image.fromarray(self.ids).resize(size, Image.Resampling.NEAREST))
        for role in ("hair","left_hand","right_hand","body","move","prop","protect","fixed"):
            if self.masks.get(role):
                name = "fringe" if role=="hair" else role
                ids[_stroke(self.masks[role],size[0])] = tuple(COLORS).index(name)
        return ids

    def weight(self, roles, n):
        ids = [tuple(COLORS).index(name) for name in roles]
        a = (np.isin(self.grid,ids)&self.visible).astype("float32")
        return np.asarray(Image.fromarray(a).resize((n,n), Image.Resampling.BILINEAR))

    def overlay(self, sprite):
        palette = np.array([tuple(bytes.fromhex(c[1:])) for c in COLORS.values()],np.uint8)
        layer = Image.fromarray(palette[self.labels(sprite.size)])
        layer.putalpha(sprite.getchannel("A").point(lambda a:a*.62))
        return Image.alpha_composite(sprite,layer)

    def archive(self,sprite):
        labels = self.labels(sprite.size)
        data = io.BytesIO()
        with zipfile.ZipFile(data,"w") as archive:
            for i,name in enumerate(COLORS):
                part = np.array(sprite)
                part[labels!=i] = 0
                if part[...,3].any():
                    buf = io.BytesIO()
                    Image.fromarray(part).save(buf,"PNG")
                    archive.writestr(name+".png",buf.getvalue())
        return data.getvalue()
