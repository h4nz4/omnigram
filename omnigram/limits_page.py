"""The Limits page: which pace profile every account follows (limits.py), and the check before a broadcast."""
from __future__ import annotations

from dataclasses import astuple

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QFrame,
    QGridLayout,
    QLabel,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from omnigram import icons, limits, telegram, theme
from omnigram.i18n import tr
from omnigram.limits import Limit

# Shown through tr(): (profile, name, who it is for)
PROFILES = (
    ("slowest", "Slowest", "For new accounts and accounts Telegram limited recently."),
    ("careful", "Careful", "For most accounts."),
    ("faster", "Faster", "For accounts in normal daily use for a month or more."),
    ("fastest", "Fastest", "The most likely to get an account limited. Only for accounts used for months."),
    ("custom", "Custom", "Your own limits, set below."),
)
KINDS = {"send": "Messages", "invite": "Invites", "read": "Reading members"}
TIPS = (
    "Telegram publishes no safe numbers. No pace guarantees that an account won't be limited.",
    "Who you write to matters more than how fast: people who don't know the account report it.",
    "Broadcasts and funnels share one allowance. Your own messages in chats and AI replies don't count.",
    "After a block an account rests for 24 hours, then follows the slowest limits for a week.",
)


def card() -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame()
    box = QVBoxLayout(frame)
    box.setContentsMargins(0, 0, 0, 12)
    box.setSpacing(6)
    return frame, box


def describe(limit: Limit) -> str:
    # a no-break space: "2,000" reads as a decimal in Russian
    return tr("{} an hour, {} a day", *(f"{n:,}".replace(",", "\u00a0") for n in (limit.hour, limit.day)))


class LimitsPage(QScrollArea):
    def __init__(self, window):
        super().__init__(widgetResizable=True, frameShape=QFrame.NoFrame, objectName="page")
        self.window = window
        body = QWidget(objectName="page")
        body.setMaximumWidth(820)
        page = QVBoxLayout(body)
        page.setContentsMargins(24, 20, 24, 16)
        page.setSpacing(16)
        page.addWidget(QLabel(tr("Limits"), objectName="pageTitle"))

        frame, box = card()
        self.check = QCheckBox(tr("Check accounts before each broadcast"))
        self.check.setChecked(bool(window.settings.get("check_before_broadcast", True)))
        self.check.toggled.connect(self.on_check)
        box.addWidget(self.check)
        box.addWidget(QLabel(tr("Asks @SpamBot about the account, at most once a day. A broadcast doesn't start from an "
                                "account Telegram has limited."), objectName="muted", wordWrap=True))
        page.addWidget(frame)

        frame, box = card()
        box.addWidget(theme.heading(tr("Pace")))
        box.addWidget(theme.muted(tr("One pace for all accounts. Each account has its own allowance.")))
        self.buttons, self.numbers = QButtonGroup(self), {}
        self.radios: dict[str, QRadioButton] = {}
        for name, title, who in PROFILES:
            self.radios[name] = radio = QRadioButton(tr(title))
            self.buttons.addButton(radio)
            radio.clicked.connect(lambda _, n=name: self.pick(n))
            self.numbers[name] = QLabel(objectName="muted", wordWrap=True)
            box.addSpacing(4)
            box.addWidget(radio)
            box.addWidget(QLabel(tr(who), objectName="muted", wordWrap=True, indent=24))
            self.numbers[name].setIndent(24)
            box.addWidget(self.numbers[name])
        page.addWidget(frame)

        frame, box = card()
        box.addWidget(theme.heading(tr("Limits in use")))
        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        for column, title in enumerate((tr("Pause, s"), tr("Per hour"), tr("Per day")), 1):
            grid.addWidget(QLabel(title, objectName="muted"), 0, column)
        self.fields: dict[str, tuple[QSpinBox, QSpinBox, QSpinBox]] = {}
        for row, (kind, title) in enumerate(KINDS.items(), 1):
            grid.addWidget(QLabel(tr(title)), row, 0)
            low = 0 if kind == "read" else limits.MIN_PAUSE
            self.fields[kind] = (QSpinBox(minimum=low, maximum=86_400), QSpinBox(minimum=1, maximum=1_000_000),
                                 QSpinBox(minimum=1, maximum=1_000_000))
            for column, field in enumerate(self.fields[kind], 1):
                field.valueChanged.connect(self.refresh_save)
                grid.addWidget(field, row, column)
        grid.setColumnStretch(4, 1)
        box.addLayout(grid)
        self.note = QLabel(tr("The pause varies by half either way."), objectName="muted", wordWrap=True)
        box.addWidget(self.note)
        self.save = QPushButton(icons.get("save"), tr("Save as my own limits"))
        self.save.clicked.connect(self.on_save)
        box.addWidget(self.save, alignment=Qt.AlignLeft)
        page.addWidget(frame)

        frame, box = card()
        for tip in TIPS:
            box.addWidget(QLabel("• " + tr(tip), wordWrap=True))
        page.addWidget(frame)
        page.addStretch()
        self.setWidget(body)
        self.show_active()

    def show_active(self):
        """Fill the page from the settings."""
        name, active = limits.active(self.window.settings)
        self.radios[name].setChecked(True)
        for kind, fields in self.fields.items():
            for field, value in zip(fields, astuple(active[kind])):
                field.setValue(value)
        for profile, label in self.numbers.items():
            values = limits.PROFILES.get(profile) or (active if name == "custom" else None)
            label.setText(" · ".join(f"{tr(KINDS[kind])}: {describe(values[kind])}" for kind in KINDS) if values else "")
            label.setVisible(bool(values))
        self.refresh_save()

    def entered(self) -> dict[str, Limit]:
        return {kind: Limit(*(field.value() for field in fields)) for kind, fields in self.fields.items()}

    def refresh_save(self):
        self.save.setEnabled(self.entered() != limits.active(self.window.settings)[1])

    def pick(self, name: str):
        """Custom with nothing saved yet starts from the limits in use."""
        settings = self.window.settings
        limits.save(settings, name, self.entered() if name == "custom" and "custom" not in settings.get("limits", {})
                    else None)
        self.window.settings_saved()
        self.show_active()

    def on_save(self):
        entered = self.entered()
        if problem := limits.problem(entered):
            self.window.statusBar().showMessage(problem, 8000)
            self.note.setText(problem)
            return
        self.note.setText(tr("The pause varies by half either way."))
        limits.save(self.window.settings, "custom", entered)
        self.window.settings_saved()
        self.show_active()
        self.window.statusBar().showMessage(tr("Limits saved"), 3000)

    def on_check(self, on: bool):
        self.window.settings.set("check_before_broadcast", on)
        self.window.settings_saved()


def load_pace(window, account, show):
    """show(limits.Pace) with what `account` has used, read where it runs; nothing when that can't be read."""
    def loaded(future):
        try:
            show(limits.Pace(window.settings, limits.Ledger(data=future.result())))
        except Exception as e:
            window.log(f"✗ [{account.name or account.session}] {type(e).__name__}: {e}")

    window.run(window.call(account, telegram.allowance), loaded)
