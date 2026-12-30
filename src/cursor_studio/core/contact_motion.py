"""Contact-aware inbetweens and periodic guide chains for transparent pose strips."""
import numpy as np
from PIL import Image
from .rig import painted_regions
from .rife import _inbetween, _planes, session


def timeline(poses, count, key):
    """Allocate more time to long moves, preserving beats without freezing a pose."""
    if count < len(poses) or len(poses) < 2:
        raise ValueError("Insufficient frames for key poses")
    proxies = np.array([np.asarray(p.convert("RGBa").resize((32, 32))) for p in poses], float)
    cost = np.mean(abs(proxies - np.roll(proxies, -1, 0)), axis=(1, 2, 3))
    weights = np.sqrt(3 + cost)
    accents = {
        "Busy": [10, 9, 11, 12, 13, 9, 11, 12],
        "HandWriting": [10, 9, 13, 15, 11, 13, 9, 10],
        "Text": [12, 10, 8, 9, 10, 14, 13, 12],
        "Person": [9, 11, 10, 9, 13, 10, 11, 12],
        "Move": [10, 14, 12, 11, 14, 12, 10, 9],
    }
    if len(poses) == 8:
        weights *= accents.get(key, [11, 10, 12, 11, 9, 10, 12, 11])
    extra = count - len(poses)
    steps = 1 + np.diff(np.rint(np.r_[0, weights.cumsum()] * extra / weights.sum()).astype(int))
    # Periodic cubic Hermite clock. Adjacent segments share a nonzero phase velocity.
    for i, length in enumerate(steps):
        a = .96 * length / (length + steps[i-1])
        b = .96 * length / (length + steps[(i+1) % len(steps)])
        for j in range(length):
            u = j / length
            yield i, float(u*u*(3-2*u) + u*(1-u)*(a*(1-u)-b*u))


def _track(first, second, center):
    """Rigid grip patch search, in pixels of the 64px proxy."""
    x, y = np.clip(np.rint(center), 5, 58).astype(int)
    patch = first[y-4:y+5, x-4:x+5]
    if patch[..., 3].mean() < 55 or patch[..., :3].std() < 12:
        return np.zeros(2), 1e3
    windows = np.lib.stride_tricks.sliding_window_view(second, (9, 9), axis=(0, 1))
    dx, dy = np.meshgrid(np.arange(-7, 8), np.arange(-7, 8))
    px, py = np.clip(x+dx, 4, 59), np.clip(y+dy, 4, 59)
    error = abs(windows[py-4, px-4] - patch.transpose(2, 0, 1)).mean((2, 3, 4))
    ij = np.unravel_index(np.argmin(error+.12*(dx*dx+dy*dy)), error.shape)
    return np.array([px[ij]-x, py[ij]-y]), error[ij]


def contacts(poses, points):
    proxy = [np.asarray(p.convert("RGBa").resize((64, 64)), np.float32) for p in poses]
    grips = []
    for key in ("left_hand", "right_hand"):
        if key not in points:
            continue
        origin = np.array(points[key])*63
        pos = origin.copy()
        path = []
        for i, first in enumerate(proxy):
            second = proxy[(i+1) % len(proxy)]
            delta, err = _track(first, second, pos)
            back, _ = _track(second, first, pos+delta)
            valid = err < 35 and np.linalg.norm(delta+back) <= 1.5
            path.append((pos/63, delta/64, valid))
            pos = np.clip(pos+delta, origin-10, origin+10) if valid else origin.copy()
        grips.append(path)
    return grips


def _bind(im, left, right, grips, i, t):
    # Sample the nearer key as a single hand + object patch. Only restore matching
    # texture on opaque pixels. Uncertain contact or occlusion stays with RIFE.
    n = im.width
    for path in grips:
        point, delta, valid = path[i]
        if not valid:
            continue
        x, y = (point+delta*t)*n
        radius = max(4, round(.095*n))
        box = (round(x)-radius, round(y)-radius, round(x)+radius, round(y)+radius)
        region = im.crop(box)
        ref = left if t < .5 else right
        shift = delta*n*((1 if t >= .5 else 0)-t)
        sample = ref.transform(region.size, Image.Transform.AFFINE,
                               (1, 0, box[0]+shift[0], 0, 1, box[1]+shift[1]), Image.Resampling.BICUBIC)
        a, b = np.asarray(region, float), np.asarray(sample, float)
        axis = np.linspace(-1, 1, radius*2)
        weight = np.clip(1-axis**2-axis[:, None]**2, 0, 1)**2
        weight *= np.clip(1-abs(a-b).mean(2)/42, 0, 1)*(np.minimum(a[..., 3], b[..., 3]) > 246)
        weight *= .62 * abs(2*t-1)**.5
        a[..., :3] += weight[..., None]*(b[..., :3]-a[..., :3])
        im.paste(Image.fromarray(a.round().astype("uint8")), box)
    return im


def chain(root, fps, frequency):
    """Three damped joints per lock. Warm several loops before sampling."""
    joint = np.zeros(3)
    speed = np.zeros(3)
    stiffness = (2*np.pi*frequency*np.array([1.45, 1.18, 1.]))**2
    damping = 1.38*np.sqrt(stiffness)
    sub = max(2, int(np.ceil(120/fps)))
    dt = 1/(fps*sub)
    out = np.zeros((len(root), 3))
    for _ in range(2+int(np.ceil(3*fps/len(root)))):
        for i, target in enumerate(root):
            for _ in range(sub):
                parent = np.array([target, joint[0], joint[1]])
                speed += (stiffness*(parent-joint)-damping*speed)*dt
                joint += speed*dt
            out[i] = joint-target
    return 5*np.tanh(out/5)


def _motion(poses, clock, fps, state, grips):
    axis = np.linspace(0, 1, 33)
    x, y = np.meshgrid(axis, axis)
    regions = painted_regions(state.get("rig_masks") or {}, len(axis))
    blocked = np.zeros_like(x)
    for role in ("left_hand", "right_hand", "prop", "protect", "fixed"):
        blocked = np.maximum(blocked, regions.get(role, 0))
    # Use upper silhouette travel to drive each chain, including the return to key 1.
    centers = []
    for pose in poses:
        alpha = np.asarray(pose.getchannel("A").resize((64, 64)), float)[6:32]
        centers.append(np.average(np.arange(64), weights=alpha.sum(0)+1e-6))
    head = np.array([centers[i]*(1-t)+centers[(i+1)%len(poses)]*t for i,t in clock])
    phase = np.arange(len(clock))*2*np.pi/len(clock)
    sway = np.sin(2*phase)+.32*np.sin(3*phase)
    drive = sway + (head-head.mean())*.85
    length = np.clip((y-.34)*1.9, 0, 1)
    hair = regions.get("hair", np.clip((abs(x-.5)-.19)*9, 0, 1))
    locks = []
    if state.get("follow_through", True):
        for side in (-1, 1):
            for j in range(3):
                center = .5 + side*(.18+j*.085+.07*length)
                band = np.exp(-((x-center)/.075)**2)
                curve = chain(drive+side*.35*np.sin(phase*2), fps, 2.5-.36*j+.14*side)
                locks.append((band, curve, side))
    scale = state.get("motion_strength",100)*poses[0].width/25600
    edge = np.rint(axis*poses[0].width).astype(int)
    boxes = [(int(a),int(c),int(b),int(d)) for c,d in zip(edge, edge[1:])
             for a,b in zip(edge, edge[1:])]
    for frame, (i,t) in enumerate(clock):
        mask = blocked.copy()
        for path in grips:
            point, delta, valid = path[i]
            hx, hy = point+(delta*t if valid else 0)
            mask = np.maximum(mask, np.clip((.21-np.hypot(x-hx,y-hy))*12,0,1))
        dx, dy, total = np.zeros_like(x), np.zeros_like(y), np.zeros_like(y)
        for band, curve, side in locks:
            bends = np.interp(length, [0, .32, .66, 1], np.r_[0,curve[frame]])
            dx += band*bends
            dy += side*.26*band*bends
            total += band
        influence = hair*(1-mask)/np.maximum(1,total)
        body = np.clip((1-y)*2, 0, 1)*(1-mask)+.55*mask
        fixed = 1-regions.get("fixed", 0)
        dx = (sway[frame]*body+dx*influence)*scale*fixed
        dy = (np.sin(phase[frame]*2)*body+dy*influence)*scale*fixed
        nodes = np.stack((edge[None,:]-dx,edge[:,None]-dy), axis=-1)
        corners = np.concatenate((nodes[:-1,:-1],nodes[1:,:-1],nodes[1:,1:],nodes[:-1,1:]),axis=2)
        yield list(zip(boxes, corners.reshape(-1,8).tolist()))


def render(poses, count, fps, state):
    if not 2 <= len(poses) <= min(12,count) or not 1 <= fps <= 60:
        raise ValueError("Invalid pose timing")
    net = session()
    n = poses[0].width
    side = min(320, max(128, (n+31)//32*32))
    planes = [_planes(p.resize((side,side), Image.Resampling.LANCZOS)) for p in poses]
    clock = list(timeline(poses, count, state.get("key")))
    grips = contacts(poses, state.get("rig_points") or {})
    meshes = _motion(poses, clock, fps, state, grips)
    frames = []
    for (i,t), mesh in zip(clock, meshes):
        j = (i+1)%len(poses)
        image = poses[i]
        if t:
            image = _inbetween(net, planes[i], planes[j], t)
            if n != side:
                image = image.resize((n,n), Image.Resampling.LANCZOS)
            image = _bind(image, poses[i], poses[j], grips, i, t)
        if state.get("motion_strength",100):
            image = image.transform((n,n), Image.Transform.MESH, mesh, Image.Resampling.BICUBIC)
        frames.append(image)
    return frames
