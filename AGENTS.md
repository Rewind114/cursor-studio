# AGENTS.md — Optional AI Agent Collaboration Guide for Cursor Studio

> **Note**: Cursor Studio is completely open and **AI-platform-agnostic** ("use whatever AI you already have"). Ordinary users do **not** need any specific IDE, AI Agent, or API key—they can use the standalone zero-Node local Web Workbench (`python -m cursor_studio ui`) or CLI with any chat/image AI. This file is an optional playbook for users who choose to drive the CLI from an AI coding/multimodal agent.

## Golden Rules (Mandatory)
1. **Default to offline `manual` mode**: Never upload user images to external services, call paid APIs, or spend API credits without explicit user approval. Require `--confirm-upload` for remote image transfers and `--confirm-paid` separately for billable requests.
2. **Never bypass human confirmation gates**: Always pause and get explicit user confirmation at Gate 1 (`planned`), Gate 2 (`pilot_approved`), Gate 3 (`static_approved`), and Gate 4 (`animated_approved`).
3. **Never overwrite existing projects or modify OS settings silently**: Overwriting existing projects requires explicit `--overwrite`; applying/restoring Windows cursors or toggling experimental `softcursor` requires explicit `--confirm-system`.
4. **Never hardcode absolute machine paths**: Keep all project paths relative and portable.

## Standard 5-Stage Agent / CLI Workflow

### Stage 0 — Initialize, Optional Character Analysis JSON & Design Plan (Gate 1)
1. Run `python -m cursor_studio init <project_name> --image <path_to_user_image>`
2. Optionally inspect the reference image (or let the user run the bilingual prompt from `python -m cursor_studio prompts <project_name>`) and import validated JSON via:
   `python -m cursor_studio import-analysis <project_name> --file <analysis.json>`
3. Optionally export a portable ZIP task pack (`python -m cursor_studio task-pack <project_name>`).
4. Present `design_plan.md` to the user. **STOP and wait for Gate 1 confirmation**, then run:
   `python -m cursor_studio approve <project_name> --stage planned`

### Stage 1 — Style Pilot: 2x1 Anchor Sheet (Gate 2)
1. Export/print bilingual pilot prompt (`python -m cursor_studio prompts <project_name>` or `python -m cursor_studio pilot <project_name>`).
2. Import & inspect local QA + 48/64px light/dark preview:
   `python -m cursor_studio pilot-import <project_name> --sheet <pilot_sheet_path>`
3. Show `pilot/pilot_preview.png` and local QA score to the user. **STOP and wait for Gate 2 confirmation**, then run:
   `python -m cursor_studio approve <project_name> --stage pilot_approved`

### Stage 2 — Full 17-State Static Pack (3x2 Sheets, Direct 17-Sprite Import, or Offline Quick Mode) (Gate 3)
1. Use any of these paths:
   - **Manual 3x2 batches**: import `sheet1..3` with `static-import` (runs automatic validation, cutout slicing, and local QA).
   - **Direct existing 17 sprites**: `python -m cursor_studio import-sprites <project_name> --dir <17_sprites_dir>`
   - **Single-image offline synthesis**: start with `python -m cursor_studio quick <image> --name <project_name>` at Stage 0. After each explicit human approval, use `python -m cursor_studio quick-next <project_name>` once to generate the next review artifact or the final package. The same applies to `demo`. See [the step-by-step guide](docs/WORKFLOW.md#单图与示例的逐步确认).
   - **Targeted single-state rework**: run `python -m cursor_studio qa <project_name> --kind state --state <N>` for targeted rework prompt, replace with `replace-state`, then rebuild.
2. Run `python -m cursor_studio static-build <project_name>` and inspect `previews/static_grid.png` + `previews/real_size_qa.png`.
3. **STOP and wait for Gate 3 confirmation**, then run:
   `python -m cursor_studio approve <project_name> --stage static_approved`

### Stage 3 — 24-Frame Live2D Animation & Optional Action B-Frames (Gate 4)
1. Optionally import enhanced action B-frames:
   `python -m cursor_studio import-bframe <project_name> --state Busy --image <bframe.png>`
2. Run `python -m cursor_studio animate <project_name>`.
3. Present `previews/animated_preview.gif` and `preview.html`. **STOP and wait for Gate 4 confirmation**, then run:
   `python -m cursor_studio approve <project_name> --stage animated_approved`

### Stage 4 — Dual-Platform Packaging, 3-Tier + Freshness Verification & Optional Apply
1. Package requested presets (`A`–`E`) and platforms (`windows`, `macos`):
   `python -m cursor_studio package <project_name> --presets C --platforms windows macos --mode animated` (or `--mode static`)
2. Verify strictly across Generation, Freshness, Structure (full-frame PNG CRC32), and OS Runtime (Windows `LoadCursorFromFileW` + `GetIconInfo` in-memory hotspot):
   `python -m cursor_studio verify <project_name>`
3. Only after explicit user confirmation, apply on Windows:
   `python -m cursor_studio apply <project_name> --preset C --mode animated --confirm-system`
