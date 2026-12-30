"""
Windows Zero-Install Portable Launcher for Cursor Studio (`CursorStudio.exe`).

Design guarantees (Sec. 5):
- Zero Python / pip / Node.js / GPU / admin rights required for end users
- Full Unicode / Chinese / space / apostrophe path safety from any CWD
- Clean separation between read-only app `runtime/` and user workspace (`%LOCALAPPDATA%\\CursorStudio\\projects`)
  so upgrading Cursor Studio NEVER overwrites user projects
- Single-instance detection: if Cursor Studio is already running for this state dir, reuses/opens it cleanly
- Automatic port-conflict fallback (`7860..7884`, then OS ephemeral port)
- Opens browser ONLY after the HTTP server is verified listening
- Explicit graceful exit via browser "Shut Down Workbench" (`POST /api/system/shutdown`) or Ctrl+C
"""

from __future__ import annotations

import argparse
import http.client
import json
import os
import socket
import sys
import threading
import webbrowser
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional, Tuple

from cursor_studio import __version__
from cursor_studio.paths import (
    get_default_projects_root,
    get_examples_dir,
    get_presets_dir,
    get_user_state_dir,
    get_web_static_dir,
    is_frozen_portable,
)
from cursor_studio.schema import _atomic_write_bytes
from cursor_studio.web.server import WORKBENCH_REVISION, create_server


def _instance_lock_path() -> Path:
    return get_user_state_dir() / "portable_instance.json"


def _probe_existing_instance(lock_path: Path) -> Optional[dict]:
    """Return running instance metadata if lock file points to a live Cursor Studio workbench (proxy-free)."""
    if not lock_path.is_file():
        return None
    try:
        info = json.loads(lock_path.read_text(encoding="utf-8"))
        port = int(info.get("port", 0))
        host = str(info.get("host", "127.0.0.1"))
        if port <= 0 or host not in ("127.0.0.1", "localhost"):
            return None
        conn = http.client.HTTPConnection(host, port, timeout=1.5)
        try:
            conn.request("GET", "/api/health")
            resp = conn.getresponse()
            body = resp.read().decode("utf-8", errors="ignore")
            if resp.status == 200:
                meta = json.loads(body)
                if (
                    isinstance(meta, dict) and meta.get("ok") is True
                    and meta.get("app") == "cursor-studio"
                    and meta.get("version") == info.get("version") == __version__
                    and meta.get("workbench") == WORKBENCH_REVISION
                    and meta.get("pid") == info.get("pid") and isinstance(meta.get("pid"), int)
                ):
                    # Only open the local endpoint we just checked.
                    return {**info, "url": f"http://{host}:{port}"}
        finally:
            conn.close()
    except Exception:
        return None
    return None


def _bind_server_with_fallback(
    host: str,
    preferred_port: int,
    projects_root: Path,
    shutdown_cb,
) -> Tuple[object, int]:
    """Try preferred_port, then preferred_port+1..+24, then OS ephemeral port 0."""
    candidates: List[int] = [preferred_port] if preferred_port == 0 else list(range(preferred_port, min(preferred_port + 25, 65536))) + [0]
    last_err: Optional[Exception] = None
    for port in candidates:
        try:
            srv = create_server(
                host=host,
                port=port,
                projects_root=projects_root,
                allow_remote=False,
                shutdown_cb=shutdown_cb,
            )
            return srv, int(srv.server_address[1])
        except OSError as exc:
            last_err = exc
            continue
    raise RuntimeError(f"Could not bind local Cursor Studio server on {host}: {last_err}")


def _wait_for_port_ready(host: str, port: int, timeout_sec: float = 5.0) -> bool:
    import time
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        try:
            with socket.create_connection((host, port), timeout=0.25):
                return True
        except OSError:
            time.sleep(0.05)
    return False


def main(argv: Optional[List[str]] = None) -> int:
    # Allow CLI delegation via `CursorStudio.exe --cli <args...>` for diagnostics & version parity checks
    args_list = list(sys.argv[1:] if argv is None else argv)
    if args_list and args_list[0] == "--cli":
        from cursor_studio.cli import main as cli_main
        return cli_main(args_list[1:])

    parser = argparse.ArgumentParser(
        prog="CursorStudio",
        description=f"Cursor Studio v{__version__} — Portable Local Workbench Launcher",
    )
    parser.add_argument("--version", action="version", version=f"Cursor Studio {__version__}")
    parser.add_argument("--port", type=int, default=7860, help="Preferred local port (auto-falls back if busy)")
    parser.add_argument("--projects-dir", type=Path, default=None, help="Override user projects directory")
    parser.add_argument("--no-browser", action="store_true", help="Start server without opening a browser window")
    parser.add_argument("--check-resources", action="store_true", help="Verify bundled portable resources and exit")
    args = parser.parse_args(args_list)

    if args.check_resources:
        presets_ok = (get_presets_dir() / "default_17_states.json").is_file()
        examples_ok = (get_examples_dir() / "demo_mascot" / "mascot_ref.png").is_file()
        web_ok = all((get_web_static_dir() / name).is_file() for name in (
            "index.html", "studio.css", "studio.js", "i18n.js", "favicon.svg",
            "locales/en-US.json", "locales/zh-CN.json", "demo_mascot.gif", "demo_sprite.gif", "demo_robo.gif",
            "demo_ink.gif", "demo_pixel.gif", "library.js", "library.css", "portrait.js", "portrait.css", "materials.js",
            "materials.css", "animation-editor.js",
        ))
        report = {
            "version": __version__,
            "frozen": is_frozen_portable(),
            "presets_ok": presets_ok,
            "examples_ok": examples_ok,
            "web_ok": web_ok,
            "projects_root": str(args.projects_dir.resolve() if args.projects_dir else get_default_projects_root()),
        }
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if (presets_ok and examples_ok and web_ok) else 1

    # Always force manual offline default unless user explicitly configured otherwise
    os.environ.setdefault("CURSOR_STUDIO_PROVIDER", "manual")

    lock_path = _instance_lock_path()
    existing = _probe_existing_instance(lock_path)
    if existing is not None:
        url = str(existing.get("url") or f"http://127.0.0.1:{existing['port']}")
        print(f"Cursor Studio is already running at {url} (PID {existing.get('pid')}). Reusing existing instance.")
        if not args.no_browser:
            try:
                webbrowser.open(url)
            except Exception:
                pass
        return 0

    projects_root = args.projects_dir.expanduser().resolve() if args.projects_dir else get_default_projects_root()
    projects_root.mkdir(parents=True, exist_ok=True)

    stop_event = threading.Event()
    server_box: List[object] = []

    def _request_shutdown() -> None:
        stop_event.set()
        if server_box:
            try:
                server_box[0].shutdown()  # type: ignore[attr-defined]
            except Exception:
                pass

    host = "127.0.0.1"
    server, actual_port = _bind_server_with_fallback(host, int(args.port), projects_root, _request_shutdown)
    server_box.append(server)
    url = f"http://{host}:{actual_port}"

    lock_payload = {
        "pid": os.getpid(),
        "version": __version__,
        "host": host,
        "port": actual_port,
        "url": url,
        "projects_root": str(projects_root),
        "started_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    _atomic_write_bytes(lock_path, json.dumps(lock_payload, indent=2, ensure_ascii=False).encode("utf-8"))

    print("=" * 64)
    print(f"  Cursor Studio v{__version__} (Portable Offline Workbench)")
    print(f"  URL:      {url}")
    print(f"  Projects: {projects_root}")
    print("  Tip: Use 'Shut Down Workbench' in the browser header or Ctrl+C to exit cleanly.")
    print("=" * 64, flush=True)

    srv_thread = threading.Thread(target=server.serve_forever, daemon=True)  # type: ignore[attr-defined]
    srv_thread.start()

    if _wait_for_port_ready(host, actual_port) and not args.no_browser:
        try:
            webbrowser.open(url)
        except Exception:
            pass

    try:
        while srv_thread.is_alive() and not stop_event.is_set():
            srv_thread.join(timeout=0.3)
    except KeyboardInterrupt:
        print("\nShutting down Cursor Studio Workbench...")
        _request_shutdown()
    finally:
        try:
            server.shutdown()  # type: ignore[attr-defined]
        except Exception:
            pass
        try:
            server.server_close()  # type: ignore[attr-defined]
        except Exception:
            pass
        # Cleanly remove lock file only if it still belongs to this PID
        try:
            if lock_path.is_file():
                cur = json.loads(lock_path.read_text(encoding="utf-8"))
                if int(cur.get("pid", -1)) == os.getpid():
                    lock_path.unlink(missing_ok=True)
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
