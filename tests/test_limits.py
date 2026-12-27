"""Pace profiles and allowances: the arithmetic with a fake clock, and jobs that follow them (Telegram faked)."""
import asyncio
from datetime import datetime
from types import SimpleNamespace

import pytest

from omnigram import funnel, limits, parser, telegram
from omnigram.limits import DAY, HOUR, Ledger, Limit, Pace
from omnigram.settings import Settings

from test_blocks import CREDS, FLOOD, PRIVACY, fake, real_sleep, steps  # noqa: F401 - fixture and helpers

T0 = 1_800_000_000.0


@pytest.fixture
def now(monkeypatch):
    """now.at is the time limits.py sees; pauses are not random."""
    clock = SimpleNamespace(at=T0)
    monkeypatch.setattr(limits, "clock", lambda: clock.at)
    monkeypatch.setattr(limits, "uniform", lambda low, high: 1.0)
    return clock


@pytest.fixture
def settings(tmp_path):
    return Settings(tmp_path / "settings.json")


@pytest.fixture
def pace(now, settings, tmp_path):
    p = Pace(settings, Ledger(tmp_path / "usage" / "a.json"))
    p.said = []
    p.on_spam = p.said.append
    return p


# ---- profiles ------------------------------------------------------------------------------------------------

def test_the_built_in_values_are_the_specified_ones():
    values = {name: [(li.pause, li.hour, li.day) for li in p.values()] for name, p in limits.PROFILES.items()}
    assert values == {
        "slowest": [(120, 5, 20), (150, 5, 15), (3, 200, 2_000)],
        "careful": [(60, 15, 50), (90, 10, 30), (3, 500, 5_000)],
        "faster": [(45, 25, 100), (60, 15, 40), (2, 1_000, 10_000)],
        "fastest": [(25, 40, 150), (45, 20, 50), (1, 2_000, 20_000)]}


def test_careful_is_the_default_and_the_fallback(settings):
    assert limits.active(settings)[0] == "careful"
    for broken in ("x", {"profile": "warp"}, {"profile": "custom"}, {"profile": "custom", "custom": {"send": [1]}},
                   {"profile": "custom", "custom": {k: [60, 40, 30] for k in limits.KINDS}}):
        settings.set("limits", broken)
        assert limits.active(settings) == ("careful", limits.PROFILES["careful"])


def test_custom_limits_survive_picking_another_profile(settings):
    mine = {**limits.PROFILES["careful"], "send": Limit(60, 15, 30)}
    limits.save(settings, "custom", mine)
    limits.save(settings, "slowest")
    assert limits.active(settings)[1] == limits.PROFILES["slowest"]
    limits.save(settings, "custom")
    assert limits.active(Settings(settings.path)) == ("custom", mine)


@pytest.mark.parametrize("limit, ok", [(Limit(60, 40, 30), False), (Limit(4, 1, 1), False), (Limit(5, 0, 9), False),
                                       (Limit(5, 30, 30), True)])
def test_impossible_limits_are_refused(limit, ok):
    assert (limits.problem({"send": limit}) == "") is ok
    assert limits.problem({"read": Limit(0, 1, 1)}) == ""  # reading needs no pause


# ---- the allowance -------------------------------------------------------------------------------------------

def test_the_hour_and_the_day_are_rolling_windows(pace, now):
    for _ in range(15):
        pace.tried("send")
        now.at += 60
    assert pace.left("send") == (0, 35)
    assert pace.allowed_at("send") == T0 + HOUR  # when the first one is an hour old
    now.at = T0 + HOUR
    assert pace.left("send") == (1, 35)
    assert pace.allowed_at("send") <= now.at


def test_the_daily_limit(pace, now):
    for _ in range(50):
        pace.ledger.record("send")
        now.at += 600
    assert pace.left("send") == (0, 0) and pace.allowed_at("send") == T0 + DAY


def test_use_survives_a_restart_and_is_shared_by_jobs(pace, settings):
    pace.tried("send", 20)
    again = Pace(settings, Ledger(pace.ledger.path))
    assert again.left("send") == (0, 30) and again.left("invite") == (10, 30)


def test_a_failed_action_earns_the_pause_but_uses_nothing(pace, now):
    pace.tried("send", 0)
    assert pace.left("send") == (15, 50) and pace.ready_at("send") == now.at + 60


def test_the_pause_varies_by_half(settings, monkeypatch):
    seen = []
    monkeypatch.setattr(limits, "uniform", lambda low, high: seen.append((low, high)) or low)
    p = Pace(settings)
    assert p.ready_at("send") <= limits.clock()  # the first one doesn't wait
    p.tried("send")
    assert seen == [(0.5, 1.5)]


def test_a_changed_profile_applies_at_once(pace, settings):
    pace.tried("send", 10)
    limits.save(settings, "slowest")
    assert pace.left("send") == (0, 10)


def test_a_block_means_a_day_of_rest_then_a_slow_week(pace, now, settings):
    limits.save(settings, "faster")
    pace.blocked()
    assert pace.said == [{"spam": "limited"}]
    assert pace.allowed_at("send") == pace.allowed_at("invite") == T0 + DAY and pace.allowed_at("read") <= now.at
    assert "nothing can be sent before" in pace.summary("send", 3)
    now.at = T0 + 2 * DAY
    assert pace.allowed_at("send") <= now.at and pace.limit("send") == Limit(120, 5, 20)
    assert "slowest limits apply until" in pace.summary("send", 3)
    now.at = T0 + 7 * DAY
    assert pace.limit("send") == limits.PROFILES["faster"]["send"]


def test_the_slow_week_keeps_even_lower_limits(pace, now, settings):
    limits.save(settings, "custom", {**limits.PROFILES["slowest"], "send": Limit(300, 2, 40)})
    pace.blocked()
    assert pace.limit("send") == Limit(300, 2, 20)


def test_the_estimate(pace):
    assert pace.finish("send", 1) == T0
    assert pace.finish("send", 15) == T0 + 14 * 60
    assert pace.finish("send", 16) == T0 + HOUR
    assert pace.finish("send", 51) == T0 + DAY  # the 51st waits until the first is a day old
    pace.tried("send", 1)
    assert "14 this hour, 49 today" in pace.summary("send", 129) and "People: 129" in pace.summary("send", 129)


def test_a_broken_ledger_starts_again(pace):
    pace.tried("send")
    pace.ledger.path.write_text("{", "utf-8")
    assert pace.left("send") == (15, 50)


# ---- jobs ----------------------------------------------------------------------------------------------------

@pytest.fixture
def job(fake, now, pace, settings, monkeypatch):  # noqa: F811
    """job(coroutine) runs it under `pace`, with sleeps that move the clock; job.client(*answers) is its client."""
    settings.set("check_before_broadcast", False)

    def client(*answers):
        c = fake(*answers)
        c.connected = []

        async def sleep(seconds, *args):
            c.slept.append(seconds)
            now.at += seconds
            await real_sleep(0)

        async def connect(_):
            c.connected.append(now.at)

        async def disconnect():
            c.connected.append(-now.at)

        monkeypatch.setattr(telegram.asyncio, "sleep", sleep)
        monkeypatch.setattr(telegram, "_connect", connect)
        c.disconnect = disconnect
        return c

    async def run(work):
        telegram.PACE.set(pace)
        return await work

    runner = lambda work: asyncio.run(run(work))
    runner.client = client
    return runner


def test_inviting_again_too_early_after_a_block_is_refused(job, pace, now):
    client = job.client()
    pace.blocked()
    now.at += 3 * HOUR
    with pytest.raises(ValueError, match=limits.when(T0 + DAY)):
        job(telegram.invite_users(*CREDS, -100, [1], print))
    assert client.requests == [] and client.connected == []


def test_invites_follow_their_own_limits(job, now, pace):
    client = job.client(PRIVACY)
    assert job(telegram.invite_users(*CREDS, -100, list(range(1, 13)), print)) == {"invited": 11, "failed": 1}
    assert now.at >= T0 + HOUR  # 10 an hour; the failed one didn't count
    assert pace.left("send") == (15, 50) and len(client.requests) == 12


def test_send_due_now_stops_at_the_allowance_and_says_until_when(job, pace):
    client = job.client()
    pace.tried("send", 14)
    result = job(telegram.send_many(*CREDS, steps(5), print))
    assert result == {"sent": 1, "failed": 0, "results": [True], "until": T0 + HOUR} and client.requests == [1]


def test_a_funnel_and_a_broadcast_share_one_allowance(job, pace, tmp_path, now):
    f = funnel.Funnel("f", [funnel.Step(0, "one")])
    funnel.save(tmp_path / "f.json", f, {n: funnel.new_entry(datetime(2020, 1, 1), f) for n in range(1, 6)})
    pace.tried("send", 12)
    client, lines = job.client(), []

    async def run():
        watch = asyncio.ensure_future(telegram.funnel_watch(*CREDS, str(tmp_path / "f.json"), lines.append, every=7))
        while client.slept.count(7) < 20:
            await real_sleep(0)
        watch.cancel()

    job(run())
    assert client.requests == [1, 2, 3] and pace.left("send")[0] == 0
    assert sum("continuing at" in line for line in lines) == 1  # once, not every minute


# ---- reading members -----------------------------------------------------------------------------------------

def members(client, count):
    class Members:
        total = count

        def __init__(self, limit):
            self.limit = limit

        async def __aiter__(self):
            for n in range(min(self.limit, count)):
                yield SimpleNamespace(id=n, first_name="", last_name="", username="", phone="")

    client.iter_participants = lambda chat, limit, search: Members(limit)


def test_reading_stops_at_the_limit_and_says_so(job, pace, now):
    client = job.client()
    members(client, 8_000)
    read = job(telegram.parse_participants(*CREDS, -100))
    assert len(read["users"]) == 500 and read["total"] == 8_000
    assert client.slept == [3, 3]  # a pause after each full page
    assert limits.when(T0 + HOUR) in read["why"] and "500 of 8000" in parser.read_summary(read)
    with pytest.raises(ValueError, match="reading limit"):
        job(telegram.parse_participants(*CREDS, -100))


def test_reading_as_many_as_asked_is_not_cut_short(job):
    members(job.client(), 8_000)
    read = job(telegram.parse_participants(*CREDS, -100, 100))
    assert len(read["users"]) == 100 and read["why"] == ""


# ---- the page and the engine ---------------------------------------------------------------------------------

@pytest.fixture
def window(qapp, settings):
    import shiboken6
    from PySide6.QtWidgets import QMainWindow
    w = QMainWindow()
    w.settings = settings
    yield w
    shiboken6.delete(w)  # now, on this thread: left to the garbage collector it can die on Telethon's and crash


@pytest.fixture
def page(window, settings):
    from omnigram.limits_page import LimitsPage
    window.pushed = []
    window.settings_saved = lambda: window.pushed.append(settings.get("limits", {}).get("profile"))
    page = LimitsPage(window)
    window.setCentralWidget(page)
    return page


def test_picking_a_profile_saves_it_and_shows_its_limits(page, settings):
    assert page.radios["careful"].isChecked() and not page.save.isEnabled()
    page.radios["slowest"].click()
    assert limits.active(settings)[0] == "slowest" and page.window.pushed == ["slowest"]
    assert [f.value() for f in page.fields["send"]] == [120, 5, 20]


def test_editing_a_limit_makes_custom_from_the_current_profile(page, settings):
    page.fields["send"][2].setValue(30)
    page.save.click()
    name, active = limits.active(settings)
    assert name == "custom" and active == {**limits.PROFILES["careful"], "send": Limit(60, 15, 30)}
    assert page.radios["custom"].isChecked()
    page.radios["faster"].click()
    page.radios["custom"].click()  # still there
    assert page.fields["send"][2].value() == 30


def test_an_impossible_limit_is_not_saved(page, settings):
    page.fields["send"][1].setValue(60)
    page.save.click()
    assert limits.active(settings)[0] == "careful" and "above the daily one" in page.note.text()


def test_the_check_switch_is_saved(page, settings):
    page.check.click()
    assert settings.get("check_before_broadcast", True) is False and page.window.pushed


def test_the_invite_window_shows_what_is_left_and_when_it_would_be_done(window, pace):
    from omnigram.promotion_dialogs import InviterDialog
    from omnigram.store import Account
    pace.tried("invite", 4)
    window.log = print
    window.call = lambda account, fn, *args: fn
    window.task_running = lambda key: False

    def run(fn, on_done):
        if fn is telegram.allowance:
            on_done(SimpleNamespace(result=pace.ledger.read))
    window.run = run
    dialog = InviterDialog(window, Account("a"))
    assert "6 this hour, 26 today" in dialog.estimate.text()
    dialog.users.setPlainText("@anna_k\n@boris_m")
    dialog.refresh_estimate()
    assert f"People: 2. Done about {limits.when(T0 + 90)}" in dialog.estimate.text()


def test_no_profile_is_called_safe():
    from omnigram import limits_page
    texts = " ".join(t for row in limits_page.PROFILES for t in row).lower()
    assert "safe" not in texts and "no safe numbers" in limits_page.TIPS[0]
