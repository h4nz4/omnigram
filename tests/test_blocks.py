"""What jobs do when Telegram blocks or slows the account: Telethon's real errors, raised by a fake client."""
import asyncio
import time
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from telethon import errors, types

from omnigram import ai, funnel, telegram, warmup
from omnigram.broadcast import Recipient, Step

CREDS = (Path("x.session"), 1, "hash", "")
FLOOD = errors.PeerFloodError(None)
FROZEN = errors.FrozenMethodInvalidError(None)
PRIVACY = errors.UserPrivacyRestrictedError(None)
real_sleep = asyncio.sleep


def wait(seconds):
    return errors.FloodWaitError(None, capture=seconds)


def said(text, out=False, action=None):
    return SimpleNamespace(message=text, out=out, action=action)


class FakeClient:
    """Answers each request with the next of `answers` (an exception is raised); then with None."""

    def __init__(self, *answers):
        self.answers, self.requests, self.handlers = list(answers), [], []
        self.people, self.chats = {}, {}

    async def answer(self, request):
        self.requests.append(request)
        result = self.answers.pop(0) if self.answers else None
        if isinstance(result, Exception):
            raise result
        return result

    async def send_message(self, peer, text, **kwargs):
        return await self.answer(getattr(peer, "id", peer))

    async def get_entity(self, peer):
        """The person asked for; `people` has those who aren't plain users."""
        return self.people.get(peer) or types.User(**({"id": peer} if isinstance(peer, int) else {"id": 1, "username": peer}))

    async def get_messages(self, peer, limit, min_id=0):
        """Their chat, newest first: everyone in `chats` has their own, the rest once wrote hello."""
        return self.chats.get(peer.id, [said("hello")])

    async def __call__(self, request):
        return await self.answer(type(request).__name__)

    async def get_input_entity(self, peer):
        return peer

    def add_event_handler(self, handler, event):
        self.handlers.append(handler)

    async def run_until_disconnected(self):
        await asyncio.Event().wait()

    async def disconnect(self):
        pass

    def is_connected(self):
        return True

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


@pytest.fixture
def fake(monkeypatch):
    """fake(*answers) -> the client every connection gets; its .slept lists the waits, which take no time."""
    def install(*answers):
        client = FakeClient(*answers)
        client.slept = []

        async def sleep(seconds, *args):
            client.slept.append(seconds)
            await real_sleep(0)

        async def nothing(_):
            pass

        monkeypatch.setattr(telegram, "TelegramClient", lambda *a, **k: client)
        monkeypatch.setattr(telegram, "_client", lambda *a, **k: client)
        monkeypatch.setattr(telegram, "_connect", nothing)
        monkeypatch.setattr(telegram, "_authorized", nothing)
        monkeypatch.setattr(telegram.asyncio, "sleep", sleep)
        return client
    return install


def steps(count):
    return [Step(Recipient(id=n), "hi") for n in range(1, count + 1)]


@pytest.mark.parametrize("error", [FLOOD, FROZEN, errors.FrozenParticipantMissingError(None)])
def test_sending_a_few_stops_at_a_block_with_a_result_per_step(fake, error):
    client, lines = fake(None, PRIVACY, error), []
    assert asyncio.run(telegram.send_many(*CREDS, steps(5), lines.append)) == {
        "sent": 1, "failed": 1, "results": [True, False], "until": pytest.approx(time.time() + 86400, abs=60)}
    assert client.requests == [1, 2, 3] and "@SpamBot" in lines[-1]


def test_a_block_ends_invites(fake):
    client, lines = fake(None, PRIVACY, FLOOD), []
    with pytest.raises(telegram.Blocked):
        asyncio.run(telegram.invite_users(*CREDS, -100, [1, 2, 3, 4, 5], lines.append))
    assert len(client.requests) == 3 and "stopped: 1 invited, 4 not invited" in lines


def test_a_block_ends_story_views(fake):
    stories = SimpleNamespace(stories=SimpleNamespace(stories=[SimpleNamespace(id=1)]))
    client = fake(stories, FLOOD)
    with pytest.raises(telegram.Blocked):
        asyncio.run(telegram.view_stories(*CREDS, ["a", "b", "c"], print))
    assert client.requests == ["GetPeerStoriesRequest", "IncrementStoryViewsRequest"]


def test_a_block_ends_comments_and_reactions(fake):
    client = fake(None, FLOOD)
    with pytest.raises(telegram.Blocked):
        asyncio.run(telegram.react(*CREDS, -100, [1, 2, 3], "👍"))
    assert len(client.requests) == 2

    client = fake(SimpleNamespace(full_chat=SimpleNamespace(linked_chat_id=-7)), None, FLOOD)

    async def posts(*args, **kwargs):
        for n in range(4):
            yield SimpleNamespace(id=n, message="post")

    client.get_entity, client.iter_messages = client.get_input_entity, posts
    with pytest.raises(telegram.Blocked):
        asyncio.run(telegram.comment_latest(*CREDS, None, ["hi"]))
    assert client.requests[1:] == [-7, -7]


def test_a_block_ends_the_post_watcher(fake):
    client = fake(FLOOD)

    async def chat():
        return SimpleNamespace(title="News")

    async def run():
        job = asyncio.ensure_future(telegram.watch_react(*CREDS, [], [], "👍", lambda line: None))
        while not client.handlers:
            await real_sleep(0)
        event = SimpleNamespace(get_chat=chat, message=SimpleNamespace(id=1, react=client.answer))
        await client.handlers[0](event)
        await client.handlers[0](event)  # posts that were already on their way
        await asyncio.wait_for(job, 5)

    with pytest.raises(telegram.Blocked):
        asyncio.run(run())
    assert client.requests == ["👍"]


def test_a_block_ends_a_warm_up(fake, monkeypatch):
    fake()
    calls = []

    async def step(client, kind, targets, emit):
        calls.append(kind)
        raise FLOOD

    monkeypatch.setattr(telegram, "_warmup_step", step)
    now = datetime.now().timestamp()
    with pytest.raises(telegram.Blocked):
        asyncio.run(telegram.warmup_run(*CREDS, [warmup.Action("react", 0, now), warmup.Action("join", 0, now)],
                                        ["@mine"], print))
    assert calls == ["react"]


def test_the_listener_stops_auto_replies_after_a_block(fake):
    client, lines = fake(FLOOD), []

    def message(sender):
        async def who():
            return SimpleNamespace(first_name="Ann", bot=False)
        return SimpleNamespace(raw_text="hi", is_private=True, is_group=False, sender_id=sender, get_sender=who,
                               reply=client.answer)

    async def run():
        telegram._pace()  # set before the job, as the engine does: handlers inherit it
        job = asyncio.ensure_future(telegram.listen(*CREDS, [], "away", [], lines.append))
        while not client.handlers:
            await real_sleep(0)
        for sender in (1, 2, 3):
            await client.handlers[0](message(sender))
        assert not job.done()  # it still reports keywords
        job.cancel()

    asyncio.run(run())
    assert client.requests == ["away"] and sum("@SpamBot" in line for line in lines) == 1


# ---- funnels -------------------------------------------------------------------------------------------------

def watch(client, path, ticks, lines):
    """Run funnel_watch for `ticks` rounds."""
    async def run():
        job = asyncio.ensure_future(telegram.funnel_watch(*CREDS, str(path), lines.append, every=7))
        while client.slept.count(7) <= ticks:
            await real_sleep(0)
        job.cancel()
    asyncio.run(run())
    return funnel.load(path)[1]


def saved(path, *people):
    f = funnel.Funnel("f", [funnel.Step(0, "one"), funnel.Step(24, "two")])
    funnel.save(path, f, {p: funnel.new_entry(datetime.now(), f) for p in people})


def test_a_failed_funnel_step_is_not_retried_every_minute(fake, tmp_path):
    client = fake(PRIVACY)
    saved(tmp_path / "f.json", 1)
    entry = watch(client, tmp_path / "f.json", 5, [])[1]
    assert client.requests == [1]
    assert entry["step"] == 0 and entry["tries"] == 1 and entry["due_at"] > datetime.now() + timedelta(minutes=59)


def test_a_block_silences_the_funnel_but_blames_nobody(fake, tmp_path):
    client, lines = fake(None, FLOOD), []
    saved(tmp_path / "f.json", 1, 2, 3)
    entries = watch(client, tmp_path / "f.json", 5, lines)
    assert client.requests == [1, 2] and sum("@SpamBot" in line for line in lines) == 1
    assert [(e["step"], e["tries"]) for e in entries.values()] == [(1, 0), (0, 0), (0, 0)]


def test_someone_who_enrolls_during_a_send_is_kept(fake, tmp_path):
    path = tmp_path / "f.json"
    client = fake()

    async def send(peer, text):
        client.requests.append(peer)
        f, entries = funnel.load(path)
        if funnel.enroll(entries, f, 99, datetime.now() + timedelta(hours=1)):
            funnel.save(path, f, entries)

    client.send_message = send
    saved(path, 1)
    entries = watch(client, path, 2, [])
    assert entries[1]["step"] == 1 and 99 in entries


def test_a_subscriber_is_given_up_after_three_failures():
    f, now = funnel.Funnel("f", [funnel.Step(0, "one")]), datetime(2026, 1, 1)
    entry = funnel.new_entry(now, f)
    for _ in range(2):
        funnel.fail(entry, f, now)
        assert not entry["done"] and entry["due_at"] == now + timedelta(hours=1)
    funnel.fail(entry, f, now)
    assert entry["done"] and entry["failed"] and entry["step"] == 0
    assert funnel.deserialize(funnel.serialize(f, {1: entry}))[1][1] == entry


def test_a_funnel_saved_by_an_older_version_loads():
    f = funnel.Funnel("f", [funnel.Step(0, "one")])
    data = funnel.serialize(f, {1: funnel.new_entry(datetime(2026, 1, 1), f)})
    del data["entries"]["1"]["tries"], data["entries"]["1"]["failed"]
    entry = funnel.deserialize(data)[1][1]
    assert entry["tries"] == 0 and entry["failed"] is False


def test_send_due_now_moves_only_the_steps_that_were_sent():
    from omnigram.audience_dialogs import FunnelDialog
    f, now = funnel.Funnel("f", [funnel.Step(0, "one"), funnel.Step(24, "two")]), datetime.now()
    entries = {n: funnel.new_entry(now, f) for n in (1, 2, 3)}
    dialog = SimpleNamespace(account=SimpleNamespace(name="A", session="a"), funnel=f, entries=entries,
                             send_due=SimpleNamespace(setEnabled=lambda on: None), persist=lambda: None,
                             refresh=lambda note: None, window=SimpleNamespace(engine=SimpleNamespace(pending={"a"})))
    done = SimpleNamespace(result=lambda: {"sent": 1, "failed": 1, "results": [True, False], "until": 5e9})
    FunnelDialog.on_sent(dialog, done, [(n, "one") for n in entries])
    assert [(e["step"], e["tries"]) for e in entries.values()] == [(1, 0), (0, 1), (0, 0)]
    assert dialog.not_before == 5e9  # the once-a-minute timer rests until then
    assert not dialog.window.engine.pending  # other jobs may connect the account again


# ---- the autopilot -------------------------------------------------------------------------------------------

def test_the_autopilot_rests_after_a_block(tmp_path, monkeypatch):
    path = tmp_path / "ai.json"
    for chat_id in (7, 8, -100):
        ai.ProfileStore.update(path, lambda s: s.set_override(chat_id, {"mode": "auto"}))
    tried, lines = [], []

    async def respond(client, config, profile, state, chat_id, *args, **kwargs):
        tried.append(chat_id)
        raise FLOOD

    async def history(chat_id, limit):
        return []

    monkeypatch.setattr(telegram.autopilot, "respond", respond)
    r = telegram.Responder(SimpleNamespace(history=history), path, ai.ProviderConfig(key="k"), None, lines.append,
                           lambda kind, payload: None)

    async def run():
        for chat_id in (7, 8, -100):
            await r.handle(chat_id)

    asyncio.run(run())
    assert tried == [7] and sum("@SpamBot" in line for line in lines) == 1
    assert r.waiting == {7, 8}  # answered after the rest; a group mention isn't


# ---- the spam check ------------------------------------------------------------------------------------------

def spam_check(fake, *chat_after_start):
    """check_spam against a @SpamBot chat holding an old answer (id 5), our /start (id 10) and these messages."""
    client = fake(SimpleNamespace(id=10))

    async def get_messages(peer, limit, min_id=0):
        messages = [SimpleNamespace(id=5, out=False, text="Good news, no limits are currently applied"),
                    SimpleNamespace(id=10, out=True, text="/start"), *chat_after_start]
        return [m for m in reversed(messages) if m.id > min_id][:limit]

    client.get_messages = get_messages
    return asyncio.run(telegram.check_spam(*CREDS))


def bot(text):
    return SimpleNamespace(id=11, out=False, text=text)


def test_an_older_answer_is_not_taken_for_this_check(fake):
    assert spam_check(fake)["spam"] == "unknown"


@pytest.mark.parametrize("text, verdict", [
    ("Good news, no limits are currently applied to your account. You’re free as a bird!", "clean"),  # seen live
    ("Your account is now limited until 15 May.", "limited"),
    ("Ответ на другом языке\nвторая строка", "unknown"),  # was "limited" for every language but English
])
def test_only_known_wording_gives_a_verdict(fake, text, verdict):
    assert spam_check(fake, bot(text)) == {"spam": verdict, "spam_detail": text.splitlines()[0]}


def test_an_unclear_answer_does_not_lift_a_known_limit():
    from omnigram.engine import apply_result
    account = SimpleNamespace(spam="limited")
    apply_result(account, "check_spam", {"spam": "unknown", "spam_detail": "?"})
    assert account.spam == "limited"
    apply_result(account, "check_spam", {"spam": "clean", "spam_detail": "ok"})
    assert account.spam == "clean"
