import json
from pathlib import Path

import pytest

from zh_coach.levels import LEVEL_ORDER, get_level, next_level, public_catalog
from zh_coach.scenario import ScenarioBook, ScenarioError, validate_scenario


def test_library_loads(book):
    ids = book.ids()
    assert len(ids) >= 14
    kinds = {k: len(book.list(k)) for k in book.kinds()}
    assert kinds["life"] >= 8
    assert kinds["business"] >= 6


def test_every_scenario_is_valid(book):
    for scenario_id in book.ids():
        scenario = book.get(scenario_id)
        assert scenario["level_min"] in LEVEL_ORDER
        assert scenario["level_max"] in LEVEL_ORDER
        assert len(scenario["phrases"]) >= 4
        assert len(scenario["success_criteria"]) >= 3
        assert scenario["counterpart"]["role_zh"]


def test_get_unknown_raises_with_hint(book):
    with pytest.raises(KeyError) as info:
        book.get("market")
    assert "market-bargain" in str(info.value)


def test_validate_catches_structural_problems():
    problems = validate_scenario({"id": "x", "kind": "life"})
    assert any("missing field" in p for p in problems)


def test_validate_catches_bad_level_range():
    raw = json.loads(Path("data/scenarios/market-bargain.json").read_text())
    raw["level_min"] = "hsk5"
    raw["level_max"] = "hsk1"
    problems = validate_scenario(raw)
    assert any("harder than" in p for p in problems)


def test_validate_catches_filename_mismatch():
    raw = json.loads(Path("data/scenarios/market-bargain.json").read_text())
    problems = validate_scenario(raw, Path("wrong-name.json"))
    assert any("must match file name" in p for p in problems)


def test_bad_directory_reports_all_errors(tmp_path):
    bad = tmp_path / "scenarios"
    bad.mkdir()
    (bad / "a.json").write_text('{"id": "a", "kind": "life"}')
    (bad / "b.json").write_text("{not json")
    with pytest.raises(ScenarioError) as info:
        ScenarioBook.load(bad)
    message = str(info.value)
    assert "a.json" in message and "b.json" in message


def test_level_catalog_is_public_safe():
    for row in public_catalog():
        assert "grammar_rules" not in row
        assert row["id"] in LEVEL_ORDER


def test_next_level_moves_one_notch():
    assert next_level("hsk3", 0.9) == "hsk2"
    assert next_level("hsk3", 0.0) == "hsk4"
    assert next_level("hsk3", 0.4) == "hsk3"
    assert next_level("hsk1", 1.0) == "hsk1"
    assert next_level("hsk5", 0.0) == "hsk5"


def test_get_level_rejects_unknown():
    with pytest.raises(KeyError):
        get_level("hsk9")
