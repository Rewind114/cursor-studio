"""Adaptive chroma-key background removal, JPEG edge despill, and sprite-sheet slicing."""

from __future__ import annotations

from collections import deque
from pathlib import Path
from typing import List, Optional, Tuple
import numpy as np
from PIL import Image


def _detect_bg_color(arr: np.ndarray) -> np.ndarray:
    samples = np.concatenate([arr[0, :, :3], arr[-1, :, :3], arr[:, 0, :3], arr[:, -1, :3]], axis=0)
    return np.median(samples, axis=0).astype(np.float32)


def _dilate1(m: np.ndarray) -> np.ndarray:
    p = np.pad(m, 1, mode="constant", constant_values=True)
    return (
        p[1:-1, 1:-1] | p[:-2, 1:-1] | p[2:, 1:-1] | p[1:-1, :-2] | p[1:-1, 2:]
        | p[:-2, :-2] | p[:-2, 2:] | p[2:, :-2] | p[2:, 2:]
    )


def _clear_green_pockets(arr, cell_area):
    """Opt-in for tiny enclosed key-green remnants, including transparent input."""
    h, w = arr.shape[:2]
    r, g, b, a = arr.transpose(2, 0, 1)
    strong = (g >= 205) & (r < 70) & (b < 70) & (a >= 180)
    mask = (g >= 145) & (g.astype(int) - np.maximum(r, b) >= 58) & (a > 30)
    limit = max(8, int(cell_area*.004))
    # Skip solid green backgrounds. The regular edge flood handles those.
    if strong.sum() > .12*h*w:
        return
    for y, x in zip(*np.nonzero(strong)):
        if not mask[y, x]:
            continue
        q = deque([(y, x)])
        mask[y, x] = False
        pocket = []
        enclosed = True
        while q:
            cy, cx = q.popleft()
            if len(pocket) <= limit:
                pocket.append((cy, cx))
            for ny, nx in ((cy-1,cx), (cy+1,cx), (cy,cx-1), (cy,cx+1)):
                if not (0 <= ny < h and 0 <= nx < w) or a[ny,nx] < 16:
                    enclosed = False
                elif mask[ny,nx]:
                    mask[ny,nx] = False
                    q.append((ny,nx))
        if enclosed and len(pocket) <= limit:
            arr[tuple(zip(*pocket))] = 0


def remove_background(img: Image.Image, outline_rgb: Tuple[int, int, int] = (29, 32, 56),
                      *, clean_green=False, cells=1, cleanup="standard") -> Image.Image:
    """
    Remove solid chroma-key (magenta, green, blue or cyan) or solid neutral
    backgrounds with anti-aliased edge despill while keeping transparent PNGs intact.
    """
    if cleanup not in ("gentle", "standard", "strong"):
        raise ValueError("Unknown background cleanup mode")
    rgba = img.convert("RGBA")
    arr = np.array(rgba)
    h, w, _ = arr.shape

    # If image already has substantial real transparency around borders, preserve it cleanly!
    border_alpha = np.concatenate([arr[0, :, 3], arr[-1, :, 3], arr[:, 0, 3], arr[:, -1, 3]])
    if float(np.mean(border_alpha < 30)) > 0.70:
        out = arr.copy()
        cutoff = {"gentle": 1, "standard": 8, "strong": 18}[cleanup]
        out[out[:, :, 3] < cutoff, :] = 0
        if clean_green:
            _clear_green_pockets(out, w*h/cells)
        return Image.fromarray(out)

    rgb = arr[:, :, :3].astype(np.float32)
    bg_rgb = _detect_bg_color(arr)
    diff = rgb - bg_rgb.reshape(1, 1, 3)
    dist = np.sqrt(np.sum(diff * diff, axis=-1))

    is_magenta = (bg_rgb[0] > 170 and bg_rgb[2] > 170 and bg_rgb[1] < 105)
    is_green = (bg_rgb[1] > 170 and bg_rgb[0] < 105 and bg_rgb[2] < 105)
    is_cyan = (bg_rgb[1] > 170 and bg_rgb[2] > 170 and bg_rgb[0] < 105)

    is_blue = bg_rgb[2] > 170 and bg_rgb[0] < 105 and bg_rgb[1] < 105

    if is_blue:
        excess = rgb[:, :, 2] - np.maximum(rgb[:, :, 0], rgb[:, :, 1])
        bg_candidate = (dist < 82.0) | ((dist < 118.0) & (excess > 60.0))
    elif is_magenta:
        excess = np.minimum(rgb[:, :, 0], rgb[:, :, 2]) - rgb[:, :, 1]
        bg_candidate = (dist < 92.0) | ((dist < 135.0) & (excess > 52.0))
    elif is_green:
        excess = rgb[:, :, 1] - np.maximum(rgb[:, :, 0], rgb[:, :, 2])
        bg_candidate = (dist < 92.0) | ((dist < 135.0) & (excess > 52.0))
    elif is_cyan:
        excess = np.minimum(rgb[:, :, 1], rgb[:, :, 2]) - rgb[:, :, 0]
        bg_candidate = (dist < 92.0) | ((dist < 135.0) & (excess > 52.0))
    else:
        excess = np.zeros((h, w), dtype=np.float32)
        bg_candidate = dist < 34.0

    chromatic = is_blue or is_magenta or is_green or is_cyan
    if cleanup == "gentle":
        bg_candidate = dist < (54 if chromatic else 20)
    elif cleanup == "strong":
        bg_candidate |= dist < (116 if chromatic else 50)
    # Flood-fill from all 4 image edges
    visited = np.zeros((h, w), dtype=bool)
    q = deque()
    for x in range(w):
        for y in (0, h - 1):
            if bg_candidate[y, x] and not visited[y, x]:
                visited[y, x] = True
                q.append((y, x))
    for y in range(h):
        for x in (0, w - 1):
            if bg_candidate[y, x] and not visited[y, x]:
                visited[y, x] = True
                q.append((y, x))

    while q:
        cy, cx = q.popleft()
        for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
            if 0 <= ny < h and 0 <= nx < w and not visited[ny, nx] and bg_candidate[ny, nx]:
                visited[ny, nx] = True
                q.append((ny, nx))

    if clean_green and is_green:
        arr[visited, 3] = 0
        _clear_green_pockets(arr, w*h/cells)
        visited |= arr[:, :, 3] == 0
    bg_mask = visited.copy()
    if chromatic and cleanup != "gentle":
        # Reserve colors distant from the key, e.g. indigo fabric on blue.
        limit = 146 if cleanup == "strong" else 115
        bg_mask |= (dist < limit) & (excess > 48.0)

    fg_mask = ~bg_mask
    bg_d1 = _dilate1(bg_mask)
    bg_d2 = _dilate1(bg_d1)
    bg_d3 = _dilate1(bg_d2)
    edge1 = fg_mask & bg_d1
    edge3 = fg_mask & bg_d3

    alpha = np.where(fg_mask, 255.0, 0.0).astype(np.float32)
    out_rgb = rgb.copy()
    outline_target = np.array(outline_rgb, dtype=np.float32)

    if chromatic:
        ys, xs = np.where(edge1 if cleanup == "gentle" else edge3)
        for y, x in zip(ys, xs):
            r, g, b = rgb[y, x]
            ex = float(excess[y, x])
            d = float(dist[y, x])
            if d > {"gentle": 135., "standard": 195., "strong": 225.}[cleanup]:
                continue
            if edge1[y, x]:
                key_start = {"gentle": 52., "standard": 95., "strong": 112.}[cleanup]
                a_d = np.clip((d - key_start) / 85.0, 0.0, 1.0)
                a_e = np.clip((55.0 - ex) / 48.0, 0.0, 1.0)
                a = min(a_d, a_e) if ex > 10.0 else a_d
                if a < 0.08:
                    alpha[y, x] = 0.0
                    out_rgb[y, x] = 0.0
                    continue
                alpha[y, x] = a * 255.0
            elif bg_d2[y, x] and ex > 24.0:
                a = np.clip((62.0 - ex) / 42.0, 0.0, 1.0)
                if a < 0.08:
                    alpha[y, x] = 0.0
                    out_rgb[y, x] = 0.0
                    continue
                alpha[y, x] = a * 255.0

            if ex > 6.0:
                c = np.array([r, g, b], dtype=np.float32)
                lum = 0.299 * r + 0.587 * g + 0.114 * b
                if lum < 135.0:
                    w_o = float(np.clip(ex / 40.0, 0.35, 1.0))
                    c = c * (1.0 - w_o) + outline_target * w_o
                else:
                    if is_magenta:
                        c[0] = max(0.0, c[0] - ex * 0.85)
                        c[2] = max(0.0, c[2] - ex * 0.85)
                    elif is_green:
                        c[1] = max(0.0, c[1] - ex * 0.85)
                    elif is_blue:
                        c[2] = max(0.0, c[2] - ex * 0.85)
                    elif is_cyan:
                        c[1] = max(0.0, c[1] - ex * 0.85)
                        c[2] = max(0.0, c[2] - ex * 0.85)
                out_rgb[y, x] = np.clip(c, 0.0, 255.0)
    else:
        # Soft 1px feather on neutral solid backgrounds
        ys, xs = np.where(edge1)
        for y, x in zip(ys, xs):
            start = {"gentle": 18., "standard": 28., "strong": 45.}[cleanup]
            a = float(np.clip((dist[y, x] - start) / 40.0, 0.0, 1.0))
            alpha[y, x] = a * 255.0
            if 0 < a < 1 and cleanup != "gentle":
                # Undo a light or dark matte on antialiased edges.
                out_rgb[y,x] = np.clip((rgb[y,x] - (1-a)*bg_rgb)/max(a, .15), 0, 255)

    clean = np.zeros((h, w, 4), dtype=np.uint8)
    clean[:, :, :3] = np.clip(out_rgb, 0, 255).astype(np.uint8)
    clean[:, :, 3] = np.minimum(alpha, arr[:, :, 3]).astype(np.uint8)
    clean[clean[:, :, 3] == 0, :3] = 0
    return Image.fromarray(clean)


def normalize_sprite(img: Image.Image, target_size: int = 512, pad_ratio: float = 0.05) -> Image.Image:
    """Tightly crop transparent sprite and center-align onto square `target_size` baseline."""
    bbox = img.getbbox()
    if not bbox:
        return Image.new("RGBA", (target_size, target_size), (0, 0, 0, 0))
    crop = img.crop(bbox)
    cw, ch = crop.size
    usable = int(target_size * (1.0 - 2 * pad_ratio))
    scale = min(usable / max(1, cw), usable / max(1, ch))
    nw = max(1, int(round(cw * scale)))
    nh = max(1, int(round(ch * scale)))
    resized = crop.resize((nw, nh), Image.Resampling.LANCZOS)
    canvas = Image.new("RGBA", (target_size, target_size), (0, 0, 0, 0))
    ox = (target_size - nw) // 2
    oy = target_size - int(target_size * pad_ratio) - nh
    canvas.alpha_composite(resized, (ox, oy))
    return canvas


def extract_single_sprite(
    image_path: Path,
    target_size: int = 512,
    outline_rgb: Tuple[int, int, int] = (29, 32, 56),
    clean_green: bool = False,
    cleanup: str = "standard",
) -> Image.Image:
    with Image.open(image_path) as _src:
        im = _src.convert("RGBA")
    clean = remove_background(im, outline_rgb=outline_rgb, clean_green=clean_green, cleanup=cleanup)
    return normalize_sprite(clean, target_size=target_size)


def extract_sprite_sheet(
    sheet_path: Path,
    rows: int = 2,
    cols: int = 3,
    expected_count: Optional[int] = None,
    target_size: int = 512,
    outline_rgb: Tuple[int, int, int] = (29, 32, 56),
    clean_green: bool = False,
    cleanup: str = "standard",
    cuts=None,
) -> List[Image.Image]:
    """
    Extract sprites cleanly from a `rows x cols` flat-background sprite sheet.
    Uses connected-component clustering so sprites never clip on rigid grid boundaries
    and detached small props (drops, wind swirls, sparkles) stay attached to their owner.
    """
    n_exp = expected_count if expected_count is not None else rows * cols
    if min(rows, cols, n_exp) < 1 or n_exp > rows * cols:
        raise ValueError("Expected sprite count does not fit the grid")
    with Image.open(sheet_path) as _src:
        im = _src.convert("RGBA")
    clean_img = remove_background(im, outline_rgb=outline_rgb, clean_green=clean_green, cells=rows*cols, cleanup=cleanup)
    if cuts is not None:
        from cursor_studio.core.materials import grid_boxes, grid_risks
        alpha = np.asarray(clean_img.getchannel("A"))
        boxes, _ = grid_boxes(alpha, cols, rows, cuts)
        if grid_risks(alpha, boxes)["split"]:
            raise ValueError("A guide cuts through the foreground")
        result = []
        for box in boxes[:n_exp]:
            crop = clean_img.crop(box)
            if not crop.getbbox():
                raise ValueError("A selected cell is empty")
            result.append(normalize_sprite(crop, target_size=target_size))
        return result
    clean_rgba = np.array(clean_img)
    h, w, _ = clean_rgba.shape

    solid = clean_rgba[:, :, 3] > 20
    labels = np.zeros((h, w), dtype=np.int32)
    cur_label = 0
    comps = []
    for y in range(h):
        row = solid[y]
        lrow = labels[y]
        for x in range(w):
            if row[x] and lrow[x] == 0:
                cur_label += 1
                cq = deque([(y, x)])
                labels[y, x] = cur_label
                area = 0
                y0 = y1 = y
                x0 = x1 = x
                while cq:
                    cy, cx = cq.popleft()
                    area += 1
                    if cy < y0: y0 = cy
                    if cy > y1: y1 = cy
                    if cx < x0: x0 = cx
                    if cx > x1: x1 = cx
                    for ny in (cy - 1, cy, cy + 1):
                        if 0 <= ny < h:
                            for nx in (cx - 1, cx, cx + 1):
                                if 0 <= nx < w and solid[ny, nx] and labels[ny, nx] == 0:
                                    labels[ny, nx] = cur_label
                                    cq.append((ny, nx))
                comps.append((cur_label, area, y0, y1, x0, x1))

    if len(comps) < n_exp:
        # Fallback to cell-based slicing if components merged or image is sparse
        cw_cell, ch_cell = w / cols, h / rows
        out = []
        for r in range(rows):
            for c in range(cols):
                if len(out) >= n_exp:
                    break
                crop = clean_img.crop((int(c * cw_cell), int(r * ch_cell), int((c + 1) * cw_cell), int((r + 1) * ch_cell)))
                out.append(normalize_sprite(crop, target_size=target_size))
        return out

    comps_sorted = sorted(comps, key=lambda c: c[1], reverse=True)
    majors = comps_sorted[:n_exp]
    minors = comps_sorted[n_exp:]
    major_groups = [[m] for m in majors]

    merge_radius = max(w, h) * 0.085
    for mc in minors:
        _, marea, my0, my1, mx0, mx1 = mc
        if marea < 6:
            continue
        mcx, mcy = (mx0 + mx1) * 0.5, (my0 + my1) * 0.5
        best_i, best_d = -1, 1e9
        for i, maj in enumerate(majors):
            _, _, y0, y1, x0, x1 = maj
            dx = max(x0 - mcx, 0.0, mcx - x1)
            dy = max(y0 - mcy, 0.0, mcy - y1)
            d = (dx * dx + dy * dy) ** 0.5
            if d < best_d:
                best_d = d
                best_i = i
        if best_i >= 0 and best_d <= merge_radius:
            major_groups[best_i].append(mc)

    boxes = []
    for grp in major_groups:
        lbls = {g[0] for g in grp}
        y0 = min(g[2] for g in grp)
        y1 = max(g[3] for g in grp)
        x0 = min(g[4] for g in grp)
        x1 = max(g[5] for g in grp)
        boxes.append((lbls, y0, y1, x0, x1, (y0 + y1) * 0.5, (x0 + x1) * 0.5))

    boxes.sort(key=lambda b: b[5])
    ordered = []
    for r in range(rows):
        chunk = boxes[r * cols : (r + 1) * cols]
        chunk.sort(key=lambda b: b[6])
        ordered.extend(chunk)

    sprites: List[Image.Image] = []
    for lbls, y0, y1, x0, x1, _, _ in ordered[:n_exp]:
        ey0, ey1 = max(0, y0 - 2), min(h - 1, y1 + 2)
        ex0, ex1 = max(0, x0 - 2), min(w - 1, x1 + 2)
        sub_rgba = clean_rgba[ey0 : ey1 + 1, ex0 : ex1 + 1].copy()
        sub_lbl = labels[ey0 : ey1 + 1, ex0 : ex1 + 1]
        keep = _dilate1(_dilate1(np.isin(sub_lbl, list(lbls))))
        sub_rgba[~keep] = 0
        sprites.append(normalize_sprite(Image.fromarray(sub_rgba), target_size=target_size))
    return sprites
