"""Zero-dependency .env configuration loader and strict confirmation helpers."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, List, Optional

_LOADED_ENV_PATHS: List[str] = []


def parse_dotenv_lines(text: str) -> Dict[str, str]:
    parsed: Dict[str, str] = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export "):].strip()
        if "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip()
        if not key:
            continue
        if len(val) >= 2 and ((val[0] == '"' and val[-1] == '"') or (val[0] == "'" and val[-1] == "'")):
            val = val[1:-1]
        elif " #" in val:
            val = val.split(" #", 1)[0].strip()
        parsed[key] = val
    return parsed


def load_dotenv_files(extra_dirs: Optional[List[Path]] = None, override: bool = False) -> Dict[str, str]:
    """
    Load .env files from cwd, repo root (if present), and optional extra directories.
    By default `override=False` so explicit shell environment variables always take precedence.
    """
    candidates: List[Path] = [Path.cwd().resolve() / ".env"]
    try:
        from cursor_studio.paths import get_repo_root
        candidates.append(get_repo_root() / ".env")
    except Exception:
        pass
    for d in extra_dirs or []:
        candidates.append(Path(d).resolve() / ".env")

    loaded: Dict[str, str] = {}
    seen = set()
    for env_path in candidates:
        key_p = str(env_path)
        if key_p in seen or not env_path.is_file():
            continue
        seen.add(key_p)
        try:
            kv = parse_dotenv_lines(env_path.read_text(encoding="utf-8"))
        except OSError:
            continue
        for k, v in kv.items():
            if override or k not in os.environ:
                os.environ[k] = v
                loaded[k] = v
        if key_p not in _LOADED_ENV_PATHS:
            _LOADED_ENV_PATHS.append(key_p)
    return loaded


def require_strict_bool_true(value: Any, param_name: str, exc_cls: type[Exception] = PermissionError) -> None:
    """
    Strictly require literal Python boolean `True`.
    Prevents truthy-string bypasses such as `"false"`, `"no"`, `"0"`, or integers `1`.
    """
    if value is not True:
        raise exc_cls(
            f"Explicit boolean confirmation `{param_name}=True` is required (received {value!r} of type {type(value).__name__})."
        )
