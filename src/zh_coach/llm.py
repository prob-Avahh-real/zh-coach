"""Transport: one OpenAI-compatible chat-completions client, stdlib only.

Everything vendor-specific (base_url, model, key lookup) lives in Settings.
Everything failure-related is surfaced as ``LLMError`` with a machine-readable
``kind`` so the CLI/server can tell "no key" from "rate limited" from "bad JSON".
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request

from .config import Settings

RETRY_STATUS = {408, 409, 429, 500, 502, 503, 504}


class LLMError(RuntimeError):
    def __init__(self, kind: str, message: str, status: int | None = None):
        super().__init__(message)
        self.kind = kind
        self.status = status


class LLM:
    def __init__(self, settings: Settings, *, max_retries: int = 2, sleep=time.sleep):
        self.settings = settings
        self.max_retries = max_retries
        self._sleep = sleep

    def chat(
        self,
        messages: list[dict],
        *,
        max_tokens: int = 1200,
        temperature: float = 0.7,
        json_mode: bool = True,
    ) -> str:
        payload: dict = {
            "model": self.settings.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": False,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}

        url = f"{self.settings.base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.settings.require_key()}",
            "Content-Type": "application/json",
        }
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")

        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            request = urllib.request.Request(url, data=body, headers=headers)
            try:
                with urllib.request.urlopen(
                    request, timeout=self.settings.request_timeout
                ) as response:
                    data = json.loads(response.read().decode("utf-8"))
                try:
                    return data["choices"][0]["message"]["content"]
                except (KeyError, IndexError, TypeError) as exc:
                    raise LLMError(
                        "bad_response", f"unexpected payload shape: {data!r:.300}"
                    ) from exc
            except urllib.error.HTTPError as exc:
                detail = _safe_body(exc)
                if exc.code in RETRY_STATUS and attempt < self.max_retries:
                    last_error = LLMError("http", detail, exc.code)
                    self._sleep(1.5 * (attempt + 1))
                    continue
                kind = {401: "auth", 402: "billing", 404: "bad_model", 429: "rate_limit"}.get(
                    exc.code, "http"
                )
                raise LLMError(kind, f"HTTP {exc.code}: {detail}", exc.code) from exc
            except urllib.error.URLError as exc:
                if attempt < self.max_retries:
                    last_error = LLMError("network", str(exc.reason))
                    self._sleep(1.5 * (attempt + 1))
                    continue
                raise LLMError("network", f"cannot reach {url}: {exc.reason}") from exc
            except TimeoutError as exc:
                if attempt < self.max_retries:
                    last_error = LLMError("timeout", "request timed out")
                    self._sleep(1.5 * (attempt + 1))
                    continue
                raise LLMError("timeout", f"{url} timed out") from exc

        raise last_error or LLMError("unknown", "request failed")


def _safe_body(exc: urllib.error.HTTPError) -> str:
    try:
        return exc.read().decode("utf-8", "replace")[:400]
    except Exception:
        return exc.reason or ""
