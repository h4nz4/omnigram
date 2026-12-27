"""Convert Pyrogram/Telethon session files, session strings and Telegram Desktop tdata folders into Telethon .session
files, and a .session file into a session string."""
import base64
import hashlib
import ipaddress
import json
import shutil
import sqlite3
import struct
from contextlib import closing
from pathlib import Path

from telethon.crypto import AES, AuthKey
from telethon.sessions import SQLiteSession

from omnigram.i18n import tr

# Production DC addresses; Telethon replaces them with fresh ones after connecting.
DC_IPS = {1: "149.154.175.53", 2: "149.154.167.51", 3: "149.154.175.100", 4: "149.154.167.91", 5: "91.108.56.130"}
# What GramJS, which runs in browsers, connects to instead of an IP address.
WEB_HOSTS = {dc: f"{name}.web.telegram.org" for dc, name in enumerate(("pluto", "venus", "aurora", "vesta", "flora"), 1)}
MTP_AUTHORIZATION = 0x4B  # tdesktop dbiMtpAuthorization block id


def write_session(path: Path, dc_id: int, auth_key: bytes) -> Path:
    session = SQLiteSession(str(path))
    session.set_dc(dc_id, DC_IPS[dc_id], 443)
    session.auth_key = AuthKey(auth_key)
    session.save()
    session.close()
    return path


def import_session(src: Path, dest_dir: Path) -> Path:
    """Copy a Telethon session, or convert a Pyrogram one (same table name, different columns)."""
    with closing(sqlite3.connect(src)) as db:
        columns = {row[1] for row in db.execute("PRAGMA table_info(sessions)")}
        if not columns:
            raise ValueError(tr("{}: not a Telethon or Pyrogram session", src.name))
        if "server_address" in columns:
            return Path(shutil.copy(src, dest_dir / src.name))
        dc_id, auth_key = db.execute("SELECT dc_id, auth_key FROM sessions").fetchone()
    return write_session(dest_dir / src.name, dc_id, auth_key)


def read_string(text: str) -> tuple[int, bytes, int]:
    """(dc_id, auth_key, user id or 0) of a GramJS, Telethon or Pyrogram session string. The address in the string is
    left out: whoever made the string chose it, and DC_IPS has Telegram's own."""
    wrong = ValueError(tr("not a GramJS, Telethon or Pyrogram session string"))
    body = (text[1:] if text.startswith("1") else text).rstrip("=").translate(str.maketrans("-_", "+/"))
    try:
        data = base64.b64decode(body + "=" * (-len(body) % 4), validate=True)
    except ValueError:
        raise wrong from None
    user_id = 0
    if text.startswith("1"):  # GramJS: dc, address length, address, port, key; Telethon: dc, 4 or 16 bytes of IP, port, key
        if len(data) not in (263, 275) and len(data) != 261 + int.from_bytes(data[1:3], "big"):
            raise wrong
        dc_id, auth_key = data[0], data[-256:]
    else:
        layout = {263: ">B?256sI?", 267: ">B?256sQ?", 271: ">BI?256sQ?"}.get(len(data))  # two old ones, today's
        if not layout:
            raise wrong
        dc_id, *_, test_mode, auth_key, user_id, _bot = struct.unpack(layout, data)
        if test_mode:
            raise ValueError(tr("a session of Telegram's test servers"))
    if dc_id not in DC_IPS or not any(auth_key):
        raise wrong
    return dc_id, auth_key, user_id


def read_key(path: Path) -> tuple[int, bytes]:
    """(dc_id, auth_key) of a .session file, read without changing it; it may be in use."""
    with closing(sqlite3.connect(path.absolute().as_uri() + "?mode=ro", uri=True)) as db:
        row = db.execute("SELECT dc_id, auth_key FROM sessions").fetchone()
    if not row or not row[1]:
        raise ValueError(tr("session is not logged in"))
    return row


def session_string(path: Path, web: bool) -> str:
    """The session as a string for GramJS (`web`) or Telethon."""
    dc_id, auth_key = read_key(path)
    if web:
        host = WEB_HOSTS[dc_id].encode()
        return "1" + base64.b64encode(struct.pack(f">BH{len(host)}sH256s", dc_id, len(host), host, 443, auth_key)).decode()
    ip = ipaddress.ip_address(DC_IPS[dc_id]).packed
    return "1" + base64.urlsafe_b64encode(struct.pack(">B4sH256s", dc_id, ip, 443, auth_key)).decode()


def import_strings(text: str, dest_dir: Path) -> tuple[dict[str, int], list[tuple[str, str]]]:
    """Save every session string in `text` (separated by spaces or lines) as a .session file. Returns the new sessions'
    names with their user ids (0 = unknown), and the strings left out, each with the reason."""
    known = {}
    for path in dest_dir.glob("*.session"):
        try:
            known[read_key(path)[1]] = path.stem
        except (sqlite3.Error, ValueError):
            pass  # not a login, so nothing to compare with
    added, left_out = {}, []
    for string in text.split():
        try:
            dc_id, auth_key, user_id = read_string(string)
            if auth_key in known:  # two files with one key would connect as the same login twice
                raise ValueError(tr("already here as {}", known[auth_key]))
            stem = "string_" + hashlib.sha256(auth_key).hexdigest()[:10]
            write_session(dest_dir / f"{stem}.session", dc_id, auth_key)
        except (ValueError, OSError, sqlite3.Error) as e:
            left_out.append((string, str(e)))
            continue
        known[auth_key] = stem
        added[stem] = user_id
    return added, left_out


def read_session_json(path: Path) -> dict:
    """Account fields from the JSON that often ships next to a .session (app_id/app_hash, phone, name).

    Only these are read; anything else in the file (including any stored 2FA password) is ignored.
    """
    data = json.loads(path.read_text("utf-8"))
    fields = {
        "api_id": int(data.get("app_id") or data.get("api_id") or 0),
        "api_hash": str(data.get("app_hash") or data.get("api_hash") or ""),
        "phone": str(data.get("phone") or "").lstrip("+"),
        "name": " ".join(filter(None, [data.get("first_name"), data.get("last_name")])),
        "username": str(data.get("username") or ""),
    }
    return {key: value for key, value in fields.items() if value}


class _Stream:
    """Reader for Qt QDataStream payloads (big-endian)."""

    def __init__(self, data: bytes):
        self.data, self.pos = data, 0

    def read(self, fmt: str):
        (value,) = struct.unpack_from(">" + fmt, self.data, self.pos)
        self.pos += struct.calcsize(">" + fmt)
        return value

    def raw(self, n: int) -> bytes:
        self.pos += n
        return self.data[self.pos - n : self.pos]

    def bytes(self) -> bytes:  # QByteArray: uint32 length, 0xFFFFFFFF means null
        n = self.read("I")
        return b"" if n == 0xFFFFFFFF else self.raw(n)


def file_part(name: str) -> str:
    """tdesktop ToFilePart: md5 nibbles, low first. file_part("data") == "D877F783D5D3EF8C"."""
    return "".join(f"{b & 0xF:X}{b >> 4:X}" for b in hashlib.md5(name.encode()).digest()[:8])


def read_tdf(base: Path) -> bytes:
    """Read a tdesktop TDF$ file: magic, int32 version, data, md5 over data+len+version+magic."""
    # ponytail: first valid suffix wins; tdesktop picks the highest version if several exist
    for suffix in "s10":
        path = base.with_name(base.name + suffix)
        raw = path.read_bytes() if path.exists() else b""
        if raw[:4] != b"TDF$":
            continue
        version, data, digest = raw[4:8], raw[8:-16], raw[-16:]
        if hashlib.md5(data + struct.pack("<i", len(data)) + version + b"TDF$").digest() == digest:
            return data
    raise FileNotFoundError(tr("no valid tdata file for {}", base.name))


def _aes_key_iv(key: bytes, msg_key: bytes) -> tuple[bytes, bytes]:
    """tdesktop prepareAES_oldmtp, receive direction."""
    sha1 = lambda b: hashlib.sha1(b).digest()
    a = sha1(msg_key + key[8:40])
    b = sha1(key[40:56] + msg_key + key[56:72])
    c = sha1(key[72:104] + msg_key)
    d = sha1(msg_key + key[104:136])
    return a[:8] + b[8:20] + c[4:16], a[8:20] + b[:8] + c[16:20] + d[:8]


def decrypt_local(data: bytes, key: bytes) -> bytes:
    msg_key = data[:16]
    plain = AES.decrypt_ige(data[16:], *_aes_key_iv(key, msg_key))
    if hashlib.sha1(plain).digest()[:16] != msg_key:
        raise ValueError(tr("wrong passcode or corrupted tdata"))
    (size,) = struct.unpack_from("<I", plain)  # size includes these 4 bytes
    return plain[4:size]


def passcode_key(salt: bytes, passcode: bytes) -> bytes:
    digest = hashlib.sha512(salt + passcode + salt).digest()
    return hashlib.pbkdf2_hmac("sha512", digest, salt, 100_000 if passcode else 1, 256)


def import_tdata(tdata: Path, dest_dir: Path, passcode: str = "") -> list[Path]:
    """Write one <user_id>.session per account in the tdata folder. ValueError = passcode needed/wrong."""
    keys = _Stream(read_tdf(tdata / "key_data"))
    salt, key_encrypted, info_encrypted = keys.bytes(), keys.bytes(), keys.bytes()
    local_key = decrypt_local(key_encrypted, passcode_key(salt, passcode.encode()))
    info = _Stream(decrypt_local(info_encrypted, local_key))
    indexes = [info.read("i") for _ in range(info.read("i"))]

    sessions = []
    for index in indexes:
        name = file_part("data" if index == 0 else f"data#{index + 1}")
        mtp = _Stream(decrypt_local(_Stream(read_tdf(tdata / name)).bytes(), local_key))
        if mtp.read("i") != MTP_AUTHORIZATION:
            raise ValueError(tr("account {}: no MTP authorization block", index))
        auth = _Stream(mtp.bytes())
        user_id, dc_id = auth.read("i"), auth.read("i")
        if user_id == dc_id == -1:  # kWideIdsTag: 64-bit user id follows
            user_id, dc_id = auth.read("Q"), auth.read("i")
        auth_keys = {auth.read("i"): auth.raw(256) for _ in range(auth.read("i"))}
        sessions.append(write_session(dest_dir / f"{user_id}.session", dc_id, auth_keys[dc_id]))
    return sessions
