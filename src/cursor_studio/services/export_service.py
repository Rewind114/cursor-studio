"""
Export inspection, verified 17-state sticker ZIP builder, freshness enforcement,
and one-click Complete Windows Cursor Theme Pack ZIP builder.

Extracted from StudioService (RC6 Sec. 3.3, 6, 13.1) to keep export integrity,
gate enforcement, and bundle construction modular and strictly auditable.
"""

from __future__ import annotations

import hashlib
import io
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from PIL import Image, ImageDraw

from cursor_studio.core.win_packager import build_complete_windows_theme_pack_files
from cursor_studio.schema import ProjectManifest, StageTransitionError


def _validate_sticker_file_integrity(fp: Path, expected_fmt: str) -> Optional[str]:
    """Verify a sticker file is readable, matches expected PNG/GIF format, and fully decodes."""
    if not fp.is_file() or fp.stat().st_size <= 0:
        return "missing or empty file"
    try:
        with Image.open(fp) as im:
            fmt = (im.format or "").upper()
            if fmt != expected_fmt:
                return f"unexpected format '{fmt or 'unknown'}' (expected {expected_fmt})"
            im.load()
            w, h = im.size
            if w <= 0 or h <= 0:
                return f"invalid dimensions {w}x{h}"
            if expected_fmt == "GIF" and getattr(im, "n_frames", 1) < 1:
                return "GIF contains zero frames"
    except Exception as exc:
        return f"corrupted or undecodable {expected_fmt}: {exc}"
    return None


def inspect_sticker_pack(
    pdir: Path,
    m: ProjectManifest,
    kind: str,
    valid_gates: Optional[Dict[str, bool]] = None,
) -> Dict[str, Any]:
    """
    Strictly inspect the exact 17 manifest sticker files for completeness, format integrity,
    revision freshness, and formal human-gate approval. Never scans arbitrary directory globs.
    """
    kind_norm = str(kind).lower()
    if kind_norm not in ("static", "animated"):
        raise ValueError(f"Unsupported sticker pack kind: {kind}")

    sub_name = "stickers_static" if kind_norm == "static" else "stickers_animated"
    ext = "png" if kind_norm == "static" else "gif"
    expected_fmt = "PNG" if kind_norm == "static" else "GIF"
    gate_key = "static_approved" if kind_norm == "static" else "animated_approved"
    folder = pdir / sub_name

    expected_pairs = [(st, folder / f"{st['id']:02d}_{st['key']}.{ext}") for st in m.states]
    present_files: List[Path] = []
    missing_states: List[str] = []
    corrupted_states: List[str] = []
    corrupt_details: Dict[str, str] = {}

    for st, fp in expected_pairs:
        key = str(st["key"])
        if not (fp.is_file() and fp.stat().st_size > 0):
            missing_states.append(key)
            continue
        err = _validate_sticker_file_integrity(fp, expected_fmt)
        if not err and kind_norm == "animated" and key in m.animated_gif_hashes and not m.gif_matches(key, fp):
            err = "GIF differs from the saved build"
        if err is not None:
            corrupted_states.append(key)
            corrupt_details[key] = err
        else:
            present_files.append(fp)

    live_rev = m.compute_static_revision(pdir) if kind_norm == "static" else m.compute_animated_revision(pdir)
    built_key = "static_built" if kind_norm == "static" else "animated_built"
    built_rev = m.artifact_versions.get(built_key, "")
    stale_reason = m.stale_artifacts.get(kind_norm, "")

    if valid_gates is not None:
        gate_approved = bool(valid_gates.get(gate_key, False))
    else:
        gate_approved = m.is_gate_valid(gate_key, pdir)

    draft_ready = False
    if len(present_files) == 0 and not corrupted_states:
        status, ready, reason = "missing", False, f"no {kind_norm} stickers found"
    elif corrupted_states:
        sample = ", ".join(corrupted_states[:5]) + (f" (+{len(corrupted_states) - 5} more)" if len(corrupted_states) > 5 else "")
        status, ready = "corrupted", False
        reason = f"corrupted {kind_norm} sticker file(s): {sample} (rebuild required)"
    elif missing_states:
        sample = ", ".join(missing_states[:5]) + (f" (+{len(missing_states) - 5} more)" if len(missing_states) > 5 else "")
        status, ready = "incomplete", False
        reason = f"incomplete {kind_norm} stickers ({len(present_files)}/{len(m.states)}; missing {sample})"
    elif kind_norm == "animated" and any(st["key"] not in m.animated_gif_hashes for st in m.states):
        status, ready = "stale", False
        reason = "Rebuild animation once to verify GIFs created by an earlier version."
    elif stale_reason or not live_rev or built_rev != live_rev:
        status, ready = "stale", False
        reason = stale_reason or f"{kind_norm} stickers do not match current project revision (rebuild required)"
    elif not gate_approved:
        status, ready, draft_ready = "unapproved", False, True
        gate_label = "Gate 3 (static_approved)" if kind_norm == "static" else "Gate 4 (animated_approved)"
        reason = f"{kind_norm} stickers are built but awaiting human confirmation at {gate_label}"
    else:
        status, ready, draft_ready, reason = "ready", True, True, ""

    return {
        "kind": kind_norm,
        "sub_name": sub_name,
        "files": present_files,
        "count": len(present_files),
        "expected": len(m.states),
        "missing_states": missing_states,
        "corrupted_states": corrupted_states,
        "corrupt_details": corrupt_details,
        "gate_approved": gate_approved,
        "ready": ready,
        "draft_ready": draft_ready,
        "status": status,
        "reason": reason,
    }


def build_stickers_zip_bytes(
    pdir: Path,
    m: ProjectManifest,
    kind: str = "static",
    allow_draft: bool = False,
) -> Tuple[str, bytes]:
    """
    Build a verified 17-state sticker ZIP in memory using ONLY the exact manifest-listed files.
    - Blocks missing, incomplete, corrupted, or stale packs.
    - Enforces formal human approval gate unless explicit `allow_draft=True` is requested
      (in which case output is clearly named `*_DRAFT_unapproved.zip` with a notice file).
    """
    info = inspect_sticker_pack(pdir, m, kind)
    if info["status"] == "missing":
        raise FileNotFoundError(f"No {info['kind']} sticker files found in {info['sub_name']}/.")
    if info["status"] == "unapproved":
        if not allow_draft:
            raise StageTransitionError(
                f"Cannot export formal {info['kind']} sticker pack before approval: {info['reason']}. "
                f"Approve the review gate first (or request an unapproved preview draft explicitly)."
            )
    elif info["status"] != "ready":
        raise StageTransitionError(
            f"Cannot export {info['status']} {info['kind']} sticker pack: {info['reason']}"
        )

    is_draft = info["status"] == "unapproved"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for st, fp in zip(m.states, info["files"]):
            payload = fp.read_bytes()
            if info["kind"] == "animated" and hashlib.sha256(payload).hexdigest() != m.animated_gif_hashes.get(st["key"]):
                raise StageTransitionError(f"GIF changed during export: {fp.name}. Rebuild animation.")
            zf.writestr(f"{info['sub_name']}/{fp.name}", payload)
        if is_draft:
            notice = (
                f"UNAPPROVED PREVIEW DRAFT / 未确认草稿\n"
                f"Project: {m.display_title} ({m.project_name})\n"
                f"Kind: {info['kind']} stickers\n"
                f"Reason: {info['reason']}\n"
                f"Approve the review gate in Cursor Studio to export the formal release sticker pack.\n"
            )
            zf.writestr("DRAFT_NOTICE.txt", notice.encode("utf-8"))

    suffix = "_DRAFT_unapproved.zip" if is_draft else ".zip"
    return f"{m.ascii_name}_{info['sub_name']}{suffix}", buf.getvalue()


def _infer_artifact_mode(name: str, meta: Any) -> str:
    if isinstance(meta, dict) and meta.get("mode"):
        return str(meta["mode"])
    low = name.lower()
    if "pointeronly" in low:
        return "pointer_only"
    if "_static_" in low or low.endswith("_static"):
        return "static"
    return "animated"


def build_exports_manifest(
    pdir: Path,
    m: ProjectManifest,
    valid_gates: Dict[str, bool],
) -> Dict[str, Any]:
    """Audit completeness, integrity, approval, and freshness of EVERY exportable artifact."""
    win_root = pdir / "dist" / "windows"
    mac_root = pdir / "dist" / "macos"
    live_revs = {
        "static": m.compute_static_revision(pdir),
        "animated": m.compute_animated_revision(pdir),
        "pointer_only": m.compute_pointer_only_revision(),
    }
    expected_anis = {str(st["file"]) for st in m.states}
    stale_exports: List[Dict[str, str]] = []

    win_zips: List[Dict[str, Any]] = []
    fresh_win_modes: set[str] = set()
    fresh_pack_schemes: List[Dict[str, str]] = []

    if win_root.is_dir():
        for fp in sorted(win_root.glob("*.zip")):
            if not fp.is_file():
                continue
            slug = fp.stem
            meta = m.package_artifact_revisions.get(slug)
            mode = _infer_artifact_mode(slug, meta)
            folder = win_root / slug
            folder_anis = {p.name for p in folder.glob("*.ani") if p.stat().st_size > 0} if folder.is_dir() else set()
            inf_p = folder / "Install.inf"
            folder_ok = folder.is_dir() and folder_anis == expected_anis and inf_p.is_file() and inf_p.stat().st_size > 0
            hashes_ok = (
                fp.stat().st_size > 0
                and m.output_matches(pdir, fp)
                and folder_ok
                and all(m.output_matches(pdir, folder / fn) for fn in expected_anis)
                and m.output_matches(pdir, inf_p)
            )
            stale_flag = m.stale_artifacts.get(f"package_{mode}", "") if mode in ("static", "animated") else ""
            gate_ok = True if mode == "pointer_only" else bool(valid_gates.get(f"{mode}_approved", False))
            rev_ok = isinstance(meta, dict) and bool(live_revs.get(mode)) and meta.get("revision") == live_revs.get(mode)

            if not hashes_ok:
                status, fresh, reason = "incomplete", False, "incomplete or modified cursor package (repackage required)"
            elif stale_flag or not gate_ok or not rev_ok:
                status, fresh = "stale", False
                reason = stale_flag or (
                    f"missing or stale {mode}_approved gate"
                    if not gate_ok
                    else f"package revision outdated for mode='{mode}'"
                )
            else:
                status, fresh, reason = "ready", True, ""
                if mode in ("static", "animated"):
                    fresh_win_modes.add(mode)
                fresh_pack_schemes.append({"slug": slug, "mode": mode, "name": fp.name})

            item = {
                "name": fp.name,
                "rel": fp.relative_to(pdir).as_posix(),
                "bytes": fp.stat().st_size,
                "mode": mode,
                "fresh": fresh,
                "status": status,
                "reason": reason,
            }
            win_zips.append(item)
            if not fresh:
                stale_exports.append({"name": fp.name, "kind": "windows_zip", "status": status, "reason": reason})

    win_installers: List[Dict[str, Any]] = []
    if win_root.is_dir():
        for fp in sorted(win_root.iterdir()):
            if not (fp.is_file() and fp.suffix.lower() in (".ps1", ".bat")):
                continue
            stem_low = fp.stem.lower()
            if stem_low.endswith("_static"):
                inst_mode = "static"
            elif stem_low.endswith("_animated"):
                inst_mode = "animated"
            else:
                ps1_ref = win_root / f"{fp.stem}.ps1"
                ps1_txt = ps1_ref.read_text(encoding="utf-8-sig", errors="ignore") if ps1_ref.is_file() else ""
                if "_Static_" in ps1_txt and "_Animated_" not in ps1_txt:
                    inst_mode = "static"
                elif "_Animated_" in ps1_txt and "_Static_" not in ps1_txt:
                    inst_mode = "animated"
                else:
                    inst_mode = "any"

            hashes_ok = fp.stat().st_size > 0 and m.output_matches(pdir, fp)
            mode_ready = bool(fresh_win_modes) if inst_mode == "any" else (inst_mode in fresh_win_modes)
            if not hashes_ok:
                status, fresh, reason = "incomplete", False, "installer script missing signature or modified (repackage required)"
            elif not mode_ready:
                status, fresh, reason = "stale", False, f"no fresh {inst_mode} Windows preset available for this installer"
            else:
                status, fresh, reason = "ready", True, ""

            item = {
                "name": fp.name,
                "rel": fp.relative_to(pdir).as_posix(),
                "bytes": fp.stat().st_size,
                "mode": inst_mode,
                "fresh": fresh,
                "status": status,
                "reason": reason,
            }
            win_installers.append(item)
            if not fresh:
                stale_exports.append({"name": fp.name, "kind": "windows_installer", "status": status, "reason": reason})

    mac_capes: List[Dict[str, Any]] = []
    if mac_root.is_dir():
        for fp in sorted(mac_root.glob("*.cape")):
            if not fp.is_file():
                continue
            meta = m.package_artifact_revisions.get(fp.name)
            mode = _infer_artifact_mode(fp.name, meta)
            hashes_ok = fp.stat().st_size > 0 and m.output_matches(pdir, fp)
            stale_flag = m.stale_artifacts.get(f"package_{mode}", "") if mode in ("static", "animated") else ""
            gate_ok = bool(valid_gates.get(f"{mode}_approved", False))
            rev_ok = isinstance(meta, dict) and bool(live_revs.get(mode)) and meta.get("revision") == live_revs.get(mode)

            if not hashes_ok:
                status, fresh, reason = "incomplete", False, "incomplete or modified .cape file (repackage required)"
            elif stale_flag or not gate_ok or not rev_ok:
                status, fresh = "stale", False
                reason = stale_flag or (
                    f"missing or stale {mode}_approved gate"
                    if not gate_ok
                    else f"package revision outdated for mode='{mode}'"
                )
            else:
                status, fresh, reason = "ready", True, ""

            item = {
                "name": fp.name,
                "rel": fp.relative_to(pdir).as_posix(),
                "bytes": fp.stat().st_size,
                "mode": mode,
                "fresh": fresh,
                "status": status,
                "reason": reason,
            }
            mac_capes.append(item)
            if not fresh:
                stale_exports.append({"name": fp.name, "kind": "macos_cape", "status": status, "reason": reason})

    st_static = inspect_sticker_pack(pdir, m, "static", valid_gates=valid_gates)
    st_anim = inspect_sticker_pack(pdir, m, "animated", valid_gates=valid_gates)
    if st_static["status"] in ("stale", "incomplete", "corrupted"):
        stale_exports.append({"name": "stickers_static.zip", "kind": "stickers_static", "status": st_static["status"], "reason": st_static["reason"]})
    if st_anim["status"] in ("stale", "incomplete", "corrupted"):
        stale_exports.append({"name": "stickers_animated.zip", "kind": "stickers_animated", "status": st_anim["status"], "reason": st_anim["reason"]})

    return {
        "dist_rel": f"{m.project_name}/dist",
        "static_stickers_rel": f"{m.project_name}/stickers_static",
        "animated_stickers_rel": f"{m.project_name}/stickers_animated",
        "windows_zips": win_zips,
        "windows_installers": win_installers,
        "windows_theme_pack_ready": bool(fresh_pack_schemes),
        "windows_theme_pack_schemes": fresh_pack_schemes,
        "macos_capes": mac_capes,
        "static_stickers_count": st_static["count"],
        "animated_stickers_count": st_anim["count"],
        "static_stickers_ready": st_static["ready"],
        "static_stickers_draft_ready": st_static["draft_ready"],
        "static_stickers_status": st_static["status"],
        "static_stickers_reason": st_static["reason"],
        "animated_stickers_ready": st_anim["ready"],
        "animated_stickers_draft_ready": st_anim["draft_ready"],
        "animated_stickers_status": st_anim["status"],
        "animated_stickers_reason": st_anim["reason"],
        "stale_exports": stale_exports,
    }


def check_dist_file_downloadable(pdir: Path, m: ProjectManifest, rel_posix: str) -> None:
    """Refuse downloading stale, incomplete, or unrecorded dist/ cursor exports via Web /files/."""
    valid_gates = {g: m.is_gate_valid(g, pdir) for g in ("planned", "pilot_approved", "static_approved", "animated_approved")}
    exp = build_exports_manifest(pdir, m, valid_gates)

    norm = rel_posix.lstrip("/")
    for bucket in (exp["windows_zips"], exp["windows_installers"], exp["macos_capes"]):
        for item in bucket:
            if item["rel"] == norm:
                if not item["fresh"]:
                    raise StageTransitionError(f"Cannot download {item['status']} export '{item['name']}': {item['reason']}")
                return

    parts = Path(norm).parts
    if len(parts) >= 4 and parts[0] == "dist" and parts[1] == "windows":
        slug = parts[2]
        match = next((z for z in exp["windows_zips"] if Path(z["name"]).stem == slug), None)
        if match is None or not match["fresh"]:
            reason = match["reason"] if match else "unrecorded or incomplete preset folder"
            raise StageTransitionError(f"Cannot download stale or incomplete export '{norm}': {reason}")
        target = pdir / norm
        if not m.output_matches(pdir, target):
            raise StageTransitionError(f"Cannot download modified or incomplete export '{norm}': repackage required.")
        return

    raise StageTransitionError(f"Cannot download unrecorded or incomplete dist file '{norm}'.")


def _build_pack_preview_png_bytes(pdir: Path, m: ProjectManifest) -> bytes:
    """Return a clean PNG preview image for the root of the downloadable Windows theme pack."""
    grid_p = pdir / "previews" / "static_grid.png"
    if grid_p.is_file() and "static" not in m.stale_artifacts and m.artifact_versions.get("static_built") == m.compute_static_revision(pdir):
        try:
            with Image.open(grid_p) as im:
                im.load()
                return grid_p.read_bytes()
        except Exception:
            pass

    # Clean fallback card if only PointerOnly or preview missing
    canvas = Image.new("RGBA", (640, 240), (24, 28, 42, 255))
    draw = ImageDraw.Draw(canvas)
    draw.rounded_rectangle([16, 16, 624, 224], radius=18, outline=(124, 92, 255, 255), width=3)
    draw.text((40, 64), f"{m.ascii_name} — Windows Cursor Theme Pack", fill=(242, 245, 255, 255))
    draw.text((40, 114), "Generated by Cursor Studio (Extract ZIP & double-click Install.bat)", fill=(180, 192, 220, 255))
    buf = io.BytesIO()
    canvas.save(buf, "PNG")
    return buf.getvalue()


def build_windows_theme_pack_zip(pdir: Path, m: ProjectManifest) -> Tuple[str, bytes, Dict[str, Any]]:
    """
    Build the one-click Complete Windows Cursor Theme Pack ZIP (Sec. 6):
        <ascii_name>_Cursor_Pack/
        ├── Install.bat
        ├── Restore.bat
        ├── README.txt
        ├── Preview.png
        ├── SHA256SUMS
        ├── scripts/
        │   └── installer.ps1
        └── cursors/
            ├── Animated_C/
            ├── Static_C/
            └── PointerOnly/  (only fresh, approved, hash-verified schemes!)
    """
    valid_gates = {g: m.is_gate_valid(g, pdir) for g in ("planned", "pilot_approved", "static_approved", "animated_approved")}
    exp = build_exports_manifest(pdir, m, valid_gates)
    win_root = pdir / "dist" / "windows"

    fresh_zips = [z for z in exp["windows_zips"] if z["fresh"]]
    if not fresh_zips:
        stale_note = f" ({len(exp['stale_exports'])} stale/incomplete item(s) excluded)" if exp["stale_exports"] else ""
        raise StageTransitionError(
            f"No fresh, approved Windows cursor packages available to bundle{stale_note}. "
            f"Approve the active gate and run Windows packaging first."
        )

    # Order schemes cleanly: Animated (A..E), Static (A..E), PointerOnly
    def _sort_key(z: Dict[str, Any]) -> Tuple[int, str]:
        mode = z["mode"]
        rank = 0 if mode == "animated" else (1 if mode == "static" else 2)
        return (rank, z["name"])

    fresh_zips.sort(key=_sort_key)

    schemes_meta: List[Dict[str, Any]] = []
    preferred_default_found = False

    for z in fresh_zips:
        slug = Path(z["name"]).stem
        src_dir = win_root / slug
        mode = str(z["mode"])
        if mode == "pointer_only":
            short_folder = "PointerOnly"
            sc_id = "PointerOnly"
            label = "PointerOnly — 纯指针版 / Pointer-Only (No Mascot)"
            scheme_name = f"{m.ascii_name} PointerOnly"
            is_def = False
        else:
            letter = slug.rsplit("_", 1)[-1].upper()
            mode_tag = "Animated" if mode == "animated" else "Static"
            cn_tag = "动态" if mode == "animated" else "静态"
            short_folder = f"{mode_tag}_{letter}"
            sc_id = f"{mode_tag}_{letter}"
            label = f"{mode_tag} {letter} ({cn_tag} {letter} 档)"
            scheme_name = f"{m.ascii_name} {mode_tag} {letter}"
            is_def = (mode == "animated" and letter == "C")
            if is_def:
                preferred_default_found = True

        schemes_meta.append({
            "id": sc_id,
            "mode": mode,
            "folder_name": short_folder,
            "install_subdir": short_folder,
            "label": label,
            "scheme_name": scheme_name,
            "source_dir": src_dir,
            "is_default": is_def,
        })

    if not preferred_default_found and schemes_meta:
        # Fallback default: Static C if present, else first scheme
        static_c = next((s for s in schemes_meta if s["id"] == "Static_C"), None)
        if static_c is not None:
            static_c["is_default"] = True
        else:
            schemes_meta[0]["is_default"] = True

    launcher_files = build_complete_windows_theme_pack_files(
        display_title=m.display_title,
        ascii_name=m.ascii_name,
        schemes=schemes_meta,
        states=m.states,
    )
    preview_bytes = _build_pack_preview_png_bytes(pdir, m)

    root_dir = f"{m.ascii_name}_Cursor_Pack"
    entries: List[Tuple[str, bytes]] = []

    for rel_name in ("Install.bat", "Restore.bat", "README.txt", "scripts/installer.ps1"):
        entries.append((rel_name, launcher_files[rel_name]))
    entries.append(("Preview.png", preview_bytes))

    for sc in schemes_meta:
        src_dir = Path(sc["source_dir"])
        folder_name = str(sc["folder_name"])
        for st in m.states:
            fname = str(st["file"])
            entries.append((f"cursors/{folder_name}/{fname}", (src_dir / fname).read_bytes()))
        inf_p = src_dir / "Install.inf"
        if inf_p.is_file():
            entries.append((f"cursors/{folder_name}/Install.inf", inf_p.read_bytes()))

    checksum_lines = [
        f"{hashlib.sha256(data).hexdigest()}  {rel}"
        for rel, data in sorted(entries, key=lambda kv: kv[0])
    ]
    sha256sums_bytes = ("\n".join(checksum_lines) + "\n").encode("utf-8")

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=5) as zf:
        for rel, data in entries:
            zf.writestr(f"{root_dir}/{rel}", data)
        zf.writestr(f"{root_dir}/SHA256SUMS", sha256sums_bytes)

    zip_bytes = buf.getvalue()
    filename = f"{root_dir}.zip"
    summary = {
        "filename": filename,
        "root_dir": root_dir,
        "bytes": len(zip_bytes),
        "schemes": [{"id": s["id"], "mode": s["mode"], "folder": s["folder_name"], "label": s["label"]} for s in schemes_meta],
        "entry_count": len(entries) + 1,
    }
    return filename, zip_bytes, summary
