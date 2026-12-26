"""Portable path & package-data resolution helpers — works identically in dev checkout, wheel install, and PyInstaller portable builds."""

from __future__ import annotations

import os
import sys
from importlib import resources
from pathlib import Path


def is_frozen_portable() -> bool:
    """Return True when running inside a frozen standalone portable executable (e.g. PyInstaller)."""
    return bool(getattr(sys, "frozen", False))


def get_portable_app_dir() -> Path:
    """Directory containing CursorStudio.exe when frozen, or repo root in development."""
    if is_frozen_portable():
        return Path(sys.executable).resolve().parent
    return get_repo_root()


def get_package_root() -> Path:
    """Installed `cursor_studio` package directory (contains bundled `data/` and `web/static/`)."""
    if is_frozen_portable():
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            cand = Path(meipass).resolve() / "cursor_studio"
            if cand.is_dir():
                return cand
        exe_dir = Path(sys.executable).resolve().parent
        for rel in (Path("runtime") / "cursor_studio", Path("_internal") / "cursor_studio", Path("cursor_studio")):
            cand = exe_dir / rel
            if cand.is_dir():
                return cand
    return Path(str(resources.files("cursor_studio"))).resolve()


def get_repo_root() -> Path:
    """
    Resolve repository root when running from a source checkout (or CURSOR_STUDIO_HOME override).
    Falls back cleanly to current working directory (or user state dir when frozen) when installed as a wheel/portable app.
    """
    env_home = os.environ.get("CURSOR_STUDIO_HOME")
    if env_home:
        return Path(env_home).expanduser().resolve()
    if is_frozen_portable():
        return get_user_state_dir()
    pkg_dir = Path(__file__).resolve()
    # Editable / source checkout layout: <repo>/src/cursor_studio/paths.py
    if len(pkg_dir.parents) >= 3:
        candidate = pkg_dir.parents[2]
        if (candidate / "pyproject.toml").is_file() and (candidate / "src" / "cursor_studio").is_dir():
            return candidate
    return Path.cwd().resolve()


def get_presets_dir() -> Path:
    """Always locate bundled preset JSON files (works in portable EXE, wheel install, AND source checkout)."""
    bundled = get_package_root() / "data" / "presets"
    if bundled.is_dir():
        return bundled
    return get_repo_root() / "presets"


def get_examples_dir() -> Path:
    """Always locate bundled offline demo assets (works in portable EXE, wheel install, AND source checkout)."""
    bundled = get_package_root() / "data" / "examples"
    if bundled.is_dir():
        return bundled
    return get_repo_root() / "examples"


def get_web_static_dir() -> Path:
    """Always locate bundled Web workbench HTML/JS/locale assets."""
    return get_package_root() / "web" / "static"


def get_default_projects_root() -> Path:
    """
    Resolve default user projects directory:
    - Explicit CURSOR_STUDIO_PROJECTS_DIR env var always wins.
    - In frozen Windows portable mode, store user projects under `%LOCALAPPDATA%\\CursorStudio\\projects`
      (cleanly separated from the app's `runtime/` folder so app upgrades NEVER overwrite user projects).
    - In dev/wheel mode, default to `<repo_or_cwd>/projects`.
    """
    env_proj = os.environ.get("CURSOR_STUDIO_PROJECTS_DIR")
    if env_proj:
        return Path(env_proj).expanduser().resolve()
    if is_frozen_portable():
        p = get_user_state_dir() / "projects"
        p.mkdir(parents=True, exist_ok=True)
        return p
    return get_repo_root() / "projects"


def get_user_state_dir() -> Path:
    """Per-user state directory for persistent OS cursor backups and portable user workspace."""
    env_state = os.environ.get("CURSOR_STUDIO_STATE_DIR")
    if env_state:
        p = Path(env_state).expanduser().resolve()
    elif os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home())
        p = Path(base) / "CursorStudio"
    else:
        p = Path.home() / ".cursor-studio"
    p.mkdir(parents=True, exist_ok=True)
    return p
