"""The Broadcasts page: every broadcast (runs.py) of the accounts here and on the server, and a window for each.

The job writes a run's file; the page holds its own copies and applies the same events to them (`run_event`), so one sent
message changes one row, however long the lists are. Of a run on the server the list has only the row (`runs.row_from`);
its window fetches the rest.
"""
from __future__ import annotations

import asyncio
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTableView,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from omnigram import icons, runs, theme
from omnigram.i18n import tr
from omnigram.runs import Run

RUN_COLUMNS = ("Account", "State", "Started", "Sent", "Failed", "Skipped", "Unclear", "Waiting", "Flood waits", "Note")
COUNTED = {3: "sent", 4: "failed", 5: "skipped", 6: "unclear", 7: "waiting"}
PERSON_COLUMNS = ("Recipient", "Name", "State", "Reason", "Time")


def when(at: float) -> str:
    return f"{datetime.fromtimestamp(at):%Y-%m-%d %H:%M}" if at else ""


class _Table(QAbstractTableModel):
    """Rows as text: `columns` are the headers, text(row, column) a cell."""
    columns: tuple[str, ...] = ()
    state_column = 0

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.columns)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        return tr(self.columns[section]) if orientation == Qt.Horizontal and role == Qt.DisplayRole else None

    def data(self, index, role=Qt.DisplayRole):
        if role in (Qt.DisplayRole, Qt.ToolTipRole):
            return self.text(index.row(), index.column())
        if role == Qt.DecorationRole and index.column() == self.state_column:
            return theme.mark(self.state(index.row()))
        return None

    def row_changed(self, row: int):
        self.dataChanged.emit(self.index(row, 0), self.index(row, len(self.columns) - 1))


class RunModel(_Table):
    columns, state_column = RUN_COLUMNS, 1

    def __init__(self, name_of):
        super().__init__()
        self.name_of = name_of  # session -> the account's name
        self.runs: list = []  # Run, or a row of the server's
        self.rows: dict[str, int] = {}

    def show(self, found: list):
        self.beginResetModel()
        self.runs, self.rows = found, {run.id: row for row, run in enumerate(found)}
        self.endResetModel()

    def run(self, run_id: str):
        return self.runs[self.rows[run_id]] if run_id in self.rows else None

    def put(self, run):
        row = self.rows[run.id]
        self.runs[row] = run
        self.row_changed(row)

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.runs)

    def state(self, row: int) -> str:
        return self.runs[row].state

    def text(self, row: int, column: int) -> str:
        run = self.runs[row]
        if column in COUNTED:  # someone being messaged right now is still waiting
            return str(run.counts[COUNTED[column]] + (run.counts["sending"] if column == 7 else 0))
        return {0: self.name_of(run.session), 1: tr(run.state), 2: when(run.started), 8: str(run.waits), 9: run.why}[column]


class PersonModel(_Table):
    columns, state_column = PERSON_COLUMNS, 2

    def __init__(self, run: Run):
        super().__init__()
        self.run = run

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.run.people)

    def state(self, row: int) -> str:
        return self.run.people[row].state

    def text(self, row: int, column: int) -> str:
        recipient, person = self.run.recipients[row], self.run.people[row]
        return (runs.label(recipient), recipient.context["name"], tr(person.state), person.why, when(person.at))[column]


def table(model: QAbstractTableModel, wide: int, widths: dict[int, int]) -> QTableView:
    """`wide`: the column that takes the rest; `widths`: at least this much for others (a translated title may need
    more)."""
    view = QTableView(selectionBehavior=QAbstractItemView.SelectRows, selectionMode=QAbstractItemView.SingleSelection,
                      editTriggers=QAbstractItemView.NoEditTriggers, showGrid=False, wordWrap=False)
    view.setModel(model)
    view.verticalHeader().hide()
    view.verticalHeader().setDefaultSectionSize(36)
    header = view.horizontalHeader()
    header.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    title = QFontMetrics(theme.font(12)).horizontalAdvance  # the headers' size in the stylesheet
    for column in range(model.columnCount()):
        view.setColumnWidth(column, max(widths.get(column, 0), title(tr(model.columns[column])) + 26))
    text = view.fontMetrics().horizontalAdvance
    names = {*runs.STATES, *runs.PERSON}
    view.setColumnWidth(model.state_column, max(text(tr(name)) for name in names) + 48)  # with the symbol before it
    for column, name in enumerate(model.columns):
        if name in ("Started", "Time"):
            view.setColumnWidth(column, text("2026-12-26 00:00") + 28)
    header.setMinimumSectionSize(40)
    header.setSectionResizeMode(wide, QHeaderView.Stretch)
    return view


class RunWindow(theme.Dialog):
    """One run: its message, who got it, its log, and what can be done with it."""

    def __init__(self, page: "RunsPage", run: Run):
        super().__init__(page.window)
        self.page, self.run = page, run
        self.setWindowTitle(tr("Broadcast — {}", f"{page.name_of(run.session)}, {when(run.started)}"))
        self.resize(760, 620)
        self.state, self.mark = QLabel(wordWrap=True), QLabel()
        self.why = QLabel(objectName="muted", wordWrap=True)
        source = QLabel(tr("Recipients: {}", run.source), objectName="muted", wordWrap=True)
        source.setVisible(bool(run.source))
        message = QPlainTextEdit(run.template, readOnly=True)
        message.setFixedHeight(110)
        self.people = PersonModel(run)
        self.log = QPlainTextEdit(readOnly=True, objectName="log")
        self.tabs = QTabWidget()
        self.tabs.addTab(table(self.people, 3, {0: 150, 1: 130, 2: 140, 4: 150}), tr("Recipients"))
        self.tabs.addTab(self.log, tr("Log"))
        buttons = QHBoxLayout()
        self.go = QPushButton(icons.get("play", theme.ON_ACCENT), tr("Continue"), objectName="primary")
        self.stop = QPushButton(tr("Stop"))
        self.remove = QPushButton(icons.get("trash", theme.BAD), tr("Delete…"), objectName="danger")
        for button, handler in ((self.go, self.on_continue), (self.stop, self.on_stop),
                                (QPushButton(tr("Export results…")), self.export_results),
                                (QPushButton(tr("Export log…")), self.export_log), (self.remove, self.on_delete)):
            button.clicked.connect(handler)
            buttons.addWidget(button)
        buttons.addStretch()
        layout = QVBoxLayout(self)
        head = QHBoxLayout()
        head.addWidget(self.mark)
        head.addWidget(self.state, 1)
        layout.addLayout(head)
        for widget in (self.why, source, message):
            layout.addWidget(widget)
        layout.addWidget(self.tabs, 1)
        layout.addLayout(buttons)
        self.show_run(run)

    def show_run(self, run: Run):
        """Show this copy of the run, from its beginning."""
        self.people.beginResetModel()
        self.run = self.people.run = run
        self.people.endResetModel()
        self.log.setPlainText("\n".join(run.log))
        self.refresh()

    def on_event(self, event: dict):
        """`event` has just been applied to the run."""
        if "i" in event:
            self.people.row_changed(event["i"])
        if event["e"] != "sending":
            self.log.appendPlainText(self.run.log[-1])
        self.refresh()

    def refresh(self):
        running, reachable = self.page.running(self.run), self.page.reachable(self.run)
        why = self.run.why if reachable else tr("The server isn't connected: this is what was known last.")
        self.mark.setPixmap(theme.mark(self.run.state).pixmap(16, 16))
        self.state.setText(f"<b>{tr(self.run.state)}</b> · {self.run.summary()}")
        self.why.setText(why)
        self.why.setVisible(bool(why))
        self.stop.setEnabled(reachable and running)
        self.remove.setEnabled(reachable and not running)
        self.go.setEnabled(reachable and not running and self.run.state != "finished"
                           and self.page.window.engine.account(self.run.session) is not None)

    def on_continue(self):
        self.page.window.continue_broadcast(self.run)

    def on_stop(self):
        self.page.window.stop_task(f"broadcast/{self.run.session}")

    def _export(self, title: str, name: str, kind: str, text: str, encoding: str):
        path, _ = QFileDialog.getSaveFileName(self, title, name, kind)
        if path:
            Path(path).write_text(text, encoding)
            self.page.window.log(tr("✓ saved {}", path))

    def export_results(self):
        self._export(tr("Export results"), f"{self.run.id}.csv", "CSV (*.csv)", runs.results_csv(self.run),
                     "utf-8-sig")  # with a mark, or Excel garbles names that aren't English

    def export_log(self):
        self._export(tr("Export log"), f"{self.run.id}.txt", tr("Text (*.txt)"), "\n".join(self.run.log) + "\n", "utf-8")

    def on_delete(self):
        if QMessageBox.question(self, tr("Delete broadcast"), tr(
                "Delete this broadcast of {}? Its message, the results of {} recipients and its log are removed. "
                "This can't be undone.", when(self.run.started), len(self.run.people))) != QMessageBox.Yes:
            return
        if self.page.running(self.run):  # it was continued while the question was open
            return
        if self.page.on_server(self.run):
            self.page.window.run(self.page.window.remote.delete_run(self.run.id), self.on_deleted)
            return
        runs.delete(self.run.path)
        self.close()
        self.page.reload()

    def on_deleted(self, future):
        if e := future.exception():
            QMessageBox.warning(self, tr("Delete broadcast"), str(e))
        else:
            self.close()
        self.page.reload()


class RunsPage(QWidget):
    def __init__(self, window):
        super().__init__(objectName="page")
        self.window = window
        self.windows: dict[str, RunWindow] = {}
        self.loaded = self.loading = self.again = False
        self.early: list[dict] = []  # events that arrived while the files were being read
        self.wanted = ""  # a run to open once it is loaded
        self.active: set[str] = set()  # the server's runs going on when the list was read
        self.online = False  # whether the server was connected then
        self.model = RunModel(self.name_of)
        self.view = table(self.model, 9, {0: 120, 1: 130, 2: 140})
        self.view.activated.connect(lambda index: self.open(self.model.runs[index.row()].id))
        self.empty = QLabel(tr("No broadcasts yet. Start one with New broadcast: it is saved here with a result for every recipient, and "
                               "can be stopped and continued."), objectName="muted", wordWrap=True)
        self.empty.hide()
        self.server = QLabel(objectName="muted", wordWrap=True)
        self.problem = QLabel(objectName="muted", wordWrap=True)
        new = QPushButton(tr("New broadcast"), objectName="primary")
        new.clicked.connect(lambda: window.open_broadcast())
        show = QPushButton(tr("Open"), enabled=False)
        self.view.selectionModel().selectionChanged.connect(
            lambda *_: show.setEnabled(self.view.selectionModel().hasSelection()))
        self.model.modelReset.connect(lambda: show.setEnabled(False))
        show.clicked.connect(lambda: [self.open(self.model.runs[i.row()].id)
                                      for i in self.view.selectionModel().selectedRows()])
        top = QHBoxLayout()
        top.setSpacing(10)
        top.addWidget(QLabel(tr("Broadcasts"), objectName="pageTitle"))
        top.addStretch()
        top.addWidget(show)
        top.addWidget(new)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 16)
        layout.setSpacing(12)
        layout.addLayout(top)
        for label in (self.server, self.problem, self.empty):
            layout.addWidget(label)
        layout.addWidget(self.view, 1)
        layout.addStretch()  # keeps the text at the top while there is no table

    def name_of(self, session: str) -> str:
        account = self.window.engine.account(session)
        return account.name if account and account.name else session

    def on_server(self, run) -> bool:
        account = self.window.engine.account(run.session)
        return account is not None and account.placement == "server"

    def reachable(self, run) -> bool:
        return not self.on_server(run) or self.window.remote.state == "online"

    def running(self, run) -> bool:
        if self.on_server(run):
            return run.id in self.active and f"broadcast/{run.session}" in self.window.remote.jobs
        return run.id in self.window.engine.active_runs()

    # ---- reading the runs, off the GUI thread -----------------------------------------------------------------

    def reload(self, wanted: str = ""):
        self.wanted = wanted or self.wanted
        if self.loading:
            self.again = True
            return
        self.loading, self.early = True, []
        self.online = self.window.remote.state == "online"
        self.window.run(self._read({a.session for a in self.window.model.accounts if a.placement == "server"}),
                        self.on_loaded)

    async def _read(self, away: set[str]) -> tuple[list, list[str], set[str], str]:
        """(runs, files that can't be read, the server's running ones, why the server's are missing). `away`: the
        accounts on the server; a file of theirs here is a new run on its way there."""
        engine, remote = self.window.engine, self.window.remote
        found, broken = await asyncio.to_thread(runs.load_all, engine.root, engine.active_runs())
        found = [run for run in found if run.session not in away]
        if not away:
            return found, broken, set(), ""
        if not self.online:
            return found, broken, set(), tr("the server isn't connected")
        try:
            there = await remote.list_runs()
        except Exception as e:
            return found, broken, set(), str(e) or type(e).__name__
        found += map(runs.row_from, there["runs"])
        return (sorted(found, key=lambda run: run.started, reverse=True), broken + there["broken"],
                set(there["running"]), "")

    def on_loaded(self, future):
        self.loading, self.loaded = False, True
        try:
            found, broken, self.active, missing = future.result()
        except OSError as e:
            self.problem.setText(f"✗ {e}")
            return
        self.model.show(found)
        for payload in self.early:
            self.on_event(payload)
        self.problem.setText(tr("Can't be read: {}", ", ".join(broken)) if broken else "")
        self.problem.setVisible(bool(broken))
        self.empty.setVisible(not found and not missing)
        self.view.setVisible(bool(found))
        self.server.setText(tr("Broadcasts of accounts on the server can't be shown right now: {}", missing))
        self.server.setVisible(bool(missing))
        for run_id, window in list(self.windows.items()):
            run = self.model.run(run_id)
            if isinstance(run, Run):
                window.show_run(run)
            elif run is None and not (missing and self.on_server(window.run)):  # deleted
                window.close()
            else:
                window.refresh()
                if run and (run.size, run.state) != (window.run.size, window.run.state):
                    self.fetch(run_id)
        if self.again:
            self.again = False
            self.reload()
            return
        wanted, self.wanted = self.wanted, ""
        if self.model.run(wanted):
            self.open(wanted)

    def fetch(self, run_id: str):
        """All of a run on the server, for its window."""
        self.window.run(self.window.remote.get_run(run_id), lambda future: self.on_fetched(run_id, future))

    def on_fetched(self, run_id: str, future):
        if e := future.exception():
            self.window.log(tr("✗ broadcast not loaded: {}", e))
            return
        run, known = future.result(), self.model.run(run_id)
        if known is None or isinstance(known, Run):  # deleted or moved here meanwhile
            return
        if window := self.windows.get(run_id):
            window.show_run(run)
        else:
            self._show(run)
        if known.size > run.size:  # more happened while it was on its way
            self.fetch(run_id)

    # ---- following ----------------------------------------------------------------------------------------------

    def on_event(self, payload: dict):
        """A run_event. Each has its number, so a copy that was read meanwhile takes only what it doesn't have."""
        if self.loading:
            self.early.append(payload)
        run = self.model.run(payload["run"])
        if run is None or payload["n"] <= run.size:
            return
        window = self.windows.get(run.id)
        if not isinstance(run, Run):  # the server's
            self.model.put(runs.row_from(payload["row"]))
            if window is None or payload["n"] <= window.run.size:
                return
            run = window.run
            if payload["n"] > run.size + 1:
                self.fetch(run.id)
                return
        elif payload["n"] > run.size + 1:
            self.reload()
            return
        run.apply(payload["event"])
        self.model.row_changed(self.model.rows[run.id])
        if window:
            window.on_event(payload["event"])

    def on_job(self, key: str):
        """A job started or ended: a run's buttons follow, and a new run appears."""
        if self.loaded and key.startswith("broadcast/"):
            self.reload()

    def on_connection(self):
        """The server connected, or is gone. Every failed attempt to reconnect says so again."""
        if self.loaded and (self.window.remote.state == "online") != self.online:
            self.reload()

    # ---- windows ------------------------------------------------------------------------------------------------

    def open(self, run_id: str):
        run = self.model.run(run_id)
        if run_id in self.windows or isinstance(run, Run):
            self._show(run)
        else:
            self.window.statusBar().showMessage(tr("Loading…"), 3000)
            self.fetch(run_id)

    def _show(self, run):
        if run.id not in self.windows:
            window = self.windows[run.id] = RunWindow(self, run)
            window.finished.connect(lambda: (self.windows.pop(run.id, None), window.deleteLater()))
        self.windows[run.id].show()
        self.windows[run.id].raise_()
