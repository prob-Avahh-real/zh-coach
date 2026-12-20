"""Terminal adapter. Same Coach methods as the web app — no policy here.

`zh-coach lesson market-bargain` is the fastest way to try the product:
teach -> type Chinese -> corrected -> debrief, all in one terminal.
"""

from __future__ import annotations

import argparse
import json
import sys
import textwrap

from coach_engine.eval import run_eval
from coach_engine.speech import SpeechError

from .coach import Coach, CoachError
from .config import Settings
from .llm import LLMError
from .scenario import ScenarioBook, ScenarioError

DIM = "\033[2m"
BOLD = "\033[1m"
GREEN = "\033[32m"
YELLOW = "\033[33m"
RED = "\033[31m"
CYAN = "\033[36m"
RESET = "\033[0m"


def _c(text: str, color: str) -> str:
    return f"{color}{text}{RESET}" if sys.stdout.isatty() else text


def _wrap(text: str, width: int = 78, indent: str = "  ") -> str:
    return textwrap.fill(text, width=width, initial_indent=indent, subsequent_indent=indent)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="zh-coach",
        description="Conversational Mandarin coach: teach, role-play, correct, review.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("doctor", help="check provider, key, scenario library, state dir")
    p = sub.add_parser("scenarios", help="list the scenario library")
    p.add_argument("--kind", choices=["life", "business"])

    p = sub.add_parser("teach", help="print a lesson briefing for a scenario")
    p.add_argument("scenario")
    p.add_argument("--level")
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("lesson", help="interactive lesson: teach -> drill -> debrief")
    p.add_argument("scenario")
    p.add_argument("--level")
    p.add_argument("--max-turns", type=int, default=12)

    p = sub.add_parser("say", help="send one line to an existing session")
    p.add_argument("session_id")
    p.add_argument("text")

    p = sub.add_parser("debrief", help="close a session and print the debrief")
    p.add_argument("session_id")

    p = sub.add_parser("review", help="show the next due card")
    p.add_argument("--level")

    p = sub.add_parser("answer", help="answer a review card")
    p.add_argument("card_id")
    p.add_argument("text")

    p = sub.add_parser("serve", help="start the web app")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8787)

    sub.add_parser("eval", help="run the offline dialogue eval set (no LLM)")

    p = sub.add_parser("speak", help="synthesize a line through the speech plugin")
    p.add_argument("text")
    p.add_argument("--out", default="-", help="WAV path, or - for a byte count")

    args = parser.parse_args(argv)

    if args.command == "doctor":
        return _doctor()
    if args.command == "scenarios":
        return _scenarios(args.kind)
    if args.command == "eval":
        return _eval()
    if args.command == "serve":
        from .server import serve

        try:
            coach = Coach.build()
        except (RuntimeError, ScenarioError) as exc:
            print(f"cannot start: {exc}", file=sys.stderr)
            return 1
        serve(coach, args.host, args.port)
        return 0

    try:
        coach = Coach.build()
    except (RuntimeError, ScenarioError) as exc:
        print(_c(f"setup error: {exc}", RED), file=sys.stderr)
        return 1

    try:
        if args.command == "teach":
            return _teach(coach, args.scenario, args.level, args.json)
        if args.command == "lesson":
            return _lesson(coach, args.scenario, args.level, args.max_turns)
        if args.command == "say":
            return _say(coach, args.session_id, args.text)
        if args.command == "debrief":
            return _debrief(coach, args.session_id)
        if args.command == "review":
            return _review(coach, args.level)
        if args.command == "answer":
            return _answer(coach, args.card_id, args.text)
        if args.command == "speak":
            return _speak(coach, args.text, args.out)
    except SpeechError as exc:
        print(_c(f"speech error [{exc.kind}]: {exc}", RED), file=sys.stderr)
        return 5
    except CoachError as exc:
        print(_c(f"error [{exc.kind}]: {exc}", RED), file=sys.stderr)
        if exc.excerpt:
            print(_c(f"  model said: {exc.excerpt}", DIM), file=sys.stderr)
        return 2
    except LLMError as exc:
        print(_c(f"LLM error [{exc.kind}]: {exc}", RED), file=sys.stderr)
        return 3
    except KeyError as exc:
        print(_c(str(exc).strip("'\""), RED), file=sys.stderr)
        return 4
    return 0


# ---- commands --------------------------------------------------------
def _doctor() -> int:
    settings = Settings.load()
    print(_c("zh-coach doctor", BOLD))
    print(f"  provider     {settings.provider}")
    print(f"  base_url     {settings.base_url}")
    print(f"  model        {settings.model}")
    print(f"  api key      {'found (' + str(len(settings.api_key)) + ' chars)' if settings.api_key else _c('MISSING', RED)}")
    print(f"  state home   {settings.home}  ({'exists' if settings.home.exists() else 'will be created'})")
    try:
        book = ScenarioBook.load()
        kinds = {k: len(book.list(k)) for k in book.kinds()}
        print(f"  scenarios    {len(book)}  {kinds}  from {book.source}")
    except ScenarioError as exc:
        print(f"  scenarios    {_c('INVALID', RED)}: {exc}")
        return 1
    tts = settings.tts_base_url or "(unset — NullSpeechPlugin)"
    print(f"  tts plugin   {tts}")
    if not settings.api_key:
        print(_c("\nSet ZH_COACH_API_KEY or DEEPSEEK_API_KEY, then retry.", YELLOW))
        return 1
    print(_c("\nready.", GREEN))
    return 0


def _eval() -> int:
    report = run_eval()
    print(
        f"offline eval  cases={report['cases']}  matched={report['matched']}  "
        f"correction={report['correction_accuracy']:.2f}  "
        f"tone={report['tone_accuracy']:.2f}  "
        f"hallucination_detection={report['hallucination_detection']:.2f}"
    )
    if report["mismatches"]:
        for row in report["mismatches"]:
            print(f"  mismatch {row['id']}: {row['reasons']}")
        return 1
    print("all labels matched")
    return 0


def _speak(coach: Coach, text: str, out: str) -> int:
    audio = coach.speak(text, engine=coach.settings.tts_engine, language="zh")
    if out == "-":
        print(f"wav {len(audio.wav)} bytes  {audio.duration_ms} ms  engine={audio.engine}")
        return 0
    with open(out, "wb") as handle:
        handle.write(audio.wav)
    print(f"wrote {out}  ({len(audio.wav)} bytes)")
    return 0


def _scenarios(kind: str | None) -> int:
    book = ScenarioBook.load()
    rows = book.list(kind)
    for row in rows:
        tag = "LIFE" if row["kind"] == "life" else "BIZ "
        print(
            f"{_c(tag, CYAN)} {row['id']:<20} {row['title_zh']:<10} "
            f"{row['level_min']}-{row['level_max']}  {row['title_en']}"
        )
    print(_c(f"\n{len(rows)} scenarios", DIM))
    return 0


def _teach(coach: Coach, scenario: str, level: str | None, as_json: bool) -> int:
    out = coach.teach(scenario, level)
    if as_json:
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0
    _print_lesson(out)
    return 0


def _print_lesson(out: dict) -> None:
    lesson = out["lesson"]
    s = out["scenario"]
    print()
    print(_c(f"{s['title_zh']} — {s['title_en']}", BOLD))
    print(_c(f"session {out['session_id']} · {out['level']['label']}", DIM))
    print(_wrap(lesson["briefing"]["setting_en"]))
    print(_c("\nYour job: ", BOLD) + lesson["briefing"]["goal_en"])
    print(_c("\nPhrases", BOLD))
    for i, p in enumerate(lesson["phrases"], 1):
        print(f"  {i}. {p['zh']}  {_c(p['pinyin'], DIM)}")
        print(f"     {p['en']}" + (f"  {_c('— ' + p['note_en'], DIM)}" if p.get("note_en") else ""))
    if lesson["vocab"]:
        print(_c("\nVocab", BOLD))
        print("  " + ", ".join(f"{v['zh']} ({v['pinyin']}) {v['en']}" for v in lesson["vocab"]))
    if lesson["culture_notes"]:
        print(_c("\nCulture", BOLD))
        for note in lesson["culture_notes"]:
            print(_wrap("• " + note))
    print(_c("\nDemo", BOLD))
    for line in lesson["demo"]:
        who = "YOU " if line["speaker"] == "you" else "THEM"
        color = GREEN if line["speaker"] == "you" else YELLOW
        print(f"  {_c(who, color)} {line['zh']}  {_c(line['pinyin'], DIM)}  {line['en']}")
    if lesson.get("first_line_en"):
        print(_c("\nStart with: ", BOLD) + lesson["first_line_en"])


def _lesson(coach: Coach, scenario: str, level: str | None, max_turns: int) -> int:
    out = coach.teach(scenario, level)
    _print_lesson(out)
    session_id = out["session_id"]
    print(_c("\nType your Chinese. /hint for a suggestion, /quit to stop, /debrief to wrap up.\n", DIM))

    for _ in range(max_turns):
        try:
            line = input(_c("you › ", GREEN)).strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not line:
            continue
        if line in {"/quit", "/q"}:
            break
        if line == "/debrief":
            return _debrief(coach, session_id)
        if line == "/hint":
            hint = (coach.store.load_session(session_id) or {}).get("turns", [])
            last = hint[-1]["result"]["hint"] if hint else None
            print(_c("  hint: ", CYAN) + (f"{last['zh']}  {last['pinyin']}  {last['en']}" if last else "no hint yet"))
            continue

        result = coach.turn(session_id, line)
        counterpart = result["counterpart"]
        print(f"\n  {_c('THEM', YELLOW)} {counterpart['zh']}")
        print(f"       {_c(counterpart['pinyin'], DIM)}  {counterpart['en']}")
        for fb in result["feedback"]:
            color = GREEN if fb["type"] == "praise" else RED
            head = "✓" if fb["type"] == "praise" else "✗"
            print(f"  {_c(head + ' ' + fb['type'], color)} {fb.get('your','')}")
            if fb.get("better_zh"):
                print(f"       → {fb['better_zh']}  {_c(fb.get('better_pinyin',''), DIM)}")
            if fb.get("why_en"):
                print(_wrap(fb["why_en"], indent="       "))
        if result.get("hint"):
            hint = result["hint"]
            print(_c(f"  hint: {hint['zh']}  {hint['pinyin']}  {hint['en']}", CYAN))
        if result.get("coach_note_en"):
            print(_c("  coach: " + result["coach_note_en"], CYAN))
        if result.get("level_note_en"):
            print(_c("  " + result["level_note_en"], DIM))
        progress = result.get("goal_progress")
        if progress:
            print(_c(f"  goal {progress['done']}/{progress['total']}", DIM))
        print()

    return _debrief(coach, session_id)


def _say(coach: Coach, session_id: str, text: str) -> int:
    result = coach.turn(session_id, text)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def _debrief(coach: Coach, session_id: str) -> int:
    out = coach.debrief(session_id)
    d = out["debrief"]
    print()
    print(_c("Debrief", BOLD) + _c(f"  ({out['turns']} turns)", DIM))
    print(_wrap(d["summary_en"]))
    if d["strengths"]:
        print(_c("\nWhat worked", BOLD))
        for item in d["strengths"]:
            print(_wrap("• " + item))
    if d["mistakes"]:
        print(_c("\nError pattern", BOLD))
        for m in d["mistakes"]:
            print(f"  {m['type']:<12} x{m['count']}  {_c(m['example_en'], DIM)}")
    if d["top_fixes"]:
        print(_c("\nFix these", BOLD))
        for f in d["top_fixes"]:
            print(f"  {f['zh']}  {_c(f['pinyin'], DIM)}  {f['en']}")
            print(_wrap(f["why_en"], indent="    "))
    if d["practice_lines"]:
        print(_c("\nReplay tomorrow", BOLD))
        for p in d["practice_lines"]:
            print(f"  {p['zh']}  {_c(p['pinyin'], DIM)}  {p['en']}")
    if d.get("next_scenario_id"):
        print(_c("\nNext up: ", BOLD) + f"zh-coach lesson {d['next_scenario_id']}")
    print()
    return 0


def _review(coach: Coach, level: str | None) -> int:
    out = coach.review_next(level)
    card = out["card"]
    if not card:
        print(out["message_en"])
        return 0
    print(_c(f"Say this in Chinese ({out['due_count']} due · {out['total_cards']} cards)", BOLD))
    print(f"  {card['prompt_en']}")
    print(_c(f"  {card['char_count']} characters · starts with {card['first_char']}", DIM))
    print(_c(f"\nanswer with: zh-coach answer {card['card_id']} \"你的中文\"", DIM))
    return 0


def _answer(coach: Coach, card_id: str, text: str) -> int:
    out = coach.review_answer(card_id, text)
    mark = _c("PASS", GREEN) if out["pass"] else _c("RETRY", YELLOW)
    print(f"{mark}  score {out['score']:.2f}  next in {out['due_in_days']}d")
    if out["feedback_en"]:
        print(_wrap(out["feedback_en"]))
    print(f"  expected: {out['expected']['zh']}  {_c(out['expected']['pinyin'], DIM)}  {out['expected']['en']}")
    return 0 if out["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
