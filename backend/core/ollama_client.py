"""Lightweight stdlib Ollama HTTP client with single-request lock for 8 GB RAM."""

from __future__ import annotations

from dataclasses import dataclass
import json
import threading
import time
from typing import Protocol
import urllib.error
import urllib.request

from backend.core.config import get_settings


# Enforce strict sequential inference — never run concurrent LLM requests.
_LLM_LOCK = threading.Lock()
_STATUS_CACHE_LOCK = threading.Lock()
_STATUS_CACHE: dict[str, tuple[float, bool, list[str], str | None]] = {}
_STATUS_CACHE_TTL_SECONDS = 15.0


@dataclass(frozen=True)
class LLMGenerationResult:
    """Result returned by local Ollama or a mock LLM provider."""

    text: str
    model_name: str
    tokens_generated: int | None = None
    is_mock: bool = False


class LLMProvider(Protocol):
    """Protocol enabling deterministic mock LLM providers in automated tests."""

    model_name: str
    is_mock: bool

    def is_available(self) -> tuple[bool, str | None]: ...

    def generate_json(self, prompt: str, system_prompt: str = "") -> LLMGenerationResult: ...


class OllamaClient:
    """Zero-dependency HTTP client for local Ollama (Qwen 2.5 3B, num_ctx 2048-4096)."""

    def __init__(
        self,
        base_url: str | None = None,
        model_name: str | None = None,
        num_ctx: int | None = None,
        keep_alive: str | None = None,
        timeout_seconds: float = 60.0,
    ) -> None:
        settings = get_settings()
        self.base_url = (base_url or settings.ollama_base_url).rstrip("/")
        self.model_name = model_name or settings.ollama_model
        self.num_ctx = num_ctx or settings.ollama_num_ctx
        self.keep_alive = keep_alive if keep_alive is not None else settings.ollama_keep_alive
        self.timeout_seconds = timeout_seconds
        self.is_mock = False

    def list_models(
        self,
        timeout: float = 0.4,
        force_refresh: bool = False,
    ) -> tuple[bool, list[str], str | None]:
        """Check local Ollama reachability and enumerate installed models (15s cached)."""
        now = time.monotonic()
        if not force_refresh:
            with _STATUS_CACHE_LOCK:
                cached = _STATUS_CACHE.get(self.base_url)
                if cached is not None and (now - cached[0]) < _STATUS_CACHE_TTL_SECONDS:
                    return cached[1], list(cached[2]), cached[3]

        req = urllib.request.Request(f"{self.base_url}/api/tags", method="GET")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            models = [str(m.get("name", "")) for m in data.get("models", []) if m.get("name")]
            result: tuple[bool, list[str], str | None] = (True, models, None)
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
            result = (False, [], str(exc))

        with _STATUS_CACHE_LOCK:
            _STATUS_CACHE[self.base_url] = (now, result[0], list(result[1]), result[2])
        return result

    def is_available(self) -> tuple[bool, str | None]:
        """Return (True, None) iff Ollama is reachable and target model is pulled."""
        reachable, models, err = self.list_models(timeout=0.4)
        if not reachable:
            return False, f"ollama_unreachable: {err}"
        target_base = self.model_name.split(":")[0]
        matched = any(m == self.model_name or m.split(":")[0] == target_base for m in models)
        if not matched:
            return False, f"model_not_pulled: {self.model_name} (available={models})"
        return True, None

    def generate_json(self, prompt: str, system_prompt: str = "") -> LLMGenerationResult:
        """Execute one sequential JSON-formatted generation against local Ollama."""
        payload = {
            "model": self.model_name,
            "prompt": prompt,
            "system": system_prompt,
            "format": "json",
            "stream": False,
            "keep_alive": 0 if self.keep_alive == "0" else self.keep_alive,
            "options": {
                "temperature": 0.1,
                "num_ctx": self.num_ctx,
            },
        }
        body = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            f"{self.base_url}/api/generate",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with _LLM_LOCK:
            with urllib.request.urlopen(req, timeout=self.timeout_seconds) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        return LLMGenerationResult(
            text=str(data.get("response", "")),
            model_name=self.model_name,
            tokens_generated=data.get("eval_count"),
            is_mock=False,
        )
