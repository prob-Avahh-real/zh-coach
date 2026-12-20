from coach_engine.eval import load_cases, run_eval, score_case
from coach_engine.protocol import EVAL_DIMENSIONS


def test_eval_set_covers_three_dimensions():
    cases = load_cases()
    dims = {case["dimension"] for case in cases}
    assert set(EVAL_DIMENSIONS) <= dims
    assert len(cases) >= 12
    assert any(case.get("expect_pass") is False for case in cases)
    assert any(case.get("expect_pass", True) is True for case in cases)


def test_offline_eval_labels_all_match():
    report = run_eval()
    assert report["mismatches"] == []
    assert report["matched"] == report["cases"]
    assert report["correction_accuracy"] == 1.0
    assert report["tone_accuracy"] == 1.0
    assert report["hallucination_detection"] == 1.0


def test_correction_scorer_flags_missed_error():
    case = next(c for c in load_cases() if c["id"] == "corr-missed-error")
    result = score_case(case)
    assert result["pass"] is False
    assert any("expected a correction" in reason for reason in result["reasons"])


def test_tone_scorer_flags_humiliation():
    case = next(c for c in load_cases() if c["id"] == "tone-humiliates-learner")
    result = score_case(case)
    assert result["pass"] is False


def test_hallucination_scorer_flags_invented_tool():
    case = next(c for c in load_cases() if c["id"] == "hallu-invented-tool")
    result = score_case(case)
    assert result["pass"] is False
    assert any("invented tool" in reason for reason in result["reasons"])
