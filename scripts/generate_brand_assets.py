"""
Generate original Cursor Studio brand visuals, five distinct demo mascots,
real software-rendered showcase figures, and the Demo Themes archive.

- Zero paid API calls, zero external downloads, zero private user images.
- Use only the synthetic samples below for temporary pipeline tests.
"""

from __future__ import annotations

import math
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Dict, List
import numpy as np
from PIL import Image, ImageDraw, ImageFont

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from cursor_studio import __version__
from cursor_studio.core.layout_engine import compose_cursor_frame, compose_pointer_only_frame
from cursor_studio.core.live2d_animator import detect_eyes_universal
from cursor_studio.core.pointer_engine import render_pointer_icon
from cursor_studio.core.preview_builder import compute_gif_frame_durations_ms
from cursor_studio.core.quick_variants import generate_demo_mascot_image
from cursor_studio.services import StudioService


def _load_font(size: int, bold: bool = False) -> ImageFont.ImageFont:
    candidates = [
        "segoeuib.ttf" if bold else "segoeui.ttf",
        "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf",
    ]
    for fp in candidates:
        try:
            return ImageFont.truetype(fp, size)
        except OSError:
            continue
    return ImageFont.load_default()


# ----------------------------------------------------------------------
# 1. Original Brand Logo (PNG + ICO, synced with web/static/favicon.svg)
# ----------------------------------------------------------------------
def render_logo_png(size: int = 512) -> Image.Image:
    ss = 2
    S = size * ss
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)

    def px(v: float) -> float:
        return v * S / 128.0

    # Deep indigo rounded square badge with gold border
    d.rounded_rectangle(
        [px(6), px(6), px(122), px(122)],
        radius=px(28),
        fill=(33, 39, 72, 255),
        outline=(224, 163, 59, 255),
        width=max(2, int(round(px(4)))),
    )
    # Subtle top-left highlight sheen
    d.rounded_rectangle(
        [px(12), px(12), px(116), px(58)],
        radius=px(22),
        fill=(48, 57, 102, 110),
    )

    # 4-point gold sparkle
    star_pts = [
        (px(92), px(22)), (px(95.5), px(32.5)), (px(106), px(36)), (px(95.5), px(39.5)),
        (px(92), px(50)), (px(88.5), px(39.5)), (px(78), px(36)), (px(88.5), px(32.5)),
    ]
    d.polygon(star_pts, fill=(255, 217, 118, 255), outline=(224, 163, 59, 255))
    d.ellipse([px(100), px(50), px(108), px(58)], fill=(255, 247, 214, 240))

    # Crisp stylized pointer arrow
    ptr_pts = [
        (px(28), px(24)), (px(28), px(84)), (px(46), px(68)),
        (px(58), px(95)), (px(70), px(89)), (px(58), px(63)), (px(81), px(61)),
    ]
    d.polygon(ptr_pts, fill=(255, 251, 240, 255))
    d.line(ptr_pts + [ptr_pts[0]], fill=(29, 32, 56, 255), width=max(2, int(round(px(4.5)))), joint="curve")

    # Companion mascot charm bottom-right
    ear_l = [(px(74), px(74)), (px(70), px(60)), (px(82), px(68))]
    ear_r = [(px(102), px(74)), (px(106), px(60)), (px(94), px(68))]
    for ear in (ear_l, ear_r):
        d.polygon(ear, fill=(224, 163, 59, 255))
        d.line(ear + [ear[0]], fill=(29, 32, 56, 255), width=max(2, int(round(px(3.2)))))
    d.ellipse(
        [px(68), px(67), px(108), px(107)],
        fill=(255, 232, 182, 255),
        outline=(29, 32, 56, 255),
        width=max(2, int(round(px(4.2)))),
    )
    # Eyes + highlights + smile + blush
    for ex in (82, 94):
        d.ellipse([px(ex - 3.3), px(86 - 3.3), px(ex + 3.3), px(86 + 3.3)], fill=(29, 32, 56, 255))
        d.ellipse([px(ex - 0.5), px(84 - 1.2), px(ex + 2.0), px(84 + 1.3)], fill=(255, 255, 255, 255))
    d.ellipse([px(73.5), px(88.5), px(79.5), px(93.5)], fill=(242, 149, 140, 200))
    d.ellipse([px(96.5), px(88.5), px(102.5), px(93.5)], fill=(242, 149, 140, 200))
    d.arc([px(83), px(90), px(93), px(98)], start=15, end=165, fill=(29, 32, 56, 255), width=max(2, int(round(px(2.4)))))

    return im.resize((size, size), Image.Resampling.LANCZOS)


def generate_logo_and_ico() -> None:
    docs_assets = REPO_ROOT / "docs" / "assets"
    docs_assets.mkdir(parents=True, exist_ok=True)
    ico_dir = REPO_ROOT / "assets"
    ico_dir.mkdir(parents=True, exist_ok=True)

    svg_src = REPO_ROOT / "src" / "cursor_studio" / "web" / "static" / "favicon.svg"
    shutil.copy2(svg_src, docs_assets / "logo.svg")

    logo512 = render_logo_png(512)
    logo512.save(docs_assets / "logo.png", "PNG", optimize=True)

    # Multi-resolution Windows .ico for CursorStudio.exe
    ico_sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    logo512.save(ico_dir / "CursorStudio.ico", format="ICO", sizes=ico_sizes)
    print(f"[OK] Generated logo.svg, logo.png, and assets/CursorStudio.ico")


# ----------------------------------------------------------------------
# 2. Original demo mascots (512x512 RGBA)
# ----------------------------------------------------------------------
def generate_pixelbot_image(out_path: Path, size: int = 512) -> Path:
    """Original Mascot #2: PixelBot — cute teal/ivory companion robot with dark visor & glowing amber eyes."""
    S = size * 2
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    sc = S / 512.0
    ink = (25, 35, 52, 255)
    teal = (72, 178, 198, 255)
    teal_dark = (45, 132, 154, 255)
    ivory = (242, 248, 252, 255)
    visor = (28, 36, 56, 255)
    amber = (255, 200, 68, 255)
    amber_hi = (255, 245, 196, 255)
    w_out = max(4, int(round(12 * sc)))

    # Twin antennas
    d.line([(186 * sc, 130 * sc), (160 * sc, 74 * sc)], fill=ink, width=int(12 * sc))
    d.line([(326 * sc, 130 * sc), (352 * sc, 74 * sc)], fill=ink, width=int(12 * sc))
    d.ellipse([140 * sc, 54 * sc, 180 * sc, 94 * sc], fill=amber, outline=ink, width=w_out)
    d.ellipse([332 * sc, 54 * sc, 372 * sc, 94 * sc], fill=amber, outline=ink, width=w_out)

    # Compact floating torso & little robot arms
    d.rounded_rectangle([148 * sc, 318 * sc, 364 * sc, 456 * sc], radius=46 * sc, fill=teal, outline=ink, width=w_out)
    d.rounded_rectangle([182 * sc, 344 * sc, 330 * sc, 426 * sc], radius=24 * sc, fill=ivory, outline=ink, width=int(8 * sc))
    # Chest star emblem
    cx, cy, r1, r2 = 256 * sc, 385 * sc, 24 * sc, 11 * sc
    pts = []
    for i in range(10):
        ang = -math.pi / 2 + i * math.pi / 5
        rr = r1 if i % 2 == 0 else r2
        pts.append((cx + rr * math.cos(ang), cy + rr * math.sin(ang)))
    d.polygon(pts, fill=amber, outline=ink)

    # Side floating hands/pods
    d.ellipse([96 * sc, 344 * sc, 152 * sc, 408 * sc], fill=ivory, outline=ink, width=w_out)
    d.ellipse([360 * sc, 344 * sc, 416 * sc, 408 * sc], fill=ivory, outline=ink, width=w_out)

    # Ear sensor pods
    d.rounded_rectangle([84 * sc, 186 * sc, 132 * sc, 266 * sc], radius=18 * sc, fill=teal_dark, outline=ink, width=w_out)
    d.rounded_rectangle([380 * sc, 186 * sc, 428 * sc, 266 * sc], radius=18 * sc, fill=teal_dark, outline=ink, width=w_out)

    # Rounded wide robot head shell with bright frosted LCD display face
    d.rounded_rectangle([114 * sc, 116 * sc, 398 * sc, 332 * sc], radius=72 * sc, fill=teal, outline=ink, width=w_out)
    d.rounded_rectangle([136 * sc, 146 * sc, 376 * sc, 306 * sc], radius=48 * sc, fill=(230, 244, 248, 255), outline=ink, width=int(9 * sc))

    # Crisp deep-sapphire digital eyes with cyan inner LED highlights inside frosted screen
    for ex in (206, 306):
        d.ellipse([(ex - 23) * sc, 198 * sc, (ex + 23) * sc, 252 * sc], fill=(24, 62, 116, 255), outline=ink, width=int(5 * sc))
        d.ellipse([(ex - 11) * sc, 208 * sc, (ex + 3) * sc, 222 * sc], fill=(120, 238, 255, 255))
        d.ellipse([(ex + 4) * sc, 232 * sc, (ex + 12) * sc, 240 * sc], fill=amber_hi)
    # Cute amber digital smile & glowing mint cheek lights
    d.arc([234 * sc, 252 * sc, 278 * sc, 282 * sc], start=15, end=165, fill=(36, 98, 124, 255), width=int(7 * sc))
    d.ellipse([156 * sc, 254 * sc, 184 * sc, 272 * sc], fill=(255, 186, 128, 195))
    d.ellipse([328 * sc, 254 * sc, 356 * sc, 272 * sc], fill=(255, 186, 128, 195))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    im.resize((size, size), Image.Resampling.LANCZOS).save(out_path, "PNG")
    return out_path


def generate_mistyleaf_image(out_path: Path, size: int = 512) -> Path:
    """Original Mascot #3: Misty Leaf — dark-hair chibi forest spirit with dark-espresso irises (exercises Pass 1)."""
    S = size * 2
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    sc = S / 512.0
    ink = (26, 30, 46, 255)
    hair = (38, 52, 68, 255)
    hair_hi = (66, 92, 114, 255)
    skin = (254, 238, 224, 255)
    cloak = (126, 186, 148, 255)
    cloak_trim = (242, 206, 112, 255)
    leaf = (92, 196, 128, 255)
    iris = (58, 38, 36, 255)
    w_out = max(4, int(round(11 * sc)))

    # Back bob hair silhouette
    d.ellipse([104 * sc, 94 * sc, 408 * sc, 366 * sc], fill=hair, outline=ink, width=w_out)

    # Sage forest cloak & scarf
    d.polygon(
        [(136 * sc, 464 * sc), (168 * sc, 326 * sc), (344 * sc, 326 * sc), (376 * sc, 464 * sc)],
        fill=cloak, outline=ink,
    )
    d.line(
        [(136 * sc, 464 * sc), (168 * sc, 326 * sc), (344 * sc, 326 * sc), (376 * sc, 464 * sc), (136 * sc, 464 * sc)],
        fill=ink, width=w_out,
    )
    d.rounded_rectangle([182 * sc, 322 * sc, 330 * sc, 372 * sc], radius=24 * sc, fill=(246, 248, 236, 255), outline=ink, width=int(9 * sc))
    d.ellipse([240 * sc, 340 * sc, 272 * sc, 372 * sc], fill=cloak_trim, outline=ink, width=int(7 * sc))

    # Warm ivory face enclosed inside dark hair
    d.ellipse([144 * sc, 142 * sc, 368 * sc, 344 * sc], fill=skin, outline=ink, width=w_out)

    # Dark bangs framing forehead (kept clearly above eyes so eyes remain skin-enclosed)
    d.chord([124 * sc, 94 * sc, 388 * sc, 258 * sc], start=190, end=350, fill=hair, outline=ink, width=w_out)
    d.polygon([(144 * sc, 174 * sc), (178 * sc, 214 * sc), (206 * sc, 168 * sc)], fill=hair)
    d.polygon([(306 * sc, 168 * sc), (334 * sc, 214 * sc), (368 * sc, 174 * sc)], fill=hair)
    d.polygon([(220 * sc, 152 * sc), (256 * sc, 198 * sc), (292 * sc, 152 * sc)], fill=hair)
    # Soft hair highlight arc
    d.arc([162 * sc, 118 * sc, 350 * sc, 196 * sc], start=205, end=335, fill=hair_hi, width=int(12 * sc))

    # Sprouting twin leaf hairpins on crown
    d.polygon([(256 * sc, 108 * sc), (210 * sc, 54 * sc), (252 * sc, 72 * sc)], fill=leaf, outline=ink)
    d.line([(256 * sc, 108 * sc), (210 * sc, 54 * sc), (252 * sc, 72 * sc), (256 * sc, 108 * sc)], fill=ink, width=int(8 * sc))
    d.polygon([(256 * sc, 108 * sc), (308 * sc, 56 * sc), (262 * sc, 74 * sc)], fill=(124, 214, 148, 255), outline=ink)
    d.line([(256 * sc, 108 * sc), (308 * sc, 56 * sc), (262 * sc, 74 * sc), (256 * sc, 108 * sc)], fill=ink, width=int(8 * sc))

    # Dark espresso anime eyes surrounded cleanly by ivory cheek skin
    for ex in (206, 306):
        d.ellipse([(ex - 22) * sc, 224 * sc, (ex + 22) * sc, 272 * sc], fill=iris, outline=ink, width=int(6 * sc))
        d.ellipse([(ex - 12) * sc, 232 * sc, (ex + 1) * sc, 246 * sc], fill=(255, 255, 255, 255))
        d.ellipse([(ex + 4) * sc, 254 * sc, (ex + 12) * sc, 262 * sc], fill=(240, 210, 172, 230))
    # Soft rosy cheeks & calm smile
    d.ellipse([166 * sc, 276 * sc, 198 * sc, 294 * sc], fill=(246, 174, 168, 170))
    d.ellipse([314 * sc, 276 * sc, 346 * sc, 294 * sc], fill=(246, 174, 168, 170))
    d.arc([240 * sc, 286 * sc, 272 * sc, 308 * sc], start=15, end=165, fill=ink, width=int(6 * sc))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    im.resize((size, size), Image.Resampling.LANCZOS).save(out_path, "PNG")
    return out_path


def generate_ink_finch(out_path: Path) -> Path:
    """Ink Finch. Tapered brush strokes, wet washes and a vermilion scarf."""
    rng = np.random.default_rng(463)
    side = 1024
    im = Image.new("RGBA", (side, side))
    d = ImageDraw.Draw(im)
    ink, paper = "#19262c", "#fff9e9"

    def stroke(path, widths, color):
        # Quadratic brush path with pressure at either end and at its middle.
        controls = np.asarray(path)
        for t in np.linspace(0, 1, 320):
            x, y = 2 * (np.array([(1-t)**2, 2*t*(1-t), t*t]) @ controls)
            r = np.interp(t, [0, .5, 1], widths) * rng.uniform(.94, 1.04)
            d.ellipse((x-r, y-r, x+r, y+r), fill=color)

    def oval(box, color, width=0):
        d.ellipse(tuple(c * 2 for c in box), fill=color, outline=ink if width else None, width=2*width)

    # Split tail, tiny toes and rounded breast.
    for offset in (0, 40):
        stroke([(302, 377), (392, 433), (464, 332+offset)], [41, 36, 1], ink)
    for x in (210, 290):
        stroke([(x, 418), (x, 458), (x-29, 469)], [5, 13, 1], ink)
        stroke([(x, 435), (x+1, 455), (x+15, 467)], [4, 9, 1], ink)
    oval([120, 231, 386, 445], paper, 8)
    stroke([(188, 403), (266, 445), (336, 374)], [3, 33, 0], "#ccd3cc")
    for x, sign in ((158, -1), (354, 1)):
        stroke([(x, 265), (x+sign*20, 346), (x+sign*79, 386)], [26, 83, 2], ink)
        for k in (0, 1, 2):
            stroke([(x, 313+k*10), (x+sign*14, 350+k*11), (x+sign*62, 374+k*14)],
                   [4, 22-k*5, 0], ("#637175", "#434e53", "#243036")[k])
    stroke([(170, 301), (273, 381), (357, 297)], [15, 47, 19], "#b43525")
    stroke([(180, 302), (72, 288), (38, 368)], [9, 52, 1], "#dd4927")
    stroke([(184, 309), (131, 323), (76, 412)], [6, 38, 3], "#aa3426")
    # Windblown crest and dry brush tips.
    for x, y, width in ((158, 24, 30), (205, 40, 24), (314, 33, 41), (358, 61, 16)):
        stroke([(251, 126), (244, 85), (x, y)], [20, width, 0], ink)
    oval([89, 79, 420, 323], ink)
    stroke([(118, 184), (225, 26), (401, 167)], [9, 35, 0], "#3f5054")
    oval([104, 142, 406, 316], paper)
    stroke([(138, 142), (254, 247), (383, 133)], [5, 39, 1], ink)
    for x in (181, 331):
        oval([x-23, 205, x+23, 255], ink)
        oval([x-12, 213, x+2, 227], "#ffffff")
        offset = -32 if x < 256 else 32
        oval([x+offset-22, 249, x+offset+22, 270], "#f5b094")
    d.polygon([(464, 512), (512, 482), (560, 512), (512, 550)], fill="#cb562c", outline=ink, width=8)
    for _ in range(48):
        x, y = rng.normal((386, 121), (21, 24))
        r = rng.uniform(.5, 4)
        oval((x-r, y-r, x+r, y+r), ink)

    # Grain and diffused ink density. Leave the transparent background untouched.
    arr = np.asarray(im).copy()
    wash = rng.integers(85, 172, (12, 12), dtype=np.uint8)
    wash = np.asarray(Image.fromarray(wash).resize(im.size, Image.Resampling.BICUBIC))
    value = arr[:, :, :3].astype(float)
    grain = rng.normal(0, 12, wash.shape) + (wash.astype(float)-128) * .63
    value += grain[:, :, None] * np.where(value < 145, 1., .27)
    arr[:, :, :3] = np.where(arr[:, :, 3:] > 0, value.clip(0, 255), 0)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(arr).resize((512, 512), Image.Resampling.LANCZOS).save(out_path)
    return out_path


def generate_bit_bunny(out_path: Path) -> Path:
    """Bit Bunny. Hand-set 32-pixel sprite with a mint handheld console."""
    im = Image.new("RGBA", (32, 32))
    d = ImageDraw.Draw(im)
    dark, rim, fur, light = "#251946", "#8151a1", "#cfabef", "#fff5fd"
    coral, gold, mint = "#f6819f", "#ffcd5a", "#5df6cb"
    for x in (7, 19):
        d.rectangle((x, 3, x+5, 11), dark)
        d.rectangle((x+1, 2, x+4, 10), dark)
        d.rectangle((x+1, 3, x+4, 10), fur)
        d.rectangle((x+2, 4, x+3, 10), coral)
    for y, half_width in enumerate((6, 8, 10, 11, 12, 12, 12, 12, 12, 12, 11, 10, 8, 7, 8, 8, 8, 8, 7), 9):
        x = 16 - half_width
        d.line((x, y, 31-x, y), dark)
        if y > 9:
            d.line((x+1, y, 30-x, y), rim if y >= 20 else fur)
    d.rectangle((10, 13, 21, 20), light)
    d.rectangle((7, 14, 24, 19), light)
    for x in (10, 19):
        d.rectangle((x, 14, x+2, 17), dark)
        d.point((x, 14), light)
        d.point((x+1, 17), rim)
        cheek = x - 3 if x == 10 else x + 3
        d.line((cheek, 18, cheek+2, 18), coral)
    d.line((15, 18, 16, 18), dark)
    for x in (9, 18):
        d.rectangle((x, 26, x+4, 29), dark)
        d.rectangle((x+1, 27, x+3, 28), light)
    d.rectangle((10, 21, 21, 27), dark)
    d.rectangle((11, 22, 20, 26), mint)
    d.line((11, 26, 20, 26), "#3695a7")
    d.line((13, 23, 13, 25), dark)
    d.line((12, 24, 14, 24), dark)
    d.point((18, 24), dark)
    d.point((19, 23), coral)
    for x in (7, 21):
        d.rectangle((x, 22, x+3, 25), dark)
        d.rectangle((x+1, 23, x+2, 24), light)
    d.line((18, 10, 22, 10), gold)
    d.line((20, 8, 20, 12), gold)
    d.rectangle((19, 9, 21, 11), gold)
    d.point((20, 10), light)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    im.resize((512, 512), Image.Resampling.NEAREST).save(out_path)
    return out_path


def ensure_original_mascots() -> Dict[str, Path]:
    ex_root = REPO_ROOT / "src" / "cursor_studio" / "data" / "examples"
    fox_p = ex_root / "demo_mascot" / "mascot_ref.png"
    generate_demo_mascot_image(fox_p, size=512)
    robo_p = generate_pixelbot_image(ex_root / "demo_robo" / "robo_ref.png", size=512)
    sprite_p = generate_mistyleaf_image(ex_root / "demo_sprite" / "sprite_ref.png", size=512)

    ink_p = generate_ink_finch(ex_root / "demo_ink" / "ink_ref.png")
    pixel_p = generate_bit_bunny(ex_root / "demo_pixel" / "pixel_ref.png")

    for label, p, hint in [
        ("Sunny Fox", fox_p, None),
        ("PixelBot", robo_p, None),
        ("Misty Leaf", sprite_p, None),
        ("Ink Finch", ink_p, None),
        ("Bit Bunny", pixel_p, None),
    ]:
        with Image.open(p) as im:
            eyes = detect_eyes_universal(im.resize((256, 256), Image.Resampling.LANCZOS), eye_hint_rgb=hint)
        print(f"[OK] Mascot '{label}' ({p.name}): auto eyes detected = {len(eyes)} -> {[(round(e[0],1), round(e[1],1)) for e in eyes]}")
        if len(eyes) != 2:
            raise RuntimeError(f"Expected 2 auto-detected eyes for original mascot '{label}', got {eyes}")

    return {"fox": fox_p, "robo": robo_p, "sprite": sprite_p, "ink": ink_p, "pixel": pixel_p}


# ----------------------------------------------------------------------
# 3. Run Real Cursor Studio Pipelines & Render Real Showcase Figures
# ----------------------------------------------------------------------
def _build_full_demo_project(svc: StudioService, name: str, source: Path, style: str, motif: str) -> Path:
    # Only explicitly marked synthetic projects may simulate approvals.
    if svc.projects_root.name != "synthetic_demos" or svc.project_dir(name).exists():
        raise RuntimeError("Expected a fresh synthetic demo in the temporary workspace.")
    print(f"[BUILD] {name}", flush=True)
    svc.run_quick_single_image(
        project_name=name,
        image_path=source,
        pointer_style=style,
        motif=motif,
        animated=True,
        presets=["C"],
        platforms=["windows", "macos"],
        include_pointer_only=(name == "sunny_fox"),
    )
    svc.approve_stage(name, "planned", confirmed=True)
    svc.advance_quick(name)
    svc.approve_stage(name, "pilot_approved", confirmed=True)
    svc.advance_quick(name)
    svc.approve_stage(name, "static_approved", confirmed=True)
    svc.advance_quick(name)
    svc.approve_stage(name, "animated_approved", confirmed=True)
    v = svc.advance_quick(name)["verification"]
    if not v["overall_passed"]:
        raise RuntimeError(f"Demo project {name} failed verification: {v}")
    print(f"[OK] Verified {name}", flush=True)
    return svc.project_dir(name)


# Load real composed previews
def load_img(path: Path, sz: int) -> Image.Image:
    with Image.open(path) as im:
        return im.convert("RGBA").resize((sz, sz), Image.Resampling.LANCZOS)


def render_fox_examples(docs_assets: Path, p_fox: Path, palette: dict) -> None:
    """Rebuild the proportion comparison and animated preview from rendered frames."""
    f_h2 = _load_font(24, bold=True)
    f_sm = _load_font(14)
    f_xs = _load_font(12)
    # ---- E. A-E Five-Tier Size Ratio Comparison + PointerOnly ----
    sz_im = Image.new("RGB", (1120, 300), (255, 255, 255))
    szd = ImageDraw.Draw(sz_im)
    szd.text((24, 16), "Five Character-to-Pointer Ratio Presets (A–E) + Pointer-Only Mode", font=f_h2, fill=(29, 32, 56))
    ptr_norm, hs_norm = render_pointer_icon("Normal", palette, style_name="chibi_bold", motif="star", out_size=256)
    fox_sp = load_img(p_fox / "stickers_static" / "01_Normal.png", 512)
    tiers = [
        ("A · Mini pointer", "A"), ("B · Small pointer", "B"), ("C · Standard", "C"),
        ("D · Large pointer", "D"), ("E · XL pointer", "E"), ("Pointer only", "PTR"),
    ]
    for idx, (lbl, code) in enumerate(tiers):
        x0 = 24 + idx * 180
        szd.rounded_rectangle([x0, 62, x0 + 166, 276], radius=14, fill=(247, 245, 239), outline=(224, 163, 59) if code == "C" else (220, 214, 200), width=3 if code == "C" else 2)
        if code == "PTR":
            comp, _ = compose_pointer_only_frame(ptr_norm, hs_norm, "Normal", canvas_size=256)
        else:
            comp, _ = compose_cursor_frame(ptr_norm, hs_norm, fox_sp, preset_letter=code, canvas_size=256)
        c_small = comp.resize((136, 136), Image.Resampling.LANCZOS)
        sz_im.paste(c_small, (x0 + 15, 76), c_small)
        szd.text((x0 + 18, 226), lbl, font=f_sm, fill=(29, 32, 56))
        if code == "C":
            szd.text((x0 + 18, 248), "Recommended", font=f_xs, fill=(199, 123, 22))
    sz_im.save(docs_assets / "size-comparison.png", "PNG", optimize=True)

    # ---- G. Simulated Animated Cursor Demo GIF (lightweight, clearly labeled simulated preview) ----
    demo_frames: List[Image.Image] = []
    fox_anim_dir = p_fox / "previews" / "anim_frames_c"
    anim_norm = [load_img(fox_anim_dir / "Normal" / f"f_{i:02d}.png", 88) for i in range(24)]
    anim_link = [load_img(fox_anim_dir / "Link" / f"f_{i:02d}.png", 88) for i in range(24)]
    anim_busy = [load_img(fox_anim_dir / "Busy" / f"f_{i:02d}.png", 88) for i in range(24)]
    anim_text = [load_img(fox_anim_dir / "Text" / f"f_{i:02d}.png", 88) for i in range(24)]

    W_g, H_g = 640, 366
    for i in range(24):
        fr = Image.new("RGBA", (W_g, H_g), (244, 246, 250, 255))
        fd = ImageDraw.Draw(fr)
        # Simulated desktop window header
        fd.rectangle([0, 0, W_g, 38], fill=(29, 32, 56, 255))
        fd.text((16, 10), "Cursor Studio — Simulated Animated Cursor Preview (24f @ 12 FPS)", font=f_sm, fill=(255, 250, 236, 255))
        # Simulated UI targets
        fd.rounded_rectangle([26, 62, 294, 164], radius=14, fill=(255, 255, 255, 255), outline=(212, 218, 232, 255), width=2)
        fd.text((42, 76), "Normal & Hover Target", font=f_sm, fill=(40, 46, 70, 255))
        fd.rounded_rectangle([42, 112, 180, 146], radius=10, fill=(223, 169, 63, 255))
        fd.text((64, 121), "Link Button", font=f_sm, fill=(29, 32, 56, 255))

        fd.rounded_rectangle([326, 62, 614, 164], radius=14, fill=(28, 33, 52, 255), outline=(76, 88, 128, 255), width=2)
        fd.text((344, 76), "Dark Surface & Busy State", font=f_sm, fill=(236, 240, 255, 255))
        fd.rounded_rectangle([344, 112, 564, 146], radius=10, fill=(46, 54, 84, 255), outline=(104, 118, 168, 255), width=1)
        fd.text((360, 121), "Rendering 24-frame loop...", font=f_sm, fill=(196, 208, 240, 255))

        fd.rounded_rectangle([26, 194, 614, 354], radius=14, fill=(255, 255, 255, 255), outline=(212, 218, 232, 255), width=2)
        fd.text((42, 207), "Sunny Fox   /   Four cursor states", font=f_sm, fill=(40, 46, 70, 255))
        fr.alpha_composite(anim_norm[i], (52, 233))
        fr.alpha_composite(anim_link[i], (196, 233))
        fr.alpha_composite(anim_busy[i], (340, 233))
        fr.alpha_composite(anim_text[i], (484, 233))
        for lx, ltxt in [(96, "Normal"), (240, "Link"), (384, "Busy"), (528, "Text")]:
            fd.text((lx, 336), ltxt, font=f_sm, anchor="mm", fill=(64, 72, 100, 255))

        # Animated moving cursor across top two panes
        t = i / 24.0
        cx = int(115 + 310 * (0.5 - 0.5 * math.cos(2 * math.pi * t)))
        cy = int(98 + 7 * math.sin(4 * math.pi * t))
        cur_mov = anim_link[i] if cx < 250 else anim_busy[i]
        fr.alpha_composite(cur_mov, (cx, cy))
        demo_frames.append(fr.convert("RGB"))

    # A common palette prevents the stationary UI colors from flickering.
    palette_strip = Image.new("RGB", (W_g, H_g*4))
    for i, frame in enumerate(demo_frames[::6]):
        palette_strip.paste(frame, (0, i*H_g))
    colors = palette_strip.quantize(colors=256)
    demo_frames = [fr.quantize(palette=colors, dither=Image.Dither.NONE) for fr in demo_frames]

    demo_frames[0].save(
        docs_assets / "demo.gif",
        save_all=True,
        append_images=demo_frames[1:],
        duration=compute_gif_frame_durations_ms(24, 12),
        loop=0,
        optimize=True,
    )


def render_banner(docs_assets: Path, projects: tuple[Path, ...]) -> None:
    """Show the five real C-preset cursors on the project masthead."""
    image = Image.new("RGB", (1280, 310), "#212748")
    d = ImageDraw.Draw(image)
    gold, white, soft = "#ffd986", "#fffbf0", "#c3ceeb"
    d.rounded_rectangle((16, 16, 1263, 293), radius=26, outline="#9a7950", width=2)
    logo = render_logo_png(102)
    image.paste(logo, (44, 49), logo)
    d.text((161, 56), "Cursor Studio", font=_load_font(50, True), fill=white)
    d.text((163, 122), "Animated cursors and stickers", font=_load_font(21, True), fill=gold)
    d.text((50, 183), "One character. Seventeen cursor states.", font=_load_font(23, True), fill=white)
    d.text((50, 228), "Windows  /  macOS     ·     Offline     ·     MIT", font=_load_font(19), fill=soft)
    d.line([(560, 57), (560, 253)], fill="#515b84", width=2)
    labels = ("Sunny Fox", "PixelBot", "Misty Leaf", "Ink Finch", "Bit Bunny")
    keys = ("Normal", "Working", "Link", "Help", "Move")
    for i, (project, label, key) in enumerate(zip(projects, labels, keys)):
        x = 644 + i * 134
        pointer = load_img(project / "previews" / "static_composed" / f"{key}.png", 112)
        image.paste(pointer, (x-56, 72), pointer)
        d.text((x, 218), label, font=_load_font(18, True), fill=white, anchor="mm")
        d.text((x, 245), key, font=_load_font(14), fill=soft, anchor="mm")
    image.save(docs_assets / "banner.png", "PNG", optimize=True)


def generate_showcase_assets_and_demo_themes(mascots: Dict[str, Path]) -> None:
    docs_assets = REPO_ROOT / "docs" / "assets"
    docs_assets.mkdir(parents=True, exist_ok=True)
    release_dir = REPO_ROOT / "dist" / "rc20"
    release_dir.mkdir(parents=True, exist_ok=True)

    f_h2 = _load_font(24, bold=True)
    f_md = _load_font(18, bold=True)
    f_sm = _load_font(14, bold=False)
    f_xs = _load_font(12, bold=False)

    with tempfile.TemporaryDirectory(prefix="cs_synthetic_brand_") as tmp_s:
        tmp = Path(tmp_s)
        svc = StudioService(projects_root=tmp / "synthetic_demos")
        p_fox = _build_full_demo_project(svc, "sunny_fox", mascots["fox"], "chibi_bold", "star")
        p_robo = _build_full_demo_project(svc, "pixelbot", mascots["robo"], "tech_sharp", "diamond")
        p_sprite = _build_full_demo_project(svc, "misty_leaf", mascots["sprite"], "flat_clean", "petal")
        p_ink = _build_full_demo_project(svc, "ink_finch", mascots["ink"], "ink_brush", "petal")
        p_pixel = _build_full_demo_project(svc, "bit_bunny", mascots["pixel"], "neon_cyber", "diamond")
        projects = (p_fox, p_robo, p_sprite, p_ink, p_pixel)
        for project, label in zip(projects, ("fox", "robo", "sprite", "ink", "pixel")):
            key = mascots[label].parent.name
            (REPO_ROOT / "src/cursor_studio/web/static" / (key + ".gif")).write_bytes(
                (project / "stickers_animated/01_Normal.gif").read_bytes()
            )

        render_banner(docs_assets, projects)

        # ---- B. Before & After (original mascots: input -> cursors + stickers) ----
        ba = Image.new("RGB", (1160, 954), (246, 243, 235))
        bad = ImageDraw.Draw(ba)
        bad.text((28, 20), "From 1 Reference Image to Full Animated Cursor Themes & Stickers", font=f_h2, fill=(29, 32, 56))
        bad.text((28, 54), "Five original characters, rendered offline by Cursor Studio.", font=f_sm, fill=(104, 107, 125))
        rows_data = [
            ("Sunny Fox (Chibi Bold)", mascots["fox"], p_fox, ["Normal", "Help", "Busy", "Link"]),
            ("PixelBot (Tech Sharp)", mascots["robo"], p_robo, ["Normal", "Working", "Move", "Precision"]),
            ("Misty Leaf (Flat Clean)", mascots["sprite"], p_sprite, ["Normal", "Text", "Pin", "Person"]),
            ("Ink Finch (Ink Brush)", mascots["ink"], p_ink, ["Normal", "Help", "Busy", "Text"]),
            ("Bit Bunny (Neon Cyber)", mascots["pixel"], p_pixel, ["Normal", "Move", "Pin", "Link"]),
        ]
        for r_idx, (title, ref_p, pdir, keys) in enumerate(rows_data):
            y0 = 94 + r_idx * 170
            bad.rounded_rectangle([24, y0, 1136, y0 + 154], radius=16, fill=(255, 255, 255), outline=(225, 217, 200), width=2)
            bad.text((42, y0 + 16), title, font=f_md, fill=(29, 32, 56))
            bad.text((42, y0 + 48), "1 Input Image", font=f_xs, fill=(104, 107, 125))
            ref_small = load_img(ref_p, 88)
            bad.rounded_rectangle([210, y0 + 38, 304, y0 + 132], radius=10, fill=(244, 242, 236), outline=(218, 210, 194), width=1)
            ba.paste(ref_small, (213, y0 + 41), ref_small)
            bad.text((318, y0 + 68), "=>", font=f_h2, fill=(223, 169, 63))
            for k_idx, key in enumerate(keys):
                cx = 368 + k_idx * 148
                cur_im = load_img(pdir / "previews" / "static_composed" / f"{key}.png", 104)
                ba.paste(cur_im, (cx, y0 + 18), cur_im)
                bad.text((cx + 20, y0 + 126), key, font=f_xs, fill=(84, 88, 108))
            # Standalone transparent sticker preview on checkerboard
            sx = 976
            bad.rounded_rectangle([sx, y0 + 18, sx + 136, y0 + 134], radius=12, fill=(242, 240, 234), outline=(218, 210, 194), width=1)
            stk = load_img(pdir / "stickers_static" / "01_Normal.png", 92)
            ba.paste(stk, (sx + 22, y0 + 24), stk)
            bad.text((sx + 16, y0 + 116), "Sticker PNG/GIF", font=f_xs, fill=(84, 88, 108))
        ba.save(docs_assets / "before-after.png", "PNG", optimize=True)

        # ---- C. Full 17-State Cursor Showcase ----
        with Image.open(p_fox / "previews" / "static_grid.png") as g_im:
            g_im.convert("RGB").resize((1120, int(1120 * g_im.height / g_im.width)), Image.Resampling.LANCZOS).save(
                docs_assets / "cursor-showcase.png", "PNG", optimize=True
            )

        # ---- D. 17-State Sticker Showcase ----
        m_fox = svc.get_project_status("sunny_fox")["manifest"]
        stk_canvas = Image.new("RGB", (1080, 560), (248, 246, 240))
        sd = ImageDraw.Draw(stk_canvas)
        sd.text((24, 16), "17-State Transparent Sticker Pack Output (PNG & 24-Frame Transparent GIF)", font=f_h2, fill=(29, 32, 56))
        for idx, st in enumerate(m_fox["states"]):
            col = idx % 6
            row = idx // 6
            x0 = 24 + col * 174
            y0 = 64 + row * 160
            sd.rounded_rectangle([x0, y0, x0 + 160, y0 + 146], radius=14, fill=(255, 255, 255), outline=(224, 216, 198), width=2)
            # Subtle checkerboard inside card
            for cy in range(y0 + 10, y0 + 110, 16):
                for cx in range(x0 + 26, x0 + 134, 16):
                    if ((cx // 16) + (cy // 16)) % 2 == 0:
                        sd.rectangle([cx, cy, min(cx + 16, x0 + 134), min(cy + 16, y0 + 110)], fill=(242, 239, 232))
            sp = load_img(p_fox / "stickers_static" / f"{st['id']:02d}_{st['key']}.png", 98)
            stk_canvas.paste(sp, (x0 + 31, y0 + 12), sp)
            sd.text((x0 + 12, y0 + 118), f"#{st['id']:02d} {st['key']}", font=f_xs, fill=(52, 56, 78))
        stk_canvas.save(docs_assets / "sticker-showcase.png", "PNG", optimize=True)

        # ---- F. Light vs Dark Desktop Background Comparison ----
        bg_cmp = Image.new("RGB", (1040, 340), (246, 243, 235))
        bgd = ImageDraw.Draw(bg_cmp)
        bgd.text((24, 14), "Light & Dark Desktop Contrast Check (48px, 64px & 104px Previews)", font=f_h2, fill=(29, 32, 56))
        bgd.rounded_rectangle([24, 56, 508, 316], radius=16, fill=(248, 249, 252), outline=(210, 215, 226), width=2)
        bgd.rounded_rectangle([532, 56, 1016, 316], radius=16, fill=(24, 28, 42), outline=(66, 76, 110), width=2)
        bgd.text((44, 70), "Light Desktop Backdrop", font=f_md, fill=(32, 36, 56))
        bgd.text((552, 70), "Dark Desktop Backdrop", font=f_md, fill=(238, 242, 255))
        sample_paths = [
            p_fox / "previews" / "static_composed" / "Normal.png",
            p_robo / "previews" / "static_composed" / "Working.png",
            p_sprite / "previews" / "static_composed" / "Link.png",
        ]
        for side_idx, ox in enumerate((44, 552)):
            for m_idx, spath in enumerate(sample_paths):
                col_x = ox + m_idx * 150
                for sz_idx, sz in enumerate((104, 64, 48)):
                    img_s = load_img(spath, sz)
                    py = 104 if sz_idx == 0 else (220 if sz_idx == 1 else 236)
                    px = col_x + (10 if sz_idx == 0 else (0 if sz_idx == 1 else 74))
                    bg_cmp.paste(img_s, (px, py), img_s)
        bg_cmp.save(docs_assets / "background-comparison.png", "PNG", optimize=True)

        render_fox_examples(docs_assets, p_fox, m_fox["palette"])

        # ---- H. Build dist/rc20/Cursor-Studio-v1.0.0rc20-Demo-Themes.zip ----
        demo_themes_zip = release_dir / f"Cursor-Studio-v{__version__}-Demo-Themes.zip"
        with zipfile.ZipFile(demo_themes_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=5) as zf:
            for project in projects:
                pname = project.name
                pack_fn, pack_bytes, _ = svc.build_windows_theme_pack_zip(pname)
                zf.writestr(f"Windows_Theme_Packs/{pack_fn}", pack_bytes)
                mac_dir = svc.project_dir(pname) / "dist" / "macos"
                for cp in sorted(mac_dir.glob("*.cape")):
                    zf.write(cp, arcname=f"macOS_Mousecape/{cp.name}")
            zf.write(REPO_ROOT / "LICENSE", "LICENSE")
            zf.write(REPO_ROOT / "ASSETS_LICENSE.md", "ASSETS_LICENSE.md")
            zf.writestr(
                "README.txt",
                (
                    f"Cursor Studio v{__version__} — Original Open-Source Demo Cursor Themes\n"
                    "=================================================================\n\n"
                    "Included original demo characters (MIT / original procedural art):\n"
                    "  1. Sunny Fox (sunny_fox)  — Chibi Bold style, Animated C + PointerOnly\n"
                    "  2. PixelBot  (pixelbot)   — Tech Sharp style, Animated C\n"
                    "  3. Misty Leaf (misty_leaf)— Flat Clean style, Animated C\n"
                    "  4. Ink Finch (ink_finch)  — Ink Brush style, Animated C\n"
                    "  5. Bit Bunny (bit_bunny)  — Neon Cyber style, Animated C\n\n"
                    "Windows: Extract one ZIP in Windows_Theme_Packs/ and read its instructions.\n"
                    "macOS: Import one .cape file in macOS_Mousecape/ with Mousecape.\n"
                    "Applying a theme changes your cursor settings. Save the current theme first.\n"
                ).encode("utf-8"),
            )
        print(f"[OK] Generated showcase assets in docs/assets/ and {demo_themes_zip.name} ({demo_themes_zip.stat().st_size:,} bytes)")


def main() -> int:
    generate_logo_and_ico()
    mascots = ensure_original_mascots()
    for source in mascots.values():
        mirror = REPO_ROOT / "examples" / source.parent.name
        mirror.mkdir(parents=True, exist_ok=True)
        for item in (source, source.with_name("README.md")):
            shutil.copy2(item, mirror / item.name)
    generate_showcase_assets_and_demo_themes(mascots)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
