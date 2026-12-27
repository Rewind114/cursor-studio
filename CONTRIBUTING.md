# Contributing to Cursor Studio

Thank you for your interest in contributing to **Cursor Studio**! Please read this guide before opening an issue or pull request.

## Core Design Principles

Every contribution must preserve these core commitments:

1. **Offline-First & Zero Lock-In**: Default `manual` mode must run 100% offline with zero API keys, zero Node.js, and zero GPU requirements.
2. **Explicit Confirmation for Side Effects**: Never automatically upload user images, invoke paid external APIs, overwrite existing user projects, or modify OS mouse/registry settings without explicit strict-boolean confirmation.
3. **Human Review Gates**: Preserve the 4 human confirmation gates (`planned`, `pilot_approved`, `static_approved`, `animated_approved`) for real user workflows.
4. **Minimal Core Dependencies**: Core runtime depends only on Python >= 3.10, `Pillow>=10.0.0`, and `numpy>=1.24.0`. Do not add heavy runtime dependencies without strong justification.
5. **Privacy & Asset Hygiene**: Never commit API keys, `.env` files, personal machine paths, third-party copyrighted art, or private user projects.

## Development Setup

```bash
# 1. Create and activate a virtual environment (Python 3.10 – 3.13)
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

# 2. Install Cursor Studio in editable mode with dev tools
pip install -e ".[dev]"

# 3. Verify installation and run the test suite
cursor-studio --version
pytest -q
```

## Build & Resource Sync Commands

```bash
# Verify canonical src/cursor_studio/data/ matches top-level presets/ & examples/
python scripts/sync_resources.py --check

# Sync after editing canonical presets or example assets
python scripts/sync_resources.py

# Build standard Python sdist & wheel
python -m build

# Build Windows x64 Portable Edition (Windows only, uses isolated build venv)
python scripts/build_portable.py --output-dir dist/portable_test
```

Run `python scripts/generate_brand_assets.py` from a clean source checkout to regenerate the five MIT examples, comparison figures, animated thumbnails and the local Demo Themes archive under `dist/rc10/`. This operation replaces generated brand files and can take several minutes. Simulated approvals are restricted to temporary synthetic samples. Never feed private artwork or an existing workspace to a fixture.

For local motion checks, use `python scripts/check_motion_quality.py --output qa_motion_sample` with an unused output directory and the editable package installed. Keep test output outside distributed files. When checking a built wheel, use a fresh environment from outside the source checkout and inspect `cursor_studio.__file__` before running tests.

## Repository Architecture

```text
cursor-studio/
├── src/cursor_studio/
│   ├── core/            # Image cutout, palette, pointer engine, 2D animator, .ani/.cape packagers, verifier, win_applier
│   ├── prompts/         # Bilingual ZH/EN prompt engine, external AI JSON validator, offline QA checker, task pack ZIP
│   ├── providers/       # manual (default), gemini, openai_compat, comfyui (with local/remote privacy controls)
│   ├── services/        # StudioService, export_service, TaskManager
│   ├── web/             # Zero-Node local HTTP server + static HTML/JS/locale files
│   ├── data/            # Canonical bundled presets/ and original demo examples/
│   ├── cli.py           # CLI entry point (delegates directly to StudioService)
│   ├── portable_app.py  # Windows standalone portable launcher
│   ├── schema.py        # 5-stage state machine, revision hashing, atomic manifest persistence
│   └── paths.py         # Dev / wheel / frozen portable resource resolution
├── scripts/             # Resource sync, brand showcase renderer, Windows portable builder
├── tests/               # Automated unit, security, regression, packaging, and recovery tests
└── docs/                # User guides, architecture, format specs, troubleshooting, showcase assets
```

## Extension Guides

### Adding an Image Provider
1. Subclass `ImageProvider` in `src/cursor_studio/providers/<name>.py`.
2. Implement honest `capabilities()` (`is_paid_api`, `requires_network`, `is_remote`, `target_host`, `requires_upload_confirmation`, `supports_reference_image`).
3. Never make passive outbound network calls inside `capabilities()` when `is_remote=True`.
4. Enforce strict `require_strict_bool_true(...)` for paid calls (`PaidConfirmationRequiredError`) and remote uploads (`ExternalUploadConfirmationRequiredError`).
5. Scrub secrets via `sanitize_secret_text()` in all errors, register the class in `providers/__init__.py`, and add offline mocked tests (never call live paid APIs in tests!).

### Adding an Animation Preset or Particle
1. Add motion presets and localized labels in `core/motion.py`. Implement the deformation in `MotionRig` and particle rendering in `core/live2d_animator.py`. Exercise both the default and manually marked paths.
2. Ensure seamless periodic looping at `t = 0` and `t = 1` (zero jump between last and first frame).
3. If existing states' rendered output changes, bump `ANIMATION_ENGINE_VERSION` in `core/live2d_animator.py` so stale Gate 4 approvals and dynamic caches invalidate cleanly.
4. Add bilingual labels to both `src/cursor_studio/web/static/locales/zh-CN.json` and `en-US.json`.

### Adding a Pointer Style
1. Define the new style in `src/cursor_studio/data/presets/pointer_styles.json` and run `python scripts/sync_resources.py`.
2. Implement its rendering rules in `src/cursor_studio/core/pointer_engine.py` and register it in `VALID_STYLES` (`prompts/engine.py`).
3. Add a test verifying hotspot bounds across all 17 states.

### Modifying the Web Workbench UI
- Keep the frontend **zero-Node.js** (vanilla HTML, CSS, ES6 JS) so anyone can run directly from Python or the Windows Portable Edition.
- Keep `src/cursor_studio/web/static/locales/zh-CN.json` and `en-US.json` 100% key-synchronized.
- Every `POST` request from the browser must go through `api()` (which attaches `X-Cursor-Studio-Token`).
- Always escape untrusted/user text with `escapeHtml()`.

## Pull Request Checklist

- [ ] `pytest -q` passes locally with zero skipped or weakened assertions.
- [ ] `python scripts/sync_resources.py --check` passes.
- [ ] All user-facing UI strings exist in both `zh-CN.json` and `en-US.json`.
- [ ] No real OS cursor settings were modified and no paid APIs were called in tests.
- [ ] No API keys, `.env`, local absolute paths, or third-party copyrighted images are included.
- [ ] Documentation updated for any changed CLI flags, workflows, or export formats.
