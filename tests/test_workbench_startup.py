"""The browser must reach this workbench even when an older one is running."""
import json
import os
import socket
import threading
from contextlib import contextmanager
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.request import ProxyHandler, build_opener

from cursor_studio import __version__
from cursor_studio.portable_app import _bind_server_with_fallback, _probe_existing_instance
from cursor_studio.web.server import create_server


@contextmanager
def serving(server):
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server.server_port
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_legacy_server_with_reuse_address_gets_a_different_port(tmp_path):
    class LegacyServer(ThreadingHTTPServer):
        allow_reuse_address = True

    with serving(LegacyServer(("127.0.0.1", 0), BaseHTTPRequestHandler)) as busy:
        # Windows permits concurrent bindings for two default HTTP servers.
        server, port = _bind_server_with_fallback("127.0.0.1", busy, tmp_path, lambda: None)
        with serving(server):
            assert port != busy
            if os.name == "nt":
                assert server.socket.getsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE)
            with build_opener(ProxyHandler({})).open(f"http://127.0.0.1:{port}/", timeout=5) as r:
                html = r.read()
                assert b'id="start"' in html and b'src="/static/studio.js"' in html


def test_reuse_checks_the_running_instance_and_workbench_revision(tmp_path, monkeypatch):
    lock = tmp_path / "portable_instance.json"
    with serving(create_server(port=0, projects_root=tmp_path)) as port:
        info = dict(host="127.0.0.1", port=port, version=__version__, pid=os.getpid())
        for change in ({"pid": -1}, {"version": "previous"}):
            lock.write_text(json.dumps({**info, **change}), encoding="utf8")
            assert _probe_existing_instance(lock) is None
        lock.write_text(json.dumps({**info, "url": "invalid"}), encoding="utf8")
        assert _probe_existing_instance(lock)["url"] == f"http://127.0.0.1:{port}"
        monkeypatch.setattr("cursor_studio.portable_app.WORKBENCH_REVISION", "later")
        assert _probe_existing_instance(lock) is None
