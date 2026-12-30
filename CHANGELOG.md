# Changelog

All notable changes to Cursor Studio are documented in this file.

## [1.0.0rc20] — Release candidate

- Preview looping animations in the gallery, pause them or use the system reduced-motion preference.
- Download original themes and adjust individual states in editable copies. Portable drafts keep key poses and use standard interpolation when RIFE is unavailable.
- Merge bundled and local editions. Package explicitly selected themes without original reference images or backup files.

- Support 2–12 PNG drawings per state and a local RIFE breakdown mode with timing based on face, grip and whole-pose changes.
- Preserve prior animation modes and transparent 4×2 import.

## [1.0.0rc19] — Local candidate

- Opt-in RIFE performance engine with six independently composited side locks, grip patches and anticipation / recovery beats. Existing animation modes retain their original render settings.

## [1.0.0rc18] — Local candidate

- Select RIFE grip tracking and hair dynamics for new pose tracks. Existing RC17 tracks retain their original timing.
- Motion-weighted periodic timing, bidirectional contact patches, six damped hair guides and hand/prop exclusion masks.

## [1.0.0rc17] — Local candidate

- Import a transparent 4×2 key pose sheet per state or use registered PNG files.
- Choose standard interpolation or a hash-verified local RIFE 4.22 Lite model. Dual matte inference preserves alpha. Hand and prop masks limit secondary hair movement. Model weights are separate.

## [1.0.0rc16.post1] — RC16.1 local candidate

- Preserve extended blink cycles in Windows ANI, Mousecape, the preview grid and offline gallery.
- Choose any of 51 performances in the editor or the pose library. The current state’s three suggestions appear first.
- Drive supported irises from the body timeline, respecting eye protection and manual overrides.
- Invalidate previous animation caches. Rebuild animated exports for existing projects.

## [1.0.0rc16] — Local release candidate

### Fixed
- **Multi-Scale Eye Detection & Occlusion-Aware Pairing (`EYE_PIPELINE_VERSION = "v6"`)**: Resolved scale-dependent `already_closed` misdetection on tilted/bangs-grazed open eyes via 256/384/512 px multi-scale consensus, scale-normalized candidate filtering, photometric hair-edge protection, and calibrated non-saturated confidence (`0.00–0.95`).
- **Zero-Residual Eye Closing & Crisp Eyelashes**: Connected iris/pupil/sclera orbit capture plus dynamic eyelid visibility masking eliminates lower-iris color residuals at `openness = 0.00` and eliminates half-blink double-lash blur while preserving bangs, eyebrows, and cheek blush.
- **Non-Mechanical Natural Blink Rhythm & Compact Windows `.ani` `seq ` Encoding**: Added time-based multi-second natural blink cycles (3.2–5.0 s intervals with deterministic per-state variation) and standard Windows RIFF ACON `seq ` (`flags = 3`, `AF_ICON | AF_SEQUENCE`) SHA-256 frame deduplication with full verifier and WinAPI `LoadCursorFromFileW` validation.
- **Complete 17-State Pointer Theme Unification (`POINTER_VERSION = 5`)**: Unified all 12 sculpted themes across all 17 cursor states (`Text`, `Unavailable`, `Vertical`, `Horizontal`, `Diagonal1`, `Diagonal2`, `Move`, `Alternate`, `Link`, `Pin`, `Person`, `Busy`, `Precision`, `HandWriting`), achieving zero exact pixel duplicates across all 20×17×6 = 2,040 static combinations with small-size adaptive outline weighting for 32 px/48 px readability.

### Added
- **Hierarchical Whole-Body Performance Director & 51 Distinct State Recipes (`ANIMATION_ENGINE_VERSION = "v7"`)**: 8-beat phased action envelopes (`initial → anticipation → impulse → apex → hold → follow-through → settle → return`), gaze-leads-head causality, Fourier-space analytical periodic damped-spring hair/accessory secondary motion (root-locked, zero loop seam), rigid hand-prop coupling, subtle detected eyebrow/mouth coordination, and 17×3 = 51 kinetically distinct state choreographies with plain-language recommendations.
- **External AI Motion Keyframe Workflow ("让动作更丰富" / "Make Motion Richer")**: Precision localized prompts, targeted mask packs, automatic scale/alignment/face-consistency validation with rework prompts, and regional flow-assisted interpolation.
- **Character-to-Pointer Art Matcher**: Extracts character hair/outfit/accent/outline/iris traits to recommend Top 3 pointer themes and 5 contrast-checked palettes (advisory only), plus 5 layout modes and full 17-state preview in the Web Pointer Gallery.
- **Tightened Eye Quality Auditor & 11-Case Negative Control Suite**: Rejects disabled eye animation, extra fake lash lines, forehead skin patches, eye drift, closed iris residual, abrupt half-blink snaps, erased bangs, detached props, body jumps, hotspot drift, and duplicate pointer themes.

## [1.0.0rc15] — Local release candidate

### Rebuilt Eye Animation Architecture (`core/eyes/`, `ANIMATION_ENGINE_VERSION = "v6"`)
- **Semantic Layered Eye Engine (`EYE_PIPELINE_VERSION = "v5"`)**: Replaced legacy flat-oval blink covering with `EyeRig` analysis, topological hairline-seeded bangs/eyebrow/prop protection masks, 2D Laplace harmonic gradient-preserving local skin reconstruction, and continuous upper/lower eyelid sweep kinematics preserving original lash tone and eye texture.
- **Unified Static-Before-Body Coordinate Pipeline**: Decoupled continuous non-linear `EyeTimeline` (asymmetric Bezier close/hold/open across 24/32/48/60 frames and arbitrary FPS) from body keyposes and unified rendering across normal mode, doll mode (`doll_motion.generate_frames()`), Web trial preview, GIF, Windows `.ani`, and macOS `.cape`. Eliminated RC14's floating dark arcs, peach oval patches, bangs erasure, and single-keypose optical-flow snap.
- **14 Natural Eye Expressions & Confidence-Gated Safe Protection**: Added 14 expressions (`natural`, `slow`, `fast`, `double`, `wink_left`, `wink_right`, `happy_closed`, `squint`, `drowsy`, `focus`, `look_lr`, `slight_gaze`, `surprised`, `original`) with gaze orbit clamping and strict Tier-4 protection (preserves original artwork pixel-for-pixel on already-closed, winking, occluded, glasses, side-profile, or tiny-eye sprites).
- **Optional AI Closed-Eye Keyframe Workflow ("Make Blinking Natural")**: Added 4 bilingual local-edit prompt templates (`closed`, `happy_closed`, `wink`, `half_closed`), single-state & batch mask + 4× zoom ZIP packs, strict silhouette/non-eye drift validation, local eye-only fusion, and multi-keyframe eyelid-sweep interpolation (`open + closed`, `open + half + closed`, sequential).
- **Smart 17-State Pixel-Aware Expression Matching & Caching**: State recommendations combine 17-state cursor semantics with actual sprite pixel inspection; thread-safe `EyeRig` LRU cache cuts warm eye analysis from ~203 ms to <1 ms and lowers peak Python heap memory.

### Modular 20-Style Pointer Art System (`core/pointers/`, `POINTER_VERSION = 4`)
- **12 Sculpted Original Pointer Silhouettes (20 Total Styles)**: Retained all 8 legacy styles and added 12 genuinely distinct geometric pointer silhouettes (`star_wand`, `quill_pen`, `ice_crystal`, `cat_paw`, `ribbon_bow`, `petal_elf`, `knight_dagger`, `crescent_star`, `folding_fan`, `mecha_drone`, `ghost_flame`, `candy_cream`) unified across all 17 cursor states at 32–256 px with locked hotspots.
- **Composable Pointer Layers**: Added 16 new vector motifs (23 total including `none`), 7 surface materials (`matte`, `glossy`, `crystal`, `metallic`, `neon_glow`, `watercolor`, `pixel`), and 11 hotspot-locked pointer micro-motions (with full disable and low-motion support).
- **Web Workbench UX Upgrades**: Added categorized visual Pointer Gallery modal (8 categories, light/dark backdrop, 32–128 px preview, live character composite, collapsible modular customizer) and upgraded Step 4 Eye Studio (`0.25×` slow motion, face zoom, plain-language degradation banners, drag-to-reposition eye annotator, and AI closed-eye keyframe modal).
- **Upgrade**: Prior RC14 animations automatically invalidate stale Gate 4 approvals without deleting files; rebuild and review animations before repackaging. Existing 8 legacy styles remain 100% compatible.

## [1.0.0rc14] — Local release candidate

- Preview and generate editable key poses from local motion recipes, refine motion regions and export transparent art.
- Existing animation tracks remain unchanged until explicitly replaced.

## [1.0.0rc13] — Local release candidate

- Optional performance mode with automatic motion regions, articulated arms, secondary motion and gesture timing.
- Review recommendations, adjust the loop duration or supply registered transparent key poses. Previous project animation settings are retained.

## [1.0.0rc12] — Local release candidate

- Offline anime cutouts with optional verified ISNet weights, improved portrait edges and adaptive contrast on dark desktops.
- Compare full figure, portrait and source before creating a project. Existing projects keep their original artwork.

## [1.0.0rc11] — Local release candidate

- Added local reference checks, portrait framing, two-point corrections and a choice of the original or a transparent portrait.
- Quick mode maps the selected eyes through each pose and carries them through project backup and restore. Existing works retain their framing.
- Portrait boundaries are estimates. Review them before using the result, especially on complex scenes.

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
