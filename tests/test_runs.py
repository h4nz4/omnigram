"""Broadcast runs: the files, the job that sends them (Telegram faked), and the Runs page."""
import asyncio
import csv
import io
import json
import os
from types import SimpleNamespace

import pytest
from telethon import errors, types

from omnigram import limits, runs, telegram
from omnigram.broadcast import Recipient
from omnigram.engine import Emit, Engine, RunEvents, account_file_path
from omnigram.limits import DAY, HOUR
from omnigram.store import Account

from test_blocks import CREDS, FLOOD, FROZEN, PRIVACY, fake, real_sleep, said, wait  # noqa: F401 - fixture and helpers
from test_limits import T0, job, now, pace, settings  # noqa: F401 - fixtures

ANNA = Recipient(5, "Anna", "K", "anna_k")


def person(user_id, first_name="", **fields):
    return types.User(id=user_id, first_name=first_name, **fields)


@pytest.fixture
def new(tmp_path):
    def create(count=3, template="Hi {first_name}", session="a"):
        return runs.create(tmp_path, session, template, [Recipient(n) for n in range(1, count + 1)], "My group")
    return create


def states(run):
    return [person.state for person in runs.load(run.path).people]


# ---- files --------------------------------------------------------------------------------------------------

def test_a_run_is_saved_before_anything_is_sent_and_read_back(new, now):  # noqa: F811
    run = new(3)
    run.set_state("running")
    run.mark(0, "sending")
    run.mark(0, "sent")
    run.mark(1, "failed", "privacy")
    run.waited(600)
    run.note("waiting until noon")
    again = runs.load(run.path)
    assert (again.template, again.source, again.session, again.started) == ("Hi {first_name}", "My group", "a", T0)
    assert states(run) == ["sent", "failed", "waiting"] and again.people[1].why == "privacy" and again.people[0].at == T0
    assert again.counts == run.counts and again.waits == 1 and again.size == run.size == 6 and again.log == run.log
    assert (again.state, again.why, again.waiting()) == ("running", "waiting until noon", [2])
    assert again.summary() == "sent: 1, failed: 1, waiting: 1"


def test_a_line_cut_off_by_a_crash_is_ignored_and_the_next_one_is_not(new):
    run = new(3)
    run.mark(0, "sending")
    run.mark(0, "sent")
    run.mark(1, "sending")
    events = run.path.with_suffix(".jsonl")
    whole = events.read_bytes()
    events.write_bytes(whole + b'{"t": 1, "e": "se')
    again = runs.load(run.path)
    assert states(run) == ["sent", "sending", "waiting"] and again.interrupted() == [1]
    again.mark(1, "unclear")
    assert states(run) == ["sent", "unclear", "waiting"]


def test_a_run_nobody_runs_shows_as_stopped_with_the_interrupted_send_unclear(new, tmp_path):
    run = new(2)
    run.set_state("running")
    run.mark(0, "sending")
    [found], broken = runs.load_all(tmp_path)
    assert found.state == "stopped" and found.people[0].state == "unclear" and not broken
    assert (found.counts["unclear"], found.counts["sending"], found.counts["waiting"]) == (1, 0, 1)
    [active], _ = runs.load_all(tmp_path, [run.id])
    assert active.state == "running" and active.people[0].state == "sending"


def test_runs_are_listed_newest_first_and_a_broken_file_is_named(new, tmp_path, now):  # noqa: F811
    first = new()
    second = new()  # in the same second
    now.at += 60
    third = new(session="b__c")
    (tmp_path / "runs" / "a__20260101-000000.json").write_text("{", "utf-8")
    found, broken = runs.load_all(tmp_path)
    assert [r.id for r in found][0] == third.id and {first.id, second.id} == {r.id for r in found[1:]}
    assert len({first.id, second.id}) == 2 and broken == ["a__20260101-000000.json"] and third.session == "b__c"


def test_an_account_owns_only_its_own_run_files(new, tmp_path):
    mine, other = new(session="a"), new(session="a__b")
    mine.note("x")
    assert runs.files(tmp_path, "a") == [f"runs/{mine.id}.json", f"runs/{mine.id}.jsonl"]
    assert account_file_path("a", f"runs/{mine.id}.jsonl")
    for rel in (f"runs/{other.id}.json", f"runs/{mine.id}.txt", "runs/a__x.json", f"runs/../{mine.id}.json"):
        with pytest.raises(ValueError):
            account_file_path("a", rel)


def test_deleting_a_run_removes_its_files(new, tmp_path):
    run = new()
    run.note("x")
    runs.delete(run.path)
    assert not list((tmp_path / "runs").iterdir())


def test_the_results_export(tmp_path, now):  # noqa: F811
    run = runs.create(tmp_path, "a", "Hi", [ANNA, Recipient(0, username="bob_1"), Recipient(7, "=1+1")])
    run.mark(0, "sent")
    run.mark(1, "failed", "no, really")
    rows = list(csv.reader(io.StringIO(runs.results_csv(run))))
    assert rows[0] == ["id", "username", "name", "state", "reason", "time"] and len(rows) == 4
    assert rows[1][:5] == ["5", "anna_k", "Anna K", "sent", ""] and rows[1][5]
    assert rows[2][:5] == ["", "bob_1", "", "failed", "no, really"]
    assert rows[3] == ["7", "", "'=1+1", "waiting", "", ""]  # not a formula


# ---- the job --------------------------------------------------------------------------------------------------

@pytest.fixture
def send(job):  # noqa: F811
    """send(run) runs its job once more; .lines is what it logged, .events what windows were told."""
    def run_it(run):
        return job(telegram.run_broadcast(*CREDS[:3], run_it.proxy, run.path, run_it.lines.append, run_it.events.append))
    run_it.proxy, run_it.lines, run_it.events = "", [], []
    return run_it


def test_everyone_gets_the_message_with_their_name(job, send, tmp_path):  # noqa: F811
    client, texts = job.client(), []

    async def send_message(user, text):
        texts.append((user.id, text))

    client.send_message = send_message
    client.people = {"anna_k": person(5, "Anna", username="anna_k"), "bob_1": person(7, "Bob", username="bob_1")}
    run = runs.create(tmp_path, "a", "Hi {first_name}", [ANNA, Recipient(0, username="bob_1")])
    assert send(run) == "sent: 2"
    assert texts == [(5, "Hi Anna"), (7, "Hi Bob")]  # also for a pasted username
    assert runs.load(run.path).state == "finished"
    assert [p["n"] for p in send.events] == list(range(1, len(send.events) + 1)) and send.events[0]["run"] == run.id


def test_one_unreachable_person_does_not_end_it(job, send, new):  # noqa: F811
    job.client(None, PRIVACY)
    run = new(3)
    assert send(run) == "sent: 2, failed: 1"
    assert states(run) == ["sent", "failed", "sent"] and "UserPrivacyRestrictedError" in runs.load(run.path).people[1].why


@pytest.mark.parametrize("error", [FLOOD, FROZEN, errors.FrozenParticipantMissingError(None)])
def test_a_block_ends_it_and_it_continues_after_the_rest(job, send, new, now, pace, error):  # noqa: F811
    client, run = job.client(None, None, error), new(100)
    with pytest.raises(telegram.Blocked, match="@SpamBot"):
        send(run)
    assert client.requests == [1, 2, 3]  # nobody after the refused one, who is still to come
    blocked = runs.load(run.path)
    assert blocked.state == "blocked" and "@SpamBot" in blocked.why and blocked.until == pytest.approx(now.at + DAY)
    assert blocked.counts["waiting"] == 98 and pace.said == [{"spam": "limited"}]

    now.at += 3 * HOUR
    with pytest.raises(ValueError, match=limits.when(blocked.until)):
        send(run)
    assert client.requests == [1, 2, 3] and runs.load(run.path).state == "blocked"

    now.at = blocked.until + 1
    client = job.client(FLOOD)
    with pytest.raises(telegram.Blocked):
        send(run)
    assert client.requests == [3]


@pytest.mark.parametrize("error", [wait(600), errors.FloodPremiumWaitError(None, capture=600)])
def test_a_timed_limit_is_waited_out_and_the_same_person_tried_again(job, send, new, now, error):  # noqa: F811
    client, run = job.client(None, error), new(3)
    assert send(run) == "sent: 3"
    assert client.requests == [1, 2, 2, 3] and now.at == T0 + 60 + 600 + 120  # pauses double after it
    assert runs.load(run.path).waits == 1


def test_a_second_timed_limit_is_waited_out_before_the_next_person(job, send, new):  # noqa: F811
    client, run = job.client(wait(600), wait(700)), new(2)
    assert send(run) == "sent: 1, failed: 1"
    assert client.requests == [1, 1, 2] and client.slept[:2] == [600, 700]


def stop_during(send, run, client, when):
    """Run the job and cancel it at the first moment when(client) is true."""
    async def go():
        work = asyncio.ensure_future(telegram.run_broadcast(*CREDS, run.path, print, lambda payload: None))
        while not when(client):
            await real_sleep(0)
        work.cancel()
        with pytest.raises(asyncio.CancelledError):
            await work
    return go()


def test_stopping_and_continuing_messages_nobody_twice(job, send, new):  # noqa: F811
    client, run = job.client(), new(10)
    job(stop_during(send, run, client, lambda c: len(c.requests) == 4 and runs.load(run.path).counts["sent"] == 4))
    assert runs.load(run.path).state == "stopped"
    first = list(client.requests)
    client = job.client()
    send(run)
    assert first + client.requests == list(range(1, 11)) and states(run) == ["sent"] * 10


def test_a_send_that_was_stopped_halfway_is_unclear_and_not_repeated(job, send, new):  # noqa: F811
    client, run = job.client(), new(3)

    async def hangs(user, text):
        client.requests.append(user.id)
        await asyncio.Event().wait()

    client.send_message = hangs
    job(stop_during(send, run, client, lambda c: c.requests))
    assert states(run) == ["unclear", "waiting", "waiting"]
    client = job.client()
    send(run)
    assert client.requests == [2, 3]


def test_stopping_during_a_timed_limit_leaves_that_person_waiting(job, send, new):  # noqa: F811
    client, run = job.client(wait(600)), new(2)
    job(stop_during(send, run, client, lambda c: 600 in c.slept))
    assert states(run) == ["waiting", "waiting"]


def test_a_crash_during_a_send_is_unclear_after_the_restart(job, send, new):  # noqa: F811
    run = new(3)
    run.set_state("running")
    run.mark(0, "sending")  # and the app is killed
    client = job.client()
    assert send(run) == "sent: 2, unclear: 1"
    assert client.requests == [2, 3] and "Omnigram closed" in runs.load(run.path).people[0].why


def test_a_connection_that_breaks_during_a_send(job, send, new, pace):  # noqa: F811
    """Telegram may have the message: not repeated, counted as used, and the run reconnects for the next person."""
    client, run = job.client(None, ConnectionError("lost")), new(3)
    up = iter([True, False, False])
    client.is_connected = lambda: next(up, True)
    assert send(run) == "sent: 2, unclear: 1"
    assert client.requests == [1, 2, 3] and len(client.connected) > 2 and pace.left("send")[0] == 12


def test_a_session_telegram_ended_stops_it_without_blaming_people(job, send, new):  # noqa: F811
    job.client(None, errors.AuthKeyUnregisteredError(None))
    run = new(3)
    with pytest.raises(errors.UnauthorizedError):
        send(run)
    assert states(run) == ["sent", "waiting", "waiting"] and runs.load(run.path).state == "failed"


def test_it_waits_for_its_allowance_without_a_connection(job, send, new, now):  # noqa: F811
    client, run = job.client(), new(16)
    assert send(run) == "sent: 16"
    assert now.at == T0 + HOUR
    assert client.connected == [T0, -(T0 + 14 * 60), T0 + HOUR, -(T0 + HOUR)]  # connect, drop, connect, end
    assert sum("continuing at" in line for line in send.lines) == 1
    assert any("continuing at" in line for line in runs.load(run.path).log)  # its window shows it


def test_a_proxy_that_is_down_is_tried_again_and_never_named_in_the_run(job, send, new, monkeypatch):  # noqa: F811
    client, run = job.client(), new(2)
    connect, failures = telegram._connect, [ConnectionError("can't reach proxy 10.9.8.7:1080"), TimeoutError("slow")]

    async def flaky(c):
        if failures:
            raise failures.pop()
        await connect(c)

    monkeypatch.setattr(telegram, "_connect", flaky)
    send.proxy = "socks5://user:secret@10.9.8.7:1080"
    assert send(run) == "sent: 2" and not failures and client.requests == [1, 2]
    exported = "\n".join(runs.load(run.path).log) + runs.results_csv(runs.load(run.path))
    assert "trying again" in exported and "10.9.8.7" not in exported and "secret" not in exported


# ---- the check before a broadcast ----------------------------------------------------------------------------

CLEAN, LIMITED, UNKNOWN = ("Good news, no limits are currently applied to your account.",
                           "Your account is now limited until 15 May.", "???")


@pytest.fixture
def broadcast(job, settings, send, new):  # noqa: F811
    """broadcast(answer) sends to one person; returns who was written to, @SpamBot included."""
    settings.set("check_before_broadcast", True)

    def run_it(answer):
        client = job.client(SimpleNamespace(id=10))

        async def get_messages(peer, limit, min_id=0):
            return [SimpleNamespace(id=11, out=False, text=answer)] if peer == "SpamBot" else [said("hello")]

        client.get_messages = get_messages
        run = new(1)
        try:
            send(run)
        except ValueError as e:
            assert "not started" in str(e) and "not started" in runs.load(run.path).why
        return client.requests
    return run_it


def test_a_clean_account_is_checked_once_a_day(broadcast, now, pace):  # noqa: F811
    assert broadcast(CLEAN) == ["SpamBot", 1]
    now.at += 5 * HOUR
    assert broadcast(CLEAN) == [1]
    now.at += DAY
    assert broadcast(CLEAN) == ["SpamBot", 1]
    assert pace.said[-1]["spam"] == "clean"


def test_a_limited_account_does_not_start(broadcast, pace):  # noqa: F811
    assert broadcast(LIMITED) == ["SpamBot"] and pace.said[-1]["spam"] == "limited"
    assert broadcast(LIMITED) == ["SpamBot"]  # asked again: it may be free by now


def test_no_clear_answer_only_stops_a_blocked_account(broadcast, now, pace):  # noqa: F811
    assert broadcast(UNKNOWN) == ["SpamBot", 1]
    pace.blocked()
    now.at += DAY + 1
    assert broadcast(UNKNOWN) == ["SpamBot"]
    assert broadcast(CLEAN) == ["SpamBot", 1]
    now.at += DAY + 1
    assert broadcast(UNKNOWN) == ["SpamBot", 1]  # that block was cleared since


def test_the_check_can_be_switched_off(broadcast, settings):  # noqa: F811
    settings.set("check_before_broadcast", False)
    assert broadcast(LIMITED) == [1]


# ---- the engine ----------------------------------------------------------------------------------------------

def wait_for(condition):
    import time
    for _ in range(500):
        if condition():
            return
        time.sleep(0.02)
    raise AssertionError("timed out")


@pytest.fixture
def telegram_up(monkeypatch):
    """The real run_broadcast on the real loop; .sent collects, .gate holds back everyone after the second person."""
    import threading
    up = SimpleNamespace(sent=[], gate=threading.Event())

    class Client:
        def __init__(self, *args, **kwargs):
            pass

        async def get_entity(self, peer):
            return person(peer)

        async def get_messages(self, user, limit):
            return [said("hello")]

        async def send_message(self, user, text):
            while len(up.sent) == 2 and not up.gate.is_set():
                await asyncio.sleep(0.01)
            up.sent.append(user.id)

        def is_connected(self):
            return True

        async def disconnect(self):
            pass

    async def nothing(client):
        pass

    monkeypatch.setattr(telegram, "TelegramClient", Client)
    monkeypatch.setattr(telegram, "_connect", nothing)
    monkeypatch.setattr(telegram, "_authorized", nothing)
    monkeypatch.setattr(limits, "uniform", lambda low, high: 0)
    telegram.start()
    return up


def engine_at(root, proxy="socks5://h:1"):
    (root / "sessions").mkdir(exist_ok=True)
    (root / "sessions" / "a.session").write_bytes(b"")
    accounts = [Account("a", name="Alice", proxy=proxy, api_id=1, api_hash="h")]
    engine = Engine(root, accounts=lambda: accounts)
    engine.settings.set("check_before_broadcast", False)
    engine.events = []
    engine.subscribe(lambda kind, payload: engine.events.append((kind, payload)))
    return engine


def begin(engine, run):
    engine.start("broadcast/a", engine.call(engine.account("a"), "run_broadcast", run.path, Emit(), RunEvents()),
                 "broadcast")


def test_a_run_continues_after_a_restart_and_nobody_is_messaged_twice(tmp_path, telegram_up, new):
    engine, run = engine_at(tmp_path), new(5)
    begin(engine, run)
    wait_for(lambda: len(telegram_up.sent) == 2 and "sending" in states(run))
    assert engine.active_runs() == {run.id}
    saved = json.loads((tmp_path / "jobs" / "broadcast__a.json").read_text("utf-8"))
    assert saved["args"][0] == {"$": "data", "v": f"runs/{run.id}.json"}
    engine.shutdown()
    wait_for(lambda: not engine.jobs and states(run)[2] == "unclear")
    assert (tmp_path / "jobs" / "broadcast__a.json").exists()

    telegram_up.gate.set()
    restarted = engine_at(tmp_path)
    assert restarted.resume() == 1
    wait_for(lambda: not restarted.jobs)
    assert telegram_up.sent == [1, 2, 4, 5] and states(run) == ["sent", "sent", "unclear", "sent", "sent"]
    assert not (tmp_path / "jobs" / "broadcast__a.json").exists() and runs.load(run.path).state == "finished"
    told = [payload["n"] for kind, payload in restarted.events if kind == "run_event"]
    assert told == list(range(told[0], told[0] + len(told)))


def test_a_run_the_user_stopped_stays_stopped(tmp_path, telegram_up, new):
    engine, run = engine_at(tmp_path), new(5)
    begin(engine, run)
    wait_for(lambda: len(telegram_up.sent) == 2)
    engine.stop("broadcast/a")
    wait_for(lambda: runs.load(run.path).state == "stopped")
    assert engine_at(tmp_path).resume() == 0


def test_a_run_of_an_account_without_a_proxy_does_not_continue_by_itself(tmp_path, telegram_up, new):
    engine, run = engine_at(tmp_path), new(5)
    begin(engine, run)
    wait_for(lambda: len(telegram_up.sent) == 2)
    engine.shutdown()
    wait_for(lambda: runs.load(run.path).state == "stopped")
    assert engine_at(tmp_path, proxy="").resume() == 0


def test_a_restored_backup_does_not_start_an_old_broadcast_again(new, tmp_path):
    from omnigram.backup import _restorable
    run = new()
    assert _restorable(f"runs/{run.id}.json", ["a"]) and _restorable("jobs/online__a.json", ["a"])
    assert not _restorable("jobs/broadcast__a.json", ["a"])


# ---- the page ------------------------------------------------------------------------------------------------

@pytest.fixture
def page(qapp, tmp_path):
    import shiboken6
    from PySide6.QtWidgets import QMainWindow
    from omnigram.runs_page import RunsPage
    w = QMainWindow()
    w.engine = engine_at(tmp_path)
    w.model = SimpleNamespace(accounts=w.engine.accounts())
    w.log, w.calls = print, []
    w.remote = SimpleNamespace(state="off", jobs={})
    w.stop_task = lambda key: w.calls.append(key)
    w.continue_broadcast = lambda run: w.calls.append(run.id)

    def run_now(coro, on_done):
        result = asyncio.run(coro)
        on_done(SimpleNamespace(result=lambda: result))

    w.run = run_now
    page = RunsPage(w)
    w.setCentralWidget(page)
    yield page
    shiboken6.delete(w)


def cells(model, row):
    return [model.index(row, c).data() for c in range(model.columnCount())]


def test_the_page_lists_runs_and_opens_one(page, new):
    run = new(3)
    run.set_state("running")
    run.mark(0, "sent")
    run.mark(1, "failed", "privacy")
    run.set_state("stopped")
    page.reload(run.id)
    row = cells(page.model, 0)
    assert row[:2] == ["Alice", "stopped"] and row[3:9] == ["1", "1", "0", "0", "1", "0"]
    window = page.windows[run.id]
    assert [cells(window.people, r)[:4] for r in range(3)] == [
        ["1", "", "sent", ""], ["2", "", "failed", "privacy"], ["3", "", "waiting", ""]]
    assert "2: failed — privacy" in window.log.toPlainText()
    assert window.go.isEnabled() and window.remove.isEnabled() and not window.stop.isEnabled()
    window.go.click()
    assert page.window.calls == [run.id]


def test_an_event_changes_one_row_of_a_long_run(page, new):
    run = new(10_000)
    page.reload(run.id)
    window, changed, resets = page.windows[run.id], [], []
    window.people.dataChanged.connect(lambda a, b: changed.append((a.row(), b.row())))
    window.people.modelReset.connect(lambda: resets.append(1))
    run.watch = page.on_event
    run.mark(4321, "sending")
    run.mark(4321, "sent")
    assert changed == [(4321, 4321)] * 2 and not resets
    assert cells(page.model, 0)[3] == "1" and cells(page.model, 0)[7] == "9999"
    page.on_event({"run": run.id, "n": run.size, "event": {"t": 0, "e": "sent", "i": 4321}})  # seen already
    assert cells(page.model, 0)[3] == "1"


def test_events_missed_by_the_page_are_read_from_the_file(page, new):
    run = new(3)
    page.reload()
    run.mark(0, "sent")  # nobody told the page
    run.watch = page.on_event
    run.mark(1, "sent")
    assert cells(page.model, 0)[3] == "2"


def test_deleting_and_exporting_from_the_window(page, new, tmp_path, monkeypatch):
    from omnigram import runs_page
    run = new(2)
    run.mark(0, "sent")
    page.reload(run.id)
    window, out = page.windows[run.id], tmp_path / "out"
    monkeypatch.setattr(runs_page.QFileDialog, "getSaveFileName", lambda *a: (str(out), ""))
    window.export_results()
    assert out.read_text("utf-8-sig").startswith("id,username,name,state,reason,time\n1,,,sent,,")
    window.export_log()
    assert "1: sent" in out.read_text("utf-8")
    answers = [runs_page.QMessageBox.No, runs_page.QMessageBox.Yes]
    monkeypatch.setattr(runs_page.QMessageBox, "question", lambda *a: answers.pop(0))
    window.on_delete()
    assert run.path.exists()
    window.on_delete()
    assert not run.path.exists() and page.model.rowCount() == 0 and not page.windows


def test_the_broadcast_window_starts_a_saved_run(page, monkeypatch, tmp_path):
    from omnigram import mailing_dialogs
    w = page.window
    started, shown = [], []
    w.template_store = SimpleNamespace(load=lambda: {})
    w.settings = w.engine.settings
    w.call = lambda account, fn, *args: None
    w.run = lambda work, on_done: None
    w.task_running = lambda key: False
    w.still_resting = lambda account: False
    w.start_broadcast = lambda account, run: started.append(run)
    w.show_runs = shown.append
    dialog = mailing_dialogs.BroadcastDialog(w, w.engine.account("a"))
    dialog.on_collected(SimpleNamespace(result=lambda: {"why": "", "total": 1, "users": [
        {"id": 5, "username": "anna_k", "first_name": "Anna"}]}), "My group", True)
    dialog.recipients.appendPlainText("@bob_1")
    dialog.template.setPlainText("Hi {first_name}")
    dialog.on_start()
    [run] = started
    saved = runs.load(run.path)
    assert [r.first_name for r in saved.recipients] == ["Anna", ""] and saved.source == "My group + pasted"
    assert saved.collected == {0} and not saved.skip_messaged  # only she is known to be a member
    assert shown == [run.id] and not os.path.exists(run.path.with_suffix(".jsonl"))
