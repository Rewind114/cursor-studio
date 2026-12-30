"""Offline reference checks. Detect matching eye patches before the original is shrunk."""
from __future__ import annotations

import math
import numpy as np
from PIL import Image, ImageFilter, ImageOps


def _scan(image):
    """Rank oriented pairs by eyelids, both cheeks, symmetry and local texture."""
    # Ignore hidden RGB outside alpha. Bound the sampling work for large inputs.
    if image.mode == "RGBA":
        matte = Image.new("RGB", image.size, (128,128,128))
        matte.paste(image, mask=image.getchannel("A"))
        image = matte
    else:
        image = image.convert("RGB")
    image.thumbnail((768, 768), Image.Resampling.LANCZOS)
    w, h = image.size
    if min(w, h) < 40 or max(w,h) > 10*min(w,h):
        return []
    rgb = np.asarray(image, dtype=np.float32)
    lum = rgb @ np.array([.299, .587, .114], dtype=np.float32)
    detail = np.abs(lum - np.asarray(image.convert("L").filter(ImageFilter.GaussianBlur(2))))
    scores = []
    # Search in interocular units. Each level has a fixed sample density.
    for span in np.geomspace(max(18, max(w,h)/32), min(w*.52,h*.68), 12):
        unit = span/12
        tw, th = max(1, round(w/unit)), max(1, round(h/unit))

        def shrink(arr):
            return np.asarray(Image.fromarray(arr).resize((tw,th), Image.Resampling.BOX))
        coarse = np.stack([shrink(rgb[:,:,i]) for i in range(3)], axis=-1)
        light = shrink(lum)
        edges = shrink(detail)
        # Focus on paired regions of local detail.
        y,x = np.where(edges > 4)
        if not len(x):
            continue
        for angle in (-36, -24, -12, 0, 12, 24, 36):
            a = math.radians(angle)
            c,s = math.cos(a),math.sin(a)
            def offset(i,j):
                return round(c*i-s*j),round(s*i+c*j)
            dx,dy = offset(12,0)
            X,Y = x+dx, y+dy
            valid = (x>=3)&(X<tw-3)&(np.minimum(y,Y)>=3)&(np.maximum(y,Y)<th-6)
            x1,y1 = x[valid],y[valid]
            x2,y2 = X[valid],Y[valid]
            good = edges[y2,x2] > 4
            if not good.any():
                continue
            xx = np.stack([x1[good], x2[good]])
            yy = np.stack([y1[good], y2[good]])
            def pair(i,j,field=light):
                u,v = offset(i,j)
                return field[(yy+v).clip(0,th-1),(xx+u).clip(0,tw-1)]
            cheeks = np.stack([pair(i,j,coarse) for i,j in ((0,4),(0,5),(-1,4),(1,4),(0,6))])
            skin = cheeks.mean(0)
            shade = skin.mean(-1)
            reds = skin[:,:,0]-skin[:,:,1]
            good = ((shade > 52)&(reds > -1)&(skin[:,:,0]>skin[:,:,2]-13)).all(0)
            if not good.any():
                continue
            xx, yy = xx[:,good], yy[:,good]
            shade,skin,cheeks = shade[:,good],skin[:,good],cheeks[:,:,good]
            patch = np.stack([pair(i,j) for j in (-1,0,1) for i in range(-2,3)])
            edge = np.stack([pair(i,j,edges) for i in (-1,0,1) for j in (-1,0,1)]).mean(0)
            ink = shade - patch.min(0)
            quiet = cheeks.std(0).mean(-1)
            brow = np.stack([pair(i,-1) for i in (-1,0,1)]).mean(0)
            # The eye interiors should have structure below a darker upper rim.
            contrast = patch.max(0)-patch.min(0)
            iris = np.minimum(ink,95)*.55+np.minimum(edge,26)*2+np.minimum(contrast,100)*.5
            iris += np.minimum(shade-brow,80)*.34
            iris -= np.minimum(quiet,38)*1.4
            mid = np.stack([pair(6,j,coarse)[0] for j in (1,3,5,7)])
            similarity = np.abs(patch[:,0]-patch[:,1]).mean(0)
            uniform = np.abs(skin[0]-skin[1]).mean(-1)
            bridge = np.median(np.abs(mid-skin.mean(0)).mean(-1),axis=0)
            below = np.stack([pair(i,j,edges) for i,j in ((-1,4),(0,4),(1,4),(0,5))]).mean(0)
            score = iris.min(0)*.65+iris.mean(0)*.35
            # A continuous hairline is also a pair of high-contrast patches.
            # Prefer isolated dark features with lighter corners at the same height.
            side_gap = sum(.5*(pair(-3,j)+pair(3,j))-pair(0,j) for j in (-1,0,1))/3
            score += np.clip(side_gap.mean(0),-48,80)*.23
            score -= similarity*.53 + uniform*.48 + bridge*.7 + below.mean(0)*1.3
            score -= np.abs(xx.mean(0)/tw-.5)*18 + np.maximum(0, yy.mean(0)/th-.48)*50
            score += np.clip((skin[:,:,0]-skin[:,:,1]).mean(0),0,22)*.7
            score += np.minimum(12,span/8)
            idx = int(np.argmax(score))
            pts = [((float(i)+.5)/tw,(float(j)+.5)/th) for i,j in zip(xx[:,idx],yy[:,idx])]
            scores.append((float(score[idx]), pts))
    return sorted(scores,reverse=True)

def _distance(p, q, size):
    return math.hypot((p[0]-q[0])*size[0], (p[1]-q[1])*size[1])


def validate_pair(points, size):
    if (not isinstance(points, (tuple, list)) or len(points) != 2
            or any(not isinstance(p, (tuple, list)) or len(p) != 2 or not all(
                type(n) in (float, int) and 0 <= n <= 1 for n in p) for p in points)):
        raise ValueError("Select two eye centers inside the image.")
    left, right = sorted(points, key=lambda p: p[0])
    if (right[0]-left[0])*size[0] < max(4, .008*size[0]) or (
            abs(right[1]-left[1])*size[1] > (right[0]-left[0])*size[0]):
        raise ValueError("Select two separate eyes, from the viewer's left to right.")
    return [list(left), list(right)]


def locate(image):
    hits = _scan(image)
    if not hits or hits[0][0] < 121:
        return [], "uncertain"
    top, best = hits[0]
    d = _distance(*best, image.size)
    nearby = []
    for score, pair in hits:
        if score < top-15:
            break
        delta = max(_distance(p,q,image.size) for p,q in zip(best,pair))
        if delta < .32*d:
            nearby.append((math.exp((score-top)/8), pair))
        elif delta > .95*d and score > top-6:
            return [], "ambiguous"
    if len(nearby)<2 and top<155:
        return [], "uncertain"
    weights, points = zip(*nearby)
    pair = np.average(points,axis=0,weights=weights).tolist()
    try:
        return validate_pair(pair,image.size), "likely" if top>=145 else "review"
    except ValueError:
        return [], "uncertain"


def _cut(image, pair, size=512):
    """Follow local colour boundaries inside a soft head-and-shoulders portrait.

    All distances are fractions of eye separation. Outside seeds compete with an
    inner face prior. No extrapolation beyond the photo or opaque artificial fill.
    """
    (lx,ly),(rx,ry) = [(x*image.width,y*image.height) for x,y in pair]
    span = math.hypot(rx-lx, ry-ly)
    cx,cy = (lx+rx)*.5, (ly+ry)*.5
    scale = size/(span*4.25)
    ox,oy = size*.5-cx*scale, size*.43-cy*scale
    frame = image.convert('RGBA').transform((size,size),Image.Transform.AFFINE,
        (1/scale,0,-ox/scale,0,1/scale,-oy/scale),Image.Resampling.BICUBIC)
    small = frame.resize((192,192),Image.Resampling.BILINEAR)
    rgba = np.asarray(small, dtype=np.float32)
    rgb = rgba[:,:,:3]
    y,x = (np.mgrid[:192,:192].astype(np.float32)+.5)/192
    x,y = (x-.5)*4.25,(y-.43)*4.25
    # Tilt the head zone with the gaze, gradually return to vertical at shoulders.
    t = np.clip((1.25-y)/.85,0,1)*math.atan2(ry-ly,rx-lx)
    u,v = x*np.cos(t)+y*np.sin(t),y*np.cos(t)-x*np.sin(t)
    head = np.hypot(u/1.38,(v+.26)/1.43)
    body = np.hypot((x+.14*np.sin(t))/1.34,(y-1.55)/.78)
    radius = np.minimum(head,body)
    seed = (radius < .63) & (rgba[:,:,3]>100)
    if not seed.any():
        raise ValueError("No subject near those points.")
    # Edge-aware diffusion with local colour evidence. Unlike a global chroma
    # key, matching colours inside the face are never removed.
    def affinity(a,b):
        return 1/(1+np.sum((a-b)**2,axis=-1)/290)
    h = affinity(rgb[:,1:],rgb[:,:-1])
    z = affinity(rgb[1:],rgb[:-1])
    def neighbours(m):
        r = np.zeros_like(m)
        r[:,1:] += m[:,:-1]*h
        r[:,:-1] += m[:,1:]*h
        r[1:] += m[:-1]*z
        r[:-1] += m[1:]*z
        return r
    # Compare the ambiguous band to palettes sampled from both seed sets.
    def distance(mask):
        pixels = rgb[mask]
        if not len(pixels):
            return np.full(radius.shape,128.,np.float32)
        swatches = np.unique((pixels//16).astype(np.int16),axis=0)
        swatches = swatches[np.linspace(0,len(swatches)-1,min(48,len(swatches)),dtype=int)]
        near = np.full(radius.shape,1e6,np.float32)
        for col in swatches:
            near = np.minimum(near,np.sum((rgb-(col*16+8))**2,axis=-1))
        return np.sqrt(near)
    outer = (radius>1.2)&(rgba[:,:,3]>100)
    fg, bg = distance(seed), distance(outer)
    evidence = np.clip((bg-fg)/40,-1,1)
    prior = np.clip((1.05-radius)*2.3+.4*evidence+.35,0,1)
    prior[(radius>1.32)|(rgba[:,:,3]<30)] = 0
    # Strong background matches outside the face act as additional flood seeds.
    exterior = (bg < 28) & (fg > bg+45) & (radius > .75)
    # When the upper silhouette is strongly backlit, match the bright border
    # against the local hair instead of confusing it with a face highlight.
    hair = (v < -.5) & (radius < .64) & (rgba[:,:,3] > 100)
    if hair.any() and outer.any():
        highlight = rgb.mean(-1) > np.median(rgb[hair])+95
        outside = (radius > .78) & (v < -.42) & (bg < 28) & highlight
        exterior |= outside
    prior[exterior] = 0
    prior[seed] = 1
    lock = np.where(seed|(prior==0),5.,.021).astype(np.float32)
    norm = neighbours(np.ones_like(radius))+lock
    prob = prior
    for _ in range(64):
        prob = (neighbours(prob)+prior*lock)/norm
    mask = np.clip((prob-.48)*9+.5,0,1)
    # A rounded lower edge gives a clean end to clothing cut by the frame.
    mask *= np.clip((1-np.hypot(x/2,(y-.18)/2.07))*50,0,1)
    edge = Image.fromarray((mask*255).astype('uint8')).resize(frame.size,Image.Resampling.BICUBIC)
    alpha = np.minimum(np.asarray(edge),np.asarray(frame.getchannel("A")))
    frame.putalpha(Image.fromarray(alpha))
    frame.paste((0,0,0,0),mask=Image.fromarray(np.where(alpha==0,255,0).astype("uint8")))
    mapped = [[(a*scale+ox)/size,(b*scale+oy)/size] for a,b in [(lx,ly),(rx,ry)]]
    return frame, mapped


def inspect_reference(image, marks=None):
    """Return warnings and an optional reversible portrait. Never write the source."""
    image = ImageOps.exif_transpose(image).convert("RGBA")
    image.thumbnail((2048,2048),Image.Resampling.LANCZOS)
    tiny = np.asarray(image.resize((100,100),Image.Resampling.BILINEAR))
    edge = np.concatenate([tiny[0],tiny[-1],tiny[:,0],tiny[:,-1]])
    clear = float((edge[:,3]<40).mean())>.7
    opaque = edge[edge[:,3]>128,:3].astype(np.float32)
    busy = not clear and len(opaque)>1 and float(opaque.std(axis=0).mean())>17
    issues = []
    if tiny[:,:,3].max()<32:
        raise ValueError("Empty image")
    if busy:
        issues.append("background")
    if min(image.size)<192:
        issues.append("resolution")
    if marks is not None:
        pair, confidence = validate_pair(marks,image.size), "manual"
    elif clear or not busy:
        from .live2d_animator import detect_eyes_universal
        from .chroma_extractor import remove_background
        proxy = image.copy()
        proxy.thumbnail((256,256))
        detected = detect_eyes_universal(proxy if clear else remove_background(proxy))
        pair = [[float(a[0])/proxy.width,float(a[1])/proxy.height] for a in detected]
        confidence = "likely" if len(pair)==2 else "uncertain"
        if len(pair)!=2:
            pair,confidence = locate(image)
    else:
        pair, confidence = locate(image)
    preview, mapped = None, []
    if not pair:
        issues.append("eyes")
    else:
        span = _distance(*pair,image.size)
        if span/max(image.size)<.13:
            issues.append("small")
        if span<22 or confidence=="review":
            issues.append("review")
        try:
            preview, mapped = _cut(image,pair)
        except ValueError:
            if marks is not None:
                raise
            pair, confidence = [], "uncertain"
            issues.append("eyes")
    return dict(eyes=pair, mapped=mapped, confidence=confidence, issues=issues,
                recommend=bool(pair and (busy or "small" in issues) and confidence in ("likely","manual"))),preview
