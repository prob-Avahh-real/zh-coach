"""Shared fixtures: a fake LLM and a real scenario library.

No network in the default suite. `test_live.py` calls the real API and is
marked `live` so it only runs when explicitly selected.
"""

from __future__ import annotations

import json

import pytest

from zh_coach.config import Settings
from zh_coach.scenario import ScenarioBook


class FakeLLM:
    """Returns queued responses; records the messages it was given."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls: list[list[dict]] = []

    def chat(self, messages, **kwargs):
        self.calls.append(messages)
        if not self.responses:
            raise AssertionError("FakeLLM ran out of queued responses")
        item = self.responses.pop(0)
        return item if isinstance(item, str) else json.dumps(item, ensure_ascii=False)


@pytest.fixture
def settings(tmp_path):
    return Settings(
        provider="fake",
        base_url="http://fake.local",
        model="fake-model",
        api_key="test-key",
        home=tmp_path,
    )


@pytest.fixture
def book():
    return ScenarioBook.load()


def teach_payload(**overrides):
    payload = {
        "briefing": {
            "setting_en": "A wet market at 7am.",
            "your_role_en": "A customer",
            "counterpart_role_en": "A vegetable vendor",
            "goal_en": "Buy two jin of tomatoes.",
        },
        "phrases": [
            {"zh": "多少钱一斤？", "pinyin": "duōshao qián yì jīn?", "en": "How much per jin?", "note_en": "Opener."},
            {"zh": "太贵了。", "pinyin": "tài guì le.", "en": "Too expensive.", "note_en": "Push back."},
            {"zh": "我要两斤。", "pinyin": "wǒ yào liǎng jīn.", "en": "I want two jin."},
            {"zh": "能扫码吗？", "pinyin": "néng sǎo mǎ ma?", "en": "Can I scan?"},
        ],
        "vocab": [
            {"zh": "斤", "pinyin": "jīn", "en": "500g"},
            {"zh": "块", "pinyin": "kuài", "en": "yuan"},
            {"zh": "便宜", "pinyin": "piányi", "en": "cheap"},
            {"zh": "贵", "pinyin": "guì", "en": "expensive"},
            {"zh": "扫码", "pinyin": "sǎo mǎ", "en": "scan code"},
        ],
        "culture_notes": ["A jin is 500g.", "Haggling is normal here."],
        "demo": [
            {"speaker": "counterpart", "zh": "要点什么？", "pinyin": "yào diǎn shénme?", "en": "What would you like?"},
            {"speaker": "you", "zh": "西红柿多少钱一斤？", "pinyin": "xīhóngshì duōshao qián yì jīn?", "en": "How much per jin?"},
        ],
        "first_line_en": "Ask how much one jin costs.",
    }
    payload.update(overrides)
    return payload


def turn_payload(**overrides):
    payload = {
        "counterpart": {"zh": "八块一斤。", "pinyin": "bā kuài yì jīn.", "en": "Eight kuai a jin."},
        "feedback": [
            {
                "type": "grammar",
                "your": "多少钱一斤",
                "better_zh": "多少钱一斤？",
                "better_pinyin": "duōshao qián yì jīn?",
                "why_en": "Add 吗 or a question intonation particle when asking politely.",
            }
        ],
        "hint": {"zh": "太贵了，便宜点。", "pinyin": "tài guì le, piányi diǎn.", "en": "Too expensive — cheaper please."},
        "goal_progress": {"done": 1, "total": 4, "note_en": "You asked the price"},
        "actions": [
            {
                "tool": "record_mistake",
                "args": {
                    "zh": "多少钱一斤？",
                    "pinyin": "duōshao qián yì jīn?",
                    "en": "How much per jin?",
                    "type": "grammar",
                    "note_en": "question form",
                },
            }
        ],
        "coach_note_en": "",
    }
    payload.update(overrides)
    return payload


def praise_payload(**overrides):
    payload = turn_payload()
    payload["feedback"] = [
        {
            "type": "praise",
            "your": "多少钱一斤？",
            "better_zh": "",
            "better_pinyin": "",
            "why_en": "Natural question form.",
        }
    ]
    payload["actions"] = []
    payload.update(overrides)
    return payload


def debrief_payload(**overrides):
    payload = {
        "summary_en": "You handled the basics. Price haggling still needs work.",
        "strengths": ["You asked the price without switching to English."],
        "mistakes": [{"type": "grammar", "count": 2, "example_en": "question form"}],
        "top_fixes": [
            {"zh": "多少钱一斤？", "pinyin": "duōshao qián yì jīn?", "en": "How much per jin?", "why_en": "Question form needs 吗 or A-not-A."}
        ],
        "practice_lines": [
            {"zh": "我要两斤。", "pinyin": "wǒ yào liǎng jīn.", "en": "I want two jin."}
        ],
        "next_scenario_id": "restaurant-order",
    }
    payload.update(overrides)
    return payload
