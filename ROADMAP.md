# Cursor Studio Roadmap

> **Note:** Items listed under `V1.1` and `Future Exploration` are directional ideas, not formal commitments or implemented features.

## V1.0 local candidate (`1.0.0rc10`)

Focus: reliability, safety, beginner usability, open-source readiness, and dual-platform packaging.

- [x] Offline-first, AI-platform-agnostic 5-stage workflow with 4 human confirmation gates
- [x] Single-image offline synthesis mode & built-in original demo mascots
- [x] Bilingual (ZH/EN) prompt task cards, portable Task Pack ZIP, external AI JSON validator, and local QA
- [x] 17-state Windows 7-tier `cuRs` PNG-in-CUR `.ani` & macOS 44-ID Mousecape `.cape` packagers
- [x] MotionRig v5 with manual landmarks, brush masks, motion recommendations and per-state locks
- [x] Configurable pointer size and character position, adjustable sheet guides and local pose checks
- [x] Source backup import, offline galleries and five original example themes
- [x] Standalone transparent PNG and 24-frame transparent GIF sticker exports with strict gate & freshness checks
- [x] One-click Complete Windows Cursor Theme Pack ZIP (`Install.bat` / `Restore.bat` + persistent backup + SHA-256 preflight + rollback)
- [x] Zero-Node.js bilingual (ZH/EN) Web Workbench with local CSRF/Host/size hardening
- [x] Windows x64 zero-install Portable Edition (`CursorStudio.exe`)
- [ ] Real-machine isolated Windows install/restore verification (awaiting owner authorization)
- [ ] Real-machine macOS Mousecape visual & apply verification (awaiting macOS hardware)
- [ ] Remote 12-job GitHub Actions CI matrix verification & formal `1.0.0` release sign-off

## V1.1 (Planned Post-V1.0 Enhancements)

- Additional UI languages (e.g. Japanese, Korean, Traditional Chinese)
- Additional procedural motion presets and particle styles
- More layout presets for very small pointers and unusual proportions
- Further modularization of `StudioService` into dedicated stage services
- Expanded automated visual regression benchmarks across diverse art styles

## Future Exploration (Uncommitted Ideas)

- Native Linux XCursor (`.xcur`) export and theme installer
- User-customizable animation keyframe presets (JSON-driven)
- Optional community theme pack guidelines and showcase gallery
- Batch multi-character theme generation helpers
