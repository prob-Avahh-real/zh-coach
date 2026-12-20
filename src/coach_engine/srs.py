"""Spaced repetition over learner mistakes (SM-2, trimmed).

Cards are keyed by the corrected sentence, so repeating the same mistake
strengthens the same card instead of spawning duplicates. A card the learner
nails on the first try gets a long interval; a lapsed card comes back tomorrow.

v1 wire fields stay ``zh`` / ``pinyin`` / ``en`` (target / reading / gloss).
``new_card`` also accepts the language-neutral aliases so later coaches can
reuse the same scheduler without renaming stored cards.
"""

from __future__ import annotations

import time
import uuid

DAY = 86400
MIN_EASE = 1.3
MAX_EASE = 2.8


def new_card(
    zh: str = "",
    pinyin: str = "",
    en: str = "",
    *,
    target: str | None = None,
    reading: str | None = None,
    gloss: str | None = None,
    kind: str = "sentence",
    source: str = "",
    now: float | None = None,
) -> dict:
    now = now if now is not None else time.time()
    target_text = target if target is not None else zh
    reading_text = reading if reading is not None else pinyin
    gloss_text = gloss if gloss is not None else en
    return {
        "id": uuid.uuid4().hex[:10],
        "zh": target_text,
        "pinyin": reading_text,
        "en": gloss_text,
        "target": target_text,
        "reading": reading_text,
        "gloss": gloss_text,
        "kind": kind,
        "source": source,
        "ease": 2.3,
        "interval": 0.0,
        "reps": 0,
        "lapses": 0,
        "due": now,
        "created": now,
        "last_reviewed": None,
    }


def grade(card: dict, quality: int, *, now: float | None = None) -> dict:
    """SM-2 with interval in days. quality: 0-2 fail, 3-5 pass."""
    now = now if now is not None else time.time()
    quality = max(0, min(5, int(quality)))
    ease = float(card.get("ease", 2.3))
    interval = float(card.get("interval", 0.0))
    reps = int(card.get("reps", 0))
    lapses = int(card.get("lapses", 0))

    if quality < 3:
        reps = 0
        interval = 0.0
        lapses += 1
        ease = max(MIN_EASE, ease - 0.2)
        due_in = 0.0 if quality <= 1 else 0.25
    else:
        ease = min(
            MAX_EASE,
            max(MIN_EASE, ease + (0.1 - (5 - quality) * (0.08 + (5 - quality) * 0.02))),
        )
        if reps == 0:
            interval = 1.0
        elif reps == 1:
            interval = 3.0
        else:
            interval = round(interval * ease, 2)
        reps += 1
        due_in = interval

    updated = {
        **card,
        "ease": round(ease, 3),
        "interval": interval,
        "reps": reps,
        "lapses": lapses,
        "last_reviewed": now,
        "due": now + due_in * DAY,
    }
    return updated


def due_cards(cards: dict[str, dict], *, now: float | None = None) -> list[dict]:
    now = now if now is not None else time.time()
    due = [c for c in cards.values() if float(c.get("due", 0)) <= now]
    due.sort(key=lambda c: (float(c.get("due", 0)), -int(c.get("lapses", 0))))
    return due


def quality_from_score(score: float) -> int:
    """Map a 0..1 judged score to the 0..5 SM-2 scale."""
    return int(max(0.0, min(1.0, float(score))) * 5 + 0.5)


def card_key(card: dict) -> str:
    """Stable store key: prefer the v1 target-language field."""
    return str(card.get("zh") or card.get("target") or "")
