"""Wire-format guards for model output.

The model is asked for a fixed JSON shape; this module is the enforcement
point. Philosophy: *required* fields missing -> raise (caller repairs);
*optional/cosmetic* problems -> normalize (clamp counts, drop unknown keys,
fill defaults). Nothing silently becomes "success" if it is unusable.
"""

from __future__ import annotations

import math

from .parse import clean_text

FEEDBACK_TYPES = {"praise", "grammar", "tone", "word_choice", "register", "naturalness", "language"}


class SchemaError(ValueError):
    pass


def _need(obj: dict, key: str, kind: type) -> object:
    if not isinstance(obj, dict):
        raise SchemaError(f"expected an object, got {type(obj).__name__}")
    if key not in obj:
        raise SchemaError(f"missing required field {key!r}")
    value = obj[key]
    if not isinstance(value, kind):
        raise SchemaError(f"{key!r} must be {kind.__name__}, got {type(value).__name__}")
    return value


def line(obj: dict, *, require: tuple[str, ...] = ("zh", "pinyin", "en")) -> dict:
    out = {}
    for key in require:
        out[key] = clean_text(str(_need(obj, key, str)), 300)
    return out


def normalize_teach(raw: dict, *, max_phrases: int = 6, max_culture: int = 3) -> dict:
    briefing = _need(raw, "briefing", dict)
    demo_raw = _need(raw, "demo", list)
    demo = []
    for item in demo_raw[:8]:
        if not isinstance(item, dict):
            continue
        speaker = str(item.get("speaker", "")).lower()
        speaker = "you" if speaker in {"you", "learner", "student"} else "counterpart"
        demo.append({**line(item), "speaker": speaker})

    phrases = []
    for item in _need(raw, "phrases", list)[:max_phrases]:
        if not isinstance(item, dict):
            continue
        phrase = line(item)
        if item.get("note_en"):
            phrase["note_en"] = clean_text(str(item["note_en"]), 240)
        phrases.append(phrase)

    vocab = []
    for item in _need(raw, "vocab", list)[:12]:
        if isinstance(item, dict):
            vocab.append(line(item))

    culture = [clean_text(str(n), 400) for n in _need(raw, "culture_notes", list)[:max_culture]]

    if not demo or not phrases:
        raise SchemaError("teach payload needs at least one demo line and one phrase")

    return {
        "briefing": {
            "setting_en": clean_text(str(briefing.get("setting_en", "")), 500),
            "your_role_en": clean_text(str(briefing.get("your_role_en", "")), 200),
            "counterpart_role_en": clean_text(str(briefing.get("counterpart_role_en", "")), 200),
            "goal_en": clean_text(str(briefing.get("goal_en", "")), 300),
        },
        "phrases": phrases,
        "vocab": vocab,
        "culture_notes": culture,
        "demo": demo,
        "first_line_en": clean_text(str(raw.get("first_line_en", "")), 200),
    }


def normalize_turn(raw: dict, *, max_corrections: int = 2) -> dict:
    counterpart = line(_need(raw, "counterpart", dict))

    feedback_raw = raw.get("feedback", [])
    if not isinstance(feedback_raw, list):
        feedback_raw = []
    feedback = []
    for item in feedback_raw[:max_corrections]:
        if not isinstance(item, dict):
            continue
        kind = str(item.get("type", "naturalness")).lower()
        kind = kind if kind in FEEDBACK_TYPES else "naturalness"
        entry = {
            "type": kind,
            "your": clean_text(str(item.get("your", "")), 200),
            "better_zh": clean_text(str(item.get("better_zh", "")), 200),
            "better_pinyin": clean_text(str(item.get("better_pinyin", "")), 240),
            "why_en": clean_text(str(item.get("why_en", "")), 400),
        }
        if entry["better_zh"] or kind == "praise":
            feedback.append(entry)
        elif entry["why_en"]:
            feedback.append(entry)

    hint = raw.get("hint")
    if isinstance(hint, dict):
        hint = line(hint)
    else:
        hint = None

    progress = raw.get("goal_progress")
    if isinstance(progress, dict):
        try:
            done = max(0, int(progress.get("done", 0)))
            total = max(1, int(progress.get("total", 1)))
        except (TypeError, ValueError):
            done, total = 0, 1
        progress = {
            "done": min(done, total),
            "total": total,
            "note_en": clean_text(str(progress.get("note_en", "")), 240),
        }
    else:
        progress = None

    actions = raw.get("actions", [])
    if not isinstance(actions, list):
        actions = []

    return {
        "counterpart": counterpart,
        "feedback": feedback,
        "hint": hint,
        "goal_progress": progress,
        "actions": [a for a in actions if isinstance(a, dict)][:4],
        "coach_note_en": clean_text(str(raw.get("coach_note_en", "")), 300),
    }


def normalize_debrief(raw: dict, *, known_scenarios: set[str] | None = None) -> dict:
    summary = clean_text(str(_need(raw, "summary_en", str)), 800)

    def items(key: str, limit: int, mapper) -> list:
        value = raw.get(key, [])
        if not isinstance(value, list):
            return []
        out = []
        for item in value[:limit]:
            try:
                out.append(mapper(item))
            except (SchemaError, TypeError):
                continue
        return out

    strengths = [clean_text(str(s), 200) for s in items("strengths", 4, lambda x: x if isinstance(x, str) else _need(x, "en", str))]

    def mistake(group):
        if not isinstance(group, dict):
            raise SchemaError("mistake group must be an object")
        return {
            "type": str(group.get("type", "naturalness")),
            "count": max(1, int(group.get("count", 1))),
            "example_en": clean_text(str(group.get("example_en", "")), 200),
        }

    mistakes = items("mistakes", 5, mistake)
    mistakes = _merge_mistakes(mistakes)
    top_fixes = items("top_fixes", 4, lambda x: {**line(x), "why_en": clean_text(str(x.get("why_en", "")), 400)})
    practice = items("practice_lines", 6, line)

    nxt = raw.get("next_scenario_id")
    if not isinstance(nxt, str) or (known_scenarios and nxt not in known_scenarios):
        nxt = None

    return {
        "summary_en": summary,
        "strengths": strengths,
        "mistakes": mistakes,
        "top_fixes": top_fixes,
        "practice_lines": practice,
        "next_scenario_id": nxt,
    }


def normalize_review(raw: dict) -> dict:
    try:
        score = float(raw.get("score", 0))
    except (TypeError, ValueError):
        score = 0.0
    if not math.isfinite(score):
        score = 0.0
    score = max(0.0, min(1.0, score))
    return {
        "score": score,
        "pass": bool(raw.get("pass", score >= 0.7)),
        "feedback_en": clean_text(str(raw.get("feedback_en", "")), 500),
        "better_zh": clean_text(str(raw.get("better_zh", "")), 200),
        "better_pinyin": clean_text(str(raw.get("better_pinyin", "")), 240),
    }


def _merge_mistakes(mistakes: list[dict]) -> list[dict]:
    """Collapse repeated error types into one row with a summed count."""
    merged: dict[str, dict] = {}
    for item in mistakes:
        kind = item["type"]
        if kind in merged:
            merged[kind]["count"] += item["count"]
            if not merged[kind]["example_en"]:
                merged[kind]["example_en"] = item["example_en"]
        else:
            merged[kind] = dict(item)
    return list(merged.values())
