"""
Preview poster, exact-duration GIF (with transparent background option),
dark QA sheet, and standalone interactive preview.html builders.
"""

from __future__ import annotations

from html import escape
import json
from pathlib import Path
from typing import Dict, List, Tuple
import numpy as np
from PIL import Image, ImageDraw, ImageFont


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "msyhbd.ttc", "msyh.ttc", "simhei.ttf", "arial.ttf",
        "/System/Library/Fonts/PingFang.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ]
    for fp in candidates:
        try:
            return ImageFont.truetype(fp, size)
        except Exception:
            continue
    return ImageFont.load_default()


def _preview_title(text: str, font: ImageFont.FreeTypeFont | ImageFont.ImageFont) -> str:
    """The built-in bitmap font in Pillow 10.0 only accepts Latin-1."""
    try:
        font.getbbox(text)
    except UnicodeEncodeError:
        return text.replace("—", "-").encode("latin-1", "replace").decode("latin-1")
    return text


def _label_field(font: ImageFont.FreeTypeFont | ImageFont.ImageFont) -> str:
    try:
        # Prefer the English state name when the font only renders a missing glyph.
        return "cn" if bytes(font.getmask("字")) != bytes(font.getmask("\uffff")) else "key"
    except UnicodeEncodeError:
        return "key"


def compute_gif_frame_durations_ms(n_frames: int, fps: int) -> List[int]:
    """
    Distribute GIF centisecond delays (10ms resolution) via Bresenham error accumulation
    so the exact loop duration matches `round(n_frames * 100 / fps) * 10` ms with zero drift.
    Example: 24 frames @ 12 FPS -> 16x80ms + 8x90ms = 2000ms exact (instead of 24x80=1920ms).
    """
    n = max(1, int(n_frames))
    f = max(1, int(fps))
    total_cs = max(n, int(round(n * 100.0 / f)))
    durations_ms: List[int] = []
    acc = 0
    for i in range(n):
        nxt = int(round((i + 1) * total_cs / n))
        cs = max(2, nxt - acc)
        acc = nxt
        durations_ms.append(cs * 10)
    return durations_ms


def _rgba_to_transparent_gif_frame(im: Image.Image) -> Image.Image:
    """Quantize RGBA frame to 255 colors + reserved transparency index 255 (clean disposal=2)."""
    rgba = im.convert("RGBA")
    arr = np.array(rgba)
    alpha = arr[:, :, 3]
    # Quantize RGB portion using adaptive 255-color palette (indices 0..254)
    rgb = Image.fromarray(arr[:, :, :3])
    pal_im = rgb.quantize(colors=255, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    idx_arr = np.array(pal_im, dtype=np.uint8)
    idx_arr[alpha < 96] = 255

    palette = pal_im.getpalette() or [0] * 768
    if len(palette) < 768:
        palette = palette + [0] * (768 - len(palette))
    palette[255 * 3 : 255 * 3 + 3] = [0, 0, 0]

    out = Image.frombytes("P", (idx_arr.shape[1], idx_arr.shape[0]), idx_arr.tobytes())
    out.putpalette(palette)
    return out


def save_animated_gif(
    frames: List[Image.Image],
    out_path: Path,
    size: int = 180,
    fps: int = 12,
    bg=(251, 248, 241, 255),
    transparent: bool = False,
) -> Path:
    """
    Save an animated GIF with exact centisecond-distributed loop duration
    and optional transparent background (`transparent=True`, `disposal=2`).
    """
    durations = compute_gif_frame_durations_ms(len(frames), fps)
    gif_frames = []
    for fr in frames:
        im = fr.resize((size, size), Image.Resampling.LANCZOS)
        if transparent:
            gif_frames.append(_rgba_to_transparent_gif_frame(im))
        else:
            tile = Image.new("RGBA", (size, size), bg)
            tile.alpha_composite(im, (0, 0))
            gif_frames.append(tile.convert("P", palette=Image.Palette.ADAPTIVE, colors=255))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    save_kwargs = dict(
        save_all=True,
        append_images=gif_frames[1:],
        duration=durations,
        loop=0,
        optimize=False,
    )
    if transparent:
        save_kwargs["transparency"] = 255
        save_kwargs["disposal"] = 2
    gif_frames[0].save(out_path, **save_kwargs)
    return out_path


def render_dark_cutout_qa(sprites: Dict[str, Image.Image], states: List[Dict[str, object]], out_path: Path) -> Path:
    cols, rows = 6, 3
    cell = 220
    canvas = Image.new("RGBA", (cols * cell, rows * cell), (30, 33, 46, 255))
    for i, st in enumerate(states):
        key = str(st["key"])
        if key not in sprites:
            continue
        r, c = divmod(i, cols)
        im = sprites[key].resize((cell - 16, cell - 16), Image.Resampling.LANCZOS)
        canvas.alpha_composite(im, (c * cell + 8, r * cell + 8))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(out_path, "PNG")
    return out_path


def render_pilot_preview(
    pilot_composed: List[Tuple[str, Image.Image]],
    title: str,
    out_path: Path,
) -> Path:
    n = max(1, len(pilot_composed))
    w = max(760, n * 340 + 60)
    h = 560
    canvas = Image.new("RGBA", (w, h), (251, 248, 241, 255))
    draw = ImageDraw.Draw(canvas)
    ft = _load_font(28)
    fl = _load_font(18)

    heading = _preview_title(f"{title} — Style Pilot Preview (Gate 2)", ft)
    for fsz in (28, 24, 21, 18, 16):
        cand_ft = _load_font(fsz)
        hb = draw.textbbox((0, 0), heading, font=cand_ft)
        if (hb[2] - hb[0]) <= (w - 56):
            ft = cand_ft
            break
    draw.text((28, 18), heading, fill=(29, 32, 56, 255), font=ft)
    draw.rectangle([0, 410, w, h], fill=(28, 31, 42, 255))
    draw.text((28, 300), "Light Desktop 64px / 48px:", fill=(29, 32, 56, 255), font=fl)
    draw.text((28, 424), "Dark Desktop 64px / 48px:", fill=(236, 239, 246, 255), font=fl)

    step = (w - 60) // n
    for idx, (label, img) in enumerate(pilot_composed):
        cx = 30 + idx * step + step // 2
        big = img.resize((210, 210), Image.Resampling.LANCZOS)
        canvas.alpha_composite(big, (cx - 105, 64))
        draw.text((cx - 48, 276), _preview_title(label, fl), fill=(29, 32, 56, 255), font=fl)

        im64 = img.resize((64, 64), Image.Resampling.LANCZOS)
        im48 = img.resize((48, 48), Image.Resampling.LANCZOS)
        canvas.alpha_composite(im64, (cx - 62, 330))
        canvas.alpha_composite(im48, (cx + 16, 344))
        canvas.alpha_composite(im64, (cx - 62, 460))
        canvas.alpha_composite(im48, (cx + 16, 474))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(out_path, "PNG")
    return out_path


def render_static_grid(
    composed_map: Dict[str, Image.Image],
    states: List[Dict[str, object]],
    title: str,
    out_path: Path,
) -> Path:
    W, H = 1440, 860
    bg = Image.new("RGBA", (W, H), (251, 248, 241, 255))
    draw = ImageDraw.Draw(bg)
    ft = _load_font(44)
    fl = _load_font(22)

    title = _preview_title(title, ft)
    label_field = _label_field(fl)
    tb = draw.textbbox((0, 0), title, font=ft)
    draw.text(((W - (tb[2] - tb[0])) // 2, 24), title, fill=(29, 32, 56, 255), font=ft)

    cols, rows = 6, 3
    mx, ty = 48, 108
    cw = (W - 2 * mx) // cols
    ch = (H - ty - 24) // rows
    for idx, st in enumerate(states):
        key = str(st["key"])
        if key not in composed_map:
            continue
        r, c = divmod(idx, cols)
        cx = mx + c * cw + cw // 2
        im = composed_map[key].resize((176, 176), Image.Resampling.LANCZOS)
        bg.alpha_composite(im, (cx - 88, ty + r * ch + 4))
        lbl = str(st[label_field])
        lb = draw.textbbox((0, 0), lbl, font=fl)
        draw.text((cx - (lb[2] - lb[0]) // 2, ty + r * ch + 186), lbl, fill=(29, 32, 56, 255), font=fl)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    bg.convert("RGB").save(out_path, "PNG")
    return out_path


def render_real_size_qa(composed_map: Dict[str, Image.Image], states: List[Dict[str, object]], out_path: Path) -> Path:
    W, H = 1400, 380
    img = Image.new("RGBA", (W, H), (245, 245, 247, 255))
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, H // 2, W, H], fill=(28, 31, 42, 255))
    fl = _load_font(16)
    draw.text((18, 10), _preview_title("Light Desktop — 64px / 48px", fl), fill=(35, 38, 52, 255), font=fl)
    draw.text((18, H // 2 + 10), _preview_title("Dark Desktop — 64px / 48px", fl), fill=(235, 238, 245, 255), font=fl)

    step = (W - 36) // max(1, len(states))
    for i, st in enumerate(states):
        key = str(st["key"])
        if key not in composed_map:
            continue
        x = 18 + i * step + (step - 64) // 2
        im64 = composed_map[key].resize((64, 64), Image.Resampling.LANCZOS)
        im48 = composed_map[key].resize((48, 48), Image.Resampling.LANCZOS)
        img.alpha_composite(im64, (x, 40))
        img.alpha_composite(im48, (x + 8, 118))
        img.alpha_composite(im64, (x, H // 2 + 40))
        img.alpha_composite(im48, (x + 8, H // 2 + 118))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(out_path, "PNG")
    return out_path


def render_animated_grid_gif(
    anim_map: Dict[str, List[Image.Image]],
    states: List[Dict[str, object]],
    title: str,
    out_gif: Path,
    fps: int = 12,
    qa_frame_dir: Path | None = None,
) -> Path:
    GW, GH = 1080, 660
    ft = _load_font(32)
    fl = _load_font(17)
    title = _preview_title(title, ft)
    label_field = _label_field(fl)
    n_frames = min(len(v) for v in anim_map.values()) if anim_map else 1
    durations = compute_gif_frame_durations_ms(n_frames, fps)

    gif_frames = []
    for fi in range(n_frames):
        canvas = Image.new("RGBA", (GW, GH), (251, 248, 241, 255))
        draw = ImageDraw.Draw(canvas)
        tb = draw.textbbox((0, 0), title, font=ft)
        draw.text(((GW - (tb[2] - tb[0])) // 2, 16), title, fill=(29, 32, 56, 255), font=ft)
        cols, rows = 6, 3
        mx, ty = 24, 72
        cw = (GW - 2 * mx) // cols
        ch = (GH - ty - 14) // rows
        for idx, st in enumerate(states):
            key = str(st["key"])
            if key not in anim_map:
                continue
            r, c = divmod(idx, cols)
            cx = mx + c * cw + cw // 2
            im = anim_map[key][fi].resize((140, 140), Image.Resampling.LANCZOS)
            canvas.alpha_composite(im, (cx - 70, ty + r * ch + 4))
            lbl = str(st[label_field])
            lb = draw.textbbox((0, 0), lbl, font=fl)
            draw.text((cx - (lb[2] - lb[0]) // 2, ty + r * ch + 148), lbl, fill=(29, 32, 56, 255), font=fl)
        if qa_frame_dir and fi in (0, int(round(n_frames * 0.72))):
            qa_frame_dir.mkdir(parents=True, exist_ok=True)
            canvas.convert("RGB").save(qa_frame_dir / f"animated_grid_frame{fi:02d}.png", "PNG")
        gif_frames.append(canvas.convert("P", palette=Image.Palette.ADAPTIVE, colors=255))

    out_gif.parent.mkdir(parents=True, exist_ok=True)
    gif_frames[0].save(out_gif, save_all=True, append_images=gif_frames[1:], duration=durations, loop=0, optimize=False)
    return out_gif


def write_interactive_preview_html(
    out_path: Path,
    title: str,
    states: List[Dict[str, object]],
    hotspots_64: Dict[str, Tuple[int, int]],
    has_animated: bool,
) -> Path:
    items = []
    for st in states:
        key = str(st["key"])
        hx, hy = hotspots_64.get(key, (4, 4))
        items.append({
            "id": st["id"],
            "key": key,
            "reg": st["win_reg"],
            "cn": st["cn"],
            "en": st["en"],
            "motion": st.get("motion_preset", ""),
            "particle": st.get("particle", ""),
            "hs": [hx, hy],
        })
    items_json = json.dumps(items, ensure_ascii=False)
    title = escape(title)
    default_mode = "animated" if has_animated else "static"
    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{title} — Cursor Studio Preview</title>
  <style>
    :root {{ --bg:#fbf8f1; --card:#fffdf8; --border:#e8dcc2; --fg:#1d2038; --muted:#6b6a7a; --accent:#dfb24e; }}
    body.dark {{ --bg:#171a26; --card:#222638; --border:#363d58; --fg:#f5f2e8; --muted:#a6aac0; --accent:#e8be5c; }}
    * {{ box-sizing: border-box; }}
    body {{ margin:0; font-family: system-ui, "Microsoft YaHei", sans-serif; background:var(--bg); color:var(--fg); transition:.2s; }}
    header {{ text-align:center; padding:28px 16px 14px; }}
    .toolbar {{ display:flex; justify-content:center; gap:10px; flex-wrap:wrap; margin-top:12px; }}
    button {{ border:2px solid var(--border); background:var(--card); color:var(--fg); padding:7px 14px; border-radius:999px; font-weight:700; cursor:pointer; }}
    button.active {{ background:var(--accent); border-color:var(--accent); color:#1d2038; }}
    .grid {{ display:grid; grid-template-columns:repeat(6, minmax(0,1fr)); gap:14px; max-width:1340px; margin:16px auto 40px; padding:0 18px; }}
    @media (max-width:1100px) {{ .grid {{ grid-template-columns:repeat(4, minmax(0,1fr)); }} }}
    @media (max-width:720px) {{ .grid {{ grid-template-columns:repeat(2, minmax(0,1fr)); }} }}
    .card {{ background:var(--card); border:1.5px solid var(--border); border-radius:16px; padding:12px; text-align:center; }}
    .card:hover {{ border-color:var(--accent); transform:translateY(-3px); transition:.15s; }}
    .card img {{ width:136px; height:136px; object-fit:contain; pointer-events:none; }}
    .cn {{ font-weight:800; font-size:15px; margin-top:4px; }}
    .meta {{ font-size:11.5px; color:var(--muted); margin-top:2px; }}
  </style>
</head>
<body>
  <header>
    <h1 style="margin:0">{title}</h1>
    <p style="margin:6px 0 0;color:var(--muted);font-size:14px">悬停卡片即可在浏览器中实机体验该指针与点击热点</p>
    <div class="toolbar">
      <button id="btn-ani" onclick="setMode('animated')">动态预览</button>
      <button id="btn-sta" onclick="setMode('static')">静态预览</button>
      <button id="btn-thm" onclick="toggleDark()">切换深色桌面</button>
    </div>
  </header>
  <main class="grid" id="grid"></main>
  <script>
    const ITEMS = {items_json};
    let mode = "{default_mode}";
    function render() {{
      document.getElementById("btn-ani").classList.toggle("active", mode==="animated");
      document.getElementById("btn-sta").classList.toggle("active", mode==="static");
      const g = document.getElementById("grid");
      g.innerHTML = "";
      ITEMS.forEach(it => {{
        const c = document.createElement("div");
        c.className = "card";
        c.style.cursor = `url('previews/css64/${{it.key}}.png') ${{it.hs[0]}} ${{it.hs[1]}}, auto`;
        const src = mode==="animated" ? `previews/gifs/${{it.key}}.gif` : `previews/static_composed/${{it.key}}.png`;
        c.innerHTML = `<img src="${{src}}" onerror="this.src='previews/static_composed/${{it.key}}.png'" alt="${{it.cn}}"/><div class="cn">#${{String(it.id).padStart(2,'0')}} ${{it.cn}}</div><div class="meta">${{it.reg}} · ${{it.en}}</div>`;
        g.appendChild(c);
      }});
    }}
    function setMode(m) {{ mode = m; render(); }}
    function toggleDark() {{ document.body.classList.toggle("dark"); }}
    render();
  </script>
</body>
</html>
"""
    out_path.write_text(html, encoding="utf-8")
    return out_path
