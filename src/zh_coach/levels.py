"""Level policy table.

Adding a level = adding a row here. Nothing else in the codebase should ask
"is this HSK1?" — it asks the table. The same table is served over
``/api/levels`` so the web UI renders pinyin/translation switches from one
source of truth instead of duplicating thresholds in JavaScript.
"""

from __future__ import annotations

LEVEL_ORDER = ["hsk1", "hsk2", "hsk3", "hsk4", "hsk5"]

LEVELS: dict[str, dict] = {
    "hsk1": {
        "label": "HSK 1 · Survival",
        "blurb": "Survive daily errands with short, high-frequency sentences.",
        "max_chars": 10,
        "pinyin": "always",
        "translation": "always",
        "hint": "always",
        "max_corrections": 1,
        "speech_rate": 0.7,
        "vocab_cap": 25,
        "grammar_rules": (
            "One clause per sentence. Present tense only. Questions use 吗/呢/几/多少钱. "
            "No 了/过/把 unless the learner used it first."
        ),
        "register_notes": False,
    },
    "hsk2": {
        "label": "HSK 2 · Everyday",
        "blurb": "Handle routine errands and small talk with 2-clause sentences.",
        "max_chars": 16,
        "pinyin": "always",
        "translation": "always",
        "hint": "on_request",
        "max_corrections": 2,
        "speech_rate": 0.8,
        "vocab_cap": 40,
        "grammar_rules": (
            "Two short clauses max. Allow 了/在/得 for past and location. "
            "No 把/被 constructions."
        ),
        "register_notes": False,
    },
    "hsk3": {
        "label": "HSK 3 · Independent",
        "blurb": "Negotiate, explain, and push back in familiar situations.",
        "max_chars": 24,
        "pinyin": "always",
        "translation": "on_demand",
        "hint": "on_request",
        "max_corrections": 2,
        "speech_rate": 0.9,
        "vocab_cap": 60,
        "grammar_rules": (
            "Natural spoken Chinese. 把/被 allowed. Use 就/才/又 for nuance. "
            "Prefer 口语 connectors (那, 其实, 就是说) over textbook 但是."
        ),
        "register_notes": True,
    },
    "hsk4": {
        "label": "HSK 4 · Work-ready",
        "blurb": "Business meetings, disagreement, and polite refusals.",
        "max_chars": 40,
        "pinyin": "on_demand",
        "translation": "on_demand",
        "hint": "on_request",
        "max_corrections": 2,
        "speech_rate": 1.0,
        "vocab_cap": 80,
        "grammar_rules": (
            "Full professional register. Use 您 with seniors/clients, 咱们 to build "
            "alignment, hedges (可能, 我理解, 原则上) before disagreement."
        ),
        "register_notes": True,
    },
    "hsk5": {
        "label": "HSK 5 · Native-ish",
        "blurb": "Idioms, indirectness, and reading the room.",
        "max_chars": 60,
        "pinyin": "on_demand",
        "translation": "on_demand",
        "hint": "rarely",
        "max_corrections": 3,
        "speech_rate": 1.1,
        "vocab_cap": 120,
        "grammar_rules": (
            "Native pacing. Allow 成语, 网络用语, and elliptical answers. "
            "Corrections focus on register and nuance, not grammar drills."
        ),
        "register_notes": True,
    },
}


def get_level(name: str) -> dict:
    if name not in LEVELS:
        raise KeyError(f"unknown level {name!r}; expected one of {LEVEL_ORDER}")
    return {**LEVELS[name], "id": name}


def default_level_for(scenario: dict) -> str:
    """Pick the easiest level inside a scenario's declared range."""
    lo = scenario.get("level_min", "hsk1")
    return lo if lo in LEVELS else "hsk1"


def next_level(current: str, recent_error_rate: float) -> str:
    """Adaptive step: demote after a rough patch, promote after clean turns.

    `recent_error_rate` is errors / turns over the last window (0..1).
    Kept deliberately conservative — one notch at a time, never more.
    """
    idx = LEVEL_ORDER.index(current)
    if recent_error_rate >= 0.75 and idx > 0:
        return LEVEL_ORDER[idx - 1]
    if recent_error_rate <= 0.15 and idx < len(LEVEL_ORDER) - 1:
        return LEVEL_ORDER[idx + 1]
    return current


def public_catalog() -> list[dict]:
    """Shape the UI consumes; no prompt text leaks to the client."""
    return [
        {
            "id": key,
            "label": row["label"],
            "blurb": row["blurb"],
            "pinyin": row["pinyin"],
            "translation": row["translation"],
            "speech_rate": row["speech_rate"],
        }
        for key, row in LEVELS.items()
    ]
