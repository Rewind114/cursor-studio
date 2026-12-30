"""Portability & open-source hygiene tests: guarantee zero hardcoded machine-specific paths."""

from __future__ import annotations

import re
from pathlib import Path

from cursor_studio.paths import get_repo_root

FORBIDDEN_PATTERNS = [
    re.compile(r"[A-Za-z]:\\Users\\", re.IGNORECASE),
    re.compile(r"[A-Za-z]:/Users/", re.IGNORECASE),
    re.compile(r"/Users/[A-Za-z0-9_.-]+/"),
    re.compile(r"Desktop[\\/]黍"),
    re.compile(r"\.gemini[\\/]config[\\/]skills"),
]

CHECKED_EXTS = {".py", ".json", ".md", ".txt", ".toml", ".html", ".example", ".ps1", ".bat", ".yml", ".yaml"}


def test_required_opensource_files_present():
    root = get_repo_root()
    for rel in [
        "README.md",
        "AGENTS.md",
        "LICENSE",
        "CONTRIBUTING.md",
        "pyproject.toml",
        "requirements.txt",
        ".env.example",
        ".gitignore",
        "docs/WORKFLOW.md",
        "docs/FORMAT_SPECS.md",
        "presets/default_17_states.json",
        "presets/pointer_styles.json",
        "examples/demo_mascot/mascot_ref.png",
        ".github/workflows/ci.yml",
    ]:
        assert (root / rel).is_file(), f"Missing required portable repository file: {rel}"


def test_zero_hardcoded_personal_paths():
    root = get_repo_root()
    violations = []
    for p in root.rglob("*"):
        if not p.is_file():
            continue
        rel = p.relative_to(root)
        # Skip runtime projects/, venvs, local qa_* / gitignored internal handover docs, git, egg-info, and this test file
        if any(
            part in (".git", ".venv", "venv", "projects", "__pycache__", ".pytest_cache")
            or part.endswith(".egg-info")
            or part.startswith("qa_")
            for part in rel.parts
        ):
            continue
        if rel.as_posix() in ("tests/test_portability.py", "GITHUB_RELEASE_READINESS.md") or rel.name.startswith("ANTIGRAVITY_"):
            continue
        if p.suffix.lower() not in CHECKED_EXTS:
            continue
        text = p.read_text(encoding="utf-8", errors="ignore")
        for pat in FORBIDDEN_PATTERNS:
            m = pat.search(text)
            if m:
                violations.append(f"{rel.as_posix()}: matched forbidden pattern '{m.group(0)}'")
    assert not violations, "Hardcoded machine-specific paths detected:\n" + "\n".join(violations)


def test_cli_help_renders_cleanly():
    from cursor_studio.cli import build_parser
    help_text = build_parser().format_help()
    assert "cursor-studio" in help_text
    assert "softcursor" in help_text
    assert "demo" in help_text

