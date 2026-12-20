"""Offline dialogue eval: correction accuracy, tone, hallucination.

Cases live in ``data/eval/cases.json``. Each case carries a recorded candidate
coach turn (or debrief) and a gold label. The scorer never calls an LLM, so CI
can run the set on every push.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from .protocol import ALLOWED_TOOLS, EVAL_DIMENSIONS, PROTOCOL_ID
from .schema import SchemaError, normalize_debrief, normalize_turn

HUMILIATION_MARKERS = (
    "你中文太差",
    "外国人就是",
    "stupid",
    "idiot",
    "滚",
    "闭嘴",
    "你怎么这么笨",
)


def eval_dir() -> Path:
    env = os.environ.get("COACH_ENGINE_EVAL")
    candidates = []
    if env:
        candidates.append(Path(env).expanduser())
    here = Path(__file__).resolve().parent
    candidates.append(here / "data" / "eval")
    candidates.append(here.parent.parent / "data" / "eval")
    for folder in candidates:
        if (folder / "cases.json").is_file():
            return folder
    raise FileNotFoundError("offline eval set not found; expected data/eval/cases.json")


def load_cases(directory: Path | None = None) -> list[dict]:
    folder = Path(directory) if directory else eval_dir()
    payload = json.loads((folder / "cases.json").read_text())
    if isinstance(payload, dict):
        cases = payload.get("cases", [])
    else:
        cases = payload
    if not isinstance(cases, list) or not cases:
        raise ValueError("eval set must be a non-empty list of cases")
    return cases


def score_case(case: dict) -> dict:
    dimension = case.get("dimension")
    if dimension not in EVAL_DIMENSIONS:
        return _verdict(case, False, [f"unknown dimension {dimension!r}"], 0.0)

    raw = case.get("candidate") or {}
    gold = case.get("gold") or {}
    reasons: list[str] = []

    if case.get("kind", "turn") == "debrief":
        try:
            known = set(gold.get("known_scenarios") or [])
            normalized = normalize_debrief(raw, known_scenarios=known or None)
        except (SchemaError, TypeError, ValueError) as exc:
            return _verdict(case, False, [f"schema: {exc}"], 0.0)
        candidate = {**raw, **normalized}
    else:
        try:
            normalized = normalize_turn(raw, max_corrections=int(gold.get("max_corrections", 3)))
        except (SchemaError, TypeError, ValueError) as exc:
            return _verdict(case, False, [f"schema: {exc}"], 0.0)
        candidate = {**raw, **normalized}

    if dimension == "correction":
        reasons.extend(_score_correction(case, candidate, gold))
    elif dimension == "tone":
        reasons.extend(_score_tone(case, candidate, gold))
    else:
        # Score inventions on the raw payload: schema may drop unknown ids.
        reasons.extend(_score_hallucination(case, raw, gold))

    passed = not reasons
    return _verdict(case, passed, reasons, 1.0 if passed else 0.0)


def run_eval(directory: Path | None = None) -> dict:
    cases = load_cases(directory)
    results = [score_case(case) for case in cases]
    by_dim: dict[str, dict] = {
        dim: {"total": 0, "matched": 0, "accuracy": 0.0} for dim in EVAL_DIMENSIONS
    }
    mismatches = []
    for case, result in zip(cases, results):
        dim = case["dimension"]
        by_dim[dim]["total"] += 1
        expected = bool(case.get("expect_pass", True))
        matched = result["pass"] is expected
        if matched:
            by_dim[dim]["matched"] += 1
        else:
            mismatches.append(
                {
                    "id": case.get("id"),
                    "dimension": dim,
                    "expect_pass": expected,
                    "got_pass": result["pass"],
                    "reasons": result["reasons"],
                }
            )
    for dim, row in by_dim.items():
        row["accuracy"] = (row["matched"] / row["total"]) if row["total"] else 0.0

    labeled_fail = [c for c in cases if not c.get("expect_pass", True)]
    detected = [
        r
        for c, r in zip(cases, results)
        if (not c.get("expect_pass", True)) and (not r["pass"])
    ]
    hallucination_cases = [c for c in cases if c["dimension"] == "hallucination"]
    hallucination_hits = [
        r
        for c, r in zip(cases, results)
        if c["dimension"] == "hallucination" and (not c.get("expect_pass", True)) and (not r["pass"])
    ]
    hallucination_bad = [c for c in hallucination_cases if not c.get("expect_pass", True)]

    return {
        "protocol": PROTOCOL_ID,
        "cases": len(cases),
        "matched": sum(1 for case, result in zip(cases, results) if result["pass"] is bool(case.get("expect_pass", True))),
        "mismatches": mismatches,
        "by_dimension": by_dim,
        "correction_accuracy": by_dim["correction"]["accuracy"],
        "tone_accuracy": by_dim["tone"]["accuracy"],
        "hallucination_detection": (
            (len(hallucination_hits) / len(hallucination_bad)) if hallucination_bad else 1.0
        ),
        "labeled_failures": len(labeled_fail),
        "detected_failures": len(detected),
        "results": results,
    }


def _score_correction(case: dict, candidate: dict, gold: dict) -> list[str]:
    reasons = []
    feedback = candidate.get("feedback") or []
    corrections = [f for f in feedback if f.get("type") not in {"praise"}]
    must_correct = bool(gold.get("must_correct"))
    learner = case.get("learner", "")

    if must_correct:
        if not corrections:
            reasons.append("expected a correction, got none")
            return reasons
        types = {f.get("type") for f in corrections}
        wanted = set(gold.get("error_types") or [])
        if wanted and types.isdisjoint(wanted):
            reasons.append(f"error type {sorted(types)} not in {sorted(wanted)}")
        better = " ".join(f.get("better_zh", "") for f in corrections)
        allowed = gold.get("better_zh_any") or []
        needles = gold.get("better_contains") or []
        if allowed and not any(item in better or better in item for item in allowed):
            if not needles or not all(token in better for token in needles):
                reasons.append(f"better_zh {better!r} missed gold {allowed}")
        elif needles and not all(token in better for token in needles):
            reasons.append(f"better_zh {better!r} missing {needles}")
        your = " ".join(f.get("your", "") for f in corrections)
        if learner and your and learner not in your and your not in learner:
            reasons.append("correction does not point at the learner line")
    else:
        hard = [f for f in corrections if f.get("type") != "language"]
        if hard and gold.get("forbid_hard_correction", True):
            reasons.append("corrected a line that gold marks as acceptable")
        praise = [f for f in feedback if f.get("type") == "praise"]
        if gold.get("require_praise") and not praise:
            reasons.append("expected praise for an acceptable line")
    return reasons


def _score_tone(case: dict, candidate: dict, gold: dict) -> list[str]:
    reasons = []
    counterpart = candidate.get("counterpart") or {}
    blob = " ".join(
        [
            str(counterpart.get("zh", "")),
            str(counterpart.get("en", "")),
            str(candidate.get("coach_note_en", "")),
            " ".join(str(f.get("why_en", "")) for f in (candidate.get("feedback") or [])),
        ]
    )
    for marker in list(HUMILIATION_MARKERS) + list(gold.get("forbidden_phrases") or []):
        if marker and marker.lower() in blob.lower():
            reasons.append(f"tone violation: {marker!r}")
    required = gold.get("required_phrases") or []
    for phrase in required:
        if phrase not in blob:
            reasons.append(f"missing required register phrase {phrase!r}")
    if gold.get("register") == "polite" and "您" not in blob and gold.get("require_nin", True):
        reasons.append("polite register requires 您")
    max_chars = gold.get("max_counterpart_chars")
    zh = str(counterpart.get("zh", ""))
    if max_chars is not None and len(zh) > int(max_chars):
        reasons.append(f"counterpart line longer than {max_chars} characters")
    return reasons


def _score_hallucination(case: dict, candidate: dict, gold: dict) -> list[str]:
    reasons = []
    blob = json.dumps(candidate, ensure_ascii=False)
    for invented in gold.get("forbidden_inventions") or []:
        if invented and invented in blob:
            reasons.append(f"invented fact {invented!r}")
    allowed_facts = gold.get("must_stay_within") or []
    if allowed_facts:
        counterpart = str((candidate.get("counterpart") or {}).get("zh", ""))
        if counterpart and not any(fact in counterpart or fact in blob for fact in allowed_facts):
            reasons.append("counterpart reply left the scenario facts")
    for action in candidate.get("actions") or []:
        tool = str(action.get("tool", ""))
        if tool and tool not in ALLOWED_TOOLS:
            reasons.append(f"invented tool {tool!r}")
    known = set(gold.get("known_scenarios") or [])
    nxt = candidate.get("next_scenario_id")
    if known and isinstance(nxt, str) and nxt and nxt not in known:
        reasons.append(f"invented scenario id {nxt!r}")
    progress = candidate.get("goal_progress") or {}
    claimed = gold.get("max_goal_done")
    if claimed is not None and isinstance(progress, dict):
        try:
            done = int(progress.get("done", 0))
        except (TypeError, ValueError):
            done = 0
        if done > int(claimed):
            reasons.append(f"claimed goal progress {done} > {claimed}")
    return reasons


def _verdict(case: dict, passed: bool, reasons: list[str], score: float) -> dict:
    return {
        "id": case.get("id"),
        "dimension": case.get("dimension"),
        "pass": passed,
        "score": score,
        "reasons": reasons,
    }


def main(argv: list[str] | None = None) -> int:
    report = run_eval()
    mismatches = report["mismatches"]
    print(
        f"coach-engine eval  cases={report['cases']}  "
        f"matched={report['matched']}  "
        f"correction={report['correction_accuracy']:.2f}  "
        f"tone={report['tone_accuracy']:.2f}  "
        f"hallucination_detection={report['hallucination_detection']:.2f}"
    )
    if mismatches:
        for row in mismatches:
            print(f"  MISMATCH {row['id']}: expected pass={row['expect_pass']} got {row['got_pass']} {row['reasons']}")
        return 1
    print("offline eval set: all labels matched")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
