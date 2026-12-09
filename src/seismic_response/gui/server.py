"""Local server for the response GUI.

``seismic-response gui`` starts this server on the loopback interface and opens the
page in a browser (or in a native window when ``pywebview`` is installed).  The
page talks to this process over a small JSON API, so everything runs locally and
offline.  The very same page also works with no server at all: when no API is
found it loads Pyodide and runs this package inside the browser
(see :func:`build_static`).
"""

from __future__ import annotations

import importlib.util
import io
import json
import shutil
import socket
import sys
import threading
import webbrowser
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import List, Optional
from urllib.parse import urlsplit

from .. import __version__, web_api

STATIC_DIR = Path(__file__).parent / "static"
PACKAGE_DIR = Path(__file__).resolve().parent.parent

_CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".svg": "image/svg+xml",
    ".ico": "image/x-icon",
}

_MAX_BODY = 64 * 1024 * 1024  # largest accepted upload (StationXML files can be big)


def _validator_dir() -> Optional[Path]:
    """Directory of the installed stationxml_validator package, without importing it."""
    try:
        spec = importlib.util.find_spec("stationxml_validator")
    except (ImportError, ValueError):
        return None
    if spec is None or not spec.submodule_search_locations:
        return None
    return Path(next(iter(spec.submodule_search_locations)))


def package_zip() -> bytes:
    """The package (without the GUI) as a zip of its Python sources, for loading into Pyodide.

    The stationxml_validator package, sources and XSD schemas, is added when installed.
    """
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(PACKAGE_DIR.rglob("*.py")):
            rel = path.relative_to(PACKAGE_DIR)
            if rel.parts[0] == "gui":
                continue
            zf.write(path, (Path("seismic_response") / rel).as_posix())
        validator = _validator_dir()
        if validator is not None:
            for path in sorted([*validator.rglob("*.py"), *validator.rglob("*.xsd")]):
                zf.write(path, (Path("stationxml_validator") / path.relative_to(validator)).as_posix())
    return buf.getvalue()


def build_static(dest: Path) -> None:
    """Write a self-contained static copy of the GUI (runs fully in-browser via Pyodide)."""
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    for f in STATIC_DIR.iterdir():
        if f.is_file():
            shutil.copy2(f, dest / f.name)
    (dest / "seismic_response.zip").write_bytes(package_zip())


class _Handler(BaseHTTPRequestHandler):
    server_version = f"seismic-response/{__version__}"
    timeout = 30  # seconds a connection may stall before it is dropped

    def log_message(self, fmt, *args):  # no request log
        pass

    def _host_ok(self) -> bool:
        """Reject requests whose Host/Origin is not this server (DNS rebinding / CSRF guard)."""
        port = self.server.server_address[1]
        allowed = {f"127.0.0.1:{port}", f"localhost:{port}", f"[::1]:{port}"}
        if self.headers.get("Host", "") not in allowed:
            return False
        origin = self.headers.get("Origin")
        return origin is None or urlsplit(origin).netloc in allowed

    def _send(self, status: int, body: bytes, ctype: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", "frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        if not self._host_ok():
            return self._send(403, b"forbidden", "text/plain")
        path = urlsplit(self.path).path
        if path == "/api/ping":
            return self._send(200, json.dumps({"ok": True, "version": __version__}).encode(), "application/json")
        name = "index.html" if path in ("/", "") else path.lstrip("/")
        target = (STATIC_DIR / name).resolve()
        if STATIC_DIR.resolve() not in target.parents or not target.is_file():
            return self._send(404, b"not found", "text/plain")
        self._send(200, target.read_bytes(), _CONTENT_TYPES.get(target.suffix, "application/octet-stream"))

    def do_POST(self) -> None:  # noqa: N802
        if not self._host_ok():
            return self._send(403, b"forbidden", "text/plain")
        path = urlsplit(self.path).path
        if not path.startswith("/api/"):
            return self._send(404, b"not found", "text/plain")
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return self._send(400, b"bad length", "text/plain")
        if length < 0:
            return self._send(400, b"bad length", "text/plain")
        if length > _MAX_BODY:
            return self._send(413, b"too large", "text/plain")
        try:
            body = self.rfile.read(length)
        except TimeoutError:
            return self._send(408, b"request timeout", "text/plain")
        try:
            args = json.loads(body or b"[]")
            if not isinstance(args, list):
                raise ValueError("arguments must be a JSON array")
            with self.server.lock:  # the session store is shared
                result = web_api.call(path[len("/api/") :], *args)
        except Exception as exc:
            result = json.dumps({"ok": False, "error": f"Bad request: {exc}"})
        self._send(200, result.encode(), "application/json")


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    address_family = socket.AF_INET

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.lock = threading.Lock()


def serve(
    host: str = "127.0.0.1",
    port: int = 0,
    open_browser: bool = True,
    native: bool = False,
    files: Optional[List[str]] = None,
) -> int:
    """Run the GUI server until interrupted; returns a process exit code."""
    if host not in ("127.0.0.1", "localhost", "::1"):
        print("error: the GUI server only binds to the loopback interface", file=sys.stderr)
        return 2

    web_api.clear()
    for name in files or []:
        try:
            data = Path(name).read_bytes()
        except OSError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        res = json.loads(web_api.load(Path(name).name, data))  # type: ignore[arg-type]
        if not res.get("ok"):
            if "load" not in res:
                print(f"error: {name}: {res.get('error')}", file=sys.stderr)
                return 5
            # StationXML whose responses cannot be read is kept for validation, as when dropped on the page
            print(f"warning: {name}: {res.get('error')}", file=sys.stderr)

    server_class = _Server
    if host == "::1":
        server_class = type("_Server6", (_Server,), {"address_family": socket.AF_INET6})
    try:
        server = server_class((host, port), _Handler)
    except (OSError, OverflowError) as exc:  # port in use or out of range
        print(f"error: cannot listen on {host} port {port}: {exc}", file=sys.stderr)
        return 2
    url = f"http://{host if host != '::1' else '[::1]'}:{server.server_address[1]}/"
    print(f"seismic-response GUI at {url}  (Ctrl-C to quit)")

    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        if native:
            try:
                import webview  # type: ignore
            except ImportError:
                print(
                    "pywebview is not installed (pip install 'seismic-response[desktop]'); falling back to the browser",
                    file=sys.stderr,
                )
                native = False
            else:
                webview.create_window("Seismic Response", url, width=1280, height=860)
                webview.start()  # blocks until the window is closed
                return 0
        if open_browser and not native:
            webbrowser.open(url)
        while thread.is_alive():  # short joins keep Ctrl-C responsive on Windows
            thread.join(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
        server.server_close()
    return 0
