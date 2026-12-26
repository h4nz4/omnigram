"""Who doesn't want messages: `<data>/optout.json`, one list for all accounts. No broadcast or funnel writes to anyone on it.

People get on it by answering with nothing but a stop word, or by hand. The desktop's list is the master: a server gets
it whole with the settings and reports whoever it adds (remote.py).
"""
from __future__ import annotations

import json
import re
import threading
from collections.abc import Iterable
from pathlib import Path

from omnigram import limits
from omnigram.i18n import tr
from omnigram.settings import read_text, write_private

STOP_WORDS = frozenset({"stop", "unsubscribe", "стоп", "отписаться", "отпишись"})


def is_stop(text: str) -> bool:
    """Nothing but stop words: "Stop." is, "I'll stop by tomorrow" isn't."""
    words = re.findall(r"\w+", text.casefold())
    return bool(words) and STOP_WORDS.issuperset(words)


class OptOut:
    """Each person: {"id", "username", "at", "by": "reply" | "hand"}; either of id and username may be missing (0, "").
    A list that can't be read raises instead of counting as empty: then nothing is sent."""

    def __init__(self, path: Path | None = None, on_add=lambda person: None):
        self.path, self.on_add = path, on_add
        self._lock = threading.RLock()  # jobs run on the Telethon loop, the window on the GUI thread
        self._people: list[dict] | None = None

    def people(self) -> list[dict]:
        with self._lock:
            if self._people is None:
                try:
                    saved = json.loads(read_text(self.path)) if self.path and self.path.exists() else []
                    self._people = [_person(p) for p in saved]
                except (ValueError, TypeError, AttributeError) as e:
                    raise ValueError(tr("the opt-out list {} is damaged, so nothing is sent: {}", self.path, e)) from e
            return list(self._people)

    def _save(self, people: list[dict]):
        if self.path:
            write_private(self.path, json.dumps(people, ensure_ascii=False, indent=1))
        self._people = people

    def find(self, user_id: int, username: str = "") -> dict | None:
        username = (username or "").lower()
        return next((p for p in self.people()
                     if user_id and p["id"] == user_id or username and p["username"].lower() == username), None)

    def add(self, user_id: int, username: str = "", by: str = "reply") -> bool:
        """True when the list changed; on_add(person) is told."""
        person = _person({"id": user_id, "username": username, "at": limits.clock(), "by": by})
        if not self.merge([person]):
            return False
        self.on_add(person)
        return True

    def merge(self, people: Iterable[dict]) -> bool:
        """Add whoever is missing; an entry made from a username learns its id, which survives a new username."""
        with self._lock:
            merged, changed = [dict(p) for p in self.people()], False
            for person in map(_person, people):
                if (known := self.find(person["id"], person["username"])) is None:
                    merged.append(person)
                elif person["id"] and not known["id"]:
                    merged[self._people.index(known)]["id"] = person["id"]
                else:
                    continue
                changed = True
            if changed:
                self._save(merged)
            return changed

    def remove(self, people: list[dict]):
        with self._lock:
            self._save([p for p in self.people() if p not in people])

    def replace(self, people: Iterable[dict]):
        """A server takes the desktop's list."""
        with self._lock:
            self._save([_person(p) for p in people])


def _person(p: dict) -> dict:
    return {"id": int(p.get("id") or 0), "username": str(p.get("username") or ""), "at": float(p.get("at") or 0),
            "by": str(p.get("by") or "hand")}
