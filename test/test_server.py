import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from conftest import FakeLLM, debrief_payload, teach_payload, turn_payload

from zh_coach.coach import Coach
from zh_coach.server import Handler, find_web_dir
from zh_coach.store import Store


@pytest.fixture
def server(settings, book):
    coach = Coach(
        book=book,
        store=Store(settings.home),
        llm=FakeLLM(teach_payload(), turn_payload(), debrief_payload(), teach_payload()),
        settings=settings,
    )
    handler = type("TestHandler", (Handler,), {"coach": coach, "web_dir": find_web_dir()})
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()


def get(url):
    with urllib.request.urlopen(url, timeout=10) as res:
        return res.status, res.read().decode("utf-8")


def post(url, payload):
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=10) as res:
        return res.status, json.loads(res.read().decode())


def post_error(url, payload):
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with pytest.raises(urllib.error.HTTPError) as info:
        urllib.request.urlopen(req, timeout=10)
    return info.value.code, json.loads(info.value.read().decode())


def test_health(server):
    status, body = get(f"{server}/api/health")
    assert status == 200
    assert json.loads(body)["ok"] is True


def test_index_served(server):
    status, body = get(f"{server}/")
    assert status == 200
    assert "中文教练" in body
    assert "/app.js" in body


def test_scenarios_endpoint(server):
    status, body = get(f"{server}/api/scenarios")
    data = json.loads(body)
    assert len(data["scenarios"]) >= 14
    assert len(data["levels"]) == 5
    assert "profile" in data


def test_full_lesson_over_http(server):
    status, body = post(f"{server}/api/session", {"scenario_id": "market-bargain", "level": "hsk1"})
    assert status == 200
    session = json.loads(body) if isinstance(body, str) else body
    assert session["session_id"]

    status, turn = post(f"{server}/api/turn", {"session_id": session["session_id"], "text": "多少钱一斤"})
    assert status == 200 and turn["counterpart"]["zh"]

    status, debrief = post(f"{server}/api/debrief", {"session_id": session["session_id"]})
    assert status == 200
    assert debrief["debrief"]["summary_en"]


def test_bad_scenario_is_404(server):
    code, body = post_error(f"{server}/api/session", {"scenario_id": "nope", "level": "hsk2"})
    assert code == 404
    assert body["error"]["kind"] == "unknown_scenario"


def test_empty_turn_is_400(server):
    code, body = post_error(f"{server}/api/turn", {"session_id": "x", "text": ""})
    assert code in (400, 404)
    assert body["error"]["kind"] in {"unknown_session", "empty_input"}


def test_speech_unconfigured_is_503(server):
    code, body = post_error(f"{server}/api/speech/synthesize", {"text": "你好"})
    assert code == 503
    assert body["error"]["kind"] == "speech_speech_unavailable"


def test_static_traversal_blocked(server):
    with pytest.raises(urllib.error.HTTPError) as info:
        urllib.request.urlopen(f"{server}/../pyproject.toml", timeout=5)
    assert info.value.code == 404
