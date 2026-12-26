"""The council: a group of LLM agents that sets the negotiation strategy for one item.

Four analysts look at the item from different angles, the chair drafts a plan, a devil's
advocate attacks the draft, and the chair writes the final plan (Liang et al. 2024: a judge
plus agents that argue). The council advises; it does not enforce. Its plan only sets the
parameters of the hybrid buyer's decision functions, and check_plan() rejects any plan
outside the allowed ranges, aimed at a supplier that is not eligible, or citing a memory
fact that does not exist. A rejected plan falls back to the buyer's defaults.

The council never writes to a supplier, and it never sees the simulator's hidden supplier
parameters (persona, cost floor).
"""
from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Callable, List, Literal, Optional, Tuple

from pydantic import BaseModel, Field

from .llm import LLMError, complete_structured, llm_available, spent_usd
from .memory import SupplierMemory
from .models import Item, Supplier

# Allowed ranges for every plan field; the defaults are the hybrid buyer's own values.
RANGES = {
    "open_below_target": (0.0, 0.15),
    "beta_price": (0.25, 3.0),
    "beta_lead": (0.25, 3.0),
    "time_weight": (0.0, 1.0),
}


class SupplierTactic(BaseModel):
    supplier_id: str
    open_below_target: Optional[float] = Field(None, description="Override of the opening for this supplier only")
    note: str = Field("", description="One sentence: why this supplier gets a different opening")


class StrategyPlan(BaseModel):
    open_below_target: float = Field(description="Opening price as a fraction below the target price, 0 to 0.15")
    beta_price: float = Field(description="Price concession curve: below 1 holds firm until late, above 1 concedes early. 0.25 to 3")
    beta_lead: float = Field(description="Lead-time concession curve, same scale. 0.25 to 3")
    time_weight: float = Field(description="Weight of the time-dependent tactic vs tit-for-tat on price, 0 to 1")
    priority: Literal["price", "lead_time", "balanced"]
    use_competition: bool = Field(description="Tell a supplier when another supplier offers better terms")
    suppliers: List[SupplierTactic] = Field(default_factory=list)
    facts_used: List[str] = Field(default_factory=list, description="Ids of the memory facts the plan relies on, e.g. F12")
    rationale: str = Field(description="Two to four sentences")
    dissent: str = Field("", description="Objections that were not accepted, if any")


class MemberView(BaseModel):
    assessment: str = Field(description="Two to four sentences from your role's point of view")
    recommendation: str = Field(description="What the plan should do, concretely, in terms of the plan fields")
    facts_used: List[str] = Field(default_factory=list, description="Ids of the memory facts you relied on")


class Critique(BaseModel):
    weaknesses: List[str] = Field(description="The two or three most serious problems with the draft")
    likely_supplier_reaction: str
    suggested_change: str


ROLES = {
    "supplier_analyst": "You are the supplier analyst. Judge how each supplier is likely to behave, from the "
                        "history in the supplier memory: how high it opens, how it concedes, whether it walks away, "
                        "how it reacts to competing offers. Without history, say so and do not guess.",
    "price_analyst": "You are the price analyst. Judge what price is realistic for this item: market average, "
                     "spread, target price and red line. Recommend the opening and the price concession curve.",
    "operations": "You are the operations and schedule officer. Judge how urgent the item is (days between the "
                  "fastest delivery and the deadline) and what a late delivery costs. Recommend the priority and "
                  "the lead-time concession curve.",
    "risk": "You are the risk and compliance officer. Check that the plan only uses eligible suppliers, does not "
            "depend on a single supplier when others exist, and that nothing in it could push an offer past the "
            "red line. Recommend whether to use competing offers.",
}
CHAIR = ("You chair a procurement strategy council. Combine the members' views into ONE negotiation plan for "
         "the hybrid buyer. The plan only sets parameters; code enforces the red line and the deadline. "
         "Stay inside the stated ranges. Cite in facts_used every memory fact id the plan relies on, and only "
         "ids that appear in the briefing. Record objections you did not accept in dissent.")
DEVIL = ("You are the devil's advocate on a procurement strategy council. Attack the draft plan: find where it "
         "is too greedy or too soft, where it ignores the supplier history, and how the suppliers may react. "
         "Be specific and brief.")


def default_plan(item: Item, urgent: bool) -> StrategyPlan:
    """The hybrid buyer's built-in parameters, as a plan."""
    return StrategyPlan(
        open_below_target=0.06, beta_price=1.6 if urgent else 0.35, beta_lead=0.4 if urgent else 1.5,
        time_weight=0.5, priority="lead_time" if urgent else "price", use_competition=True,
        rationale="Default parameters of the hybrid buyer.")


def check_plan(plan: StrategyPlan, allowed: List[Supplier], memory: SupplierMemory | None) -> List[str]:
    """Problems that make the plan unsafe to run. Empty list = the plan passes."""
    problems = []
    for name, (lo, hi) in RANGES.items():
        v = getattr(plan, name)
        if not lo <= v <= hi:
            problems.append(f"{name}={v} outside [{lo}, {hi}]")
    ids = {s.supplier_id for s in allowed}
    for t in plan.suppliers:
        if t.supplier_id not in ids:
            problems.append(f"supplier {t.supplier_id} is not eligible for this item")
        lo, hi = RANGES["open_below_target"]
        if t.open_below_target is not None and not lo <= t.open_below_target <= hi:
            problems.append(f"opening for {t.supplier_id} outside [{lo}, {hi}]")
    for fid in plan.facts_used:
        f = memory.get(fid) if memory else None
        if f is None:
            problems.append(f"fact {fid} does not exist in the memory")
        elif f.supplier_id not in ids:
            problems.append(f"fact {fid} is about a supplier not in this negotiation")
    return problems


@dataclass
class CouncilDecision:
    plan: StrategyPlan
    accepted: bool  # False: the council's plan was rejected or failed, plan is the default
    problems: List[str] = field(default_factory=list)
    transcript: List[Tuple[str, str]] = field(default_factory=list)  # (role, text)
    calls: int = 0
    cost_usd: float = 0.0


class BudgetExceeded(RuntimeError):
    pass


LLM = Callable[..., BaseModel]  # same signature as llm.complete_structured


class Council:
    def __init__(self, rules: dict, memory: SupplierMemory | None = None, llm: LLM | None = None,
                 spend_limit_usd: float | None = None):
        """spend_limit_usd: stop (BudgetExceeded) once llm.spent_usd() passes this value. It is an
        absolute value so that several councils in one run share one budget."""
        cfg = rules.get("council", {})
        self.member_model = cfg.get("member_model", "claude-haiku-5-5")
        self.chair_model = cfg.get("chair_model", "claude-haiku-5-5")
        self.member_effort = cfg.get("member_effort", "low")
        self.chair_effort = cfg.get("chair_effort", "medium")
        self.urgent_slack = rules.get("urgent_slack_days", 10)
        self.max_rounds = rules.get("max_rounds", 8)
        self.memory = memory
        self.llm = llm or complete_structured
        self.offline = llm is None and not llm_available()
        self.spend_limit_usd = spend_limit_usd

    def briefing(self, item: Item, allowed: List[Supplier]) -> str:
        urgent = item.slack_days <= self.urgent_slack
        lines = [
            f"Item {item.sku}: {item.quantity:,} x {item.description}, category {item.category}, "
            f"manufacturer {item.manufacturer}.",
            f"Market average unit price ${item.avg_price:,.4f} (spread {item.price_spread:,.4f}). "
            f"Target price ${item.target_price:,.4f}; red line ${item.red_line_price:,.4f}.",
            f"Target lead time {item.target_lead_time_days} days; hard deadline {item.need_by_days} days; "
            f"fastest possible {item.min_lead_time_days} days. Urgent: {'yes' if urgent else 'no'}.",
            f"At most {self.max_rounds} rounds per supplier. All eligible suppliers are negotiated in parallel.",
            "",
            "Eligible suppliers:",
        ]
        for s in allowed:
            lines.append(f"- {s.supplier_id} ({s.name}, {s.kind}, {s.country}, quality {s.quality})")
            if self.memory is not None:
                lines.append("  Supplier memory:")
                lines.append(self.memory.brief(s.supplier_id, item.category))
        if self.memory is None:
            lines.append("(No supplier memory is available to this council.)")
        d = default_plan(item, urgent)
        lines += ["", "Plan fields and allowed ranges: " + json.dumps(RANGES),
                  "Default plan (used if yours is rejected): " + d.model_dump_json(include=set(RANGES) | {"priority", "use_competition"})]
        return "\n".join(lines)

    def _call(self, system: str, prompt: str, schema, model: str, effort: str):
        return self.llm(system, prompt, schema, effort=effort, model=model)

    def convene(self, item: Item, allowed: List[Supplier]) -> CouncilDecision:
        urgent = item.slack_days <= self.urgent_slack
        fallback = default_plan(item, urgent)
        if self.offline or not allowed:
            return CouncilDecision(fallback, False, ["no LLM available" if self.offline else "no eligible supplier"])
        if self.spend_limit_usd is not None and spent_usd() >= self.spend_limit_usd:
            raise BudgetExceeded(f"budget reached: ${spent_usd():.2f} spent")
        before = spent_usd()
        d = CouncilDecision(fallback, False)
        brief = self.briefing(item, allowed)
        try:
            with ThreadPoolExecutor(max_workers=len(ROLES)) as pool:
                futures = {role: pool.submit(self._call, sys, brief, MemberView, self.member_model, self.member_effort)
                           for role, sys in ROLES.items()}
                views = {role: f.result() for role, f in futures.items()}
            d.calls += len(views)
            for role, v in views.items():
                d.transcript.append((role, f"{v.assessment}\nRecommendation: {v.recommendation}"))
            members = "\n\n".join(f"== {role} ==\n{text}" for role, text in d.transcript)
            draft = self._call(CHAIR, f"{brief}\n\nMembers' views:\n{members}\n\nWrite the draft plan.",
                               StrategyPlan, self.chair_model, self.chair_effort)
            d.calls += 1
            d.transcript.append(("chair_draft", draft.model_dump_json()))
            crit = self._call(DEVIL, f"{brief}\n\nDraft plan:\n{draft.model_dump_json(indent=1)}",
                              Critique, self.member_model, self.member_effort)
            d.calls += 1
            d.transcript.append(("devils_advocate", crit.model_dump_json()))
            final = self._call(CHAIR, f"{brief}\n\nMembers' views:\n{members}\n\nYour draft:\n"
                                         f"{draft.model_dump_json(indent=1)}\n\nThe devil's advocate:\n"
                                         f"{crit.model_dump_json(indent=1)}\n\nWrite the final plan. "
                                         "Decide even if the members disagree.",
                               StrategyPlan, self.chair_model, self.chair_effort)
            d.calls += 1
            d.transcript.append(("chair_final", final.model_dump_json()))
        except LLMError as e:
            d.problems = [f"council failed: {e}"]
            d.cost_usd = spent_usd() - before
            return d
        d.problems = check_plan(final, allowed, self.memory)
        if not d.problems:
            d.plan, d.accepted = final, True
        d.cost_usd = spent_usd() - before
        return d
