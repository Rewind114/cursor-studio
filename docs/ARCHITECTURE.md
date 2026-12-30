# Cursor Studio architecture

The command line and the local workbench call the same Python services. The portable Windows launcher starts that workbench with bundled Python, Pillow and NumPy. Paths below are relative to `src/cursor_studio/`.

```mermaid
flowchart TD
    CLI["cli.py"] --> SVC["StudioService"]
    EXE["portable_app.py"] --> HTTP["web/server.py"]
    HTTP --> JOB["TaskManager"]
    HTTP --> SVC
    JOB --> SVC
    SVC --> M["ProjectManifest"]
    SVC --> ART["Prompts, import and image QA"]
    SVC --> RIG["Landmarks, motion and eyes"]
    SVC --> LAYOUT["Pointer rendering and composition"]
    SVC --> EXPORT["Previews, stickers and native formats"]
    EXPORT --> CHECK["File, freshness and runtime checks"]
    HTTP --> LIB["Source backups and offline galleries"]
```

## Projects and review

- `paths.py` resolves runtime resources separately from writable project data. Canonical presets and examples live in `data/`. The repository mirrors those directories for users of the source checkout.
- `schema.py` stores `project.json` with a backup copy. A normal animated project goes through `init`, `planned`, `pilot_ready`, `pilot_approved`, `static_ready`, `static_approved`, `animated_ready`, `animated_approved` and `packaged`. A static package can follow `static_approved` directly. `applied` records a separately confirmed Windows operation.
- An approval belongs to a specific revision of the design or preview. `ProjectManifest.is_gate_valid` also checks earlier approvals. The project stage alone is insufficient to authorize export. Old workspaces should be copied and checked as described in [Upgrades](WORKFLOW.md#upgrade).
- `services/studio_service.py` coordinates per-project reentrant locks, review and incremental builds. `services/task_manager.py` runs background work with progress callbacks and cooperative cancellation. `advance_quick` processes one previously approved step at a time.
- `services/library.py` builds a private source ZIP with a controlled list of PNGs and `work.json`. The importer checks names, payload sizes, images and settings before transferring a staged project to a new folder. The restored workspace starts at `init`. Copying a project uses the same path. Old approvals, builds and generated HTML are excluded.

## From source art to poses

The default `manual` provider leaves generation to the user. Optional CLI adapters live under `providers/`. Authorization for a paid call and authorization to transfer a reference to a remote service are separate checks.

`prompts/poses.py` supplies bilingual pose choices. `prompts/engine.py` builds task cards, and `prompts/task_pack.py` assembles prompts and available references. Workbench exports follow the selected language. `sheets.py` defines the row-major state IDs, pilot reuse and closed-eye cell shared by prompt generation, image checks and slicing. A closed-eye cell never adds an eighteenth cursor.

`core/palette.py` estimates colors. `core/chroma_extractor.py` handles background removal and slicing. `core/materials.py` uses alpha projections to find gaps, validates guide positions and compares low-resolution silhouette and color features. Similarity warnings support manual review. They cannot determine character identity or distinguish all intentional variations.

## Coordinates, motion and preview

| Data | Coordinate space | Owner |
|---|---|---|
| Landmarks and brush paths | Fractions of the full untrimmed image, with left and right from the viewer's perspective | `core/rig.py` |
| Legacy eye overrides and blink decisions | Canonical 256 × 256 sprite, scaled to the output | `core/live2d_animator.py` |
| Character placement | Preset geometry on a 256 px master plus per-state scale, position and gap | `core/layout_engine.py` |
| Pointer hotspot | Local pointer coordinates scaled to the pointer box, independent of character motion | `core/pointer_engine.py`, `core/layout_engine.py` |
| Offline motion tracks | Vertical strips with one 192 × 192 tile per frame | `services/gallery.py` |

`core/rig.py` estimates control points from alpha bounds, row profiles and available eye positions. Confidence values express heuristic reliability. These estimates are approximate on unusual silhouettes. `core/motion.py` validates settings and applies a periodic displacement mesh. Hair and motion brush weights influence local motion, prop and protected areas follow a shared displacement within each painted region, and fixed areas suppress movement. A slope limit reduces excessive deformation. Large pose changes require additional artwork.

`resolve_blink_plan` respects the blink switch and manual eye marks. For eligible styles it checks an aligned closed-eye image before relying on detected eyes alone. The editor and export use this shared decision. `ANIMATION_ENGINE_VERSION` tracks rendered changes independently of the package version. The editing lock is omitted from render settings so a lock change alone can leave cached frames intact.

`web/static/animation-editor.js` manages per-state drafts, undo/redo, playback and batch review. A motion trial can return an in-memory APNG and a frame atlas. The application saves approved edits separately from a preview request. `web/static/materials.js` handles cut previews. `web/static/library.js` handles the project list, layout controls and gallery download.

## Export boundaries

- `core/preview_builder.py` creates the local gallery page and preview images. `services/gallery.py` generates a fresh `index.html` and re-encodes the required images for offline sharing. Static review is required. Animation tracks are included when the animated output is approved and current. The exported title and images are visible to recipients.
- `services/export_service.py` checks project revisions, complete state sets and file integrity before formal sticker or Windows pack downloads. Draft stickers are separate.
- `core/win_packager.py` and `core/mac_packager.py` encode Windows ANI and Mousecape themes. See [Format specifications](FORMAT_SPECS.md) for IDs, sizes and hotspot conversions. `core/verifier.py` checks structure and PNG data. On Windows, in-memory loading can also inspect the native cursor hotspot. This check leaves desktop settings unchanged.
- `core/win_applier.py` handles separately confirmed system changes. The Windows theme pack contains its own installer and restore scripts. [Windows recovery](INSTALL_WINDOWS.md) describes backup scope and limits.

## Local web boundaries

`web/server.py` defaults to loopback, validates browser request headers, limits request sizes and checks the session token on writes. The frontend is packaged HTML, CSS, JavaScript and local assets. No Node.js process is required. See [Privacy](../PRIVACY.md) and [Security](../SECURITY.md) before adding a new upload, download or adapter.
