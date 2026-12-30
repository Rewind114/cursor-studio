"""Local geometric landmarks. Coordinates are fractions of the full, untrimmed sprite.

A guessed landmark is a motion control hint, never a semantic segmentation.
All left/right labels refer to the viewer. Hand-painted locks outrank automatic motion.
"""
from __future__ import annotations

import math

import numpy as np
from PIL import Image, ImageDraw, ImageFilter


LANDMARKS = ("left_eye", "right_eye", "face", "neck", "left_shoulder",
             "right_shoulder", "center", "left_hand", "right_hand", "base")
MASKS = ("protect", "move", "hair", "prop", "fixed", "left_hand", "right_hand", "body")


def _number(value, minimum=0., maximum=1.):
    return type(value) in (int, float) and minimum <= value <= maximum and math.isfinite(value)


def _point(value):
    return isinstance(value, (list, tuple)) and len(value) == 2 and all(_number(v) for v in value)


def validate_rig(points, masks):
    if (not isinstance(points, dict) or points.keys() - set(LANDMARKS)
            or not all(_point(point) for point in points.values())):
        raise ValueError("Invalid normalized motion landmarks")
    if not isinstance(masks, dict) or masks.keys() - set(MASKS):
        raise ValueError("Invalid motion mask")
    remaining = 4096
    for strokes in masks.values():
        if not isinstance(strokes, list) or len(strokes) > 128:
            raise ValueError("Too many motion strokes")
        for stroke in strokes:
            if (not isinstance(stroke, dict) or set(stroke) != {"radius", "points"}
                    or not _number(stroke["radius"], .003, .3)):
                raise ValueError("Invalid brush radius")
            path = stroke["points"]
            if (not isinstance(path, list) or not 1 <= len(path) <= remaining
                    or not all(_point(p) for p in path)):
                raise ValueError("Invalid brush path")
            remaining -= len(path)


def painted_regions(masks, grid):
    """Rasterize only populated roles. Low pass filtering limits steep warp gradients."""
    result = {}
    for role, strokes in masks.items():
        if not strokes:
            continue
        n = grid*4
        canvas = Image.new("L", (n, n))
        pen = ImageDraw.Draw(canvas)
        for stroke in strokes:
            radius = max(1, round(n*stroke["radius"]))
            path = [(round(x*(n-1)), round(y*(n-1))) for x, y in stroke["points"]]
            pen.line(path, width=radius*2+1, fill=255, joint="curve")
            for x, y in (path[0], path[-1]):
                pen.ellipse((x-radius, y-radius, x+radius, y+radius), fill=255)
        softened = canvas.filter(ImageFilter.GaussianBlur(2))
        weights = np.asarray(softened.resize((grid, grid), Image.Resampling.BILINEAR), dtype=np.float32)
        result[role] = np.clip(weights/215, 0, 1)
    return result


def analyze(sprite, eyes=()):
    """Estimate support, neck and arm envelopes from alpha runs and an optional eye pair."""
    w, h = sprite.size
    alpha = np.asarray(sprite.convert("RGBA").getchannel("A")) > 72
    rows, cols = np.nonzero(alpha)
    if not len(rows):
        return {"points": {}, "confidence": {}, "bounds": [0., 0., 1., 1.], "regions": {}}
    x0, x1 = int(cols.min()), int(cols.max())+1
    y0, y1 = int(rows.min()), int(rows.max())+1
    bw, bh = x1-x0, y1-y0
    mid = (x0+x1)/2
    # Trim isolated side details when measuring the head's horizontal axis.
    slice_ = cols[(rows > y0+.2*bh) & (rows < y0+.48*bh)]
    cx = float(np.median(slice_)) if len(slice_) else mid
    ey = y0+.41*bh
    shared = len(eyes) == 2 and all(len(e) >= 2 for e in eyes)
    if shared:
        cx = (eyes[0][0]+eyes[1][0])/2
        ey = (eyes[0][1]+eyes[1][1])/2
    cx = min(x1-.22*bw, max(x0+.22*bw, cx))
    ey = min(y1-.36*bh, max(y0+.16*bh, ey))
    gap = abs(eyes[1][0]-eyes[0][0]) if shared else .28*bw
    neck_guess = ey + min(.25*bh, max(.15*bh, .74*gap))
    central = alpha[:, max(0,int(cx-.31*bw)):min(w,int(cx+.31*bw)+1)]
    profile = central.sum(axis=1).astype(float)
    # Prefer a genuine waist in the silhouette near the estimated chin.
    levels = np.arange(max(y0, int(neck_guess-.07*bh)), min(y1, int(neck_guess+.07*bh)+1))
    neck = neck_guess
    if len(levels) >= 4:
        score = profile[levels] + np.abs(levels-neck_guess)*bw/bh
        neck = .6*neck_guess + .4*levels[score.argmin()]
    neck = min(y0+.74*bh, neck)
    shoulder = neck+.057*bh
    body = neck+.38*(y1-neck)
    hands = neck+.5*(y1-neck)

    def extent(y):
        band = max(1, int(.035*bh))
        xs = np.nonzero(alpha[max(0,int(y)-band):int(y)+band+1])[1]
        if not len(xs):
            return x0+.25*bw, x1-.25*bw
        return np.percentile(xs, (12,88))

    left, right = extent(shoulder)
    hl, hr = extent(hands)
    foot = sum(extent(y1-.04*bh))*.5
    centers = {
        "face": (cx, ey+.025*bh), "neck": (cx, neck),
        "left_shoulder": (left, shoulder), "right_shoulder": (right, shoulder),
        "center": (sum(extent(body))*.5, body),
        "left_hand": (hl, hands), "right_hand": (hr, hands),
        "base": (foot, y1-1),
        "left_eye": eyes[0][:2] if shared else (cx-gap/2, ey),
        "right_eye": eyes[1][:2] if shared else (cx+gap/2, ey),
    }
    points = {key: [round(float(np.clip(x/w,0,1)), 5), round(float(np.clip(y/h,0,1)), 5)]
              for key, (x,y) in centers.items()}
    confidence = {key: .36 for key in centers}
    confidence.update(face=.85 if shared else .4, neck=.72 if shared else .38,
                      center=.67, base=.85, left_eye=.86 if shared else 0.,
                      right_eye=.86 if shared else 0.)
    confidence.update(hair=.22, crown=.23, hem=.34, prop=.16, arms=.27)
    def rect(l, t, r, b):
        return [round(float(np.clip(v,0,1)), 5) for v in (l/w,t/h,r/w,b/h)]
    regions = {
        "face": rect(cx-.19*bw, ey-.12*bh, cx+.19*bw, neck),
        "hair": [rect(x0, ey, left, hands), rect(right, ey, x1, hands)],
        "arms": rect(hl, shoulder, hr, hands+.08*bh),
        "crown": rect(cx-.24*bw, y0, cx+.24*bw, y0+.15*bh),
        "hem": rect(x0, y1-.16*bh, x1, y1),
        "prop": rect(hl, body-.04*bh, hr, hands+.08*bh),
    }
    return {"points": points, "confidence": confidence, "bounds": rect(x0,y0,x1,y1),
            "regions": regions}
