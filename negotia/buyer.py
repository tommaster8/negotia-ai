"""Buyer agents. All share one interface so the experiment can swap them.

HybridBuyer      - offers come from explicit decision functions (Faratin, Sierra & Jennings
                   1998): time-dependent concession on two issues, price and lead time, with
                   weights that depend on how urgent the item is. The LLM only writes the text
                   (the OG-Narrator idea from Xia et al. 2024).
LLMBuyer         - baseline: the LLM decides the offers itself from the same guidelines.
AcceptFirstBuyer - status-quo baseline: no negotiation, takes the first valid quote.
"""
from __future__ import annotations

from typing import List, Literal, Optional, Tuple

from pydantic import BaseModel, Field

from .llm import LLMError, complete_structured
from .models import Item, Offer, Turn

Decision = Tuple[str, Optional[Offer], Optional[str]]  # action, offer, message (None = narrator writes it)


def is_within_limits(item: Item, offer: Offer) -> bool:
    return offer.unit_price <= item.red_line_price + 1e-9 and offer.lead_time_days <= item.need_by_days


class Buyer:
    name = "buyer"
    uses_competition = False

    def __init__(self, item: Item, max_rounds: int, urgent_slack_days: int = 10):
        self.item = item
        self.max_rounds = max_rounds
        self.urgent = item.slack_days <= urgent_slack_days
        # Best real offer another supplier made for the same item (set by the orchestrator before
        # each respond), and the one the buyer chose to cite in its last message.
        self.competing: Optional[Offer] = None
        self.cite: Optional[Offer] = None

    def respond(self, supplier_offer: Offer, rnd: int, history: List[Turn]) -> Decision:
        raise NotImplementedError


class HybridBuyer(Buyer):
    name = "hybrid"
    OPEN_BELOW_TARGET = 0.06  # opening price is this far below the target price
    TIME_WEIGHT = 0.5  # mix of time-dependent vs behaviour-dependent (tit-for-tat) price tactic
    FINAL_ROUNDS = 2  # rounds at the end in which the buyer may go above the target price

    def __init__(self, item: Item, max_rounds: int, urgent_slack_days: int = 10):
        super().__init__(item, max_rounds, urgent_slack_days)
        # Urgent item: concede on price early and hold on lead time; otherwise the reverse.
        if self.urgent:
            self.beta_price, self.beta_lead = 1.6, 0.4
            self.w_price, self.w_lead = 0.4, 0.6
        else:
            self.beta_price, self.beta_lead = 0.35, 1.5
            self.w_price, self.w_lead = 0.7, 0.3
        self.open_price = item.target_price * (1 - self.OPEN_BELOW_TARGET)
        self.supplier_prices: List[float] = []
        self.my_prices: List[float] = []
        self.best_supplier_lead: Optional[int] = None
        self.cited_competition = False  # has this supplier been told about a competing offer yet

    def time_offer(self, rnd: int) -> Offer:
        """Faratin time-dependent tactic: alpha(t) = (t/T)^(1/beta), per issue."""
        it = self.item
        t = min(1.0, rnd / self.max_rounds)
        a_price = t ** (1 / self.beta_price)
        a_lead = t ** (1 / self.beta_lead)
        price = self.open_price + a_price * (it.red_line_price - self.open_price)
        lead = it.target_lead_time_days + a_lead * (it.need_by_days - it.target_lead_time_days)
        return Offer(price, int(round(lead)))

    def to_dict(self) -> dict:
        """Internal state, so a live negotiation can resume after a restart."""
        return {"supplier_prices": self.supplier_prices, "my_prices": self.my_prices,
                "best_supplier_lead": self.best_supplier_lead, "cited_competition": self.cited_competition}

    def load_state(self, state: dict) -> "HybridBuyer":
        self.supplier_prices = list(state.get("supplier_prices", []))
        self.my_prices = list(state.get("my_prices", []))
        self.best_supplier_lead = state.get("best_supplier_lead")
        self.cited_competition = state.get("cited_competition", False)
        return self

    def price_ceiling(self, rnd: int) -> float:
        """The target price is the ceiling for most of the negotiation; the room between the
        target and the red line opens up only in the last FINAL_ROUNDS rounds."""
        it = self.item
        start = self.max_rounds - self.FINAL_ROUNDS
        if rnd <= start:
            return it.target_price
        share = (rnd - start) / self.FINAL_ROUNDS
        return it.target_price + share * (it.red_line_price - it.target_price)

    def offer_at(self, rnd: int) -> Offer:
        """Combine the time-dependent tactic with relative tit-for-tat on price (Faratin et al.),
        and never concede delivery time the supplier has already offered."""
        it = self.item
        timed = self.time_offer(rnd)
        price = timed.unit_price
        if len(self.supplier_prices) >= 2 and self.my_prices:
            # Raise our price in proportion to how much the supplier just came down.
            tft = self.my_prices[-1] * self.supplier_prices[-2] / self.supplier_prices[-1]
            price = self.TIME_WEIGHT * price + (1 - self.TIME_WEIGHT) * tft
        if self.my_prices:
            price = max(price, self.my_prices[-1])  # no going back on a concession
        price = min(price, self.price_ceiling(rnd))
        lead = timed.lead_time_days
        if self.best_supplier_lead is not None:
            lead = min(lead, max(self.best_supplier_lead, it.min_lead_time_days))
        price = round(price, 4)
        c = self.competing
        if c is not None and c.lead_time_days <= lead:
            price = min(price, c.unit_price)  # never offer more than a competitor already asks
        return Offer(price, lead)

    def utility(self, offer: Offer) -> float:
        it = self.item
        if not is_within_limits(it, offer):
            return float("-inf")
        u_price = (it.red_line_price - offer.unit_price) / (it.red_line_price - self.open_price)
        u_price = max(0.0, min(1.0, u_price))
        if offer.lead_time_days <= it.target_lead_time_days:
            u_lead = 1.0
        else:
            span = max(1, it.need_by_days - it.target_lead_time_days)
            u_lead = max(0.0, (it.need_by_days - offer.lead_time_days) / span)
        return self.w_price * u_price + self.w_lead * u_lead

    def respond(self, supplier_offer: Offer, rnd: int, history: List[Turn]) -> Decision:
        self.supplier_prices.append(supplier_offer.unit_price)
        if self.best_supplier_lead is None or supplier_offer.lead_time_days < self.best_supplier_lead:
            self.best_supplier_lead = supplier_offer.lead_time_days
        self.cite = None
        c = self.competing
        better_elsewhere = c is not None and self.utility(c) > self.utility(supplier_offer) + 1e-9
        my_next = self.offer_at(rnd)
        # Accept when the supplier's offer is at least as good as what we would propose next,
        # unless another supplier already offers better terms.
        if not better_elsewhere and self.utility(supplier_offer) >= self.utility(my_next):
            return "accept", supplier_offer, None
        if rnd >= self.max_rounds:
            if not better_elsewhere and is_within_limits(self.item, supplier_offer):
                return "accept", supplier_offer, None
            return "walk_away", None, None
        if better_elsewhere:
            self.cite = c  # tell this supplier about the better offer (real offers only)
        self.my_prices.append(my_next.unit_price)
        return "offer", my_next, None


class CompetitiveBuyer(HybridBuyer):
    """HybridBuyer that runs all suppliers of an item side by side and uses the best real
    offer from one supplier as leverage with the others."""

    name = "hybrid_comp"
    uses_competition = True


class AcceptFirstBuyer(Buyer):
    name = "accept_first"

    def respond(self, supplier_offer: Offer, rnd: int, history: List[Turn]) -> Decision:
        if is_within_limits(self.item, supplier_offer):
            return "accept", supplier_offer, None
        return "walk_away", None, None


class LLMBuyerMove(BaseModel):
    action: Literal["offer", "accept", "walk_away"]
    unit_price: float = Field(description="Your offered unit price in USD (or the supplier's price if accepting)")
    lead_time_days: int = Field(description="Your offered lead time in days (or the supplier's if accepting)")
    message: str = Field(description="The message to send to the supplier, 2-4 sentences, English")
    reasoning: str = Field(description="One sentence: why this move")


class LLMBuyer(Buyer):
    name = "llm"

    SYSTEM = (
        "You are an autonomous procurement buyer for an aerospace company, negotiating one "
        "off-the-shelf part with one supplier over email. Negotiate both unit price and lead time. "
        "Do not squeeze the supplier below a sustainable price; aim for a fair deal that meets the targets. "
        "Never reveal your red line or deadline margin to the supplier. Each round, choose one action: "
        "'offer' (counter-offer), 'accept' (accept the supplier's last offer exactly), or 'walk_away'."
    )

    def __init__(self, item: Item, max_rounds: int, urgent_slack_days: int = 10):
        super().__init__(item, max_rounds, urgent_slack_days)
        self.last_reasoning = ""

    def respond(self, supplier_offer: Offer, rnd: int, history: List[Turn]) -> Decision:
        it = self.item
        transcript = "\n".join(
            f"[{t.speaker}] {t.action} {t.offer if t.offer else ''} :: {t.message}" for t in history
        )
        prompt = (
            f"Part: {it.quantity:,} x {it.sku} ({it.description}), category {it.category}.\n"
            f"Market average unit price: ${it.avg_price:,.4f} (+/- {it.price_spread:,.4f}).\n"
            f"Your guidelines (private): target unit price ${it.target_price:,.4f}; "
            f"absolute maximum (red line) ${it.red_line_price:,.4f}; "
            f"target lead time {it.target_lead_time_days} days; the part MUST arrive within "
            f"{it.need_by_days} days (hard deadline). Urgent item: {'yes' if self.urgent else 'no'}.\n"
            f"This is round {rnd} of at most {self.max_rounds}; after that the negotiation ends.\n\n"
            f"Conversation so far:\n{transcript}\n\n"
            f"The supplier's latest offer: {supplier_offer}. Decide your next move."
        )
        try:
            move = complete_structured(self.SYSTEM, prompt, LLMBuyerMove)
        except LLMError as e:
            raise RuntimeError(f"LLM buyer failed: {e}") from e
        self.last_reasoning = move.reasoning
        if move.action == "accept":
            return "accept", supplier_offer, move.message
        if move.action == "walk_away":
            return "walk_away", None, move.message
        return "offer", Offer(round(move.unit_price, 4), int(move.lead_time_days)), move.message


BUYERS = {b.name: b for b in (HybridBuyer, CompetitiveBuyer, LLMBuyer, AcceptFirstBuyer)}
