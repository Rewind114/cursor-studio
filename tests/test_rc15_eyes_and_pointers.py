"""Comprehensive RC15 regression suite: layered eye engine, AI eye keyframes,
smart 17-state expression matching, modular 20-style pointer art system,
Web API endpoints, and RC14 -> RC15 project upgrade compatibility.

All test inputs are 100% synthetic (no private user artwork, no network calls,
no OS mouse/registry mutations).
"""

from __future__ import annotations

import io
import json
import threading
import zipfile
from typing import Tuple
from urllib.request import Request, urlopen

import numpy as np
import pytest
from PIL import Image, ImageDraw

from cursor_studio.core.doll_motion import generate_frames
from cursor_studio.core.eyes import (
    EYE_EXPRESSIONS,
    EYE_KEYFRAME_TEMPLATES,
    EYE_PIPELINE_VERSION,
    analyze_eye_rig,
    audit_eye_animation,
    build_eye_keyframe_pack_zip,
    build_eye_keyframe_prompt,
    build_eye_timeline,
    get_cached_eye_rig,
    recommend_state_eye_expression,
    render_eye_frame,
    render_eye_sequence_for_sprite,
    validate_and_fuse_eye_keyframe,
)
from cursor_studio.core.eyes.keyframes import render_keyframe_eye_sweep
from cursor_studio.core.live2d_animator import (
    ANIMATION_ENGINE_VERSION,
    EYE_DETECTOR_VERSION,
    animate_sprite_frames,
)
from cursor_studio.core.pointer_engine import POINTER_VERSION, render_pointer_icon
from cursor_studio.core.pointers import (
    LEGACY_POINTER_STYLES,
    NEW_RC15_POINTER_STYLES,
    POINTER_CATEGORIES,
    POINTER_THEME_PRESETS,
    VALID_MATERIALS,
    VALID_MOTIFS,
    VALID_POINTER_MOTIONS,
    VALID_POINTER_STYLES,
    render_modular_pointer,
)
from cursor_studio.schema import ProjectManifest
from cursor_studio.services import StudioService
from cursor_studio.web.server import create_server


# ---------------------------------------------------------------------------
# Complex cel-shaded synthetic anime chibi fixtures (zero private assets)
# ---------------------------------------------------------------------------

def _make_anime_chibi(
    *,
    iris_rgb: Tuple[int, int, int] = (75, 130, 235),
    hair_rgb: Tuple[int, int, int] = (230, 185, 85),
    skin_rgb: Tuple[int, int, int] = (255, 226, 206),
    eye_mode: str = "open",  # open | closed | wink | heavy_bangs | glasses | side | tiny
    tilt_deg: float = 0.0,
) -> Image.Image:
    """Render a detailed cel-shaded 256x256 anime chibi sprite with hair bangs,
    eyebrows, sclera, gradient iris, dark pupil, highlights, and torso."""
    S = 512
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    dr = ImageDraw.Draw(img)

    hair_dark = tuple(max(0, c - 45) for c in hair_rgb)
    outline = (42, 34, 48, 255)

    # Torso & outfit
    dr.rounded_rectangle((156, 326, 356, 476), radius=34, fill=(92, 132, 196, 255), outline=outline, width=6)
    dr.polygon([(222, 330), (256, 372), (290, 330)], fill=(250, 248, 255, 255), outline=outline)

    # Back hair silhouette
    dr.ellipse((86, 40, 426, 360), fill=(*hair_dark, 255), outline=outline, width=7)

    # Face with subtle shading & blush
    dr.ellipse((124, 98, 388, 334), fill=(*skin_rgb, 255), outline=outline, width=6)
    ov = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    od.ellipse((146, 240, 198, 268), fill=(255, 168, 178, 130))
    od.ellipse((314, 240, 366, 268), fill=(255, 168, 178, 130))
    img = Image.alpha_composite(img, ov)
    dr = ImageDraw.Draw(img)

    # Cute mouth
    dr.arc((236, 268, 276, 294), start=15, end=165, fill=(130, 68, 76, 255), width=5)

    # Eyes
    eye_specs = [(194, 212), (318, 212)]
    if eye_mode == "side":
        eye_specs = [(210, 212)]

    for idx, (ex, ey) in enumerate(eye_specs):
        if eye_mode == "closed" or (eye_mode == "wink" and idx == 1):
            dr.arc((ex - 30, ey - 14, ex + 30, ey + 18), start=195, end=345, fill=outline, width=7)
            continue

        rx = 3 if eye_mode == "tiny" else 28
        ry = 3 if eye_mode == "tiny" else 34
        dr.ellipse((ex - rx, ey - ry, ex + rx, ey + ry), fill=(252, 254, 255, 255))
        irx, iry = max(2, int(rx * 0.74)), max(2, int(ry * 0.78))
        dr.ellipse((ex - irx, ey - iry + 2, ex + irx, ey + iry + 1), fill=(*iris_rgb, 255))
        prx, pry = max(1, int(rx * 0.36)), max(1, int(ry * 0.42))
        dr.ellipse((ex - prx, ey - pry + 1, ex + prx, ey + pry + 1), fill=(24, 22, 34, 255))
        if eye_mode != "tiny":
            dr.ellipse((ex - 13, ey - 16, ex - 2, ey - 5), fill=(255, 255, 255, 255))
            dr.ellipse((ex + 5, ey + 6, ex + 12, ey + 13), fill=(255, 255, 255, 230))
        dr.arc((ex - rx - 2, ey - ry - 3, ex + rx + 2, ey + ry), start=195, end=345, fill=outline, width=1 if eye_mode == "tiny" else 8)
        dr.arc((ex - 26, ey - ry - 26, ex + 26, ey - ry + 6), start=205, end=335, fill=(*hair_dark, 255), width=5)

        if eye_mode == "glasses":
            dr.ellipse((ex - 42, ey - 40, ex + 42, ey + 40), outline=(36, 36, 46, 255), width=9)

    if eye_mode == "glasses":
        dr.line([(236, 212), (276, 212)], fill=(36, 36, 46, 255), width=8)

    # Crown hair + sculpted bangs
    dr.pieslice((96, 42, 416, 260), start=180, end=360, fill=(*hair_rgb, 255), outline=outline, width=6)
    bang_y = 266 if eye_mode == "heavy_bangs" else 160
    for bx in (132, 178, 226, 274, 322, 368):
        poly = [(bx - 24, 108), (bx + 24, 108), (bx + 12, bang_y), (bx - 4, bang_y + 14), (bx - 18, bang_y - 4)]
        dr.polygon(poly, fill=(*hair_rgb, 255), outline=outline)

    if abs(tilt_deg) > 0.1:
        img = img.rotate(tilt_deg, resample=Image.Resampling.BICUBIC, center=(S // 2, S // 2))
    return img.resize((256, 256), Image.Resampling.LANCZOS)


def _make_aligned_closed_keyframe(open_sprite: Image.Image) -> Image.Image:
    """Synthesize a clean locally-edited closed-eye version matching the exact pose."""
    rig = analyze_eye_rig(open_sprite, build_layers=True)
    assert rig.can_animate
    return render_eye_frame(open_sprite, rig, left_openness=0.0, right_openness=0.0)


# ===========================================================================
# 1. Layered Eye Rig Detection, Protection, Kinematics & 12-Point Audit
# ===========================================================================

@pytest.mark.parametrize("case,kwargs", [
    ("blue_blonde", {"iris_rgb": (68, 132, 238), "hair_rgb": (235, 190, 82)}),
    ("purple_silver", {"iris_rgb": (152, 92, 224), "hair_rgb": (232, 234, 244)}),
    ("dark_black", {"iris_rgb": (40, 38, 52), "hair_rgb": (32, 30, 44)}),
    ("tilted_head", {"iris_rgb": (74, 155, 220), "hair_rgb": (178, 72, 146), "tilt_deg": 8.0}),
])
def test_eye_rig_detects_open_anime_chibis_and_passes_12pt_audit(case, kwargs):
    sprite = _make_anime_chibi(**kwargs)
    rig = analyze_eye_rig(sprite, build_layers=True)
    assert rig.can_animate, f"{case} unexpectedly degraded: {rig.reason_code}"
    assert len(rig.eyes) == 2
    assert rig.confidence >= 0.45
    assert rig.layers and any(layer.hair_occlusion_mask.max() > 0.1 for layer in rig.layers)

    # Bit-exact identity at openness = 1.00
    f_open = render_eye_frame(sprite, rig, left_openness=1.0, right_openness=1.0)
    assert np.array_equal(np.asarray(f_open), np.asarray(sprite))

    # Continuous eyelid progression + full 12-point automated visual quality audit
    seq, plan, timeline = render_eye_sequence_for_sprite(
        sprite,
        state_spec={"id": 1, "key": "Normal", "blink": True, "eye_style": "natural"},
        palette={},
        n_frames=24,
        fps=20,
    )
    assert plan["will_blink"] is True
    assert len(seq) == 24
    assert np.array_equal(np.asarray(seq[0]), np.asarray(sprite))
    base_seq = [sprite.copy() for _ in range(24)]
    audit = audit_eye_animation(sprite, seq, base_seq, rig, timeline)
    assert audit["passed"], f"{case} failed 12-pt audit: {audit['failed_checks']}"
    assert audit["checks"]["open_frame_identity"]["passed"]
    assert audit["checks"]["outside_eye_invariance"]["passed"]
    assert audit["checks"]["hair_brow_protection"]["passed"]
    assert audit["checks"]["alpha_integrity"]["passed"]


@pytest.mark.parametrize("eye_mode", ["closed", "wink", "heavy_bangs", "glasses", "side", "tiny"])
def test_eye_rig_safely_degrades_on_closed_occluded_and_edge_cases(eye_mode):
    sprite = _make_anime_chibi(eye_mode=eye_mode)
    rig = analyze_eye_rig(sprite, build_layers=True)
    assert not rig.can_animate, f"Expected safe degradation for {eye_mode}, got can_animate=True (conf={rig.confidence})"
    seq, plan, timeline = render_eye_sequence_for_sprite(
        sprite,
        state_spec={"id": 1, "key": "Normal", "blink": True, "eye_style": "natural"},
        palette={},
        n_frames=24,
        fps=20,
    )
    assert plan["will_blink"] is False
    assert len(seq) == 24
    ref = np.asarray(sprite)
    for idx, frame in enumerate(seq):
        assert np.array_equal(np.asarray(frame), ref), f"{eye_mode} frame {idx} modified pixels during safe degradation!"
    audit = audit_eye_animation(sprite, seq, [sprite.copy() for _ in range(24)], rig, timeline)
    assert audit["passed"]


def test_eye_rig_lru_cache_and_invalidation():
    s1 = _make_anime_chibi(iris_rgb=(80, 120, 230))
    s2 = _make_anime_chibi(iris_rgb=(210, 90, 150))
    r1a = get_cached_eye_rig(s1)
    r1b = get_cached_eye_rig(s1)
    r2 = get_cached_eye_rig(s2)
    assert r1a is r1b
    assert r2 is not r1a


def test_all_14_eye_expressions_and_timeline_frame_counts():
    sprite = _make_anime_chibi()
    rig = analyze_eye_rig(sprite, build_layers=True)
    assert rig.can_animate
    assert len(EYE_EXPRESSIONS) == 14

    for expr in EYE_EXPRESSIONS:
        frames, plan, _ = render_eye_sequence_for_sprite(
            sprite,
            state_spec={"id": 1, "key": "Normal", "blink": (expr != "original"), "eye_style": expr},
            palette={},
            n_frames=24,
            fps=20,
        )
        assert len(frames) == 24
        assert all(f.size == sprite.size and f.mode == "RGBA" for f in frames)
        if expr == "original":
            assert all(np.array_equal(np.asarray(f), np.asarray(sprite)) for f in frames)

    # Smooth multi-frame blink across 24 / 32 / 48 / 60 frames & 12 / 20 / 30 FPS
    for n_frames, fps in [(24, 20), (32, 20), (48, 20), (60, 30), (24, 12)]:
        samples = build_eye_timeline(n_frames=n_frames, fps=fps, expression="natural", blink_enabled=True, state_id=1)
        assert len(samples) == n_frames
        assert samples[0].avg_openness >= 0.99 and samples[-1].avg_openness >= 0.99
        active = [s.avg_openness for s in samples if s.avg_openness < 0.95]
        assert len(active) >= 3, f"Blink snapped too abruptly for {n_frames}f@{fps}fps: {active}"
        assert min(active) <= 0.15


def test_doll_and_normal_unified_pipeline_pass_body_moving_audit():
    sprite = _make_anime_chibi()
    rig = analyze_eye_rig(sprite, build_layers=True)
    assert rig.can_animate

    doll_with_eye = generate_frames(
        sprite,
        {"motion_mode": "doll", "motion_preset": "idle_breathe", "blink": True, "eye_style": "natural", "frame_count": 24, "fps": 20},
        {"key": "Normal", "id": 1},
    )
    doll_no_eye = generate_frames(
        sprite,
        {"motion_mode": "doll", "motion_preset": "idle_breathe", "blink": False, "eye_style": "original", "frame_count": 24, "fps": 20},
        {"key": "Normal", "id": 1},
    )
    timeline = build_eye_timeline(n_frames=24, fps=20, expression="natural", blink_enabled=True, state_id=1)
    assert len(doll_with_eye) == 24 and len(doll_no_eye) == 24
    assert np.array_equal(np.asarray(doll_with_eye[0]), np.asarray(doll_no_eye[0]))
    audit = audit_eye_animation(sprite, doll_with_eye, doll_no_eye, rig, timeline)
    assert audit["passed"], f"Doll body-moving audit failed: {audit['failed_checks']}"

    norm_with_eye = animate_sprite_frames(
        sprite,
        {"id": 1, "key": "Normal", "blink": True, "eye_style": "natural", "motion_preset": "idle_breathe"},
        {},
        n_frames=24,
        fps=20,
    )
    assert len(norm_with_eye) == 24
    assert ANIMATION_ENGINE_VERSION >= "v6"
    assert EYE_DETECTOR_VERSION == EYE_PIPELINE_VERSION and EYE_PIPELINE_VERSION >= "v5"


# ===========================================================================
# 2. Task C: External AI Closed-Eye Keyframe Workflow
# ===========================================================================

def test_eye_keyframe_prompts_pack_fusion_and_interpolation(tmp_path):
    sprite = _make_anime_chibi()
    rig = analyze_eye_rig(sprite, build_layers=True)
    assert rig.can_animate

    manifest = ProjectManifest(project_name="TestChibi", display_title="TestChibi")
    proj_dir = tmp_path / "proj"
    (proj_dir / "stickers_static").mkdir(parents=True)
    sprite.save(proj_dir / "stickers_static" / "01_Normal.png")

    # All 4 templates produce bilingual precision local-edit prompts
    assert set(EYE_KEYFRAME_TEMPLATES) == {"closed", "happy_closed", "wink", "half_closed"}
    for tpl in EYE_KEYFRAME_TEMPLATES:
        pr = build_eye_keyframe_prompt(manifest, "Normal", template=tpl)
        assert len(pr["prompt_zh"]) > 150 and "刘海" in pr["prompt_zh"] and ("不得" in pr["prompt_zh"] or "严禁" in pr["prompt_zh"])
        assert len(pr["prompt_en"]) > 150 and "bangs" in pr["prompt_en"].lower()

    # Mask + 4x zoom ZIP pack
    zbytes = build_eye_keyframe_pack_zip(proj_dir, manifest, ["Normal"])
    with zipfile.ZipFile(io.BytesIO(zbytes)) as zf:
        names = set(zf.namelist())
        assert any(n.endswith("01_original.png") for n in names)
        assert any(n.endswith("02_eye_edit_mask.png") for n in names)
        assert any(n.endswith("03_eye_zoom_4x.png") for n in names)
        assert any(n.endswith("04_prompt_zh.txt") for n in names)
        assert any(n.endswith("04_prompt_en.txt") for n in names)

    # Valid aligned closed keyframe -> accepted & fused ONLY inside eye region
    good_closed = _make_aligned_closed_keyframe(sprite)
    res_ok = validate_and_fuse_eye_keyframe(sprite, good_closed, rig=rig)
    assert res_ok.valid, f"Valid closed keyframe rejected: {res_ok}"
    fused = res_ok.fused_image
    assert isinstance(fused, Image.Image) and fused.size == sprite.size
    assert fused.getpixel((128, 210)) == sprite.getpixel((128, 210))

    # Reject completely mismatched silhouette
    bad_sil = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    ImageDraw.Draw(bad_sil).rectangle((10, 10, 80, 80), fill=(255, 0, 0, 255))
    assert not validate_and_fuse_eye_keyframe(sprite, bad_sil, rig=rig).valid

    # Reject unchanged open-eye no-op
    assert not validate_and_fuse_eye_keyframe(sprite, sprite.copy(), rig=rig).valid

    # Reject heavy body/hair mutation outside eyes
    mutated = good_closed.copy()
    ImageDraw.Draw(mutated).rectangle((60, 140, 196, 240), fill=(20, 240, 40, 255))
    assert not validate_and_fuse_eye_keyframe(sprite, mutated, rig=rig).valid

    # Multi-keyframe sweep interpolation (open+closed AND open+half+closed)
    half_kf = render_eye_frame(sprite, rig, left_openness=0.5, right_openness=0.5)
    mid2 = render_keyframe_eye_sweep(sprite, rig, closed_fused=fused, left_openness=0.45, right_openness=0.45)
    mid3 = render_keyframe_eye_sweep(sprite, rig, closed_fused=fused, half_fused=half_kf, left_openness=0.45, right_openness=0.45)
    open_chk = render_keyframe_eye_sweep(sprite, rig, closed_fused=fused, half_fused=half_kf, left_openness=1.0, right_openness=1.0)
    assert np.array_equal(np.asarray(open_chk), np.asarray(sprite))
    assert mid2.size == sprite.size and mid3.size == sprite.size


# ===========================================================================
# 3. Task D: Smart 17-State Pixel-Aware Expression Matching
# ===========================================================================

def test_smart_17_state_expression_matching_respects_pixels():
    open_rig = analyze_eye_rig(_make_anime_chibi(eye_mode="open"), build_layers=True)
    closed_rig = analyze_eye_rig(_make_anime_chibi(eye_mode="closed"), build_layers=True)
    wink_rig = analyze_eye_rig(_make_anime_chibi(eye_mode="wink"), build_layers=True)

    rec_norm = recommend_state_eye_expression({"key": "Normal"}, open_rig)
    assert rec_norm["blink"] is True and rec_norm["eye_style"] == "natural"

    rec_text = recommend_state_eye_expression({"key": "Text"}, open_rig)
    assert rec_text["eye_style"] in ("look_lr", "slight_gaze", "focus", "natural")

    for key in ("Normal", "Help", "Alternate", "Person", "Precision"):
        r_cl = recommend_state_eye_expression({"key": key}, closed_rig)
        assert r_cl["blink"] is False and r_cl["eye_style"] == "original"
        r_wk = recommend_state_eye_expression({"key": key}, wink_rig)
        assert r_wk["blink"] is False and r_wk["eye_style"] == "original"


# ===========================================================================
# 4. Task A: Modular 20-Style Pointer Art System (All 17 States × 6 Sizes)
# ===========================================================================

def test_all_20_pointer_styles_17_states_6_sizes_and_hotspot_lock():
    assert POINTER_VERSION >= 4
    assert len(LEGACY_POINTER_STYLES) == 8
    assert len(NEW_RC15_POINTER_STYLES) == 12
    assert len(VALID_POINTER_STYLES) == 20
    assert len(VALID_MOTIFS) == 23
    assert len(VALID_MATERIALS) == 7
    assert len(VALID_POINTER_MOTIONS) == 11
    assert len(POINTER_CATEGORIES) == 8

    pal = {
        "outline": "#3B2838",
        "fill": "#FFF8FC",
        "accent": "#FF7CA8",
        "accent_dark": "#D94A7C",
        "highlight": "#FFFFFF",
    }
    state_keys = [s["key"] for s in ProjectManifest().states]
    assert len(state_keys) == 17

    for sid in NEW_RC15_POINTER_STYLES:
        motif = POINTER_THEME_PRESETS[sid]["motif"]
        for sk in state_keys:
            for sz in (32, 48, 64, 96, 128, 256):
                img, hs = render_pointer_icon(sk, pal, style_name=sid, motif=motif, out_size=sz)
                assert img.mode == "RGBA" and img.size == (sz, sz)
                alpha = np.asarray(img)[:, :, 3]
                assert int((alpha > 20).sum()) > max(12, sz // 2), f"{sid}/{sk}@{sz} nearly empty"
                assert 0.0 <= hs[0] <= sz and 0.0 <= hs[1] <= sz

    for sid in LEGACY_POINTER_STYLES:
        motif = POINTER_THEME_PRESETS[sid]["motif"]
        for sk in state_keys:
            img, hs = render_pointer_icon(sk, pal, style_name=sid, motif=motif, out_size=64)
            assert img.mode == "RGBA" and img.size == (64, 64)
            assert int((np.asarray(img)[:, :, 3] > 20).sum()) > 30

    masks = {}
    for sid in NEW_RC15_POINTER_STYLES:
        img, _ = render_pointer_icon("Normal", pal, style_name=sid, motif="none", out_size=128)
        masks[sid] = np.asarray(img)[:, :, 3] > 32
    keys = list(masks.keys())
    for i in range(len(keys)):
        for j in range(i + 1, len(keys)):
            a, b = masks[keys[i]], masks[keys[j]]
            iou = float((a & b).sum()) / max(1, int((a | b).sum()))
            assert iou < 0.88, f"New styles {keys[i]} and {keys[j]} silhouettes too similar (IoU={iou:.3f})"


def test_pointer_motifs_materials_and_zero_hotspot_drift_motions():
    pal = {
        "outline": "#2B2244",
        "fill": "#F5F2FF",
        "accent": "#7C5CFF",
        "accent_dark": "#4F34B8",
        "highlight": "#FFFFFF",
    }
    for m in VALID_MOTIFS:
        img, _ = render_modular_pointer("Normal", pal, style_name="star_wand", motif=m, out_size=96)
        assert img.size == (96, 96) and np.asarray(img)[:, :, 3].max() == 255

    for mat in VALID_MATERIALS:
        img, _ = render_modular_pointer(
            "Normal", pal, style_name="ice_crystal", out_size=96,
            pointer_config={"material": mat},
        )
        assert img.size == (96, 96) and np.asarray(img)[:, :, 3].max() == 255

    for mot in VALID_POINTER_MOTIONS:
        hs_set = set()
        for angle in (0.0, 90.0, 180.0, 270.0):
            img, hs = render_modular_pointer(
                "Normal", pal, style_name="star_wand", out_size=128,
                spinner_angle_deg=angle,
                pointer_config={"pointer_motion": mot},
                enable_motion=(mot != "none"),
            )
            hs_set.add(hs)
            assert img.size == (128, 128)
        assert len(hs_set) == 1, f"Hotspot drifted during motion {mot}: {hs_set}"


# ===========================================================================
# 5. Service Integration: Keyframe Lifecycle, Pointer Config & RC14 Upgrade
# ===========================================================================

def test_service_eye_keyframes_pointer_config_and_rc14_upgrade(tmp_path):
    svc = StudioService(tmp_path / "projects")
    src = tmp_path / "ref.png"
    open_chibi = _make_anime_chibi()
    open_chibi.save(src)

    name = "rc15_full_flow"
    svc.init_project(name, src)
    svc.update_plan(name, {
        "pointer_style": "star_wand",
        "pointer_motif": "moon",
        "pointer_config": {
            "style_name": "star_wand",
            "shape": "star_wand",
            "material": "crystal",
            "motif": "moon",
            "pointer_motion": "sparkle",
        },
    })
    m_after_ptr = ProjectManifest.load(svc.project_dir(name))
    assert m_after_ptr.pointer_style == "star_wand"
    assert m_after_ptr.pointer_config["material"] == "crystal"
    svc.approve_stage(name, "planned", confirmed=True)

    sprites_dir = tmp_path / "sprites"
    sprites_dir.mkdir()
    for i in range(17):
        s = _make_anime_chibi(eye_mode="closed" if i in (13, 16) else "open")
        s.save(sprites_dir / f"{i + 1:02d}.png")

    svc.import_existing_17_sprites(name, sprites_dir, also_prepare_pilot=True)
    svc.approve_stage(name, "pilot_approved", confirmed=True)

    svc.build_static(name)
    svc.approve_stage(name, "static_approved", confirmed=True)

    summary = svc.get_all_states_eye_summary(name)
    by_key = {it["key"]: it for it in summary["states"]}
    assert by_key["Normal"]["status"] == "auto"
    assert by_key["Normal"]["reason_code"] == "auto_detected"
    assert by_key["Normal"]["will_blink"] is True
    assert by_key["Alternate"]["will_blink"] is False
    assert by_key["Person"]["will_blink"] is False

    card = svc.get_eye_keyframe_card(name, "Normal", template="closed")
    assert card["state_key"] == "Normal" and len(card["prompt_zh"]) > 150 and len(card["prompt_en"]) > 150
    pack_name, pack_bytes = svc.export_eye_keyframe_pack(name, ["Normal"])
    assert pack_name.endswith(".zip")
    with zipfile.ZipFile(io.BytesIO(pack_bytes)) as zf:
        assert any("02_eye_edit_mask.png" in n for n in zf.namelist())

    closed_path = tmp_path / "closed_normal.png"
    _make_aligned_closed_keyframe(open_chibi).save(closed_path, format="PNG")
    imp_res = svc.import_eye_keyframe(name, "Normal", closed_path, kind="closed")
    assert imp_res["valid"] is True and imp_res["before_b64"] and imp_res["after_b64"]
    by_key2 = {it["key"]: it for it in svc.get_all_states_eye_summary(name)["states"]}
    assert by_key2["Normal"]["status"] in ("eye_keyframe", "blink_sprite", "keyframe_valid")

    del_res = svc.delete_eye_keyframe(name, "Normal", kind="closed")
    assert del_res["removed"] is True

    # Simulate RC14 -> RC15 upgrade: project approved under older RC14 animation revision
    svc.build_animated(name)
    svc.approve_stage(name, "animated_approved", confirmed=True)
    m = ProjectManifest.load(svc.project_dir(name))
    m.gate_versions["animated_approved"] = "legacy-rc14-v5-rev"
    m.save(svc.project_dir(name))

    status_before = svc.get_project_status(name)
    assert status_before["valid_gates"]["static_approved"] is True
    assert status_before["valid_gates"]["animated_approved"] is False

    svc.build_animated(name)
    m_rebuilt = ProjectManifest.load(svc.project_dir(name))
    assert m_rebuilt.stage == "animated_ready"
    svc.approve_stage(name, "animated_approved", confirmed=True)
    assert svc.get_project_status(name)["valid_gates"]["animated_approved"] is True


# ===========================================================================
# 6. Web API Endpoints for Modular Pointer Preview & Eye Keyframes
# ===========================================================================

def test_web_api_rc15_pointer_catalog_preview_and_eye_keyframes(tmp_path):
    projects_root = tmp_path / "projects"
    svc = StudioService(projects_root)
    src = tmp_path / "ref.png"
    open_chibi = _make_anime_chibi()
    open_chibi.save(src)
    svc.init_project("web15", src)
    svc.approve_stage("web15", "planned", confirmed=True)
    sprites_dir = tmp_path / "sprites"
    sprites_dir.mkdir()
    for i in range(17):
        open_chibi.save(sprites_dir / f"{i + 1:02d}.png")
    svc.import_existing_17_sprites("web15", sprites_dir, also_prepare_pilot=True)
    svc.approve_stage("web15", "pilot_approved", confirmed=True)
    svc.build_static("web15")
    svc.approve_stage("web15", "static_approved", confirmed=True)

    srv = create_server(host="127.0.0.1", port=0, projects_root=projects_root)
    port = srv.server_address[1]
    base = f"http://127.0.0.1:{port}"
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        with urlopen(f"{base}/api/meta", timeout=15) as r:
            meta = json.loads(r.read())
        assert len(meta["styles"]["styles"]) == 20
        assert len(meta["styles"]["categories"]) == 8
        assert len(meta["styles"]["motifs"]) == 23
        assert len(meta["styles"]["materials"]) == 7
        assert len(meta["styles"]["pointer_motions"]) == 11
        token = meta["session_token"]

        with urlopen(
            f"{base}/api/style-preview?style=folding_fan&motif=sakura&material=watercolor&size=128&state=Normal&project=web15",
            timeout=15,
        ) as r:
            assert r.status == 200 and r.headers["Content-Type"] == "image/png"
            im = Image.open(io.BytesIO(r.read()))
            assert im.size == (128, 128)

        with urlopen(f"{base}/api/projects/web15/eye-keyframes?state=Normal&template=closed", timeout=15) as r:
            card = json.loads(r.read())
        assert card["state_key"] == "Normal" and "prompt_zh" in card

        with urlopen(f"{base}/api/projects/web15/eye-keyframes/pack.zip?states=Normal", timeout=15) as r:
            assert r.status == 200
            with zipfile.ZipFile(io.BytesIO(r.read())) as zf:
                assert len(zf.namelist()) >= 5

        import base64 as _b64
        closed_buf = io.BytesIO()
        _make_aligned_closed_keyframe(open_chibi).save(closed_buf, format="PNG")
        payload = json.dumps({
            "state": "Normal",
            "kind": "closed",
            "filename": "closed_normal.png",
            "image_b64": _b64.b64encode(closed_buf.getvalue()).decode("ascii"),
        }).encode("utf-8")
        req = Request(
            f"{base}/api/projects/web15/eye-keyframes/import",
            data=payload,
            headers={
                "Content-Type": "application/json",
                "X-Cursor-Studio-Token": token,
                "Origin": base,
            },
            method="POST",
        )
        with urlopen(req, timeout=20) as r:
            imp = json.loads(r.read())
        assert imp["valid"] is True and imp["before_b64"] and imp["after_b64"]
    finally:
        srv.shutdown()
        srv.server_close()
