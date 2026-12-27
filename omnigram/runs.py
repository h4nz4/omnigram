"""Broadcast runs: every broadcast is saved, so it can stop, continue after a restart, and be looked up later.

No Qt and no Telegram. A run is two files in `<data>/runs/`, named `<session>__<UTC start>`: `.json` holds what is fixed
(message, recipients), `.jsonl` gets one line per event. Everything else (who got it, the state, the log) is those events
applied in order. A send is written down before it happens, so an interrupted one is never repeated.
"""
from __future__ import annotations

import csv
import io
import json
import os
import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

from omnigram import limits
from omnigram.broadcast import Recipient
from omnigram.i18n import tr
from omnigram.settings import read_text, when_free, write_private

PERSON = ("waiting", "sending", "sent", "failed", "skipped", "unclear")  # "sending" lasts for one request
STATES = ("running", "stopped", "blocked", "failed", "finished")
_NAME = re.compile(r"(.+)__\d{8}-\d{6}")


@dataclass
class Person:
    state: str = "waiting"
    why: str = ""
    at: float = 0.0
    id: int = 0  # known once their turn came, also for a pasted username


def label(r: Recipient) -> str:
    return f"@{r.username}" if r.username else str(r.id)


def session_of(run_id: str) -> str:
    """'' when `run_id` is not a run's name."""
    match = _NAME.fullmatch(run_id)
    return match[1] if match else ""


class Run:
    """The events are plain dicts: {"t": time, "e": what, …}. A copy elsewhere (a window) follows the running one by
    applying the same events; `size` counts them, so none is applied twice or missed."""

    def __init__(self, path: Path, head: dict):
        self.path, self.id, self.session = path, path.stem, session_of(path.stem)
        self.template, self.source, self.started = head["template"], head["source"], head["started"]
        self.recipients = [Recipient(**r) for r in head["recipients"]]
        self.collected = set(head.get("collected", ()))  # members of a chat the account administers, by index
        self.skip_messaged = head.get("skip_messaged", False)  # leave out who got an earlier broadcast
        self.people = [Person() for _ in self.recipients]
        self.counts = Counter(waiting=len(self.people))
        self.state, self.why, self.until = "stopped", "", 0.0
        self.waits = self.size = 0
        self.log: list[str] = []
        self.watch = lambda payload: None  # told about every event added here
        self.hide = ""  # the proxy's host: errors name it, and a run gets exported

    # ---- events --------------------------------------------------------------------------------------------

    def apply(self, event: dict):
        kind, why = event["e"], event.get("why", "")
        if kind == "run":
            self.state, self.why, self.until = event["state"], why, event.get("until", 0.0)
            text = tr(self.state) + (f": {why}" if why else "")
        elif kind == "wait":
            self.waits += 1
            text = tr("Telegram asks to wait {} s", event["s"])
        elif kind == "log":
            self.why = text = why
        else:
            person = self.people[event["i"]]
            self.counts[person.state] -= 1
            self.counts[kind] += 1
            person.state, person.why, person.at, person.id = kind, why, event["t"], event.get("id", person.id)
            if kind in ("sent", "failed", "skipped", "unclear"):
                self.why = ""  # no longer waiting for anything
            text = f"{label(self.recipients[event['i']])}: {tr(kind)}" + (f" — {why}" if why else "")
        self.size += 1
        if kind != "sending":  # its result follows
            self.log.append(f"{datetime.fromtimestamp(event['t']):%Y-%m-%d %H:%M:%S}  {text}")

    def _add(self, kind: str, **fields):
        """Write an event down (on the disk when this returns), then apply it."""
        if self.hide and "why" in fields:
            fields["why"] = fields["why"].replace(self.hide, "…")
        event = {"t": round(limits.clock(), 3), "e": kind, **fields}
        with when_free(lambda: open(self.path.with_suffix(".jsonl"), "a+b")) as f:
            if f.tell() and not _ends_a_line(f):
                f.write(b"\n")  # cut off by a crash: that line is lost, this one must not be
            f.write(json.dumps(event, ensure_ascii=False).encode() + b"\n")
            f.flush()
            os.fsync(f.fileno())
        self.apply(event)
        self.watch({"run": self.id, "n": self.size, "event": event, "row": self.row()})

    def mark(self, i: int, state: str, why: str = "", user_id: int = 0):
        self._add(state, i=i, **({"why": why} if why else {}), **({"id": user_id} if user_id else {}))

    def note(self, text: str):
        self._add("log", why=text)

    def waited(self, seconds: int):
        self._add("wait", s=seconds)

    def set_state(self, state: str, why: str = "", until: float = 0.0):
        self._add("run", state=state, why=why, until=until)

    # ---- reading -------------------------------------------------------------------------------------------

    def waiting(self) -> list[int]:
        return [i for i, person in enumerate(self.people) if person.state == "waiting"]

    def interrupted(self) -> list[int]:
        return [i for i, person in enumerate(self.people) if person.state == "sending"]

    def settle(self):
        """For showing a run nobody is running, whatever its last event says: the app may have been killed."""
        if self.state == "running":
            self.state = "stopped"
        for i in self.interrupted():
            self.people[i].state, self.people[i].why = "unclear", tr("Omnigram closed while sending")
            self.counts.update(sending=-1, unclear=1)

    def row(self) -> dict:
        """What a list of runs shows, as plain data; row_from makes it readable like a Run."""
        return {"id": self.id, "started": self.started, "state": self.state, "why": self.why, "waits": self.waits,
                "size": self.size, "counts": dict(self.counts)}

    def summary(self) -> str:
        names = ("sent", "failed", "skipped", "unclear", "waiting")
        return ", ".join(f"{tr(name)}: {self.counts[name]}" for name in names if self.counts[name])


def row_from(row: dict) -> SimpleNamespace:
    return SimpleNamespace(**{**row, "session": session_of(row["id"]), "counts": Counter(row["counts"])})


def _ends_a_line(f) -> bool:
    f.seek(-1, os.SEEK_END)
    return f.read(1) == b"\n"


# ---- files --------------------------------------------------------------------------------------------------

def create(root: Path, session: str, template: str, recipients: Iterable[Recipient], source: str = "",
           collected: Iterable[int] = (), skip_messaged: bool = False) -> Run:
    """Save a new run; nothing is sent yet."""
    folder = root / "runs"
    folder.mkdir(exist_ok=True)
    at = datetime.fromtimestamp(limits.clock(), timezone.utc)
    while (path := folder / f"{session}__{at:%Y%m%d-%H%M%S}.json").exists():
        at += timedelta(seconds=1)
    head = {"template": template, "source": source, "started": limits.clock(),
            "collected": list(collected), "skip_messaged": skip_messaged,
            "recipients": [asdict(r) for r in recipients]}
    write_private(path, json.dumps(head, ensure_ascii=False))
    return Run(path, head)


def read(path: Path) -> tuple[dict, bytes]:
    events = path.with_suffix(".jsonl")
    return json.loads(read_text(path)), when_free(events.read_bytes) if events.exists() else b""


def parse(path: Path, head: dict, events: bytes) -> Run:
    """The run `read` found at `path`, here or on the server."""
    run = Run(path, head)
    for line in events.split(b"\n"):
        try:
            event = json.loads(line)
        except ValueError:  # empty, or cut off by a crash
            continue
        run.apply(event)
    return run


def load(path: Path) -> Run:
    return parse(path, *read(path))


def load_all(root: Path, active: Iterable[str] = ()) -> tuple[list[Run], list[str]]:
    """Every saved run, newest first, and the names of files that can't be read. `active`: ids running right now."""
    found, broken = [], []
    for path in (root / "runs").glob("*.json"):
        if not session_of(path.stem):
            continue
        try:
            run = load(path)
        except (OSError, ValueError, KeyError, TypeError, IndexError):
            broken.append(path.name)
            continue
        if run.id not in active:
            run.settle()
        found.append(run)
    return sorted(found, key=lambda run: run.started, reverse=True), broken


def messaged(run: Run) -> set[int | str]:
    """Ids and lowercase usernames of everyone who got this run's message, or may have; with `skip_messaged`, any
    earlier message of the same account."""
    got, earlier = set(), [run]
    if run.skip_messaged:
        earlier += [load(path) for path in run.path.parent.glob("*.json")
                    if path != run.path and session_of(path.stem) == run.session]
    for each in earlier:
        for r, person in zip(each.recipients, each.people):
            if person.state in ("sent", "sending", "unclear"):
                got |= {person.id or r.id, r.username.lower()}
    return got - {0, ""}


def files(root: Path, session: str) -> list[str]:
    """The data-relative paths of one account's runs."""
    return [f"runs/{path.name}" for path in sorted((root / "runs").glob("*.json*")) if is_file_of(session, path.name)]


def is_file_of(session: str, name: str) -> bool:
    stem, dot, suffix = name.rpartition(".")
    return suffix in ("json", "jsonl") and session_of(stem) == session


def delete(path: Path):
    for file in (path.with_suffix(".jsonl"), path):
        when_free(lambda: file.unlink(missing_ok=True))


# ---- export -------------------------------------------------------------------------------------------------

def results_csv(run: Run) -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["id", "username", "name", "state", "reason", "time"])
    for r, person in zip(run.recipients, run.people):
        time = f"{datetime.fromtimestamp(person.at):%Y-%m-%d %H:%M:%S}" if person.at else ""
        writer.writerow([r.id or person.id or "", _cell(r.username), _cell(r.context["name"]), person.state, _cell(person.why), time])
    return out.getvalue()


def _cell(text: str) -> str:
    """People choose their own names: one starting like a formula must not run in a spreadsheet."""
    return "'" + text if text.startswith(("=", "+", "-", "@", "\t", "\r")) else text
