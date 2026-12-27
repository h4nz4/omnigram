"""The main window around the accounts table: what the numbers, the state filter, the panel and the proxy column say."""
import os
import shutil
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QStandardPaths, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QLabel, QMessageBox, QPushButton

from omnigram import i18n, limits, telegram, window
from omnigram.dialogs import PasteStringsDialog
from omnigram.engine import usage_path
from omnigram.importers import session_string, write_session
from omnigram.store import Account, Proxy

LOGIN = "socks5://someone:secret@10.0.0.1:1080"


@pytest.fixture
def main(qapp, tmp_path):
    i18n.use("en")
    QStandardPaths.setTestModeEnabled(True)
    qapp.setOrganizationName("OmnigramTest")
    qapp.setApplicationName(f"overview-{tmp_path.name}")
    root = Path(QStandardPaths.writableLocation(QStandardPaths.AppDataLocation))
    shutil.rmtree(root, ignore_errors=True)  # the folder has the same name in every run
    root.mkdir(parents=True, exist_ok=True)
    (root / "settings.json").write_text('{"language": "en"}', "utf-8")
    telegram.start()
    w = window.MainWindow()
    w.model.set_accounts([Account("a", name="Alice", status="active", proxy=LOGIN),
                          Account("b", name="Bob", status="error", proxy=LOGIN, spam="limited"),
                          Account("c", name="Carol", status="active")])
    w.changed()
    yield w
    w.close()
    QStandardPaths.setTestModeEnabled(False)


def texts(widget) -> str:
    return "\n".join(x.text() for kind in (QLabel, QPushButton) for x in widget.findChildren(kind))


def test_a_proxy_login_is_never_shown(main):
    main.model.checked = {"a"}
    main.panel.refresh()
    shown = [str(main.model.index(0, column).data(role)) for column in range(main.model.columnCount())
             for role in (Qt.DisplayRole, Qt.ToolTipRole)] + [texts(main.panel)]
    assert not [text for text in shown if "secret" in text or "someone" in text]
    assert "10.0.0.1:1080" in texts(main.panel)
    main.model.proxy_names = {LOGIN: "Berlin"}
    assert main.model.proxy_name(LOGIN) == "Berlin"


def test_the_proxy_page_keeps_names_and_numbers_in_step(main):
    page = main.stack.widget(main.proxies_page)
    main.store.save_proxies([Proxy(LOGIN, "Berlin")])
    page.reload()
    main.refresh_nav()
    assert main.model.proxy_name(LOGIN) == "Berlin" and main.nav[main.proxies_page].count.text() == "1"


def test_states_filter_the_table_and_empty_ones_are_left_out(main):
    buttons = main.key.buttons
    assert buttons["error"].count.text() == "1" and buttons["dead"].isHidden()
    main.key.pick("error")
    assert main.filter.rowCount() == 1
    main.reset_filters()
    assert main.filter.rowCount() == 3


def test_what_needs_attention_opens_those_accounts(main):
    found = {key: (count, show) for key, _, count, show in main.attention()}
    assert {key: count for key, (count, _) in found.items()} == {"error": 1, "limited": 1, "direct": 1}
    found["direct"][1]()
    assert [main.model.accounts[main.filter.mapToSource(main.filter.index(row, 0)).row()].name
            for row in range(main.filter.rowCount())] == ["Carol"]


def test_messages_today_come_from_the_accounts_ledger(main):
    ledger = main.engine.root / usage_path("a")
    ledger.unlink(missing_ok=True)  # an earlier run of this test
    main._usage.clear()
    account = main.model.accounts[0]
    limit = main.usage(account)[1]
    assert main.usage(account) == (0, limit)
    pace = limits.Pace(main.settings, limits.Ledger(ledger))
    pace.tried("send")
    main._usage.clear()
    assert main.usage(account) == (1, limit)
    account.placement = "server"
    assert main.usage(account) is None  # its file is on the server


def test_thousands_of_accounts_stay_quick(main):
    main.model.set_accounts([Account(f"s{i}", name=f"Account {i}", status="active") for i in range(5000)])
    main.model.checked = {f"s{i}" for i in range(5000)}
    start = time.perf_counter()
    for account in main.model.accounts[:50]:  # a check in progress: one row each, no whole-table work
        main.model.account_changed(account)
    main.refresh_count()
    main.panel.refresh()
    assert time.perf_counter() - start < 2


def test_with_ticks_the_ticked_rows_are_the_filled_ones(main):
    """Actions touch the ticked accounts, not the highlighted one, and the table has to say so."""
    from omnigram import theme
    main.resize(1400, 800)
    main.table.selectRow(0)

    def fill(row):  # the empty end of the row's status cell
        cell = main.table.visualRect(main.filter.index(row, 5))
        image = main.table.viewport().grab().toImage()
        return image.pixelColor(cell.right() - 4, cell.center().y()).name()

    highlighted = fill(0)
    main.model.set_checked({main.model.accounts[main.filter.mapToSource(main.filter.index(2, 0)).row()].session}, True)
    assert fill(0) != highlighted and fill(2) == theme.SELECTED


def test_a_broadcast_says_how_far_it_is(main):
    main.on_run_progress({"run": "a__20260101-000000", "row": {"counts": {"waiting": 5, "sending": 1, "sent": 3, "skipped": 1}}})
    assert main.job_progress("broadcast/a") == "4 of 10" and main.job_progress("listen/a") == ""


def test_a_log_lines_sign_is_drawn(main):
    main.log("\u2717 [Bob] no answer")
    assert main.last_line.text().endswith("  [Bob] no answer") and not main.last_mark.isHidden()
    main.log("plain")
    assert main.last_line.text().endswith("  plain") and main.last_mark.isHidden()


def test_names_keep_their_room_whatever_the_width(main, qapp):
    main.setAttribute(Qt.WA_DontShowOnScreen)
    main.show()
    for width in (1400, 1440, 1700):  # below that the font in use decides
        main.resize(width, 800)
        qapp.processEvents()
        assert main.table.columnWidth(2) >= window.NAME_ROOM - 12, width


def pasted(main, qapp, text):
    dialog = PasteStringsDialog(main)
    dialog.strings.setPlainText(text)
    dialog.on_add()
    until = time.monotonic() + 10
    while dialog.overlay.busy and time.monotonic() < until:
        qapp.processEvents()
        time.sleep(0.01)
    assert not dialog.overlay.busy
    return dialog


def test_session_strings_are_pasted_and_copied(main, qapp, tmp_path, monkeypatch):
    path = write_session(tmp_path / "source.session", 1, os.urandom(256))
    string = session_string(path, web=True)
    main.reload()  # only what is on the disk
    dialog = pasted(main, qapp, f"{string}\nnonsense")
    [account] = main.model.accounts
    assert account.placement == "local" and dialog.strings.toPlainText() == "nonsense"
    assert "Added: 1" in dialog.result.text() and "nonsense" not in dialog.result.text()
    assert "already here" in pasted(main, qapp, string).result.text() and len(main.model.accounts) == 1

    main.model.checked = {account.session}
    clipboard = QGuiApplication.clipboard()
    clipboard.setText("before")
    for button, expected in ("Cancel", "before"), ("Copy for GramJS", string), ("Copy for Telethon", session_string(path, web=False)):
        monkeypatch.setattr(QMessageBox, "exec", lambda box: None)
        monkeypatch.setattr(QMessageBox, "clickedButton", lambda box, b=button: next(x for x in box.buttons() if x.text() == b))
        main.copy_strings()
        assert clipboard.text() == expected
    assert string not in main.log_view.toPlainText()

    account.placement = "server"  # its session here is a locked backup
    clipboard.setText("before")
    main.copy_strings()
    assert clipboard.text() == "before"
    clipboard.clear()
