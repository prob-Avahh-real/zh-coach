"""CoachEngine: scene briefing → role-play → line correction → SRS review.

This is the only place that knows the order of operations. Product adapters
inject catalog, prompts, level policy, schema, store, and LLM. They must not
copy the phase machine.

Policy decisions kept here (not in prompts) because they must be deterministic:
- which level to start a scenario at (clamped to the scenario's range)
- when to demote/promote (needs >= 2 turns of evidence)
- how a judged recall score maps onto SM-2 quality
- legal phase transitions
"""

from __future__ import annotations

import time
from typing import Any, Callable, Protocol

from . import srs, tools
from .errors import CoachError
from .parse import ParseError, clean_text, extract_json
from .protocol import PROTOCOL_ID, ProtocolError, assert_transition
from .schema import SchemaError


class Catalog(Protocol):
    def get(self, scenario_id: str) -> dict: ...
    def list(self, kind: str | None = None) -> list[dict]: ...
    def ids(self) -> list[str]: ...


class PromptPack(Protocol):
    def build_teach(self, scenario: dict, level_id: str) -> list[dict]: ...
    def build_turn(self, scenario: dict, session: dict, learner_text: str) -> list[dict]: ...
    def build_debrief(self, scenario: dict, session: dict) -> list[dict]: ...
    def build_review_judge(self, card: dict, level_id: str, answer: str) -> list[dict]: ...
    def build_repair(self, messages: list[dict], bad_output: str, error: str) -> list[dict]: ...


class LevelPolicy(Protocol):
    order: list[str]

    def get(self, name: str) -> dict: ...
    def default_for(self, scenario: dict) -> str: ...
    def next(self, current: str, recent_error_rate: float) -> str: ...
    def public_catalog(self) -> list[dict]: ...
    def phrase_target(self, level_id: str) -> int: ...
    def max_corrections(self, level_id: str) -> int: ...


class SchemaPack(Protocol):
    def normalize_teach(self, raw: dict, *, max_phrases: int = 6) -> dict: ...
    def normalize_turn(self, raw: dict, *, max_corrections: int = 2) -> dict: ...
    def normalize_debrief(self, raw: dict, *, known_scenarios: set[str] | None = None) -> dict: ...
    def normalize_review(self, raw: dict) -> dict: ...


OffLanguageCheck = Callable[[str], str | None]


class CoachEngine:
    def __init__(
        self,
        *,
        catalog: Catalog,
        store: Any,
        llm: Any,
        settings: Any,
        prompts: PromptPack,
        levels: LevelPolicy,
        schema: SchemaPack,
        speech: Any | None = None,
        off_language: OffLanguageCheck | None = None,
    ):
        self.catalog_src = catalog
        self.book = catalog  # zh-coach adapters historically used `.book`
        self.store = store
        self.llm = llm
        self.settings = settings
        self.prompts = prompts
        self.levels = levels
        self.schema = schema
        self.speech = speech
        self.off_language = off_language

    # ---- catalog -----------------------------------------------------
    def catalog(self) -> dict:
        state = self.store.state()
        return {
            "protocol": PROTOCOL_ID,
            "scenarios": self.catalog_src.list(),
            "levels": self.levels.public_catalog(),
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

    # ---- lesson: teach / briefing -----------------------------------
    def teach(self, scenario_id: str, level_id: str | None = None) -> dict:
        scenario = self.catalog_src.get(scenario_id)
        state = self.store.state()
        level = self._clamp_level(
            level_id or state["profile"].get("level") or self.levels.default_for(scenario),
            scenario,
        )
        result = self._checked(
            self.prompts.build_teach(scenario, level),
            lambda raw: self.schema.normalize_teach(
                raw, max_phrases=self.levels.phrase_target(level)
            ),
            max_tokens=self.settings.max_tokens_teach,
        )

        session = {
            "id": self.store.new_session_id(),
            "protocol": PROTOCOL_ID,
            "phase": "briefing",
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
            "protocol": PROTOCOL_ID,
            "session_id": session["id"],
            "phase": "briefing",
            "scenario": {
                "id": scenario["id"],
                "kind": scenario["kind"],
                "title_en": scenario["title_en"],
                "title_zh": scenario["title_zh"],
                "goal_en": scenario["goal_en"],
                "success_criteria": scenario["success_criteria"],
                "counterpart": scenario["counterpart"],
            },
            "level": self.levels.get(level),
            "lesson": result,
            "profile": self._profile_snapshot(state),
        }

    # ---- lesson: turn / role-play + correction -----------------------
    def turn(self, session_id: str, learner_text: str) -> dict:
        text = clean_text(learner_text or "", 400)
        if not text:
            raise CoachError("empty_input", "Say something in the target language (or ask for a hint).")
        session = self._session(session_id)
        if session.get("finished"):
            raise CoachError("session_closed", "This lesson is finished — start debrief or a new scenario.")
        self._advance(session, "roleplay")
        scenario = self.catalog_src.get(session["scenario_id"])
        level_row = self.levels.get(session["level"])

        result = self._checked(
            self.prompts.build_turn(scenario, session, text),
            lambda raw: self.schema.normalize_turn(
                raw, max_corrections=self.levels.max_corrections(session["level"])
            ),
            max_tokens=self.settings.max_tokens_turn,
        )

        action_results = tools.run_actions(
            result["actions"], session=session, store=self.store
        )
        if any(a.get("tool") == "mark_goal" and a.get("ok") for a in action_results):
            note = (result.get("goal_progress") or {}).get("note_en", "")
            result["goal_progress"] = {**session["goal_progress"], "note_en": note}

        if self.off_language:
            note = self.off_language(text)
            if note and not any(f["type"] == "language" for f in result["feedback"]):
                result["coach_note_en"] = result.get("coach_note_en") or note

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
            adapted = self.levels.next(session["level"], rate)
            if adapted != session["level"]:
                direction = (
                    "easier"
                    if self.levels.order.index(adapted) < self.levels.order.index(session["level"])
                    else "harder"
                )
                session["level"] = adapted
                session["level_history"].append(adapted)
                level_note = f"Adjusting to {self.levels.get(adapted)['label']} — that felt {direction}."

        session["phase"] = "roleplay"
        self.store.save_session(session)
        state = self.store.state()
        state["profile"]["turns"] = int(state["profile"].get("turns", 0)) + 1
        state["profile"]["level"] = session["level"]
        self.store.save_state(state)

        return {
            **result,
            "turn": len(session["turns"]),
            "phase": "roleplay",
            "level": self.levels.get(session["level"]),
            "level_note_en": level_note,
            "actions": action_results,
            "session_id": session_id,
        }

    # ---- lesson: debrief ---------------------------------------------
    def debrief(self, session_id: str) -> dict:
        session = self._session(session_id)
        scenario = self.catalog_src.get(session["scenario_id"])
        if not session.get("turns") and session.get("finished"):
            raise CoachError("empty_session", "Nothing to debrief — no turns were played.")
        self._advance(session, "debrief")

        result = self._checked(
            self.prompts.build_debrief(scenario, session),
            lambda raw: self.schema.normalize_debrief(
                raw, known_scenarios=set(self.catalog_src.ids())
            ),
            max_tokens=self.settings.max_tokens_teach,
        )
        if not result.get("next_scenario_id"):
            result["next_scenario_id"] = self._suggest_next(scenario)
        session["finished"] = True
        session["phase"] = "debrief"
        session["debrief"] = result
        self.store.save_session(session)
        return {
            "protocol": PROTOCOL_ID,
            "session_id": session_id,
            "phase": "debrief",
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
                "protocol": PROTOCOL_ID,
                "phase": "review",
                "card": None,
                "due_count": 0,
                "total_cards": len(cards),
                "message_en": "No cards due. Play a scenario — mistakes become review cards.",
            }
        card = due[0]
        level = level_id or state["profile"].get("level") or self.levels.order[0]
        target = card.get("zh") or card.get("target") or ""
        return {
            "protocol": PROTOCOL_ID,
            "phase": "review",
            "card": {
                "card_id": card["id"],
                "prompt_en": card.get("en") or card.get("gloss") or "",
                "char_count": len(target),
                "first_char": target[:1],
                "kind": card.get("kind", "sentence"),
            },
            "due_count": len(due),
            "total_cards": len(cards),
            "level": self.levels.get(level)["label"],
        }

    def review_answer(self, card_id: str, answer: str) -> dict:
        text = clean_text(answer or "", 300)
        if not text:
            raise CoachError("empty_input", "Write or say the target-language sentence first.")
        card = self.store.card_by_id(card_id)
        if not card:
            raise CoachError("unknown_card", f"no card with id {card_id!r}")
        state = self.store.state()
        level = state["profile"].get("level") or self.levels.order[min(1, len(self.levels.order) - 1)]

        judged = self._checked(
            self.prompts.build_review_judge(card, level, text),
            self.schema.normalize_review,
            max_tokens=500,
        )
        quality = _quality_from_judgement(judged)
        updated = srs.grade(card, quality)
        self.store.save_card(updated)
        days = max(0.0, (float(updated["due"]) - time.time()) / 86400)
        expected_zh = card.get("zh") or card.get("target") or ""
        expected_pinyin = card.get("pinyin") or card.get("reading") or ""
        expected_en = card.get("en") or card.get("gloss") or ""
        return {
            **judged,
            "phase": "review",
            "your_answer": text,
            "expected": {"zh": expected_zh, "pinyin": expected_pinyin, "en": expected_en},
            "quality": quality,
            "due_in_days": round(days, 2),
            "stats": {"reps": updated["reps"], "lapses": updated["lapses"], "ease": updated["ease"]},
        }

    def speak(self, text: str, **kwargs) -> Any:
        """Send a line through the speech plugin. Default plugin refuses."""
        if self.speech is None:
            raise CoachError("speech_unavailable", "no speech plugin is configured")
        return self.speech.synthesize(text, **kwargs)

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
                        self.prompts.build_repair(messages, text, last_error),
                        max_tokens=max_tokens,
                        temperature=0.2,
                    )
                    continue
            except (KeyError, TypeError, ValueError) as exc:
                last_error = f"{type(exc).__name__}: {exc}"
                if attempt == 0:
                    text = self.llm.chat(
                        self.prompts.build_repair(messages, text, last_error),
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
        if "phase" not in session:
            session["phase"] = "debrief" if session.get("finished") else (
                "roleplay" if session.get("turns") else "briefing"
            )
        return session

    def _advance(self, session: dict, nxt: str) -> None:
        current = session.get("phase") or "briefing"
        try:
            assert_transition(current, nxt)
        except ProtocolError as exc:
            raise CoachError("illegal_phase", str(exc)) from exc

    def _suggest_next(self, scenario: dict) -> str | None:
        played: dict[str, int] = {}
        for past in self.store.recent_sessions(30):
            played[past.get("scenario_id", "")] = played.get(past.get("scenario_id", ""), 0) + 1

        candidates = [
            s
            for s in self.catalog_src.list(scenario["kind"])
            if s["id"] != scenario["id"]
        ]
        if not candidates:
            return None
        current = self._level_index(scenario.get("level_max", self.levels.order[0]))
        candidates.sort(
            key=lambda s: (
                played.get(s["id"], 0),
                abs(self._level_index(s["level_min"]) - current),
            )
        )
        return candidates[0]["id"]

    def _clamp_level(self, level_id: str, scenario: dict) -> str:
        order = self.levels.order
        if level_id not in order:
            level_id = self.levels.default_for(scenario)
        low = order.index(scenario.get("level_min", order[0]))
        high = order.index(scenario.get("level_max", order[-1]))
        idx = order.index(level_id)
        return order[min(max(idx, low), high)]

    def _level_index(self, level_id: str) -> int:
        order = self.levels.order
        return order.index(level_id) if level_id in order else min(1, len(order) - 1)

    def _profile_snapshot(self, state: dict) -> dict:
        profile = state["profile"]
        fallback = self.levels.order[min(1, len(self.levels.order) - 1)]
        level = self.levels.get(profile.get("level", fallback))
        return {
            "level": level["id"],
            "level_label": level["label"],
            "sessions": profile.get("sessions", 0),
            "turns": profile.get("turns", 0),
            "streak_days": profile.get("streak_days", 0),
            "cards": len(state["cards"]),
            "due_count": len(srs.due_cards(state["cards"])),
        }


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
