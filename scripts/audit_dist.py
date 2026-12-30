"""
Audit built sdist (.tar.gz) and wheel (.whl) distributions for:
1. Required runtime assets (presets, 3 demo mascots, Web HTML/JS/SVG/ZH+EN locales, LICENSE)
2. Zero leakage of internal acceptance reports, handover docs, secrets, .env, or private projects
3. Zero hardcoded machine absolute paths in packaged text/source files
"""

from __future__ import annotations

import re
import sys
import tarfile
import zipfile
from pathlib import Path
from typing import List

REQUIRED_WHEEL_FILES = [
    "cursor_studio/core/motion.py",
    "cursor_studio/core/eyes/detector.py",
    "cursor_studio/core/pointers/shapes.py",
    "cursor_studio/prompts/poses.py",
    "cursor_studio/sheets.py",
    "cursor_studio/data/presets/default_17_states.json",
    "cursor_studio/data/presets/pointer_styles.json",
    "cursor_studio/data/examples/demo_mascot/mascot_ref.png",
    "cursor_studio/data/examples/demo_robo/robo_ref.png",
    "cursor_studio/data/examples/demo_sprite/sprite_ref.png",
    "cursor_studio/web/static/index.html",
    "cursor_studio/web/static/i18n.js",
    "cursor_studio/web/static/studio.css",
    "cursor_studio/web/static/studio.js",
    "cursor_studio/web/static/demo_mascot.gif",
    "cursor_studio/web/static/demo_robo.gif",
    "cursor_studio/data/examples/demo_ink/ink_ref.png",
    "cursor_studio/data/examples/demo_pixel/pixel_ref.png",
    "cursor_studio/web/static/library.js",
    "cursor_studio/web/static/library.css",
    "cursor_studio/web/static/portrait.css",
    "cursor_studio/web/static/portrait.js",
    "cursor_studio/core/portrait.py",
    "cursor_studio/web/static/materials.js",
    "cursor_studio/web/static/materials.css",
    "cursor_studio/web/static/animation-editor.js",
    "cursor_studio/web/static/pointer-picker.js",
    "cursor_studio/web/static/pointer-picker.css",
    "cursor_studio/web/static/eye-studio.js",
    "cursor_studio/web/static/eye-studio.css",
    "cursor_studio/web/static/demo_ink.gif",
    "cursor_studio/web/static/demo_pixel.gif",
    "cursor_studio/web/static/demo_sprite.gif",
    "cursor_studio/web/static/favicon.svg",
    "cursor_studio/web/static/locales/zh-CN.json",
    "cursor_studio/web/static/locales/en-US.json",
]

FORBIDDEN_PATTERNS = [
    re.compile(r"(^|/)ANTIGRAVITY_.*\.md$", re.IGNORECASE),
    re.compile(r"(^|/)GITHUB_RELEASE_READINESS\.md$", re.IGNORECASE),
    re.compile(r"(^|/)docs/RC\d+_ACCEPTANCE\.md$", re.IGNORECASE),
    re.compile(r"(^|/)docs/ACCEPTANCE\.md$", re.IGNORECASE),
    re.compile(r"(^|/)docs/V1_RELEASE_PLAN\.md$", re.IGNORECASE),
    re.compile(r"(^|/)docs/acceptance-verification\.png$", re.IGNORECASE),
    re.compile(r"(^|/)\.env$", re.IGNORECASE),
    re.compile(r"(^|/)projects/"),
    re.compile(r"(^|/)backup_previous_cursors\.json$", re.IGNORECASE),
]

ABS_PATH_RE = re.compile(r"[A-Za-z]:\\Users\\[^\\\s]+\\")


def audit_dist_dir(dist_dir: Path) -> List[str]:
    errors: List[str] = []
    whls = sorted(dist_dir.glob("*.whl"))
    sdists = sorted(dist_dir.glob("*.tar.gz"))

    if not whls:
        errors.append(f"No .whl file found in {dist_dir}")
    if not sdists:
        errors.append(f"No .tar.gz sdist found in {dist_dir}")

    for whl in whls:
        with zipfile.ZipFile(whl, "r") as zf:
            names = set(zf.namelist())
            for req in REQUIRED_WHEEL_FILES:
                if req not in names:
                    errors.append(f"{whl.name}: missing required bundled asset '{req}'")
            for filename in ("LICENSE", "ASSETS_LICENSE.md", "THIRD_PARTY_NOTICES.md"):
                entries = [n for n in names if n.endswith(f".dist-info/licenses/{filename}")]
                if len(entries) != 1 or not zf.read(entries[0]).strip():
                    errors.append(f"{whl.name}: missing or empty license file {filename}")
            for n in names:
                for pat in FORBIDDEN_PATTERNS:
                    if pat.search(n):
                        errors.append(f"{whl.name}: forbidden internal/private entry '{n}'")
                if n.endswith((".py", ".html", ".js", ".json", ".md")):
                    txt = zf.read(n).decode("utf-8", errors="ignore")
                    if ABS_PATH_RE.search(txt):
                        errors.append(f"{whl.name}: hardcoded user path detected in '{n}'")

    for bundle in dist_dir.glob("*-Windows-x64.zip"):
        with zipfile.ZipFile(bundle) as zf:
            prefix = bundle.stem + "/"
            for filename in ("LICENSE", "ASSETS_LICENSE.md", "THIRD_PARTY_NOTICES.md", "README.txt"):
                if prefix + filename not in zf.namelist() or not zf.read(prefix + filename).strip():
                    errors.append(f"{bundle.name}: missing or empty {filename}")

    for sd in sdists:
        with tarfile.open(sd, "r:gz") as tf:
            names = [m.name for m in tf.getmembers() if m.isfile()]
            stripped = [n.split("/", 1)[1] if "/" in n else n for n in names]
            for req in ("LICENSE", "README.md", "README.zh-CN.md", "PRIVACY.md", "SECURITY.md", "THIRD_PARTY_NOTICES.md", "ASSETS_LICENSE.md"):
                if req not in stripped:
                    errors.append(f"{sd.name}: missing required open-source file '{req}'")
            for n in stripped:
                for pat in FORBIDDEN_PATTERNS:
                    if pat.search(n):
                        errors.append(f"{sd.name}: forbidden internal/private entry '{n}'")
            for m in tf.getmembers():
                if not m.isfile():
                    continue
                if m.name.endswith((".py", ".html", ".js", ".json", ".md")):
                    fobj = tf.extractfile(m)
                    if fobj:
                        txt = fobj.read().decode("utf-8", errors="ignore")
                        if ABS_PATH_RE.search(txt):
                            errors.append(f"{sd.name}: hardcoded user path detected in '{m.name}'")
    return errors


def main(argv: List[str] | None = None) -> int:
    target = Path(sys.argv[1] if len(sys.argv) > 1 else "dist").resolve()
    errs = audit_dist_dir(target)
    if errs:
        for e in errs:
            print(f"[AUDIT FAIL] {e}", file=sys.stderr)
        return 1
    print(f"OK: Audited sdist & wheel distributions in {target} (0 leaks, all required assets present).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
