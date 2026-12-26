"""The mailbox reader against a dead connection, a dropped one and an odd email."""
import imaplib
import socket
import time

import pytest

from negotia import channels


def raw(i: int, charset: str = "utf-8") -> bytes:
    return (f"From: s@x.example\r\nSubject: S{i}\r\nMessage-ID: <{i}@x>\r\n"
            f"Content-Type: text/plain; charset={charset}\r\n\r\nPrice {i}\r\n").encode()


class FakeImap:
    mails, seen, drop_at = {}, set(), None

    def __init__(self, host, timeout=None):
        assert timeout  # never wait forever

    __enter__ = lambda self: self  # noqa: E731
    __exit__ = lambda self, *a: None  # noqa: E731
    login = select = lambda self, *a: None  # noqa: E731

    def search(self, *_):
        return "OK", [b" ".join(k for k in self.mails if k not in self.seen)]

    def fetch(self, num, what):
        assert "PEEK" in what  # reading alone must not mark it as read
        if num == self.drop_at:
            raise TimeoutError("timed out")
        return "OK", [(b"", self.mails[num])]

    def store(self, num, op, flag):
        assert (op, flag) == ("+FLAGS", "\\Seen")
        self.seen.add(num)


@pytest.fixture
def channel(monkeypatch):
    monkeypatch.setenv("NEGOTIA_EMAIL", "test@example.com")
    monkeypatch.setenv("NEGOTIA_EMAIL_PASSWORD", "not-a-real-one")
    monkeypatch.setattr(FakeImap, "mails", {b"1": raw(1), b"2": raw(2), b"3": raw(3)})
    monkeypatch.setattr(FakeImap, "seen", set())
    monkeypatch.setattr(FakeImap, "drop_at", None)
    monkeypatch.setattr(channels.imaplib, "IMAP4_SSL", FakeImap)
    return channels.EmailChannel()


def test_silent_server_gives_up(channel, monkeypatch):
    with socket.create_server(("127.0.0.1", 0)) as srv:  # accepts, then never says a word
        port = srv.getsockname()[1]
        monkeypatch.setattr(channels, "NETWORK_TIMEOUT", 0.3)
        monkeypatch.setattr(channels.imaplib, "IMAP4_SSL",
                            lambda host, timeout=None: imaplib.IMAP4("127.0.0.1", port, timeout=timeout))
        start = time.monotonic()
        with pytest.raises((OSError, imaplib.IMAP4.error)):
            channel.fetch_new()
    assert time.monotonic() - start < 5
    assert not channel._fetching.locked()


def test_dropped_connection_loses_nothing(channel, monkeypatch):
    monkeypatch.setattr(FakeImap, "drop_at", b"2")
    assert [m.subject for m in channel.fetch_new()] == ["S1"]
    monkeypatch.setattr(FakeImap, "drop_at", None)
    assert [m.subject for m in channel.fetch_new()] == ["S2", "S3"]
    assert channel.fetch_new() == []


def test_unknown_charset_does_not_block_the_inbox(channel, monkeypatch):
    monkeypatch.setattr(FakeImap, "mails", {b"1": raw(1, "no-such-charset"), b"2": raw(2)})
    assert [m.body for m in channel.fetch_new()] == ["Price 1", "Price 2"]
