"""Who gets a broadcast: only people who know the account, never those who opted out; and what reading members says."""
import json
from datetime import datetime
from types import SimpleNamespace

import pytest
from telethon import errors, functions, types

from omnigram import funnel, optout, parser, runs, telegram
from omnigram.broadcast import Recipient, Step
from omnigram.optout import OptOut, is_stop

from test_blocks import CREDS, FLOOD, fake, said, wait, watch  # noqa: F401 - fixture and helpers
from test_runs import new, person, send, states  # noqa: F401 - fixtures and helpers
from test_limits import job, now, pace, settings  # noqa: F401 - fixtures

ADMIN = types.ChatAdminRights()
CHANNEL = types.Channel(id=100, title="Mine", photo=None, date=None, creator=True, broadcast=True)
MODERATED = types.Channel(id=101, title="Moderated", photo=None, date=None, megagroup=True, admin_rights=ADMIN)
OTHER = types.Channel(id=102, title="Not mine", photo=None, date=None, megagroup=True)
OLD_GROUP = types.Chat(id=103, title="Small", photo=None, participants_count=2, date=None, version=1, creator=True)
MIGRATED = types.Chat(id=104, title="Upgraded", photo=None, participants_count=2, date=None, version=1, creator=True,
                      deactivated=True)


@pytest.fixture
def people(tmp_path):
    """The opt-out list jobs use here."""
    return OptOut(tmp_path / "optout.json")


@pytest.fixture
def client(job, people, monkeypatch):  # noqa: F811
    """A client whose strangers never wrote; .members[chat id] are the members of the account's chats."""
    monkeypatch.setattr(telegram, "OPT_OUT", SimpleNamespace(get=lambda: people))
    c = job.client()
    c.dialogs, c.members, c.asked = [CHANNEL, OTHER, MODERATED, OLD_GROUP, MIGRATED], {100: [], 101: [], 103: []}, []

    async def get_messages(user, limit, min_id=0):
        return c.chats.get(user.id, [])

    async def iter_dialogs():
        for entity in c.dialogs:
            yield SimpleNamespace(id=entity.id, entity=entity, name="x", unread_count=0)

    async def call(self, request):
        if isinstance(request, functions.messages.GetFullChatRequest):
            c.asked.append(request.chat_id)
            return SimpleNamespace(full_chat=SimpleNamespace(participants=SimpleNamespace(
                participants=[SimpleNamespace(user_id=n) for n in c.members[request.chat_id]])))
        assert isinstance(request, functions.channels.GetParticipantRequest)
        c.asked.append(request.channel.id)
        members = c.members[request.channel.id]
        if isinstance(members, Exception):
            raise members
        if request.participant.id not in members:
            raise errors.UserNotParticipantError(None)
        return SimpleNamespace(participant=types.ChannelParticipant(request.participant.id, None))

    c.get_messages, c.iter_dialogs = get_messages, iter_dialogs
    monkeypatch.setattr(type(c), "__call__", call)
    return c


def reasons(run):
    return [(p.state, p.why) for p in runs.load(run.path).people]


# ---- prior contact -------------------------------------------------------------------------------------------

def test_only_people_who_know_the_account_get_it(client, send, new):  # noqa: F811
    """1 wrote, 2 is a mutual contact, 3 to 5 are in its chats, 6 is a stranger."""
    client.chats[1] = [said("ours", out=True), said("hello")]
    client.people[2] = person(2, mutual_contact=True)
    client.members = {100: [3], 101: [4], 103: [5]}
    run = new(6)
    send(run)
    assert client.requests == [1, 2, 3, 4, 5]
    assert reasons(run)[5] == ("skipped", "no prior contact")
    assert set(client.asked) == {100, 101, 103}  # never a chat it doesn't administer


def test_only_messages_they_wrote_count(client, send, new):  # noqa: F811
    client.chats[1] = [said("ours", out=True), said("", action="contact signed up")]
    run = new(1)
    send(run)
    assert client.requests == [] and reasons(run) == [("skipped", "no prior contact")]


def test_collected_members_are_not_looked_up_again(client, send, tmp_path):  # noqa: F811
    run = runs.create(tmp_path, "a", "Hi", [Recipient(1), Recipient(2)], collected=[0])
    send(run)
    assert client.requests == [1] and reasons(run)[1] == ("skipped", "no prior contact")


def test_bots_deleted_accounts_and_chats_are_skipped(client, send, new):  # noqa: F811
    client.people = {1: person(1, bot=True), 2: person(2, deleted=True), 3: OTHER}
    run = new(3)
    send(run)
    assert client.requests == [] and [why for _, why in reasons(run)] == ["bot", "deleted account", "not a person"]


def test_when_contact_cant_be_determined_nothing_is_sent(client, send, new):  # noqa: F811
    client.members[101] = errors.ChatAdminRequiredError(None)
    client.members[103] = [2]
    run = new(2)
    send(run)
    assert client.requests == [2]  # known from another chat
    assert reasons(run)[0][0] == "failed" and "ChatAdminRequiredError" in reasons(run)[0][1]


def test_a_timed_limit_during_the_check_is_waited_out(client, send, new):  # noqa: F811
    client.members[100] = wait(600)
    run = new(1)

    async def later(seconds, *args, sleep=telegram.asyncio.sleep):
        client.members[100] = [1]
        await sleep(seconds)

    telegram.asyncio.sleep = later  # undone with the fixture's own patch
    send(run)
    assert client.requests == [1] and 600 in client.slept and states(run) == ["sent"]


def test_a_block_during_the_check_leaves_the_person_waiting(client, send, new):  # noqa: F811
    client.members[100] = FLOOD
    run = new(2)
    with pytest.raises(telegram.Blocked):
        send(run)
    assert client.requests == [] and states(run) == ["waiting", "waiting"]


def test_only_administered_chats_are_offered(client, job, monkeypatch):  # noqa: F811
    assert [i for i, _ in job(telegram.dialogs(*CREDS, "admin"))] == [100, 101, 103]
    assert len(job(telegram.dialogs(*CREDS))) == 5


def test_people_who_wrote_first(client, job):  # noqa: F811
    ann, silent = person(1, "Ann", username="ann"), person(2)
    client.dialogs = [ann, silent, CHANNEL, person(3, bot=True), person(4, deleted=True), person(5, is_self=True),
                      person(777000)]
    client.chats = {n: [said("hello")] for n in (1, 3, 4, 5, 777000)} | {2: [said("ours", out=True)]}
    read = job(telegram.wrote_first(*CREDS))
    assert [(u["id"], u["username"]) for u in read["users"]] == [(1, "ann")] and read["why"] == ""


# ---- opting out ----------------------------------------------------------------------------------------------

@pytest.mark.parametrize("text, stop", [
    ("Stop.", True), ("стоп", True), ("СТОП!!!", True), ("/stop", True), ("Отписаться", True), ("unsubscribe", True),
    ("stop, stop", True), ("I'll stop by tomorrow", False), ("non-stop", False), ("", False), ("👍", False)])
def test_stop_words(text, stop):
    assert is_stop(text) is stop


def test_answering_stop_opts_out_of_every_account(client, send, new, people, tmp_path):  # noqa: F811
    client.people[1] = person(1, username="ann")
    client.chats = {1: [said("ours", out=True), said("Stop."), said("hello")], 2: [said("I'll stop by tomorrow")]}
    run = new(2)
    send(run)
    assert client.requests == [2] and reasons(run)[0] == ("skipped", "opted out")
    [ann] = OptOut(tmp_path / "optout.json").people()
    assert (ann["id"], ann["username"], ann["by"]) == (1, "ann", "reply")

    client.chats[1].insert(0, said("hello again"))  # still out, from another account too, and without a request
    other = new(1, session="b")
    slept = len(client.slept)
    send(other)
    assert reasons(other) == [("skipped", "opted out")] and set(client.slept[slept:]) <= {0}


def test_someone_listed_by_username_stays_out_under_a_new_one(client, send, new, people):  # noqa: F811
    people.add(0, "Ann", "hand")
    client.people[1] = person(1, username="ann")
    client.chats[1] = [said("hello")]
    run = new(1)
    send(run)
    client.people[1] = person(1, username="ann_new")
    again = new(1, session="b")
    send(again)
    assert client.requests == [] and states(run) == states(again) == ["skipped"] and len(people.people()) == 1


def test_a_damaged_list_stops_everything(client, send, new, people, job):  # noqa: F811
    people.path.write_text("{", "utf-8")
    client.chats[1] = [said("hello")]
    run = new(1)
    with pytest.raises(ValueError, match="damaged"):
        send(run)
    with pytest.raises(ValueError, match="damaged"):
        job(telegram.send_many(*CREDS, [Step(Recipient(1), "hi")], print))
    assert client.requests == [] and people.path.read_text("utf-8") == "{"


def test_the_list_itself(people):
    told = []
    people.on_add = told.append
    assert people.add(5_000_000_000, "Ann") and not people.add(5_000_000_000) and not people.add(0, "ANN")
    assert people.add(0, "bob") and len(told) == 2
    assert not people.merge([{"id": 0, "username": "Bob"}]) and people.merge([{"id": 7, "username": "bob"}])
    assert OptOut(people.path).find(7)["username"] == "bob" and len(told) == 2
    people.remove([people.find(7)])
    assert [p["id"] for p in OptOut(people.path).people()] == [5_000_000_000]
    people.replace([{"id": 1}])
    assert json.loads(people.path.read_text("utf-8")) == [{"id": 1, "username": "", "at": 0.0, "by": "hand"}]


def test_a_funnel_drops_whoever_opted_out_and_uses_names(client, tmp_path, people, monkeypatch):
    f = funnel.Funnel("f", [funnel.Step(0, "Hi {first_name}"), funnel.Step(24, "two")])
    path = tmp_path / "f.json"
    funnel.save(path, f, {n: funnel.new_entry(datetime(2020, 1, 1), f) for n in (1, 2)})
    client.people[2] = person(2, "Bob")
    client.chats = {1: [said("стоп")], 2: [said("hello")]}
    texts, send_message = [], client.send_message

    async def noted(user, text):
        texts.append(text)
        return await send_message(user, text)

    client.send_message = noted
    entries = watch(client, path, 3, [])
    assert client.requests == [2] and texts == ["Hi Bob"] and people.find(1)
    assert entries[1]["done"] and not entries[1]["failed"] and entries[1]["step"] == 0 and not entries[2]["done"]
    assert not funnel.enroll(entries, f, 1, datetime.now())


def test_send_due_now_tells_opted_out_from_failed(client, job):  # noqa: F811
    client.chats = {1: [said("stop")], 2: [said("hello")]}
    result = job(telegram.send_many(*CREDS, [Step(Recipient(1), "hi"), Step(Recipient(2), "hi")], print))
    assert result["results"] == [None, True] and (result["sent"], result["failed"]) == (1, 0)


def test_the_opt_out_window(qapp, people, monkeypatch):
    import shiboken6
    from PySide6.QtWidgets import QMainWindow, QMessageBox
    from omnigram.mailing_dialogs import OptOutDialog
    window, pushed = QMainWindow(), []
    window.engine, window.settings_saved = SimpleNamespace(opt_out=people), lambda: pushed.append(1)
    people.add(5_000_000_000, "ann")
    dialog = OptOutDialog(window)
    dialog.new.setText("@bob_1")
    dialog.on_add()
    assert dialog.list.count() == 2 and people.find(0, "bob_1")["by"] == "hand"
    dialog.list.selectAll()
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.Yes)
    dialog.remove.click()
    assert people.people() == [] and dialog.list.count() == 0 and pushed
    shiboken6.delete(window)


# ---- people already messaged ---------------------------------------------------------------------------------

def test_skipping_people_an_earlier_run_reached(client, send, new, tmp_path):  # noqa: F811
    client.chats = {n: [said("hello")] for n in range(1, 6)}
    client.people = {n: person(n, username=f"user{n}") for n in range(1, 6)}
    client.people["user2"] = client.people[2]
    first = new(3)
    send(first)
    new(5, session="b").mark(4, "sent")  # another account's
    everyone = [Recipient(1), Recipient(0, username="user2"), Recipient(3), Recipient(4), Recipient(5)]
    second = runs.create(tmp_path, "a", "Hi", everyone, skip_messaged=True)
    send(second)
    assert client.requests == [1, 2, 3, 4, 5]
    assert reasons(second)[:3] == [("skipped", "already messaged")] * 3
    third = runs.create(tmp_path, "a", "Hi", everyone[:1])  # off: sent again
    send(third)
    assert states(third) == ["sent"]


def test_the_same_person_twice_in_one_list(client, send, tmp_path):  # noqa: F811
    client.people = {5: person(5, username="ann"), "ann": person(5, username="ann")}
    client.chats[5] = [said("hello")]
    run = runs.create(tmp_path, "a", "Hi", [Recipient(5), Recipient(0, username="ann")])
    send(run)
    assert client.requests == [5] and reasons(run)[1] == ("skipped", "already messaged")


# ---- reading members -----------------------------------------------------------------------------------------

@pytest.fixture
def chat(client, job, monkeypatch):  # noqa: F811
    """chat(shown, total, …) -> what parse_participants says about a group like that."""
    def read(shown, total, hidden=False, error=None, entity=OTHER, limit=0):
        class Members:
            def __init__(self):
                self.total = shown

            async def __aiter__(self):
                if error:
                    raise error
                for n in range(shown):
                    yield person(n + 1)

        async def call(self, request):
            assert isinstance(request, functions.channels.GetFullChannelRequest)
            return SimpleNamespace(full_chat=SimpleNamespace(participants_count=total, participants_hidden=hidden))

        async def get_input_entity(peer):
            return types.InputPeerChannel(102, 0)

        monkeypatch.setattr(type(client), "__call__", call)
        client.iter_participants = lambda *a, **k: Members()
        client.get_input_entity, client.people = get_input_entity, {-100102: entity}
        return job(telegram.parse_participants(*CREDS, -100102, limit))
    return read


def test_a_whole_list_and_a_hidden_one(chat):
    assert parser.read_summary(chat(3, 3)) == "Read 3 of 3 members"
    assert parser.read_summary(chat(2, 900, hidden=True)) == \
        "Read 2 of 900 members: Telegram hides this chat's member list"
    assert "Telegram returned no more" in parser.read_summary(chat(3, 900))
    assert chat(3, 900, limit=3)["why"] == ""  # as many as asked for


def test_a_channel_of_someone_else_gives_no_names(chat):
    error = errors.ChatAdminRequiredError(None)
    with pytest.raises(ValueError, match="only a channel's admins can see its subscribers"):
        chat(0, 900, error=error, entity=types.Channel(id=102, title="", photo=None, date=None, broadcast=True))
    with pytest.raises(ValueError, match="hides this chat's member list"):
        chat(0, 900, error=error)


def test_the_module_knows_no_other_stop_words():
    from omnigram import mailing_dialogs
    import inspect
    assert all(word in inspect.getsource(mailing_dialogs.OptOutDialog) for word in optout.STOP_WORDS)
