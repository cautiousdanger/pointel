"""HTTP client for local Ollama chat and embeddings."""

from __future__ import annotations

import json
import time
from typing import Any

import httpx

from app.core.config import Settings, get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)


class OllamaError(RuntimeError):
    """Raised when Ollama returns an error or invalid JSON."""


class OllamaClient:
    """Thin wrapper around Ollama /api/chat and /api/embeddings."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self._client = httpx.Client(
            base_url=self.settings.ollama_base_url.rstrip("/"),
            timeout=self.settings.ollama_timeout_seconds,
        )
        self._available: bool | None = None

    def close(self) -> None:
        """Close the underlying HTTP client."""
        self._client.close()

    def is_available(self) -> bool:
        """Fast probe — caches negative result for this client instance."""
        if self._available is not None:
            return self._available
        try:
            response = self._client.get("/api/tags", timeout=2.0)
            self._available = response.status_code < 500
        except Exception:  # noqa: BLE001
            self._available = False
        if not self._available:
            logger.warning("ollama_unavailable", base_url=self.settings.ollama_base_url)
        return self._available

    def chat_json(
        self,
        messages: list[dict[str, str]],
        json_schema: dict[str, Any],
        *,
        model: str | None = None,
        timeout: float | None = None,
    ) -> dict[str, Any]:
        """Call /api/chat with JSON-schema structured output; temperature 0."""
        if not self.is_available():
            raise OllamaError("Ollama is not reachable")
        model = model or self.settings.ollama_extraction_model
        payload = {
            "model": model,
            "messages": messages,
            "stream": False,
            "format": json_schema,
            "think": self.settings.ollama_thinking,
            "options": {
                "temperature": self.settings.ollama_temperature,
                "num_ctx": self.settings.ollama_num_ctx,
            },
        }
        return self._post_chat(payload, model, timeout=timeout)

    def chat_text(
        self,
        messages: list[dict[str, str]],
        *,
        model: str | None = None,
        timeout: float | None = None,
    ) -> str:
        """Call /api/chat and return assistant text (no schema).

        Uses ``ollama_chat_model`` by default so chat can differ from extraction.
        """
        if not self.is_available():
            raise OllamaError("Ollama is not reachable")
        model = (
            model
            or self.settings.ollama_chat_model
            or self.settings.ollama_extraction_model
        )
        payload = {
            "model": model,
            "messages": messages,
            "stream": False,
            "think": self.settings.ollama_thinking,
            "options": {
                "temperature": self.settings.ollama_temperature,
                "num_ctx": self.settings.ollama_num_ctx,
            },
        }
        data = self._post_chat_raw(payload, model, timeout=timeout)
        message = data.get("message") or {}
        return str(message.get("content") or "").strip()

    def embed(self, text: str, *, model: str | None = None) -> list[float]:
        """Return embedding vector from Ollama."""
        if not self.is_available():
            raise OllamaError("Ollama is not reachable")
        model = model or self.settings.ollama_embedding_model
        body = {"model": model, "prompt": text}
        # Ollama embeddings API uses "prompt" in older versions and "input" in newer —
        # try prompt first (common), fall back to input.
        for key in ("prompt", "input"):
            try:
                response = self._client.post("/api/embeddings", json={"model": model, key: text})
                response.raise_for_status()
                embedding = response.json().get("embedding")
                if embedding:
                    return list(embedding)
            except httpx.HTTPError:
                continue
        raise OllamaError("Empty embedding response")

    def _post_chat(
        self,
        payload: dict[str, Any],
        model: str,
        *,
        timeout: float | None = None,
    ) -> dict[str, Any]:
        data = self._post_chat_raw(payload, model, timeout=timeout)
        message = data.get("message") or {}
        content = message.get("content")
        if not content:
            raise OllamaError("Empty model response")
        try:
            parsed = json.loads(content)
        except json.JSONDecodeError as exc:
            raise OllamaError(f"Invalid JSON from model: {exc}") from exc
        if not isinstance(parsed, dict):
            raise OllamaError("Model JSON root must be an object")
        return parsed

    def _post_chat_raw(
        self,
        payload: dict[str, Any],
        model: str,
        *,
        timeout: float | None = None,
    ) -> dict[str, Any]:
        retries = max(1, min(self.settings.ollama_max_retries, 2))
        last_error: Exception | None = None
        for attempt in range(retries):
            try:
                response = self._client.post(
                    "/api/chat", json=payload, timeout=timeout
                )
                response.raise_for_status()
                return response.json()
            except httpx.HTTPError as exc:
                last_error = exc
                logger.warning(
                    "ollama_request_failed", model=model, attempt=attempt + 1, error=str(exc)
                )
                # Connection / hard timeouts: do not burn proxy budget on retries
                if isinstance(
                    exc,
                    (
                        httpx.ConnectError,
                        httpx.ConnectTimeout,
                        httpx.ReadTimeout,
                        httpx.WriteTimeout,
                        httpx.PoolTimeout,
                        httpx.TimeoutException,
                    ),
                ):
                    if isinstance(exc, (httpx.ConnectError, httpx.ConnectTimeout)):
                        self._available = False
                    break
                time.sleep(min(2**attempt, 4))
        raise OllamaError(str(last_error) if last_error else "chat request failed")
