"""Offline RIFE 4.22 Lite for registered transparent poses, with a pinned graph."""
from __future__ import annotations

from functools import lru_cache
from hashlib import sha256
from pathlib import Path
import os
import sys
import threading

import numpy as np
from PIL import Image, ImageFilter

from cursor_studio.paths import get_user_state_dir

MODEL = "rife422lite_fp32.onnx"
SHA = "a87479275b07bd529fcfcd3b7229f4b0504e1ea8b56b68698c00e44e82b56e1b"
LOCK = threading.Lock()


def model_path():
    root = get_user_state_dir() / "models"
    if getattr(sys, "frozen", False):
        local = Path(sys.executable).parent / "models" / MODEL
        if local.is_file():
            return local
    return root / MODEL


@lru_cache(maxsize=3)
def _valid(path, mtime, size):
    return size == 19553943 and sha256(path.read_bytes()).hexdigest() == SHA


def status():
    try:
        path = model_path()
        stat = path.stat()
        if not _valid(path, stat.st_mtime_ns, stat.st_size):
            return "invalid"
        import onnxruntime
        return "ready" if "CPUExecutionProvider" in onnxruntime.get_available_providers() else "runtime"
    except FileNotFoundError:
        return "missing"
    except (ImportError, OSError, RuntimeError):
        return "runtime"


@lru_cache(maxsize=1)
def _session(path, mtime):
    import onnxruntime as ort
    options = ort.SessionOptions()
    options.intra_op_num_threads = min(4, os.cpu_count() or 1)
    options.inter_op_num_threads = 1
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != SHA:
        raise ValueError("Incorrect RIFE model")
    return ort.InferenceSession(raw, options, providers=["CPUExecutionProvider"])


def session():
    if status() != "ready":
        raise ValueError("RIFE unavailable. Check the local model and ONNX Runtime or select standard interpolation.")
    path = model_path()
    with LOCK:
        return _session(path, path.stat().st_mtime_ns)


@lru_cache(maxsize=3)
def _grid(side):
    axis = np.linspace(-1, 1, side, dtype=np.float32)
    return np.stack(np.meshgrid(axis, axis))[None]


def _predict(net, first, second, t):
    n = first.shape[2]
    feeds = {"img0": first, "img1": second, "timestep": np.full((1, 1, 1, 1), t, np.float32),
             "tenFlow_div": np.full(2, (n-1)/2, np.float32), "backwarp_tenGrid": _grid(n)}
    with LOCK:
        out = net.run(["frame"], feeds)[0]
    if out.shape != first.shape or not np.isfinite(out).all():
        raise ValueError("Invalid RIFE output")
    return np.clip(out, 0, 1)


def _planes(im):
    rgba = np.asarray(im.convert("RGBa"), np.float32).transpose(2, 0, 1)[None] / 255
    return np.ascontiguousarray(rgba[:, :3]), 1-rgba[:, 3:]


def _inbetween(net, left, right, t):
    # Two matte passes keep transparent contours including the holes between fingers.
    a, ma = left
    b, mb = right
    black = _predict(net, a, b, t)
    white = _predict(net, a+ma, b+mb, t)
    alpha = np.clip(1-np.median(white-black, axis=1, keepdims=True), 0, 1)
    alpha = np.clip((alpha-.035)/.93, 0, 1)
    rgb = (black+white-1+alpha)*.5
    # Reject faint double contours and restore line contrast on the opaque interior.
    rgba = np.concatenate([np.clip(rgb, 0, alpha), alpha], axis=1)[0].transpose(1, 2, 0)
    raw = Image.fromarray(np.rint(rgba*255).astype(np.uint8)).convert("RGB")
    sharp = raw.filter(ImageFilter.UnsharpMask(radius=1.1, percent=75, threshold=4))
    rgba[:, :, :3] = np.minimum(np.asarray(sharp)/255, rgba[:, :, 3:])
    return Image.frombytes("RGBa", raw.size, np.rint(rgba*255).astype(np.uint8).tobytes()).convert("RGBA")


def _spring(values, fps):
    """Periodic spring response, warmed up for at least four seconds."""
    omega = 2*np.pi*1.4
    x, speed = values[0], 0.
    result = []
    for value in np.tile(values, max(3, int(4*fps/len(values))+2)):
        steps = max(4, int(np.ceil(100/fps)))
        dt = 1/(fps*steps)
        for _ in range(steps):
            speed += (omega**2*(value-x)-1.12*omega*speed)*dt
            x += speed*dt
        result.append(x-value)
    return np.array(result[-len(values):])


def _mesh_sequence(n, count, fps, state):
    from .rig import painted_regions
    # Body translation and acceleration are periodic, with lag confined to free hair tips.
    phase = np.arange(count)*2*np.pi/count
    key = state.get("key")
    sway, lift = {"Busy": (2.2, 2.4), "Person": (2.0, 1.4), "HandWriting": (.55, .65),
                  "Vertical": (.7, 2.6), "Move": (1.4, 1.9), "Text": (.5, .55),
                  "Pin": (.6, .7), "Horizontal": (1.6, .6)}.get(key, (1.15, 1.25))
    drive = sway*np.sin(phase*2) + .45*np.sin(phase*3)
    vertical = lift*np.sin(phase*2+.35)
    lag = _spring(drive, fps) if state.get("follow_through", True) else np.zeros(count)
    side = 25
    axis = np.linspace(0, n, side, dtype=np.float32)
    x, y = np.meshgrid(axis, axis)
    u, v = x/n, y/n
    def ramp(q):
        q = np.clip(q, 0, 1)
        return q*q*(3-2*q)
    hair = ramp((abs(u-.5)-.195)*7)*ramp((v-.32)*2.6)
    if key in ("Busy", "Person", "HandWriting", "Diagonal2", "Vertical"):
        hair *= ramp((.69-u)*5)
    if key in ("Text", "Pin", "Move", "Working"):
        hair *= ramp((.85-v)*5)
    body = ramp((.98-v)*2.4)
    grip = np.zeros_like(x)
    masks = state.get("rig_masks") or {}
    regions = painted_regions(masks, side)
    if 'hair' in regions:
        hair = regions['hair']
    for role in ("prop", "protect", "left_hand", "right_hand", "fixed"):
        if masks.get(role):
            grip = np.maximum(grip, regions[role])
    for point in ("left_hand", "right_hand"):
        if point in state.get("rig_points", {}):
            hx, hy = state["rig_points"][point]
            grip = np.maximum(grip, ramp((.19-np.hypot(u-hx,v-hy))*12))
    hair *= 1-grip
    body = body*(1-grip)+.45*grip
    scale = state.get("motion_strength", 100)*n/25600
    # Use a pixel-aligned mesh to avoid seams across neighbouring patches.
    edges = np.rint(axis).astype(int)
    boxes = [(int(l), int(t), int(r), int(b)) for t,b in zip(edges,edges[1:])
             for l,r in zip(edges,edges[1:])]
    for i in range(count):
        dx = (drive[i]*body+(lag[i]-lag[0])*hair*1.7)*scale
        dy = ((vertical[i]-vertical[0])*body+.27*(lag[i]-lag[0])*hair)*scale
        nodes = np.stack((edges[None,:]-dx, edges[:,None]-dy), axis=-1)
        corners = np.concatenate((nodes[:-1,:-1],nodes[1:,:-1],nodes[1:,1:],nodes[:-1,1:]),axis=2)
        yield list(zip(boxes,corners.reshape(-1,8).tolist()))


def render(poses, count, fps, state):
    if not 2 <= len(poses) <= min(count,12) or not 1 <= fps <= 60:
        raise ValueError("Invalid key pose timing")
    net = session()
    n = poses[0].width
    size = min(320, max(128, (n+31)//32*32))
    planes = [_planes(p.resize((size,size), Image.Resampling.LANCZOS)) for p in poses]
    meshes = iter(_mesh_sequence(n,count,fps,state))
    frames = []
    for i, pose in enumerate(poses):
        right = (i+1)%len(poses)
        steps = round((i+1)*count/len(poses))-round(i*count/len(poses))
        # Short transitions for sudden eye closure and hand occlusion. Keep long holds alive.
        fast = state.get("key") in ("Busy","HandWriting","Text","Person")
        span = min(steps, max(3, round(fps*(.25 if fast else .4))))
        for j in range(steps):
            im = pose
            if j > steps-span:
                t = (j-steps+span)/span
                t = t*t*(3-2*t)
                im = _inbetween(net, planes[i], planes[right], t)
                if n != size:
                    im = im.resize((n,n),Image.Resampling.LANCZOS)
            mesh = next(meshes)
            if frames and state.get("motion_strength",100):
                im = im.transform((n,n),Image.Transform.MESH,mesh,Image.Resampling.BICUBIC)
            frames.append(im)
    return frames
