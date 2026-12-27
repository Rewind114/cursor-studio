"""Standard CLI for Cursor Studio (reuses StudioService; zero business logic duplication)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, List, Optional

from cursor_studio import __version__
from cursor_studio.prompts import AnalysisValidationError, ImageValidationError
from cursor_studio.providers.base import (
    ExternalUploadConfirmationRequiredError,
    PaidConfirmationRequiredError,
    ProviderAPIError,
)
from cursor_studio.prompts.engine import VALID_STYLES
from cursor_studio.schema import HUMAN_GATE_STAGES, STAGES, StageTransitionError
from cursor_studio.services import StudioService
from cursor_studio.sheets import SHEETS


def _print_result(obj: Any, as_json: bool) -> None:
    if as_json:
        print(json.dumps(obj, indent=2, ensure_ascii=False))
        return
    print(json.dumps(obj, indent=2, ensure_ascii=False))


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="cursor-studio",
        description="Cursor Studio — Portable 1-image to 17-state Windows (.ani) & macOS (.cape) cursor & sticker workflow.",
    )
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    p.add_argument("--projects-dir", type=Path, default=None, help="Optional custom projects workspace directory")
    p.add_argument("--json", action="store_true", help="Output structured JSON")
    sub = p.add_subparsers(dest="cmd", required=True)

    # providers
    sub.add_parser("providers", help="List available image generation backends and capability declarations")

    # list / status
    sub.add_parser("list", help="List all projects in the projects workspace")
    sp_st = sub.add_parser("status", help="Show stage, counts, and asset status for a project")
    sp_st.add_argument("project")

    # Stage 0: init
    sp_init = sub.add_parser("init", help="Stage 0: Initialize project & generate design plan from 1 image")
    sp_init.add_argument("project")
    sp_init.add_argument("--image", type=Path, required=True)
    sp_init.add_argument("--title", default=None)
    sp_init.add_argument("--style", default="chibi_bold", choices=list(VALID_STYLES))
    sp_init.add_argument("--motif", default="star", choices=["star", "wheat", "paw", "petal", "diamond", "dot"])
    sp_init.add_argument("--provider", default="manual", choices=["manual", "gemini", "openai_compat", "comfyui"])
    sp_init.add_argument("--notes", default="")
    sp_init.add_argument("--fps", type=int, default=12)
    sp_init.add_argument("--frames", type=int, default=24)
    sp_init.add_argument("--opaque-gif", action="store_true", help="Use opaque background for animated sticker GIFs instead of transparent")
    sp_init.add_argument("--overwrite", action="store_true", help="Explicitly overwrite an existing project with the same name")

    # approve / rollback
    sp_app = sub.add_parser("approve", help="Approve a human confirmation gate")
    sp_app.add_argument("project")
    sp_app.add_argument("--stage", required=True, choices=sorted(HUMAN_GATE_STAGES))

    sp_rb = sub.add_parser("rollback", help="Rollback project stage without deleting recoverable assets")
    sp_rb.add_argument("project")
    sp_rb.add_argument("--to", required=True, choices=STAGES)
    sp_rb.add_argument("--reason", default="")

    # Stage 1: pilot & pilot-import
    sp_pi = sub.add_parser("pilot", help="Stage 1: Generate or export style-pilot prompt (1-2 key poses)")
    sp_pi.add_argument("project")
    sp_pi.add_argument("--provider", default=None)
    sp_pi.add_argument("--confirm-paid", action="store_true", help="Explicit confirmation for paid external image APIs")
    sp_pi.add_argument("--confirm-upload", action="store_true", help="Explicit confirmation for uploading reference images to a remote server")
    sp_pi.add_argument("--no-fallback", action="store_true", help="Fail instead of downgrading unavailable provider to manual")

    sp_pii = sub.add_parser("pilot-import", help="Stage 1: Import pilot sheet & render 48/64px light/dark preview")
    sp_pii.add_argument("project")
    sp_pii.add_argument("--sheet", type=Path, required=True)
    sp_pii.add_argument("--cols", type=int, default=2)
    sp_pii.add_argument("--rows", type=int, default=1)

    # Stage 2: static-prepare / static-import / replace-state / static-build
    sp_sp = sub.add_parser("static-prepare", help="Stage 2: Export prompts or generate 3x2 static sprite sheets (resumable, auto-slices)")
    sp_sp.add_argument("project")
    sp_sp.add_argument("--provider", default=None)
    sp_sp.add_argument("--confirm-paid", action="store_true")
    sp_sp.add_argument("--confirm-upload", action="store_true", help="Explicit confirmation for uploading reference images to a remote server")
    sp_sp.add_argument("--no-fallback", action="store_true")

    sp_si = sub.add_parser("static-import", help="Import classic, 4+4+4+3, 9+6, 12+3, 15 or all 17 poses")
    sp_si.add_argument("project")
    sp_si.add_argument("--sheet-key", required=True, choices=list(SHEETS))
    sp_si.add_argument("--sheet", type=Path, required=True)

    sp_rep = sub.add_parser("replace-state", help="Single-state rework: replace one state (1..17 or key) cleanly")
    sp_rep.add_argument("project")
    sp_rep.add_argument("--state", required=True)
    sp_rep.add_argument("--image", type=Path, required=True)

    # Open AI-agnostic prompt cards, task pack ZIP, visual analysis JSON, direct 17-state import, B-frame & QA
    sp_pc = sub.add_parser("prompts", help="Export/print bilingual (ZH+EN) AI prompt task cards for any AI platform")
    sp_pc.add_argument("project")
    sp_pc.add_argument("--rework-state", default="Normal")
    sp_pc.add_argument("--bframe-state", default="Busy")
    sp_pc.add_argument("--feedback", default="")

    sp_tp = sub.add_parser("task-pack", help="Export complete portable creative task pack ZIP (all ZH/EN prompts + references)")
    sp_tp.add_argument("project")

    sp_ia = sub.add_parser("import-analysis", help="Validate & import external AI character visual analysis JSON")
    sp_ia.add_argument("project")
    sp_ia.add_argument("--file", type=Path, required=True)

    sp_is = sub.add_parser("import-sprites", help="Directly import 17 existing sticker images from a directory")
    sp_si.add_argument("--cuts", choices=("auto", "fixed"), help="Find clear gutters or split equally")
    for parser in (sp_si, sp_is):
        parser.add_argument("--cleanup", choices=("gentle", "standard", "strong"), default="standard")
        parser.add_argument("--clean-green", action="store_true", help="Clear tiny enclosed green screen remnants")
    sp_is.add_argument("project")
    sp_is.add_argument("--dir", type=Path, required=True)
    sp_is.add_argument("--prepare-pilot", action="store_true", help="Also generate Stage 1 pilot preview from imported #01/#04")

    sp_ib = sub.add_parser("import-bframe", help="Import an enhanced action B-frame image for Stage 3 animation")
    sp_ib.add_argument("project")
    sp_ib.add_argument("--state", required=True)
    sp_ib.add_argument("--image", type=Path, required=True)

    sp_qa = sub.add_parser("qa", help="Run local offline quality check & generate targeted rework prompt")
    sp_qa.add_argument("project")
    sp_qa.add_argument("--kind", default="state", choices=["pilot", *SHEETS, "state", "bframe"])
    sp_qa.add_argument("--state", default="Normal")
    sp_qa.add_argument("--feedback", default="")

    sp_sb = sub.add_parser("static-build", help="Stage 2: Incrementally render 17 static stickers, previews & QA sheets")
    sp_sb.add_argument("project")
    sp_sb.add_argument("--force", action="store_true")

    # Stage 3: animate
    sp_an = sub.add_parser("animate", help="Stage 3: Incrementally render 24-frame 2D procedural animated stickers & previews")
    sp_an.add_argument("project")
    sp_an.add_argument("--force", action="store_true")

    # Stage 4: package, export-pack & verify
    sp_pk = sub.add_parser("package", help="Stage 4: Incrementally package Windows 7-tier cuRs .ani & macOS .cape themes")
    sp_pk.add_argument("project")
    sp_pk.add_argument("--presets", nargs="+", default=["C"], choices=["A", "B", "C", "D", "E"])
    sp_pk.add_argument("--platforms", nargs="+", default=["windows", "macos"], choices=["windows", "macos"])
    sp_pk.add_argument("--mode", default="animated", choices=["animated", "static"])
    sp_pk.add_argument("--pointer-only", action="store_true")
    sp_pk.add_argument("--force", action="store_true", help="Ignore incremental package cache and rebuild all selected outputs")

    sp_ep = sub.add_parser("export-pack", help="Export a self-contained one-click Windows Cursor Theme Pack ZIP")
    sp_ep.add_argument("project")
    sp_ep.add_argument("--output", type=Path, default=None, help="Optional output ZIP file path")

    sp_vf = sub.add_parser("verify", help="Stage 4: Run strict 3-tier verification (generation / structure / os_runtime)")
    sp_vf.add_argument("project")

    # System apply / restore / experimental softcursor
    sp_ap = sub.add_parser("apply", help="Apply packaged Windows cursor scheme (requires --confirm-system)")
    sp_ap.add_argument("project")
    sp_ap.add_argument("--preset", default="C", choices=["A", "B", "C", "D", "E"])
    sp_ap.add_argument("--mode", default="animated", choices=["animated", "static"])
    sp_ap.add_argument("--confirm-system", action="store_true", help="Explicit confirmation to modify OS cursor settings")

    sp_rs = sub.add_parser("restore", help="Restore backed-up Windows cursor scheme (requires --confirm-system)")
    sp_rs.add_argument("--confirm-system", action="store_true")

    sub.add_parser("system-status", help="Inspect current Windows cursor registry state (read-only)")

    sp_sc = sub.add_parser("softcursor", help="[Experimental, OFF by default] Toggle Windows software cursor anti-washout")
    grp = sp_sc.add_mutually_exclusive_group(required=True)
    grp.add_argument("--status", action="store_true")
    grp.add_argument("--enable", action="store_true")
    grp.add_argument("--disable", action="store_true")
    grp.add_argument("--restore", action="store_true")
    sp_sc.add_argument("--confirm-system", action="store_true")

    # Quick single-image mode & offline demo
    sp_next = sub.add_parser("quick-next", help="Run one offline step after reviewing and approving the previous output")
    sp_next.add_argument("project")
    sp_qk = sub.add_parser("quick", help="Start a single-image offline project and review the plan")
    sp_qk.add_argument("image", type=Path)
    sp_qk.add_argument("--name", required=True)
    sp_qk.add_argument("--title", default=None)
    sp_qk.add_argument("--style", default="chibi_bold", choices=list(VALID_STYLES))
    sp_qk.add_argument("--motif", default="star", choices=["star", "wheat", "paw", "petal", "diamond", "dot"])
    sp_qk.add_argument("--presets", nargs="+", default=["C"], choices=["A", "B", "C", "D", "E"])
    sp_qk.add_argument("--platforms", nargs="+", default=["windows", "macos"], choices=["windows", "macos"])
    sp_qk.add_argument("--static-only", action="store_true")
    sp_qk.add_argument("--no-pointer-only", action="store_true")
    sp_qk.add_argument("--overwrite", action="store_true", help="Explicitly overwrite an existing project with the same name")

    sp_dm = sub.add_parser("demo", help="Start an offline demo project and review the plan")
    sp_dm.add_argument("--name", default="demo_starfox")
    sp_dm.add_argument("--mascot", default="demo_mascot", choices=["demo_mascot", "demo_robo", "demo_sprite", "demo_ink", "demo_pixel"])
    sp_dm.add_argument("--presets", nargs="+", default=["C"], choices=["A", "B", "C", "D", "E"])
    sp_dm.add_argument("--platforms", nargs="+", default=["windows", "macos"], choices=["windows", "macos"])
    sp_dm.add_argument("--no-pointer-only", action="store_true")
    sp_dm.add_argument("--overwrite", action="store_true", help="Explicitly overwrite an existing demo project with the same name")

    # Local zero-Node Web Workbench
    sp_ui = sub.add_parser("ui", help="Launch zero-Node.js local Web 5-step workbench")
    sp_ui.add_argument("--host", default="127.0.0.1")
    sp_ui.add_argument("--port", type=int, default=7860)
    sp_ui.add_argument("--no-browser", action="store_true")
    sp_ui.add_argument("--allow-remote", action="store_true", help="Explicitly allow binding to a non-loopback network interface")

    return p


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    svc = StudioService(projects_root=args.projects_dir)

    try:
        if args.cmd == "providers":
            _print_result(svc.list_providers(), args.json)
        elif args.cmd == "list":
            _print_result(svc.list_projects(), args.json)
        elif args.cmd == "status":
            _print_result(svc.get_project_status(args.project), args.json)
        elif args.cmd == "init":
            res = svc.init_project(
                project_name=args.project,
                image_path=args.image,
                display_title=args.title,
                pointer_style=args.style,
                motif=args.motif,
                provider=args.provider,
                character_notes=args.notes,
                fps=args.fps,
                n_frames=args.frames,
                transparent_stickers=not args.opaque_gif,
                overwrite=bool(args.overwrite),
            )
            _print_result(res, args.json)
        elif args.cmd == "approve":
            _print_result(svc.approve_stage(args.project, args.stage, confirmed=True), args.json)
        elif args.cmd == "rollback":
            _print_result(svc.rollback_stage(args.project, args.to, reason=args.reason), args.json)
        elif args.cmd == "pilot":
            res = svc.run_pilot(
                args.project,
                provider_override=args.provider,
                confirm_paid=True if args.confirm_paid else False,
                allow_fallback=not args.no_fallback,
                confirm_external_upload=args.confirm_upload,
            )
            _print_result(res, args.json)
        elif args.cmd == "pilot-import":
            _print_result(svc.import_pilot_sheet(args.project, args.sheet, cols=args.cols, rows=args.rows), args.json)
        elif args.cmd == "static-prepare":
            res = svc.prepare_static_sheets(
                args.project,
                provider_override=args.provider,
                confirm_paid=True if args.confirm_paid else False,
                allow_fallback=not args.no_fallback,
                confirm_external_upload=args.confirm_upload,
            )
            _print_result(res, args.json)
        elif args.cmd == "static-import":
            _print_result(svc.import_static_sheet(args.project, args.sheet_key, args.sheet, clean_green=args.clean_green, cleanup=args.cleanup, cuts=args.cuts), args.json)
        elif args.cmd == "replace-state":
            _print_result(svc.replace_single_state(args.project, args.state, args.image), args.json)
        elif args.cmd == "prompts":
            _print_result(svc.get_task_cards(args.project, rework_state=args.rework_state, bframe_state=args.bframe_state, user_feedback=args.feedback), args.json)
        elif args.cmd == "task-pack":
            _print_result(svc.export_task_pack(args.project), args.json)
        elif args.cmd == "import-analysis":
            raw_txt = args.file.read_text(encoding="utf-8")
            _print_result(svc.import_character_analysis(args.project, raw_txt), args.json)
        elif args.cmd == "import-sprites":
            _print_result(svc.import_existing_17_sprites(args.project, args.dir, also_prepare_pilot=bool(args.prepare_pilot), clean_green=args.clean_green, cleanup=args.cleanup), args.json)
        elif args.cmd == "import-bframe":
            _print_result(svc.import_bframe_state(args.project, args.state, args.image), args.json)
        elif args.cmd == "qa":
            _print_result(svc.inspect_quality(args.project, target_kind=args.kind, target_ref=args.state, user_feedback=args.feedback), args.json)
        elif args.cmd == "static-build":
            _print_result(svc.build_static(args.project, force=bool(args.force)), args.json)
        elif args.cmd == "animate":
            _print_result(svc.build_animated(args.project, force=bool(args.force)), args.json)
        elif args.cmd == "package":
            res = svc.package_project(
                args.project,
                presets=args.presets,
                platforms=args.platforms,
                mode=args.mode,
                include_pointer_only=bool(args.pointer_only),
                force=bool(args.force),
            )
            _print_result(res, args.json)
        elif args.cmd == "export-pack":
            _print_result(svc.export_windows_theme_pack(args.project, output_path=args.output), args.json)
        elif args.cmd == "verify":
            res = svc.verify_project(args.project)
            _print_result(res, args.json)
            return 0 if res["overall_passed"] else 1
        elif args.cmd == "apply":
            _print_result(
                svc.apply_project(
                    args.project,
                    preset=args.preset,
                    mode=args.mode,
                    confirm_system=True if args.confirm_system else False,
                ),
                args.json,
            )
        elif args.cmd == "restore":
            _print_result(
                svc.restore_system_cursors(confirm_system=True if args.confirm_system else False),
                args.json,
            )
        elif args.cmd == "system-status":
            _print_result(svc.system_status(), args.json)
        elif args.cmd == "softcursor":
            act = "status" if args.status else ("enable" if args.enable else ("disable" if args.disable else "restore"))
            _print_result(
                svc.softcursor(act, confirm_system=True if args.confirm_system else False),
                args.json,
            )
        elif args.cmd == "quick-next":
            res = svc.advance_quick(args.project)
            _print_result(res, args.json)
            if "verification" in res and not res["verification"]["overall_passed"]:
                return 1
        elif args.cmd == "quick":
            res = svc.run_quick_single_image(
                image_path=args.image,
                project_name=args.name,
                display_title=args.title,
                pointer_style=args.style,
                motif=args.motif,
                presets=args.presets,
                platforms=args.platforms,
                animated=not args.static_only,
                include_pointer_only=not args.no_pointer_only,
                overwrite=True if args.overwrite else False,
            )
            _print_result(res, args.json)
        elif args.cmd == "demo":
            res = svc.run_offline_demo(
                project_name=args.name,
                presets=args.presets,
                platforms=args.platforms,
                include_pointer_only=not args.no_pointer_only,
                overwrite=True if args.overwrite else False,
                mascot=args.mascot,
            )
            _print_result(res, args.json)
        elif args.cmd == "ui":
            from cursor_studio.web.server import run_web_server
            run_web_server(
                host=args.host,
                port=args.port,
                projects_root=args.projects_dir,
                open_browser=not args.no_browser,
                allow_remote=bool(args.allow_remote),
            )
        return 0
    except (ExternalUploadConfirmationRequiredError, PaidConfirmationRequiredError, PermissionError) as exc:
        print(f"[CONFIRMATION REQUIRED] {exc}", file=sys.stderr)
        return 2
    except StageTransitionError as exc:
        print(f"[STAGE ERROR] {exc}", file=sys.stderr)
        return 3
    except FileExistsError as exc:
        print(f"[EXISTS] {exc}", file=sys.stderr)
        return 4
    except ProviderAPIError as exc:
        print(f"[PROVIDER ERROR] {exc.to_dict()}", file=sys.stderr)
        return 5
    except (AnalysisValidationError, ImageValidationError) as exc:
        if isinstance(exc, ImageValidationError) and exc.qa_report:
            print(json.dumps({"error": str(exc), "qa_report": exc.qa_report, "rework_card": exc.rework_card},
                             ensure_ascii=False, indent=2), file=sys.stderr)
        else:
            print(f"[VALIDATION ERROR] {exc}", file=sys.stderr)
        return 6
    except Exception as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
