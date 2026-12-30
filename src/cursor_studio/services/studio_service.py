"""
Hardened Unified StudioService — single source of truth for CLI, Web Workbench, and AI Agents.
Implements V1.0 Beta 2 reliability & transactional guarantees:
- P0-1: Unified overwrite protection across init/quick/demo (default overwrite=False; strict bool True required)
- P0-2: Artifact-versioned human gate enforcement (`gate_approvals` + `gate_versions`, never stage-index shortcut)
- P0-3: Auto-slicing of raw/sheet1..3 after generation & checkpoint resume + transactional Windows apply
- P0-4: Complete downstream staleness invalidation blocking confirmation, verification, and installation of stale builds
- P1-7: Re-entrant per-project mutex protecting concurrent writes to project state & artifacts
- P1-8: Atomic `project.json` persistence with `.bak` recovery + incremental packaging cache
"""

from __future__ import annotations

import inspect
import io
import json
import re
import shutil
import tempfile
import threading
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple
from PIL import Image

from cursor_studio.core import rife
from cursor_studio.config import require_strict_bool_true
from cursor_studio.core.chroma_extractor import extract_single_sprite, extract_sprite_sheet
from cursor_studio.core.materials import save_materials
from cursor_studio.core.layout_engine import (
    compose_cursor_frame, checked_layout, pointer_width,
    compose_pointer_only_frame,
    get_ratio_preset,
)
from cursor_studio.core.live2d_animator import (
    ANIMATION_ENGINE_VERSION,
    animate_sprite_frames,
    detect_eyes_universal,
    resolve_blink_plan,
)
from cursor_studio.core.mac_packager import export_macos_cape
from cursor_studio.core.motion import EYE_STYLES, MOTIONS, PARTICLES, checked_motion, motion_settings, render_settings, recommend_motion
from cursor_studio.core.palette import extract_palette_from_image, hex_to_rgba
from cursor_studio.core.pointer_engine import POINTER_HOTSPOTS_256, POINTER_VERSION, pointer_moves, pointer_revision, render_pointer_icon
from cursor_studio.core.preview_builder import (
    render_animated_grid_gif,
    render_dark_cutout_qa,
    render_pilot_preview,
    render_real_size_qa,
    render_static_grid,
    save_animated_gif,
    write_interactive_preview_html,
)
from cursor_studio.core.quick_variants import (
    generate_demo_mascot_image,
    synthesize_17_quick_variants,
)
from cursor_studio.core.verifier import verify_project_exports
from cursor_studio.core.win_applier import (
    apply_windows_cursor_folder,
    get_softcursor_status,
    inspect_windows_cursor_status,
    restore_windows_cursors,
    set_softcursor_mode,
)
from cursor_studio.core.win_packager import (
    build_install_inf,
    bundle_preset_zip,
    encode_ani_from_frames,
    write_portable_windows_installer,
)
from cursor_studio.paths import get_default_projects_root, get_examples_dir
from cursor_studio.providers import (
    get_default_provider_name,
    list_all_provider_capabilities,
    resolve_provider,
)
from cursor_studio.providers.base import (
    ExternalUploadConfirmationRequiredError,
    PaidConfirmationRequiredError,
    build_pilot_prompt,
    build_static_batch_prompts,
)
from cursor_studio.prompts import (
    ImageValidationError,
    build_all_task_cards,
    build_single_rework_card,
    export_project_task_pack_zip,
    inspect_generation_quality,
    validate_character_analysis_json,
    validate_image_file,
)
from cursor_studio.prompts.engine import VALID_MOTIFS, VALID_STYLES
from cursor_studio.prompts.poses import pose_menu, prompt_draft
from cursor_studio.sheets import SHEETS, PILOT_IDS
from cursor_studio.schema import (
    HUMAN_GATE_STAGES,
    STAGES,
    ProjectManifest,
    StageTransitionError,
    _atomic_write_bytes,
    ascii_slug,
    load_pointer_styles,
    sha256_dict,
    sha256_file,
    slugify_name,
    utc_now_iso,
)
from cursor_studio.services.export_service import (
    build_exports_manifest as _build_exports_manifest_fn,
    build_stickers_zip_bytes as _build_stickers_zip_bytes_fn,
    build_windows_theme_pack_zip as _build_windows_theme_pack_zip_fn,
    check_dist_file_downloadable as _check_dist_file_downloadable_fn,
    inspect_sticker_pack as _inspect_sticker_pack_fn,
)
from cursor_studio.services.task_manager import TaskCancelledError

ProgressCb = Optional[Callable[[int, int, str], None]]

_PROJECT_LOCKS_GUARD = threading.Lock()
_PROJECT_LOCKS: Dict[str, threading.RLock] = {}


def _get_project_lock(project_dir: Path) -> threading.RLock:
    key = str(project_dir.resolve()).lower()
    with _PROJECT_LOCKS_GUARD:
        lk = _PROJECT_LOCKS.get(key)
        if lk is None:
            lk = threading.RLock()
            _PROJECT_LOCKS[key] = lk
        return lk


def _check_cancel(cancel_event: Optional[threading.Event]) -> None:
    if cancel_event is not None and cancel_event.is_set():
        raise TaskCancelledError("Cancelled by user")


def _load_rgba(path: Path) -> Image.Image:
    with Image.open(path) as im:
        return im.convert("RGBA")


def _validate_project_params(
    *,
    fps: Any = None,
    n_frames: Any = None,
    pointer_style: Any = None,
    motif: Any = None,
    default_presets: Any = None,
    platforms: Any = None,
) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    if fps is not None:
        if type(fps) is not int or not (1 <= fps <= 60):
            raise ValueError(f"Invalid fps={fps!r}: expected integer in [1, 60].")
        out["fps"] = fps
    if n_frames is not None:
        if type(n_frames) is not int or not (1 <= n_frames <= 60):
            raise ValueError(f"Invalid n_frames={n_frames!r}: expected integer in [1, 60].")
        out["n_frames"] = n_frames
    if pointer_style is not None:
        if not isinstance(pointer_style, str) or pointer_style not in VALID_STYLES:
            raise ValueError(f"Invalid pointer_style={pointer_style!r}: expected one of {list(VALID_STYLES)}.")
        out["pointer_style"] = pointer_style
    if motif is not None:
        if not isinstance(motif, str) or motif not in VALID_MOTIFS:
            raise ValueError(f"Invalid motif={motif!r}: expected one of {list(VALID_MOTIFS)}.")
        out["motif"] = motif
    if default_presets is not None:
        if not isinstance(default_presets, (list, tuple)) or not default_presets or not all(isinstance(p, str) for p in default_presets):
            raise ValueError("default_presets must be a non-empty list of preset letters (A..E).")
        norm_p = list(dict.fromkeys(p.upper() for p in default_presets))
        if not set(norm_p) <= {"A", "B", "C", "D", "E"}:
            raise ValueError(f"Invalid default_presets={default_presets!r}: choose from A..E.")
        out["default_presets"] = norm_p
    if platforms is not None:
        if not isinstance(platforms, (list, tuple)) or not platforms or not all(isinstance(p, str) for p in platforms):
            raise ValueError("platforms must be a non-empty list of target platforms (windows, macos).")
        norm_pl = list(dict.fromkeys(p.lower() for p in platforms))
        if not set(norm_pl) <= {"windows", "macos"}:
            raise ValueError(f"Invalid platforms={platforms!r}: choose from windows, macos.")
        out["platforms"] = norm_pl
    return out


class StudioService:
    def __init__(self, projects_root: Optional[Path] = None):
        self.projects_root = Path(projects_root).resolve() if projects_root else get_default_projects_root()
        self.projects_root.mkdir(parents=True, exist_ok=True)
        self._preview_lock = threading.Lock()
        self._preview_cache = {}
        self._loop_cache = {}
        self._loop_bytes = 0
        self._eye_cache_lock = threading.Lock()
        self._eye_plan_cache: Dict[Tuple[Any, ...], Dict[str, Any]] = {}

    # ------------------------------------------------------------------
    # Discovery & Metadata
    # ------------------------------------------------------------------
    def project_dir(self, project_name: str) -> Path:
        return self.projects_root / slugify_name(project_name)

    def _project_lock(self, project_name: str) -> threading.RLock:
        return _get_project_lock(self.project_dir(project_name))

    def list_projects(self) -> List[Dict[str, Any]]:
        items = []
        if not self.projects_root.exists():
            return items
        for sub in sorted(self.projects_root.iterdir()):
            if sub.is_dir() and ((sub / "project.json").is_file() or (sub / "project.json.bak").is_file()):
                try:
                    m = ProjectManifest.load(sub)
                    items.append({
                        "project_name": m.project_name,
                        "ascii_name": m.ascii_name,
                        "display_title": m.display_title,
                        "stage": m.stage,
                        "provider": m.provider,
                        "pointer_style": m.pointer_style,
                        "stale_artifacts": dict(m.stale_artifacts),
                        "updated_at": m.updated_at,
                    })
                except Exception:
                    continue
        return items

    def _inspect_sticker_pack(
        self,
        pdir: Path,
        m: ProjectManifest,
        kind: str,
        valid_gates: Optional[Dict[str, bool]] = None,
    ) -> Dict[str, Any]:
        return _inspect_sticker_pack_fn(pdir, m, kind, valid_gates=valid_gates)

    def _build_exports_manifest(
        self,
        pdir: Path,
        m: ProjectManifest,
        valid_gates: Dict[str, bool],
    ) -> Dict[str, Any]:
        return _build_exports_manifest_fn(pdir, m, valid_gates)

    def check_dist_file_downloadable(self, project_name: str, rel_posix: str) -> None:
        with self._project_lock(project_name):
            pdir = self.project_dir(project_name)
            m = ProjectManifest.load(pdir)
            _check_dist_file_downloadable_fn(pdir, m, rel_posix)

    def get_project_status(self, project_name: str) -> Dict[str, Any]:
        pdir = self.project_dir(project_name)
        m = ProjectManifest.load(pdir)
        stickers = sorted((pdir / "stickers_static").glob("*.png")) if (pdir / "stickers_static").exists() else []
        anim_gifs = sorted((pdir / "stickers_animated").glob("*.gif")) if (pdir / "stickers_animated").exists() else []
        bframes = [
            str(st["key"])
            for st in m.states
            if (pdir / "raw" / f"bframe_{st['key']}.png").is_file()
        ]
        raw_sheets_imported = sorted(
            sk for sk in SHEETS
            if sk in m.raw_sheets and (pdir / m.raw_sheets[sk]).is_file()
        )
        blink_refs = [
            str(st["key"])
            for st in m.states
            if m.uses_blink_file(st["key"]) and (pdir / "raw" / f"blink_{st['key']}.png").is_file()
        ]
        valid_gates = {g: m.is_gate_valid(g, pdir) for g in ("planned", "pilot_approved", "static_approved", "animated_approved")}
        exports = self._build_exports_manifest(pdir, m, valid_gates)
        return {
            "manifest": m.to_dict(),
            "stages": STAGES,
            "stage_index": m.stage_index(),
            "valid_gates": valid_gates,
            "stale_artifacts": dict(m.stale_artifacts),
            "bframes_present": bframes,
            "blink_references": blink_refs,
            "raw_sheets_imported": raw_sheets_imported,
            "static_files": [p.name for p in stickers],
            "has_character_analysis": bool(m.character_analysis),
            "motion_options": MOTIONS,
            "doll_library": self.doll_catalog(m),
            "particle_options": PARTICLES,
            "eye_options": EYE_STYLES,
            "pose_tracks": [s["key"] for s in m.states if (pdir/"raw"/f"poses_{s['key']}.png").is_file()],
            "rife_status": rife.status(),
            "motion_settings": {st["key"]: motion_settings(st) for st in m.states},
            "qa_reports": dict(m.qa_reports),
            "counts": {
                "static_stickers": len(stickers),
                "animated_stickers": len(anim_gifs),
                "bframes": len(bframes),
            },
            "assets": {
                "source_exists": bool(m.source_image and (pdir / m.source_image).is_file()),
                "pilot_preview_exists": (pdir / "pilot" / "pilot_preview.png").is_file(),
                "static_grid_exists": (pdir / "previews" / "static_grid.png").is_file(),
                "animated_gif_exists": (pdir / "previews" / "animated_preview.gif").is_file(),
                "preview_html_exists": (pdir / "preview.html").is_file(),
                "dist_exists": (pdir / "dist").exists(),
            },
            "exports": exports,
        }

    def list_providers(self) -> List[Dict[str, Any]]:
        return list_all_provider_capabilities()

    def get_styles_catalog(self) -> Dict[str, Any]:
        return load_pointer_styles()

    @staticmethod
    def _eye_reason_code(status: str, blink_rejected: bool) -> str:
        if status == "override":
            return "manual_override"
        if status == "blink_sprite":
            return "blink_sprite_valid"
        if status == "auto":
            return "blink_sprite_fallback_auto" if blink_rejected else "auto_detected"
        if status == "missing_eyes":
            return "missing_eyes"
        if status == "no_sticker":
            return "no_sticker"
        return "no_blink"

    def _resolve_state_blink_plan_cached(
        self,
        pdir: Path,
        m: ProjectManifest,
        st: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Resolve canonical 256px unified RC15 eye plan with (mtime_ns, size)-keyed caching."""
        key = str(st["key"])
        sp_p = self._sticker_path(pdir, st)
        blink_p = pdir / "raw" / f"blink_{key}.png"
        half_p = pdir / "raw" / f"halfblink_{key}.png"
        blink_on = bool(st.get("blink", False))
        raw_override = m.eye_overrides.get(key) or []
        sp_stat = sp_p.stat() if sp_p.is_file() else None
        bl_stat = blink_p.stat() if m.uses_blink_file(key) and blink_p.is_file() else None
        hb_stat = half_p.stat() if half_p.is_file() else None

        cache_key = (
            str(pdir.resolve()),
            key,
            blink_on, st.get("eye_style"), json.dumps(st.get("rig_points"), sort_keys=True),
            (sp_stat.st_mtime_ns, sp_stat.st_size) if sp_stat else None,
            (bl_stat.st_mtime_ns, bl_stat.st_size) if bl_stat else None,
            (hb_stat.st_mtime_ns, hb_stat.st_size) if hb_stat else None,
            json.dumps(raw_override, sort_keys=True),
            json.dumps(m.palette.get("eye_hint_rgb"), sort_keys=True),
        )
        with self._eye_cache_lock:
            hit = self._eye_plan_cache.get(cache_key)
            if hit is not None:
                return dict(hit)

        if sp_stat is None:
            status = "no_sticker" if blink_on else "no_blink"
            out = {
                "sticker_exists": False,
                "auto_eyes_256": [],
                "override_eyes_256": raw_override,
                "valid_override_count": 0,
                "partial_override": len(raw_override) == 1,
                "blink_enabled": blink_on,
                "blink_sprite_exists": bl_stat is not None,
                "half_blink_exists": hb_stat is not None,
                "blink_sprite_usable": False,
                "blink_sprite_rejected": False,
                "status": status,
                "reason_code": self._eye_reason_code(status, False),
                "message_zh": "尚未导入对应素材" if blink_on else "当前动作已设为保持原表情",
                "message_en": "Static artwork not imported yet" if blink_on else "Set to keep original expression",
                "open_state": "uncertain",
                "degraded": False,
                "tier": 4,
                "will_blink": False,
            }
        else:
            im256 = _load_rgba(sp_p).resize((256, 256), Image.Resampling.LANCZOS)
            blink_im = _load_rgba(blink_p) if bl_stat is not None else None
            half_im = _load_rgba(half_p) if hb_stat is not None else None
            plan = resolve_blink_plan(
                im256,
                state_spec=st,
                palette=m.palette,
                eye_override=raw_override,
                blink_sprite=blink_im,
                half_blink_sprite=half_im,
            )
            status = str(plan["status"])
            blink_rejected = bool(plan["blink_sprite_rejected"])
            out = {
                "sticker_exists": True,
                "auto_eyes_256": plan["auto_eyes_256"],
                "override_eyes_256": raw_override,
                "valid_override_count": len(plan["override_eyes_256"]),
                "partial_override": bool(plan["partial_override"]),
                "blink_enabled": blink_on,
                "blink_sprite_exists": bl_stat is not None,
                "half_blink_exists": hb_stat is not None,
                "blink_sprite_usable": bool(plan["blink_sprite_usable"]),
                "blink_sprite_rejected": blink_rejected,
                "status": status,
                "reason_code": str(plan.get("reason_code") or self._eye_reason_code(status, blink_rejected)),
                "message_zh": str(plan.get("message_zh") or ""),
                "message_en": str(plan.get("message_en") or ""),
                "open_state": str(plan.get("open_state") or "open"),
                "degraded": bool(plan.get("degraded", False)),
                "tier": int(plan.get("tier", 4)),
                "will_blink": bool(plan["will_blink"]),
            }

        with self._eye_cache_lock:
            if len(self._eye_plan_cache) >= 512:
                self._eye_plan_cache.clear()
            self._eye_plan_cache[cache_key] = dict(out)
        return out

    def get_state_eye_info(self, project_name: str, state_key: str) -> Dict[str, Any]:
        """Return canonical 256px unified RC15 eye plan for Web eye studio & annotator."""
        pdir = self.project_dir(project_name)
        m = ProjectManifest.load(pdir)
        target = next((st for st in m.states if st["key"] == state_key or str(st["id"]) == str(state_key)), None)
        if not target:
            raise ValueError(f"Unknown state: {state_key}")
        key = str(target["key"])
        res = self._resolve_state_blink_plan_cached(pdir, m, target)
        return {
            "state_key": key,
            "id": target["id"],
            "sticker_exists": res["sticker_exists"],
            "sticker_url": f"stickers_static/{target['id']:02d}_{key}.png",
            "auto_eyes_256": res["auto_eyes_256"],
            "override_eyes_256": res["override_eyes_256"],
            "partial_override": res["partial_override"],
            "blink_enabled": res["blink_enabled"],
            "blink_sprite_exists": res["blink_sprite_exists"],
            "half_blink_exists": res["half_blink_exists"],
            "blink_sprite_usable": res["blink_sprite_usable"],
            "blink_sprite_rejected": res["blink_sprite_rejected"],
            "status": res["status"],
            "reason_code": res["reason_code"],
            "message_zh": res["message_zh"],
            "message_en": res["message_en"],
            "open_state": res["open_state"],
            "degraded": res["degraded"],
            "tier": res["tier"],
            "will_blink": res["will_blink"],
        }

    def get_all_states_eye_summary(self, project_name: str) -> Dict[str, Any]:
        """Return a 17-state eye readiness overview using the EXACT unified RC15 renderer."""
        pdir = self.project_dir(project_name)
        m = ProjectManifest.load(pdir)
        items: List[Dict[str, Any]] = []
        blink_total = 0
        blink_ready = 0
        missing_blink: List[str] = []
        for st in m.states:
            key = str(st["key"])
            res = self._resolve_state_blink_plan_cached(pdir, m, st)
            blink_on = bool(res["blink_enabled"])
            if blink_on:
                blink_total += 1
                if res["will_blink"]:
                    blink_ready += 1
                else:
                    missing_blink.append(key)

            items.append({
                "id": st["id"],
                "key": key,
                "cn": st["cn"],
                "blink_enabled": blink_on,
                "sticker_exists": res["sticker_exists"],
                "has_override": res["valid_override_count"] >= 2,
                "partial_override": res["partial_override"],
                "has_blink_sprite": res["blink_sprite_exists"],
                "has_half_blink": res["half_blink_exists"],
                "blink_sprite_usable": res["blink_sprite_usable"],
                "blink_sprite_rejected": res["blink_sprite_rejected"],
                "auto_detected": len(res["auto_eyes_256"]) >= 2,
                "will_blink": res["will_blink"],
                "status": res["status"],
                "reason_code": res["reason_code"],
                "message_zh": res["message_zh"],
                "message_en": res["message_en"],
                "open_state": res["open_state"],
                "degraded": res["degraded"],
                "tier": res["tier"],
            })
        return {
            "project_name": m.project_name,
            "blink_total": blink_total,
            "blink_ready": blink_ready,
            "missing_blink_states": missing_blink,
            "states": items,
        }

    # ------------------------------------------------------------------
    # RC15 Task C: External AI Assisted Eye Keyframe Workflow
    # ------------------------------------------------------------------
    def get_eye_keyframe_card(self, project_name: str, state_key: str, template: str = "closed") -> Dict[str, Any]:
        from cursor_studio.core.eyes import build_eye_keyframe_prompt
        pdir = self.project_dir(project_name)
        m = ProjectManifest.load(pdir)
        st = next((s for s in m.states if s["key"] == state_key or str(s["id"]) == str(state_key)), None)
        if not st:
            raise ValueError(f"Unknown state: {state_key}")
        key = str(st["key"])
        card = build_eye_keyframe_prompt(m, key, template=template)
        card["closed_exists"] = bool(m.uses_blink_file(key) and (pdir / "raw" / f"blink_{key}.png").is_file())
        card["half_exists"] = (pdir / "raw" / f"halfblink_{key}.png").is_file()
        card["sticker_url"] = f"stickers_static/{st['id']:02d}_{key}.png"
        return card

    def export_eye_keyframe_pack(
        self,
        project_name: str,
        state_keys: Optional[List[str]] = None,
        template: str = "closed",
        language: str = "zh",
    ) -> Tuple[str, bytes]:
        from cursor_studio.core.eyes import build_eye_keyframe_pack_zip
        pdir = self.project_dir(project_name)
        m = ProjectManifest.load(pdir)
        keys = state_keys if state_keys else [str(s["key"]) for s in m.states]
        zbytes = build_eye_keyframe_pack_zip(pdir, m, keys, template=template, language=language)
        suffix = keys[0] if len(keys) == 1 else f"batch_{len(keys)}"
        return f"{m.ascii_name}_eye_keyframe_{suffix}.zip", zbytes

    def import_eye_keyframe(
        self,
        project_name: str,
        state_key: str,
        image_path: Path,
        kind: str = "closed",
    ) -> Dict[str, Any]:
        """Validate, align, and fuse ONLY local eye delta from an external AI closed/half-closed image."""
        import base64 as _b64
        from io import BytesIO as _BytesIO
        from cursor_studio.core.eyes import validate_and_fuse_eye_keyframe

        if kind not in ("closed", "half"):
            raise ValueError("Eye keyframe kind must be 'closed' or 'half'.")
        with self._project_lock(project_name):
            pdir = self.project_dir(project_name)
            m = ProjectManifest.load(pdir)
            st = next((s for s in m.states if s["key"] == state_key or str(s["id"]) == str(state_key)), None)
            if not st:
                raise ValueError(f"Unknown state: {state_key}")
            key = str(st["key"])
            sp_p = self._sticker_path(pdir, st)
            if not sp_p.is_file():
                raise FileNotFoundError(f"Static sprite missing for state {key}")
            validate_image_file(image_path)
            orig = _load_rgba(sp_p)
            cand = _load_rgba(image_path)
            res = validate_and_fuse_eye_keyframe(
                orig,
                cand,
                eye_hint_rgb=(m.palette or {}).get("eye_hint_rgb"),
                eye_override=(m.eye_overrides or {}).get(key),
            )
            payload = res.to_public_dict()
            payload["state_key"] = key
            payload["kind"] = kind
            if not res.valid or res.fused_image is None:
                return payload

            raw_dir = pdir / "raw"
            raw_dir.mkdir(parents=True, exist_ok=True)
            dst_name = f"blink_{key}.png" if kind == "closed" else f"halfblink_{key}.png"
            dst_path = raw_dir / dst_name
            res.fused_image.save(dst_path, "PNG")
            # Ensure Normal key uses blink file even on non-classic layouts
            if key == "Normal" and m.sheet_layout and "all17" not in m.raw_sheets and "sheet3" not in m.raw_sheets:
                m.raw_sheets.setdefault("eye_kf", f"raw/{dst_name}")
            self._invalidate_downstream(pdir, m, scope="animation", state_key=key, reason=f"imported eye keyframe ({kind})")
            m.record_event("import_eye_keyframe", f"{key}:{kind} iou={res.iou:.3f}")
            m.save(pdir)
            with self._eye_cache_lock:
                self._eye_plan_cache.clear()

            # Return before/after preview images for immediate visual inspection
            ob = _BytesIO()
            orig.resize((256, 256), Image.Resampling.LANCZOS).save(ob, "PNG", compress_level=2)
            fb = _BytesIO()
            res.fused_image.resize((256, 256), Image.Resampling.LANCZOS).save(fb, "PNG", compress_level=2)
            payload["before_b64"] = _b64.b64encode(ob.getvalue()).decode("ascii")
            payload["after_b64"] = _b64.b64encode(fb.getvalue()).decode("ascii")
            payload["saved_rel"] = f"raw/{dst_name}"
            return payload

    def delete_eye_keyframe(self, project_name: str, state_key: str, kind: str = "closed") -> Dict[str, Any]:
        if kind not in ("closed", "half"):
            raise ValueError("Eye keyframe kind must be 'closed' or 'half'.")
        with self._project_lock(project_name):
            pdir = self.project_dir(project_name)
            m = ProjectManifest.load(pdir)
            st = next((s for s in m.states if s["key"] == state_key or str(s["id"]) == str(state_key)), None)
            if not st:
                raise ValueError(f"Unknown state: {state_key}")
            key = str(st["key"])
            dst = pdir / "raw" / (f"blink_{key}.png" if kind == "closed" else f"halfblink_{key}.png")
            removed = False
            if dst.is_file():
                dst.unlink()
                removed = True
                self._invalidate_downstream(pdir, m, scope="animation", state_key=key, reason=f"removed eye keyframe ({kind})")
                m.record_event("delete_eye_keyframe", f"{key}:{kind}")
                m.save(pdir)
                with self._eye_cache_lock:
                    self._eye_plan_cache.clear()
            return {"state_key": key, "kind": kind, "removed": removed}

    # ------------------------------------------------------------------
    # RC16 Task G, I & F: Motion Keyframes, Pointer Matcher & 51-Recipe Recommender
    # ------------------------------------------------------------------
    def get_motion_keyframe_card(
        self, project_name: str, state_key: str, kf_type: str = "pose_peak", language: str = "zh"
    ) -> Dict[str, Any]:
        from cursor_studio.core.eyes import MOTION_KEYFRAME_LABELS, MOTION_KEYFRAME_TYPES, build_motion_keyframe_prompt
        pdir = self.project_dir(project_name)
        m = ProjectManifest.load(pdir)
        st = next((s for s in m.states if s["key"] == state_key or str(s["id"]) == str(state_key)), None)
        if not st:
            raise ValueError(f"Unknown state: {state_key}")
        key = str(st["key"])
        card = build_motion_keyframe_prompt(m, key, kf_type=kf_type, language=language)
        raw_dir = pdir / "raw"
        card["existing_types"] = [kt for kt in MOTION_KEYFRAME_TYPES if (raw_dir / f"motionkf_{key}_{kt}.png").is_file()]
        card["types_meta"] = [
            {"id": kt, "label_zh": MOTION_KEYFRAME_LABELS[kt][0], "label_en": MOTION_KEYFRAME_LABELS[kt][1]}
            for kt in MOTION_KEYFRAME_TYPES
        ]
        card["sticker_url"] = f"stickers_static/{st['id']:02d}_{key}.png"
        return card

    def export_motion_keyframe_pack(
        self, project_name: str, state_key: str, kf_type: str = "pose_peak", language: str = "zh"
    ) -> Tuple[str, bytes]:
        from cursor_studio.core.eyes import build_motion_keyframe_pack_zip
        pdir = self.project_dir(project_name)
        m = ProjectManifest.load(pdir)
        zbytes = build_motion_keyframe_pack_zip(pdir, m, state_key, kf_type=kf_type, language=language)
        return f"{m.ascii_name}_motion_kf_{state_key}_{kf_type}.zip", zbytes

    def import_motion_keyframe(
        self, project_name: str, state_key: str, image_path: Path, kf_type: str = "pose_peak"
    ) -> Dict[str, Any]:
        import base64 as _b64
        from io import BytesIO as _BytesIO
        from cursor_studio.core.eyes import MOTION_KEYFRAME_TYPES, validate_and_fuse_motion_keyframe

        if kf_type not in MOTION_KEYFRAME_TYPES:
            raise ValueError(f"Invalid motion keyframe type: {kf_type}")
        with self._project_lock(project_name):
            pdir = self.project_dir(project_name)
            m = ProjectManifest.load(pdir)
            st = next((s for s in m.states if s["key"] == state_key or str(s["id"]) == str(state_key)), None)
            if not st:
                raise ValueError(f"Unknown state: {state_key}")
            key = str(st["key"])
            sp_p = self._sticker_path(pdir, st)
            if not sp_p.is_file():
                raise FileNotFoundError(f"Static sprite missing for state {key}")
            validate_image_file(image_path)
            orig = _load_rgba(sp_p)
            cand = _load_rgba(image_path)
            res = validate_and_fuse_motion_keyframe(
                orig, cand, kf_type=kf_type,
                eye_hint_rgb=(m.palette or {}).get("eye_hint_rgb"),
                eye_override=(m.eye_overrides or {}).get(key),
            )
            payload = res.to_public_dict()
            payload["state_key"] = key
            if not res.valid or res.fused_image is None:
                return payload
            raw_dir = pdir / "raw"
            raw_dir.mkdir(parents=True, exist_ok=True)
            dst_name = f"motionkf_{key}_{kf_type}.png"
            res.fused_image.save(raw_dir / dst_name, "PNG")
            self._invalidate_downstream(pdir, m, scope="animation", state_key=key, reason=f"imported motion keyframe ({kf_type})")
            m.record_event("import_motion_keyframe", f"{key}:{kf_type} iou={res.iou:.3f}")
            m.save(pdir)
            ob, fb = _BytesIO(), _BytesIO()
            orig.resize((256, 256), Image.Resampling.LANCZOS).save(ob, "PNG", compress_level=2)
            res.fused_image.resize((256, 256), Image.Resampling.LANCZOS).save(fb, "PNG", compress_level=2)
            payload["before_b64"] = _b64.b64encode(ob.getvalue()).decode("ascii")
            payload["after_b64"] = _b64.b64encode(fb.getvalue()).decode("ascii")
            payload["saved_rel"] = f"raw/{dst_name}"
            return payload

    def delete_motion_keyframe(self, project_name: str, state_key: str, kf_type: str = "pose_peak") -> Dict[str, Any]:
        from cursor_studio.core.eyes import MOTION_KEYFRAME_TYPES
        if kf_type not in MOTION_KEYFRAME_TYPES:
            raise ValueError(f"Invalid motion keyframe type: {kf_type}")
        with self._project_lock(project_name):
            pdir = self.project_dir(project_name)
            m = ProjectManifest.load(pdir)
            st = next((s for s in m.states if s["key"] == state_key or str(s["id"]) == str(state_key)), None)
            if not st:
                raise ValueError(f"Unknown state: {state_key}")
            key = str(st["key"])
            dst = pdir / "raw" / f"motionkf_{key}_{kf_type}.png"
            removed = False
            if dst.is_file():
                dst.unlink()
                removed = True
                self._invalidate_downstream(pdir, m, scope="animation", state_key=key, reason=f"removed motion keyframe ({kf_type})")
                m.record_event("delete_motion_keyframe", f"{key}:{kf_type}")
                m.save(pdir)
            return {"state_key": key, "kf_type": kf_type, "removed": removed}

    def get_pointer_recommendations(self, project_name: str) -> Dict[str, Any]:
        from cursor_studio.core.pointers import recommend_pointer_themes_for_character
        pdir = self.project_dir(project_name)
        m = ProjectManifest.load(pdir)
        sp_p = pdir / "stickers_static" / "01_Normal.png"
        if not sp_p.is_file() and m.source_image:
            sp_p = pdir / m.source_image
        if not sp_p.is_file():
            raise FileNotFoundError("No character image available yet for pointer theme recommendation.")
        im = _load_rgba(sp_p)
        return recommend_pointer_themes_for_character(
            im,
            character_notes=m.character_notes or "",
            character_analysis=m.character_analysis or {},
            palette_hint=m.palette or {},
        )

    def get_performance_recommendations(self, project_name: str, state_key: Optional[str] = None) -> Dict[str, Any]:
        from cursor_studio.core.performance_director import get_performance_catalog_meta, recommend_state_performance
        pdir = self.project_dir(project_name)
        m = ProjectManifest.load(pdir)
        targets = [s for s in m.states if not state_key or s["key"] == state_key]
        recs: Dict[str, Any] = {}
        for st in targets:
            key = str(st["key"])
            sp_p = self._sticker_path(pdir, st)
            im = _load_rgba(sp_p) if sp_p.is_file() else None
            recs[key] = recommend_state_performance(
                im, st, palette=m.palette, eye_override=(m.eye_overrides or {}).get(key)
            )
        return {"recommendations": recs, "catalog": get_performance_catalog_meta()}

    def build_stickers_zip_bytes(
        self,
        project_name: str,
        kind: str = "static",
        allow_draft: bool = False,
    ) -> Tuple[str, bytes]:
        """Build a verified 17-state sticker ZIP under project write lock (prevents half-written reads)."""
        with self._project_lock(project_name):
            pdir = self.project_dir(project_name)
            m = ProjectManifest.load(pdir)
            return _build_stickers_zip_bytes_fn(pdir, m, kind=kind, allow_draft=allow_draft)

    def build_windows_theme_pack_zip(self, project_name: str) -> Tuple[str, bytes, Dict[str, Any]]:
        """Build the one-click Complete Windows Cursor Theme Pack ZIP under project lock."""
        with self._project_lock(project_name):
            pdir = self.project_dir(project_name)
            m = ProjectManifest.load(pdir)
            return _build_windows_theme_pack_zip_fn(pdir, m)

    def export_windows_theme_pack(
        self,
        project_name: str,
        output_path: Optional[Path] = None,
    ) -> Dict[str, Any]:
        """Write the one-click Complete Windows Cursor Theme Pack ZIP to disk and return summary."""
        fn, zbytes, summary = self.build_windows_theme_pack_zip(project_name)
        pdir = self.project_dir(project_name)
        dst = Path(output_path).resolve() if output_path else (pdir / "dist" / fn)
        _atomic_write_bytes(dst, zbytes)
        summary["path"] = str(dst)
        return summary

    @staticmethod
    def _validate_pointer_config(raw: Any) -> Dict[str, Any]:
        if raw is None or raw == {}:
            return {}
        if not isinstance(raw, dict):
            raise ValueError("pointer_config must be a JSON object.")
        from cursor_studio.core.pointers import VALID_MATERIALS, VALID_POINTER_MOTIONS, VALID_POINTER_STYLES
        out: Dict[str, Any] = {}
        if raw.get("shape"):
            sh = str(raw["shape"]).strip()
            allowed_shapes = set(VALID_POINTER_STYLES) | {
                "classic_chibi", "classic_flat", "classic_tech", "classic_pixel",
                "classic_pastel", "classic_ink", "classic_neon", "classic_crystal",
            }
            if sh not in allowed_shapes:
                raise ValueError(f"Unsupported pointer shape: {sh}")
            out["shape"] = sh
        if raw.get("material"):
            mat = str(raw["material"]).strip()
            if mat not in VALID_MATERIALS:
                raise ValueError(f"Unsupported pointer material: {mat}")
            out["material"] = mat
        if raw.get("pointer_motion"):
            pm = str(raw["pointer_motion"]).strip()
            if pm not in VALID_POINTER_MOTIONS:
                raise ValueError(f"Unsupported pointer_motion: {pm}")
            out["pointer_motion"] = pm
        return out

    @staticmethod
    def _render_project_pointer(
        m: ProjectManifest,
        key: str,
        *,
        spinner_angle_deg: float = 15.0,
        out_size: int = 256,
        animated_frame: bool = False,
    ) -> Tuple[Image.Image, Tuple[float, float]]:
        cfg = m.pointer_config or None
        want_motion = bool(animated_frame and ((cfg or {}).get("pointer_motion") not in (None, "", "none")))
        return render_pointer_icon(
            key,
            m.palette,
            style_name=m.pointer_style,
            motif=m.motif,
            spinner_angle_deg=spinner_angle_deg,
            out_size=out_size,
            pointer_config=cfg,
            enable_motion=want_motion,
        )

    def render_hotspot_preview_png(
        self,
        project_name: str,
        state_key: str,
        preset: str = "C",
        out_size: int = 256,
        layout=None,
    ) -> bytes:
        """Dynamically compose a cursor preview PNG at the requested ratio preset A-E and size (32..256)."""
        size_clamped = max(32, min(256, int(out_size)))
        pdir = self.project_dir(project_name)
        m = ProjectManifest.load(pdir)
        target = next((st for st in m.states if st["key"] == state_key or str(st["id"]) == str(state_key)), None)
        if not target:
            raise ValueError(f"Unknown state: {state_key}")
        key = str(target["key"])
        ptr_im, ptr_hs = self._render_project_pointer(m, key, out_size=256)
        sp_p = self._sticker_path(pdir, target)
        if sp_p.is_file():
            sp_im = _load_rgba(sp_p)
            comp, _ = compose_cursor_frame(ptr_im, ptr_hs, sp_im, preset_letter=preset.upper(), canvas_size=256, layout=target.get("layout") if layout is None else checked_layout(layout))
        else:
            comp, _ = compose_pointer_only_frame(ptr_im, ptr_hs, key, canvas_size=256)
        if size_clamped != 256:
            comp = comp.resize((size_clamped, size_clamped), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        comp.save(buf, "PNG")
        return buf.getvalue()

    def get_hotspot_preview_info(self, project_name: str, state_key: str, preset: str = "C") -> Dict[str, Any]:
        """Return exact hotspot coordinates in 256px canvas space for Web crosshair inspector."""
        pdir = self.project_dir(project_name)
        m = ProjectManifest.load(pdir)
        target = next((st for st in m.states if st["key"] == state_key or str(st["id"]) == str(state_key)), None)
        if not target:
            raise ValueError(f"Unknown state: {state_key}")
        key = str(target["key"])
        rp = get_ratio_preset(preset)
        ptr_px = pointer_width(rp, target.get("layout"))
        lx, ly = POINTER_HOTSPOTS_256.get(key, (16.0, 16.0))
        hx_256 = round(lx * ptr_px / 256.0, 1)
        hy_256 = round(ly * ptr_px / 256.0, 1)
        return {
            "state_key": key,
            "preset": preset.upper(),
            "pointer_box_256": ptr_px,
            "hotspot_256": [hx_256, hy_256],
            "hotspot_64": [round(hx_256 / 4.0, 1), round(hy_256 / 4.0, 1)],
            "composed_url": f"previews/static_composed/{key}.png",
        }

    # ------------------------------------------------------------------
    # Stage 0: Initialize & Design Plan (P0-1 unified overwrite protection!)
    # ------------------------------------------------------------------
    def _write_design_plan_md(self, pdir: Path, m: ProjectManifest) -> Path:
        pal = m.palette
        rows = "\n".join(
            f"| {st['id']:02d} | {st['cn']} (`{st['key']}`) | `{st['win_reg']}` | {st['motion_preset']} | {st['particle']} | {st['pose_prompt']} |"
            for st in m.states
        )
        md = f"""# {m.display_title} — 个性鼠标与表情包设计方案

- **项目标识**：`{m.project_name}` (ASCII: `{m.ascii_name}`)
- **生图后端**：`{m.provider}`（默认 `manual`，可随时切换）
- **指针风格**：`{m.pointer_style}` · 主题纹样：`{m.motif}`
- **推荐色板**：描边 `{pal['outline']}` / 底色 `{pal['fill']}` / 强调 `{pal['accent']}` / 高光 `{pal['highlight']}`
- **安全抠图色键**：`{pal['chroma_bg']}`（已自动避开主体主色）
- **动画参数**：{m.n_frames} 帧 @ {m.fps} FPS（{m.n_frames / max(1, m.fps):.2f} 秒精确无缝循环）· 透明表情包 GIF：`{m.transparent_stickers}`
- **默认导出档位**：{', '.join(m.default_presets)} · 目标平台：{', '.join(m.platforms)}
- **角色设定补充**：{m.character_notes or '（无额外补充，按原图特征保持一致）'}

## 17 态动作与动效规划
| # | 状态 | Windows 槽位 | 动效预设 | 粒子特效 | 姿势/表情描述 |
|---:|---|---|---|---|---|
{rows}
"""
        out = pdir / "design_plan.md"
        out.write_text(md, encoding="utf-8")
        return out

    def _allocate_unique_ascii_name(self, raw_name: str, skip_slug: str = "") -> str:
        base = ascii_slug(raw_name)
        existing = {
            p["ascii_name"]
            for p in self.list_projects()
            if p["project_name"] != skip_slug
        }
        if base not in existing:
            return base
        idx = 2
        while f"{base}_{idx}" in existing:
            idx += 1
        return f"{base}_{idx}"

    def _ensure_safe_project_creation(self, pdir: Path, slug: str, overwrite: Any) -> None:
        """
        P0-1: Uniform overwrite guard across init, quick, demo, and Web API.
        Refuses to overwrite or delete ANY existing project/non-empty directory unless
        literal boolean `overwrite is True` is explicitly provided AND target is a valid
        Cursor Studio project inside `self.projects_root`.
        """
        has_existing = (
            (pdir / "project.json").is_file()
            or (pdir / "project.json.bak").is_file()
            or (pdir.exists() and any(pdir.iterdir()))
        )
        if not has_existing:
            return
        if overwrite is not True:
            raise FileExistsError(
                f"Project '{slug}' already exists at '{pdir.name}'. "
                f"Overwriting or deleting existing projects is disabled by default; "
                f"pass explicit overwrite=True (--overwrite) to confirm replacement."
            )
        # Strict safety check before recursive removal: must be direct child of projects_root AND a Cursor Studio project dir
        resolved_pdir = pdir.resolve()
        resolved_root = self.projects_root.resolve()
        if resolved_pdir.parent != resolved_root or resolved_pdir == resolved_root:
            raise PermissionError(f"Refusing to delete unsafe path outside projects_root: {resolved_pdir}")
        is_cs_project = (resolved_pdir / "project.json").is_file() or (resolved_pdir / "project.json.bak").is_file()
        if not is_cs_project:
            raise PermissionError(
                f"Refusing to recursively delete non-project directory '{resolved_pdir.name}' (no project.json found)."
            )
        shutil.rmtree(resolved_pdir)

    def init_project(
        self,
        project_name: str,
        image_path: Path,
        display_title: Optional[str] = None,
        pointer_style: str = "chibi_bold",
        motif: str = "star",
        provider: Optional[str] = None,
        character_notes: str = "",
        fps: int = 12,
        n_frames: int = 24,
        transparent_stickers: bool = True,
        overwrite: Any = False,
    ) -> Dict[str, Any]:
        src = Path(image_path).resolve()
        if not src.is_file():
            raise FileNotFoundError(f"Source image not found: {src}")
        _validate_project_params(fps=fps, n_frames=n_frames, pointer_style=pointer_style, motif=motif)
        validate_image_file(src)

        slug = slugify_name(project_name)
        pdir = self.project_dir(slug)

        with self._project_lock(slug):
            self._ensure_safe_project_creation(pdir, slug, overwrite)

            for sub in ("pilot", "raw", "stickers_static", "stickers_animated", "previews", "dist"):
                (pdir / sub).mkdir(parents=True, exist_ok=True)

            ext = src.suffix.lower() or ".png"
            rel_src = f"source_ref{ext}"
            shutil.copy2(src, pdir / rel_src)

            palette = extract_palette_from_image(pdir / rel_src)
            a_name = self._allocate_unique_ascii_name(project_name, skip_slug=slug)
            manifest = ProjectManifest(
                project_name=slug,
                ascii_name=a_name,
                display_title=display_title or project_name,
                stage="init",
                provider=(provider or get_default_provider_name()).lower(),
                source_image=rel_src,
                pointer_style=pointer_style,
                motif=motif,
                fps=fps,
                n_frames=n_frames,
                transparent_stickers=bool(transparent_stickers),
                palette=palette,
                character_notes=character_notes,
            )
            manifest.record_event("init", f"Initialized from {src.name} (ascii={a_name})")
            manifest.save(pdir)
            plan_md = self._write_design_plan_md(pdir, manifest)

            return {
                "project_name": manifest.project_name,
                "ascii_name": manifest.ascii_name,
                "stage": manifest.stage,
                "palette": manifest.palette,
                "plan_file": str(plan_md.relative_to(pdir).as_posix()),
                "manifest": manifest.to_dict(),
            }

    def _invalidate_downstream(
        self,
        pdir: Path,
        m: ProjectManifest,
        scope: str,
        state_key: Optional[str] = None,
        reason: str = "",
    ) -> None:
        """
        P0-4 & P1-8: Mark affected downstream previews, animations, gates, and packaged builds
        explicitly stale so outdated artifacts CANNOT pass confirmation, verification, or installation.
        """
        why = reason or f"upstream changed ({scope}:{state_key or '*'})"
        has_static = bool(m.artifact_versions.get("static_built") or (pdir / "previews" / "static_grid.png").is_file())
        has_anim = bool(m.artifact_versions.get("animated_built") or (pdir / "previews" / "animated_preview.gif").is_file())
        package_modes = {v.get("mode") for v in m.package_artifact_revisions.values()}

        if scope == "all":
            m.static_hashes.clear()
            m.animated_hashes.clear()
            m.package_hashes.clear()
        elif scope == "state" and state_key:
            m.static_hashes.pop(state_key, None)
            m.animated_hashes.pop(state_key, None)
            for pk in list(m.package_hashes.keys()):
                if pk.endswith(f":{state_key}") or pk.startswith("mac:"):
                    m.package_hashes.pop(pk, None)
        elif scope == "animation":
            if state_key:
                m.animated_hashes.pop(state_key, None)
                for pk in list(m.package_hashes.keys()):
                    if pk.startswith("win:animated:") and pk.endswith(f":{state_key}"):
                        m.package_hashes.pop(pk, None)
                    elif pk.startswith("mac:animated:"):
                        m.package_hashes.pop(pk, None)
            else:
                m.animated_hashes.clear()
                for pk in list(m.package_hashes.keys()):
                    if ":animated:" in pk:
                        m.package_hashes.pop(pk, None)

        affected = {"animated": has_anim}
        if scope != "animation":
            affected["static"] = has_static
        for mode, built in affected.items():
            if built:
                m.stale_artifacts[mode] = why
            if mode in package_modes:
                m.stale_artifacts[f"package_{mode}"] = why
            m.gate_approvals.pop(f"{mode}_approved", None)
            m.gate_versions.pop(f"{mode}_approved", None)

        # Roll back stage cleanly when downstream approvals/packages were invalidated
        if scope == "animation":
            target = "animated_ready" if has_anim else "static_approved"
            if m.stage_index() > STAGES.index(target):
                m.rollback_to(target, reason=why)
        else:
            if m.stage_index() > STAGES.index("static_ready"):
                m.rollback_to("static_ready", reason=why)

    def update_plan(self, project_name: str, updates: Dict[str, Any]) -> Dict[str, Any]:
        with self._project_lock(project_name):
            pdir = self.project_dir(project_name)
            m = ProjectManifest.load(pdir)

            design = m.compute_plan_revision(pdir)
            # Migrate a matching old fingerprint before animation-only edits.
            if not m.gate_versions.get("planned", "").startswith("design:") and m.is_gate_valid("planned", pdir):
                m.gate_versions["planned"] = design
            anim_only_changed = False
            anim_state_key: Optional[str] = None

            validated = _validate_project_params(
                fps=updates.get("fps"),
                n_frames=updates.get("n_frames"),
                pointer_style=updates.get("pointer_style"),
                motif=updates.get("motif"),
                default_presets=updates.get("default_presets"),
                platforms=updates.get("platforms"),
            )
            for field_name in ("display_title", "pointer_style", "motif", "provider", "character_notes", "fps", "n_frames", "transparent_stickers", "default_presets", "platforms"):
                if field_name in updates and updates[field_name] is not None:
                    old_v = getattr(m, field_name)
                    new_v = validated[field_name] if field_name in validated else updates[field_name]
                    if old_v != new_v:
                        setattr(m, field_name, new_v)
                        if field_name in ("fps", "n_frames", "transparent_stickers"):
                            anim_only_changed = True

            if "pointer_config" in updates:
                m.pointer_config = self._validate_pointer_config(updates["pointer_config"])

            if "palette" in updates and isinstance(updates["palette"], dict):
                for k, value in updates["palette"].items():
                    # Browser color inputs always serialize #RRGGBB in lowercase.
                    if isinstance(value, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", value):
                        if value.lower() == str(m.palette.get(k)).lower():
                            continue
                        value = value.upper()
                    m.palette[k] = value

            if "states" in updates and isinstance(updates["states"], list) and len(updates["states"]) == 17:
                m.states = updates["states"]
                anim_only_changed = True

            if "layout_changes" in updates:
                self._require_valid_gate(m, pdir, "pilot_approved", "layout_changes")
                states = {st["key"]: st for st in m.states}
                edits = updates["layout_changes"]
                if not isinstance(edits, dict) or edits.keys() - states.keys():
                    raise ValueError("Unknown layout state")
                for key, values in edits.items():
                    layout = checked_layout(values)
                    if states[key].get("layout", {}) != layout:
                        states[key]["layout"] = layout
                        self._invalidate_downstream(pdir, m, scope="state", state_key=key, reason="layout changed")

            if "motion_changes" in updates:
                self._require_valid_gate(m, pdir, "static_approved", "motion_changes")
                changes = updates["motion_changes"]
                states = {st["key"]: st for st in m.states}
                if not isinstance(changes, dict) or changes.keys() - states.keys():
                    raise ValueError("Unknown animation state")
                for key, patch in changes.items():
                    settings = checked_motion(states[key], patch)
                    if settings["motion_mode"] == "doll":
                        from cursor_studio.core.doll_motion import LIBRARY
                        if settings["motion_preset"] not in LIBRARY:
                            raise ValueError("Select a doll action")
                    if settings["motion_mode"] == "poses":
                        if settings["pose_engine"] in ("rife", "rife18", "rife19", "rife20") and rife.status() != "ready":
                            raise ValueError("RIFE unavailable. Select standard interpolation.")
                        if not (pdir/"raw"/f"poses_{key}.png").is_file():
                            raise ValueError("Import key poses for this state first.")
                        with Image.open(pdir/"raw"/f"poses_{key}.png") as sheet:
                            if sheet.width//512 > m.n_frames:
                                raise ValueError("Choose a longer loop for the supplied poses.")
                    before = render_settings(states[key])
                    states[key].update(settings)
                    if render_settings(states[key]) != before:
                        self._invalidate_downstream(pdir, m, scope="animation", state_key=key, reason="motion changed")

            if "state_patch" in updates and isinstance(updates["state_patch"], dict):
                target_key = str(updates["state_patch"].get("key", ""))
                patch_dict = updates["state_patch"]
                motion_fields = ("motion_preset", "motion_strength", "follow_through", "particle", "blink", "eye_style", "use_bframe")
                for st in m.states:
                    if st["key"] == target_key or str(st["id"]) == target_key:
                        motion_delta = {k: patch_dict[k] for k in motion_fields if k in patch_dict}
                        if motion_delta:
                            st.update(checked_motion(st, motion_delta))
                        if "pose_prompt" in patch_dict:
                            st["pose_prompt"] = patch_dict["pose_prompt"]
                        anim_only_changed = True
                        anim_state_key = str(st["key"])

            if "eye_overrides" in updates and isinstance(updates["eye_overrides"], dict):
                for k, val in updates["eye_overrides"].items():
                    if not val:
                        m.eye_overrides.pop(k, None)
                    else:
                        if not isinstance(val, list) or len(val) < 2:
                            raise ValueError(
                                f"Invalid eye_overrides for '{k}': provide 2 valid [x, y, rx, ry] eye coordinates (or empty list to clear)."
                            )
                        for pt in val[:2]:
                            if (
                                not isinstance(pt, (list, tuple))
                                or len(pt) < 2
                                or not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in pt[:4])
                            ):
                                raise ValueError(f"Invalid eye coordinate entry for '{k}': {pt!r}")
                            if not (0 <= float(pt[0]) <= 256 and 0 <= float(pt[1]) <= 256):
                                raise ValueError(f"Eye coordinates out of 256px bounds for '{k}': {pt!r}")
                        m.eye_overrides[k] = val
                    anim_only_changed = True
                    anim_state_key = k if len(updates["eye_overrides"]) == 1 else None

            if design != m.compute_plan_revision(pdir):
                self._invalidate_downstream(pdir, m, scope="all", reason="plan visual parameters updated")
                if m.stage != "init":
                    m.rollback_to("init", reason="Design changed. Review the updated plan and pilot.")
                m.style_anchor = ""
                m.pilot_sheet = ""
                m.qa_reports.pop("pilot", None)
            elif anim_only_changed:
                self._invalidate_downstream(pdir, m, scope="animation", state_key=anim_state_key, reason="animation parameters updated")

            for item in m.states:
                if item.get("motion_mode") == "poses":
                    with Image.open(pdir/"raw"/f"poses_{item['key']}.png") as sheet:
                        if sheet.width//512 > m.n_frames:
                            raise ValueError("Choose a longer loop for the supplied poses.")
            m.record_event("update_plan", ", ".join(sorted(updates.keys())))
            m.save(pdir)
            self._write_design_plan_md(pdir, m)
            return {"project_name": m.project_name, "stage": m.stage, "stale_artifacts": dict(m.stale_artifacts), "manifest": m.to_dict()}

    def approve_stage(self, project_name: str, target_stage: str, confirmed: Any = False) -> Dict[str, Any]:
        """Explicit human gate approval — enforces legal stage transition, strict bool confirmation & fresh artifacts."""
        if target_stage not in HUMAN_GATE_STAGES:
            raise StageTransitionError(
                f"Stage '{target_stage}' is not a human approval gate. Valid gates: {sorted(HUMAN_GATE_STAGES)}"
            )
        with self._project_lock(project_name):
            pdir = self.project_dir(project_name)
            m = ProjectManifest.load(pdir)
            m.transition_to(target_stage, project_dir=pdir, detail="User approved gate", confirmed=confirmed)
            m.save(pdir)
            return {
                "project_name": m.project_name,
                "stage": m.stage,
                "gate_approvals": m.gate_approvals,
                "gate_versions": m.gate_versions,
            }

    def rollback_stage(self, project_name: str, target_stage: str, reason: str = "") -> Dict[str, Any]:
        with self._project_lock(project_name):
            pdir = self.project_dir(project_name)
            m = ProjectManifest.load(pdir)
            m.rollback_to(target_stage, reason=reason)
            m.save(pdir)
            return {"project_name": m.project_name, "stage": m.stage, "history_len": len(m.history)}

    # ------------------------------------------------------------------
    # Gate Authorization Helper (P0-2: NEVER authorizes via stage_index alone!)
    # ------------------------------------------------------------------
    def _require_valid_gate(self, m: ProjectManifest, pdir: Path, required_gate: str, action: str) -> None:
        if not m.is_gate_valid(required_gate, pdir):
            stale_note = f" (stale={m.stale_artifacts})" if m.stale_artifacts else ""
            raise StageTransitionError(
                f"Cannot execute '{action}': required gate '{required_gate}' is not validly approved "
                f"for the current artifact version{stale_note}. Rebuild previews and explicitly approve '{required_gate}' first."
            )

    @staticmethod
    def _check_generation_consent(caps: Any, refs: List[Path], paid: Any, upload: Any) -> None:
        if caps.is_paid_api:
            require_strict_bool_true(paid, "confirm_paid", PaidConfirmationRequiredError)
        sends_images = caps.supports_reference_image and any(path.is_file() for path in refs)
        # Remote ComfyUI needs consent before even probing the workflow host.
        if caps.is_remote and (sends_images or (caps.requires_upload_confirmation and not caps.is_paid_api)):
            require_strict_bool_true(
                upload,
                f"confirm_external_upload (remote target: {caps.target_host})",
                ExternalUploadConfirmationRequiredError,
            )

    @staticmethod
    def _invoke_provider_generate(
        prov: Any,
        *,
        prompt: str,
        output_path: Path,
        reference_images: List[Path],
        aspect_ratio: str,
        confirm_paid: Any,
        prompt_save_path: Path,
        confirm_external_upload: Any,
    ) -> Any:
        StudioService._check_generation_consent(
            prov.capabilities(), reference_images, confirm_paid, confirm_external_upload
        )
        kwargs: Dict[str, Any] = {
            "prompt": prompt,
            "output_path": output_path,
            "reference_images": reference_images,
            "aspect_ratio": aspect_ratio,
            "confirm_paid": confirm_paid,
            "prompt_save_path": prompt_save_path,
        }
        try:
            sig = inspect.signature(prov.generate)
            if "confirm_external_upload" in sig.parameters:
                kwargs["confirm_external_upload"] = confirm_external_upload
        except (TypeError, ValueError):
            pass
        return prov.generate(**kwargs)

    # ------------------------------------------------------------------
    # Stage 1: Style Pilot (requires valid Gate 1: planned!)
    # ------------------------------------------------------------------
    def run_pilot(
        self,
        project_name: str,
        provider_override: Optional[str] = None,
        confirm_paid: Any = False,
        allow_fallback: bool = True,
        confirm_external_upload: Any = None,
        pose_choices: Optional[dict] = None,
        prompt_language: Optional[str] = None,
    ) -> Dict[str, Any]:
        with self._project_lock(project_name):
            pdir = self.project_dir(project_name)
            m = ProjectManifest.load(pdir)
            self._require_valid_gate(m, pdir, "planned", "run_pilot")

            prompt = build_pilot_prompt(prompt_draft(m, pose_choices), prompt_language)
            out_img = pdir / "pilot" / "pilot_sheet.png"
            prompt_p = pdir / "pilot" / "prompt_pilot.md"

            prov_name = provider_override or m.provider
            prov, down_from, down_reason = resolve_provider(prov_name, allow_fallback=allow_fallback)

            refs = [pdir / m.source_image] if m.source_image else []
            res = self._invoke_provider_generate(
                prov,
                prompt=prompt,
                output_path=out_img,
                reference_images=refs,
                aspect_ratio="2:1",
                confirm_paid=confirm_paid,
                prompt_save_path=prompt_p,
                confirm_external_upload=confirm_external_upload,
            )
            res.downgraded_from = down_from
            res.downgrade_reason = down_reason

            result_dict = res.to_dict()
            if res.status == "generated" and out_img.is_file():
                imp = self.import_pilot_sheet(project_name, out_img)
                result_dict["pilot_preview"] = imp["pilot_preview"]
            else:
                m.record_event("pilot_prepared", f"provider={res.provider_used} status={res.status}")
                m.save(pdir)
            return result_dict

    @staticmethod
    def _check_import(src: Path, kind: str, m: ProjectManifest, label: str, **processing) -> Dict[str, Any]:
        qa = inspect_generation_quality(src, kind=kind, palette=m.palette, state_label=label, **processing)
        if not qa["passed"]:
            raise ImageValidationError(f"{label} 质检未通过，未替换原素材。", qa_report=qa)
        return qa

    def import_pilot_sheet(
        self, project_name: str, sheet_path: Path, cols: int = 2, rows: int = 1, *, offline_preview: bool = False,
    ) -> Dict[str, Any]:
        with self._project_lock(project_name):
            pdir = self.project_dir(project_name)
            m = ProjectManifest.load(pdir)
            self._require_valid_gate(m, pdir, "planned", "import_pilot_sheet")

            src = Path(sheet_path).resolve()
            if not src.is_file():
                raise FileNotFoundError(f"Pilot sheet not found: {src}")
            if (cols, rows) != (2, 1):
                raise ImageValidationError("试水图需要 2 列 1 行。")
            qa = self._check_import(src, "pilot", m, "Style Pilot 2x1")
            previous = m.compute_pilot_revision(pdir)

            dst = pdir / "pilot" / f"pilot_sheet{src.suffix.lower() or '.png'}"
            if src != dst.resolve():
                shutil.copy2(src, dst)

            outline_rgb = hex_to_rgba(str(m.palette.get("outline", "#1D2038")))[:3]
            sprites = extract_sprite_sheet(dst, rows=rows, cols=cols, expected_count=rows * cols, target_size=512, outline_rgb=outline_rgb)

            anchor_p = pdir / "pilot" / "style_anchor.png"
            with Image.open(dst) as anchor:
                anchor.convert("RGBA").save(anchor_p, "PNG")

            pilot_keys = ["Normal", "Busy"]
            composed_pairs = []
            for idx, sp in enumerate(sprites[:2]):
                key = pilot_keys[idx]
                sp.save(pdir / "pilot" / f"pilot_{key}.png", "PNG")
                ptr_im, ptr_hs = self._render_project_pointer(m, key, out_size=256)
                comp, _ = compose_cursor_frame(ptr_im, ptr_hs, sp, preset_letter="C", canvas_size=256)
                composed_pairs.append((f"#{(1, 4)[idx]:02d} {key}", comp))

            prev_p = render_pilot_preview(composed_pairs, m.display_title, pdir / "pilot" / "pilot_preview.png")
            m.pilot_sheet = dst.relative_to(pdir).as_posix()
            m.style_anchor = anchor_p.relative_to(pdir).as_posix()
            qa["artwork_source"] = "quick" if offline_preview else "import"
            m.qa_reports["pilot"] = qa
            if m.raw_sheets and previous != m.compute_pilot_revision(pdir):
                self._reset_sheet_sources(m, m.sheet_layout or "classic")

            if m.stage_index() >= STAGES.index("pilot_approved") and (
                previous != m.compute_pilot_revision(pdir) or not m.is_gate_valid("pilot_approved", pdir)
            ):
                self._invalidate_downstream(pdir, m, scope="all", reason="pilot changed")
                m.rollback_to("pilot_ready", reason="Review the new pilot.")
            if m.stage == "planned":
                m.transition_to("pilot_ready", project_dir=pdir, detail=f"Imported pilot from {src.name}")
            else:
                m.record_event("reimport_pilot", src.name)
            m.save(pdir)
            return {
                "stage": m.stage,
                "style_anchor": m.style_anchor,
                "pilot_preview": prev_p.relative_to(pdir).as_posix(),
                "qa_report": qa,
            }

    # ------------------------------------------------------------------
    # Stage 2: Full 17-State Static Stickers & Static Cursors (P0-3 auto-slicing!)
    # ------------------------------------------------------------------
    def _sheet_target_states(self, m: ProjectManifest, sheet_key: str) -> List[Dict[str, Any]]:
        states = {st["id"]: st for st in m.states}
        return [states[i] for i in SHEETS[sheet_key].ids]

    def _sheet_needs_slicing(self, pdir: Path, m: ProjectManifest, sheet_key: str, sheet_file: Path) -> bool:
        cur_hash = sha256_file(sheet_file)
        if m.raw_sheet_hashes.get(sheet_key) != cur_hash:
            return True
        targets = self._sheet_target_states(m, sheet_key)
        if SHEETS[sheet_key].blink_cell and not (pdir / "raw" / "blink_Normal.png").is_file():
            return True
        if SHEETS[sheet_key].reuse_pilot:
            targets.extend(st for st in m.states if st["id"] in PILOT_IDS)
        for st in targets:
            if not self._sticker_path(pdir, st).is_file():
                return True
        return False

    def prepare_static_sheets(
        self,
        project_name: str,
        provider_override: Optional[str] = None,
        confirm_paid: Any = False,
        allow_fallback: bool = True,
        confirm_external_upload: Any = None,
    ) -> Dict[str, Any]:
        with self._project_lock(project_name):
            pdir = self.project_dir(project_name)
            m = ProjectManifest.load(pdir)
            self._require_valid_gate(m, pdir, "pilot_approved", "prepare_static_sheets")

            prompts = build_static_batch_prompts(m)
            prov_name = provider_override or m.provider
            prov, down_from, down_reason = resolve_provider(prov_name, allow_fallback=allow_fallback)

            refs = []
            if m.source_image and (pdir / m.source_image).is_file():
                refs.append(pdir / m.source_image)
            if m.style_anchor and (pdir / m.style_anchor).is_file():
                refs.append(pdir / m.style_anchor)

            need_any_gen = any(not (pdir / "raw" / f"{sk}.png").is_file() for sk in prompts.keys())
            if need_any_gen:
                self._check_generation_consent(prov.capabilities(), refs, confirm_paid, confirm_external_upload)

            results = {}
            for sheet_key, prompt in prompts.items():
                out_img = pdir / "raw" / f"{sheet_key}.png"
                prompt_p = pdir / "raw" / f"prompt_{sheet_key}.md"

                if out_img.is_file():
                    prompt_p.write_text(prompt, encoding="utf-8")
                    sliced_states: List[str] = []
                    if self._sheet_needs_slicing(pdir, m, sheet_key, out_img):
                        imp = self.import_static_sheet(project_name, sheet_key, out_img)
                        m = ProjectManifest.load(pdir)
                        sliced_states = imp["extracted_states"]
                    results[sheet_key] = {
                        "provider_used": prov.capabilities().name,
                        "status": "already_exists",
                        "output_path": out_img.relative_to(pdir).as_posix(),
                        "prompt_file": prompt_p.relative_to(pdir).as_posix(),
                        "sliced_states": sliced_states,
                        "downgraded_from": down_from,
                        "downgrade_reason": down_reason,
                    }
                    m.raw_sheets[sheet_key] = out_img.relative_to(pdir).as_posix()
                    continue

                res = self._invoke_provider_generate(
                    prov,
                    prompt=prompt,
                    output_path=out_img,
                    reference_images=refs,
                    aspect_ratio="3:2",
                    confirm_paid=confirm_paid,
                    prompt_save_path=prompt_p,
                    confirm_external_upload=confirm_external_upload,
                )
                res.downgraded_from = down_from
                res.downgrade_reason = down_reason
                d = res.to_dict()
                d["output_path"] = out_img.relative_to(pdir).as_posix()
                d["prompt_file"] = prompt_p.relative_to(pdir).as_posix()
                d["sliced_states"] = []
                if out_img.is_file():
                    imp = self.import_static_sheet(project_name, sheet_key, out_img)
                    m = ProjectManifest.load(pdir)
                    d["sliced_states"] = imp["extracted_states"]
                results[sheet_key] = d

            m.record_event("static_prepared", f"provider={prov.capabilities().name}")
            m.save(pdir)
            return {"provider": prov.capabilities().name, "downgraded_from": down_from, "downgrade_reason": down_reason, "sheets": results}

    def import_static_sheet(self, project_name: str, sheet_key: str, sheet_path: Path, *, clean_green: bool = False,
                            cleanup: str = "standard", cuts=None, _recover=False) -> Dict[str, Any]:
        if sheet_key not in SHEETS:
            raise ValueError("Unknown sheet layout")
        spec = SHEETS[sheet_key]
        with self._project_lock(project_name):
            pdir = self.project_dir(project_name)
            m = ProjectManifest.load(pdir)
            self._require_valid_gate(m, pdir, "pilot_approved", "import_static_sheet")

            src = Path(sheet_path).resolve()
            if not src.is_file():
                raise FileNotFoundError(f"Sheet file not found: {src}")
            qa = self._check_import(src, "static_sheet", m, sheet_key, cleanup=cleanup,
                                    cuts=cuts, clean_green=clean_green)
            outline_rgb = hex_to_rgba(str(m.palette.get("outline", "#1D2038")))[:3]
            sprites = extract_sprite_sheet(src, rows=spec.rows, cols=spec.cols,
                                           expected_count=spec.rows * spec.cols, target_size=512,
                                           outline_rgb=outline_rgb, clean_green=clean_green,
                                           cleanup=cleanup, cuts=qa["processing"]["cuts"])
            slice_map = self._sheet_target_states(m, sheet_key)
            switching = spec.layout != (m.sheet_layout or "classic")
            if spec.reuse_pilot:
                # The approved anchor is covered by the pilot gate. Never use the old grid
                # or a preview with cursor arrows baked in as source art.
                pilots = [st for st in m.states if st["id"] in PILOT_IDS]
                pilots.sort(key=lambda st: st["id"])
                if switching or not m.raw_sheets or any(not self._sticker_path(pdir, st).is_file() for st in pilots):
                    pair = extract_sprite_sheet(pdir / "pilot" / "style_anchor.png", rows=1, cols=2,
                                                expected_count=2, target_size=512, outline_rgb=outline_rgb, clean_green=clean_green)
                    slice_map += pilots
                    sprites += pair
            if len(sprites) != len(slice_map) + int(spec.blink_cell) or any(not s.getbbox() for s in sprites):
                raise ImageValidationError("Incomplete sheet. No sprites replaced.", qa_report=qa)
            if switching:
                self._reset_sheet_sources(m, spec.layout)

            dst = pdir / "raw" / f"{sheet_key}{src.suffix.lower() or '.png'}"
            outputs = {}
            source_hash = sha256_file(src)
            missing_only = _recover and m.raw_sheet_hashes.get(sheet_key) == source_hash
            if src != dst.resolve():
                outputs[dst] = src
            m.raw_sheets[sheet_key] = dst.relative_to(pdir).as_posix()
            m.qa_reports[sheet_key] = qa

            saved_keys = []
            for idx, st in enumerate(slice_map):
                key = str(st["key"])
                sp_path = self._sticker_path(pdir, st)
                if missing_only and sp_path.is_file():
                    continue
                outputs[sp_path] = sprites[idx]
                m.qa_reports.pop(f"state:{key}", None)
                self._invalidate_downstream(pdir, m, scope="state", state_key=key, reason=f"imported {sheet_key} ({key})")
                saved_keys.append(key)
            blink_ref_rel = ""
            blink_p = pdir / "raw" / "blink_Normal.png"
            if spec.blink_cell and not (missing_only and blink_p.is_file()):
                outputs[blink_p] = sprites[-1]
                blink_ref_rel = blink_p.relative_to(pdir).as_posix()
                self._invalidate_downstream(pdir, m, scope="animation", state_key="Normal", reason=f"imported {sheet_key} blink_Normal")

            m.raw_sheet_hashes[sheet_key] = source_hash
            m.record_event("import_static_sheet", f"{sheet_key} -> {len(saved_keys)} sprites" + (" + blink_Normal" if blink_ref_rel else ""))
            save_materials(pdir, m, outputs)
            out_dict: Dict[str, Any] = {"sheet_key": sheet_key, "extracted_states": saved_keys, "qa_report": qa}
            if blink_ref_rel:
                out_dict["blink_reference"] = blink_ref_rel
            return out_dict

    def replace_single_state(self, project_name: str, state_ref: str, image_path: Path) -> Dict[str, Any]:
        """Single-state rework: validate image, run local QA, replace ONE state and invalidate downstream."""
        with self._project_lock(project_name):
            pdir = self.project_dir(project_name)
            m = ProjectManifest.load(pdir)
            self._require_valid_gate(m, pdir, "pilot_approved", "replace_single_state")

            target = next((st for st in m.states if str(st["id"]) == str(state_ref) or str(st["key"]).lower() == str(state_ref).lower()), None)
            if target is None:
                raise ValueError(f"Unknown state '{state_ref}'. Use 1..17 or state key (e.g. Unavailable).")

            src = Path(image_path).resolve()
            key = str(target["key"])
            label = f"#{target['id']:02d} {target['cn']} ({key})"
            try:
                qa = self._check_import(src, "single_sprite", m, label)
            except ImageValidationError as exc:
                if exc.qa_report:
                    exc.rework_card = build_single_rework_card(m, key, qa_issues=exc.qa_report["issues"]).to_dict()
                raise

            outline_rgb = hex_to_rgba(str(m.palette.get("outline", "#1D2038")))[:3]
            sp = extract_single_sprite(src, target_size=512, outline_rgb=outline_rgb)
            out_p = self._sticker_path(pdir, target)
            sp.save(out_p, "PNG")
            m.qa_reports[f"state:{key}"] = qa
            self._invalidate_downstream(pdir, m, scope="state", state_key=key, reason=f"single-state rework #{target['id']:02d} {key}")
            m.record_event("replace_state", f"#{target['id']:02d} {key}")
            m.save(pdir)
            return {
                "replaced_state": key,
                "id": target["id"],
                "stage": m.stage,
                "stale_artifacts": dict(m.stale_artifacts),
                "sticker_path": out_p.relative_to(pdir).as_posix(),
                "qa_report": qa,
            }

    # ------------------------------------------------------------------
    # Open AI-Platform-Agnostic Workflows (Prompt Cards, Task Pack ZIP,
    # External AI Visual Analysis JSON, Local QA, B-Frames & Direct 17-State Import)
    # ------------------------------------------------------------------
    def get_task_cards(
        self,
        project_name: str,
        rework_state: str = "Normal",
        bframe_state: str = "Busy",
        user_feedback: str = "",
        pose_choices: Optional[dict] = None,
    ) -> Dict[str, Any]:
        """Return structured bilingual (ZH + EN) prompt task cards for any AI platform."""
        pdir = self.project_dir(project_name)
        m = ProjectManifest.load(pdir)
        qa_key = f"state:{rework_state}"
        qa_issues = (m.qa_reports.get(qa_key) or {}).get("issues") or []
        cards = build_all_task_cards(
            prompt_draft(m, pose_choices),
            rework_state=rework_state,
            bframe_state=bframe_state,
            qa_issues=qa_issues,
            user_feedback=user_feedback,
        )
        cards["pose_options"] = {st["key"]: pose_menu(st) for st in m.states}
        cards["references"] = {
            "source_image": m.source_image,
            "source_exists": bool(m.source_image and (pdir / m.source_image).is_file()),
            "style_anchor": m.style_anchor,
            "style_anchor_exists": bool(m.style_anchor and (pdir / m.style_anchor).is_file()),
        }
        return cards

    def export_task_pack(
        self, project_name: str, pose_choices: Optional[dict] = None, language: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Export a self-contained portable task pack ZIP (all ZH/EN prompts + reference images)."""
        with self._project_lock(project_name):
            pdir = self.project_dir(project_name)
            m = ProjectManifest.load(pdir)
            if language not in (None, "zh", "en"):
                raise ValueError("Unsupported prompt language")
            suffix = f"_{language}" if language else ""
            out_zip = pdir / "task_pack" / f"{m.ascii_name}_task_pack{suffix}.zip"
            info = export_project_task_pack_zip(pdir, prompt_draft(m, pose_choices), out_zip, language)
            info["absolute_path"] = str(out_zip.resolve())
            m.record_event("export_task_pack", f"{out_zip.name} ({info['entry_count']} files)")
            m.save(pdir)
            return info

    def import_character_analysis(self, project_name: str, raw_json_or_dict: Any) -> Dict[str, Any]:
        """Strictly validate & import external AI character visual analysis JSON into project plan."""
        with self._project_lock(project_name):
            pdir = self.project_dir(project_name)
            m = ProjectManifest.load(pdir)
            valid_keys = [str(st["key"]) for st in m.states]
            record, plan_updates = validate_character_analysis_json(raw_json_or_dict, valid_keys)

            # Apply validated state pose overrides onto manifest states copy
            if record.get("state_pose_overrides"):
                new_states = [dict(st) for st in m.states]
                overrides = record["state_pose_overrides"]
                for st in new_states:
                    if str(st["key"]) in overrides:
                        st["pose_prompt"] = overrides[str(st["key"])]
                plan_updates["states"] = new_states

            m.character_analysis = record
            m.save(pdir)
            updated = self.update_plan(project_name, plan_updates) if plan_updates else {"project_name": m.project_name, "stage": m.stage, "manifest": m.to_dict()}
            return {
                "project_name": m.project_name,
                "validated_analysis": record,
                "applied_fields": sorted(plan_updates.keys()),
                "stage": updated["stage"],
                "manifest": updated["manifest"],
            }

    def inspect_quality(
        self,
        project_name: str,
        target_kind: str = "state",  # "pilot" | "sheet1" | "sheet2" | "sheet3" | "state" | "bframe"
        target_ref: str = "Normal",
        user_feedback: str = "",
        pose_choices: Optional[dict] = None,
    ) -> Dict[str, Any]:
        """Run offline local quality inspection & return targeted bilingual rework prompt."""
        with self._project_lock(project_name):
            pdir = self.project_dir(project_name)
            m = ProjectManifest.load(pdir)

            if target_kind == "pilot":
                fp = pdir / m.pilot_sheet if m.pilot_sheet else pdir / "pilot" / "pilot_sheet.png"
                qa = inspect_generation_quality(fp, kind="pilot", palette=m.palette, state_label="Style Pilot 2x1")
                if "artwork_source" in m.qa_reports.get("pilot", {}):
                    qa["artwork_source"] = m.qa_reports["pilot"]["artwork_source"]
                m.qa_reports["pilot"] = qa
                m.save(pdir)
                return {"qa_report": qa, "rework_card": None}

            if target_kind in SHEETS:
                rel = m.raw_sheets.get(target_kind) or f"raw/{target_kind}.png"
                qa = inspect_generation_quality(pdir / rel, kind="static_sheet", palette=m.palette, state_label=target_kind,
                                                **m.qa_reports.get(target_kind, {}).get("processing", {}))
                m.qa_reports[target_kind] = qa
                m.save(pdir)
                return {"qa_report": qa, "rework_card": None}

            target = next((st for st in m.states if str(st["id"]) == str(target_ref) or str(st["key"]).lower() == str(target_ref).lower()), None)
            if target is None:
                raise ValueError(f"Unknown state '{target_ref}'.")
            key = str(target["key"])
            lbl = f"#{target['id']:02d} {target['cn']} ({key})"
            if target_kind == "bframe":
                fp = pdir / "raw" / f"bframe_{key}.png"
                qa = inspect_generation_quality(fp, kind="bframe", palette=m.palette, state_label=f"B-Frame {lbl}")
                m.qa_reports[f"bframe:{key}"] = qa
            else:
                fp = self._sticker_path(pdir, target)
                qa = inspect_generation_quality(fp, kind="single_sprite", palette=m.palette, state_label=lbl)
                m.qa_reports[f"state:{key}"] = qa

            rework_card = build_single_rework_card(
                prompt_draft(m, pose_choices), key, qa_issues=qa["issues"], user_feedback=user_feedback,
            ).to_dict()
            m.save(pdir)
            return {"qa_report": qa, "rework_card": rework_card}

    def import_poses(self, project_name, key, paths, replace=False, *, grid=False):
        from cursor_studio.core.keyposes import pack, pack_sheet
        from tempfile import NamedTemporaryFile
        with self._project_lock(project_name):
            pdir = self.project_dir(project_name)
            m = ProjectManifest.load(pdir)
            self._require_valid_gate(m, pdir, "static_approved", "import_poses")
            st = next((s for s in m.states if s["key"] == key), None)
            if not st or st.get("motion_locked"):
                raise ValueError("Unknown or locked state")
            out = pdir/"raw"/f"poses_{key}.png"
            if out.exists() and replace is not True:
                raise ValueError("Confirm replacing the existing key poses.")
            sheet = pack_sheet(paths[0]) if grid else pack(paths)
            count = sheet.width//512
            if st.get("motion_mode") == "poses" and count > m.n_frames:
                raise ValueError("Increase the saved frame count before replacing these poses.")
            out.parent.mkdir(exist_ok=True)
            with NamedTemporaryFile(dir=out.parent, delete=False) as tmp:
                pending = Path(tmp.name)
            try:
                sheet.save(pending, "PNG")
                pending.replace(out)
            finally:
                pending.unlink(missing_ok=True)
            if st.get("motion_mode") == "poses":
                self._invalidate_downstream(pdir, m, scope="animation", state_key=key,
                                            reason="key poses replaced")
            m.record_event("import_poses", f"{key} ({count})")
            m.save(pdir)
            return {"state": key, "count": count}

    def import_bframe_state(self, project_name: str, state_ref: str, image_path: Path) -> Dict[str, Any]:
        """Validate & import an enhanced action B-frame for a specific state into `raw/bframe_<key>.png`."""
        with self._project_lock(project_name):
            pdir = self.project_dir(project_name)
            m = ProjectManifest.load(pdir)
            self._require_valid_gate(m, pdir, "static_approved", "import_bframe_state")

            target = next((st for st in m.states if str(st["id"]) == str(state_ref) or str(st["key"]).lower() == str(state_ref).lower()), None)
            if target is None:
                raise ValueError(f"Unknown state '{state_ref}'. Use 1..17 or state key.")

            src = Path(image_path).resolve()
            key = str(target["key"])
            qa = self._check_import(src, "bframe", m, f"B-Frame #{target['id']:02d} {target['cn']} ({key})")

            outline_rgb = hex_to_rgba(str(m.palette.get("outline", "#1D2038")))[:3]
            sp = extract_single_sprite(src, target_size=512, outline_rgb=outline_rgb)
            out_p = pdir / "raw" / f"bframe_{key}.png"
            out_p.parent.mkdir(parents=True, exist_ok=True)
            sp.save(out_p, "PNG")
            m.qa_reports[f"bframe:{key}"] = qa

            self._invalidate_downstream(pdir, m, scope="animation", state_key=key, reason=f"imported B-frame {key}")
            m.record_event("import_bframe", f"#{target['id']:02d} {key}")
            m.save(pdir)
            return {
                "state": key,
                "id": target["id"],
                "bframe_path": out_p.relative_to(pdir).as_posix(),
                "stage": m.stage,
                "stale_artifacts": dict(m.stale_artifacts),
                "qa_report": qa,
            }

    def _match_17_sprite_files(self, m: ProjectManifest, source_dir_or_map: Any) -> Dict[str, Path]:
        """Match 17 existing sticker files by state ID/key/name or sorted 17-file order; validate ALL strictly."""
        img_exts = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}
        if isinstance(source_dir_or_map, dict):
            raw_items: List[Tuple[str, Path]] = [(str(k), Path(v).resolve()) for k, v in source_dir_or_map.items()]
        else:
            src_dir = Path(source_dir_or_map).resolve()
            if not src_dir.is_dir():
                raise FileNotFoundError(f"Sprite directory not found: {src_dir}")
            raw_items = [(p.name, p) for p in sorted(src_dir.iterdir()) if p.is_file() and p.suffix.lower() in img_exts]

        if len(raw_items) != 17:
            raise ImageValidationError(f"Expected exactly 17 state sprite images, found {len(raw_items)}.")

        matched: Dict[str, Path] = {}
        unmatched: List[Tuple[str, Path]] = []
        for label, fp in raw_items:
            stem = Path(label).stem.lower()
            found_key: Optional[str] = None
            for st in m.states:
                k = str(st["key"])
                sid = int(st["id"])
                cn = str(st["cn"]).lower()
                if (
                    stem == k.lower()
                    or stem == f"{sid:02d}_{k.lower()}"
                    or stem == f"{sid}_{k.lower()}"
                    or stem == f"{sid:02d}"
                    or stem == str(sid)
                    or stem == cn
                    or stem.endswith(f"_{k.lower()}")
                ):
                    found_key = k
                    break
            if found_key in matched:
                raise ImageValidationError(f"Duplicate sprite for {found_key}: {label}")
            if found_key:
                matched[found_key] = fp
            else:
                unmatched.append((label, fp))

        # Fill remaining states in natural sorted order if exactly 17 images were supplied
        remaining_states = [str(st["key"]) for st in m.states if str(st["key"]) not in matched]
        if remaining_states and not matched:
            def natural_order(item):
                return [int(s) if s.isdigit() else s for s in re.split(r"(\d+)", item[0].lower())]
            for k, (_, fp) in zip(remaining_states, sorted(unmatched, key=natural_order)):
                matched[k] = fp

        missing = [str(st["key"]) for st in m.states if str(st["key"]) not in matched]
        if missing:
            raise ImageValidationError(f"Could not map all 17 states (missing: {missing}). Name files like 01_Normal.png..17_Person.png.")

        # Strict all-or-nothing image validation BEFORE mutating any project file!
        for k, fp in matched.items():
            validate_image_file(fp)
        return matched

    def import_existing_17_sprites(
        self,
        project_name: str,
        source_dir_or_map: Any,
        also_prepare_pilot: bool = False,
        clean_green: bool = False,
        cleanup: str = "standard",
    ) -> Dict[str, Any]:
        """
        Directly import 17 existing sticker/expression images (from a folder or multi-file Web upload)
        with strict image validation, local QA reporting, and full 5-stage gate compatibility.
        """
        with self._project_lock(project_name):
            pdir = self.project_dir(project_name)
            m = ProjectManifest.load(pdir)
            if also_prepare_pilot:
                self._require_valid_gate(m, pdir, "planned", "import_existing_17_sprites")
            else:
                self._require_valid_gate(m, pdir, "pilot_approved", "import_existing_17_sprites")

            matched = self._match_17_sprite_files(m, source_dir_or_map)
            outline_rgb = hex_to_rgba(str(m.palette.get("outline", "#1D2038")))[:3]
            qa_summary: Dict[str, Any] = {}
            imported_sprites: Dict[str, Image.Image] = {}

            for st in m.states:
                key = str(st["key"])
                fp = matched[key]
                qa = self._check_import(fp, "single_sprite", m, f"#{st['id']:02d} {st['cn']} ({key})",
                                        cleanup=cleanup, clean_green=clean_green)
                sp = extract_single_sprite(fp, target_size=512, outline_rgb=outline_rgb,
                                           clean_green=clean_green, cleanup=cleanup)
                imported_sprites[key] = sp
                m.qa_reports[f"state:{key}"] = qa
                qa_summary[key] = {"score": qa["score"], "grade": qa["grade"], "issues_count": len(qa["issues"])}

            # If user is at Stage 1 (`planned`) and chose direct 17-state import, build genuine pilot preview
            # from imported #01 Normal + #04 Busy so Gate 2 (`pilot_approved`) still runs cleanly!
            pilot_preview_rel = ""
            if also_prepare_pilot and not m.is_gate_valid("pilot_approved", pdir):
                p_imp = self._preview_offline_pilot(project_name, imported_sprites)
                pilot_preview_rel = p_imp["pilot_preview"]
                reports = m.qa_reports
                m = ProjectManifest.load(pdir)
                m.qa_reports.update({k: v for k, v in reports.items() if k.startswith("state:")})
            else:
                self._invalidate_downstream(pdir, m, scope="all", reason="imported existing 17-state sprites")

            # Finish validation and extraction of the entire batch (including the
            # optional pilot) before replacing any state.
            outputs = {self._sticker_path(pdir, st): imported_sprites[st["key"]] for st in m.states}
            m.record_event("import_existing_17_sprites", f"imported=17 also_prepare_pilot={also_prepare_pilot}")
            save_materials(pdir, m, outputs)
            return {
                "imported_count": 17,
                "stage": m.stage,
                "pilot_preview": pilot_preview_rel,
                "qa_summary": qa_summary,
                "needs_rework_states": [k for k, v in qa_summary.items() if v["grade"] == "needs_rework"],
            }

    def _sticker_path(self, pdir: Path, st: Dict[str, Any]) -> Path:
        return pdir / "stickers_static" / f"{st['id']:02d}_{st['key']}.png"

    @staticmethod
    def _reset_sheet_sources(m: ProjectManifest, layout: str) -> None:
        # Only detach old inputs. The originals remain on disk, and resume must
        # not silently slice them over the user's new layout.
        m.sheet_layout = layout
        m.raw_sheets.clear()
        m.raw_sheet_hashes.clear()
        for key in SHEETS:
            m.qa_reports.pop(key, None)

    def _ensure_static_sprites_from_sheets(self, pdir: Path, m: ProjectManifest) -> None:
        for sk, spec in SHEETS.items():
            if spec.layout != (m.sheet_layout or "classic"):
                continue
            found: Optional[Path] = None
            if sk in m.raw_sheets and (pdir / m.raw_sheets[sk]).is_file():
                found = pdir / m.raw_sheets[sk]
            elif not m.sheet_layout:
                for ext in (".png", ".jpg", ".jpeg", ".webp"):
                    cand = pdir / "raw" / f"{sk}{ext}"
                    if cand.is_file():
                        found = cand
                        break
            if found is not None and self._sheet_needs_slicing(pdir, m, sk, found):
                options = m.qa_reports.get(sk, {}).get("processing", {})
                self.import_static_sheet(m.project_name, sk, found, cleanup=options.get("cleanup", "standard"),
                                         cuts=options.get("cuts"), clean_green=options.get("clean_green") is True, _recover=True)
                m = ProjectManifest.load(pdir)

    def build_static(
        self,
        project_name: str,
        force: bool = False,
        progress_cb: ProgressCb = None,
        cancel_event: Optional[threading.Event] = None,
    ) -> Dict[str, Any]:
        """Incremental static cursor & preview builder (clears 'static' staleness & records static_built version)."""
        with self._project_lock(project_name):
            pdir = self.project_dir(project_name)
            m = ProjectManifest.load(pdir)
            self._require_valid_gate(m, pdir, "pilot_approved", "build_static")
            self._ensure_static_sprites_from_sheets(pdir, m)
            m = ProjectManifest.load(pdir)

            missing = [st["key"] for st in m.states if not self._sticker_path(pdir, st).is_file()]
            if missing:
                raise FileNotFoundError(
                    f"Missing static sprites for states: {missing}. Import raw/sheet1..3, replace states, or use 'quick' mode."
                )

            comp_dir = pdir / "previews" / "static_composed"
            css_dir = pdir / "previews" / "css64"
            comp_dir.mkdir(parents=True, exist_ok=True)
            css_dir.mkdir(parents=True, exist_ok=True)

            rendered: List[str] = []
            cached: List[str] = []
            sprites: Dict[str, Image.Image] = {}
            composed_c: Dict[str, Image.Image] = {}
            hotspots_64: Dict[str, Tuple[int, int]] = {}

            total = len(m.states)
            for idx, st in enumerate(m.states):
                _check_cancel(cancel_event)
                key = str(st["key"])
                if progress_cb:
                    progress_cb(idx, total, f"Static render: {key} ({idx+1}/{total})")

                sp_p = self._sticker_path(pdir, st)
                sp_im = _load_rgba(sp_p)
                sprites[key] = sp_im

                cur_hash = sha256_dict({
                    **pointer_revision(key, m.pointer_style, st.get("layout"), m.pointer_config),
                    "sprite": sha256_file(sp_p),
                    "style": m.pointer_style,
                    "motif": m.motif,
                    "palette": m.palette,
                })
                comp_p = comp_dir / f"{key}.png"
                css_p = css_dir / f"{key}.png"

                ptr_im, ptr_hs = self._render_project_pointer(m, key, out_size=256)
                if not force and m.static_hashes.get(key) == cur_hash and comp_p.is_file() and css_p.is_file():
                    comp_im = _load_rgba(comp_p)
                    _, hs_256 = compose_cursor_frame(ptr_im, ptr_hs, sp_im, preset_letter="C", canvas_size=256, layout=st.get("layout"))
                    cached.append(key)
                else:
                    comp_im, hs_256 = compose_cursor_frame(ptr_im, ptr_hs, sp_im, preset_letter="C", canvas_size=256, layout=st.get("layout"))
                    comp_im.save(comp_p, "PNG")
                    comp_im.resize((64, 64), Image.Resampling.LANCZOS).save(css_p, "PNG")
                    m.static_hashes[key] = cur_hash
                    rendered.append(key)

                self._preview_pointer(pdir, m, st, ptr_im, ptr_hs)
                composed_c[key] = comp_im
                hotspots_64[key] = (max(0, min(63, int(round(hs_256[0] * 64 / 256)))), max(0, min(63, int(round(hs_256[1] * 64 / 256)))))

            qa_dark = pdir / "previews" / "qa_cutouts_dark.png"
            grid_p = pdir / "previews" / "static_grid.png"
            real_p = pdir / "previews" / "real_size_qa.png"
            if rendered or force or not grid_p.is_file() or "static" in m.stale_artifacts:
                render_dark_cutout_qa(sprites, m.states, qa_dark)
                render_static_grid(composed_c, m.states, m.display_title, grid_p)
                render_real_size_qa(composed_c, m.states, real_p)

            has_anim = ((pdir / "previews" / "animated_preview.gif").is_file()
                        and "animated" not in m.stale_artifacts
                        and m.artifact_versions.get("animated_built") == m.compute_animated_revision(pdir)
                        and not (rendered and m.stage_index() > STAGES.index("static_ready")))
            from cursor_studio.services.gallery import track_length
            steps = track_length(pdir, m.states, m.n_frames) if has_anim else m.n_frames
            write_interactive_preview_html(pdir / "preview.html", m.display_title, m.states, hotspots_64, has_animated=has_anim, accent=m.palette.get("accent"), n_frames=steps, fps=m.fps)

            srev = m.compute_static_revision(pdir)
            m.artifact_versions["static_built"] = srev
            m.stale_artifacts.pop("static", None)

            if m.stage == "pilot_approved":
                m.transition_to("static_ready", project_dir=pdir, detail=f"rendered={len(rendered)} cached={len(cached)}")
            elif m.stage_index() > STAGES.index("static_ready") and (bool(rendered) or not m.is_gate_valid("static_approved", pdir)):
                for mode_name in ("static", "animated"):
                    if any(v.get("mode") == mode_name for v in m.package_artifact_revisions.values()):
                        m.stale_artifacts[f"package_{mode_name}"] = "static previews rebuilt (re-approval required)"
                if m.artifact_versions.get("animated_built") or (pdir / "previews" / "animated_preview.gif").is_file():
                    m.stale_artifacts["animated"] = "static previews rebuilt"
                m.rollback_to("static_ready", reason=f"static updated (rendered={len(rendered)}) — Gate 3 review required")
            else:
                if m.stage == "static_ready" and not m.is_gate_valid("static_approved", pdir):
                    m.gate_approvals.pop("static_approved", None)
                    m.gate_versions.pop("static_approved", None)
                m.record_event("build_static", f"rendered={len(rendered)} cached={len(cached)}")
            m.save(pdir)
            if progress_cb:
                progress_cb(total, total, "Static build complete")
            return {
                "stage": m.stage,
                "rendered_states": rendered,
                "cached_states": cached,
                "static_revision": srev,
                "static_grid": grid_p.relative_to(pdir).as_posix(),
                "qa_dark": qa_dark.relative_to(pdir).as_posix(),
                "real_size_qa": real_p.relative_to(pdir).as_posix(),
            }

    # ------------------------------------------------------------------
    # Stage 3: Incremental 24-Frame Live2D Animation & Exact-Duration Transparent Stickers
    # ------------------------------------------------------------------
    def _anim_cache_dir(self, pdir: Path, key: str) -> Path:
        return pdir / "previews" / "anim_frames_c" / key

    def _character_loop(self, pdir, m, st, size):
        """Identical unified character + RC15 eye rig for preview, GIFs, ANI and Mousecape."""
        from cursor_studio.core.eyes import load_project_eye_keyframes
        key = st["key"]
        signature = (size, self._state_package_fingerprint(pdir, m, st, "animated", "C"))
        with self._preview_lock:
            if signature in self._loop_cache:
                return self._loop_cache[signature]
        base = _load_rgba(self._sticker_path(pdir, st)).resize((size, size), Image.Resampling.LANCZOS)
        action = pdir / "raw" / f"bframe_{key}.png"
        eye_kfs = load_project_eye_keyframes(pdir, m, key)
        if st.get("motion_mode") == "doll":
            from cursor_studio.core.doll_motion import generate_frames as doll_generate_frames
            from cursor_studio.core.live2d_animator import render_particles
            original = _load_rgba(self._sticker_path(pdir, st))
            frames = doll_generate_frames(
                original,
                st,
                m.palette,
                n_frames=m.n_frames,
                fps=m.fps,
                out_size=size,
                eye_override=m.eye_overrides.get(key),
                blink_sprite=eye_kfs["closed"],
                half_blink_sprite=eye_kfs["half"],
                seq_eye_sprites=eye_kfs["sequence"] or None,
            )
            anchor = base.getbbox()
            effect = st.get("layout", {}).get("effect", 100)
            if st.get("particle", "none") != "none" and effect:
                for i, frame in enumerate(frames):
                    extra = render_particles(st["particle"], size, anchor, (i % m.n_frames) / m.n_frames, m.palette, [])
                    if effect < 100:
                        extra.putalpha(extra.getchannel("A").point(lambda v: v * effect / 100))
                    frames[i] = Image.alpha_composite(frame, extra)
        elif st.get("motion_mode") == "poses":
            from cursor_studio.core.keyposes import unpack, interpolate
            poses = unpack(_load_rgba(pdir / "raw" / f"poses_{key}.png"), size)
            if st.get("pose_engine") in ("rife", "rife18", "rife19", "rife20"):
                from cursor_studio.core import contact_motion, layered
                engine = {"rife": rife, "rife18": contact_motion, "rife19": layered, "rife20": layered}[st["pose_engine"]]
                cycles = max(1, min(96//m.n_frames, round(4.8*m.fps/m.n_frames)))
                frames = engine.render(poses, m.n_frames*cycles, m.fps, st)
            else:
                frames = interpolate(poses, m.n_frames)
            boxes = [pose.getbbox() for pose in poses if pose.getbbox()]
            if len(boxes) != len(poses):
                raise ValueError("Empty pose")
            anchor = tuple(op(col) for op, col in zip((min, min, max, max), zip(*boxes)))
        else:
            frames = animate_sprite_frames(
                base,
                st,
                m.palette,
                n_frames=m.n_frames,
                fps=m.fps,
                eye_override=m.eye_overrides.get(key),
                b_frame_sprite=_load_rgba(action) if st.get("use_bframe", True) and action.is_file() else None,
                blink_sprite=eye_kfs["closed"],
                half_blink_sprite=eye_kfs["half"],
                seq_eye_sprites=eye_kfs["sequence"] or None,
            )
            anchor = base.getbbox()
        result = frames, anchor
        if size == 256:
            byte_count = size * size * 4 * len(frames)
            limit = 112 * 1024**2
            with self._preview_lock:
                while self._loop_cache and self._loop_bytes + byte_count > limit:
                    previous = self._loop_cache.pop(next(iter(self._loop_cache)))
                    self._loop_bytes -= size * size * 4 * len(previous[0])
                if byte_count <= limit and signature not in self._loop_cache:
                    self._loop_cache[signature] = result
                    self._loop_bytes += byte_count
        return result

    @staticmethod
    def doll_catalog(manifest):
        from cursor_studio.core.doll_motion import LIBRARY, suggest
        return {"items": {k: list(v[1:3]) for k,v in LIBRARY.items()},
                "suggested": {s["key"]: suggest(s) for s in manifest.states}}

    def preview_doll(self, project_name, key, changes):
        """Return editable keys only from a confirmed sticker, never the reference."""
        from cursor_studio.core.doll_motion import generate
        from io import BytesIO
        import base64
        with self._project_lock(project_name):
            directory = self.project_dir(project_name)
            m = ProjectManifest.load(directory)
            self._require_valid_gate(m, directory, "static_approved", "preview_doll")
            st = next((s for s in m.states if s["key"] == key), None)
            if not st:
                raise ValueError("Unknown state")
            draft = {**st, **checked_motion(st, changes)}
            frames = generate(_load_rgba(self._sticker_path(directory, st)), draft, m.palette,
                              m.eye_overrides.get(key))
            result = []
            for frame in frames:
                data = BytesIO()
                frame.save(data, "PNG", compress_level=2)
                result.append(base64.b64encode(data.getvalue()).decode("ascii"))
            import zipfile
            bundle = BytesIO()
            with zipfile.ZipFile(bundle,"w") as archive:
                for i, data in enumerate(result,1):
                    archive.writestr(f"{i:02d}.png", base64.b64decode(data))
            return {"state": key, "frames": result,
                    "zip": base64.b64encode(bundle.getvalue()).decode("ascii"),
                    "revision": m.compute_static_revision(directory)}

    def rig_info(self, project_name, key, *, export=None):
        from cursor_studio.core.rig import analyze
        from io import BytesIO
        import base64

        with self._project_lock(project_name):
            directory = self.project_dir(project_name)
            manifest = ProjectManifest.load(directory)
            state = next((s for s in manifest.states if s["key"] == key), None)
            if not state:
                raise ValueError("Unknown state")
            sprite = _load_rgba(self._sticker_path(directory, state)).resize((256,256), Image.Resampling.LANCZOS)
            eyes = manifest.eye_overrides.get(key) or detect_eyes_universal(sprite, manifest.palette.get("eye_hint_rgb"))
            info = analyze(sprite, eyes)
            from cursor_studio.core.doll_parts import DollParts
            if export is not None:
                self._require_valid_gate(manifest, directory, "static_approved", "export regions")
                parts = DollParts(sprite, eyes, checked_motion(state, export))
                original = _load_rgba(self._sticker_path(directory, state))
                if max(original.size) > 1024:
                    original.thumbnail((1024,1024), Image.Resampling.LANCZOS)
                return parts.archive(original)
            overlay = BytesIO()
            DollParts(sprite, eyes, motion_settings(state)).overlay(sprite).save(overlay, "PNG")
            stream = BytesIO()
            sprite.save(stream, "PNG")
            return {"layers": base64.b64encode(overlay.getvalue()).decode("ascii"),
                    "points": info["points"], "confidence": info["confidence"], "bounds": info["bounds"],
                    "image": base64.b64encode(stream.getvalue()).decode("ascii")}

    def recommend_settings(self, project_name, mode, drafts):
        if mode not in ("dolls","smart","auto","natural","lively","expressive","quiet","reduce","eyes","reset") or not isinstance(drafts,dict):
            raise ValueError("Unknown motion mode or draft")
        with self._project_lock(project_name):
            directory = self.project_dir(project_name)
            manifest = ProjectManifest.load(directory)
            self._require_valid_gate(manifest, directory, "static_approved", "recommend")
            result = {}
            for state in manifest.states:
                key = state["key"]
                st = {**state, **checked_motion(state, drafts.get(key, {}))}
                if st.get("motion_locked"):
                    result[key] = motion_settings(st)
                    continue
                if mode in ("dolls", "smart", "auto"):
                    from cursor_studio.core.rig import analyze
                    from cursor_studio.core.eyes import get_cached_eye_rig, recommend_state_eye_expression
                    sprite = _load_rgba(self._sticker_path(directory, st)).resize((256, 256), Image.Resampling.LANCZOS)
                    eye_rig = get_cached_eye_rig(
                        sprite,
                        eye_hint_rgb=manifest.palette.get("eye_hint_rgb"),
                        eye_override=manifest.eye_overrides.get(key),
                        rig_points=st.get("rig_points"),
                        build_layers=False,
                    )
                    eyes = eye_rig.eye_tuples() if eye_rig.can_animate else (
                        manifest.eye_overrides.get(key) or detect_eyes_universal(sprite, manifest.palette.get("eye_hint_rgb"))
                    )
                    info = analyze(sprite, eyes)
                    delta = recommend_motion({**st, "bounds": info["bounds"], "confidence": info["confidence"]}, "auto")
                    smart_eye = recommend_state_eye_expression(st, rig=eye_rig)
                    if mode == "dolls":
                        from cursor_studio.core.doll_motion import suggest
                        from cursor_studio.core.performance_director import recommend_state_performance
                        pick = recommend_state_performance(sprite, st, palette=manifest.palette,
                                                           eye_override=manifest.eye_overrides.get(key))
                        delta.update(
                            performance_recipe=pick["recipe_id"],
                            motion_mode="doll",
                            motion_preset=suggest(st),
                            follow_through=True,
                            eye_style=smart_eye["eye_style"] if smart_eye["eye_style"] != "original" else "auto",
                            blink=bool(smart_eye["blink"]),
                            particle="none",
                            use_bframe=False,
                        )
                    elif mode == "smart":
                        from cursor_studio.core.performance import recommend
                        delta = recommend(st, sprite, info, delta)
                        if not smart_eye["blink"]:
                            delta["blink"] = False
                    else:
                        delta["blink"] = bool(smart_eye["blink"])
                        if smart_eye["eye_style"] != "original":
                            delta["eye_style"] = smart_eye["eye_style"]
                    box = sprite.getbbox()
                    if box and (box[2]-box[0]) < .63*(box[3]-box[1]):
                        delta["motion_strength"] = min(65, delta.get("motion_strength", 100))
                    if not (eyes or {"left_eye", "right_eye"}.issubset(st.get("rig_points", {}))
                            or (directory / "raw" / f"blink_{key}.png").exists()):
                        delta["blink"] = False
                else:
                    delta = recommend_motion(st, mode)
                result[key] = checked_motion(st, delta)
            return result

    def preview_motion(self, project_name: str, key: str, changes: dict, *, atlas=False, timing=None):
        """Return a transparent APNG in memory without saving edits or approving anything."""
        from io import BytesIO

        with self._project_lock(project_name):
            pdir = self.project_dir(project_name)
            m = ProjectManifest.load(pdir)
            self._require_valid_gate(m, pdir, "static_approved", "preview_motion")
            st = next((s for s in m.states if s["key"] == key), None)
            if not st:
                raise ValueError("Unknown animation state")
            if timing is not None:
                if not isinstance(timing, dict) or any(type(timing.get(k)) is not int for k in ("n_frames", "fps")):
                    raise ValueError("Invalid loop duration")
                m.n_frames, m.fps = timing["n_frames"], timing["fps"]
                _validate_project_params(n_frames=m.n_frames, fps=m.fps)
            draft = {**st, **checked_motion(st, changes)}
            signature = (project_name, atlas, self._state_package_fingerprint(pdir, m, draft, "animated", "C"))
            with self._preview_lock:
                if signature in self._preview_cache:
                    return self._preview_cache[signature]
            frames, anchor = self._character_loop(pdir, m, draft, 256)
            output = []
            ptr_has_anim = bool(pointer_moves(st) or (m.pointer_config or {}).get("pointer_motion") not in (None, "", "none"))
            for i, frame in enumerate(frames):
                angle = (15.0 + (i % m.n_frames) * (360.0 / m.n_frames)) % 360.0 if ptr_has_anim else 15.0
                if i == 0 or ptr_has_anim:
                    pointer, hs = self._render_project_pointer(m, key, spinner_angle_deg=angle, out_size=256, animated_frame=ptr_has_anim)
                comp, _ = compose_cursor_frame(pointer, hs, frame, anchor_box=anchor, layout=st.get("layout"))
                output.append(comp)
            buf = BytesIO()
            output[0].save(buf, "PNG", save_all=True, append_images=output[1:], loop=0,
                           duration=round(1000 / m.fps), compress_level=2, blend=0)
            if atlas:
                sheet = Image.new("RGBA", (256, 256*len(output)))
                for idx, frame in enumerate(output):
                    sheet.paste(frame, (0, 256*idx))
                data = BytesIO()
                sheet.save(data, "PNG", compress_level=1)
                result = buf.getvalue(), data.getvalue()
            else:
                result = buf.getvalue()
            with self._preview_lock:
                if len(self._preview_cache) >= 4:
                    self._preview_cache.pop(next(iter(self._preview_cache)))
                self._preview_cache[signature] = result
            return result

    @staticmethod
    def _preview_pointer(pdir, m, st, pointer, hotspot, loop=None):
        key = st["key"]
        dst = pdir / "previews" / "pointer"
        dst.mkdir(parents=True, exist_ok=True)
        image, hs = compose_pointer_only_frame(pointer, hotspot, key, canvas_size=256)
        if loop:
            loop[0].save(dst / f"{key}.apng.png", save_all=True, append_images=loop[1:],
                       loop=0, duration=round(1000 / m.fps), blend=0, compress_level=2)
        else:
            image.save(dst / f"{key}.png")
            image.resize((64, 64), Image.Resampling.LANCZOS).save(dst / f"{key}-64.png")

    def build_animated(
        self,
        project_name: str,
        force: bool = False,
        progress_cb: ProgressCb = None,
        cancel_event: Optional[threading.Event] = None,
    ) -> Dict[str, Any]:
        """Incremental 24-frame Live2D animated builder (requires valid Gate 3: static_approved!)."""
        with self._project_lock(project_name):
            pdir = self.project_dir(project_name)
            m = ProjectManifest.load(pdir)
            self._require_valid_gate(m, pdir, "static_approved", "build_animated")

            gifs_dir = pdir / "previews" / "gifs"
            gifs_dir.mkdir(parents=True, exist_ok=True)
            rendered: List[str] = []
            cached: List[str] = []
            anim_c_map: Dict[str, List[Image.Image]] = {}
            hotspots_64: Dict[str, Tuple[int, int]] = {}

            total = len(m.states)
            for idx, st in enumerate(m.states):
                _check_cancel(cancel_event)
                key = str(st["key"])
                if progress_cb:
                    progress_cb(idx, total, f"Animating: {key} ({idx+1}/{total})")

                sp_p = self._sticker_path(pdir, st)
                b_frame_p = pdir / "raw" / f"bframe_{key}.png"
                blink_p = pdir / "raw" / f"blink_{key}.png"
                hash_payload: Dict[str, Any] = {
                    "sprite": sha256_file(sp_p),
                    "bframe": sha256_file(b_frame_p) if b_frame_p.is_file() else "",
                    "style": m.pointer_style,
                    "motif": m.motif,
                    "palette": m.palette,
                    "motion": st.get("motion_preset"),
                    "particle": st.get("particle"),
                    "blink": st.get("blink"),
                    "eye_override": m.eye_overrides.get(key),
                    "fps": m.fps,
                    "n_frames": m.n_frames,
                    "transparent_stickers": m.transparent_stickers,
                }
                if m.uses_blink_file(key) and blink_p.is_file():
                    hash_payload["blink_sprite"] = sha256_file(blink_p)
                half_p = pdir / "raw" / f"halfblink_{key}.png"
                if half_p.is_file():
                    hash_payload["half_blink_sprite"] = sha256_file(half_p)
                sq_files = sorted((pdir / "raw").glob(f"eyeseq_{key}_*.png")) if (pdir / "raw").is_dir() else []
                if sq_files:
                    hash_payload["seq_eye_sprites"] = [sha256_file(sf) for sf in sq_files[:8]]
                hash_payload["animation_engine"] = ANIMATION_ENGINE_VERSION
                hash_payload["layout"] = st.get("layout")
                hash_payload["settings"] = render_settings(st)
                hash_payload["animated_pointer"] = bool(st.get("animated_pointer"))
                if st.get("motion_mode") == "poses":
                    hash_payload["poses"] = sha256_file(pdir/"raw"/f"poses_{key}.png")
                cur_hash = sha256_dict(hash_payload)

                fdir = self._anim_cache_dir(pdir, key)
                combo = pdir / "previews/tracks" / f"{key}-combo.png"
                cached_steps = 0
                if not force and combo.is_file():
                    try:
                        with Image.open(combo) as strip:
                            cached_steps = strip.height // strip.width
                    except OSError:
                        pass
                st_gif = pdir / "stickers_animated" / f"{st['id']:02d}_{key}.gif"
                pv_gif = gifs_dir / f"{key}.gif"

                if (
                    not force
                    and m.animated_hashes.get(key) == cur_hash
                    and pv_gif.is_file()
                    and all((pdir / "previews/tracks" / f"{key}-{kind}.png").is_file()
                            for kind in (["combo","character","pointer"] if pointer_moves(st) else ["combo","character"]))
                    and (not pointer_moves(st) or (pdir / "previews/pointer" / f"{key}.apng.png").is_file())
                    and m.gif_matches(key, st_gif)
                    and cached_steps > 0 and cached_steps % m.n_frames == 0
                    and len(list(fdir.glob("f_*.png"))) == cached_steps
                    and all((fdir / f"f_{i:02d}.png").is_file() for i in range(cached_steps))
                ):
                    frames_c = [_load_rgba(fdir / f"f_{i:02d}.png") for i in range(cached_steps)]
                    ptr0, hs0 = self._render_project_pointer(m, key, out_size=256)
                    sp0 = _load_rgba(sp_p)
                    _, hs_256 = compose_cursor_frame(ptr0, hs0, sp0, preset_letter="C", canvas_size=256, layout=st.get("layout"))
                    cached.append(key)
                else:
                    chibi_frames, anchor = self._character_loop(pdir, m, st, 256)
                    save_animated_gif(chibi_frames, st_gif, size=200, fps=m.fps, transparent=bool(m.transparent_stickers))

                    is_spin = pointer_moves(st)
                    ptr_has_anim = bool(is_spin or (m.pointer_config or {}).get("pointer_motion") not in (None, "", "none"))
                    pointer_loop = []
                    frames_c = []
                    hs_256 = (16.0, 16.0)
                    fdir.mkdir(parents=True, exist_ok=True)
                    # Remove stale cached frames from earlier runs with larger n_frames!
                    for old_fr in fdir.glob("f_*.png"):
                        old_fr.unlink(missing_ok=True)
                    for i, ch_fr in enumerate(chibi_frames):
                        ang = (15.0 + (i % m.n_frames) * (360.0 / m.n_frames)) % 360.0 if ptr_has_anim else 15.0
                        if i == 0 or ptr_has_anim:
                            ptr_im, ptr_hs = self._render_project_pointer(m, key, spinner_angle_deg=ang, out_size=256, animated_frame=ptr_has_anim)
                        if is_spin:
                            pointer_loop.append(compose_pointer_only_frame(ptr_im, ptr_hs, key)[0])
                        comp, hs_256 = compose_cursor_frame(ptr_im, ptr_hs, ch_fr, preset_letter="C", canvas_size=256, anchor_box=anchor, layout=st.get("layout"))
                        comp.save(fdir / f"f_{i:02d}.png", "PNG", compress_level=2)
                        frames_c.append(comp)

                    from cursor_studio.services.gallery import save_track
                    save_track(pdir,key,"combo",frames_c)
                    save_track(pdir,key,"character",chibi_frames)
                    if pointer_loop:
                        save_track(pdir,key,"pointer",pointer_loop)
                        self._preview_pointer(pdir, m, st, ptr_im, ptr_hs, pointer_loop)
                    save_animated_gif(frames_c, pv_gif, size=180, fps=m.fps, transparent=True)
                    m.animated_hashes[key] = cur_hash
                    m.animated_gif_hashes[key] = sha256_file(st_gif)
                    rendered.append(key)

                anim_c_map[key] = frames_c
                hotspots_64[key] = (max(0, min(63, int(round(hs_256[0] * 64 / 256)))), max(0, min(63, int(round(hs_256[1] * 64 / 256)))))

            grid_gif = pdir / "previews" / "animated_preview.gif"
            if rendered or force or not grid_gif.is_file() or "animated" in m.stale_artifacts:
                render_animated_grid_gif(
                    anim_c_map,
                    m.states,
                    m.display_title,
                    grid_gif,
                    fps=m.fps,
                    qa_frame_dir=pdir / "previews",
                )

            write_interactive_preview_html(pdir / "preview.html", m.display_title, m.states, hotspots_64, has_animated=True, accent=m.palette.get("accent"), n_frames=max(map(len, anim_c_map.values())), fps=m.fps)

            arev = m.compute_animated_revision(pdir)
            m.artifact_versions["animated_built"] = arev
            m.stale_artifacts.pop("animated", None)

            # If any existing animated cursor package no longer matches the rebuilt revision, mark it stale!
            if any(
                isinstance(meta, dict) and meta.get("mode") == "animated" and meta.get("revision") != arev
                for meta in m.package_artifact_revisions.values()
            ):
                m.stale_artifacts["package_animated"] = "animated previews rebuilt (repackage required)"

            if m.stage == "static_approved":
                m.transition_to("animated_ready", project_dir=pdir, detail=f"rendered={len(rendered)} cached={len(cached)}")
            elif m.stage == "animated_ready":
                if not m.is_gate_valid("animated_approved", pdir):
                    m.gate_approvals.pop("animated_approved", None)
                    m.gate_versions.pop("animated_approved", None)
                m.record_event("build_animated", f"rendered={len(rendered)} cached={len(cached)}")
            elif m.stage in ("animated_approved", "packaged", "applied"):
                if m.stage == "packaged" and not m.gate_approvals.get("animated_approved"):
                    # Static-only packaged project entering animation for the first time
                    m.transition_to("animated_ready", project_dir=pdir, detail=f"rendered={len(rendered)} cached={len(cached)}")
                elif bool(rendered) or not m.is_gate_valid("animated_approved", pdir):
                    # Cross-version upgrade or rebuilt animation: cleanly roll back to animated_ready so Gate 4 can be re-approved!
                    m.rollback_to("animated_ready", reason=f"animation updated (rendered={len(rendered)}) — Gate 4 review required")
                else:
                    m.record_event("build_animated", f"rendered=0 cached={len(cached)}")
            else:
                m.record_event("build_animated", f"rendered={len(rendered)} cached={len(cached)}")
            m.save(pdir)
            if progress_cb:
                progress_cb(total, total, "Animation build complete")
            return {
                "stage": m.stage,
                "rendered_states": rendered,
                "cached_states": cached,
                "animated_revision": arev,
                "transparent_stickers": bool(m.transparent_stickers),
                "animated_preview": grid_gif.relative_to(pdir).as_posix(),
                "preview_html": "preview.html",
            }

    # ------------------------------------------------------------------
    # Stage 4: Incremental Dual-Platform Packaging (P0-2 strict gate + P0-4 freshness!)
    # ------------------------------------------------------------------
    def _state_package_fingerprint(self, pdir: Path, m: ProjectManifest, st: Dict[str, Any], mode: str, preset: str) -> str:
        key = str(st["key"])
        sp_p = self._sticker_path(pdir, st)
        b_p = pdir / "raw" / f"bframe_{key}.png"
        blink_p = pdir / "raw" / f"blink_{key}.png"
        payload: Dict[str, Any] = {
            "sprite": sha256_file(sp_p),
            "bframe": sha256_file(b_p) if b_p.is_file() else "",
            **pointer_revision(key, m.pointer_style, st.get("layout"), m.pointer_config),
            "mode": mode,
            "preset": preset,
            "style": m.pointer_style,
            "motif": m.motif,
            "palette": m.palette,
            "motion": st.get("motion_preset") if mode == "animated" else "static",
            "particle": st.get("particle") if mode == "animated" else "none",
            "blink": st.get("blink") if mode == "animated" else False,
            "eye_override": m.eye_overrides.get(key) if mode == "animated" else None,
            "fps": m.fps,
            "n_frames": m.n_frames,
        }
        if mode == "animated" and m.uses_blink_file(key) and blink_p.is_file():
            payload["blink_sprite"] = sha256_file(blink_p)
        if mode == "animated":
            if st.get("motion_mode") == "poses":
                payload["poses"] = sha256_file(pdir/"raw"/f"poses_{key}.png")
            payload["animation_engine"] = ANIMATION_ENGINE_VERSION
            payload["settings"] = render_settings(st)
            payload["animated_pointer"] = bool(st.get("animated_pointer"))
        return sha256_dict(payload)

    def package_project(
        self,
        project_name: str,
        presets: Optional[Sequence[str]] = None,
        platforms: Optional[Sequence[str]] = None,
        mode: str = "animated",
        include_pointer_only: bool = False,
        force: bool = False,
        progress_cb: ProgressCb = None,
        cancel_event: Optional[threading.Event] = None,
    ) -> Dict[str, Any]:
        mode_norm = mode.lower()
        if mode_norm not in ("animated", "static"):
            raise ValueError(f"Unsupported package mode: {mode}")

        with self._project_lock(project_name):
            pdir = self.project_dir(project_name)
            m = ProjectManifest.load(pdir)

            # P0-2: Authorize strictly by actual gate_approvals + live artifact revision, NEVER by stage_index!
            required_gate = "animated_approved" if mode_norm == "animated" else "static_approved"
            self._require_valid_gate(m, pdir, required_gate, f"package_project(mode={mode_norm})")

            mode_rev = m.compute_animated_revision(pdir) if mode_norm == "animated" else m.compute_static_revision(pdir)
            ptr_rev = m.compute_pointer_only_revision()

            req_presets = list(dict.fromkeys(p.upper() for p in (presets or m.default_presets)))
            req_platforms = [p.lower() for p in (platforms or m.platforms)]
            if not req_presets or not set(req_presets) <= {"A", "B", "C", "D", "E"}:
                raise ValueError("Choose at least one preset from A to E.")
            if not req_platforms or not set(req_platforms) <= {"windows", "macos"}:
                raise ValueError("Choose windows and/or macos.")
            mode_tag = "Animated" if mode_norm == "animated" else "Static"
            need_mac = "macos" in req_platforms
            need_win = "windows" in req_platforms

            chibi_256_cache: Dict[str, List[Image.Image]] = {}
            chibi_320_cache: Dict[str, List[Image.Image]] = {}
            anchors = {}

            def get_chibi_frames(st: Dict[str, Any], sz: int) -> List[Image.Image]:
                key = str(st["key"])
                cache = chibi_256_cache if sz == 256 else chibi_320_cache
                if key not in cache:
                    if mode_norm == "animated":
                        cache[key], anchors[key, sz] = self._character_loop(pdir, m, st, sz)
                    else:
                        sp_im = _load_rgba(self._sticker_path(pdir, st))
                        cache[key] = [sp_im.resize((sz, sz), Image.Resampling.LANCZOS)]
                return cache[key]

            total_units = (len(req_presets) * len(m.states) if need_win else 0) + (len(m.states) if (need_win and include_pointer_only) else 0) + (len(req_presets) if need_mac else 0)
            done_units = 0
            packaged_items: List[str] = []
            cached_items: List[str] = []
            refreshed_bundles: List[str] = []
            win_exports: List[Dict[str, Any]] = []
            mac_exports: List[Dict[str, Any]] = []

            def _zip_entry_matches(zip_path: Path, arcname: str, expected_bytes: bytes) -> bool:
                if not zip_path.is_file():
                    return False
                try:
                    with zipfile.ZipFile(zip_path, "r") as zf:
                        return zf.read(arcname) == expected_bytes
                except (OSError, KeyError, zipfile.BadZipFile):
                    return False

            if need_win:
                win_root = pdir / "dist" / "windows"
                win_root.mkdir(parents=True, exist_ok=True)

                for letter in req_presets:
                    _check_cancel(cancel_event)
                    folder_slug = f"{m.ascii_name}_{mode_tag}_{letter}"
                    scheme_name = f"{m.ascii_name} {mode_tag} {letter}"
                    preset_dir = win_root / folder_slug
                    preset_dir.mkdir(parents=True, exist_ok=True)

                    states_to_build: List[Tuple[Dict[str, Any], str, str]] = []
                    for st in m.states:
                        key = str(st["key"])
                        cache_k = f"win:{mode_norm}:{letter}:{key}"
                        fp = self._state_package_fingerprint(pdir, m, st, mode_norm, letter)
                        ani_p = preset_dir / str(st["file"])
                        if not force and m.package_hashes.get(cache_k) == fp and m.output_matches(pdir, ani_p):
                            cached_items.append(cache_k)
                            done_units += 1
                        else:
                            get_chibi_frames(st, 256)
                            states_to_build.append((st, cache_k, fp))

                    if states_to_build:
                        def _encode_one(item):
                            st_i, ck, fp_i = item
                            key_i = str(st_i["key"])
                            is_spin = pointer_moves(st_i)
                            ptr_has_anim = bool(is_spin or (mode_norm == "animated" and (m.pointer_config or {}).get("pointer_motion") not in (None, "", "none")))
                            ch_list = chibi_256_cache[key_i]
                            n_out = len(ch_list) if mode_norm == "animated" else (m.n_frames if is_spin else 1)
                            frames_256: List[Image.Image] = []
                            hs_256 = (16.0, 16.0)
                            for i in range(n_out):
                                ang = (15.0 + (i % m.n_frames) * (360.0 / m.n_frames)) % 360.0 if ptr_has_anim else 15.0
                                if i == 0 or ptr_has_anim:
                                    ptr_im, ptr_hs = self._render_project_pointer(m, key_i, spinner_angle_deg=ang, out_size=256, animated_frame=ptr_has_anim)
                                comp, hs_256 = compose_cursor_frame(ptr_im, ptr_hs, ch_list[i % len(ch_list)], preset_letter=letter, canvas_size=256, anchor_box=anchors.get((key_i, 256)), layout=st_i.get("layout"))
                                frames_256.append(comp)
                            return str(st_i["file"]), encode_ani_from_frames(frames_256, hs_256, fps=m.fps), ck, fp_i

                        with ThreadPoolExecutor(max_workers=6) as pool:
                            for fname, ani_bytes, ck, fp_i in pool.map(_encode_one, states_to_build):
                                _check_cancel(cancel_event)
                                _atomic_write_bytes(preset_dir / fname, ani_bytes)
                                m.record_output(pdir, preset_dir / fname)
                                m.package_hashes[ck] = fp_i
                                packaged_items.append(ck)
                                done_units += 1
                                if progress_cb:
                                    progress_cb(done_units, max(1, total_units), f"Windows {letter}: {fname}")

                    inf_p = preset_dir / "Install.inf"
                    zip_p = win_root / f"{folder_slug}.zip"
                    expected_inf_bytes = build_install_inf(
                        m.ascii_name, scheme_name, folder_slug, m.states
                    ).replace("\n", "\r\n").encode("utf-8")
                    inf_up_to_date = (
                        inf_p.is_file()
                        and inf_p.read_bytes() == expected_inf_bytes
                        and m.output_matches(pdir, inf_p)
                    )
                    zip_up_to_date = (
                        m.output_matches(pdir, zip_p)
                        and _zip_entry_matches(zip_p, f"{folder_slug}/Install.inf", expected_inf_bytes)
                    )
                    if states_to_build or force or not inf_up_to_date or not zip_up_to_date:
                        _atomic_write_bytes(inf_p, expected_inf_bytes)
                        bundle_preset_zip(preset_dir, zip_p)
                        m.record_output(pdir, inf_p)
                        m.record_output(pdir, zip_p)
                        refreshed_bundles.append(folder_slug)

                    m.package_artifact_revisions[folder_slug] = {"mode": mode_norm, "revision": mode_rev}
                    win_exports.append({
                        "preset": letter,
                        "folder": preset_dir.relative_to(pdir).as_posix(),
                        "zip": zip_p.relative_to(pdir).as_posix(),
                    })

                if include_pointer_only:
                    ptr_slug = f"{m.ascii_name}_PointerOnly"
                    ptr_dir = win_root / ptr_slug
                    ptr_dir.mkdir(parents=True, exist_ok=True)
                    ptr_dirty = False
                    for st in m.states:
                        _check_cancel(cancel_event)
                        key = str(st["key"])
                        ck = f"win:ptr_only:{key}"
                        fp = sha256_dict({"version": POINTER_VERSION, "style": m.pointer_style, "motif": m.motif, "pointer_config": m.pointer_config, "palette": m.palette, "fps": m.fps, "n_frames": m.n_frames, "key": key})
                        ani_p = ptr_dir / str(st["file"])
                        if not force and m.package_hashes.get(ck) == fp and m.output_matches(pdir, ani_p):
                            cached_items.append(ck)
                        else:
                            is_spin = pointer_moves(st)
                            ptr_has_anim = bool(is_spin or (m.pointer_config or {}).get("pointer_motion") not in (None, "", "none"))
                            n_out = m.n_frames if ptr_has_anim else 1
                            frames_256 = []
                            hs_256 = (16.0, 16.0)
                            for i in range(n_out):
                                ang = (15.0 + (i % m.n_frames) * (360.0 / m.n_frames)) % 360.0 if ptr_has_anim else 15.0
                                if i == 0 or ptr_has_anim:
                                    ptr_im, ptr_hs = self._render_project_pointer(m, key, spinner_angle_deg=ang, out_size=256, animated_frame=ptr_has_anim)
                                comp, hs_256 = compose_pointer_only_frame(ptr_im, ptr_hs, key, canvas_size=256)
                                frames_256.append(comp)
                            _atomic_write_bytes(ani_p, encode_ani_from_frames(frames_256, hs_256, fps=m.fps))
                            m.record_output(pdir, ani_p)
                            m.package_hashes[ck] = fp
                            packaged_items.append(ck)
                            ptr_dirty = True
                        done_units += 1
                        if progress_cb:
                            progress_cb(done_units, max(1, total_units), f"PointerOnly: {st['file']}")

                    ptr_inf, ptr_zip = ptr_dir / "Install.inf", win_root / f"{ptr_slug}.zip"
                    expected_ptr_inf_bytes = build_install_inf(
                        m.ascii_name, f"{m.ascii_name} PointerOnly", ptr_slug, m.states
                    ).replace("\n", "\r\n").encode("utf-8")
                    ptr_inf_up_to_date = (
                        ptr_inf.is_file()
                        and ptr_inf.read_bytes() == expected_ptr_inf_bytes
                        and m.output_matches(pdir, ptr_inf)
                    )
                    ptr_zip_up_to_date = (
                        m.output_matches(pdir, ptr_zip)
                        and _zip_entry_matches(ptr_zip, f"{ptr_slug}/Install.inf", expected_ptr_inf_bytes)
                    )
                    if ptr_dirty or force or not ptr_inf_up_to_date or not ptr_zip_up_to_date:
                        _atomic_write_bytes(ptr_inf, expected_ptr_inf_bytes)
                        bundle_preset_zip(ptr_dir, ptr_zip)
                        m.record_output(pdir, ptr_inf)
                        m.record_output(pdir, ptr_zip)
                        refreshed_bundles.append(ptr_slug)
                    m.package_artifact_revisions[ptr_slug] = {"mode": "pointer_only", "revision": ptr_rev}

                # Include all currently valid, up-to-date presets for this mode so partial single-preset
                # repackaging never drops sibling presets, and emit mode-dedicated scripts so Static &
                # Animated installers never overwrite each other.
                installer_presets: List[str] = []
                for cand in ("A", "B", "C", "D", "E"):
                    if cand in req_presets:
                        installer_presets.append(cand)
                        continue
                    c_slug = f"{m.ascii_name}_{mode_tag}_{cand}"
                    c_meta = m.package_artifact_revisions.get(c_slug)
                    c_dir = win_root / c_slug
                    if (
                        isinstance(c_meta, dict)
                        and c_meta.get("mode") == mode_norm
                        and c_meta.get("revision") == mode_rev
                        and c_dir.is_dir()
                        and all(m.output_matches(pdir, c_dir / str(st["file"])) for st in m.states)
                    ):
                        installer_presets.append(cand)

                mode_installers = write_portable_windows_installer(
                    win_root,
                    m.display_title,
                    m.ascii_name,
                    installer_presets,
                    mode_tag,
                    m.states,
                    script_stem=f"install_cursors_{mode_norm}",
                )
                default_installers = write_portable_windows_installer(
                    win_root,
                    m.display_title,
                    m.ascii_name,
                    installer_presets,
                    mode_tag,
                    m.states,
                    script_stem="install_cursors",
                )
                for installer in (*mode_installers, *default_installers):
                    m.record_output(pdir, installer)

            if need_mac:
                mac_root = pdir / "dist" / "macos"
                mac_root.mkdir(parents=True, exist_ok=True)
                for letter in req_presets:
                    _check_cancel(cancel_event)
                    mac_ck = f"mac:{mode_norm}:{letter}"
                    mac_fp = sha256_dict({
                        st["key"]: self._state_package_fingerprint(pdir, m, st, mode_norm, letter)
                        for st in m.states if st.get("mac_ids")
                    })
                    cape_path = mac_root / f"{m.ascii_name}_{mode_tag}_{letter}.cape"
                    if not force and m.package_hashes.get(mac_ck) == mac_fp and m.output_matches(pdir, cape_path):
                        cached_items.append(mac_ck)
                    else:
                        rendered_320: Dict[str, Tuple[List[Image.Image], Tuple[float, float]]] = {}
                        for st in m.states:
                            if not st.get("mac_ids"):
                                continue
                            key = str(st["key"])
                            is_spin = pointer_moves(st)
                            ptr_has_anim = bool(is_spin or (mode_norm == "animated" and (m.pointer_config or {}).get("pointer_motion") not in (None, "", "none")))
                            ch_list = get_chibi_frames(st, 320)
                            n_out = len(ch_list) if mode_norm == "animated" else (m.n_frames if is_spin else 1)
                            frames_320 = []
                            hs_320 = (20.0, 20.0)
                            for i in range(n_out):
                                ang = (15.0 + (i % m.n_frames) * (360.0 / m.n_frames)) % 360.0 if ptr_has_anim else 15.0
                                if i == 0 or ptr_has_anim:
                                    ptr_im, ptr_hs = self._render_project_pointer(m, key, spinner_angle_deg=ang, out_size=256, animated_frame=ptr_has_anim)
                                comp, hs_320 = compose_cursor_frame(ptr_im, ptr_hs, ch_list[i % len(ch_list)], preset_letter=letter, canvas_size=320, anchor_box=anchors.get((key, 320)), layout=st.get("layout"))
                                frames_320.append(comp)
                            rendered_320[key] = (frames_320, hs_320)

                        cape_name = f"{m.ascii_name} {mode_tag} {letter}"
                        cape_id = f"local.{m.ascii_name}.{mode_tag}.{letter}"
                        export_macos_cape(cape_path, cape_name, cape_id, m.states, rendered_320, fps=m.fps)
                        m.record_output(pdir, cape_path)
                        m.package_hashes[mac_ck] = mac_fp
                        packaged_items.append(mac_ck)

                    m.package_artifact_revisions[cape_path.name] = {"mode": mode_norm, "revision": mode_rev}
                    done_units += 1
                    if progress_cb:
                        progress_cb(done_units, max(1, total_units), f"macOS .cape {letter}")
                    mac_exports.append({"preset": letter, "cape": cape_path.relative_to(pdir).as_posix(), "bytes": cape_path.stat().st_size})

            m.artifact_versions[f"packaged_{mode_norm}"] = mode_rev
            m.stale_artifacts.pop(f"package_{mode_norm}", None)

            if m.stage in ("static_approved", "animated_approved"):
                m.transition_to("packaged", project_dir=pdir, detail=f"mode={mode_tag} presets={req_presets} platforms={req_platforms}")
            else:
                m.record_event("repackage", f"mode={mode_tag} packaged={len(packaged_items)} cached={len(cached_items)}")
            m.save(pdir)
            return {
                "stage": m.stage,
                "mode": mode_tag,
                "package_revision": mode_rev,
                "packaged_count": len(packaged_items),
                "cached_count": len(cached_items),
                "packaged_items": packaged_items,
                "cached_items": cached_items,
                "refreshed_bundles": refreshed_bundles,
                "windows": win_exports,
                "macos": mac_exports,
            }

    def verify_project(self, project_name: str) -> Dict[str, Any]:
        with self._project_lock(project_name):
            return verify_project_exports(self.project_dir(project_name))

    # ------------------------------------------------------------------
    # Windows Apply / Restore / Experimental SoftCursor (Strict Confirmation & Freshness!)
    # ------------------------------------------------------------------
    def apply_project(
        self,
        project_name: str,
        preset: str = "C",
        mode: str = "animated",
        confirm_system: Any = False,
    ) -> Dict[str, Any]:
        require_strict_bool_true(confirm_system, "confirm_system", PermissionError)
        mode_norm = mode.lower()
        if mode_norm not in ("animated", "static"):
            raise ValueError(f"Unsupported apply mode: {mode}")

        with self._project_lock(project_name):
            pdir = self.project_dir(project_name)
            m = ProjectManifest.load(pdir)

            required_gate = "animated_approved" if mode_norm == "animated" else "static_approved"
            self._require_valid_gate(m, pdir, required_gate, f"apply_project(mode={mode_norm})")

            mode_tag = "Animated" if mode_norm == "animated" else "Static"
            letter = preset.upper()
            folder_slug = f"{m.ascii_name}_{mode_tag}_{letter}"
            src_folder = pdir / "dist" / "windows" / folder_slug
            if not src_folder.is_dir():
                raise FileNotFoundError(f"Packaged Windows preset not found: {src_folder}. Run package first.")

            # P0-4: Refuse to install a stale package!
            live_rev = m.compute_animated_revision(pdir) if mode_norm == "animated" else m.compute_static_revision(pdir)
            pkg_meta = m.package_artifact_revisions.get(folder_slug)
            if f"package_{mode_norm}" in m.stale_artifacts or not pkg_meta or pkg_meta.get("revision") != live_rev:
                reason = m.stale_artifacts.get(f"package_{mode_norm}", "package does not match current project revision")
                raise StageTransitionError(
                    f"Refusing to install stale cursor package '{folder_slug}' ({reason}). Rebuild and repackage first."
                )

            if any(not m.output_matches(pdir, src_folder / st["file"]) for st in m.states):
                raise StageTransitionError("Missing or changed package files. Repackage before applying.")

            res = apply_windows_cursor_folder(
                source_folder=src_folder,
                scheme_name=f"{m.ascii_name} {mode_tag} {letter}",
                install_subdir=folder_slug,
                states=m.states,
                confirm_system=confirm_system,
            )
            if not isinstance(res, dict) or res.get("applied") is not True or not (res.get("post_verify") or {}).get("ok"):
                raise RuntimeError(f"Windows cursor apply did not complete with verified read-back: {res}")
            m.last_applied = {
                "preset": letter,
                "mode": mode_norm,
                "folder": folder_slug,
                "scheme_name": f"{m.ascii_name} {mode_tag} {letter}",
                "applied_at": utc_now_iso(),
            }
            if m.stage == "packaged":
                m.transition_to("applied", project_dir=pdir, detail=folder_slug, confirmed=True)
            else:
                m.record_event("reapply", folder_slug)
            m.save(pdir)
            return res

    def restore_system_cursors(self, confirm_system: Any = False) -> Dict[str, Any]:
        return restore_windows_cursors(confirm_system=confirm_system)

    def system_status(self) -> Dict[str, Any]:
        return inspect_windows_cursor_status()

    def softcursor(self, action: str, confirm_system: Any = False) -> Dict[str, Any]:
        if action == "status":
            return get_softcursor_status()
        return set_softcursor_mode(action=action, confirm_system=confirm_system)

    # ------------------------------------------------------------------
    # Single-Image Quick Mode & Offline Demo (P0-1: Default overwrite=False!)
    # ------------------------------------------------------------------
    def run_quick_single_image(
        self,
        image_path: Path,
        project_name: str,
        display_title: Optional[str] = None,
        pointer_style: str = "chibi_bold",
        motif: str = "star",
        presets: Sequence[str] = ("C",),
        platforms: Sequence[str] = ("windows", "macos"),
        animated: bool = True,
        include_pointer_only: bool = True,
        overwrite: Any = False,
        progress_cb: ProgressCb = None,
        cancel_event: Optional[threading.Event] = None,
        portrait_eyes=None,
    ) -> Dict[str, Any]:
        """Start an offline project. No human decision is inferred from creation."""
        if portrait_eyes is not None:
            from cursor_studio.core.portrait import validate_pair
            portrait_eyes = validate_pair(portrait_eyes, (512,512))
            validate_image_file(Path(image_path))
            with Image.open(image_path) as im:
                if im.size != (512,512) or im.mode != "RGBA":
                    raise ValueError("Expected the prepared transparent portrait.")
        with self._project_lock(project_name):
            _check_cancel(cancel_event)
            if progress_cb:
                progress_cb(0, 1, "Extracting palette and preparing design plan")
            self.init_project(
                project_name, image_path, display_title=display_title or project_name,
                pointer_style=pointer_style, motif=motif, provider="manual",
                character_notes="Single-image offline quick synthesis mode", overwrite=overwrite,
            )
            pdir = self.project_dir(project_name)
            m = ProjectManifest.load(pdir)
            m.portrait_eyes = portrait_eyes or []
            m.quick_options = {
                "presets": list(presets), "platforms": list(platforms),
                "mode": "animated" if animated else "static",
                "include_pointer_only": include_pointer_only,
            }
            m.save(pdir)
            return {
                "project_name": m.project_name, "stage": m.stage,
                "review": "design_plan.md", "awaiting_approval": "planned",
            }

    def _preview_offline_pilot(self, project_name: str, sprites: Dict[str, Image.Image]) -> Dict[str, Any]:
        pilot = Image.new("RGBA", (1120, 560))
        pilot.alpha_composite(sprites["Normal"], (20, 24))
        pilot.alpha_composite(sprites["Busy"], (580, 24))
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "pilot.png"
            pilot.save(src)
            return self.import_pilot_sheet(project_name, src, offline_preview=True)

    def advance_quick(
        self, project_name: str, progress_cb: ProgressCb = None,
        cancel_event: Optional[threading.Event] = None,
    ) -> Dict[str, Any]:
        """Perform one offline step following an explicit approval. Never approve a gate."""
        with self._project_lock(project_name):
            pdir = self.project_dir(project_name)
            m = ProjectManifest.load(pdir)
            if not m.quick_options or m.stage not in HUMAN_GATE_STAGES:
                raise StageTransitionError("Quick mode needs an approved stage. Review the current preview first.")
            self._require_valid_gate(m, pdir, m.stage, "quick-next")
            _check_cancel(cancel_event)
            out = {"project_name": m.project_name}
            if m.stage in ("planned", "pilot_approved"):
                missing = [s for s in m.states if not self._sticker_path(pdir, s).is_file()]
                if (m.stage == "planned" and m.style_anchor == "pilot/style_anchor.png"
                        and (pdir / m.style_anchor).is_file()):
                    with tempfile.TemporaryDirectory() as tmp:
                        copy = Path(tmp) / "pilot.png"
                        shutil.copyfile(pdir / m.style_anchor, copy)
                        result = self.import_pilot_sheet(project_name, copy, offline_preview=True)
                    return {**out, **result, "awaiting_approval": "pilot_approved"}
                if m.stage == "planned" or missing:
                    outline = hex_to_rgba(str(m.palette.get("outline", "#1D2038")))[:3]
                    mapped = {}
                    if m.portrait_eyes:
                        base = _load_rgba(pdir / m.source_image)
                        variants = synthesize_17_quick_variants(
                            base, m.states, m.palette, portrait_eyes=m.portrait_eyes, mapped_eyes=mapped)
                    else:
                        base = extract_single_sprite(pdir / m.source_image, target_size=512, outline_rgb=outline)
                        variants = synthesize_17_quick_variants(base, m.states, m.palette)
                    _check_cancel(cancel_event)
                    if m.stage == "planned":
                        result = self._preview_offline_pilot(project_name, variants)
                        return {**out, **result, "awaiting_approval": "pilot_approved"}
                    # Preserve completed states and manual repairs on resume.
                    for st in missing:
                        variants[st["key"]].save(self._sticker_path(pdir, st), "PNG")
                        if st["key"] in mapped:
                            m.eye_overrides.setdefault(st["key"], mapped[st["key"]])
                    if mapped:
                        m.save(pdir)
                result = self.build_static(project_name, progress_cb=progress_cb, cancel_event=cancel_event)
                return {**out, **result, "awaiting_approval": "static_approved"}

            if m.stage == "static_approved" and m.quick_options["mode"] == "animated":
                result = self.build_animated(project_name, progress_cb=progress_cb, cancel_event=cancel_event)
                return {**out, **result, "awaiting_approval": "animated_approved"}

            pkg = self.package_project(
                project_name, **m.quick_options, progress_cb=progress_cb, cancel_event=cancel_event,
            )
            return {**out, "stage": pkg["stage"], "package": pkg, "verification": self.verify_project(project_name)}


    def run_offline_demo(
        self,
        project_name: str = "demo_starfox",
        presets: Sequence[str] = ("C",),
        platforms: Sequence[str] = ("windows", "macos"),
        include_pointer_only: bool = True,
        overwrite: Any = False,
        progress_cb: ProgressCb = None,
        cancel_event: Optional[threading.Event] = None,
        mascot: str = "demo_mascot",
    ) -> Dict[str, Any]:
        demo_catalog = {
            "demo_mascot": ("mascot_ref.png", "Sunny Fox Offline Demo", "chibi_bold", "star"),
            "demo_robo": ("robo_ref.png", "PixelBot Offline Demo", "tech_sharp", "diamond"),
            "demo_ink": ("ink_ref.png", "Ink Finch Offline Demo", "ink_brush", "petal"),
            "demo_pixel": ("pixel_ref.png", "Bit Bunny Offline Demo", "neon_cyber", "diamond"),
            "demo_sprite": ("sprite_ref.png", "Misty Leaf Offline Demo", "flat_clean", "petal"),
        }
        chosen = mascot if mascot in demo_catalog else "demo_mascot"
        fname, title, style, motif = demo_catalog[chosen]
        mascot_p = get_examples_dir() / chosen / fname
        if not mascot_p.is_file():
            mascot_p = get_examples_dir() / "demo_mascot" / "mascot_ref.png"
        if not mascot_p.is_file():
            mascot_p = self.projects_root / "_demo_mascot_ref.png"
            generate_demo_mascot_image(mascot_p, size=512)
        return self.run_quick_single_image(
            image_path=mascot_p,
            project_name=project_name,
            display_title=title,
            pointer_style=style,
            motif=motif,
            presets=presets,
            platforms=platforms,
            animated=True,
            include_pointer_only=include_pointer_only,
            overwrite=overwrite,
            progress_cb=progress_cb,
            cancel_event=cancel_event,
        )
