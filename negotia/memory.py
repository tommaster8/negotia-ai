"""Supplier memory: what the buyer has learned about each supplier, as facts with a time span.

It follows the data model of Graphiti (Rasmussen et al. 2025): every fact comes from an
episode (a negotiation, an email), and has a time from which it is valid. When a newer
episode says something different about the same thing, the old fact is not deleted: it is
marked invalid from that time, so the history stays readable ("what did this supplier ask
last year?").

This class is a local, in-process store. graph_memory.GraphitiMemory keeps the same facts in
Graphiti itself (an embedded Kuzu graph). Either way the facts are written by code from the
structured negotiation result, so no model call is needed and no number is invented.
new_memory() picks the backend from config/rules.json.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional

from .learner import fit_beta, observations
from .models import Item, NegotiationResult

# Relations that hold one current value per (supplier, category). A newer value invalidates
# the older one. Every other relation is an event and stays valid.
SINGLE_VALUED = {"opening_vs_avg", "final_vs_avg", "rounds_used", "concession_style", "lead_vs_need"}


@dataclass
class Fact:
    id: str
    supplier_id: str
    relation: str
    value: float | str
    text: str
    category: str
    source: str  # the episode the fact came from
    valid_at: int
    invalid_at: Optional[int] = None

    @property
    def current(self) -> bool:
        return self.invalid_at is None


@dataclass
class Episode:
    id: str
    name: str
    time: int
    body: str


@dataclass
class SupplierMemory:
    facts: List[Fact] = field(default_factory=list)
    episodes: Dict[str, Episode] = field(default_factory=dict)
    clock: int = 0  # simulated time: one tick per item

    def get(self, fact_id: str) -> Optional[Fact]:
        return next((f for f in self.facts if f.id == fact_id), None)

    def all_facts(self) -> List[Fact]:
        return list(self.facts)

    def episode(self, episode_id: str) -> Optional[Episode]:
        return self.episodes.get(episode_id)

    def close(self) -> None:
        pass

    def add_episode(self, name: str, body: str) -> Episode:
        ep = Episode(f"E{len(self.episodes) + 1}", name, self.clock, body)
        self.episodes[ep.id] = ep
        return ep

    def add_fact(self, episode: Episode, supplier_id: str, relation: str, value, text: str, category: str) -> Fact:
        if relation in SINGLE_VALUED:
            for f in self.facts:
                if f.current and f.supplier_id == supplier_id and f.relation == relation and f.category == category:
                    f.invalid_at = episode.time
        fact = Fact(f"F{len(self.facts) + 1}", supplier_id, relation, value, text, category, episode.id, episode.time)
        self.facts.append(fact)
        return fact

    def about(self, supplier_id: str, category: str | None = None, history: bool = False) -> List[Fact]:
        """Facts about one supplier, most recent first. Facts from other categories count too,
        but the item's own category comes first."""
        out = [f for f in self.facts if f.supplier_id == supplier_id and (history or f.current)]
        return sorted(out, key=lambda f: (f.category != category, -f.valid_at))

    def brief(self, supplier_id: str, category: str, limit: int = 8) -> str:
        """Short text for a council prompt. Every line carries its fact id, so a plan can cite it."""
        facts = self.about(supplier_id, category)[:limit]
        if not facts:
            return "  (no history with this supplier)"
        return "\n".join(f"  [{f.id}] ({f.category}, t={f.valid_at}) {f.text}" for f in facts)

    def record(self, item: Item, results: List[NegotiationResult], plan_note: str = "") -> None:
        """Write what one finished item taught us, then advance the clock."""
        for r in results:
            ep = self.add_episode(f"{item.sku} with {r.supplier_id}", f"negotiation of {item.sku}; {plan_note}")
            self._facts_from(ep, item, r)
        self.clock += 1

    def _facts_from(self, ep: Episode, item: Item, r: NegotiationResult) -> None:
        sid, cat, avg = r.supplier_id, item.category, item.avg_price
        quotes = [t for t in r.transcript if t.speaker == "supplier" and t.offer]
        if quotes:
            first = quotes[0].offer
            pct = (first.unit_price / avg - 1) * 100
            self.add_fact(ep, sid, "opening_vs_avg", round(pct, 1),
                          f"opened at {pct:+.1f}% vs market average", cat)
            gap = first.lead_time_days - item.need_by_days
            self.add_fact(ep, sid, "lead_vs_need", gap,
                          f"first quoted lead time {first.lead_time_days} days, {gap:+d} days vs the deadline", cat)
        if r.deal and r.final_offer:
            pct = (r.final_offer.unit_price / avg - 1) * 100
            self.add_fact(ep, sid, "final_vs_avg", round(pct, 1), f"closed at {pct:+.1f}% vs market average", cat)
            self.add_fact(ep, sid, "rounds_used", r.rounds, f"closed after {r.rounds} rounds", cat)
        else:
            self.add_fact(ep, sid, "no_deal", r.rounds, f"no deal: {r.ended_by or 'ended'} in round {r.rounds}", cat)
        beta = fit_beta(observations(r.transcript))
        if beta is not None:
            style = "holds out, then concedes late" if beta < 1 else "concedes early" if beta > 1 else "concedes steadily"
            self.add_fact(ep, sid, "concession_style", beta, f"{style} (fitted beta {beta})", cat)
        cited = [i for i, t in enumerate(r.transcript) if t.speaker == "buyer" and t.cites]
        if cited:
            before = [t.offer.unit_price for t in r.transcript[:cited[0]] if t.speaker == "supplier" and t.offer]
            after = [t.offer.unit_price for t in r.transcript[cited[0]:] if t.speaker == "supplier" and t.offer]
            if before and after:
                moved = (1 - min(after) / before[-1]) * 100
                verb = f"came down {moved:.1f}%" if moved > 0.05 else "did not come down"
                self.add_fact(ep, sid, "reacts_to_competition", round(moved, 1),
                              f"after hearing of a better competing offer, {verb}", cat)


def new_memory(rules: dict) -> SupplierMemory:
    """The supplier memory configured in rules.json: "local" or "graphiti"."""
    cfg = rules.get("memory", {})
    if cfg.get("backend", "local") == "graphiti":
        from .graph_memory import GraphitiMemory

        return GraphitiMemory(cfg.get("graphiti_path") or ":memory:")
    return SupplierMemory()


def fill_from_simulation(memory: SupplierMemory, rules: dict, seed: int = 0, persona: str | None = None) -> list:
    """Negotiate every sample item with the competitive buyer (no LLM, no cost) and record
    the results. Returns the items, in the order of the memory's clock."""
    from .buyer import CompetitiveBuyer
    from .data import load_items, load_suppliers
    from .narrator import TemplateNarrator
    from .negotiation import negotiate_many
    from .rules import eligible_suppliers

    items, suppliers = load_items(rules=rules), load_suppliers()
    for item in items:
        allowed, _ = eligible_suppliers(item, suppliers, rules)
        memory.record(item, negotiate_many(item, allowed, CompetitiveBuyer, rules, TemplateNarrator(),
                                           persona=persona, seed=seed))
    return items
