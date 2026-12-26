"""
Synchronize canonical bundled assets (`src/cursor_studio/data/`) to top-level
mirror directories (`presets/` and `examples/`) and verify zero drift.

Usage:
    python scripts/sync_resources.py           # Sync canonical -> mirrors
    python scripts/sync_resources.py --check   # Verify identical content (CI / pytest)
"""

from __future__ import annotations

import argparse
import hashlib
import shutil
import sys
from pathlib import Path
from typing import Dict, List, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
PAIRS: List[Tuple[Path, Path]] = [
    (REPO_ROOT / "src" / "cursor_studio" / "data" / "presets", REPO_ROOT / "presets"),
    (REPO_ROOT / "src" / "cursor_studio" / "data" / "examples", REPO_ROOT / "examples"),
]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _collect_files(root: Path) -> Dict[str, Path]:
    if not root.is_dir():
        return {}
    return {
        p.relative_to(root).as_posix(): p
        for p in sorted(root.rglob("*"))
        if p.is_file() and not p.name.startswith(".")
    }


def check_sync() -> List[str]:
    drifts: List[str] = []
    for canonical, mirror in PAIRS:
        src_files = _collect_files(canonical)
        dst_files = _collect_files(mirror)
        for rel, sp in src_files.items():
            dp = dst_files.get(rel)
            if dp is None:
                drifts.append(f"MISSING in mirror {mirror.name}/{rel}")
            elif _sha256(sp) != _sha256(dp):
                drifts.append(f"DRIFT in mirror {mirror.name}/{rel} vs canonical")
        for rel in sorted(set(dst_files) - set(src_files)):
            drifts.append(f"EXTRA file in mirror {mirror.name}/{rel} (not in canonical)")
    return drifts


def sync_all() -> int:
    copied = 0
    for canonical, mirror in PAIRS:
        src_files = _collect_files(canonical)
        dst_files = _collect_files(mirror)
        mirror.mkdir(parents=True, exist_ok=True)
        for rel, sp in src_files.items():
            dp = mirror / rel
            dp.parent.mkdir(parents=True, exist_ok=True)
            if not dp.is_file() or _sha256(sp) != _sha256(dp):
                shutil.copy2(sp, dp)
                copied += 1
        for rel in sorted(set(dst_files) - set(src_files)):
            (mirror / rel).unlink(missing_ok=True)
    return copied


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Sync or check canonical Cursor Studio data assets.")
    parser.add_argument("--check", action="store_true", help="Exit non-zero if any mirror differs from canonical")
    args = parser.parse_args(argv)

    if args.check:
        drifts = check_sync()
        if drifts:
            for d in drifts:
                print(f"[DRIFT] {d}", file=sys.stderr)
            return 1
        print("OK: presets/ and examples/ match src/cursor_studio/data/ exactly.")
        return 0

    n = sync_all()
    drifts = check_sync()
    if drifts:
        for d in drifts:
            print(f"[ERROR] {d}", file=sys.stderr)
        return 1
    print(f"Synced canonical resources -> mirrors ({n} file(s) updated).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
