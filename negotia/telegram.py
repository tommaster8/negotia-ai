"""Telegram alerts and approvals for live negotiations.

The bot tells Tom and Efrat when a draft waits for approval, when a deal closes and when a
negotiation needs a human, and lets them approve or reject a draft with a button. It polls
Telegram (long polling), so it works while the server runs on a laptop with no public URL.
Only chats listed in TELEGRAM_CHAT_IDS can use it; everyone else is ignored.

Settings come from .env: TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_IDS (comma separated).
"""
from __future__ import annotations

import json
import os
import urllib.request
from datetime import datetime, timedelta, timezone
from typing import List, Optional, Sequence, Tuple

from . import llm  # noqa: F401  (loads .env)
from .models import Offer
from .store import offer_from_json

UI_URL = os.getenv("NEGOTIA_UI_URL", "http://localhost:3000")
Buttons = Sequence[Sequence[Tuple[str, str]]]  # rows of (label, callback data)

REASON_ICON = {"deal": "🎉", "attention": "⚠️", "closed": "🔒", "approval": "🔔"}


def telegram_configured() -> bool:
    return bool(os.getenv("TELEGRAM_BOT_TOKEN"))


def allowed_chats() -> List[int]:
    return [int(x) for x in os.getenv("TELEGRAM_CHAT_IDS", "").replace(" ", "").split(",") if x]


class TelegramClient:
    def __init__(self, token: str | None = None):
        self.token = token or os.environ["TELEGRAM_BOT_TOKEN"]

    def _call(self, method: str, http_timeout: float = 15, **params) -> dict:
        req = urllib.request.Request(
            f"https://api.telegram.org/bot{self.token}/{method}",
            data=json.dumps(params).encode(), headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=http_timeout) as r:
            data = json.load(r)
        if not data.get("ok"):
            raise RuntimeError(f"Telegram {method}: {data.get('description')}")
        return data["result"]

    def send(self, chat_id: int, text: str, buttons: Buttons | None = None) -> dict:
        params = {"chat_id": chat_id, "text": text, "disable_web_page_preview": True}
        if buttons:
            params["reply_markup"] = {"inline_keyboard": [[{"text": t, "callback_data": d} for t, d in row]
                                                          for row in buttons]}
        return self._call("sendMessage", **params)

    def edit(self, chat_id: int, message_id: int, text: str) -> None:
        self._call("editMessageText", chat_id=chat_id, message_id=message_id, text=text)

    def answer(self, callback_id: str, text: str = "") -> None:
        self._call("answerCallbackQuery", callback_query_id=callback_id, text=text)

    def updates(self, offset: int, timeout: int = 25) -> list:
        return self._call("getUpdates", http_timeout=timeout + 10, offset=offset, timeout=timeout,
                          allowed_updates=["message", "callback_query"])


class FakeTelegram:
    """Same interface, keeps everything in memory (tests)."""

    def __init__(self):
        self.sent: list = []
        self.edited: list = []
        self.answers: list = []
        self.queue: list = []

    def send(self, chat_id, text, buttons=None):
        self.sent.append({"chat_id": chat_id, "text": text, "buttons": buttons})
        return {"message_id": len(self.sent)}

    def edit(self, chat_id, message_id, text):
        self.edited.append({"chat_id": chat_id, "message_id": message_id, "text": text})

    def answer(self, callback_id, text=""):
        self.answers.append(text)

    def updates(self, offset, timeout=25):
        out, self.queue = [u for u in self.queue if u["update_id"] >= offset], []
        return out


class TelegramBot:
    """Sends alerts (the LiveEngine calls notify) and handles buttons and commands."""

    def __init__(self, engine, client, chat_ids: List[int], lock=None):
        self.engine, self.client, self.chat_ids = engine, client, chat_ids
        self.lock = lock
        engine.notifier = self.notify

    # --- outgoing alerts ------------------------------------------------------
    def _broadcast(self, text: str, buttons: Buttons | None = None) -> None:
        for chat in self.chat_ids:
            try:
                self.client.send(chat, text, buttons)
            except Exception:  # an alert must never break a negotiation
                pass

    def _head(self, neg) -> str:
        sup = self.engine.suppliers.get(neg["supplier_id"])
        return f"{neg['sku']} · {sup.name if sup else neg['supplier_id']} [{neg['tag']}]"

    def notify(self, kind: str, neg, draft=None, note: str = "") -> None:
        icon = REASON_ICON.get(kind, "ℹ️")
        lines = [self._head(neg)]
        last = offer_from_json(neg["last_supplier_offer"])
        if kind == "approval":
            offer = offer_from_json(draft["offer"])
            lines = [f"{icon} ממתין לאישור", *lines, f"סיבה: {draft['reason']}",
                     f"פעולה: {ACTION_HE.get(draft['action'], draft['action'])}"]
            if last:
                lines.append(f"הצעת הספק: {last}")
            if offer:
                lines.append(f"ההצעה שלנו: {offer}")
            lines.append(f"{UI_URL}/approvals")
            did = draft["id"]
            self._broadcast("\n".join(lines), [[("👁 הצג טיוטה", f"view:{did}")],
                                               [("✅ שלח", f"approve:{did}"), ("❌ דחה", f"reject:{did}")]])
            return
        title = {"deal": "נסגרה עסקה", "attention": "צריך טיפול", "closed": "משא ומתן נסגר"}.get(kind, kind)
        lines = [f"{icon} {title}", *lines]
        if note:
            lines.append(note)
        lines.append(f"{UI_URL}/negotiations/{neg['id']}")
        self._broadcast("\n".join(lines))

    # --- incoming updates -----------------------------------------------------
    def poll_once(self, timeout: int = 25) -> int:
        store = self.engine.store
        offset = int(store.get_setting("telegram_offset", "0"))
        updates = self.client.updates(offset, timeout)
        for u in updates:
            store.set_setting("telegram_offset", str(u["update_id"] + 1))
            try:
                if "callback_query" in u:
                    self._callback(u["callback_query"])
                elif "message" in u:
                    self._message(u["message"])
            except Exception as e:
                chat = (u.get("message") or u.get("callback_query", {}).get("message") or {}).get("chat", {}).get("id")
                if chat in self.chat_ids:
                    self.client.send(chat, f"שגיאה: {e}")
        return len(updates)

    def _locked(self, fn, *args):
        if self.lock is None:
            return fn(*args)
        with self.lock:
            return fn(*args)

    def _message(self, msg) -> None:
        chat = msg["chat"]["id"]
        text = (msg.get("text") or "").strip().split("@")[0]
        if chat not in self.chat_ids:
            if text == "/start":
                # Remember who asked, so the owner can add them to TELEGRAM_CHAT_IDS.
                who = json.loads(self.engine.store.get_setting("telegram_requests", "{}"))
                who[str(chat)] = msg["chat"].get("first_name") or msg["chat"].get("username") or ""
                self.engine.store.set_setting("telegram_requests", json.dumps(who, ensure_ascii=False))
                self.client.send(chat, f"הבוט הזה פרטי. מזהה הצ'אט שלך: {chat}\nהבקשה נשמרה, ממתין לאישור.")
            return
        e = self.engine
        if text in ("/start", "/help"):
            self.client.send(chat, "מחובר ✅\nתקבלו כאן התראות ואישורים.\n"
                                   "/status מצב\n/summary סיכום יומי עכשיו\n/pause עצירת שליחה אוטומטית\n/resume חידוש\n/check בדיקת מיילים עכשיו")
        elif text == "/summary":
            self.client.send(chat, self._locked(self.summary))
        elif text == "/status":
            self.client.send(chat, self._locked(self._status))
        elif text in ("/pause", "/resume"):
            self._locked(e.store.set_setting, "paused", "1" if text == "/pause" else "0")
            self.client.send(chat, "⏸ השליחה האוטומטית מושהית" if text == "/pause" else "▶️ השליחה האוטומטית חודשה")
        elif text == "/check":
            if e.channel is None:
                self.client.send(chat, "תיבת המייל לא מוגדרת")
            else:
                n = self._locked(e.tick, e.channel.fetch_new())  # the mail is read outside the lock
                self.client.send(chat, f"עובדו {n} תשובות חדשות" if n else "אין מיילים חדשים")
        else:
            self.client.send(chat, "לא הבנתי. /help לרשימת הפקודות")

    # --- daily summary --------------------------------------------------------
    def summary(self, now: datetime | None = None) -> str:
        """What happened in the last 24 hours and what is open now. Built from the database
        with a template, no LLM call."""
        now = now or datetime.now(timezone.utc)
        since = (now - timedelta(days=1)).isoformat(timespec="seconds")
        s, sup = self.engine.store, self.engine.suppliers
        name = lambda n: sup[n["supplier_id"]].name if n["supplier_id"] in sup else n["supplier_id"]  # noqa: E731
        msgs = s.db.execute(
            "SELECT m.*, n.sku, n.supplier_id FROM messages m JOIN negotiations n ON m.negotiation_id=n.id"
            " WHERE m.created_at >= ? ORDER BY m.id", (since,)).fetchall()
        inbound = [m for m in msgs if m["direction"] == "in"]
        outbound = [m for m in msgs if m["direction"] == "out"]
        deals = [m for m in outbound if m["action"] in ("accept", "confirm")]
        negs = s.negotiations()
        active = [n for n in negs if n["status"] == "active"]
        attention = [n for n in negs if n["status"] == "needs_attention"]
        pending = s.drafts("pending_approval")

        local = now.astimezone()
        lines = [f"📊 סיכום יומי · {local:%d/%m/%Y}", "", "ב-24 השעות האחרונות:",
                 f"📩 תשובות מספקים: {len(inbound)}",
                 f"📤 מיילים שנשלחו: {len(outbound)} ({sum(m['auto'] for m in outbound)} אוטומטית)",
                 f"🎉 עסקאות שנסגרו: {len(deals)}"]
        lines += [f"   • {m['sku']} · {name(m)} · {offer_from_json(m['offer'])}" for m in deals]
        lines += ["", "עכשיו:",
                  f"פעילים: {len(active)} · צריך טיפול: {len(attention)} · ממתינים לאישור: {len(pending)}"]
        if pending:
            lines.append("🔔 ממתינים לאישור:")
            for d in pending[:5]:
                n = s.negotiation(d["negotiation_id"])
                lines.append(f"   • {n['sku']} · {name(n)}: {d['reason']}")
        if attention:
            lines.append("⚠️ צריך טיפול:")
            lines += [f"   • {n['sku']} · {name(n)}: {n['note']}" for n in attention[:5]]
        lines += ["", f"שליחה אוטומטית: {'⏸ מושהית' if s.paused else 'פעילה'} · נשלחו היום {s.sent_today()}",
                  f"{UI_URL}"]
        if not (msgs or negs):
            lines = [f"📊 סיכום יומי · {local:%d/%m/%Y}", "", "יום שקט: אין פעילות ואין משאים ומתנים פתוחים."]
        return "\n".join(lines)

    def maybe_send_daily(self, now: datetime | None = None) -> bool:
        """Send the summary once a day, at or after send_policy.daily_summary_hour (local time)."""
        hour = self.engine.policy_cfg.get("daily_summary_hour", 8)
        if hour is None or hour == "":
            return False
        local = (now or datetime.now(timezone.utc)).astimezone()
        store = self.engine.store
        if local.hour < int(hour) or store.get_setting("telegram_summary_date") == local.date().isoformat():
            return False
        store.set_setting("telegram_summary_date", local.date().isoformat())
        self._broadcast(self.summary(now))
        return True

    def _status(self) -> str:
        s = self.engine.store
        negs = s.negotiations()
        count = lambda st: sum(n["status"] == st for n in negs)  # noqa: E731
        return (f"פעילים: {count('active')} · צריך טיפול: {count('needs_attention')} · עסקאות: {count('deal')}\n"
                f"ממתינים לאישור: {len(s.drafts('pending_approval'))}\n"
                f"נשלחו היום: {s.sent_today()} · שליחה אוטומטית: {'מושהית' if s.paused else 'פעילה'}")

    def _callback(self, cb) -> None:
        chat = cb["message"]["chat"]["id"]
        if chat not in self.chat_ids:
            return
        action, _, did = cb.get("data", "").partition(":")
        draft = self.engine.store.draft(int(did)) if did.isdigit() else None
        if draft is None:
            self.client.answer(cb["id"], "הטיוטה לא נמצאה")
            return
        if action == "view":
            self.client.answer(cb["id"])
            self.client.send(chat, f"נושא: {draft['subject']}\n\n{draft['body']}")
            return
        if draft["status"] != "pending_approval":
            self.client.answer(cb["id"], "כבר טופל")
            self.client.edit(chat, cb["message"]["message_id"], f"{cb['message'].get('text', '')}\n\n(כבר טופל: {draft['status']})")
            return
        if action == "approve":
            ok = self._locked(self.engine.approve, draft["id"])
            done = "✅ נשלח" if ok else "⚠️ לא נשלח"
        elif action == "reject":
            self._locked(self.engine.reject, draft["id"])
            done = "❌ נדחה"
        else:
            return
        self.client.answer(cb["id"], done)
        self.client.edit(chat, cb["message"]["message_id"], f"{cb['message'].get('text', '')}\n\n{done}")


ACTION_HE = {"rfq": "בקשת הצעת מחיר", "offer": "הצעת נגד", "accept": "קבלת הצעה", "confirm": "אישור עסקה",
             "walk_away": "פרישה", "reminder": "תזכורת"}
