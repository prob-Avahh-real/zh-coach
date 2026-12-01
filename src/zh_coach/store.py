"""Disk boundary: one JSON state file + one file per session.

All writes are atomic (tmp + os.replace) so a killed process cannot leave a
half-written state file. Reads never mutate; missing files yield defaults.
"""

from __future__ import annotations

import json
import os
import threading
import time
import uuid
from pathlib import Path


class Store:
    def __init__(self, home: Path):
        self.home = Path(home)
        self.sessions_dir = self.home / "sessions"
        self.sessions_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._state_path = self.home / "state.json"

    # ---- state -------------------------------------------------------
    def state(self) -> dict:
        if not self._state_path.exists():
            return default_state()
        try:
            return {**default_state(), **json.loads(self._state_path.read_text())}
        except (json.JSONDecodeError, OSError):
            # Corrupt state must not brick the app; keep a copy for diagnosis.
            backup = self._state_path.with_suffix(f".corrupt-{int(time.time())}.json")
            try:
                self._state_path.replace(backup)
            except OSError:
                pass
            return default_state()

    def save_state(self, state: dict) -> None:
        with self._lock:
            _write_json(self._state_path, state)

    # ---- cards -------------------------------------------------------
    def upsert_card(self, card: dict) -> dict:
        state = self.state()
        existing = state["cards"].get(card["zh"])
        if existing:
            merged = {**existing, "pinyin": card["pinyin"], "en": card["en"]}
            merged["due"] = min(float(existing.get("due", 0)), float(card.get("due", 0)))
            state["cards"][card["zh"]] = merged
            self.save_state(state)
            return merged
        state["cards"][card["zh"]] = card
        self.save_state(state)
        return card

    def card_by_id(self, card_id: str) -> dict | None:
        for card in self.state()["cards"].values():
            if card.get("id") == card_id:
                return card
        return None

    def save_card(self, card: dict) -> None:
        state = self.state()
        state["cards"][card["zh"]] = card
        self.save_state(state)

    # ---- sessions ----------------------------------------------------
    def new_session_id(self) -> str:
        return time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:4]

    def save_session(self, session: dict) -> None:
        _write_json(self.sessions_dir / f"{session['id']}.json", session)

    def load_session(self, session_id: str) -> dict | None:
        path = self.sessions_dir / f"{session_id}.json"
        if not path.exists():
            return None
        try:
            return json.loads(path.read_text())
        except (json.JSONDecodeError, OSError):
            return None

    def recent_sessions(self, limit: int = 20) -> list[dict]:
        files = sorted(self.sessions_dir.glob("*.json"), reverse=True)[:limit]
        out = []
        for path in files:
            try:
                out.append(json.loads(path.read_text()))
            except (json.JSONDecodeError, OSError):
                continue
        return out


def default_state() -> dict:
    return {
        "version": 1,
        "cards": {},
        "profile": {
            "level": "hsk2",
            "sessions": 0,
            "turns": 0,
            "streak_days": 0,
            "last_session_day": None,
        },
    }


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + f".tmp{os.getpid()}")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2))
    os.replace(tmp, path)
