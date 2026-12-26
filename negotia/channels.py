"""Email channel for real negotiations: SMTP to send, IMAP to read replies.

Uses only the standard library. Settings come from .env:
  NEGOTIA_EMAIL, NEGOTIA_EMAIL_PASSWORD (a Gmail App Password), SMTP_HOST, IMAP_HOST.
MemoryChannel has the same interface and is used in tests and dry runs.
"""
from __future__ import annotations

import email
import imaplib
import os
import re
import smtplib
import threading
from dataclasses import dataclass, field
from email.message import EmailMessage
from email.policy import default as default_policy
from email.utils import make_msgid, parseaddr
from typing import List, Optional

from . import llm  # noqa: F401  (loads .env)


# Without a limit, a connection that died while the computer slept is waited on forever.
NETWORK_TIMEOUT = 30  # seconds


@dataclass
class Incoming:
    message_id: str
    in_reply_to: str
    references: str
    from_addr: str
    subject: str
    body: str


_QUOTE_HEADER = re.compile(
    r"^(On .+wrote:|-----Original Message-----|From: .+|בתאריך .+(מאת|כתב).*:)$", re.IGNORECASE)
_BIDI = re.compile("[‎‏‪-‮⁦-⁩]")


def strip_quoted(body: str) -> str:
    """Keep only the new part of a reply: drop '>' lines and everything after a quote header
    (English or Hebrew Gmail)."""
    kept = []
    for line in body.splitlines():
        if _QUOTE_HEADER.match(_BIDI.sub("", line).strip()):
            break
        if line.lstrip().startswith(">"):
            continue
        kept.append(line)
    return "\n".join(kept).strip()


def _content(part) -> str:
    try:
        return part.get_content()
    except (LookupError, UnicodeError):  # unknown charset: one odd email must not block the inbox
        return (part.get_payload(decode=True) or b"").decode("utf-8", "replace")


def email_configured() -> bool:
    return bool(os.environ.get("NEGOTIA_EMAIL") and os.environ.get("NEGOTIA_EMAIL_PASSWORD"))


class EmailChannel:
    def __init__(self):
        self.address = os.environ["NEGOTIA_EMAIL"]
        self.password = os.environ["NEGOTIA_EMAIL_PASSWORD"]
        self.smtp_host = os.environ.get("SMTP_HOST", "smtp.gmail.com")
        self.imap_host = os.environ.get("IMAP_HOST", "imap.gmail.com")
        self._fetching = threading.Lock()  # two checks at once would both read the same new email

    def send(self, to: str, subject: str, body: str, in_reply_to: str = "", references: str = "") -> str:
        msg = EmailMessage()
        msg["From"] = self.address
        msg["To"] = to
        msg["Subject"] = subject
        msg["Message-ID"] = make_msgid(domain=self.address.split("@")[-1])
        if in_reply_to:
            msg["In-Reply-To"] = in_reply_to
            msg["References"] = (references + " " + in_reply_to).strip()
        msg.set_content(body)
        with smtplib.SMTP_SSL(self.smtp_host, 465, timeout=NETWORK_TIMEOUT) as smtp:
            smtp.login(self.address, self.password)
            smtp.send_message(msg)
        return msg["Message-ID"]

    def fetch_new(self) -> List[Incoming]:
        """Unread messages in the inbox. Each one is marked as read once it is in hand, so if the
        connection drops halfway, what was read is still returned and the rest waits as unread."""
        out: List[Incoming] = []
        with self._fetching:
            try:
                self._read_unseen(out)
            except (OSError, imaplib.IMAP4.error):
                if not out:
                    raise
        return out

    def _read_unseen(self, out: List[Incoming]) -> None:
        with imaplib.IMAP4_SSL(self.imap_host, timeout=NETWORK_TIMEOUT) as imap:
            imap.login(self.address, self.password)
            imap.select("INBOX")
            _, data = imap.search(None, "UNSEEN")
            for num in data[0].split():
                _, parts = imap.fetch(num, "(BODY.PEEK[])")
                msg = email.message_from_bytes(parts[0][1], policy=default_policy)
                part = msg.get_body(preferencelist=("plain", "html"))
                text = _content(part) if part else ""
                if part is not None and part.get_content_type() == "text/html":
                    text = re.sub(r"<[^>]+>", " ", text)
                out.append(Incoming(
                    message_id=msg.get("Message-ID", ""),
                    in_reply_to=msg.get("In-Reply-To", ""),
                    references=msg.get("References", ""),
                    from_addr=parseaddr(msg.get("From", ""))[1],
                    subject=msg.get("Subject", ""),
                    body=strip_quoted(text),
                ))
                imap.store(num, "+FLAGS", "\\Seen")


@dataclass
class MemoryChannel:
    """In-memory mailbox with the EmailChannel interface (tests and dry runs)."""
    address: str = "buyer@example.com"
    outbox: List[dict] = field(default_factory=list)
    inbox: List[Incoming] = field(default_factory=list)
    _n: int = 0

    def send(self, to: str, subject: str, body: str, in_reply_to: str = "", references: str = "") -> str:
        self._n += 1
        mid = f"<out-{self._n}@example.com>"
        self.outbox.append(dict(to=to, subject=subject, body=body, message_id=mid, in_reply_to=in_reply_to))
        return mid

    def reply(self, to_message_id: str, from_addr: str, subject: str, body: str) -> None:
        self._n += 1
        self.inbox.append(Incoming(f"<in-{self._n}@supplier.com>", to_message_id, to_message_id,
                                   from_addr, subject, body))

    def fetch_new(self) -> List[Incoming]:
        new, self.inbox = self.inbox, []
        return new


def get_channel(dry_run: bool = False) -> Optional[object]:
    if dry_run:
        return MemoryChannel()
    return EmailChannel() if email_configured() else None
