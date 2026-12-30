"""Curate an existing archived Animated C edition for a local projects folder."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import tempfile

from PIL import Image

from cursor_studio.schema import ProjectManifest, sha256_file, sha256_dict
from cursor_studio.services import library
from cursor_studio.services.showcase import PACKS, STATES, clone_art
from cursor_studio.services.studio_service import StudioService


def add(source, projects, slug):
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,47}", slug):
        raise ValueError("Use a short lowercase ID")
    source = source.resolve()
    root = projects.resolve() / ".showcase"
    if root.resolve() != root or (root / slug).exists():
        raise ValueError("Choose an unused local edition ID")
    root.mkdir(parents=True, exist_ok=True)
    m = ProjectManifest.load(source)
    if m.stage != "packaged" or m.stale_artifacts or not m.is_gate_valid("pilot_approved", source):
        raise ValueError("Expected a complete packaged edition")
    # Historical releases retain their original renderer revisions. Never grant
    # their approvals to an editable project or regenerate files on their behalf.
    for kind in ("static", "animated"):
        gate = kind + "_approved"
        rev = m.artifact_versions.get(kind + "_built")
        if not rev or not m.gate_approvals.get(gate) or m.gate_versions.get(gate) != rev:
            raise ValueError("Missing archive approval")
    # The archived pre-layout format bound approvals to all 17 sprite bytes.
    legacy = sha256_dict({
        "stickers": {k: sha256_file(source / "stickers_static" / f"{s['id']:02d}_{k}.png")
                     for k, s in STATES.items()},
        "pointer_style": m.pointer_style, "motif": m.motif, "palette": m.palette,
    })
    if not m.is_gate_valid("static_approved", source):
        if (m.pointer_config or any(s.get("layout") for s in m.states)
                or legacy != m.gate_versions["static_approved"]):
            raise ValueError("Artwork has changed since approval")
    elif not m.is_gate_valid("animated_approved", source):
        raise ValueError("Animation needs renewed approval")
    packages = {}
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        temp = Path(tmp)
        # The archived folder may have a different name than its original ID.
        backup_root = temp / "inputs"
        art = backup_root / slug
        art.mkdir(parents=True)
        for item in library._images() | {"project.json"}:
            rel = m.source_image if item == "reference.png" else item
            src = source / rel
            if src.is_file():
                if not src.resolve().is_relative_to(source) or Path(rel).is_absolute() or ".." in Path(rel).parts:
                    raise ValueError("Unsafe artwork path")
                (art / rel).parent.mkdir(exist_ok=True, parents=True)
                shutil.copyfile(src, art / rel)
        clone_art(StudioService(backup_root), slug, StudioService(temp), slug)
        out = temp / slug
        (out / "cards").mkdir()
        (out / "motion").mkdir()
        for key, state in STATES.items():
            file = f"{state['id']:02d}_{key}.png"
            if (source / "stickers_static" / file).resolve() != source / "stickers_static" / file:
                raise ValueError("External sprite")
            preview = source / "previews" / "static_composed" / (key + ".png")
            if preview.resolve() != preview:
                raise ValueError("External preview")
            shutil.copyfile(preview, out / "cards" / (key + ".png"))
            animation = source / "previews" / "gifs" / (key + ".gif")
            if animation.resolve() != animation:
                raise ValueError("External animation")
            with Image.open(animation) as gif:
                if gif.format != "GIF" or gif.n_frames < 2 or gif.info.get("loop") != 0:
                    raise ValueError("Expected looping cursor animation")
            shutil.copyfile(animation, out / "motion" / animation.name)
        for platform, file in PACKS.items():
            suffix = Path(file).suffix
            src = source / "dist" / platform / (m.ascii_name + "_Animated_C" + suffix)
            if not src.exists():
                continue
            if src.resolve() != src or not src.is_relative_to(source / "dist" / platform):
                raise ValueError("Unsafe package path")
            ref = m.package_artifact_revisions.get(src.stem if platform == "windows" else src.name, {})
            if ref.get("revision") != m.gate_versions["animated_approved"] or ref.get("mode") != "animated":
                raise ValueError("Package does not match the approved animation")
            shutil.copyfile(src, out / file)
            data = (out / file).read_bytes()
            digest = hashlib.sha256(data).hexdigest()
            if digest != m.package_output_hashes.get(src.relative_to(source).as_posix()):
                raise ValueError("Archived package checksum mismatch")
            packages[platform] = {"size": len(data), "sha256": digest}
        if not packages:
            raise ValueError("Missing approved Animated C packages")
        (out / "edition.json").write_text(json.dumps({"title": m.display_title, "packages": packages},
                                                     ensure_ascii=False, indent=2), encoding="utf8")
        out.rename(root / slug)
    print(slug, m.display_title, list(packages))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("projects", type=Path)
    parser.add_argument("slug")
    args = parser.parse_args()
    add(args.source, args.projects, args.slug)

