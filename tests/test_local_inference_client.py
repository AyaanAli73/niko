"""Integration tests for LocalInferenceClient against a real 127.0.0.1 HTTP test server."""

from __future__ import annotations

import http.server
import json
import threading
from typing import Any

import pytest

from jarvis_lite.brain.local_model.errors import (
    MODEL_AUTHENTICATION_FAILED,
    MODEL_RESPONSE_INVALID,
    MODEL_SERVER_UNVERIFIED,
    LocalModelError,
)
from jarvis_lite.brain.local_model.local_client import LocalInferenceClient


class _MockLlamaHandler(http.server.BaseHTTPRequestHandler):
    expected_token: str = ""
    mode: str = "normal"

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A003
        return

    def do_GET(self) -> None:  # noqa: N802
        auth = self.headers.get("Authorization", "")
        if self.expected_token and auth != f"Bearer {self.expected_token}":
            self.send_response(401)
            self.end_headers()
            self.wfile.write(b'{"error": "unauthorized"}')
            return
        if self.mode == "redirect":
            self.send_response(302)
            self.send_header("Location", "http://example.com/")
            self.end_headers()
            return
        if self.path == "/health":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"status": "ok"}')
            return
        if self.path == "/v1/models":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"data": [{"id": "qwen2_5_0_5b_instruct_q4_k_m"}]}')
            return
        self.send_response(404)
        self.end_headers()

    def do_POST(self) -> None:  # noqa: N802
        auth = self.headers.get("Authorization", "")
        if self.expected_token and auth != f"Bearer {self.expected_token}":
            self.send_response(401)
            self.end_headers()
            self.wfile.write(b'{"error": "unauthorized"}')
            return
        length = int(self.headers.get("Content-Length", "0"))
        _ = self.rfile.read(length)
        if self.mode == "malformed_json":
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"{not-valid-json")
            return
        if self.path == "/tokenize":
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"tokens": [101, 202, 303]}')
            return
        if self.path == "/v1/chat/completions":
            payload = {
                "choices": [{"message": {"role": "assistant", "content": "Hello from local model."}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 12, "completion_tokens": 5},
            }
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps(payload).encode("utf-8"))
            return
        self.send_response(404)
        self.end_headers()


@pytest.fixture()
def loopback_server():
    class _Handler(_MockLlamaHandler):
        pass

    _Handler.expected_token = "secret-test-token"
    _Handler.mode = "normal"
    srv = http.server.HTTPServer(("127.0.0.1", 0), _Handler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        yield srv, port, _Handler
    finally:
        srv.shutdown()
        srv.server_close()


def test_client_rejects_non_loopback_hosts() -> None:
    with pytest.raises(LocalModelError) as exc:
        LocalInferenceClient(host="0.0.0.0", port=8080)
    assert exc.value.error_code == MODEL_SERVER_UNVERIFIED

    with pytest.raises(LocalModelError) as exc2:
        LocalInferenceClient(host="api.openai.com", port=443)
    assert exc2.value.error_code == MODEL_SERVER_UNVERIFIED


def test_client_health_tokenize_and_completion_roundtrip(loopback_server) -> None:
    _srv, port, _handler = loopback_server
    client = LocalInferenceClient(host="127.0.0.1", port=port, api_token="secret-test-token")
    st, health = client.check_health()
    assert st == 200 and health["status"] == "ok"

    toks = client.tokenize("Hello")
    assert toks == [101, 202, 303]

    comp = client.chat_completion(
        model="qwen2_5_0_5b_instruct_q4_k_m",
        messages=[{"role": "user", "content": "Hi"}],
        max_tokens=32,
        temperature=0.2,
        top_p=0.9,
    )
    assert comp["choices"][0]["message"]["content"] == "Hello from local model."


def test_client_rejects_bad_auth_redirects_and_malformed_json(loopback_server) -> None:
    _srv, port, handler = loopback_server
    wrong_client = LocalInferenceClient(host="127.0.0.1", port=port, api_token="wrong-token")
    with pytest.raises(LocalModelError) as exc1:
        wrong_client.check_health()
    assert exc1.value.error_code == MODEL_AUTHENTICATION_FAILED

    client = LocalInferenceClient(host="127.0.0.1", port=port, api_token="secret-test-token")
    handler.mode = "redirect"
    with pytest.raises(LocalModelError) as exc2:
        client.check_health()
    assert exc2.value.error_code == MODEL_SERVER_UNVERIFIED

    handler.mode = "malformed_json"
    with pytest.raises(LocalModelError) as exc3:
        client.chat_completion(
            model="m",
            messages=[{"role": "user", "content": "x"}],
            max_tokens=16,
            temperature=0.2,
            top_p=0.9,
        )
    assert exc3.value.error_code == MODEL_RESPONSE_INVALID
