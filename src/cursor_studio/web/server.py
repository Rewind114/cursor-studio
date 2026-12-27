"""
Zero-dependency local HTTP API & static file server for Cursor Studio Web Workbench.
All business operations delegate directly to StudioService & TaskManager.

Security hardening (RC6 Sec. 4.1):
- Loopback-only default bind (`127.0.0.1`); explicit `allow_remote=True` required otherwise
- `Host` allowlist check (DNS-rebinding defense)
- Browser `Origin` / `Referer` / `Sec-Fetch-Site` + per-session `X-Cursor-Studio-Token` CSRF defense
- Zero permissive CORS headers + strict security headers (`nosniff`, `DENY`, `no-referrer`)
- Request body size limit (48 MB -> HTTP 413) & upload payload limit (32 MB -> HTTP 422)
- Sanitized error responses (no API secrets or absolute host filesystem paths)
- Safe `/static/` serving restricted strictly inside bundled `web/static/`
"""

from __future__ import annotations

import base64
from cursor_studio.services import library
import binascii
import ipaddress
import json
import mimetypes
import os
import re
import secrets
import socket
import tempfile
import threading
import urllib.parse
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from cursor_studio import __version__
from cursor_studio.paths import get_web_static_dir, is_frozen_portable
from cursor_studio.prompts import AnalysisValidationError, ImageValidationError
from cursor_studio.providers.base import (
    ExternalUploadConfirmationRequiredError,
    PaidConfirmationRequiredError,
    ProviderAPIError,
    sanitize_secret_text,
)
from cursor_studio.schema import ProjectManifest, StageTransitionError
from cursor_studio.services import StudioService
from cursor_studio.services.task_manager import ProjectBusyError, TaskManager

MAX_REQUEST_BODY_BYTES = 48 * 1024 * 1024   # 48 MB total JSON request limit (covers 17-sprite batch upload)
MAX_DECODED_IMAGE_BYTES = 32 * 1024 * 1024  # 32 MB single uploaded image limit
_ABS_PATH_RE = re.compile(r"(?:[A-Za-z]:\\[^\s'\"<>|]+|/(?:Users|home|var|tmp|private|opt)/[^\s'\"<>|]+)")


class _PayloadTooLargeError(ValueError):
    """Raised when an HTTP request body exceeds MAX_REQUEST_BODY_BYTES."""


class _RequestSecurityError(PermissionError):
    """Raised when Host, Origin, Referer, Sec-Fetch-Site, or session token checks fail."""


def _is_loopback_host(host: str) -> bool:
    h = (host or "").strip().lower().strip("[]")
    if h == "localhost":
        return True
    try:
        return bool(ipaddress.ip_address(h).is_loopback)
    except ValueError:
        return False


def _sanitize_client_error(exc: Exception) -> str:
    """Scrub secrets and host absolute paths before returning error text to the browser."""
    msg = sanitize_secret_text(str(exc))
    msg = _ABS_PATH_RE.sub(lambda m: Path(m.group(0)).name, msg)
    return msg


def _save_b64_temp(b64_data: str, filename: str = "upload.png") -> Path:
    if not isinstance(b64_data, str) or not b64_data.strip():
        raise ImageValidationError("Uploaded image data is empty.")
    if "," in b64_data:
        b64_data = b64_data.split(",", 1)[1]
    if len(b64_data) > int(MAX_DECODED_IMAGE_BYTES * 1.4):
        raise ImageValidationError("Uploaded image payload exceeds 32 MB safety limit.")
    try:
        raw = base64.b64decode(b64_data, validate=False)
    except (binascii.Error, ValueError) as exc:
        raise ImageValidationError(f"Invalid base64 image payload: {exc}") from exc
    if not raw:
        raise ImageValidationError("Decoded image payload is empty (0 bytes).")
    if len(raw) > MAX_DECODED_IMAGE_BYTES:
        raise ImageValidationError("Decoded image payload exceeds 32 MB safety limit.")
    ext = Path(filename).suffix.lower() or ".png"
    if ext not in (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"):
        ext = ".png"
    fd, tmp = tempfile.mkstemp(prefix="cs_up_", suffix=ext)
    p = Path(tmp)
    try:
        p.write_bytes(raw)
    finally:
        try:
            os.close(fd)
        except OSError:
            pass
    return p


# The portable launcher must not reopen an older UI, even when the package
# version is the same (for example, a new build of a release candidate).
WORKBENCH_REVISION = "2026-12-rc10-1"


class _WorkbenchServer(ThreadingHTTPServer):
    # Windows SO_REUSEADDR can silently share a listener with another process.
    allow_reuse_address = os.name != "nt"

    def server_bind(self) -> None:
        if os.name == "nt":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def create_server(
    host: str = "127.0.0.1",
    port: int = 7860,
    projects_root: Optional[Path] = None,
    allow_remote: bool = False,
    session_token: Optional[str] = None,
    shutdown_cb: Optional[Callable[[], None]] = None,
) -> ThreadingHTTPServer:
    bind_is_loopback = _is_loopback_host(host)
    if not bind_is_loopback and allow_remote is not True:
        raise PermissionError(
            f"Refusing to bind Cursor Studio Web Workbench to non-loopback address '{host}' "
            f"without explicit allow_remote=True (--allow-remote). Default bind is 127.0.0.1."
        )

    svc = StudioService(projects_root=projects_root)
    tasks = TaskManager()
    static_dir = get_web_static_dir().resolve()
    token = session_token or secrets.token_urlsafe(24)

    class StudioHandler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            return

        def _write_security_headers(self) -> None:
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")

        def _send_json(self, payload: Any, status: int = 200) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self._write_security_headers()
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _send_bytes(self, data: bytes, content_type: str, download_filename: Optional[str] = None) -> None:
            self.send_response(HTTPStatus.OK)
            self._write_security_headers()
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            if download_filename:
                safe_fn = urllib.parse.quote(download_filename)
                self.send_header("Content-Disposition", f"attachment; filename=\"{download_filename}\"; filename*=UTF-8''{safe_fn}")
            self.end_headers()
            self.wfile.write(data)

        def _send_file(self, file_path: Path, download_filename: Optional[str] = None) -> None:
            if not file_path.is_file():
                self._send_json({"error": "File not found"}, status=HTTPStatus.NOT_FOUND)
                return
            mime, _ = mimetypes.guess_type(str(file_path))
            if file_path.suffix.lower() == ".svg":
                mime = "image/svg+xml"
            elif file_path.suffix.lower() == ".json":
                mime = "application/json; charset=utf-8"
            elif file_path.suffix.lower() == ".js":
                mime = "application/javascript; charset=utf-8"
            elif file_path.suffix.lower() == ".html":
                mime = "text/html; charset=utf-8"
            self._send_bytes(file_path.read_bytes(), mime or "application/octet-stream", download_filename=download_filename)

        def _allowed_hosts(self) -> set[str]:
            allowed = {"127.0.0.1", "localhost", "::1"}
            if not bind_is_loopback and host and host not in ("0.0.0.0", "::"):
                allowed.add(host.strip().lower().strip("[]"))
            return allowed

        def _check_host_header(self) -> None:
            raw_host = (self.headers.get("Host") or "").strip()
            if not raw_host:
                return
            parsed = urllib.parse.urlparse(f"http://{raw_host}")
            hname = (parsed.hostname or "").strip().lower().strip("[]")
            if bind_is_loopback and hname not in {"127.0.0.1", "localhost", "::1"}:
                raise _RequestSecurityError(f"Rejected untrusted Host header '{raw_host}' on loopback server.")

        def _is_same_local_origin(self, origin_or_referer: str) -> bool:
            try:
                parsed = urllib.parse.urlparse(origin_or_referer.strip())
            except Exception:
                return False
            if (parsed.scheme or "").lower() not in ("http", "https"):
                return False
            hname = (parsed.hostname or "").strip().lower().strip("[]")
            bound_port = int(self.server.server_address[1])
            port_val = parsed.port or (443 if parsed.scheme.lower() == "https" else 80)
            if port_val != bound_port:
                return False
            if bind_is_loopback:
                return hname in {"127.0.0.1", "localhost", "::1"}
            if host in ("0.0.0.0", "::"):
                req_host = urllib.parse.urlparse(f"http://{self.headers.get('Host', '')}").hostname or ""
                return hname in self._allowed_hosts() or (bool(req_host) and hname == req_host.lower())
            return hname in self._allowed_hosts()

        def _check_write_security(self, require_token_always: bool = False) -> None:
            self._check_host_header()

            sec_site = (self.headers.get("Sec-Fetch-Site") or "").strip().lower()
            if sec_site and sec_site not in ("same-origin", "none"):
                raise _RequestSecurityError(f"Blocked cross-site request (Sec-Fetch-Site={sec_site}).")

            origin = (self.headers.get("Origin") or "").strip()
            if origin and not self._is_same_local_origin(origin):
                raise _RequestSecurityError("Blocked cross-origin write request.")

            referer = (self.headers.get("Referer") or "").strip()
            if referer and not self._is_same_local_origin(referer):
                raise _RequestSecurityError("Blocked cross-origin referer write request.")

            supplied_tok = (self.headers.get("X-Cursor-Studio-Token") or "").strip()
            is_browser = bool(
                origin
                or referer
                or sec_site
                or (self.headers.get("Sec-Fetch-Mode") or "").strip()
            )
            if supplied_tok:
                if not secrets.compare_digest(supplied_tok, token):
                    raise _RequestSecurityError("Invalid session token (X-Cursor-Studio-Token).")
            elif is_browser or require_token_always or not bind_is_loopback:
                raise _RequestSecurityError("Missing required local session token (X-Cursor-Studio-Token).")

        def _drain_small_body(self, max_drain: int = 65536) -> None:
            """Drain small unread POST bodies before returning early 4xx errors.
            Prevents Windows Winsock TCP RST (WinError 10053) when closing a socket
            that still has unread request payload bytes buffered."""
            try:
                clen = int((self.headers.get("Content-Length") or "0").strip())
            except ValueError:
                return
            if 0 < clen <= max_drain:
                try:
                    self.rfile.read(clen)
                except OSError:
                    pass

        def _read_json(self) -> Dict[str, Any]:
            raw_len = (self.headers.get("Content-Length") or "0").strip()
            try:
                length = int(raw_len)
            except ValueError as exc:
                raise ValueError("Invalid Content-Length header.") from exc
            if length < 0:
                raise ValueError("Negative Content-Length header.")
            if length > MAX_REQUEST_BODY_BYTES:
                raise _PayloadTooLargeError(
                    f"Request body ({length // (1024 * 1024)} MB) exceeds {MAX_REQUEST_BODY_BYTES // (1024 * 1024)} MB safety limit."
                )
            raw = self.rfile.read(length) if length > 0 else b"{}"
            if not raw:
                return {}
            try:
                data = json.loads(raw.decode("utf-8"))
            except Exception as exc:
                raise ValueError(f"Malformed JSON request body: {exc}") from exc
            if not isinstance(data, dict):
                raise ValueError("JSON request body must be an object.")
            return data

        def do_GET(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = urllib.parse.unquote(parsed.path)
            qs = urllib.parse.parse_qs(parsed.query)

            try:
                self._check_host_header()

                if path in ("/", "/index.html"):
                    self._send_file(static_dir / "index.html")
                    return
                if path == "/favicon.svg":
                    fav = static_dir / "favicon.svg"
                    if fav.is_file():
                        self._send_file(fav)
                        return
                if path.startswith("/static/"):
                    rel_raw = path[len("/static/"):]
                    target = (static_dir / rel_raw).resolve()
                    if target.is_relative_to(static_dir) and target.is_file():
                        self._send_file(target)
                        return
                    self._send_json({"error": "Static asset not found"}, status=HTTPStatus.NOT_FOUND)
                    return
                if path == "/api/health":
                    self._send_json({
                        "ok": True, "app": "cursor-studio", "version": __version__,
                        "pid": os.getpid(), "workbench": WORKBENCH_REVISION,
                    })
                    return
                if path == "/api/style-preview":
                    from cursor_studio.core.pointer_engine import render_pointer_icon
                    from cursor_studio.prompts.engine import VALID_MOTIFS, VALID_STYLES

                    st_name = (qs.get("style") or ["chibi_bold"])[0]
                    if st_name not in VALID_STYLES:
                        st_name = "chibi_bold"
                    mt_name = (qs.get("motif") or ["star"])[0]
                    if mt_name not in VALID_MOTIFS:
                        mt_name = "star"
                    st_key = (qs.get("state") or ["Normal"])[0]
                    sz = max(48, min(256, int((qs.get("size") or ["128"])[0])))
                    hex_re = re.compile(r"^#[0-9a-fA-F]{6}$")
                    pal = {
                        "outline": (qs.get("outline") or ["#1D2038"])[0],
                        "fill": (qs.get("fill") or ["#FAF2D6"])[0],
                        "accent": (qs.get("accent") or ["#E0B24C"])[0],
                        "accent_dark": (qs.get("accent_dark") or ["#C48E2E"])[0],
                        "highlight": "#FFFBF0",
                    }
                    for pk, fallback in (("outline", "#1D2038"), ("fill", "#FAF2D6"), ("accent", "#E0B24C"), ("accent_dark", "#C48E2E")):
                        if not hex_re.match(pal[pk]):
                            pal[pk] = fallback
                    im, _ = render_pointer_icon(st_key, pal, style_name=st_name, motif=mt_name, out_size=sz)
                    import io as _io
                    buf = _io.BytesIO()
                    im.save(buf, "PNG")
                    self._send_bytes(buf.getvalue(), "image/png")
                    return
                if path == "/api/meta":
                    self._send_json({
                        "version": __version__,
                        "session_token": token,
                        "portable_mode": bool(shutdown_cb is not None or is_frozen_portable()),
                        "can_shutdown": bool(shutdown_cb is not None),
                        "projects_dir_name": svc.projects_root.name,
                        "projects": svc.list_projects(),
                        "providers": svc.list_providers(),
                        "styles": svc.get_styles_catalog(),
                        "system": svc.system_status(),
                    })
                    return
                if path == "/api/jobs":
                    self._send_json({"jobs": tasks.list_jobs()})
                    return
                if path.startswith("/api/jobs/"):
                    parts = [p for p in path.split("/") if p]
                    if len(parts) == 3:
                        try:
                            self._send_json(tasks.get(parts[2]))
                        except KeyError as exc:
                            self._send_json({"error": _sanitize_client_error(exc)}, status=HTTPStatus.NOT_FOUND)
                        return
                if path.startswith("/api/projects/"):
                    parts = [p for p in path.split("/") if p]
                    if len(parts) == 3:
                        self._send_json(svc.get_project_status(parts[2]))
                        return
                    if len(parts) == 4 and parts[3] == "thumbnail":
                        self._send_bytes(library.thumbnail(svc, parts[2]), "image/png")
                        return
                    if len(parts) == 4 and parts[3] == "backup.zip":
                        self._send_bytes(library.backup(svc, parts[2]), "application/zip", "CursorStudio-source.zip")
                        return
                    if len(parts) == 4 and parts[3] == "gallery.zip":
                        from cursor_studio.services.gallery import export_gallery
                        self._send_bytes(export_gallery(svc, parts[2]), "application/zip", "CursorStudio-gallery.zip")
                        return
                    if len(parts) == 5 and parts[3] == "rig":
                        self._send_json(svc.rig_info(parts[2], parts[4]))
                        return
                    if len(parts) == 4 and parts[3] == "verify":
                        self._send_json(svc.verify_project(parts[2]))
                        return
                    if len(parts) == 4 and parts[3] == "prompts":
                        pdir = svc.project_dir(parts[2])
                        prompts = {}
                        for rel in ("design_plan.md", "pilot/prompt_pilot.md", "raw/prompt_sheet1.md", "raw/prompt_sheet2.md", "raw/prompt_sheet3.md"):
                            fp = pdir / rel
                            if fp.is_file():
                                prompts[rel] = fp.read_text(encoding="utf-8")
                        self._send_json({"prompts": prompts})
                        return
                    if len(parts) == 4 and parts[3] in ("task-cards", "task-pack.zip", "qa"):
                        choices = json.loads(qs["poses"][0]) if "poses" in qs else None
                    if len(parts) == 4 and parts[3] == "task-cards":
                        r_st = (qs.get("rework_state") or ["Normal"])[0]
                        b_st = (qs.get("bframe_state") or ["Busy"])[0]
                        fb = (qs.get("feedback") or [""])[0]
                        self._send_json(svc.get_task_cards(
                            parts[2], rework_state=r_st, bframe_state=b_st, user_feedback=fb,
                            pose_choices=choices,
                        ))
                        return
                    if len(parts) == 4 and parts[3] == "task-pack.zip":
                        info = svc.export_task_pack(parts[2], pose_choices=choices, language=qs.get("lang", [None])[0])
                        zp = Path(info["absolute_path"])
                        self._send_file(zp, download_filename=zp.name)
                        return
                    if len(parts) == 4 and parts[3] == "qa":
                        kind = (qs.get("kind") or ["state"])[0]
                        ref = (qs.get("ref") or ["Normal"])[0]
                        fb = (qs.get("feedback") or [""])[0]
                        self._send_json(svc.inspect_quality(
                            parts[2], target_kind=kind, target_ref=ref, user_feedback=fb, pose_choices=choices,
                        ))
                        return
                    if len(parts) == 4 and parts[3] == "eyes":
                        self._send_json(svc.get_all_states_eye_summary(parts[2]))
                        return
                    if len(parts) == 5 and parts[3] == "download":
                        pdir = svc.project_dir(parts[2])
                        m = ProjectManifest.load(pdir)
                        allow_draft = (qs.get("draft") or ["0"])[0].strip().lower() in ("1", "true", "yes")
                        if parts[4] == "reference" and m.source_image:
                            fp = pdir / m.source_image
                            self._send_file(fp, download_filename=f"{m.ascii_name}_{fp.name}")
                            return
                        if parts[4] == "anchor" and m.style_anchor:
                            fp = pdir / m.style_anchor
                            self._send_file(fp, download_filename=f"{m.ascii_name}_{fp.name}")
                            return
                        if parts[4] == "stickers-static.zip":
                            fn, zbytes = svc.build_stickers_zip_bytes(parts[2], kind="static", allow_draft=allow_draft)
                            self._send_bytes(zbytes, "application/zip", download_filename=fn)
                            return
                        if parts[4] == "stickers-animated.zip":
                            fn, zbytes = svc.build_stickers_zip_bytes(parts[2], kind="animated", allow_draft=allow_draft)
                            self._send_bytes(zbytes, "application/zip", download_filename=fn)
                            return
                        if parts[4] == "windows-theme-pack.zip":
                            fn, zbytes, _ = svc.build_windows_theme_pack_zip(parts[2])
                            self._send_bytes(zbytes, "application/zip", download_filename=fn)
                            return
                        self._send_json({"error": f"Download target not available: {parts[4]}"}, status=HTTPStatus.NOT_FOUND)
                        return
                    if len(parts) == 5 and parts[3] == "eyes":
                        self._send_json(svc.get_state_eye_info(parts[2], parts[4]))
                        return
                    if len(parts) == 5 and parts[3] == "hotspot":
                        preset = (qs.get("preset") or ["C"])[0]
                        self._send_json(svc.get_hotspot_preview_info(parts[2], parts[4], preset=preset))
                        return
                    if len(parts) == 5 and parts[3] == "hotspot-image":
                        preset = (qs.get("preset") or ["C"])[0]
                        raw_size = (qs.get("size") or ["256"])[0]
                        out_size = int(raw_size)
                        png_bytes = svc.render_hotspot_preview_png(parts[2], parts[4], preset=preset, out_size=out_size)
                        self._send_bytes(png_bytes, "image/png")
                        return
                if path.startswith("/files/"):
                    rel_parts = [p for p in path[len("/files/"):].split("/") if p]
                    if len(rel_parts) >= 2:
                        proj_root = svc.project_dir(rel_parts[0]).resolve()
                        target = (proj_root / Path(*rel_parts[1:])).resolve()
                        if target.is_relative_to(proj_root):
                            rel_posix = target.relative_to(proj_root).as_posix()
                            if rel_posix.startswith("dist/"):
                                svc.check_dist_file_downloadable(rel_parts[0], rel_posix)
                            self._send_file(target)
                            return
                    self._send_json({"error": "Invalid file path"}, status=HTTPStatus.FORBIDDEN)
                    return

                self._send_json({"error": f"Not found: {path}"}, status=HTTPStatus.NOT_FOUND)
            except _RequestSecurityError as exc:
                self._send_json({"error": _sanitize_client_error(exc), "security_blocked": True}, status=HTTPStatus.FORBIDDEN)
            except FileNotFoundError as exc:
                self._send_json({"error": _sanitize_client_error(exc)}, status=HTTPStatus.NOT_FOUND)
            except StageTransitionError as exc:
                self._send_json({"error": _sanitize_client_error(exc)}, status=HTTPStatus.CONFLICT)
            except (AnalysisValidationError, ImageValidationError) as exc:
                self._send_json(
                    {"error": _sanitize_client_error(exc), "validation_error": True, "errors": getattr(exc, "errors", [_sanitize_client_error(exc)])},
                    status=HTTPStatus.UNPROCESSABLE_ENTITY,
                )
            except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
                # The browser has already closed the stream. A second response will also fail.
                self.close_connection = True
            except Exception as exc:
                self._send_json({"error": _sanitize_client_error(exc)}, status=HTTPStatus.BAD_REQUEST)

        def do_POST(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = urllib.parse.unquote(parsed.path)
            tmp_files: List[Path] = []
            body_read = False
            try:
                is_shutdown = (path == "/api/system/shutdown")
                self._check_write_security(require_token_always=is_shutdown)
                body = self._read_json()
                body_read = True

                if path == "/api/restore-work":
                    self._send_json(library.restore(svc, str(body.get("name","")),
                                                   base64.b64decode(body["data"], validate=True)))
                    return
                if is_shutdown:
                    if shutdown_cb is None:
                        self._send_json({"error": "Workbench shutdown endpoint is only enabled in portable app mode."}, status=HTTPStatus.FORBIDDEN)
                        return
                    self._send_json({"shutting_down": True})
                    threading.Timer(0.15, shutdown_cb).start()
                    return

                # Async background jobs (progress + cooperative cancel + per-project mutex)
                if path == "/api/jobs":
                    kind = str(body.get("kind") or "")
                    proj = str(body.get("project_name") or "demo_starfox")
                    if kind == "demo":
                        ow = body.get("overwrite", False)
                        mascot_choice = str(body.get("mascot") or "demo_mascot")
                        pdir = svc.project_dir(proj)
                        if ((pdir / "project.json").is_file() or (pdir.exists() and any(pdir.iterdir()))) and ow is not True:
                            raise FileExistsError(f"Project '{proj}' already exists. Pass explicit overwrite=True to replace it.")
                        snap = tasks.submit(
                            "demo",
                            proj,
                            lambda cb, ev, _ow=ow, _mc=mascot_choice: svc.run_offline_demo(
                                project_name=proj,
                                presets=body.get("presets") or ["C"],
                                platforms=body.get("platforms") or ["windows", "macos"],
                                include_pointer_only=bool(body.get("pointer_only", True)),
                                overwrite=_ow,
                                progress_cb=cb,
                                cancel_event=ev,
                                mascot=_mc,
                            ),
                        )
                        self._send_json(snap, status=HTTPStatus.ACCEPTED)
                        return
                    if kind == "quick":
                        img_b64 = body.get("image_b64", "")
                        if not img_b64:
                            raise ImageValidationError("image_b64 is required")
                        ow = body.get("overwrite", False)
                        pdir = svc.project_dir(proj)
                        if ((pdir / "project.json").is_file() or (pdir.exists() and any(pdir.iterdir()))) and ow is not True:
                            raise FileExistsError(f"Project '{proj}' already exists. Pass explicit overwrite=True to replace it.")
                        tmp = _save_b64_temp(img_b64, body.get("filename", "source.png"))

                        def _run_quick(cb, ev, _tmp=tmp, _ow=ow):
                            try:
                                return svc.run_quick_single_image(
                                    image_path=_tmp,
                                    project_name=proj,
                                    display_title=body.get("display_title"),
                                    pointer_style=str(body.get("pointer_style") or "chibi_bold"),
                                    motif=str(body.get("motif") or "star"),
                                    presets=body.get("presets") or ["C"],
                                    platforms=body.get("platforms") or ["windows", "macos"],
                                    animated=bool(body.get("animated", True)),
                                    include_pointer_only=bool(body.get("pointer_only", True)),
                                    overwrite=_ow,
                                    progress_cb=cb,
                                    cancel_event=ev,
                                )
                            finally:
                                try:
                                    _tmp.unlink(missing_ok=True)
                                except OSError:
                                    pass

                        try:
                            snap = tasks.submit("quick", proj, _run_quick)
                        except Exception:
                            tmp.unlink(missing_ok=True)
                            raise
                        self._send_json(snap, status=HTTPStatus.ACCEPTED)
                        return
                    if kind == "quick_next":
                        snap = tasks.submit(kind, proj, lambda cb, ev: svc.advance_quick(proj, cb, ev))
                        self._send_json(snap, status=HTTPStatus.ACCEPTED)
                        return
                    if kind == "static_build":
                        snap = tasks.submit(
                            "static_build",
                            proj,
                            lambda cb, ev: svc.build_static(
                                proj,
                                force=bool(body.get("force", False)),
                                progress_cb=cb,
                                cancel_event=ev,
                            ),
                        )
                        self._send_json(snap, status=HTTPStatus.ACCEPTED)
                        return
                    if kind == "animate":
                        snap = tasks.submit(
                            "animate",
                            proj,
                            lambda cb, ev: svc.build_animated(
                                proj,
                                force=bool(body.get("force", False)),
                                progress_cb=cb,
                                cancel_event=ev,
                            ),
                        )
                        self._send_json(snap, status=HTTPStatus.ACCEPTED)
                        return
                    if kind == "package":
                        snap = tasks.submit(
                            "package",
                            proj,
                            lambda cb, ev: svc.package_project(
                                proj,
                                presets=body.get("presets") or ["C"],
                                platforms=body.get("platforms") or ["windows", "macos"],
                                mode=str(body.get("mode") or "animated"),
                                include_pointer_only=bool(body.get("pointer_only", False)),
                                force=bool(body.get("force", False)),
                                progress_cb=cb,
                                cancel_event=ev,
                            ),
                        )
                        self._send_json(snap, status=HTTPStatus.ACCEPTED)
                        return
                    raise ValueError(f"Unsupported async job kind: {kind}")

                if path.startswith("/api/jobs/") and path.endswith("/cancel"):
                    parts = [p for p in path.split("/") if p]
                    if len(parts) == 4:
                        try:
                            self._send_json(tasks.cancel(parts[2]))
                        except KeyError as exc:
                            self._send_json({"error": _sanitize_client_error(exc)}, status=HTTPStatus.NOT_FOUND)
                        return

                if path == "/api/demo":
                    res = svc.run_offline_demo(
                        project_name=str(body.get("project_name") or "demo_starfox"),
                        presets=body.get("presets") or ["C"],
                        platforms=body.get("platforms") or ["windows", "macos"],
                        include_pointer_only=bool(body.get("pointer_only", True)),
                        overwrite=body.get("overwrite", False),
                        mascot=str(body.get("mascot") or "demo_mascot"),
                    )
                    self._send_json(res)
                    return

                if path == "/api/projects/init":
                    img_b64 = body.get("image_b64", "")
                    if not img_b64:
                        raise ImageValidationError("image_b64 is required")
                    tmp = _save_b64_temp(img_b64, body.get("filename", "source.png"))
                    tmp_files.append(tmp)
                    res = svc.init_project(
                        project_name=str(body.get("project_name") or "my_cursor"),
                        image_path=tmp,
                        display_title=body.get("display_title"),
                        pointer_style=str(body.get("pointer_style") or "chibi_bold"),
                        motif=str(body.get("motif") or "star"),
                        provider=str(body.get("provider") or "manual"),
                        character_notes=str(body.get("character_notes") or ""),
                        fps=int(body.get("fps", 12)),
                        n_frames=int(body.get("n_frames", 24)),
                        transparent_stickers=bool(body.get("transparent_stickers", True)),
                        overwrite=body.get("overwrite", False),
                    )
                    self._send_json(res)
                    return

                if path == "/api/projects/quick":
                    img_b64 = body.get("image_b64", "")
                    if not img_b64:
                        raise ImageValidationError("image_b64 is required")
                    tmp = _save_b64_temp(img_b64, body.get("filename", "source.png"))
                    tmp_files.append(tmp)
                    res = svc.run_quick_single_image(
                        image_path=tmp,
                        project_name=str(body.get("project_name") or "quick_cursor"),
                        display_title=body.get("display_title"),
                        pointer_style=str(body.get("pointer_style") or "chibi_bold"),
                        motif=str(body.get("motif") or "star"),
                        presets=body.get("presets") or ["C"],
                        platforms=body.get("platforms") or ["windows", "macos"],
                        animated=bool(body.get("animated", True)),
                        include_pointer_only=bool(body.get("pointer_only", True)),
                        overwrite=body.get("overwrite", False),
                    )
                    self._send_json(res)
                    return

                # CRITICAL: NEVER coerce confirm_system / confirm_paid / confirm_external_upload via bool(...)!
                if path == "/api/system/restore":
                    res = svc.restore_system_cursors(confirm_system=body.get("confirm_system", False))
                    self._send_json(res)
                    return

                if path == "/api/system/softcursor":
                    res = svc.softcursor(
                        action=str(body.get("action") or "status"),
                        confirm_system=body.get("confirm_system", False),
                    )
                    self._send_json(res)
                    return

                if path.startswith("/api/projects/"):
                    parts = [p for p in path.split("/") if p]
                    if len(parts) == 5 and parts[3] == "analysis" and parts[4] == "import":
                        raw_payload = body["analysis"] if "analysis" in body else body.get("raw", "")
                        self._send_json(svc.import_character_analysis(parts[2], raw_payload))
                        return
                    if len(parts) == 4:
                        name, action = parts[2], parts[3]
                        if action == "reveal" and body.get("confirm") is True:
                            library.reveal(svc,name)
                            self._send_json({"ok":True})
                            return
                        if action == "duplicate":
                            self._send_json(library.restore(svc, str(body.get("name","")), library.backup(svc,name)))
                            return
                        if action == "layout-preview":
                            png = svc.render_hotspot_preview_png(name,body["state"],layout=body["layout"])
                            self._send_json({"image":base64.b64encode(png).decode("ascii")})
                            return
                        if action == "recommend-motion":
                            self._send_json({"settings": svc.recommend_settings(name, body.get("mode"), body.get("drafts", {}))})
                            return
                        if action == "motion-preview" and body.get("atlas") is True:
                            image, sheet = svc.preview_motion(name, body.get("state"), body.get("settings", {}), atlas=True)
                            self._send_json({"image": base64.b64encode(image).decode("ascii"),
                                             "atlas": base64.b64encode(sheet).decode("ascii")})
                            return
                        if action == "motion-preview":
                            image = svc.preview_motion(name, body.get("state"), body.get("settings", {}))
                            self._send_json({"image": base64.b64encode(image).decode("ascii")})
                            return
                        if action == "plan":
                            self._send_json(svc.update_plan(name, body))
                            return
                        if action == "approve":
                            confirmed_val = body.get("confirmed", False)
                            self._send_json(svc.approve_stage(name, str(body["stage"]), confirmed=confirmed_val))
                            return
                        if action == "rollback":
                            self._send_json(svc.rollback_stage(name, str(body["to"]), reason=str(body.get("reason", ""))))
                            return
                        if action == "pilot":
                            if body.get("image_b64"):
                                tmp = _save_b64_temp(body["image_b64"], body.get("filename", "pilot.png"))
                                tmp_files.append(tmp)
                                self._send_json(svc.import_pilot_sheet(name, tmp, cols=int(body.get("cols", 2)), rows=int(body.get("rows", 1))))
                            else:
                                self._send_json(svc.run_pilot(
                                    name,
                                    pose_choices=body.get("pose_choices"),
                                    prompt_language=body.get("prompt_language"),
                                    provider_override=body.get("provider"),
                                    confirm_paid=body.get("confirm_paid", False),
                                    allow_fallback=bool(body.get("allow_fallback", True)),
                                    confirm_external_upload=body.get("confirm_external_upload", None),
                                ))
                            return
                        if action == "static-prepare":
                            self._send_json(svc.prepare_static_sheets(
                                name,
                                provider_override=body.get("provider"),
                                confirm_paid=body.get("confirm_paid", False),
                                allow_fallback=bool(body.get("allow_fallback", True)),
                                confirm_external_upload=body.get("confirm_external_upload", None),
                            ))
                            return
                        if action == "material-audit":
                            from cursor_studio.core.materials import audit_materials
                            pdir = svc.project_dir(name)
                            with svc._project_lock(name):
                                manifest = ProjectManifest.load(pdir)
                                audit = audit_materials({s["id"]: svc._sticker_path(pdir, s) for s in manifest.states})
                            self._send_json(audit)
                            return
                        if action == "material-preview":
                            from cursor_studio.core.materials import material_preview
                            tmp = _save_b64_temp(body.get("image_b64", ""), body.get("filename", "sheet.png"))
                            tmp_files.append(tmp)
                            palette = ProjectManifest.load(svc.project_dir(name)).palette
                            self._send_json(material_preview(tmp, palette, str(body["sheet_key"]),
                                                             body.get("cleanup", "standard"), body.get("clean_green") is True))
                            return
                        if action == "static-import":
                            tmp = _save_b64_temp(body.get("image_b64", ""), body.get("filename", "sheet.png"))
                            tmp_files.append(tmp)
                            self._send_json(svc.import_static_sheet(name, str(body["sheet_key"]), tmp,
                                                                     cleanup=body.get("cleanup", "standard"),
                                                                     cuts=body.get("cuts"),
                                                                     clean_green=body.get("clean_green") is True))
                            return
                        if action == "import-sprites":
                            items = body.get("files")
                            if not isinstance(items, list) or len(items) != 17:
                                raise ImageValidationError("Expected exactly 17 files.")
                            files_map: Dict[str, Path] = {}
                            for idx, it in enumerate(items):
                                if not isinstance(it, dict):
                                    raise ImageValidationError(f"Invalid item at index {idx}.")
                                fn = str(it.get("filename") or f"{idx+1:02d}.png")
                                if fn in files_map:
                                    raise ImageValidationError(f"Duplicate file name: {fn}")
                                tp = _save_b64_temp(it.get("image_b64", ""), fn)
                                tmp_files.append(tp)
                                files_map[fn] = tp
                            res = svc.import_existing_17_sprites(
                                name,
                                files_map,
                                also_prepare_pilot=body.get("also_prepare_pilot") is True,
                                cleanup=body.get("cleanup", "standard"),
                                clean_green=body.get("clean_green") is True,
                            )
                            self._send_json(res)
                            return
                        if action == "replace-state":
                            tmp = _save_b64_temp(body.get("image_b64", ""), body.get("filename", "state.png"))
                            tmp_files.append(tmp)
                            self._send_json(svc.replace_single_state(name, str(body["state"]), tmp))
                            return
                        if action == "import-bframe":
                            tmp = _save_b64_temp(body.get("image_b64", ""), body.get("filename", "bframe.png"))
                            tmp_files.append(tmp)
                            self._send_json(svc.import_bframe_state(name, str(body["state"]), tmp))
                            return
                        if action == "static-build":
                            self._send_json(svc.build_static(name, force=bool(body.get("force", False))))
                            return
                        if action == "animate":
                            self._send_json(svc.build_animated(name, force=bool(body.get("force", False))))
                            return
                        if action == "package":
                            self._send_json(svc.package_project(
                                name,
                                presets=body.get("presets") or ["C"],
                                platforms=body.get("platforms") or ["windows", "macos"],
                                mode=str(body.get("mode") or "animated"),
                                include_pointer_only=bool(body.get("pointer_only", False)),
                                force=bool(body.get("force", False)),
                            ))
                            return
                        if action == "apply":
                            self._send_json(svc.apply_project(
                                name,
                                preset=str(body.get("preset") or "C"),
                                mode=str(body.get("mode") or "animated"),
                                confirm_system=body.get("confirm_system", False),
                            ))
                            return

                self._send_json({"error": f"Unknown endpoint: {path}"}, status=HTTPStatus.NOT_FOUND)
            except _PayloadTooLargeError as exc:
                self._send_json({"error": _sanitize_client_error(exc), "payload_too_large": True}, status=HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
            except _RequestSecurityError as exc:
                if not body_read:
                    self._drain_small_body()
                self._send_json({"error": _sanitize_client_error(exc), "security_blocked": True}, status=HTTPStatus.FORBIDDEN)
            except ExternalUploadConfirmationRequiredError as exc:
                self._send_json({"error": _sanitize_client_error(exc), "confirmation_required": True, "upload_confirmation_required": True}, status=HTTPStatus.FORBIDDEN)
            except (PaidConfirmationRequiredError, PermissionError) as exc:
                self._send_json({"error": _sanitize_client_error(exc), "confirmation_required": True}, status=HTTPStatus.FORBIDDEN)
            except (StageTransitionError, FileExistsError, ProjectBusyError) as exc:
                self._send_json({"error": _sanitize_client_error(exc), "busy": isinstance(exc, ProjectBusyError)}, status=HTTPStatus.CONFLICT)
            except (AnalysisValidationError, ImageValidationError) as exc:
                self._send_json(
                    {"error": _sanitize_client_error(exc), "validation_error": True, "errors": getattr(exc, "errors", [_sanitize_client_error(exc)]),
                     "qa_report": getattr(exc, "qa_report", None), "rework_card": getattr(exc, "rework_card", None)},
                    status=HTTPStatus.UNPROCESSABLE_ENTITY,
                )
            except ProviderAPIError as exc:
                self._send_json(exc.to_dict(), status=HTTPStatus.BAD_GATEWAY)
            except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
                # The browser has already closed the stream. A second response will also fail.
                self.close_connection = True
            except Exception as exc:
                self._send_json({"error": _sanitize_client_error(exc)}, status=HTTPStatus.BAD_REQUEST)
            finally:
                for tf in tmp_files:
                    try:
                        tf.unlink(missing_ok=True)
                    except OSError:
                        pass

    srv = _WorkbenchServer((host, port), StudioHandler)
    srv.session_token = token  # type: ignore[attr-defined]
    return srv


def run_web_server(
    host: str = "127.0.0.1",
    port: int = 7860,
    projects_root: Optional[Path] = None,
    open_browser: bool = True,
    allow_remote: bool = False,
) -> None:
    if not _is_loopback_host(host) and allow_remote:
        print(
            f"[SECURITY WARNING] Binding Cursor Studio to non-loopback address {host}:{port}. "
            "Only expose this port on trusted private networks."
        )
    server = create_server(host=host, port=port, projects_root=projects_root, allow_remote=allow_remote)
    actual_port = server.server_address[1]
    url = f"http://{host}:{actual_port}"
    print(f"Cursor Studio Local Workbench v{__version__} running at {url} (Press Ctrl+C to stop)")
    if open_browser:
        try:
            webbrowser.open(url)
        except Exception:
            pass
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down Cursor Studio Workbench.")
    finally:
        server.server_close()
