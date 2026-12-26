"""The smaller pages of the main window: Chats, Jobs, Statistics and All tools. Each gets the MainWindow and has a
refresh() that is called when the page is shown and when what it shows may have changed."""
from __future__ import annotations

from collections import Counter

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QTableView,
    QTableWidget,
    QTableWidgetItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from omnigram import icons, theme
from omnigram.accounts_page import NAME, STATUS, AccountDelegate, job_name, literal
from omnigram.i18n import tr

MARGINS = (24, 20, 24, 16)


def header(title: str, *buttons: QWidget) -> QHBoxLayout:
    row = QHBoxLayout()
    row.setSpacing(10)
    row.addWidget(QLabel(title, objectName="pageTitle"))
    row.addStretch()
    for button in buttons:
        row.addWidget(button)
    return row


def scrolled(body: QWidget) -> QScrollArea:
    body.setObjectName("page")
    area = QScrollArea(widgetResizable=True, frameShape=QFrame.NoFrame, objectName="page")
    area.setWidget(body)
    return area


class ChatsPage(QWidget):
    """Pick an account and open its chat window. The list is another view on the Accounts page's model."""
    SHOWN = (5, NAME, 4)  # status, account, phone of window.COLUMNS, in this order

    def __init__(self, window, account_filter):
        super().__init__(objectName="page")
        self.window, self.filter = window, account_filter
        self.filter.setSourceModel(window.model)
        self.filter.setSortRole(Qt.UserRole)
        self.open_button = QPushButton(tr("Open chats"), objectName="primary", enabled=False)
        self.open_button.clicked.connect(self.open)
        autopilot = QPushButton(tr("AI autopilot"))
        autopilot.clicked.connect(self.autopilot)
        self.search = QLineEdit(placeholderText=tr("Search by name, username or phone"), clearButtonEnabled=True)
        self.search.textChanged.connect(lambda text: self.filter.set(text, {}))
        self.table = QTableView(sortingEnabled=True, showGrid=False, wordWrap=False,
                                selectionBehavior=QAbstractItemView.SelectRows,
                                selectionMode=QAbstractItemView.SingleSelection)
        self.table.setModel(self.filter)
        self.table.setItemDelegate(AccountDelegate(self.table, ticks=False))
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(38)
        head = self.table.horizontalHeader()
        for column in range(window.model.columnCount()):
            self.table.setColumnHidden(column, column not in self.SHOWN)
        for place, column in enumerate(self.SHOWN):
            head.moveSection(head.visualIndex(column), place)
        head.setSectionResizeMode(NAME, QHeaderView.Stretch)
        head.resizeSection(5, 150)
        head.resizeSection(4, 180)
        self.table.sortByColumn(NAME, Qt.AscendingOrder)
        self.table.activated.connect(lambda _: self.open())
        self.table.selectionModel().selectionChanged.connect(
            lambda *_: self.open_button.setEnabled(self.table.selectionModel().hasSelection()))
        window.model.modelReset.connect(lambda: self.open_button.setEnabled(False))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(*MARGINS)
        layout.setSpacing(12)
        layout.addLayout(header(tr("Chats"), autopilot, self.open_button))
        layout.addWidget(theme.muted(tr("Every account has its own chat window. Pick one to read and answer its chats.")))
        layout.addWidget(self.search)
        layout.addWidget(self.table, 1)

    def chosen(self):
        rows = self.table.selectionModel().selectedRows(NAME)
        return self.window.model.accounts[self.filter.mapToSource(rows[0]).row()] if rows else None

    def open(self):
        if account := self.chosen():
            self.window.open_chats(account)

    def autopilot(self):
        account = self.chosen()
        self.window.open_autopilot([account] if account else None)


class JobsPage(QWidget):
    """Everything that is running, here and on the server."""

    def __init__(self, window):
        super().__init__(objectName="page")
        self.window, self.keys = window, None
        statistics = QPushButton(tr("Statistics"))
        statistics.clicked.connect(window.show_dashboard)
        self.stop = QPushButton(tr("Stop selected"), objectName="danger", enabled=False)
        self.stop.clicked.connect(self.on_stop)
        self.table = QTableWidget(0, 4, showGrid=False, wordWrap=False)
        self.table.setHorizontalHeaderLabels([tr("Job"), tr("Account"), tr("Progress"), tr("Runs on")])
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(38)
        head = self.table.horizontalHeader()
        head.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        head.setSectionResizeMode(1, QHeaderView.Stretch)
        head.resizeSection(0, 280)
        head.resizeSection(2, 160)
        head.resizeSection(3, 180)
        self.table.itemSelectionChanged.connect(lambda: self.stop.setEnabled(bool(self.table.selectedItems())))
        self.empty = theme.muted(tr("Nothing is running. Broadcasts, warm-ups, the AI autopilot, funnels and listeners "
                                    "show up here while they work, and can be stopped here."))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(*MARGINS)
        layout.setSpacing(12)
        layout.addLayout(header(tr("Jobs"), statistics, self.stop))
        layout.addWidget(self.empty)
        layout.addWidget(self.table, 1)
        layout.addStretch()  # keeps the text at the top while there is no table

    def refresh(self):
        jobs = self.window.jobs()
        if jobs == self.keys:  # keep the selection
            for row, (key, *_) in enumerate(jobs):
                self.table.item(row, 2).setText(self.window.job_progress(key))
            return
        self.keys = jobs
        self.empty.setVisible(not jobs)
        self.table.setVisible(bool(jobs))
        self.table.clearSelection()
        self.table.setRowCount(len(jobs))
        for row, (key, session, where) in enumerate(jobs):
            account = self.window.engine.account(session) if session else None
            first = QTableWidgetItem(theme.mark("running"), job_name(key))
            first.setData(Qt.UserRole, key)
            name = (account.name or session) if account else session or "—"
            for column, cell in enumerate((first, QTableWidgetItem(name),
                                           QTableWidgetItem(self.window.job_progress(key)),
                                           QTableWidgetItem(tr("Server") if where == "server" else tr("This computer")))):
                self.table.setItem(row, column, cell)

    def on_stop(self):
        for index in self.table.selectionModel().selectedRows(0):
            self.window.stop_job(index.data(Qt.UserRole))


class StatisticsPage(QScrollArea):
    """Counts by status, spam, country, folder and proxy, and the work done since the start."""

    def __init__(self, window):
        super().__init__(widgetResizable=True, frameShape=QFrame.NoFrame, objectName="page")
        self.window, self.shown = window, None

    def refresh(self):
        shown = (len(self.window.model.accounts), self.window.engine.summary())
        if shown == self.shown:
            return
        self.shown = shown
        body = QWidget(objectName="page")
        layout = QVBoxLayout(body)
        layout.setContentsMargins(*MARGINS)
        layout.setSpacing(12)
        layout.addLayout(header(tr("Statistics")))
        layout.addWidget(theme.muted(tr("Accounts: {}", shown[0])))
        columns = QHBoxLayout()
        columns.setSpacing(48)
        stacks = [QVBoxLayout() for _ in range(3)]
        for stack in stacks:
            stack.setSpacing(6)
            columns.addLayout(stack, 1)
        for i, (title, rows) in enumerate(shown[1]):
            stack = stacks[i % 3]
            stack.addSpacing(16)
            stack.addWidget(theme.heading(title))
            grid = QGridLayout(horizontalSpacing=12, verticalSpacing=6)
            grid.setColumnStretch(1, 1)
            if not i:  # the states as everywhere else: with their symbols and names
                counts = Counter(a.status for a in self.window.model.accounts)
                states = [state for state in STATUS if counts[state]]
                rows = [(tr(STATUS[state]), counts[state]) for state in states]
                for row, state in enumerate(states):
                    grid.addWidget(QLabel(pixmap=theme.mark(state).pixmap(16, 16)), row, 0)
            for row, (label, value) in enumerate(rows):
                text = QLabel(str(label), objectName="muted", wordWrap=True, textFormat=Qt.PlainText)
                grid.addWidget(text, row, 0 if i else 1, 1, 2 if i else 1)
                grid.addWidget(QLabel(str(value), objectName="strong"), row, 2, Qt.AlignRight)
            stack.addLayout(grid)
        for stack in stacks:
            stack.addStretch()
        layout.addLayout(columns)
        layout.addStretch()
        self.setWidget(body)


class ToolsPage(QWidget):
    """Every function by category, with a search and a pin that puts it in the sidebar."""

    def __init__(self, window, categories):
        super().__init__(objectName="page")
        self.window = window
        self.search = QLineEdit(placeholderText=tr("Search functions…"), clearButtonEnabled=True)
        self.search.addAction(icons.get("search", theme.MUTED), QLineEdit.LeadingPosition)
        self.search.textChanged.connect(self.filter)
        self.search.returnPressed.connect(self.run_first)
        self.target = theme.muted()
        self.nothing = theme.muted()
        self.nothing.hide()
        self.groups: list[tuple[QWidget, list[tuple[str, QWidget, QPushButton]]]] = []
        self.pins: dict[str, QToolButton] = {}
        body = QWidget()
        self.columns = QGridLayout(body, horizontalSpacing=32, verticalSpacing=0)
        self.columns.setContentsMargins(0, 8, 8, 0)
        for category, items in categories:
            group = QWidget()
            box = QVBoxLayout(group)
            box.setContentsMargins(0, 0, 0, 24)
            box.setSpacing(0)
            title = theme.heading(tr(category))
            title.setContentsMargins(9, 0, 0, 6)
            box.addWidget(title)
            rows = []
            for item_id, label, icon, handler in items:
                row = QWidget()
                line = QHBoxLayout(row)
                line.setContentsMargins(0, 0, 0, 0)
                line.setSpacing(0)
                button = QPushButton(icons.get(icon, theme.MUTED), literal(tr(label)), objectName="tool")
                button.clicked.connect(lambda _=False, h=handler: h(window))
                pin = self.pins[item_id] = QToolButton(objectName="pin", checkable=True)
                pin.clicked.connect(lambda _=False, i=item_id: window.toggle_favorite(i))
                line.addWidget(button, 1)
                line.addWidget(pin)
                box.addWidget(row)
                rows.append((tr(label).lower(), row, button))
            self.groups.append((group, rows))
        self.count = 0
        self.scroll = scrolled(body)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(*MARGINS)
        layout.setSpacing(12)
        layout.addLayout(header(tr("All tools")))
        layout.addWidget(self.target)
        layout.addWidget(self.search)
        layout.addWidget(self.nothing)
        layout.addWidget(self.scroll, 1)

    def refresh(self):
        accounts, names = self.window.targets(), []
        names = [a.name or a.session for a in accounts[:3]]
        more = tr(" +{} more", len(accounts) - 3) if len(accounts) > 3 else ""
        self.target.setText(tr("Works on: {}", ", ".join(names) + more) if accounts else
                            tr("No account is chosen. Most tools need one: select it on the Accounts page first."))
        self.show_pins()

    def show_pins(self):
        pinned = self.window.favorites()
        for item_id, pin in self.pins.items():
            on = item_id in pinned
            pin.setChecked(on)
            pin.setIcon(icons.get("star", theme.ACCENT if on else theme.OFF))
            pin.setToolTip(tr("Remove from the sidebar") if on else tr("Pin to the sidebar"))
            pin.setAccessibleName(pin.toolTip())

    def filter(self, text: str):
        text, found = text.strip().lower(), 0
        for group, rows in self.groups:
            hits = 0
            for label, row, _ in rows:
                match = text in label
                row.setVisible(match)
                hits += match
            group.setVisible(bool(hits))
            found += hits
        self.nothing.setText(tr("No function is called “{}”.", self.search.text().strip()))
        self.nothing.setVisible(not found)

    def run_first(self):
        """Enter opens the only match."""
        matches = [button for _, rows in self.groups for label, _, button in rows
                   if self.search.text().strip().lower() in label]
        if len(matches) == 1:
            matches[0].click()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        widest = max(group.sizeHint().width() for group, _ in self.groups) + self.columns.horizontalSpacing()
        count = max(1, min(4, (self.scroll.width() - 16) // widest))
        if count == self.count:
            return
        for column in range(self.count):
            self.columns.setColumnStretch(column, 0)
        self.count = count
        stacks: list[list[QWidget]] = [[] for _ in range(count)]
        heights = [0] * count
        for group, rows in self.groups:  # each group goes to the shortest column
            column = heights.index(min(heights))
            stacks[column].append(group)
            heights[column] += len(rows) + 2
        while item := self.columns.takeAt(0):
            if holder := item.widget():
                for group, _ in self.groups:
                    group.setParent(None) if group.parent() is holder else None
                holder.deleteLater()
        for column, groups in enumerate(stacks):
            holder = QWidget()
            box = QVBoxLayout(holder)
            box.setContentsMargins(0, 0, 0, 0)
            box.setSpacing(0)
            for group in groups:
                box.addWidget(group)
            box.addStretch()
            self.columns.addWidget(holder, 0, column)
            self.columns.setColumnStretch(column, 1)
        self.filter(self.search.text())
