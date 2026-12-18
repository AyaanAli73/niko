"""Offline stdlib loopback fixture HTTP server for deterministic browser testing."""

from __future__ import annotations

import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any


class BrowserTestFixtureServer:
    """In-process loopback HTTP server bound exclusively to 127.0.0.1:0."""

    def __init__(self, fixtures_dir: Path | None = None, slow_seconds: float = 3.0) -> None:
        self._fixtures_dir = fixtures_dir or Path(__file__).resolve().parent
        self._slow_seconds = slow_seconds
        self._stop_event = threading.Event()
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    def __enter__(self) -> BrowserTestFixtureServer:
        self.start()
        return self

    def __exit__(self, *_args: Any) -> None:
        self.stop()

    @property
    def port(self) -> int:
        if self._server is None:
            raise RuntimeError("Fixture server not started.")
        return int(self._server.server_address[1])

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def start(self) -> None:
        if self._server is not None:
            return
        fixtures_dir = self._fixtures_dir
        stop_event = self._stop_event
        slow_seconds = self._slow_seconds

        class _Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

            def do_GET(self) -> None:  # noqa: N802
                path = self.path.split("?", 1)[0]
                if path in {"/", "/index.html"}:
                    body = (fixtures_dir / "index.html").read_bytes()
                    self.send_response(HTTPStatus.OK)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                elif path == "/second_page.html":
                    body = (fixtures_dir / "second_page.html").read_bytes()
                    self.send_response(HTTPStatus.OK)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                elif path == "/redirect":
                    self.send_response(HTTPStatus.FOUND)
                    self.send_header("Location", "/second_page.html")
                    self.end_headers()
                elif path == "/bad_redirect":
                    self.send_response(HTTPStatus.FOUND)
                    self.send_header("Location", "http://169.254.169.254/latest/meta-data/")
                    self.end_headers()
                elif path == "/not_found":
                    body = b"<html><head><title>404 Not Found</title></head><body>Missing</body></html>"
                    self.send_response(HTTPStatus.NOT_FOUND)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                elif path == "/server_error":
                    body = b"<html><head><title>500 Error</title></head><body>Server error</body></html>"
                    self.send_response(HTTPStatus.INTERNAL_SERVER_ERROR)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                elif path == "/slow":
                    stop_event.wait(timeout=slow_seconds)
                    body = b"<html><head><title>Slow Page</title></head><body>Done</body></html>"
                    self.send_response(HTTPStatus.OK)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    try:
                        self.wfile.write(body)
                    except OSError:
                        pass
                else:
                    self.send_error(HTTPStatus.NOT_FOUND)

        self._stop_event.clear()
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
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
