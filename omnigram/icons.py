"""Bundled Lucide icons (https://lucide.dev, release 1.48.0; ISC licence in icons/LICENSE), tinted for the theme.

Qt's platform theme icons differ per OS (Windows maps 118 of its 150 names, macOS and Linux their own
subsets), so the app ships one icon set and looks the same everywhere. Lucide draws with
stroke="currentColor", which would render black on the dark UI, so every icon is recoloured on load.

Adding an icon: copy <name>.svg from the same Lucide release into omnigram/icons/ and use icons.get("<name>").
tests/test_icons.py checks that every name the code uses has its file.
"""
from functools import cache
from pathlib import Path

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from omnigram import theme

DIR = Path(__file__).with_name("icons")
COLOR = theme.TEXT


def _drawn(renderer: QSvgRenderer, size: int, where: QRectF) -> QPixmap:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    renderer.render(painter, where)
    painter.end()
    return pixmap


@cache
def get(name: str, color: str = COLOR) -> QIcon:
    """The icon `name` in `color`, sharp at 1x-3x display scaling. A missing file raises: tests catch it."""
    icon, source = QIcon(), (DIR / f"{name}.svg").read_text("utf-8")
    for mode, ink in ((QIcon.Normal, color), (QIcon.Disabled, theme.OFF)):
        renderer = QSvgRenderer(QByteArray(source.replace("currentColor", ink).encode()))
        for size in (16, 24, 32, 48):
            icon.addPixmap(_drawn(renderer, size, QRectF(0, 0, size, size)), mode)
        for size in (20, 25, 30, 40, 60):  # for a button (20 px): the same 16 px with room before the text
            icon.addPixmap(_drawn(renderer, size, QRectF(0, size * 0.1, size * 0.8, size * 0.8)), mode)
    return icon
