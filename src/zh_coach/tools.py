"""Actions the model may request. Small, closed registry — no eval, no shell.

Every action returns ``{"tool", "ok", "detail"}``. A bad action is recorded as
a failure and shown in the transcript, never silently dropped, so a prompt
regression is visible instead of corrupting the learner's mistake log.
"""

from __future__ import annotations

import time

from . import srs
from .parse import clean_text

REGISTRY = ("record_mistake", "mark_goal")


def run_actions(actions: list[dict], *, session: dict, store) -> list[dict]:
    results = []
    for action in actions or []:
        tool = str(action.get("tool", "")).strip()
        args = action.get("args") if isinstance(action.get("args"), dict) else {}
        if tool == "record_mistake":
            results.append(_record_mistake(args, session=session, store=store))
        elif tool == "mark_goal":
            results.append(_mark_goal(args, session=session))
        else:
            results.append({"tool": tool, "ok": False, "detail": f"unknown tool {tool!r}"})
    return results


def _record_mistake(args: dict, *, session: dict, store) -> dict:
    zh = clean_text(str(args.get("zh", "")), 120)
    if not zh:
        return {"tool": "record_mistake", "ok": False, "detail": "missing zh"}
    card = srs.new_card(
        zh=zh,
        pinyin=clean_text(str(args.get("pinyin", "")), 160),
        en=clean_text(str(args.get("en", "")), 200),
        kind=str(args.get("type", "sentence"))[:24],
        source=session.get("id", ""),
        now=time.time(),
    )
    card["interval"] = 0.0
    stored = store.upsert_card(card)
    return {"tool": "record_mistake", "ok": True, "detail": stored.get("id", "")}


def _mark_goal(args: dict, *, session: dict) -> dict:
    try:
        index = int(args.get("index", 0))
    except (TypeError, ValueError):
        return {"tool": "mark_goal", "ok": False, "detail": "index must be an integer"}
    criteria = session.get("criteria_count") or 0
    if not 1 <= index <= criteria:
        return {
            "tool": "mark_goal",
            "ok": False,
            "detail": f"index {index} outside 1..{criteria}",
        }
    done = set(session.get("goal_done", []))
    if index in done:
        return {"tool": "mark_goal", "ok": True, "detail": f"criterion {index} already marked"}
    done.add(index)
    session["goal_done"] = sorted(done)
    session["goal_progress"] = {
        "done": len(done),
        "total": criteria,
        "note_en": "",
    }
    return {"tool": "mark_goal", "ok": True, "detail": f"criterion {index}"}
