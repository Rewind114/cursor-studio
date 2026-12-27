"""Offline sheet geometry, cutout previews and advisory style/pose checks."""
from __future__ import annotations

from base64 import b64encode
from io import BytesIO
from itertools import combinations
import math
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image, ImageOps

from cursor_studio.core.chroma_extractor import remove_background
from cursor_studio.core.palette import hex_to_rgba
from cursor_studio.sheets import SHEETS


def save_materials(directory, manifest, outputs):
    """Stage a complete batch and roll back replacements if a write or manifest save fails."""
    with TemporaryDirectory(prefix=".materials-", dir=directory) as tmp:
        staged = []
        for index, (path, source) in enumerate(outputs.items()):
            if not path.resolve().is_relative_to(directory.resolve()):
                raise ValueError("Material path outside the project")
            new = Path(tmp) / f"{index}.new"
            if isinstance(source, Image.Image):
                if not source.getbbox():
                    raise ValueError("A selected cell is empty")
                source.save(new, "PNG")
            else:
                copyfile(source, new)
            old = None
            if path.exists():
                old = Path(tmp) / f"{index}.old"
                copyfile(path, old)
            staged.append((new, path, old))
        done = []
        try:
            for new, path, old in staged:
                new.replace(path)
                done.append((path, old))
            manifest.save(directory)
        except Exception:
            for path, old in reversed(done):
                if old is None:
                    path.unlink(missing_ok=True)
                else:
                    old.replace(path)
            raise


def _gutters(projection, count):
    """Favor broad transparent runs near each intended boundary."""
    step = len(projection)/count
    lines = []
    for n in range(1, count):
        target = n * step
        lo, hi = round(target - step*.33), round(target + step*.33)
        section = projection[lo:hi]
        clear = section <= max(.002, float(np.min(section)))
        changes = np.diff(np.pad(clear.astype(int), 1))
        gaps = zip(np.where(changes == 1)[0], np.where(changes == -1)[0])
        start, end = max(gaps, key=lambda g: g[1]-g[0] - .8*abs(lo+sum(g)/2-target))
        cut = lo + (start + end)/2
        if np.min(section) > .10 or end-start < 2:
            cut = target
        lines.append(round(float(cut/len(projection)), 7))
    return lines


def grid_boxes(alpha, cols, rows, cuts="auto"):
    """Validate normalized internal lines before touching project storage."""
    height, width = alpha.shape
    if not (width >= 4*cols and height >= 4*rows):
        raise ValueError("Sheet is too small for this grid")
    if cuts == "auto":
        ink = alpha > 40
        cuts = {"x": _gutters(ink.mean(axis=0), cols), "y": _gutters(ink.mean(axis=1), rows)}
    elif cuts == "fixed" or cuts is None:
        cuts = {"x": [i/cols for i in range(1, cols)], "y": [i/rows for i in range(1, rows)]}
    if not isinstance(cuts, dict) or set(cuts) != {"x", "y"}:
        raise ValueError("Invalid sheet guides")

    def axis(lines, size, count):
        if (not isinstance(lines, list) or len(lines) != count-1 or
                any(type(p) not in (int, float) or not 0 < p < 1 for p in lines)):
            raise ValueError("Invalid number or position of sheet guides")
        offsets = [0] + [round(p*size) for p in lines] + [size]
        if any(b-a < max(4, size/count*.15) for a,b in zip(offsets, offsets[1:])):
            raise ValueError("Overlapping or reversed sheet guides")
        return offsets

    x = axis(cuts["x"], width, cols)
    y = axis(cuts["y"], height, rows)
    boxes = [(x[i], y[j], x[i+1], y[j+1]) for j in range(rows) for i in range(cols)]
    return boxes, cuts


def grid_risks(alpha, boxes):
    """Check both sides of internal seams. Corner marks are hints, not OCR."""
    h, w = alpha.shape
    risks = {"split": [], "offset": [], "frame": [], "mark": [], "small": []}
    for i, (x0, y0, x1, y1) in enumerate(boxes, 1):
        ink = alpha[y0:y1, x0:x1] > 60
        ch, cw = ink.shape
        seams = []
        for x in (x0, x1):
            if 0 < x < w:
                seams.append((alpha[y0:y1, x-1:x+1] > 60).all(axis=1))
        for y in (y0, y1):
            if 0 < y < h:
                seams.append((alpha[y-1:y+1, x0:x1] > 60).all(axis=0))
        if any(np.count_nonzero(s) >= max(2, len(s)*.025) for s in seams):
            risks["split"].append(i)
        px, py = ink.mean(axis=0), ink.mean(axis=1)
        if max(px.max(), py.max()) > .96:
            risks["frame"].append(i)
        if ink.mean() < .12:
            risks["small"].append(i)
        if not ink.any():
            continue
        if any(abs(np.average(np.arange(len(a))+.5, weights=a)/len(a)-.5) > .16 for a in (px, py)):
            risks["offset"].append(i)
        # A compact isolated corner mark can be a cell number, star or detached prop.
        for corner in (ink, ink[::-1], ink[:,::-1], ink[::-1,::-1]):
            corner = corner[:ch//6, :cw//6]
            if (corner.size and .035 < corner.mean() < .65
                    and not corner[-1,:].any() and not corner[:,-1].any()):
                risks["mark"].append(i)
                break
    return risks


def material_preview(path, palette, sheet_key, cleanup, clean_green):
    from cursor_studio.prompts.quality_checker import validate_image_file
    validate_image_file(path)
    spec = SHEETS.get(sheet_key)
    if not spec:
        raise ValueError("Unknown sheet")
    outline = hex_to_rgba(str(palette.get("outline", "#1D2038")))[:3]
    with Image.open(path) as im:
        result = remove_background(im, outline, clean_green=clean_green,
                                   cells=spec.rows*spec.cols, cleanup=cleanup)
    _, cuts = grid_boxes(np.asarray(result.getchannel("A")), spec.cols, spec.rows)
    result.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
    output = BytesIO()
    result.save(output, "PNG")
    return {"cuts": cuts, "image": b64encode(output.getvalue()).decode("ascii")}


def _features(image):
    data = np.asarray(image.resize((48, 48), Image.Resampling.LANCZOS), dtype=float)/255
    alpha = data[:, :, 3]
    rgb = data[:, :, :3]
    mask = alpha > .3
    y, x = np.nonzero(mask)
    if len(x) < 12:
        return None
    covariance = np.cov(x, y)
    tilt = math.atan2(2*covariance[0,1], covariance[1,1]-covariance[0,0]) * .5
    regions = []
    for sl in [slice(0,22),slice(22,48)]:
        samples = rgb[sl][mask[sl]]
        regions.extend(np.median(samples, axis=0) if len(samples) else np.zeros(3))
    row_width = mask.sum(axis=1)
    widths = [np.percentile(row_width[s], 80) for s in [slice(0,22),slice(22,48)]]
    occupied = (x.max()-x.min()+1)*(y.max()-y.min()+1)
    metrics = np.array([*regions, (widths[0]+1)/(widths[1]+1), occupied/2304, x.mean()/48,
                        y.mean()/48, np.abs(np.diff(rgb*alpha[...,None],axis=1)).mean()])
    return mask, rgb*alpha[...,None], tilt, metrics


def _score(a,b):
    left, right = a[0], b[0]
    union = np.count_nonzero(left | right)
    overlap = np.count_nonzero(left & right)/max(1,union)
    diff = np.abs(a[1]-b[1]).mean(axis=2)
    body = diff[21:].mean()
    hands = np.concatenate((diff[18:,:15], diff[18:,-15:]), axis=1).mean()
    center = np.linalg.norm(a[3][8:10]-b[3][8:10])
    distance = diff.sum()/max(1,union)
    return overlap - .9*distance - .7*body - .4*hands - .4*center


def _similar(a, b, target):
    direct = _score(a,b)
    if np.array_equal(a[0], b[0]) and np.array_equal(a[1], b[1]):
        return "identical"
    mirrored = (b[0][:,::-1], b[1][:,::-1], b[2], b[3].copy())
    mirrored[3][8] = 47/48 - mirrored[3][8]
    if _score(a, mirrored) > max(.94, direct+.025):
        return "mirror"
    delta = (math.degrees(a[2]-b[2])+90) % 180 - 90
    if direct > .36 and 3 < abs(delta) < 46:
        for angle in (delta, -delta):
            rotated = _features(target.rotate(angle, Image.Resampling.BICUBIC))
            if rotated and _score(a, rotated) > max(.86, direct+.03):
                return "rotation"
    if direct > .74:
        change = np.abs(a[1]-b[1]).mean(axis=2)
        delta_total = change.sum()
        if delta_total > .3:
            if change[6:25, 10:38].sum()/delta_total > .85:
                return "expression"
            if change[24:].sum()/delta_total > .82:
                return "prop"
        if direct > .89:
            return "close"
    return None


def audit_materials(files):
    """Return review prompts, never reject a sprite on subjective similarity."""
    images = {}
    features = {}
    for i, path in files.items():
        if not path.is_file():
            continue
        with Image.open(path) as src:
            im = ImageOps.contain(src.convert("RGBA"), (112,112))
        feat = _features(im)
        if feat:
            images[i], features[i] = im, feat
    issues = []
    def add(k, number, zh, en, fix_zh, fix_en, other=None):
        issues.append({"kind": k, "id": number, "other": other,
                       "zh": zh, "en": en, "fix_zh": fix_zh, "fix_en": fix_en})
    linked = set()
    for i,j in combinations(sorted(features), 2):
        if j in linked:
            continue
        kind = _similar(features[i],features[j],images[j])
        if not kind:
            continue
        linked.add(j)
        zh,en = {"identical":("几乎相同","nearly identical"), "mirror":("可能是镜像","possibly mirrored"),
                 "expression":("可能仅改变表情","different mainly around the face"),
                 "prop":("可能仅改变手部或道具","different mainly around the hands or props"),
                 "rotation":("可能仅有旋转","possibly rotated"), "close":("动作接近","similar in pose")}[kind]
        add(kind,j, f"第 {i:02d} 和 {j:02d} 张{zh}",f"Poses {i:02d} and {j:02d} look {en}",
            f"与第 {i:02d} 张区分。重画身体重心、头部倾角和手势，即使遮住道具也能一眼认出。不要仅镜像、旋转或更换表情。",
            f"Distinguish from pose {i:02d}. Recompose the weight, head tilt and gestures so the pose reads without props. No simple flip, rotation or expression swap.", i)
    if len(features) >= 4:
        ref = np.median([row[3] for row in features.values()], axis=0)
        for i, feat in features.items():
            x = feat[3]
            if max(np.linalg.norm(x[0:3]-ref[0:3]),np.linalg.norm(x[3:6]-ref[3:6])) > .38:
                add("color",i,f"第 {i:02d} 张上半部或服装配色偏离",f"Pose {i:02d} has unusual colors",
                    "对照试做图恢复发色、服装主色及明暗关系，保持原脸型和线条风格。",
                    "Match the pilot hair, clothing colors, shading, face geometry and line style.")
            if abs(x[6]-ref[6])>.6 or abs(x[7]-ref[7])>.25 or abs(x[8]-.5)>.15 or abs(x[9]-ref[9])>.18:
                add("scale",i,f"第 {i:02d} 张大小、轮廓或重心差异较大",f"Check framing and silhouette of pose {i:02d}",
                    "按试做图的头身比例居中放大至格宽约 75%，保留四边空隙和完整手持物。",
                    "Center at 75% width using pilot head proportions. Keep all props inside the margins.")
            if x[10] > max(.07,ref[10]*1.8):
                add("detail",i,f"第 {i:02d} 张小尺寸细节较密",f"Pose {i:02d} may be hard to read at 48 px",
                    "简化 48 像素下难辨的细碎纹样，按锚点保持描边宽度。","Simplify small details at 48 px and match outline weight to the pilot.")
    return {"count":len(features), "issues":issues}
