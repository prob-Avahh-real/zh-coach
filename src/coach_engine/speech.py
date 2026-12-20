"""Speech plugin port for later brynn-tts-service calls.

Contract this port speaks (TTS Wave 1):

    POST {base}/synthesize
    {"text": "...", "engine": "fake", "language": "zh", "sample_rate": 16000}
    → 200 audio/wav  (chunked PCM WAV)

    GET {base}/health
    → {"status": "ok", "service": "brynn-tts"}

The default plugin never opens a socket. HTTP is opt-in via a base URL.
This module does not import or call womenSci, kepu-video, or video-audiobook.
"""

from __future__ import annotations

import json
import struct
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Protocol
from urllib.parse import urlparse

TTS_SERVICE = "brynn-tts"
TTS_SYNTHESIZE_PATH = "/synthesize"
TTS_HEALTH_PATH = "/health"
TTS_ENGINES = frozenset({"edge", "piper", "kokoro", "xtts", "fake"})
TTS_SAMPLE_RATES = frozenset({8000, 16000, 22050, 24000, 44100})

# Product pipelines that must consume TTS themselves; CoachEngine talks to
# brynn-tts-service, never to these apps.
FORBIDDEN_HOST_MARKERS = (
    "womensci",
    "women-sci",
    "kepu-video",
    "kepu_video",
    "video-audiobook",
    "video_audiobook",
)


class SpeechError(RuntimeError):
    def __init__(self, kind: str, message: str, status: int | None = None):
        super().__init__(message)
        self.kind = kind
        self.status = status


@dataclass(frozen=True)
class SpeechAudio:
    wav: bytes
    sample_rate: int
    duration_ms: int
    engine: str
    job_id: str = ""
    content_type: str = "audio/wav"


@dataclass(frozen=True)
class Transcript:
    text: str
    language: str
    confidence: float | None = None


class SpeechPort(Protocol):
    def synthesize(
        self,
        text: str,
        *,
        language: str = "zh",
        engine: str = "fake",
        sample_rate: int = 16000,
    ) -> SpeechAudio: ...

    def transcribe(self, audio: bytes, *, language: str = "zh") -> Transcript: ...

    def health(self) -> dict: ...


def assert_tts_destination(base_url: str) -> str:
    """Refuse media-pipeline hosts. The port may only target brynn-tts."""
    parsed = urlparse(base_url)
    host = (parsed.netloc or parsed.path or "").lower()
    blob = f"{base_url} {host}".lower()
    for marker in FORBIDDEN_HOST_MARKERS:
        if marker in blob:
            raise SpeechError(
                "forbidden_destination",
                "speech plugin talks to brynn-tts-service only; "
                "do not call womenSci, kepu-video, or video-audiobook",
            )
    if parsed.scheme not in {"http", "https"}:
        raise SpeechError("bad_url", f"TTS base URL must be http(s), got {base_url!r}")
    return base_url.rstrip("/")


def synthesize_request(
    text: str,
    *,
    engine: str = "fake",
    language: str = "zh",
    sample_rate: int = 16000,
) -> dict:
    if not (text or "").strip():
        raise SpeechError("invalid_request", "text is required")
    if engine not in TTS_ENGINES:
        raise SpeechError("invalid_request", f"unknown engine {engine!r}")
    if sample_rate not in TTS_SAMPLE_RATES:
        raise SpeechError("invalid_request", f"unsupported sample_rate {sample_rate}")
    return {
        "text": text,
        "engine": engine,
        "language": language,
        "sample_rate": sample_rate,
    }


def pcm_wav(pcm: bytes, sample_rate: int) -> bytes:
    """Canonical 16-bit mono PCM WAV header + payload."""
    data_size = len(pcm)
    header = struct.pack(
        "<4sI4s4sIHHIIHH4sI",
        b"RIFF",
        36 + data_size,
        b"WAVE",
        b"fmt ",
        16,
        1,
        1,
        sample_rate,
        sample_rate * 2,
        2,
        16,
        b"data",
        data_size,
    )
    return header + pcm


class NullSpeechPlugin:
    """Default: no network, no audio. Product UI may still use the browser."""

    name = "null"

    def synthesize(self, text: str, **kwargs) -> SpeechAudio:
        raise SpeechError(
            "speech_unavailable",
            "speech plugin is not configured; set ZH_COACH_TTS_URL to brynn-tts-service",
        )

    def transcribe(self, audio: bytes, *, language: str = "zh") -> Transcript:
        raise SpeechError("asr_unavailable", "ASR plugin is not configured")

    def health(self) -> dict:
        return {"status": "unconfigured", "plugin": self.name, "service": TTS_SERVICE}


class FakeSpeechPlugin:
    """Deterministic stub: 100 ms of silence per character, matching TTS fake."""

    name = "fake"

    def synthesize(
        self,
        text: str,
        *,
        language: str = "zh",
        engine: str = "fake",
        sample_rate: int = 16000,
    ) -> SpeechAudio:
        payload = synthesize_request(
            text, engine=engine, language=language, sample_rate=sample_rate
        )
        duration_ms = 100 * max(1, len(payload["text"]))
        n_samples = sample_rate * duration_ms // 1000
        wav = pcm_wav(b"\x00\x00" * n_samples, sample_rate)
        return SpeechAudio(
            wav=wav,
            sample_rate=sample_rate,
            duration_ms=duration_ms,
            engine=engine,
            job_id="fake-job",
        )

    def transcribe(self, audio: bytes, *, language: str = "zh") -> Transcript:
        if not audio:
            raise SpeechError("invalid_request", "audio is empty")
        return Transcript(text="", language=language, confidence=0.0)

    def health(self) -> dict:
        return {"status": "ok", "plugin": self.name, "service": TTS_SERVICE}


class HttpTtsPlugin:
    """HTTP client for brynn-tts-service. Instantiating it does not call out."""

    name = "http-tts"

    def __init__(
        self,
        base_url: str,
        *,
        timeout: int = 30,
        default_engine: str = "fake",
        opener=urllib.request.urlopen,
    ):
        self.base_url = assert_tts_destination(base_url)
        self.timeout = timeout
        self.default_engine = default_engine
        self._opener = opener

    def synthesize(
        self,
        text: str,
        *,
        language: str = "zh",
        engine: str | None = None,
        sample_rate: int = 16000,
    ) -> SpeechAudio:
        body = synthesize_request(
            text,
            engine=engine or self.default_engine,
            language=language,
            sample_rate=sample_rate,
        )
        request = urllib.request.Request(
            f"{self.base_url}{TTS_SYNTHESIZE_PATH}",
            data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json", "Accept": "audio/wav"},
            method="POST",
        )
        try:
            with self._opener(request, timeout=self.timeout) as response:
                wav = response.read()
                headers = {k.lower(): v for k, v in response.headers.items()}
                status = getattr(response, "status", 200)
        except urllib.error.HTTPError as exc:
            detail = _safe_body(exc)
            raise SpeechError("http", f"HTTP {exc.code}: {detail}", exc.code) from exc
        except urllib.error.URLError as exc:
            raise SpeechError("network", f"cannot reach {self.base_url}: {exc.reason}") from exc

        if status != 200:
            raise SpeechError("http", f"HTTP {status}", status)
        content_type = headers.get("content-type", "")
        if "audio/wav" not in content_type and not wav.startswith(b"RIFF"):
            raise SpeechError("bad_response", f"expected audio/wav, got {content_type!r}")
        duration = int(headers.get("x-audio-duration-ms") or 0)
        rate = int(headers.get("x-audio-sample-rate") or sample_rate)
        used_engine = headers.get("x-audio-engine") or body["engine"]
        job_id = headers.get("x-job-id") or ""
        return SpeechAudio(
            wav=wav,
            sample_rate=rate,
            duration_ms=duration,
            engine=used_engine,
            job_id=job_id,
            content_type=content_type or "audio/wav",
        )

    def transcribe(self, audio: bytes, *, language: str = "zh") -> Transcript:
        raise SpeechError(
            "asr_unavailable",
            "brynn-tts-service is TTS-only; ASR stays a separate plugin",
        )

    def health(self) -> dict:
        request = urllib.request.Request(f"{self.base_url}{TTS_HEALTH_PATH}", method="GET")
        try:
            with self._opener(request, timeout=self.timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise SpeechError("http", f"HTTP {exc.code}", exc.code) from exc
        except (urllib.error.URLError, json.JSONDecodeError, TimeoutError) as exc:
            raise SpeechError("network", str(exc)) from exc
        return {"plugin": self.name, **payload}


def plugin_from_url(base_url: str | None, **kwargs) -> SpeechPort:
    if not (base_url or "").strip():
        return NullSpeechPlugin()
    return HttpTtsPlugin(base_url.strip(), **kwargs)


def _safe_body(exc: urllib.error.HTTPError) -> str:
    try:
        return exc.read().decode("utf-8", "replace")[:400]
    except Exception:
        return exc.reason or ""
