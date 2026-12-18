"""Offline 127.0.0.1 loopback server simulating HTTP errors, restrictions, changed layouts, and video checkpoints."""

from __future__ import annotations

import html
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit


def _results_cards_html(*, changed_layout: bool) -> str:
    tag = "article" if changed_layout else "div"
    cls = "" if changed_layout else 'class="search-result-item" data-jarvis-result="true"'
    return f"""
    <header><nav><a href="/nav-home">Home Nav Link</a></nav></header>
    <div id="contents" data-jarvis-search-layout="{'v2' if changed_layout else 'v1'}">
      <{tag} {cls} data-sponsored="true" data-result-kind="video">
        <span class="sponsored-badge">Sponsored</span>
        <h3><a href="/watch?v=sponsored_ad">Sponsored Python Video Ad</a></h3>
      </{tag}>
      <{tag} {cls} data-result-kind="video">
        <h3><a href="/watch?v=first_eligible_001">Python Full Course for Beginners</a></h3>
      </{tag}>
      <{tag} {cls} data-result-kind="video">
        <h3><a href="/watch?v=first_eligible_001">Python Full Course Duplicate Link</a></h3>
      </{tag}>
      <{tag} {cls} data-result-kind="channel">
        <h3><a href="/@CodeChannel">CodeChannel Official</a></h3>
      </{tag}>
      <{tag} {cls} data-result-kind="video">
        <h3><a href="/watch?v=second_eligible_002">Advanced Python Decorators</a></h3>
      </{tag}>
      <{tag} {cls} data-result-kind="video" style="display:none">
        <h3><a href="/watch?v=hidden_999">Hidden Decorative Result</a></h3>
      </{tag}>
    </div>
    """


class FailureAndCheckpointFixtureServer:
    """Self-contained loopback HTTP server for Part 3.5 & Phase 03 exit-gate testing."""

    def __init__(self, fixtures_dir: Path | None = None) -> None:
        self._fixtures_dir = fixtures_dir or Path(__file__).resolve().parent
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    def __enter__(self) -> FailureAndCheckpointFixtureServer:
        self.start()
        return self

    def __exit__(self, *_args: Any) -> None:
        self.stop()

    @property
    def port(self) -> int:
        if self._server is None:
            raise RuntimeError("Failure fixture server not started.")
        return int(self._server.server_address[1])

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def start(self) -> None:
        if self._server is not None:
            return
        wav_bytes = (self._fixtures_dir / "media" / "sample.wav").read_bytes()

        class _Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

            def _send(self, code: int, body: bytes, ctype: str = "text/html; charset=utf-8", extra_headers: dict[str, str] | None = None) -> None:
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                if extra_headers:
                    for k, v in extra_headers.items():
                        self.send_header(k, v)
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self) -> None:  # noqa: N802
                parts = urlsplit(self.path)
                path = parts.path
                qs = parse_qs(parts.query, keep_blank_values=True, encoding="utf-8", errors="replace")

                if path == "/media/sample.wav":
                    self._send(HTTPStatus.OK, wav_bytes, "audio/wav", {"Accept-Ranges": "bytes"})
                    return
                if path in {"/", "/success"}:
                    self._send(HTTPStatus.OK, b"<html><head><title>Fixture Success</title></head><body><h1>Success Page</h1></body></html>")
                    return
                if path in {"/search", "/results"}:
                    q = qs.get("q", qs.get("search_query", [""]))[0]
                    esc = html.escape(q, quote=True)
                    page = f"<html><head><title>Results - {esc}</title></head><body><h1>Results for {esc}</h1>{_results_cards_html(changed_layout=False)}</body></html>"
                    self._send(HTTPStatus.OK, page.encode("utf-8"))
                    return
                if path == "/changed-layout":
                    page = f"<html><head><title>Changed Layout Results</title></head><body><h1>Updated Feed</h1>{_results_cards_html(changed_layout=True)}</body></html>"
                    self._send(HTTPStatus.OK, page.encode("utf-8"))
                    return
                if path == "/watch":
                    vid = html.escape(qs.get("v", ["unknown"])[0], quote=True)
                    no_media = qs.get("no_media", ["0"])[0] == "1"
                    media_html = (
                        "<div data-jarvis-content-unavailable='true'>Video stream missing.</div>"
                        if no_media
                        else '<video id="v" width="480" height="270" muted controls preload="auto" src="/media/sample.wav"></video>'
                    )
                    page = f"<html><head><title>Watch {vid}</title></head><body><h1>Playing {vid}</h1>{media_html}</body></html>"
                    self._send(HTTPStatus.OK, page.encode("utf-8"))
                    return
                if path == "/not-found":
                    self._send(HTTPStatus.NOT_FOUND, b"<html><head><title>404 Not Found</title></head><body>Not found</body></html>")
                    return
                if path == "/forbidden":
                    self._send(HTTPStatus.FORBIDDEN, b"<html><head><title>403 Forbidden</title></head><body>Forbidden</body></html>")
                    return
                if path == "/unauthorized":
                    self._send(HTTPStatus.UNAUTHORIZED, b"<html><head><title>401 Unauthorized</title></head><body>Unauthorized</body></html>")
                    return
                if path == "/rate-limited":
                    self._send(HTTPStatus.TOO_MANY_REQUESTS, b"<html><head><title>429 Rate Limited</title></head><body>Too many requests</body></html>", extra_headers={"Retry-After": "45"})
                    return
                if path == "/server-error":
                    self._send(HTTPStatus.INTERNAL_SERVER_ERROR, b"<html><head><title>500 Error</title></head><body>Server error</body></html>")
                    return
                if path == "/service-unavailable":
                    self._send(HTTPStatus.SERVICE_UNAVAILABLE, b"<html><head><title>503 Unavailable</title></head><body>Unavailable</body></html>", extra_headers={"Retry-After": "10"})
                    return
                if path == "/gateway-timeout":
                    self._send(HTTPStatus.GATEWAY_TIMEOUT, b"<html><head><title>504 Gateway Timeout</title></head><body>Timeout</body></html>")
                    return
                if path == "/delayed-response":
                    time.sleep(1.8)
                    self._send(HTTPStatus.OK, b"<html><head><title>Delayed Response</title></head><body>Done</body></html>")
                    return
                if path == "/redirect":
                    self.send_response(HTTPStatus.FOUND)
                    self.send_header("Location", "/success")
                    self.end_headers()
                    return
                if path == "/login-required":
                    self._send(HTTPStatus.OK, b"<html data-jarvis-page-state='login_required'><head><title>Sign In Required</title></head><body><form action='/signin' data-jarvis-auth-required='true'><input type='password' /></form></body></html>")
                    return
                if path == "/consent-required":
                    self._send(HTTPStatus.OK, b"<html data-jarvis-page-state='consent_required'><head><title>Cookie Consent</title></head><body><div id='consent-dialog' data-jarvis-consent-dialog='true'>Consent needed</div></body></html>")
                    return
                if path == "/challenge":
                    self._send(HTTPStatus.OK, b"<html data-jarvis-page-state='captcha_or_challenge'><head><title>Verify You Are Human</title></head><body><div id='captcha-challenge' data-jarvis-captcha='true'>Challenge</div></body></html>")
                    return
                if path == "/blocked-content":
                    self._send(HTTPStatus.OK, b"<html data-jarvis-page-state='access_forbidden'><head><title>Content Blocked</title></head><body><div data-jarvis-blocked-content='true'>Region blocked</div></body></html>")
                    return
                if path == "/empty-results":
                    self._send(HTTPStatus.OK, b"<html data-jarvis-page-state='empty_results'><head><title>No Results</title></head><body><div id='empty-results-marker' data-jarvis-empty-results='true'>No results found.</div></body></html>")
                    return
                if path == "/unsupported-layout":
                    self._send(HTTPStatus.OK, b"<html><head><title>Unrecognized Site</title></head><body><div><a href='/watch?v=trap'>Trap Arbitrary Link</a></div></body></html>")
                    return
                if path == "/media-unavailable":
                    self._send(HTTPStatus.OK, b"<html data-jarvis-page-state='content_unavailable'><head><title>Media Unavailable</title></head><body><div data-jarvis-content-unavailable='true'>Unavailable</div></body></html>")
                    return
                self._send(HTTPStatus.NOT_FOUND, b"<html><head><title>404</title></head><body>Missing route</body></html>")

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self._thread = threading.Thread(
            target=self._server.serve_forever,
            name="jarvis-failure-fixture-server",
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
