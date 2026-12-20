import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from coach_engine.speech import (
    FakeSpeechPlugin,
    HttpTtsPlugin,
    NullSpeechPlugin,
    SpeechError,
    assert_tts_destination,
    plugin_from_url,
    synthesize_request,
)


def test_null_plugin_never_opens_network():
    plugin = NullSpeechPlugin()
    assert plugin.health()["status"] == "unconfigured"
    with pytest.raises(SpeechError) as info:
        plugin.synthesize("你好")
    assert info.value.kind == "speech_unavailable"


def test_fake_plugin_returns_wav():
    audio = FakeSpeechPlugin().synthesize("你好", engine="fake", sample_rate=16000)
    assert audio.wav.startswith(b"RIFF")
    assert audio.duration_ms == 200
    assert audio.sample_rate == 16000


def test_synthesize_request_matches_tts_contract():
    body = synthesize_request("hi", engine="fake", language="zh", sample_rate=16000)
    assert body == {"text": "hi", "engine": "fake", "language": "zh", "sample_rate": 16000}


def test_plugin_refuses_media_pipeline_hosts():
    for url in (
        "http://womensci.local:8080",
        "http://kepu-video.internal/tts",
        "https://video-audiobook.example/synthesize",
    ):
        with pytest.raises(SpeechError) as info:
            assert_tts_destination(url)
        assert info.value.kind == "forbidden_destination"


def test_empty_url_selects_null_plugin():
    assert isinstance(plugin_from_url(""), NullSpeechPlugin)
    assert isinstance(plugin_from_url(None), NullSpeechPlugin)


class _TtsHandler(BaseHTTPRequestHandler):
    last_body = None

    def do_GET(self):  # noqa: N802
        if self.path == "/health":
            payload = json.dumps({"status": "ok", "service": "brynn-tts"}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return
        self.send_error(404)

    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length)
        _TtsHandler.last_body = json.loads(raw.decode())
        wav = FakeSpeechPlugin().synthesize(
            _TtsHandler.last_body["text"],
            engine=_TtsHandler.last_body["engine"],
            sample_rate=_TtsHandler.last_body["sample_rate"],
        )
        self.send_response(200)
        self.send_header("Content-Type", "audio/wav")
        self.send_header("Content-Length", str(len(wav.wav)))
        self.send_header("X-Audio-Duration-Ms", str(wav.duration_ms))
        self.send_header("X-Audio-Sample-Rate", str(wav.sample_rate))
        self.send_header("X-Audio-Engine", wav.engine)
        self.send_header("X-Job-Id", "job-1")
        self.end_headers()
        self.wfile.write(wav.wav)

    def log_message(self, fmt, *args):
        return


@pytest.fixture
def tts_server():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _TtsHandler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()


def test_http_plugin_posts_synthesize_contract(tts_server):
    plugin = HttpTtsPlugin(tts_server)
    health = plugin.health()
    assert health["service"] == "brynn-tts"
    audio = plugin.synthesize("你好", engine="fake", language="zh", sample_rate=16000)
    assert _TtsHandler.last_body == {
        "text": "你好",
        "engine": "fake",
        "language": "zh",
        "sample_rate": 16000,
    }
    assert audio.wav.startswith(b"RIFF")
    assert audio.job_id == "job-1"
    with pytest.raises(SpeechError) as info:
        plugin.transcribe(audio.wav)
    assert info.value.kind == "asr_unavailable"
