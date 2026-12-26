"""RC5 human-walkthrough UX & quality convergence regressions:
- Dark-brown / black iris face-enclosed eye detection + colored-skin fallback + asymmetric guard
- sheet3 slot-6 `raw/blink_Normal.png` feathered eye-ROI compositing, prop-preservation, IoU safety guard & override precedence
- Static PNG & Animated GIF sticker pack ZIP downloads + 17-state eye summary API
- Prompt/validator punctuation & bilingual polish, long-title pilot preview, and Web Stage 0-4 UX contracts
"""

from __future__ import annotations

import io
import json
import threading
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw
import pytest

from cursor_studio.core.live2d_animator import (
    animate_sprite_frames,
    apply_eye_blink,
    composite_blink_reference,
    detect_eyes_universal,
)
from cursor_studio.core.preview_builder import render_pilot_preview
from cursor_studio.core.quick_variants import generate_demo_mascot_image
from cursor_studio.paths import get_web_static_dir
from cursor_studio.prompts import validate_character_analysis_json
from cursor_studio.prompts.engine import build_character_analysis_card
from cursor_studio.schema import ProjectManifest
from cursor_studio.services import StudioService
from cursor_studio.web.server import create_server


def _draw_synthetic_chibi(
    size: int = 256,
    skin_rgb=(252, 232, 218),
    hair_rgb=(54, 42, 38),
    iris_rgb=(112, 82, 74),
    closed_eyes: bool = False,
    hand_prop_rgb=(220, 50, 50),
) -> Image.Image:
    """Draw a clean synthetic anime chibi bust with bangs, eyebrows, eyes, mouth, and a hand prop."""
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    s = size / 256.0
    # Hair backdrop
    d.ellipse([int(52 * s), int(22 * s), int(204 * s), int(196 * s)], fill=(*hair_rgb, 255), outline=(25, 28, 45, 255), width=max(2, int(3 * s)))
    # Face interior
    d.ellipse([int(78 * s), int(62 * s), int(178 * s), int(162 * s)], fill=(*skin_rgb, 255), outline=(25, 28, 45, 255), width=max(2, int(2 * s)))
    # Dark bangs overhanging forehead (the exact trap that broke dark-iris detection before RC5!)
    d.polygon([(int(74 * s), int(50 * s)), (int(182 * s), int(50 * s)), (int(172 * s), int(92 * s)), (int(142 * s), int(84 * s)), (int(128 * s), int(94 * s)), (int(108 * s), int(84 * s)), (int(84 * s), int(92 * s))], fill=(*hair_rgb, 255))
    # Eyebrows
    d.line([(int(96 * s), int(98 * s)), (int(116 * s), int(98 * s))], fill=(*hair_rgb, 255), width=max(2, int(2 * s)))
    d.line([(int(140 * s), int(98 * s)), (int(160 * s), int(98 * s))], fill=(*hair_rgb, 255), width=max(2, int(2 * s)))

    if closed_eyes:
        # Serene closed-eye horizontal arcs in distinct deep slate-navy
        d.line([(int(96 * s), int(116 * s)), (int(116 * s), int(116 * s))], fill=(28, 36, 58, 255), width=max(3, int(3 * s)))
        d.line([(int(140 * s), int(116 * s)), (int(160 * s), int(116 * s))], fill=(28, 36, 58, 255), width=max(3, int(3 * s)))
    else:
        # Left & right irises + tiny white specular highlights
        for cx in (106, 150):
            d.ellipse([int((cx - 8) * s), int(108 * s), int((cx + 8) * s), int(124 * s)], fill=(*iris_rgb, 255), outline=(30, 24, 24, 255), width=max(1, int(2 * s)))
            d.ellipse([int((cx - 3) * s), int(111 * s), int((cx + 1) * s), int(115 * s)], fill=(255, 255, 255, 255))

    # Small mouth
    d.line([(int(122 * s), int(142 * s)), (int(134 * s), int(142 * s))], fill=(185, 110, 105, 255), width=max(2, int(2 * s)))
    # Torso & bright hand prop (e.g. red plum blossom)
    d.rounded_rectangle([int(72 * s), int(162 * s), int(184 * s), int(236 * s)], radius=int(24 * s), fill=(235, 242, 250, 255), outline=(25, 28, 45, 255), width=max(2, int(3 * s)))
    d.ellipse([int(116 * s), int(186 * s), int(140 * s), int(210 * s)], fill=(*hand_prop_rgb, 255), outline=(25, 28, 45, 255), width=max(1, int(2 * s)))
    return im


def test_dark_iris_eye_detection_and_colored_mascot_fallback(tmp_path: Path):
    # 1. Dark-brown iris chibi with dark-brown hair bangs (like Snow Plum)
    dark_brown = _draw_synthetic_chibi(iris_rgb=(112, 82, 74))
    eyes_db = detect_eyes_universal(dark_brown, eye_hint_rgb=[112, 82, 74])
    assert len(eyes_db) == 2
    (lx, ly, lrx, lry), (rx, ry, rrx, rry) = eyes_db
    assert abs(lx - 106.0) <= 4.0 and abs(ly - 116.0) <= 4.0
    assert abs(rx - 150.0) <= 4.0 and abs(ry - 116.0) <= 4.0
    assert 0.6 <= (lry / max(1.0, rry)) <= 1.6

    # 2. Pure black iris chibi with black hair bangs
    black_iris = _draw_synthetic_chibi(hair_rgb=(24, 24, 28), iris_rgb=(26, 26, 30))
    eyes_bk = detect_eyes_universal(black_iris, eye_hint_rgb=[26, 26, 30])
    assert len(eyes_bk) == 2
    assert abs(eyes_bk[0][0] - 106.0) <= 4.0 and abs(eyes_bk[1][0] - 150.0) <= 4.0

    # 3. Colored/non-pale mascot (Pass 2 fallback: teal-blue robot/alien face with amber eyes)
    blue_mascot = _draw_synthetic_chibi(skin_rgb=(70, 145, 195), hair_rgb=(32, 65, 110), iris_rgb=(240, 180, 40))
    eyes_bm = detect_eyes_universal(blue_mascot, eye_hint_rgb=[240, 180, 40])
    assert len(eyes_bm) == 2
    assert abs(eyes_bm[0][0] - 106.0) <= 5.0 and abs(eyes_bm[1][0] - 150.0) <= 5.0

    # 4. Existing StarFox demo mascot stays 100% accurate
    demo_p = generate_demo_mascot_image(tmp_path / "demo.png", size=256)
    with Image.open(demo_p) as dm:
        eyes_dm = detect_eyes_universal(dm.convert("RGBA"))
    assert len(eyes_dm) == 2
    assert abs(eyes_dm[0][1] - eyes_dm[1][1]) <= 3.0

    # 5. Blink rendering works cleanly on dark-iris detection
    blinked = apply_eye_blink(dark_brown, eyes_db, 1.0)
    assert blinked.size == (256, 256)
    # Center of open iris was dark brown; after full blink upper region turns warm skin tone
    arr_open = np.array(dark_brown)
    arr_shut = np.array(blinked)
    assert not np.array_equal(arr_open[108:124, 98:114], arr_shut[108:124, 98:114])


def test_sheet3_blink_normal_reference_wiring_and_iou_guard(tmp_path: Path):
    svc = StudioService(projects_root=tmp_path)
    open_chibi = _draw_synthetic_chibi(size=256, closed_eyes=False, hand_prop_rgb=(230, 35, 35))
    # sheet3 slot 6 has closed eyes AND a different hand prop color (blue) to verify ONLY eye ROI is composited!
    blink_chibi = _draw_synthetic_chibi(size=256, closed_eyes=True, hand_prop_rgb=(30, 120, 235))

    src_p = tmp_path / "ref.png"
    open_chibi.save(src_p)
    svc.init_project("blink_wire", src_p, n_frames=8, fps=12)
    svc.update_plan("blink_wire", {"palette": {"chroma_bg": "#00FF00", "eye_hint_rgb": [112, 82, 74]}})
    svc.approve_stage("blink_wire", "planned", confirmed=True)

    # Import 2x1 pilot
    pilot = Image.new("RGBA", (600, 300), (0, 255, 0, 255))
    pilot.alpha_composite(open_chibi.resize((220, 220)), (40, 40))
    pilot.alpha_composite(open_chibi.resize((220, 220)), (340, 40))
    pilot_p = tmp_path / "pilot.png"
    pilot.save(pilot_p)
    svc.import_pilot_sheet("blink_wire", pilot_p)
    svc.approve_stage("blink_wire", "pilot_approved", confirmed=True)

    # Import 3x2 sheet1, sheet2, sheet3 (slot 6 of sheet3 = blink_chibi)
    def _make_sheet(cells, out_p: Path):
        sh = Image.new("RGBA", (900, 600), (0, 255, 0, 255))
        for idx, cell_im in enumerate(cells):
            r, c = divmod(idx, 3)
            sh.alpha_composite(cell_im.resize((220, 220)), (c * 300 + 40, r * 300 + 40))
        sh.save(out_p)
        return out_p

    s1 = _make_sheet([open_chibi] * 6, tmp_path / "s1.png")
    s2 = _make_sheet([open_chibi] * 6, tmp_path / "s2.png")
    s3 = _make_sheet([open_chibi] * 5 + [blink_chibi], tmp_path / "s3.png")

    svc.import_static_sheet("blink_wire", "sheet1", s1)
    svc.import_static_sheet("blink_wire", "sheet2", s2)
    res3 = svc.import_static_sheet("blink_wire", "sheet3", s3)
    assert res3.get("blink_reference") == "raw/blink_Normal.png"
    pdir = svc.project_dir("blink_wire")
    assert (pdir / "raw" / "blink_Normal.png").is_file()

    # Check direct feathered eye-ROI composite: eye region uses blink_chibi, hand prop stays RED (from open_chibi)!
    eyes = detect_eyes_universal(open_chibi, [112, 82, 74])
    comp = composite_blink_reference(open_chibi, blink_chibi, eyes=eyes)
    assert comp is not None
    comp_arr = np.array(comp)
    # Hand prop center (128, 198) MUST remain bright red (not turned blue from blink_chibi!)
    pr, pg, pb = comp_arr[198, 128, :3]
    assert pr > 180 and pb < 80, f"Hand prop flickered! got RGB=({pr},{pg},{pb})"
    # Left eye center upper lid (106, 111) should now match warm skin from blink_chibi rather than dark iris!
    er, eg, eb = comp_arr[111, 106, :3]
    assert er > 210 and eg > 190, f"Blink reference eye ROI was not composited! got RGB=({er},{eg},{eb})"

    # IoU safety guard: wildly misaligned silhouette MUST be ignored (returns None)
    shifted = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    shifted.alpha_composite(blink_chibi.resize((90, 90)), (8, 8))
    assert composite_blink_reference(open_chibi, shifted, eyes=eyes) is None

    # End-to-end build_animated uses blink_Normal.png and records blink_references in status & eye summary
    svc.build_static("blink_wire")
    svc.approve_stage("blink_wire", "static_approved", confirmed=True)
    m = ProjectManifest.load(pdir)
    rev_with_blink = m.compute_animated_revision(pdir)

    # Removing raw/blink_Normal.png changes animated revision (proving cache invalidation!)
    blink_bak = (pdir / "raw" / "blink_Normal.png").read_bytes()
    (pdir / "raw" / "blink_Normal.png").unlink()
    rev_without_blink = m.compute_animated_revision(pdir)
    assert rev_with_blink != rev_without_blink
    (pdir / "raw" / "blink_Normal.png").write_bytes(blink_bak)

    a_res = svc.build_animated("blink_wire")
    assert a_res["stage"] == "animated_ready"
    st = svc.get_project_status("blink_wire")
    assert "Normal" in st["blink_references"]
    assert st["raw_sheets_imported"] == ["sheet1", "sheet2", "sheet3"]

    # Manual eye_override takes precedence over blink_sprite inside animate_sprite_frames
    st_spec = {"motion_preset": "idle_breathe", "particle": "none", "blink": True}
    pal = {"outline": "#1D2038"}
    frames_ref = animate_sprite_frames(open_chibi, st_spec, pal, n_frames=8, blink_sprite=blink_chibi)
    frames_ovr = animate_sprite_frames(open_chibi, st_spec, pal, n_frames=8, eye_override=[[106, 116, 8, 8], [150, 116, 8, 8]], blink_sprite=blink_chibi)
    # Blink center is round(8 * 0.72) = 6; manual override renders synthetic lash arc so frame 6 differs from blink_sprite
    assert not np.array_equal(np.array(frames_ref[6]), np.array(frames_ovr[6]))

    # The animation engine version invalidates older ANI output independently of static output.
    m2 = ProjectManifest.load(pdir)
    text_st = next(s for s in m2.states if s["key"] == "Text")
    busy_st = next(s for s in m2.states if s["key"] == "Busy")
    fp_text_anim = svc._state_package_fingerprint(pdir, m2, text_st, "animated", "C")
    # Legacy RC4 fingerprint (without eye_detector) MUST differ for blink=True animated states
    from cursor_studio.schema import sha256_dict, sha256_file
    legacy_text_fp = sha256_dict({
        "sprite": sha256_file(svc._sticker_path(pdir, text_st)),
        "bframe": "",
        "mode": "animated",
        "preset": "C",
        "style": m2.pointer_style,
        "motif": m2.motif,
        "palette": m2.palette,
        "motion": text_st.get("motion_preset"),
        "particle": text_st.get("particle"),
        "blink": True,
        "eye_override": None,
        "fps": m2.fps,
        "n_frames": m2.n_frames,
    })
    assert fp_text_anim != legacy_text_fp
    # The anchored motion rig changes non-blinking states too. Static output stays compatible.
    legacy_busy_fp = sha256_dict({
        "sprite": sha256_file(svc._sticker_path(pdir, busy_st)),
        "bframe": "",
        "mode": "animated",
        "preset": "C",
        "style": m2.pointer_style,
        "motif": m2.motif,
        "palette": m2.palette,
        "motion": busy_st.get("motion_preset"),
        "particle": busy_st.get("particle"),
        "blink": False,
        "eye_override": None,
        "fps": m2.fps,
        "n_frames": m2.n_frames,
    })
    assert svc._state_package_fingerprint(pdir, m2, busy_st, "animated", "C") != legacy_busy_fp
    legacy_text_static_fp = sha256_dict({
        "sprite": sha256_file(svc._sticker_path(pdir, text_st)),
        "bframe": "",
        "mode": "static",
        "preset": "C",
        "style": m2.pointer_style,
        "motif": m2.motif,
        "palette": m2.palette,
        "motion": "static",
        "particle": "none",
        "blink": False,
        "eye_override": None,
        "fps": m2.fps,
        "n_frames": m2.n_frames,
    })
    assert svc._state_package_fingerprint(pdir, m2, text_st, "static", "C") == legacy_text_static_fp


def test_sticker_pack_zip_downloads_and_eye_summary_web_api(tmp_path: Path, finish_static_quick):
    svc = StudioService(projects_root=tmp_path)
    mascot = generate_demo_mascot_image(tmp_path / "m.png", size=192)
    svc.run_quick_single_image(
        mascot,
        "rc5_api_test",
        presets=["C"],
        platforms=["windows"],
        animated=False,
        include_pointer_only=False,
    )
    svc.update_plan("rc5_api_test", {"n_frames": 4, "fps": 12})
    finish_static_quick(svc, "rc5_api_test")
    svc.build_animated("rc5_api_test")

    server = create_server("127.0.0.1", 0, projects_root=tmp_path)
    port = server.server_address[1]
    th = threading.Thread(target=server.serve_forever, daemon=True)
    th.start()
    base = f"http://127.0.0.1:{port}"
    try:
        # 1. Project status exposes static & animated sticker counts and relative dirs
        with urllib.request.urlopen(f"{base}/api/projects/rc5_api_test") as r:
            st = json.loads(r.read().decode("utf-8"))
        assert st["exports"]["static_stickers_count"] == 17
        assert st["exports"]["animated_stickers_count"] == 17
        assert st["exports"]["static_stickers_rel"] == "rc5_api_test/stickers_static"
        assert st["exports"]["animated_stickers_rel"] == "rc5_api_test/stickers_animated"

        # 2. 17-state eye summary endpoint
        with urllib.request.urlopen(f"{base}/api/projects/rc5_api_test/eyes") as r:
            eye_sum = json.loads(r.read().decode("utf-8"))
        assert eye_sum["blink_total"] == 8
        assert eye_sum["blink_ready"] == 8
        assert eye_sum["missing_blink_states"] == []
        assert len(eye_sum["states"]) == 17

        # 3. Static 17-PNG sticker pack ZIP download
        with urllib.request.urlopen(f"{base}/api/projects/rc5_api_test/download/stickers-static.zip") as r:
            assert r.status == 200
            zbytes = r.read()
        with zipfile.ZipFile(io.BytesIO(zbytes), "r") as zf:
            assert zf.testzip() is None
            names = sorted(zf.namelist())
            assert len(names) == 17
            assert names[0] == "stickers_static/01_Normal.png"
            with Image.open(io.BytesIO(zf.read(names[0]))) as im:
                assert im.format == "PNG"

        # 4. Animated 17-GIF sticker pack: blocked (409) before Gate 4, explicit ?draft=1 allowed, formal 200 after Gate 4
        with pytest.raises(urllib.error.HTTPError) as e_unapp:
            urllib.request.urlopen(f"{base}/api/projects/rc5_api_test/download/stickers-animated.zip")
        assert e_unapp.value.code == 409

        with urllib.request.urlopen(f"{base}/api/projects/rc5_api_test/download/stickers-animated.zip?draft=1") as r:
            assert r.status == 200
            draft_bytes = r.read()
        with zipfile.ZipFile(io.BytesIO(draft_bytes), "r") as zf:
            assert "DRAFT_NOTICE.txt" in zf.namelist()
            assert len([n for n in zf.namelist() if n.endswith(".gif")]) == 17

        svc.approve_stage("rc5_api_test", "animated_approved", confirmed=True)
        with urllib.request.urlopen(f"{base}/api/projects/rc5_api_test/download/stickers-animated.zip") as r:
            assert r.status == 200
            azbytes = r.read()
        with zipfile.ZipFile(io.BytesIO(azbytes), "r") as zf:
            assert zf.testzip() is None
            names = sorted(zf.namelist())
            assert len(names) == 17
            assert names[0] == "stickers_animated/01_Normal.gif"
            with Image.open(io.BytesIO(zf.read(names[0]))) as im:
                assert im.format == "GIF" and getattr(im, "n_frames", 1) == 4
    finally:
        server.shutdown()
        server.server_close()


def test_rc5_prompt_preview_punctuation_and_web_ux_contracts(tmp_path: Path):
    # 1. Analysis validator strips trailing Chinese period before joining summary + notes
    _, updates = validate_character_analysis_json(
        {"character_summary": "霜华古风仙子，蓝白罗裙。", "character_notes": "保持深灰蓝粗描边"},
        valid_state_keys=["Normal", "Busy"],
    )
    assert "。；" not in updates["character_notes"]
    assert updates["character_notes"] == "霜华古风仙子，蓝白罗裙；保持深灰蓝粗描边"

    # 2. English analysis prompt has clean English schema example (no Chinese fox text)
    m = ProjectManifest(project_name="p", ascii_name="p", display_title="Test")
    card = build_character_analysis_card(m)
    assert "星狐" not in card.prompt_en
    assert "star fox mascot" in card.prompt_en.lower()

    # 3. Pilot preview scales long Chinese title cleanly without raising
    sample = Image.new("RGBA", (256, 256), (100, 140, 220, 255))
    out_p = render_pilot_preview(
        [("#01 Normal", sample), ("#04 Busy", sample)],
        "晴空小狐 · 超长中文角色标题自适应缩放测试不会裁切边界",
        tmp_path / "pilot_long_title.png",
    )
    assert out_p.is_file() and out_p.stat().st_size > 1000

    # 4. Web Workbench RC5 UX contracts
    html = (get_web_static_dir() / "index.html").read_text(encoding="utf-8")
    # Rework drawer MUST be placed AFTER static-preview-area and BEFORE static-cards!
    pos_preview = html.index('id="static-preview-area"')
    pos_drawer = html.index('id="rework-drawer"')
    pos_cards = html.index('id="static-cards"')
    assert pos_preview < pos_drawer < pos_cards

    for token in (
        "let HS_REQ_ID = 0;",
        "function targetTabForStage(",
        "function updateStageUi(",
        "function loadEyeSummary(",
        'id="eye-summary-chips"',
        'id="plan-states-drawer"',
        'id="pilot-bottom-gate"',
        'id="static-bottom-gate"',
        'id="btn-copy-rework"',
        "/download/stickers-static.zip",
        "/download/stickers-animated.zip",
        "position: sticky;",
        'id="sheet-layout"',
        'id="sheet-key-sel"',
        "refreshSheetMenu(true)",
        "missingSheetKeys()[0]",
        'id="image-check"',
    ):
        assert token in html, f"Expected RC5 Web UX token missing from index.html: {token}"
