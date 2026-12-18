"""Offline loopback HTTP fixture server for browser media, tabs, and history verification."""

from __future__ import annotations

import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit


class MediaAndTabsFixtureServer:
    """In-process 127.0.0.1 HTTP server serving offline media and multi-tab HTML fixtures."""

    def __init__(self, fixtures_dir: Path | None = None) -> None:
        self._fixtures_dir = fixtures_dir or Path(__file__).resolve().parent
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    def __enter__(self) -> MediaAndTabsFixtureServer:
        self.start()
        return self

    def __exit__(self, *_args: Any) -> None:
        self.stop()

    @property
    def port(self) -> int:
        if self._server is None:
            raise RuntimeError("Media fixture server not started.")
        return int(self._server.server_address[1])

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def start(self) -> None:
        if self._server is not None:
            return
        root = self._fixtures_dir
        wav_bytes = (root / "media" / "sample.wav").read_bytes()
        html_files = {
            "/": "tab_one.html",
            "/tab_one.html": "tab_one.html",
            "/tab_two.html": "tab_two.html",
            "/tab_three.html": "tab_three.html",
            "/media_player.html": "media_player.html",
            "/multiple_players.html": "multiple_players.html",
            "/player_unavailable.html": "player_unavailable.html",
        }
        cache = {route: (root / fname).read_bytes() for route, fname in html_files.items()}

        class _Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

            def do_GET(self) -> None:  # noqa: N802
                path = urlsplit(self.path).path
                if path == "/media/sample.wav":
                    self.send_response(HTTPStatus.OK)
                    self.send_header("Content-Type", "audio/wav")
                    self.send_header("Content-Length", str(len(wav_bytes)))
                    self.send_header("Accept-Ranges", "bytes")
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(wav_bytes)
                    return
                if path in cache:
                    body = cache[path]
                    self.send_response(HTTPStatus.OK)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(body)
                    return
                self.send_response(HTTPStatus.NOT_FOUND)
                self.end_headers()

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self._thread = threading.Thread(
            target=self._server.serve_forever,
            name="jarvis-media-fixture-server",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None
