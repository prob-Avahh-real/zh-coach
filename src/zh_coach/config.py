"""Runtime settings: where state lives, which provider to call, how to find a key.

Resolution order for credentials (first hit wins, never logged):

1. ``ZH_COACH_API_KEY`` / ``DEEPSEEK_API_KEY`` / ``OPENAI_API_KEY`` env vars
2. ``~/.hermes/config.yaml`` -> any provider block whose ``base_url`` matches
   the configured provider (convenience for this machine; optional elsewhere)

The point of the indirection: the coach never hard-codes a vendor. Switching
to OpenAI, a local vLLM, or Azure is a base_url + model change.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

PROVIDERS = {
    "deepseek": {
        "base_url": "https://api.deepseek.com",
        "model": "deepseek-chat",
        "env_keys": ("ZH_COACH_API_KEY", "DEEPSEEK_API_KEY"),
    },
    "openai": {
        "base_url": "https://api.openai.com/v1",
        "model": "gpt-4o-mini",
        "env_keys": ("ZH_COACH_API_KEY", "OPENAI_API_KEY"),
    },
}


@dataclass
class Settings:
    provider: str = "deepseek"
    base_url: str = ""
    model: str = ""
    api_key: str = field(default="", repr=False)
    home: Path = field(default_factory=lambda: Path.home() / ".zh-coach")
    request_timeout: int = 120
    max_tokens_teach: int = 1800
    max_tokens_turn: int = 1200
    tts_base_url: str = ""
    tts_engine: str = "fake"

    @classmethod
    def load(cls, home: str | os.PathLike | None = None) -> "Settings":
        provider = os.environ.get("ZH_COACH_PROVIDER", "deepseek").strip().lower()
        preset = PROVIDERS.get(provider, PROVIDERS["deepseek"])
        s = cls(provider=provider)
        s.base_url = os.environ.get(
            "ZH_COACH_BASE_URL", preset["base_url"]
        ).rstrip("/")
        s.model = os.environ.get("ZH_COACH_MODEL", preset["model"])
        s.home = Path(
            home or os.environ.get("ZH_COACH_HOME") or Path.home() / ".zh-coach"
        ).expanduser()
        s.api_key = _resolve_key(preset["env_keys"], s.base_url)
        s.tts_base_url = (
            os.environ.get("ZH_COACH_TTS_URL") or os.environ.get("BRYNN_TTS_URL") or ""
        ).rstrip("/")
        s.tts_engine = os.environ.get("ZH_COACH_TTS_ENGINE", "fake").strip() or "fake"
        return s

    def require_key(self) -> str:
        if not self.api_key:
            raise RuntimeError(
                "No API key found. Set ZH_COACH_API_KEY (or DEEPSEEK_API_KEY), "
                "or add a provider block with `base_url: %s` to ~/.hermes/config.yaml."
                % self.base_url
            )
        return self.api_key


def _resolve_key(env_keys: tuple[str, ...], base_url: str) -> str:
    for name in env_keys:
        value = os.environ.get(name, "").strip()
        if value:
            return value
    return _key_from_hermes_config(base_url)


def _key_from_hermes_config(base_url: str) -> str:
    """Best-effort read of a matching provider block in ~/.hermes/config.yaml.

    Deliberately stdlib-only: the venv has no PyYAML, and a convenience path
    must never be the reason the app won't start. Finds a `base_url:` line
    whose value contains the provider host, then looks for `api_key:` at the
    same indentation level (before or after it).
    """
    cfg = Path.home() / ".hermes" / "config.yaml"
    if not cfg.exists():
        return ""
    try:
        lines = cfg.read_text().splitlines()
    except OSError:
        return ""

    host = base_url.split("//", 1)[-1].split("/", 1)[0]
    if not host:
        return ""

    base_re = re.compile(r"^(\s*)base_url:\s*['\"]?([^'\"\s#]+)")
    key_re = re.compile(r"^\s*api_key:\s*['\"]?([^'\"\s#]+)")

    for index, line in enumerate(lines):
        match = base_re.match(line)
        if not match or host not in match.group(2):
            continue
        indent = len(match.group(1))

        for follow in lines[index + 1 :]:
            if not follow.strip() or follow.lstrip().startswith("#"):
                continue
            if len(follow) - len(follow.lstrip()) < indent:
                break
            key_match = key_re.match(follow)
            if key_match:
                return key_match.group(1)

        for back in reversed(lines[:index]):
            if not back.strip() or back.lstrip().startswith("#"):
                continue
            if len(back) - len(back.lstrip()) < indent:
                break
            key_match = key_re.match(back)
            if key_match:
                return key_match.group(1)
    return ""
