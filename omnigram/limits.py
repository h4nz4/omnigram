"""How fast accounts act on other people: pace profiles, and what each account has used of its allowance.

No Qt and no Telegram. One profile (settings `limits`) applies to all accounts; each account has its own Ledger,
`<data>/usage/<session>.json`, which travels with it to a server and back. A job asks its Pace before every action.
"""
from __future__ import annotations

import json
import threading
import time
from dataclasses import astuple, dataclass
from datetime import datetime
from pathlib import Path
from random import uniform

from omnigram.i18n import tr
from omnigram.settings import read_text, write_private

clock = time.time  # tests replace it

HOUR, DAY = 3600, 24 * 3600
REST = DAY  # no sending or inviting this long after Telegram blocked the account
SLOW_FOR = 7 * DAY  # and the slowest limits this long
MIN_PAUSE = 5  # s between two sends or invites, whatever the user enters
KINDS = ("send", "invite", "read")


@dataclass(frozen=True)
class Limit:
    pause: int  # s between two actions (reading: between two pages), varied by half either way
    hour: int
    day: int


# Telegram publishes no safe numbers. Slowest, and Careful's sending, follow a tool in wide use; the rest are estimates.
PROFILES = {
    "slowest": {"send": Limit(120, 5, 20), "invite": Limit(150, 5, 15), "read": Limit(3, 200, 2_000)},
    "careful": {"send": Limit(60, 15, 50), "invite": Limit(90, 10, 30), "read": Limit(3, 500, 5_000)},
    "faster": {"send": Limit(45, 25, 100), "invite": Limit(60, 15, 40), "read": Limit(2, 1_000, 10_000)},
    "fastest": {"send": Limit(25, 40, 150), "invite": Limit(45, 20, 50), "read": Limit(1, 2_000, 20_000)},
}
DEFAULT = "careful"
UNLIMITED = Limit(0, 10**9, 10**9)


def problem(custom: dict[str, Limit]) -> str:
    """Why these custom limits can't be used ('' = fine)."""
    for kind, limit in custom.items():
        if limit.hour > limit.day:
            return tr("The hourly limit is above the daily one.")
        if min(limit.hour, limit.day) < 1 or limit.pause < (0 if kind == "read" else MIN_PAUSE):
            return tr("A limit must be at least 1, and the pause between messages or invites at least {} s.", MIN_PAUSE)
    return ""


def active(settings) -> tuple[str, dict[str, Limit]]:
    """(profile name, its limits) from the settings; Careful when nothing usable is saved."""
    saved = settings.get("limits", {})
    name = saved.get("profile", DEFAULT) if isinstance(saved, dict) else DEFAULT
    if name == "custom":
        try:
            custom = {kind: Limit(*map(int, saved["custom"][kind])) for kind in KINDS}
        except (KeyError, TypeError, ValueError):
            custom = {}
        if custom and not problem(custom):
            return name, custom
    return (name, PROFILES[name]) if name in PROFILES else (DEFAULT, PROFILES[DEFAULT])


def save(settings, name: str, custom: dict[str, Limit] | None = None):
    """Make profile `name` active. The custom limits are kept when another profile is picked."""
    saved = settings.get("limits", {})
    kept = {kind: list(astuple(limit)) for kind, limit in custom.items()} if custom else saved.get("custom")
    settings.set("limits", {"profile": name, **({"custom": kept} if kept else {})})


def when(at: float, tz=None) -> str:
    return datetime.fromtimestamp(at, tz).strftime("%Y-%m-%d %H:%M")


class Ledger:
    """What one account did in the last 24 h: {kind: [[time, count], …]}, plus when Telegram last blocked it
    ("blocked") and when @SpamBot last answered ("checked"). Without a path it lives in memory."""
    _lock = threading.Lock()  # jobs run on the Telethon loop, the windows read on the GUI thread

    def __init__(self, path: Path | None = None, data: dict | None = None):
        self.path, self.data = path, data or {}

    def read(self) -> dict:
        if self.path and self.path.exists():
            try:
                self.data = json.loads(read_text(self.path))
            except ValueError:  # broken: start counting again
                self.data = {}
        return self.data

    def _change(self, change):
        with self._lock:
            data = self.read()
            change(data)
            for kind in KINDS:
                data[kind] = [use for use in data.get(kind, []) if use[0] > clock() - DAY]
            if self.path:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                write_private(self.path, json.dumps(data))

    def record(self, kind: str, count: int = 1):
        self._change(lambda data: data.setdefault(kind, []).append([clock(), count]))

    def note(self, what: str):
        """what: 'blocked' or 'checked', now."""
        self._change(lambda data: data.update({what: clock()}))


class Pace:
    """One job's view of its account: may it act now, and if not, when. Settings are read at every step, so a
    changed profile applies at once. Without settings nothing is limited (calls outside the engine).
    on_spam(result) tells the engine what a block or @SpamBot said about the account."""

    def __init__(self, settings=None, ledger: Ledger | None = None, tz=None, on_spam=lambda result: None):
        self.settings, self.ledger, self.tz, self.on_spam = settings, ledger or Ledger(), tz, on_spam
        self.factor = 1  # 2 once Telegram has asked this job to wait
        self.pauses: dict[str, float] = {}  # kind -> when the pause after its last action ends

    def slowed_until(self) -> float:
        """The slowest limits apply until then (0 = never blocked)."""
        blocked = self.ledger.read().get("blocked", 0)
        return blocked + SLOW_FOR if blocked else 0

    def limit(self, kind: str) -> Limit:
        if self.settings is None:
            return UNLIMITED
        limit = active(self.settings)[1][kind]
        if clock() < self.slowed_until():
            slow = PROFILES["slowest"][kind]
            limit = Limit(max(limit.pause, slow.pause), min(limit.hour, slow.hour), min(limit.day, slow.day))
        return limit

    def rest_until(self) -> float:
        """No sending or inviting before this (0 = never blocked)."""
        blocked = self.ledger.read().get("blocked", 0)
        return blocked + REST if blocked else 0

    def _times(self, kind: str) -> list[float]:
        return sorted(at for at, count in self.ledger.read().get(kind, []) for _ in range(count))

    def allowed_at(self, kind: str) -> float:
        """When the allowance (and the rest after a block) permits the next action; in the past = now."""
        rest = 0 if kind == "read" else self.rest_until()
        return max(rest, _free_at(self._times(kind), self.limit(kind)))

    def ready_at(self, kind: str) -> float:
        """allowed_at, and the pause after this job's last action."""
        return max(self.pauses.get(kind, 0), self.allowed_at(kind))

    def left(self, kind: str) -> tuple[int, int]:
        """How many more this hour and today."""
        limit, now, times = self.limit(kind), clock(), self._times(kind)
        day = max(0, limit.day - sum(at > now - DAY for at in times))
        return min(day, max(0, limit.hour - sum(at > now - HOUR for at in times))), day

    def tried(self, kind: str, count: int = 1):
        """An action happened: `count` of them succeeded (0 = it failed, which still earns the pause)."""
        if count:
            self.ledger.record(kind, count)
        self.pauses[kind] = clock() + self.limit(kind).pause * self.factor * uniform(0.5, 1.5)

    def blocked(self):
        self.ledger.note("blocked")
        self.on_spam({"spam": "limited"})

    def unchecked_block(self) -> bool:
        """Blocked since @SpamBot last cleared it."""
        data = self.ledger.read()
        return data.get("blocked", 0) > data.get("checked", 0)

    def must_check(self) -> bool:
        """Ask @SpamBot before a broadcast: at most once a day, and always after a block."""
        if self.settings is None or not self.settings.get("check_before_broadcast", True):
            return False
        return self.ledger.read().get("checked", 0) <= clock() - DAY or self.unchecked_block()

    def finish(self, kind: str, count: int) -> float:
        """When `count` more actions would be done under the current limits."""
        limit, times = self.limit(kind), self._times(kind)
        at = max(clock(), 0 if kind == "read" else self.rest_until())
        for i in range(count):
            at = max(at + (limit.pause if i else 0), _free_at(times, limit))
            times.append(at)
        return at

    def summary(self, kind: str, count: int) -> str:
        """The line under a broadcast or invite form: what is left, and when `count` people would be done."""
        lines = [tr("Left for this account: {} this hour, {} today.", *self.left(kind))]
        if count:
            lines.append(tr("People: {}. Done about {}.", count, when(self.finish(kind, count), self.tz)))
        if (rest := self.rest_until()) > clock():
            lines.append(tr("Telegram blocked this account: nothing can be sent before {}.", when(rest, self.tz)))
        elif (slow := self.slowed_until()) > clock():
            lines.append(tr("After a block, the slowest limits apply until {}.", when(slow, self.tz)))
        return " ".join(lines)


def _free_at(times: list[float], limit: Limit) -> float:
    """When one more action fits both windows; `times` is sorted."""
    return max(times[-limit.hour] + HOUR if len(times) >= limit.hour else 0,
               times[-limit.day] + DAY if len(times) >= limit.day else 0)
