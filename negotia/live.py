"""Live negotiation with real suppliers over email, one step at a time.

Flow: start() drafts an RFQ -> the supplier replies -> process_inbox() extracts the offer,
the HybridBuyer decides in code, the red-line guard checks it, and a reply is drafted.
Each draft goes through the send policy: routine counter-offers at or below the target
price go out automatically; everything sensitive waits in the approval queue.

    python -m negotia.live --start MS20470AD4-6 S02    # open a negotiation
    python -m negotia.live --watch                      # check the inbox every few minutes
    python -m negotia.live --status
"""
from __future__ import annotations

import argparse
import json
import time
from datetime import datetime, timedelta, timezone
from typing import Callable, List, Optional, Tuple

from .buyer import HybridBuyer, is_within_limits
from .channels import get_channel
from .data import ITEMS, LIVE_SUPPLIERS, load_items, load_rules, load_suppliers
from .extract import SupplierReply, extract_reply
from .llm import LLMError, llm_available
from .models import Offer, Turn
from .narrator import ClaudeNarrator, TemplateNarrator
from .negotiation import clamp_to_limits
from .rules import check_supplier
from .store import Store, offer_from_json


class ConfigError(RuntimeError):
    pass


def _parse(ts: str) -> datetime:
    return datetime.fromisoformat(ts)


class LiveEngine:
    def __init__(self, channel, store: Store | None = None, rules: dict | None = None, items=None,
                 suppliers=None, narrator: TemplateNarrator | None = None,
                 extractor: Callable[..., SupplierReply] = extract_reply):
        self.channel = channel
        self.store = store or Store()
        self.rules = rules or load_rules()
        self.items = {i.sku: i for i in (items if items is not None else load_items(ITEMS, self.rules))}
        self.suppliers = {s.supplier_id: s for s in (suppliers if suppliers is not None else load_suppliers(LIVE_SUPPLIERS))}
        self.sender = self.rules.get("sender", {})
        self.policy_cfg = self.rules["send_policy"]
        org = self.sender.get("org") or "Procurement"
        self.narrator = narrator or (ClaudeNarrator(org) if llm_available() else TemplateNarrator(org))
        self.extractor = extractor
        self.notifier: Optional[Callable[..., None]] = None  # set by the Telegram bot

    def _notify(self, kind: str, negotiation_id: int, draft=None, note: str = "") -> None:
        if self.notifier is None:
            return
        try:
            self.notifier(kind, self.store.negotiation(negotiation_id), draft=draft, note=note)
        except Exception:  # an alert must never break a negotiation
            pass

    def _set_status(self, negotiation_id: int, status: str, note: str) -> None:
        """Change status and alert on the ones a human should know about."""
        self.store.update_negotiation(negotiation_id, status=status, note=note)
        if status in ("needs_attention", "closed"):
            self._notify("attention" if status == "needs_attention" else "closed", negotiation_id, note=note)

    def reload(self) -> None:
        """Re-read rules, items and suppliers after they were edited in the UI."""
        self.rules = load_rules()
        self.items = {i.sku: i for i in load_items(ITEMS, self.rules)}
        self.suppliers = {s.supplier_id: s for s in load_suppliers(LIVE_SUPPLIERS)}
        self.sender = self.rules.get("sender", {})
        self.policy_cfg = self.rules["send_policy"]
        org = self.sender.get("org") or "Procurement"
        self.narrator.org = org

    # --- helpers --------------------------------------------------------------
    def _check_sender(self) -> None:
        if not (self.sender.get("org") and self.sender.get("name")):
            raise ConfigError("Fill in sender.org and sender.name in config/rules.json before emailing suppliers.")

    def _buyer(self, neg) -> HybridBuyer:
        item = self.items[neg["sku"]]
        buyer = HybridBuyer(item, self.rules.get("max_rounds", 8), self.rules.get("urgent_slack_days", 10))
        return buyer.load_state(json.loads(neg["buyer_state"]))

    def _history(self, neg) -> List[Turn]:
        return [Turn(0, "buyer" if m["direction"] == "out" else "supplier", m["action"] or "",
                     offer_from_json(m["offer"]), m["body"] or "") for m in self.store.messages(neg["id"])]

    def _subject(self, neg) -> str:
        item = self.items[neg["sku"]]
        return f"RFQ {item.sku} - {item.description} [{neg['tag']}]"

    def _body(self, text: str) -> str:
        sig = self.sender.get("signature") or f"{self.sender.get('name', '')}\n{self.sender.get('org', '')}"
        return f"{text}\n\n{sig}".strip()

    def competing_offer(self, neg, buyer: HybridBuyer) -> Optional[Offer]:
        """Best real offer other suppliers made for the same item: their last quote while the
        negotiation is open, or the agreed terms after a deal."""
        item = self.items[neg["sku"]]
        offers = []
        for n in self.store.negotiations():
            if n["id"] == neg["id"] or n["sku"] != neg["sku"] or n["status"] == "closed":
                continue
            o = offer_from_json(n["last_supplier_offer"])
            if o and is_within_limits(item, o):
                offers.append(o)
        return max(offers, key=buyer.utility) if offers else None

    # --- policy ---------------------------------------------------------------
    def policy(self, neg, action: str, offer: Optional[Offer], first_cite: bool = False) -> Tuple[bool, str]:
        """Can this draft go out without a human? Returns (auto, reason it needs approval)."""
        item = self.items[neg["sku"]]
        if not self.policy_cfg.get("auto_send", True):
            return False, "שליחה אוטומטית כבויה"
        if first_cite:
            return False, "פעם ראשונה שמציינים לספק הצעה מתחרה"
        if not self.store.emailed_before(neg["supplier_email"]):
            return False, "מייל ראשון לספק הזה"
        if action in ("accept", "confirm"):
            return False, "סגירת עסקה"
        if action == "walk_away":
            return False, "פרישה מהמשא ומתן"
        if action == "offer" and offer and offer.unit_price > item.target_price + 1e-9:
            return False, "הצעה מעל מחיר המטרה"
        return True, ""

    def can_send_now(self, neg) -> Tuple[bool, str]:
        """Safety brakes for automatic sending."""
        if self.store.paused:
            return False, "השליחה מושהית"
        if self.store.sent_today() >= self.policy_cfg.get("daily_cap", 20):
            return False, "הגעה למכסה היומית"
        last = self.store.last_sent_to(neg["supplier_email"])
        gap = timedelta(minutes=self.policy_cfg.get("min_gap_minutes", 60))
        if last and datetime.now(timezone.utc) - _parse(last) < gap:
            return False, "מרווח מינימלי בין מיילים לאותו ספק"
        return True, ""

    # --- drafts and sending ---------------------------------------------------
    def _draft(self, neg, action: str, offer: Optional[Offer], text: str, first_cite: bool = False) -> int:
        auto, reason = self.policy(neg, action, offer, first_cite)
        did = self.store.add_draft(neg["id"], action, offer, self._subject(neg), self._body(text),
                                   "queued" if auto else "pending_approval", reason)
        if auto:
            self._send(did, approved=False)
        else:
            self._notify("approval", neg["id"], draft=self.store.draft(did))
        return did

    def _send(self, draft_id: int, approved: bool) -> bool:
        d = self.store.draft(draft_id)
        neg = self.store.negotiation(d["negotiation_id"])
        if not approved:
            ok, why = self.can_send_now(neg)
            if not ok:
                self.store.update_draft(draft_id, reason=why)
                return False
        thread = [m["message_id"] for m in self.store.messages(neg["id"]) if m["message_id"]]
        last_in = self.store.last_inbound(neg["id"])
        reply_to = last_in["message_id"] if last_in else (thread[-1] if thread else "")
        subject = d["subject"] if not thread else f"Re: {d['subject']}"
        mid = self.channel.send(neg["supplier_email"], subject, d["body"], reply_to, " ".join(thread[:-1]))
        offer = offer_from_json(d["offer"])
        self.store.add_message(neg["id"], "out", subject, d["body"], mid, reply_to, d["action"], offer,
                               auto=not approved)
        self.store.update_draft(draft_id, status="sent")

        if d["action"] == "offer":
            self.store.update_negotiation(neg["id"], last_buyer_offer=d["offer"])
        elif d["action"] in ("accept", "confirm"):
            self.store.update_negotiation(neg["id"], status="deal", note=f"עסקה: {offer}")
            self._notify("deal", neg["id"], note=f"עסקה: {offer}")
        elif d["action"] == "walk_away":
            self.store.update_negotiation(neg["id"], status="closed", note="הקונה פרש")
        return True

    def approve(self, draft_id: int, body: str | None = None) -> bool:
        if body is not None:
            self.store.update_draft(draft_id, body=body)
        return self._send(draft_id, approved=True)

    def reject(self, draft_id: int) -> None:
        d = self.store.draft(draft_id)
        self.store.update_draft(draft_id, status="rejected")
        self.store.update_negotiation(d["negotiation_id"], status="needs_attention", note="טיוטה נדחתה, ממתין להחלטת קניין")

    # --- negotiation steps ----------------------------------------------------
    def start(self, sku: str, supplier_id: str):
        self._check_sender()
        item, supplier = self.items[sku], self.suppliers[supplier_id]
        if not supplier.email:
            raise ConfigError(f"Supplier {supplier_id} has no email address in the suppliers file.")
        reasons = check_supplier(item, supplier, self.rules)
        if reasons:
            raise ConfigError(f"Supplier {supplier_id} is not allowed for {sku}: {'; '.join(reasons)}")
        for n in self.store.negotiations():
            if n["sku"] == sku and n["supplier_id"] == supplier_id and n["status"] in ("active", "needs_attention"):
                raise ConfigError(f"There is already an open negotiation {n['tag']} for {sku} with {supplier_id}.")
        buyer = HybridBuyer(item, self.rules.get("max_rounds", 8), self.rules.get("urgent_slack_days", 10))
        neg = self.store.create_negotiation(sku, supplier_id, supplier.email, buyer.to_dict())
        self._draft(neg, "rfq", None, self.narrator.rfq(item))
        return self.store.negotiation(neg["id"])

    def process_inbox(self) -> int:
        count = 0
        for inc in self.channel.fetch_new():
            neg = self.store.find_negotiation_for_reply(inc.in_reply_to, inc.references, inc.subject)
            if neg is None:
                self.store.add_message(None, "in", inc.subject, inc.body, inc.message_id, inc.in_reply_to)
                continue
            count += 1
            item = self.items[neg["sku"]]
            try:
                ex = self.extractor(inc.body, item, offer_from_json(neg["last_buyer_offer"]))
            except (LLMError, RuntimeError) as e:
                self.store.add_message(neg["id"], "in", inc.subject, inc.body, inc.message_id, inc.in_reply_to)
                self._set_status(neg["id"], "needs_attention", f"קריאת המייל נכשלה: {e}")
                continue
            offer = Offer(ex.unit_price, ex.lead_time_days) if ex.unit_price and ex.lead_time_days else None
            self.store.add_message(neg["id"], "in", inc.subject, inc.body, inc.message_id, inc.in_reply_to,
                                   ex.action, offer, ex.model_dump())
            self.handle_reply(self.store.negotiation(neg["id"]), ex)
        return count

    def handle_reply(self, neg, ex: SupplierReply) -> None:
        item = self.items[neg["sku"]]
        for d in self.store.open_drafts(neg["id"]):
            if d["action"] == "reminder":
                self.store.update_draft(d["id"], status="rejected", reason="הספק ענה")
        if neg["status"] in ("deal", "closed"):
            self.store.update_negotiation(neg["id"], note="הגיע מייל אחרי סיום המשא ומתן, כדאי לבדוק")
            return

        problems = []
        if ex.action in ("question", "unclear"):
            problems.append("הספק שאל שאלה" if ex.action == "question" else "תשובה לא ברורה")
        if ex.confidence == "low":
            problems.append("ביטחון נמוך בקריאת המייל")
        if ex.currency and ex.currency.upper() != "USD":
            problems.append(f"מטבע {ex.currency}")
        if ex.quantity and ex.quantity != item.quantity:
            problems.append(f"כמות שונה ({ex.quantity})")
        if ex.moq and ex.moq > item.quantity:
            problems.append(f"MOQ {ex.moq} גבוה מהכמות")
        if ex.action == "offer" and not (ex.unit_price and ex.lead_time_days):
            problems.append("חסר מחיר או זמן אספקה")
        if problems:
            self._set_status(neg["id"], "needs_attention", "; ".join(problems))
            return

        if ex.action == "decline":
            self._set_status(neg["id"], "closed", "הספק סירב")
            return
        if ex.action == "accept":
            last = offer_from_json(neg["last_buyer_offer"])
            if last is None:
                self._set_status(neg["id"], "needs_attention", "הספק 'הסכים' לפני שהצענו מחיר")
                return
            self._draft(neg, "confirm", last, self.narrator.buyer("accept", last, item, self._history(neg)))
            return
        self.continue_with_offer(neg["id"], Offer(ex.unit_price, ex.lead_time_days))

    def continue_with_offer(self, negotiation_id: int, supplier_offer: Offer) -> None:
        """Run the buyer's decision function on a supplier offer (also used after a human correction)."""
        neg = self.store.negotiation(negotiation_id)
        item = self.items[neg["sku"]]
        buyer = self._buyer(neg)
        cited_before = buyer.cited_competition
        buyer.competing = self.competing_offer(neg, buyer)
        rnd = neg["round"] + 1
        action, offer, _ = buyer.respond(supplier_offer, rnd, self._history(neg))
        if action == "accept" and not is_within_limits(item, supplier_offer):
            action, offer = "offer", clamp_to_limits(item, supplier_offer)
        elif action == "offer" and not is_within_limits(item, offer):
            offer = clamp_to_limits(item, offer)
        cites = buyer.cite if action == "offer" else None
        buyer.cited_competition = cited_before or cites is not None
        self.store.update_negotiation(negotiation_id, round=rnd, buyer_state=json.dumps(buyer.to_dict()),
                                      last_supplier_offer=json.dumps(vars(supplier_offer)),
                                      status="active", note="")
        neg = self.store.negotiation(negotiation_id)
        history = self._history(neg)
        if action == "accept":
            self._draft(neg, "accept", supplier_offer, self.narrator.buyer("accept", supplier_offer, item, history))
        elif action == "walk_away":
            self._draft(neg, "walk_away", None, self.narrator.buyer("walk_away", None, item, history))
        else:
            self._draft(neg, "offer", offer, self.narrator.buyer("offer", offer, item, history, cites=cites),
                        first_cite=cites is not None and not cited_before)

    def close(self, negotiation_id: int, note: str = "נסגר ידנית") -> None:
        for d in self.store.open_drafts(negotiation_id):
            self.store.update_draft(d["id"], status="rejected")
        self.store.update_negotiation(negotiation_id, status="closed", note=note)

    def check_timeouts(self) -> None:
        wait = timedelta(days=self.policy_cfg.get("reminder_after_days", 3))
        for neg in self.store.negotiations("active"):
            out, inc = self.store.last_outbound(neg["id"]), self.store.last_inbound(neg["id"])
            if not out or (inc and inc["id"] > out["id"]) or self.store.open_drafts(neg["id"]):
                continue
            if datetime.now(timezone.utc) - _parse(out["created_at"]) < wait:
                continue
            if neg["reminders"] >= self.policy_cfg.get("max_reminders", 2):
                self._set_status(neg["id"], "closed", "אין מענה מהספק")
                continue
            self.store.update_negotiation(neg["id"], reminders=neg["reminders"] + 1)
            item = self.items[neg["sku"]]
            self._draft(neg, "reminder", None,
                        f"Following up on our message regarding {item.quantity:,} x {item.sku}. "
                        "We would appreciate your reply.")

    def flush_queue(self) -> None:
        for d in self.store.drafts("queued"):
            self._send(d["id"], approved=False)

    def tick(self) -> int:
        n = self.process_inbox()
        self.check_timeouts()
        self.flush_queue()
        return n


def main() -> None:
    ap = argparse.ArgumentParser(description="Live email negotiations")
    ap.add_argument("--start", nargs=2, metavar=("SKU", "SUPPLIER_ID"))
    ap.add_argument("--watch", action="store_true", help="keep checking the inbox")
    ap.add_argument("--once", action="store_true", help="check the inbox once")
    ap.add_argument("--status", action="store_true")
    args = ap.parse_args()

    channel = get_channel()
    if channel is None:
        raise SystemExit("Email is not configured: set NEGOTIA_EMAIL and NEGOTIA_EMAIL_PASSWORD in .env")
    engine = LiveEngine(channel)
    if args.start:
        neg = engine.start(*args.start)
        print(f"Opened {neg['tag']}. Drafts waiting for approval: {len(engine.store.drafts('pending_approval'))}")
    if args.once:
        print(f"Processed {engine.tick()} replies")
    if args.watch:
        interval = engine.policy_cfg.get("watch_interval_minutes", 5) * 60
        print(f"Watching the inbox every {interval // 60} minutes. Ctrl+C to stop.")
        while True:
            try:
                n = engine.tick()
                if n:
                    print(f"{datetime.now():%H:%M} processed {n} replies")
            except Exception as e:  # keep the watcher alive on network errors
                print(f"{datetime.now():%H:%M} error: {e}")
            time.sleep(interval)
    if args.status or not (args.start or args.once or args.watch):
        for n in engine.store.negotiations():
            print(f"{n['tag']}  {n['sku']:<16} {n['supplier_id']}  {n['status']:<16} round {n['round']}  {n['note']}")
        print(f"Pending approval: {len(engine.store.drafts('pending_approval'))}")


if __name__ == "__main__":
    main()
