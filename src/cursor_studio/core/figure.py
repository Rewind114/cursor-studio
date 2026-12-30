"""Optional local anime matting. Never downloads models or opens network sessions."""
from functools import lru_cache
import hashlib
import logging
import os
from pathlib import Path
import sys
import threading

import numpy as np
from PIL import Image, ImageFilter

MODEL_SHA256 = "f15622d853e8260172812b657053460e20806f04b9e05147d49af7bed31a6e99"
_lock = threading.Lock()


def model_path():
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent / "models" / "isnetis.onnx"
    configured = os.environ.get("CURSOR_STUDIO_ANIME_MODEL")
    return Path(configured) if configured else Path.home() / ".cursor-studio" / "isnetis.onnx"


@lru_cache(maxsize=1)
def _session(path):
    if path.stat().st_size != 176069933:
        raise ValueError("Unexpected anime model size")
    weights = path.read_bytes()
    if hashlib.sha256(weights).hexdigest() != MODEL_SHA256:
        raise ValueError("Unexpected anime model checksum")
    import onnxruntime as ort
    options = ort.SessionOptions()
    options.intra_op_num_threads = min(4, os.cpu_count() or 1)
    options.enable_cpu_mem_arena = False
    return ort.InferenceSession(weights, options, providers=["CPUExecutionProvider"])


def matte(image):
    """Aspect-preserving letterbox, then remove padding before soft alpha resampling."""
    path = model_path()
    if not path.is_file():
        return None
    with _lock:
        try:
            session = _session(path)
            scale = 1024 / max(image.size)
            w, h = (max(1, round(v*scale)) for v in image.size)
            x, y = (1024-w)//2, (1024-h)//2
            a = np.zeros((1, 3, 1024, 1024), np.float32)
            rgb = image.convert("RGB").resize((w, h), Image.Resampling.LANCZOS)
            a[0, :, y:y+h, x:x+w] = np.asarray(rgb).transpose(2, 0, 1) / np.float32(255)
            alpha = session.run(None, {session.get_inputs()[0].name: a})[0][0, 0, y:y+h, x:x+w]
            if not np.isfinite(alpha).all() or not .002 < (alpha > .5).mean() < .98:
                return None
            mask = Image.fromarray(np.rint(255*np.clip((alpha-.012)/.976, 0, 1)).astype("uint8"))
            return mask.resize(image.size, Image.Resampling.BICUBIC)
        except Exception:
            logging.getLogger(__name__).warning("Local cutout unavailable", exc_info=True)
            return None


def refine(image, mask):
    """Suppress colour spill using opaque neighbours, without eroding fine alpha."""
    rgba = np.array(image.convert("RGBA"))
    alpha = np.minimum(rgba[:, :, 3], np.asarray(mask))
    rgb = rgba[:, :, :3].astype(np.float32)
    weight = (alpha.astype(np.float32)/255)**3
    def smooth(channel):
        return np.asarray(Image.fromarray(np.rint(channel).astype("uint8")).filter(
            ImageFilter.GaussianBlur(1.6)), dtype=np.float32)
    support = smooth(weight*255)
    mix = np.where(support > 32, .8*(1-alpha/255), 0)
    for i in range(3):
        near = smooth(rgb[:, :, i]*weight)*255/np.maximum(support, 1)
        rgba[:, :, i] = np.clip(rgb[:, :, i]*(1-mix)+near*mix, 0, 255)
    rgba[:, :, 3] = alpha
    rgba[alpha == 0] = 0
    return Image.fromarray(rgba)


def enhance(image):
    """Lift shadows on dark subjects and add a narrow contrasting outer rim."""
    rgba = np.array(image)
    rgb = rgba[:, :, :3].astype(np.float32)/255
    luma = rgb @ np.array([.213, .715, .072], np.float32)
    visible = luma[rgba[:, :, 3] > 150]
    if not visible.size:
        return image
    strength = float(np.clip((.55-np.median(visible))/.32, 0, 1))
    lifted = rgb + strength*.68*(np.sqrt(rgb)-rgb)
    rgba[:, :, :3] = np.rint(lifted*255)
    if strength < .08:
        return Image.fromarray(rgba)
    a = image.getchannel("A")
    edge = a.filter(ImageFilter.MaxFilter(13)).filter(ImageFilter.GaussianBlur(1.4))
    rim = Image.new("RGBA", image.size, (245, 241, 255))
    rim.putalpha(edge.point(lambda x: x*strength*.86))
    return Image.alpha_composite(rim, Image.fromarray(rgba))


def fit(image, eyes):
    bounds = image.getchannel("A").point(lambda v: 255 if v > 18 else 0).getbbox()
    if not bounds:
        return None
    cropped = image.crop(bounds)
    ratio = 484 / max(cropped.size)
    w, h = (max(1, round(v*ratio)) for v in cropped.size)
    x, y = (512-w)//2, (512-h)//2
    frame = Image.new("RGBA", (512, 512))
    frame.paste(cropped.resize((w, h), Image.Resampling.LANCZOS), (x, y))
    mapped = [[(x+(u*image.width-bounds[0])*w/cropped.width)/512,
               (y+(v*image.height-bounds[1])*h/cropped.height)/512] for u, v in eyes]
    return frame, mapped

def connected(mask, eyes):
    """Keep the subject around the eye midpoint, allowing small gaps in hair."""
    if not eyes:
        return mask
    from PIL import ImageDraw, ImageChops
    w, h = mask.size
    scale = 320/max(w, h)
    grid = mask.resize((max(1, round(w*scale)), max(1, round(h*scale))), Image.Resampling.BILINEAR)
    grid = grid.point(lambda v: 255 if v > 44 else 0).filter(ImageFilter.MaxFilter(5))
    center = tuple(min(n-1, int((a+b)*.5*n)) for (a, b), n in zip(zip(*eyes), grid.size))
    if not grid.getpixel(center):
        return None
    ImageDraw.floodfill(grid, center, 128)
    keep = grid.point(lambda v: 255 if v == 128 else 0)
    return ImageChops.darker(mask, keep.resize(mask.size, Image.Resampling.BILINEAR))


def prepare(image, eyes):
    if image.getchannel("A").getextrema()[0] < 32:
        subject = image
    else:
        mask = matte(image)
        if mask is None:
            return None
        mask = connected(mask, eyes)
        if mask is None:
            return None
        subject = refine(image, mask)
    result = fit(subject, eyes)
    if not result:
        return None
    frame, mapped = result
    if mapped:
        from .portrait import validate_pair
        try:
            validate_pair(mapped, frame.size)
        except ValueError:
            mapped = []
    return enhance(frame), mapped
