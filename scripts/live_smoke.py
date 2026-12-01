"""Live smoke test: real API, real prompts, real output.

Not part of the default suite (costs money, needs network). Run it before
trusting a prompt change:

    .venv/bin/python scripts/live_smoke.py
    .venv/bin/python scripts/live_smoke.py restaurant-order hsk3
"""

from __future__ import annotations

import json
import sys
import time

from zh_coach.coach import Coach


def main() -> int:
    scenario = sys.argv[1] if len(sys.argv) > 1 else "market-bargain"
    level = sys.argv[2] if len(sys.argv) > 2 else "hsk2"

    coach = Coach.build()
    print(f"model={coach.settings.model}  base_url={coach.settings.base_url}")
    print(f"scenario={scenario}  level={level}\n")

    t0 = time.time()
    lesson = coach.teach(scenario, level)
    print(f"--- TEACH ({time.time() - t0:.1f}s) ---")
    print("setting:", lesson["lesson"]["briefing"]["setting_en"])
    print("goal:", lesson["lesson"]["briefing"]["goal_en"])
    for phrase in lesson["lesson"]["phrases"]:
        print(f"  {phrase['zh']}  ({phrase['pinyin']})  {phrase['en']}")
    print("demo:")
    for line in lesson["lesson"]["demo"]:
        print(f"  {line['speaker']:>11}: {line['zh']}  ({line['pinyin']})  {line['en']}")
    print("culture:", *[f"\n  - {n}" for n in lesson["lesson"]["culture_notes"]], sep="")

    session_id = lesson["session_id"]
    default_attempts = [
        "多少钱一斤",              # missing question form
        "太贵，便宜",              # telegraphic
        "我要两斤，七块可以吗？",   # good sentence
    ]
    attempts = sys.argv[3:] or default_attempts

    for text in attempts:
        t0 = time.time()
        out = coach.turn(session_id, text)
        print(f"\n--- TURN ({time.time() - t0:.1f}s) learner: {text} ---")
        print("counterpart:", out["counterpart"]["zh"], f"({out['counterpart']['pinyin']})")
        for fb in out["feedback"]:
            print(f"  [{fb['type']}] {fb['your']} -> {fb['better_zh']}  | {fb['why_en'][:120]}")
        if out.get("hint"):
            print("  hint:", out["hint"]["zh"])
        if out.get("level_note_en"):
            print("  level:", out["level_note_en"])
        print("  actions:", json.dumps(out["actions"], ensure_ascii=False))
        if not out["counterpart"]["zh"]:
            print("FAIL: empty counterpart", file=sys.stderr)
            return 1
        if not out["feedback"]:
            print("WARN: no feedback this turn", file=sys.stderr)

    t0 = time.time()
    out = coach.debrief(session_id)
    print(f"\n--- DEBRIEF ({time.time() - t0:.1f}s) ---")
    d = out["debrief"]
    print("summary:", d["summary_en"])
    print("strengths:", d["strengths"])
    print("mistakes:", [(m["type"], m["count"]) for m in d["mistakes"]])
    print("top_fixes:", [(f["zh"], f["en"]) for f in d["top_fixes"]])
    print("practice:", [p["zh"] for p in d["practice_lines"]])
    print("next:", d["next_scenario_id"])

    if not d["summary_en"] or not d["practice_lines"]:
        print("FAIL: debrief missing core content", file=sys.stderr)
        return 1
    print("\nsmoke OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
