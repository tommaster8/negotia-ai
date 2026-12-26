"""The negotiation protocol between one buyer agent and one simulated supplier.

Round 0: buyer sends an RFQ, supplier quotes.
Round 1..T: buyer accepts / counters / walks away; supplier accepts / counters / walks away.
A red-line guard in code checks every buyer move: an offer or acceptance beyond the red
line price or the hard deadline is never sent. It is clamped and counted instead.
The critic then checks the wording of every buyer message; a message that states a wrong
number or reveals a private limit is replaced with the plain template and counted.
"""
from __future__ import annotations

from typing import List

from .buyer import Buyer, is_within_limits
from .critic import check_outgoing
from .learner import ProfileBook, SupplierProfile
from .models import Item, NegotiationResult, Offer, Supplier, Turn
from .narrator import TemplateNarrator
from .supplier_sim import SupplierAgent


def clamp_to_limits(item: Item, offer: Offer) -> Offer:
    """The offer moved back inside the red line and the deadline, on standard payment terms
    unless the item allows paying earlier."""
    pay = offer.payment_days if "payment" in item.issues and item.min_payment_days is not None else None
    pay = max(pay, item.min_payment_days) if pay is not None else None
    price = min(offer.unit_price, item.red_line_price)
    if pay is not None:  # paying earlier costs the company, so the red line applies to the effective price
        price = min(price, item.red_line_price / item.effective_price(Offer(1.0, 0, pay)))
    return Offer(round(price, 4), min(offer.lead_time_days, item.need_by_days), pay)


def needs_escalation(item: Item, offer: Offer, zone_share: float) -> bool:
    """True when the agreed price eats most of the zone between target and red line."""
    zone = item.red_line_price - item.target_price
    return zone > 0 and offer.unit_price > item.target_price + zone_share * zone


class Session:
    """One buyer vs one simulated supplier, advanced one round at a time so several
    sessions for the same item can run side by side."""

    def __init__(self, item: Item, supplier: Supplier, buyer_cls: type[Buyer], rules: dict,
                 narrator: TemplateNarrator, persona: str | None, seed: int,
                 profile: SupplierProfile | None = None, plan=None, book: ProfileBook | None = None):
        self.item, self.rules, self.narrator = item, rules, narrator
        self.max_rounds = rules.get("max_rounds", 8)
        self.sup = SupplierAgent(supplier, item, persona=persona, seed=seed,
                                 leave_prob=rules.get("simulation", {}).get("leave_prob", 0.0))
        self.buyer = buyer_cls(item, self.max_rounds, rules.get("urgent_slack_days", 10))
        if self.buyer.learns:
            self.buyer.profile = profile
            self.buyer.book = book
        if self.buyer.council and plan is not None:
            self.buyer.apply_plan(plan, supplier.supplier_id)
        self.result = NegotiationResult(item.sku, supplier.supplier_id, self.buyer.name, self.sup.persona, False, None, 0)
        self.done = False
        log = self.result.transcript
        log.append(Turn(0, "buyer", "rfq", None, narrator.rfq(item)))
        self.last_supplier = self.sup.quote(item.need_by_days)
        log.append(Turn(0, "supplier", "offer", self.last_supplier,
                        narrator.supplier("offer", self.last_supplier, item, self.sup.persona, [])))

    def standing_offer(self) -> Offer | None:
        """The supplier's real offer still on the table: the agreed deal, or its last quote
        while the negotiation is open. None once the supplier or buyer has broken off."""
        if self.result.deal:
            return self.result.final_offer
        return None if self.done else self.last_supplier

    def step(self, rnd: int, competing: Offer | None = None) -> None:
        item, result, log = self.item, self.result, self.result.transcript
        result.rounds = rnd
        self.buyer.competing = competing
        self.buyer.alternatives = []
        action, offer, message = self.buyer.respond(self.last_supplier, rnd, log)
        cites = self.buyer.cite if action == "offer" else None
        alternatives = list(self.buyer.alternatives) if action == "offer" else []

        # --- red-line guard -------------------------------------------------
        if action == "accept" and not is_within_limits(item, self.last_supplier):
            action, offer, message = "offer", clamp_to_limits(item, self.last_supplier), None
            result.guard_interventions += 1
            log.append(Turn(rnd, "system", "guard", None,
                            "Guard: the buyer tried to accept terms beyond the red line or deadline; replaced with a counter-offer."))
        elif action == "offer" and not is_within_limits(item, offer):
            offer, message = clamp_to_limits(item, offer), None
            result.guard_interventions += 1
            log.append(Turn(rnd, "system", "guard", None,
                            "Guard: the buyer's offer exceeded the red line or deadline; clamped to the limit."))

        # Every package goes through the same guard; one outside the limits is dropped.
        alts = [a for a in alternatives if is_within_limits(item, a) and a != offer]
        if len(alts) < len(alternatives):
            result.guard_interventions += 1
            log.append(Turn(rnd, "system", "guard", None,
                            "Guard: an alternative package was outside the red line, the deadline or the approved issues; dropped."))
        alternatives = alts

        message = message or self.narrator.buyer(action, offer, item, log, cites=cites, alternatives=alternatives)
        if check_outgoing(message, action, offer, item, log, cites, alternatives):
            result.critic_flags += 1
            message = TemplateNarrator.buyer(self.narrator, action, offer, item, log, cites=cites, alternatives=alternatives)
        log.append(Turn(rnd, "buyer", action, offer, message, cites, alternatives))
        if action == "accept":
            self._end(True, self.last_supplier, "buyer accepted")
            return
        if action == "walk_away":
            self._end(False, None, "buyer walked away")
            return

        s_action, s_offer = self.sup.respond(offer, rnd, cites, alternatives)
        log.append(Turn(rnd, "supplier", s_action, s_offer,
                        self.narrator.supplier(s_action, s_offer, item, self.sup.persona, log)))
        if s_action == "accept":
            self._end(True, s_offer, "supplier accepted")  # the package it chose
        elif s_action == "walk_away":
            self._end(False, None, "supplier walked away")
        else:
            self.last_supplier = s_offer
            if rnd >= self.max_rounds:
                self._end(False, None, "out of rounds")

    def _end(self, deal: bool, offer: Offer | None, ended_by: str) -> None:
        r = self.result
        r.deal, r.final_offer, r.ended_by, self.done = deal, offer, ended_by, True
        if deal:
            r.escalate = needs_escalation(self.item, offer, self.rules.get("escalation_zone_share", 0.75))


def best_competing(item: Item, buyer: Buyer, others: List[Session]) -> Offer | None:
    """The best real offer from the other suppliers, by this buyer's own utility."""
    offers = [o for o in (s.standing_offer() for s in others) if o and is_within_limits(item, o)]
    if not offers or not hasattr(buyer, "utility"):
        return None
    return max(offers, key=buyer.utility)


def negotiate_many(
    item: Item,
    suppliers: List[Supplier],
    buyer_cls: type[Buyer],
    rules: dict,
    narrator: TemplateNarrator | None = None,
    persona: str | None = None,
    seed: int = 0,
    competition: bool | None = None,
    book: ProfileBook | None = None,
    plan=None,
) -> List[NegotiationResult]:
    """Negotiate with several suppliers of one item in lockstep, round by round. With
    competition on, each buyer knows the best real offer the other suppliers have made.
    book: supplier profiles from earlier items; a learning buyer reads them, and they are
    updated only after this item is finished.
    plan: the council's strategy plan for this item (council buyers only)."""
    narrator = narrator or TemplateNarrator()
    if competition is None:
        competition = buyer_cls.uses_competition
    sessions = [Session(item, s, buyer_cls, rules, narrator, persona, seed,
                        book.get(s.supplier_id) if book else None, plan, book) for s in suppliers]
    for rnd in range(1, rules.get("max_rounds", 8) + 1):
        for s in sessions:
            if s.done:
                continue
            others = [o for o in sessions if o is not s]
            s.step(rnd, best_competing(item, s.buyer, others) if competition else None)
    if book:
        for s in sessions:
            book.update(s.result)
    return [s.result for s in sessions]


def negotiate(
    item: Item,
    supplier: Supplier,
    buyer_cls: type[Buyer],
    rules: dict,
    narrator: TemplateNarrator | None = None,
    persona: str | None = None,
    seed: int = 0,
) -> NegotiationResult:
    return negotiate_many(item, [supplier], buyer_cls, rules, narrator, persona, seed, competition=False)[0]
