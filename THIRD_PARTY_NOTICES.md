# Third-Party Notices (`THIRD_PARTY_NOTICES.md`)

Cursor Studio itself is licensed under the **MIT License** (see [LICENSE](LICENSE)).

Below are the third-party open-source components used by Cursor Studio across core runtime, optional adapters, and the Windows Portable Edition. License expressions and URLs are taken directly from upstream package metadata.

## 1. Core Runtime Dependencies (Required)

These packages are required to run Cursor Studio from Python and are bundled inside the Windows Portable Edition (`CursorStudio.exe`).

| Component | Version Range / Bundled | License | Upstream Project | Role |
|---|---|---|---|---|
| **Pillow** | `>=10.0.0` (tested `10.0.0` & `13.0.0`) | `MIT-CMU` (Historical Permission Notice and Disclaimer / MIT-CMU) | https://github.com/python-pillow/Pillow | Image decoding, RGBA compositing, PNG/GIF/ICO encoding |
| **NumPy** | `>=1.24.0` (tested `1.24.0` & `2.5.5`) | `BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0` | https://numpy.org | Vectorized chroma removal, 2D mesh warping, eye detection |

### Pillow Notice
Pillow is the friendly PIL fork by Jeffrey A. Clark and contributors. Licensed under the MIT-CMU License. See the full license text distributed inside the Pillow package (`LICENSE`) or at https://github.com/python-pillow/Pillow/blob/main/LICENSE.

### NumPy Notice
Copyright (c) 2005-2026, NumPy Developers. Licensed under the BSD 3-Clause License (with bundled third-party components under 0BSD, MIT, Zlib, and CC0-1.0). See https://numpy.org/doc/stable/license.html.

## 2. Optional Provider Dependencies (Not Installed by Default)

These packages are **not** installed in core installs and **not** bundled in the default Windows Portable Edition. Users may install them manually only if opting into external APIs.

| Component | Optional Extra | License | Upstream Project | Role |
|---|---|---|---|---|
| **google-genai** | `cursor-studio[gemini]` | `Apache-2.0` | https://github.com/googleapis/python-genai | Optional Google Gemini API adapter |
| **openai** | `cursor-studio[openai]` | `Apache-2.0` | https://github.com/openai/openai-python | Optional OpenAI-compatible SDK |
| **requests** | `cursor-studio[http]` | `Apache-2.0` | https://requests.readthedocs.io | Optional HTTP helper |

## 3. Windows Portable Edition Runtime Components

The local Windows candidate (`Cursor-Studio-v1.0.0rc15-Windows-x64.zip`) uses the following runtime components. Versions describe this build environment and can differ in a rebuild.

| Component | Version (Bundled in Portable Edition) | License | Upstream Project | Role |
|---|---|---|---|---|
| **CPython Runtime** | `3.13.1` (Windows x64 DLL & stdlib) | `PSF-2.0` (Python Software Foundation License v2) | https://www.python.org | Embedded Python interpreter |
| **PyInstaller Bootloader** | `6.22.3` (`CursorStudio.exe` loader) | `GPL-2.0-or-later WITH Bootloader-exception` (explicitly allows distributing non-GPL frozen executables) | https://pyinstaller.org | Standalone Windows executable loader |
| **Pillow** (bundled in `runtime/`) | `13.0.0` (source supports `>=10.0.0`) | `MIT-CMU` | https://github.com/python-pillow/Pillow | Offline image processing & PNG/GIF encoding |
| **NumPy** (bundled in `runtime/`) | `2.5.5` (source supports `>=1.24.0`) | `BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0` | https://numpy.org | Vectorized chroma cutout, eye detection & mesh animation |
| **Microsoft Visual C++ Redistributable DLLs** | Bundled with CPython 3.13 Windows runtime | Microsoft Software License Terms (redistributable with Python runtime) | https://www.python.org | C runtime libraries required by CPython on Windows |

## 4. Development & Build Tools (Not Shipped in Runtime)

| Component | Scope | License | Upstream Project |
|---|---|---|---|
| **pytest** | Testing (`[dev]`) | `MIT` | https://docs.pytest.org |
| **setuptools** | Packaging (`[build-system]` / `[dev]`) | `MIT` | https://github.com/pypa/setuptools |
| **build** | Wheel/sdist builder (`[dev]`) | `MIT` | https://github.com/pypa/build |

## 5. External Tools Referenced in Documentation (Not Bundled)

- **Mousecape** (macOS `.cape` cursor loader): Third-party open-source project by Alex Zielenski (https://github.com/alexzielenski/Mousecape). Cursor Studio generates compatible `.cape` files and does **not** bundle Mousecape.

### Optional offline anime segmentation

The public RC20 portable build ships without model weights. The optional enhanced Windows build includes unmodified [skytnt/anime-seg isnetis.onnx](https://huggingface.co/skytnt/anime-seg/tree/493cb60893f47441b26ec4fb9a306bce9e342982) by SkyTNT under Apache-2.0 (models/Apache-2.0.txt), SHA-256 f15622d853e8260172812b657053460e20806f04b9e05147d49af7bed31a6e99. Microsoft ONNX Runtime is MIT licensed. See models/onnxruntime-LICENSE and models/onnxruntime-ThirdPartyNotices.txt in that build. No weights are included in the source distribution or Python wheel.
