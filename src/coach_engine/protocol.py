"""CoachEngine v1 protocol: lesson phases and language-neutral field aliases.

The flagship zh-coach wire format keeps ``zh`` / ``pinyin`` / ``en``. Other
coaches map their target language onto those v1 keys, or onto the aliases
``target`` / ``reading`` / ``gloss``.
"""

from __future__ import annotations

PROTOCOL_ID = "coach-engine/v1"

PHASES = ("idle", "briefing", "roleplay", "debrief", "review")

# Legal edges. Role-play may stay in roleplay across turns.
TRANSITIONS: dict[str, frozenset[str]] = {
    "idle": frozenset({"briefing", "review"}),
    "briefing": frozenset({"roleplay", "debrief"}),
    "roleplay": frozenset({"roleplay", "debrief"}),
    "debrief": frozenset({"review", "idle", "briefing"}),
    "review": frozenset({"review", "idle", "briefing"}),
}

LINE_ALIASES = {
    "zh": "target",
    "pinyin": "reading",
    "en": "gloss",
}

CORRECTION_TYPES = frozenset(
    {"praise", "grammar", "tone", "word_choice", "register", "naturalness", "language"}
)

ALLOWED_TOOLS = frozenset({"record_mistake", "mark_goal"})

EVAL_DIMENSIONS = ("correction", "tone", "hallucination")


class ProtocolError(ValueError):
    pass


def assert_transition(current: str, nxt: str) -> None:
    allowed = TRANSITIONS.get(current)
    if allowed is None:
        raise ProtocolError(f"unknown phase {current!r}")
    if nxt not in allowed:
        raise ProtocolError(f"cannot move from {current!r} to {nxt!r}")


def with_line_aliases(line: dict) -> dict:
    """Attach language-neutral aliases without dropping the v1 keys."""
    out = dict(line)
    if "zh" in out and "target" not in out:
        out["target"] = out["zh"]
    if "pinyin" in out and "reading" not in out:
        out["reading"] = out["pinyin"]
    if "en" in out and "gloss" not in out:
        out["gloss"] = out["en"]
    if "target" in out and "zh" not in out:
        out["zh"] = out["target"]
    if "reading" in out and "pinyin" not in out:
        out["pinyin"] = out["reading"]
    if "gloss" in out and "en" not in out:
        out["en"] = out["gloss"]
    return out
