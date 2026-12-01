"""Scenario library: JSON files in, validated records out.

Adding a scenario = dropping one file into ``data/scenarios/``. The loader
validates everything up front and reports *all* problems at once with the file
name, so a bad file fails at startup instead of mid-lesson.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from .levels import LEVEL_ORDER

KINDS = {"life", "business"}
KIND_ORDER = {"life": 0, "business": 1}

REQUIRED = {
    "id": str,
    "kind": str,
    "title_en": str,
    "title_zh": str,
    "setting_en": str,
    "goal_en": str,
    "counterpart": dict,
    "phrases": list,
    "vocab": list,
    "culture_notes": list,
    "success_criteria": list,
    "level_min": str,
    "level_max": str,
}


class ScenarioError(ValueError):
    pass


def _candidate_dirs() -> list[Path]:
    env = os.environ.get("ZH_COACH_SCENARIOS")
    dirs = []
    if env:
        dirs.append(Path(env).expanduser())
    here = Path(__file__).resolve().parent
    dirs.append(here / "data" / "scenarios")          # installed / package layout
    dirs.append(here.parent.parent / "data" / "scenarios")  # repo checkout
    return dirs


class ScenarioBook:
    def __init__(self, scenarios: dict[str, dict], source: Path | None = None):
        self._items = scenarios
        self.source = source

    @classmethod
    def load(cls, directory: Path | None = None) -> "ScenarioBook":
        folder = directory
        if folder is None:
            for candidate in _candidate_dirs():
                if candidate.is_dir() and any(candidate.glob("*.json")):
                    folder = candidate
                    break
        if folder is None or not Path(folder).is_dir():
            raise ScenarioError(
                "no scenario directory found; set ZH_COACH_SCENARIOS or add data/scenarios/*.json"
            )
        folder = Path(folder)

        errors: list[str] = []
        items: dict[str, dict] = {}
        for path in sorted(folder.glob("*.json")):
            try:
                raw = json.loads(path.read_text())
            except json.JSONDecodeError as exc:
                errors.append(f"{path.name}: invalid JSON ({exc})")
                continue
            problems = validate_scenario(raw, path)
            if problems:
                errors.extend(f"{path.name}: {p}" for p in problems)
                continue
            if raw["id"] in items:
                errors.append(f"{path.name}: duplicate id {raw['id']!r}")
                continue
            items[raw["id"]] = normalize_scenario(raw)
        if errors:
            raise ScenarioError("invalid scenarios:\n  " + "\n  ".join(errors))
        if not items:
            raise ScenarioError(f"no scenarios found in {folder}")
        return cls(items, folder)

    def get(self, scenario_id: str) -> dict:
        try:
            return self._items[scenario_id]
        except KeyError:
            close = [i for i in self._items if scenario_id.split("-")[0] in i]
            hint = f" did you mean {close[0]!r}?" if close else ""
            raise KeyError(f"unknown scenario {scenario_id!r}.{hint}") from None

    def list(self, kind: str | None = None) -> list[dict]:
        rows = [s for s in self._items.values() if kind is None or s["kind"] == kind]
        rows.sort(
            key=lambda s: (
                KIND_ORDER.get(s["kind"], 9),
                LEVEL_ORDER.index(s["level_min"]),
                s["id"],
            )
        )
        return [
            {
                "id": s["id"],
                "kind": s["kind"],
                "title_en": s["title_en"],
                "title_zh": s["title_zh"],
                "goal_en": s["goal_en"],
                "level_min": s["level_min"],
                "level_max": s["level_max"],
                "phrase_count": len(s["phrases"]),
                "criteria_count": len(s["success_criteria"]),
            }
            for s in rows
        ]

    def kinds(self) -> list[str]:
        return sorted({s["kind"] for s in self._items.values()})

    def ids(self) -> list[str]:
        return list(self._items)

    def __len__(self) -> int:
        return len(self._items)


def validate_scenario(raw: dict, path: Path | None = None) -> list[str]:
    problems: list[str] = []
    if not isinstance(raw, dict):
        return ["top-level value must be an object"]

    for key, kind in REQUIRED.items():
        if key not in raw:
            problems.append(f"missing field {key!r}")
        elif not isinstance(raw[key], kind):
            problems.append(f"{key!r} must be {kind.__name__}")
    if problems:
        return problems

    if path is not None and raw["id"] != path.stem:
        problems.append(f"id {raw['id']!r} must match file name {path.stem!r}")
    if raw["kind"] not in KINDS:
        problems.append(f"kind must be one of {sorted(KINDS)}")

    for key in ("level_min", "level_max"):
        if raw[key] not in LEVEL_ORDER:
            problems.append(f"{key} {raw[key]!r} not in {LEVEL_ORDER}")
    if (
        raw["level_min"] in LEVEL_ORDER
        and raw["level_max"] in LEVEL_ORDER
        and LEVEL_ORDER.index(raw["level_min"]) > LEVEL_ORDER.index(raw["level_max"])
    ):
        problems.append("level_min is harder than level_max")

    counterpart = raw["counterpart"]
    for key in ("role_en", "role_zh", "persona_en"):
        if not isinstance(counterpart.get(key), str) or not counterpart[key].strip():
            problems.append(f"counterpart.{key} must be a non-empty string")

    if len(raw["phrases"]) < 4:
        problems.append("need at least 4 phrases")
    for i, phrase in enumerate(raw["phrases"]):
        for key in ("zh", "pinyin", "en"):
            if not isinstance(phrase, dict) or not isinstance(phrase.get(key), str):
                problems.append(f"phrases[{i}].{key} must be a string")
    if len(raw["vocab"]) < 5:
        problems.append("need at least 5 vocab entries")
    for i, item in enumerate(raw["vocab"]):
        for key in ("zh", "pinyin", "en"):
            if not isinstance(item, dict) or not isinstance(item.get(key), str):
                problems.append(f"vocab[{i}].{key} must be a string")
    if len(raw["culture_notes"]) < 1:
        problems.append("need at least 1 culture note")
    if len(raw["success_criteria"]) < 3:
        problems.append("need at least 3 success criteria")
    if "twists" in raw and not isinstance(raw["twists"], list):
        problems.append("twists must be a list")
    return problems


def normalize_scenario(raw: dict) -> dict:
    return {
        "id": raw["id"],
        "kind": raw["kind"],
        "title_en": raw["title_en"].strip(),
        "title_zh": raw["title_zh"].strip(),
        "setting_en": raw["setting_en"].strip(),
        "goal_en": raw["goal_en"].strip(),
        "counterpart": {
            "role_en": raw["counterpart"]["role_en"].strip(),
            "role_zh": raw["counterpart"]["role_zh"].strip(),
            "persona_en": raw["counterpart"]["persona_en"].strip(),
        },
        "phrases": [_clean_phrase(p) for p in raw["phrases"]],
        "vocab": [_clean_phrase(v) for v in raw["vocab"]],
        "culture_notes": [str(n).strip() for n in raw["culture_notes"] if str(n).strip()],
        "success_criteria": [str(c).strip() for c in raw["success_criteria"] if str(c).strip()],
        "twists": [str(t).strip() for t in raw.get("twists", []) if str(t).strip()],
        "level_min": raw["level_min"],
        "level_max": raw["level_max"],
    }


def _clean_phrase(item: dict) -> dict:
    cleaned = {k: str(item.get(k, "")).strip() for k in ("zh", "pinyin", "en")}
    if item.get("note_en"):
        cleaned["note_en"] = str(item["note_en"]).strip()
    return cleaned
