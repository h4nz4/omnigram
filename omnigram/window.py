import asyncio
import shutil
import sqlite3
import time
from collections import Counter
from concurrent.futures import Future
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import (
    QAbstractTableModel,
    QCoreApplication,
    QLibraryInfo,
    QLocale,
    QModelIndex,
    QSettings,
    QSortFilterProxyModel,
    QStandardPaths,
    Qt,
    QTimer,
    QTimeZone,
    QTranslator,
    QUrl,
    Signal,
    Slot,
)
from PySide6.QtGui import QColor, QCursor, QDesktopServices, QGuiApplication, QIntValidator, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from omnigram import __version__, ai, i18n, icons, limits, proxies, runs, settings, telegram, theme
from omnigram.accounts_page import ACCOUNT, ACCOUNT_USE, STATUS, TICKED, AccountDelegate, AccountPanel, CountButton, StatusKey
from omnigram.ai_dialogs import AutopilotDialog, edit_account_defaults
from omnigram.audience_dialogs import FunnelDialog, NumberCheckerDialog, ParserDialog
from omnigram.chat_window import ChatWindow
from omnigram.backup import export_backup, import_backup
from omnigram.content_dialogs import ClonerDialog, ForwarderDialog, ReporterDialog
from omnigram.engine import (
    AIConfig,
    Emit,
    Engine,
    Managed,
    Progress,
    RunEvents,
    apply_result,
    job_kind,
    job_session,
    usage_path,
)
from omnigram.dialogs import (
    ChatsDialog,
    InfoDialog,
    ListenerDialog,
    PasswordDialog,
    PasteStringsDialog,
    ProfileDialog,
    ProxyPage,
    ScheduleDialog,
    SessionsDialog,
)
from omnigram.i18n import tr
from omnigram.importers import import_session, import_tdata, read_session_json, session_string
from omnigram.remote import Remote, RemoteCall
from omnigram.server import META_FIELDS
from omnigram.limits_page import PROFILES, LimitsPage
from omnigram.pages import MARGINS, ChatsPage, JobsPage, StatisticsPage, ToolsPage, header, scrolled
from omnigram.runs import Run
from omnigram.runs_page import RunsPage, when
from omnigram.server_page import ServerPage
from omnigram.mailing_dialogs import (
    AutoPostDialog,
    BroadcastDialog,
    CommentNowDialog,
    OptOutDialog,
    TemplatesDialog,
    WatchDialog,
)
from omnigram.promotion_dialogs import (
    BoostDialog,
    InviterDialog,
    JoinDialog,
    StoryViewDialog,
)
from omnigram.store import Account
from omnigram.template_store import TemplateStore
from omnigram.warmup_dialogs import (
    DialoguesDialog,
    OnlineKeeperDialog,
    RandomizerDialog,
    WarmupDialog,
)


COLUMNS = ["", "#", "Account", "Username", "Phone", "Status", "Spam check", "Country", "Proxy", "Folder", "Roles", "Runs on",
           "Messages today"]
FIELDS = [None, None, "name", "username", "phone", "status", "spam", "geo", "proxy", "folder", "roles", "placement", None]
ORDER = (0, 5, 2, 6, 8, 9, 12, 1, 3, 4, 7, 10, 11)  # how the Accounts page lines them up
SHOWN = [5, 2, 6, 8, 9, 12]  # what it shows until the user picks (Columns)
WIDTHS = {0: 44, 1: 56, 3: 140, 4: 140, 5: 128, 6: 112, 7: 80, 8: 140, 9: 96, 10: 96, 11: 130, 12: 148}
TIGHT = {6: 122, 8: 108, 12: 140}  # the least these columns can do with
NAME_ROOM = 210  # px for a name and its @username
SORT_ROLE = Qt.UserRole
USAGE_FOR = 15  # s the number of messages read from an account's file is good for

# The functions of the All tools page: (id, label, Lucide icon name — see icons.py, handler(window)). Each id must be
# unique across all categories — it doubles as the favorites key in the settings.
CATEGORIES = [
    ("Accounts", [
        ("import_sessions", "Import sessions", "file-input", lambda w: w.import_sessions()),
        ("import_tdata", "Import tdata", "folder-input", lambda w: w.import_tdata()),
        ("paste_strings", "Paste session strings", "file-text", lambda w: PasteStringsDialog(w).exec()),
        ("login_phone", "Log in with number", "phone", lambda w: w.login_with_phone()),
        ("check_selected", "Check selected", "list-checks", lambda w: w.check(w.targets())),
        ("check_all", "Check all", "refresh-cw", lambda w: w.check(w.model.accounts)),
        ("export", "Export selected", "file-output", lambda w: w.export()),
        ("copy_strings", "Copy session strings", "copy", lambda w: w.copy_strings()),
        ("spam_check", "Spam checker", "shield-alert", lambda w: w.check_spam(w.targets())),
        ("backup", "Session backups", "archive", lambda w: w.backup_export()),
        ("restore", "Restore sessions", "archive-restore", lambda w: w.backup_restore()),
        ("dashboard", "Statistics", "layout-dashboard", lambda w: w.show_dashboard()),
        ("account_stats", "Account statistics", "chart-column", lambda w: w.show_account_stats()),
        ("remote_bot", "Remote control (bot)", "bot", lambda w: w.toggle_bot()),
        ("account_actions", "Account actions", "sliders-horizontal", lambda w: w.context_menu()),
        ("chats", "Chats", "message-circle-more", lambda w: w.open_chats()),
        ("ai_settings", "Account AI settings", "sparkles", lambda w: w.open_ai_defaults()),
    ]),
    ("Mailing", [
        ("broadcast", "Broadcast", "megaphone", lambda w: w.open_broadcast()),
        ("runs", "Runs", "list-checks", lambda w: w.show_runs()),
        ("opt_out", "Opt-out list", "circle-minus", lambda w: OptOutDialog(w).exec()),
        ("templates", "Templates", "file-text", lambda w: w.open_templates()),
        ("scheduler", "Scheduler", "calendar-clock", lambda w: w.open_scheduler()),
        ("auto_post", "Auto-posting", "send", lambda w: w.open_auto_post()),
    ]),
    ("Comments & reactions", [
        ("auto_watch", "Auto-comments & reactions", "message-square-heart", lambda w: w.open_watch()),
        ("comment_now", "Comment on latest posts", "message-square-plus", lambda w: w.open_comment_now()),
        ("moderator", "Channel moderator", "shield-check", lambda w: w.open_listener_dialog()),
    ]),
    ("Audience", [
        ("parser", "Parser", "scan-search", lambda w: w.open_parser()),
        ("word_monitor", "Word monitoring", "text-search", lambda w: w.open_listener_dialog()),
        ("dm_funnel", "DM funnel", "message-circle", lambda w: w.open_funnel("dm")),
        ("drip_funnel", "Drip funnel", "timer", lambda w: w.open_funnel("drip")),
        ("channel_search", "Channel search", "search", lambda w: w.search_channels()),
        ("number_checker", "Number checker", "book-user", lambda w: w.open_number_checker()),
        ("chat_dump", "Chat dumper", "file-down", lambda w: w.open_chat_dumper()),
    ]),
    ("Promotion", [
        ("inviter", "Inviter", "user-plus", lambda w: w.open_inviter()),
        ("subscription", "Subscription", "bell-plus", lambda w: w.open_join()),
        ("mass_join", "Mass joining", "log-in", lambda w: w.open_join()),
        ("join_requests", "Join requests", "user-check", lambda w: w.open_join_requests()),
        ("boost", "Boosting", "rocket", lambda w: w.open_boost()),
        ("story_views", "Mass story viewing", "circle-play", lambda w: w.open_story_views()),
    ]),
    ("Content", [
        ("forwarder", "Forwarder", "forward", lambda w: w.open_forwarder()),
        ("cloner", "Chat / channel cloner", "copy", lambda w: w.open_cloner()),
        ("chat_create", "Chat creator", "square-plus", lambda w: w.create_chat()),
        ("auto_reply", "AI autopilot", "sparkles", lambda w: w.open_autopilot()),
        ("link_first_dm", "Link on first DM", "link", lambda w: w.open_listener_dialog()),
        ("reporter", "Reporter", "flag", lambda w: w.open_reporter()),
    ]),
    ("Warm-up", [
        ("warmup", "Account warm-up", "flame", lambda w: w.open_warmup()),
        ("dialogues", "Dialogues", "messages-square", lambda w: w.open_dialogues()),
        ("online_keeper", "Online keeper", "activity", lambda w: w.open_online_keeper()),
    ]),
    ("Converters & security", [
        ("twofa", "2FA manager", "key-round", lambda w: w.open_password_dialog()),
        ("sessions_access", "Sessions & access", "monitor-smartphone", lambda w: w.open_sessions_dialog()),
        ("stars", "Stars & gifts", "star", lambda w: w.show_stars()),
        ("randomizer", "Randomizer", "shuffle", lambda w: w.open_randomizer()),
    ]),
    ("Maintenance", [
        ("profiles", "Profiles", "user-pen", lambda w: w.open_profile_dialog()),
        ("proxy_manager", "Proxies", "network", lambda w: w.show_proxies()),
        ("proxy_check", "Check proxy", "radar", lambda w: w.check_proxies(w.targets())),
        ("sort_status", "Sort by status", "arrow-down-wide-narrow", lambda w: w.sort_by_status(w.targets())),
        ("chat_cleanup", "Chat cleanup", "eraser", lambda w: w.open_chat_cleanup()),
    ]),
]
FUNCS = {item_id: (label, icon, handler) for _, items in CATEGORIES for item_id, label, icon, handler in items}

# The accounts table's right-click menu: (label, Lucide icon, handler(window)); None = separator.
# Single-account actions first, then checks, organising, cooldown, and the destructive one last.
ACCOUNT_MENU = [
    ("Open chats…", "message-circle-more", lambda w: w.open_chats()),
    ("Profile…", "user-pen", lambda w: w.open_profile_dialog()),
    ("2FA manager…", "key-round", lambda w: w.open_password_dialog()),
    ("Sessions & access…", "monitor-smartphone", lambda w: w.open_sessions_dialog()),
    ("Account statistics…", "chart-column", lambda w: w.show_account_stats()),
    ("Listener (monitor / auto-reply / moderate)…", "text-search", lambda w: w.open_listener_dialog()),
    ("Account AI settings…", "sparkles", lambda w: w.open_ai_defaults()),
    None,
    ("Check", "refresh-cw", lambda w: w.check(w.targets())),
    ("Check for spam (@SpamBot)", "shield-alert", lambda w: w.check_spam(w.targets())),
    ("Check proxy", "radar", lambda w: w.check_proxies(w.targets())),
    None,
    ("Set proxy…", "network", lambda w: w.edit_field("proxy")),
    ("Set folder…", "folder-open", lambda w: w.edit_field("folder")),
    ("Set roles…", "tag", lambda w: w.edit_field("roles")),
    ("Sort into folder by status", "arrow-down-wide-narrow", lambda w: w.sort_by_status(w.targets())),
    None,
    ("Park (cooldown)", "snowflake", lambda w: w.set_cooldown(w.targets(), True)),
    ("Revive from cooldown", "play", lambda w: w.set_cooldown(w.targets(), False)),
    None,
    ("Proxies…", "globe", lambda w: w.show_proxies()),
    ("Move to server…", "server", lambda w: w.move_to_server(w.targets())),
    ("Move back to this computer…", "download", lambda w: w.move_back(w.targets())),
    ("Export…", "file-output", lambda w: w.export()),
    ("Copy session string…", "copy", lambda w: w.copy_strings()),
    None,
    ("Move to trash", "trash", lambda w: w.trash(w.targets())),
]


def no_proxy_text(direct: list[Account], total: int, shown: int = 5) -> str:
    """The own-IP warning's headline: which accounts would connect from the user's IP (first `shown` by name)."""
    names = [a.name or a.session for a in direct]
    if total == 1:
        return tr("{} has no proxy.", names[0])
    more = tr(" +{} more", len(names) - shown) if len(names) > shown else ""
    return tr("{} of {} accounts have no proxy: {}{}.", len(names), total, ', '.join(names[:shown]), more)


async def _awaited(awaitable):
    return await awaitable


class AccountModel(QAbstractTableModel):
    def __init__(self):
        super().__init__()
        self.accounts: list[Account] = []
        self.checked: set[str] = set()  # session names ticked in the checkbox column
        self.proxy_names: dict[str, str] = {}  # URL -> name in the pool
        self.usage = lambda account: None  # (messages sent in the last 24 h, the daily limit); the window sets it

    def set_accounts(self, accounts: list[Account]):
        self.beginResetModel()
        self.accounts = accounts
        self.checked &= {a.session for a in accounts}
        self.endResetModel()

    def set_checked(self, sessions: set[str], on: bool):
        self.checked = self.checked | sessions if on else self.checked - sessions
        self.dataChanged.emit(self.index(0, 0), self.index(len(self.accounts) - 1, len(COLUMNS) - 1),
                              [Qt.CheckStateRole, TICKED])  # whole rows: ticked ones are filled

    def account_changed(self, account: Account):
        for row, a in enumerate(self.accounts):
            if a is account:
                self.dataChanged.emit(self.index(row, 0), self.index(row, len(COLUMNS) - 1))

    def proxy_name(self, url: str) -> str:
        """Never the URL itself: it holds the login."""
        return self.proxy_names.get(url) or proxies.describe(url)[1]

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.accounts)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(COLUMNS)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            return tr(COLUMNS[section])
        if orientation == Qt.Horizontal and role == Qt.TextAlignmentRole:
            return Qt.AlignLeft | Qt.AlignVCenter
        return None

    def flags(self, index):
        flags = Qt.ItemIsEnabled | Qt.ItemIsSelectable
        return flags | Qt.ItemIsUserCheckable if index.column() == 0 else flags

    def data(self, index, role=Qt.DisplayRole):
        account, col = self.accounts[index.row()], index.column()
        if role == TICKED:
            return account.session in self.checked if self.checked else None
        if col == 0:
            if role == Qt.CheckStateRole:
                return Qt.Checked if account.session in self.checked else Qt.Unchecked
            return None
        if role == ACCOUNT:
            return account
        if role == Qt.ToolTipRole and col == 2:
            return " ".join(filter(None, (account.name or account.session, account.username and f"@{account.username}")))
        if col == 12:
            use = self.usage(account) if role in (ACCOUNT_USE, SORT_ROLE, Qt.AccessibleTextRole) else None
            if role == SORT_ROLE:
                return use[0] if use else -1
            return tr("{} of {}", *use) if use and role == Qt.AccessibleTextRole else use
        value = index.row() + 1 if col == 1 else getattr(account, FIELDS[col])
        if role == SORT_ROLE:
            return value
        if role == Qt.DisplayRole:
            if col == 5:
                return tr(STATUS[value])
            if col == 6:
                return tr(value) if value else tr("not checked")
            if col == 8:
                return self.proxy_name(value) if value else tr("No proxy")
            if col == 11:
                return tr("Server") if value == "server" else tr("This computer")
            return str(value) if value else "—"
        if role == Qt.DecorationRole:
            state = value if col == 5 else "limited" if col == 6 and value == "limited" else \
                "direct" if col == 8 and not value else None
            return theme.mark(state) if state else None
        if role == Qt.ForegroundRole:
            if (col == 6 and value == "limited") or (col == 8 and not value):
                return QColor(theme.NEEDS_YOU)
            return QColor(theme.TEXT if col == 5 and value != "active" else theme.MUTED)
        if role == Qt.TextAlignmentRole:
            return Qt.AlignLeft | Qt.AlignVCenter
        return None

    def setData(self, index, value, role=Qt.EditRole):
        if index.column() != 0 or role != Qt.CheckStateRole:
            return False
        self.set_checked({self.accounts[index.row()].session}, Qt.CheckState(value) == Qt.Checked)
        return True


class AccountFilter(QSortFilterProxyModel):
    def __init__(self):
        super().__init__()
        self.text = ""
        self.filters: dict[str, object] = {}  # key -> wanted value, None = any

    def set(self, text: str, filters: dict):
        self.beginFilterChange()
        self.text, self.filters = text.lower(), filters
        self.endFilterChange(QSortFilterProxyModel.Direction.Rows)

    def filterAcceptsRow(self, row, parent):
        a = self.sourceModel().accounts[row]
        values = {"status": a.status, "spam": a.spam, "geo": a.geo, "has_proxy": bool(a.proxy), "proxy": a.proxy}
        return (self.text in f"{a.name} {a.username} {a.phone} {a.session}".lower()
                and all(want is None or values[key] == want for key, want in self.filters.items()))


class MainWindow(QMainWindow):
    _call = Signal(object)  # emitted from the Telethon thread, delivered on the GUI thread

    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"Omnigram {__version__}")
        self.resize(1360, 840)
        self.setMinimumSize(1100, 640)
        self._call.connect(self._invoke)
        root = Path(QStandardPaths.writableLocation(QStandardPaths.AppDataLocation))
        root.mkdir(parents=True, exist_ok=True)
        self.settings = settings.Settings(root / "settings.json")
        migrated = settings.migrate(self.settings, QSettings())
        i18n.use(str(self.settings.get("language", QLocale.system().name()[:2])))  # before any widget is built
        self._translate_qt()
        self.model = AccountModel()
        # The engine (engine.py) owns jobs, busy sessions and resume; it calls back here on the GUI thread.
        self.engine = Engine(root, self.settings, accounts=lambda: self.model.accounts, on_main=self._call.emit,
                             local_tz=bytes(QTimeZone.systemTimeZoneId()).decode())
        self.engine.subscribe(lambda kind, payload: self._call.emit(lambda: self.on_engine_event(kind, payload)))
        self.store = self.engine.store
        self.task_hooks: dict[str, object] = {}  # job key -> on_done() for start_task
        # The server (remote.py): accounts placed there run there only; its events arrive via _call too.
        self.remote = Remote(self.engine, lambda kind, payload: self._call.emit(
            lambda: self.on_remote_event(kind, payload)))
        self.filter = AccountFilter()
        self.filter.setSourceModel(self.model)
        self.filter.setSortRole(SORT_ROLE)
        self.model.dataChanged.connect(lambda *_: self.refresh_count())  # keep the ticked/shown counts live
        self.chat_windows: dict[str, ChatWindow] = {}  # session -> its open chat window (one per account)
        self._save_soon = QTimer(self, singleShot=True, interval=300)  # coalesces bulk saves; see changed_soon
        self._save_soon.timeout.connect(self.changed)
        self._work_soon = QTimer(self, singleShot=True, interval=300)  # a batch of tasks = one redraw
        self._work_soon.timeout.connect(self.refresh_work)
        self._choice_soon = QTimer(self, singleShot=True, interval=30)  # selecting and ticking: one redraw of the panel
        self._choice_soon.timeout.connect(self.refresh_choice)
        self.model.dataChanged.connect(lambda *_: self._choice_soon.start())
        self.run_progress: dict[str, str] = {}  # broadcast job key -> "41 of 129"
        self._progress_soon = QTimer(self, singleShot=True, interval=500)
        self._progress_soon.timeout.connect(self.refresh_progress)
        self._usage: dict[str, tuple[float, tuple[int, int]]] = {}  # session -> (read at, usage)
        self.model.usage = self.usage

        self.stack = QStackedWidget()
        self.accounts_page = self.stack.addWidget(self._accounts_page())
        self.settings_page = self.stack.addWidget(self._settings_page())
        self.proxy_page = ProxyPage(self, AccountFilter())
        self.proxies_page = self.stack.addWidget(self.proxy_page)
        self.limits_page_widget = LimitsPage(self)
        self.limits_page = self.stack.addWidget(self.limits_page_widget)
        self.runs_page_widget = RunsPage(self)
        self.runs_page = self.stack.addWidget(self.runs_page_widget)
        self.server_page_widget = ServerPage(self)
        self.server_page = self.stack.addWidget(self.server_page_widget)
        self.chats_page_widget = ChatsPage(self, AccountFilter())
        self.chats_page = self.stack.addWidget(self.chats_page_widget)
        self.jobs_page_widget = JobsPage(self)
        self.jobs_page = self.stack.addWidget(self.jobs_page_widget)
        self.statistics_widget = StatisticsPage(self)
        self.dashboard_page = self.stack.addWidget(self.statistics_widget)
        self.tools_page_widget = ToolsPage(self, CATEGORIES)
        self.tools_page = self.stack.addWidget(self.tools_page_widget)
        self.stack.currentChanged.connect(lambda _: self.sync_nav())
        self.log_view = QPlainTextEdit(objectName="appLog", readOnly=True, maximumBlockCount=2000)
        self.log_view.setFixedHeight(200)
        self.log_view.hide()

        main = QVBoxLayout()
        main.setContentsMargins(0, 0, 0, 0)
        main.setSpacing(0)
        main.addWidget(self.stack)
        main.addWidget(self.log_view)
        root = QHBoxLayout()
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._sidebar())
        root.addLayout(main)
        central = QWidget()
        central.setLayout(root)
        self.setCentralWidget(central)
        self._status_bar()
        for i, show in enumerate((self.show_accounts, self.show_chats, self.show_runs, self.show_jobs, self.show_proxies,
                                  self.show_tools), 1):
            QShortcut(QKeySequence(f"Ctrl+{i}"), self, show)
        QShortcut(QKeySequence("Ctrl+K"), self, self.show_tools)
        QShortcut(QKeySequence("Ctrl+F"), self, self.find)
        if migrated:
            self.log(tr("✓ moved {} setting(s) to {}", migrated, self.settings.path))
        self.reload()
        self.migrate_ai_settings()
        self.engine.resume()
        if self.settings.get("server_connect") and self.remote.config.ready:
            self.remote.start()

    def _translate_qt(self):
        """Qt's own texts (OK, Cancel, Yes…). Packaged builds carry the file in omnigram/locale (see build.py)."""
        name = f"qtbase_{i18n.language}"
        translator = QTranslator(self)
        if translator.load(name, QLibraryInfo.path(QLibraryInfo.TranslationsPath)) \
                or translator.load(name, str(i18n.LOCALE)):
            QCoreApplication.installTranslator(translator)

    # ---- layout ---------------------------------------------------------------------------------

    def _sidebar(self) -> QWidget:
        """The areas with their live numbers, then the tools the user pinned."""
        self.nav: dict[int, CountButton] = {}  # page -> its button

        def add(page: int, text: str, show):
            self.nav[page] = CountButton(text, "nav", lambda: (show(), self.sync_nav()), checkable=True)
            layout.addWidget(self.nav[page])

        sidebar = QFrame(objectName="sidebar")
        self.sidebar_width = 216
        sidebar.setFixedWidth(self.sidebar_width)
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(12, 20, 12, 16)
        layout.setSpacing(2)
        name = QLabel("Omnigram", objectName="appTitle")
        name.setContentsMargins(11, 0, 0, 12)
        layout.addWidget(name)
        for page, text, show in ((self.accounts_page, tr("Accounts"), self.show_accounts),
                                 (self.chats_page, tr("Chats"), self.show_chats),
                                 (self.runs_page, tr("Broadcasts"), self.show_runs),
                                 (self.jobs_page, tr("Jobs"), self.show_jobs),
                                 (self.proxies_page, tr("Proxies"), self.show_proxies),
                                 (self.tools_page, tr("All tools"), self.show_tools)):
            add(page, text, show)
        layout.addSpacing(16)
        layout.addWidget(QLabel(tr("Pinned"), objectName="navHeading"))
        pinned = QWidget()
        self.pinned = QVBoxLayout(pinned)
        self.pinned.setContentsMargins(0, 0, 0, 0)
        self.pinned.setSpacing(0)
        area = QScrollArea(widgetResizable=True, frameShape=QFrame.NoFrame,
                           horizontalScrollBarPolicy=Qt.ScrollBarAlwaysOff)
        area.setWidget(pinned)
        layout.addWidget(area, 1)
        for page, text, show in ((self.server_page, tr("Server"), self.show_server),
                                 (self.limits_page, tr("Limits"), self.show_limits),
                                 (self.settings_page, tr("Settings"), self.show_settings)):
            add(page, text, show)
        self.refresh_favorites()
        self.sync_nav()
        return sidebar

    def _status_bar(self):
        """The last log line, or a notice while there is one, and the log behind a button."""
        bar = self.statusBar()
        bar.setSizeGripEnabled(False)
        bar.setContentsMargins(12, 0, 12, 0)
        self.last_line = QLabel(objectName="muted", textFormat=Qt.PlainText)
        self.last_line.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.log_button = QPushButton(tr("Show log"), checkable=True)
        self.log_button.toggled.connect(self.log_view.setVisible)
        self.log_button.toggled.connect(lambda on: self.log_button.setText(tr("Hide log") if on else tr("Show log")))
        self.last_mark = QLabel()
        bar.addWidget(self.last_mark)
        bar.addWidget(self.last_line, 1)
        bar.addPermanentWidget(self.log_button)
        bar.messageChanged.connect(lambda text: theme.changed(bar, "notice", bool(text)))

    def _accounts_page(self) -> QWidget:
        add = QPushButton(tr("Add accounts"), objectName="menu")
        menu = QMenu(add)
        for item_id in ("import_sessions", "import_tdata", "paste_strings", "login_phone", "restore"):
            label, icon, handler = FUNCS[item_id]
            menu.addAction(icons.get(icon), tr(label), lambda h=handler: h(self))
        add.setMenu(menu)
        self.check_all = QPushButton(tr("Check all"), objectName="primary")
        self.check_all.clicked.connect(lambda: self.check(self.model.accounts))
        self.count_label = QLabel(objectName="muted")  # "N shown · M total · K ticked", kept live for big pools
        top = header(tr("Accounts"), add, self.check_all)
        top.insertWidget(1, self.count_label, 0, Qt.AlignBottom)
        self.count_label.setContentsMargins(2, 0, 0, 5)
        top.setContentsMargins(24, 20, 24, 12)

        self.key = StatusKey()
        self.key.changed.connect(self.apply_filters)
        states = QHBoxLayout()
        states.setContentsMargins(24, 0, 24, 10)
        states.addWidget(self.key)

        self.search = QLineEdit(placeholderText=tr("Search by name, username or phone"), clearButtonEnabled=True)
        self.search.addAction(icons.get("search", theme.MUTED), QLineEdit.LeadingPosition)
        self.search.textChanged.connect(self.apply_filters)
        self.combos = {}
        for key, options in [
            ("spam", [(tr("Spam: all"), None), (tr("Clean"), "clean"), (tr("Limited"), "limited"),
                      (tr("Unchecked"), "")]),
            ("has_proxy", [(tr("Proxy: all"), None), (tr("With proxy"), True), (tr("Without proxy"), False)]),
            ("geo", [(tr("Country: all"), None)]),  # filled from the accounts in changed()
        ]:
            combo = self.combos[key] = QComboBox(sizeAdjustPolicy=QComboBox.AdjustToContents)
            for text, value in options:
                combo.addItem(text, value)
            combo.currentIndexChanged.connect(self.apply_filters)
        self.reset = QPushButton(tr("Reset"))
        self.reset.clicked.connect(self.reset_filters)
        self.trash_dead = QPushButton(icons.get("trash", theme.BAD), tr("Delete dead"), objectName="danger")
        self.trash_dead.clicked.connect(
            lambda: self.trash([a for a in self.model.accounts if a.status == "dead"]))
        columns = QPushButton(tr("Columns"), objectName="menu")
        columns.setMenu(self._columns_menu(columns))
        filters = QHBoxLayout()
        filters.setContentsMargins(24, 0, 24, 8)
        filters.setSpacing(8)
        filters.addWidget(self.search, 1)
        for widget in (*self.combos.values(), self.reset, self.trash_dead, columns):
            filters.addWidget(widget)

        self.table = QTableView(sortingEnabled=True, showGrid=False, wordWrap=False)
        self.table.setModel(self.filter)
        self.table.setItemDelegate(AccountDelegate(self.table))
        self.table.sortByColumn(1, Qt.AscendingOrder)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(38)
        head = self.table.horizontalHeader()
        for place, column in enumerate(ORDER):
            head.moveSection(head.visualIndex(column), place)
        head.setSectionResizeMode(2, QHeaderView.Stretch)
        head.setSectionResizeMode(0, QHeaderView.Fixed)
        for column, width in WIDTHS.items():
            head.resizeSection(column, max(width, head.sectionSizeHint(column)) if column else width)
        widest = max(self.table.fontMetrics().horizontalAdvance(tr(text)) for text in STATUS.values())
        head.resizeSection(5, widest + 46)  # the symbol and the room around it
        self.roomy = True
        head.setContextMenuPolicy(Qt.CustomContextMenu)
        head.customContextMenuRequested.connect(lambda pos: columns.menu().exec(head.mapToGlobal(pos)))
        self.select_all = QCheckBox(head)
        self.select_all.setToolTip(tr("Select all"))
        self.select_all.setAccessibleName(tr("Select all"))
        self.select_all.toggled.connect(self.select_visible)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self.context_menu)
        self.table.doubleClicked.connect(
            lambda index: index.column() and self.open_chats(self.model.accounts[self.filter.mapToSource(index).row()]))
        self.table.selectionModel().selectionChanged.connect(lambda *_: self._choice_soon.start())

        self.list_stack = QStackedWidget()
        self.list_stack.addWidget(self.table)
        self.list_stack.addWidget(self._empty_state(
            tr("No accounts yet"),
            tr("Bring in Telethon or Pyrogram session files, session strings, a Telegram Desktop folder, or log in with a "
               "phone number."),
            [(tr("Import sessions"), self.import_sessions), (tr("Import tdata"), self.import_tdata),
             (tr("Paste session strings"), lambda: PasteStringsDialog(self).exec()),
             (tr("Log in with number"), self.login_with_phone)]))
        self.list_stack.addWidget(self._empty_state(
            tr("No account matches"), tr("Change the search or the filters to see accounts again."),
            [(tr("Reset"), self.reset_filters)]))

        self.panel = AccountPanel(self)
        left = QVBoxLayout()
        left.setSpacing(0)
        left.addLayout(top)
        left.addLayout(states)
        left.addLayout(filters)
        left.addWidget(self.list_stack, 1)
        page = QWidget(objectName="page")
        layout = QHBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addLayout(left, 1)
        layout.addWidget(self.panel)
        return page

    def _empty_state(self, title: str, text: str, buttons) -> QWidget:
        empty = QWidget()
        box = QVBoxLayout(empty)
        box.setContentsMargins(24, 40, 24, 24)
        box.setSpacing(10)
        box.addWidget(theme.heading(title))
        note = theme.muted(text)
        note.setMaximumWidth(520)
        box.addWidget(note)
        row = QHBoxLayout()
        row.setContentsMargins(0, 8, 0, 0)
        for i, (label, handler) in enumerate(buttons):
            button = QPushButton(label, objectName="" if i else "primary")
            button.clicked.connect(lambda _=False, h=handler: h())
            row.addWidget(button)
        row.addStretch()
        box.addLayout(row)
        box.addStretch()
        return empty

    # ---- columns ----------------------------------------------------------------------------------

    def _columns_menu(self, parent) -> QMenu:
        menu = QMenu(parent)
        self.column_actions = {}
        for column in ORDER:
            if column in (0, 2):  # the ticks and the account itself always show
                continue
            action = self.column_actions[column] = menu.addAction(tr(COLUMNS[column]))
            action.setCheckable(True)
            action.triggered.connect(self.on_columns)
        return menu

    def on_columns(self):
        self.settings.set("columns", [column for column, action in self.column_actions.items() if action.isChecked()])
        self.fit()

    def fit(self):
        """What the window's width leaves room for: the panel, then the accounts' names. They need it more than the
        other columns, which get narrow first; then the folder goes, unless the user picked the columns."""
        width = self.width()
        self.panel.setVisible(width >= 1240)
        self.panel.setFixedWidth(320 if width >= 1400 else 284)
        self.combos["geo"].setVisible(width >= 1320 or self.combos["geo"].currentData() is not None)
        picked, head = self.settings.get("columns", None), self.table.horizontalHeader()
        shown = SHOWN if picked is None else picked
        full = {column: max(WIDTHS[column], head.sectionSizeHint(column)) for column in TIGHT}
        tight = TIGHT | {8: max(TIGHT[8], self.table.fontMetrics().horizontalAdvance(tr("No proxy")) + 46)}
        room = width - self.sidebar_width - (self.panel.width() if self.panel.isVisibleTo(self) else 0) - WIDTHS[0] - 10
        room -= sum(head.sectionSize(column) or WIDTHS[column] for column in shown if column != 2 and column not in TIGHT)
        roomy = room - sum(full[column] for column in TIGHT if column in shown) >= NAME_ROOM
        if not roomy and picked is None and room - sum(tight.values()) < NAME_ROOM:
            shown = [column for column in SHOWN if column != 9]
        for column, action in self.column_actions.items():
            action.setChecked(column in shown)
            self.table.setColumnHidden(column, column not in shown)
        if self.roomy != roomy:
            self.roomy = roomy
            for column, least in tight.items():
                head.resizeSection(column, full[column] if roomy else min(full[column], least))
        self.select_all.setGeometry(13, (self.table.horizontalHeader().height() - 20) // 2, 20, 20)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit()

    def showEvent(self, event):
        super().showEvent(event)
        theme.tint_title_bar(self)
        self.fit()

    def _settings_page(self) -> QWidget:
        settings = self.settings
        language = QComboBox()
        for code, name in i18n.LANGUAGES.items():
            language.addItem(name, code)
        language.setCurrentIndex(language.findData(i18n.language))
        api_id = QLineEdit(str(settings.get("api_id")), validator=QIntValidator(1, 2**31 - 1))
        api_hash = QLineEdit(str(settings.get("api_hash")), echoMode=QLineEdit.Password)
        bot_token = QLineEdit(str(settings.get("bot_token")), echoMode=QLineEdit.Password,
                              placeholderText=tr("from @BotFather; optional"))
        bot_owner = QLineEdit(str(settings.get("bot_owner")),
                              placeholderText=tr("numeric id; the only user it answers"))
        self.bot_proxy = QComboBox()  # filled from the pool each time the page is shown, see show_settings
        save = QPushButton(tr("Save"), objectName="primary")

        # AI (ai.py): a chat model writes the replies, Jev makes the decisions around them
        self.ai_provider = QComboBox()
        self.ai_provider.addItem("OpenRouter", "openrouter")
        self.ai_provider.addItem(tr("Custom (OpenAI-compatible)"), "custom")
        self.ai_provider.setCurrentIndex(max(0, self.ai_provider.findData(settings.get("ai_provider", "openrouter"))))
        self.ai_base_url = QLineEdit(str(settings.get("ai_base_url")), placeholderText="https://api.example.com/v1")
        self.ai_key = QLineEdit(str(settings.get("ai_key")), echoMode=QLineEdit.Password)
        self.ai_model = QComboBox(editable=True, minimumWidth=260)
        # the old Listener saved an empty model name, which must not hide the default (get() treats "" as unset)
        self.ai_model.setCurrentText(str(settings.get("ai_model", ai.DEFAULT_MODEL)))
        load_models = QPushButton(icons.get("refresh-cw"), tr("Load models"))
        load_models.clicked.connect(self.load_ai_models)
        model_row = QHBoxLayout()
        model_row.setSpacing(8)
        model_row.addWidget(self.ai_model, 1)
        model_row.addWidget(load_models)
        self.jev_via = QComboBox()
        self.jev_via.addItem("OpenRouter", "openrouter")
        self.jev_via.addItem(tr("TypeSafe (direct)"), "typesafe")
        self.jev_via.setCurrentIndex(max(0, self.jev_via.findData(settings.get("jev_via", "openrouter"))))
        self.jev_key = QLineEdit(str(settings.get("jev_key")), echoMode=QLineEdit.Password)
        self.jev_model = QLineEdit(str(settings.get("jev_model", "jev-latest")))
        test_ai = QPushButton(icons.get("activity"), tr("Test AI"))
        test_ai.clicked.connect(self.test_ai)
        self.ai_status = QLabel(objectName="muted", wordWrap=True)

        def store():
            config = self.ai_form_config()
            settings.update({
                "language": language.currentData(),
                "api_id": api_id.text(), "api_hash": api_hash.text().strip(), "bot_token": bot_token.text().strip(),
                "bot_owner": bot_owner.text().strip(), "bot_proxy": self.bot_proxy.currentData() or "",
                "ai_provider": config.provider, "ai_base_url": config.base_url, "ai_key": config.key,
                "ai_model": config.model, "jev_key": config.jev_key, "jev_model": config.jev_model,
                "jev_via": config.jev_via})
            self.settings_saved()
            if language.currentData() == i18n.language:
                self.statusBar().showMessage(tr("Settings saved"), 3000)
            else:
                self.statusBar().showMessage(tr("Settings saved. Restart Omnigram to change the language."), 10000)

        save.clicked.connect(store)
        open_folder = QPushButton(icons.get("folder-open"), tr("Open data folder"))
        open_folder.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.store.sessions.parent))))

        form = QFormLayout()
        form.addRow(tr("Language"), language)
        form.addRow("api_id", api_id)
        form.addRow("api_hash", api_hash)
        form.addRow(QLabel(tr("Get both at my.telegram.org → API development tools. Optional once you import a\n"
                              "session with its JSON: accounts use their own, others fall back to these, then to those."),
                           objectName="muted"))
        form.addRow(tr("Status bot token"), bot_token)
        form.addRow(tr("Your user id"), bot_owner)
        form.addRow(tr("Status bot proxy"), self.bot_proxy)
        form.addRow(QLabel(tr("Remote control bot: answers /stats and /check, only to that user id.\n"
                              "Account statistics shows the id of any imported account. Without a proxy the bot\n"
                              "connects from your own IP, and starting it asks you to confirm that."),
                           objectName="muted"))
        form.addRow(theme.heading(tr("AI")))
        form.addRow(tr("Provider"), self.ai_provider)
        form.addRow(tr("Endpoint"), self.ai_base_url)
        form.addRow(tr("API key"), self.ai_key)
        form.addRow(tr("Default model"), model_row)
        form.addRow(QLabel(tr("The model writes replies. Accounts and chats can pick another one in their AI "
                              "settings."),
                           objectName="muted"))
        form.addRow(tr("Jev via"), self.jev_via)
        self.jev_key_label = QLabel()
        form.addRow(self.jev_key_label, self.jev_key)
        form.addRow(tr("Jev model"), self.jev_model)
        self.jev_note = QLabel(objectName="muted", wordWrap=True)
        form.addRow(self.jev_note)
        form.addRow(test_ai, self.ai_status)

        def show_ai_rows():
            """Only the rows that apply: no endpoint for OpenRouter; no Jev key when OpenRouter's covers it."""
            config = self.ai_form_config()
            form.setRowVisible(self.ai_base_url, config.provider == "custom")
            form.setRowVisible(self.jev_key, config.jev_needs_own_key)
            self.jev_key_label.setText(tr("TypeSafe API key") if config.jev_via == "typesafe" else
                                        tr("OpenRouter key for Jev"))
            self.jev_key.setPlaceholderText(tr("from typesafe.ai") if config.jev_via == "typesafe" else
                                            tr("your OpenRouter key (the provider above isn't OpenRouter)"))
            shared = "" if config.jev_needs_own_key else tr(" It uses the OpenRouter key above.")
            self.jev_note.setText(tr("Jev (TypeSafe's decision model) makes the calls around each reply: the contact's "
                                     "language and mood, whether a message needs a reply, when you should take over, "
                                     "bots, and a check of each draft.{} Without a key for it, every message is "
                                     "answered unless the model itself hands off.", shared))

        self.ai_provider.currentIndexChanged.connect(show_ai_rows)
        self.jev_via.currentIndexChanged.connect(show_ai_rows)
        show_ai_rows()
        about = QPushButton(tr("About Omnigram"))
        about.clicked.connect(self.about)
        form.setHorizontalSpacing(20)
        form.setVerticalSpacing(12)
        data = QHBoxLayout()
        data.addWidget(open_folder)
        data.addWidget(about)
        data.addStretch()
        body = QWidget()
        body.setMaximumWidth(760)
        inner = QVBoxLayout(body)
        inner.setContentsMargins(*MARGINS)
        inner.setSpacing(16)
        inner.addLayout(header(tr("Settings"), save))
        inner.addLayout(form)
        inner.addWidget(QLabel(tr("Data: {}", self.store.sessions.parent), objectName="muted", wordWrap=True,
                               textInteractionFlags=Qt.TextSelectableByMouse))
        inner.addLayout(data)
        inner.addStretch()
        return scrolled(body)

    # ---- pinned tools -------------------------------------------------------------------------------

    def favorites(self) -> list[str]:
        favorites = self.settings.get("favorites", [])
        favorites = [favorites] if isinstance(favorites, str) else favorites  # QSettings kept one as a plain string
        return [f for f in favorites if f in FUNCS]

    def toggle_favorite(self, item_id: str):
        favorites = self.favorites()
        favorites = [f for f in favorites if f != item_id] if item_id in favorites else favorites + [item_id]
        self.settings.set("favorites", favorites)
        self.refresh_favorites()

    def refresh_favorites(self):
        while item := self.pinned.takeAt(0):
            if widget := item.widget():
                widget.hide()
                widget.deleteLater()
        favorites = self.favorites()
        if not favorites:
            hint = theme.muted(tr("Pin the tools you use most: the star in All tools."))
            hint.setContentsMargins(11, 4, 8, 0)
            self.pinned.addWidget(hint)
        for item_id in favorites:
            label, _, handler = FUNCS[item_id]
            button = CountButton(tr(label), "nav", lambda h=handler: h(self))
            button.setToolTip(tr("Right-click to remove it from here"))
            button.setContextMenuPolicy(Qt.CustomContextMenu)
            button.customContextMenuRequested.connect(lambda _, i=item_id: self.unpin_menu(i))
            self.pinned.addWidget(button)
        self.pinned.addStretch()
        self.tools_page_widget.show_pins()

    def unpin_menu(self, item_id: str):
        menu = QMenu(self)
        menu.addAction(tr("Remove from the sidebar"), lambda: self.toggle_favorite(item_id))
        menu.exec(QCursor.pos())

    # ---- pages ------------------------------------------------------------------------------------

    def sync_nav(self):
        """The sidebar shows the page that is open."""
        page = self.stack.currentIndex()
        for index, button in self.nav.items():
            button.setChecked(index == (self.jobs_page if page == self.dashboard_page else page))

    def refresh_nav(self):
        jobs = self.jobs()
        running = sum(job_kind(key) == "broadcast" for key, *_ in jobs)
        server = {"online": tr("online"), "connecting": tr("connecting"), "offline": tr("offline")}
        profile = limits.active(self.settings)[0]
        for page, value in ((self.accounts_page, len(self.model.accounts)),
                            (self.chats_page, len(self.chat_windows) or ""),
                            (self.runs_page, tr("{} running", running) if running else ""),
                            (self.jobs_page, len(jobs) or ""),
                            (self.proxies_page, len(self.model.proxy_names) or ""),
                            (self.server_page, server.get(self.remote.state, "")),
                            (self.limits_page, tr(next(name for key, name, _ in PROFILES if key == profile)))):
            self.nav[page].set_count(value)

    def show_accounts(self):
        self.stack.setCurrentIndex(self.accounts_page)

    def show_chats(self):
        self.stack.setCurrentIndex(self.chats_page)

    def show_jobs(self):
        self.jobs_page_widget.refresh()
        self.stack.setCurrentIndex(self.jobs_page)

    def show_tools(self):
        self.tools_page_widget.refresh()
        self.stack.setCurrentIndex(self.tools_page)
        self.tools_page_widget.search.setFocus()
        self.tools_page_widget.search.selectAll()

    def find(self):
        """Ctrl+F: the search of the open page, else the one of the accounts."""
        search = getattr(self.stack.currentWidget(), "search", None)
        if search is None:
            self.show_accounts()
            search = self.search
        search.setFocus()
        search.selectAll()

    # ---- who and what -----------------------------------------------------------------------------

    def jobs(self) -> list[tuple[str, str, str]]:
        """Everything running: (key, session, "local" | "server")."""
        return [(key, job_session(key), "local") for key in self.engine.jobs] + [
            (key, job_session(key), "server") for key in self.remote.jobs]

    def stop_job(self, key: str):
        """Stop a job from the panel or the Jobs page. A chat window's connection ends with its window."""
        if job_kind(key) == "chat" and (chat_window := self.chat_windows.get(job_session(key))):
            chat_window.close()
        elif key == "bot":
            self.toggle_bot()
        else:
            self.stop_task(key)

    def on_run_progress(self, payload: dict):
        counts = payload["row"]["counts"]
        total = sum(counts.values())
        left = counts.get("waiting", 0) + counts.get("sending", 0)
        self.run_progress[f"broadcast/{runs.session_of(payload['run'])}"] = tr("{} of {}", total - left, total)
        if not self._progress_soon.isActive():
            self._progress_soon.start()

    def job_progress(self, key: str) -> str:
        """How far a broadcast or a warm-up is, "41 of 129"; empty for jobs without an end."""
        if job_kind(key) == "broadcast":
            return self.run_progress.get(key, "")
        job = self.engine.jobs.get(key)
        if job_kind(key) == "warmup" and job and job.record and isinstance(job.record["args"][0], list):
            return tr("{} of {}", job.record["args"][3] if len(job.record["args"]) > 3 else 0, len(job.record["args"][0]))
        return ""

    def refresh_progress(self):
        self.panel.refresh()
        self.jobs_page_widget.refresh()

    def proxy_name(self, url: str) -> str:
        return self.model.proxy_name(url)

    def usage(self, account: Account) -> tuple[int, int] | None:
        """(messages sent in the last 24 h, the daily limit); None for an account on the server, whose file is there."""
        if account.placement == "server":
            return None
        read, use = self._usage.get(account.session, (0, None))
        if use is None or time.monotonic() - read > USAGE_FOR:
            data = limits.Ledger(self.engine.root / usage_path(account.session)).read()
            pace = limits.Pace(self.settings, limits.Ledger(data=data))
            limit = pace.limit("send").day
            use = limit - pace.left("send")[1], limit
            self._usage[account.session] = time.monotonic(), use
        return use

    def attention(self) -> list[tuple[str, str, int, object]]:
        """What needs the user: (symbol, text, how many accounts, a function that shows them)."""
        accounts = self.model.accounts

        def show(status=None, **filters):
            self.reset_filters()
            for key, value in filters.items():
                self.combos[key].setCurrentIndex(self.combos[key].findData(value))
            self.key.pick(status)

        found = [("error", tr("Error"), sum(a.status == "error" for a in accounts), lambda: show("error")),
                 ("dead", tr("Dead"), sum(a.status == "dead" for a in accounts), lambda: show("dead")),
                 ("limited", tr("Limited by Telegram"), sum(a.spam == "limited" for a in accounts),
                  lambda: show(spam="limited")),
                 ("direct", tr("Without proxy"), sum(not a.proxy for a in accounts), lambda: show(has_proxy=False))]
        return [entry for entry in found if entry[2]]

    def refresh_choice(self):
        """The chosen accounts changed, or something about them."""
        self.panel.refresh()
        if self.stack.currentIndex() == self.tools_page:
            self.tools_page_widget.refresh()

    def clear_choice(self):
        self.model.set_checked({a.session for a in self.model.accounts}, False)
        self.table.clearSelection()
        self.select_all.setChecked(False)

    def choose_first(self, message: str):
        """The action needs accounts: say so where they can be chosen."""
        self.show_accounts()
        self.statusBar().showMessage(message, 5000)

    # ---- plumbing -------------------------------------------------------------------------------

    @Slot(object)
    def _invoke(self, fn):
        fn()

    def run(self, coro, on_done) -> Future:
        """Schedule coro (or any awaitable, e.g. a call()) on the Telethon loop; on_done(future) runs back on the
        GUI thread."""
        if not asyncio.iscoroutine(coro):
            coro = _awaited(coro)
        future = asyncio.run_coroutine_threadsafe(coro, telegram.LOOP)
        future.add_done_callback(lambda f: self._call.emit(lambda: on_done(f)))
        return future

    def call(self, account: Account, coro_fn, *args):
        """coro_fn(session_path, api_id, api_hash, proxy, *args) as an awaitable engine Call — or, for an account
        on the server, a RemoteCall that runs it there. credentials() must already have passed. Pass
        emitter()/Progress/AIConfig markers for callbacks, so the call can be saved (and resumed) or sent."""
        if account.placement == "server":
            return self.remote.call(account, coro_fn, *args)
        return self.engine.call(account, coro_fn, *args)

    def log_result(self, account: Account, future: Future, describe):
        name = account.name or account.session
        try:
            self.log(f"✓ [{name}] {describe(future.result())}")
        except Exception as e:
            self.log(f"✗ [{name}] {type(e).__name__}: {e}")

    def log(self, message: str):
        line = f"{datetime.now():%H:%M:%S}  {message}"
        self.log_view.appendPlainText(line)
        sign, _, rest = message.partition("\n")[0].partition(" ")
        state = theme.LOG_MARKS.get(sign)
        self.last_mark.setVisible(state is not None)
        self.last_mark.setPixmap(theme.mark(state).pixmap(16, 16) if state else QPixmap())
        self.last_line.setText(f"{line[:8]}  {rest if sign in theme.LOG_MARKS else message.partition(chr(10))[0]}")
        if self.engine.jobs and not self._progress_soon.isActive():
            self._progress_soon.start()

    def emitter(self, account: Account, symbol: str = "◉") -> Emit:
        """A line-emitter argument for call(): where the job runs, emit(str) logs '<symbol> [name] line'. Every
        new long-running feature should use this instead of its own."""
        return Emit(symbol)

    def on_engine_event(self, kind: str, payload: dict):
        """Engine events, on the GUI thread."""
        if kind == "log":
            self.log(payload["line"])
        elif kind == "opted_out":
            self.settings_saved()  # the server's copy follows
        elif kind == "run_event":
            self.runs_page_widget.on_event(payload)
            self.on_run_progress(payload)
            if payload["event"]["e"] == "sent":  # its account has one message less left today
                self._usage.pop(runs.session_of(payload["run"]), None)
                self.table.viewport().update()
        elif kind == "job_ended":
            self.on_task_ended(payload)
            self.runs_page_widget.on_job(payload["key"])
        elif kind == "job_started":
            self._work_soon.start()
            self.runs_page_widget.on_job(payload["key"])
        elif kind == "account" and payload["account"] in self.model.accounts:
            self.model.account_changed(payload["account"])
            self.changed_soon()

    def reload(self):
        """Re-read the sessions folder, keeping the live Account objects so in-flight checks still land. Accounts
        another desktop moved to the connected server show too (they have no session file here)."""
        self.model.proxy_names = {p.url: p.name for p in self.store.load_proxies()}
        current = {a.session: a for a in self.model.accounts}
        accounts = [current.get(a.session, a) for a in self.store.load()]
        known = {a.session for a in accounts}
        accounts += [current.get(s, a) for s, a in self.remote.accounts.items() if s not in known]
        for account in accounts:
            if account.session in self.remote.accounts and account.session not in known:
                account.placement = "server"
        self.model.set_accounts(accounts)
        self.changed()

    def changed_soon(self):
        """Coalesce save+recompute during bulk work: N per-account results cost one save, not N.
        A batch always ends with a direct changed() (see on_account_result), so nothing is lost."""
        self._save_soon.start()  # QTimer, singleShot; restarting just pushes the deadline out

    def changed(self):
        self._save_soon.stop()
        accounts = self.model.accounts
        self.store.save(accounts)
        on_server = [a for a in accounts if a.placement == "server"]
        if on_server and self.remote.state == "online":  # the desktop's edits (proxy, folder, …) reach the server
            self.run(self.remote.push_meta(on_server), lambda f: f.exception() and self.log(
                tr("✗ server: {}", f.exception())))
        self.key.set_counts(len(accounts), Counter(a.status for a in accounts))
        self.check_all.setEnabled(bool(accounts))
        geo = self.combos["geo"]
        wanted = geo.currentData()
        geo.blockSignals(True)
        while geo.count() > 1:
            geo.removeItem(1)
        for region in sorted({a.geo for a in accounts} - {""}):
            geo.addItem(region, region)
        geo.setCurrentIndex(max(0, geo.findData(wanted)) if wanted else 0)
        geo.blockSignals(False)
        self.apply_filters()
        self.refresh_work()

    def refresh_work(self):
        """Jobs, numbers and whoever is chosen: everything that follows the work going on."""
        self.refresh_nav()
        self.panel.refresh()
        self.jobs_page_widget.refresh()
        if self.stack.currentIndex() == self.dashboard_page:
            self.statistics_widget.refresh()

    def show_dashboard(self):
        self.statistics_widget.refresh()
        self.stack.setCurrentIndex(self.dashboard_page)

    def apply_filters(self):
        status, filters = self.key.value(), {key: combo.currentData() for key, combo in self.combos.items()}
        self.filter.set(self.search.text(), {"status": status, **filters})
        self.reset.setVisible(bool(self.search.text()) or status is not None or any(
            value is not None for value in filters.values()))
        self.trash_dead.setVisible(status == "dead" and any(a.status == "dead" for a in self.model.accounts))
        self.list_stack.setCurrentIndex(0 if self.filter.rowCount() else 2 if self.model.accounts else 1)
        self.refresh_count()
        self._choice_soon.start()

    def refresh_count(self):
        shown, total, ticked = self.filter.rowCount(), len(self.model.accounts), len(self.model.checked)
        parts = [tr("{} shown", shown) if shown != total else tr("{} total", total)]
        if shown != total:
            parts.append(tr("{} total", total))
        if ticked:
            parts.append(tr("{} ticked", ticked))
        self.count_label.setText("  ·  ".join(parts))

    def reset_filters(self):
        self.search.clear()
        for combo in self.combos.values():
            combo.setCurrentIndex(0)
        self.key.pick(None)

    def visible_accounts(self) -> list[Account]:
        return [self.model.accounts[self.filter.mapToSource(self.filter.index(row, 0)).row()]
                for row in range(self.filter.rowCount())]

    def select_visible(self, on: bool):
        self.model.set_checked({a.session for a in self.visible_accounts()}, on)

    def targets(self) -> list[Account]:
        """Ticked accounts, or the highlighted rows when nothing is ticked."""
        ticked = [a for a in self.model.accounts if a.session in self.model.checked]
        if ticked:
            return ticked
        rows = {self.filter.mapToSource(i).row() for i in self.table.selectionModel().selectedRows()}
        return [self.model.accounts[row] for row in sorted(rows)]

    def context_menu(self, pos=None, at: QWidget | None = None):
        """Right-click on the table, or under the button `at`; with neither it opens at the cursor."""
        menu = QMenu(self)
        for entry in ACCOUNT_MENU:
            if entry is None:
                menu.addSeparator()
                continue
            label, icon, handler = entry
            # QMenu reads "&" as a keyboard-shortcut marker ("Sessions & access" showed as "Sessions _access")
            menu.addAction(icons.get(icon), tr(label).replace("&", "&&"), lambda h=handler: h(self))
        menu.exec(at.mapToGlobal(at.rect().bottomLeft()) if at else
                  self.table.viewport().mapToGlobal(pos) if pos else QCursor.pos())

    @property
    def template_store(self) -> TemplateStore:
        """Named templates (templates.json) shared by mailing dialogs and the first-DM link."""
        return TemplateStore(self.store.templates)

    def busy(self, account: Account, own: str = "") -> bool:
        """The session file is held: being checked or running a job (a listener is a job too). `own` is the job
        kind whose dialog is opening (it must still open, to show Stop). See Engine.busy. A server account is
        busy with the server's jobs, or while the server is offline (its local session is a locked backup)."""
        if account.placement == "server":
            return bool(self.remote.busy(account.session, own) or account.session in self.engine.pending)
        return bool(self.engine.busy(account.session, own))

    def one_target(self, own: str = "", account: Account | None = None) -> Account | None:
        """Exactly one ticked/selected account (or `account`, e.g. a double-clicked row), with credentials set,
        its session file free, and a proxy (or the user's explicit OK to connect from their own IP).
        `own`: see busy()."""
        accounts = [account] if account else self.targets()
        if len(accounts) != 1:
            self.choose_first(tr("Tick or select exactly one account for this"))
            return None
        account = accounts[0]
        if self.busy(account, own):
            why = self.remote.busy(account.session, own) if account.placement == "server" else ""
            self.statusBar().showMessage(tr(
                "That account is busy ({})", why or tr('being checked, running a job, or listening')),
                                         4000)
            return None
        if account.placement == "server":  # the server has its credentials and proxy
            return account
        if not self.credentials(account):
            return None
        if own and self.task_running(f"{own}/{account.session}"):  # already connected; the dialog only manages it
            return account
        return account if self.allow_connect([account]) else None

    def warn_direct(self, text: str, skip_label: str = "") -> str | None:
        """The own-IP warning. Returns 'connect', 'skip' (only offered when skip_label is set) or None = cancel.
        Modal. Cancel is the default button, so Enter/Esc never exposes the user's IP, and "Connect" stays
        disabled until the user ticks that they understand their IP will be exposed."""
        box = QMessageBox(QMessageBox.Warning, tr("No proxy — your own IP"), text, parent=self)
        box.setWindowModality(Qt.ApplicationModal)
        box.setInformativeText(tr("Connecting without a proxy shows Telegram your real IP address. "
                                  "Assign a proxy first (Proxies in the sidebar) to avoid that."))
        understood = QCheckBox(tr("I understand this exposes my real IP address to Telegram"),
                               box)  # parent: box owns it
        box.setCheckBox(understood)
        connect = box.addButton(tr("Connect from my IP"), QMessageBox.DestructiveRole)
        connect.setObjectName("danger")
        connect.setEnabled(False)
        understood.toggled.connect(connect.setEnabled)
        skip = box.addButton(skip_label, QMessageBox.AcceptRole) if skip_label else None
        cancel = box.addButton(QMessageBox.Cancel)
        box.setDefaultButton(cancel)
        box.setEscapeButton(cancel)
        box.exec()
        clicked = box.clickedButton()
        return "connect" if clicked is connect else "skip" if skip is not None and clicked is skip else None

    def allow_connect(self, accounts: list[Account], ask: bool = True) -> list[Account] | None:
        """Every path that connects an account goes through here. Accounts with a proxy pass; proxy-less ones
        need the user's OK. ask=False (nobody at the screen, e.g. the status bot) leaves them out.
        Returns the accounts that may connect, or None if the user cancelled."""
        direct = [a for a in accounts if not a.proxy and a.placement == "local"]  # server accounts have one
        if not direct:
            return accounts
        proxied = [a for a in accounts if a not in direct]
        if not ask:
            return proxied
        answer = self.warn_direct(no_proxy_text(direct, len(accounts)),
                                  tr("Skip those {}", len(direct)) if proxied else "")
        return accounts if answer == "connect" else proxied if answer == "skip" else None

    def open_password_dialog(self):
        if account := self.one_target():
            PasswordDialog(self, account).exec()

    def open_sessions_dialog(self):
        if account := self.one_target():
            SessionsDialog(self, account).exec()

    def open_profile_dialog(self):
        if account := self.one_target():
            ProfileDialog(self, account).exec()

    def show_account_stats(self):
        if account := self.one_target():
            InfoDialog(self, tr("Statistics — {}", account.name or account.session),
                       self.call(account, telegram.account_stats),
                       lambda stats: "\n".join(f"{key}: {value}" for key, value in stats.items()),
                       status=tr("Loading account statistics…")).exec()

    def show_stars(self):
        if account := self.one_target():
            InfoDialog(self, tr("Stars & gifts — {}", account.name or account.session),
                       self.call(account, telegram.stars_and_gifts),
                       lambda r: tr("Stars: {}\n\nGifts on profile ({}):\n", r['stars'], len(r['gifts']))
                                 + ("\n".join(r["gifts"]) or tr("none")),
                       status=tr("Loading stars and gifts…")).exec()

    def search_channels(self):
        if not (account := self.one_target()):
            return
        query, ok = QInputDialog.getText(self, tr("Channel search"), tr("Search public groups and channels:"))
        if ok and query.strip():
            InfoDialog(self, tr("Search: {}", query.strip()), self.call(account, telegram.search_public, query.strip()),
                       lambda lines: "\n".join(lines) or tr("No results."),
                       status=tr("Searching for “{}”…", query.strip())).exec()

    def confirm(self, title: str, text: str) -> bool:
        return QMessageBox.question(self, title, text) == QMessageBox.Yes

    def open_chat_cleanup(self):
        if not (a := self.one_target()):
            return

        def leave(ids):
            if self.confirm(tr("Chat cleanup"), tr("Leave {} chat(s)? Groups and channels are left; "
                                               "private chats are deleted for this account only.", len(ids))):
                return self.call(a, telegram.leave, ids)

        ChatsDialog(self, a, tr("Chat cleanup"), lambda: self.call(a, telegram.dialogs),
                    [(tr("Leave / delete ticked"), leave, lambda n: tr("left or deleted {} chat(s)", n))]).exec()

    def open_join_requests(self):
        if not (a := self.one_target()):
            return

        def decline(ids):
            if self.confirm(tr("Join requests"), tr("Decline every pending request in {} chat(s)?", len(ids))):
                return self.call(a, telegram.resolve_join_requests, ids, False)

        ChatsDialog(self, a, tr("Join requests"), lambda: self.call(a, telegram.join_requests), [
            (tr("Approve all pending"), lambda ids: self.call(a, telegram.resolve_join_requests, ids, True),
             lambda n: tr("approved pending join requests in {} chat(s)", n)),
            (tr("Decline all pending"), decline, lambda n: tr("declined pending join requests in {} chat(s)", n)),
        ]).exec()

    def open_chat_dumper(self):
        if not (a := self.one_target()):
            return

        def dump(ids):
            folder = QFileDialog.getExistingDirectory(self, tr("Save chat dumps (JSON) to"))
            return self.call(a, telegram.dump, ids, folder) if folder else None

        ChatsDialog(self, a, tr("Chat dumper"), lambda: self.call(a, telegram.dialogs),
                    [(tr("Export ticked to JSON…"), dump, lambda n: tr("dumped {} message(s)", n))]).exec()

    def create_chat(self):
        if not (account := self.one_target()):
            return
        title, ok = QInputDialog.getText(self, tr("Chat creator"), tr("Title:"))
        if not ok or not title.strip():
            return
        kind, ok = QInputDialog.getItem(self, tr("Chat creator"), tr("Type:"), [tr("Group"), tr("Channel")], 0, False)
        if not ok:
            return
        about, ok = QInputDialog.getText(self, tr("Chat creator"), tr("Description (optional):"))
        if not ok:
            return
        self.run(self.call(account, telegram.create_chat, title.strip(), about.strip(), kind == tr("Channel")),
                 lambda f: self.log_result(account, f, lambda t: tr("created {} '{}'", kind.lower(), t)))

    def open_scheduler(self):
        if account := self.one_target():
            ScheduleDialog(self, account).exec()

    # ---- mailing, engagement, audience, promotion, content, warm-up ------------------------------

    def open_templates(self):
        TemplatesDialog(self).exec()

    def open_broadcast(self):
        if account := self.one_target(own="broadcast"):
            BroadcastDialog(self, account).exec()

    def show_runs(self, wanted: str = ""):
        """Mailing → Runs; `wanted`: the id of a run to open."""
        self.stack.setCurrentIndex(self.runs_page)
        self.runs_page_widget.reload(wanted)

    def still_resting(self, account: Account) -> bool:
        """Say so when Telegram blocked the account within the last day (the job would refuse to start anyway)."""
        pace = limits.Pace(self.settings, limits.Ledger(self.engine.root / usage_path(account.session)))
        if (until := pace.rest_until()) <= limits.clock():
            return False
        QMessageBox.information(self, tr("Broadcast"), tr(
            "Telegram blocked this account: nothing can be sent before {}.", limits.when(until)))
        return True

    def start_broadcast(self, account: Account, run: Run) -> Future:
        return self.start_task(
            f"broadcast/{account.session}",
            self.call(account, telegram.run_broadcast, run.path, self.emitter(account), RunEvents()),
            tr("broadcast [{}] {}", account.name or account.session, when(run.started)))

    def continue_broadcast(self, run: Run):
        account, key = self.engine.account(run.session), f"broadcast/{run.session}"
        on_server = account.placement == "server"  # there the job itself refuses while the account has to rest
        if on_server and not self.server_ready():
            return
        job = self.engine.jobs.get(key)
        if verb := job.verb if job else self.remote.jobs.get(key):
            QMessageBox.information(self, tr("Broadcast"), tr("This account is already running another one: {}", verb))
        elif (on_server or not self.still_resting(account)) and self.one_target(account=account):
            self.start_broadcast(account, run)

    def open_auto_post(self):
        if account := self.one_target():
            AutoPostDialog(self, account).exec()

    def open_watch(self):
        if account := self.one_target(own="watch"):
            WatchDialog(self, account).exec()

    def open_comment_now(self):
        if account := self.one_target():
            CommentNowDialog(self, account).exec()

    def open_parser(self):
        if account := self.one_target():
            ParserDialog(self, account).exec()

    def open_funnel(self, kind: str):
        if account := self.one_target(own="funnel"):
            FunnelDialog(self, account, kind).exec()

    def open_number_checker(self):
        if account := self.one_target():
            NumberCheckerDialog(self, account).exec()

    def open_join(self):
        accounts = self.targets()
        if not accounts:
            self.choose_first(tr("Tick or select the accounts that should join"))
            return
        JoinDialog(self, accounts).exec()

    def open_inviter(self):
        if account := self.one_target(own="invite"):
            InviterDialog(self, account).exec()

    def open_boost(self):
        if account := self.one_target():
            BoostDialog(self, account).exec()

    def open_story_views(self):
        if account := self.one_target(own="stories"):
            StoryViewDialog(self, account).exec()

    def open_forwarder(self):
        if account := self.one_target(own="forward"):
            ForwarderDialog(self, account).exec()

    def open_cloner(self):
        if account := self.one_target(own="clone"):
            ClonerDialog(self, account).exec()

    def open_reporter(self):
        if account := self.one_target():
            ReporterDialog(self, account).exec()

    def open_warmup(self):
        accounts = self.targets()
        if not accounts:
            self.choose_first(tr("Tick or select the accounts to warm up"))
            return
        WarmupDialog(self, accounts).exec()

    def open_dialogues(self):
        if account := self.one_target(own="dialogues"):
            DialoguesDialog(self, account).exec()

    def open_online_keeper(self):
        if account := self.one_target(own="online"):
            OnlineKeeperDialog(self, account).exec()

    def open_randomizer(self):
        accounts = self.targets()
        if not accounts:
            self.choose_first(tr("Tick or select the accounts to randomize"))
            return
        RandomizerDialog(self, accounts).exec()

    # ---- long-running: listeners and the status bot ----------------------------------------------

    def open_listener_dialog(self):
        if account := self.one_target(own="listen"):
            ListenerDialog(self, account).exec()

    # ---- long jobs (engine.py runs them; persisted kinds resume after a restart) ---------------------

    def start_task(self, key: str, work, verb: str, on_done=None, quiet: bool = False) -> Future:
        """Run a cancellable long job under `key` (by convention 'kind/session'): a call() or any coroutine. It
        shows on the dashboard and marks the session busy; `stop_task(key)` cancels it. Kinds in
        engine.PERSISTED are saved and resumed after a restart. `on_done()` runs on the GUI thread however the
        job ends; `quiet` skips the "started" line (bulk starters log one line for the batch)."""
        if on_done:
            self.task_hooks[key] = on_done
        if isinstance(work, RemoteCall):  # a server account: the job runs (and is saved) there
            self.remote.jobs[key] = verb  # at once, so its dialog shows Stop; the server's events confirm it

            def started(future):
                if future.exception() is not None:
                    self.remote.jobs.pop(key, None)
                    self.on_task_ended({"key": key, "verb": verb, "outcome": "failed",
                                        "detail": str(future.exception())})
                    self.runs_page_widget.on_job(key)

            future = self.run(self.remote.start_job(key, work, verb), started)
        else:
            future = self.engine.start(key, work, verb)
        if not quiet:
            self.log(tr("→ {} started", verb) + (tr(" on the server") if isinstance(work, RemoteCall) else ""))
        self._work_soon.start()
        return future

    def stop_task(self, key: str) -> bool:
        if key in self.remote.jobs:
            self.run(self.remote.stop_job(key), lambda f: f.exception() and self.log(f"✗ {f.exception()}"))
            return True
        return self.engine.stop(key)

    def task_running(self, key: str) -> bool:
        return self.engine.running(key) or key in self.remote.jobs

    def on_task_ended(self, payload: dict):
        self.run_progress.pop(payload["key"], None)
        if hook := self.task_hooks.pop(payload["key"], None):
            hook()
        verb, detail = payload["verb"], payload["detail"]
        if payload["outcome"] == "stopped":
            self.log(tr("◉ {} stopped", verb))
        elif payload["outcome"] == "failed":
            self.log(f"✗ {verb}: {detail}")
        else:
            self.log(tr("✓ {} finished", verb) + (f": {detail}" if detail else ""))
        self._work_soon.start()

    # ---- warm-up: runs per account, saved to disk so a multi-day run survives a restart ----------

    def proxy_zones(self) -> dict[str, str]:
        """Proxy URL -> exit-IP timezone, from the pool's geo probe. Build once per batch, not per account."""
        return {p.url: p.tz for p in self.store.load_proxies() if p.tz}

    def start_warmup(self, account: Account, actions: list, targets: list[str], done: int = 0):
        """Run a scheduled warm-up. Its progress (`done`, argument 3) is saved after every action, so a restart
        resumes it; the saved job is removed when the run ends (finished, failed or stopped)."""
        self.start_task(f"warmup/{account.session}",
                        self.call(account, telegram.warmup_run, actions, targets, self.emitter(account), done,
                                  Progress(3)),
                        tr("warm-up [{}]", account.name or account.session), quiet=True)

    def show_limits(self):
        self.stack.setCurrentIndex(self.limits_page)

    def settings_saved(self):
        """Settings → Save: a connected server gets the part it uses."""
        self._usage.clear()  # the limits may have changed
        self.refresh_nav()
        if self.remote.state == "online":
            self.run(self.remote.push_settings(), lambda f: f.exception() and self.log(
                tr("✗ server: {}", f.exception())))

    def show_settings(self):
        """Open the Settings page, refreshing the bot's proxy choices from the pool (it changes meanwhile)."""
        saved = self.settings.get("bot_proxy")
        pool = self.store.load_proxies()
        self.bot_proxy.clear()
        self.bot_proxy.addItem(tr("No proxy — your own IP"), "")
        for p in pool:
            self.bot_proxy.addItem(p.name or proxies.describe(p.url)[1], p.url)
        if saved and saved not in {p.url for p in pool}:
            self.bot_proxy.addItem(tr("{} (not in the pool)", proxies.describe(saved)[1]), saved)
        self.bot_proxy.setCurrentIndex(max(0, self.bot_proxy.findData(saved)))
        self.stack.setCurrentIndex(self.settings_page)

    def toggle_bot(self):
        if self.remote.state == "online":  # with a server, the bot lives there (one bot, answering from one place)
            on = "bot" not in self.remote.jobs
            if on and self.engine.running("bot"):
                self.engine.stop("bot")
            self.run(self.remote.bot(on), lambda f: self.log(
                tr("✗ status bot: {}", f.exception()) if f.exception() else
                tr("◉ status bot {} on the server", tr('started') if on else tr('stopped'))))
            return
        if self.task_running("bot"):
            self.stop_task("bot")
            return
        if self.credentials() is None:
            return
        if why := self.engine.bot_ready():
            self.show_settings()
            self.statusBar().showMessage(why[0].upper() + why[1:])
            return
        if not self.settings.get("bot_proxy") and \
                self.warn_direct(tr("The status bot has no proxy (Settings → Status bot proxy).")) != "connect":
            return
        self.engine.start_bot()
        self.log(tr("◉ status bot started (answers /stats and /check from your user id only)"))
        self.refresh_work()

    def on_gui(self, fn):
        """Called on the Telethon thread: run fn() on the GUI thread and hand its result back as an awaitable."""
        result = Future()

        def compute():
            try:
                result.set_result(fn())
            except Exception as e:
                result.set_exception(e)

        self._call.emit(compute)
        return asyncio.wrap_future(result)

    def ask_user(self, prompt: str, secret: bool):
        """telegram.login's `ask`: a text prompt on the GUI thread; None if cancelled. Answers are never logged."""
        def ask():
            text, ok = QInputDialog.getText(self, tr("Log in with number"), prompt,
                                            QLineEdit.Password if secret else QLineEdit.Normal)
            return text if ok else None
        return self.on_gui(ask)

    def login_with_phone(self):
        credentials = self.credentials()
        if credentials is None:
            return
        phone, ok = QInputDialog.getText(self, tr("Log in with number"),
                                         tr("Phone number, international format (+…):"))
        digits = "".join(c for c in phone if c.isdigit())
        if not ok or not digits:
            return
        path = self.store.sessions / f"{digits}.session"
        if path.exists() or digits in self.engine.pending:
            QMessageBox.warning(self, tr("Log in with number"), tr("There is already a session for +{}.", digits))
            return
        proxy = self.pick_login_proxy()
        if proxy is None:
            return
        self.engine.pending.add(digits)  # keeps reload()/checks off the half-made session file
        self.log(tr("→ logging in +{}", digits) + (tr(" via proxy…") if proxy else tr(" from your own IP…")))
        self.run(telegram.login(path, *credentials, proxy, f"+{digits}", self.ask_user),
                 lambda f: self.on_login(path, credentials, proxy, f))

    def pick_login_proxy(self) -> str | None:
        """A pool proxy URL, '' after the user accepted the own-IP warning, or None = cancel."""
        pool = self.store.load_proxies()
        direct = tr("No proxy — connect from my own IP")
        labels = [f"{i}. {p.name or proxies.describe(p.url)[1]}  ({proxies.describe(p.url)[0]}"
                  + (tr(", last ping failed)") if p.ping is not None and p.ping < 0 else ")")
                  for i, p in enumerate(pool, 1)]  # numbered, so same-named proxies stay distinct
        if pool:
            choice, ok = QInputDialog.getItem(self, tr("Log in with number"), tr("Connect through:"),
                                              labels + [direct], 0,
                                              False)
            if not ok:
                return None
            if choice != direct:
                return pool[labels.index(choice)].url
        return "" if self.warn_direct(tr("This login has no proxy.")) == "connect" else None

    def on_login(self, path: Path, credentials: tuple[int, str], proxy: str, future: Future):
        self.engine.pending.discard(path.stem)
        try:
            fields = future.result()
        except Exception as e:
            for leftover in (path, path.with_name(path.name + "-journal")):
                leftover.unlink(missing_ok=True)
            self.log(tr("✗ login +{}: {}: {}", path.stem, type(e).__name__, e))
            self.reload()  # drop it from the table if a reload picked it up meanwhile
            return
        self.reload()
        for account in self.model.accounts:
            if account.session == path.stem:
                for key, value in fields.items():
                    setattr(account, key, value)
                account.api_id, account.api_hash = credentials  # the session belongs to this app from now on
                account.proxy = proxy  # keep using the address it logged in from
        self.changed()
        self.log(tr("✓ logged in {}", fields['name'] or '+' + path.stem))

    # ---- actions --------------------------------------------------------------------------------

    def import_sessions(self):
        """Pick .session and/or .json files; a same-named .json next to a session supplies its api_id/api_hash."""
        files, _ = QFileDialog.getOpenFileNames(self, tr("Import sessions"), "",
                                                tr("Sessions and session JSON (*.session *.json)"))
        extra: dict[str, dict] = {}  # session stem -> fields from its JSON
        for session in dict.fromkeys(Path(f).with_suffix(".session") for f in files):
            if not session.exists():  # sqlite3.connect would create it
                self.log(tr("✗ {}: no {} next to it", session.with_suffix('.json').name, session.name))
                continue
            try:
                import_session(session, self.store.sessions)
                if session.with_suffix(".json").exists():
                    extra[session.stem] = read_session_json(session.with_suffix(".json"))
                note = tr(" + JSON (api_id/api_hash)") if extra.get(session.stem, {}).get("api_hash") else ""
                self.log(tr("✓ imported {}{}", session.name, note))
            except Exception as e:
                self.log(f"✗ {session.name}: {e}")
        self.reload()
        for account in self.model.accounts:
            for key, value in extra.get(account.session, {}).items():
                setattr(account, key, value)
        if extra:
            self.changed()

    def strings_added(self, added: dict[str, int]):
        """New sessions from pasted strings: name -> user id (0 = unknown until Check)."""
        self.reload()
        for account in self.model.accounts:
            account.user_id = added.get(account.session) or account.user_id
        self.changed()
        self.log(tr("✓ added {} account(s) from session strings; Check loads their names", len(added)))

    def import_tdata(self):
        folder = QFileDialog.getExistingDirectory(self, tr("Select tdata folder"))
        if not folder:
            return
        passcode = ""
        while True:
            try:
                imported = import_tdata(Path(folder), self.store.sessions, passcode)
                break
            except ValueError:
                passcode, ok = QInputDialog.getText(
                    self, tr("Local passcode"), tr("tdata is passcode-protected (or the passcode was wrong):"),
                    QLineEdit.Password)
                if not ok:
                    return
            except Exception as e:
                self.log(tr("✗ tdata {}: {}", folder, e))
                return
        self.log(tr("✓ tdata: imported {} account(s)", len(imported)))
        self.reload()

    def credentials(self, account: Account | None = None) -> tuple[int, str] | None:
        """api_id/api_hash: the account's own (session JSON / number login), else Settings, else any imported
        account's. None after sending the user to Settings when there are none at all."""
        if credentials := self.engine.credentials(account):
            return credentials
        self.show_settings()
        self.statusBar().showMessage(tr("Set api_id and api_hash, or import a session with its JSON"))
        return None

    def check(self, accounts: list[Account], ask: bool = True):
        self.run_per_account(accounts, "checking", telegram.check,
                             lambda account, result: apply_result(account, "check", result), ask)

    def check_spam(self, accounts: list[Account]):
        self.run_per_account(accounts, "spam-checking", telegram.check_spam,
                             lambda account, result: apply_result(account, "check_spam", result))

    def run_per_account(self, accounts: list[Account], verb: str, coro_fn, apply_result, ask: bool = True):
        """coro_fn(session_path, api_id, api_hash, proxy) -> dict.
        apply_result(account, dict | Exception) -> a one-line log string; it mutates `account` as needed.
        ask=False: proxy-less accounts are skipped instead of prompting (see allow_connect)."""
        if self.credentials() is None:
            return
        verb = tr(verb)
        free = [a for a in accounts if not self.busy(a)]
        todo = self.allow_connect(free, ask) if free else []
        if not todo:
            return
        if skipped := len(free) - len(todo):
            self.log(tr("→ skipped {} account(s) without a proxy", skipped))
        self.log(tr("→ {} {} account(s)…", verb, len(todo)))
        pending = self.engine.pending
        for account in todo:
            pending.add(account.session)
            self.run(self.call(account, coro_fn),
                     lambda f, a=account: self.on_account_result(a, f, verb, apply_result))
        self.statusBar().showMessage(tr("{} {} account(s)…", verb.capitalize(), len(pending)))

    def on_account_result(self, account: Account, future: Future, verb: str, apply_result):
        pending = self.engine.pending
        pending.discard(account.session)
        try:
            result = future.result()
        except Exception as e:
            result = e
        outcome = apply_result(account, result)
        failed = isinstance(result, Exception)
        self.engine.work[tr("{} failed", verb) if failed else tr("{} ok", verb)] += 1
        symbol = "✗" if failed else "✓"
        self.log(f"{symbol} [{account.name or account.session}] {outcome}")
        self.model.account_changed(account)
        if pending:
            self.changed_soon()  # coalesce; the final result below flushes with a direct changed()
            self.statusBar().showMessage(tr("{} {} account(s)…", verb.capitalize(), len(pending)))
        else:
            self.changed()
            self.log(tr("✓ {} finished", verb))
            self.statusBar().clearMessage()

    def edit_field(self, field: str):
        accounts = self.targets()
        if not accounts:
            return
        hint = tr(" (socks5|socks4|http://[user:pass@]host:port or host:port[:user:pass], empty = none)") \
            if field == "proxy" else ""
        value, ok = QInputDialog.getText(self, tr("Set {}", tr(field)),
                                         tr("{} for {} account(s){}:", tr(field), len(accounts), hint),
                                         text=getattr(accounts[0], field))
        if not ok:
            return
        value = value.strip()
        if field == "proxy" and value:
            try:
                value = proxies.normalize(value)
            except ValueError as e:
                QMessageBox.warning(self, tr("Invalid proxy"), str(e))
                return
        for account in accounts:
            setattr(account, field, value)
            self.model.account_changed(account)
        self.changed()

    def local_only(self, accounts: list[Account], what: str) -> list[Account]:
        """A server account's session here is a locked backup: exporting, backing up or trashing it would hand out
        or drop a copy that must not connect. Say so and leave those out."""
        if skipped := [a for a in accounts if a.placement == "server"]:
            self.statusBar().showMessage(tr("{} account(s) run on the server: not {} here "
                                            "(Server → Download backup covers them)", len(skipped), what), 5000)
        return [a for a in accounts if a.placement != "server"]

    def export(self):
        accounts = self.local_only(self.targets(), tr("exported"))
        if not accounts:
            self.statusBar().showMessage(tr("Tick or select accounts to export"), 3000)
            return
        folder = QFileDialog.getExistingDirectory(self, tr("Export {} session(s) to", len(accounts)))
        if not folder:
            return
        for account in accounts:
            shutil.copy2(self.store.path(account), folder)
        self.log(tr("✓ exported {} session(s) to {}", len(accounts), folder))

    def copy_strings(self):
        """The chosen accounts' session strings to the clipboard, one per line. They are full logins: never logged."""
        if not self.targets():
            self.choose_first(tr("Tick or select accounts first"))
            return
        accounts = self.local_only(self.targets(), tr("copied"))
        if not accounts:
            return
        names = ", ".join(a.name or a.session for a in accounts[:5]) + (
            tr(" +{} more", len(accounts) - 5) if len(accounts) > 5 else "")
        box = QMessageBox(QMessageBox.Warning, tr("Copy session strings"), names, parent=self)
        box.setTextFormat(Qt.PlainText)
        box.setInformativeText(tr(
            "Whoever has this string is logged in to the account, without a code or a password. Keep it as safe as a "
            "password.\n\nUse it in one place at a time: Telegram may end a session that connects from two."))
        web = box.addButton(tr("Copy for GramJS"), QMessageBox.AcceptRole)
        telethon = box.addButton(tr("Copy for Telethon"), QMessageBox.AcceptRole)
        cancel = box.addButton(QMessageBox.Cancel)
        box.setDefaultButton(cancel)
        box.setEscapeButton(cancel)
        box.exec()
        if box.clickedButton() not in (web, telethon):
            return
        strings = []
        for account in accounts:
            try:
                strings.append(session_string(self.store.path(account), web=box.clickedButton() is web))
            except (ValueError, KeyError, sqlite3.Error) as e:
                self.log(f"✗ [{account.name or account.session}] {e}")
        if strings:
            QGuiApplication.clipboard().setText("\n".join(strings))
            self.log(tr("✓ copied {} session string(s)", len(strings)))

    def trash(self, accounts: list[Account]):
        accounts = [a for a in self.local_only(accounts, tr("trashed")) if not self.busy(a)]
        if not accounts:
            return
        if QMessageBox.question(self, tr("Move to trash"),
                                tr("Move {} session(s) to {}?", len(accounts), self.store.trash)) != QMessageBox.Yes:
            return
        for account in accounts:
            self.store.move_to_trash(account)
        self.log(tr("✓ moved {} session(s) to trash", len(accounts)))
        self.reload()

    def about(self):
        QMessageBox.about(self, tr("About Omnigram"),
                          tr("Omnigram — Telegram account manager.\nImports Telethon/Pyrogram sessions and tdata."))

    def sort_by_status(self, accounts: list[Account]):
        """'Maintenance → Sort by status': files a session's Folder field the way one drag-sorts by hand."""
        if not accounts:
            self.choose_first(tr("Tick or select accounts first"))
            return
        for account in accounts:
            account.folder = account.status
            self.model.account_changed(account)
        self.changed()
        self.log(tr("✓ sorted {} account(s) into folders by status", len(accounts)))

    def set_cooldown(self, accounts: list[Account], parked: bool):
        """Park accounts (status 'cooldown', counted by the card of the same name) or revive them."""
        if not accounts:
            self.choose_first(tr("Tick or select accounts first"))
            return
        for account in accounts:
            account.status = "cooldown" if parked else "unknown"
            self.model.account_changed(account)
        self.changed()
        self.log(tr("✓ parked {} account(s) for cooldown", len(accounts)) if parked
                 else tr("✓ revived {} account(s)", len(accounts)))

    def check_proxies(self, accounts: list[Account]):
        targets = [a for a in accounts if a.proxy]
        if not targets:
            self.statusBar().showMessage(tr("No account here has a proxy set"), 3000)
            return
        self.log(tr("→ testing {} proxy/proxies…", len(targets)))
        for account in targets:
            self.run(proxies.ping(account.proxy), lambda f, a=account: self.on_proxy_result(a, f))

    # ---- AI ---------------------------------------------------------------------------------------------

    def ai_config(self) -> ai.ProviderConfig:
        """The saved Settings → AI values."""
        return self.engine.ai_config()

    def ai_form_config(self) -> ai.ProviderConfig:
        """What Settings → AI shows right now (Load models / Test work before Save)."""
        return ai.ProviderConfig(self.ai_provider.currentData(), self.ai_base_url.text().strip(),
                                 self.ai_key.text().strip(), self.ai_model.currentText().strip() or ai.DEFAULT_MODEL,
                                 self.jev_key.text().strip(), self.jev_model.text().strip() or "jev-latest",
                                 self.jev_via.currentData())

    def ai_store_path(self, account: Account) -> Path:
        return self.engine.ai_store_path(account)

    def load_ai_models(self):
        config = self.ai_form_config()
        self.ai_status.setText(tr("Loading models…"))

        def done(future):
            try:
                models = future.result()
            except Exception as e:
                self.ai_status.setText(tr("✗ Could not load models: {}", e))
                return
            current = self.ai_model.currentText()
            self.ai_model.clear()
            for model_id, name in models:
                self.ai_model.addItem(model_id)
                self.ai_model.setItemData(self.ai_model.count() - 1, name, Qt.ToolTipRole)
            self.ai_model.setCurrentText(current)
            self.ai_status.setText(tr("✓ {} models", len(models)))

        self.run(asyncio.to_thread(ai.list_models, config), done)

    def test_ai(self):
        """One tiny completion and one Jev question, so a wrong key or model shows up here, not mid-chat."""
        config = self.ai_form_config()
        self.ai_status.setText(tr("Testing…"))

        async def check():
            said = await asyncio.to_thread(ai.complete, config, [{"role": "user", "content": "Reply with: OK"}],
                                           "", 5, 0)
            jev = None
            if config.jev_ready:
                answers = await asyncio.to_thread(ai.jev, config, "Hi Anna, how are you?", {
                    "greeting": {"type": "noul", "instructions": "Is this message a greeting?"}})
                jev = answers["greeting"]["noul"]
            return said, jev

        def done(future):
            try:
                said, jev = future.result()
            except Exception as e:
                self.ai_status.setText(f"✗ {e}")
                return
            jev_line = tr(" · ✓ Jev answered (greeting: {:.2f})", jev) if jev is not None else tr(" · Jev: no key")
            self.ai_status.setText(tr("✓ Model answered “{}”{}", said[:20], jev_line))

        self.run(check(), done)

    def migrate_ai_settings(self):
        """The Listener's old AI responder kept an endpoint and a system prompt: they become the custom provider
        and every account's default instructions (the new AI replaces it)."""
        settings = self.settings
        url, legacy = str(settings.get("ai_url")), str(settings.get("ai_system"))
        if not url and not legacy:
            return
        if url and not settings.get("ai_provider"):
            settings.update({"ai_provider": "custom", "ai_base_url": url})
        if legacy:
            def adopt(store: ai.ProfileStore):
                if not store.defaults.get("instructions"):
                    store.defaults["instructions"] = legacy
            for account in self.model.accounts:
                ai.ProfileStore.update(self.ai_store_path(account), adopt)
        settings.remove("ai_url")
        settings.remove("ai_system")
        self.log(tr("✓ moved the Listener's AI settings to Settings → AI and the accounts' AI defaults"))

    def open_autopilot(self, accounts: list[Account] | None = None):
        accounts = accounts or self.targets()
        if not accounts:
            self.choose_first(tr("Tick or select the accounts for the AI autopilot"))
            return
        AutopilotDialog(self, accounts).exec()

    def open_ai_defaults(self):
        accounts = self.targets()
        if len(accounts) != 1:
            self.choose_first(tr("Tick or select exactly one account for this"))
            return
        edit_account_defaults(self, self, accounts[0])

    def start_autopilots(self, accounts: list[Account]):
        """Run the background AI autopilot (telegram.run_autopilot) for each free account. It shares the account's
        connection with an open chat window, so that doesn't count as busy."""
        if self.credentials() is None:
            return
        free = [a for a in accounts if not self.busy(a, own="autopilot")
                and not self.task_running(f"autopilot/{a.session}")]
        todo = self.allow_connect(free) if free else []
        if not todo:
            self.statusBar().showMessage(tr("Those accounts are busy (a job or a check) or already on autopilot"), 4000)
            return
        for account in todo:
            self.start_task(f"autopilot/{account.session}",
                            self.call(account, telegram.run_autopilot, self.ai_store_path(account), AIConfig(),
                                      self.engine.zone(account), self.emitter(account, "✨"), Managed(),
                                      account.name),
                            tr("AI autopilot [{}]", account.name or account.session), quiet=len(todo) > 1)
        if len(todo) > 1:
            self.log(tr("→ AI autopilot started on {} account(s)", len(todo)))

    def chat_client(self, account: Account, on_event):
        """The chat window's connection: a handle on the account's shared Link (telegram.ChatHandle). With AI set
        up, Auto chats are answered on it while the window is open. A server account's window works through the
        server, which holds the connection (remote.RemoteChatClient)."""
        if account.placement == "server":
            return self.remote.chat_client(account, on_event)
        config = self.ai_config()
        responder = None
        if config.ready:
            responder = (self.ai_store_path(account), config, self.engine.zone(account),
                         self.engine.emitter(account, "✨"), self.engine.managed_ids, account.name)
        return telegram.ChatHandle(self.store.path(account), *self.credentials(account), account.proxy, on_event,
                                   responder)

    def group_auto_refusal(self, account: Account, c) -> str:
        """Why `account` may not switch Auto on in chat `c` ('' = it may): Engine.group_auto_refusal."""
        return self.engine.group_auto_refusal(account.session, c.id, c.admin)

    def open_chats(self, account: Account | None = None):
        """The account's Telegram-style chat window (right-click → Open chats…, double-click, or sidebar → Chats).
        One per account: asking again brings the open one to the front. A running autopilot keeps running: the
        window shares its connection."""
        chosen = [account] if account else self.targets()
        if len(chosen) == 1 and (open_window := self.chat_windows.get(chosen[0].session)):
            open_window.showNormal()
            open_window.raise_()
            open_window.activateWindow()
            return
        if target := self.one_target(own="chat", account=account):
            chat_window = self.chat_windows[target.session] = ChatWindow(self, target)
            chat_window.show()

    def hand_over_to_autopilot(self, account: Account):
        """A chat window with Auto chats is closing: the background autopilot takes over its connection."""
        self.start_autopilots([account])

    def closeEvent(self, event):
        for chat_window in list(self.chat_windows.values()):  # separate windows would keep the app running
            chat_window.app_closing = True
            chat_window.close()
        super().closeEvent(event)

    # ---- the server (remote.py; the page is server_page.py) ------------------------------------------

    def show_server(self):
        self.server_page_widget.refresh()
        self.stack.setCurrentIndex(self.server_page)

    def on_remote_event(self, kind: str, payload: dict):
        """The server's events, on the GUI thread."""
        if kind == "log":
            self.log(payload["line"])
        elif kind == "server_state":
            self._work_soon.start()
            self.server_page_widget.refresh()
            state = {"online": tr("Server connected"), "offline": tr("Server offline — {}", payload['error']),
                     "off": tr("Server disconnected")}.get(payload["state"])
            if state:
                self.statusBar().showMessage(state, 6000)
            if payload["state"] in ("offline", "off"):
                self.runs_page_widget.on_connection()
                self.model.dataChanged.emit(self.model.index(0, 0), self.model.index(len(self.model.accounts), len(COLUMNS) - 1))
        elif kind == "snapshot":
            for incoming in payload["accounts"]:
                self.take_server_fields(incoming)
            if any(s not in {a.session for a in self.model.accounts} for s in self.remote.accounts):
                self.reload()
            self.server_page_widget.refresh()
            self.runs_page_widget.on_connection()
            self._work_soon.start()
        elif kind == "job_started":
            self.server_page_widget.refresh()
            self.runs_page_widget.on_job(payload["key"])
            self._work_soon.start()
        elif kind == "job_ended":
            self.on_task_ended(payload)
            self.server_page_widget.refresh()
            self.runs_page_widget.on_job(payload["key"])
        elif kind == "run_event":
            self.runs_page_widget.on_event(payload)
            self.on_run_progress(payload)
        elif kind == "account":
            self.take_server_fields(payload["account"])
        elif kind == "ai" and (open_window := self.chat_windows.get(payload["session"])):
            open_window.refresh_badges()
            open_window.show_ai_state()

    def take_server_fields(self, incoming: Account):
        """The server's copy of an account changed (a check, a login status): the row here follows it."""
        for account in self.model.accounts:
            if account.session == incoming.session and account.placement == "server":
                for name in META_FIELDS:
                    setattr(account, name, getattr(incoming, name))
                self.model.account_changed(account)
                self.changed_soon()

    def server_ready(self) -> bool:
        page = self.server_page_widget
        if self.remote.state != "online":
            QMessageBox.information(self, tr("Server"), tr("Connect to your server first (Server in the sidebar)."))
            return False
        if page.outdated():
            QMessageBox.information(self, tr("Server"), tr("The server runs another version of Omnigram. Update it first "
                                                       "(Server → Install / update)."))
            return False
        return True

    def disclose_server(self) -> bool:
        """Before the first account leaves this computer: what that means, and an explicit OK."""
        if self.settings.get("server_disclosed"):
            return True
        box = QMessageBox(QMessageBox.Warning, tr("Moving accounts to a server"),
                          tr("The server will hold these accounts' full credentials (their session files), your AI key "
                             "and the status bot's token. Anyone with access to that server — you, its administrators, "
                             "your hosting provider — has access to these accounts."), parent=self)
        box.setInformativeText(tr("Only move accounts to a server you control. The session stays here as a locked "
                                  "backup; it isn't used while the account runs on the server."))
        understood = QCheckBox(tr("I understand the server gets full access to these accounts"), box)
        box.setCheckBox(understood)
        move = box.addButton(tr("Move to server"), QMessageBox.AcceptRole)
        move.setEnabled(False)
        understood.toggled.connect(move.setEnabled)
        cancel = box.addButton(QMessageBox.Cancel)
        box.setDefaultButton(cancel)
        box.setEscapeButton(cancel)
        box.exec()
        if box.clickedButton() is not move:
            return False
        self.settings.set("server_disclosed", True)
        return True

    def move_to_server(self, accounts: list[Account]):
        """Stop everything the account runs here, send the server its files, let the server prove it can open the
        session, then switch it over. Its running jobs continue there."""
        accounts = [a for a in accounts if a.placement == "local"]
        if not accounts or not self.server_ready():
            return
        if direct := [a for a in accounts if not a.proxy]:
            QMessageBox.warning(self, tr("Move to server"), no_proxy_text(direct, len(accounts)) +
                                tr(" Accounts on a server need a proxy — without one Telegram would see the server's IP."))
            return
        if self.credentials() is None or not self.disclose_server():
            return
        for account in accounts:
            if account.session in self.chat_windows:
                self.chat_windows[account.session].close()
            self.run(self._move_in(account), lambda f, a=account: self.moved(a, f, "server"))
        self.log(tr("→ moving {} account(s) to the server…", len(accounts)))

    async def _move_in(self, account: Account):
        await self.engine.release(account.session)  # jobs stop, their saved Calls stay: they travel along
        files = self.engine.account_files(account.session)
        creds = self.engine.credentials(account)
        outgoing = Account(**{**vars(account), "api_id": creds[0], "api_hash": creds[1]})
        try:
            await self.remote.move_in(outgoing, files)
        except Exception:
            self.engine.resume()  # still here: its jobs go on here
            raise
        # The server runs its jobs now; the session and AI profile stay as the backup. Not the broadcasts: a copy left
        # here, continued later, would message people the server already did.
        for rel in files:
            if rel.startswith(("jobs/", "runs/")):
                (self.engine.root / rel).unlink(missing_ok=True)

    def moved(self, account: Account, future: Future, where: str):
        try:
            future.result()
        except Exception as e:
            self.log(tr("✗ [{}] not moved: {}", account.name or account.session, e))
            return
        account.placement = where
        self.model.account_changed(account)
        self.changed()
        self.server_page_widget.refresh()
        self.runs_page_widget.on_job("broadcast/")  # its runs went along
        self.log(tr("✓ [{}] now runs on ", account.name or account.session)
                 + (tr("the server") if where == "server" else tr("this computer")))

    def move_back(self, accounts: list[Account]):
        """The server stops the account and hands back its current files (Telegram may have updated the session
        there, so they supersede the backup); its jobs continue here. With the server gone, `force` it back."""
        accounts = [a for a in accounts if a.placement == "server"]
        if not accounts:
            return
        if self.remote.state != "online":
            box = QMessageBox(QMessageBox.Warning, tr("Move back"),
                              tr("The server isn't connected. Force these accounts back to this computer anyway, using "
                                 "the backup session kept here?"), parent=self)
            box.setInformativeText(tr("Only if the server is gone for good: if it still runs them, Telegram may end the "
                                      "session when both connect."))
            force = box.addButton(tr("Force back"), QMessageBox.DestructiveRole)
            cancel = box.addButton(QMessageBox.Cancel)
            box.setDefaultButton(cancel)
            box.exec()
            if box.clickedButton() is force:
                for account in accounts:
                    if not self.store.path(account).exists():
                        self.log(tr("✗ [{}] has no backup session here", account.name or account.session))
                        continue
                    account.placement = "local"
                    self.model.account_changed(account)
                    self.log(tr("◉ [{}] forced back to this computer", account.name or account.session))
                self.changed()
                self.engine.resume()
            return
        for account in accounts:
            if account.session in self.chat_windows:
                self.chat_windows[account.session].close()
            self.run(self._move_back(account), lambda f, a=account: self.moved_back(a, f))

    async def _move_back(self, account: Account):
        _server_copy, files = await self.remote.release(account.session)
        self.engine.receive_files(account.session, files)
        await self.remote.remove(account.session)

    def moved_back(self, account: Account, future: Future):
        self.moved(account, future, "local")
        if future.exception() is None:
            self.reload()
            self.engine.resume()

    def show_proxies(self):
        """The Proxies page. Ticks carry over from the Accounts page (same model); the pool is re-read."""
        self.proxy_page.reload()
        self.stack.setCurrentIndex(self.proxies_page)

    def on_proxy_result(self, account: Account, future: Future):
        try:
            ms = future.result()
            self.engine.work[tr("proxy test ok")] += 1
            self.log(tr("✓ [{}] proxy {} reachable, {} ms", account.name or account.session,
                        self.proxy_name(account.proxy), ms))
        except Exception as e:
            self.engine.work[tr("proxy test failed")] += 1
            self.log(tr("✗ [{}] proxy {}: {}", account.name or account.session,
                        self.proxy_name(account.proxy), e))
        self.refresh_work()

    def backup_export(self):
        accounts = self.local_only(self.targets(), tr("backed up"))
        if not accounts:
            self.statusBar().showMessage(tr("Tick or select accounts to back up"), 3000)
            return
        default = f"omnigram-backup-{datetime.now():%Y%m%d-%H%M}.zip"
        path, _ = QFileDialog.getSaveFileName(self, tr("Export backup"), default, tr("Zip archive (*.zip)"))
        if not path:
            return
        export_backup(self.store, accounts, Path(path))
        self.log(tr("✓ backed up {} account(s) to {}", len(accounts), path))

    def backup_restore(self):
        path, _ = QFileDialog.getOpenFileName(self, tr("Restore backup"), "", tr("Zip archive (*.zip)"))
        if not path:
            return
        try:
            imported, skipped = import_backup(self.store, Path(path))
        except Exception as e:
            QMessageBox.warning(self, tr("Restore failed"), str(e))
            return
        self.log(tr("✓ restored {} account(s)", len(imported))
                 + (tr(", skipped {} already present", len(skipped)) if skipped else ""))
        self.reload()
