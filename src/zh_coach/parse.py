"""Turn model text into JSON without pretending success.

Strategy (cheapest first, each step only runs if the previous failed):
1. ``json.loads`` the whole string
2. strip a ```json fence
3. balanced-brace scan for the first complete object
4. drop trailing commas

Every failure raises ``ParseError`` carrying a short excerpt — callers either
retry once with the excerpt fed back to the model, or surface the error.
"""

from __future__ import annotations

import json
import re

_FENCE = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.S)
_TRAILING_COMMA = re.compile(r",\s*([}\]])")
_CJK = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")


class ParseError(ValueError):
    def __init__(self, message: str, excerpt: str = ""):
        super().__init__(message)
        self.excerpt = excerpt


def extract_json(text: str) -> dict:
    if not isinstance(text, str) or not text.strip():
        raise ParseError("model returned an empty string")

    candidates: list[str] = [text]

    fenced = _FENCE.match(text)
    if fenced:
        candidates.append(fenced.group(1))

    brace = _first_object(text)
    if brace:
        candidates.append(brace)

    for candidate in list(candidates):
        candidates.append(_TRAILING_COMMA.sub(r"\1", candidate))

    for candidate in candidates:
        try:
            value = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            return value

    raise ParseError("no JSON object found in model output", text[:300])


def _first_object(text: str) -> str | None:
    """Return the first balanced {...} run, ignoring braces inside strings."""
    start = text.find("{")
    if start < 0:
        return None
    depth = 0
    in_string = False
    escaped = False
    for index in range(start, len(text)):
        char = text[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return text[start : index + 1]
    return None


def cjk_ratio(text: str) -> float:
    """Share of non-space characters that are Chinese. 0.0 for pure English."""
    dense = [c for c in text if not c.isspace()]
    if not dense:
        return 0.0
    return len(_CJK.findall(text)) / len(dense)


def clean_text(text: str, limit: int = 200) -> str:
    return re.sub(r"\s+", " ", (text or "").strip())[:limit]
