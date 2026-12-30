"""
Preview poster, exact-duration GIF (with transparent background option),
dark QA sheet, and standalone interactive preview.html builders.
"""

from __future__ import annotations

from html import escape
import re
from cursor_studio.core.layout_engine import pointer_only_hotspot
from cursor_studio.core.pointer_engine import POINTER_HOTSPOTS_256, pointer_moves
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
    n_frames = max(len(v) for v in anim_map.values()) if anim_map else 1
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
            im = anim_map[key][fi % len(anim_map[key])].resize((140, 140), Image.Resampling.LANCZOS)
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
    accent: str = "#6655DB",
    n_frames: int = 24,
    fps: int = 20,
) -> Path:
    items = []
    for st in states:
        key = str(st["key"])
        hx, hy = hotspots_64.get(key, (4, 4))
        items.append({
            "id": st["id"],
            "key": key,
            "moving": pointer_moves(st),
            "ph": [round(z/4) for z in pointer_only_hotspot(POINTER_HOTSPOTS_256.get(key, (16,16)), key)],
            "cn": st["cn"],
            "en": st["en"],
            "motion": st.get("motion_preset", ""),
            "particle": st.get("particle", ""),
            "hs": [hx, hy],
        })
    items_json = json.dumps(items, ensure_ascii=False).replace("<", "\\u003c")
    accent = accent if re.fullmatch(r"#[0-9a-fA-F]{6}", str(accent)) else "#6655DB"
    html = f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(title)} · Cursor Studio</title>
<style>:root{{--theme:{accent}}}
""" + """
*{box-sizing:border-box}
body{--page:#f3f4fa;--ink:#232541;--card:white;--line:#dadeec;margin:0 auto;max-width:1320px;
background:var(--page);color:var(--ink);font:15px system-ui,sans-serif;padding:24px}
body.dark{--page:#141521;--ink:#f8f8ff;--card:#232536;--line:#393c54}
header,.controls,.focus{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap}
header{margin-bottom:18px} h1{font-size:clamp(22px,3vw,36px);margin:6px 0;overflow-wrap:anywhere}
small{letter-spacing:.18em;font-weight:bold} button,.focus{color:inherit;background:var(--card);border:1px solid var(--line);border-radius:16px}
button{font:inherit;cursor:pointer;padding:9px 14px;font-weight:600;color:var(--ink)}
button:hover,button[aria-pressed=true]{box-shadow:inset 0 0 0 2px var(--theme)}
button:focus-visible{outline:3px solid var(--theme)}button:disabled{opacity:.4;cursor:default}
.focus{justify-content:center;gap:5%;position:relative;overflow:hidden;padding:12px 20px;background:
radial-gradient(circle at top left,color-mix(in srgb,var(--theme) 23%,transparent),transparent 48%),var(--card)}
.focus:before,.focus:after{position:absolute;content:'✦ · ✧';color:var(--theme);font-size:32px;pointer-events:none}
.focus:before{top:8px;left:16px}.focus:after{bottom:8px;right:16px}
#hero{width:min(245px,54vw);height:auto;z-index:1}
h2{margin:.3em 0;font-size:26px}.caption{min-width:245px;z-index:1}.caption p{opacity:.75}
#grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(153px,1fr));gap:10px;margin:16px 0}
#grid button{display:grid;justify-items:center;align-content:center;gap:4px;padding:12px 3px}
#grid img{width:100%;max-width:120px;pointer-events:none}#grid span{font-size:14px}
@media(max-width:640px){body{padding:12px}#grid{grid-template-columns:repeat(3,minmax(0,1fr));gap:6px}
.controls{gap:5px}button{font-size:13px;padding:8px 10px}#grid span{font-size:12px}
.caption{text-align:center;margin-bottom:12px}.caption .controls{justify-content:center}.focus:after{display:none}}
#grid img,#hero{aspect-ratio:1;object-fit:cover;object-position:50% 0%;overflow:hidden}
#hero{width:var(--actual,min(245px,54vw))}
#grid img{width:var(--actual,100%);max-width:100%}
#transport{justify-content:center;margin-block:12px;gap:8px}
#transport select{background:var(--card);color:inherit;border:1px solid var(--line);border-radius:10px;padding:8px}
body.check .focus,body.check #grid button{background:repeating-conic-gradient(#d2d8e9 0 25%,#f4f6ff 0 50%) 50%/24px 24px;color:#232541}
body.desk .focus,body.desk #grid button{background:linear-gradient(125deg,#244a60,#504a85 44%,#95285e);color:white}
@media(prefers-reduced-motion:reduce){*{transition:none!important}}
</style></head><body>
<header><div><small>CURSOR STUDIO</small><h1>""" + escape(title) + """</h1></div>
<div class="controls">
<button id="animated">动态</button><button id="static">静态</button>
<button id="pointer">纯指针</button><button id="character">纯角色</button><button id="combo">组合</button><button id="theme">深色背景</button>
</div></header>
<section class="focus">
<img id="hero" alt=""><div class="caption"><small id="index"></small><h2 id="name"></h2>
<p id="hint">卡片展示动态效果，悬停试用静态指针。点击卡片放大。</p>
<div class="controls"><button id="prev" aria-label="上一项">←</button>
<button id="play">自动轮播</button><button id="next" aria-label="下一项">→</button></div>
</div></section>
<div class="controls" id="transport">
<button id="pause">暂停</button><button id="back">−1</button><input type="range" aria-label="帧" min="0" value="0" id="seek"><button id="step">+1</button><output id="frame"></output>
<select id="speed" aria-label="速度"><option value=".5">0.5×</option><option selected value="1">1×</option><option value="1.5">1.5×</option><option value="2">2×</option></select>
<select id="size" aria-label="尺寸"><option value="">放大</option><option>32px</option><option>48px</option><option>64px</option><option>80px</option><option>96px</option><option>128px</option><option>256px</option></select>
<select id="bg" aria-label="背景"><option value="">默认背景</option><option value="check">透明棋盘</option><option value="desk">模拟桌面</option></select>
</div><main id="grid"></main>
<script>
const items = """ + items_json + """;
const available = """ + json.dumps(has_animated) + """;
const el = id => document.getElementById(id);
const total=""" + str(int(n_frames)) + """,fps=""" + str(int(fps)) + """;
let animated=available, kind="combo", index=0, timer=null, frame=0;
let paused=matchMedia("(prefers-reduced-motion: reduce)").matches;
const zh=navigator.language.toLowerCase().startsWith("zh");
const text=(cn,en)=>zh?cn:en;
if(!zh){
  document.documentElement.lang="en";
  for(const [id,t] of Object.entries({animated:"Motion",static:"Still",pointer:"Pointer",character:"Character",combo:"Both",theme:"Dark",play:"Slideshow",hint:"Hover to try a static cursor. Animation plays on the cards. Select one to enlarge."})) el(id).textContent=t;
  for (const [id,t] of Object.entries({prev:"Previous",next:"Next",seek:"Frame",speed:"Speed",size:"Size",bg:"Background"}))
    el(id).setAttribute("aria-label",t);
  el("size").options[0].textContent="Enlarge";
  ["Default","Checkerboard","Desktop"].forEach((t,i)=>el("bg").options[i].textContent=t);
}
const cards=items.map((item,i)=>{
  const button=document.createElement("button"), img=new Image(), label=document.createElement("span");
  img.alt=""; label.textContent=text(item.cn,item.en);
  button.append(img,label); button.onclick=()=>{stop();select(i)};
  el("grid").append(button);
  return button;
});
function select(i){
  index=(i+items.length)%items.length;
  const item=items[index],card=cards[index];
  el("hero").src=card.firstChild.src;
  el("hero").style.cursor=card.style.cursor;
  el("name").textContent=text(item.cn,item.en);
  el("index").textContent=String(index+1).padStart(2,"0")+" / "+items.length;
  cards.forEach((b,j)=>b.setAttribute("aria-pressed",j===index));
}
function render(){
  items.forEach((item,i)=>{
    const key=encodeURIComponent(item.key), path="previews/pointer/"+key;
    const pointer=kind==="pointer";
    const hs=pointer?item.ph:item.hs;
    const css=pointer?path+"-64.png":"previews/css64/"+key+".png";
    cards[i].style.cursor='url("'+css+'") '+hs.join(" ")+',auto';
    if(kind==="character") cards[i].style.cursor="pointer";
    const file=pointer?path+".png":kind==="combo"?"previews/static_composed/"+key+".png":
      "stickers_static/"+String(item.id).padStart(2,"0")+"_"+key+".png";
    cards[i].firstChild.src=animated&&(!pointer||item.moving)?"previews/tracks/"+key+"-"+kind+".png":file;
  });
  el("hint").textContent = kind==="character"
    ? text("点击下方卡片放大角色。","Select a card to enlarge the character.")
    : text(animated?"卡片展示动态效果，悬停试用静态指针。":"悬停试用静态指针，点击卡片放大。",
           animated?"The cards animate. Hover to try the static cursor.":"Hover for a static cursor. Select a card to enlarge.");
  el("animated").setAttribute("aria-pressed",animated);
  el("static").setAttribute("aria-pressed",!animated);
  for(const id of ["pointer","character","combo"])el(id).setAttribute("aria-pressed",kind===id);
  for(const id of ["seek","pause","speed","step","back"])el(id).disabled=!animated;
  seek(frame);
  select(index);
}
function stop(){clearInterval(timer);timer=null;el("play").textContent=text("自动轮播","Slideshow")}
el("prev").onclick=()=>{stop();select(index-1)};
el("next").onclick=()=>{stop();select(index+1)};
el("play").onclick=()=>{
  if(timer)return stop();
  timer=setInterval(()=>select(index+1),3000);el("play").textContent=text("暂停轮播","Stop slideshow");
};
el("animated").disabled=!available;
el("animated").onclick=()=>{animated=true;render()};
el("static").onclick=()=>{animated=false;render()};
for(const id of ["pointer","character","combo"])el(id).onclick=()=>{kind=kind===id?"combo":id;render()};
el("theme").onclick=()=>{
  el("bg").value="";el("bg").onchange();
  el("theme").textContent=document.body.classList.toggle("dark")?text("浅色背景","Light"):text("深色背景","Dark");
};
el("bg").onchange=()=>{for(const t of ["desk","check"])document.body.classList.toggle(t,el("bg").value===t)};
el("size").onchange=()=>document.body.style.setProperty("--actual",el("size").value);
el("seek").max=total-1;
function seek(value){
  frame=(value+total)%total;
  el("seek").value=frame;
  el("frame").textContent=animated?(frame+1)+" / "+total:"";
  el("pause").textContent=paused?text("播放","Play"):text("暂停","Pause");
  function position(img){
    const count=Math.round(img.naturalHeight/img.naturalWidth)||total;
    img.style.objectPosition="50% "+(100*(frame%count)/Math.max(1,count-1))+"%";
  }
  position(el("hero"));
  cards.forEach(b=>position(b.firstChild));
}
el("pause").onclick=()=>{paused=!paused;seek(frame)};
el("step").onclick=()=>{paused=true;seek(frame+1)};
el("back").onclick=()=>{paused=true;seek(frame-1)};
el("seek").oninput=e=>{paused=true;seek(+e.target.value)};
document.onkeydown=e=>{
  if(e.target.matches("button,input,select"))return;
  const id={ArrowLeft:"prev",ArrowRight:"next"," ":"pause",",":"back",".":"step"}[e.key];
  if(id){e.preventDefault();el(id).click()}
};
let last=0;
function tick(now){
  const interval=1000/fps/Number(el("speed").value);
  if(!animated||paused)last=now;
  else if(now-last>=interval){
    seek(frame+1);last=now-(now-last)%interval;
  }
  requestAnimationFrame(tick);
}
requestAnimationFrame(tick);
if(items.length)render();
</script></body></html>
"""
    out_path.write_text(html, encoding="utf-8")
    return out_path
