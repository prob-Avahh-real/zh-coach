"""zh-coach product adapter. Lesson policy lives in CoachEngine.

Server and CLI still call this class. It only wires the Mandarin catalog,
prompts, HSK levels, store, LLM, and optional speech plugin into the kernel.
"""

from __future__ import annotations

from coach_engine.engine import CoachEngine
from coach_engine.errors import CoachError
from coach_engine.speech import plugin_from_url

from .adapter import MandarinLevels, MandarinPrompts, MandarinSchema, mandarin_off_language
from .config import Settings
from .llm import LLM
from .scenario import ScenarioBook
from .store import Store

# Re-export helpers that older tests and docs still mention on this module.
from coach_engine.engine import (  # noqa: E402
    _quality_from_judgement,
    _recent_error_rate,
    _streak,
)


class Coach(CoachEngine):
    def __init__(self, book: ScenarioBook, store: Store, llm: LLM, settings: Settings, speech=None):
        super().__init__(
            catalog=book,
            store=store,
            llm=llm,
            settings=settings,
            prompts=MandarinPrompts(),
            levels=MandarinLevels(),
            schema=MandarinSchema(),
            speech=speech if speech is not None else plugin_from_url(getattr(settings, "tts_base_url", "")),
            off_language=mandarin_off_language,
        )

    @classmethod
    def build(cls, settings: Settings | None = None) -> "Coach":
        settings = settings or Settings.load()
        return cls(
            book=ScenarioBook.load(),
            store=Store(settings.home),
            llm=LLM(settings),
            settings=settings,
        )


def level_index(level_id: str) -> int:
    from .levels import LEVEL_ORDER

    return LEVEL_ORDER.index(level_id) if level_id in LEVEL_ORDER else 1


__all__ = [
    "Coach",
    "CoachError",
    "level_index",
    "_quality_from_judgement",
    "_recent_error_rate",
    "_streak",
]
