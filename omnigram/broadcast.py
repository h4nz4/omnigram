"""Broadcast recipients: who to send to, and what a template can say about them.

Everything here is pure (no network, no Qt). A broadcast itself is a saved run: runs.py, telegram.run_broadcast.
"""
from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass


@dataclass
class Recipient:
    """A Telegram user we may write to. Only ids and the fields a template can use."""
    id: int
    first_name: str = ""
    last_name: str = ""
    username: str = ""
    phone: str = ""

    @property
    def context(self) -> dict:
        """Template variables for this recipient."""
        return {"id": self.id, "first_name": self.first_name, "last_name": self.last_name,
                "name": " ".join(filter(None, [self.first_name, self.last_name])),
                "username": self.username, "phone": self.phone}


@dataclass
class Step:
    """One send: recipient and rendered text."""
    recipient: Recipient
    text: str


def recipients_from_users(users: Iterable) -> list[Recipient]:
    """Telethon User objects (or anything with the same attributes) -> Recipient list."""
    return [Recipient(id=u.id, first_name=u.first_name or "", last_name=u.last_name or "",
                      username=u.username or "", phone=u.phone or "") for u in users]


def parse_targets(text: str) -> list[Recipient]:
    """Paste-friendly recipient list: one target per line, '@name' or a numeric id.

    Blank lines and '#…' comments are ignored; duplicates collapse (same username or id).
    Lines that are neither a username nor a number are skipped silently — pasting a mixed list
    should not lose the valid half.
    """
    out: list[Recipient] = []
    for raw in (text or "").splitlines():
        line = raw.strip().lstrip("@")
        if not line or line.startswith("#"):
            continue
        if line.lstrip("-").isdigit():
            out.append(Recipient(id=int(line)))
        elif all(part and (part.replace("_", "").isalnum()) for part in line.split()) and len(line) >= 3:
            out.append(Recipient(id=0, username=line))
    seen, unique = set(), []
    for r in out:
        key = r.username.lower() if r.username else r.id
        if key not in seen:
            seen.add(key)
            unique.append(r)
    return unique


def peer(r: Recipient):
    """What telegram.send_message wants for this recipient: the @username, else the numeric id."""
    return r.username or r.id


def dedupe(recipients: Iterable[Recipient]) -> list[Recipient]:
    """Drop repeated ids, keeping the first occurrence (and therefore the input order)."""
    seen: set[int] = set()
    out: list[Recipient] = []
    for r in recipients:
        if r.id not in seen:
            seen.add(r.id)
            out.append(r)
    return out


def filter_blacklist(recipients: Iterable[Recipient], ids: set[int] = frozenset(),
                     usernames: set[str] = frozenset()) -> list[Recipient]:
    """Drop any recipient whose id or lowercased username is on the blacklist."""
    lower = {u.lower() for u in usernames}
    return [r for r in recipients if r.id not in ids and (not r.username or r.username.lower() not in lower)]


def batches(recipients: Sequence[Recipient], size: int) -> list[list[Recipient]]:
    """Split into consecutive chunks of `size`; the last chunk may be shorter."""
    if size < 1:
        raise ValueError("batch size must be >= 1")
    return [list(recipients[i:i + size]) for i in range(0, len(recipients), size)]
