"""Portable source backups. Never import approvals, executable files or generated HTML."""
from __future__ import annotations

from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import math
import os
import re
import shutil
import subprocess
import sys
import zipfile

from PIL import Image

from cursor_studio.core.layout_engine import checked_layout
from cursor_studio.core.motion import checked_motion, motion_settings
from cursor_studio.schema import ProjectManifest, load_default_states, slugify_name


def _images():
    names = {"reference.png", "pilot/style_anchor.png"}
    for state in load_default_states():
        names.add(f"stickers_static/{state['id']:02d}_{state['key']}.png")
        names.update(f"raw/{kind}_{state['key']}.png" for kind in ("blink", "bframe", "poses"))
    return names


def _directory(svc, name):
    path = svc.project_dir(name)
    if not path.is_dir() or path.resolve().parent != svc.projects_root.resolve():
        raise ValueError("Unknown project")
    return path


def reveal(svc, name):
    folder = str(_directory(svc, name).resolve())
    if sys.platform == "win32":
        os.startfile(folder)
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", folder])


def thumbnail(svc, name):
    folder = _directory(svc, name)
    m = ProjectManifest.load(folder)
    path = folder / "stickers_static/01_Normal.png"
    if not path.is_file():
        path = folder / m.source_image
    if not path.resolve().is_relative_to(folder.resolve()):
        raise ValueError("Invalid image")
    out = BytesIO()
    with Image.open(path) as im:
        im.thumbnail((144,144))
        im.convert("RGBA").save(out, "PNG")
    return out.getvalue()


def backup(svc, name, *, include_poses=True):
    with svc._project_lock(name):
        folder = _directory(svc, name)
        m = ProjectManifest.load(folder)
        data = {k: getattr(m,k) for k in ("display_title","pointer_style","motif","character_notes",
                                         "fps","n_frames","transparent_stickers","eye_overrides","palette")}
        data.update(format=1, quick=bool(m.quick_options), portrait_eyes=m.portrait_eyes, states={
            s["key"]: {"motion": motion_settings(s), "layout": s.get("layout", {}),
                       "pose": s.get("pose_prompt","")} for s in m.states})
        out = BytesIO()
        with zipfile.ZipFile(out,"w",compression=zipfile.ZIP_DEFLATED) as z:
            z.writestr("work.json",json.dumps(data, ensure_ascii=False, allow_nan=False))
            for rel in sorted(_images()):
                if not include_poses and rel.startswith("raw/poses_"):
                    continue
                path = folder / (m.source_image if rel == "reference.png" else rel)
                if not path.resolve().is_relative_to(folder.resolve()):
                    raise ValueError("Invalid image path")
                if rel == "raw/blink_Normal.png" and not m.uses_blink_file("Normal"):
                    continue
                if path.is_file():
                    if rel == "reference.png":
                        with Image.open(path) as im:
                            buf = BytesIO()
                            im.convert("RGBA").save(buf, "PNG")
                            z.writestr(rel,buf.getvalue())
                    else:
                        z.write(path,rel)
            if sum(x.file_size for x in z.infolist()) > 96*1024**2:
                raise ValueError("Backup exceeds the uncompressed size limit")
        if len(out.getbuffer()) > 32*1024**2:
            raise ValueError("Backup exceeds 32 MiB")
        return out.getvalue()


def _restore_options(m, data):
    for state in m.states:
        spec = data["states"][state["key"]]
        state.update(checked_motion(state, spec["motion"]))
        state["layout"] = checked_layout(spec["layout"])
        state["pose_prompt"] = str(spec["pose"])[:4096]
        pair = data["eye_overrides"].get(state["key"])
        if pair:
            if len(pair)!=2 or not all(len(p) in (2,3,4) and all(type(n) in (int,float)
                    and math.isfinite(n) and 0 <= n <= 256 for n in p) for p in pair):
                raise ValueError("Invalid eye marks")
            m.eye_overrides[state["key"]] = pair
    for k, value in data["palette"].items():
        if k == "eye_hint_rgb" and isinstance(value,list) and len(value)==3:
            if all(type(v) is int and 0<=v<=255 for v in value):
                m.palette[k] = value
        elif k in m.palette and re.fullmatch("#[a-fA-F0-9]{6}", str(value)):
            m.palette[k] = value
    if data.get("quick") is True:
        if data.get("portrait_eyes"):
            from cursor_studio.core.portrait import validate_pair
            m.portrait_eyes = validate_pair(data["portrait_eyes"], (512,512))
        m.quick_options = {"mode":"animated", "presets":["C"], "platforms":["windows","macos"],
                           "include_pointer_only":True}


def restore(svc, name, payload, *, prepare=None):
    """Recreate editable art in a new project. Trust only our own canonical file list."""
    key = slugify_name(name)
    if (not name.strip() or re.search(r"[/\\:\x00-\x1f]", name)
            or re.fullmatch(r"(?i:con|prn|aux|nul|com[1-9]|lpt[1-9])", key)
            or len(key)>64 or not 0 < len(payload) <= 32*1024**2):
        raise ValueError("Invalid name or archive size")
    with svc._project_lock(key):
        dest = svc.project_dir(key)
        if dest.exists() or dest.is_symlink():
            raise FileExistsError("Choose a new project name")
        allowed = _images()
        with TemporaryDirectory(dir=svc.projects_root, prefix=".restore-") as tmp:
            work = Path(tmp)
            with zipfile.ZipFile(BytesIO(payload)) as z:
                names = set(z.namelist())
                if not {"reference.png","work.json"} <= names or names - allowed - {"work.json"} or len(names)!=len(z.infolist()):
                    raise ValueError("Unexpected backup contents")
                size = sum(i.file_size for i in z.infolist())
                if size>96*1024**2 or z.getinfo("work.json").file_size>4*1024**2:
                    raise ValueError("Backup too large")
                if shutil.disk_usage(work).free < 2*size+16*1024**2:
                    raise OSError("Insufficient disk space")
                data = json.loads(z.read("work.json"))
                if data.get("format")!=1:
                    raise ValueError("Unknown backup format")
                for rel in sorted(names & allowed):
                    target = work / rel
                    target.parent.mkdir(exist_ok=True)
                    target.write_bytes(z.read(rel))
                    with Image.open(target) as im:
                        if im.format!="PNG" or im.width*im.height>24_000_000:
                            raise ValueError("Invalid backup image")
                        if rel.startswith("raw/poses_") and (
                                im.height != 512 or im.width % 512 or not 2 <= im.width//512 <= 12):
                            raise ValueError("Invalid pose strip")
                        im.load()
                staging = type(svc)(work/"new")
                staging.init_project(key, work/"reference.png", str(data["display_title"])[:128],
                                     data["pointer_style"], data["motif"], provider="manual",
                                     character_notes=str(data["character_notes"])[:8192], fps=data["fps"],
                                     n_frames=data["n_frames"], transparent_stickers=data["transparent_stickers"] is True)
                project = staging.project_dir(key)
                for rel in (names & allowed) - {"reference.png"}:
                    (work/rel).replace(project/rel)
                m = ProjectManifest.load(project)
                m.ascii_name = svc._allocate_unique_ascii_name(key, skip_slug=key)
                _restore_options(m, data)
                if m.portrait_eyes:
                    with Image.open(project / m.source_image) as source:
                        if source.size != (512,512):
                            raise ValueError("Invalid portrait size")
                if "pilot/style_anchor.png" in names:
                    m.style_anchor = "pilot/style_anchor.png"
                if prepare is not None:
                    prepare(project, m)
                m.save(project)
                staging._write_design_plan_md(project,m)
                if dest.exists():
                    raise FileExistsError("Choose a new project name")
                project.rename(dest)
    return {"project_name":key, "stage":"init"}
