"""Telethon side. It runs on its own asyncio loop in a daemon thread so the Qt event loop never blocks.

Every public coroutine here opens its own short-lived TelegramClient and takes/returns plain data
(dict/list/str) so window.py never needs to touch a Telethon object off its own thread.
"""
import asyncio
import json
import threading
import time
from collections import Counter
from contextlib import asynccontextmanager
from contextvars import ContextVar
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import unquote, urlsplit

from telethon import TelegramClient, errors, events, functions, types
from telethon.sessions import StringSession
from telethon.tl.types.account import Password

from omnigram import ai, autopilot, broadcast, chat, limits, optout, runs
from omnigram.i18n import tr
from omnigram.templates import render

LOOP = asyncio.new_event_loop()
PROXY_SCHEMES = ("socks5", "socks4", "http")
_LIMIT = asyncio.Semaphore(10)  # ponytail: fixed concurrency, make it a setting if 10 is wrong for someone
SPAMBOT_TIMEOUT = 8  # seconds to wait for @SpamBot's reply
# TelegramClient.connect() sends its first request (GetConfig) and awaits the answer with no deadline, so a
# proxy that accepts the connection but never passes traffic hangs it forever — seen live: a spam check never
# returned and its account stayed "busy" until restart. A healthy connection answers in 1-5 s, even proxied.
CONNECT_TIMEOUT = 15


async def _connect(client: TelegramClient):
    """client.connect(), but give up after CONNECT_TIMEOUT with an error that names the likely cause. Every
    connection goes through here; long jobs are not limited once connected."""
    try:
        async with asyncio.timeout(CONNECT_TIMEOUT):
            await client.connect()
    except TimeoutError:
        await client.disconnect()
        raise TimeoutError(tr("Telegram didn't answer within {} s — is the proxy working?",
                              CONNECT_TIMEOUT)) from None


_STARTED = threading.Event()


def start():
    """Run LOOP in its daemon thread (once; later calls do nothing)."""
    if not _STARTED.is_set():
        _STARTED.set()
        threading.Thread(target=LOOP.run_forever, daemon=True, name="telethon").start()


def parse_proxy(url: str) -> dict | None:
    """'socks5://user:pass@host:port' -> Telethon proxy dict; '' -> None; ValueError if malformed."""
    if not url:
        return None
    u = urlsplit(url)
    if u.scheme not in PROXY_SCHEMES or not u.hostname or not u.port:
        raise ValueError(tr("expected {}://[user:pass@]host:port, got {!r}", '|'.join(PROXY_SCHEMES), url))
    return {"proxy_type": u.scheme, "addr": u.hostname, "port": u.port,  # credentials may be %-encoded
            "username": u.username and unquote(u.username), "password": u.password and unquote(u.password),
            "rdns": True}


@asynccontextmanager
async def _client(session: Path, api_id: int, api_hash: str, proxy: str = ""):
    """Connect (not necessarily authorized) and always disconnect; bounded so a big batch doesn't flood."""
    async with _LIMIT:
        client = TelegramClient(str(session), api_id, api_hash, proxy=parse_proxy(proxy))
        await _connect(client)
        try:
            yield client
        finally:
            await client.disconnect()


class NotAuthorized(Exception):
    """Raised by the functions below when the session is no longer logged in."""


# Telegram refuses what the account does to other people: trying the next person only prolongs it.
BLOCKS = (errors.PeerFloodError, errors.FrozenMethodInvalidError, errors.FrozenParticipantMissingError)
WAITS = (errors.FloodWaitError, errors.FloodPremiumWaitError)  # "not before .seconds"; Telethon sleeps short ones
LONG_WAIT = 300  # s; a job that waits longer than this says so and disconnects meanwhile
RECONNECT = (60, 300, 900)  # s between attempts to connect again after a long wait
PACE: ContextVar = ContextVar("pace", default=None)  # the account's limits.Pace, set by the engine for all it runs


def _pace() -> limits.Pace:
    """This job's Pace; an unlimited one, in memory, when no engine set it. Tasks and event handlers started by the
    job inherit it, so call this before starting any."""
    if PACE.get() is None:
        PACE.set(limits.Pace())
    return PACE.get()


OPT_OUT: ContextVar = ContextVar("opt_out", default=None)  # the optout.OptOut, set by the engine like PACE


def _opt_out() -> optout.OptOut:
    if OPT_OUT.get() is None:
        OPT_OUT.set(optout.OptOut())
    return OPT_OUT.get()


class Blocked(Exception):
    """Telegram blocked the account (BLOCKS). Loops let it through instead of trying their next target."""


def blocked(error: Exception, pace: limits.Pace | None = None) -> Blocked:
    """Record the block (the account rests, and shows as limited) and explain it in terms a user can act on."""
    pace = pace or _pace()
    pace.blocked()
    return Blocked(tr("Telegram, not Omnigram, refuses this account's messages and invites ({}). Wait at least until "
                      "{}: trying earlier can prolong it. @SpamBot tells whether there is a formal limit and when it "
                      "ends", type(error).__name__, limits.when(pace.rest_until(), pace.tz)))


async def _act(action, on_wait=None):
    """Await action(), a request that reaches other people. A block raises Blocked. A timed limit calls
    on_wait(seconds), is waited out, and the action is tried once more; without on_wait it is raised."""
    for last in (False, True):
        try:
            return await action()
        except BLOCKS as e:
            raise blocked(e) from e
        except WAITS as e:
            if on_wait is None:
                raise
            _pace().factor = 2  # slower for the rest of this job
            on_wait(e.seconds)
            await asyncio.sleep(e.seconds)  # also after the last try: the next target must wait too
            if last:
                raise


def _says_wait(emit):
    return lambda seconds: emit(tr("Telegram asks to wait {} s", seconds))


def _refuse_resting(pace: limits.Pace):
    """Starting again too early after a block fails at once, with the time from which it can."""
    if (until := pace.rest_until()) > limits.clock():
        raise ValueError(tr("Telegram blocked this account: nothing can be sent before {}.",
                            limits.when(until, pace.tz)))


async def _turn(client: TelegramClient, pace: limits.Pace, kind: str, emit):
    """Wait until the account may act again: the pause after its last action, and its allowance. Looks at the
    settings again every minute, and holds no connection while it waits long."""
    told, connected = 0.0, client.is_connected()  # not connected: Telethon gave up on a dropped connection
    while (at := pace.ready_at(kind)) > (now := limits.clock()):
        if at - now > LONG_WAIT:
            if abs(at - told) > LONG_WAIT:
                told = at
                emit(tr("waiting for the account's limits, continuing at {}", limits.when(at, pace.tz)))
            if connected:
                await client.disconnect()
                connected = False
        await asyncio.sleep(min(at - now, 60))
    if not connected:
        await _reconnect(client, emit)


async def _reconnect(client: TelegramClient, emit):
    """Connect for a job that should outlast a short outage."""
    for delay in (*RECONNECT, None):  # a proxy that is down for a moment must not end a job of several days
        try:
            await _connect(client)
            break
        except OSError as e:  # ConnectionError and TimeoutError too
            if delay is None:
                raise
            emit(tr("✗ no connection ({}: {}), trying again in {} s", type(e).__name__, e, delay))
            await asyncio.sleep(delay)
    await _authorized(client)


async def allowance(session: Path, api_id: int, api_hash: str, proxy: str) -> dict:
    """What the account has used lately (limits.Ledger's data), read where the account runs. Doesn't connect."""
    return _pace().ledger.read()


def peer_error(peer, error: Exception) -> str:
    """Describe a send failure in terms a user can act on.

    Telethon's "Could not find the input entity" means the account has no access_hash for that user
    (it has never seen them in a dialog, as a contact, or via a resolved number) — the raw message
    sends people to Telethon's docs, so name the three routes that actually work instead.
    """
    if isinstance(error, ValueError) and "Could not find the input entity" in str(error):
        return (tr("the account cannot reach {} — it has never seen that user. Use their @username, "
                   "collect them from a chat (All tools → Parser), or resolve their number with the "
                   "Number checker first", peer))
    return f"{type(error).__name__}: {error}"


async def _authorized(client: TelegramClient):
    if not await client.is_user_authorized():
        raise NotAuthorized(tr("session is not logged in"))


async def check(session: Path, api_id: int, api_hash: str, proxy: str) -> dict:
    """Log in with the session and return the Account fields to update."""
    async with _client(session, api_id, api_hash, proxy) as client:
        try:
            me = await client.get_me() if await client.is_user_authorized() else None
        except errors.UnauthorizedError:  # revoked, deactivated, banned
            me = None
    if me is None:
        return {"status": "dead"}
    return {"status": "active", "name": " ".join(filter(None, [me.first_name, me.last_name])),
            "username": me.username or "", "phone": me.phone or "", "user_id": me.id}


async def login(session: Path, api_id: int, api_hash: str, proxy: str, phone: str, ask) -> dict:
    """Sign in to an existing account by phone number, creating `session`.

    ask(prompt, secret) -> awaitable str | None, answered on the GUI thread; None means the user cancelled.
    Doesn't hold a _LIMIT slot: most of the time goes to waiting for the user to type.
    """
    async def answer(prompt: str, secret: bool = False) -> str:
        reply = await ask(prompt, secret)
        if not reply:
            raise ValueError("cancelled")
        return reply.strip()

    client = TelegramClient(str(session), api_id, api_hash, proxy=parse_proxy(proxy))
    await _connect(client)
    try:
        sent = await client.send_code_request(phone)
        prompt = tr("Login code sent to {} (Telegram app or SMS):", phone)
        while True:
            try:
                await client.sign_in(phone, await answer(prompt), phone_code_hash=sent.phone_code_hash)
                break
            except errors.PhoneCodeInvalidError:
                prompt = tr("Wrong code, try again:")
            except errors.SessionPasswordNeededError:
                prompt = tr("This account has a 2FA password:")
                while True:
                    try:
                        await client.sign_in(password=await answer(prompt, secret=True))
                        break
                    except errors.PasswordHashInvalidError:
                        prompt = tr("Wrong password, try again:")
                break
        me = await client.get_me()
    finally:
        await client.disconnect()
    return {"status": "active", "name": " ".join(filter(None, [me.first_name, me.last_name])),
            "username": me.username or "", "phone": me.phone or phone.lstrip("+"), "user_id": me.id}


async def password_state(session: Path, api_id: int, api_hash: str, proxy: str) -> dict:
    async with _client(session, api_id, api_hash, proxy) as client:
        await _authorized(client)
        info: Password = await client(functions.account.GetPasswordRequest())
        return {"has_password": bool(info.has_password), "hint": info.hint or ""}


async def set_password(session: Path, api_id: int, api_hash: str, proxy: str, current: str, new: str,
                       hint: str = "") -> dict:
    """`current` is required (and must be correct) whenever 2FA is already on; `new=''` removes it."""
    async with _client(session, api_id, api_hash, proxy) as client:
        await _authorized(client)
        if not await client.edit_2fa(current_password=current or None, new_password=new or None, hint=hint):
            raise ValueError(tr("wrong current password, or nothing to change"))
    return await password_state(session, api_id, api_hash, proxy)


async def authorizations(session: Path, api_id: int, api_hash: str, proxy: str) -> list[dict]:
    async with _client(session, api_id, api_hash, proxy) as client:
        await _authorized(client)
        result = await client(functions.account.GetAuthorizationsRequest())
        return [{
            "hash": a.hash, "current": bool(a.current),
            "device": f"{a.device_model} · {a.platform} {a.system_version}",
            "app": f"{a.app_name} {a.app_version}",
            "ip": a.ip, "location": ", ".join(filter(None, [a.country, a.region])),
            "active": a.date_active.strftime("%Y-%m-%d %H:%M") if a.date_active else "",
        } for a in result.authorizations]


async def terminate_authorization(session: Path, api_id: int, api_hash: str, proxy: str, hash_: int):
    async with _client(session, api_id, api_hash, proxy) as client:
        await _authorized(client)
        await client(functions.account.ResetAuthorizationRequest(hash=hash_))


async def terminate_other_authorizations(session: Path, api_id: int, api_hash: str, proxy: str):
    async with _client(session, api_id, api_hash, proxy) as client:
        await _authorized(client)
        await client(functions.auth.ResetAuthorizationsRequest())


async def get_profile(session: Path, api_id: int, api_hash: str, proxy: str) -> dict:
    """The profile as Telegram has it now: first_name, last_name, username, about (bio) — "" when unset."""
    async with _client(session, api_id, api_hash, proxy) as client:
        await _authorized(client)
        me = await client.get_me()
        full = await client(functions.users.GetFullUserRequest(types.InputUserSelf()))
    return {"first_name": me.first_name or "", "last_name": me.last_name or "", "username": me.username or "",
            "about": full.full_user.about or ""}


async def update_profile(session: Path, api_id: int, api_hash: str, proxy: str, **fields) -> dict:
    """fields: any of first_name, last_name, about, username (empty username clears it). Send only what changed:
    Telegram rejects an unchanged username (USERNAME_NOT_MODIFIED) and an omitted field is left as it is."""
    async with _client(session, api_id, api_hash, proxy) as client:
        await _authorized(client)
        username = fields.pop("username", None)
        if fields:
            await client(functions.account.UpdateProfileRequest(**fields))
        if username is not None:
            await client(functions.account.UpdateUsernameRequest(username=username))
        me = await client.get_me()
    return {"name": " ".join(filter(None, [me.first_name, me.last_name])), "username": me.username or ""}


async def check_spam(session: Path, api_id: int, api_hash: str, proxy: str) -> dict:
    """Message @SpamBot and classify its reply. Returns spam='clean'|'limited'|'unknown' plus the raw reply."""
    async with _client(session, api_id, api_hash, proxy) as client:
        await _authorized(client)
        return await _ask_spambot(client)


async def _ask_spambot(client: TelegramClient) -> dict:
    sent = await client.send_message("SpamBot", "/start")
    reply = ""
    for _ in range(SPAMBOT_TIMEOUT):
        await asyncio.sleep(1)
        messages = await client.get_messages("SpamBot", limit=5, min_id=sent.id)  # never an older check's answer
        if reply := next((m.text for m in messages if not m.out and m.text), ""):
            break
    if not reply:
        return {"spam": "unknown", "spam_detail": tr("no reply from @SpamBot")}
    verdict = spam_verdict(reply)
    if verdict == "clean":  # only a clean answer spares the next broadcast its check
        _pace().ledger.note("checked")
    return {"spam": verdict, "spam_detail": reply.splitlines()[0][:200]}


async def _check_first(client: TelegramClient, pace: limits.Pace, emit):
    """The check before a broadcast: raises when @SpamBot doesn't clear the account. No clear answer only stops an
    account that was blocked since the last clean one."""
    if not pace.must_check():
        return
    after_block = pace.unchecked_block()
    result = await _ask_spambot(client)
    pace.on_spam(result)
    if result["spam"] == "limited":
        raise ValueError(tr("not started: @SpamBot says this account is limited: {}", result["spam_detail"]))
    if result["spam"] == "unknown" and after_block:
        raise ValueError(tr("not started: this account was blocked and @SpamBot gave no clear answer: {} If it says the "
                            "account is free, switch the check off on the Limits page", result["spam_detail"]))
    emit(tr("@SpamBot: {}", result["spam_detail"]))


def spam_verdict(reply: str) -> str:
    """@SpamBot answers in the account's language. Only wording we know counts; the rest is 'unknown', never a guess.
    shortcut: English only, add other languages here from real answers (tests/test_e2e.py prints the account's)."""
    reply = reply.lower()
    if "good news" in reply or "no limits" in reply:
        return "clean"
    return "limited" if "limited" in reply else "unknown"


# ---- chats the account is in ----------------------------------------------------------------------

def _kind(entity) -> str:
    if isinstance(entity, types.User):
        return "bot" if entity.bot else "user"
    return "channel" if getattr(entity, "broadcast", False) else "group"


def _can(entity, right: str) -> bool:
    """Creator, or an admin holding `right` (a ChatAdminRights field such as 'post_messages')."""
    return bool(getattr(entity, "creator", False) or getattr(getattr(entity, "admin_rights", None), right, False))


def _administered(entity) -> bool:
    """A group or channel this account created or is an admin of."""
    return (isinstance(entity, (types.Channel, types.Chat)) and not entity.left
            and not getattr(entity, "deactivated", False) and bool(entity.creator or entity.admin_rights))


def _label(dialog) -> str:
    unread = tr("  ·  {} unread", dialog.unread_count) if dialog.unread_count else ""
    return f"[{tr(_kind(dialog.entity))}] {dialog.name or dialog.id}{unread}"


async def _pick(client: TelegramClient, ids) -> list:
    """The account's dialogs whose (marked) id is in `ids`; iterating also re-caches their entities."""
    return [d async for d in client.iter_dialogs() if d.id in ids]


async def dialogs(session: Path, api_id: int, api_hash: str, proxy: str, right: str = "") -> list[tuple[int, str]]:
    """(id, label) for every chat, or only those where the account is creator/admin with `right` ("admin" = any)."""
    async with _client(session, api_id, api_hash, proxy) as client:
        await _authorized(client)
        return [(d.id, _label(d)) async for d in client.iter_dialogs()
                if not right or (_administered(d.entity) if right == "admin" else _can(d.entity, right))]


async def leave(session: Path, api_id: int, api_hash: str, proxy: str, ids: list[int]) -> int:
    """Leave groups/channels and delete private chats (for this account only)."""
    async with _client(session, api_id, api_hash, proxy) as client:
        await _authorized(client)
        chosen = await _pick(client, ids)
        for d in chosen:
            await d.delete()
        return len(chosen)


async def join_requests(session: Path, api_id: int, api_hash: str, proxy: str) -> list[tuple[int, str]]:
    """Chats where the account may approve join requests and some are pending."""
    async with _client(session, api_id, api_hash, proxy) as client:
        await _authorized(client)
        found = []
        async for d in client.iter_dialogs():
            if not isinstance(d.entity, (types.Channel, types.Chat)) or not _can(d.entity, "invite_users"):
                continue
            try:
                full = await client(functions.channels.GetFullChannelRequest(d.entity)
                                    if isinstance(d.entity, types.Channel)
                                    else functions.messages.GetFullChatRequest(d.entity.id))
            except errors.RPCError:
                continue
            if pending := full.full_chat.requests_pending:
                found.append((d.id, tr("[{}] {}  ·  {} pending", tr(_kind(d.entity)), d.name, pending)))
        return found


async def resolve_join_requests(session: Path, api_id: int, api_hash: str, proxy: str, ids: list[int],
                                approve: bool) -> int:
    async with _client(session, api_id, api_hash, proxy) as client:
        await _authorized(client)
        chosen = await _pick(client, ids)
        for d in chosen:
            await client(functions.messages.HideAllChatJoinRequestsRequest(peer=d.input_entity, approved=approve))
        return len(chosen)


async def dump(session: Path, api_id: int, api_hash: str, proxy: str, ids: list[int], folder: str) -> int:
    """Write each chat's full message history to <folder>/<chat id>.json; returns the message count."""
    async with _client(session, api_id, api_hash, proxy) as client:
        await _authorized(client)
        total = 0
        for d in await _pick(client, ids):
            messages = [{
                "id": m.id, "date": m.date.isoformat(), "sender_id": m.sender_id, "reply_to": m.reply_to_msg_id,
                "text": m.message or "", "media": type(m.media).__name__ if m.media else None,
            } async for m in client.iter_messages(d.entity)]
            data = {"chat_id": d.id, "title": d.name, "kind": _kind(d.entity), "messages": messages}
            (Path(folder) / f"{d.id}.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), "utf-8")
            total += len(messages)
        return total


async def schedule_post(session: Path, api_id: int, api_hash: str, proxy: str, chat_id: int, text: str,
                        when: datetime):
    """Hand the post to Telegram's own scheduled-messages queue; it is sent even if Omnigram is closed."""
    async with _client(session, api_id, api_hash, proxy) as client:
        await _authorized(client)
        chosen = await _pick(client, [chat_id])
        if not chosen:
            raise ValueError(tr("chat not found"))
        await client.send_message(chosen[0].entity, text, schedule=when)


async def create_chat(session: Path, api_id: int, api_hash: str, proxy: str, title: str, about: str,
                      channel: bool) -> str:
    async with _client(session, api_id, api_hash, proxy) as client:
        await _authorized(client)
        await client(functions.channels.CreateChannelRequest(title=title, about=about, broadcast=channel,
                                                             megagroup=not channel))
        return title


async def search_public(session: Path, api_id: int, api_hash: str, proxy: str, query: str) -> list[str]:
    """Telegram's global search for public groups/channels, as display lines."""
    async with _client(session, api_id, api_hash, proxy) as client:
        await _authorized(client)
        found = await client(functions.contacts.SearchRequest(q=query, limit=50))
        return [tr("[{}] {}  ·  @{}  ·  {} members", tr(_kind(c)), c.title, c.username or '—',
                   c.participants_count or '?')
                for c in found.chats if isinstance(c, types.Channel)]


# ---- read-only account info ----------------------------------------------------------------------

async def _stars(client: TelegramClient) -> int:
    status = await client(functions.payments.GetStarsStatusRequest(peer=types.InputPeerSelf()))
    return status.balance.amount


async def account_stats(session: Path, api_id: int, api_hash: str, proxy: str) -> dict:
    async with _client(session, api_id, api_hash, proxy) as client:
        await _authorized(client)
        me = await client.get_me()
        kinds, unread = Counter(), 0
        async for d in client.iter_dialogs():
            kinds[_kind(d.entity)] += 1
            unread += d.unread_count
        contacts = await client(functions.contacts.GetContactsRequest(hash=0))
        return {tr("User id"): me.id, tr("Premium"): tr("yes") if me.premium else tr("no"),
                tr("Private chats"): kinds["user"],
                tr("Bots"): kinds["bot"], tr("Groups"): kinds["group"], tr("Channels"): kinds["channel"],
                tr("Unread messages"): unread, tr("Contacts"): len(contacts.users), tr("Stars"): await _stars(client)}


async def stars_and_gifts(session: Path, api_id: int, api_hash: str, proxy: str) -> dict:
    """Read-only: star balance and the gifts on the profile. Nothing here spends, converts or transfers."""
    async with _client(session, api_id, api_hash, proxy) as client:
        await _authorized(client)
        saved = await client(functions.payments.GetSavedStarGiftsRequest(peer=types.InputPeerSelf(), offset="",
                                                                          limit=100))
        gifts = []
        for g in saved.gifts:
            gift = g.gift
            name = (f"{gift.title} #{gift.num}" if isinstance(gift, types.StarGiftUnique)
                    else gift.title or tr("gift {}", gift.id))
            worth = f"  ·  {gift.stars}★" if getattr(gift, "stars", None) else ""
            gifts.append(f"{g.date:%Y-%m-%d}  {name}{worth}")
        return {"stars": await _stars(client), "gifts": gifts}


# ---- long-running listeners -----------------------------------------------------------------------

def words(text: str) -> list[str]:
    """'Foo, bar ,, baz' -> ['foo', 'bar', 'baz']"""
    return [w.strip().lower() for w in text.split(",") if w.strip()]


def first_hit(needles: list[str], text: str) -> str | None:
    text = text.lower()
    return next((n for n in needles if n in text), None)


TELEGRAM_SERVICE = 777000  # login codes and notices; never auto-reply to it


async def listen(session: Path, api_id: int, api_hash: str, proxy: str, keywords: list[str], away: str,
                 banned: list[str], emit, first_dm: str = ""):
    """Stay connected until cancelled. emit(str) is called on this loop's thread for each log line.

    keywords: report incoming messages containing any of them. away: reply once per person to private
    messages. banned: delete group messages containing any of them where the account may delete.
    first_dm: template sent instead of `away` to each person's *first* private message (the "link on
    first DM"). AI replies are the AI autopilot's job (run_autopilot), not the listener's.
    Deliberately bypasses _LIMIT: a listener holding a slot forever would starve checks.
    """
    pace = _pace()
    client = TelegramClient(str(session), api_id, api_hash, proxy=parse_proxy(proxy))
    await _connect(client)
    try:
        await _authorized(client)
        replied: set[int] = set()

        async def on_message(event):
            text = event.raw_text or ""
            if hit := first_hit(keywords, text):
                chat = await event.get_chat()
                emit(tr("keyword '{}' in {}: {}", hit, getattr(chat, 'title', None) or tr('private chat'), text[:120]))
            if (away or first_dm) and event.is_private and event.sender_id not in replied \
                    and limits.clock() >= pace.rest_until():
                sender = await event.get_sender()
                if not getattr(sender, "bot", False) and event.sender_id != TELEGRAM_SERVICE:
                    replied.add(event.sender_id)
                    context = {"first_name": getattr(sender, "first_name", "") or "",
                               "last_name": getattr(sender, "last_name", "") or "",
                               "name": " ".join(filter(None, [getattr(sender, "first_name", None),
                                                              getattr(sender, "last_name", None)])),
                               "username": getattr(sender, "username", "") or "", "text": text}
                    try:
                        if first_dm:
                            answer = render(first_dm, context)
                        else:
                            answer = render(away, context)
                        await _act(lambda: event.reply(answer), _says_wait(emit))
                        emit(tr("auto-replied to {}", context['name'] or event.sender_id))
                    except Blocked as e:
                        emit(f"✗ {e}")
                    except Exception as e:
                        emit(tr("✗ auto-reply to {}: {}: {}", context['name'] or event.sender_id,
                                type(e).__name__, e))
            if event.is_group and (hit := first_hit(banned, text)):
                chat = await event.get_chat()
                if _can(chat, "delete_messages"):
                    await event.delete()
                    emit(tr("deleted a message with '{}' in {}", hit, chat.title))

        client.add_event_handler(on_message, events.NewMessage(incoming=True))
        emit(tr("listening"))
        await client.run_until_disconnected()
    finally:
        await client.disconnect()


async def status_bot(api_id: int, api_hash: str, token: str, owner: int, answer, proxy: str = ""):
    """Bot that answers /start, /stats, /check from `owner` only; everyone else is ignored.

    answer(command) -> awaitable str, computed on the GUI thread. The bot session lives in memory only.
    `proxy` "" connects from the user's own IP; the caller must have had the user confirm that.
    """
    client = TelegramClient(StringSession(), api_id, api_hash, proxy=parse_proxy(proxy))
    await _connect(client)
    try:
        await client.sign_in(bot_token=token)

        async def on_command(event):
            await event.reply(await answer(event.pattern_match.group(1)))

        only_owner = events.NewMessage(from_users=types.PeerUser(owner), pattern=r"^/(start|stats|check)\b")
        client.add_event_handler(on_command, only_owner)
        await client.run_until_disconnected()
    finally:
        await client.disconnect()


# ---- mailing: broadcast, scheduling, auto-posting --------------------------------------------------

async def send_many(session: Path, api_id: int, api_hash: str, proxy: str, steps, emit) -> dict:
    """Send a few messages (list[broadcast.Step]) at the account's Pace, for a caller that waits for the answer: a
    funnel's "Send due now". One bad recipient never ends it; a block or a used-up allowance does.
    Returns the "sent" and "failed" counts, "results" (per step tried: True, False, or None = opted out) and "until"
    (when more can be sent, 0 = all done). A broadcast is run_broadcast.
    """
    done: list[bool | None] = []
    pace, until = _pace(), 0.0
    _opt_out().people()  # a damaged list raises here, instead of counting as a failure of every person
    client = TelegramClient(str(session), api_id, api_hash, proxy=parse_proxy(proxy))
    await _connect(client)
    try:
        await _authorized(client)
        for step in steps:
            if (at := pace.allowed_at("send")) > limits.clock():
                until = at
                emit(tr("waiting for the account's limits, continuing at {}", limits.when(until, pace.tz)))
                break
            await _turn(client, pace, "send", emit)
            label = runs.label(step.recipient)
            try:
                sent = await _act(lambda: _send_unless_out(client, step.recipient.username or step.recipient.id,
                                                           step.text), _says_wait(emit))
                done.append(True if sent else None)
                pace.tried("send", int(sent))
                emit(tr("sent to {}", label) if sent else tr("skipped {}: {}", label, tr("opted out")))
            except Blocked as e:
                emit(f"✗ {e}")
                until = pace.rest_until()
                break
            except Exception as e:
                done.append(False)
                pace.tried("send", 0)
                emit(tr("failed for {}: {}", label, peer_error(label, e)))
    finally:
        await client.disconnect()
    return {"sent": done.count(True), "failed": done.count(False), "results": done, "until": until}


async def run_broadcast(session: Path, api_id: int, api_hash: str, proxy: str, path, emit, watch) -> str:
    """Send a saved run (runs.py) to everyone still waiting in it, at the account's Pace. Started again after a stop,
    a block or a restart, it goes on where it was. Every result is in the run's file before the next person's turn;
    watch(payload) also gets each. Returns the totals."""
    run, pace = runs.load(Path(path)), _pace()
    run.watch, run.hide = watch, urlsplit(proxy).hostname or ""

    def say(text: str):
        run.note(text)
        emit(text)

    client = TelegramClient(str(session), api_id, api_hash, proxy=parse_proxy(proxy))
    try:
        for i in run.interrupted():
            run.mark(i, "unclear", tr("Omnigram closed while sending"))
        run.set_state("running")
        _refuse_resting(pace)
        await _reconnect(client, say)
        await _check_first(client, pace, say)
        audience = _Audience(client, run, await asyncio.to_thread(runs.messaged, run))
        for i in run.waiting():
            if why := audience.refused(run.recipients[i].id, run.recipients[i].username):  # known without asking
                run.mark(i, "skipped", why)
                await asyncio.sleep(0)
                continue
            await _turn(client, pace, "send", say)
            await _send_one(client, pace, run, i, audience, emit)
        run.set_state("finished")
    except asyncio.CancelledError:
        run.set_state("stopped")
        raise
    except Exception as e:
        until = pace.rest_until()
        if until > limits.clock():
            run.set_state("blocked", str(e), until)
        else:
            run.set_state("failed", f"{type(e).__name__}: {e}")
        raise
    finally:
        await client.disconnect()
    return run.summary()


async def _send_one(client: TelegramClient, pace: limits.Pace, run: runs.Run, i: int, audience: "_Audience", emit):
    """One person of a run. "sending" is on the disk before the request leaves; Telegram's refusal to act now takes it
    back, and whatever else interrupts it leaves the person "unclear", never to be tried again."""
    label = runs.label(run.recipients[i])

    def on_wait(seconds: int):
        if run.interrupted():
            run.mark(i, "waiting")
        run.waited(seconds)
        _says_wait(emit)(seconds)

    def failed(e: Exception):
        run.mark(i, "failed", peer_error(label, e))
        pace.tried("send", 0)
        emit(tr("failed for {}: {}", label, peer_error(label, e)))

    try:
        user, why = await _act(lambda: audience.admit(i), on_wait)
    except (Blocked, errors.UnauthorizedError):
        raise
    except Exception as e:  # not known whether they may be messaged: they aren't
        return failed(e)
    if why:
        run.mark(i, "skipped", why)
        pace.tried("send", 0)  # the look at them was a request too
        return emit(tr("skipped {}: {}", label, why))
    text = render(run.template, _context(user))

    async def send():
        run.mark(i, "sending", user_id=user.id)
        await client.send_message(user, text)

    try:
        await _act(send, on_wait)
    except asyncio.CancelledError:
        if run.interrupted():
            run.mark(i, "unclear", tr("stopped while sending"))
        raise
    except (Blocked, errors.UnauthorizedError):  # about the account, not this person
        run.mark(i, "waiting")
        raise
    except OSError as e:  # the connection broke: Telegram may have the message
        run.mark(i, "unclear", f"{type(e).__name__}: {e}")
        pace.tried("send")
        emit(tr("not clear whether {} got the message: {}", label, e))
    except Exception as e:
        return failed(e)
    else:
        run.mark(i, "sent")
        pace.tried("send")
        emit(tr("sent to {}", label))
    audience.messaged |= {user.id}


class _Audience:
    """Who a broadcast may write to: people who have something to do with the account, and didn't opt out. Everyone is
    looked at just before their turn, so an answer that came an hour ago counts."""

    def __init__(self, client: TelegramClient, run: runs.Run, messaged: set):
        self.client, self.run, self.messaged = client, run, messaged
        self._own: tuple[list, set[int]] | None = None

    def refused(self, user_id: int, username: str) -> str:
        """Why not, as far as that is known without a request ('' = nothing against it)."""
        if _opt_out().find(user_id, username):
            _opted_out_as(user_id, username)
            return tr("opted out")
        if user_id in self.messaged or (username or "").lower() in self.messaged:
            return tr("already messaged")
        return ""

    async def admit(self, i: int) -> tuple[types.User, str]:
        """(the person, why they are skipped or '')"""
        recipient = self.run.recipients[i]
        user = await self.client.get_entity(recipient.username or recipient.id)
        if not isinstance(user, types.User) or user.id == TELEGRAM_SERVICE:
            return user, tr("not a person")
        if user.bot:
            return user, tr("bot")
        if user.deleted:
            return user, tr("deleted account")
        if why := self.refused(user.id, user.username):
            return user, why
        if user.is_self:
            return user, ""
        latest = await _latest_from(self.client, user)
        if _opted_out(user, latest):
            return user, tr("opted out")
        if latest is not None or user.mutual_contact or i in self.run.collected or await self._in_own_chat(user):
            return user, ""
        return user, tr("no prior contact")

    async def _in_own_chat(self, user: types.User) -> bool:
        """Is `user` in a group or channel this account administers? A chat that can't tell makes a "no" an error."""
        if self._own is None:
            channels, members = [], set()
            async for d in self.client.iter_dialogs():
                if not _administered(d.entity):
                    continue
                if isinstance(d.entity, types.Channel):
                    channels.append(d.entity)
                else:
                    full = await self.client(functions.messages.GetFullChatRequest(d.entity.id))
                    members |= {p.user_id for p in getattr(full.full_chat.participants, "participants", [])}
            self._own = channels, members
        channels, members = self._own
        if user.id in members:
            return True
        unknown = None
        for channel in channels:
            try:
                found = await self.client(functions.channels.GetParticipantRequest(channel, user))
            except errors.UserNotParticipantError:
                continue
            except (*BLOCKS, *WAITS, errors.UnauthorizedError):
                raise
            except errors.RPCError as e:
                unknown = e
                continue
            if not isinstance(found.participant, (types.ChannelParticipantLeft, types.ChannelParticipantBanned)):
                return True
        if unknown:
            raise unknown
        return False


async def _latest_from(client: TelegramClient, user) -> str | None:
    """The latest message `user` wrote in their private chat with the account ("" = one without text), None if they
    never did. Not get_messages(from_user=…): in a private chat Telethon gives up when the newest message is ours.
    shortcut: looks at the last 100 messages; an answer older than 100 of ours counts as none."""
    for message in await client.get_messages(user, limit=100):
        if not message.out and getattr(message, "action", None) is None:  # "… joined Telegram" isn't from them
            return message.message or ""
    return None


def _opted_out(user, latest: str | None) -> bool:
    """On the opt-out list, or asking to be: their latest message is just a stop word."""
    username = getattr(user, "username", None) or ""
    if not _opt_out().find(user.id, username) and not optout.is_stop(latest or ""):
        return False
    _opted_out_as(user.id, username)
    return True


def _opted_out_as(user_id: int, username: str):
    """Put them on the list; for someone listed by username only, remember the id: a username can change."""
    _opt_out().add(user_id, username or "")


async def _send_unless_out(client: TelegramClient, who: int | str, text: str) -> bool:
    """Send `who` a funnel's message, with their name filled in; False when they opted out."""
    user = await client.get_entity(who)
    if not getattr(user, "is_self", False) and _opted_out(user, await _latest_from(client, user)):
        return False
    await client.send_message(user, render(text, _context(user)))
    return True


def _context(user) -> dict:
    """What a template can say about a Telethon User."""
    return broadcast.recipients_from_users([user])[0].context


async def wrote_first(session: Path, api_id: int, api_hash: str, proxy: str) -> dict:
    """The people whose private chat with the account has a message from them, as parse_participants returns them."""
    users = []
    async with _client(session, api_id, api_hash, proxy) as client:
        await _authorized(client)
        async for d in client.iter_dialogs():
            u = d.entity
            if not isinstance(u, types.User) or u.bot or u.deleted or u.is_self or u.id == TELEGRAM_SERVICE:
                continue
            if await _latest_from(client, u) is not None:
                users.append(_user_row(u))
    return {"users": users, "total": len(users), "why": ""}


async def schedule_series(session: Path, api_id: int, api_hash: str, proxy: str, chat_id: int, texts: list[str],
                          first: datetime, interval_hours: float) -> int:
    """Queue a series of posts into Telegram's own scheduled-message queue (auto-posting).

    Telegram delivers them even if Omnigram is closed; nothing keeps running here.
    """
    async with _client(session, api_id, api_hash, proxy) as client:
        await _authorized(client)
        chosen = await _pick(client, [chat_id])
        if not chosen:
            raise ValueError(tr("chat not found"))
        for i, text in enumerate(texts):
            await client.send_message(chosen[0].entity, render(text), schedule=first + timedelta(hours=interval_hours * i))
    return len(texts)


async def post_now(session: Path, api_id: int, api_hash: str, proxy: str, chat_id: int, text: str) -> str:
    """Send one post to a chat right now (mailing → send/publish)."""
    async with _client(session, api_id, api_hash, proxy) as client:
        await _authorized(client)
        chosen = await _pick(client, [chat_id])
        if not chosen:
            raise ValueError(tr("chat not found"))
        await client.send_message(chosen[0].entity, render(text))
    return text


# ---- comments & reactions -------------------------------------------------------------------------

async def react(session: Path, api_id: int, api_hash: str, proxy: str, chat_id: int, message_ids: list[int],
                emoji: str) -> int:
    """Set one emoji reaction on each given message, as this account (its own normal reaction)."""
    done = 0
    async with _client(session, api_id, api_hash, proxy) as client:
        await _authorized(client)
        peer = await client.get_input_entity(chat_id)
        for mid in message_ids:
            await _act(lambda: client(functions.messages.SendReactionRequest(
                peer=peer, msg_id=mid, reaction=[types.ReactionEmoji(emoticon=emoji)])))
            done += 1
    return done


async def comment_latest(session: Path, api_id: int, api_hash: str, proxy: str, chat_id: int, texts: list[str],
                         limit: int = 5) -> int:
    """Comment on the newest posts of a channel, through its linked discussion group.

    The account must be able to comment (member of the discussion group); otherwise Telegram
    rejects each comment and the error is surfaced.
    """
    async with _client(session, api_id, api_hash, proxy) as client:
        await _authorized(client)
        entity = await client.get_entity(chat_id)
        full = await client(functions.channels.GetFullChannelRequest(entity))
        if not full.full_chat.linked_chat_id:
            raise ValueError(tr("this channel has no discussion group to comment in"))
        posts = [m async for m in client.iter_messages(entity, limit=limit) if m.message]
        n = 0
        for i, post in enumerate(reversed(posts)):
            await _act(lambda: client.send_message(full.full_chat.linked_chat_id, render(texts[i % len(texts)]),
                                                   comment_to=post.id))
            n += 1
        return n


async def watch_react(session: Path, api_id: int, api_hash: str, proxy: str, chat_ids: list[int],
                      comment_texts: list[str], reaction: str, emit):
    """Long-runner: react to (and optionally comment on) every new post or message in watched chats.

    Channels: apply `reaction`, and when `comment_texts` is set also comment through the linked
    discussion group. Groups: apply `reaction` only. Cancellable exactly like telegram.listen.
    """
    client = TelegramClient(str(session), api_id, api_hash, proxy=parse_proxy(proxy))
    await _connect(client)
    try:
        await _authorized(client)
        chats = [await client.get_input_entity(c) for c in chat_ids] if chat_ids else None
        block = asyncio.get_running_loop().create_future()  # set by a handler, which can't end the job itself
        _pace()

        async def on_new(event):
            if block.done():
                return
            chat = await event.get_chat()
            name = getattr(chat, "title", None) or tr("chat")
            try:
                if reaction:
                    await _act(lambda: event.message.react(reaction), _says_wait(emit))
                    emit(tr("reacted {} in {}", reaction, name))
                if comment_texts and getattr(chat, "broadcast", False):
                    full = await client(functions.channels.GetFullChannelRequest(chat))
                    if full.full_chat.linked_chat_id:
                        text = render(comment_texts[event.message.id % len(comment_texts)], {"channel": name})
                        await _act(lambda: client.send_message(full.full_chat.linked_chat_id, text,
                                                               comment_to=event.message.id), _says_wait(emit))
                        emit(tr("commented on {} post {}", name, event.message.id))
            except Blocked as e:
                if not block.done():
                    block.set_result(e)
            except Exception as e:
                emit(f"✗ {name}: {type(e).__name__}: {e}")

        client.add_event_handler(on_new, events.NewMessage(chats=chats))
        emit(tr("watching for new posts"))
        connection = asyncio.ensure_future(client.run_until_disconnected())
        try:
            await asyncio.wait({connection, block}, return_when=asyncio.FIRST_COMPLETED)
            if block.done():
                raise block.result()
            await connection
        finally:
            connection.cancel()
    finally:
        await client.disconnect()


# ---- audience: parser, number checker -------------------------------------------------------------

READ_PAGE = 200  # members per request, Telegram's maximum


def _user_row(u) -> dict:
    """A Telethon User as plain data: omnigram.broadcast.Recipient's fields, bot and deleted."""
    return {"id": u.id, "first_name": u.first_name or "", "last_name": u.last_name or "", "username": u.username or "",
            "phone": u.phone or "", "bot": bool(getattr(u, "bot", False)), "deleted": bool(getattr(u, "deleted", False))}


async def parse_participants(session: Path, api_id: int, api_hash: str, proxy: str, chat_id: int,
                             limit: int = 0, search: str = "") -> dict:
    """Fetch a chat's participants: {"users": _user_row dicts, "total": members in the chat (with `search`: found),
    "why": why there are fewer than asked for, '' if there aren't}.

    Reading a chat's participants is a normal read. A list Telegram doesn't show is reported, never worked around
    (no collecting of people from messages, reactions or comments).
    """
    pace = _pace()
    left = pace.left("read")[0]
    if not left:
        raise ValueError(tr("the reading limit is used up: more members can be read from {}",
                            limits.when(pace.allowed_at("read"), pace.tz)))
    most = min(limit or left, left)
    users: list[dict] = []
    async with _client(session, api_id, api_hash, proxy) as client:
        await _authorized(client)
        members = client.iter_participants(chat_id, limit=most, search=search)
        try:
            async for u in members:
                users.append(_user_row(u))
                if len(users) % READ_PAGE == 0:
                    pace.tried("read", READ_PAGE)
                    await asyncio.sleep(max(0.0, pace.pauses["read"] - limits.clock()))
        except errors.ChatAdminRequiredError:
            if getattr(await client.get_entity(chat_id), "broadcast", False):
                raise ValueError(tr("only a channel's admins can see its subscribers")) from None
            raise ValueError(tr("Telegram hides this chat's member list")) from None
        finally:
            if rest := len(users) % READ_PAGE:
                pace.tried("read", rest)
        total, why = members.total or len(users), ""
        if len(users) >= most:
            if most != limit and total > len(users):
                why = tr("the reading limit was reached, more can be read from {}",
                         limits.when(pace.allowed_at("read"), pace.tz))
        elif not search:
            total, why = await _why_incomplete(client, chat_id, len(users), total)
    return {"users": users, "total": len(users) if search and not why else total, "why": why}


async def _why_incomplete(client: TelegramClient, chat_id: int, read: int, total: int) -> tuple[int, str]:
    """(members in the chat, why Telegram gave only `read` of them): a hidden list comes back short, not as an error."""
    peer = await client.get_input_entity(chat_id)
    hidden = not read
    if isinstance(peer, types.InputPeerChannel):
        full = (await client(functions.channels.GetFullChannelRequest(peer))).full_chat
        total, hidden = full.participants_count or total, hidden or bool(full.participants_hidden)
    if read >= total and read:
        return total, ""
    return total, (tr("Telegram hides this chat's member list") if hidden else tr("Telegram returned no more"))


def _phone_contact(client_id: int, number: str) -> types.InputPhoneContact:
    """The contact Telegram needs to answer "is this number on Telegram" — the name is never used."""
    return types.InputPhoneContact(client_id=client_id, phone=number.lstrip("+"), first_name="Omnigram",
                                   last_name="check")


async def check_numbers(session: Path, api_id: int, api_hash: str, proxy: str, numbers: list[str]) -> list[dict]:
    """Which of `numbers` are on Telegram.

    Imports them as contacts, reads which resolved to real users, then deletes the contacts again.
    The account's own number is reported without importing: Telegram turns it into a *self* contact
    that it reports as deleted but keeps forever (found live), so importing it litters the contact
    list. Telegram asks to retry some numbers once; a second pass covers those.
    """
    async with _client(session, api_id, api_hash, proxy) as client:
        await _authorized(client)
        me = await client.get_me()
        own = (me.phone or "").lstrip("+")
        by_client: dict[int, int] = {}
        users: dict[int, object] = {}
        retried: set[int] = set()
        pending = [_phone_contact(i, n) for i, n in enumerate(numbers) if n.lstrip("+") != own]
        for _ in range(2):  # the second pass covers retry_contacts (Telegram's own ask)
            if not pending:
                break
            result = await client(functions.contacts.ImportContactsRequest(contacts=pending))
            for c in result.imported:
                by_client[c.client_id] = c.user_id
            for u in result.users:
                users[u.id] = u
            pending = [_phone_contact(cid, numbers[cid]) for cid in result.retry_contacts if cid not in retried]
            retried.update(result.retry_contacts)
        rows = []
        for i, n in enumerate(numbers):
            if n.lstrip("+") == own:
                rows.append({"phone": n, "registered": True, "id": me.id, "username": me.username or "",
                             "name": " ".join(filter(None, [me.first_name, me.last_name])), "retry": False,
                             "self": True})
                continue
            u = users.get(by_client.get(i, 0))
            rows.append({"phone": n, "registered": u is not None, "id": getattr(u, "id", 0),
                         "username": (getattr(u, "username", "") or "") if u else "",
                         "name": " ".join(filter(None, [getattr(u, "first_name", ""), getattr(u, "last_name", "")]))
                         if u else "", "retry": i in retried, "self": False})
        if users:
            try:
                await client(functions.contacts.DeleteContactsRequest(id=list(users.values())))
            except errors.RPCError:
                pass  # a leftover contact is harmless; never fail the check over cleanup
        return rows


# ---- promotion: inviter, joining, boosting, story views -------------------------------------------

async def invite_users(session: Path, api_id: int, api_hash: str, proxy: str, chat_id: int, user_ids: list[int],
                       emit) -> dict:
    """Invite users to a group/channel this account administers, at the account's Pace; one result line per user.
    Its own client, not _client: waiting for the allowance must not hold one of _LIMIT's slots."""
    invited, failed = 0, 0
    pace = _pace()
    _refuse_resting(pace)
    client = TelegramClient(str(session), api_id, api_hash, proxy=parse_proxy(proxy))
    await _connect(client)
    try:
        await _authorized(client)
        channel = await client.get_input_entity(chat_id)

        async def invite(uid):
            user = await client.get_input_entity(uid)
            await client(functions.channels.InviteToChannelRequest(channel=channel, users=[user]))

        for uid in user_ids:
            await _turn(client, pace, "invite", emit)
            try:
                await _act(lambda: invite(uid), _says_wait(emit))
                invited += 1
                pace.tried("invite")
                emit(tr("invited {}", uid))
            except Blocked:
                emit(tr("stopped: {} invited, {} not invited", invited, len(user_ids) - invited))
                raise
            except Exception as e:
                failed += 1
                pace.tried("invite", 0)
                emit(f"✗ {uid}: {type(e).__name__}: {e}")
    finally:
        await client.disconnect()
    return {"invited": invited, "failed": failed}


async def join(session: Path, api_id: int, api_hash: str, proxy: str, link: str) -> str:
    """Join a chat by @username, t.me link, or +hash invite link; returns the chat title."""
    async with _client(session, api_id, api_hash, proxy) as client:
        await _authorized(client)
        link = (link or "").strip()
        if not link:
            raise ValueError(tr("empty link"))
        try:
            if "joinchat/" in link or link.startswith("+"):
                hash_ = link.split("joinchat/")[-1].lstrip("+").strip("/")
                result = await client(functions.messages.ImportChatInviteRequest(hash_))
            else:
                target = link.rstrip("/").split("/")[-1] if "t.me/" in link else link.lstrip("@")
                result = await client(functions.channels.JoinChannelRequest(channel=target))
        except errors.UserAlreadyParticipantError:
            return tr("already a member of {}", link)
        chat = result.chats[0]
        return getattr(chat, "title", "") or str(chat.id)


async def boost(session: Path, api_id: int, api_hash: str, proxy: str, chat_id: int) -> str:
    """Apply one premium boost slot to a channel (needs a Premium account that may boost it)."""
    async with _client(session, api_id, api_hash, proxy) as client:
        await _authorized(client)
        channel = await client.get_input_entity(chat_id)
        if not hasattr(functions, "premium"):
            raise ValueError(tr("this Telethon version does not expose the premium boost call"))
        result = await client(functions.premium.ApplyBoostRequest(peer=channel, slot=0))
        boosted = getattr(result, "chats", None) or []
        return getattr(boosted[0], "title", "") if boosted else tr("boosted")


async def view_stories(session: Path, api_id: int, api_hash: str, proxy: str, peer_ids: list[int], emit) -> int:
    """View the current stories of the given peers (the account's own normal story reads)."""
    viewed = 0
    async with _client(session, api_id, api_hash, proxy) as client:
        await _authorized(client)
        for pid in peer_ids:
            try:
                peer = await client.get_input_entity(pid)
                result = await client(functions.stories.GetPeerStoriesRequest(peer=peer))
                ids = [s.id for s in result.stories.stories]
                if ids:
                    await _act(lambda: client(functions.stories.IncrementStoryViewsRequest(peer=peer, id=ids)),
                               _says_wait(emit))
                    viewed += len(ids)
                    emit(tr("viewed {} story(ies) of {}", len(ids), pid))
                else:
                    emit(tr("no active stories for {}", pid))
            except Blocked:
                raise
            except Exception as e:
                emit(f"✗ {pid}: {type(e).__name__}: {e}")
    return viewed


# ---- content: forwarder, cloner, reporter ---------------------------------------------------------

async def forward(session: Path, api_id: int, api_hash: str, proxy: str, from_id: int, to_id: int, limit: int,
                  emit) -> int:
    """Forward the latest `limit` messages from one chat to another (0 = everything)."""
    async with _client(session, api_id, api_hash, proxy) as client:
        await _authorized(client)
        source, target = await client.get_input_entity(from_id), await client.get_input_entity(to_id)
        ids = [m.id async for m in client.iter_messages(source, limit=limit or None)]
        done = 0
        for i in range(0, len(ids), 100):  # forward_messages caps at 100 ids per call
            chunk = ids[i:i + 100]
            await client.forward_messages(target, chunk, source)
            done += len(chunk)
            emit(tr("forwarded {}/{}", done, len(ids)))
        return done


async def clone_chat(session: Path, api_id: int, api_hash: str, proxy: str, source_id: int, title: str,
                     channel: bool, limit: int, emit) -> str:
    """Copy a chat's messages into a new chat the operator owns (real copies, no forward links)."""
    async with _client(session, api_id, api_hash, proxy) as client:
        await _authorized(client)
        source = await client.get_input_entity(source_id)
        created = await client(functions.channels.CreateChannelRequest(title=title, about="", broadcast=channel,
                                                                       megagroup=not channel))
        target = created.chats[0]
        n = 0
        async for m in client.iter_messages(source, limit=limit or None, reverse=True):
            if m.action:  # service messages (joins, pins) have nothing to copy
                continue
            await client.send_message(target, m)
            n += 1
            if n % 25 == 0:
                emit(tr("copied {} message(s)", n))
        return title


async def report(session: Path, api_id: int, api_hash: str, proxy: str, chat_id: int, message_ids: list[int],
                 reason: str) -> int:
    """Report messages to Telegram's moderation (spam/abuse), on the operator's instruction."""
    async with _client(session, api_id, api_hash, proxy) as client:
        await _authorized(client)
        peer = await client.get_input_entity(chat_id)
        await client(functions.messages.ReportRequest(peer=peer, id=message_ids, message=reason or None))
        return len(message_ids)


# ---- warm-up: own-presence actions, dialogues, online keeper ---------------------------------------

async def _warmup_step(client: TelegramClient, kind: str, targets: list[str], emit):
    if kind == "pause":
        emit(tr("paused"))
        return
    if kind == "online":
        await client(functions.account.UpdateStatusRequest(offline=False))
        emit(tr("went online"))
        return
    if kind == "read":
        count = 0
        async for _ in client.iter_dialogs(limit=10):
            count += 1
        emit(tr("read {} dialog(s)", count))
        return
    if kind in ("view", "react"):
        if not targets:
            emit(tr("no channel picked to {}", tr(kind)))
            return
        chat = await client.get_input_entity(targets[0])
        messages = [m async for m in client.iter_messages(chat, limit=5)]
        if kind == "view":
            emit(tr("viewed {} message(s) in {}", len(messages), targets[0]))
            return
        if not messages:
            emit(tr("nothing to react to"))
            return
        await messages[0].react("👍")
        emit(tr("reacted in {}", targets[0]))
        return
    if kind == "join":
        if not targets:
            emit(tr("no invite link picked to join"))
            return
        emit(tr("joined {}", await _join_with(client, targets[0])))


async def _join_with(client: TelegramClient, link: str) -> str:
    """Join by link/username on an already-connected client (used by warm-up)."""
    try:
        if "joinchat/" in link or link.startswith("+"):
            result = await client(functions.messages.ImportChatInviteRequest(link.split("joinchat/")[-1].lstrip("+").strip("/")))
        else:
            target = link.rstrip("/").split("/")[-1] if "t.me/" in link else link.lstrip("@")
            result = await client(functions.channels.JoinChannelRequest(channel=target))
    except errors.UserAlreadyParticipantError:
        return link
    chat = result.chats[0]
    return getattr(chat, "title", "") or str(chat.id)


MISSED_AFTER = 600  # s; an action this overdue (app was closed, a flood wait ran long) is skipped, never fired late


async def warmup_run(session: Path, api_id: int, api_hash: str, proxy: str, actions, targets: list[str], emit,
                     done: int = 0, progress=lambda done: None) -> str:
    """Run a scheduled omnigram.warmup plan from action `done` on, waiting for each action's `at`.
    Cancellable from the GUI; `progress(n)` reports how many actions are behind us (for resuming).

    Actions only touch the account itself (read, view, react to what it already reads, join the
    operator's own channels, go online, pause). Nothing is sent to a third party. Each action opens
    its own short connection through `_client`, so thousands of waiting warm-ups hold no sockets and
    the ones acting at once stay under `_LIMIT`.
    """
    missed = 0
    for i in range(done, len(actions)):
        action = actions[i]
        wait = action.at - time.time()
        if wait < -MISSED_AFTER:
            missed += 1
        else:
            await asyncio.sleep(max(0.0, wait))
            try:
                async with _client(session, api_id, api_hash, proxy) as client:
                    await _authorized(client)
                    await _warmup_step(client, action.kind, targets, emit)
            except NotAuthorized:
                raise
            except BLOCKS as e:
                raise blocked(e) from e
            except WAITS as e:  # Telethon only sleeps short waits itself; honour the long ones
                emit(tr("✗ {}: flood wait, pausing {} s", tr(action.kind), e.seconds))
                await asyncio.sleep(e.seconds)
            except Exception as e:
                emit(f"✗ {tr(action.kind)}: {type(e).__name__}: {e}")
        progress(i + 1)
    return tr("skipped {} missed action(s)", missed) if missed else ""


async def dialogues(session: Path, api_id: int, api_hash: str, proxy: str, partner: dict, opening: str, reply: str,
                    rounds: int, pause: float, emit):
    """Scripted exchange between two of the operator's own accounts (warm-up between own accounts).

    `partner` carries the other account's session path, credentials and proxy. Messages alternate
    between the two accounts; no third party is involved or represented as someone else.
    """
    a = TelegramClient(str(session), api_id, api_hash, proxy=parse_proxy(proxy))
    b = TelegramClient(str(partner["session"]), partner["api_id"], partner["api_hash"],
                       proxy=parse_proxy(partner.get("proxy", "")))
    await _connect(a)
    await _connect(b)
    try:
        await _authorized(a)
        await _authorized(b)
        me_b = await b.get_me()
        me_a = await a.get_me()
        for i in range(rounds):
            await a.send_message(me_b.id, render(opening, {"round": i + 1}))
            emit(tr("round {}: sent", i + 1))
            await asyncio.sleep(pause)
            await b.send_message(me_a.id, render(reply, {"round": i + 1}))
            emit(tr("round {}: replied", i + 1))
            if i + 1 < rounds:
                await asyncio.sleep(pause)
    finally:
        await b.disconnect()
        await a.disconnect()


async def online_keeper(session: Path, api_id: int, api_hash: str, proxy: str, minutes: int, emit):
    """Long-runner: keep the account's online flag fresh for `minutes`. Cancellable from the GUI."""
    client = TelegramClient(str(session), api_id, api_hash, proxy=parse_proxy(proxy))
    await _connect(client)
    try:
        await _authorized(client)
        loop = asyncio.get_running_loop()
        deadline = loop.time() + minutes * 60
        while True:
            await client(functions.account.UpdateStatusRequest(offline=False))
            emit(tr("online"))
            remaining = deadline - loop.time()
            if remaining <= 0:
                break
            await asyncio.sleep(min(60, remaining))
        emit(tr("kept online for {} min", minutes))
    finally:
        await client.disconnect()


# ---- funnels: keep a saved funnel moving while the app is open -------------------------------------

async def funnel_watch(session: Path, api_id: int, api_hash: str, proxy: str, path: str, emit, every: int = 60):
    """Long-runner: keep the funnel saved at `path` moving while the app is open.

    Enrolls each person who writes first (private messages, bots and Telegram's own service account
    excluded) and every `every` seconds sends the steps that have come due, advancing them after a
    successful send. Cancellable exactly like telegram.listen.
    """
    from omnigram import funnel as F  # local import: funnel imports only templates, keeps the graph simple

    state, pace = Path(path), _pace()
    _opt_out().people()  # a damaged list ends the job here, instead of counting as a failure of every subscriber
    client = TelegramClient(str(session), api_id, api_hash, proxy=parse_proxy(proxy))
    await _connect(client)
    try:
        await _authorized(client)

        def current() -> tuple:
            data = F.load(state)
            return data if data else (F.Funnel(name=state.stem), {})

        async def on_message(event):
            if not event.is_private:
                return
            sender = await event.get_sender()
            if getattr(sender, "bot", False) or event.sender_id == TELEGRAM_SERVICE:
                return
            funnel_, entries = current()
            if F.enroll(entries, funnel_, event.sender_id, datetime.now()):
                F.save(state, funnel_, entries)
                emit(tr("enrolled {} in '{}'", getattr(sender, 'first_name', None) or event.sender_id, funnel_.name))

        def settle(key, change):
            """Apply change(entry, funnel, now) to the file as it is now: people may have enrolled during a send."""
            funnel_, entries = current()
            if key in entries:
                change(entries[key], funnel_, datetime.now())
                F.save(state, funnel_, entries)

        async def ticker():
            told = 0.0
            while True:
                await asyncio.sleep(every)
                funnel_, entries = current()
                if not funnel_.steps:
                    continue
                for key in F.due_entries(entries, funnel_, datetime.now()):
                    if (at := pace.allowed_at("send")) > limits.clock():  # stay connected: people keep enrolling
                        if at - told > LONG_WAIT:
                            told = at
                            emit(tr("waiting for the account's limits, continuing at {}", limits.when(at, pace.tz)))
                        break
                    await asyncio.sleep(max(0.0, pace.ready_at("send") - limits.clock()))
                    entry = entries[key]
                    text = F.render_step(funnel_, entry["step"], entry.get("context") or {})
                    try:
                        sent = await _act(lambda: _send_unless_out(client, key, text), _says_wait(emit))
                    except Blocked as e:  # keep enrolling, send nothing until the account has rested
                        told = pace.rest_until()
                        emit(f"✗ {e}")
                        break
                    except Exception as e:  # noqa: BLE001 - one bad recipient must not stop the funnel
                        emit(tr("✗ step {} for {}: {}: {}", entry['step'] + 1, key, type(e).__name__, e))
                        pace.tried("send", 0)
                        settle(key, F.fail)
                    else:
                        emit(tr("sent step {} to {}", entry['step'] + 1, key) if sent else
                             tr("skipped {}: {}", key, tr("opted out")))
                        pace.tried("send", int(sent))
                        settle(key, F.advance if sent else F.leave)

        client.add_event_handler(on_message, events.NewMessage(incoming=True))
        emit(tr("watching '{}': first DMs enroll, due steps go out every {}s", state.stem, every))
        ticker_task = asyncio.create_task(ticker())
        try:
            await client.run_until_disconnected()
        finally:
            ticker_task.cancel()
    finally:
        await client.disconnect()


# ---- an account's live connection (the chat window and the autopilot share it, see Link) ----------------

def _person(entity) -> str:
    if entity is None:
        return ""
    if isinstance(entity, types.User):
        return " ".join(filter(None, [entity.first_name, entity.last_name])) or entity.username or str(entity.id)
    return getattr(entity, "title", "") or ""


def _poll_question(poll) -> str:
    question = poll.poll.question
    return getattr(question, "text", question)  # a TextWithEntities in newer layers, a str in older ones


def _media(message) -> tuple[str, str, bool]:
    """(kind, label, has_thumb) for a message's media; ("", "", False) for none (link previews count as none)."""
    f = message.file
    if message.photo:
        return "photo", chat.media_label("photo"), True
    if message.sticker:
        return "sticker", chat.media_label("sticker", emoji=getattr(f, "emoji", "") or ""), True
    if message.gif:
        return "gif", chat.media_label("gif"), True
    if message.voice:
        return "voice", chat.media_label("voice", seconds=f.duration), False
    if message.video or message.video_note:
        return "video", chat.media_label("video", seconds=f.duration), True
    if message.audio:
        title = " – ".join(filter(None, [f.title, f.performer]))
        return "audio", chat.media_label("audio", name=f.name or "", seconds=f.duration, title=title), False
    if message.document:
        label = chat.media_label("document", name=f.name or "", size=f.size or 0)
        return "document", label, bool(message.document.thumbs)
    if message.geo or message.venue:
        return "location", chat.media_label("location"), False
    if message.contact:
        return "contact", chat.media_label("contact"), False
    if message.poll:
        return "poll", f"Poll: {_poll_question(message.poll)}", False
    return "", "", False


def _to_msg(message) -> chat.Msg:
    kind, label, has_thumb = _media(message)
    forwarded = ""
    if message.fwd_from:
        source = _person(getattr(message.forward, "sender", None) or getattr(message.forward, "chat", None))
        forwarded = tr("Forwarded from {}", source or message.fwd_from.from_name or tr('a hidden user'))
    return chat.Msg(
        id=message.id, chat_id=message.chat_id, out=bool(message.out), date=message.date,
        text=message.message or "", sender="" if message.out else _person(message.sender),
        reply_to=message.reply_to.reply_to_msg_id if message.reply_to else None,
        edited=bool(message.edit_date) and not message.edit_hide, forwarded=forwarded,
        media=kind, media_label=label, has_thumb=has_thumb, mentioned=bool(message.mentioned),
        sender_id=message.sender_id or 0)


def _small_thumb(sizes):
    """The preview size closest to ~400 px wide: big enough for a bubble, small enough to load fast."""
    usable = [s for s in sizes or [] if isinstance(s, (types.PhotoSize, types.PhotoSizeProgressive))]
    if not usable:
        return None
    fitting = [s for s in usable if s.w <= 480]
    return max(fitting, key=lambda s: s.w) if fitting else min(usable, key=lambda s: s.w)


class ChatClient:
    """An account's live connection (owned by a Link). run() connects and stays connected until cancelled,
    reporting live changes through on_event(kind, payload) on the Telethon thread; every other coroutine uses
    that same connection. All results are plain data from omnigram.chat.

    Events: ("message", Msg) new, or sent from another device; ("edited", Msg); ("deleted", (chat_id, [ids]));
    ("progress", (label, fraction)). chat_id is None for deletions in private chats and small groups, where
    Telegram does not say which chat the ids belonged to.
    """

    def __init__(self, session: Path, api_id: int, api_hash: str, proxy: str, on_event):
        self.args = (session, api_id, api_hash, proxy)
        self.on_event = on_event
        self.client: TelegramClient | None = None
        self._ready = asyncio.Event()
        self._error: Exception | None = None
        self._peers: dict[int, object] = {}  # chat id -> input peer, from the chat list
        self._messages: dict[tuple[int, int], object] = {}  # (chat id, message id) -> Telethon message, for media
        self._dialog_cursor = None  # where the next page of the chat list starts
        self.self_id = 0

    async def run(self):
        session, api_id, api_hash, proxy = self.args
        client = TelegramClient(str(session), api_id, api_hash, proxy=parse_proxy(proxy))
        try:
            await _connect(client)
            await _authorized(client)
            self.self_id = (await client.get_me(input_peer=True)).user_id
        except Exception as e:
            self._error = e
            self._ready.set()
            await client.disconnect()
            raise
        self.client = client

        async def on_new(event):
            self._remember(event.message)
            if event.message.sender is None:
                await event.message.get_sender()
            self.on_event("message", _to_msg(event.message))

        async def on_edit(event):
            self._remember(event.message)
            self.on_event("edited", _to_msg(event.message))

        async def on_delete(event):
            self.on_event("deleted", (event.chat_id, list(event.deleted_ids)))

        client.add_event_handler(on_new, events.NewMessage())
        client.add_event_handler(on_edit, events.MessageEdited())
        client.add_event_handler(on_delete, events.MessageDeleted())
        self._ready.set()
        try:
            await client.run_until_disconnected()
        finally:
            await client.disconnect()

    async def ready(self):
        """Wait until run() is connected; raises run()'s connection error instead of waiting forever."""
        await self._ready.wait()
        if self._error:
            raise self._error

    def _remember(self, message):
        self._messages[(message.chat_id, message.id)] = message

    def _peer(self, chat_id: int):
        return self._peers.get(chat_id, chat_id)

    async def dialogs(self, more: bool = False, limit: int = 100) -> tuple[list[chat.Chat], bool]:
        """A page of the chat list, newest first; more=True continues after the previous page.
        Returns (chats, whether there may be more)."""
        if not more:
            self._dialog_cursor = None
        kwargs = {}
        if self._dialog_cursor:
            kwargs = dict(zip(("offset_date", "offset_id", "offset_peer"), self._dialog_cursor))
        page = await self.client.get_dialogs(limit=limit, **kwargs)
        out = []
        for d in page:
            self._peers[d.id] = d.input_entity
            last = _to_msg(d.message) if d.message else None
            kind = _kind(d.entity)
            can_send = kind != "channel" or _can(d.entity, "post_messages")
            title = tr("Saved Messages") if d.id == self.self_id else (d.name or str(d.id))
            admin = bool(getattr(d.entity, "creator", False) or getattr(d.entity, "admin_rights", None))
            out.append(chat.Chat(d.id, title, kind, d.unread_count, chat.preview(last) if last else "",
                                 d.date, can_send, admin))
        if page:
            last = page[-1]
            self._dialog_cursor = (last.date, last.message.id if last.message else 0, last.input_entity)
        return out, len(page) == limit

    async def chat_titles(self, limit: int = 200) -> dict[int, str]:
        """Chat id -> title for the newest `limit` chats, without moving dialogs()' paging cursor."""
        titles = {}
        for d in await self.client.get_dialogs(limit=limit):
            self._peers[d.id] = d.input_entity
            titles[d.id] = tr("Saved Messages") if d.id == self.self_id else (d.name or str(d.id))
        return titles

    async def history(self, chat_id: int, before_id: int = 0, limit: int = 50) -> list[chat.Msg]:
        """Up to `limit` messages older than `before_id` (0 = start from the newest), oldest first."""
        page = await self.client.get_messages(self._peer(chat_id), limit=limit, offset_id=before_id)
        for message in page:
            self._remember(message)
        return sorted((_to_msg(m) for m in page), key=lambda m: m.id)

    async def send_text(self, chat_id: int, text: str, reply_to: int | None = None) -> chat.Msg:
        message = await self.client.send_message(self._peer(chat_id), text, reply_to=reply_to)
        self._remember(message)
        return _to_msg(message)

    async def send_file(self, chat_id: int, path: str, caption: str = "", compress: bool = True,
                        reply_to: int | None = None) -> chat.Msg:
        """compress=True sends a picture as a photo (Telegram recompresses it); False sends the original file."""
        name = Path(path).name

        def progress(sent, total):
            self.on_event("progress", (f"Uploading {name}", sent / total if total else 0))

        message = await self.client.send_file(self._peer(chat_id), path, caption=caption, reply_to=reply_to,
                                              force_document=not compress, progress_callback=progress)
        self._remember(message)
        return _to_msg(message)

    async def edit(self, chat_id: int, msg_id: int, text: str) -> chat.Msg:
        message = await self.client.edit_message(self._peer(chat_id), msg_id, text)
        self._remember(message)
        return _to_msg(message)

    async def delete(self, chat_id: int, ids: list[int], revoke: bool) -> None:
        """revoke=True deletes for everyone; False only from this account's view."""
        await self.client.delete_messages(self._peer(chat_id), ids, revoke=revoke)

    async def mark_read(self, chat_id: int, max_id: int = 0) -> None:
        await self.client.send_read_acknowledge(self._peer(chat_id), max_id=max_id or None)

    # the three operations autopilot.respond needs besides send_text (this class is its `ops` in the window)

    async def typing(self, chat_id: int, seconds: float) -> None:
        """Show "typing…" in the chat for `seconds`."""
        async with self.client.action(self._peer(chat_id), "typing"):
            await asyncio.sleep(seconds)

    async def latest_id(self, chat_id: int) -> int:
        page = await self.client.get_messages(self._peer(chat_id), limit=1)
        return page[0].id if page else 0

    async def sleep(self, seconds: float) -> None:
        await asyncio.sleep(seconds)

    async def thumbnail(self, chat_id: int, msg_id: int) -> bytes | None:
        """A small preview image (encoded bytes) for a photo/sticker/video/GIF/document message."""
        message = self._messages.get((chat_id, msg_id))
        if message is None:
            return None
        if message.photo:
            thumb = _small_thumb(message.photo.sizes)
        elif message.document:
            thumb = _small_thumb(message.document.thumbs)
        else:
            return None
        if thumb is None:
            return None
        return await self.client.download_media(message, file=bytes, thumb=thumb) or None

    async def download(self, chat_id: int, msg_id: int, folder: Path) -> str:
        """Save a message's media into `folder`; returns the saved file's path."""
        message = self._messages.get((chat_id, msg_id))
        if message is None:
            raise ValueError(tr("that message is no longer loaded; reopen the chat"))
        folder.mkdir(parents=True, exist_ok=True)
        label = _media(message)[1] or "file"

        def progress(got, total):
            self.on_event("progress", (f"Downloading {label}", got / total if total else 0))

        path = await self.client.download_media(message, file=str(folder), progress_callback=progress)
        if not path:
            raise ValueError(tr("this message has nothing to download"))
        return str(path)


# ---- one live connection per account, shared by the chat window and the AI autopilot ------------------------

AUTOPILOT_TICK = 60  # seconds between re-checks of chats that were waiting for active hours
LINKS: dict[str, "Link"] = {}  # str(session path) -> its live connection; only touched on LOOP


class Responder:
    """Answers every chat whose AI mode is Auto, through autopilot.respond, on a Link's connection.

    Profiles are re-read from `store_path` for every message, so edits in the app apply at once; the chat state
    (in-a-row counter, pauses, flags) is written back through ProfileStore.update, the same locked path the app
    uses. A message the owner sends from any device pauses that chat (they took over). `tz` is the account's
    timezone for active hours (None = this computer's). Every outcome is published as ("ai", {"chat_id",
    "outcome"}) so an open chat window shows what the AI did.

    Groups (negative chat ids): only messages that may be addressed to the account are looked at
    (autopilot.group_trigger, from the event itself — no request for the rest of the group's traffic).
    `managed()` returns the Telegram ids of every account this app manages: their messages are never answered,
    so two managed accounts can't talk to each other in a loop. `owner_name` is the account's display name.
    """

    def __init__(self, client: "ChatClient", store_path: Path, config: "ai.ProviderConfig", tz, emit, publish,
                 managed=None, owner_name: str = ""):
        self.client, self.store_path, self.config, self.tz = client, store_path, config, tz
        self.emit, self.publish = emit, publish
        self.managed = managed or (lambda: set())
        self.owner_name = owner_name
        self.last_own: dict[int, float] = {}  # groups: when the account last wrote there (epoch s)
        self.busy: set[int] = set()  # chats being answered right now
        self.again: set[int] = set()  # chats that got another message meanwhile
        self.waiting: set[int] = set()  # chats skipped for active hours or while resting
        self.pace = PACE.get() or limits.Pace()  # no replies while the account rests after a block
        self.sent_by_ai: set[int] = set()
        self.titles: dict[int, str] = {}
        self.tasks: set[asyncio.Task] = set()

    async def start(self):
        self.titles.update(await self.client.chat_titles())

    def auto_chats(self) -> list[int]:
        return ai.ProfileStore.load(self.store_path).auto_chats()

    def poke(self, chat_id: int):
        """Look at a chat now (Auto was just switched on or resumed there)."""
        task = asyncio.ensure_future(self.handle(chat_id))
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    def tick(self):
        for chat_id in list(self.waiting):
            self.poke(chat_id)

    def stop(self):
        for task in list(self.tasks):
            task.cancel()

    def took_over(self, chat_id: int):
        ai.ProfileStore.update(self.store_path, lambda s: s.set_state(
            chat_id, autopilot.owner_took_over(s.state(chat_id))))

    def on_event(self, kind, payload):  # LOOP, from ChatClient's handlers
        if kind != "message":
            return
        msg = payload
        if msg.chat_id not in self.auto_chats():
            return
        if msg.out:
            self.last_own[msg.chat_id] = msg.date.timestamp()
            if msg.id not in self.sent_by_ai:
                self.took_over(msg.chat_id)
                self.emit(tr("you wrote in {} — Auto paused there", self.titles.get(msg.chat_id, msg.chat_id)))
                self.publish("ai", {"chat_id": msg.chat_id, "outcome": None})
            return
        if msg.sender_id and msg.sender_id in self.managed():
            return  # another account of this app: never answered, or two of them would talk forever
        if msg.chat_id < 0:
            state = ai.ProfileStore.load(self.store_path).state(msg.chat_id)
            last_own = max([self.last_own.get(msg.chat_id, 0.0), *state.sent_at])
            if not autopilot.group_trigger(msg, self.owner_name, last_own, time.time()):
                return  # not for the account: other members talking among themselves
        self.titles.setdefault(msg.chat_id, msg.sender or str(msg.chat_id))
        self.poke(msg.chat_id)

    async def handle(self, chat_id: int):
        if limits.clock() < self.pace.rest_until():
            if chat_id > 0:  # a group mention is answered now or never
                self.waiting.add(chat_id)
            return
        if chat_id in self.busy:
            self.again.add(chat_id)
            return
        self.busy.add(chat_id)
        try:
            while True:
                self.again.discard(chat_id)
                store = ai.ProfileStore.load(self.store_path)
                profile = store.profile(chat_id)
                if profile.mode != "auto" or not self.config.ready:
                    return
                history = await self.client.history(chat_id, limit=max(1, profile.context))
                now = datetime.now(self.tz) if self.tz else datetime.now()
                title = self.titles.get(chat_id, str(chat_id))
                group = chat_id < 0
                if group and history and history[-1].sender_id in self.managed():
                    return
                outcome = await autopilot.respond(self.client, self.config, profile, store.state(chat_id), chat_id,
                                                  title, history, now, group=group, owner_name=self.owner_name)
                self.sent_by_ai.update(m.id for m in outcome.messages)
                sent_at = time.time() if group else None
                if outcome.messages and group:
                    self.last_own[chat_id] = sent_at
                ai.ProfileStore.update(self.store_path, lambda s: s.set_state(
                    chat_id, autopilot.apply(s.state(chat_id), outcome, sent_at)))
                if group and outcome.action == "skipped" and outcome.reason in (
                        tr(autopilot.GROUP_LIMIT, profile.group_max_per_hour),
                        tr(autopilot.TOO_SOON, profile.group_cooldown)):
                    self.emit(tr("{}: mentioned, but {}", title, outcome.reason))
                (self.waiting.add if outcome.reason == tr(autopilot.WAITS) else self.waiting.discard)(chat_id)
                if outcome.action == "sent":
                    self.emit(tr("replied in {}: {}", title, ' / '.join(outcome.parts)[:120]))
                elif outcome.action == "handoff":
                    self.emit(f"⚑ {title}: {outcome.reason}")
                self.publish("ai", {"chat_id": chat_id, "outcome": outcome})
                if outcome.action != "superseded" and chat_id not in self.again:
                    return
        except BLOCKS as e:
            if chat_id > 0:
                self.waiting.add(chat_id)
            self.emit(f"✗ {blocked(e, self.pace)}")
        except Exception as e:  # one chat's failure must not stop the others
            self.emit(f"✗ {self.titles.get(chat_id, chat_id)}: {type(e).__name__}: {e}")
        finally:
            self.busy.discard(chat_id)


class Link:
    """One account's live connection (a ChatClient), shared by everything that needs it at the same time: the chat
    window and the AI autopilot. Each holds it with `hold()`; the last one to let go disconnects it. Telegram ends a
    session that is used from two places at once, and a session file can't be opened twice, so there is never a
    second connection for the same account."""

    def __init__(self, session: Path, api_id: int, api_hash: str, proxy: str):
        self.key = str(session)
        self.client = ChatClient(session, api_id, api_hash, proxy, self._event)
        self.listeners: set = set()
        self.holders = 0
        self.runner: asyncio.Future | None = None
        self.responder: Responder | None = None

    @classmethod
    def get(cls, session: Path, api_id: int, api_hash: str, proxy: str) -> "Link":
        link = LINKS.get(str(session))
        if link is None:
            link = LINKS[str(session)] = cls(session, api_id, api_hash, proxy)
        return link

    def _event(self, kind, payload):
        if self.responder:
            self.responder.on_event(kind, payload)
        self.publish(kind, payload)

    def publish(self, kind, payload):
        for listener in list(self.listeners):
            listener(kind, payload)

    def use_responder(self, store_path: Path, config: "ai.ProviderConfig", tz, emit, managed=None,
                      owner_name: str = ""):
        """Answer Auto chats on this connection. The first holder that asks sets it up; a later one (the autopilot
        joining an open chat window) refreshes the AI config and time zone."""
        if self.responder:
            self.responder.config, self.responder.tz = config, tz
            return
        self.responder = Responder(self.client, store_path, config, tz, emit, self.publish, managed, owner_name)
        if self.client.client is not None:  # already connected: catch up now
            asyncio.ensure_future(self.responder.start())

    async def hold(self, listener=None):
        """Keep the connection open until cancelled (listener(kind, payload) gets its events meanwhile). Raises the
        connection's error if it ends on its own."""
        self.holders += 1
        if listener:
            self.listeners.add(listener)
        if self.runner is None:
            self.runner = asyncio.ensure_future(self._run())
        try:
            await asyncio.shield(self.runner)
        finally:
            self.holders -= 1
            self.listeners.discard(listener)
            if self.holders == 0:
                if LINKS.get(self.key) is self:
                    del LINKS[self.key]
                self.runner.cancel()
                await asyncio.gather(self.runner, return_exceptions=True)  # the session file is free after this

    async def _run(self):
        connection = asyncio.ensure_future(self.client.run())
        try:
            await self.client.ready()
            if self.responder:
                await self.responder.start()
            while True:
                done, _ = await asyncio.wait({connection}, timeout=AUTOPILOT_TICK)
                if done:
                    connection.result()  # the connection ended: raise why
                    return
                if self.responder:
                    self.responder.tick()
        finally:
            connection.cancel()
            await asyncio.gather(connection, return_exceptions=True)
            if self.responder:
                self.responder.stop()


class ChatHandle:
    """The chat window's side of an account's Link. run() holds the shared connection (receiving its events through
    on_event) until cancelled; every ChatClient method works on that same connection once ready() returns.
    `responder` = (store_path, config, tz, emit, managed, owner_name) answers Auto chats while the window is
    open (see Responder)."""

    def __init__(self, session: Path, api_id: int, api_hash: str, proxy: str, on_event, responder=None):
        self.args = (session, api_id, api_hash, proxy)
        self.on_event, self.responder = on_event, responder
        self.link: Link | None = None
        self._linked = asyncio.Event()

    async def run(self):
        self.link = Link.get(*self.args)
        if self.responder:
            self.link.use_responder(*self.responder)
        self._linked.set()
        await self.link.hold(self.on_event)

    async def ready(self):
        await self._linked.wait()
        await self.link.client.ready()

    async def poke(self, chat_id: int):
        if self.link and self.link.responder:
            self.link.responder.poke(chat_id)

    @property
    def self_id(self) -> int:
        return self.link.client.self_id if self.link else 0

    def __getattr__(self, name):  # dialogs, history, send_text, …: the shared ChatClient's
        return getattr(self.link.client, name)


async def run_autopilot(session: Path, api_id: int, api_hash: str, proxy: str, store_path: Path,
                        config: "ai.ProviderConfig", tz, emit, managed=None, owner_name: str = ""):
    """The background AI autopilot: hold the account's Link (until cancelled) with a Responder on it. An open chat
    window shares the same connection, so both run at once."""
    link = Link.get(session, api_id, api_hash, proxy)
    link.use_responder(store_path, config, tz, emit, managed, owner_name)
    emit(tr("autopilot on: {} chat(s) in Auto", len(ai.ProfileStore.load(store_path).auto_chats())))
    await link.hold()
