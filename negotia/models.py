"""Core data types shared by every part of the simulator."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Tuple


@dataclass
class Item:
    sku: str
    description: str
    category: str
    manufacturer: str
    quantity: int
    avg_price: float
    price_spread: float
    min_lead_time_days: int
    need_by_days: int  # hard deadline: the part must arrive within this many days
    # Buyer guidelines (set by the buyer, or derived from avg_price by data.build_targets)
    target_price: float = 0.0
    red_line_price: float = 0.0
    target_lead_time_days: int = 0
    # Issues the buyer approved for this item. Price and lead time always; "payment" lets the
    # agent offer earlier payment (no sooner than min_payment_days) in exchange for a discount.
    issues: Tuple[str, ...] = ("price", "lead_time")
    min_payment_days: Optional[int] = None
    standard_payment_days: int = 60
    cost_of_capital: float = 0.08  # yearly; what paying earlier costs the company

    def effective_price(self, offer: "Offer") -> float:
        """Unit price with the cost of paying earlier than the standard terms added."""
        if offer.payment_days is None:
            return offer.unit_price
        early = max(0, self.standard_payment_days - offer.payment_days)
        return offer.unit_price * (1 + self.cost_of_capital * early / 365)

    @property
    def slack_days(self) -> int:
        """How much room there is between the fastest possible delivery and the deadline."""
        return self.need_by_days - self.min_lead_time_days


@dataclass
class Supplier:
    supplier_id: str
    name: str
    country: str
    kind: str
    categories: List[str]
    manufacturers: List[str]  # ["*"] means carries every manufacturer
    quality: float
    as9100: bool
    persona: str
    email: str = ""  # real contact address; empty = simulation only

    def carries(self, item: Item) -> bool:
        if item.category not in self.categories:
            return False
        return "*" in self.manufacturers or item.manufacturer in self.manufacturers


@dataclass
class Offer:
    unit_price: float
    lead_time_days: int
    payment_days: Optional[int] = None  # None = the standard payment terms

    def __str__(self) -> str:
        decimals = 4 if self.unit_price < 1 else 2  # rivets cost cents
        text = f"${self.unit_price:,.{decimals}f}/unit, {self.lead_time_days} days"
        return text + (f", payment within {self.payment_days} days" if self.payment_days is not None else "")


@dataclass
class Turn:
    round: int
    speaker: str  # "buyer" | "supplier" | "system"
    action: str  # "offer" | "accept" | "walk_away" | "guard"
    offer: Optional[Offer]
    message: str
    cites: Optional[Offer] = None  # a competing offer the buyer mentioned in this message
    alternatives: List[Offer] = field(default_factory=list)  # other packages offered alongside (buyer only)


@dataclass
class NegotiationResult:
    sku: str
    supplier_id: str
    buyer_type: str
    persona: str
    deal: bool
    final_offer: Optional[Offer]
    rounds: int
    transcript: List[Turn] = field(default_factory=list)
    guard_interventions: int = 0  # times the code blocked an offer beyond the red line / deadline
    escalate: bool = False  # deal is close to the red line: a human must look at it
    ended_by: str = ""  # who closed or broke off the negotiation
    critic_flags: int = 0  # buyer messages the critic stopped and replaced with the plain template
