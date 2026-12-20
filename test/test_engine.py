import pytest

from coach_engine.engine import CoachEngine
from coach_engine.errors import CoachError
from coach_engine.protocol import PROTOCOL_ID, ProtocolError, assert_transition
from coach_engine.speech import FakeSpeechPlugin

from conftest import FakeLLM, teach_payload, turn_payload
from zh_coach.adapter import MandarinLevels, MandarinPrompts, MandarinSchema, mandarin_off_language
from zh_coach.store import Store


def test_kernel_modules_do_not_import_zh_coach():
    import ast
    from pathlib import Path

    import coach_engine

    assert coach_engine.PROTOCOL_ID == PROTOCOL_ID
    root = Path(coach_engine.__file__).resolve().parent
    for path in root.glob("*.py"):
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [node.module or ""]
            else:
                continue
            assert not any(name == "zh_coach" or name.startswith("zh_coach.") for name in names), path.name


def test_phase_machine_rejects_illegal_edge():
    with pytest.raises(ProtocolError):
        assert_transition("idle", "roleplay")
    assert_transition("briefing", "roleplay")
    assert_transition("roleplay", "debrief")


def test_engine_records_briefing_then_roleplay(settings, book):
    engine = CoachEngine(
        catalog=book,
        store=Store(settings.home),
        llm=FakeLLM(teach_payload(), turn_payload()),
        settings=settings,
        prompts=MandarinPrompts(),
        levels=MandarinLevels(),
        schema=MandarinSchema(),
        speech=FakeSpeechPlugin(),
        off_language=mandarin_off_language,
    )
    taught = engine.teach("market-bargain", "hsk2")
    assert taught["phase"] == "briefing"
    assert taught["protocol"] == PROTOCOL_ID
    session = engine.store.load_session(taught["session_id"])
    assert session["phase"] == "briefing"

    turned = engine.turn(taught["session_id"], "多少钱一斤")
    assert turned["phase"] == "roleplay"
    session = engine.store.load_session(taught["session_id"])
    assert session["phase"] == "roleplay"


def test_generic_consumer_can_reuse_engine(settings, book):
    """A second product can bind the same kernel without zh_coach.Coach."""
    engine = CoachEngine(
        catalog=book,
        store=Store(settings.home),
        llm=FakeLLM(teach_payload()),
        settings=settings,
        prompts=MandarinPrompts(),
        levels=MandarinLevels(),
        schema=MandarinSchema(),
    )
    out = engine.teach("restaurant-order")
    assert out["lesson"]["phrases"][0]["target"]
    audio_engine = engine
    with pytest.raises(CoachError) as info:
        audio_engine.speak("你好")
    assert info.value.kind == "speech_unavailable"
