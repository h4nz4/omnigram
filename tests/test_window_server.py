"""The real MainWindow with a server: move an account there, run a job and its chat window through the server, see
the server's events, move it back. The server runs in-process with Telegram faked; only SSH is left out."""
import asyncio
import threading
from pathlib import Path
from types import SimpleNamespace

import aiohttp
import pytest

from omnigram import ai, runs, telegram

from test_remote import fakes, on_loop, wait_for  # noqa: F401 - fixtures and helpers
from test_server import start

PROXY = "socks5://h:1080"


def pump(qapp, condition, timeout=8.0):
    for _ in range(int(timeout * 50)):
        qapp.processEvents()
        if condition():
            return
        threading.Event().wait(0.02)
    raise AssertionError("timed out")


@pytest.fixture
def window(qapp, tmp_path, fakes, monkeypatch):  # noqa: F811 - the imported fixture
    from PySide6.QtCore import QStandardPaths
    from omnigram import window as window_module
    QStandardPaths.setTestModeEnabled(True)
    qapp.setOrganizationName("OmnigramTest")
    qapp.setApplicationName(f"win-{tmp_path.name}")
    root = __import__("pathlib").Path(QStandardPaths.writableLocation(QStandardPaths.AppDataLocation))
    (root / "sessions").mkdir(parents=True, exist_ok=True)
    (root / "sessions" / "acc.session").write_bytes(b"session-bytes")
    (root / "settings.json").write_text('{"api_id": "1", "api_hash": "h", "server_disclosed": true, "language": "en"}', "utf-8")
    stop = threading.Event()
    thread, api = start(tmp_path / "server", stop)
    api("POST", "/settings", {"values": {"api_id": "1", "api_hash": "h"}})
    telegram.start()
    w = window_module.MainWindow()
    account = w.model.accounts[0]
    account.name, account.proxy = "Alice", PROXY
    w.changed()

    async def attach():  # what Remote._connect does after the tunnel is up
        r = w.remote
        r._http = aiohttp.ClientSession(headers={"Authorization": f"Bearer {api.token}"})
        r._url = api.url
        r._ws = await r._http.ws_connect(api.url + "/events")
        asyncio.ensure_future(r._listen())

    on_loop(attach())
    pump(qapp, lambda: w.remote.state == "online")
    w.api, w.server_data = api, tmp_path / "server"
    yield w
    for chat_window in list(w.chat_windows.values()):
        chat_window.app_closing = True
        chat_window.close()
    on_loop(w.remote._close())
    ai.WATCHERS.remove(w.remote.on_profile_saved)
    for job in list(w.engine.jobs.values()):
        job.future.cancel()
    w.close()
    stop.set()
    thread.join(15)
    import shutil
    shutil.rmtree(root, ignore_errors=True)


def test_an_account_moves_to_the_server_works_there_and_comes_back(qapp, window, fakes):  # noqa: F811
    w = window
    account = w.model.accounts[0]
    w.move_to_server([account])
    pump(qapp, lambda: account.placement == "server")
    assert (w.server_data / "sessions" / "acc.session").read_bytes() == b"session-bytes"
    assert w.model.data(w.model.index(0, 11)) == "Server"

    w.start_task("online/acc", w.call(account, telegram.online_keeper, 10, w.emitter(account)), "keeping online")
    pump(qapp, lambda: fakes["online"] == ["server"])
    assert w.task_running("online/acc") and w.busy(account) and not w.busy(account, own="online")
    pump(qapp, lambda: "☁ ◉ [Alice] online for 10 min" in w.log_view.toPlainText())

    w.local_only([account], "exported")  # the backup session here is never handed out
    assert "run on the server" in w.statusBar().currentMessage()

    w.open_chats(account)
    assert "acc" not in w.chat_windows  # the online keeper holds the session there: refused, as locally
    w.stop_task("online/acc")
    pump(qapp, lambda: not w.task_running("online/acc"))
    w.open_chats(account)
    chat_window = w.chat_windows["acc"]
    pump(qapp, lambda: len(chat_window.chats.chats) == 1)
    assert chat_window.chats.chats[0].title == "Bob"

    chat_window.close()
    w.move_back([account])
    pump(qapp, lambda: account.placement == "local")
    assert not (w.server_data / "sessions" / "acc.session").exists()
    w.start_task("online/acc", w.call(account, telegram.online_keeper, 10, w.emitter(account)), "keeping online")
    pump(qapp, lambda: len(fakes["online"]) == 2 and fakes["online"][-1] != "server")  # it runs here again
    assert w.engine.running("online/acc")


def test_a_server_account_without_the_server_can_be_forced_back(qapp, window, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    w = window
    account = w.model.accounts[0]
    w.move_to_server([account])
    pump(qapp, lambda: account.placement == "server")
    on_loop(w.remote._close())
    w.remote._set_state("offline", "gone")
    pump(qapp, lambda: w.busy(account))  # offline: the locked backup isn't used
    monkeypatch.setattr(QMessageBox, "exec", lambda box: next(
        b for b in box.buttons() if b.text() == "Force back").click() or 0)
    w.move_back([account])
    assert account.placement == "local"


@pytest.fixture
def broadcasts(monkeypatch):
    """run_broadcast with the sends faked: one person at a time, each when `gate` is released. Who was messaged is in
    `sent`."""
    fake = SimpleNamespace(sent=[], gate=threading.Semaphore(0))

    async def run_broadcast(session, api_id, api_hash, proxy, path, emit, watch):
        run = runs.load(Path(path))
        run.watch = watch
        run.set_state("running")
        try:
            for i in run.waiting():
                while not fake.gate.acquire(blocking=False):
                    await asyncio.sleep(0.01)
                run.mark(i, "sending")
                run.mark(i, "sent")
                fake.sent.append(("server" if "server" in Path(path).parts else "here", i))
            run.set_state("finished")
        except asyncio.CancelledError:
            run.set_state("stopped")
            raise

    monkeypatch.setattr(telegram, "run_broadcast", run_broadcast)
    return fake


@pytest.fixture
def on_server(qapp, window):
    account = window.model.accounts[0]
    window.move_to_server([account])
    pump(qapp, lambda: account.placement == "server")
    return account


def start_from_the_window(window, account, people=4):
    from omnigram.mailing_dialogs import BroadcastDialog
    dialog = BroadcastDialog(window, account)
    dialog.recipients.setPlainText("\n".join(f"@user_{n}" for n in range(people)))
    dialog.template.setPlainText("Hi")
    dialog.on_start()
    return dialog


def test_a_servers_broadcast_is_started_followed_stopped_continued_exported_and_deleted(
        qapp, window, on_server, broadcasts, monkeypatch, tmp_path):
    from omnigram import runs_page
    w, page = window, window.runs_page_widget
    start_from_the_window(w, on_server)
    pump(qapp, lambda: page.windows)  # opens by itself, as for an account here
    [(run_id, opened)] = page.windows.items()
    folder = w.server_data / "runs"
    assert not list((w.engine.root / "runs").glob("*")) and (folder / f"{run_id}.json").exists()
    cell = lambda column: page.model.index(0, column).data()

    pump(qapp, lambda: cell(1) == "running" and opened.stop.isEnabled())
    assert not opened.go.isEnabled() and not opened.remove.isEnabled()
    broadcasts.gate.release(2)
    pump(qapp, lambda: cell(3) == "2" and opened.run.counts["sent"] == 2)
    assert opened.people.index(1, 2).data() == "sent" and "@user_1: sent" in opened.log.toPlainText()

    opened.stop.click()
    pump(qapp, lambda: cell(1) == "stopped" and opened.go.isEnabled() and opened.remove.isEnabled())
    opened.go.click()
    pump(qapp, lambda: cell(1) == "running" and opened.stop.isEnabled())
    broadcasts.gate.release(2)
    pump(qapp, lambda: cell(1) == "finished" and opened.remove.isEnabled())
    assert broadcasts.sent == [("server", n) for n in range(4)] and not opened.go.isEnabled()

    out = tmp_path / "out.csv"
    monkeypatch.setattr(runs_page.QFileDialog, "getSaveFileName", lambda *a: (str(out), ""))
    opened.export_results()
    assert out.read_text("utf-8-sig").count(",sent,") == 4
    monkeypatch.setattr(runs_page.QMessageBox, "question", lambda *a: runs_page.QMessageBox.Yes)
    opened.remove.click()
    pump(qapp, lambda: not page.windows and page.model.rowCount() == 0)
    assert not list(folder.iterdir()) and not list((w.engine.root / "runs").glob("*"))


def test_runs_of_the_server_are_unavailable_while_it_is_offline(qapp, window, on_server, broadcasts):
    w, page = window, window.runs_page_widget
    run = runs.create(w.server_data, "acc", "Hi", runs_people(3))
    run.mark(0, "sent")
    mine = runs.create(w.engine.root, "gone", "Hi", runs_people(1))  # of an account that was here once
    w.show_runs(run.id)
    pump(qapp, lambda: run.id in page.windows)
    opened = page.windows[run.id]
    assert page.model.rowCount() == 2 and page.server.isHidden() and opened.go.isEnabled()

    on_loop(w.remote._close())
    w.remote._set_state("offline", "gone")
    pump(qapp, lambda: not page.server.isHidden())
    assert "isn't connected" in page.server.text() and page.empty.isHidden()
    assert [r.id for r in page.model.runs] == [mine.id]
    assert opened.run.counts["sent"] == 1 and "known last" in opened.why.text()  # still there to read, or export
    assert not any(b.isEnabled() for b in (opened.go, opened.stop, opened.remove))


def test_a_broadcast_the_server_refuses_keeps_its_window_open(qapp, window, on_server, broadcasts, monkeypatch):
    from omnigram import mailing_dialogs
    told = []
    monkeypatch.setattr(mailing_dialogs.QMessageBox, "warning", lambda *a: told.append(a[-1]))

    async def refuse(self, key, call, verb):
        raise RuntimeError("no room")

    monkeypatch.setattr(type(window.remote), "start_job", refuse)
    dialog = start_from_the_window(window, on_server)
    pump(qapp, lambda: told)
    assert "no room" in told[0] and dialog.result() == 0 and dialog.start.isEnabled()
    assert dialog.template.toPlainText() == "Hi"


def test_what_happens_while_a_run_is_being_fetched_is_not_lost(qapp, window, on_server, broadcasts, monkeypatch):
    """The copy that arrives is older than the events already seen."""
    w, page = window, window.runs_page_widget
    run = runs.create(w.server_data, "acc", "Hi", runs_people(2))
    w.show_runs()
    pump(qapp, lambda: page.model.rowCount() == 1)
    get_run, first = w.remote.get_run, []

    async def slow(run_id):
        copy = await get_run(run_id)
        if not first:
            first.append(1)
            run.watch = lambda payload: w._call.emit(lambda: page.on_event(payload))
            run.mark(0, "sent")
            run.mark(1, "failed", "privacy")
            await asyncio.sleep(0.2)
        return copy

    monkeypatch.setattr(w.remote, "get_run", slow)
    page.open(run.id)
    pump(qapp, lambda: run.id in page.windows and page.windows[run.id].run.size == 2)
    assert page.windows[run.id].people.index(1, 3).data() == "privacy"


def runs_people(n):
    from omnigram.broadcast import Recipient
    return [Recipient(i + 1) for i in range(n)]
