import pytest

from conftest import debrief_payload, teach_payload, turn_payload

from zh_coach.schema import (
    SchemaError,
    normalize_debrief,
    normalize_review,
    normalize_teach,
    normalize_turn,
)


def test_teach_normalizes_and_caps():
    payload = teach_payload()
    payload["phrases"] = payload["phrases"] * 3  # 12 -> capped
    payload["culture_notes"] = ["a", "b", "c", "d"]
    out = normalize_teach(payload, max_phrases=5)
    assert len(out["phrases"]) == 5
    assert len(out["culture_notes"]) == 3
    assert out["demo"][0]["speaker"] == "counterpart"
    assert out["demo"][1]["speaker"] == "you"


def test_teach_rejects_missing_briefing():
    payload = teach_payload()
    del payload["briefing"]
    with pytest.raises(SchemaError):
        normalize_teach(payload)


def test_teach_maps_learner_speaker():
    payload = teach_payload()
    payload["demo"][1]["speaker"] = "learner"
    out = normalize_teach(payload)
    assert out["demo"][1]["speaker"] == "you"


def test_turn_caps_feedback_per_level():
    payload = turn_payload()
    payload["feedback"] = payload["feedback"] * 4
    out = normalize_turn(payload, max_corrections=2)
    assert len(out["feedback"]) == 2


def test_turn_unknown_feedback_type_falls_back():
    payload = turn_payload()
    payload["feedback"][0]["type"] = "vibes"
    out = normalize_turn(payload)
    assert out["feedback"][0]["type"] == "naturalness"


def test_turn_missing_counterpart_raises():
    payload = turn_payload()
    del payload["counterpart"]
    with pytest.raises(SchemaError):
        normalize_turn(payload)


def test_turn_clamps_progress():
    payload = turn_payload(goal_progress={"done": 99, "total": 4})
    out = normalize_turn(payload)
    assert out["goal_progress"]["done"] == 4
    assert out["goal_progress"]["total"] == 4


def test_turn_tolerates_bad_progress():
    payload = turn_payload(goal_progress={"done": "many", "total": None})
    out = normalize_turn(payload)
    assert out["goal_progress"]["done"] == 0


def test_turn_drops_non_dict_actions():
    payload = turn_payload(actions=["rm -rf", {"tool": "mark_goal", "args": {"index": 1}}])
    out = normalize_turn(payload)
    assert out["actions"] == [{"tool": "mark_goal", "args": {"index": 1}}]


def test_debrief_merges_duplicate_mistake_types():
    payload = debrief_payload(
        mistakes=[
            {"type": "naturalness", "count": 1, "example_en": "fragment"},
            {"type": "naturalness", "count": 2, "example_en": ""},
            {"type": "grammar", "count": 1, "example_en": "missing 了"},
        ]
    )
    out = normalize_debrief(payload)
    kinds = {m["type"]: m["count"] for m in out["mistakes"]}
    assert kinds == {"naturalness": 3, "grammar": 1}


def test_debrief_requires_summary():
    payload = debrief_payload()
    del payload["summary_en"]
    with pytest.raises(SchemaError):
        normalize_debrief(payload)


def test_debrief_rejects_unknown_scenario():
    payload = debrief_payload(next_scenario_id="not-real")
    out = normalize_debrief(payload, known_scenarios={"market-bargain"})
    assert out["next_scenario_id"] is None


def test_review_clamps_score():
    assert normalize_review({"score": 5, "pass": True})["score"] == 1.0
    assert normalize_review({"score": -3})["score"] == 0.0
    assert normalize_review({"score": "nan"})["score"] == 0.0
    assert normalize_review({"score": 0.8})["pass"] is True
