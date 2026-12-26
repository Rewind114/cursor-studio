"""macOS Mousecape (.cape) binary plist exporter — 44 Apple cursor IDs, 5 HiDPI tiers (32..320px)."""

from __future__ import annotations

import os
import plistlib
import threading
from pathlib import Path
from typing import Dict, List, Tuple
from PIL import Image

from cursor_studio.core.layout_engine import MAC_SIZES
from cursor_studio.core.win_packager import encode_png_bytes


def build_vertical_strip_png(frames_320: List[Image.Image], size: int) -> bytes:
    """Stack N frames vertically into a Mousecape PNG sprite strip (size x size*N)."""
    n = len(frames_320)
    strip = Image.new("RGBA", (size, size * n), (0, 0, 0, 0))
    for i, fr in enumerate(frames_320):
        im = fr if fr.size == (size, size) else fr.resize((size, size), Image.Resampling.LANCZOS)
        strip.paste(im, (0, i * size))
    return encode_png_bytes(strip, compress_level=6)


def export_macos_cape(
    out_path: Path,
    cape_name: str,
    identifier: str,
    states: List[Dict[str, object]],
    rendered_320: Dict[str, Tuple[List[Image.Image], Tuple[float, float]]],
    fps: int = 12,
    author: str = "CursorStudio",
) -> Path:
    """
    Export a standard Mousecape binary plist (.cape) file mapping 15 states -> 44 Apple Cursor IDs.
    Binary plist (`FMT_BINARY`) automatically deduplicates shared PNG strip byte buffers across IDs.
    """
    cursors_dict: Dict[str, Dict[str, object]] = {}
    any_animated = False

    for st in states:
        key = str(st["key"])
        mac_ids = list(st.get("mac_ids") or [])
        if not mac_ids or key not in rendered_320:
            continue
        frames, hs_320 = rendered_320[key]
        n_frames = len(frames)
        if n_frames > 1:
            any_animated = True
        frame_dur = (1.0 / max(1, fps)) if n_frames > 1 else 1.0
        # Convert 320px hotspot -> 32.0 logical point coordinates (divide by 10.0!)
        hs_x_pt = round(hs_320[0] / 10.0, 4)
        hs_y_pt = round(hs_320[1] / 10.0, 4)

        # Build 5 HiDPI representations ONCE per unique state and share bytes across its Apple IDs
        reps = [build_vertical_strip_png(frames, sz) for sz in MAC_SIZES]

        for apple_id in mac_ids:
            cursors_dict[apple_id] = {
                "FrameCount": n_frames,
                "FrameDuration": frame_dur,
                "HotSpotX": hs_x_pt,
                "HotSpotY": hs_y_pt,
                "PointsHigh": 32.0,
                "PointsWide": 32.0,
                "Representations": reps,
            }

    cape_obj = {
        "Animate": any_animated,
        "Author": author,
        "CapeName": cape_name,
        "CapeVersion": 1.0,
        "Cloud": False,
        "Cursors": cursors_dict,
        "HiDPI": True,
        "Identifier": identifier,
        "MinimumVersion": 2.0,
        "Version": 2.0,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.parent / f".{out_path.name}.tmp.{os.getpid()}.{threading.get_ident()}"
    try:
        with open(tmp, "wb") as f:
            plistlib.dump(cape_obj, f, fmt=plistlib.FMT_BINARY)
            f.flush()
        os.replace(tmp, out_path)
    except Exception:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    return out_path
