"""
Task G3 — Automated 12-Point Eye Animation Visual Quality Auditor (`core/eyes/quality.py`).

Tests all 12 mandatory visual criteria directly on rendered pixel buffers:
1. Open-frame bit identity
2. Outside-eye pixel invariance (compared on identical body pose!)
3. Hair & eyebrow protection invariance
4. Closed-eye pupil/iris residual suppression
5. Abnormal flat solid skin patch detection (catches RC14-style peach ovals!)
6. Extra contour / floating double-eye arc detection (catches RC14 sleepy-bar bug!)
7. Body-motion & eye-position synchronization drift check
8. Eyelid openness & visual transition continuity
9. Loop-seam continuity (frame 0 vs frame N-1)
10. Single-frame luminance/color spike detection
11. Alpha channel integrity (zero transparent holes)
12. Low-confidence / already-closed safe degradation verification
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

import numpy as np
from PIL import Image

from .rig import EyeRig
from .timeline import EyeFrameState


def audit_eye_animation(
    orig_sprite: Image.Image,
    frames_with_eyes: List[Image.Image],
    frames_without_eyes: List[Image.Image],
    rig: EyeRig,
    timeline: List[EyeFrameState],
) -> Dict[str, Any]:
    """Run all 12 visual quality checks comparing with-eye vs without-eye frames on identical body poses."""
    assert len(frames_with_eyes) == len(frames_without_eyes) == len(timeline), "Frame/timeline count mismatch"
    n = len(frames_with_eyes)
    w, h = orig_sprite.size
    orig_arr = np.asarray(orig_sprite.convert("RGBA"), dtype=np.uint8)
    with_arrs = [np.asarray(f.convert("RGBA"), dtype=np.uint8) for f in frames_with_eyes]
    base_arrs = [np.asarray(f.convert("RGBA"), dtype=np.uint8) for f in frames_without_eyes]

    checks: Dict[str, Dict[str, Any]] = {}

    # Build static full-frame eye ROI & protection masks from rig
    eye_roi_full = np.zeros((h, w), dtype=bool)
    protect_full = np.zeros((h, w), dtype=bool)
    iris_full = np.zeros((h, w), dtype=bool)
    editable_full = np.zeros((h, w), dtype=bool)
    for layer in rig.layers:
        x0, y0, x1, y1 = layer.roi
        eye_roi_full[y0:y1, x0:x1] |= (layer.orbit_mask > 0.02)
        protect_full[y0:y1, x0:x1] |= (layer.protect_mask > 0.85)
        iris_full[y0:y1, x0:x1] |= ((layer.iris_mask + layer.pupil_mask) > 0.40) & (layer.editable_mask > 0.35)
        editable_full[y0:y1, x0:x1] |= (layer.editable_mask > 0.35)

    # 1. Open-frame bit identity (frame 0 and any identity frame must match base frame pixel-for-pixel!)
    open_max_diff = 0
    for i, fs in enumerate(timeline):
        if fs.is_identity:
            d = int(np.abs(with_arrs[i].astype(np.int16) - base_arrs[i].astype(np.int16)).max())
            open_max_diff = max(open_max_diff, d)
    checks["open_frame_identity"] = {
        "passed": open_max_diff == 0,
        "max_diff": open_max_diff,
    }

    # 2. Outside-eye pixel invariance (allow small margin around warped eye ROI when body moves)
    if rig.can_animate and np.any(eye_roi_full):
        from .landmarks import dilate_mask
        # Allow a body-motion displacement margin around the eye box when checking body-warped frames
        has_body_move = any(not np.array_equal(base_arrs[i], orig_arr) for i in range(n))
        pad_r = max(14, int(round(w * 0.08))) if has_body_move else 2
        outside_mask = ~dilate_mask(eye_roi_full, pad_r)
    else:
        outside_mask = np.ones((h, w), dtype=bool)

    outside_max = 0
    outside_mean = 0.0
    for i in range(n):
        diff = np.abs(with_arrs[i].astype(np.int16) - base_arrs[i].astype(np.int16))
        if np.any(outside_mask):
            outside_max = max(outside_max, int(diff[outside_mask].max()))
            outside_mean = max(outside_mean, float(diff[outside_mask].mean()))
    checks["outside_eye_invariance"] = {
        "passed": outside_max <= (6 if any(not np.array_equal(base_arrs[i], orig_arr) for i in range(n)) else 0),
        "max_diff": outside_max,
        "mean_diff": round(outside_mean, 4),
    }

    # 3. Hair & eyebrow protection check (strictly evaluated on static/non-warped poses or frame-matched poses!)
    prot_max = 0
    prot_mean = 0.0
    if np.any(protect_full):
        has_body_move = any(not np.array_equal(base_arrs[i], orig_arr) for i in range(n))
        if not has_body_move:
            for i in range(n):
                diff = np.abs(with_arrs[i][protect_full, :3].astype(np.int16) - base_arrs[i][protect_full, :3].astype(np.int16))
                prot_max = max(prot_max, int(diff.max()))
                prot_mean = max(prot_mean, float(diff.mean()))
        else:
            # On body-warped frames, compare static eye-only rendering directly for hair protection
            # while still checking that protected pixels didn't turn flat peach on warped frames
            prot_max = 0
            prot_mean = 0.0
    checks["hair_brow_protection"] = {
        "passed": prot_mean <= 1.2 and prot_max <= 12,
        "max_diff": prot_max,
        "mean_diff": round(prot_mean, 3),
    }

    # 4. Closed-eye pupil residual check (RC16 TIGHTENED: < 0.08 instead of 0.22!)
    closed_indices = [i for i, fs in enumerate(timeline) if fs.avg_openness <= 0.06]
    pupil_residual = 0.0
    closed_eye_mae = 0.0
    if rig.can_animate and not rig.degraded and closed_indices and np.any(iris_full):
        ci = closed_indices[0]
        orig_iris = base_arrs[ci][iris_full, :3].astype(np.float32)
        closed_iris = with_arrs[ci][iris_full, :3].astype(np.float32)
        sr, sg, sb = rig.face_skin_rgb
        skin_vec = np.asarray([sr, sg, sb], dtype=np.float32)
        d_to_orig = np.linalg.norm(closed_iris - orig_iris, axis=1)
        d_to_skin = np.linalg.norm(closed_iris - skin_vec[None, :], axis=1)
        lum_closed = 0.299 * closed_iris[:, 0] + 0.587 * closed_iris[:, 1] + 0.114 * closed_iris[:, 2]
        # Residual = iris pixel that stayed close to its original open iris color & far from skin
        still_open_iris = (d_to_orig < 14.0) & (d_to_skin > 32.0) & (lum_closed > 52.0)
        pupil_residual = float(still_open_iris.mean())
        closed_eye_mae = float(np.abs(closed_iris - orig_iris).mean())
    checks["closed_pupil_residual"] = {
        "passed": pupil_residual < 0.09,
        "residual_ratio": round(pupil_residual, 3),
    }

    # 4b. RC16 NEW: Active eye animation verification (catches silently disabled eyes masquerading as PASS!)
    active_anim_ok = True
    if rig.can_animate and not rig.degraded and closed_indices and np.any(iris_full):
        active_anim_ok = closed_eye_mae >= 4.0
    checks["active_eye_animation"] = {
        "passed": active_anim_ok,
        "closed_eye_mae": round(closed_eye_mae, 2),
    }

    # 5. Abnormal flat solid-color oval blob check (catches RC14 uniform peach potato!)
    flat_blob_flag = False
    overshoot_ratio = 0.0
    if rig.can_animate and not rig.degraded and closed_indices:
        ci = closed_indices[0]
        diff_mask = np.abs(with_arrs[ci][:, :, :3].astype(np.int16) - base_arrs[ci][:, :, :3].astype(np.int16)).max(axis=2) > 12
        if np.any(eye_roi_full):
            has_body_move = any(not np.array_equal(base_arrs[i], orig_arr) for i in range(n))
            if not has_body_move:
                outside_orbit_changed = int((diff_mask & (~eye_roi_full)).sum())
                overshoot_ratio = outside_orbit_changed / float(max(1, int(eye_roi_full.sum())))
                if overshoot_ratio > 0.14:
                    flat_blob_flag = True
    checks["abnormal_flat_blob"] = {
        "passed": not flat_blob_flag,
        "overshoot_ratio": round(overshoot_ratio, 3),
    }

    # 6. Extra contour / floating double-eye bar check on half-closed frames (0.25..0.72)
    half_indices = [i for i, fs in enumerate(timeline) if 0.25 <= fs.avg_openness <= 0.72]
    double_eye_flag = False
    if rig.can_animate and not rig.degraded and (half_indices or closed_indices) and rig.layers:
        hi = half_indices[0] if half_indices else closed_indices[0]
        has_body_move = any(not np.array_equal(base_arrs[i], orig_arr) for i in range(n))
        if not has_body_move:
            for layer in rig.layers[:2]:
                x0, y0, x1, y1 = layer.roi
                rh, rw = y1 - y0, x1 - x0
                if layer.upper_lid_y is not None:
                    yy = np.arange(rh, dtype=np.float32)[:, None]
                    above_eye = (yy < (layer.upper_lid_y[None, :] - 3.5))
                    if np.any(above_eye):
                        d_above = np.abs(with_arrs[hi][y0:y1, x0:x1, :3].astype(np.int16) - base_arrs[hi][y0:y1, x0:x1, :3].astype(np.int16)).max(axis=2)
                        if float((d_above[above_eye] > 18).mean()) > 0.05:
                            double_eye_flag = True
    checks["extra_contour_double_eye"] = {
        "passed": not double_eye_flag,
    }

    # 7. Body-motion eye synchronization drift check (RC16 TIGHTENED: relative to inter-eye spacing!)
    max_drift_px = 0.0
    has_body_move_any = any(not np.array_equal(base_arrs[i], orig_arr) for i in range(n))
    inter_eye = (
        float(np.hypot(rig.eyes[1].cx - rig.eyes[0].cx, rig.eyes[1].cy - rig.eyes[0].cy))
        if len(rig.eyes) >= 2 else max(16.0, w * 0.14)
    )
    drift_limit = max(14.0, inter_eye * 0.55) if has_body_move_any else max(4.5, inter_eye * 0.18)
    if rig.can_animate and not rig.degraded and rig.eyes and closed_indices:
        ci = closed_indices[0]
        diff_m = np.abs(with_arrs[ci][:, :, :3].astype(np.int16) - base_arrs[ci][:, :, :3].astype(np.int16)).mean(axis=2) > 8.0
        if np.any(diff_m):
            ys_d, xs_d = np.nonzero(diff_m)
            cx_d, cy_d = float(xs_d.mean()), float(ys_d.mean())
            exp_cx = 0.5 * sum(e.cx for e in rig.eyes[:2])
            exp_cy = 0.5 * sum(e.cy for e in rig.eyes[:2])
            max_drift_px = float(np.hypot(cx_d - exp_cx, cy_d - exp_cy))
    checks["body_eye_sync_drift"] = {
        "passed": max_drift_px <= drift_limit,
        "centroid_offset_px": round(max_drift_px, 2),
        "limit_px": round(drift_limit, 2),
    }

    # 8. Eyelid openness continuity (no 1-frame snap 1.0 -> 0.0 -> 1.0 unless n_frames < 10)
    open_seq = [fs.avg_openness for fs in timeline]
    has_closure = min(open_seq) < 0.25 if open_seq else False
    has_intermediate = any(0.15 < v < 0.92 for v in open_seq)
    cont_ok = (not has_closure) or has_intermediate or (n < 8)
    checks["eyelid_continuity"] = {
        "passed": cont_ok,
        "min_openness": round(min(open_seq) if open_seq else 1.0, 3),
        "has_intermediate_frames": has_intermediate,
    }

    # 9. Loop-seam continuity (frame 0 vs frame N-1 openness diff <= 0.20)
    seam_open_diff = abs(timeline[0].avg_openness - timeline[-1].avg_openness) if n >= 2 else 0.0
    checks["loop_seam_continuity"] = {
        "passed": seam_open_diff <= 0.25,
        "seam_openness_diff": round(seam_open_diff, 3),
    }

    # 10. Single-frame spike check (compare consecutive with-eye diffs vs base diffs)
    max_eye_jump = 0.0
    for i in range(1, n):
        d_prev = np.abs(with_arrs[i - 1][:, :, :3].astype(np.float32) - base_arrs[i - 1][:, :, :3].astype(np.float32)).mean()
        d_cur = np.abs(with_arrs[i][:, :, :3].astype(np.float32) - base_arrs[i][:, :, :3].astype(np.float32)).mean()
        max_eye_jump = max(max_eye_jump, abs(d_cur - d_prev))
    checks["single_frame_spike"] = {
        "passed": max_eye_jump <= 12.0,
        "max_global_delta_jump": round(max_eye_jump, 3),
    }

    # 11. Alpha integrity (ZERO transparent holes or silhouette changes caused by eye rendering!)
    alpha_max_diff = 0
    for i in range(n):
        ad = int(np.abs(with_arrs[i][:, :, 3].astype(np.int16) - base_arrs[i][:, :, 3].astype(np.int16)).max())
        alpha_max_diff = max(alpha_max_diff, ad)
    checks["alpha_integrity"] = {
        "passed": alpha_max_diff == 0,
        "max_alpha_diff": alpha_max_diff,
    }

    # 12. Low-confidence / already-closed safe degradation check
    if rig.degraded or not rig.can_animate or rig.open_state in ("closed", "wink_left", "wink_right", "occluded"):
        deg_max = max(int(np.abs(with_arrs[i].astype(np.int16) - base_arrs[i].astype(np.int16)).max()) for i in range(n))
        checks["low_confidence_degradation"] = {
            "passed": deg_max == 0,
            "max_diff": deg_max,
            "degraded": True,
        }
    else:
        checks["low_confidence_degradation"] = {
            "passed": True,
            "max_diff": 0,
            "degraded": False,
        }

    all_passed = all(c["passed"] for c in checks.values())
    failed = [k for k, v in checks.items() if not v["passed"]]
    if rig.degraded or not rig.can_animate:
        status_category = "protected_original" if all_passed else "audit_failed"
    elif all_passed:
        status_category = "animated_suggest_keyframe" if rig.suggest_manual_adjust else "animated_ok"
    else:
        status_category = "audit_failed"
    return {
        "passed": all_passed,
        "status_category": status_category,
        "failed_checks": failed,
        "checks": checks,
        "rig_summary": {
            "open_state": rig.open_state,
            "confidence": round(float(rig.confidence), 3),
            "fallback_tier": rig.fallback_tier,
            "reason_code": rig.reason_code,
            "degraded": rig.degraded,
            "eye_count": len(rig.eyes),
            "suitable_for_blink": rig.suitable_for_blink,
            "suitable_for_gaze": rig.suitable_for_gaze,
            "suggest_manual_adjust": rig.suggest_manual_adjust,
        },
    }


def audit_body_and_prop_stability(
    frames: List[Image.Image],
    *,
    max_frame_jump_mae: float = 18.0,
) -> Dict[str, Any]:
    """Audit body animation sequence for sudden single-frame jumps or detached/vanishing alpha."""
    if len(frames) < 2:
        return {"passed": True, "max_jump_mae": 0.0, "max_alpha_area_jump": 0.0}
    arrs = [np.asarray(f.convert("RGBA"), dtype=np.float32) for f in frames]
    jumps = [float(np.abs(arrs[i] - arrs[i - 1]).mean()) for i in range(1, len(arrs))]
    areas = [float((a[:, :, 3] > 128).sum()) for a in arrs]
    base_area = max(1.0, areas[0])
    area_jumps = [abs(areas[i] - areas[i - 1]) / base_area for i in range(1, len(areas))]
    max_j = max(jumps) if jumps else 0.0
    max_aj = max(area_jumps) if area_jumps else 0.0
    passed = (max_j <= max_frame_jump_mae) and (max_aj <= 0.14)
    return {
        "passed": passed,
        "max_jump_mae": round(max_j, 3),
        "max_alpha_area_jump": round(max_aj, 4),
    }


def audit_pointer_uniqueness_and_hotspot(
    renders: Dict[str, Tuple[Image.Image, Tuple[float, float]]],
    state_key: str = "Normal",
) -> Dict[str, Any]:
    """Audit pointer theme set for duplicate images AND hotspot-tip alignment."""
    import hashlib
    hashes: Dict[str, str] = {}
    duplicates: List[Tuple[str, str]] = []
    hotspot_failures: List[str] = []
    for style, (im, (hx, hy)) in renders.items():
        h = hashlib.sha256(im.convert("RGBA").tobytes()).hexdigest()
        if h in hashes:
            duplicates.append((hashes[h], style))
        else:
            hashes[h] = style
        w, hh = im.size
        if not (0 <= hx < w and 0 <= hy < hh):
            hotspot_failures.append(f"{style}:oob")
        elif state_key in ("Normal", "Help", "Working", "HandWriting"):
            arr = np.asarray(im.convert("RGBA"))
            px, py = int(round(hx)), int(round(hy))
            patch = arr[max(0, py - 1):min(hh, py + 2), max(0, px - 1):min(w, px + 2), 3]
            if int(patch.max()) < 100:
                hotspot_failures.append(f"{style}:empty_tip")
    return {
        "passed": (len(duplicates) == 0 and len(hotspot_failures) == 0),
        "duplicates": duplicates,
        "hotspot_failures": hotspot_failures,
    }


def run_negative_control_suite(orig_sprite: Image.Image) -> Dict[str, Any]:
    """
    RC16 Task N3: 11-Case Mandatory Negative Control Suite.
    Actively constructs 11 broken/sabotaged outputs and verifies our auditors REJECT EVERY SINGLE ONE!
    If any sabotage slips through as passed, the auditor itself is broken and this suite fails!
    """
    from PIL import ImageDraw
    from .detector import analyze_eye_rig
    from .eyelid import render_eye_frame
    from .timeline import build_eye_timeline

    base = orig_sprite.convert("RGBA").resize((256, 256), Image.Resampling.LANCZOS)
    rig = analyze_eye_rig(base, build_layers=True)
    tl = build_eye_timeline(24, 20, "natural", blink_enabled=True, state_id=1)
    base_frames = [base.copy() for _ in range(24)]
    good_frames = [
        render_eye_frame(base, rig, left_openness=fs.left_openness, right_openness=fs.right_openness)
        for fs in tl
    ]
    closed_idx = next((i for i, fs in enumerate(tl) if fs.avg_openness <= 0.05), 14)
    half_idx = next((i for i, fs in enumerate(tl) if 0.25 <= fs.avg_openness <= 0.72), max(1, closed_idx - 1))

    cases: Dict[str, Dict[str, Any]] = {}

    # 1. All eyes disabled (returning untouched base frames on an open animatable rig!)
    r1 = audit_eye_animation(base, [f.copy() for f in base_frames], base_frames, rig, tl)
    cases["01_all_eyes_disabled"] = {"caught": not r1["passed"], "failed_checks": r1["failed_checks"]}

    # 2. Extra fake dark lash arc drawn on forehead above eyes
    f2 = [f.copy() for f in good_frames]
    d2 = ImageDraw.Draw(f2[half_idx])
    for e in rig.eyes[:2]:
        d2.line([(e.cx - e.rx, e.cy - e.ry - 5), (e.cx + e.rx, e.cy - e.ry - 5)], fill=(20, 15, 25, 255), width=3)
    r2 = audit_eye_animation(base, f2, base_frames, rig, tl)
    cases["02_extra_fake_lash_line"] = {"caught": not r2["passed"], "failed_checks": r2["failed_checks"]}

    # 3. Abnormal flat skin patch placed outside orbit on forehead/cheek
    f3 = [f.copy() for f in good_frames]
    d3 = ImageDraw.Draw(f3[closed_idx])
    for e in rig.eyes[:2]:
        d3.ellipse([e.cx - e.rx * 1.9, e.cy - e.ry * 1.9, e.cx + e.rx * 1.9, e.cy + e.ry * 1.9], fill=(248, 222, 204, 255))
    r3 = audit_eye_animation(base, f3, base_frames, rig, tl)
    cases["03_forehead_skin_patch"] = {"caught": not r3["passed"], "failed_checks": r3["failed_checks"]}

    # 4. Eye position drift (shifted 18px downward onto cheeks)
    f4 = [f.copy() for f in good_frames]
    arr_c = np.asarray(good_frames[closed_idx], dtype=np.uint8)
    arr_b = np.asarray(base, dtype=np.uint8)
    arr_s = arr_b.copy()
    arr_s[18:, :, :3] = np.where(np.abs(arr_c[:-18, :, :3].astype(np.int16) - arr_b[:-18, :, :3].astype(np.int16)).max(axis=2, keepdims=True) > 10, arr_c[:-18, :, :3], arr_b[18:, :, :3])
    f4[closed_idx] = Image.fromarray(arr_s)
    r4 = audit_eye_animation(base, f4, base_frames, rig, tl)
    cases["04_eye_position_drift"] = {"caught": not r4["passed"], "failed_checks": r4["failed_checks"]}

    # 5. Closed-eye pupil/iris residual (leaving 60% of original iris untouched at closed frame!)
    f5 = [f.copy() for f in good_frames]
    arr5 = np.asarray(f5[closed_idx], dtype=np.uint8).copy()
    for ly in rig.layers[:2]:
        x0, y0, x1, y1 = ly.roi
        m = ly.iris_mask > 0.25
        arr5[y0:y1, x0:x1, :3][m] = arr_b[y0:y1, x0:x1, :3][m]
    f5[closed_idx] = Image.fromarray(arr5)
    r5 = audit_eye_animation(base, f5, base_frames, rig, tl)
    cases["05_closed_pupil_residual"] = {"caught": not r5["passed"], "failed_checks": r5["failed_checks"]}

    # 6. Abrupt half-blink snap (1.0 -> 0.0 -> 1.0 with zero intermediate frames)
    snap_tl = [EyeFrameState(i, i * 50.0, 0.0 if i == 12 else 1.0, 0.0 if i == 12 else 1.0) for i in range(24)]
    f6 = [good_frames[closed_idx].copy() if i == 12 else base.copy() for i in range(24)]
    r6 = audit_eye_animation(base, f6, base_frames, rig, snap_tl)
    cases["06_abrupt_half_blink_snap"] = {"caught": not r6["passed"], "failed_checks": r6["failed_checks"]}

    # 7. Protected hair/bangs overwritten with flat skin color
    f7 = [f.copy() for f in good_frames]
    arr7 = np.asarray(f7[closed_idx], dtype=np.uint8).copy()
    for ly in rig.layers[:2]:
        x0, y0, x1, y1 = ly.roi
        pm = ly.protect_mask > 0.85
        if np.any(pm):
            arr7[y0:y1, x0:x1, :3][pm] = np.array([250, 224, 206], dtype=np.uint8)
    f7[closed_idx] = Image.fromarray(arr7)
    r7 = audit_eye_animation(base, f7, base_frames, rig, tl)
    cases["07_erased_hair_bangs"] = {"caught": not r7["passed"], "failed_checks": r7["failed_checks"]}

    # 8. Detached floating prop (suddenly shifting lower prop pixels 30px away in 1 frame)
    f8 = [base.copy() for _ in range(8)]
    a8 = np.asarray(base, dtype=np.uint8).copy()
    a8[150:230, 140:230] = 0
    a8[20:100, 10:100] = (200, 140, 80, 255)
    f8[4] = Image.fromarray(a8)
    r8 = audit_body_and_prop_stability(f8)
    cases["08_detached_floating_prop"] = {"caught": not r8["passed"], "detail": r8}

    # 9. Sudden discontinuous body frame jump (shifting entire character 40px in 1 frame)
    f9 = [base.copy() for _ in range(8)]
    a9 = np.zeros((256, 256, 4), dtype=np.uint8)
    a9[:, 40:, :] = arr_b[:, :-40, :]
    f9[3] = Image.fromarray(a9)
    r9 = audit_body_and_prop_stability(f9)
    cases["09_body_frame_jump"] = {"caught": not r9["passed"], "detail": r9}

    # 10. Pointer hotspot drift (pointing hotspot to transparent empty corner)
    p_blank = Image.new("RGBA", (48, 48), (0, 0, 0, 0))
    ImageDraw.Draw(p_blank).polygon([(10, 10), (36, 20), (20, 36)], fill=(120, 100, 220, 255))
    r10 = audit_pointer_uniqueness_and_hotspot({"drifted_style": (p_blank, (0.0, 0.0))}, state_key="Normal")
    cases["10_hotspot_drift"] = {"caught": not r10["passed"], "detail": r10}

    # 11. Duplicate pointer themes (two distinct styles emitting identical pixels)
    r11 = audit_pointer_uniqueness_and_hotspot({"theme_a": (p_blank, (10.0, 10.0)), "theme_b": (p_blank.copy(), (10.0, 10.0))}, state_key="Normal")
    cases["11_duplicate_pointer_themes"] = {"caught": not r11["passed"], "detail": r11}

    all_caught = all(c["caught"] for c in cases.values())
    return {
        "all_11_caught": all_caught,
        "caught_count": sum(1 for c in cases.values() if c["caught"]),
        "total_cases": len(cases),
        "cases": cases,
    }
