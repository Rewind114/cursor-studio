<p align="center">
  <img src="docs/assets/banner.png" alt="Cursor Studio Banner" width="100%" />
</p>

<h1 align="center">Cursor Studio</h1>

<p align="center">
  <strong>Turn your favorite character into an animated cursor.</strong><br/>
  Create personalized 17-state animated cursor themes and transparent sticker packs from a single image.<br/>
  Offline-first, open-source, and compatible with whatever AI tools you already use.
</p>

<p align="center">
  <a href="README.md"><strong>English</strong></a> ·
  <a href="README.zh-CN.md">简体中文</a> ·
  <a href="docs/WORKFLOW.md">Workflow Guide</a> ·
  <a href="docs/INSTALL_WINDOWS.md">Windows Guide</a> ·
  <a href="docs/INSTALL_MACOS.md">macOS Guide</a> ·
  <a href="docs/FAQ.md">FAQ</a>
</p>

<p align="center">
  <code>Version: 1.0.0rc9</code> ·
  <code>Python 3.10 – 3.13</code> ·
  <code>License: MIT</code> ·
  <code>Windows (.ani) & macOS (.cape)</code> ·
  <code>Zero Node.js · Zero API Key</code>
</p>

---

## Live Preview

<p align="center">
  <img src="docs/assets/demo.gif" alt="Simulated Animated Cursor Preview" width="640" />
  <br/>
  <sub><em>Simulated desktop canvas preview playing real 24-frame Cursor Studio renders (no OS mouse settings modified during capture).</em></sub>
</p>

### One Reference Image → Full Theme & Transparent Stickers

<p align="center">
  <img src="docs/assets/before-after.png" alt="Before and After Showcase" width="100%" />
</p>

### Complete 17-State Pointer Set & Transparent Stickers

<p align="center">
  <img src="docs/assets/cursor-showcase.png" alt="17-State Cursor Showcase" width="100%" />
</p>

<details>
<summary>View 17-state stickers, A–E size ratio presets, and light/dark backdrop comparison</summary>

<p align="center">
  <img src="docs/assets/sticker-showcase.png" alt="17-State Transparent Sticker Showcase" width="100%" />
</p>
<p align="center">
  <img src="docs/assets/size-comparison.png" alt="A-E Ratio Comparison" width="100%" />
</p>
<p align="center">
  <img src="docs/assets/background-comparison.png" alt="Light and Dark Background Comparison" width="100%" />
</p>

</details>

---

## Core Philosophy: Use Whatever AI You Already Have

Cursor Studio does **not** lock you into any AI platform, paid API key, IDE, or cloud account:

- **100% Offline Default (`manual` mode)**: Image cutout, 24-frame 2D procedural animation (Live2D-style), eye detection, `.ani` / `.cape` packaging, and transparent GIF sticker export all run locally on CPU.
- **No Node.js, No GPU Required**: Lightweight Python + Pillow + NumPy core with a built-in local Web Workbench (`127.0.0.1`).
- **Four Ways to Create**:

| Creation Mode | What You Need | AI / API Key Needed? | Offline? | Best For |
|---|---|---|---|---|
| **1. Quick From 1 Image** | 1 character image | None | 100% Offline | Fast first cursor theme in minutes |
| **2. Multi-Pose with Any AI** | 1 reference image + any AI you already use (ChatGPT, Gemini, Claude, Midjourney, Jimeng, ComfyUI, or hand-drawn) | Zero API key required (copy a prompt or download the ZIP in your interface language) | Local processing 100% offline | Distinct expressive poses across all 17 cursor states |
| **3. Import Existing 17 Sprites** | 17 existing sticker/character images | None | 100% Offline | Artists & sticker creators converting existing packs |
| **4. Try Offline Demo** | Nothing (3 built-in original mascots) | None | 100% Offline | Exploring the complete workbench immediately |

---

## Key Features

- **17 Complete Cursor States**: `Normal`, `Help`, `Working`, `Busy`, `Precision`, `Text`, `Handwriting`, `Unavailable`, `SizeNS`, `SizeWE`, `SizeNWSE`, `SizeNESW`, `Move`, `Alternate`, `Link`, `Location`, `Person`.
- **24-Frame 2D Procedural Character Animation (Live2D-style)**: Seamless periodic breathing, head tilt, hair sway, motion-specific secondary animations, modular particle effects, optional action B-frames, and 2-pass eye-blink detection with an interactive eye marker editor.
- **Dual-Platform Cursor Packaging**:
  - **Windows**: 7-resolution PNG-in-CUR (`32/48/64/80/96/128/256px`) `.ani` using PNG `cuRs` ancillary chunk nesting (keeps all `dwImageOffset < 65536` for Windows `LoadAniIcon`), plus a **One-Click Complete Windows Cursor Theme Pack ZIP** (`Install.bat`, `Restore.bat`, `Preview.png`, `SHA256SUMS`, persistent backup, and automatic rollback).
  - **macOS**: Binary plist (`.cape`) themes for [Mousecape](https://github.com/alexzielenski/Mousecape) covering all 44 Apple cursor IDs with 1x/2x/5x/10x HiDPI sprite strips.
- **Five Character-to-Pointer Size Ratios (A–E)** plus optional **Pointer-Only** packs.
- **Standalone Transparent Stickers**: Verified 17-state transparent PNG & 24-frame transparent GIF ZIP downloads.
- **Human Review Gates & Incremental Builds**: 4 explicit review checkpoints, single-state rework, stale-artifact detection, and per-state incremental caching.
- **Bilingual Web Workbench (English & 简体中文)**: Switch languages anytime without altering project files or hashes.

---

## Web Workbench Screenshots

<p align="center">
  <img src="docs/assets/screenshots/workbench-home.png" alt="Cursor Studio Web Workbench Home" width="100%" />
</p>

<details>
<summary>More real workbench screenshots (Eye Editor, Hotspot Inspector, Export Delivery)</summary>

<p align="center">
  <img src="docs/assets/screenshots/workbench-eye-editor.png" alt="Eye Marker Editor" width="100%" />
</p>
<p align="center">
  <img src="docs/assets/screenshots/workbench-export.png" alt="Hotspot Preview & One-Click Theme Export" width="100%" />
</p>

</details>

---

## Quick Start

**Choose or paste a picture → Start creating**. Choose one of three demos or reopen a project from the header. Project details appear after you choose a picture. Extra options stay collapsed until you need them. Review the design, pilot and static set. Export static artwork directly or build and review the animation. Downloads leave system settings unchanged.

If RC7 flags an older animation as stale, rebuild and approve it once.

### Option A: Windows Zero-Install Portable Edition (Recommended for Everyday Users)

No Python, no Node.js, no Git, and no administrator privileges required:

1. Download `Cursor-Studio-v1.0.0rc9-Windows-x64.zip` from the release artifacts.
2. Extract the entire ZIP to any local folder (Unicode and spaces are supported).
3. Double-click **`CursorStudio.exe`** — the local Web Workbench opens automatically in your browser.
4. Click **Quit** in the top-right header (or press `Ctrl+C` in the console window) when finished.
5. Your projects are stored safely in `%LOCALAPPDATA%\CursorStudio\projects`, separate from the app folder, so future upgrades never overwrite your work.

### Option B: Python Installation (Windows / macOS / Linux)

Requires **Python 3.10 – 3.13**:

```bash
# Install from a built wheel or local source checkout
pip install .

# Launch the bilingual local Web Workbench (http://127.0.0.1:7860)
cursor-studio ui
```

### Option C: Developer Editable Installation

```bash
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS / Linux:      source .venv/bin/activate

pip install -e ".[dev]"
pytest -q
cursor-studio demo --name my_demo
```

---

## Platform Support & Verification Status

| Platform / Target | File Generation & Binary Structure Verification | Real-Machine OS Installation Verification |
|---|---|---|
| **Windows 10 / 11 (`.ani`, `Install.bat`, `Restore.bat`)** | Verified locally (full-frame PNG CRC32, `dwImageOffset < 65536`, Win32 `LoadCursorFromFileW` + `GetIconInfo` in-memory hotspot checks, PowerShell AST + mock-registry rollback tests) | **Pending isolated real-machine sign-off** (requires explicit owner authorization) |
| **macOS (`.cape` for Mousecape)** | Verified locally (44 Apple cursor IDs, `bplist00` schema, full HiDPI sprite strip PNG CRC32 & decode) | **Pending macOS hardware Mousecape visual/apply verification** |
| **Linux** | Core Python engine, Web Workbench, CLI, and `.ani`/`.cape` generation supported & tested | Native XCursor export is not included in V1.0 (see [ROADMAP.md](ROADMAP.md)) |

---

## Privacy & Safety Guarantees

- **Zero automatic uploads**: Default `manual` mode never contacts external servers and never uploads your artwork.
- **Zero telemetry**: No analytics, no tracking, no background auto-updates.
- **Localhost-only Web server**: Binds strictly to `127.0.0.1` by default with `Host`, `Origin`/`Referer`, and per-session `X-Cursor-Studio-Token` CSRF protection.
- **Explicit OS confirmation**: Neither the CLI nor the Web UI ever alters Windows cursor settings without explicit confirmation, pre-install SHA-256 verification, persistent backup, and automatic rollback.

See [PRIVACY.md](PRIVACY.md) and [SECURITY.md](SECURITY.md) for complete technical details.

---

## Documentation

- [中文说明文档 (README.zh-CN.md)](README.zh-CN.md)
- [5-Stage Workflow & Prompt Guide](docs/WORKFLOW.md)
- [Windows Installation & Recovery Guide](docs/INSTALL_WINDOWS.md)
- [macOS Mousecape Import Guide](docs/INSTALL_MACOS.md)
- [Frequently Asked Questions (FAQ)](docs/FAQ.md)
- [Troubleshooting](docs/TROUBLESHOOTING.md)
- [Architecture Overview](docs/ARCHITECTURE.md)
- [Binary Format Specifications (`.ani` & `.cape`)](docs/FORMAT_SPECS.md)
- [Contributing Guide](CONTRIBUTING.md) · [Roadmap](ROADMAP.md) · [Changelog](CHANGELOG.md)

## Optional Advanced AI Adapters

Optional adapters are configured in [.env.example](.env.example). Remote image transfers require `--confirm-upload`. Paid requests separately require `--confirm-paid`. Use the CLI for optional adapters. The workbench offers the offline workflow. See [Privacy](PRIVACY.md).

## License & Notices

- Source code and built-in original demo assets: [MIT License](LICENSE) (see [ASSETS_LICENSE.md](ASSETS_LICENSE.md) for user artwork boundaries).
- Third-party open-source dependencies: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
