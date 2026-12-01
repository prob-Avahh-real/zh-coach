"""The orchestrator: lesson lifecycle, adaptive level, action execution.

This is the only place that knows the order of operations. Server and CLI are
adapters over these methods; neither re-implements policy.

Policy decisions kept here (not in prompts) because they must be deterministic:
- which level to start a scenario at (clamped to the scenario's range)
- when to demote/promote (needs >= 2 turns of evidence)
- how a judged recall score maps onto SM-2 quality
- what happens when the learner replies in English
"""

from __future__ import annotations

import time

from . import prompts, srs, tools
from .config import Settings
from .levels import LEVEL_ORDER, default_level_for, get_level, next_level
from .llm import LLM
from .parse import ParseError, cjk_ratio, clean_text, extract_json
from .scenario import ScenarioBook
from .schema import (
    SchemaError,
    normalize_debrief,
    normalize_review,
    normalize_teach,
    normalize_turn,
)
from .store import Store


class CoachError(RuntimeError):
    def __init__(self, kind: str, message: str, excerpt: str = ""):
        super().__init__(message)
        self.kind = kind
        self.excerpt = excerpt


class Coach:
    def __init__(self, book: ScenarioBook, store: Store, llm: LLM, settings: Settings):
        self.book = book
        self.store = store
        self.llm = llm
        self.settings = settings

    @classmethod
    def build(cls, settings: Settings | None = None) -> "Coach":
        settings = settings or Settings.load()
        return cls(
            book=ScenarioBook.load(),
            store=Store(settings.home),
            llm=LLM(settings),
            settings=settings,
        )

    # ---- catalog -----------------------------------------------------
    def catalog(self) -> dict:
        state = self.store.state()
        return {
            "scenarios": self.book.list(),
            "levels": _levels_public(),
            "profile": self._profile_snapshot(state),
            "due_count": len(srs.due_cards(state["cards"])),
        }

    def profile(self) -> dict:
        state = self.store.state()
        by_type: dict[str, int] = {}
        for card in state["cards"].values():
            by_type[card.get("kind", "sentence")] = by_type.get(card.get("kind", "sentence"), 0) + 1
        return {
            **self._profile_snapshot(state),
            "cards": len(state["cards"]),
            "cards_by_type": by_type,
            "due_count": len(srs.due_cards(state["cards"])),
        }

    # ---- lesson: teach ----------------------------------------------
    def teach(self, scenario_id: str, level_id: str | None = None) -> dict:
        scenario = self.book.get(scenario_id)
        state = self.store.state()
        level = _clamp_level(
            level_id or state["profile"].get("level") or default_level_for(scenario),
            scenario,
        )
        result = self._checked(
            prompts.build_teach(scenario, level),
            lambda raw: normalize_teach(raw, max_phrases=_phrase_target(level)),
            max_tokens=self.settings.max_tokens_teach,
        )

        session = {
            "id": self.store.new_session_id(),
            "scenario_id": scenario_id,
            "level": level,
            "level_history": [level],
            "created": time.time(),
            "turns": [],
            "criteria_count": len(scenario["success_criteria"]),
            "goal_done": [],
            "goal_progress": {
                "done": 0,
                "total": len(scenario["success_criteria"]),
                "note_en": "",
            },
            "finished": False,
        }
        self.store.save_session(session)
        state["profile"]["sessions"] = int(state["profile"].get("sessions", 0)) + 1
        state["profile"]["level"] = level
        state["profile"]["last_session_day"], state["profile"]["streak_days"] = _streak(
            state["profile"].get("last_session_day"), state["profile"].get("streak_days", 0)
        )
        self.store.save_state(state)

        return {
            "session_id": session["id"],
            "scenario": {
                "id": scenario["id"],
                "kind": scenario["kind"],
                "title_en": scenario["title_en"],
                "title_zh": scenario["title_zh"],
                "goal_en": scenario["goal_en"],
                "success_criteria": scenario["success_criteria"],
                "counterpart": scenario["counterpart"],
            },
            "level": get_level(level),
            "lesson": result,
            "profile": self._profile_snapshot(state),
        }

    # ---- lesson: turn ------------------------------------------------
    def turn(self, session_id: str, learner_text: str) -> dict:
        text = clean_text(learner_text or "", 400)
        if not text:
            raise CoachError("empty_input", "Say something in Chinese (or ask for a hint).")
        session = self._session(session_id)
        if session.get("finished"):
            raise CoachError("session_closed", "This lesson is finished — start debrief or a new scenario.")
        scenario = self.book.get(session["scenario_id"])
        level_row = get_level(session["level"])

        result = self._checked(
            prompts.build_turn(scenario, session, text),
            lambda raw: normalize_turn(raw, max_corrections=level_row["max_corrections"]),
            max_tokens=self.settings.max_tokens_turn,
        )

        action_results = tools.run_actions(
            result["actions"], session=session, store=self.store
        )
        # Deterministic state wins: if the model actually marked a goal, use the
        # server-side count rather than its self-reported progress.
        if any(a.get("tool") == "mark_goal" and a.get("ok") for a in action_results):
            note = (result.get("goal_progress") or {}).get("note_en", "")
            result["goal_progress"] = {**session["goal_progress"], "note_en": note}

        english_leak = cjk_ratio(text) < 0.25
        if english_leak and not any(f["type"] == "language" for f in result["feedback"]):
            result["coach_note_en"] = (
                result.get("coach_note_en")
                or "Try that again in Chinese — even one short sentence counts."
            )

        session["turns"].append(
            {
                "n": len(session["turns"]) + 1,
                "learner": text,
                "result": {
                    "counterpart": result["counterpart"],
                    "feedback": result["feedback"],
                    "hint": result["hint"],
                    "goal_progress": result["goal_progress"],
                    "coach_note_en": result["coach_note_en"],
                },
                "actions": action_results,
                "level": session["level"],
                "at": time.time(),
            }
        )
        if result.get("goal_progress"):
            session["goal_progress"] = result["goal_progress"]

        level_note = ""
        if len(session["turns"]) >= 2:
            rate = _recent_error_rate(session, window=3)
            adapted = next_level(session["level"], rate)
            if adapted != session["level"]:
                direction = "easier" if LEVEL_ORDER.index(adapted) < LEVEL_ORDER.index(session["level"]) else "harder"
                session["level"] = adapted
                session["level_history"].append(adapted)
                level_note = f"Adjusting to {get_level(adapted)['label']} — that felt {direction}."

        self.store.save_session(session)
        state = self.store.state()
        state["profile"]["turns"] = int(state["profile"].get("turns", 0)) + 1
        state["profile"]["level"] = session["level"]
        self.store.save_state(state)

        return {
            **result,
            "turn": len(session["turns"]),
            "level": get_level(session["level"]),
            "level_note_en": level_note,
            "actions": action_results,
            "session_id": session_id,
        }

    # ---- lesson: debrief ---------------------------------------------
    def debrief(self, session_id: str) -> dict:
        session = self._session(session_id)
        scenario = self.book.get(session["scenario_id"])
        if not session.get("turns") and session.get("finished"):
            raise CoachError("empty_session", "Nothing to debrief — no turns were played.")

        result = self._checked(
            prompts.build_debrief(scenario, session),
            lambda raw: normalize_debrief(raw, known_scenarios=set(self.book.ids())),
            max_tokens=self.settings.max_tokens_teach,
        )
        if not result.get("next_scenario_id"):
            result["next_scenario_id"] = self._suggest_next(scenario)
        session["finished"] = True
        session["debrief"] = result
        self.store.save_session(session)
        return {
            "session_id": session_id,
            "scenario_id": scenario["id"],
            "turns": len(session["turns"]),
            "debrief": result,
        }

    # ---- review ------------------------------------------------------
    def review_next(self, level_id: str | None = None) -> dict:
        state = self.store.state()
        cards = state["cards"]
        due = srs.due_cards(cards)
        if not due:
            return {
                "card": None,
                "due_count": 0,
                "total_cards": len(cards),
                "message_en": "No cards due. Play a scenario — mistakes become review cards.",
            }
        card = due[0]
        level = level_id or state["profile"].get("level", "hsk2")
        return {
            "card": {
                "card_id": card["id"],
                "prompt_en": card["en"],
                "char_count": len(card["zh"]),
                "first_char": card["zh"][:1],
                "kind": card.get("kind", "sentence"),
            },
            "due_count": len(due),
            "total_cards": len(cards),
            "level": get_level(level)["label"],
        }

    def review_answer(self, card_id: str, answer: str) -> dict:
        text = clean_text(answer or "", 300)
        if not text:
            raise CoachError("empty_input", "Write or say the Chinese sentence first.")
        card = self.store.card_by_id(card_id)
        if not card:
            raise CoachError("unknown_card", f"no card with id {card_id!r}")
        state = self.store.state()
        level = state["profile"].get("level", "hsk2")

        judged = self._checked(
            prompts.build_review_judge(card, level, text),
            normalize_review,
            max_tokens=500,
        )
        quality = _quality_from_judgement(judged)
        updated = srs.grade(card, quality)
        self.store.save_card(updated)
        days = max(0.0, (float(updated["due"]) - time.time()) / 86400)
        return {
            **judged,
            "your_answer": text,
            "expected": {"zh": card["zh"], "pinyin": card["pinyin"], "en": card["en"]},
            "quality": quality,
            "due_in_days": round(days, 2),
            "stats": {"reps": updated["reps"], "lapses": updated["lapses"], "ease": updated["ease"]},
        }

    # ---- internals ---------------------------------------------------
    def _checked(self, messages: list[dict], normalize, *, max_tokens: int) -> dict:
        """Call the model, parse, validate. One repair attempt, then fail loudly."""
        text = self.llm.chat(messages, max_tokens=max_tokens)
        last_error = ""
        for attempt in range(2):
            try:
                return normalize(extract_json(text))
            except (ParseError, SchemaError) as exc:
                last_error = str(exc)
                if attempt == 0:
                    text = self.llm.chat(
                        prompts.build_repair(messages, text, last_error),
                        max_tokens=max_tokens,
                        temperature=0.2,
                    )
                    continue
            except (KeyError, TypeError, ValueError) as exc:
                last_error = f"{type(exc).__name__}: {exc}"
                if attempt == 0:
                    text = self.llm.chat(
                        prompts.build_repair(messages, text, last_error),
                        max_tokens=max_tokens,
                        temperature=0.2,
                    )
                    continue
        raise CoachError(
            "model_output",
            f"model output did not match the required shape: {last_error}",
            excerpt=text[:300],
        )

    def _session(self, session_id: str) -> dict:
        session = self.store.load_session(session_id)
        if not session:
            raise CoachError("unknown_session", f"no session {session_id!r}")
        return session

    def _suggest_next(self, scenario: dict) -> str | None:
        """Pick the next scenario deterministically when the model declines to.

        Prefer the same kind, then the least-played scenario closest in level.
        """
        played: dict[str, int] = {}
        for past in self.store.recent_sessions(30):
            played[past.get("scenario_id", "")] = played.get(past.get("scenario_id", ""), 0) + 1

        candidates = [
            s
            for s in self.book.list(scenario["kind"])
            if s["id"] != scenario["id"]
        ]
        if not candidates:
            return None
        current = level_index(scenario.get("level_max", "hsk2"))
        candidates.sort(
            key=lambda s: (
                played.get(s["id"], 0),
                abs(level_index(s["level_min"]) - current),
            )
        )
        return candidates[0]["id"]

    @staticmethod
    def _profile_snapshot(state: dict) -> dict:
        profile = state["profile"]
        level = get_level(profile.get("level", "hsk2"))
        return {
            "level": level["id"],
            "level_label": level["label"],
            "sessions": profile.get("sessions", 0),
            "turns": profile.get("turns", 0),
            "streak_days": profile.get("streak_days", 0),
            "cards": len(state["cards"]),
            "due_count": len(srs.due_cards(state["cards"])),
        }


def _levels_public() -> list[dict]:
    from .levels import public_catalog

    return public_catalog()


def level_index(level_id: str) -> int:
    return LEVEL_ORDER.index(level_id) if level_id in LEVEL_ORDER else 1


def _phrase_target(level_id: str) -> int:
    return {"hsk1": 4, "hsk2": 5}.get(level_id, 6)


def _clamp_level(level_id: str, scenario: dict) -> str:
    if level_id not in LEVEL_ORDER:
        level_id = default_level_for(scenario)
    low = LEVEL_ORDER.index(scenario.get("level_min", "hsk1"))
    high = LEVEL_ORDER.index(scenario.get("level_max", "hsk5"))
    idx = LEVEL_ORDER.index(level_id)
    return LEVEL_ORDER[min(max(idx, low), high)]


def _recent_error_rate(session: dict, window: int = 3) -> float:
    turns = session.get("turns", [])[-window:]
    if not turns:
        return 0.0
    errored = 0
    for turn in turns:
        feedback = (turn.get("result") or {}).get("feedback") or []
        if any(f.get("type") not in {"praise", "language"} for f in feedback):
            errored += 1
    return errored / len(turns)


def _quality_from_judgement(judged: dict) -> int:
    score = float(judged.get("score", 0))
    if judged.get("pass"):
        if score >= 0.95:
            return 5
        if score >= 0.85:
            return 4
        return 3
    return 1 if score >= 0.4 else 0


def _streak(last_day: str | None, streak: int) -> tuple[str, int]:
    today = time.strftime("%Y-%m-%d")
    if last_day == today:
        return today, streak
    yesterday = time.strftime("%Y-%m-%d", time.localtime(time.time() - 86400))
    if last_day == yesterday:
        return today, streak + 1
    return today, 1
