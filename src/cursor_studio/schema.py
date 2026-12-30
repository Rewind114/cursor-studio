"""
Strict 5-stage project state machine with:
- Artifact-versioned human gate approvals (`gate_approvals` + `gate_versions` + `artifact_versions`)
- Explicit downstream staleness tracking (`stale_artifacts` + `package_artifact_revisions`)
- Atomic `project.json` writes (`tmp + fsync + os.replace`) with `.bak` auto-recovery
- Collision-free Unicode/Chinese ASCII slugs
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import threading
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

from cursor_studio.config import require_strict_bool_true
from cursor_studio.core.live2d_animator import ANIMATION_ENGINE_VERSION
from cursor_studio.core.motion import render_settings
from cursor_studio.core.pointer_engine import POINTER_VERSION
from cursor_studio.paths import get_presets_dir

STAGES = [
    "init",
    "planned",
    "pilot_ready",
    "pilot_approved",
    "static_ready",
    "static_approved",
    "animated_ready",
    "animated_approved",
    "packaged",
    "applied",
]

ALLOWED_TRANSITIONS: Dict[str, Set[str]] = {
    "init":              {"planned"},
    "planned":           {"pilot_ready"},
    "pilot_ready":       {"pilot_approved"},
    "pilot_approved":    {"static_ready"},
    "static_ready":      {"static_approved"},
    "static_approved":   {"animated_ready", "packaged"},
    "animated_ready":    {"animated_approved"},
    "animated_approved": {"packaged"},
    "packaged":          {"applied", "animated_ready"},
    "applied":           set(),
}

# Stages that represent explicit human confirmation gates
HUMAN_GATE_STAGES: Set[str] = {
    "planned",
    "pilot_approved",
    "static_approved",
    "animated_approved",
}


class StageTransitionError(ValueError):
    """Raised when a stage transition violates state-machine rules, user confirmation, staleness, or missing artifacts."""


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def slugify_name(name: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_\-\u4e00-\u9fff]+", "_", name.strip()).strip("_")
    return cleaned or "cursor_project"


def ascii_slug(name: str) -> str:
    """
    Generate a pure-ASCII, Windows/macOS-safe, deterministic, collision-free identifier.
    - Pure ASCII names (e.g. 'demo_starfox') stay readable as-is.
    - Non-ASCII / Unicode names (e.g. '黍', '龙', '明日方舟_黍') include an 8-char SHA-256
      hash suffix of the original normalized name so distinct Chinese projects NEVER collide.
    """
    raw = name.strip()
    ascii_part = re.sub(r"[^a-zA-Z0-9_\-]+", "_", raw).strip("_")
    is_pure_ascii = bool(raw) and all(ord(c) < 128 for c in raw) and bool(ascii_part)
    if is_pure_ascii:
        return ascii_part[:48]
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:8]
    prefix = (ascii_part[:24] if ascii_part else "proj")
    return f"{prefix}_{digest}"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_dict(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def load_default_states() -> List[Dict[str, Any]]:
    data = json.loads((get_presets_dir() / "default_17_states.json").read_text(encoding="utf-8"))
    return data["states"]


def load_pointer_styles() -> Dict[str, Any]:
    return json.loads((get_presets_dir() / "pointer_styles.json").read_text(encoding="utf-8"))


def _atomic_write_bytes(target: Path, data: bytes) -> None:
    """Write bytes atomically using a unique same-directory temp file + flush + fsync + os.replace."""
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.parent / f".{target.name}.tmp.{os.getpid()}.{threading.get_ident()}"
    try:
        with open(tmp, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, target)
    except Exception:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise


@dataclass
class PaletteConfig:
    outline: str = "#1D2038"
    fill: str = "#FAF2D6"
    accent: str = "#E0B24C"
    accent_dark: str = "#C48E2E"
    highlight: str = "#FFFBF0"
    chroma_bg: str = "#FF00FF"
    eye_hint_rgb: Optional[List[int]] = None


@dataclass
class ProjectManifest:
    schema_version: str = "1.2"
    project_name: str = ""
    ascii_name: str = ""
    display_title: str = ""
    stage: str = "init"
    provider: str = "manual"
    source_image: str = ""  # relative POSIX path inside project dir
    pointer_style: str = "chibi_bold"
    motif: str = "star"
    pointer_config: Dict[str, Any] = field(default_factory=dict)
    fps: int = 12
    n_frames: int = 24
    transparent_stickers: bool = True
    default_presets: List[str] = field(default_factory=lambda: ["C"])
    platforms: List[str] = field(default_factory=lambda: ["windows", "macos"])
    palette: Dict[str, Any] = field(default_factory=lambda: asdict(PaletteConfig()))
    character_notes: str = ""
    character_analysis: Dict[str, Any] = field(default_factory=dict)
    quick_options: Dict[str, Any] = field(default_factory=dict)
    portrait_eyes: List[List[float]] = field(default_factory=list)
    qa_reports: Dict[str, Any] = field(default_factory=dict)
    states: List[Dict[str, Any]] = field(default_factory=load_default_states)
    # Checkpoints & incremental render hashes
    pilot_sheet: str = ""
    style_anchor: str = ""
    # Empty layout keeps automatic discovery of the original sheet1..3 files.
    sheet_layout: str = ""
    raw_sheets: Dict[str, str] = field(default_factory=dict)
    raw_sheet_hashes: Dict[str, str] = field(default_factory=dict)
    static_hashes: Dict[str, str] = field(default_factory=dict)
    animated_hashes: Dict[str, str] = field(default_factory=dict)
    # Output bytes are independent of the inputs used to compute the render cache key.
    animated_gif_hashes: Dict[str, str] = field(default_factory=dict)
    package_hashes: Dict[str, str] = field(default_factory=dict)
    package_output_hashes: Dict[str, str] = field(default_factory=dict)
    eye_overrides: Dict[str, List[List[float]]] = field(default_factory=dict)
    # Artifact-versioned gates & staleness tracking (P0-2 & P0-4)
    gate_approvals: Dict[str, str] = field(default_factory=dict)
    gate_versions: Dict[str, str] = field(default_factory=dict)
    artifact_versions: Dict[str, str] = field(default_factory=dict)
    package_artifact_revisions: Dict[str, Dict[str, str]] = field(default_factory=dict)
    stale_artifacts: Dict[str, str] = field(default_factory=dict)
    last_applied: Dict[str, Any] = field(default_factory=dict)
    history: List[Dict[str, Any]] = field(default_factory=list)
    created_at: str = field(default_factory=utc_now_iso)
    updated_at: str = field(default_factory=utc_now_iso)

    def stage_index(self) -> int:
        return STAGES.index(self.stage) if self.stage in STAGES else 0

    def record_event(self, action: str, detail: str = "") -> None:
        self.updated_at = utc_now_iso()
        self.history.append({"at": self.updated_at, "stage": self.stage, "action": action, "detail": detail})

    # ------------------------------------------------------------------
    # Live Artifact Revision Fingerprints (P0-2 & P0-4)
    # ------------------------------------------------------------------
    def compute_plan_revision(self, project_dir: Path) -> str:
        # Animation settings have their own approval. Editing FPS or eye positions
        # must not require the user to repeat the illustration workflow.
        src = project_dir / self.source_image
        if not src.is_file():
            return ""
        return "design:" + sha256_dict({
            **({"portrait_eyes": self.portrait_eyes} if self.portrait_eyes else {}),
            **({"pointer_config": self.pointer_config} if self.pointer_config else {}),
            "source": sha256_file(src),
            "palette": self.palette,
            "pointer_style": self.pointer_style,
            "motif": self.motif,
            "character_notes": self.character_notes,
            "states": [(s["id"], s["key"], s.get("pose_prompt")) for s in self.states],
        })

    def _legacy_plan_revision(self, project_dir: Path) -> str:
        src_p = project_dir / self.source_image if self.source_image else None
        if not src_p or not src_p.is_file():
            return ""
        return sha256_dict({
            "source": sha256_file(src_p),
            "palette": self.palette,
            "pointer_style": self.pointer_style,
            "motif": self.motif,
            "fps": self.fps,
            "n_frames": self.n_frames,
            "transparent_stickers": bool(self.transparent_stickers),
            "states": [
                {
                    "id": st.get("id"),
                    "key": st.get("key"),
                    "pose_prompt": st.get("pose_prompt"),
                    "motion_preset": st.get("motion_preset"),
                    "particle": st.get("particle"),
                    "blink": bool(st.get("blink", False)),
                }
                for st in self.states
            ],
        })

    def uses_blink_file(self, key: str) -> bool:
        # Preserve the old six-cell blink file on disk when changing layouts,
        # and also allow explicit RC15 AI eye keyframes (`eye_kf`) on any layout.
        return (
            key != "Normal"
            or not self.sheet_layout
            or "sheet3" in self.raw_sheets
            or "all17" in self.raw_sheets
            or "eye_kf" in self.raw_sheets
        )

    def compute_pilot_revision(self, project_dir: Path) -> str:
        anc = project_dir / "pilot" / "style_anchor.png"
        prv = project_dir / "pilot" / "pilot_preview.png"
        if not anc.is_file() or not prv.is_file():
            return ""
        return sha256_dict({
            "anchor": sha256_file(anc),
            "preview": sha256_file(prv),
            "palette": self.palette,
            "pointer_style": self.pointer_style,
            "motif": self.motif,
        })

    def compute_static_revision(self, project_dir: Path) -> str:
        sticker_hashes: Dict[str, str] = {}
        for st in self.states:
            sp = project_dir / "stickers_static" / f"{st['id']:02d}_{st['key']}.png"
            if not sp.is_file():
                return ""
            sticker_hashes[str(st["key"])] = sha256_file(sp)
        return sha256_dict({
            "stickers": sticker_hashes,
            "layouts": [st.get("layout") for st in self.states],
            "pointer_version": POINTER_VERSION,
            "pointer_style": self.pointer_style,
            "motif": self.motif,
            **({"pointer_config": self.pointer_config} if self.pointer_config else {}),
            "palette": self.palette,
        })

    def compute_animated_revision(self, project_dir: Path) -> str:
        srev = self.compute_static_revision(project_dir)
        if not srev:
            return ""
        bframe_hashes: Dict[str, str] = {}
        blink_hashes: Dict[str, str] = {}
        half_blink_hashes: Dict[str, str] = {}
        seq_eye_hashes: Dict[str, List[str]] = {}
        anim_specs: Dict[str, Any] = {}
        for st in self.states:
            k = str(st["key"])
            if st.get("motion_mode") == "poses":
                strip = project_dir / "raw" / f"poses_{k}.png"
                bframe_hashes["poses_"+k] = sha256_file(strip) if strip.is_file() else ""
            bp = project_dir / "raw" / f"bframe_{k}.png"
            bframe_hashes[k] = sha256_file(bp) if bp.is_file() else ""
            blp = project_dir / "raw" / f"blink_{k}.png"
            if self.uses_blink_file(k) and blp.is_file():
                blink_hashes[k] = sha256_file(blp)
            hbp = project_dir / "raw" / f"halfblink_{k}.png"
            if hbp.is_file():
                half_blink_hashes[k] = sha256_file(hbp)
            sq_files = sorted((project_dir / "raw").glob(f"eyeseq_{k}_*.png")) if (project_dir / "raw").is_dir() else []
            if sq_files:
                seq_eye_hashes[k] = [sha256_file(sf) for sf in sq_files[:8]]
            mk_files = sorted((project_dir / "raw").glob(f"motionkf_{k}_*.png")) if (project_dir / "raw").is_dir() else []
            if mk_files:
                bframe_hashes[f"motionkf_{k}"] = sha256_dict({mf.name: sha256_file(mf) for mf in mk_files[:8]})
            anim_specs[k] = {
                **render_settings(st),
                "animated_pointer": bool(st.get("animated_pointer")),
                "eye_override": self.eye_overrides.get(k),
            }
        payload: Dict[str, Any] = {
            "static_rev": srev,
            "fps": self.fps,
            "n_frames": self.n_frames,
            "transparent_stickers": bool(self.transparent_stickers),
            "bframes": bframe_hashes,
            "anim_specs": anim_specs,
        }
        payload["animation_engine"] = ANIMATION_ENGINE_VERSION
        if blink_hashes:
            payload["blink_frames"] = blink_hashes
        if half_blink_hashes:
            payload["half_blink_frames"] = half_blink_hashes
        if seq_eye_hashes:
            payload["seq_eye_frames"] = seq_eye_hashes
        return sha256_dict(payload)

    def compute_pointer_only_revision(self) -> str:
        return sha256_dict({
            "pointer_version": POINTER_VERSION,
            "pointer_style": self.pointer_style,
            "motif": self.motif,
            **({"pointer_config": self.pointer_config} if self.pointer_config else {}),
            "palette": self.palette,
            "fps": self.fps,
            "n_frames": self.n_frames,
        })

    def output_matches(self, project_dir: Path, path: Path) -> bool:
        """Cache hits require both unchanged inputs and the last complete output."""
        expected = self.package_output_hashes.get(path.relative_to(project_dir).as_posix())
        return bool(expected and path.is_file() and path.stat().st_size and sha256_file(path) == expected)

    def record_output(self, project_dir: Path, path: Path) -> None:
        self.package_output_hashes[path.relative_to(project_dir).as_posix()] = sha256_file(path)

    def gif_matches(self, key: str, path: Path) -> bool:
        expected = self.animated_gif_hashes.get(key)
        return bool(expected and path.is_file() and sha256_file(path) == expected)

    def animation_outputs_match(self, project_dir: Path) -> bool:
        return all(
            self.gif_matches(st["key"], project_dir / "stickers_animated" / f"{st['id']:02d}_{st['key']}.gif")
            for st in self.states
        )

    def is_gate_valid(self, gate_stage: str, project_dir: Path) -> bool:
        """Return True ONLY if `gate_stage` was explicitly approved AND matches live artifact versions."""
        if not self.gate_approvals.get(gate_stage):
            return False
        if gate_stage == "planned":
            saved = self.gate_versions.get("planned", "")
            if not saved or not (project_dir / "design_plan.md").is_file():
                return False
            if saved.startswith("design:"):
                return saved == self.compute_plan_revision(project_dir)
            return saved == self._legacy_plan_revision(project_dir)
        if gate_stage == "pilot_approved":
            prev = self.compute_pilot_revision(project_dir)
            return bool(prev) and self.gate_versions.get("pilot_approved") == prev and self.is_gate_valid("planned", project_dir)
        if gate_stage == "static_approved":
            srev = self.compute_static_revision(project_dir)
            return (
                bool(srev)
                and "static" not in self.stale_artifacts
                and self.artifact_versions.get("static_built") == srev
                and self.gate_versions.get("static_approved") == srev
                and self.is_gate_valid("pilot_approved", project_dir)
            )
        if gate_stage == "animated_approved":
            arev = self.compute_animated_revision(project_dir)
            return (
                bool(arev)
                and "animated" not in self.stale_artifacts
                and self.is_gate_valid("static_approved", project_dir)
                and self.artifact_versions.get("animated_built") == arev
                and self.gate_versions.get("animated_approved") == arev
                and self.animation_outputs_match(project_dir)
            )
        return False

    def validate_prerequisites(self, target_stage: str, project_dir: Path) -> List[str]:
        """Return list of missing or stale prerequisite artifacts required before entering `target_stage`."""
        missing: List[str] = []
        if target_stage == "planned":
            if not self.source_image or not (project_dir / self.source_image).is_file():
                missing.append(f"source_image ({self.source_image or 'unset'})")
            if not (project_dir / "design_plan.md").is_file():
                missing.append("design_plan.md")
        elif target_stage in ("pilot_ready", "pilot_approved"):
            if not self.is_gate_valid("planned", project_dir):
                missing.append("valid planned gate")
            if not (project_dir / "pilot" / "style_anchor.png").is_file():
                missing.append("pilot/style_anchor.png")
            if not (project_dir / "pilot" / "pilot_preview.png").is_file():
                missing.append("pilot/pilot_preview.png")
        elif target_stage in ("static_ready", "static_approved"):
            if not self.is_gate_valid("pilot_approved", project_dir):
                missing.append("valid pilot_approved gate")
            for st in self.states:
                sp = project_dir / "stickers_static" / f"{st['id']:02d}_{st['key']}.png"
                if not sp.is_file():
                    missing.append(f"stickers_static/{sp.name}")
            if not (project_dir / "previews" / "static_grid.png").is_file():
                missing.append("previews/static_grid.png")
            if target_stage == "static_approved" and not missing:
                srev = self.compute_static_revision(project_dir)
                if "static" in self.stale_artifacts or self.artifact_versions.get("static_built") != srev:
                    reason = self.stale_artifacts.get("static", "static previews do not match current sprites/plan")
                    missing.append(f"fresh static preview rebuild required ({reason})")
        elif target_stage in ("animated_ready", "animated_approved"):
            for st in self.states:
                gp = project_dir / "stickers_animated" / f"{st['id']:02d}_{st['key']}.gif"
                if not gp.is_file():
                    missing.append(f"stickers_animated/{gp.name}")
            if not (project_dir / "previews" / "animated_preview.gif").is_file():
                missing.append("previews/animated_preview.gif")
            if target_stage == "animated_approved" and not missing:
                if not self.animation_outputs_match(project_dir):
                    missing.append("Animated GIFs changed or lack saved digests. Rebuild animation before review.")
                if not self.is_gate_valid("static_approved", project_dir):
                    missing.append("valid static_approved gate matching current static sprites")
                arev = self.compute_animated_revision(project_dir)
                if "animated" in self.stale_artifacts or self.artifact_versions.get("animated_built") != arev:
                    reason = self.stale_artifacts.get("animated", "animated previews do not match current sprites/settings")
                    missing.append(f"fresh animated preview rebuild required ({reason})")
        elif target_stage == "packaged":
            win_ok = any(
                sub.is_dir() and len(list(sub.glob("*.ani"))) == 17 and (sub / "Install.inf").is_file()
                for sub in ((project_dir / "dist" / "windows").iterdir() if (project_dir / "dist" / "windows").is_dir() else [])
            )
            mac_ok = bool(list((project_dir / "dist" / "macos").glob("*.cape"))) if (project_dir / "dist" / "macos").is_dir() else False
            if not (win_ok or mac_ok):
                missing.append("dist/windows/* (17 .ani + Install.inf) or dist/macos/*.cape")
        return missing

    def transition_to(
        self,
        target_stage: str,
        project_dir: Path,
        detail: str = "",
        confirmed: bool = False,
    ) -> None:
        """
        Strictly enforce:
        1. Valid stage name and legal forward edge in ALLOWED_TRANSITIONS
        2. Explicit user confirmation (`confirmed is True`) for human gates & OS apply
        3. All prerequisite artifacts exist on disk AND are fresh (non-stale)
        4. Bind gate approval to the exact live artifact revision hash
        """
        if target_stage not in STAGES:
            raise StageTransitionError(f"Unknown stage: '{target_stage}'")

        allowed = ALLOWED_TRANSITIONS.get(self.stage, set())
        if target_stage not in allowed:
            raise StageTransitionError(
                f"Illegal stage transition: '{self.stage}' -> '{target_stage}'. "
                f"Allowed next stage(s): {sorted(allowed) or ['none (terminal)']}"
            )

        if target_stage in HUMAN_GATE_STAGES or target_stage == "applied":
            require_strict_bool_true(confirmed, f"confirm_gate({target_stage})", StageTransitionError)

        missing = self.validate_prerequisites(target_stage, project_dir)
        if missing:
            sample = ", ".join(missing[:5]) + (f" (+{len(missing)-5} more)" if len(missing) > 5 else "")
            raise StageTransitionError(
                f"Cannot enter stage '{target_stage}' — missing or stale prerequisite(s): {sample}"
            )

        self.stage = target_stage
        if target_stage in HUMAN_GATE_STAGES:
            self.gate_approvals[target_stage] = utc_now_iso()
            if target_stage == "planned":
                self.gate_versions["planned"] = self.compute_plan_revision(project_dir)
            elif target_stage == "pilot_approved":
                self.gate_versions["pilot_approved"] = self.compute_pilot_revision(project_dir)
            elif target_stage == "static_approved":
                self.gate_versions["static_approved"] = self.compute_static_revision(project_dir)
            elif target_stage == "animated_approved":
                self.gate_versions["animated_approved"] = self.compute_animated_revision(project_dir)
        self.record_event(f"transition:{target_stage}", detail)

    def rollback_to(self, target_stage: str, reason: str = "") -> None:
        if target_stage not in STAGES:
            raise StageTransitionError(f"Unknown rollback stage: '{target_stage}'")
        if STAGES.index(target_stage) >= self.stage_index():
            raise StageTransitionError(
                f"Cannot rollback from '{self.stage}' to '{target_stage}' (target must be an earlier stage)."
            )
        prev = self.stage
        self.stage = target_stage
        t_idx = STAGES.index(target_stage)
        for gs in list(self.gate_approvals.keys()):
            if gs in STAGES and STAGES.index(gs) > t_idx:
                self.gate_approvals.pop(gs, None)
                self.gate_versions.pop(gs, None)
        self.record_event("rollback", f"{prev} -> {target_stage}" + (f" ({reason})" if reason else ""))

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ProjectManifest":
        if not isinstance(data, dict) or not data.get("project_name"):
            raise ValueError("Invalid project manifest JSON structure")
        valid = {f.name for f in cls.__dataclass_fields__.values()}
        filtered = {k: v for k, v in data.items() if k in valid}
        return cls(**filtered)

    def save(self, project_dir: Path) -> Path:
        """P1-8: Atomic write (`tmp + fsync + os.replace`) with automatic valid `.bak` snapshot."""
        self.updated_at = utc_now_iso()
        p = project_dir / "project.json"
        bak = project_dir / "project.json.bak"
        new_bytes = json.dumps(self.to_dict(), indent=2, ensure_ascii=False).encode("utf-8")

        # Preserve prior valid project.json as atomic .bak before replacing
        if p.is_file():
            try:
                old_bytes = p.read_bytes()
                parsed_old = json.loads(old_bytes.decode("utf-8"))
                if isinstance(parsed_old, dict) and parsed_old.get("project_name"):
                    _atomic_write_bytes(bak, old_bytes)
            except Exception:
                pass

        _atomic_write_bytes(p, new_bytes)
        return p

    @classmethod
    def load(cls, project_dir: Path) -> "ProjectManifest":
        """P1-8: Load `project.json` with automatic corruption recovery from `project.json.bak`."""
        p = project_dir / "project.json"
        bak = project_dir / "project.json.bak"

        primary_err: Optional[Exception] = None
        if p.is_file():
            try:
                return cls.from_dict(json.loads(p.read_text(encoding="utf-8")))
            except Exception as exc:
                primary_err = exc

        # Attempt automatic recovery from valid backup
        if bak.is_file():
            try:
                bak_bytes = bak.read_bytes()
                recovered = cls.from_dict(json.loads(bak_bytes.decode("utf-8")))
                if p.is_file():
                    quarantine = project_dir / f"project.json.corrupt.{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"
                    try:
                        shutil.copy2(p, quarantine)
                    except OSError:
                        pass
                _atomic_write_bytes(p, bak_bytes)
                recovered.record_event("recovered_manifest", f"Auto-recovered from project.json.bak after error: {primary_err or 'missing'}")
                return recovered
            except Exception as bak_exc:
                raise RuntimeError(
                    f"Project manifest at {p} failed to load ({primary_err or 'missing'}) and backup {bak} also failed ({bak_exc})."
                ) from bak_exc

        if primary_err is not None:
            raise RuntimeError(f"Corrupted project manifest at {p} and no valid project.json.bak found: {primary_err}") from primary_err
        raise FileNotFoundError(f"Project manifest not found: {p}")
