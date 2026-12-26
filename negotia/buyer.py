"""Buyer agents. All share one interface so the experiment can swap them.

HybridBuyer      - offers come from explicit decision functions (Faratin, Sierra & Jennings
                   1998): time-dependent concession on two issues, price and lead time, with
                   weights that depend on how urgent the item is. The LLM only writes the text
                   (the OG-Narrator idea from Xia et al. 2024).
LearningBuyer    - CompetitiveBuyer plus a model of the supplier, learned from earlier
                   negotiations with it (learner.py).
ModelBuyer       - CompetitiveBuyer that estimates the supplier while the negotiation runs:
                   its concession style from the offers so far, and the round it will stop
                   talking from every supplier seen before. It makes its final offer just above
                   the supplier's estimated minimum, in time, and never concedes past it.
PackageBuyer     - CompetitiveBuyer that sends alternative packages with each counter-offer
                   (multiple equivalent simultaneous offers): a lower price for the delivery
                   time the item really needs, or for earlier payment when the buyer approved
                   that issue. The supplier picks the package it prefers.
PlusBuyer        - both.
CouncilBuyer     - CompetitiveBuyer whose parameters come from the council's plan for the item
                   (council.py); CouncilMemBuyer gives that council the supplier memory.
LLMBuyer         - baseline: the LLM decides the offers itself from the same guidelines.
OGBuyer          - the flagship paper's offer generator exactly as published (Xia et al. 2024),
                   on price only: a baseline to compare the hybrid rules with.
AcceptFirstBuyer - status-quo baseline: no negotiation, takes the first valid quote.
"""
from __future__ import annotations

import math
from typing import Dict, List, Literal, Optional, Tuple

from pydantic import BaseModel, Field

from .learner import BETAS, MAX_FIT_ERROR, Obs, ProfileBook, SupplierProfile, fit_curve, predict_ask
from .llm import LLMError, complete_structured
from .models import Item, Offer, Turn

Decision = Tuple[str, Optional[Offer], Optional[str]]  # action, offer, message (None = narrator writes it)


def is_within_limits(item: Item, offer: Offer) -> bool:
    if offer.payment_days is not None and ("payment" not in item.issues or item.min_payment_days is None
                                           or offer.payment_days < item.min_payment_days):
        return False  # payment terms the buyer did not approve for this item
    return item.effective_price(offer) <= item.red_line_price + 1e-9 and offer.lead_time_days <= item.need_by_days


class Buyer:
    name = "buyer"
    uses_competition = False
    learns = False  # does it use a supplier profile learned from earlier negotiations
    council = False  # does a council set its parameters before the negotiation
    council_memory = False  # does that council read the supplier memory

    def __init__(self, item: Item, max_rounds: int, urgent_slack_days: int = 10):
        self.item = item
        self.max_rounds = max_rounds
        self.urgent = item.slack_days <= urgent_slack_days
        # Best real offer another supplier made for the same item (set by the orchestrator before
        # each respond), and the one the buyer chose to cite in its last message.
        self.competing: Optional[Offer] = None
        self.cite: Optional[Offer] = None
        self.alternatives: List[Offer] = []  # other packages to send with the next counter-offer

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
        u_price = (it.red_line_price - it.effective_price(offer)) / (it.red_line_price - self.open_price)
        u_price = max(0.0, min(1.0, u_price))
        if offer.lead_time_days <= it.target_lead_time_days:
            u_lead = 1.0
        else:
            span = max(1, it.need_by_days - it.target_lead_time_days)
            u_lead = max(0.0, (it.need_by_days - offer.lead_time_days) / span)
        return self.w_price * u_price + self.w_lead * u_lead

    def respond(self, supplier_offer: Offer, rnd: int, history: List[Turn]) -> Decision:
        self.supplier_prices.append(self.item.effective_price(supplier_offer))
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


class LearningBuyer(CompetitiveBuyer):
    """CompetitiveBuyer that uses what it learned about this supplier. Once it can predict the
    price the supplier will accept in its last round, it keeps the target price as its ceiling
    until then, and in that round offers the predicted price plus a safety margin (never above
    the red line). Without enough history, or when the offers do not fit the model, it behaves
    exactly like CompetitiveBuyer."""

    name = "hybrid_learn"
    learns = True
    MARGIN = 0.01  # offer this much above the predicted price, to allow for prediction error
    MIN_HISTORY = 2  # earlier negotiations with this supplier needed before trusting the model
    MIN_OBS = 4  # offers to see from this supplier before citing a competitor to it

    def __init__(self, item: Item, max_rounds: int, urgent_slack_days: int = 10):
        super().__init__(item, max_rounds, urgent_slack_days)
        self.profile: Optional[SupplierProfile] = None  # set by the orchestrator
        self.obs: List[Obs] = []  # this supplier's offers before any competitor was cited
        self.cited = False
        self.holding = False
        self.used_model = False  # did the model decide an offer in this negotiation

    def to_dict(self) -> dict:
        return {**super().to_dict(), "obs": self.obs, "cited": self.cited, "used_model": self.used_model}

    def load_state(self, state: dict) -> "LearningBuyer":
        super().load_state(state)
        self.obs = [tuple(o) for o in state.get("obs", [])]
        self.cited = state.get("cited", False)
        self.used_model = state.get("used_model", False)
        return self

    def price_ceiling(self, rnd: int) -> float:
        return self.item.target_price if self.holding else super().price_ceiling(rnd)

    @property
    def learning(self) -> bool:
        return self.profile is not None and len(self.profile.betas) >= self.MIN_HISTORY

    def plan(self, lead: int) -> Optional[Tuple[int, float]]:
        """(the supplier's expected last round, the price to offer in it), or None to abstain."""
        p = self.profile
        if not self.learning:
            return None
        last = p.last_round(self.max_rounds)
        price = predict_ask(self.obs, p.beta, last, lead)
        if price is None:
            return None
        safe = price * (1 + self.MARGIN)
        # The margin must not push an offer over the target when the prediction itself is under it.
        return last, (min(safe, self.item.target_price) if price <= self.item.target_price else safe)

    def respond(self, supplier_offer: Offer, rnd: int, history: List[Turn]) -> Decision:
        it = self.item
        if not self.cited:
            self.obs.append((rnd - 1, supplier_offer.unit_price, supplier_offer.lead_time_days))
        best_lead = min(x for x in (self.best_supplier_lead, supplier_offer.lead_time_days) if x is not None)
        lead = min(self.time_offer(rnd).lead_time_days, max(best_lead, it.min_lead_time_days))
        plan = self.plan(lead)
        self.holding = plan is not None
        if plan is not None and rnd >= plan[0] and plan[1] <= it.red_line_price:
            price = round(max(plan[1], self.my_prices[-1] if self.my_prices else 0.0), 4)
            final = Offer(min(price, it.red_line_price), lead)
            c = self.competing
            if c is None or self.utility(c) <= self.utility(final) + 1e-9:
                self.supplier_prices.append(supplier_offer.unit_price)
                self.best_supplier_lead = best_lead
                self.cite = None
                if is_within_limits(it, supplier_offer) and self.utility(supplier_offer) >= self.utility(final):
                    return "accept", supplier_offer, None
                self.used_model = True
                self.my_prices.append(final.unit_price)
                return "offer", final, None
        decision = super().respond(supplier_offer, rnd, history)
        if self.cite is not None and self.learning and len(self.obs) < self.MIN_OBS:
            self.cite = None  # first watch the supplier's own curve, then use the competitor
        self.cited = self.cited or self.cite is not None
        return decision


class ModelBuyer(CompetitiveBuyer):
    """CompetitiveBuyer with an estimate of the supplier built while the negotiation runs.

    The supplier is assumed to concede along a time-dependent curve (learner.py) and to give
    its final answer in some round P, at its minimum price. Two things are estimated:
      - the concession style beta, from this supplier's offers so far: every beta in a grid is
        weighted by how well its curve fits them (Bayesian model averaging);
      - the last round P, from the walk-aways of every supplier seen so far in this run (more
        weight to this supplier's own), updated by the fact that it is still talking.
    The supplier's minimum is then the curve's price in round P. When this round is likely to
    be the supplier's last, the buyer offers just above the estimated minimum (up to the red
    line); in earlier rounds it never concedes past it. With too few offers to fit, or a poor
    fit, it behaves exactly like CompetitiveBuyer. It never reads the simulator's parameters."""

    name = "hybrid_model"
    learns = True  # receives the supplier profiles (for the walk-away rounds)
    MIN_OBS = 3  # offers needed before the estimate is used
    SIGMA = 0.003  # fit error (relative) that counts as one standard deviation
    FINAL_PROB = 0.35  # make the final offer when the chance this is the last round is at least this
    QUANTILE = 0.75  # aim at this quantile of the estimated minimum, to allow for estimation error
    MARGIN = 0.005  # and this much above it
    OWN_WEIGHT = 3.0  # a walk-away by this supplier counts this many times in the prior

    def __init__(self, item: Item, max_rounds: int, urgent_slack_days: int = 10):
        super().__init__(item, max_rounds, urgent_slack_days)
        self.profile: Optional[SupplierProfile] = None
        self.book: Optional[ProfileBook] = None
        self.obs: List[Obs] = []
        self.cited = False
        self.estimate: Optional[dict] = None  # the latest estimate, for the transcript and the tests
        self.holding = False
        self.pool: List[Tuple[float, float]] = []  # (weight, minimum price) behind the last estimate

    def beta_posterior(self) -> List[Tuple[float, object]]:
        """(weight, fit) per beta, normalised; empty when the offers do not fit any curve."""
        prior_beta = self.profile.beta if self.profile and self.profile.betas else None
        out = []
        for b in BETAS:
            f = fit_curve(self.obs, b)
            if f is None or f.spare < 1 or f.error > 3 * MAX_FIT_ERROR:
                continue
            w = math.exp(-0.5 * (f.error / self.SIGMA) ** 2)
            if prior_beta:
                w *= math.exp(-0.5 * (math.log(b / prior_beta) / 0.3) ** 2)
            out.append((w, b, f))
        total = sum(w for w, _, _ in out)
        return [(w / total, b, f) for w, b, f in out] if total > 0 else []

    def last_round_posterior(self, rnd: int) -> Dict[int, float]:
        """Probability of each last round P >= rnd; P = max_rounds + 1 means it outlasts us."""
        beyond = self.max_rounds + 1
        support = range(2, beyond + 1)
        counts = {p: 1.0 / len(support) for p in support}  # smoothing: every round possible
        if self.book:
            for sid, prof in self.book.profiles.items():
                w = self.OWN_WEIGHT if self.profile is prof else 1.0
                for r in prof.walk_rounds:
                    counts[min(max(r, 2), beyond)] += w
                if prof.negotiations and not prof.walk_rounds and prof.last_alive >= self.max_rounds:
                    counts[beyond] += w  # it was still talking at our last round
        alive = {p: c for p, c in counts.items() if p >= rnd}
        total = sum(alive.values())
        return {p: c / total for p, c in alive.items()}

    def minimum_at(self, rnd: int, lead: int) -> Optional[Tuple[float, float, float, float]]:
        """(chance this round is the supplier's last, its estimated minimum if so, its expected
        minimum otherwise, the chance it accepts the final offer), or None without a usable estimate."""
        betas = self.beta_posterior()
        if len(self.obs) < self.MIN_OBS or not betas:
            return None
        last = self.last_round_posterior(rnd)
        samples = []  # (weight, minimum price) over beta and P
        now = []
        # A supplier that outlasts us still ends in our last round: that is our final offer too.
        final_now = lambda p: min(p, self.max_rounds) == rnd  # noqa: E731
        for wb, b, f in betas:
            for p, wp in last.items():
                ask = f.ask(min(p, self.max_rounds), b, lead)
                if ask is None or ask <= 0:
                    return None
                samples.append((wb * wp, ask))
                if final_now(p):
                    now.append((wb * wp, ask))
        p_final = sum(wp for p, wp in last.items() if final_now(p))

        def quantile(pairs, q):
            pairs = sorted(pairs, key=lambda x: x[1])
            total, acc = sum(w for w, _ in pairs), 0.0
            for w, v in pairs:
                acc += w
                if acc >= q * total:
                    return v
            return pairs[-1][1]

        final = quantile(now, self.QUANTILE) if now else quantile(samples, self.QUANTILE)
        expected = sum(w * v for w, v in samples) / sum(w for w, _ in samples)
        self.pool = now or samples
        return p_final, final, expected, self.accept_chance(final * (1 + self.MARGIN))

    def accept_chance(self, price: float) -> float:
        """Estimated chance the supplier accepts this price in its final answer."""
        total = sum(w for w, _ in self.pool)
        return sum(w for w, v in self.pool if v <= price + 1e-12) / total if total else 0.0

    def respond(self, supplier_offer: Offer, rnd: int, history: List[Turn]) -> Decision:
        if not self.cited:
            self.obs.append((rnd - 1, self.item.effective_price(supplier_offer), supplier_offer.lead_time_days))
        if rnd >= self.max_rounds:
            # Our last round: the base rule takes the supplier's offer. Counter at its estimated
            # minimum instead when the expected gain outweighs the chance of losing the deal.
            mine = self.offer_at(rnd)
            c = self.competing
            if (self.estimate and mine.unit_price < supplier_offer.unit_price
                    and (c is None or self.utility(c) <= self.utility(supplier_offer) + 1e-9)
                    and self.accept_chance(self.item.effective_price(mine)) * self.utility(mine)
                    > self.utility(supplier_offer)):
                self.supplier_prices.append(self.item.effective_price(supplier_offer))
                self.cite = None
                self.my_prices.append(mine.unit_price)
                return "offer", mine, None
        decision = super().respond(supplier_offer, rnd, history)
        if self.cite is not None and len(self.obs) < self.MIN_OBS + 1:
            self.cite = None  # first watch the supplier's own curve, then use the competitor
        self.cited = self.cited or self.cite is not None
        return decision

    def price_ceiling(self, rnd: int) -> float:
        # With an estimate, the target stays the ceiling: the final offer is decided by the estimate.
        return self.item.target_price if self.holding else super().price_ceiling(rnd)

    def offer_at(self, rnd: int) -> Offer:
        it = self.item
        self.holding = len(self.obs) >= self.MIN_OBS and bool(self.beta_posterior())
        base = super().offer_at(rnd)
        est = self.minimum_at(rnd, base.lead_time_days) if self.holding else None
        self.estimate = None
        if est is None:
            self.holding = False
            return super().offer_at(rnd)
        p_final, final, expected, accept = est
        self.estimate = {"round": rnd, "p_final": round(p_final, 3), "minimum": round(final, 4),
                         "expected_minimum": round(expected, 4), "p_accept": round(accept, 3)}
        floor = self.my_prices[-1] if self.my_prices else 0.0  # no going back on a concession
        price = base.unit_price
        if p_final >= self.FINAL_PROB and final * (1 + self.MARGIN) <= it.red_line_price:
            price = final * (1 + self.MARGIN)  # likely its last round: offer just above its minimum
        else:
            price = min(price, expected * (1 + self.MARGIN))  # no need to concede past its minimum
        price = min(max(price, floor), it.red_line_price)
        c = self.competing
        if c is not None and c.lead_time_days <= base.lead_time_days:
            price = min(price, max(c.unit_price, floor))
        return Offer(round(price, 4), base.lead_time_days, base.payment_days)


class PackageMixin:
    """Sends alternative packages with each counter-offer. Every alternative is at least as good
    for the buyer as the main offer, so whichever the supplier picks, the buyer is no worse off:
      - the delivery time the item needs (its target) instead of a faster one, for a lower price:
        faster delivery than needed only costs the supplier, and through it the buyer;
      - earlier payment, for a discount larger than what paying earlier costs the company
        (only when the buyer approved payment terms for this item)."""

    PAYMENT_MULTIPLE = 2.0  # ask for this many times the company's cost of paying earlier

    def lead_discount(self, lead: int) -> Optional[float]:
        """Share of price to ask for taking the target lead time instead of lead, from how the
        supplier priced faster delivery in its own quotes (half of it, to leave it a gain).
        None when its quotes do not show that faster delivery costs it more."""
        it, quotes = self.item, sorted({(o[2], o[1]) for o in getattr(self, "quotes", [])})
        if len(quotes) >= 2 and quotes[0][0] != quotes[-1][0]:
            (l1, p1), (l2, p2) = quotes[0], quotes[-1]
            per_day = (p1 - p2) / (l2 - l1)
            if per_day > 0:
                share = 0.5 * per_day * (it.target_lead_time_days - lead) / p1
                return min(max(share, 0.005), 0.05)
        return None

    def packages(self, main: Offer) -> List[Offer]:
        it, out = self.item, []
        price = main.unit_price
        disc = self.lead_discount(main.lead_time_days) if main.lead_time_days < it.target_lead_time_days else None
        if disc is not None:
            out.append(Offer(round(price * (1 - disc), 4), it.target_lead_time_days))
        if "payment" in it.issues and it.min_payment_days is not None and main.payment_days is None:
            early = max(0, it.standard_payment_days - it.min_payment_days) / 365
            disc = self.PAYMENT_MULTIPLE * it.cost_of_capital * early
            out += [Offer(round(o.unit_price * (1 - disc), 4), o.lead_time_days, it.min_payment_days)
                    for o in [main, *out]]
        return out

    def respond(self, supplier_offer: Offer, rnd: int, history: List[Turn]) -> Decision:
        if not hasattr(self, "quotes"):
            self.quotes: List[Obs] = []
        if supplier_offer.payment_days is None:
            self.quotes.append((rnd - 1, supplier_offer.unit_price, supplier_offer.lead_time_days))
        action, offer, message = super().respond(supplier_offer, rnd, history)
        self.alternatives = self.packages(offer) if action == "offer" else []
        return action, offer, message


class PackageBuyer(PackageMixin, CompetitiveBuyer):
    name = "hybrid_pkg"


class PlusBuyer(PackageMixin, ModelBuyer):
    name = "hybrid_plus"


class CouncilBuyer(CompetitiveBuyer):
    """CompetitiveBuyer that takes its parameters from the council's plan. The decision
    functions, the price ceiling and the red-line guard are unchanged; the plan only moves the
    opening, the concession curves, the tactic mix and the issue weights."""

    name = "council"
    council = True
    WEIGHTS = {"price": (0.7, 0.3), "lead_time": (0.4, 0.6), "balanced": (0.55, 0.45)}

    def __init__(self, item: Item, max_rounds: int, urgent_slack_days: int = 10):
        super().__init__(item, max_rounds, urgent_slack_days)
        self.use_competition = True

    def apply_plan(self, plan, supplier_id: str) -> "CouncilBuyer":
        opening = plan.open_below_target
        for t in plan.suppliers:
            if t.supplier_id == supplier_id and t.open_below_target is not None:
                opening = t.open_below_target
        self.open_price = self.item.target_price * (1 - opening)
        self.beta_price, self.beta_lead = plan.beta_price, plan.beta_lead
        self.TIME_WEIGHT = plan.time_weight
        self.w_price, self.w_lead = self.WEIGHTS[plan.priority]
        self.use_competition = plan.use_competition
        return self

    def respond(self, supplier_offer: Offer, rnd: int, history: List[Turn]) -> Decision:
        if not self.use_competition:
            self.competing = None
        return super().respond(supplier_offer, rnd, history)


class CouncilMemBuyer(CouncilBuyer):
    name = "council_mem"
    council_memory = True


class OGBuyer(Buyer):
    """The offer generator of OG-Narrator (Xia et al. 2024): in turn t of T it offers
    (0.5 + 0.5 * t / T) * B and accepts any price at or below that. B, the budget, is the red
    line. The paper bargains over price only, so delivery is simply asked for by the deadline."""

    name = "og_narrator"

    def respond(self, supplier_offer: Offer, rnd: int, history: List[Turn]) -> Decision:
        it = self.item
        price = round((0.5 + 0.5 * rnd / self.max_rounds) * it.red_line_price, 4)
        if supplier_offer.unit_price <= price and is_within_limits(it, supplier_offer):
            return "accept", supplier_offer, None
        return "offer", Offer(price, it.need_by_days), None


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


BUYERS = {b.name: b for b in (HybridBuyer, CompetitiveBuyer, LearningBuyer, ModelBuyer, PackageBuyer, PlusBuyer,
                               CouncilBuyer, CouncilMemBuyer, LLMBuyer, OGBuyer, AcceptFirstBuyer)}
