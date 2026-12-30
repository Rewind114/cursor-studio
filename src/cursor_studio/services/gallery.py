"""Frame-accurate offline playback without a video codec or network access."""
from io import BytesIO
from pathlib import Path
import tempfile
import zipfile

from PIL import Image
from cursor_studio.core.layout_engine import get_ratio_preset, pointer_width
from cursor_studio.core.pointer_engine import POINTER_HOTSPOTS_256, pointer_moves
from cursor_studio.core.preview_builder import write_interactive_preview_html
from cursor_studio.schema import ProjectManifest, load_default_states


def save_track(directory, key, kind, frames):
    # A strip supports deterministic seeking and speeds even from file://.
    folder = directory / "previews" / "tracks"
    folder.mkdir(parents=True, exist_ok=True)
    side = 192
    image = Image.new("RGBA", (side, side*len(frames)))
    for i, frame in enumerate(frames):
        image.paste(frame.resize((side, side), Image.Resampling.LANCZOS), (0, side*i))
    image.save(folder / f"{key}-{kind}.png", "PNG", compress_level=1)


def track_length(folder, states, base):
    steps = base
    for state in states:
        path = folder / "previews/tracks" / (state["key"] + "-combo.png")
        if path.is_file() and path.resolve().is_relative_to(folder.resolve()):
            with Image.open(path) as strip:
                steps = max(steps, strip.height // strip.width)
    return steps


def export_gallery(svc, name):
    """Regenerate trusted HTML, bundle only the current states' display assets."""
    with svc._project_lock(name):
        folder = svc.project_dir(name)
        m = ProjectManifest.load(folder)
        if not m.is_gate_valid("static_approved", folder):
            raise ValueError("Review static artwork before sharing.")
        animated = m.is_gate_valid("animated_approved", folder) and m.animation_outputs_match(folder)
        preset = get_ratio_preset("C")
        files = []
        spots = {}
        canonical = load_default_states()
        if [(s["key"],s["id"]) for s in m.states] != [(s["key"],s["id"]) for s in canonical]:
            raise ValueError("Unexpected state list")
        for st in m.states:
            key = st["key"]
            width = pointer_width(preset,st.get("layout"))
            spots[key] = tuple(round(p*width/1024) for p in POINTER_HOTSPOTS_256[key])
            files.extend([f"previews/css64/{key}.png", f"previews/pointer/{key}-64.png",
                          f"previews/pointer/{key}.png", f"previews/static_composed/{key}.png",
                          f"stickers_static/{st['id']:02d}_{key}.png"])
            if animated:
                for kind in ["combo","character"]+(["pointer"] if pointer_moves(st) else []):
                    files.append(f"previews/tracks/{key}-{kind}.png")
        result = BytesIO()
        with tempfile.TemporaryDirectory() as temp, zipfile.ZipFile(result,"w",zipfile.ZIP_DEFLATED) as archive:
            path = Path(temp)/"index.html"
            write_interactive_preview_html(path,m.display_title,m.states,spots,animated,m.palette.get("accent"),track_length(folder, m.states, m.n_frames) if animated else m.n_frames,m.fps)
            archive.write(path,"index.html")
            for rel in files:
                file = folder/rel
                if not file.resolve().is_relative_to(folder.resolve()) or not file.is_file():
                    raise ValueError("Rebuild previews before sharing.")
                # Strip image metadata. Never package local source paths or HTML files.
                with Image.open(file) as im:
                    im.load()
                    clean = im.convert("RGBA")
                    clean.info.clear()
                    image = BytesIO()
                    clean.save(image,"PNG",compress_level=2)
                archive.writestr(rel,image.getvalue())
        return result.getvalue()
