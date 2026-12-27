"""Mailing dialogs: template CRUD, broadcast, auto-posting, auto-comments/reactions, comment now.

Every dialog takes the MainWindow and (except TemplatesDialog) an already-vetted Account. Pure
helpers (parsing pasted text, formatting the plan estimate) live at module level so they are
tested in tests/test_mailing_dialogs.py; the classes only wire widgets to window.run/start_task.
"""
from __future__ import annotations

import asyncio
import re
from collections.abc import Iterable
from datetime import datetime, timedelta
from random import Random

from PySide6.QtCore import QDateTime, Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateTimeEdit,
    QFormLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
)

from omnigram import broadcast, icons, limits, runs, telegram, theme
from omnigram.i18n import tr
from omnigram.limits_page import load_pace
from omnigram.parser import parse_filter, read_summary
from omnigram.store import Account
from omnigram.templates import render, validate


# Sample values for the live preview: every snippet the dialogs insert resolves here.
PREVIEW_CONTEXT = {"first_name": "Anna", "last_name": "Smith", "name": "Anna Smith", "username": "anna",
                   "phone": "+12025550143", "id": 100000001}
SNIPPETS = ("{first_name}", "{last_name}", "{username}", "{phone}", "{rand: a | b}")
_SEPARATOR = re.compile(r"(?m)^[ \t]*-{3,}[ \t]*$")


def split_posts(text: str) -> list[str]:
    """A body of posts separated by lines of '---': trim each post, drop empty ones."""
    return [chunk.strip() for chunk in _SEPARATOR.split(text or "") if chunk.strip()]


def comment_texts(text: str) -> list[str]:
    """Comment alternatives, one per line, trimmed; empty list means "no comments"."""
    return [line.strip() for line in (text or "").splitlines() if line.strip()]


def targets_text(recipients: Iterable[broadcast.Recipient]) -> str:
    """The paste-back form of an audience: one '@username' per line, or the numeric id when there is none."""
    return "\n".join(f"@{r.username}" if r.username else str(r.id) for r in recipients)


def to_recipients(users: Iterable[dict]) -> list[broadcast.Recipient]:
    """telegram.parse_participants dicts -> Recipients, carrying the bot/deleted flags parse_filter reads."""
    out = []
    for u in users:
        recipient = broadcast.Recipient(id=u["id"], first_name=u.get("first_name", ""),
                                        last_name=u.get("last_name", ""), username=u.get("username", ""),
                                        phone=u.get("phone", ""))
        recipient.bot, recipient.deleted = bool(u.get("bot")), bool(u.get("deleted"))
        out.append(recipient)
    return out


def fill_chats(combo: QComboBox, chats: Iterable[tuple[int, str]], placeholder: str):
    """(id, label) chats -> combo entries; an empty list shows `placeholder` instead of a silent blank."""
    combo.clear()
    for chat_id, label in chats:
        combo.addItem(label, chat_id)
    if not chats:
        combo.addItem(placeholder)


def muted(text: str) -> QLabel:
    """A dim hint label (the QSS styles #muted)."""
    return QLabel(text, objectName="muted")


def row(*widgets) -> QHBoxLayout:
    """One left-aligned horizontal row of widgets."""
    layout = QHBoxLayout()
    for widget in widgets:
        layout.addWidget(widget)
    layout.addStretch()
    return layout


class TemplatesDialog(theme.Dialog):
    """Message templates on disk: pick one on the left, edit it with a live preview on the right."""

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.setWindowTitle(tr("Message templates"))
        self.setMinimumSize(640, 420)
        self.templates: dict[str, str] = {}

        self.list = QListWidget()
        self.list.currentTextChanged.connect(self.on_pick)
        self.name = QLineEdit(placeholderText=tr("template name"))
        self.name.textChanged.connect(self.refresh)
        self.editor = QPlainTextEdit(placeholderText=tr("message text"))
        self.editor.textChanged.connect(self.refresh)
        self.preview = muted("")
        self.preview.setWordWrap(True)
        self.problems = muted("")
        self.problems.setWordWrap(True)
        self.save = QPushButton(tr("Save"), objectName="primary")
        self.save.clicked.connect(self.on_save)

        actions = QHBoxLayout()
        for text, icon, name, handler in [(tr("New"), "plus", "", self.on_new),
                                          (tr("Delete"), "trash", "danger", self.on_delete)]:
            button = QPushButton(icons.get(icon), text, objectName=name)
            button.clicked.connect(handler)
            actions.addWidget(button)
        actions.addStretch()
        actions.addWidget(self.save)
        snippets = QHBoxLayout()
        for snippet in SNIPPETS:
            button = QPushButton(snippet, toolTip=tr("insert {} at the cursor", snippet))
            button.clicked.connect(lambda _, s=snippet: self.insert(s))
            snippets.addWidget(button)
        snippets.addStretch()

        side = QVBoxLayout()
        side.addWidget(self.name)
        side.addWidget(self.editor, 1)
        side.addLayout(snippets)
        side.addWidget(self.preview)
        side.addWidget(self.problems)
        columns = QHBoxLayout()
        columns.addWidget(self.list, 1)
        columns.addLayout(side, 2)
        layout = QVBoxLayout(self)
        layout.addLayout(columns, 1)
        layout.addLayout(actions)
        self.reload()

    def reload(self, select: str = ""):
        self.templates = self.window.template_store.load()
        self.list.clear()
        self.list.addItems(list(self.templates))
        if select:
            matches = self.list.findItems(select, Qt.MatchExactly)
            if matches:
                self.list.setCurrentItem(matches[0])

    def on_pick(self, name: str):
        self.name.setText(name)
        self.editor.setPlainText(self.templates.get(name, ""))

    def on_new(self):
        self.list.setCurrentItem(None)
        self.name.clear()
        self.editor.clear()

    def insert(self, snippet: str):
        self.editor.insertPlainText(snippet)
        self.editor.setFocus()

    def refresh(self):
        text = self.editor.toPlainText()
        self.preview.setText(tr("Preview: ") + render(text, PREVIEW_CONTEXT, seed=Random(0)) if text.strip()
                             else tr("Preview: nothing to show yet"))
        problems = validate(text)
        self.problems.setText(" · ".join(problems))
        self.save.setEnabled(bool(self.name.text().strip()) and not problems)

    def on_save(self):
        name = self.name.text().strip()
        if not name:
            QMessageBox.information(self, tr("Templates"), tr("Give the template a name first."))
            return
        self.window.template_store.upsert(name, self.editor.toPlainText())
        self.window.log(tr("✓ template '{}' saved", name))
        self.reload(select=name)

    def on_delete(self):
        name = self.name.text().strip()
        if name not in self.templates:
            return
        self.window.template_store.remove(name)
        self.window.log(tr("✓ template '{}' deleted", name))
        self.reload()
        self.on_new()


# Shown through tr(). telegram._Audience is what enforces it.
RULE = ("Only people who know this account get the message: they wrote to it, are a mutual contact, or are in a group or "
        "channel it administers. Everyone else is skipped, and so are bots and people who opted out by answering "
        "just “stop”.")


class BroadcastDialog(theme.Dialog):
    """One-off mailing: paste or collect recipients, write the text, pace the sends, start/stop the job."""

    def __init__(self, window, account: Account):
        super().__init__(window)
        self.window, self.account = window, account
        self.key = f"broadcast/{account.session}"
        self.chats: list[tuple[int, str]] = []
        self.source = ""  # where recipients were last collected, and who: the box holds only their @usernames or ids
        self.members = False  # they are members of a chat the account administers
        self.known: dict[str, broadcast.Recipient] = {}
        self.setWindowTitle(tr("Broadcast — {}", account.name or account.session))
        self.setMinimumSize(560, 620)

        self.recipients = QPlainTextEdit(placeholderText=tr("@username or numeric id, one per line; '#…' ignored"))
        self.limit = QSpinBox(minimum=0, maximum=100000, value=0, specialValueText=tr("all"))
        self.keyword = QLineEdit(placeholderText=tr("keyword in name/username"))
        self.require_username = QCheckBox(tr("only users with a @username"))
        self.collect = QPushButton(tr("Members of my chats…"), enabled=False)
        self.collect.setToolTip(tr("Groups and channels this account created or administers"))
        self.collect.clicked.connect(self.on_collect)
        self.writers = QPushButton(tr("People who wrote first"))
        self.writers.clicked.connect(self.on_writers)
        self.skip_messaged = QCheckBox(tr("skip people who already got a broadcast from this account"))

        self.template_box = QComboBox()
        self.template_box.addItems(self.window.template_store.load())
        self.template_box.currentTextChanged.connect(self.on_template)
        self.template = QPlainTextEdit(placeholderText=tr("message text; {first_name}, {rand: a | b}, \\n"))
        self.template.setFixedHeight(130)
        self.preview = QPushButton(tr("Preview"))
        self.preview.clicked.connect(self.on_preview)

        self.pace: limits.Pace | None = None  # what the account has used, once loaded
        self.was_running = False
        self.recipients.textChanged.connect(self.schedule_preview)
        self._preview_soon = QTimer(self, singleShot=True, interval=200)  # coalesce keystrokes
        self._preview_soon.timeout.connect(self.refresh_preview)

        self.estimate = QLabel(objectName="muted", wordWrap=True)
        self.start = QPushButton(tr("Start"), objectName="primary")
        self.start.clicked.connect(self.on_start)
        self.stop = QPushButton(tr("Stop"))
        self.stop.clicked.connect(self.on_stop)

        form = QFormLayout()
        form.addRow(tr("Recipients"), self.recipients)
        form.addRow("", QLabel(tr(RULE), objectName="muted", wordWrap=True))
        form.addRow(tr("Collect"), row(self.collect, muted(tr("members to read")), self.limit, self.writers))
        form.addRow(tr("Filter"), row(self.keyword, self.require_username))
        form.addRow("", self.skip_messaged)
        form.addRow(tr("Template"), row(self.template_box, self.preview))
        form.addRow(tr("Text"), self.template)
        form.addRow(tr("Limits"), self.estimate)
        form.addRow(muted(tr("The pace is set on the Limits page.")))
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addLayout(row(self.start, self.stop))
        self._tick = QTimer(self, interval=1000)  # the job ends on its own; poll so the buttons catch up
        self._tick.timeout.connect(self.refresh)
        self._tick.start()
        self.refresh()
        self.load_pace()
        window.run(window.call(account, telegram.dialogs, "admin"), self.on_chats)

    def load_pace(self):
        load_pace(self.window, self.account, self.on_pace)

    def on_pace(self, pace: limits.Pace):
        self.pace = pace
        self.refresh_preview()

    def on_chats(self, future):
        try:
            self.chats = future.result()
        except Exception as e:
            self.collect.setEnabled(False)
            self.collect.setToolTip(str(e))
            self.window.log(tr("✗ [{}] chats: {}: {}",
                               self.account.name or self.account.session, type(e).__name__, e))
            return
        self.collect.setEnabled(bool(self.chats))
        if not self.chats:
            self.collect.setToolTip(tr("This account administers no groups or channels"))

    def on_writers(self):
        self.collecting(True)
        self.window.run(self.window.call(self.account, telegram.wrote_first),
                        lambda future: self.on_collected(future, tr("people who wrote first"), False))

    def collecting(self, on: bool):
        self.collect.setEnabled(not on and bool(self.chats))
        self.writers.setEnabled(not on)
        self.writers.setText(tr("Reading…") if on else tr("People who wrote first"))

    def on_collect(self):
        labels = [label for _, label in self.chats]
        label, ok = QInputDialog.getItem(self, tr("Collect recipients"), tr("Chat to read members from"), labels, 0,
                                         False)
        if not ok:
            return
        self.collecting(True)
        chat_id = self.chats[labels.index(label)][0]
        self.window.run(self.window.call(self.account, telegram.parse_participants, chat_id, self.limit.value()),
                        lambda future: self.on_collected(future, label, True))

    def on_collected(self, future, source: str, members: bool):
        self.collecting(False)
        name = self.account.name or self.account.session
        try:
            read = future.result()
        except Exception as e:
            self.window.log(tr("✗ [{}] collect: {}: {}", name, type(e).__name__, e))
            QMessageBox.warning(self, tr("Could not read participants"), str(e))
            return
        users = read["users"]
        if read["why"]:
            QMessageBox.information(self, tr("Collect recipients"), read_summary(read))
        kept = parse_filter(to_recipients(users), keyword=self.keyword.text(),
                            require_username=self.require_username.isChecked())
        self.source, self.members, self.known = source, members, {runs.label(r): r for r in kept}
        self.recipients.setPlainText(targets_text(kept))
        self.window.log(tr("✓ [{}] collected {} of {} people", name, len(kept), len(users)))

    def on_template(self, name: str):
        templates = self.window.template_store.load()
        if name in templates:
            self.template.setPlainText(templates[name])

    def on_preview(self):
        text = self.template.toPlainText().strip()
        if not text:
            QMessageBox.information(self, tr("Preview"), tr("Write the message first."))
            return
        QMessageBox.information(self, tr("Preview"), render(text, PREVIEW_CONTEXT, seed=Random(0)))

    def schedule_preview(self):
        self._preview_soon.start()

    def refresh_preview(self):
        if self.pace:
            self.estimate.setText(self.pace.summary("send",
                                                    len(broadcast.parse_targets(self.recipients.toPlainText()))))

    def on_start(self):
        targets, text = broadcast.parse_targets(self.recipients.toPlainText()), self.template.toPlainText()
        if not targets or not text.strip():
            QMessageBox.information(self, tr("Broadcast"), tr("Add recipients and write the message first."))
            return
        on_server = self.account.placement == "server"
        if not self.window.server_ready() if on_server else self.window.still_resting(self.account):
            return
        collected = [i for i, r in enumerate(targets) if runs.label(r) in self.known]
        source = " + ".join(([self.source] if collected else [])
                            + ([tr("pasted")] if len(collected) < len(targets) else []))
        run = runs.create(self.window.engine.root, self.account.session, text,
                          [self.known.get(runs.label(r), r) for r in targets], source,
                          collected if self.members else (), self.skip_messaged.isChecked())
        future = self.window.start_broadcast(self.account, run)
        if not on_server:
            self.accept()
            self.window.show_runs(run.id)
            return
        self.refresh()

        async def answer():
            await asyncio.wrap_future(future)

        self.window.run(answer(), lambda f: self.on_server_answer(f, run.id))

    def on_server_answer(self, future, run_id: str):
        """The server has the run, or this window stays open: the message exists nowhere else."""
        self.refresh()
        if e := future.exception():
            QMessageBox.warning(self, tr("Broadcast"), tr("The server didn't start it: {}", e))
            return
        self.accept()
        self.window.show_runs(run_id)

    def on_stop(self):
        self.window.stop_task(self.key)
        self.refresh()

    def refresh(self):
        running = self.window.task_running(self.key)
        self.start.setEnabled(not running)
        self.stop.setEnabled(running)
        if self.was_running and not running:
            self.load_pace()
        self.was_running = running


class OptOutDialog(theme.Dialog):
    """The people no account writes to: broadcasts and funnels skip them (optout.py)."""

    def __init__(self, window):
        super().__init__(window)
        self.window, self.opt_out = window, window.engine.opt_out
        self.setWindowTitle(tr("Opt-out list"))
        self.setMinimumSize(520, 480)
        about = QLabel(tr("No account sends these people broadcasts or funnel messages. Whoever answers with just a stop "
                          "word (stop, unsubscribe, стоп, отписаться, отпишись) is added before the next message."),
                       objectName="muted", wordWrap=True)
        self.list = QListWidget(selectionMode=QListWidget.ExtendedSelection)
        self.list.itemSelectionChanged.connect(lambda: self.remove.setEnabled(bool(self.list.selectedItems())))
        self.remove = QPushButton(icons.get("trash", theme.BAD), tr("Remove selected"), objectName="danger", enabled=False)
        self.remove.clicked.connect(self.on_remove)
        self.new = QLineEdit(placeholderText=tr("@username or numeric id"))
        self.new.returnPressed.connect(self.on_add)
        add = QPushButton(icons.get("plus"), tr("Add"), autoDefault=False)
        add.clicked.connect(self.on_add)
        adding = QHBoxLayout()
        adding.addWidget(self.new, 1)
        adding.addWidget(add)
        layout = QVBoxLayout(self)
        layout.addWidget(about)
        layout.addLayout(adding)
        layout.addWidget(self.list, 1)
        layout.addLayout(row(self.remove))
        self.reload()

    def reload(self):
        self.list.clear()
        try:
            people = self.opt_out.people()
        except (OSError, ValueError) as e:
            self.list.addItem(f"✗ {e}")
            self.list.setEnabled(False)
            return
        for person in sorted(people, key=lambda p: p["at"], reverse=True):
            who = " · ".join(filter(None, [f"@{person['username']}" if person["username"] else "",
                                           str(person["id"] or "")]))
            how = tr("answered with a stop word") if person["by"] == "reply" else tr("added by hand")
            item = QListWidgetItem(f"{who}   {limits.when(person['at'])}   {how}")
            item.setData(Qt.UserRole, person)
            self.list.addItem(item)

    def on_add(self):
        targets = broadcast.parse_targets(self.new.text())
        if not targets:
            QMessageBox.information(self, tr("Opt-out list"), tr("Enter a @username or a numeric id."))
            return
        self.change(lambda: self.opt_out.add(targets[0].id, targets[0].username, "hand"))
        self.new.clear()

    def on_remove(self):
        people = [item.data(Qt.UserRole) for item in self.list.selectedItems()]
        if QMessageBox.question(self, tr("Opt-out list"), tr(
                "Remove {} from the list? Broadcasts and funnels may write to them again.",
                len(people))) == QMessageBox.Yes:
            self.change(lambda: self.opt_out.remove(people))
            self.window.settings_saved()  # the server's copy follows

    def change(self, action):
        try:
            action()
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, tr("Opt-out list"), str(e))
        self.reload()


class AutoPostDialog(theme.Dialog):
    """Queue a series of posts into Telegram's scheduler: one post per '---' block, evenly spaced."""

    def __init__(self, window, account: Account):
        super().__init__(window)
        self.window, self.account = window, account
        self.setWindowTitle(tr("Auto-posting — {}", account.name or account.session))
        self.setMinimumSize(520, 520)

        self.chat = QComboBox()
        self.chat.addItem(tr("Loading…"))
        self.posts = QPlainTextEdit(placeholderText=tr("post text; separate posts with a line of ---"))
        self.when = QDateTimeEdit(QDateTime.currentDateTime().addSecs(3600), calendarPopup=True,
                                  displayFormat="yyyy-MM-dd HH:mm")
        self.interval = QSpinBox(minimum=1, maximum=720, value=24, suffix=tr(" h"))
        self.count = muted("")
        self.schedule = QPushButton(tr("Schedule series"), objectName="primary", enabled=False)
        self.schedule.clicked.connect(self.on_schedule)
        self.now = QPushButton(tr("Post first now"), enabled=False)
        self.now.clicked.connect(self.on_now)
        for signal in (self.posts.textChanged, self.when.dateTimeChanged, self.interval.valueChanged):
            signal.connect(self.refresh_count)

        form = QFormLayout()
        form.addRow(tr("Chat"), self.chat)
        form.addRow(tr("Posts"), self.posts)
        form.addRow(muted(tr("A line of --- separates posts. Telegram posts them itself, "
                             "even with Omnigram closed.")))
        form.addRow(tr("First at"), self.when)
        form.addRow(tr("Every"), self.interval)
        form.addRow(self.count)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addLayout(row(self.schedule, self.now))
        self.refresh_count()
        window.run(window.call(account, telegram.dialogs, "post_messages"), self.on_chats)

    def on_chats(self, future):
        try:
            chats = future.result()
        except Exception as e:
            self.chat.clear()
            self.chat.addItem(tr("Could not load chats: {}", e))
            self.schedule.setEnabled(False)
            self.now.setEnabled(False)
            return
        fill_chats(self.chat, chats, tr("No channel or group where this account may post as admin"))
        self.schedule.setEnabled(bool(chats))
        self.now.setEnabled(bool(chats))

    def refresh_count(self, *_):
        posts = split_posts(self.posts.toPlainText())
        if not posts:
            self.count.setText(tr("no posts yet"))
            return
        last = self.when.dateTime().addSecs(self.interval.value() * 3600 * (len(posts) - 1))
        plural = "" if len(posts) == 1 else "s"
        self.count.setText(tr("{} post{} · last one at {}", len(posts), plural, last.toString('yyyy-MM-dd HH:mm')))

    def set_busy(self, busy: bool):
        usable = not busy and self.chat.currentData() is not None
        self.schedule.setEnabled(usable)
        self.now.setEnabled(usable)

    def on_schedule(self):
        posts = split_posts(self.posts.toPlainText())
        if not posts or self.chat.currentData() is None:
            QMessageBox.information(self, tr("Auto-posting"), tr("Pick a chat and write at least one post."))
            return
        first = self.when.dateTime().toPython().astimezone()
        if first < datetime.now().astimezone() + timedelta(minutes=1):
            QMessageBox.warning(self, tr("Auto-posting"), tr("Pick a time at least a minute ahead."))
            return
        self.set_busy(True)
        self.window.run(self.window.call(self.account, telegram.schedule_series, self.chat.currentData(), posts,
                                         first, float(self.interval.value())), self.on_scheduled)

    def on_now(self):
        posts = split_posts(self.posts.toPlainText())
        if not posts or self.chat.currentData() is None:
            QMessageBox.information(self, tr("Auto-posting"), tr("Pick a chat and write at least one post."))
            return
        self.set_busy(True)
        self.window.run(self.window.call(self.account, telegram.post_now, self.chat.currentData(), posts[0]),
                        self.on_posted)

    def on_scheduled(self, future):
        self.set_busy(False)
        name = self.account.name or self.account.session
        try:
            count = future.result()
        except Exception as e:
            self.window.log(tr("✗ [{}] auto-post: {}: {}", name, type(e).__name__, e))
            QMessageBox.warning(self, tr("Could not schedule"), str(e))
            return
        self.window.log(tr("✓ [{}] {} post(s) queued in {}", name, count, self.chat.currentText()))

    def on_posted(self, future):
        self.set_busy(False)
        name = self.account.name or self.account.session
        try:
            future.result()
        except Exception as e:
            self.window.log(tr("✗ [{}] post: {}: {}", name, type(e).__name__, e))
            QMessageBox.warning(self, tr("Could not post"), str(e))
            return
        self.window.log(tr("✓ [{}] posted the first post to {}", name, self.chat.currentText()))


class WatchDialog(theme.Dialog):
    """Auto-reactions/comments: react to every new post in the ticked chats, optionally comment too."""

    def __init__(self, window, account: Account):
        super().__init__(window)
        self.window, self.account = window, account
        self.key = f"watch/{account.session}"
        self.setWindowTitle(tr("Auto-comments & reactions — {}", account.name or account.session))
        self.setMinimumSize(520, 560)

        self.list = QListWidget()
        self.list.addItem(tr("Loading…"))
        self.reaction = QLineEdit("👍", placeholderText=tr("empty = no reaction"))
        self.comments = QPlainTextEdit(placeholderText=tr("one comment per line; empty = react only"))
        self.comments.setFixedHeight(90)
        self.start = QPushButton(tr("Start"), objectName="primary")
        self.start.clicked.connect(self.on_start)
        self.stop = QPushButton(tr("Stop"))
        self.stop.clicked.connect(self.on_stop)

        form = QFormLayout()
        form.addRow(tr("Chats"), self.list)
        form.addRow(muted(tr("Tick the chats to watch: every new post or message gets the reaction below.")))
        form.addRow(tr("Reaction"), self.reaction)
        form.addRow(tr("Comments"), self.comments)
        form.addRow(muted(tr("Comments need a channel with a linked discussion group; groups get reactions only.")))
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addLayout(row(self.start, self.stop))
        self._tick = QTimer(self, interval=1000)  # the runner ends on its own; poll so the buttons catch up
        self._tick.timeout.connect(self.refresh)
        self._tick.start()
        self.refresh()
        window.run(window.call(account, telegram.dialogs), self.on_chats)

    def on_chats(self, future):
        self.list.clear()
        try:
            chats = future.result()
        except Exception as e:
            self.list.addItem(tr("Could not load chats: {}", e))
            return
        if not chats:
            self.list.addItem(tr("Nothing here."))
        for chat_id, label in chats:
            item = QListWidgetItem(label)
            item.setData(Qt.UserRole, chat_id)
            item.setCheckState(Qt.Unchecked)
            self.list.addItem(item)

    def ticked(self) -> list[int]:
        items = (self.list.item(i) for i in range(self.list.count()))
        return [item.data(Qt.UserRole) for item in items
                if item.checkState() == Qt.Checked and isinstance(item.data(Qt.UserRole), int)]

    def on_start(self):
        ids = self.ticked()
        if not ids:
            QMessageBox.information(self, tr("Auto-comments"), tr("Tick at least one chat to watch."))
            return
        self.window.start_task(self.key, self.window.call(self.account, telegram.watch_react, ids,
                                                          comment_texts(self.comments.toPlainText()),
                                                          self.reaction.text().strip(),
                                                          self.window.emitter(self.account)), tr("watching"))
        self.refresh()

    def on_stop(self):
        self.window.stop_task(self.key)
        self.refresh()

    def refresh(self):
        running = self.window.task_running(self.key)
        self.start.setEnabled(not running)
        self.stop.setEnabled(running)


class CommentNowDialog(theme.Dialog):
    """Comment on a channel's newest posts right now, through its linked discussion group."""

    def __init__(self, window, account: Account):
        super().__init__(window)
        self.window, self.account = window, account
        self.setWindowTitle(tr("Comment on latest posts — {}", account.name or account.session))
        self.setMinimumWidth(460)

        self.chat = QComboBox()
        self.chat.addItem(tr("Loading…"))
        self.texts = QPlainTextEdit(placeholderText=tr("one comment per line; reused in order"))
        self.texts.setFixedHeight(110)
        self.limit = QSpinBox(minimum=1, maximum=50, value=5)
        self.run = QPushButton(tr("Run"), objectName="primary", enabled=False)
        self.run.clicked.connect(self.on_run)

        form = QFormLayout()
        form.addRow(tr("Chat"), self.chat)
        form.addRow(tr("Comments"), self.texts)
        form.addRow(muted(tr("The account must be able to comment, so it has to be in the channel's "
                             "discussion group.")))
        form.addRow(tr("Newest posts to comment on"), self.limit)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.run)
        window.run(window.call(account, telegram.dialogs), self.on_chats)

    def on_chats(self, future):
        try:
            chats = future.result()
        except Exception as e:
            self.chat.clear()
            self.chat.addItem(tr("Could not load chats: {}", e))
            self.run.setEnabled(False)
            return
        fill_chats(self.chat, chats, tr("No chats for this account"))
        self.run.setEnabled(bool(chats))

    def on_run(self):
        texts = comment_texts(self.texts.toPlainText())
        if not texts or self.chat.currentData() is None:
            QMessageBox.information(self, tr("Comment"), tr("Pick a chat and write at least one comment."))
            return
        self.run.setEnabled(False)
        self.window.run(self.window.call(self.account, telegram.comment_latest, self.chat.currentData(), texts,
                                         self.limit.value()), self.on_done)

    def on_done(self, future):
        self.run.setEnabled(True)
        name = self.account.name or self.account.session
        try:
            count = future.result()
        except Exception as e:
            self.window.log(tr("✗ [{}] comment: {}: {}", name, type(e).__name__, e))
            QMessageBox.warning(self, tr("Could not comment"), str(e))
            return
        self.window.log(tr("✓ [{}] commented on {} post(s) in {}", name, count, self.chat.currentText()))
