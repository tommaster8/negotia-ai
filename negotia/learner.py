"""Supplier learner: an opponent model built only from what the buyer can observe.

It assumes the supplier concedes along a time-dependent curve (Faratin, Sierra & Jennings
1998), plus a premium for faster delivery:

    ask(r, lead) = A - D * r^(1/beta) - e * lead

beta is the supplier's concession style. It is learned from earlier negotiations with the
same supplier, together with the round in which that supplier usually stops talking.
A, D and e belong to one negotiation and are fitted from the offers seen so far in it.
The model then predicts the price the supplier is expected to accept in its last round.

The learner never reads the simulator's hidden parameters, and it abstains (returns None)
when it has too little history or when the offers do not fit the curve.
"""
from __future__ import annotations

import statistics
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import numpy as np

from .models import NegotiationResult, Turn

Obs = Tuple[int, float, int]  # round, unit price, lead time in days

BETAS = [0.25, 0.3, 0.35, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0, 1.2, 1.5, 1.8, 2.2, 2.6, 3.0]
MAX_FIT_ERROR = 0.005  # abstain when the curve misses the observed prices by more than 0.5%


def observations(transcript: List[Turn]) -> List[Obs]:
    """The supplier's offers up to the first time the buyer cited a competitor. Later offers
    react to the competitor as well, so they no longer show the supplier's own curve."""
    out: List[Obs] = []
    for t in transcript:
        if t.speaker == "buyer" and t.cites:
            break
        if t.speaker == "supplier" and t.action == "offer" and t.offer:
            out.append((t.round, t.offer.unit_price, t.offer.lead_time_days))
    return out


@dataclass
class Fit:
    a: float
    d: float
    e: Optional[float]  # None when every observed offer had the same lead time
    lead: int  # the observed lead time, when e is None
    error: float  # root mean square error, relative to the mean price
    spare: int  # observations beyond the number of fitted parameters

    def ask(self, rnd: int, beta: float, lead: int) -> Optional[float]:
        if self.e is None:
            if lead < self.lead:
                return None  # faster delivery than ever quoted: the premium is unknown
            return self.a - self.d * rnd ** (1 / beta)
        return self.a - self.d * rnd ** (1 / beta) - self.e * lead


def fit_curve(obs: List[Obs], beta: float) -> Optional[Fit]:
    """Least-squares fit of A, D and e for a given beta."""
    if len(obs) < 2:
        return None
    rounds = np.array([o[0] for o in obs], dtype=float)
    prices = np.array([o[1] for o in obs], dtype=float)
    leads = np.array([o[2] for o in obs], dtype=float)
    cols = [np.ones_like(rounds), -(rounds ** (1 / beta))]
    with_lead = len(set(leads)) > 1
    if with_lead:
        cols.append(-leads)
    x = np.column_stack(cols)
    if len(obs) < x.shape[1]:
        return None
    coef, *_ = np.linalg.lstsq(x, prices, rcond=None)
    if with_lead and coef[2] < -1e-9:
        return None  # faster delivery cannot be cheaper
    if coef[1] * rounds.max() ** (1 / beta) <= 1e-4 * prices.mean():
        return None  # the supplier did not come down: nothing to extrapolate
    error = float(np.sqrt(np.mean((x @ coef - prices) ** 2)) / prices.mean())
    return Fit(float(coef[0]), float(coef[1]), float(coef[2]) if with_lead else None,
               int(leads[0]), error, len(obs) - x.shape[1])


def fit_beta(obs: List[Obs]) -> Optional[float]:
    """The concession style that best explains one finished negotiation."""
    fits = [(f.error, b) for b in BETAS if (f := fit_curve(obs, b)) is not None and f.spare >= 1]
    if not fits:
        return None
    error, beta = min(fits)
    return beta if error <= MAX_FIT_ERROR else None


def predict_ask(obs: List[Obs], beta: float, rnd: int, lead: int) -> Optional[float]:
    """The price the supplier is expected to ask in round rnd for this lead time."""
    f = fit_curve(obs, beta)
    if f is None or f.spare < 1 or f.error > MAX_FIT_ERROR:
        return None
    price = f.ask(rnd, beta, lead)
    if price is None or price <= 0 or price > max(o[1] for o in obs) * 1.5:
        return None
    return price


@dataclass
class SupplierProfile:
    """What earlier negotiations taught us about one supplier."""
    betas: List[float] = field(default_factory=list)
    walk_rounds: List[int] = field(default_factory=list)
    last_alive: int = 0  # latest round in which the supplier was still answering
    negotiations: int = 0

    @property
    def beta(self) -> Optional[float]:
        return statistics.median(self.betas) if self.betas else None

    def last_round(self, max_rounds: int) -> int:
        """The round in which the supplier is expected to give its final answer. Without a
        walk-away on record this is a careful guess: the latest round we have seen it answer."""
        if self.walk_rounds:
            return min(min(self.walk_rounds), max_rounds)
        return min(max(self.last_alive, 1), max_rounds)

    def update(self, transcript: List[Turn]) -> None:
        self.negotiations += 1
        for t in transcript:
            if t.speaker != "supplier" or t.round == 0:
                continue
            if t.action == "walk_away":
                self.walk_rounds.append(t.round)
            elif t.action == "offer":
                self.last_alive = max(self.last_alive, t.round + 1)
            elif t.action == "accept":
                self.last_alive = max(self.last_alive, t.round)
        beta = fit_beta(observations(transcript))
        if beta is not None:
            self.betas.append(beta)


class ProfileBook:
    """Profiles of all suppliers, updated after every finished negotiation."""

    def __init__(self) -> None:
        self.profiles: Dict[str, SupplierProfile] = {}

    def get(self, supplier_id: str) -> SupplierProfile:
        return self.profiles.setdefault(supplier_id, SupplierProfile())

    def update(self, result: NegotiationResult) -> None:
        self.get(result.supplier_id).update(result.transcript)
