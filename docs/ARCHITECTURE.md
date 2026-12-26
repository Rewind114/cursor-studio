# Cursor Studio Architecture

Cursor Studio uses a single-source-of-truth layered architecture shared across the CLI, zero-Node.js local Web Workbench, and Windows Portable Edition (`CursorStudio.exe`).

```mermaid
flowchart TD
    CLI["CLI (cursor_studio.cli)"] --> SVC["StudioService + export_service + TaskManager"]
    WEB["Local Web Workbench (web/server.py + index.html + i18n.js)"] --> SVC
    EXE["Windows Portable App (portable_app.py)"] --> WEB
    SVC --> SM["5-Stage State Machine & Atomic Manifest (schema.py)"]
    SVC --> PR["Bilingual Prompt Engine, JSON Validator & Offline QA (prompts/)"]
    SVC --> PV["Pluggable Providers: manual / comfyui / gemini / openai_compat"]
    SVC --> CORE["Core Local Graphics & Packaging Engine (core/)"]
    CORE --> WIN["Windows 7-Tier cuRs .ani + Portable Pack Installer"]
    CORE --> MAC["macOS 44-ID HiDPI .cape (Mousecape)"]
    CORE --> STK["17-State Transparent PNG & 24-Frame GIF Stickers"]
    CORE --> VER["3-Tier Verifier (Generation / Structure / Win32 Runtime)"]
```

## Module Overview

- **`src/cursor_studio/schema.py`**: Strict 5-stage state machine (`init` → `planned` → `pilot_ready` → `pilot_approved` → `static_ready` → `static_approved` → `animated_ready` → `animated_approved` → `packaged` → `applied`), artifact revision hashing (`ANIMATION_ENGINE_VERSION`), explicit staleness invalidation, and atomic `project.json` writes with `.bak` auto-recovery.
- **`src/cursor_studio/services/studio_service.py`**: Orchestrates all project lifecycle operations under per-project re-entrant locks (`_project_lock`), incremental per-state build caches, and memoized eye-plan resolution.
- **`src/cursor_studio/services/export_service.py`**: Strict manifest-driven export audits, verified 17-state formal/draft sticker ZIP export, dist-file freshness guards, and One-Click Complete Windows Cursor Theme Pack ZIP bundling.
- **`src/cursor_studio/services/task_manager.py`**: Background thread worker with progress reporting, cooperative cancellation, and per-project mutual exclusion.
- **`src/cursor_studio/core/`**:
  - `palette.py`: Automatic character palette extraction and safe chroma-key color selection.
  - `chroma_extractor.py`: Flood-fill chroma background removal, spill suppression, outline preservation, and sprite-sheet slicing.
  - `pointer_engine.py` & `layout_engine.py`: 4 pointer styles, 6 decorative motifs, 5 character-to-pointer ratio presets (`A`–`E`), PointerOnly layout, and exact hotspot scaling.
  - `live2d_animator.py`: `ANIMATION_ENGINE_VERSION = "v2"`, 2-pass universal eye detector, IoU-checked closed-eye reference compositing, unified `resolve_blink_plan`, 24-frame premultiplied-alpha mesh deformer, and 2x-supersampled modular particles.
  - `win_packager.py` & `mac_packager.py`: Binary encoders for Windows 7-tier `cuRs` `.ani`, `Install.inf`, portable PowerShell/BAT installers, and macOS 44-ID `bplist00` `.cape`.
  - `verifier.py`: 3-tier verification (file inventory & hashes, full-frame PNG CRC32 + raster decode, and Windows `LoadCursorFromFileW` + `GetIconInfo` in-memory hotspot check).
  - `win_applier.py`: Transactional Windows cursor apply/restore with v2 registry metadata backup and automatic rollback.
- **`src/cursor_studio/prompts/`**: Bilingual (ZH/EN) prompt task cards, portable Task Pack ZIP builder, strict external AI JSON validator, and offline image quality checker (`40 MP` pixel cap).
- **`src/cursor_studio/providers/`**: Offline `manual` default plus optional `comfyui` (local/remote classification, zero passive remote probing, same-origin redirect guard), `gemini`, and `openai_compat`.
- **`src/cursor_studio/web/`**: Zero-dependency `ThreadingHTTPServer` with loopback-first binding, Host/Origin/Referer/Sec-Fetch-Site/session-token defenses, request size caps, and vanilla HTML/CSS/JS + JSON locale files.
- **`src/cursor_studio/paths.py` & `portable_app.py`**: Unified path resolution across editable checkouts, standard wheels, and PyInstaller frozen Windows builds.
