"""Offline loopback HTTP fixture server simulating Google & YouTube search endpoints."""

from __future__ import annotations

import html
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit


class SearchTestFixtureServer:
    """In-process loopback HTTP server bound exclusively to 127.0.0.1:0 for offline search verification."""

    def __init__(self, fixtures_dir: Path | None = None) -> None:
        self._fixtures_dir = fixtures_dir or Path(__file__).resolve().parent
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    def __enter__(self) -> SearchTestFixtureServer:
        self.start()
        return self

    def __exit__(self, *_args: Any) -> None:
        self.stop()

    @property
    def port(self) -> int:
        if self._server is None:
            raise RuntimeError("Search fixture server not started.")
        return int(self._server.server_address[1])

    @property
    def host_port(self) -> str:
        return f"127.0.0.1:{self.port}"

    @property
    def base_url(self) -> str:
        return f"http://{self.host_port}"

    def start(self) -> None:
        if self._server is not None:
            return
        fixtures_dir = self._fixtures_dir
        google_tpl = (fixtures_dir / "google_search_fixture.html").read_text(encoding="utf-8")
        youtube_tpl = (fixtures_dir / "youtube_search_fixture.html").read_text(encoding="utf-8")

        class _Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

            def do_GET(self) -> None:  # noqa: N802
                parts = urlsplit(self.path)
                path = parts.path
                qs = parse_qs(parts.query, keep_blank_values=True, encoding="utf-8", errors="replace")

                if path == "/search":
                    q_vals = qs.get("q")
                    if not q_vals:
                        body = b"<html><head><title>Missing Query</title></head><body>Missing q</body></html>"
                        self._send_html(HTTPStatus.OK, body)
                        return
                    raw_q = q_vals[0]
                    if raw_q == "__trigger_consent__":
                        self.send_response(HTTPStatus.FOUND)
                        self.send_header("Location", "/consent")
                        self.end_headers()
                        return
                    if raw_q == "__trigger_mismatch__":
                        self.send_response(HTTPStatus.FOUND)
                        self.send_header("Location", "/search?q=rewritten_query")
                        self.end_headers()
                        return
                    if raw_q == "__trigger_429__":
                        body = b"<html><head><title>429 Too Many Requests</title></head><body>Rate limited</body></html>"
                        self._send_html(HTTPStatus.TOO_MANY_REQUESTS, body)
                        return
                    if raw_q == "__trigger_500__":
                        body = b"<html><head><title>500 Server Error</title></head><body>Server failure</body></html>"
                        self._send_html(HTTPStatus.INTERNAL_SERVER_ERROR, body)
                        return
                    escaped = html.escape(raw_q, quote=True)
                    rendered = google_tpl.replace("{{ESCAPED_QUERY}}", escaped).encode("utf-8")
                    self._send_html(HTTPStatus.OK, rendered)
                elif path == "/results":
                    q_vals = qs.get("search_query")
                    if not q_vals:
                        body = b"<html><head><title>Missing Search Query</title></head><body>Missing search_query</body></html>"
                        self._send_html(HTTPStatus.OK, body)
                        return
                    escaped = html.escape(q_vals[0], quote=True)
                    rendered = youtube_tpl.replace("{{ESCAPED_QUERY}}", escaped).encode("utf-8")
                    self._send_html(HTTPStatus.OK, rendered)
                elif path == "/consent":
                    body = (
                        b"<html><head><title>Consent Required</title></head>"
                        b"<body><h1>Cookie Consent</h1><p>Manual approval required.</p></body></html>"
                    )
                    self._send_html(HTTPStatus.OK, body)
                else:
                    self.send_error(HTTPStatus.NOT_FOUND)

            def _send_html(self, status: HTTPStatus, body: bytes) -> None:
                self.send_response(status)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if self._server is not None:
            try:
                self._server.shutdown()
                self._server.server_close()
            except OSError:
                pass
            self._server = None
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None
