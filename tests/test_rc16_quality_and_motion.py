"""
RC16 Comprehensive Automated Regression Suite (100% synthetic fixtures, zero private assets):
1. Multi-scale EyeRig detection, calibrated confidence, perturbation stability & bangs-grazed 3/4 eyes
2. Zero-residual eye closing, crisp half-blink & already-closed protection
3. Decoupled multi-second natural blink timeline & compact Windows RIFF ACON `seq ` deduplication
4. 51 distinct 17-state performance recipes, phase causality (gaze->head->hair), zero loop seam & rigid props
5. External AI motion keyframes (prompts, mask pack ZIP, validation + rework tips, regional interpolation)
6. Complete 20x17x6 pointer theme uniqueness (0 duplicates), hotspot-tip alignment & Character-Pointer Matcher
7. Tightened eye quality auditor & 11/11 mandatory negative controls
8. RC16 Web Workbench API endpoints (`/api/meta`, `/pointer-recommend`, `/performance-recommend`, `/motion-keyframes`)
"""

from __future__ import annotations

import hashlib
import io
import json
import sys
import urllib.request
import zipfile
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

from cursor_studio.core.eyes import (
    EYE_PIPELINE_VERSION,
    MOTION_KEYFRAME_TYPES,
    analyze_eye_rig,
    audit_eye_animation,
    build_eye_timeline,
    build_motion_keyframe_pack_zip,
    build_motion_keyframe_prompt,
    compute_natural_cycle_multiplier,
    render_eye_frame,
    render_motion_keyframe_sequence,
    run_negative_control_suite,
    validate_and_fuse_motion_keyframe,
)
from cursor_studio.core.live2d_animator import ANIMATION_ENGINE_VERSION
from cursor_studio.core.performance_director import (
    RECIPES_LIST,
    STATE_RECIPES,
    build_character_rig_context,
    precompute_coordinated_tracks,
    recommend_state_performance,
    render_coordinated_doll_frames,
    solve_periodic_spring_response,
)
from cursor_studio.core.pointer_engine import POINTER_VERSION, render_pointer_icon
from cursor_studio.core.pointers import (
    NEW_RC15_POINTER_STYLES,
    POINTER_THEME_PRESETS,
    VALID_POINTER_STYLES,
    recommend_pointer_themes_for_character,
)
from cursor_studio.core.verifier import verify_ani_structure, verify_ani_windows_runtime
from cursor_studio.core.win_packager import encode_ani_from_frames
from cursor_studio.schema import load_default_states
from cursor_studio.services import StudioService
from cursor_studio.web.server import WORKBENCH_REVISION, create_server


def _make_cel_chibi(
    size: int = 256,
    *,
    closed_eyes: bool = False,
    bangs_graze_left: bool = False,
    tilt_deg: float = 0.0,
    iris_rgb=(135, 92, 215),
    hair_rgb=(215, 220, 232),
    hand_shift_x: int = 0,
    solid_bg: bool = False,
) -> Image.Image:
    """Create a detailed synthetic cel-shaded anime chibi sprite with hair, bangs, blush, irises & held prop."""
    bg = (240, 240, 245, 255) if solid_bg else (0, 0, 0, 0)
    im = Image.new("RGBA", (256, 256), bg)
    d = ImageDraw.Draw(im)

    # Back hair & body/outfit
    d.ellipse([48, 30, 208, 178], fill=(*hair_rgb, 255), outline=(42, 36, 54, 255), width=3)
    d.rounded_rectangle([84, 152, 172, 238], radius=18, fill=(58, 66, 98, 255), outline=(32, 30, 44, 255), width=3)
    # Held rigid book/box prop at chest
    d.rounded_rectangle([94 + hand_shift_x, 176, 162 + hand_shift_x, 220], radius=6, fill=(198, 156, 108, 255), outline=(72, 48, 34, 255), width=2)
    # Face oval (warm porcelain skin)
    d.ellipse([70, 58, 186, 162], fill=(252, 226, 208, 255), outline=(92, 68, 62, 255), width=2)
    # Soft cheek blush
    d.ellipse([78, 128, 100, 140], fill=(250, 194, 188, 180))
    d.ellipse([156, 128, 178, 140], fill=(250, 194, 188, 180))
    # Mouth
    d.arc([118, 134, 138, 148], start=10, end=170, fill=(142, 86, 82, 255), width=2)

    # Eyes
    if closed_eyes:
        d.arc([86, 102, 114, 118], start=200, end=340, fill=(58, 42, 56, 255), width=3)
        d.arc([142, 102, 170, 118], start=200, end=340, fill=(58, 42, 56, 255), width=3)
    else:
        eye_specs = [(100, 108, 11 if not bangs_graze_left else 9, 12), (154, 108, 11, 12)]
        for cx, cy, rx, ry in eye_specs:
            # Sclera
            d.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=(252, 252, 255, 255))
            # Colored iris
            d.ellipse([cx - rx + 2, cy - ry + 2, cx + rx - 2, cy + ry - 1], fill=(*iris_rgb, 255))
            # Dark pupil center
            d.ellipse([cx - 4, cy - 4, cx + 4, cy + 5], fill=(42, 24, 68, 255))
            # Crisp catchlights
            d.ellipse([cx - 5, cy - 6, cx - 1, cy - 2], fill=(255, 255, 255, 255))
            # Upper eyelash arch
            d.arc([cx - rx - 1, cy - ry - 2, cx + rx + 1, cy + ry], start=190, end=350, fill=(48, 34, 52, 255), width=4)
            # Eyebrow strictly above
            d.arc([cx - rx, cy - ry - 14, cx + rx, cy - ry - 4], start=200, end=340, fill=(92, 84, 106, 255), width=2)

    # Forehead bangs (with optional left-eye grazing strand)
    bangs = [
        [(68, 62), (82, 92), (96, 60)],
        [(98, 56), (124, 96), (138, 56)],
        [(136, 56), (160, 92), (186, 62)],
    ]
    if bangs_graze_left:
        bangs.append([(74, 48), (90, 102), (98, 48)])
    for poly in bangs:
        d.polygon(poly, fill=(*hair_rgb, 255), outline=(120, 122, 140, 255))

    if abs(tilt_deg) > 0.1:
        im = im.rotate(tilt_deg, resample=Image.Resampling.BICUBIC)
    if size != 256:
        im = im.resize((size, size), Image.Resampling.LANCZOS)
    return im


def test_rc16_multiscale_eye_detection_calibrated_confidence_and_stability():
    assert EYE_PIPELINE_VERSION == "v6"
    assert ANIMATION_ENGINE_VERSION == "v7.1"
    assert POINTER_VERSION >= 5

    open_512 = _make_cel_chibi(512, bangs_graze_left=True, tilt_deg=4.0)
    open_256 = open_512.resize((256, 256), Image.Resampling.LANCZOS)
    closed_512 = _make_cel_chibi(512, closed_eyes=True)

    r512 = analyze_eye_rig(open_512, build_layers=True)
    r256 = analyze_eye_rig(open_256, build_layers=True)
    rc512 = analyze_eye_rig(closed_512, build_layers=False)

    assert r512.can_animate and r512.eyes_detected and r512.suitable_for_blink
    assert r256.can_animate and r256.eyes_detected
    # Confidence must be calibrated and NEVER flatly saturated at 0.98!
    assert 0.52 <= r512.confidence <= 0.95
    assert r512.scale_consensus >= 0.75
    # Already-closed sprite MUST be protected at 512px too (scale-normalized filter!)
    assert not rc512.can_animate and rc512.degraded

    # Perturbation stability across scaling, mild rotation, brightness, blur
    variants = [
        open_512.resize((384, 384), Image.Resampling.LANCZOS),
        open_512.rotate(2.5, resample=Image.Resampling.BICUBIC),
        open_512.rotate(-2.5, resample=Image.Resampling.BICUBIC),
        Image.merge("RGBA", (*ImageEnhance.Brightness(open_512.convert("RGB")).enhance(1.07).split(), open_512.split()[3])),
        open_512.filter(ImageFilter.GaussianBlur(radius=0.5)),
    ]
    for vim in variants:
        rv = analyze_eye_rig(vim, build_layers=False)
        assert rv.can_animate, f"Perturbation unexpectedly lost open eyes: {rv.reason_code}"


def test_rc16_zero_iris_residual_and_11_negative_controls():
    chibi = _make_cel_chibi(256)
    rig = analyze_eye_rig(chibi, build_layers=True)
    assert rig.can_animate and len(rig.layers) == 2

    tl = build_eye_timeline(24, 20, "natural", blink_enabled=True, state_id=1)
    base_frames = [chibi.copy() for _ in range(24)]
    anim_frames = [render_eye_frame(chibi, rig, left_openness=fs.left_openness, right_openness=fs.right_openness) for fs in tl]

    audit = audit_eye_animation(chibi, anim_frames, base_frames, rig, tl)
    assert audit["passed"], f"Positive audit failed: {audit['failed_checks']}"
    assert audit["status_category"] in ("animated_ok", "animated_suggest_keyframe")
    assert audit["checks"]["closed_pupil_residual"]["residual_ratio"] < 0.09

    # Mandatory 11-Case Negative Control Suite (Task N3)
    neg = run_negative_control_suite(chibi)
    assert neg["caught_count"] == 11 and neg["all_11_caught"], f"Negative controls missed: {neg}"


def test_rc16_decoupled_long_blink_timeline_and_compact_ani_seq(tmp_path: Path):
    mult = compute_natural_cycle_multiplier(24, 20, "natural", state_key="Normal")
    assert mult >= 3, "24f@20fps Normal should expand to >= 3.6s natural blink cycle"
    tl = build_eye_timeline(24 * mult, 20, "natural", state_key="Normal", state_id=1)
    assert len(tl) == 24 * mult
    # Deterministic repeatability
    assert tl == build_eye_timeline(24 * mult, 20, "natural", state_key="Normal", state_id=1)
    active = [f for f in tl if f.avg_openness < 0.99]
    assert 4 <= len(active) <= 14

    # Compact RIFF ACON seq encoding with SHA-256 frame deduplication
    base24 = [Image.new("RGBA", (256, 256), (20 + i * 5, 100, 180, 255)) for i in range(24)]
    frames_long = [base24[i % 24] for i in range(24 * mult)]
    raw_seq = encode_ani_from_frames(frames_long, (22.0, 14.0), fps=20, deduplicate=True)
    raw_naive = encode_ani_from_frames(frames_long, (22.0, 14.0), fps=20, deduplicate=False)
    assert len(raw_seq) < len(raw_naive) * 0.55

    ani_p = tmp_path / "long_natural.ani"
    ani_p.write_bytes(raw_seq)
    ok, info = verify_ani_structure(ani_p)
    assert ok is True
    assert info["uses_seq"] is True
    assert info["steps_total"] == 24 * mult
    assert info["frames_checked"] == 24

    rt_st, _ = verify_ani_windows_runtime(ani_p)
    if sys.platform == "win32":
        assert rt_st == "passed"
    else:
        assert rt_st == "skipped"


def test_rc16_51_performance_recipes_phase_causality_and_zero_seam():
    assert len(RECIPES_LIST) == 51
    assert len(STATE_RECIPES) == 17
    for sk, recs in STATE_RECIPES.items():
        assert len(recs) == 3, f"{sk} must have 3 distinct recipes"
        sigs = {(r.envelope, r.arm_mode, round(r.head_tilt_deg, 1), round(r.head_nod_y, 1), round(r.body_sway_x, 1), round(r.body_lift_y, 1)) for r in recs}
        assert len(sigs) == 3, f"{sk} recipes are not kinematically distinct"

    chibi = _make_cel_chibi(256)
    ctx = build_character_rig_context(chibi, {"key": "Help", "performance_recipe": "help_curious_tilt", "motion_strength": 100}, {})
    tr = precompute_coordinated_tracks(ctx, 24)
    # Periodic spring solver produces real phase lag with zero loop jump
    assert float(np.sqrt(np.mean(tr["hair_lag"] ** 2))) > 0.15
    assert abs(float(tr["hair_lag"][0])) < 1e-6
    sp_test = solve_periodic_spring_response(np.sin(np.linspace(0, 2 * np.pi, 32, endpoint=False)))
    assert abs(float(sp_test[0])) < 1e-6

    # Render 2 distinct Help recipes and verify genuine visual difference
    f_tilt = render_coordinated_doll_frames(chibi, {"key": "Help", "performance_recipe": "help_curious_tilt", "motion_strength": 100}, {}, n_frames=16, fps=20)
    f_think = render_coordinated_doll_frames(chibi, {"key": "Help", "performance_recipe": "help_lookup_think", "motion_strength": 100}, {}, n_frames=16, fps=20)
    assert len(f_tilt) == 16 and len(f_think) == 16
    assert np.array_equal(np.asarray(f_tilt[0]), np.asarray(chibi))
    mae = float(np.abs(np.asarray(f_tilt[8], dtype=np.int16) - np.asarray(f_think[8], dtype=np.int16)).mean())
    assert mae > 1.0

    # Plain-language recommendation (never exposes internal reason codes)
    rec = recommend_state_performance(_make_cel_chibi(256, closed_eyes=True), {"key": "Person", "pose_prompt": ""})
    assert "already_closed" not in rec["reason_zh"]
    assert "闭眼" in rec["reason_zh"]


def test_rc16_ai_motion_keyframes_validation_rework_and_interpolation(tmp_path: Path):
    orig = _make_cel_chibi(256, hand_shift_x=0)
    moved_hand = _make_cel_chibi(256, hand_shift_x=8)
    solid_bg = _make_cel_chibi(256, hand_shift_x=8, solid_bg=True)
    tiny_scale = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    tiny_scale.alpha_composite(orig.resize((120, 120), Image.Resampling.LANCZOS), (68, 68))

    # Valid localized hand/prop change passes!
    ok_res = validate_and_fuse_motion_keyframe(orig, moved_hand, kf_type="prop_action")
    assert ok_res.valid and ok_res.fused_image is not None

    # Solid background rejected with rework prompt!
    bad_bg = validate_and_fuse_motion_keyframe(orig, solid_bg, kf_type="pose_peak")
    assert not bad_bg.valid and bad_bg.reason_code == "no_transparency" and bad_bg.rework_prompt_zh

    # Wrong character scale rejected with rework prompt!
    bad_sc = validate_and_fuse_motion_keyframe(orig, tiny_scale, kf_type="pose_peak")
    assert not bad_sc.valid and bad_sc.reason_code == "proportion_mismatch" and bad_sc.rework_prompt_zh

    # Identical no-op rejected!
    noop = validate_and_fuse_motion_keyframe(orig, orig.copy(), kf_type="pose_peak")
    assert not noop.valid and noop.reason_code == "no_motion_change"

    # Regional flow-assisted interpolation produces clean sequence starting bit-identically at orig
    seq = render_motion_keyframe_sequence(orig, {"prop_action": ok_res.fused_image}, n_frames=8)
    assert len(seq) == 8
    assert np.array_equal(np.asarray(seq[0]), np.asarray(orig))


def test_rc16_all_20_x_17_pointers_zero_duplicates_and_character_matcher():
    states = [s["key"] for s in load_default_states()]
    fixed_pal = {"outline": "#1D2038", "fill": "#FAF2D6", "accent": "#8D7AE6", "accent_dark": "#5643A8", "highlight": "#FFFDF7"}
    # Check ALL 20 styles x ALL 17 states at 48px + key states at 32px for zero duplicates & valid hotspots
    for sz, state_subset in [(48, states), (32, ["Normal", "Busy", "Precision", "Text", "Unavailable", "Move", "Link"])]:
        for sk in state_subset:
            seen = {}
            for st in VALID_POINTER_STYLES:
                im, hs = render_pointer_icon(sk, fixed_pal, style_name=st, motif=POINTER_THEME_PRESETS.get(st, {}).get("motif", "star"), out_size=sz)
                h = hashlib.sha256(im.tobytes()).hexdigest()
                assert h not in seen, f"Duplicate pointer at {sz}px {sk}: {seen[h]} == {st}"
                seen[h] = st
                assert 0 <= hs[0] < sz and 0 <= hs[1] < sz

    # Character-Pointer Art Matcher
    witch_chibi = _make_cel_chibi(256)
    rec = recommend_pointer_themes_for_character(witch_chibi, character_notes="silver hair witch with magic wand")
    assert len(rec["recommended_themes"]) == 3
    assert len(rec["palettes"]) == 5
    assert rec["recommended_themes"][0]["style"] == "star_wand"


def test_rc16_web_api_new_endpoints(tmp_path: Path):
    svc = StudioService(projects_root=tmp_path)
    src = tmp_path / "chibi.png"
    _make_cel_chibi(256).save(src)
    svc.init_project("rc16_api", src, pointer_style="star_wand", motif="star")
    # Also place 01_Normal static sticker so motion-keyframes card works
    sp_dir = svc.project_dir("rc16_api") / "stickers_static"
    sp_dir.mkdir(parents=True, exist_ok=True)
    _make_cel_chibi(256).save(sp_dir / "01_Normal.png")

    srv = create_server(host="127.0.0.1", port=0, projects_root=tmp_path)
    port = srv.server_address[1]
    import threading
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        base = f"http://127.0.0.1:{port}"
        with urllib.request.urlopen(f"{base}/api/health") as r:
            h = json.loads(r.read().decode("utf-8"))
            assert h["workbench"] == WORKBENCH_REVISION
        with urllib.request.urlopen(f"{base}/api/meta") as r:
            meta = json.loads(r.read().decode("utf-8"))
            assert meta["performance_recipes"]["total_recipes"] == 51
            assert "balanced" in meta["layout_modes"]
        with urllib.request.urlopen(f"{base}/api/projects/rc16_api/pointer-recommend") as r:
            pr = json.loads(r.read().decode("utf-8"))
            assert len(pr["recommended_themes"]) == 3 and len(pr["palettes"]) == 5
        with urllib.request.urlopen(f"{base}/api/projects/rc16_api/performance-recommend?state=Normal") as r:
            perf = json.loads(r.read().decode("utf-8"))
            assert "Normal" in perf["recommendations"]
        with urllib.request.urlopen(f"{base}/api/projects/rc16_api/motion-keyframes?state=Normal&type=pose_peak&lang=zh") as r:
            mk = json.loads(r.read().decode("utf-8"))
            assert mk["kf_type"] == "pose_peak" and mk["prompt"]
        with urllib.request.urlopen(f"{base}/api/projects/rc16_api/motion-keyframes/pack.zip?state=Normal&type=pose_peak&lang=zh") as r:
            zf = zipfile.ZipFile(io.BytesIO(r.read()))
            assert "01_original.png" in zf.namelist() and "02_motion_edit_mask.png" in zf.namelist()
    finally:
        srv.shutdown()
        srv.server_close()


def test_recipe_gaze_changes_pixels_and_respects_protection(monkeypatch):
    from cursor_studio.core import performance_director as director
    from cursor_studio.core.eyes.compositor import effective_expression
    sprite = _make_cel_chibi()
    state = dict(key="Normal", performance_recipe="normal_look_around", blink=True,
                 motion_strength=100, eye_style="natural")
    assert effective_expression(dict(state, eye_expression="slow")) == "natural"
    assert effective_expression({"eye_style": "auto"}, "slow") == "slow"

    def run(blink):
        frames = render_coordinated_doll_frames(sprite, dict(state, blink=blink), {},
                                                n_frames=12, fps=12, out_size=256)
        return [im.tobytes() for im in frames]

    moving, protected = run(True), run(False)
    original = director.precompute_coordinated_tracks

    def disable(*args, **kwargs):
        tracks = original(*args, **kwargs)
        tracks["gaze_lead"] *= 0
        return tracks

    monkeypatch.setattr(director, "precompute_coordinated_tracks", disable)
    fixed = run(True)
    assert moving[0] == fixed[0]
    assert moving != fixed
    assert protected == run(False)


def test_mixed_length_gallery(tmp_path):
    from cursor_studio.services.gallery import save_track, track_length
    states = [{"key": "Normal"}, {"key": "Help"}]
    for st, count in zip(states, (96, 24)):
        save_track(tmp_path, st["key"], "combo", [_make_cel_chibi(64)] * count)
    assert track_length(tmp_path, states, 24) == 96
