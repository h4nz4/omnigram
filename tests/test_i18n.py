"""The translations: complete, no leftovers, and safe to format."""
import ast
import string
from pathlib import Path

import pytest

import omnigram
from omnigram import autopilot, chat, i18n, loading, warmup
from omnigram.i18n import tr

LANGUAGES = [code for code in i18n.LANGUAGES if code != "en"]


@pytest.fixture
def russian():
    i18n.use("ru")
    yield
    i18n.use("en")


def literal_texts() -> set[str]:
    """Every "text" in a tr("text", …) call."""
    texts = set()
    for path in Path(omnigram.__file__).parent.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text("utf-8"))):
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "tr" \
                    and isinstance(node.args[0], ast.Constant):
                texts.add(node.args[0].value)
    return texts


def table_texts() -> set[str]:
    """Texts kept in tables or built from a status, and passed to tr() where they are shown."""
    from omnigram import accounts_page, ai_dialogs, dialogs, limits_page, mailing_dialogs, runs, runs_page, server_page, window
    statuses = accounts_page.STATUS
    return {
        *window.COLUMNS, *(name for name, _ in window.CATEGORIES), *(label for label, *_ in window.FUNCS.values()),
        *(entry[0] for entry in window.ACCOUNT_MENU if entry),
        *dialogs.ProxyPage.COLUMNS, *(label for label, _ in dialogs.ProxyPage.SHOW),
        *(text for _, title, who in limits_page.PROFILES for text in (title, who)), *limits_page.KINDS.values(),
        *limits_page.TIPS, mailing_dialogs.RULE, *runs.PERSON, *runs.STATES, *runs_page.RUN_COLUMNS, *runs_page.PERSON_COLUMNS,
        *server_page.STATES.values(), *ai_dialogs.MODE_LABELS.values(), loading.CHANGE_CANCELLED,
        autopilot.WAITS, autopilot.GROUP_LIMIT, autopilot.TOO_SOON, *autopilot.DRAFT_WARNINGS.values(),
        *statuses, *(s.capitalize() for s in statuses), *(f"→ {s}" for s in statuses),
        "total", "spamblock", "no proxy", "clean", "limited", "unchecked",  # stat cards, spam results
        "All",  # accounts_page.StatusKey
        "proxy", "folder", "roles",  # window.edit_field
        "checking", "spam-checking", "finished", "stopped",
        "bot", "user", "channel", "group",  # telegram._kind
        *warmup.ACTIONS,
        "Photo", "Sticker", "GIF", "Video", "Voice", "Audio", "File", "Location", "Contact", "Poll", "Poll:", "Message",
        *(f"{chat.date(2026, month, 1):%B}" for month in range(1, 13)),
    } - {"", "#"}


def fields(text: str) -> set[str]:
    """The argument positions a text uses: "{} of {}" -> {"0", "1"}, "{1} {0}" -> {"0", "1"}."""
    names = [name for _, name, _, _ in string.Formatter().parse(text) if name is not None]
    return {name or str(i) for i, name in enumerate(names)}


@pytest.mark.parametrize("code", LANGUAGES)
def test_every_text_is_translated_and_nothing_is_left_over(code):
    texts, catalog = literal_texts() | table_texts(), i18n.load(code)
    assert sorted(texts - set(catalog)) == []
    assert sorted(set(catalog) - texts) == []
    assert [text for text, translated in catalog.items() if not translated.strip()] == []


@pytest.mark.parametrize("code", LANGUAGES)
def test_translations_only_use_fields_the_english_has(code):
    wrong = []
    for text, translated in i18n.load(code).items():
        try:
            if not fields(translated) <= fields(text):
                wrong.append(text)
        except ValueError:  # literal braces: such a text is never formatted (tr() without args)
            assert "{rand: a | b}" in text or "{{" in text, text
    assert wrong == []


def test_tr_fills_reorders_and_falls_back(russian, monkeypatch):
    monkeypatch.setitem(i18n._catalog, "{} of {}", "{1}: {0}")
    assert tr("{} of {}", 1, 5) == "5: 1"
    assert tr("not in the catalog {}", 7) == "not in the catalog 7"
    assert tr("braces {first_name} stay") == "braces {first_name} stay"
    i18n.use("xx")
    assert i18n.language == "en" and tr("Settings") == "Settings"


def test_media_labels_are_translated_only_where_shown(russian):
    msg = chat.Msg(1, 1, False, None, "", media="voice", media_label=chat.media_label("voice", seconds=12))
    assert msg.media_label == "Voice 0:12"  # what the AI reads
    assert chat.preview(msg) == f"{tr('Voice')} 0:12" != msg.media_label
    named = chat.Msg(1, 1, False, None, "", media="document", media_label="Photo of me.jpg · 2.0 KB")
    assert chat.shown_label(named) == "Photo of me.jpg · 2.0 KB"


def test_the_window_opens_in_the_saved_language(qapp, tmp_path):
    from PySide6.QtCore import QStandardPaths, QTranslator
    from PySide6.QtWidgets import QComboBox, QMessageBox, QPushButton
    from omnigram import telegram, window
    QStandardPaths.setTestModeEnabled(True)
    qapp.setOrganizationName("OmnigramTest")
    qapp.setApplicationName(f"ru-{tmp_path.name}")
    root = Path(QStandardPaths.writableLocation(QStandardPaths.AppDataLocation))
    root.mkdir(parents=True, exist_ok=True)
    (root / "settings.json").write_text('{"language": "ru"}', "utf-8")
    telegram.start()
    w = window.MainWindow()
    try:
        assert w.model.headerData(5, window.Qt.Horizontal) == "Статус"
        assert "Рассылки" in [b.text() for b in w.findChildren(QPushButton)]
        box = QMessageBox(QMessageBox.Warning, "", "", QMessageBox.Cancel)
        assert box.buttons()[0].text().replace("&", "") == "Отмена"  # Qt's own text
        page = w.stack.widget(w.settings_page)
        language = next(c for c in page.findChildren(QComboBox) if c.findData("ru") >= 0)
        assert language.currentData() == "ru"
        language.setCurrentIndex(language.findData("en"))
        next(b for b in page.findChildren(QPushButton) if b.text() == "Сохранить").click()
        assert w.settings.get("language") == "en"
        assert "перезапустите" in w.statusBar().currentMessage()
    finally:
        i18n.use("en")
        qapp.removeTranslator(w.findChild(QTranslator))
        w.close()
        QStandardPaths.setTestModeEnabled(False)
