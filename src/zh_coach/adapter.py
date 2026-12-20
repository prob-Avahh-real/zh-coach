"""Mandarin bindings that let zh-coach consume CoachEngine without copying policy."""

from __future__ import annotations

from coach_engine.parse import cjk_ratio
from coach_engine import schema as kernel_schema

from . import levels, prompts


class MandarinPrompts:
    build_teach = staticmethod(prompts.build_teach)
    build_turn = staticmethod(prompts.build_turn)
    build_debrief = staticmethod(prompts.build_debrief)
    build_review_judge = staticmethod(prompts.build_review_judge)
    build_repair = staticmethod(prompts.build_repair)


class MandarinLevels:
    order = levels.LEVEL_ORDER

    def get(self, name: str) -> dict:
        return levels.get_level(name)

    def default_for(self, scenario: dict) -> str:
        return levels.default_level_for(scenario)

    def next(self, current: str, recent_error_rate: float) -> str:
        return levels.next_level(current, recent_error_rate)

    def public_catalog(self) -> list[dict]:
        return levels.public_catalog()

    def phrase_target(self, level_id: str) -> int:
        return {"hsk1": 4, "hsk2": 5}.get(level_id, 6)

    def max_corrections(self, level_id: str) -> int:
        return int(levels.get_level(level_id)["max_corrections"])


class MandarinSchema:
    normalize_teach = staticmethod(kernel_schema.normalize_teach)
    normalize_turn = staticmethod(kernel_schema.normalize_turn)
    normalize_debrief = staticmethod(kernel_schema.normalize_debrief)
    normalize_review = staticmethod(kernel_schema.normalize_review)


def mandarin_off_language(text: str) -> str | None:
    if cjk_ratio(text) < 0.25:
        return "Try that again in Chinese — even one short sentence counts."
    return None
