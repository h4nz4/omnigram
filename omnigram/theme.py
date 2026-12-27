"""How the app looks: colours, the bundled font, the state symbols and the stylesheet. Every colour lives here.

The look is a printed star chart: indigo ground, ivory text, and a state is a symbol with its own shape (`mark`), so it
never depends on colour alone. Cyan is the one main action of a screen; gold is only for what needs the user.
"""
from __future__ import annotations

import sys
from functools import cache
from pathlib import Path

from PySide6.QtCore import QByteArray, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QApplication,
    QBoxLayout,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QWidget,
)

BG = "#141a45"  # the ground
RAIL = "#1c2357"  # sidebar and status bar
PANEL = "#1a2150"  # side panel, dialogs' tables, menus
FIELD = "#0f1438"  # what you type into, and logs
LINE = "#2e377a"  # rules between things
EDGE = "#5f6bb8"  # the outline of a control
TRACK = "#46519f"  # scrollbars, and the empty part of a line that fills up
HOVER = "#212966"
SELECTED = "#2b3580"
TEXT = "#eef0ff"
MUTED = "#a9b1e3"
OFF = "#737dbd"  # disabled
ACCENT = "#56c7f2"
ACCENT_HOVER = "#7ad5f7"
ON_ACCENT = "#0d1236"
NEEDS_YOU = "#f4cf7a"
GOOD = "#8fe3c0"
BAD = "#ff9a9a"
PARKED = "#c0a8ff"

FAMILY = "Golos Text"
UI = Path(__file__).with_name("icons") / "ui"

_DISC = '<circle cx="8" cy="8" r="4.5" fill="C"/>'
_RING = '<circle cx="8" cy="8" r="4" fill="none" stroke="C" stroke-width="1.6"/>'
_RINGED = '<circle cx="8" cy="8" r="6" fill="none" stroke="C" stroke-width="1.4"/><circle cx="8" cy="8" r="2.6" fill="C"/>'
_STAR = '<path d="M8 .8 9.7 6.3 15.2 8 9.7 9.7 8 15.2 6.3 9.7 .8 8 6.3 6.3Z" fill="C"/>'
_CROSS = '<path d="M3.5 3.5l9 9M12.5 3.5l-9 9" stroke="C" stroke-width="1.8" stroke-linecap="round"/>'
_BARRED = '<circle cx="8" cy="8" r="5" fill="none" stroke="C" stroke-width="1.5"/><path d="M5.5 8h5" stroke="C" stroke-width="1.8"/>'
_DIAMOND = '<path d="M8 2.6 13.4 8 8 13.4 2.6 8Z" fill="none" stroke="C" stroke-width="1.5" stroke-linejoin="round"/>'
_HALF = '<circle cx="8" cy="8" r="4.5" fill="none" stroke="C" stroke-width="1.4"/><path d="M8 3.5a4.5 4.5 0 0 1 0 9Z" fill="C"/>'
MARKS = {  # state of an account, a broadcast or one of its recipients -> (symbol, colour)
    "active": (_DISC, GOOD), "finished": (_DISC, GOOD), "sent": (_DISC, GOOD), "clean": (_DISC, GOOD),
    "online": (_DISC, GOOD),
    "unknown": (_RING, MUTED), "waiting": (_RING, MUTED), "skipped": (_RING, MUTED), "off": (_RING, MUTED),
    "running": (_HALF, ACCENT), "sending": (_HALF, ACCENT), "connecting": (_HALF, ACCENT),
    "cooldown": (_RINGED, PARKED), "stopped": (_RINGED, PARKED),
    "error": (_STAR, NEEDS_YOU), "limited": (_BARRED, NEEDS_YOU), "blocked": (_BARRED, NEEDS_YOU),
    "unclear": (_STAR, NEEDS_YOU), "offline": (_STAR, NEEDS_YOU), "direct": (_DIAMOND, NEEDS_YOU),
    "dead": (_CROSS, BAD), "failed": (_CROSS, BAD),
}


@cache
def mark(state: str) -> QIcon:
    """The symbol of a state, at 16 px, sharp up to 3x display scaling. The same when its row is selected."""
    shape, color = MARKS[state]
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16">{shape.replace("C", color)}</svg>'
    renderer, icon = QSvgRenderer(QByteArray(svg.encode())), QIcon()
    for size in (16, 24, 32, 48):
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        renderer.render(painter)
        painter.end()
        for mode in (QIcon.Normal, QIcon.Selected, QIcon.Disabled):
            icon.addPixmap(pixmap, mode)
    return icon


LOG_MARKS = {"✓": "finished", "✗": "failed", "→": "running", "⚑": "error",
             "◉": None}  # a log line's first sign; the last one only says that a job wrote it


class Scroll(QScrollArea):
    """Scrolls only when the screen is too low: it asks for the height its content needs."""

    def __init__(self, body: QWidget):
        super().__init__(widgetResizable=True, frameShape=QFrame.NoFrame, objectName="page",
                         horizontalScrollBarPolicy=Qt.ScrollBarAlwaysOff)
        body.setObjectName("page")
        self.setWidget(body)

    def sizeHint(self) -> QSize:
        body = self.widget()
        width = max(body.sizeHint().width(), self.width())
        return QSize(body.sizeHint().width() + self.verticalScrollBar().sizeHint().width(), body.layout().totalHeightForWidth(width) + 2)

    def minimumSizeHint(self) -> QSize:
        return QSize(self.widget().minimumSizeHint().width() + self.verticalScrollBar().sizeHint().width(), 160)


def font(size: int = 14, strong: bool = False) -> QFont:
    f = QFont(FAMILY)
    f.setPixelSize(size)
    f.setWeight(QFont.DemiBold if strong else QFont.Normal)
    f.setFeature(QFont.Tag("tnum"), 1)  # digits of one width: columns of numbers line up
    return f


def heading(text: str, name: str = "sectionTitle") -> QLabel:
    return QLabel(text, objectName=name)


def muted(text: str = "", wrap: bool = True) -> QLabel:
    return QLabel(text, objectName="muted", wordWrap=wrap)


def tint_title_bar(widget: QWidget):
    """Windows 11 draws the title bar in our colour; older Windows ignores the request."""
    if sys.platform != "win32" or QApplication.platformName() != "windows":
        return
    import ctypes
    color = QColor(RAIL)
    value = ctypes.c_int(color.red() | color.green() << 8 | color.blue() << 16)
    ctypes.windll.dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(int(widget.winId())), 35, ctypes.byref(value), 4)


class Dialog(QDialog):
    """The app's dialogs: room around the content, and a main button that isn't stretched over the whole width."""

    def showEvent(self, event):
        layout = self.layout()
        if layout is not None and not self.property("laid_out"):
            self.setProperty("laid_out", True)
            layout.setContentsMargins(24, 20, 24, 20)
            layout.setSpacing(14)
            for i in range(layout.count()):
                item = layout.itemAt(i)
                if isinstance(item.widget(), QPushButton):
                    layout.setAlignment(item.widget(), Qt.AlignRight)
                    item.widget().setMinimumWidth(120)
            for form in self.findChildren(QFormLayout):
                form.setHorizontalSpacing(16)
                form.setVerticalSpacing(10)
            for row in self.findChildren(QBoxLayout):
                if row.spacing() < 1 and row is not layout:
                    row.setSpacing(8)
            for i in range(layout.count()):  # Start, Stop: at the right end, like a single main button
                row = layout.itemAt(i).layout()
                if isinstance(row, QHBoxLayout) and any(
                        (w := row.itemAt(j).widget()) and w.objectName() == "primary" for j in range(row.count())):
                    if row.itemAt(row.count() - 1).spacerItem():
                        row.takeAt(row.count() - 1)
                    if not any(row.itemAt(j).spacerItem() for j in range(row.count())):
                        row.insertStretch(0)
            for label in self.findChildren(QLabel, "muted"):  # one long line would set the dialog's width
                label.setWordWrap(True)
            for buttons in self.findChildren(QDialogButtonBox):
                if save := buttons.button(QDialogButtonBox.Save):
                    save.setObjectName("primary")
                    changed(save, "main", True)
            for area in self.findChildren(Scroll):  # its content has just changed size, which it isn't told
                area.widget().layout().activate()
                area.updateGeometry()
            layout.activate()
            size = self.size() if self.testAttribute(Qt.WA_Resized) else self.sizeHint()
            size = size.expandedTo(self.minimumSizeHint()).expandedTo(self.minimumSize())
            room = self.screen().availableSize()
            self.resize(size.width(), min(max(size.height(), layout.totalHeightForWidth(size.width())),
                                          room.height() - 60))
            tint_title_bar(self)
        super().showEvent(event)


def changed(widget: QWidget, name: str, value) -> None:
    """Set a property the stylesheet looks at, and restyle the widget."""
    if widget.property(name) != value:
        widget.setProperty(name, value)
        widget.style().unpolish(widget)
        widget.style().polish(widget)


def style() -> str:
    ui = UI.as_posix()
    return f"""
QMainWindow, QDialog, QMessageBox, #page, #page > QWidget#qt_scrollarea_viewport {{ background: {BG}; }}
QWidget {{ selection-background-color: {ACCENT}; selection-color: {ON_ACCENT}; }}
QLabel {{ background: transparent; }}
#appTitle {{ font-size: 20px; font-weight: 600; }}
#pageTitle {{ font-size: 26px; font-weight: 600; }}
#panelTitle {{ font-size: 20px; font-weight: 600; }}
#sectionTitle {{ font-size: 16px; font-weight: 600; }}
#strong {{ font-weight: 600; }}
#muted {{ color: {MUTED}; font-size: 13px; }}
#needsYou {{ color: {NEEDS_YOU}; }}

#sidebar {{ background: {RAIL}; border: none; border-right: 1px solid {LINE}; }}
#sidebar QScrollArea, #sidebar QScrollArea > QWidget > QWidget {{ background: transparent; }}
#rail {{ background: {RAIL}; }}
#rail QListView {{ background: transparent; }}
#panel {{ background: {PANEL}; border: none; border-left: 1px solid {LINE}; }}
#panel QScrollArea, #panel QScrollArea > QWidget > QWidget {{ background: transparent; }}
#rule {{ background: {LINE}; max-height: 1px; min-height: 1px; border: none; }}

QPushButton, QToolButton {{ background: transparent; border: 1px solid {EDGE}; border-radius: 6px; padding: 7px 14px;
    min-height: 20px; color: {TEXT}; }}
QPushButton:hover, QToolButton:hover {{ background: {HOVER}; }}
QPushButton:pressed, QToolButton:pressed {{ background: {SELECTED}; }}
QPushButton:focus, QToolButton:focus {{ border-color: {ACCENT}; }}
QPushButton:disabled, QToolButton:disabled {{ color: {OFF}; border-color: {LINE}; }}
QPushButton#primary {{ background: {ACCENT}; border-color: {ACCENT}; color: {ON_ACCENT}; font-weight: 600; }}
QPushButton#primary:hover {{ background: {ACCENT_HOVER}; border-color: {ACCENT_HOVER}; }}
QPushButton#primary:focus {{ border-color: {TEXT}; }}
QPushButton#primary:disabled {{ background: {HOVER}; border-color: {HOVER}; color: {OFF}; }}
QPushButton#danger {{ color: {BAD}; }}
QPushButton#danger:disabled {{ color: {OFF}; }}
QPushButton::menu-indicator {{ image: url("{ui}/down.svg"); subcontrol-origin: padding; subcontrol-position: right center;
    right: 8px; width: 16px; height: 16px; }}
QPushButton#menu {{ padding-right: 28px; }}
QPushButton#nav, QPushButton#key, QPushButton#tool, QPushButton#row {{ border: 1px solid transparent; text-align: left; }}
QPushButton#nav {{ color: {MUTED}; padding: 7px 10px; }}
QPushButton#nav:hover {{ color: {TEXT}; }}
QPushButton#nav:checked {{ background: {SELECTED}; color: {TEXT}; font-weight: 600; }}
QPushButton#nav:focus, QPushButton#key:focus, QPushButton#tool:focus, QPushButton#row:focus {{ border-color: {ACCENT}; }}
#navCount {{ color: {MUTED}; font-size: 12px; }}
#navHeading {{ color: {MUTED}; font-size: 12px; padding: 0 11px; }}
QPushButton#key {{ color: {MUTED}; padding: 5px 10px; }}
QPushButton#key:hover, QPushButton#tool:hover, QPushButton#row:hover {{ color: {TEXT}; background: {HOVER}; }}
QPushButton#key:checked {{ background: {SELECTED}; color: {TEXT}; }}
QPushButton#tool, QPushButton#row {{ padding: 6px 8px; }}
QLineEdit QToolButton {{ background: transparent; border: none; padding: 0; min-height: 0; }}
QPushButton {{ icon-size: 20px; }}
QPushButton#key, QPushButton#row, QPushButton#nav {{ icon-size: 16px; }}
#panel QPushButton {{ text-align: left; }}
#panel QPushButton#primary {{ text-align: center; }}
QToolButton#pin {{ border-color: transparent; padding: 5px; min-height: 18px; }}
QToolButton#pin:focus {{ border-color: {ACCENT}; }}

QLineEdit, QComboBox, QAbstractSpinBox, QPlainTextEdit, QTextEdit {{ background: {FIELD}; border: 1px solid {EDGE};
    border-radius: 6px; color: {TEXT}; placeholder-text-color: {MUTED}; }}
QLineEdit, QComboBox, QAbstractSpinBox {{ padding: 6px 10px; min-height: 20px; }}
QPlainTextEdit, QTextEdit {{ padding: 5px 6px; }}
QLineEdit:focus, QComboBox:focus, QAbstractSpinBox:focus, QPlainTextEdit:focus, QTextEdit:focus {{ border-color: {ACCENT}; }}
QLineEdit:disabled, QComboBox:disabled, QAbstractSpinBox:disabled, QPlainTextEdit:disabled {{ color: {OFF};
    border-color: {LINE}; background: {BG}; }}
QComboBox {{ padding-right: 28px; combobox-popup: 0; }}
QComboBox QLineEdit {{ border: none; padding: 0; background: transparent; }}
QComboBox::drop-down, QDateTimeEdit::drop-down {{ subcontrol-origin: padding; subcontrol-position: right center; width: 26px;
    border: none; }}
QComboBox::down-arrow, QDateTimeEdit::down-arrow {{ image: url("{ui}/down.svg"); width: 16px; height: 16px; }}
QComboBox::down-arrow:disabled {{ image: url("{ui}/down-off.svg"); }}
QComboBox QAbstractItemView {{ background: {PANEL}; border: 1px solid {EDGE}; padding: 4px; outline: 0;
    selection-background-color: {SELECTED}; selection-color: {TEXT}; }}
QComboBox QAbstractItemView::item {{ min-height: 28px; padding: 0 6px; }}
QSpinBox, QTimeEdit {{ padding-right: 24px; }}
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {{ subcontrol-origin: border; width: 22px; border: none;
    background: transparent; }}
QAbstractSpinBox::up-button {{ subcontrol-position: top right; margin-top: 2px; }}
QAbstractSpinBox::down-button {{ subcontrol-position: bottom right; margin-bottom: 2px; }}
QAbstractSpinBox::up-button:hover, QAbstractSpinBox::down-button:hover {{ background: {HOVER}; }}
QAbstractSpinBox::up-arrow {{ image: url("{ui}/up.svg"); width: 14px; height: 14px; }}
QAbstractSpinBox::down-arrow {{ image: url("{ui}/down.svg"); width: 14px; height: 14px; }}
QAbstractSpinBox::up-arrow:disabled, QAbstractSpinBox::up-arrow:off {{ image: url("{ui}/up-off.svg"); }}
QAbstractSpinBox::down-arrow:disabled, QAbstractSpinBox::down-arrow:off {{ image: url("{ui}/down-off.svg"); }}

QCheckBox, QRadioButton {{ spacing: 9px; background: transparent; }}
QCheckBox:disabled, QRadioButton:disabled {{ color: {OFF}; }}
QCheckBox::indicator, QAbstractItemView::indicator {{ width: 14px; height: 14px; border: 1px solid {EDGE};
    border-radius: 4px; background: {FIELD}; }}
QCheckBox::indicator:hover, QAbstractItemView::indicator:hover, QCheckBox::indicator:focus {{ border-color: {ACCENT}; }}
QCheckBox::indicator:checked, QAbstractItemView::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT};
    image: url("{ui}/check.svg"); }}
QCheckBox::indicator:checked:focus, QCheckBox::indicator:indeterminate:focus {{ border-color: {TEXT}; }}
QCheckBox::indicator:indeterminate {{ background: {ACCENT}; border-color: {ACCENT}; image: url("{ui}/dash.svg"); }}
QCheckBox::indicator:disabled {{ border-color: {LINE}; background: {BG}; }}
QCheckBox::indicator:checked:disabled {{ background: {OFF}; }}
QRadioButton::indicator {{ width: 14px; height: 14px; border: 1px solid {EDGE}; border-radius: 8px; background: {FIELD}; }}
QRadioButton::indicator:hover, QRadioButton::indicator:focus {{ border-color: {ACCENT}; }}
QRadioButton::indicator:checked {{ border: 5px solid {ACCENT}; width: 6px; height: 6px; background: {ON_ACCENT}; }}
QRadioButton:focus {{ text-decoration: underline; }}
QRadioButton::indicator:checked:focus {{ border-color: {TEXT}; }}

QAbstractItemView {{ outline: 0; }}
QListView, QListWidget, QTableView, QTreeView {{ background: {BG}; border: none; color: {TEXT};
    selection-background-color: {SELECTED}; selection-color: {TEXT}; }}
QDialog QListWidget, QDialog QTableView {{ background: {FIELD}; border: 1px solid {LINE}; border-radius: 6px; }}
QListWidget::item {{ padding: 6px 8px; border-radius: 4px; }}
QListWidget::item:hover {{ background: {HOVER}; }}
QListWidget::item:selected {{ background: {SELECTED}; color: {TEXT}; }}
QTableView::item {{ border: none; border-bottom: 1px solid {LINE}; padding: 0 8px; }}
QTableView::item:selected {{ background: {SELECTED}; color: {TEXT}; }}
QHeaderView {{ background: transparent; border: none; }}
QHeaderView::section {{ background: transparent; color: {MUTED}; border: none; border-bottom: 1px solid {LINE};
    padding: 7px 8px 7px 11px; font-size: 12px; font-weight: 400; }}
QHeaderView::section:hover {{ color: {TEXT}; }}
QHeaderView::up-arrow {{ image: url("{ui}/up.svg"); width: 14px; height: 14px; }}
QHeaderView::down-arrow {{ image: url("{ui}/down.svg"); width: 14px; height: 14px; }}
QTableCornerButton::section {{ background: transparent; border: none; }}

QTabWidget::pane {{ border: none; border-top: 1px solid {LINE}; padding-top: 10px; }}
QTabBar::tab {{ background: transparent; color: {MUTED}; padding: 8px 14px; border: none;
    border-bottom: 2px solid transparent; }}
QTabBar::tab:hover {{ color: {TEXT}; }}
QTabBar::tab:selected {{ color: {TEXT}; border-bottom-color: {ACCENT}; }}
QTabBar::tab:focus {{ color: {ACCENT}; }}

QMenu {{ background: {PANEL}; border: 1px solid {EDGE}; padding: 6px; }}
QMenu::item {{ padding: 7px 24px 7px 10px; border-radius: 4px; }}
QMenu::item:selected {{ background: {SELECTED}; }}
QMenu::item:disabled {{ color: {OFF}; }}
QMenu::icon {{ padding-left: 8px; }}
QMenu::separator {{ height: 1px; background: {LINE}; margin: 6px 4px; }}
QMenu::indicator {{ width: 14px; height: 14px; margin-left: 8px; border: 1px solid {EDGE}; border-radius: 4px; background: {FIELD}; }}
QMenu::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; image: url("{ui}/check.svg"); }}
QToolTip {{ background: {PANEL}; color: {TEXT}; border: 1px solid {EDGE}; padding: 5px 7px; }}

#log {{ background: {FIELD}; color: {MUTED}; font-family: Consolas, "JetBrains Mono", Menlo, monospace; font-size: 13px; }}
#appLog {{ background: {FIELD}; border: none; border-top: 1px solid {LINE}; border-radius: 0; padding: 8px 18px; color: {MUTED};
    font-family: Consolas, "JetBrains Mono", Menlo, monospace; font-size: 13px; }}
QStatusBar {{ background: {RAIL}; color: {MUTED}; border-top: 1px solid {LINE}; min-height: 34px; }}
QStatusBar[notice="true"] {{ background: {SELECTED}; color: {TEXT}; }}
QStatusBar::item {{ border: none; }}
QStatusBar QPushButton {{ border-color: transparent; padding: 3px 10px; color: {MUTED}; }}
QStatusBar QPushButton:hover {{ color: {TEXT}; }}
QStatusBar QPushButton:focus {{ border-color: {ACCENT}; }}
QSizeGrip {{ image: none; width: 0; }}

QSplitter::handle {{ background: {LINE}; }}
QSplitter::handle:horizontal {{ width: 1px; }}
QScrollBar {{ background: transparent; border: none; margin: 0; }}
QScrollBar:vertical {{ width: 10px; }}
QScrollBar:horizontal {{ height: 10px; }}
QScrollBar::handle {{ background: {TRACK}; border-radius: 4px; margin: 1px; }}
QScrollBar::handle:hover {{ background: {EDGE}; }}
QScrollBar::handle:vertical {{ min-height: 28px; }}
QScrollBar::handle:horizontal {{ min-width: 28px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
"""


def apply(app: QApplication):
    """Style the whole app. Fusion looks the same on Windows, macOS and Linux."""
    for file in sorted(Path(__file__).with_name("fonts").glob("*.ttf")):
        QFontDatabase.addApplicationFont(str(file))
    app.setStyle("Fusion")
    app.styleHints().setColorScheme(Qt.ColorScheme.Dark)
    palette = QPalette()
    for role, color in ((QPalette.Window, BG), (QPalette.Base, FIELD), (QPalette.AlternateBase, PANEL),
                        (QPalette.Button, PANEL), (QPalette.ToolTipBase, PANEL), (QPalette.Highlight, ACCENT),
                        (QPalette.HighlightedText, ON_ACCENT), (QPalette.Link, ACCENT), (QPalette.LinkVisited, ACCENT),
                        (QPalette.PlaceholderText, MUTED), (QPalette.Light, EDGE), (QPalette.Midlight, LINE),
                        (QPalette.Mid, LINE), (QPalette.Dark, FIELD), (QPalette.Shadow, FIELD), (QPalette.Accent, ACCENT)):
        palette.setColor(role, QColor(color))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText, QPalette.ToolTipText, QPalette.BrightText):
        palette.setColor(role, QColor(TEXT))
        palette.setColor(QPalette.Disabled, role, QColor(OFF))
    app.setPalette(palette)
    app.setStyleSheet(style())
    app.setFont(font())  # last: a style and a stylesheet both reset the fonts Windows sets per kind of widget
    for kind in ("QAbstractItemView", "QHeaderView", "QMenu", "QMessageBox", "QTipLabel", "QStatusBar"):
        app.setFont(font(), kind)
