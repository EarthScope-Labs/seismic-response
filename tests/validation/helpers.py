"""Shared test data paths, canned service responses and condition helpers."""

from __future__ import annotations

import json
import socketserver
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from seismic_response.validation import Violation, read_document
from seismic_response.validation.conditions import Condition
from seismic_response.validation.engine import is_empty
from seismic_response.validation.model import Network, Station

DATA = Path(__file__).parent / "data"

# Response from https://www.fdsn.org/ws/networks/1/query?fdsn_code=5D
NETWORKS_5D_JSON = json.dumps(
    {
        "networks": [
            {"fdsn_code": "5D", "name": "LuxBB", "doi": "", "start_date": "2009-01-01",
             "end_date": "2020-12-31"},
            {"fdsn_code": "5D", "name": "Mikroseismisches Kandel Elztal Experiment",
             "doi": "10.7914/SN/5D_2021", "start_date": "2021-01-01", "end_date": "2025-12-31"},
            {"fdsn_code": "5D", "name": "NMT Summer 2026 SMB nodal deployment",
             "doi": "10.7914/0304-mf50", "start_date": "2026-01-01", "end_date": "2026-12-31"},
        ]
    }
)  # fmt: skip


def data(name: str) -> Path:
    return DATA / name


def load(name: str):
    return read_document(DATA / name)


def first_network(name: str):
    return load(name).networks[0]


def first_station(name: str):
    return first_network(name).stations[0]


def first_channel(name: str):
    return first_station(name).channels[0]


def evaluate(condition: Condition, node) -> list[Violation]:
    """Evaluate ``condition`` on a network, station or channel the way the validator does.

    A channel is evaluated by the condition's response check if it has one. Restricted
    channels and empty responses pass.
    """
    if isinstance(node, Network):
        return condition.evaluate_network(node)
    if isinstance(node, Station):
        return condition.evaluate_station(node)
    if condition.is_restricted(node):
        return []
    if type(condition).evaluate_response is Condition.evaluate_response:
        return condition.evaluate_channel(node)
    if is_empty(node.response):
        return []
    return condition.evaluate_response(node, node.response)


def outcome(violations: list[Violation]) -> str:
    """``"pass"`` for no violations, else ``"error"`` if any is an error, or ``"warning"``."""
    if not violations:
        return "pass"
    return "error" if any(v.is_error for v in violations) else "warning"


def descriptions(violations: list[Violation]) -> list[str]:
    return [v.description for v in violations]


class _LocalHTTPServer(ThreadingHTTPServer):
    daemon_threads = True

    def server_bind(self):
        # HTTPServer.server_bind resolves the host's FQDN, which can stall on DNS.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


class FakeNetworksServer:
    """Local FDSN networks service; ``handler(code)`` returns ``(status, body or None)``."""

    def __init__(self, handler) -> None:
        self.calls: list[str] = []
        calls = self.calls

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                code = parse_qs(urlparse(self.path).query).get("fdsn_code", [""])[0]
                calls.append(code)
                status, body = handler(code)
                self.send_response(status)
                if body is None:
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                payload = body.encode("utf-8")
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *args):
                pass

        self.server = _LocalHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, args=(0.05,), daemon=True)
        self.thread.start()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server.server_address[1]}/query"

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()
