import json

import pytest

from conftest import FakeLLM, debrief_payload, praise_payload, teach_payload, turn_payload

from zh_coach import srs
from zh_coach.coach import Coach, CoachError
from zh_coach.store import Store


def make(settings, book, *responses):
    llm = FakeLLM(*responses)
    return Coach(book=book, store=Store(settings.home), llm=llm, settings=settings), llm


def test_teach_creates_session_and_lesson(settings, book):
    coach, llm = make(settings, book, teach_payload())
    out = coach.teach("market-bargain", "hsk2")

    assert out["session_id"]
    assert out["level"]["id"] == "hsk2"
    assert out["lesson"]["phrases"][0]["zh"] == "多少钱一斤？"
    assert out["lesson"]["demo"][0]["speaker"] == "counterpart"
    assert len(llm.calls) == 1
    assert "SCENARIO" in llm.calls[0][-1]["content"]

    session = coach.store.load_session(out["session_id"])
    assert session["scenario_id"] == "market-bargain"
    assert session["level"] == "hsk2"
    assert session["turns"] == []


def test_teach_clamps_level_to_scenario_range(settings, book):
    coach, _ = make(settings, book, teach_payload())
    out = coach.teach("market-bargain", "hsk5")
    assert out["level"]["id"] == "hsk4"  # scenario max


def test_teach_persists_profile(settings, book):
    coach, _ = make(settings, book, teach_payload())
    coach.teach("market-bargain")
    profile = coach.profile()
    assert profile["sessions"] == 1
    assert profile["streak_days"] == 1


def test_turn_runs_actions_and_saves(settings, book):
    coach, _ = make(settings, book, teach_payload(), turn_payload())
    session_id = coach.teach("market-bargain", "hsk1")["session_id"]

    out = coach.turn(session_id, "多少钱一斤")
    assert out["counterpart"]["zh"] == "八块一斤。"
    assert out["turn"] == 1
    assert out["actions"][0]["ok"] is True

    state = coach.store.state()
    assert len(state["cards"]) == 1
    assert "多少钱一斤？" in state["cards"]

    session = coach.store.load_session(session_id)
    assert len(session["turns"]) == 1
    assert session["turns"][0]["learner"] == "多少钱一斤"


def test_turn_marks_goal(settings, book):
    payload = turn_payload(
        actions=[{"tool": "mark_goal", "args": {"index": 1}}],
        goal_progress={"done": 1, "total": 4, "note_en": "price asked"},
    )
    coach, _ = make(settings, book, teach_payload(), payload)
    session_id = coach.teach("market-bargain")["session_id"]
    out = coach.turn(session_id, "多少钱一斤？")

    assert out["actions"][0]["ok"] is True
    session = coach.store.load_session(session_id)
    assert session["goal_done"] == [1]


def test_unknown_tool_is_recorded_not_crashed(settings, book):
    payload = turn_payload(actions=[{"tool": "delete_everything", "args": {}}])
    coach, _ = make(settings, book, teach_payload(), payload)
    session_id = coach.teach("market-bargain")["session_id"]
    out = coach.turn(session_id, "多少钱一斤？")
    assert out["actions"][0]["ok"] is False
    assert "unknown tool" in out["actions"][0]["detail"]


def test_english_input_gets_coach_note(settings, book):
    payload = turn_payload(feedback=[], coach_note_en="")
    coach, _ = make(settings, book, teach_payload(), payload)
    session_id = coach.teach("market-bargain")["session_id"]
    out = coach.turn(session_id, "I want two jin of tomatoes")
    assert "Chinese" in out["coach_note_en"]


def test_demote_after_repeated_errors(settings, book):
    coach, _ = make(
        settings,
        book,
        teach_payload(),
        turn_payload(),
        turn_payload(),
    )
    session_id = coach.teach("market-bargain", "hsk3")["session_id"]
    first = coach.turn(session_id, "多少钱一斤")
    assert first["level"]["id"] == "hsk3"
    second = coach.turn(session_id, "太贵了")
    assert second["level"]["id"] == "hsk2"
    assert "easier" in second["level_note_en"]


def test_promote_after_clean_turns(settings, book):
    coach, _ = make(
        settings,
        book,
        teach_payload(),
        praise_payload(),
        praise_payload(),
    )
    session_id = coach.teach("market-bargain", "hsk2")["session_id"]
    coach.turn(session_id, "多少钱一斤？")
    out = coach.turn(session_id, "我要两斤。")
    assert out["level"]["id"] == "hsk3"


def test_debrief_closes_session(settings, book):
    coach, _ = make(settings, book, teach_payload(), turn_payload(), debrief_payload())
    session_id = coach.teach("market-bargain")["session_id"]
    coach.turn(session_id, "多少钱一斤")

    out = coach.debrief(session_id)
    assert out["debrief"]["summary_en"]
    assert out["debrief"]["next_scenario_id"] == "restaurant-order"

    with pytest.raises(CoachError) as info:
        coach.turn(session_id, "还要什么")
    assert info.value.kind == "session_closed"


def test_debrief_replaces_unknown_next_scenario(settings, book):
    coach, _ = make(
        settings,
        book,
        teach_payload(),
        debrief_payload(next_scenario_id="does-not-exist"),
    )
    session_id = coach.teach("market-bargain")["session_id"]
    out = coach.debrief(session_id)
    suggested = out["debrief"]["next_scenario_id"]
    assert suggested in book.ids()
    assert suggested != "market-bargain"
    assert book.get(suggested)["kind"] == "life"


def test_debrief_keeps_valid_next_scenario(settings, book):
    coach, _ = make(settings, book, teach_payload(), debrief_payload())
    session_id = coach.teach("market-bargain")["session_id"]
    out = coach.debrief(session_id)
    assert out["debrief"]["next_scenario_id"] == "restaurant-order"


def test_empty_input_rejected(settings, book):
    coach, _ = make(settings, book, teach_payload())
    session_id = coach.teach("market-bargain")["session_id"]
    with pytest.raises(CoachError) as info:
        coach.turn(session_id, "   ")
    assert info.value.kind == "empty_input"


def test_unknown_session_rejected(settings, book):
    coach, _ = make(settings, book)
    with pytest.raises(CoachError) as info:
        coach.turn("nope", "你好")
    assert info.value.kind == "unknown_session"


def test_repair_retry_recovers_bad_json(settings, book):
    coach, llm = make(settings, book, teach_payload(), "not json at all", turn_payload())
    session_id = coach.teach("market-bargain")["session_id"]
    out = coach.turn(session_id, "多少钱一斤")
    assert out["counterpart"]["zh"]
    assert len(llm.calls) == 3  # teach, broken turn, repair


def test_repair_gives_up_loudly(settings, book):
    coach, _ = make(settings, book, teach_payload(), "nope", "still nope")
    session_id = coach.teach("market-bargain")["session_id"]
    with pytest.raises(CoachError) as info:
        coach.turn(session_id, "多少钱一斤")
    assert info.value.kind == "model_output"
    assert info.value.excerpt


def test_schema_missing_key_triggers_repair(settings, book):
    broken = turn_payload()
    del broken["counterpart"]
    coach, _ = make(settings, book, teach_payload(), broken, turn_payload())
    session_id = coach.teach("market-bargain")["session_id"]
    out = coach.turn(session_id, "多少钱一斤")
    assert out["counterpart"]["zh"] == "八块一斤。"


def test_review_flow(settings, book):
    coach, _ = make(
        settings,
        book,
        json.dumps(
            {
                "score": 0.92,
                "pass": True,
                "feedback_en": "Meaning is right; drop the 吗 for a statement.",
                "better_zh": "多少钱一斤？",
                "better_pinyin": "duōshao qián yì jīn?",
            }
        ),
    )
    coach.store.upsert_card(srs.new_card("多少钱一斤？", "duōshao qián yì jīn?", "How much per jin?"))

    nxt = coach.review_next()
    assert nxt["card"]["prompt_en"] == "How much per jin?"
    assert nxt["due_count"] == 1

    out = coach.review_answer(nxt["card"]["card_id"], "多少钱一斤")
    assert out["pass"] is True
    assert out["quality"] == 4
    assert out["due_in_days"] >= 1

    assert coach.review_next()["card"] is None


def test_review_empty_queue(settings, book):
    coach, _ = make(settings, book)
    out = coach.review_next()
    assert out["card"] is None
    assert "No cards due" in out["message_en"]


def test_review_unknown_card(settings, book):
    coach, _ = make(settings, book)
    with pytest.raises(CoachError) as info:
        coach.review_answer("missing", "你好")
    assert info.value.kind == "unknown_card"


def test_catalog_shape(settings, book):
    coach, _ = make(settings, book)
    catalog = coach.catalog()
    assert {"scenarios", "levels", "profile", "due_count"} <= set(catalog)
    assert all("grammar_rules" not in level for level in catalog["levels"])
