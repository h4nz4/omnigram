"""What the Accounts page is made of, besides the table's model (window.py): the key of states that is also the status
filter, the painted cells, and the panel on the right with the chosen account or accounts."""
from __future__ import annotations

from PySide6.QtCore import QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFontMetrics, QPainter
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QVBoxLayout,
    QWidget,
)

from omnigram import icons, theme
from omnigram.engine import job_kind
from omnigram.i18n import tr
from omnigram.store import Account

NAME, USED = 2, 12  # painted columns of window.COLUMNS
ACCOUNT = Qt.UserRole + 1  # model role carrying the Account itself
SHOWN_NAMES = 5

STATUS = {"active": "Active", "error": "Error", "cooldown": "Cooldown", "dead": "Dead", "unknown": "Unchecked"}

# Job kinds as the user knows them, shown through tr().
JOBS = {
    "broadcast": "Broadcast", "autopilot": "AI autopilot", "warmup": "Account warm-up", "funnel": "Funnel",
    "listen": "Listener", "watch": "Auto-comments & reactions", "online": "Online keeper", "dialogues": "Dialogues",
    "invite": "Inviter", "join": "Mass joining", "stories": "Mass story viewing", "forward": "Forwarder",
    "clone": "Chat / channel cloner", "chat": "Chat window", "bot": "Status bot",
}


def job_name(key: str) -> str:
    return tr(JOBS.get(job_kind(key), "Job"))


def literal(text: str) -> str:
    """Button text as it is: Qt reads "&" as a keyboard-shortcut marker."""
    return text.replace("&", "&&")


class CountButton(QPushButton):
    """A flat button with a number (or a word) at its right end."""

    def __init__(self, text: str, name: str, on_click=None, count_name: str = "navCount", **options):
        super().__init__(literal(text), objectName=name, **options)
        self.count = QLabel(objectName=count_name)
        self.count.setAttribute(Qt.WA_TransparentForMouseEvents)
        box = QHBoxLayout(self)
        box.setContentsMargins(0, 0, 11, 0)
        box.addStretch()
        box.addWidget(self.count)
        if on_click:
            self.clicked.connect(lambda _=False: on_click())

    def set_count(self, value):
        self.count.setText(str(value))
        self.setAccessibleName(f"{self.text().replace('&&', '&')} {value}".strip())
        self.updateGeometry()

    def sizeHint(self) -> QSize:
        hint, count = super().sizeHint(), self.count.sizeHint().width() if self.count.text() else 0
        return QSize(hint.width() + (count + 8 if count else 0), hint.height())

    minimumSizeHint = sizeHint


class StatusKey(QWidget):
    """The states with their symbols and numbers; the chosen one filters the table. A state no account is in is left
    out, unless it is the chosen one."""
    changed = Signal()

    def __init__(self):
        super().__init__()
        box = QHBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(2)
        self.group = QButtonGroup(self)
        self.buttons: dict[str | None, CountButton] = {}
        for value, text in ((None, "All"), *STATUS.items()):
            button = CountButton(tr(text), "key", self.changed.emit, "strong", checkable=True, checked=value is None)
            if value:
                button.setIcon(theme.mark(value))
            button.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
            self.group.addButton(button)
            self.buttons[value] = button
            box.addWidget(button)
        box.addStretch()

    def value(self) -> str | None:
        return next(value for value, button in self.buttons.items() if button.isChecked())

    def pick(self, value: str | None):
        self.buttons[value].setChecked(True)
        self.buttons[value].show()
        self.changed.emit()

    def set_counts(self, total: int, counts: dict[str, int]):
        for value, button in self.buttons.items():
            number = total if value is None else counts.get(value, 0)
            button.set_count(number)
            button.setVisible(bool(number) or value is None or button.isChecked())


class AccountDelegate(QStyledItemDelegate):
    """The name with the @username after it, and today's messages as a line of fixed length that fills up.

    `ticks`: a list where the ticked accounts are the ones an action touches, so with any ticked they are the filled
    rows and the highlighted one is only outlined (see MainWindow.targets)."""

    def __init__(self, parent=None, ticks: bool = True):
        super().__init__(parent)
        self.ticks = ticks
        self.strong, self.plain = theme.font(14, True), theme.font(14)

    def paint(self, painter: QPainter, option, index):
        ticked = index.data(TICKED) if self.ticks else None
        if ticked is None:
            self._cell(painter, option, index)
            return
        current = option.state & QStyle.State_Selected
        option = QStyleOptionViewItem(option)
        option.state &= ~QStyle.State_Selected
        painter.fillRect(option.rect, QColor(theme.SELECTED if ticked else theme.BG))  # over the view's own highlight
        self._cell(painter, option, index)
        if current:
            painter.setPen(QColor(theme.EDGE))
            painter.drawLine(option.rect.topLeft(), option.rect.topRight())
            painter.drawLine(option.rect.bottomLeft(), option.rect.bottomRight())

    def _cell(self, painter: QPainter, option, index):
        column = index.column()
        if column not in (NAME, USED):
            super().paint(painter, option, index)
            return
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        opt.text = ""
        opt.widget.style().drawControl(QStyle.CE_ItemViewItem, opt, painter, opt.widget)
        painter.save()
        rect = option.rect.adjusted(11, 0, -8, -1)
        (self._name if column == NAME else self._used)(painter, rect, index)
        painter.restore()

    def _name(self, painter, rect, index):
        account = index.data(ACCOUNT)
        metrics = QFontMetrics(self.strong)
        name = metrics.elidedText(account.name or account.phone or account.session, Qt.ElideRight, rect.width())
        painter.setFont(self.strong)
        painter.setPen(QColor(theme.TEXT))
        painter.drawText(rect, Qt.AlignVCenter | Qt.AlignLeft, name)
        left = rect.adjusted(metrics.horizontalAdvance(name) + 10, 0, 0, 0)
        whole = QFontMetrics(self.plain).horizontalAdvance(f"@{account.username}")
        if account.username and left.width() >= min(whole, 90):  # a few letters of it help nobody; there is a tooltip
            painter.setFont(self.plain)
            painter.setPen(QColor(theme.MUTED))
            painter.drawText(left, Qt.AlignVCenter | Qt.AlignLeft,
                             QFontMetrics(self.plain).elidedText(f"@{account.username}", Qt.ElideRight, left.width()))

    def _used(self, painter, rect, index):
        painter.setFont(self.plain)
        painter.setPen(QColor(theme.MUTED))
        if (use := index.data(ACCOUNT_USE)) is None:
            painter.drawText(rect, Qt.AlignVCenter | Qt.AlignLeft, "—")
            return
        used, limit = use
        full = used >= limit
        line = QRect(rect.left(), rect.center().y() - 1, 56, 4)
        painter.fillRect(line, QColor(theme.TRACK))
        painter.fillRect(QRect(line.topLeft(), QSize(round(line.width() * min(1, used / limit)), 4)),
                         QColor(theme.NEEDS_YOU if full else theme.TEXT))
        if full:
            painter.setPen(QColor(theme.NEEDS_YOU))
        painter.drawText(rect.adjusted(66, 0, 0, 0), Qt.AlignVCenter | Qt.AlignLeft, f"{used} / {limit}")


TICKED = Qt.UserRole + 3  # model role: is the account ticked; None while none is
ACCOUNT_USE = Qt.UserRole + 2  # model role: (messages sent in the last 24 h, the daily limit) or None


class AccountPanel(QFrame):
    """Whoever the next action will touch: one account, several, or, with none chosen, what needs attention and what
    is running. Rebuilt only when something it shows has changed, so the keyboard focus stays where it is."""

    def __init__(self, window):
        super().__init__(objectName="panel")
        self.window, self.shown = window, None
        self.progress: dict[str, QLabel] = {}  # job key -> how far it is
        self.setFixedWidth(320)
        self.scroll = QScrollArea(widgetResizable=True, frameShape=QFrame.NoFrame,
                                  horizontalScrollBarPolicy=Qt.ScrollBarAlwaysOff)
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.addWidget(self.scroll)

    def refresh(self):
        accounts, jobs = self.window.targets(), self.window.jobs()
        sessions = {a.session for a in accounts}
        if accounts:
            jobs = [job for job in jobs if job[1] in sessions]
            state = ([tuple(vars(a).values()) for a in accounts], jobs,
                     self.window.usage(accounts[0]) if len(accounts) == 1 else None)
        else:
            state = (self.window.attention(), jobs, bool(self.window.model.accounts))
        if state == self.shown:
            for key, label in self.progress.items():
                label.setText(self.window.job_progress(key))
                label.setVisible(bool(label.text()))
            return
        self.shown, self.progress = state, {}
        body = QWidget()
        self.box = QVBoxLayout(body)
        self.box.setContentsMargins(20, 24, 20, 20)
        self.box.setSpacing(8)
        if len(accounts) == 1:
            self._one(accounts[0], state[2])
        elif accounts:
            self._several(accounts)
        else:
            self._none(*state[::2])
        if jobs:
            self._jobs(jobs, bool(accounts))
        self.box.addStretch()
        self.scroll.setWidget(body)

    # ---- parts ------------------------------------------------------------------------------------------------

    def _button(self, text: str, on_click, name: str = "", icon: str = ""):
        button = QPushButton(literal(text), objectName=name)
        if icon:
            button.setIcon(icons.get(icon))
        button.clicked.connect(lambda _=False: on_click())
        self.box.addWidget(button)
        return button

    def _more(self):
        more = self._button(tr("More actions"), lambda: self.window.context_menu(at=more), "menu")
        more.setText(tr("More actions") + "…")

    def _one(self, account: Account, use):
        w = self.window
        title = QLabel(account.name or account.session, objectName="panelTitle", wordWrap=True, textFormat=Qt.PlainText)
        self.box.addWidget(title)
        contact = ", ".join(filter(None, (account.username and f"@{account.username}",
                                          account.phone and f"+{account.phone.lstrip('+')}")))
        self.box.addWidget(QLabel(contact, objectName="muted", wordWrap=True, textFormat=Qt.PlainText,
                                  textInteractionFlags=Qt.TextSelectableByMouse))
        limited = account.spam == "limited"
        rows = [
            (tr("Status"), tr(STATUS[account.status]), account.status),
            (tr("Spam check"), tr(account.spam) if account.spam else tr("not checked"), "limited" if limited else ""),
            (tr("Proxy"), w.proxy_name(account.proxy) if account.proxy else tr("No proxy"),
             "" if account.proxy else "direct"),
            (tr("Messages today"), tr("{} of {}", *use) if use else "", "limited" if use and use[0] >= use[1] else ""),
            (tr("Folder"), account.folder, ""),
            (tr("Roles"), account.roles, ""),
            (tr("Runs on"), tr("Server") if account.placement == "server" else tr("This computer"), ""),
        ]
        facts = QGridLayout(horizontalSpacing=8, verticalSpacing=8)
        facts.setContentsMargins(0, 8, 0, 8)
        facts.setColumnMinimumWidth(0, 104)
        facts.setColumnStretch(2, 1)
        for row, (label, value, state) in enumerate(r for r in rows if r[1]):
            facts.addWidget(QLabel(label, objectName="muted", wordWrap=True), row, 0, Qt.AlignTop)
            if state:
                facts.addWidget(QLabel(pixmap=theme.mark(state).pixmap(16, 16)), row, 1, Qt.AlignTop)
            facts.addWidget(QLabel(value, wordWrap=True, textFormat=Qt.PlainText), row, 2 if state else 1, 1,
                            1 if state else 2)
        self.box.addLayout(facts)
        healthy = account.status in ("active", "cooldown")
        chats, check = (tr("Open chats"), lambda: w.open_chats()), (tr("Check"), lambda: w.check(w.targets()))
        for i, (text, handler) in enumerate((chats, check) if healthy else (check, chats)):
            self._button(text, handler, "" if i else "primary")
        self._button(tr("New broadcast"), w.open_broadcast)
        self._button(tr("Account warm-up"), w.open_warmup)
        self._button(tr("AI autopilot"), w.open_autopilot)
        self._more()

    def _several(self, accounts: list[Account]):
        w = self.window
        self.box.addWidget(QLabel(tr("Chosen accounts: {}", len(accounts)), objectName="panelTitle", wordWrap=True))
        names = ", ".join(a.name or a.session for a in accounts[:SHOWN_NAMES])
        more = tr(" +{} more", len(accounts) - SHOWN_NAMES) if len(accounts) > SHOWN_NAMES else ""
        self.box.addWidget(QLabel(names + more, objectName="muted", wordWrap=True, textFormat=Qt.PlainText))
        self.box.addSpacing(8)
        self._button(tr("Check"), lambda: w.check(w.targets()), "primary")
        self._button(tr("Check for spam (@SpamBot)"), lambda: w.check_spam(w.targets()))
        self._button(tr("Account warm-up"), w.open_warmup)
        self._button(tr("AI autopilot"), w.open_autopilot)
        self._button(tr("Set proxy…"), lambda: w.edit_field("proxy"))
        self._button(tr("Set folder…"), lambda: w.edit_field("folder"))
        self._button(tr("Export…"), w.export)
        self._more()
        self._button(tr("Clear the choice"), w.clear_choice, "tool")

    def _none(self, attention: list[tuple[str, str, int, object]], any_accounts: bool):
        self.box.addWidget(QLabel(tr("Needs attention"), objectName="panelTitle"))
        if not any_accounts:
            self.box.addWidget(theme.muted(tr("Accounts with a problem show up here.")))
            return
        for state, text, count, show in attention:
            row = CountButton(text, "row", show, "strong", icon=theme.mark(state))
            row.set_count(count)
            self.box.addWidget(row)
        if not attention:
            self.box.addWidget(theme.muted(tr("No account needs attention.")))
        self.box.addSpacing(4)
        self.box.addWidget(theme.muted(tr("Select an account to see its details and actions. Tick several to act on them "
                                          "together.")))

    def _jobs(self, jobs: list[tuple[str, str, str]], one: bool):
        """`jobs`: (key, session, "local" | "server")."""
        self.box.addSpacing(16)
        self.box.addWidget(theme.heading(tr("Running now")))
        for key, session, _ in jobs[:6]:
            account = self.window.engine.account(session)
            who = "" if one and len(self.window.targets()) == 1 else account.name or session if account else ""
            row = QHBoxLayout()
            text = QLabel(f"{job_name(key)}" + (f", {who}" if who else ""), wordWrap=True, textFormat=Qt.PlainText)
            row.addWidget(QLabel(pixmap=theme.mark("running").pixmap(16, 16)), 0, Qt.AlignVCenter)
            words = QVBoxLayout()
            words.setSpacing(0)
            words.addWidget(text)
            self.progress[key] = QLabel(self.window.job_progress(key), objectName="muted")
            self.progress[key].setVisible(bool(self.progress[key].text()))
            words.addWidget(self.progress[key])
            row.addLayout(words, 1)
            stop = QPushButton(tr("Stop"), objectName="tool")
            stop.setAccessibleName(f"{tr('Stop')} {text.text()}")
            stop.clicked.connect(lambda _=False, k=key: self.window.stop_job(k))
            row.addWidget(stop)
            self.box.addLayout(row)
        if len(jobs) > 6:
            self._button(tr("All jobs ({})", len(jobs)), self.window.show_jobs, "tool")
