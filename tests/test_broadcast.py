"""Tests for omnigram.broadcast — recipient handling. Sending a broadcast is tested in test_runs.py."""
import pytest

from omnigram.broadcast import (
    Recipient,
    batches,
    dedupe,
    filter_blacklist,
    recipients_from_users,
)


def user(id, first_name="", last_name="", username="", phone=""):
    """Stand-in for a telethon User — only the attributes we read."""
    class U:
        pass
    u = U()
    u.id, u.first_name, u.last_name, u.username, u.phone = id, first_name, last_name, username, phone
    return u


def test_recipients_from_users_maps_fields():
    rs = recipients_from_users([user(1, "Anna", "Smith", "ann", "79990000001")])
    assert rs == [Recipient(id=1, first_name="Anna", last_name="Smith", username="ann", phone="79990000001")]


def test_recipients_from_users_handles_none_fields():
    """Telegram users can have None for username/phone/last_name."""
    rs = recipients_from_users([user(2, "Bob", None, None, None)])
    assert rs[0].first_name == "Bob"
    assert rs[0].last_name == ""
    assert rs[0].username == ""
    assert rs[0].phone == ""


def test_dedupe_keeps_first_seen_order():
    rs = [Recipient(id=1), Recipient(id=2), Recipient(id=1), Recipient(id=3)]
    assert [r.id for r in dedupe(rs)] == [1, 2, 3]


def test_filter_blacklist_by_id_and_username():
    rs = [Recipient(id=1, username="ann"), Recipient(id=2, username="bob"), Recipient(id=3)]
    out = filter_blacklist(rs, ids={2}, usernames={"ann"})
    assert [r.id for r in out] == [3]


def test_filter_blacklist_empty_is_noop():
    rs = [Recipient(id=1), Recipient(id=2)]
    assert filter_blacklist(rs, ids=set(), usernames=set()) == rs


def test_batches_splits_evenly_and_keeps_order():
    rs = [Recipient(id=i) for i in range(5)]
    out = batches(rs, 2)
    assert [[r.id for r in b] for b in out] == [[0, 1], [2, 3], [4]]


def test_batches_rejects_zero_size():
    with pytest.raises(ValueError):
        batches([Recipient(id=1)], 0)


def test_parse_targets_handles_usernames_ids_and_noise():
    from omnigram.broadcast import parse_targets
    rs = parse_targets("@ann\n123\n# comment\n\nann\nbob\nx\n")
    assert [(r.username, r.id) for r in rs] == [("ann", 0), ("", 123), ("bob", 0)]


def test_parse_targets_dedupes_case_insensitively():
    from omnigram.broadcast import parse_targets
    assert [r.username for r in parse_targets("@Ann\n@ann\n")] == ["Ann"]


def test_peer_prefers_username():
    from omnigram.broadcast import peer
    assert peer(Recipient(id=5, username="ann")) == "ann"
    assert peer(Recipient(id=5)) == 5
