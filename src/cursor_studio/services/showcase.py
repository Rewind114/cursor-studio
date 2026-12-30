"""Read-only local editions. The original downloads and editable art are separate."""
import base64
import hashlib
import json
import re
import secrets
import shutil
from io import BytesIO
from pathlib import Path

from PIL import Image

from cursor_studio.core.chroma_extractor import extract_single_sprite
from cursor_studio.core.layout_engine import checked_layout, compose_cursor_frame
from cursor_studio.core.palette import hex_to_rgba
from cursor_studio.paths import get_portable_app_dir, is_frozen_portable
from cursor_studio.schema import ProjectManifest, load_default_states
from . import library


PACKS = {"windows": "windows.zip", "macos": "macos.cape"}
STATES = {s["key"]: s for s in load_default_states()}


def _roots(svc):
    # Prefer a local edition with the same ID. A partial local catalog must
    # not hide other themes shipped with an upgrade.
    yield svc.projects_root / ".showcase"
    if is_frozen_portable():
        yield get_portable_app_dir() / "showcase"


def clone_art(source, slug, dest, name, *, prepare=None):
    """Stream locally curated pose strips without increasing browser upload limits."""
    folder = source.project_dir(slug)
    def populate(project, draft):
        for state in draft.states:
            key = state["key"]
            rel = f"raw/poses_{key}.png"
            if not (folder / rel).exists() and state.get("motion_mode") != "poses":
                continue
            strip = _asset(folder, rel)
            if strip.stat().st_size > 16 * 1024**2:
                raise ValueError("Oversized pose strip")
            with Image.open(strip) as image:
                if (image.format != "PNG" or image.height != 512 or image.width % 512
                        or not 2 <= image.width // 512 <= 12):
                    raise ValueError("Invalid pose strip")
                image.load()
            shutil.copyfile(strip, project / rel)
        if prepare:
            prepare(project, draft)
    payload = library.backup(source, slug, include_poses=False)
    return library.restore(dest, name, payload, prepare=populate)


def _edition(svc, slug):
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,47}", slug):
        raise ValueError("Invalid edition")
    for root in _roots(svc):
        path = root / slug
        if path.is_dir() and path.resolve() == path:
            return path
    raise FileNotFoundError("No such edition")


def _asset(folder, filename):
    path = folder / filename
    if path.resolve() != path or not path.is_file():
        raise FileNotFoundError("Missing edition file")
    return path


def _index(folder):
    return json.loads(_asset(folder, "edition.json").read_text(encoding="utf8"))


def catalog(svc):
    slugs = {entry.name for root in _roots(svc) if root.is_dir() and root.resolve() == root
             for entry in root.iterdir() if entry.is_dir()}
    items = []
    for slug in sorted(slugs):
        try:
            folder = _edition(svc, slug)
            info = _index(folder)
            platforms = [key for key, file in PACKS.items() if key in info["packages"]
                         and _asset(folder, file).stat().st_size == info["packages"][key]["size"]]
            if not platforms:
                continue
            for state in STATES:
                _asset(folder, f"cards/{state}.png")
            item = {"id": slug, "title": info["title"], "platforms": platforms}
            if all((folder / "motion" / (key + ".gif")).is_file() for key in STATES):
                item["animated"] = True
            items.append(item)
        except (OSError, ValueError, TypeError, KeyError):
            continue
    return items


def asset(svc, slug, key):
    folder = _edition(svc, slug)
    if key in STATES:
        return _asset(folder, f"cards/{key}.png").read_bytes(), None
    if key.startswith("play") and key[4:] in STATES:
        return _asset(folder, "motion/" + key[4:] + ".gif").read_bytes(), None
    if key not in PACKS:
        raise ValueError("Unknown edition file")
    record = _index(folder)["packages"].get(key)
    if not record:
        raise FileNotFoundError("Platform not available")
    data = _asset(folder, PACKS[key]).read_bytes()
    if hashlib.sha256(data).hexdigest() != record["sha256"]:
        raise ValueError("Edition integrity check failed")
    return data, slug + "_Animated_C" + Path(PACKS[key]).suffix


def customize(svc, slug, body, upload, *, save):
    folder = _edition(svc, slug)
    key = body.get("state")
    if not isinstance(key, str) or key not in STATES:
        raise ValueError("Unknown cursor")
    source = type(svc)(folder.parent)
    m = ProjectManifest.load(_asset(folder, "project.json").parent)
    if m.project_name != slug:
        raise ValueError("Edition mismatch")
    state = next(s for s in m.states if s["key"] == key)
    layout = checked_layout({**(state.get("layout") or {}), **checked_layout(body.get("layout", {}))})
    if upload:
        svc._check_import(upload, "single_sprite", m, key)
        sprite = extract_single_sprite(upload, outline_rgb=hex_to_rgba(m.palette["outline"])[:3])
    else:
        with Image.open(_asset(folder, f"stickers_static/{STATES[key]['id']:02d}_{key}.png")) as im:
            sprite = im.convert("RGBA")
    if not save:
        pointer, hotspot = svc._render_project_pointer(m, key, out_size=256)
        frame, _ = compose_cursor_frame(pointer, hotspot, sprite, layout=layout, preset_letter="C")
        buf = BytesIO()
        frame.save(buf, "PNG")
        return {"image": base64.b64encode(buf.getvalue()).decode("ascii")}

    fallback = False

    def prepare(project, draft):
        nonlocal fallback
        draft.record_event("showcase_copy", key)
        draft.display_title = str(body.get("title") or m.display_title).strip()[:128]
        target = next(s for s in draft.states if s["key"] == key)
        target["layout"] = layout
        if upload:
            sprite.save(svc._sticker_path(project, target), "PNG")
            draft.eye_overrides.pop(key, None)
            for kind in ("blink", "bframe", "poses"):
                (project / "raw" / f"{kind}_{key}.png").unlink(missing_ok=True)
            target.update(motion_mode="performance", use_bframe=False)
        # Never leave a new portable draft dependent on missing model weights.
        if is_frozen_portable():
            from cursor_studio.core import rife
            poses = [s for s in draft.states if s.get("motion_mode") == "poses"
                     and s.get("pose_engine", "").startswith("rife")]
            if poses and rife.status() != "ready":
                for st in poses:
                    st["pose_engine"] = "standard"
                fallback = True
        # Reuse all 17 sprites. The regular workflow still requires each human approval.
        pair = Image.new("RGBA", (1120, 560))
        for k, x in (("Normal", 20), ("Busy", 580)):
            with Image.open(svc._sticker_path(project, STATES[k])) as img:
                pair.alpha_composite(img.convert("RGBA"), (x, 24))
        draft.style_anchor = "pilot/style_anchor.png"
        pair.save(project / draft.style_anchor)
        draft.quick_options = {"mode": "animated", "presets": ["C"],
                               "platforms": ["windows", "macos"], "include_pointer_only": True}

    result = clone_art(source, slug, svc, slug + "_" + secrets.token_hex(4), prepare=prepare)
    if fallback:
        result["standard_interpolation"] = True
    return result

