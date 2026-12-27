# Changelog

All notable changes to Cursor Studio are documented in this file.

## [1.0.0rc10] — Local release candidate

- MotionRig v5 estimates landmarks from each sprite. It offers 40 movements plus a still-body option, five motion modes, separate eye controls and 25 decorative effects. New motions include a shoulder shrug, a wrist wave and a page gesture. Extra artwork is needed to reveal hidden details.
- The editor supports manual landmarks, region brushes, playback controls and undo/redo. Review suggested settings across the 17 states or exclude selected states from batch changes.
- Adjust the pointer and character layout, inspect the C-size preview and rebuild after layout changes.
- Preview background cleanup and cutting guides. Additional sheet layouts support 4 + 4 + 4 + 3, 12 + 3 and a single 17-pose sheet with a closed-eye reference. Pose and color comparisons can suggest targeted redraws.
- My projects adds search, sorting, favorites, source backups and copying. A separate offline gallery supports stepping through the animation without starting a server.
- The five original samples now include Ink Finch and Bit Bunny. Their source art and rendered examples are included under the project license.
- **Upgrade** — Keep a copy of the original workspace. Rebuild and review outdated static and animated previews before exporting. See [the upgrade guide](docs/WORKFLOW.md#upgrade). Windows install/restore and Mousecape playback still await physical device testing.

## [1.0.0rc9] — Local release candidate

- MotionRig v4 adds five reactions, four eye expressions and seven comic effects. Eye marks take priority over automatic detection.
- Eight pointer styles include writing tools, precision sights and busy indicators. Their animation keeps the click position fixed.
- Bilingual prompts emphasize expressive chest-up poses. A second eye detector looks for small irises and a new optional import switch removes enclosed green remnants.
- The offline workbench includes style previews, simpler verification results and an improved hotspot editor. The local gallery combines a 17-state grid, pointer-only mode, close-up carousel and light/dark backgrounds.
- Rebuild and review static and animated previews before repackaging older projects. Earlier artwork and manual eye marks are retained.

## [1.0.0rc8] — Local release candidate

- **Grounded 2D Motion Engine (`v3`) & Interactive Preview**: Replaced ad-hoc warps with `MotionRig` (periodic anchored displacement field with rigid head, follow-through sides, and zero-shift particle anchoring via `anchor_box`), staggered golden-ratio blink timings, and an interactive Step 4 motion editor with live in-memory APNG trial previews (`POST /motion-preview`) and per-state motion/strength/particle/blink controls.
- **Selectable Bilingual Pose Presets & Single-Language Prompts**: Added curated bilingual pose options (`poses.py`) persisted per project in `localStorage` without mutating approved artwork; prompt cards and task pack ZIPs follow the active UI language (`zh` / `en`).
- **Flexible Remaining-Sheet Layouts (`sheets.py`)**: Added 5×3 (`rest15`) and 3×3 + 3×2 (`rest9` + `rest6`) workflows that reuse the approved 2×1 pilot pair alongside the classic 3×2 (`sheet1`–`sheet3`) layout, with clean layout switching and `uses_blink_file()` isolation.
- **Compatibility & UX Polish**: Decoupled animation-only edits from Gate 1 design fingerprints (`design:` prefix with automatic legacy project migration), enforced strict validation on `state_patch`, kept eye-marker saves independent from unsaved motion drafts, fixed short B-frame loop-seam blinks, completed bilingual UI coverage across rework/eye/B-frame drawers, and excluded local `qa_*` folders from portability checks.

## [1.0.0rc7] — Local release candidate

- The new workbench opens with a picture picker and three animated demos. Project details appear after image selection. Optional controls stay collapsed.
- On Windows, the workbench reserves its port exclusively. The portable launcher checks the running process, version and interface revision before reopening a window.
- Authorization for a remote image transfer is independent of authorization to spend credits.
- Animated sticker downloads verify each GIF against its build digest. Rebuild and review older animations once.
- The Windows theme installer checks all 17 cursor paths when restoring legacy backups.
- English review and system prompts, Chinese installation guides, and mobile downloads have been updated.
- Packages include project, asset and third-party notices. Manual candidate builds check the selected commit and optional tag before either platform builds.

## [1.0.0rc6] — Open-Source & Productization Candidate

### Fixed (Core Reliability)
- **Unified animation engine version (`ANIMATION_ENGINE_VERSION = "v2"`)**: Shared across animation preview, animation cache, Gate 4 revision fingerprints, dual-platform packaging cache, and export verification. Upgrading older projects with different rendered animation frames now reliably invalidates stale Gate 4 approvals without invalidating unchanged static caches.
- **Deadlock-free stage rollback & upgrade path**: Rebuilding animation on upgraded `animated_approved`, `packaged`, or `applied` projects now transitions cleanly to `animated_ready` for Gate 4 re-approval while preserving `last_applied` history and untouched static approvals.
- **Strict 17-state sticker ZIP integrity & formal gate enforcement**: Extracted `export_service.py`; sticker ZIP exports now pack ONLY the exact 17 manifest-tracked files (excluding `draft.*` and stray files), verify every PNG/GIF decodes cleanly via Pillow, hold the per-project lock during export, enforce formal Gate 3 / Gate 4 approval, and separate unapproved preview drafts (`?draft=1` → `*_DRAFT_unapproved.zip`).
- **Unified eye readiness parity & caching**: Eye summary, eye annotator, and 256px/320px animation renderers share `resolve_blink_plan`, report 7 explicit reason codes, reject misaligned closed-eye references consistently, and memoize per-file results for snappy UI response.

### Added (Product, Security & Open-Source)
- **Windows x64 Zero-Install Portable Edition (`CursorStudio.exe`)**: Reproducible PyInstaller `--onedir` build (`scripts/build_portable.py`), auto port-conflict fallback, single-instance reuse, explicit browser shutdown, Unicode/space/apostrophe path safety, and separated `%LOCALAPPDATA%\CursorStudio\projects` user workspace.
- **One-Click Complete Windows Cursor Theme Pack ZIP**: Download a single self-contained archive (`Install.bat`, `Restore.bat`, `README.txt`, `Preview.png`, `SHA256SUMS`, `scripts/installer.ps1`, `cursors/<Scheme>/`) with persistent backup at `%LOCALAPPDATA%\CursorStudio\backup_previous_cursors.json`, SHA-256 preflight, and atomic rollback.
- **Full Simplified Chinese & English Workbench i18n**: Modular zero-Node localization (`locales/zh-CN.json`, `locales/en-US.json`, `i18n.js`), novice 4-path onboarding guide, plain-language review labels, and light/dark preview backdrop toggles.
- **Local Web & ComfyUI Privacy Hardening**: Loopback-only default bind (`--allow-remote` required otherwise), `Host` header validation, browser `Origin`/`Referer`/`Sec-Fetch-Site` + per-session `X-Cursor-Studio-Token` CSRF defense, 48 MB request cap, 40 MP decompression-bomb pixel cap, secret redaction, strict local vs. remote `COMFYUI_URL` classification with zero passive remote probing, same-origin redirect enforcement, and separate `--confirm-upload` authorization.
- **Original Open-Source Brand Visuals & 3 Demo Mascots**: Original SVG/PNG/ICO logo, Sunny Fox, PixelBot, and Misty Leaf procedural mascots, real software-rendered showcase visuals, and canonical resource sync verification (`scripts/sync_resources.py`).
- **Complete Open-Source Documentation & GitHub Templates**: Bilingual READMEs, `PRIVACY.md`, `SECURITY.md`, `ASSETS_LICENSE.md`, `THIRD_PARTY_NOTICES.md`, `CODE_OF_CONDUCT.md`, `ROADMAP.md`, `docs/` guides, Issue/PR templates, least-privilege 12-job CI workflow, and manual-only release workflow.

## [1.0.0rc5]

- Added 2-pass face-enclosed dark-iris eye detector and IoU-guarded closed-eye reference compositing (`raw/blink_Normal.png`).
- Added 17-state eye readiness summary, standalone sticker ZIP downloads, and improved Web Workbench stage guidance.

## [1.0.0rc4]

- Improved Web Workbench preview ordering, monotonic hotspot preview requests, static/animated script separation, and error rendering.

## [1.0.0rc3]

- Hardened portable PowerShell installer with embedded per-file length/SHA-256 checks, strict 32-bit unsigned `REG_DWORD` backup validation, and cross-version INF/ZIP cache refresh.

## [1.0.0rc2]

- Stabilized transactional Windows installer v2 metadata preservation (registry existence & value kind) and atomic rollback.

## [1.0.0rc1]

- Pivoted to open, AI-platform-agnostic `manual`-first workflow with bilingual prompt task cards, portable Task Pack ZIP, external AI JSON validator, local offline QA checker, direct 17-state sprite import, and optional B-frame import.
- Established 5-stage human-gated state machine, incremental packaging cache, 7-tier `cuRs` PNG-in-CUR `.ani`, 44-ID macOS `.cape`, and 3-tier verification.
