"""Simulated supplier: hidden economics + a persona, decided in code (never by the LLM).

Each (supplier, item) pair gets private parameters the buyer never sees:
  cost floor      - below this the supplier loses money and will not sell
  list price      - where the supplier opens
  standard lead   - the delivery time it quotes when nobody pushes
  minimal lead    - the fastest it can physically deliver
  expedite cost   - extra price per day of delivery shortened below the standard lead
  capital rate    - what earlier payment is worth to it (yearly), so it gives a discount for it
The persona controls how fast it concedes, how long it keeps talking, and how it
treats delivery time. This keeps the supplier consistent and stops it from simply
agreeing to everything, which is what a pure-LLM counterpart tends to do.
"""
from __future__ import annotations

import hashlib
import random
from dataclasses import dataclass
from typing import Sequence, Tuple

from .models import Item, Offer, Supplier

# markup: opening price vs avg; beta: concession curve (<1 holds out, >1 concedes early);
# patience: rounds before walking away; lead_factor: how padded its standard lead time is;
# expedite_share: price premium for going from standard to minimal lead time;
# min_margin: margin above cost it insists on even in the last round;
# match_share: how far it moves toward undercutting a competing price it is told about
# (by BEAT_MARGIN, never below its own minimum).
PERSONAS = {
    "tough": dict(markup=1.25, beta=0.35, patience=6, lead_factor=1.0, expedite_share=0.20, min_margin=0.08, match_share=0.4),
    "balanced": dict(markup=1.15, beta=1.0, patience=8, lead_factor=1.0, expedite_share=0.15, min_margin=0.04, match_share=0.7),
    "flexible": dict(markup=1.08, beta=2.2, patience=10, lead_factor=0.9, expedite_share=0.10, min_margin=0.01, match_share=0.9),
    "slow": dict(markup=1.12, beta=0.8, patience=7, lead_factor=1.5, expedite_share=0.35, min_margin=0.04, match_share=0.5),
}

PERSONA_LABELS_HE = {
    "tough": "קשוח",
    "balanced": "מאוזן",
    "flexible": "גמיש",
    "slow": "איטי",
}


def _rng(*parts: str) -> random.Random:
    digest = hashlib.sha256("|".join(parts).encode()).hexdigest()
    return random.Random(int(digest[:16], 16))


@dataclass
class HiddenParams:
    floor: float
    min_price: float  # floor plus the persona's minimum margin: the real walk-away price
    list_price: float
    standard_lead: int
    min_lead: int
    expedite_per_day: float
    beta: float
    patience: int
    match_share: float
    capital_rate: float = 0.0


STANDARD_PAYMENT_DAYS = 60
BEAT_MARGIN = 0.01  # a supplier that wants the deal tries to come in 1% under the competitor


class SupplierAgent:
    def __init__(self, supplier: Supplier, item: Item, persona: str | None = None, seed: int = 0,
                 leave_prob: float = 0.0):
        """leave_prob: chance per round that the supplier breaks off for its own reasons, whatever
        the offer. 0 (the default) keeps the supplier fully rule-based."""
        self.leave_prob = leave_prob
        # A stream of its own, so the hidden parameters do not depend on leave_prob.
        self._leave_rng = _rng("leave", supplier.supplier_id, item.sku, persona or supplier.persona, str(seed))
        self.supplier = supplier
        self.item = item
        self.persona = persona or supplier.persona
        p = PERSONAS[self.persona]
        rng = _rng(supplier.supplier_id, item.sku, self.persona, str(seed))

        avg = item.avg_price
        floor = avg * rng.uniform(0.82, 0.97)
        list_price = max(avg * p["markup"] * rng.uniform(0.97, 1.05), floor * (1 + p["min_margin"]) * 1.05)
        min_lead = item.min_lead_time_days + (rng.randint(0, 4) if supplier.kind == "distributor" else 0)
        standard_lead = max(min_lead, round(min_lead * rng.uniform(1.2, 1.8) * p["lead_factor"]))
        span = max(1, standard_lead - min_lead)
        self.params = HiddenParams(
            floor=floor,
            min_price=floor * (1 + p["min_margin"]),
            list_price=list_price,
            standard_lead=standard_lead,
            min_lead=min_lead,
            expedite_per_day=floor * p["expedite_share"] / span,
            beta=p["beta"],
            patience=p["patience"],
            match_share=p["match_share"],
            # Drawn last, so the parameters above stay what they were before payment terms existed.
            capital_rate=rng.uniform(0.04, 0.24),
        )
        self.competing_price: float | None = None  # lowest competing price the buyer has cited

    # --- economics -----------------------------------------------------------
    def expedite_cost(self, lead: int) -> float:
        return self.params.expedite_per_day * max(0, self.params.standard_lead - lead)

    def reservation_price(self, lead: int) -> float:
        """Lowest price the supplier will ever accept for this lead time."""
        return self.params.min_price + self.expedite_cost(lead)

    def asking_price(self, lead: int, rnd: int) -> float:
        """Price it currently insists on: concedes from list toward its minimum over its patience."""
        hp = self.params
        progress = min(1.0, rnd / hp.patience) ** (1 / hp.beta)
        base = hp.list_price - (hp.list_price - hp.min_price) * progress
        if self.competing_price is not None and self.competing_price < base:
            # Move part of the way toward undercutting the competitor, but never below its minimum.
            goal = max(self.competing_price * (1 - BEAT_MARGIN), hp.min_price)
            base -= hp.match_share * max(0.0, base - goal)
        return base + self.expedite_cost(lead)

    def payment_value(self, price: float, payment_days: int | None) -> float:
        """What being paid earlier than the standard terms is worth to the supplier, per unit."""
        if payment_days is None:
            return 0.0
        return price * self.params.capital_rate * max(0, STANDARD_PAYMENT_DAYS - payment_days) / 365

    def asking_for(self, lead: int, payment_days: int | None, rnd: int) -> float:
        ask = self.asking_price(lead, rnd)
        return ask - self.payment_value(ask, payment_days)

    def reservation_for(self, lead: int, payment_days: int | None) -> float:
        res = self.reservation_price(lead)
        return res - self.payment_value(res, payment_days)

    def feasible_lead(self, requested: int) -> int:
        return max(requested, self.params.min_lead)

    # --- protocol ------------------------------------------------------------
    def quote(self, requested_lead: int) -> Offer:
        """First answer to the RFQ."""
        hp = self.params
        lead = hp.standard_lead if hp.standard_lead <= requested_lead else self.feasible_lead(requested_lead)
        if self.persona == "slow":
            lead = max(lead, hp.standard_lead)
        return Offer(round(self.asking_price(lead, 0), 4), lead)

    def respond(self, offer: Offer, rnd: int, cites: Offer | None = None,
                alternatives: Sequence[Offer] = ()) -> Tuple[str, Offer | None]:
        """React to a buyer offer: ('accept', offer) | ('offer', counter) | ('walk_away', None).
        cites: a competing offer the buyer mentioned. alternatives: other packages the buyer
        offered alongside; the supplier accepts the one that leaves it the most, or counters
        on the one closest to acceptable."""
        hp = self.params
        if self.leave_prob and self._leave_rng.random() < self.leave_prob:
            return "walk_away", None
        if cites is not None:
            self.competing_price = min(cites.unit_price, self.competing_price or cites.unit_price)
        last = rnd >= hp.patience
        best, best_gap, acceptable = offer, float("-inf"), []
        for c in (offer, *alternatives):
            lead = self.feasible_lead(c.lead_time_days)
            gap = c.unit_price - self.asking_for(lead, c.payment_days, rnd)
            if lead == c.lead_time_days:
                floor = self.reservation_for(lead, c.payment_days) if last else self.asking_for(lead, c.payment_days, rnd)
                if c.unit_price >= floor - 1e-9:
                    acceptable.append((c.unit_price - floor, c))
            if gap > best_gap:
                best, best_gap = c, gap
        if acceptable:
            return "accept", max(acceptable, key=lambda x: x[0])[1]
        if last:
            # Last round: nothing at or above its minimum price, so it leaves.
            return "walk_away", None

        lead = self.feasible_lead(best.lead_time_days)
        if self.persona == "slow" and best.unit_price < self.asking_for(lead, best.payment_days, rnd):
            # Slow suppliers push their own schedule instead of paying to expedite.
            lead = max(lead, min(hp.standard_lead, self.item.need_by_days))
        return "offer", Offer(round(self.asking_for(lead, best.payment_days, rnd), 4), lead, best.payment_days)
