"""
RC16 Hierarchical Character Performance Director & 51 State Choreography Recipes
(`cursor_studio.core.performance_director`).

Replaces uniform single-sine body wobble with:
1. Hierarchical CharacterRig region decomposition (Root -> Body/Chest -> Shoulders/Arms/Hands
   + Neck/Head -> Eyes/Eyebrows/Mouth/FrontHair/SideHair/HeadAccessories + Rigid Props)
2. 8-beat phased action envelopes (initial -> anticipation -> impulse -> apex -> hold ->
   follow-through -> settle -> return) with genuine inter-part phase lag
3. Analytical Fourier-space periodic damped-spring solver for Secondary Motion (hair, bangs,
   accessories, clothing hem) — root-locked, differentiated mass/damping, mathematically
   guaranteed ZERO loop seam and ZERO jellyfish wobble
4. Rigid hand-prop attachment & preservation (books, pens, maps, magnifying glass, food, heavy box)
5. Subtle eyebrow/mouth coordination ONLY when cleanly localized by EyeRig (never drawing fake parts)
6. 17 states x 3 genuinely distinct performance recipes = 51 authored choreographies + plain-language
   pose/pixel-aware auto-recommendation
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image

from .doll_parts import DollParts
from .eyes import (
    EyeRig,
    compute_natural_cycle_multiplier,
    get_cached_eye_rig,
    render_eye_sequence_for_sprite,
    resolve_unified_eye_plan,
)
from .motion import MotionRig, checked_motion


# ==============================================================================
# 8-BEAT PHASED ENVELOPE CURVES (initial, anticipation, impulse, apex, hold,
# follow-through, settle, return) — index 0 is ALWAYS 0.0 (confirmed static art!)
# ==============================================================================
PHASE_ENVELOPES: Dict[str, Tuple[float, ...]] = {
    "calm_breathe":     (0.00,  0.22,  0.72,  1.00,  0.90,  0.52,  0.18,  0.03),
    "curious_tilt":     (0.00, -0.14,  0.34,  0.96,  1.00,  0.80,  0.26,  0.04),
    "lookup_think":     (0.00, -0.10,  0.48,  0.92,  1.00,  0.84,  0.34,  0.05),
    "aha_pop":          (0.00, -0.34, -0.16,  1.00,  0.86,  0.44,  0.12,  0.02),
    "double_nod":       (0.00, -0.16,  0.88,  0.24,  0.12,  0.78,  0.18,  0.02),
    "gaze_sweep_lr":    (0.00, -0.44, -0.96, -0.58,  0.38,  0.94,  0.64,  0.14),
    "fluster_dart":     (0.00, -0.78,  0.92, -0.84,  0.74, -0.52,  0.22,  0.00),
    "pant_heave":       (0.00,  0.95,  0.12,  0.98,  0.10,  0.82,  0.16,  0.02),
    "freeze_brace":     (0.00, -0.25,  0.88,  1.00,  1.00,  0.92,  0.28,  0.04),
    "lean_inspect":     (0.00, -0.12,  0.66,  0.98,  1.00,  0.90,  0.36,  0.06),
    "micro_precision":  (0.00,  0.28,  0.62,  0.44, -0.36, -0.58, -0.24,  0.00),
    "read_scan":        (0.00, -0.64, -0.24,  0.22,  0.74,  0.92, -0.38, -0.12),
    "page_arc":         (0.00, -0.18,  0.26,  0.96,  0.84,  0.38,  0.10,  0.02),
    "write_fluent":     (0.00, -0.28,  0.84, -0.18,  0.96,  0.12,  0.62,  0.08),
    "write_pause":      (0.00,  0.76,  0.30, -0.42, -0.56, -0.32,  0.18,  0.02),
    "head_shake_no":    (0.00, -0.68,  0.88, -0.94,  0.66, -0.28,  0.08,  0.00),
    "arm_cross_firm":   (0.00, -0.20,  0.84,  1.00,  0.94,  0.64,  0.20,  0.02),
    "stepback_wave":    (0.00, -0.18,  0.82,  0.54,  0.96,  0.40,  0.14,  0.02),
    "hoist_effort":     (0.00, -0.42, -0.24,  0.72,  1.00,  0.92,  0.48,  0.06),
    "press_effort":     (0.00,  0.32, -0.18, -0.88, -1.00, -0.72, -0.24, -0.02),
    "pull_stretch":     (0.00, -0.24,  0.28,  0.92,  1.00,  0.66,  0.18,  0.02),
    "weight_step":      (0.00, -0.52, -0.92, -0.24,  0.58,  0.94,  0.38,  0.04),
    "cheer_pop":        (0.00, -0.36,  1.00,  0.34, -0.12,  0.84,  0.24,  0.02),
    "offer_present":    (0.00, -0.24,  0.64,  1.00,  0.92,  0.72,  0.22,  0.02),
    "beckon_arc":       (0.00, -0.22,  0.92,  0.20,  0.88,  0.24,  0.12,  0.02),
    "map_double_tap":   (0.00, -0.30,  0.96,  0.22,  0.92,  0.36,  0.12,  0.02),
    "wave_cheerful":    (0.00,  0.34,  1.00, -0.42,  0.92, -0.32,  0.44,  0.08),
}


@dataclass(frozen=True)
class PerformanceRecipe:
    recipe_id: str
    state_key: str
    label_zh: str
    label_en: str
    envelope: str
    # Kinematics (degrees / % of visible character unit)
    head_tilt_deg: float = 0.0
    head_nod_y: float = 0.0         # + = nod down, - = chin up
    body_sway_x: float = 0.0
    body_lift_y: float = 0.0        # + = rise up, - = dip down
    lean_zoom: float = 0.0          # + = lean closer, - = pull back
    shoulder_counter: float = 0.0   # counter-balance opposite shoulder during tilt
    # Arm & prop choreography
    arm_mode: str = "none"          # none | active | both_same | both_mirror | alternate
    arm_side: str = "auto"          # auto | left | right
    wrist_dx: float = 0.0
    wrist_dy: float = 0.0
    prop_mode: str = "none"         # none | rigid_world | hand_attached | book | pen | food | map | magnifier | heavy_box
    # Secondary & facial coordination
    hair_sway_mult: float = 1.0
    gaze_lead_x: float = 0.0        # gaze leads head motion (-1..1)
    gaze_lead_y: float = 0.0
    brow_lift: float = 0.0          # subtle micro-warp on detected eyebrow band (-1..1)
    mouth_lift: float = 0.0         # subtle micro-warp on detected mouth zone (-1..1)
    default_eye_expr: str = "natural"
    legacy_preset: str = ""
    desc_zh: str = ""
    desc_en: str = ""


# ==============================================================================
# 51 GENUINELY DISTINCT 17-STATE CHOREOGRAPHY RECIPES (Task F: 17 states x 3 each)
# ==============================================================================
RECIPES_LIST: List[PerformanceRecipe] = [
    # 01 Normal — 普通选择
    PerformanceRecipe("normal_calm_breathe", "Normal", "自然呼吸与偶尔眨眼", "Calm breathe & natural blink",
                      "calm_breathe", head_tilt_deg=0.9, head_nod_y=0.35, body_sway_x=0.0, body_lift_y=1.5,
                      shoulder_counter=0.35, arm_mode="none", hair_sway_mult=0.85,
                      default_eye_expr="natural", legacy_preset="idle_breathe",
                      desc_zh="以轻柔胸口呼吸与自然眨眼为主，长时间待机不晃眼。",
                      desc_en="Gentle breathing and unhurried blinking ideal for steady desktop use."),
    PerformanceRecipe("normal_look_around", "Normal", "轻微左右观察", "Subtle side-to-side glance",
                      "gaze_sweep_lr", head_tilt_deg=2.2, head_nod_y=0.15, body_sway_x=1.1, body_lift_y=0.6,
                      shoulder_counter=0.55, arm_mode="none", hair_sway_mult=1.15, gaze_lead_x=0.65,
                      default_eye_expr="slight_gaze",
                      desc_zh="眼神先轻轻转向两侧，头部与发丝随后温和跟进。",
                      desc_en="Eyes glance sideways first, followed smoothly by head and hair."),
    PerformanceRecipe("normal_soft_nod", "Normal", "放松微笑和轻点头", "Relaxed smile & gentle nod",
                      "double_nod", head_tilt_deg=1.4, head_nod_y=1.35, body_sway_x=0.2, body_lift_y=1.0,
                      shoulder_counter=0.25, arm_mode="none", hair_sway_mult=0.95, brow_lift=0.25, mouth_lift=0.45,
                      default_eye_expr="happy_closed",
                      desc_zh="轻快地点头回应，并带有温和的眉眼微表情。",
                      desc_en="Soft approving nod paired with warm micro-expressions."),

    # 02 Help — 帮助选择
    PerformanceRecipe("help_curious_tilt", "Help", "疑惑歪头", "Curious head tilt",
                      "curious_tilt", head_tilt_deg=5.2, head_nod_y=0.2, body_sway_x=1.4, body_lift_y=0.6,
                      shoulder_counter=0.85, arm_mode="active", wrist_dx=0.4, wrist_dy=-1.2,
                      hair_sway_mult=1.30, gaze_lead_x=0.55, gaze_lead_y=-0.18, brow_lift=0.45,
                      default_eye_expr="slight_gaze", legacy_preset="curious_tilt",
                      desc_zh="视线先偏转，随后颈部歪头、对侧肩膀微抬，发丝延迟轻摆。",
                      desc_en="Gaze shifts first, then head tilts with opposite shoulder balance and hair lag."),
    PerformanceRecipe("help_lookup_think", "Help", "抬眼思考", "Look up & ponder",
                      "lookup_think", head_tilt_deg=-2.4, head_nod_y=-1.2, body_sway_x=-0.5, body_lift_y=0.9,
                      lean_zoom=-0.012, shoulder_counter=0.45, arm_mode="active", wrist_dx=-0.8, wrist_dy=-2.2,
                      hair_sway_mult=0.95, gaze_lead_x=0.45, gaze_lead_y=-0.65, brow_lift=0.35,
                      default_eye_expr="slow",
                      desc_zh="视线略微上扬，配合轻轻抬颌与缓慢思考眨眼。",
                      desc_en="Thoughtful upward gaze with subtle chin lift and unhurried blink."),
    PerformanceRecipe("help_aha_realize", "Help", "轻微后仰与恍然大悟", "Lean back & aha moment",
                      "aha_pop", head_tilt_deg=2.6, head_nod_y=-0.85, body_sway_x=0.6, body_lift_y=2.3,
                      lean_zoom=0.022, shoulder_counter=0.40, arm_mode="active", wrist_dx=1.0, wrist_dy=-2.8,
                      hair_sway_mult=1.35, brow_lift=0.70, mouth_lift=0.50,
                      default_eye_expr="surprised",
                      desc_zh="先轻微蓄力后仰，再精神一振抬起并点亮眼神高光。",
                      desc_en="Brief lean-back anticipation popping into a bright eureka lift."),

    # 03 Working — 后台工作
    PerformanceRecipe("working_tidy_focus", "Working", "专注整理", "Focused organizing",
                      "double_nod", head_tilt_deg=1.3, head_nod_y=1.1, body_sway_x=0.4, body_lift_y=-1.1,
                      arm_mode="alternate", wrist_dx=1.9, wrist_dy=2.2, prop_mode="rigid_world",
                      hair_sway_mult=0.90, gaze_lead_y=0.35,
                      default_eye_expr="natural", legacy_preset="work_bob",
                      desc_zh="双手交替节奏整理，重心平稳，道具保持形状不扭曲。",
                      desc_en="Alternating tidy hand rhythm with steady posture and rigid prop."),
    PerformanceRecipe("working_head_down_observe", "Working", "低头观察", "Head-down inspection",
                      "read_scan", head_tilt_deg=-1.8, head_nod_y=1.45, body_sway_x=0.6, body_lift_y=-0.8,
                      lean_zoom=0.018, arm_mode="none", prop_mode="rigid_world",
                      hair_sway_mult=0.80, gaze_lead_x=0.55, gaze_lead_y=0.45,
                      default_eye_expr="focus",
                      desc_zh="低头专注审视手头工作，眼神柔和横向巡检。",
                      desc_en="Head lowered in concentration with calm horizontal eye scan."),
    PerformanceRecipe("working_rhythmic_craft", "Working", "有节奏的手部工作", "Rhythmic craft motion",
                      "write_fluent", head_tilt_deg=1.8, head_nod_y=0.95, body_sway_x=0.8, body_lift_y=-1.5,
                      arm_mode="active", wrist_dx=2.6, wrist_dy=3.0, prop_mode="hand_attached",
                      hair_sway_mult=1.05, gaze_lead_y=0.30,
                      default_eye_expr="natural",
                      desc_zh="以主手清晰节拍发力，头部与发丝随动作轻微点头跟进。",
                      desc_en="Clear rhythmic hand craft strokes with coordinated micro-nod."),

    # 04 Busy — 忙碌等待
    PerformanceRecipe("busy_fluster_glance", "Busy", "慌张左右张望", "Flustered left-right look",
                      "fluster_dart", head_tilt_deg=4.0, head_nod_y=0.3, body_sway_x=2.7, body_lift_y=0.8,
                      shoulder_counter=0.75, arm_mode="both_mirror", wrist_dx=1.2, wrist_dy=-1.4,
                      hair_sway_mult=1.50, gaze_lead_x=0.85, brow_lift=0.55,
                      default_eye_expr="look_lr", legacy_preset="busy_wiggle",
                      desc_zh="眼神敏捷左右扫视，头部与发梢产生鲜明惯性甩动。",
                      desc_en="Quick flustered side-to-side glances with lively hair whip."),
    PerformanceRecipe("busy_pant_heave", "Busy", "身体轻微急促起伏", "Quick hurried breathing",
                      "pant_heave", head_tilt_deg=1.5, head_nod_y=0.7, body_sway_x=0.4, body_lift_y=2.4,
                      shoulder_counter=0.30, arm_mode="both_same", wrist_dx=0.3, wrist_dy=-1.6,
                      hair_sway_mult=1.25, brow_lift=0.35,
                      default_eye_expr="fast",
                      desc_zh="双拍紧凑呼吸起伏，表现等待加载时的忙碌急切感。",
                      desc_en="Brisk double-beat chest heave conveying hurried waiting energy."),
    PerformanceRecipe("busy_headhold_freeze", "Busy", "抱头与短暂发愣", "Brace & brief stunned pause",
                      "freeze_brace", head_tilt_deg=-2.6, head_nod_y=0.6, body_sway_x=-0.6, body_lift_y=-1.4,
                      lean_zoom=-0.015, arm_mode="both_mirror", wrist_dx=-2.0, wrist_dy=-2.4,
                      hair_sway_mult=1.05, brow_lift=0.60,
                      default_eye_expr="double",
                      desc_zh="双手向内微收蓄力并在顶点短暂发愣，随后连眨两眼恢复。",
                      desc_en="Inward brace holding briefly in stunned pause before a double blink."),

    # 05 Precision — 精确选择
    PerformanceRecipe("precision_lean_inspect", "Precision", "凑近观察", "Lean in to inspect",
                      "lean_inspect", head_tilt_deg=-2.2, head_nod_y=0.7, body_sway_x=-1.0, body_lift_y=-1.4,
                      lean_zoom=0.032, arm_mode="active", wrist_dx=0.9, wrist_dy=-1.2, prop_mode="magnifier",
                      hair_sway_mult=0.75, gaze_lead_x=-0.30,
                      default_eye_expr="focus", legacy_preset="inspect",
                      desc_zh="身体轻柔前倾靠近目标，镜框/道具刚性锁定，眼神聚焦。",
                      desc_en="Smooth forward lean toward the target with rigid magnifier/prop lock."),
    PerformanceRecipe("precision_one_eye_focus", "Precision", "单眼聚焦", "One-eye aim focus",
                      "curious_tilt", head_tilt_deg=-3.1, head_nod_y=0.4, body_sway_x=-0.6, body_lift_y=-0.9,
                      lean_zoom=0.022, arm_mode="active", wrist_dx=0.6, wrist_dy=-0.9, prop_mode="magnifier",
                      hair_sway_mult=0.70,
                      default_eye_expr="wink_left",
                      desc_zh="微微偏头校准视线并单眼聚焦，手部保持稳定精准。",
                      desc_en="Steady sighting alignment with a focused single-eye squint/wink."),
    PerformanceRecipe("precision_micro_adjust", "Precision", "保持专注并轻微调整头部", "Fine head micro-adjustment",
                      "micro_precision", head_tilt_deg=2.0, head_nod_y=0.35, body_sway_x=0.5, body_lift_y=-0.4,
                      arm_mode="none", prop_mode="magnifier", hair_sway_mult=0.65, gaze_lead_x=0.35,
                      default_eye_expr="squint",
                      desc_zh="极克制的左右微调定位，几乎零抖动，适合精确瞄准。",
                      desc_en="Ultra-steady micro-adjustments with damped precision settle."),

    # 06 Text — 文本选择
    PerformanceRecipe("text_line_reading", "Text", "阅读与视线移动", "Line-by-line reading scan",
                      "read_scan", head_tilt_deg=-1.5, head_nod_y=0.85, body_sway_x=0.7, body_lift_y=-0.5,
                      arm_mode="none", prop_mode="book", hair_sway_mult=0.75, gaze_lead_x=0.78, gaze_lead_y=0.35,
                      default_eye_expr="look_lr", legacy_preset="calm_read",
                      desc_zh="眼神从左到右逐行阅读并换行回扫，头部与书本稳健配合。",
                      desc_en="Authentic left-to-right reading saccade with smooth line return."),
    PerformanceRecipe("text_book_flip", "Text", "翻看书本", "Gentle page turn",
                      "page_arc", head_tilt_deg=-1.0, head_nod_y=0.95, body_sway_x=0.3, body_lift_y=-0.7,
                      arm_mode="active", arm_side="left", wrist_dx=-3.8, wrist_dy=-1.6, prop_mode="book",
                      hair_sway_mult=0.90, gaze_lead_x=-0.35, gaze_lead_y=0.30,
                      default_eye_expr="natural", legacy_preset="turn_page",
                      desc_zh="保持书本外轮廓刚性完整，单手轻划弧线翻页并跟随注视。",
                      desc_en="Keeps the held book rigid while the active hand sweeps across a page."),
    PerformanceRecipe("text_ponder_down", "Text", "低头思考", "Quiet head-down reflection",
                      "calm_breathe", head_tilt_deg=1.8, head_nod_y=1.35, body_sway_x=0.2, body_lift_y=-0.9,
                      arm_mode="none", prop_mode="book", hair_sway_mult=0.70, gaze_lead_y=0.45,
                      default_eye_expr="slow",
                      desc_zh="安安静静低头品读思考，呼吸舒缓，文字编辑时不分散注意。",
                      desc_en="Quiet reflective posture with slow blink tailored for text editing."),

    # 07 HandWriting — 手写
    PerformanceRecipe("handwriting_fluent_write", "HandWriting", "连续书写", "Fluent continuous writing",
                      "write_fluent", head_tilt_deg=1.1, head_nod_y=0.85, body_sway_x=0.4, body_lift_y=-0.6,
                      arm_mode="active", arm_side="right", wrist_dx=3.8, wrist_dy=1.4, prop_mode="pen",
                      hair_sway_mult=0.85, gaze_lead_x=0.32, gaze_lead_y=0.42,
                      default_eye_expr="natural", legacy_preset="write_stroke",
                      desc_zh="笔杆刚性随握笔手连贯运笔书写，视线紧跟笔尖移动。",
                      desc_en="Rigid pen tracks the active hand across smooth writing strokes."),
    PerformanceRecipe("handwriting_pause_think", "HandWriting", "停笔思考", "Pause pen & think",
                      "write_pause", head_tilt_deg=-2.5, head_nod_y=-0.7, body_sway_x=-0.4, body_lift_y=0.5,
                      arm_mode="active", arm_side="right", wrist_dx=1.8, wrist_dy=-2.2, prop_mode="pen",
                      hair_sway_mult=0.95, gaze_lead_x=0.45, gaze_lead_y=-0.45, brow_lift=0.35,
                      default_eye_expr="slight_gaze",
                      desc_zh="写下一笔后短暂停笔抬腕思考，眼神微扬寻找灵感。",
                      desc_en="Brief stroke followed by a lifted pen pause and thoughtful glance."),
    PerformanceRecipe("handwriting_finish_lookup", "HandWriting", "写完后轻微抬头", "Finish stroke & look up",
                      "aha_pop", head_tilt_deg=1.6, head_nod_y=-1.0, body_sway_x=0.3, body_lift_y=1.2,
                      arm_mode="active", arm_side="right", wrist_dx=2.2, wrist_dy=1.1, prop_mode="pen",
                      hair_sway_mult=1.00, mouth_lift=0.40,
                      default_eye_expr="happy_closed",
                      desc_zh="收笔落墨后满足地轻微抬头致意，表情灵动自然。",
                      desc_en="Completes a crisp stroke then looks up with a satisfied nod."),

    # 08 Unavailable — 不可用
    PerformanceRecipe("unavailable_head_shake", "Unavailable", "轻微摇头", "Gentle head shake no",
                      "head_shake_no", head_tilt_deg=3.4, head_nod_y=0.1, body_sway_x=1.8, body_lift_y=0.1,
                      shoulder_counter=0.60, arm_mode="none", hair_sway_mult=1.40, gaze_lead_x=-0.50, brow_lift=-0.25,
                      default_eye_expr="squint", legacy_preset="no_shake",
                      desc_zh="利落的左右衰减摇头，发丝延迟回摆，直观传达禁止语义。",
                      desc_en="Crisp damped left-right head shake with trailing hair follow-through."),
    PerformanceRecipe("unavailable_cross_arms", "Unavailable", "交叉双手拒绝", "Crossed-arms refusal",
                      "arm_cross_firm", head_tilt_deg=-1.6, head_nod_y=0.4, body_sway_x=0.0, body_lift_y=-0.8,
                      lean_zoom=-0.020, arm_mode="both_mirror", wrist_dx=-2.4, wrist_dy=-1.2,
                      hair_sway_mult=0.90, brow_lift=-0.35,
                      default_eye_expr="focus",
                      desc_zh="双臂坚定收拢拒绝并略微后撤，姿态干脆明了。",
                      desc_en="Firm crossed-arms brace with subtle backward lean."),
    PerformanceRecipe("unavailable_stepback_wave", "Unavailable", "后退与摆手", "Step back & wave off",
                      "stepback_wave", head_tilt_deg=2.4, head_nod_y=-0.2, body_sway_x=-1.6, body_lift_y=0.5,
                      lean_zoom=-0.025, arm_mode="active", arm_side="right", wrist_dx=3.6, wrist_dy=-1.4,
                      hair_sway_mult=1.25, gaze_lead_x=-0.35,
                      default_eye_expr="natural",
                      desc_zh="重心向后微撤同时单手横向摆手示意不可操作。",
                      desc_en="Shifts weight backward while waving off with the active hand."),

    # 09 Vertical — 垂直调整
    PerformanceRecipe("vertical_hoist_up", "Vertical", "向上托举", "Lift upward",
                      "hoist_effort", head_tilt_deg=-0.8, head_nod_y=-0.9, body_sway_x=0.0, body_lift_y=2.4,
                      arm_mode="both_same", wrist_dx=0.0, wrist_dy=-4.0,
                      hair_sway_mult=1.15, gaze_lead_y=-0.55,
                      default_eye_expr="natural", legacy_preset="vertical_stretch",
                      desc_zh="先小幅下蹲蓄力，再双臂协同向上托举并轻盈回落。",
                      desc_en="Anticipation crouch into an upward two-hand hoist and smooth settle."),
    PerformanceRecipe("vertical_press_down", "Vertical", "向下按压", "Press downward",
                      "press_effort", head_tilt_deg=0.7, head_nod_y=1.0, body_sway_x=0.0, body_lift_y=2.0,
                      arm_mode="both_same", wrist_dx=0.0, wrist_dy=-3.8,
                      hair_sway_mult=1.10, gaze_lead_y=0.50,
                      default_eye_expr="focus",
                      desc_zh="提气蓄势后平稳向下按压，发丝在按压瞬间轻扬回弹。",
                      desc_en="Deliberate downward twin-hand press with subtle hair bounce."),
    PerformanceRecipe("vertical_scan_updown", "Vertical", "上下观察", "Look up & down",
                      "gaze_sweep_lr", head_tilt_deg=1.0, head_nod_y=1.6, body_sway_x=0.0, body_lift_y=1.3,
                      arm_mode="none", hair_sway_mult=0.90, gaze_lead_y=-0.75,
                      default_eye_expr="slight_gaze",
                      desc_zh="视线清晰上下扫视，头部顺滑俯仰呼应垂直调整方向。",
                      desc_en="Clear vertical eye scan paired with smooth chin-up/chin-down pitch."),

    # 10 Horizontal — 水平调整
    PerformanceRecipe("horizontal_pull_apart", "Horizontal", "向两侧拉开", "Pull outward horizontally",
                      "pull_stretch", head_tilt_deg=0.6, head_nod_y=0.2, body_sway_x=0.0, body_lift_y=0.5,
                      arm_mode="both_mirror", wrist_dx=-3.8, wrist_dy=-0.2,
                      hair_sway_mult=1.15,
                      default_eye_expr="natural", legacy_preset="wind_wave",
                      desc_zh="双手先内收蓄力再对称向左右两侧舒展拉开。",
                      desc_en="Symmetric inward gather expanding smoothly outward to both sides."),
    PerformanceRecipe("horizontal_scan_lr", "Horizontal", "左右观察", "Wide left-right scan",
                      "gaze_sweep_lr", head_tilt_deg=2.6, head_nod_y=0.1, body_sway_x=2.0, body_lift_y=0.3,
                      shoulder_counter=0.50, arm_mode="none", hair_sway_mult=1.30, gaze_lead_x=0.85,
                      default_eye_expr="look_lr",
                      desc_zh="宽幅水平视线扫描配合身体重心横移与长发顺滑摆动。",
                      desc_en="Wide horizontal gaze sweep with subtle lateral weight shift."),
    PerformanceRecipe("horizontal_brace_push", "Horizontal", "双手横向用力", "Lateral twin-hand push",
                      "weight_step", head_tilt_deg=-2.0, head_nod_y=0.3, body_sway_x=2.2, body_lift_y=-0.6,
                      shoulder_counter=0.70, arm_mode="both_same", wrist_dx=3.2, wrist_dy=0.2,
                      hair_sway_mult=1.20, brow_lift=-0.20,
                      default_eye_expr="focus",
                      desc_zh="重心左右发力交替推动，双肩产生真实的反向平衡。",
                      desc_en="Alternating lateral effort with authentic shoulder counterbalance."),

    # 11 Diagonal1 — 斜向调整 (NW-SE)
    PerformanceRecipe("diag1_stretch_tl", "Diagonal1", "左上伸展", "Reach upper-left",
                      "pull_stretch", head_tilt_deg=-2.5, head_nod_y=-0.6, body_sway_x=-1.5, body_lift_y=1.3,
                      shoulder_counter=0.55, arm_mode="active", arm_side="left", wrist_dx=-3.2, wrist_dy=-3.2,
                      hair_sway_mult=1.20, gaze_lead_x=-0.55, gaze_lead_y=-0.45,
                      default_eye_expr="natural", legacy_preset="diagonal_left",
                      desc_zh="向左上方舒展延伸，视线与发梢沿对角轴自然呼应。",
                      desc_en="Diagonal reach toward upper-left with matching gaze and hair lag."),
    PerformanceRecipe("diag1_pull_br", "Diagonal1", "右下回收", "Draw in lower-right",
                      "press_effort", head_tilt_deg=2.0, head_nod_y=0.8, body_sway_x=-1.4, body_lift_y=1.1,
                      arm_mode="active", arm_side="left", wrist_dx=-2.8, wrist_dy=-2.6,
                      hair_sway_mult=1.05, gaze_lead_x=0.45, gaze_lead_y=0.45,
                      default_eye_expr="focus",
                      desc_zh="沿左上至右下对角轴蓄力回拉，重心扎实稳定。",
                      desc_en="Grounded diagonal draw-in along the NW-SE axis."),
    PerformanceRecipe("diag1_gaze_diag", "Diagonal1", "沿对角线观察", "Diagonal sightline scan",
                      "gaze_sweep_lr", head_tilt_deg=-2.1, head_nod_y=0.8, body_sway_x=-0.9, body_lift_y=0.8,
                      arm_mode="none", hair_sway_mult=0.95, gaze_lead_x=-0.70, gaze_lead_y=-0.55,
                      default_eye_expr="slight_gaze",
                      desc_zh="克制而清晰的左上/右下斜向视线观察，不拉伸人物肢体。",
                      desc_en="Clean diagonal sightline sweep with zero limb distortion."),

    # 12 Diagonal2 — 反向斜向调整 (NE-SW)
    PerformanceRecipe("diag2_stretch_tr", "Diagonal2", "右上伸展", "Reach upper-right",
                      "pull_stretch", head_tilt_deg=2.5, head_nod_y=-0.6, body_sway_x=1.5, body_lift_y=1.3,
                      shoulder_counter=0.55, arm_mode="active", arm_side="right", wrist_dx=3.2, wrist_dy=-3.2,
                      hair_sway_mult=1.20, gaze_lead_x=0.55, gaze_lead_y=-0.45,
                      default_eye_expr="natural", legacy_preset="diagonal_right",
                      desc_zh="向右上方舒展延伸，视线与发梢沿反向对角轴自然呼应。",
                      desc_en="Diagonal reach toward upper-right with matching gaze and hair lag."),
    PerformanceRecipe("diag2_pull_bl", "Diagonal2", "左下回收", "Draw in lower-left",
                      "press_effort", head_tilt_deg=-2.0, head_nod_y=0.8, body_sway_x=1.4, body_lift_y=1.1,
                      arm_mode="active", arm_side="right", wrist_dx=2.8, wrist_dy=-2.6,
                      hair_sway_mult=1.05, gaze_lead_x=-0.45, gaze_lead_y=0.45,
                      default_eye_expr="focus",
                      desc_zh="沿右上至左下对角轴蓄力回拉，重心扎实稳定。",
                      desc_en="Grounded diagonal draw-in along the NE-SW axis."),
    PerformanceRecipe("diag2_gaze_diag", "Diagonal2", "沿反向对角线观察", "Reverse diagonal sightline scan",
                      "gaze_sweep_lr", head_tilt_deg=2.1, head_nod_y=0.8, body_sway_x=0.9, body_lift_y=0.8,
                      arm_mode="none", hair_sway_mult=0.95, gaze_lead_x=0.70, gaze_lead_y=-0.55,
                      default_eye_expr="slight_gaze",
                      desc_zh="克制而清晰的右上/左下斜向视线观察，保护精致衣袖细节。",
                      desc_en="Clean reverse-diagonal sightline sweep preserving delicate sleeves."),

    # 13 Move — 移动
    PerformanceRecipe("move_heavy_lift", "Move", "托举重物", "Effortful heavy hoist",
                      "hoist_effort", head_tilt_deg=-1.3, head_nod_y=0.6, body_sway_x=0.3, body_lift_y=2.2,
                      shoulder_counter=0.45, arm_mode="both_same", wrist_dx=0.0, wrist_dy=-3.2, prop_mode="heavy_box",
                      hair_sway_mult=1.25, brow_lift=-0.20,
                      default_eye_expr="natural", legacy_preset="hoist",
                      desc_zh="先微蹲蓄力再沉稳托起道具，重物与双手刚性贴合绝不漂浮。",
                      desc_en="Crouch anticipation into a rigid heavy lift locked to both hands."),
    PerformanceRecipe("move_weight_shift", "Move", "身体调整重心", "Stepping weight shift",
                      "weight_step", head_tilt_deg=2.2, head_nod_y=0.35, body_sway_x=2.2, body_lift_y=1.1,
                      shoulder_counter=0.70, arm_mode="both_same", wrist_dx=1.4, wrist_dy=-1.0, prop_mode="heavy_box",
                      hair_sway_mult=1.35, gaze_lead_x=0.40,
                      default_eye_expr="slight_gaze",
                      desc_zh="搬运时左右交替调整重心，头部反向平衡、发丝自然延迟。",
                      desc_en="Alternating stepping weight shift with head counterbalance and hair lag."),
    PerformanceRecipe("move_carry_glide", "Move", "抱住道具轻微移动", "Cradled carry glide",
                      "calm_breathe", head_tilt_deg=1.1, head_nod_y=0.3, body_sway_x=1.4, body_lift_y=1.3,
                      arm_mode="none", prop_mode="heavy_box", hair_sway_mult=1.10,
                      default_eye_expr="natural",
                      desc_zh="紧抱道具柔和挪移，整体结构紧实连贯，适合复杂手持物件。",
                      desc_en="Compact cradled carry glide preserving intricate held objects."),

    # 14 Alternate — 候选选择
    PerformanceRecipe("alternate_happy_thumbsup", "Alternate", "开心点赞", "Cheerful thumbs-up",
                      "cheer_pop", head_tilt_deg=2.6, head_nod_y=-0.35, body_sway_x=0.7, body_lift_y=2.6,
                      shoulder_counter=0.45, arm_mode="active", arm_side="right", wrist_dx=0.6, wrist_dy=-3.2,
                      hair_sway_mult=1.30, brow_lift=0.50, mouth_lift=0.55,
                      default_eye_expr="happy_closed", legacy_preset="cheer_bounce",
                      desc_zh="主手欢快上扬点赞，伴随开心弯眼与富有弹性的轻跃回弹。",
                      desc_en="Upbeat active hand pop paired with happy blink and lively rebound."),
    PerformanceRecipe("alternate_excited_nod", "Alternate", "兴奋点头", "Excited double nod",
                      "double_nod", head_tilt_deg=1.9, head_nod_y=1.8, body_sway_x=0.4, body_lift_y=2.2,
                      arm_mode="none", hair_sway_mult=1.35, brow_lift=0.45, mouth_lift=0.45,
                      default_eye_expr="double",
                      desc_zh="双拍雀跃点头加上头饰和发梢轻快回弹，元气满满。",
                      desc_en="Energetic double nod with bouncy hair and head accessory follow-through."),
    PerformanceRecipe("alternate_cheer_hands", "Alternate", "举手欢呼", "Twin-hand cheer",
                      "cheer_pop", head_tilt_deg=-1.8, head_nod_y=-0.6, body_sway_x=0.5, body_lift_y=3.2,
                      arm_mode="both_same", wrist_dx=0.0, wrist_dy=-3.6,
                      hair_sway_mult=1.40, brow_lift=0.60, mouth_lift=0.60,
                      default_eye_expr="surprised",
                      desc_zh="双臂上扬欢呼跃动，情绪饱满且保持肩臂自然连接。",
                      desc_en="Celebratory two-hand lift with bright eyes and buoyant settle."),

    # 15 Link — 链接选择
    PerformanceRecipe("link_offer_forward", "Link", "向前递出道具", "Offer item forward",
                      "offer_present", head_tilt_deg=1.4, head_nod_y=0.4, body_sway_x=1.0, body_lift_y=-1.2,
                      lean_zoom=0.028, arm_mode="both_same", wrist_dx=0.8, wrist_dy=-1.9, prop_mode="offer_item",
                      hair_sway_mult=1.00, mouth_lift=0.35,
                      default_eye_expr="natural", legacy_preset="peer_lean",
                      desc_zh="上身柔和前倾并稳稳向前递出物品，道具保持完整轮廓。",
                      desc_en="Gentle forward lean presenting the held item cleanly toward the viewer."),
    PerformanceRecipe("link_gentle_beckon", "Link", "轻微招手", "Friendly beckon",
                      "beckon_arc", head_tilt_deg=2.4, head_nod_y=0.2, body_sway_x=0.7, body_lift_y=0.8,
                      shoulder_counter=0.40, arm_mode="active", arm_side="right", wrist_dx=-2.6, wrist_dy=-2.2,
                      hair_sway_mult=1.15, gaze_lead_x=0.30, mouth_lift=0.40,
                      default_eye_expr="happy_closed",
                      desc_zh="手腕划出友好轻招弧线，搭配微笑歪头发出点击邀请。",
                      desc_en="Curved beckoning wrist arc paired with an inviting tilt and warm blink."),
    PerformanceRecipe("link_lean_invite", "Link", "身体前倾邀请", "Inviting forward lean",
                      "lean_inspect", head_tilt_deg=2.0, head_nod_y=-0.3, body_sway_x=0.6, body_lift_y=0.5,
                      lean_zoom=0.030, arm_mode="none", hair_sway_mult=0.95, brow_lift=0.35, mouth_lift=0.45,
                      default_eye_expr="slight_gaze",
                      desc_zh="优雅前倾与柔和眼神互动，适合手持饮品、扇子或双手交握造型。",
                      desc_en="Graceful forward invite ideal for props or folded-hand poses."),

    # 16 Pin — 位置选择
    PerformanceRecipe("pin_search_down", "Pin", "低头寻找", "Look down & search",
                      "read_scan", head_tilt_deg=-1.8, head_nod_y=1.3, body_sway_x=0.8, body_lift_y=-0.9,
                      arm_mode="none", prop_mode="map", hair_sway_mult=0.90, gaze_lead_x=0.70, gaze_lead_y=0.50,
                      default_eye_expr="look_lr",
                      desc_zh="低头在地图上细致搜寻方位，眼神与微幅转头紧密同步。",
                      desc_en="Head tilted down scanning a map with synchronized gaze motion."),
    PerformanceRecipe("pin_tap_map", "Pin", "手指轻点地图", "Tap spot on map",
                      "map_double_tap", head_tilt_deg=1.3, head_nod_y=0.9, body_sway_x=0.3, body_lift_y=-1.2,
                      arm_mode="active", arm_side="right", wrist_dx=-0.9, wrist_dy=3.2, prop_mode="map",
                      hair_sway_mult=1.00, gaze_lead_y=0.45,
                      default_eye_expr="natural", legacy_preset="pin_hop",
                      desc_zh="保持地图轮廓刚性不变，指尖清晰轻点目标坐标两次。",
                      desc_en="Crisp double finger-tap onto a rigidly anchored map surface."),
    PerformanceRecipe("pin_confirm_nod", "Pin", "确认位置后点头", "Locate & confirm nod",
                      "aha_pop", head_tilt_deg=1.6, head_nod_y=1.4, body_sway_x=0.3, body_lift_y=1.1,
                      arm_mode="none", prop_mode="map", hair_sway_mult=1.05, mouth_lift=0.45,
                      default_eye_expr="happy_closed",
                      desc_zh="先低眼确认方位再欣喜轻点头，语义鲜明且绝不破坏地图细节。",
                      desc_en="Confident confirmation nod after pinpointing the spot."),

    # 17 Person — 人员选择
    PerformanceRecipe("person_wave_hello", "Person", "挥手问好", "Wave hello",
                      "wave_cheerful", head_tilt_deg=1.8, head_nod_y=-0.2, body_sway_x=0.8, body_lift_y=1.1,
                      shoulder_counter=0.50, arm_mode="active", arm_side="right", wrist_dx=4.6, wrist_dy=-1.4,
                      hair_sway_mult=1.30, mouth_lift=0.50,
                      default_eye_expr="happy_closed", legacy_preset="hand_wave",
                      desc_zh="主臂柔和外摆挥手问好，肩膀稳健衔接，发丝延迟轻扬。",
                      desc_en="Warm multi-beat hand wave with stable shoulder anchor and hair lag."),
    PerformanceRecipe("person_happy_interact", "Person", "开心互动", "Happy lively greeting",
                      "cheer_pop", head_tilt_deg=-2.2, head_nod_y=0.6, body_sway_x=1.0, body_lift_y=2.2,
                      arm_mode="none", hair_sway_mult=1.30, gaze_lead_x=0.35, brow_lift=0.50, mouth_lift=0.55,
                      default_eye_expr="happy_closed",
                      desc_zh="轻快活泼的双拍微跃与亲切歪头互动，闭眼笑脸也同样灵动。",
                      desc_en="Lively friendly bounce and warm tilt that shines even on smiling eyes."),
    PerformanceRecipe("person_daily_pose", "Person", "生活化自然动作", "Natural everyday gesture",
                      "offer_present", head_tilt_deg=1.9, head_nod_y=0.5, body_sway_x=0.6, body_lift_y=1.2,
                      arm_mode="active", arm_side="left", wrist_dx=1.5, wrist_dy=-2.8, prop_mode="food",
                      hair_sway_mult=1.05, mouth_lift=0.35,
                      default_eye_expr="natural", legacy_preset="eat_scoop",
                      desc_zh="自适应贴合拿零食、摇折扇、端茶杯等生活化手势，自然不突兀。",
                      desc_en="Adapts naturally to everyday poses like holding snacks, tea, or fans."),
]

RECIPES_BY_ID: Dict[str, PerformanceRecipe] = {r.recipe_id: r for r in RECIPES_LIST}

STATE_RECIPES: Dict[str, List[PerformanceRecipe]] = {}
for _rec in RECIPES_LIST:
    STATE_RECIPES.setdefault(_rec.state_key, []).append(_rec)

# Legacy motion_preset -> canonical RC16 recipe_id bridge (100% backward compatibility!)
LEGACY_PRESET_TO_RECIPE: Dict[str, str] = {
    r.legacy_preset: r.recipe_id for r in RECIPES_LIST if r.legacy_preset
}
LEGACY_PRESET_TO_RECIPE.update({
    "strum": "working_rhythmic_craft",
    "tap_beat": "working_rhythmic_craft",
    "turn_page": "text_book_flip",
    "eat_scoop": "person_daily_pose",
})


def resolve_recipe(state: Dict[str, Any]) -> PerformanceRecipe:
    """Resolve explicit recipe_id, legacy motion_preset, or state default cleanly."""
    rid = str(state.get("performance_recipe") or "").strip()
    if rid in RECIPES_BY_ID:
        return RECIPES_BY_ID[rid]
    mp = str(state.get("motion_preset") or "").strip()
    if mp in RECIPES_BY_ID:
        return RECIPES_BY_ID[mp]
    if mp in LEGACY_PRESET_TO_RECIPE:
        return RECIPES_BY_ID[LEGACY_PRESET_TO_RECIPE[mp]]
    sk = str(state.get("key") or "Normal")
    cands = STATE_RECIPES.get(sk) or STATE_RECIPES["Normal"]
    return cands[0]


def get_performance_catalog_meta() -> Dict[str, Any]:
    """Serializable metadata for Web UI & API (`/api/meta`)."""
    by_state: Dict[str, List[Dict[str, Any]]] = {}
    for sk, recs in STATE_RECIPES.items():
        by_state[sk] = [
            {
                "id": r.recipe_id,
                "state_key": r.state_key,
                "label_zh": r.label_zh,
                "label_en": r.label_en,
                "desc_zh": r.desc_zh,
                "desc_en": r.desc_en,
                "default_eye_expr": r.default_eye_expr,
                "prop_mode": r.prop_mode,
            }
            for r in recs
        ]
    return {
        "total_recipes": len(RECIPES_LIST),
        "states_covered": len(STATE_RECIPES),
        "by_state": by_state,
    }


def recommend_state_performance(
    sprite: Optional[Image.Image],
    state: Dict[str, Any],
    *,
    palette: Optional[Dict[str, Any]] = None,
    eye_override: Optional[List[Any]] = None,
) -> Dict[str, Any]:
    """
    Task F & K2: Pose- & pixel-aware automatic performance recommender returning
    a plain-language explanation suitable for non-technical users (ZERO internal codes!).
    """
    sk = str(state.get("key") or "Normal")
    pose = str(state.get("pose_prompt") or "").casefold()
    cands = STATE_RECIPES.get(sk) or STATE_RECIPES["Normal"]
    chosen = cands[0]
    reason_zh = chosen.desc_zh
    reason_en = chosen.desc_en

    # 1. Pose-aware matching across state's 3 choreographies
    if sk == "Normal":
        if any(k in pose for k in ("笑", "点头", "smile", "nod", "开心")):
            chosen = RECIPES_BY_ID["normal_soft_nod"]
            reason_zh = "画面表情温和舒展，推荐轻柔点头与微笑呼吸。"
            reason_en = "Gentle smiling expression — recommended a relaxed nod and soft breathing."
        elif any(k in pose for k in ("张望", "看", "look", "curious")):
            chosen = RECIPES_BY_ID["normal_look_around"]
            reason_zh = "适合轻微左右观察，眼神先动、发丝轻柔跟随。"
            reason_en = "Great for a subtle glance around with eyes leading and hair trailing."
        else:
            reason_zh = "日常待机推荐轻柔呼吸与自然间隔眨眼，久看舒适不晕眼。"
            reason_en = "Recommended calm breathing with natural unhurried blinking for everyday use."
    elif sk == "Help":
        if any(k in pose for k in ("想", "思考", "托腮", "think", "ponder")):
            chosen = RECIPES_BY_ID["help_lookup_think"]
            reason_zh = "角色正在思考，已推荐抬眼思索与轻柔呼吸。"
            reason_en = "Character is thinking — recommended an upward thoughtful glance."
        elif any(k in pose for k in ("灵感", "举手", "明白", "aha", "idea")):
            chosen = RECIPES_BY_ID["help_aha_realize"]
            reason_zh = "姿态带有恍然大悟感，已推荐先蓄力再精神亮眼的动作。"
            reason_en = "Expressive pose — recommended a lively aha lift with bright eyes."
        else:
            reason_zh = "这个动作适合轻轻歪头和观察。"
            reason_en = "This pose is a great match for a gentle curious head tilt."
    elif sk == "Text":
        if any(k in pose for k in ("翻页", "turn", "flip")):
            chosen = RECIPES_BY_ID["text_book_flip"]
            reason_zh = "角色正在翻看书本，已推荐翻页手势并锁定书本不变形。"
            reason_en = "Character is turning pages — recommended gentle page-turn keeping the book rigid."
        elif any(k in pose for k in ("书", "读", "卷轴", "book", "read", "scroll")):
            chosen = RECIPES_BY_ID["text_line_reading"]
            reason_zh = "角色正在看书，已推荐逐行阅读与视线移动动作。"
            reason_en = "Character is reading — recommended smooth left-to-right reading gaze."
        else:
            chosen = RECIPES_BY_ID["text_ponder_down"]
            reason_zh = "文字输入状态推荐安稳低头思考，不干扰打字阅读。"
            reason_en = "Calm head-down reflection keeps text editing distraction-free."
    elif sk == "HandWriting":
        if any(k in pose for k in ("停笔", "思考", "think", "pause")):
            chosen = RECIPES_BY_ID["handwriting_pause_think"]
            reason_zh = "已推荐停笔思考动作，在落笔与抬头之间自然过渡。"
            reason_en = "Recommended a pen-pause thinking beat with gentle upward glance."
        else:
            chosen = RECIPES_BY_ID["handwriting_fluent_write"]
            reason_zh = "角色正在执笔书写，已推荐连贯运笔并锁定笔杆不弯折。"
            reason_en = "Character is writing — recommended continuous pen strokes with rigid pen shaft."
    elif sk == "Unavailable":
        if any(k in pose for k in ("交叉", "叉", "cross", "x")):
            chosen = RECIPES_BY_ID["unavailable_cross_arms"]
            reason_zh = "角色双臂呈拒绝手势，已推荐交叉双手微收动作。"
            reason_en = "Crossed-arm pose detected — recommended firm refusal brace."
        elif any(k in pose for k in ("摆手", "后退", "wave", "back")):
            chosen = RECIPES_BY_ID["unavailable_stepback_wave"]
            reason_zh = "已推荐后退与摆手示意，直观传达暂不可用。"
            reason_en = "Recommended a subtle step-back and wave-off gesture."
        else:
            reason_zh = "已推荐轻微摇头动作，发丝随动自然传达禁止含义。"
            reason_en = "Recommended a clean damped head shake to signal unavailable."
    elif sk == "Pin":
        if any(k in pose for k in ("指", "点", "map", "地图", "point")):
            chosen = RECIPES_BY_ID["pin_tap_map"]
            reason_zh = "角色正在指着地图，已推荐轻点地图并锁定地图形状。"
            reason_en = "Character is pointing at a map — recommended gentle tap with rigid map lock."
        else:
            chosen = RECIPES_BY_ID["pin_search_down"]
            reason_zh = "已推荐低头寻找位置动作，眼神与微幅转头协调配合。"
            reason_en = "Recommended downward location search with coordinated eye scan."
    elif sk == "Person":
        if any(k in pose for k in ("挥手", "招手", "wave", "hello")):
            chosen = RECIPES_BY_ID["person_wave_hello"]
            reason_zh = "角色正在举手打招呼，已推荐挥手问好动作。"
            reason_en = "Waving pose — recommended a warm multi-beat hello wave."
        elif any(k in pose for k in ("吃", "食物", "扇", "茶", "杯", "snack", "eat", "fan", "tea")):
            chosen = RECIPES_BY_ID["person_daily_pose"]
            reason_zh = "贴合当前手持物品的生活化动作，保护道具与手部连贯。"
            reason_en = "Matched to an everyday pose that keeps held items cleanly attached."
        else:
            chosen = RECIPES_BY_ID["person_happy_interact"]
            reason_zh = "已推荐开心互动动作，生动自然且不过度变形。"
            reason_en = "Recommended lively greeting bounce with natural proportions."
    elif sk == "Busy":
        if any(k in pose for k in ("抱头", "发愣", "慌", "panic", "dizzy")):
            chosen = RECIPES_BY_ID["busy_fluster_glance"]
            reason_zh = "已推荐慌张左右张望，眼神敏捷扫视配合发梢惯性。"
            reason_en = "Recommended flustered left-right scanning with reactive hair motion."
        else:
            chosen = RECIPES_BY_ID["busy_pant_heave"]
            reason_zh = "已推荐急促呼吸起伏，表现忙碌等待的生动节奏。"
            reason_en = "Recommended brisk breathing heave for busy loading state."
    elif sk == "Move":
        if any(k in pose for k in ("箱", "搬", "托", "重", "box", "heavy", "lift")):
            chosen = RECIPES_BY_ID["move_heavy_lift"]
            reason_zh = "角色正在搬运物品，已推荐蓄力托举并锁定道具不漂浮。"
            reason_en = "Carrying pose — recommended effortful lift with rigid prop attachment."
        else:
            chosen = RECIPES_BY_ID["move_weight_shift"]
            reason_zh = "已推荐移动重心微调动作，姿态自然稳定。"
            reason_en = "Recommended natural stepping weight shift."
    elif sk == "Precision":
        if any(k in pose for k in ("放大镜", "镜", "magnif", "loupe")):
            chosen = RECIPES_BY_ID["precision_lean_inspect"]
            reason_zh = "角色手持放大镜，已推荐凑近观察并保护镜框与眼区。"
            reason_en = "Magnifying glass detected — recommended lean-in inspect with rigid frame protection."
        else:
            chosen = RECIPES_BY_ID["precision_micro_adjust"]
            reason_zh = "精确选择推荐微幅稳态校准，确保点击落点稳如磐石。"
            reason_en = "Recommended ultra-steady micro-adjustment for pinpoint accuracy."

    # 2. Pixel-aware EyeRig safety check -> plain-language user note (NEVER technical codes!)
    eye_expr = chosen.default_eye_expr
    eye_note_zh = ""
    eye_note_en = ""
    if sprite is not None:
        small = sprite.convert("RGBA").resize((256, 256), Image.Resampling.LANCZOS)
        rig = get_cached_eye_rig(
            small,
            eye_hint_rgb=(palette or {}).get("eye_hint_rgb"),
            eye_override=eye_override,
            rig_points=state.get("rig_points"),
            build_layers=False,
        )
        if not rig.can_animate:
            eye_expr = "original"
            if rig.reason_code == "already_closed":
                eye_note_zh = "这张图已经闭眼，已保留原表情。"
                eye_note_en = "Eyes are already closed in this drawing — kept the original expression."
                if sk == "Person" and chosen.recipe_id == "person_wave_hello":
                    chosen = RECIPES_BY_ID["person_happy_interact"]
            elif rig.reason_code == "single_wink_original":
                eye_note_zh = "这张图原本是单眼眨眼，已保留原表情。"
                eye_note_en = "Original artwork is already winking — preserved as drawn."
            elif rig.reason_code == "prop_occluded":
                eye_note_zh = "道具遮挡了眼睛，暂时关闭眨眼以保护原画。"
                eye_note_en = "A prop covers the eye area — paused blinking to protect the artwork."
            elif rig.reason_code == "hair_occluded":
                eye_note_zh = "刘海遮挡较多，已保留原表情并维持身体动画。"
                eye_note_en = "Bangs heavily cover the eyes — preserved the original eyes while keeping body motion."
            else:
                eye_note_zh = "这张图的眼睛不太容易识别，已保留原表情（也可手动微调或上传闭眼图）。"
                eye_note_en = "Eyes were subtle to detect automatically — preserved the original expression (you can adjust manually or upload a closed-eye frame)."
        elif not rig.suitable_for_gaze and eye_expr in ("look_lr", "slight_gaze"):
            eye_expr = "natural"

    full_reason_zh = f"{reason_zh} {eye_note_zh}".strip() if eye_note_zh else reason_zh
    full_reason_en = f"{reason_en} {eye_note_en}".strip() if eye_note_en else reason_en

    return {
        "state_key": sk,
        "recipe_id": chosen.recipe_id,
        "label_zh": chosen.label_zh,
        "label_en": chosen.label_en,
        "eye_expression": eye_expr,
        "reason_zh": full_reason_zh,
        "reason_en": full_reason_en,
        "eye_note_zh": eye_note_zh,
        "eye_note_en": eye_note_en,
    }


# ==============================================================================
# PERIODIC ENVELOPE & ANALYTICAL FOURIER SPRING SOLVER (ZERO LOOP SEAM!)
# ==============================================================================
def _eval_periodic_catmull_rom(beats: Tuple[float, ...], phase_01: float) -> float:
    n = len(beats)
    pos = (phase_01 % 1.0) * n
    i1 = int(math.floor(pos)) % n
    u = pos - math.floor(pos)
    p0 = beats[(i1 - 1) % n]
    p1 = beats[i1]
    p2 = beats[(i1 + 1) % n]
    p3 = beats[(i1 + 2) % n]
    u2 = u * u
    u3 = u2 * u
    return 0.5 * (
        (2.0 * p1)
        + (-p0 + p2) * u
        + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * u2
        + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * u3
    )


def solve_periodic_spring_response(
    drive_signal: np.ndarray,
    *,
    omega_n: float = 2.2,
    damping_zeta: float = 0.55,
) -> np.ndarray:
    """
    Task E4: Exact steady-state periodic damped harmonic oscillator response in Fourier space:
      x'' + 2 * zeta * omega_n * x' + omega_n^2 * x = omega_n^2 * u(t)
    Transfer function at harmonic k (angular frequency w_k = 2*pi*k):
      H(w_k) = omega_n^2 / (omega_n^2 - w_k^2 + j * 2 * zeta * omega_n * w_k)
    Guarantees:
    - Natural physical phase lag & inertia overshoot for hair, accessories, and clothing hem
    - Differentiated softness/mass per body part via (omega_n, damping_zeta)
    - Mathematically ZERO loop discontinuity (frame N seamlessly equals frame 0)!
    """
    u = np.asarray(drive_signal, dtype=np.float64)
    n = len(u)
    if n < 3:
        return u.copy()
    U = np.fft.rfft(u)
    freqs = np.arange(len(U), dtype=np.float64) * 1.0  # harmonic index k (cycle=1)
    # Normalize w_k relative to fundamental cycle so tuning is invariant to n_frames!
    w = freqs * 1.0
    wn2 = float(omega_n) ** 2
    denom = (wn2 - w * w) + 1j * (2.0 * float(damping_zeta) * float(omega_n) * w)
    H = wn2 / np.where(np.abs(denom) < 1e-6, 1e-6, denom)
    X = U * H
    x = np.fft.irfft(X, n=n)
    # Shift slightly so frame 0 starts cleanly near 0 (keeps frame 0 aligned with confirmed static art)
    return x - x[0]


# ==============================================================================
# HIERARCHICAL CHARACTER RIG & COORDINATED MESH SYNTHESIZER (Tasks E1-E6)
# ==============================================================================
def _smooth_mask(w: np.ndarray, passes: int = 3) -> np.ndarray:
    out = w.astype(np.float32, copy=True)
    for _ in range(passes):
        pad = np.pad(out, 1, mode="edge")
        out = (4.0 * out + pad[1:-1, :-2] + pad[1:-1, 2:] + pad[:-2, 1:-1] + pad[2:, 1:-1]) / 8.0
    return out


@dataclass
class CharacterRigContext:
    recipe: PerformanceRecipe
    settings: Dict[str, Any]
    rig: MotionRig
    eye_rig: EyeRig
    parts: DollParts
    size: int
    grid: int
    unit: float
    # Hierarchical region weight fields on (grid, grid)
    head_mask: np.ndarray
    chest_mask: np.ndarray
    left_shoulder_mask: np.ndarray
    right_shoulder_mask: np.ndarray
    arms: List[np.ndarray]
    active_arm: int
    front_hair_tip: np.ndarray
    side_hair_tip: np.ndarray
    accessory_mask: np.ndarray
    hem_mask: np.ndarray
    prop_mask: np.ndarray
    protect_mask: np.ndarray
    brow_mask: np.ndarray
    mouth_mask: np.ndarray
    support_mask: np.ndarray
    neck_pivot: Tuple[float, float]
    prop_pivot: Tuple[float, float]


def build_character_rig_context(
    im: Image.Image,
    state: Dict[str, Any],
    palette: Dict[str, Any],
    *,
    eye_override: Optional[List[Any]] = None,
    recipe: Optional[PerformanceRecipe] = None,
) -> CharacterRigContext:
    """Build complete hierarchical CharacterRig regions & pivots once per state."""
    rec = recipe or resolve_recipe(state)
    settings = checked_motion(state, {})
    small = im.resize((256, 256), Image.Resampling.LANCZOS)
    plan = resolve_unified_eye_plan(
        small,
        state_spec=dict(state, blink=True),
        palette=palette,
        eye_override=eye_override,
    )
    eyes = plan["effective_eyes"]
    eye_rig: EyeRig = plan["rig"]
    sc = im.width / 256.0
    parts = DollParts(small, eyes, settings)
    rig = MotionRig(
        im.size,
        im.getbbox(),
        [tuple(v * sc for v in p) for p in eyes],
        dict(settings, motion_mode="performance"),
        sprite=im,
    )
    grid = rig.grid.shape[0]
    x, y = rig.grid[..., 0], rig.grid[..., 1]
    unit = rig.unit / 100.0
    sz = im.width

    def region(*names: str) -> np.ndarray:
        return _smooth_mask(parts.weight(names, grid), passes=3)

    # 1. Neck pivot & Head / Chest / Shoulder hierarchy
    bbox = im.getbbox() or (0, 0, sz, sz)
    neck_x = float(parts.points["neck"][0]) * sz if "neck" in parts.points else float(0.5 * (bbox[0] + bbox[2]))
    neck_y = float(parts.points["neck"][1]) * sz if "neck" in parts.points else float(bbox[1] + 0.48 * max(1, bbox[3] - bbox[1]))
    head_mask = rig.head
    chest_mask = np.clip(rig.body * (1.0 - head_mask * 0.72), 0.0, 1.0)

    ls_pt = np.array(parts.points["left_shoulder"]) * sz
    rs_pt = np.array(parts.points["right_shoulder"]) * sz
    sh_r = max(12.0, 18.0 * unit)
    left_sh = np.exp(-((x - ls_pt[0]) ** 2 + (y - ls_pt[1]) ** 2) / (sh_r ** 2)) * (1.0 - rig.face)
    right_sh = np.exp(-((x - rs_pt[0]) ** 2 + (y - rs_pt[1]) ** 2) / (sh_r ** 2)) * (1.0 - rig.face)

    # 2. Arms (Shoulder -> Arm -> Hand chain with root locked at shoulder!)
    arms: List[np.ndarray] = []
    for side in ("left", "right"):
        shoulder = np.array(parts.points[side + "_shoulder"]) * sz
        wrist = np.array(parts.points[side + "_hand"]) * sz
        vx, vy = wrist - shoulder
        along = np.clip(((x - shoulder[0]) * vx + (y - shoulder[1]) * vy) / max(1.0, vx * vx + vy * vy), 0.0, 1.0)
        sleeve = region(side + "_sleeve")
        hand = region(side + "_hand")
        # Root at shoulder = 0, full excursion at hand!
        influence = np.maximum(hand, sleeve * (0.12 + 0.88 * along))
        if side + "_hand" in settings["rig_points"]:
            influence = np.maximum(
                influence,
                np.exp(-((x - wrist[0]) ** 2 + (y - wrist[1]) ** 2) / max(1.0, 11.0 * unit) ** 2),
            )
        arms.append(np.clip(influence * (1.0 - rig.face), 0.0, 1.0))

    # Determine active arm from recipe + pose prompt cues
    if rec.arm_side == "left":
        active_arm = 0
    elif rec.arm_side == "right":
        active_arm = 1
    else:
        active_arm = 1 if rec.state_key in ("Diagonal2", "HandWriting", "Person", "Pin") else 0
    words = str(state.get("pose_prompt", "")).lower()
    if "画面左" in words or "viewer's left" in words or "viewer’s left" in words:
        active_arm = 0
    elif "画面右" in words or "viewer's right" in words or "viewer’s right" in words:
        active_arm = 1

    # 3. Root-locked Hair & Head-Accessory Secondary Motion fields (Task E4)
    # Root stays 100% locked to skull; displacement ramps smoothly toward free tips!
    fringe_raw = region("fringe")
    side_hair_raw = np.maximum(region("hair_left"), region("hair_right"))
    crown_y = float(bbox[1]) + 0.14 * max(1.0, float(bbox[3] - bbox[1]))
    head_h = max(16.0, float(neck_y - crown_y))
    tip_ramp = np.clip((y - crown_y) / max(1.0, head_h * 1.15), 0.0, 1.0) ** 1.35
    front_hair_tip = np.clip(fringe_raw * np.clip(tip_ramp * 1.2, 0.0, 0.85) * (1.0 - rig.face * 0.65), 0.0, 1.0)
    side_hair_tip = np.clip(side_hair_raw * tip_ramp * (1.0 - rig.face * 0.85), 0.0, 1.0)

    # Head accessories (hats/ears/ribbons strictly above forehead crown)
    acc_band = np.clip((crown_y + head_h * 0.28 - y) / max(10.0, head_h * 0.45), 0.0, 1.0)
    accessory_mask = np.clip(head_mask * acc_band * (1.0 - rig.face), 0.0, 1.0)

    # 4. Rigid Prop & Protected Regions (Task E5)
    prop_mask = region("prop")
    if "prop" in rig.brush:
        prop_mask = np.maximum(prop_mask, rig.brush["prop"])
    protect_mask = region("protect")
    if "protect" in rig.brush:
        protect_mask = np.maximum(protect_mask, rig.brush["protect"])

    if prop_mask.max() > 0.08:
        pw = np.maximum(prop_mask, 0.0)
        p_sum = float(pw.sum())
        prop_pivot = (float((x * pw).sum() / p_sum), float((y * pw).sum() / p_sum))
    else:
        prop_pivot = (float(neck_x), float(neck_y + 18.0 * unit))

    # 5. Subtle Eyebrow & Mouth Micro-Warp Masks ONLY when EyeRig cleanly localized real eyes! (Task E6)
    brow_mask = np.zeros_like(head_mask)
    mouth_mask = np.zeros_like(head_mask)
    if eye_rig.can_animate and len(eye_rig.eyes) >= 2:
        el, er = eye_rig.eyes[0], eye_rig.eyes[1]
        ec_x = 0.5 * (el.cx + er.cx) * sc
        ec_y = 0.5 * (el.cy + er.cy) * sc
        inter = max(10.0, math.hypot((er.cx - el.cx) * sc, (er.cy - el.cy) * sc))
        avg_ry = 0.5 * (el.ry + er.ry) * sc
        # Eyebrow band strictly ABOVE the eyes (never overlapping iris!)
        for e in (el, er):
            bx = e.cx * sc
            by = (e.cy - e.ry * 1.48) * sc
            brow_mask = np.maximum(
                brow_mask,
                np.exp(-(((x - bx) / max(4.0, e.rx * sc * 1.05)) ** 2 + ((y - by) / max(3.0, avg_ry * 0.55)) ** 2)),
            )
        # Mouth zone strictly BELOW the eyes inside lower face (subtle corners only!)
        my = ec_y + max(avg_ry * 1.65, inter * 0.42)
        mouth_mask = np.exp(-(((x - ec_x) / max(5.0, inter * 0.34)) ** 2 + ((y - my) / max(3.5, avg_ry * 0.50)) ** 2))
        mouth_mask *= np.clip(rig.face, 0.0, 1.0)

    fixed = np.maximum(region("fixed"), rig.brush.get("fixed", 0.0))
    strength = settings["motion_strength"] / 100.0
    support_mask = rig.edge * (1.0 - fixed) * strength
    if "base" in settings["rig_points"]:
        support_mask *= rig.support

    return CharacterRigContext(
        recipe=rec,
        settings=settings,
        rig=rig,
        eye_rig=eye_rig,
        parts=parts,
        size=sz,
        grid=grid,
        unit=unit,
        head_mask=head_mask,
        chest_mask=chest_mask,
        left_shoulder_mask=left_sh,
        right_shoulder_mask=right_sh,
        arms=arms,
        active_arm=active_arm,
        front_hair_tip=front_hair_tip,
        side_hair_tip=side_hair_tip,
        accessory_mask=accessory_mask,
        hem_mask=rig.hem,
        prop_mask=prop_mask,
        protect_mask=protect_mask,
        brow_mask=brow_mask,
        mouth_mask=mouth_mask,
        support_mask=support_mask,
        neck_pivot=(neck_x, neck_y),
        prop_pivot=prop_pivot,
    )


def precompute_coordinated_tracks(
    ctx: CharacterRigContext,
    body_frames: int,
) -> Dict[str, np.ndarray]:
    """
    Precompute all phased body, head, shoulder, arm, spring-lagged hair/accessory/hem,
    and facial-coordination tracks for one seamless body cycle of length `body_frames`.
    """
    rec = ctx.recipe
    beats = PHASE_ENVELOPES.get(rec.envelope, PHASE_ENVELOPES["calm_breathe"])
    phases = np.arange(body_frames, dtype=np.float64) / float(max(1, body_frames))

    # Primary impulse track (8-beat Catmull-Rom)
    primary = np.array([_eval_periodic_catmull_rom(beats, float(p)) for p in phases], dtype=np.float64)
    breath = np.array([_eval_periodic_catmull_rom(PHASE_ENVELOPES["calm_breathe"], float(p)) for p in phases], dtype=np.float64)

    # Gaze leads the head motion by ~8% cycle so eyes ALWAYS look BEFORE head turns (Task E2!)
    gaze_lead = np.array([_eval_periodic_catmull_rom(beats, float(p + 0.085)) for p in phases], dtype=np.float64)

    # Head follows slightly after body anticipation (subtle organic lag ~5%)
    head_drive = np.array([_eval_periodic_catmull_rom(beats, float(p - 0.045)) for p in phases], dtype=np.float64)
    head_drive -= head_drive[0]

    # Secondary analytical periodic springs (ZERO loop seam, distinct physics per material!)
    if ctx.settings.get("follow_through", True):
        # Bangs: lighter, faster spring; Side/Long hair: heavier, deeper lag; Accessories: crisp firmer bounce
        bangs_lag = solve_periodic_spring_response(head_drive, omega_n=2.8, damping_zeta=0.66) - head_drive
        hair_lag = solve_periodic_spring_response(head_drive, omega_n=1.85, damping_zeta=0.46) - head_drive
        acc_lag = solve_periodic_spring_response(head_drive, omega_n=3.3, damping_zeta=0.58) - head_drive
        hem_lag = solve_periodic_spring_response(primary, omega_n=2.2, damping_zeta=0.56) - primary
    else:
        bangs_lag = np.zeros_like(primary)
        hair_lag = np.zeros_like(primary)
        acc_lag = np.zeros_like(primary)
        hem_lag = np.zeros_like(primary)

    return {
        "primary": primary,
        "breath": breath,
        "gaze_lead": gaze_lead,
        "head_drive": head_drive,
        "bangs_lag": bangs_lag,
        "hair_lag": hair_lag,
        "acc_lag": acc_lag,
        "hem_lag": hem_lag,
    }


def build_coordinated_mesh(
    ctx: CharacterRigContext,
    tracks: Dict[str, np.ndarray],
    frame_idx: int,
) -> list:
    """
    Build one frame's hierarchical inverse mesh warp preserving:
    - Rigid skull/face proportions (rotating strictly around neck pivot!)
    - Counter-balancing shoulders & connected arm/hand chains
    - Root-locked spring-lagged bangs, side hair, accessories & clothing hem
    - Rigid hand-attached prop transformation (ZERO rubber bending or floating!)
    - Subtle brow/mouth micro-motion ONLY when cleanly detected
    """
    i = frame_idx % len(tracks["primary"])
    rec = ctx.recipe
    rig = ctx.rig
    u = ctx.unit

    prim = float(tracks["primary"][i])
    br = float(tracks["breath"][i])
    hd = float(tracks["head_drive"][i])
    blag = float(tracks["bangs_lag"][i])
    hlag = float(tracks["hair_lag"][i])
    alag = float(tracks["acc_lag"][i])
    hemlag = float(tracks["hem_lag"][i])

    # 1. Head rotation around Neck Pivot + subtle nod & chest breath
    angle = -math.radians(rec.head_tilt_deg * hd)
    ca, sa = math.cos(angle), math.sin(angle)
    rx = rig.grid[..., 0] - ctx.neck_pivot[0]
    ry = rig.grid[..., 1] - ctx.neck_pivot[1]

    dx = ((ca - 1.0) * rx - sa * ry) * ctx.head_mask
    dy = (sa * rx + (ca - 1.0) * ry) * ctx.head_mask

    # Head nod (vertical micro-shift anchored cleanly at head)
    dy -= u * rec.head_nod_y * hd * ctx.head_mask

    # Body sway + chest lift + organic baseline breathing
    dx -= u * rec.body_sway_x * prim * ctx.rig.body
    dy += u * (rec.body_lift_y * prim + 0.48 * br) * ctx.rig.body
    # Subtle chest ribcage breathing expansion (only 0.45% scale — alive, never fat/thin!)
    dy += u * 0.32 * br * ctx.chest_mask

    # Optional subtle lean-in / pull-back zoom around face center
    if abs(rec.lean_zoom) > 1e-4:
        zf = rec.lean_zoom * hd
        dx -= zf * rx * ctx.head_mask
        dy -= zf * ry * ctx.head_mask

    # 2. Shoulder Counter-Balance (when head tilts right, opposite shoulder balances gently!)
    if abs(rec.shoulder_counter) > 1e-4:
        sh_shift = u * rec.shoulder_counter * hd
        dy -= sh_shift * ctx.left_shoulder_mask
        dy += sh_shift * ctx.right_shoulder_mask

    # 3. Secondary Motion: Bangs, Long Side Hair, Head Accessories & Clothing Hem (Task E4)
    # Note: strictly root-locked via `front_hair_tip` / `side_hair_tip` ramps — ZERO skull separation!
    h_mult = rec.hair_sway_mult
    dx += u * (1.8 * blag * h_mult) * ctx.front_hair_tip
    dy += u * (0.55 * abs(blag) * h_mult) * ctx.front_hair_tip
    dx += u * (3.2 * hlag * h_mult) * ctx.side_hair_tip
    dy += u * (0.95 * hlag * h_mult) * ctx.side_hair_tip
    dx += u * (1.6 * alag * h_mult) * ctx.accessory_mask
    dy -= u * (0.85 * alag * h_mult) * ctx.accessory_mask
    dx += u * (1.4 * hemlag) * ctx.hem_mask
    dy += u * (0.95 * hemlag) * ctx.hem_mask

    # 4. Arm & Hand Chain Choreography (Task E1 & E5)
    if rec.arm_mode != "none":
        for j, arm in enumerate(ctx.arms):
            if rec.arm_mode == "active" and j != ctx.active_arm:
                continue
            sign_x = 1.0
            sign_y = 1.0
            if rec.arm_mode == "both_mirror" and j != ctx.active_arm:
                sign_x = -1.0
            elif rec.arm_mode == "alternate" and j != ctx.active_arm:
                alt_p = float(tracks["primary"][(i + len(tracks["primary"]) // 2) % len(tracks["primary"])])
                dx -= u * rec.wrist_dx * alt_p * arm
                dy -= u * rec.wrist_dy * alt_p * arm
                continue
            dx -= u * rec.wrist_dx * prim * arm * sign_x
            dy -= u * rec.wrist_dy * prim * arm * sign_y

    # 5. Subtle Facial Expression Coordination (Eyebrow + Mouth micro-warp ONLY when detected!) (Task E6)
    if abs(rec.brow_lift) > 1e-4 and ctx.brow_mask.max() > 0.05:
        dy += u * (0.85 * rec.brow_lift * hd) * ctx.brow_mask
    if abs(rec.mouth_lift) > 1e-4 and ctx.mouth_mask.max() > 0.05:
        dy += u * (0.55 * rec.mouth_lift * hd) * ctx.mouth_mask

    # 6. Rigid Hand-Prop Coupling & Protection (Task E5)
    # Guarantees books, pens, maps, magnifying glasses, food & heavy boxes move as ONE solid rigid unit
    # locked to the active hand / torso without EVER rubber-bending or floating away!
    for role, mask in (("prop", ctx.prop_mask), ("protect", ctx.protect_mask)):
        if mask.max() < 0.05:
            continue
        w_sum = max(1e-4, float(mask.sum()))
        if role == "prop" and rec.prop_mode in ("book", "map", "magnifier", "rigid_world"):
            # Stable held prop: gentle rigid follow anchored to torso/hands (minimal bend = 0!)
            rigid_dx = float((dx * mask).sum()) / w_sum * 0.45
            rigid_dy = float((dy * mask).sum()) / w_sum * 0.45
            dx = dx + (rigid_dx - dx) * mask
            dy = dy + (rigid_dy - dy) * mask
        elif role == "prop" and rec.prop_mode in ("pen", "food", "hand_attached", "heavy_box", "offer_item"):
            # Strictly locked to active hand / twin hands average rigid displacement!
            arm_ref = ctx.arms[ctx.active_arm] if rec.arm_mode == "active" else np.maximum(ctx.arms[0], ctx.arms[1])
            ref_m = mask * (0.35 + 0.65 * arm_ref)
            r_sum = max(1e-4, float(ref_m.sum()))
            rigid_dx = float((dx * ref_m).sum()) / r_sum
            rigid_dy = float((dy * ref_m).sum()) / r_sum
            dx = dx + (rigid_dx - dx) * mask
            dy = dy + (rigid_dy - dy) * mask
        else:
            rigid_dx = float((dx * mask).sum()) / w_sum
            rigid_dy = float((dy * mask).sum()) / w_sum
            dx = dx + (rigid_dx - dx) * mask
            dy = dy + (rigid_dy - dy) * mask

    dx *= ctx.support_mask
    dy *= ctx.support_mask

    # Smooth Jacobian safety clamp: mathematically prevents mesh foldovers / rubber tearing!
    peak = (
        float(np.max(np.hypot(np.diff(dx, axis=0), np.diff(dy, axis=0)))) ** 2
        + float(np.max(np.hypot(np.diff(dx, axis=1), np.diff(dy, axis=1)))) ** 2
    ) ** 0.5
    scale = min(1.0, 0.56 * ctx.size / (ctx.grid - 1) / max(0.01, peak))
    nodes = rig.grid + np.stack([dx, dy], axis=-1) * scale
    corners = np.concatenate((nodes[:-1, :-1], nodes[1:, :-1], nodes[1:, 1:], nodes[:-1, 1:]), axis=-1)
    return list(zip(rig.boxes, corners.reshape(-1, 8).tolist()))


def render_coordinated_doll_frames(
    sticker: Image.Image,
    state: Dict[str, Any],
    palette: Dict[str, Any],
    *,
    n_frames: int = 24,
    fps: int = 20,
    out_size: int = 256,
    eye_override: Optional[List[Any]] = None,
    blink_sprite: Optional[Image.Image] = None,
    half_blink_sprite: Optional[Image.Image] = None,
    seq_eye_sprites: Optional[List[Image.Image]] = None,
    natural_blink_cycle: bool = False,
) -> List[Image.Image]:
    """
    Master RC16 Coordinated Animation Renderer (Tasks B4, D2, E1-E6, F):
    1. Builds hierarchical CharacterRigContext + 8-beat phased body & spring-lagged secondary tracks.
    2. When `natural_blink_cycle=True` and body cycle < 2.8s (e.g. 24f@20fps = 1.2s),
       composes a multi-second natural cycle (e.g. 72f=3.6s or 96f=4.8s) where:
       - Body warps are computed ONLY ONCE for the 24 body poses (zero redundant body compute!)
       - Open-eye body frames are cached and REUSED across repeated cycles (enabling compact ANI `seq `!)
       - Only the ~6-10 frames where eye openness/gaze differs from identity are uniquely warped!
    3. Eyes ALWAYS render in original static coordinates BEFORE body mesh warp so eyes stay
       100% locked to the moving/tilting head with ZERO coordinate drift!
    4. Frame 0 is bit-identical to the confirmed static sprite.
    """
    work_sz = max(256, min(512, out_size))
    im = sticker.convert("RGBA").resize((work_sz, work_sz), Image.Resampling.LANCZOS)
    rec = resolve_recipe(state)
    ctx = build_character_rig_context(im, state, palette, eye_override=eye_override, recipe=rec)

    body_frames = max(1, int(n_frames))
    from .eyes.compositor import effective_expression
    expr_req = effective_expression(state, rec.default_eye_expr)
    blink_on = bool(state.get("blink", True))
    mult = (
        compute_natural_cycle_multiplier(
            body_frames,
            fps,
            expr_req,
            state_key=str(state.get("key") or "Normal"),
            blink_enabled=blink_on,
        )
        if natural_blink_cycle
        else 1
    )
    total_frames = body_frames * mult

    # Precompute body meshes once per body cycle (24 meshes even for 96-step 4.8s loops!)
    tracks = precompute_coordinated_tracks(ctx, body_frames)
    meshes = [
        None if (k == 0 or ctx.settings["motion_strength"] == 0) else build_coordinated_mesh(ctx, tracks, k)
        for k in range(body_frames)
    ]

    # Render decoupled continuous EyeTimeline in ORIGINAL STATIC COORDINATES!
    state_for_eyes = dict(state)
    state_for_eyes["eye_style"] = expr_req
    # Use the same periodic clock as the body, even during extended blink cycles.
    lead = tracks["gaze_lead"]
    offsets = (lead - lead[0]) * (ctx.settings["motion_strength"] / 100.0)
    gaze_track = [(float(d * rec.gaze_lead_x), float(d * rec.gaze_lead_y)) for d in offsets]
    eye_frames, _, eye_tl = render_eye_sequence_for_sprite(
        im,
        state_spec=state_for_eyes,
        gaze_track=gaze_track,
        palette=palette,
        n_frames=total_frames,
        fps=fps,
        eye_override=eye_override,
        blink_sprite=blink_sprite,
        half_blink_sprite=half_blink_sprite,
        seq_eye_sprites=seq_eye_sprites,
    )

    # Cache open-eye warped body frames so 96-step 4.8s cycles reuse the exact 24 open body frames
    # (3x faster rendering + exact byte identity for Windows RIFF ACON `seq ` deduplication!)
    open_warped_cache: Dict[int, Image.Image] = {}
    out_frames: List[Image.Image] = []
    for i in range(total_frames):
        bi = i % body_frames
        fs = eye_tl[i]
        mesh = meshes[bi]
        if fs.is_identity and bi in open_warped_cache:
            out_frames.append(open_warped_cache[bi])
            continue

        src = eye_frames[i]
        if mesh is None:
            warped = src.copy()
        else:
            warped = src.transform(im.size, Image.Transform.MESH, mesh, Image.Resampling.BICUBIC)
        if work_sz != out_size:
            warped = warped.resize((out_size, out_size), Image.Resampling.LANCZOS)
        if fs.is_identity:
            open_warped_cache[bi] = warped
        out_frames.append(warped)

    return out_frames
