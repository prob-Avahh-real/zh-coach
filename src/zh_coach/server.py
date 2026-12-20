"""HTTP adapter: stdlib server, JSON API, static web app.

No framework, no CORS guesswork (same-origin only), no auth (bind to 127.0.0.1
by default; use --host 0.0.0.0 only on a network you trust).
"""

from __future__ import annotations

import json
import mimetypes
import sys
import traceback
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from coach_engine.speech import SpeechError

from .coach import Coach, CoachError
from .llm import LLMError

WEB_DIRS = (
    Path(__file__).resolve().parent / "web",
    Path(__file__).resolve().parent.parent.parent / "web",
)


def find_web_dir() -> Path:
    for candidate in WEB_DIRS:
        if (candidate / "index.html").exists():
            return candidate
    raise FileNotFoundError("web/index.html not found next to the package")


class Handler(BaseHTTPRequestHandler):
    coach: Coach
    web_dir: Path

    server_version = "zh-coach/0.1"
    protocol_version = "HTTP/1.1"

    # ---- routing -----------------------------------------------------
    def do_GET(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        try:
            if path == "/api/health":
                speech = getattr(self.coach, "speech", None)
                speech_health = speech.health() if speech is not None else {"status": "unconfigured"}
                return self._json(
                    {
                        "ok": True,
                        "model": self.coach.settings.model,
                        "speech": speech_health,
                    }
                )
            if path == "/api/scenarios":
                return self._json(self.coach.catalog())
            if path == "/api/levels":
                from .levels import public_catalog

                return self._json({"levels": public_catalog()})
            if path == "/api/profile":
                return self._json(self.coach.profile())
            if path.startswith("/api/session/"):
                session = self.coach.store.load_session(path.rsplit("/", 1)[-1])
                if not session:
                    return self._error(HTTPStatus.NOT_FOUND, "unknown_session", "no such session")
                return self._json(session)
            return self._static(path)
        except Exception as exc:  # noqa: BLE001 - last-resort handler
            self._crash(exc)

    def do_POST(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        try:
            body = self._body()
            if path == "/api/session":
                out = self.coach.teach(
                    str(body.get("scenario_id", "")), body.get("level") or None
                )
            elif path == "/api/turn":
                out = self.coach.turn(str(body.get("session_id", "")), str(body.get("text", "")))
            elif path == "/api/debrief":
                out = self.coach.debrief(str(body.get("session_id", "")))
            elif path == "/api/review/next":
                out = self.coach.review_next(body.get("level") or None)
            elif path == "/api/review/answer":
                out = self.coach.review_answer(
                    str(body.get("card_id", "")), str(body.get("text", ""))
                )
            elif path == "/api/speech/synthesize":
                audio = self.coach.speak(
                    str(body.get("text", "")),
                    language=str(body.get("language") or "zh"),
                    engine=str(body.get("engine") or self.coach.settings.tts_engine),
                    sample_rate=int(body.get("sample_rate") or 16000),
                )
                self.send_response(200)
                self.send_header("Content-Type", "audio/wav")
                self.send_header("Content-Length", str(len(audio.wav)))
                self.send_header("X-Audio-Duration-Ms", str(audio.duration_ms))
                self.send_header("X-Audio-Sample-Rate", str(audio.sample_rate))
                self.send_header("X-Audio-Engine", audio.engine)
                self.end_headers()
                self.wfile.write(audio.wav)
                return
            else:
                return self._error(HTTPStatus.NOT_FOUND, "not_found", f"no route {path}")
            return self._json(out)
        except SpeechError as exc:
            status = HTTPStatus.SERVICE_UNAVAILABLE
            if exc.kind in {"invalid_request", "bad_url", "forbidden_destination"}:
                status = HTTPStatus.BAD_REQUEST
            return self._error(status, f"speech_{exc.kind}", str(exc))
        except CoachError as exc:
            status = HTTPStatus.BAD_REQUEST
            if exc.kind == "unknown_session":
                status = HTTPStatus.NOT_FOUND
            return self._error(status, exc.kind, str(exc), excerpt=exc.excerpt)
        except LLMError as exc:
            status = HTTPStatus.UNAUTHORIZED if exc.kind == "auth" else HTTPStatus.BAD_GATEWAY
            return self._error(status, f"llm_{exc.kind}", str(exc))
        except KeyError as exc:
            return self._error(HTTPStatus.NOT_FOUND, "unknown_scenario", str(exc))
        except Exception as exc:  # noqa: BLE001
            self._crash(exc)

    # ---- helpers -----------------------------------------------------
    def _body(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
        except json.JSONDecodeError as exc:
            raise CoachError("bad_request", f"invalid JSON body: {exc}") from exc
        if not isinstance(data, dict):
            raise CoachError("bad_request", "JSON body must be an object")
        return data

    def _json(self, payload: dict, status: int = 200) -> None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _error(self, status: int, kind: str, message: str, excerpt: str = "") -> None:
        payload = {"error": {"kind": kind, "message": message}}
        if excerpt:
            payload["error"]["excerpt"] = excerpt
        self._json(payload, status=int(status))

    def _crash(self, exc: Exception) -> None:
        traceback.print_exc(file=sys.stderr)
        self._error(
            HTTPStatus.INTERNAL_SERVER_ERROR,
            "internal",
            f"{type(exc).__name__}: {exc}",
        )

    def _static(self, path: str) -> None:
        rel = "index.html" if path in {"", "/"} else path.lstrip("/")
        target = (self.web_dir / rel).resolve()
        if not str(target).startswith(str(self.web_dir.resolve())) or not target.is_file():
            return self._error(HTTPStatus.NOT_FOUND, "not_found", f"no file {rel}")
        data = target.read_bytes()
        ctype = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in {"application/javascript", "application/json"}:
            ctype += "; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, fmt: str, *args) -> None:  # keep the console quiet-ish
        sys.stderr.write(f"[zh-coach] {self.address_string()} {fmt % args}\n")


def serve(coach: Coach, host: str = "127.0.0.1", port: int = 8787) -> None:
    handler = type("BoundHandler", (Handler,), {"coach": coach, "web_dir": find_web_dir()})
    httpd = ThreadingHTTPServer((host, port), handler)
    print(f"zh-coach listening on http://{host}:{port}  (model: {coach.settings.model})")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nbye")
    finally:
        httpd.server_close()
