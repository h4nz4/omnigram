"""Builds synthetic tdata/Pyrogram fixtures with the inverse of each format and imports them."""
import base64
import hashlib
import os
import sqlite3
import struct
from contextlib import closing

import pytest
from telethon.crypto import AES, AuthKey
from telethon.sessions import SQLiteSession, StringSession

from omnigram.importers import (
    _aes_key_iv,
    file_part,
    import_session,
    import_strings,
    import_tdata,
    passcode_key,
    read_string,
    session_string,
    write_session,
)


def qbytes(b: bytes) -> bytes:
    return struct.pack(">I", len(b)) + b


def tdf(data: bytes) -> bytes:
    version = struct.pack("<i", 4000000)
    return b"TDF$" + version + data + hashlib.md5(data + struct.pack("<i", len(data)) + version + b"TDF$").digest()


def encrypt_local(data: bytes, key: bytes) -> bytes:
    plain = struct.pack("<I", len(data) + 4) + data
    plain += os.urandom(-len(plain) % 16)
    msg_key = hashlib.sha1(plain).digest()[:16]
    return msg_key + AES.encrypt_ige(plain, *_aes_key_iv(key, msg_key))


def read_session(path):
    session = SQLiteSession(str(path))
    try:
        return session.dc_id, session.auth_key.key
    finally:
        session.close()


def test_file_part_matches_tdesktop():
    assert file_part("data") == "D877F783D5D3EF8C"


def test_tdata_with_passcode(tmp_path):
    tdata, out = tmp_path / "tdata", tmp_path / "out"
    tdata.mkdir(), out.mkdir()
    local_key, salt, auth_key = os.urandom(256), os.urandom(32), os.urandom(256)
    info = struct.pack(">iii", 1, 0, 0)  # one account, index 0, active 0
    (tdata / "key_datas").write_bytes(tdf(
        qbytes(salt) + qbytes(encrypt_local(local_key, passcode_key(salt, b"pw"))) + qbytes(encrypt_local(info, local_key))
    ))
    auth = struct.pack(">iiQi", -1, -1, 123456789012, 2) + struct.pack(">ii", 1, 2) + auth_key
    mtp = struct.pack(">i", 0x4B) + qbytes(auth)
    (tdata / "D877F783D5D3EF8Cs").write_bytes(tdf(qbytes(encrypt_local(mtp, local_key))))

    with pytest.raises(ValueError):
        import_tdata(tdata, out)
    [session] = import_tdata(tdata, out, "pw")
    assert session.name == "123456789012.session"
    assert read_session(session) == (2, auth_key)


def test_pyrogram_session_converted(tmp_path):
    src, out = tmp_path / "pyro.session", tmp_path / "out"
    out.mkdir()
    auth_key = os.urandom(256)
    with closing(sqlite3.connect(src)) as db:
        db.execute("CREATE TABLE sessions (dc_id, api_id, test_mode, auth_key, date, user_id, is_bot)")
        db.execute("INSERT INTO sessions VALUES (4, 1, 0, ?, 0, 42, 0)", (auth_key,))
        db.commit()
    assert read_session(import_session(src, out)) == (4, auth_key)


def gramjs(dc: int, host: bytes, key: bytes) -> str:
    return "1" + base64.b64encode(struct.pack(f">BH{len(host)}sH256s", dc, len(host), host, 443, key)).decode()


def pyrogram(layout: str, *values) -> str:
    return base64.urlsafe_b64encode(struct.pack(layout, *values)).decode().rstrip("=")


def test_session_strings_of_every_library_are_read():
    key = os.urandom(256)
    telethon = StringSession()
    telethon.set_dc(2, "149.154.167.51", 443)
    telethon.auth_key = AuthKey(key)
    assert read_string(telethon.save()) == (2, key, 0)
    telethon.set_dc(2, "2001:67c:4e8:f002::a", 443)
    assert read_string(telethon.save()) == (2, key, 0)
    assert read_string(gramjs(1, b"pluto.web.telegram.org", key)) == (1, key, 0)
    assert read_string(gramjs(4, b"149.154.167.91", key)) == (4, key, 0)  # as long as a Telethon one with IPv6
    assert read_string(pyrogram(">BI?256sQ?", 4, 2040, False, key, 7_000_000_000, False)) == (4, key, 7_000_000_000)
    assert read_string(pyrogram(">B?256sQ?", 4, False, key, 42, False)) == (4, key, 42)
    assert read_string(pyrogram(">B?256sI?", 5, False, key, 42, False)) == (5, key, 42)


def test_other_text_is_not_a_session_string():
    key = os.urandom(256)
    good = gramjs(1, b"pluto.web.telegram.org", key)
    for bad in ("", "1", "hello", "1hello", good[:-8], good + "AAAA", "1" + good, "ф" * 200,
                gramjs(9, b"pluto.web.telegram.org", key), gramjs(1, b"pluto.web.telegram.org", bytes(256)),
                pyrogram(">BI?256sQ?", 2, 1, True, key, 42, False)):  # the last one: a test server
        with pytest.raises(ValueError) as error:
            read_string(bad)
        assert len(bad) < 9 or bad not in str(error.value)  # a wrong string may still hold most of a login


def test_a_session_goes_out_as_a_string_and_comes_back(tmp_path):
    key = os.urandom(256)
    path = write_session(tmp_path / "a.session", 1, key)
    assert session_string(path, web=True) == gramjs(1, b"pluto.web.telegram.org", key)
    telethon = StringSession(session_string(path, web=False))
    assert (telethon.dc_id, telethon.server_address, telethon.port, telethon.auth_key.key) == (
        1, "149.154.175.53", 443, key)
    empty = SQLiteSession(str(tmp_path / "empty.session"))
    empty.save(), empty.close()
    with pytest.raises(ValueError):
        session_string(tmp_path / "empty.session", web=True)


def test_importing_strings_skips_wrong_ones_and_accounts_already_here(tmp_path):
    here, new = os.urandom(256), os.urandom(256)
    write_session(tmp_path / "a.session", 1, here)
    (tmp_path / "broken.session").write_bytes(b"not a database")
    first = pyrogram(">BI?256sQ?", 3, 2040, False, new, 42, False)
    again = gramjs(3, b"aurora.web.telegram.org", new)
    known = gramjs(1, b"pluto.web.telegram.org", here)
    added, left_out = import_strings(f"  {first}\n\n{again}\nnonsense {known}\n", tmp_path)
    [(stem, user_id)] = added.items()
    assert user_id == 42 and read_session(tmp_path / f"{stem}.session") == (3, new)
    assert [string for string, _ in left_out] == [again, "nonsense", known]
    assert stem in left_out[0][1] and left_out[2][1].endswith(" a")
