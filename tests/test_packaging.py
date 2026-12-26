"""
P0-2 & P1-12 Standard Packaging Tests:
Guarantee presets, example demo mascot, and Web static HTML are bundled inside the
installed package & built wheel, and work cleanly via importlib.resources from any CWD.
"""

from __future__ import annotations

import subprocess
import sys
import zipfile
from pathlib import Path

from cursor_studio.paths import get_examples_dir, get_presets_dir, get_web_static_dir


def test_package_data_accessible_via_importlib_resources():
    presets_dir = get_presets_dir()
    examples_dir = get_examples_dir()
    web_dir = get_web_static_dir()

    assert (presets_dir / "default_17_states.json").is_file()
    assert (presets_dir / "pointer_styles.json").is_file()
    assert (examples_dir / "demo_mascot" / "mascot_ref.png").is_file()
    assert (web_dir / "index.html").is_file()


def test_standard_wheel_contains_all_runtime_assets(tmp_path: Path):
    repo_root = Path(__file__).resolve().parent.parent
    wheel_out = tmp_path / "wheelhouse"
    wheel_out.mkdir()

    proc = subprocess.run(
        [sys.executable, "-m", "pip", "wheel", str(repo_root), "--no-deps", "--no-build-isolation", "-w", str(wheel_out)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"pip wheel failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"

    wheels = list(wheel_out.glob("cursor_studio-*.whl"))
    assert len(wheels) == 1, f"Expected 1 built wheel, found: {wheels}"

    with zipfile.ZipFile(wheels[0], "r") as zf:
        names = set(zf.namelist())

    required_entries = [
        "cursor_studio/data/presets/default_17_states.json",
        "cursor_studio/data/presets/pointer_styles.json",
        "cursor_studio/data/examples/demo_mascot/mascot_ref.png",
        "cursor_studio/web/static/index.html",
    ]
    for entry in required_entries:
        assert entry in names, f"Wheel missing required package data: {entry}"
