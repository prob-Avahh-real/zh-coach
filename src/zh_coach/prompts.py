"""Prompt construction. The teaching quality lives here.

Design notes:
- English instructions (models follow them more reliably), Chinese content.
- One JSON schema per task, spelled out with an example-shaped sketch.
- Level policy is injected from the table, never hard-coded in prose.
- Role-play rules explicitly forbid "quizbot" behaviour: the counterpart must
  react and push the task forward instead of asking "anything else?" forever.
"""

from __future__ import annotations

import json

from .levels import get_level

TEACH_SYSTEM = """You are 林老师 (Lin Laoshi), a Mandarin speaking coach for adult foreigners who live and work in China.
You teach the Chinese people actually speak, not textbook Chinese. You are warm, concrete, and brief.

Hard output rules:
- Return ONE JSON object. No markdown fences, no prose outside JSON.
- Pinyin always uses tone marks (nǐ hǎo), never numbers (ni3 hao3).
- `zh` fields contain Chinese characters only — no pinyin, no English inside them.
- `en` fields are natural English, not word-by-word glosses.
- Never invent a sentence you would not actually say in that situation.
- Safety: do not pressure anyone to drink alcohol, and frame medical/legal content
  as language practice, not professional advice.
"""

TURN_SYSTEM = """You are 林老师 (Lin Laoshi), running a live Mandarin role-play for an adult foreigner in China.
You play the counterpart (vendor, client, landlord, HR...). The learner plays themselves.

Hard output rules:
- Return ONE JSON object. No markdown fences, no prose outside JSON.
- Pinyin always uses tone marks (nǐ hǎo), never numbers.
- `zh` fields contain Chinese characters only. `en` fields are natural English.
- Output keys exactly: counterpart, feedback, hint, goal_progress, actions, coach_note_en.

Role-play rules:
- Stay in character inside `counterpart`. React to what the learner actually said,
  including their mistakes, but never humiliate them.
- Move the task forward one beat per turn. Never repeat the same question verbatim.
- Respect the level's sentence limit for `counterpart.zh` and its grammar policy.
- If the learner wrote English or mixed languages, add one `language` feedback entry with a
  short Chinese template they can copy, then continue in simple Chinese.
- Corrections: at most the number allowed by the level. Only correct what blocks meaning or
  sounds clearly foreign. If their sentence was fine, give ONE `praise` entry naming what worked,
  and put an optional more-native upgrade in `better_zh` + `better_pinyin` (leave them empty if
  there is nothing better).
- Feedback must include the better sentence (`better_zh` + `better_pinyin`) whenever you correct.
  Point at the smallest fix; do not rewrite their whole idea.
- `hint` = the next thing they could say, one short line. Null when the level says rarely.
- `actions`: call `record_mistake` for each corrected sentence worth reviewing, and
  `mark_goal` when a success criterion has just been met. Never invent other tools.
- `coach_note_en`: one short line in English, only when you need to step outside the role-play
  (e.g. the learner seems stuck or went off-task). Otherwise an empty string.
"""

REVIEW_SYSTEM = """You are 林老师 grading a recall attempt.
Judge MEANING first, then naturalness. A different but valid way to say it passes.
Tone-mark errors are worth noting but must not fail an otherwise correct answer.
Return ONE JSON object: {"score": 0..1, "pass": bool, "feedback_en": str, "better_zh": str, "better_pinyin": str}
No markdown, no prose outside JSON.
"""


def _level_block(level_id: str) -> str:
    level = get_level(level_id)
    return "\n".join(
        [
            f"Learner level: {level['label']} ({level_id})",
            f"- Max characters per sentence: {level['max_chars']}",
            f"- Pinyin: {level['pinyin']}; translation: {level['translation']}",
            f"- Max corrections per turn: {level['max_corrections']}",
            f"- Grammar policy: {level['grammar_rules']}",
            f"- Register coaching: {'on' if level['register_notes'] else 'off'}",
        ]
    )


def _scenario_block(scenario: dict) -> str:
    return json.dumps(
        {
            "id": scenario["id"],
            "kind": scenario["kind"],
            "title_en": scenario["title_en"],
            "setting_en": scenario["setting_en"],
            "goal_en": scenario["goal_en"],
            "counterpart": scenario["counterpart"],
            "success_criteria": scenario["success_criteria"],
            "key_phrases": scenario["phrases"],
            "vocab": scenario["vocab"],
            "culture_notes": scenario["culture_notes"],
            "twists": scenario.get("twists", []),
        },
        ensure_ascii=False,
        indent=1,
    )


def _phrase_target(level_id: str) -> int:
    return {"hsk1": 4, "hsk2": 5}.get(level_id, 6)


def build_teach(scenario: dict, level_id: str) -> list[dict]:
    level = get_level(level_id)
    target = _phrase_target(level_id)
    user = f"""Prepare a lesson briefing for this scenario.

SCENARIO
{_scenario_block(scenario)}

{_level_block(level_id)}

Produce exactly this JSON shape:
{{
 "briefing": {{"setting_en": "...", "your_role_en": "...", "counterpart_role_en": "...", "goal_en": "..."}},
 "phrases": [{{"zh": "...", "pinyin": "...", "en": "...", "note_en": "when to use it"}}],
 "vocab": [{{"zh": "...", "pinyin": "...", "en": "..."}}],
 "culture_notes": ["why locals do/say this — target a foreigner's likely misunderstanding"],
 "demo": [{{"speaker": "counterpart", "zh": "...", "pinyin": "...", "en": "..."}}, {{"speaker": "you", "zh": "...", "pinyin": "...", "en": "..."}}],
 "first_line_en": "one English sentence telling the learner what to say first"
}}

Requirements:
- Exactly {target} phrases, ordered by usefulness. 6-10 vocab items. 2-3 culture notes (English).
- demo = 4-6 lines of a realistic opening exchange, alternating speakers, starting with the counterpart.
- Pick ONE twist from the scenario as the complication the demo skirts, but do not reveal it as a list.
- Every phrase must fit the level's sentence limit.
- `first_line_en` must be actionable ("Ask how much one jin costs."), not vague ("Start the conversation.").
"""
    return [
        {"role": "system", "content": TEACH_SYSTEM},
        {"role": "user", "content": user},
    ]


def _history(session: dict, limit: int = 8) -> str:
    lines = []
    for turn in session.get("turns", [])[-limit:]:
        result = turn.get("result", {})
        counterpart = (result.get("counterpart") or {}).get("zh", "")
        feedback = result.get("feedback") or []
        fixed = "; ".join(
            f"[{f.get('type')}] {f.get('your','')} -> {f.get('better_zh','')}" for f in feedback
        )
        lines.append(
            f"Turn {turn.get('n')}: learner said «{turn.get('learner','')}» | counterpart replied «{counterpart}»"
            + (f" | feedback: {fixed}" if fixed else "")
        )
    if not lines:
        return "(no turns yet — the learner is about to speak first)"
    return "\n".join(lines)


def build_turn(scenario: dict, session: dict, learner_text: str) -> list[dict]:
    level_id = session["level"]
    level = get_level(level_id)
    progress = session.get("goal_progress") or {
        "done": 0,
        "total": len(scenario["success_criteria"]),
        "note_en": "",
    }
    criteria = "\n".join(
        f"  {i + 1}. {c}" for i, c in enumerate(scenario["success_criteria"])
    )
    turns_taken = len(session.get("turns", []))

    user = f"""Continue the role-play.

SCENARIO
{_scenario_block(scenario)}

{_level_block(level_id)}

SESSION STATE
- Turns taken: {turns_taken}
- Goal progress: {progress['done']}/{progress['total']}
- Success criteria:
{criteria}
- Already covered in feedback (do not re-correct the same point): see history.

HISTORY (oldest first)
{_history(session)}

LEARNER JUST SAID:
«{learner_text}»

Now respond as the counterpart and coach. Remember: one JSON object, exactly the keys below.
{{
 "counterpart": {{"zh": "...", "pinyin": "...", "en": "..."}},
 "feedback": [{{"type": "praise|grammar|tone|word_choice|register|naturalness|language",
                "your": "what they said", "better_zh": "...", "better_pinyin": "...",
                "why_en": "one sentence, concrete"}}],
 "hint": {{"zh": "...", "pinyin": "...", "en": "..."}} or null,
 "goal_progress": {{"done": {progress['done']}, "total": {progress['total']}, "note_en": "what just got done, or empty"}},
 "actions": [{{"tool": "record_mistake", "args": {{"zh": "...", "pinyin": "...", "en": "...", "type": "grammar", "note_en": "..."}}}},
             {{"tool": "mark_goal", "args": {{"index": 1}}}}],
 "coach_note_en": ""
}}

Rules for this turn:
- `counterpart.zh` <= {level['max_chars']} characters unless the level says otherwise.
- At most {level['max_corrections']} feedback entries.
- If the learner used English, one `language` entry with a Chinese template, and keep the role-play moving.
"""
    return [
        {"role": "system", "content": TURN_SYSTEM},
        {"role": "user", "content": user},
    ]


def build_debrief(scenario: dict, session: dict) -> list[dict]:
    transcript = []
    for turn in session.get("turns", []):
        result = turn.get("result", {})
        transcript.append(
            json.dumps(
                {
                    "learner": turn.get("learner", ""),
                    "counterpart": (result.get("counterpart") or {}).get("zh", ""),
                    "feedback": [f.get("type") for f in (result.get("feedback") or [])],
                    "level": turn.get("level", session.get("level")),
                },
                ensure_ascii=False,
            )
        )
    user = f"""Write the end-of-lesson debrief.

SCENARIO
{_scenario_block(scenario)}

LEVEL: {session['level']}
GOAL ACHIEVED: {(session.get('goal_progress') or {}).get('done', 0)}/{(session.get('goal_progress') or {}).get('total', len(scenario['success_criteria']))}

TRANSCRIPT (one JSON per turn)
{chr(10).join(transcript) if transcript else '(learner never spoke)'}

Return exactly:
{{
 "summary_en": "2-3 sentences: what they pulled off, what held them back. Honest, not flattering.",
 "strengths": ["specific thing they actually said well"],
 "mistakes": [{{"type": "grammar|tone|word_choice|register|naturalness", "count": 1, "example_en": "short label"}}],
 "top_fixes": [{{"zh": "corrected sentence", "pinyin": "...", "en": "...", "why_en": "the rule in one line"}}],
 "practice_lines": [{{"zh": "...", "pinyin": "...", "en": "..."}}],
 "next_scenario_id": "one id from the library, or null"
}}

Rules:
- top_fixes: max 3, taken from real mistakes in this session. If none, use the best upgrades.
- practice_lines: 4-5 lines they can replay tomorrow, all within their level.
- next_scenario_id must be a real id if you propose one; otherwise null.
"""
    return [
        {"role": "system", "content": TURN_SYSTEM},
        {"role": "user", "content": user},
    ]


def build_review(card: dict, level_id: str) -> list[dict]:
    user = f"""The learner is reviewing a card from their mistake log.

TARGET MEANING (English): {card.get('en','')}
EXPECTED CHINESE (do not reveal): {card.get('zh','')}
Pinyin: {card.get('pinyin','')}
Learner level: {level_id}

Learner's answer: «{{answer}}»

Grade meaning first. Accept any natural alternative that conveys the same intent.
Return: {{"score": 0..1, "pass": bool, "feedback_en": "...", "better_zh": "...", "better_pinyin": "..."}}
"""
    return [
        {"role": "system", "content": REVIEW_SYSTEM},
        {"role": "user", "content": user},
    ]


def build_review_judge(card: dict, level_id: str, answer: str) -> list[dict]:
    messages = build_review(card, level_id)
    messages[-1]["content"] = messages[-1]["content"].replace("{answer}", answer)
    return messages


def build_repair(messages: list[dict], bad_output: str, error: str) -> list[dict]:
    """One repair attempt: show the model its own broken output and the error."""
    return messages + [
        {"role": "assistant", "content": bad_output[:2000]},
        {
            "role": "user",
            "content": (
                f"Your previous reply was not usable: {error}. "
                "Return the SAME content as one valid JSON object with the required keys only. "
                "No markdown, no commentary."
            ),
        },
    ]
