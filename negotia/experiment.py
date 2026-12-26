"""Runs items through the full pipeline and computes the success metrics.

Pipeline per item: rule filter -> negotiate with each eligible supplier -> TOPSIS ranking ->
recommendation. Metrics follow the definition agreed with IAI: share of items whose
recommended deal meets the target price, the target lead time, and both.

    python -m negotia.experiment --buyers hybrid accept_first --personas all --seeds 3
    python -m negotia.experiment --buyers hybrid llm --personas market --narrator claude
    python -m negotia.experiment --buyers hybrid_comp council council_mem --limit 5 --seeds 1 --budget 3
    python -m negotia.experiment --buyers hybrid_comp --autonomy 1 2 3 --approval-delay 0.5 1 2
    python -m negotia.experiment --buyers hybrid_comp hybrid_model hybrid_pkg hybrid_plus --issues payment
"""
from __future__ import annotations

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

import pandas as pd

from .autonomy import LEVELS, assess
from .buyer import BUYERS
from .council import BudgetExceeded, Council, CouncilDecision
from .data import ROOT, load_items, load_rules, load_suppliers
from .decision import RankedDeal, explain, rank_deals
from .learner import ProfileBook
from .llm import spent_usd
from .memory import new_memory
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
    decision: Optional[CouncilDecision] = None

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
            "payment_days": o.payment_days if o else None,
            "effective_price": round(it.effective_price(o), 4) if o else None,
            "lead_time_days": o.lead_time_days if o else None,
            "target_price": it.target_price,
            "red_line_price": it.red_line_price,
            "target_lead_time_days": it.target_lead_time_days,
            "met_price": bool(o and it.effective_price(o) <= it.target_price + 1e-9),
            "met_lead_time": bool(o and o.lead_time_days <= it.target_lead_time_days),
            "met_both": bool(o and it.effective_price(o) <= it.target_price + 1e-9
                             and o.lead_time_days <= it.target_lead_time_days),
            "savings_vs_avg_pct": round((1 - it.effective_price(o) / it.avg_price) * 100, 2) if o else None,
            "packages_offered": sum(len(t.alternatives) for r in self.results for t in r.transcript),
            "package_chosen": bool(rec and rec.result.final_offer not in
                                   [t.offer for t in rec.result.transcript if t.speaker == "buyer"]
                                   and any(rec.result.final_offer in t.alternatives for t in rec.result.transcript)),
            "rounds_total": sum(r.rounds for r in self.results),
            "guard_interventions": sum(r.guard_interventions for r in self.results),
            "critic_flags": sum(r.critic_flags for r in self.results),
            "competition_cited": sum(1 for r in self.results for t in r.transcript if t.cites),
            "escalate": bool(rec and rec.result.escalate),
            "council_plan_used": bool(self.decision and self.decision.accepted),
            "council_calls": self.decision.calls if self.decision else 0,
            "council_cost_usd": round(self.decision.cost_usd, 4) if self.decision else 0.0,
        }

    def autonomy_row(self, level: int, delay_per_approval: float) -> dict:
        """row() at one autonomy level: the recommended order goes out after its approvals,
        and an order that then arrives after the hard deadline is a failure."""
        row = self.row()
        rec = self.recommended
        costs = {r.supplier_id: assess(self.item, r, level, delay_per_approval) for r in self.results}
        delay = costs[rec.result.supplier_id].delay_days if rec else 0.0
        total = rec.result.final_offer.lead_time_days + delay if rec else None
        late = bool(rec and total > self.item.need_by_days)
        met_lead = bool(rec and not late and total <= self.item.target_lead_time_days)
        row.update({
            "autonomy": level,
            "approval_delay_days": delay_per_approval,
            "approvals": sum(c.approvals for c in costs.values()),
            "delay_days": delay,
            "total_days": total,
            "late": late,
            "met_lead_time": met_lead,
            "met_both": met_lead and row["met_price"] and not late,
            "unreviewed_binding": sum(c.unreviewed_binding for c in costs.values()),
        })
        return row


def run_item(
    item: Item,
    suppliers: List[Supplier],
    buyer_name: str,
    rules: dict,
    narrator: TemplateNarrator | None = None,
    persona: str | None = None,
    seed: int = 0,
    book: ProfileBook | None = None,
    council: Council | None = None,
) -> ItemOutcome:
    allowed, rejected = eligible_suppliers(item, suppliers, rules)
    decision = council.convene(item, allowed) if council else None
    results = negotiate_many(item, allowed, BUYERS[buyer_name], rules, narrator=narrator, persona=persona, seed=seed,
                             book=book, plan=decision.plan if decision else None)
    if council and council.memory is not None:
        note = "council plan used" if decision.accepted else "default plan"
        council.memory.record(item, results, note)
    by_id: Dict[str, Supplier] = {s.supplier_id: s for s in suppliers}
    return ItemOutcome(item, buyer_name, persona or "market", seed, results,
                       rank_deals(item, results, by_id, rules), rejected, decision)


def summarize(rows: pd.DataFrame, by: List[str]) -> pd.DataFrame:
    extra = {}
    if "autonomy" in rows:
        by = by + ["autonomy", "approval_delay_days"]
        extra = dict(approvals_per_item=("approvals", "mean"), avg_delay_days=("delay_days", "mean"),
                     late=("late", "sum"), unreviewed_binding=("unreviewed_binding", "sum"))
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
            council_plans_used=("council_plan_used", "sum"),
            council_cost_usd=("council_cost_usd", "sum"),
            **extra,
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
    budget_usd: float | None = None,
    workers: int = 1,
    council_llm=None,
    autonomy: List[int] | None = None,
    approval_delays: List[float] | None = None,
) -> tuple[pd.DataFrame, List[ItemOutcome]]:
    """budget_usd caps what the councils may spend in this run; once it is reached the run
    stops early and returns what it has (a council buyer's block is never half-planned).
    workers: blocks (buyer, persona, seed) run side by side; a block itself is sequential
    because the learner and the supplier memory learn item by item.
    autonomy: levels to score every outcome at (one row per outcome, level and delay); the
    negotiations themselves run once, since the agent's decisions do not depend on the level.
    approval_delays: days each approval adds (default: autonomy.approval_delay_days in the rules)."""
    if council_llm is None and budget_usd is None and any(BUYERS[b].council for b in buyers):
        raise ValueError("a council run calls the paid API: set budget_usd")
    rules = rules or load_rules()
    items = items or load_items(rules=rules)
    suppliers = suppliers or load_suppliers()
    limit = spent_usd() + budget_usd if budget_usd is not None else None
    blocks = [(b, p, seed) for b in buyers for p in personas for seed in range(seeds)]
    total = len(blocks) * len(items)
    done = []

    def run_block(block) -> List[ItemOutcome]:
        b, p, seed = block
        cls = BUYERS[b]
        # A learning buyer and a council with memory start every block with no history.
        book = ProfileBook() if cls.learns else None
        council = None
        if cls.council:
            council = Council(rules, new_memory(rules) if cls.council_memory else None, llm=council_llm,
                              spend_limit_usd=limit)
        out = []
        for item in items:
            try:
                out.append(run_item(item, suppliers, b, rules, narrator, p, seed, book, council))
            except BudgetExceeded:
                break
            done.append(1)
            if progress:
                progress(len(done), total)
        if council and council.memory is not None:
            council.memory.close()
        return out

    if workers > 1:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            per_block = list(pool.map(run_block, blocks))
    else:
        per_block = [run_block(bl) for bl in blocks]
    outcomes = [o for block in per_block for o in block]
    if autonomy:
        delays = approval_delays or [rules.get("autonomy", {}).get("approval_delay_days", 1.0)]
        rows = [o.autonomy_row(lv, d) for o in outcomes for lv in autonomy for d in delays]
    else:
        rows = [o.row() for o in outcomes]
    return pd.DataFrame(rows), outcomes


def save_run(rows: pd.DataFrame, outcomes: List[ItemOutcome], out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    rows.to_csv(out_dir / "rows.csv", index=False)
    summarize(rows, ["buyer"]).to_csv(out_dir / "summary_by_buyer.csv", index=False)
    summarize(rows, ["buyer", "persona"]).to_csv(out_dir / "summary_by_buyer_persona.csv", index=False)
    with open(out_dir / "transcripts.jsonl", "w", encoding="utf-8") as f:
        for o in outcomes:
            for r in o.results:
                f.write(json.dumps({"persona_run": o.persona, "seed": o.seed, **asdict(r)}, ensure_ascii=False) + "\n")
    with open(out_dir / "council.jsonl", "w", encoding="utf-8") as f:
        for o in outcomes:
            d = o.decision
            if d is None:
                continue
            f.write(json.dumps({"buyer": o.buyer, "persona": o.persona, "seed": o.seed, "sku": o.item.sku,
                                "accepted": d.accepted, "problems": d.problems, "plan": d.plan.model_dump(),
                                "calls": d.calls, "cost_usd": d.cost_usd,
                                "transcript": [{"role": r, "text": t} for r, t in d.transcript]},
                               ensure_ascii=False) + "\n")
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
    ap.add_argument("--budget", type=float, default=2.0,
                    help="USD the councils may spend in this run; the run stops early when it is reached")
    ap.add_argument("--workers", type=int, default=1, help="blocks to run side by side")
    ap.add_argument("--issues", default=None,
                    help="extra issues approved for every item, e.g. payment (default: from the rules and the data)")
    ap.add_argument("--autonomy", nargs="+", type=int, choices=sorted(LEVELS), default=None,
                    help="score each outcome at these autonomy levels (1 manual, 2 target, 3 red_line)")
    ap.add_argument("--approval-delay", nargs="+", type=float, default=None,
                    help="days each approval adds (default: from the rules); several values for a sensitivity check")
    args = ap.parse_args()

    if args.personas == "all":
        personas = list(PERSONAS)
    elif args.personas == "market":
        personas = [None]
    else:
        personas = args.personas.split(",")

    rules = load_rules()
    if args.issues:
        rules.setdefault("packages", {})["default_issues"] = ["price", "lead_time", *args.issues.split(",")]
    items = load_items(args.items, rules) if args.items else load_items(rules=rules)
    if args.limit:
        items = items[: args.limit]
    suppliers = load_suppliers(args.suppliers) if args.suppliers else load_suppliers()
    narrator = ClaudeNarrator() if args.narrator == "claude" else SimNarrator()

    rows, outcomes = run_experiment(args.buyers, personas, args.seeds, narrator, items, suppliers, rules,
                                    progress=lambda i, n: print(f"{i}/{n}") if i % max(1, n // 10) == 0 else None,
                                    budget_usd=args.budget, workers=args.workers,
                                    autonomy=args.autonomy, approval_delays=args.approval_delay)
    out = ROOT / "results" / datetime.now().strftime("%Y%m%d-%H%M%S")
    n = 1
    while out.exists():  # two runs in the same second must not overwrite each other
        n += 1
        out = out.with_name(f"{out.name.split('_')[0]}_{n}")
    out = save_run(rows, outcomes, out)
    pd.set_option("display.width", 200)
    print(summarize(rows, ["buyer"]).to_string(index=False))
    expected = len(args.buyers) * len(personas) * args.seeds * len(items)
    if args.autonomy:
        expected *= len(args.autonomy) * len(args.approval_delay or [None])
    if len(rows) < expected:
        print(f"\nStopped early: the ${args.budget:.2f} budget was reached ({len(rows)}/{expected} items).")
    print(f"LLM cost of this run: ${spent_usd():.2f}")
    print(f"\nSaved to {out}")


if __name__ == "__main__":
    main()
