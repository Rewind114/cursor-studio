"""Transparent, registered key poses with local bidirectional block interpolation."""
from __future__ import annotations

import numpy as np
from PIL import Image


def pack(paths):
    if not 2 <= len(paths) <= 12:
        raise ValueError("Choose 2–12 registered transparent PNG poses.")
    sheet = Image.new("RGBA", (512*len(paths), 512))
    for i, path in enumerate(paths):
        with Image.open(path) as im:
            if (im.format != "PNG" or im.width != im.height or not 32 <= im.width <= 2048
                    or getattr(im, "n_frames", 1) != 1):
                raise ValueError("Use square, single-frame PNG images (32–2048 px).")
            pose = im.convert("RGBA")
            lo, hi = pose.getchannel("A").getextrema()
            if lo > 16 or hi < 64:
                raise ValueError("Each pose needs a visible character and transparent background.")
            sheet.paste(pose.resize((512, 512), Image.Resampling.LANCZOS), (512*i, 0))
    return sheet


def unpack(sheet, size):
    if sheet.height != 512 or sheet.width % 512 or not 2 <= sheet.width//512 <= 12:
        raise ValueError("Invalid pose strip")
    return [sheet.crop((x, 0, x+512, 512)).resize((size, size), Image.Resampling.LANCZOS)
            for x in range(0, sheet.width, 512)]


def _grid_motion(a, b):
    # Match premultiplied colour and alpha. Penalize large shifts on featureless tiles.
    def proxy(image):
        return np.asarray(image.convert("RGBa").resize((48, 48), Image.Resampling.BILINEAR),
                          dtype=np.float32) / 255
    first, second = proxy(a), np.pad(proxy(b), ((6, 6), (6, 6), (0, 0)))
    offsets = [(x, y) for x in range(-6, 7, 2) for y in range(-6, 7, 2)]
    scores = []
    for x, y in offsets:
        delta = first-second[6+y:54+y, 6+x:54+x]
        cost = (delta*delta).reshape(8, 6, 8, 6, 4).mean(axis=(1, 3, 4))
        scores.append(cost + .00016*(x*x+y*y))
    flow = np.asarray(offsets, np.float32)[np.argmin(scores, axis=0)]
    # Average adjacent vectors at shared quad vertices to keep tiles connected.
    padded = np.pad(flow, ((1, 1), (1, 1), (0, 0)), mode="edge")
    return sum(padded[y:y+9, x:x+9] for x in (0, 1) for y in (0, 1))*(a.width/192)


def _move(image, flow, fraction):
    axis = np.linspace(0, image.width, 9).round().astype(int)
    nodes = np.stack(np.meshgrid(axis, axis), axis=-1) - flow*fraction
    boxes = [(x0, y0, x1, y1) for y0, y1 in zip(axis, axis[1:]) for x0, x1 in zip(axis, axis[1:])]
    corners = np.concatenate((nodes[:-1,:-1], nodes[1:,:-1], nodes[1:,1:], nodes[:-1,1:]), axis=-1)
    return image.transform(image.size, Image.Transform.MESH,
                           list(zip(boxes, corners.reshape(-1, 8).tolist())), Image.Resampling.BILINEAR)


def interpolate(poses, count):
    """Visit every key exactly and close the final segment back to pose one."""
    if len(poses) > count:
        raise ValueError("Use at least as many frames as poses.")
    output = []
    for i, a in enumerate(poses):
        b = poses[(i+1) % len(poses)]
        steps = round((i+1)*count/len(poses))-round(i*count/len(poses))
        output.append(a.copy())
        if steps == 1:
            continue
        forward, backward = _grid_motion(a, b), _grid_motion(b, a)
        for k in range(1, steps):
            t = k/steps
            t = t*t*(3-2*t)
            left = _move(a, forward, t).convert("RGBa")
            right = _move(b, backward, 1-t).convert("RGBa")
            # Prefer a single source near endpoints, especially at occlusions.
            blend = t*t/(t*t+(1-t)**2)
            # A limb can uncover a completely different surface. Mixing those
            # pixels produces two faint silhouettes. Keep one exposure there.
            near, far = (left, right) if t < .5 else (right, left)
            weight = min(blend, 1-blend)
            residual = np.abs(np.asarray(near, np.int16)-np.asarray(far, np.int16)).max(axis=2)
            agreement = np.clip((76-residual)/50, 0, 1)
            mask = Image.fromarray(np.rint(agreement*weight*255).astype("uint8"))
            output.append(Image.composite(far, near, mask).convert("RGBA"))
    return output


def pack_sheet(path):
    """Normalize a 4 by 2 sheet onto a shared ground line without stretching poses."""
    with Image.open(path) as src:
        if (src.format != "PNG" or src.n_frames != 1 or not 128 <= src.width <= 8192
                or abs(src.width - 2*src.height) > 2):
            raise ValueError("Use a transparent 4×2 PNG with square cells.")
        tiles = []
        for i in range(8):
            x, y = i % 4, i // 4
            tile = src.crop((round(x*src.width/4), round(y*src.height/2),
                             round((x+1)*src.width/4), round((y+1)*src.height/2))).convert("RGBA")
            alpha = tile.getchannel("A")
            box = alpha.point(lambda v: 255 if v >= 64 else 0).getbbox()
            if not box or alpha.getextrema()[0] > 16:
                raise ValueError(f"Missing transparency or artwork in cell {i+1}.")
            tiles.append(tile.crop(box))
    strip = Image.new("RGBA", (4096, 512))
    scale = 480 / max(max(tile.size) for tile in tiles)
    for i, tile in enumerate(tiles):
        pose = tile.resize(tuple(max(1, round(v*scale)) for v in tile.size), Image.Resampling.LANCZOS)
        strip.paste(pose, (512*i+(512-pose.width)//2, 496-pose.height))
    return strip
