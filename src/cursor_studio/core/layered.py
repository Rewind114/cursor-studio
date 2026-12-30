"""Layered performance for registered poses. All coordinates are sprite-relative."""
import numpy as np
from PIL import Image, ImageFilter
from . import contact_motion as cm
from .rig import painted_regions
from .rife import _planes, _inbetween, session

# Key of the main accent, head tilt in degrees, lift in reference pixels, lead time.
BEATS = {
    "Normal": (4, -2, -3, .15), "Help": (3, 4, 3, .21),
    "Working": (4, -2, -4, .16), "Busy": (5, 4, -6, .13),
    "Precision": (3, 2, -3, .2), "Text": (4, -1.5, -2, .17),
    "HandWriting": (6, 3, -4, .16), "Unavailable": (4, -3, 3, .14),
    "Vertical": (3, -3, 5, .22), "Horizontal": (4, 2, 2, .2),
    "Diagonal1": (3, -4, 4, .18), "Diagonal2": (3, 4, 4, .18),
    "Move": (4, 4, 5, .23), "Alternate": (4, -4, 5, .15),
    "Link": (3, 2, 4, .2), "Pin": (4, -3, -4, .15),
    "Person": (4, 4, 3, .18),
}


def direction(poses, count, state):
    if state.get("pose_engine") == "rife20":
        from .breakdowns import timeline
        clock = list(timeline(poses, count))
    else:
        clock = list(cm.timeline(poses, count, state.get("key")))
    beat, tilt, lift, lead = BEATS.get(state.get("key"), (4, 2, 3, .18))
    phase = np.array([(i+t)/len(poses) for i,t in clock])
    if state.get("pose_engine") == "rife20":
        phase = np.arange(count)/count
        tilt *= .52
        lift *= .52
    # Circular pulse train: wind up, hit, settle and breathe. Do not double the last key.
    def pulse(center, width):
        d = (phase-center+.5)%1-.5
        return np.exp(-.5*(d/width)**2)
    peak = beat/8
    hit = pulse(peak,.063)-.48*pulse(peak-lead,.068)-.26*pulse(peak+.115,.047)
    angle = tilt*hit + .6*np.sin(phase*2*np.pi)
    rise = lift*hit + 1.3*np.sin(phase*4*np.pi-.5)
    return clock, angle, rise


def contacts(poses, points):
    """Track palm, pinch and tool-side samples independently, checking reverse travel."""
    result = []
    for role in ("left_hand", "right_hand"):
        if role not in points:
            continue
        x,y = points[role]
        sign = 1 if x < .5 else -1
        tracks = []
        for dx,dy in [(0,0),(.047*sign,-.044),(.065*sign,.018)]:
            center = np.clip([x+dx,y+dy],0,1)
            tracks.append(cm.contacts(poses,{role:center})[0])
        for i in range(len(poses)):
            valid = [path[i][1] for path in tracks if path[i][2]]
            if len(valid)<2:
                continue
            travel = np.median(valid,axis=0)
            for path in tracks:
                pt, delta, ok = path[i]
                # Reject a detached patch. Preserve small independent fingertip motion.
                err = np.linalg.norm(delta-travel)
                path[i] = pt, .65*delta+.35*travel, bool(ok and err < .069)
        result.extend(tracks)
    return result


def _attach(frame, a, b, grips, i, t):
    # Blend aligned high frequencies only. Never stamp a second finger over the first.
    n = frame.width
    radius = max(4,round(.067*n))
    axis = np.linspace(-1,1,2*radius)
    falloff = np.maximum(0,1-axis**2-axis[:,None]**2)**2
    for path in grips:
        pt,shift,ok = path[i]
        if not ok:
            continue
        x,y = np.rint((pt+shift*t)*n).astype(int)
        box = (x-radius,y-radius,x+radius,y+radius)
        crop = frame.crop(box)
        raw = np.asarray(crop,float)
        detail = np.zeros_like(raw[...,:3])
        confidence = np.zeros(raw.shape[:2])
        for source, offset, w in [(a,-t,1-t),(b,1-t,t)]:
            dx,dy = shift*n*offset
            patch = source.transform(crop.size, Image.Transform.AFFINE,
                    (1,0,box[0]+dx,0,1,box[1]+dy),Image.Resampling.BICUBIC)
            ref = np.asarray(patch,float)
            score = w*np.clip(1-abs(ref-raw).mean(2)/38,0,1)*(ref[...,3]>248)
            high = ref[...,:3]-np.asarray(patch.filter(ImageFilter.GaussianBlur(.85)))[...,:3]
            detail += score[...,None]*high
            confidence += score
        softened = np.asarray(crop.filter(ImageFilter.GaussianBlur(.85)))[...,:3]
        residual = detail-confidence[...,None]*(raw[...,:3]-softened)
        weight = falloff*(raw[...,3]>248)*np.sin(np.pi*t)
        raw[...,:3] += np.clip(residual,-16,16)*weight[...,None]
        frame.paste(Image.fromarray(np.clip(raw,0,255).astype("uint8")),box)
    return frame


def _ramp(x):
    u = np.clip(x,0,1)
    return u*u*(3-2*u)


def hair_sample(poses):
    # Estimate chromaticity from opaque crown pixels. Ignore pale specular highlights.
    samples = []
    for pose in poses:
        p = np.asarray(pose.resize((64,64)))[12:22,21:43]
        good = (p[...,3]>220)&(p[...,:3].mean(2)<200)
        samples.extend(p[good,:3])
    if not samples:
        return None
    rgb = np.median(samples,axis=0)
    return (rgb-rgb.mean(),rgb.mean())


def split_layers(image, sample, regions, guard):
    """Peel separate RGBA side locks from the body. Explicit hair paint overrides colour."""
    n = image.width
    y,x = np.mgrid[:n,:n].astype(np.float32)/n
    pixels = np.asarray(image)
    rgb = pixels[...,:3].astype(np.float32)
    lum = rgb.mean(2)
    if "hair" in regions:
        selected = regions["hair"]>.35
    elif sample is not None:
        hue,level = sample
        crown = pixels[int(n*.21):int(n*.39),:,3].astype(float)
        cx = np.clip(np.average(np.arange(n)/n,weights=crown.sum(0)+1e-5),.39,.61)
        distance = np.linalg.norm(rgb-lum[...,None]-hue,axis=2)
        selected = (distance<33)&(lum<min(210,level+82))&(abs(x-cx)>.24)&(y>.37)&(y<.96)
        selected = np.asarray(Image.fromarray(selected.astype('uint8')*255)
                              .filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.MinFilter(3)))>100
    else:
        selected = np.zeros_like(x,dtype=bool)
    selected &= (pixels[...,3]>0)&(guard<.23)
    base = pixels.copy()
    base[selected] = 0
    # A narrow overlapping seam on the body side fills exposure during rotation.
    inside = np.asarray(Image.fromarray(((~selected)&(pixels[...,3]>128)).astype('uint8')*255)
                        .filter(ImageFilter.MaxFilter(7)))>0
    base[selected & inside] = pixels[selected & inside]
    layers = []
    band = abs(x-.5)-.055*np.sin((y-.35)*4)
    index = (band>.251).astype(int)+(band>.34).astype(int)
    for side in (-1,1):
        for j in range(3):
            mask = selected & ((x-.5)*side>=0) & (index==j)
            if mask.sum()<max(8,n*n//1200):
                base[mask]=pixels[mask]
                continue
            # Include neighbouring hair under the seam. Do not extend across protected pixels.
            overlap = np.asarray(Image.fromarray(mask.astype('uint8')*255)
                                 .filter(ImageFilter.MaxFilter(5)))>0
            tile = np.zeros_like(base)
            use = mask | (overlap & selected & (pixels[...,3]>245))
            tile[use] = pixels[use]
            layers.append((side,j,Image.fromarray(tile)))
    return Image.fromarray(base),layers


def _bend(layer, angles, side):
    """Forward kinematics, with fixed roots and a separate inverse map for each lock."""
    n = layer.width
    box = layer.getbbox()
    top = box[1]
    length = max(n*.23,box[3]-top)
    axis = np.arange(n,dtype=float)
    u = np.clip((axis-top)/length,0,1)
    # Integrate the local segment angles down the strand.
    angle = np.interp(u,[0,.33,.66,1],np.r_[0,angles])
    dx = np.cumsum(np.sin(angle)*(axis>=top))
    dy = np.cumsum((1-np.cos(angle))*(axis>=top))
    # Horizontal strips share their edges. Crop work to this lock, including travel.
    l,r = max(0,box[0]-12),min(n,box[2]+12)
    strips = []
    for start in range(top,box[3],4):
        stop = min(start+4,box[3])
        a,b = start,min(stop,n-1)
        strips.append(((l,start,r,stop),
                       (l-dx[a],start+dy[a],l-dx[b],stop+dy[b],
                        r-dx[b],stop+dy[b],r-dx[a],start+dy[a])))
    return layer.transform(layer.size,Image.Transform.MESH,strips,Image.Resampling.BICUBIC)


def _act(im, angle, rise, guard, fixed):
    n = im.width
    grid = np.rint(np.linspace(0,n,17)).astype(int)
    x,y = np.meshgrid(grid,grid)
    indices = np.minimum(grid,n-1)
    lock = guard[np.ix_(indices,indices)]
    weight = _ramp((.87-y/n)*2.6)*(1-lock)
    theta = np.deg2rad(angle)*weight
    dx,dy = x-.5*n,y-.63*n
    xx = x+dx*(np.cos(theta)-1)+dy*np.sin(theta)
    yy = y+dy*(np.cos(theta)-1)-dx*np.sin(theta)+rise*(.36+.64*weight)*n/256
    if fixed is not None:
        pin = fixed[np.ix_(indices,indices)]
        xx,yy = xx*(1-pin)+x*pin,yy*(1-pin)+y*pin
    nodes = np.stack([xx,yy],2)
    quads = np.concatenate([nodes[:-1,:-1],nodes[1:,:-1],nodes[1:,1:],nodes[:-1,1:]],2)
    boxes = [(int(l),int(t),int(r),int(b)) for t,b in zip(grid,grid[1:]) for l,r in zip(grid,grid[1:])]
    return im.transform(im.size,Image.Transform.MESH,list(zip(boxes,quads.reshape(-1,8).tolist())),
                        Image.Resampling.BICUBIC)


def render(poses,count,fps,state):
    if not 2<=len(poses)<=min(count,12) or not 1<=fps<=60:
        raise ValueError("Invalid pose timing")
    net = session()
    n = poses[0].width
    size = min(320,max(128,(n+31)//32*32))
    planes = [_planes(p.resize((size,size),Image.Resampling.LANCZOS)) for p in poses]
    grips = contacts(poses,state.get("rig_points") or {})
    clock,angles,rises = direction(poses,count,state)
    regions = painted_regions(state.get("rig_masks") or {},n)
    y,x = np.mgrid[:n,:n].astype(np.float32)/n
    protected = np.zeros_like(x)
    for role in ("left_hand","right_hand","prop","fixed","protect"):
        protected = np.maximum(protected,regions.get(role,0))
    # Pad the contact envelope beyond the painted handle. Keep large props on the
    # front plane where their colour overlaps the hair (books, clocks, clipboards).
    hair_guard = protected.copy()
    prop = regions.get("prop")
    if prop is not None and "hair" not in regions:
        ys,xs = np.where(prop>.2)
        if len(xs):
            margin = .17 if state.get("key") in ("HandWriting","Busy","Move","Pin") else .1
            hair_guard = np.maximum(protected,((x>xs.min()/n-margin)&(x<xs.max()/n+margin)
                                    &(y>ys.min()/n-margin)&(y<ys.max()/n+margin)).astype(float))
    strength = state.get("motion_strength",100)/100
    sample = hair_sample(poses)
    centers = []
    for p in poses:
        alpha = np.asarray(p.getchannel("A").resize((64,64)),float)[7:32]
        centers.append(np.average(np.arange(64),weights=alpha.sum(0)+1e-6))
    drive = np.array([centers[i]*(1-t)+centers[(i+1)%len(poses)]*t for i,t in clock])
    drive = (drive-drive.mean())*.85+angles*1.35
    lag = {(side,j):cm.chain(drive+side*.38*rises,fps,2.55-.39*j+.14*side)
           for side in (-1,1) for j in range(3)}
    frames = []
    for k,(i,t) in enumerate(clock):
        j = (i+1)%len(poses)
        im = poses[i]
        if t:
            im = _inbetween(net,planes[i],planes[j],t)
            if size!=n:
                im = im.resize((n,n),Image.Resampling.LANCZOS)
            # Preserve the newly drawn occlusion boundary without copying old texture.
            if state.get("pose_engine") != "rife20":
                im = _attach(im,poses[i],poses[j],grips,i,t)
        if strength:
            guard = protected.copy()
            for path in grips[::3]:
                point,delta,ok = path[i]
                hx,hy = point+(delta*t if ok else 0)
                guard = np.maximum(guard,_ramp((.19-np.hypot(x-hx,y-hy))*12))
            if state.get("follow_through",True):
                base,layers = split_layers(im,sample,regions,np.maximum(guard,hair_guard))
                for side,band,layer in reversed(layers):
                    bent = _bend(layer,lag[side,band][k]*strength*.017,side)
                    base = Image.alpha_composite(base,bent)
                im = base
            im = _act(im,angles[k]*strength,rises[k]*strength,guard,regions.get("fixed"))
        frames.append(im)
    return frames
