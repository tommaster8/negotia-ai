"""Runs items through the full pipeline and computes the success metrics.

Pipeline per item: rule filter -> negotiate with each eligible supplier -> TOPSIS ranking ->
recommendation. Metrics follow the definition agreed with IAI: share of items whose
recommended deal meets the target price, the target lead time, and both.

    python -m negotia.experiment --buyers hybrid accept_first --personas all --seeds 3
    python -m negotia.experiment --buyers hybrid llm --personas market --narrator claude
"""
from __future__ import annotations

import argparse
import json
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

import pandas as pd

from .buyer import BUYERS
from .data import ROOT, load_items, load_rules, load_suppliers
from .decision import RankedDeal, explain, rank_deals
from .learner import ProfileBook
from .models import Item, NegotiationResult, Supplier
from .narrator import ClaudeNarrator, SimNarrator, TemplateNarrator
from .negotiation import negotiate_many
from .rules import eligible_suppliers
from .supplier_sim import PERSONAS


@dataclass
class ItemOutcome:
    item: Item
    buyer: str
    persona: str
    seed: int
    results: List[NegotiationResult]
    ranked: List[RankedDeal]
    rejected: list = field(default_factory=list)

    @property
    def recommended(self) -> Optional[RankedDeal]:
        return self.ranked[0] if self.ranked else None

    def explanation(self) -> str:
        return explain(self.item, self.ranked, self.rejected)

    def row(self) -> dict:
        it, rec = self.item, self.recommended
        o = rec.result.final_offer if rec else None
        return {
            "buyer": self.buyer,
            "persona": self.persona,
            "seed": self.seed,
            "sku": it.sku,
            "category": it.category,
            "urgent": it.slack_days <= 10,
            "suppliers_negotiated": len(self.results),
            "deal": rec is not None,
            "supplier": rec.supplier.supplier_id if rec else "",
            "unit_price": o.unit_price if o else None,
            "lead_time_days": o.lead_time_days if o else None,
            "target_price": it.target_price,
            "red_line_price": it.red_line_price,
            "target_lead_time_days": it.target_lead_time_days,
            "met_price": bool(o and o.unit_price <= it.target_price + 1e-9),
            "met_lead_time": bool(o and o.lead_time_days <= it.target_lead_time_days),
            "met_both": bool(o and o.unit_price <= it.target_price + 1e-9 and o.lead_time_days <= it.target_lead_time_days),
            "savings_vs_avg_pct": round((1 - o.unit_price / it.avg_price) * 100, 2) if o else None,
            "rounds_total": sum(r.rounds for r in self.results),
            "guard_interventions": sum(r.guard_interventions for r in self.results),
            "critic_flags": sum(r.critic_flags for r in self.results),
            "competition_cited": sum(1 for r in self.results for t in r.transcript if t.cites),
            "escalate": bool(rec and rec.result.escalate),
        }


def run_item(
    item: Item,
    suppliers: List[Supplier],
    buyer_name: str,
    rules: dict,
    narrator: TemplateNarrator | None = None,
    persona: str | None = None,
    seed: int = 0,
    book: ProfileBook | None = None,
) -> ItemOutcome:
    allowed, rejected = eligible_suppliers(item, suppliers, rules)
    results = negotiate_many(item, allowed, BUYERS[buyer_name], rules, narrator=narrator, persona=persona, seed=seed,
                             book=book)
    by_id: Dict[str, Supplier] = {s.supplier_id: s for s in suppliers}
    return ItemOutcome(item, buyer_name, persona or "market", seed, results,
                       rank_deals(item, results, by_id, rules), rejected)


def summarize(rows: pd.DataFrame, by: List[str]) -> pd.DataFrame:
    return (
        rows.groupby(by)
        .agg(
            items=("sku", "count"),
            deal_rate=("deal", "mean"),
            met_price_rate=("met_price", "mean"),
            met_lead_time_rate=("met_lead_time", "mean"),
            met_both_rate=("met_both", "mean"),
            avg_savings_vs_avg_pct=("savings_vs_avg_pct", "mean"),
            avg_rounds=("rounds_total", "mean"),
            guard_interventions=("guard_interventions", "sum"),
            critic_flags=("critic_flags", "sum"),
            escalations=("escalate", "sum"),
        )
        .round(3)
        .reset_index()
    )


def run_experiment(
    buyers: List[str],
    personas: List[Optional[str]],
    seeds: int,
    narrator: TemplateNarrator,
    items: List[Item] | None = None,
    suppliers: List[Supplier] | None = None,
    rules: dict | None = None,
    progress=None,
) -> tuple[pd.DataFrame, List[ItemOutcome]]:
    rules = rules or load_rules()
    items = items or load_items(rules=rules)
    suppliers = suppliers or load_suppliers()
    outcomes = []
    total = len(buyers) * len(personas) * seeds * len(items)
    for b in buyers:
        for p in personas:
            for seed in range(seeds):
                # A learning buyer starts every block with no history and learns item by item.
                book = ProfileBook() if BUYERS[b].learns else None
                for item in items:
                    outcomes.append(run_item(item, suppliers, b, rules, narrator, p, seed, book))
                    if progress:
                        progress(len(outcomes), total)
    return pd.DataFrame([o.row() for o in outcomes]), outcomes


def save_run(rows: pd.DataFrame, outcomes: List[ItemOutcome], out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    rows.to_csv(out_dir / "rows.csv", index=False)
    summarize(rows, ["buyer"]).to_csv(out_dir / "summary_by_buyer.csv", index=False)
    summarize(rows, ["buyer", "persona"]).to_csv(out_dir / "summary_by_buyer_persona.csv", index=False)
    with open(out_dir / "transcripts.jsonl", "w", encoding="utf-8") as f:
        for o in outcomes:
            for r in o.results:
                f.write(json.dumps({"persona_run": o.persona, "seed": o.seed, **asdict(r)}, ensure_ascii=False) + "\n")
    with open(out_dir / "recommendations.txt", "w", encoding="utf-8") as f:
        for o in outcomes:
            f.write(f"=== {o.buyer} | {o.persona} | seed {o.seed} ===\n{o.explanation()}\n\n")
    return out_dir


def main() -> None:
    ap = argparse.ArgumentParser(description="Run the negotiation experiment")
    ap.add_argument("--buyers", nargs="+", default=["hybrid", "accept_first"], choices=list(BUYERS))
    ap.add_argument("--personas", default="all",
                    help="'all' = every persona forced on all suppliers, 'market' = each supplier's own persona, "
                         "or a comma list such as tough,slow")
    ap.add_argument("--seeds", type=int, default=3)
    ap.add_argument("--narrator", choices=["template", "claude"], default="template")
    ap.add_argument("--items", type=Path, default=None, help="items CSV (default: data/items_sample.csv)")
    ap.add_argument("--suppliers", type=Path, default=None)
    ap.add_argument("--limit", type=int, default=None, help="only the first N items (to keep LLM runs cheap)")
    args = ap.parse_args()

    if args.personas == "all":
        personas = list(PERSONAS)
    elif args.personas == "market":
        personas = [None]
    else:
        personas = args.personas.split(",")

    rules = load_rules()
    items = load_items(args.items, rules) if args.items else load_items(rules=rules)
    if args.limit:
        items = items[: args.limit]
    suppliers = load_suppliers(args.suppliers) if args.suppliers else load_suppliers()
    narrator = ClaudeNarrator() if args.narrator == "claude" else SimNarrator()

    rows, outcomes = run_experiment(args.buyers, personas, args.seeds, narrator, items, suppliers, rules,
                                    progress=lambda i, n: print(f"{i}/{n}") if i % max(1, n // 10) == 0 else None)
    out = ROOT / "results" / datetime.now().strftime("%Y%m%d-%H%M%S")
    n = 1
    while out.exists():  # two runs in the same second must not overwrite each other
        n += 1
        out = out.with_name(f"{out.name.split('_')[0]}_{n}")
    out = save_run(rows, outcomes, out)
    pd.set_option("display.width", 200)
    print(summarize(rows, ["buyer"]).to_string(index=False))
    print(f"\nSaved to {out}")


if __name__ == "__main__":
    main()
