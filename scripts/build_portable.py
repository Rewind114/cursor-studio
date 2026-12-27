"""
Reproducible Windows x64 Portable App (`CursorStudio.exe`) builder using PyInstaller (--onedir).

- Keeps build tooling (`pyinstaller`) cleanly isolated from runtime dependencies.
- Bundles ONLY core offline dependencies (`Pillow`, `numpy`, stdlib) + bundled data/web assets.
- Outputs:
    dist/rc10/Cursor-Studio-v<version>-Windows-x64/
    ├── CursorStudio.exe
    ├── runtime/
    ├── LICENSE
    ├── THIRD_PARTY_NOTICES.md
    ├── ASSETS_LICENSE.md
    └── README.txt
  and:
    dist/rc10/Cursor-Studio-v<version>-Windows-x64.zip
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from cursor_studio import __version__


PORTABLE_README = """Cursor Studio v{version} — Windows x64 Portable Edition
====================================================================

[中文快速开始]
1. 请先将整个 ZIP 压缩包完整解压到任意目录（支持中文路径与空格路径）。
2. 双击 CursorStudio.exe，程序会自动启动本地工作台并打开默认浏览器。
3. 无需安装 Python、Node.js、Git 或管理员权限，默认 100% 离线运行，不消耗 API 额度。
4. 退出方式：点击浏览器右上角「退出工作台」，或在控制台窗口按 Ctrl+C 即可安全关闭后台服务。
5. 您的作品项目默认保存在独立的用户目录：
   %LOCALAPPDATA%\\CursorStudio\\projects
   升级或替换本便携版文件夹时，您之前的作品不会被覆盖或删除。
6. 高级说明：便携版默认仅内置本地离线核心依赖（Pillow、NumPy）。如需使用可选外部付费 API 适配器（如 google-genai），请使用 Python 完整环境安装 `pip install ".[gemini]"`。

[English Quick Start]
1. Extract the entire ZIP archive to any local folder (Unicode and space paths are supported).
2. Double-click CursorStudio.exe to launch the local Web Workbench in your default browser.
3. No Python, Node.js, Git, GPU, API key, or administrator rights required.
4. To exit cleanly, click "Shut Down Workbench" in the browser header or press Ctrl+C in the console window.
5. Your projects are stored safely outside the app folder at:
   %LOCALAPPDATA%\\CursorStudio\\projects
   Upgrading or replacing the portable app folder will NOT overwrite your saved projects.
6. Note: This portable build bundles core offline dependencies only (Pillow, NumPy). Optional paid external API SDKs (e.g. `google-genai`) are excluded by default; use a Python installation (`pip install ".[gemini]"`) if you need them.
"""


def _ensure_build_python(work_dir: Path, python_exe: Optional[str]) -> Path:
    """Return a Python executable that has Pillow, numpy, and PyInstaller installed in an isolated build venv."""
    if python_exe:
        cand = Path(python_exe).resolve()
        chk = subprocess.run([str(cand), "-c", "import PyInstaller, PIL, numpy"], capture_output=True)
        if chk.returncode == 0:
            return cand

    # Check if uv is available for fast clean isolated venv creation
    uv_bin = shutil.which("uv")
    venv_dir = work_dir / "pyinstaller_venv"
    py_in_venv = venv_dir / ("Scripts" if os.name == "nt" else "bin") / ("python.exe" if os.name == "nt" else "python")

    if uv_bin:
        base_py = python_exe or sys.executable
        subprocess.run([uv_bin, "venv", "--python", str(base_py), str(venv_dir)], check=True)
        subprocess.run(
            [uv_bin, "pip", "install", "--python", str(py_in_venv), "pyinstaller>=6.10.0", "Pillow>=10.0.0", "numpy>=1.24.0"],
            check=True,
        )
        return py_in_venv

    subprocess.run([sys.executable, "-m", "venv", str(venv_dir)], check=True)
    subprocess.run(
        [str(py_in_venv), "-m", "pip", "install", "--upgrade", "pyinstaller>=6.10.0", "Pillow>=10.0.0", "numpy>=1.24.0"],
        check=True,
    )
    return py_in_venv


def build_portable(output_root: Path, python_exe: Optional[str] = None, skip_zip: bool = False) -> Path:
    if sys.platform != "win32":
        raise RuntimeError("Windows portable executable build must run on Windows (win32).")

    output_root = output_root.resolve()
    output_root.mkdir(parents=True, exist_ok=True)
    bundle_name = f"Cursor-Studio-v{__version__}-Windows-x64"
    final_dir = output_root / bundle_name
    final_zip = output_root / f"{bundle_name}.zip"

    icon_path = REPO_ROOT / "assets" / "CursorStudio.ico"
    data_dir = REPO_ROOT / "src" / "cursor_studio" / "data"
    web_dir = REPO_ROOT / "src" / "cursor_studio" / "web" / "static"
    entry_script = REPO_ROOT / "src" / "cursor_studio" / "portable_app.py"

    for req in (entry_script, data_dir / "presets" / "default_17_states.json", web_dir / "index.html"):
        if not req.is_file():
            raise FileNotFoundError(f"Required portable build source missing: {req}")

    with tempfile.TemporaryDirectory(prefix="cs_portable_build_") as tmp_s:
        tmp = Path(tmp_s)
        build_py = _ensure_build_python(tmp, python_exe)

        pyi_dist = tmp / "pyi_dist"
        pyi_work = tmp / "pyi_work"
        pyi_spec = tmp / "pyi_spec"

        sep = ";" if os.name == "nt" else ":"
        cmd = [
            str(build_py),
            "-m", "PyInstaller",
            "--noconfirm",
            "--clean",
            "--onedir",
            "--console",
            "--name", "CursorStudio",
            "--contents-directory", "runtime",
            "--paths", str(REPO_ROOT / "src"),
            "--distpath", str(pyi_dist),
            "--workpath", str(pyi_work),
            "--specpath", str(pyi_spec),
            "--add-data", f"{data_dir}{sep}cursor_studio/data",
            "--add-data", f"{web_dir}{sep}cursor_studio/web/static",
            "--hidden-import", "cursor_studio.cli",
            "--hidden-import", "cursor_studio.web.server",
            "--hidden-import", "cursor_studio.services.export_service",
            "--exclude-module", "tkinter",
            "--exclude-module", "matplotlib",
            "--exclude-module", "scipy",
            "--exclude-module", "pytest",
            "--exclude-module", "google",
            "--exclude-module", "openai",
            "--exclude-module", "requests",
        ]
        if icon_path.is_file():
            cmd.extend(["--icon", str(icon_path)])
        cmd.append(str(entry_script))

        print("[build_portable] Running PyInstaller...")
        subprocess.run(cmd, cwd=str(REPO_ROOT), check=True)

        built_dir = pyi_dist / "CursorStudio"
        if not (built_dir / "CursorStudio.exe").is_file():
            raise RuntimeError(f"PyInstaller finished without producing {built_dir / 'CursorStudio.exe'}")

        if final_dir.exists():
            shutil.rmtree(final_dir)
        shutil.copytree(built_dir, final_dir)

    # Copy required legal notices & portable README
    for filename in ("LICENSE", "THIRD_PARTY_NOTICES.md", "ASSETS_LICENSE.md"):
        shutil.copy2(REPO_ROOT / filename, final_dir / filename)
    (final_dir / "README.txt").write_text(
        PORTABLE_README.format(version=__version__).replace("\n", "\r\n"),
        encoding="utf-8", newline="",
    )

    if not skip_zip:
        tmp_zip = output_root / f".{final_zip.name}.tmp"
        try:
            with zipfile.ZipFile(tmp_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
                for fp in sorted(final_dir.rglob("*")):
                    if fp.is_file():
                        zf.write(fp, arcname=f"{bundle_name}/{fp.relative_to(final_dir).as_posix()}")
            os.replace(tmp_zip, final_zip)
        finally:
            tmp_zip.unlink(missing_ok=True)
        print(f"[OK] Portable ZIP built: {final_zip} ({final_zip.stat().st_size:,} bytes)")

    print(f"[OK] Portable directory ready: {final_dir}")
    return final_zip if not skip_zip else final_dir


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Build Cursor Studio Windows x64 Portable Edition.")
    parser.add_argument("--output-dir", type=Path, default=REPO_ROOT / "dist" / "rc10")
    parser.add_argument("--python", default=None, help="Optional Python interpreter path for isolated build")
    parser.add_argument("--no-zip", action="store_true", help="Build portable folder only without ZIP archive")
    args = parser.parse_args(argv)
    build_portable(args.output_dir, python_exe=args.python, skip_zip=args.no_zip)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
