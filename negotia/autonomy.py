"""Autonomy levels: which buyer messages wait for the buyer's approval, and what the wait costs.

In simulation the agent's decisions do not depend on the level, so a level is applied to a
finished negotiation afterwards. Every message that waits for approval adds a delay; the
order goes out that much later, and a deal whose delay plus lead time passes the hard
deadline counts as a failure.

  1 manual     every buyer message waits, the RFQ included.
  2 target     counter-offers at or below the target price go out alone; everything else waits.
               This is the live email policy (send_policy in config/rules.json).
  3 red_line   the RFQ, every offer within the red line and accepting a deal go out alone.
               Only walking away waits.

At every level, a message that touches payment terms (in the offer, an alternative package or
the deal accepted) waits: payment is an issue the buyer approves case by case.

A binding decision is accepting a deal or walking away. One that went out without approval
is counted as unreviewed: that is the risk side of the trade-off.
"""
from __future__ import annotations

from dataclasses import dataclass

from .models import Item, NegotiationResult, Turn

LEVELS = {1: "manual", 2: "target", 3: "red_line"}
BINDING = {"accept", "walk_away"}


def needs_approval(turn: Turn, item: Item, level: int) -> bool:
    """True when this buyer message waits for the buyer's approval at this level."""
    if level not in LEVELS:
        raise ValueError(f"unknown autonomy level {level}; choose from {sorted(LEVELS)}")
    if turn.speaker != "buyer":
        return False
    if any(o.payment_days is not None for o in [turn.offer, *turn.alternatives] if o is not None):
        return True
    if level == 1:
        return True
    if level == 2:
        return not (turn.action == "offer" and turn.offer.unit_price <= item.target_price + 1e-9
                    and all(a.unit_price <= item.target_price + 1e-9 for a in turn.alternatives))
    return turn.action == "walk_away"


@dataclass
class AutonomyCost:
    approvals: int  # messages that waited for approval
    delay_days: float  # how much later the order goes out because of them
    unreviewed_binding: int  # deals accepted or walk-aways sent without approval


def assess(item: Item, result: NegotiationResult, level: int, delay_per_approval: float) -> AutonomyCost:
    """The approval workload and delay of one buyer-supplier negotiation at this level."""
    approvals = unreviewed = 0
    for t in result.transcript:
        if t.speaker != "buyer":
            continue
        if needs_approval(t, item, level):
            approvals += 1
        elif t.action in BINDING:
            unreviewed += 1
    return AutonomyCost(approvals, approvals * delay_per_approval, unreviewed)
