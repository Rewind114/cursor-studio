"""
Strict multi-tier cursor package verifier (V1 Beta 2 hardened):
  Tier 1 (generation): file existence, inventory completeness, non-zero byte counts
  Tier 2 (structure):  cross-platform FULL-FRAME, ALL-SIZE RIFF/ACON/ICONDIR/cuRs,
                       ALL-PNG-CHUNK CRC32 + full raster decode (Image.load()),
                       dwImageOffset < 65536, and macOS 44-ID bplist00 + full PNG strip decode
  Tier 3 (os_runtime): OS-native loading (Windows LoadCursorFromFileW) + P1-9 in-memory
                       GetIconInfo/GetObjectW hotspot verification; cleanly skipped on non-Windows
  Freshness (P0-4):    detects stale/outdated dist packages after rework or plan edits so
                       outdated packages NEVER pass verification as current!
"""

from __future__ import annotations

import ctypes
import io
import math
import plistlib
import struct
import sys
import zipfile
import zlib
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from PIL import Image

from cursor_studio.core.layout_engine import MAC_SIZES, WIN_SIZES
from cursor_studio.schema import ProjectManifest, load_default_states


class _WinICONINFO(ctypes.Structure):
    _fields_ = [
        ("fIcon", ctypes.c_int),
        ("xHotspot", ctypes.c_uint32),
        ("yHotspot", ctypes.c_uint32),
        ("hbmMask", ctypes.c_void_p),
        ("hbmColor", ctypes.c_void_p),
    ]


class _WinBITMAP(ctypes.Structure):
    _fields_ = [
        ("bmType", ctypes.c_long),
        ("bmWidth", ctypes.c_long),
        ("bmHeight", ctypes.c_long),
        ("bmWidthBytes", ctypes.c_long),
        ("bmPlanes", ctypes.c_ushort),
        ("bmBitsPixel", ctypes.c_ushort),
        ("bmBits", ctypes.c_void_p),
    ]


def extract_ani_frame0_hotspots(path: Path) -> Dict[int, Tuple[int, int]]:
    """Extract frame 0's per-size-tier (width -> (hx, hy)) hotspot table from a Windows .ani file."""
    raw = path.read_bytes()
    if len(raw) < 64 or raw[:4] != b"RIFF" or raw[8:12] != b"ACON":
        return {}
    pos = 12
    while pos + 8 <= len(raw):
        fcc = raw[pos : pos + 4]
        sz = struct.unpack("<I", raw[pos + 4 : pos + 8])[0]
        if pos + 8 + sz > len(raw):
            return {}
        data = raw[pos + 8 : pos + 8 + sz]
        if fcc == b"LIST" and data[:4] == b"fram":
            lp = 4
            while lp + 8 <= len(data):
                sfcc = data[lp : lp + 4]
                ssz = struct.unpack("<I", data[lp + 4 : lp + 8])[0]
                if sfcc == b"icon" and lp + 8 + ssz <= len(data):
                    ic = data[lp + 8 : lp + 8 + ssz]
                    if len(ic) < 6:
                        return {}
                    _, typ, cnt = struct.unpack("<HHH", ic[:6])
                    if typ != 2 or len(ic) < 6 + cnt * 16:
                        return {}
                    out: Dict[int, Tuple[int, int]] = {}
                    for e in range(cnt):
                        bw, _, _, _, hx, hy, _, _ = struct.unpack("<BBBBHHII", ic[6 + e * 16 : 22 + e * 16])
                        w = 256 if bw == 0 else bw
                        out[w] = (hx, hy)
                    return out
                lp += 8 + ssz + (ssz & 1)
        pos += 8 + sz + (sz & 1)
    return {}


def verify_png_full(payload: bytes, expected_size: Tuple[int, int], require_curs: bool = False) -> Tuple[bool, str, int]:
    """
    Validate PNG signature, EVERY chunk's CRC32 checksum through IEND, optional 'cuRs' chunk presence,
    AND force complete raster decompression via Pillow `im.load()`.
    """
    if len(payload) < 33 or payload[:8] != b"\x89PNG\r\n\x1a\n":
        return False, "Invalid PNG signature", 0

    pos = 8
    chunks_checked = 0
    saw_ihdr = False
    saw_iend = False
    saw_curs = False

    while pos + 12 <= len(payload):
        clen = struct.unpack(">I", payload[pos : pos + 4])[0]
        ctype = payload[pos + 4 : pos + 8]
        data_start = pos + 8
        data_end = data_start + clen
        if data_end + 4 > len(payload):
            return False, f"Truncated PNG chunk {ctype!r} at offset {pos}", chunks_checked
        cdata = payload[data_start:data_end]
        stored_crc = struct.unpack(">I", payload[data_end : data_end + 4])[0]
        calc_crc = zlib.crc32(ctype + cdata) & 0xFFFFFFFF
        if stored_crc != calc_crc:
            return False, f"PNG chunk {ctype!r} CRC32 mismatch (stored=0x{stored_crc:08x}, calc=0x{calc_crc:08x})", chunks_checked

        chunks_checked += 1
        if ctype == b"IHDR":
            saw_ihdr = True
        elif ctype == b"cuRs":
            saw_curs = True
        elif ctype == b"IEND":
            saw_iend = True
            break
        pos = data_end + 4

    if not saw_ihdr or not saw_iend:
        return False, f"PNG missing required markers (IHDR={saw_ihdr}, IEND={saw_iend})", chunks_checked
    if require_curs and not saw_curs:
        return False, "256x256 PNG missing required cuRs ancillary chunk", chunks_checked

    try:
        with Image.open(io.BytesIO(payload)) as im:
            im.load()  # Force full zlib IDAT decompression and pixel raster decode!
            actual_size = im.size
    except Exception as exc:
        return False, f"PNG raster decode failed: {exc}", chunks_checked

    if actual_size != expected_size:
        return False, f"PNG dimensions {actual_size} != expected {expected_size}", chunks_checked

    return True, "OK", chunks_checked


def verify_ani_structure(path: Path) -> Tuple[bool, Dict[str, Any]]:
    """
    Pure cross-platform FULL-FRAME, ALL-SIZE, FULL-PNG-DECODE & ALL-CHUNK-CRC32 verifier
    for Windows 7-tier cuRs PNG-in-CUR .ani files.
    """
    raw = path.read_bytes()
    if len(raw) < 64 or raw[:4] != b"RIFF" or raw[8:12] != b"ACON":
        return False, {"error": "Invalid RIFF/ACON signature"}

    riff_sz = struct.unpack("<I", raw[4:8])[0]
    if riff_sz != len(raw) - 8:
        return False, {"error": f"RIFF size mismatch: header={riff_sz} actual={len(raw)-8}"}

    pos = 12
    anih = None
    icons: List[bytes] = []
    rates = None
    seq = None
    while pos + 8 <= len(raw):
        fcc = raw[pos : pos + 4]
        sz = struct.unpack("<I", raw[pos + 4 : pos + 8])[0]
        if pos + 8 + sz > len(raw):
            return False, {"error": f"Truncated RIFF chunk {fcc!r}"}
        data = raw[pos + 8 : pos + 8 + sz]
        if fcc == b"anih" and len(data) >= 36:
            anih = struct.unpack("<9I", data[:36])
        elif fcc == b"rate":
            if sz % 4:
                return False, {"error": "Invalid rate chunk size"}
            rates = struct.unpack(f"<{sz // 4}I", data)
        elif fcc == b"seq ":
            if sz % 4:
                return False, {"error": "Invalid seq chunk size"}
            seq = struct.unpack(f"<{sz // 4}I", data)
        elif fcc == b"LIST" and data[:4] == b"fram":
            lp = 4
            while lp + 8 <= len(data):
                sfcc = data[lp : lp + 4]
                ssz = struct.unpack("<I", data[lp + 4 : lp + 8])[0]
                if lp + 8 + ssz > len(data):
                    return False, {"error": "Truncated icon subchunk inside LIST:fram"}
                if sfcc == b"icon":
                    icons.append(data[lp + 8 : lp + 8 + ssz])
                lp += 8 + ssz + (ssz & 1)
        pos += 8 + sz + (sz & 1)

    if anih is None or not icons:
        return False, {"error": "Missing anih or icon frames"}
    if anih[1] != len(icons):
        return False, {"error": f"anih nFrames={anih[1]} != icon count={len(icons)}"}
    anih_flags = anih[8]
    uses_seq = bool(anih_flags & 2)
    if uses_seq:
        if seq is None or len(seq) != anih[2]:
            return False, {"error": f"AF_SEQUENCE set but seq count={len(seq) if seq is not None else None} != anih nSteps={anih[2]}"}
        if any(idx >= len(icons) for idx in seq):
            return False, {"error": f"seq index out of range (max icon index={len(icons) - 1})"}
    else:
        if anih[2] != len(icons):
            return False, {"error": "Invalid animation step count or zero frame duration"}
    if not anih[7] or (rates is not None and not all(rates)):
        return False, {"error": "Invalid animation step count or zero frame duration"}
    if rates is not None and len(rates) != anih[2]:
        return False, {"error": f"rate count={len(rates)} != anih nSteps={anih[2]}"}

    max_offset_seen = 0
    total_tiers_checked = 0
    total_chunks_checked = 0
    expected_sizes_set = set(WIN_SIZES)

    for idx, ic in enumerate(icons):
        if len(ic) < 6:
            return False, {"error": f"Frame {idx}: icon payload too short"}
        res, typ, cnt = struct.unpack("<HHH", ic[:6])
        if res != 0 or typ != 2 or cnt != len(WIN_SIZES):
            return False, {"error": f"Frame {idx}: invalid ICONDIR (res={res}, typ={typ}, cnt={cnt})"}
        if len(ic) < 6 + cnt * 16:
            return False, {"error": f"Frame {idx}: truncated ICONDIRENTRY table"}

        frame_sizes = []
        for e in range(cnt):
            bw, bh, _, _, hx, hy, isz, ioff = struct.unpack("<BBBBHHII", ic[6 + e * 16 : 22 + e * 16])
            w = 256 if bw == 0 else bw
            h = 256 if bh == 0 else bh
            if w != h:
                return False, {"error": f"Frame {idx}: non-square tier {w}x{h}"}
            frame_sizes.append(w)
            max_offset_seen = max(max_offset_seen, ioff)
            if ioff >= 65536:
                return False, {"error": f"Frame {idx} size {w}: dwImageOffset={ioff} >= 65536 (LoadAniIcon limit)"}
            if hx >= w or hy >= h:
                return False, {"error": f"Frame {idx} size {w}: hotspot ({hx},{hy}) out of bounds"}
            if ioff + isz > len(ic):
                return False, {"error": f"Frame {idx} size {w}: image slice exceeds icon chunk length"}
            payload = ic[ioff : ioff + isz]
            ok_png, err_png, n_chk = verify_png_full(payload, (w, h), require_curs=(w == 256))
            if not ok_png:
                return False, {"error": f"Frame {idx} size {w}: {err_png}"}
            total_tiers_checked += 1
            total_chunks_checked += n_chk

        if set(frame_sizes) != expected_sizes_set:
            return False, {"error": f"Frame {idx}: sizes {frame_sizes} != expected {list(WIN_SIZES)}"}

    return True, {
        "bytes": len(raw),
        "frames_checked": len(icons),
        "steps_total": anih[2],
        "uses_seq": uses_seq,
        "tiers_checked": total_tiers_checked,
        "png_chunks_verified": total_chunks_checked,
        "jiffies": anih[7],
        "sizes": list(WIN_SIZES),
        "max_offset": max_offset_seen,
    }


def verify_cape_structure(path: Path) -> Tuple[bool, Dict[str, Any]]:
    """Pure cross-platform binary plist + full PNG CRC32 & raster decode verifier for macOS .cape."""
    raw = path.read_bytes()
    if raw[:8] != b"bplist00":
        return False, {"error": "Expected Apple bplist00 binary plist header"}
    try:
        data = plistlib.loads(raw)
    except (plistlib.InvalidFileException, ValueError, IndexError, OverflowError, struct.error) as exc:
        return False, {"error": f"Invalid binary plist: {exc}"}
    cursors = data.get("Cursors") if isinstance(data, dict) else None
    expected = {cid for state in load_default_states() for cid in state.get("mac_ids", [])}
    if not isinstance(cursors, dict) or set(cursors) != expected:
        return False, {"error": f"Expected the complete set of {len(expected)} macOS Apple cursor IDs"}

    checked_reps = set()
    frame_counts = set()
    total_chunks = 0
    for cid, cobj in cursors.items():
        if not isinstance(cobj, dict):
            return False, {"error": f"{cid}: invalid cursor record"}
        fc = cobj.get("FrameCount")
        if type(fc) is not int or fc < 1:
            return False, {"error": f"{cid}: invalid FrameCount={fc}"}
        if (cobj.get("PointsWide"), cobj.get("PointsHigh")) != (32, 32):
            return False, {"error": f"{cid}: expected a 32pt cursor"}
        for field in ("HotSpotX", "HotSpotY", "FrameDuration"):
            val = cobj.get(field)
            if type(val) not in (int, float) or not math.isfinite(val) or (
                val <= 0 if field == "FrameDuration" else not 0 <= val < 32
            ):
                return False, {"error": f"{cid}: invalid {field}={val}"}
        frame_counts.add(fc)
        reps = cobj.get("Representations", [])
        if not isinstance(reps, list):
            return False, {"error": f"{cid}: invalid Representations array"}
        if len(reps) != len(MAC_SIZES):
            return False, {"error": f"{cid}: expected {len(MAC_SIZES)} HiDPI reps, got {len(reps)}"}
        for exp_sz, rep_bytes in zip(MAC_SIZES, reps):
            if not isinstance(rep_bytes, bytes):
                return False, {"error": f"{cid}: invalid strip data"}
            rid = (id(rep_bytes), exp_sz, fc)
            if rid in checked_reps:
                continue
            checked_reps.add(rid)
            ok_png, err_png, n_chk = verify_png_full(rep_bytes, (exp_sz, exp_sz * fc), require_curs=False)
            if not ok_png:
                return False, {"error": f"{cid} ({exp_sz}px): {err_png}"}
            total_chunks += n_chk

    return True, {
        "bytes": len(raw),
        "cape_name": data.get("CapeName"),
        "cursor_count": len(cursors),
        "frame_counts": sorted(frame_counts),
        "unique_strips_checked": len(checked_reps),
        "png_chunks_verified": total_chunks,
    }


def verify_ani_windows_runtime(
    path: Path,
    expected_hotspots_by_size: Optional[Dict[int, Tuple[int, int]]] = None,
) -> Tuple[str, str]:
    """
    Tier 3 OS runtime check (P1-9 hardened):
      1. Windows `user32.LoadCursorFromFileW` loads cursor into OS memory
      2. `user32.GetIconInfo` reads back OS in-memory `fIcon`, `xHotspot`, `yHotspot`
      3. `gdi32.GetObjectW` inspects the loaded cursor bitmap width/height
      4. Verifies `fIcon == 0`, hotspot in bounds, and exact match against `.ani` ICONDIRENTRY hotspot!
    Cleanly skipped on non-Windows hosts.
    """
    if sys.platform != "win32":
        return "skipped", f"Non-Windows host ({sys.platform})"

    hotspots_map = expected_hotspots_by_size if expected_hotspots_by_size is not None else extract_ani_frame0_hotspots(path)

    user32 = ctypes.windll.user32
    gdi32 = ctypes.windll.gdi32
    user32.LoadCursorFromFileW.argtypes = [ctypes.c_wchar_p]
    user32.LoadCursorFromFileW.restype = ctypes.c_void_p
    user32.GetIconInfo.argtypes = [ctypes.c_void_p, ctypes.POINTER(_WinICONINFO)]
    user32.GetIconInfo.restype = ctypes.c_int
    user32.DestroyCursor.argtypes = [ctypes.c_void_p]
    gdi32.GetObjectW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]
    gdi32.GetObjectW.restype = ctypes.c_int
    gdi32.DeleteObject.argtypes = [ctypes.c_void_p]

    h = user32.LoadCursorFromFileW(str(path.resolve()))
    if not h:
        return "failed", f"LoadCursorFromFileW returned NULL (GetLastError={ctypes.GetLastError()})"

    ii = _WinICONINFO()
    try:
        ok = user32.GetIconInfo(h, ctypes.byref(ii))
        if not ok:
            return "failed", f"GetIconInfo failed (GetLastError={ctypes.GetLastError()})"
        if ii.fIcon != 0:
            return "failed", f"Expected cursor (fIcon=0), got icon (fIcon={ii.fIcon})"

        hbm = ii.hbmColor or ii.hbmMask
        if not hbm:
            return "failed", "GetIconInfo returned neither hbmColor nor hbmMask"
        bm = _WinBITMAP()
        got = gdi32.GetObjectW(hbm, ctypes.sizeof(bm), ctypes.byref(bm))
        if got <= 0 or bm.bmWidth <= 0 or bm.bmHeight <= 0:
            return "failed", "GetObjectW failed to inspect loaded cursor bitmap dimensions"

        bw = int(bm.bmWidth)
        bh = int(bm.bmHeight if ii.hbmColor else bm.bmHeight // 2)
        hx = int(ii.xHotspot)
        hy = int(ii.yHotspot)

        if not (0 <= hx < bw and 0 <= hy < bh):
            return "failed", f"In-memory hotspot ({hx},{hy}) out of loaded bitmap bounds ({bw}x{bh})"

        if hotspots_map:
            # Windows LoadCursorFromFileW may select a DPI-matched tier (e.g. 48px on 150% DPI)
            # and scale it to the loaded bitmap size (e.g. 32px), introducing at most <= 1px
            # double-rounding vs direct 256->bw scaling. Verify BOTH exact/scaled tier consistency
            # AND <= 1.0px proximity to the master hotspot!
            direct_ok = (bw in hotspots_map and (hx, hy) == hotspots_map[bw])
            tier_scaled_ok = False
            if 256 in hotspots_map:
                hx256, hy256 = hotspots_map[256]
                master_x = hx256 * bw / 256.0
                master_y = hy256 * bh / 256.0
                if abs(hx - master_x) <= 1.0 and abs(hy - master_y) <= 1.0:
                    for t_sz, (tx, ty) in hotspots_map.items():
                        sx_f = tx * bw / float(t_sz)
                        sy_f = ty * bh / float(t_sz)
                        if hx in (int(sx_f), int(round(sx_f))) and hy in (int(sy_f), int(round(sy_f))):
                            tier_scaled_ok = True
                            break
            if not (direct_ok or tier_scaled_ok):
                exp = hotspots_map.get(bw) or hotspots_map.get(256)
                return "failed", f"In-memory hotspot ({hx},{hy}) != expected {bw}px hotspot {exp}"

        return "passed", f"LoadCursorFromFileW + GetIconInfo OK ({bw}x{bh}, hotspot=({hx},{hy}))"
    finally:
        if ii.hbmMask:
            gdi32.DeleteObject(ii.hbmMask)
        if ii.hbmColor:
            gdi32.DeleteObject(ii.hbmColor)
        user32.DestroyCursor(h)


def _check_dist_freshness(project_dir: Path, win_folders: List[str], mac_capes: List[str]) -> Dict[str, Any]:
    """
    P0-4: Verify whether every packaged folder / .cape in `dist/` matches the project's
    current sprite & configuration revision (explicitly flags stale packages after rework!).
    """
    if not (project_dir / "project.json").is_file() and not (project_dir / "project.json.bak").is_file():
        return {"status": "skipped", "stale_packages": [], "reasons": []}

    m = ProjectManifest.load(project_dir)
    live_revs = {
        "static": m.compute_static_revision(project_dir),
        "animated": m.compute_animated_revision(project_dir),
        "pointer_only": m.compute_pointer_only_revision(),
    }

    stale_packages: List[str] = []
    reasons: List[str] = []
    gates = {mode: m.is_gate_valid(f"{mode}_approved", project_dir) for mode in ("static", "animated")}
    for missing in sorted(set(m.package_artifact_revisions) - set(win_folders) - set(mac_capes)):
        stale_packages.append(missing)
        reasons.append(f"{missing}: recorded export is missing")

    def _infer_mode(name: str) -> str:
        low = name.lower()
        if "pointeronly" in low:
            return "pointer_only"
        if "_static_" in low:
            return "static"
        return "animated"

    for artifact_name in list(win_folders) + list(mac_capes):
        meta = m.package_artifact_revisions.get(artifact_name)
        mode = str(meta.get("mode")) if isinstance(meta, dict) and meta.get("mode") else _infer_mode(artifact_name)
        expected_rev = live_revs.get(mode, "")

        if mode in ("static", "animated") and f"package_{mode}" in m.stale_artifacts:
            stale_packages.append(artifact_name)
            reasons.append(f"{artifact_name}: stale ({m.stale_artifacts[f'package_{mode}']})")
            continue
        if mode in gates and not gates[mode]:
            stale_packages.append(artifact_name)
            reasons.append(f"{artifact_name}: missing or stale {mode}_approved gate")
            continue
        if not isinstance(meta, dict) or not meta.get("revision") or meta.get("revision") != expected_rev:
            stale_packages.append(artifact_name)
            reasons.append(f"{artifact_name}: stale (built revision does not match current project revision for mode='{mode}')")

    return {
        "status": "stale" if stale_packages else "passed",
        "stale_packages": stale_packages,
        "reasons": reasons,
        "stale_artifacts_flags": dict(m.stale_artifacts),
    }


def _check_windows_bundle(folder: Path, names: set[str]) -> Optional[str]:
    """Compare every shared file with its local counterpart without extracting the ZIP."""
    try:
        with zipfile.ZipFile(folder.parent / f"{folder.name}.zip") as archive:
            expected = {f"{folder.name}/{name}" for name in names}
            if len(archive.infolist()) != len(expected) or set(archive.namelist()) != expected:
                return "ZIP member inventory mismatch"
            for name in names:
                fp = folder / name
                member = archive.getinfo(f"{folder.name}/{name}")
                if member.file_size != fp.stat().st_size or archive.read(member) != fp.read_bytes():
                    return f"ZIP contents differ from {name}"
    except (OSError, RuntimeError, zipfile.BadZipFile, zlib.error, EOFError) as exc:
        return f"ZIP invalid or missing: {exc}"
    return None


def verify_project_exports(project_dir: Path) -> Dict[str, Any]:
    """
    Run strict 3-tier + freshness verification across all generated Windows (.ani / Install.inf)
    and macOS (.cape) artifacts inside `project_dir/dist/`.
    """
    dist_dir = project_dir / "dist"
    win_root = dist_dir / "windows"
    mac_root = dist_dir / "macos"

    tier1 = {"status": "passed", "windows_presets": [], "macos_capes": [], "errors": []}
    tier2 = {
        "status": "passed",
        "ani_checked": 0,
        "ani_passed": 0,
        "total_frames_checked": 0,
        "total_tiers_checked": 0,
        "total_png_chunks_verified": 0,
        "cape_checked": 0,
        "cape_passed": 0,
        "errors": [],
    }
    tier3 = {
        "status": "skipped" if sys.platform != "win32" else "passed",
        "platform": sys.platform,
        "ani_checked": 0,
        "ani_passed": 0,
        "hotspots_verified": 0,
        "errors": [],
    }

    if not dist_dir.exists():
        msg = "dist/ directory does not exist (run package first)"
        tier1["status"] = "failed"
        tier1["errors"].append(msg)
        tier2["status"] = "skipped"
        tier3["status"] = "skipped"
        freshness = {"status": "skipped", "stale_packages": [], "reasons": []}
        return {"overall_passed": False, "generation": tier1, "structure": tier2, "os_runtime": tier3, "freshness": freshness}

    win_folder_names: List[str] = []
    mac_cape_names: List[str] = []
    names = {st["file"] for st in load_default_states()}
    if (project_dir / "project.json").exists() or (project_dir / "project.json.bak").exists():
        manifest = ProjectManifest.load(project_dir)
        for rel in manifest.package_output_hashes:
            path = project_dir / rel
            if not path.resolve().is_relative_to(dist_dir.resolve()) or not manifest.output_matches(project_dir, path):
                tier1["status"] = "failed"
                tier1["errors"].append(f"Missing or changed output: {rel}")

    if win_root.exists():
        for sub in sorted(win_root.iterdir()):
            if not sub.is_dir():
                continue
            win_folder_names.append(sub.name)
            anis = sorted(sub.glob("*.ani"))
            inf = sub / "Install.inf"
            has_inf = inf.is_file() and inf.stat().st_size > 0
            tier1["windows_presets"].append({"folder": sub.name, "ani_count": len(anis), "has_inf": has_inf})
            if {p.name for p in anis} != names or not has_inf:
                tier1["status"] = "failed"
                tier1["errors"].append(f"{sub.name}: expected 17 named .ani files and nonempty Install.inf")
            else:
                error = _check_windows_bundle(sub, names | {"Install.inf"})
                if error:
                    tier2["status"] = "failed"
                    tier2["errors"].append(f"{sub.name}: {error}")

            for ani_p in anis:
                if ani_p.stat().st_size == 0:
                    tier1["status"] = "failed"
                    tier1["errors"].append(f"Empty file: {ani_p.name}")
                    continue
                tier2["ani_checked"] += 1
                ok, info = verify_ani_structure(ani_p)
                if ok:
                    tier2["ani_passed"] += 1
                    tier2["total_frames_checked"] += int(info.get("frames_checked", 0))
                    tier2["total_tiers_checked"] += int(info.get("tiers_checked", 0))
                    tier2["total_png_chunks_verified"] += int(info.get("png_chunks_verified", 0))
                else:
                    tier2["status"] = "failed"
                    tier2["errors"].append(f"{sub.name}/{ani_p.name}: {info.get('error')}")

                if ok and sys.platform == "win32":
                    tier3["ani_checked"] += 1
                    st3, msg3 = verify_ani_windows_runtime(ani_p)
                    if st3 == "passed":
                        tier3["ani_passed"] += 1
                        tier3["hotspots_verified"] += 1
                    else:
                        tier3["status"] = "failed"
                        tier3["errors"].append(f"{sub.name}/{ani_p.name}: {msg3}")

    if mac_root.exists():
        for cp in sorted(mac_root.glob("*.cape")):
            mac_cape_names.append(cp.name)
            sz = cp.stat().st_size
            tier1["macos_capes"].append({"file": cp.name, "bytes": sz})
            if sz == 0:
                tier1["status"] = "failed"
                tier1["errors"].append(f"Empty .cape: {cp.name}")
                continue
            tier2["cape_checked"] += 1
            ok, info = verify_cape_structure(cp)
            if ok:
                tier2["cape_passed"] += 1
                tier2["total_png_chunks_verified"] += int(info.get("png_chunks_verified", 0))
            else:
                tier2["status"] = "failed"
                tier2["errors"].append(f"{cp.name}: {info.get('error')}")

    if not tier1["windows_presets"] and not tier1["macos_capes"]:
        tier1["status"] = "failed"
        tier1["errors"].append("No Windows or macOS packages found in dist/")

    if not tier3["ani_checked"]:
        tier3["status"] = "skipped"
    freshness = _check_dist_freshness(project_dir, win_folder_names, mac_cape_names)

    overall = (
        tier1["status"] == "passed"
        and tier2["status"] == "passed"
        and tier3["status"] in ("passed", "skipped")
        and freshness["status"] in ("passed", "skipped")
    )
    return {
        "overall_passed": overall,
        "generation": tier1,
        "structure": tier2,
        "os_runtime": tier3,
        "freshness": freshness,
    }
