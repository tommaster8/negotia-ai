"""SQLite storage for live (real email) negotiations.

Real negotiations run over days, so every negotiation, message and draft is persisted.
The hybrid buyer's internal state is stored with the negotiation so it survives restarts.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from .data import ROOT
from .models import Offer

DEFAULT_DB = ROOT / "data" / "negotiations.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS negotiations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tag TEXT UNIQUE,
    sku TEXT NOT NULL,
    supplier_id TEXT NOT NULL,
    supplier_email TEXT NOT NULL,
    status TEXT NOT NULL,          -- active | needs_attention | deal | closed
    round INTEGER NOT NULL DEFAULT 0,
    buyer_state TEXT NOT NULL DEFAULT '{}',
    last_supplier_offer TEXT,
    last_buyer_offer TEXT,
    reminders INTEGER NOT NULL DEFAULT 0,
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    negotiation_id INTEGER,
    direction TEXT NOT NULL,       -- out | in
    subject TEXT,
    body TEXT,
    message_id TEXT,
    in_reply_to TEXT,
    action TEXT,
    offer TEXT,
    extraction TEXT,
    auto INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS drafts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    negotiation_id INTEGER NOT NULL,
    action TEXT NOT NULL,          -- rfq | offer | accept | confirm | walk_away | reminder
    offer TEXT,
    subject TEXT NOT NULL,
    body TEXT NOT NULL,
    status TEXT NOT NULL,          -- pending_approval | queued | sent | rejected
    reason TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def offer_to_json(offer: Optional[Offer]) -> Optional[str]:
    return json.dumps({"unit_price": offer.unit_price, "lead_time_days": offer.lead_time_days}) if offer else None


def offer_from_json(text: Optional[str]) -> Optional[Offer]:
    if not text:
        return None
    d = json.loads(text)
    return Offer(d["unit_price"], d["lead_time_days"])


class _Result:
    """What one statement returned, already read, so no other thread can touch it."""

    def __init__(self, rows: list, lastrowid: Optional[int]):
        self.lastrowid = lastrowid
        self._rows = iter(rows)

    def __iter__(self):
        return self._rows

    def fetchone(self) -> Optional[sqlite3.Row]:
        return next(self._rows, None)

    def fetchall(self) -> list:
        return list(self._rows)


class _Database:
    """One SQLite connection shared by the server's threads (API requests, inbox watcher, Telegram).

    Two threads running the same query on one connection share its prepared statement, and one
    of them can lose its rows. So each statement runs and is read in full under a lock. The lock
    is held for that statement only: the server's own lock is held while an email goes out, and
    waiting for it would freeze the screen.
    """

    def __init__(self, path: str):
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row

    def execute(self, sql: str, params: tuple = ()) -> _Result:
        with self._lock:
            cur = self._conn.execute(sql, params)
            return _Result(cur.fetchall(), cur.lastrowid)

    def executescript(self, sql: str) -> None:
        with self._lock:
            self._conn.executescript(sql)

    def commit(self) -> None:
        with self._lock:
            self._conn.commit()


class Store:
    def __init__(self, path: Path | str = DEFAULT_DB):
        self.path = str(path)
        self.db = _Database(self.path)
        self.db.executescript(SCHEMA)

    # --- settings -------------------------------------------------------------
    def get_setting(self, key: str, default: str = "") -> str:
        row = self.db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default

    def set_setting(self, key: str, value: str) -> None:
        self.db.execute("INSERT OR REPLACE INTO settings VALUES (?, ?)", (key, value))
        self.db.commit()

    @property
    def paused(self) -> bool:
        return self.get_setting("paused", "0") == "1"

    # --- negotiations ---------------------------------------------------------
    def create_negotiation(self, sku: str, supplier_id: str, supplier_email: str, buyer_state: dict) -> sqlite3.Row:
        cur = self.db.execute(
            "INSERT INTO negotiations (sku, supplier_id, supplier_email, status, buyer_state, created_at, updated_at)"
            " VALUES (?, ?, ?, 'active', ?, ?, ?)",
            (sku, supplier_id, supplier_email, json.dumps(buyer_state), now(), now()),
        )
        nid = cur.lastrowid
        self.db.execute("UPDATE negotiations SET tag=? WHERE id=?", (f"NEG-{nid:04d}", nid))
        self.db.commit()
        return self.negotiation(nid)

    def negotiation(self, nid: int) -> sqlite3.Row:
        return self.db.execute("SELECT * FROM negotiations WHERE id=?", (nid,)).fetchone()

    def negotiations(self, status: str | None = None) -> list:
        if status:
            return self.db.execute("SELECT * FROM negotiations WHERE status=? ORDER BY id DESC", (status,)).fetchall()
        return self.db.execute("SELECT * FROM negotiations ORDER BY id DESC").fetchall()

    def update_negotiation(self, nid: int, **fields) -> None:
        fields["updated_at"] = now()
        cols = ", ".join(f"{k}=?" for k in fields)
        self.db.execute(f"UPDATE negotiations SET {cols} WHERE id=?", (*fields.values(), nid))
        self.db.commit()

    def find_negotiation_for_reply(self, in_reply_to: str, references: str, subject: str) -> Optional[sqlite3.Row]:
        """Match an incoming email to a negotiation by threading headers, then by subject tag."""
        ids = [i for i in (in_reply_to or "").split() + (references or "").split() if i]
        for mid in reversed(ids):
            row = self.db.execute(
                "SELECT negotiation_id FROM messages WHERE direction='out' AND message_id=?", (mid,)).fetchone()
            if row:
                return self.negotiation(row["negotiation_id"])
        for n in self.db.execute("SELECT * FROM negotiations").fetchall():
            if n["tag"] and f"[{n['tag']}]" in (subject or ""):
                return n
        return None

    # --- messages -------------------------------------------------------------
    def add_message(self, negotiation_id: Optional[int], direction: str, subject: str, body: str,
                    message_id: str = "", in_reply_to: str = "", action: str = "",
                    offer: Optional[Offer] = None, extraction: Optional[dict] = None, auto: bool = False) -> None:
        self.db.execute(
            "INSERT INTO messages (negotiation_id, direction, subject, body, message_id, in_reply_to, action,"
            " offer, extraction, auto, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (negotiation_id, direction, subject, body, message_id, in_reply_to, action,
             offer_to_json(offer), json.dumps(extraction) if extraction else None, int(auto), now()),
        )
        self.db.commit()

    def messages(self, negotiation_id: int) -> list:
        return self.db.execute(
            "SELECT * FROM messages WHERE negotiation_id=? ORDER BY id", (negotiation_id,)).fetchall()

    def last_outbound(self, negotiation_id: int) -> Optional[sqlite3.Row]:
        return self.db.execute(
            "SELECT * FROM messages WHERE negotiation_id=? AND direction='out' ORDER BY id DESC LIMIT 1",
            (negotiation_id,)).fetchone()

    def last_inbound(self, negotiation_id: int) -> Optional[sqlite3.Row]:
        return self.db.execute(
            "SELECT * FROM messages WHERE negotiation_id=? AND direction='in' ORDER BY id DESC LIMIT 1",
            (negotiation_id,)).fetchone()

    def has_inbound(self, message_id: str) -> bool:
        return bool(message_id) and self.db.execute(
            "SELECT 1 FROM messages WHERE direction='in' AND message_id=? LIMIT 1", (message_id,)).fetchone() is not None

    def emailed_before(self, email: str) -> bool:
        row = self.db.execute(
            "SELECT 1 FROM messages m JOIN negotiations n ON m.negotiation_id=n.id"
            " WHERE m.direction='out' AND lower(n.supplier_email)=lower(?) LIMIT 1", (email,)).fetchone()
        return row is not None

    def last_sent_to(self, email: str) -> Optional[str]:
        row = self.db.execute(
            "SELECT max(m.created_at) AS t FROM messages m JOIN negotiations n ON m.negotiation_id=n.id"
            " WHERE m.direction='out' AND lower(n.supplier_email)=lower(?)", (email,)).fetchone()
        return row["t"] if row else None

    def sent_today(self) -> int:
        today = datetime.now(timezone.utc).date().isoformat()
        return self.db.execute(
            "SELECT count(*) AS c FROM messages WHERE direction='out' AND substr(created_at, 1, 10)=?",
            (today,)).fetchone()["c"]

    # --- drafts ---------------------------------------------------------------
    def add_draft(self, negotiation_id: int, action: str, offer: Optional[Offer], subject: str, body: str,
                  status: str, reason: str = "") -> int:
        cur = self.db.execute(
            "INSERT INTO drafts (negotiation_id, action, offer, subject, body, status, reason, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (negotiation_id, action, offer_to_json(offer), subject, body, status, reason, now()),
        )
        self.db.commit()
        return cur.lastrowid

    def draft(self, draft_id: int) -> sqlite3.Row:
        return self.db.execute("SELECT * FROM drafts WHERE id=?", (draft_id,)).fetchone()

    def drafts(self, status: str) -> list:
        return self.db.execute("SELECT * FROM drafts WHERE status=? ORDER BY id", (status,)).fetchall()

    def update_draft(self, draft_id: int, **fields) -> None:
        cols = ", ".join(f"{k}=?" for k in fields)
        self.db.execute(f"UPDATE drafts SET {cols} WHERE id=?", (*fields.values(), draft_id))
        self.db.commit()

    def open_drafts(self, negotiation_id: int) -> list:
        return self.db.execute(
            "SELECT * FROM drafts WHERE negotiation_id=? AND status IN ('pending_approval', 'queued')",
            (negotiation_id,)).fetchall()
