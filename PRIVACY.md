# Privacy Policy & Data Handling (`PRIVACY.md`)

Cursor Studio is designed from the ground up with an **offline-first, local-only default**. This document describes exactly how the software handles your images, project files, backups, network connections, and optional third-party AI adapters.

## 1. Default Offline Behavior (`manual` Mode)

- The default provider is `manual` (offline assisted mode).
- When running in `manual` mode, Cursor Studio performs **all image processing, background removal, 24-frame 2D procedural animation, `.ani` / `.cape` packaging, and sticker ZIP creation 100% locally on your machine**.
- Starting the local Web Workbench (`127.0.0.1`) or running CLI commands in `manual` mode **does not contact any external server**, **does not upload any image**, and **does not consume any API quota**.
- Cursor Studio contains **zero telemetry, zero analytics, zero crash reporting, and zero automatic update checks**.

## 2. Where Local Files Are Stored

- **Project workspace**:
  - In Python/CLI/dev installations: under `./projects/<project_name>/` (or the directory passed via `--projects-dir` / `CURSOR_STUDIO_PROJECTS_DIR`).
  - In the Windows Portable Edition (`CursorStudio.exe`): under `%LOCALAPPDATA%\CursorStudio\projects\<project_name>\` (separated from the app's `runtime/` folder so upgrading the portable app never overwrites your projects).
  - Inside a project folder: your source reference image (`source_ref.*`), generated prompt cards (`design_plan.md`, `pilot/`, `raw/`), extracted sprites (`stickers_static/`, `stickers_animated/`), previews (`previews/`), and exported themes (`dist/`).
- **Temporary upload files**:
  - Images uploaded through the local Web Workbench are decoded into temporary files prefixed with `cs_up_` in your OS temp directory and deleted automatically when the request finishes.
- **Windows OS cursor backups**:
  - When you explicitly confirm installing a Windows cursor theme (via CLI, Web Workbench, or a theme pack's `Install.bat`), Cursor Studio saves a backup of your previous Windows cursor registry values to `%LOCALAPPDATA%\CursorStudio\backup_previous_cursors.json` (overrideable via `CURSOR_STUDIO_STATE_DIR`).
  - This backup file contains only your Windows cursor scheme names and cursor file paths so that `Restore.bat` or `cursor-studio restore --confirm-system` can revert your cursors reliably.

### Copies, backups and sharing

- **My projects** shows local thumbnails and project information. Your browser stores favorites and appearance preferences locally. It can also hold unsaved animation drafts during a browser session. Clearing browser data may remove these preferences and drafts.
- A **source backup** includes a PNG copy of the reference image, available working images, project title, notes, poses, palette, eye marks, motion and layout settings. Copies and imported backups create new projects for review. Keep source backups private and retain your original folder for a complete archive.
- **Offline galleries** include the display title and rendered images. A **task pack** can contain reference images, prompts and pose artwork. Inspect the contents and confirm sharing rights before sending either file to anyone.
- Deleting a project does not remove separately downloaded ZIP files, imported copies or browser-stored preferences.

## 3. When Network Connections Occur

The workbench uses local browser requests. External image generation requires configuring and invoking an optional CLI adapter.

| Adapter | Default State | Connects to Network? | Uploads Your Images? | Required Explicit Authorization |
|---|---|---|---|---|
| `manual` (Default) | **Enabled** | **Never** | **Never** | None (100% offline) |
| `comfyui` (Loopback `127.0.0.1` / `localhost` / `::1`) | Disabled | Loopback only | Local node only | User configures `COMFYUI_URL` & `COMFYUI_WORKFLOW_PATH` |
| `comfyui` (Remote `COMFYUI_URL`) | Disabled | **Yes (Remote host)** | **Yes (to configured remote host)** | Never probed passively; requires explicit `confirm_external_upload=True` (`--confirm-upload`) |
| `gemini` | Disabled | **Yes (`generativelanguage.googleapis.com`)** | **Yes** | Requires `GEMINI_API_KEY` + explicit `confirm_paid=True` (`--confirm-paid`) and separate `--confirm-upload` when sending reference images remotely |
| `openai_compat` | Disabled | **Yes (configured `IMAGE_API_BASE`)** | **Yes (when `/images/edits` is enabled)** | Requires `IMAGE_API_KEY` / `OPENAI_API_KEY` + explicit `confirm_paid=True` (`--confirm-paid`) and separate `--confirm-upload` when sending reference images remotely |

- If you use external AI chat/image tools manually (by copying prompt cards or downloading a Task Pack ZIP), **you** control what you upload to those services; Cursor Studio itself never transmits your files to them.

## 4. API Keys & Configuration

- API keys are read strictly from environment variables or a local `.env` file (which is excluded from Git via `.gitignore`).
- Cursor Studio **never** writes API keys into `project.json`, exported cursor packs, task pack ZIPs, or Web UI HTML.
- Error messages returned by providers and the local Web API scrub common API key formats (`AIza...`, `sk-...`, `Bearer ...`) and active secret environment values before display.

## 5. Deleting Your Data & Reporting Issues Safely

- To remove a project permanently, delete its folder inside your `projects/` directory.
- To remove local Windows cursor backups (only after restoring your cursors if needed), delete `%LOCALAPPDATA%\CursorStudio\backup_previous_cursors.json`.
- When opening bug reports or community discussions, **never attach**:
  - `.env` files or API keys,
  - private or third-party copyrighted character art you do not have rights to share,
  - full `backup_previous_cursors.json` files or full local filesystem paths containing your OS username.
