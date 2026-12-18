"""Strict loopback-only standard-library HTTP client for local llama.cpp communication."""

from __future__ import annotations

import http.client
import json
from typing import Any

from jarvis_lite.brain.local_model.errors import (
    MODEL_AUTHENTICATION_FAILED,
    MODEL_GENERATION_TIMEOUT,
    MODEL_INFERENCE_FAILED,
    MODEL_RESPONSE_INVALID,
    MODEL_RESPONSE_TOO_LARGE,
    MODEL_SERVER_UNVERIFIED,
    LocalModelError,
)

_MAX_RESPONSE_BYTES = 1024 * 1024  # 1 MiB strict cap
_ALLOWED_ROUTES = frozenset({"/health", "/v1/models", "/tokenize", "/v1/chat/completions"})


class LocalInferenceClient:
    """Communicates exclusively with a JARVIS-owned 127.0.0.1 HTTP server (zero external egress)."""

    def __init__(
        self,
        *,
        host: str = "127.0.0.1",
        port: int,
        api_token: str = "",
        connect_timeout: float = 3.0,
        max_response_bytes: int = _MAX_RESPONSE_BYTES,
    ) -> None:
        if host != "127.0.0.1":
            raise LocalModelError(
                f"Rejected non-loopback inference host '{host}'.",
                MODEL_SERVER_UNVERIFIED,
            )
        if not (1 <= port <= 65535):
            raise LocalModelError(f"Invalid loopback port {port}.", MODEL_SERVER_UNVERIFIED)
        self._host = host
        self._port = port
        self._api_token = api_token
        self._connect_timeout = connect_timeout
        self._max_response_bytes = max_response_bytes

    @property
    def endpoint_summary(self) -> str:
        return f"http://{self._host}:{self._port}"

    def _request_json(
        self,
        method: str,
        route: str,
        *,
        body: dict[str, Any] | None = None,
        timeout_seconds: float = 10.0,
    ) -> tuple[int, dict[str, Any]]:
        if route not in _ALLOWED_ROUTES:
            raise LocalModelError(f"Route '{route}' is not an approved local API route.", MODEL_INFERENCE_FAILED)

        headers: dict[str, str] = {"Accept": "application/json", "Connection": "close"}
        if self._api_token:
            headers["Authorization"] = f"Bearer {self._api_token}"
        payload_bytes: bytes | None = None
        if body is not None:
            payload_bytes = json.dumps(body, ensure_ascii=False, allow_nan=False).encode("utf-8")
            headers["Content-Type"] = "application/json"

        conn = http.client.HTTPConnection(
            self._host,
            self._port,
            timeout=min(self._connect_timeout, timeout_seconds) if method == "GET" else timeout_seconds,
        )
        try:
            conn.request(method, route, body=payload_bytes, headers=headers)
            resp = conn.getresponse()
            if resp.status in {301, 302, 303, 307, 308}:
                raise LocalModelError("HTTP redirects are forbidden from local inference endpoint.", MODEL_SERVER_UNVERIFIED)

            chunks: list[bytes] = []
            total = 0
            while True:
                part = resp.read(65536)
                if not part:
                    break
                total += len(part)
                if total > self._max_response_bytes:
                    raise LocalModelError(
                        f"Local inference response exceeded {self._max_response_bytes} bytes.",
                        MODEL_RESPONSE_TOO_LARGE,
                    )
                chunks.append(part)

            raw_bytes = b"".join(chunks)
            if resp.status in {401, 403}:
                raise LocalModelError(
                    f"Local server rejected ephemeral credential (HTTP {resp.status}).",
                    MODEL_AUTHENTICATION_FAILED,
                )

            try:
                text = raw_bytes.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise LocalModelError("Local inference response contained invalid UTF-8.", MODEL_RESPONSE_INVALID) from exc

            if not text.strip():
                if resp.status >= 400:
                    raise LocalModelError(f"Empty error response HTTP {resp.status}.", MODEL_INFERENCE_FAILED)
                raise LocalModelError("Local inference returned empty response body.", MODEL_RESPONSE_INVALID)

            try:
                parsed = json.loads(text)
            except ValueError as exc:
                raise LocalModelError(f"Malformed JSON from local inference endpoint: {exc}", MODEL_RESPONSE_INVALID) from exc

            if not isinstance(parsed, dict):
                raise LocalModelError("Expected JSON object from local inference endpoint.", MODEL_RESPONSE_INVALID)

            return int(resp.status), parsed
        except TimeoutError as exc:
            raise LocalModelError("Local inference request timed out.", MODEL_GENERATION_TIMEOUT) from exc
        except LocalModelError:
            raise
        except (OSError, http.client.HTTPException) as exc:
            raise LocalModelError(f"Loopback inference communication failed: {exc}", MODEL_INFERENCE_FAILED) from exc
        finally:
            try:
                conn.close()
            except Exception:  # noqa: BLE001
                pass

    def check_health(self, *, timeout_seconds: float = 2.0) -> tuple[int, dict[str, Any]]:
        return self._request_json("GET", "/health", timeout_seconds=timeout_seconds)

    def get_models(self, *, timeout_seconds: float = 3.0) -> tuple[int, dict[str, Any]]:
        return self._request_json("GET", "/v1/models", timeout_seconds=timeout_seconds)

    def tokenize(self, content: str, *, timeout_seconds: float = 3.0) -> list[int] | None:
        status, data = self._request_json("POST", "/tokenize", body={"content": content}, timeout_seconds=timeout_seconds)
        if status == 200 and isinstance(data.get("tokens"), list):
            return [int(t) for t in data["tokens"]]
        return None

    def chat_completion(
        self,
        *,
        model: str,
        messages: list[dict[str, str]],
        max_tokens: int,
        temperature: float,
        top_p: float,
        seed: int | None = 42,
        response_format: dict[str, Any] | None = None,
        grammar: str | None = None,
        timeout_seconds: float = 60.0,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "top_p": top_p,
            "stream": False,
        }
        if seed is not None:
            body["seed"] = seed
        if response_format is not None:
            body["response_format"] = response_format
        if grammar is not None:
            body["grammar"] = grammar
        status, data = self._request_json(
            "POST",
            "/v1/chat/completions",
            body=body,
            timeout_seconds=timeout_seconds,
        )
        if status != 200:
            err_msg = ""
            if isinstance(data.get("error"), dict):
                err_msg = str(data["error"].get("message", ""))
            code = "CONTEXT_LIMIT_EXCEEDED" if ("context" in err_msg.lower() or "exceed" in err_msg.lower()) else MODEL_INFERENCE_FAILED
            raise LocalModelError(
                err_msg or f"Chat completion failed with HTTP {status}.",
                code,
            )
        return data
