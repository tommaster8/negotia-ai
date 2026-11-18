import pytest

from negotia.buyer import CompetitiveBuyer, CouncilBuyer
from negotia.council import Council, Critique, MemberView, StrategyPlan, SupplierTactic, check_plan, default_plan
from negotia.data import load_items, load_rules, load_suppliers
from negotia.experiment import run_experiment
from negotia.memory import SupplierMemory
from negotia.models import Item, NegotiationResult, Offer, Turn
from negotia.narrator import TemplateNarrator
from negotia.negotiation import negotiate_many
from negotia.rules import eligible_suppliers


def setup():
    rules = load_rules()
    item = load_items(rules=rules)[0]
    allowed, _ = eligible_suppliers(item, load_suppliers(), rules)
    return rules, item, allowed


def plan(**kw):
    base = dict(open_below_target=0.04, beta_price=0.8, beta_lead=1.0, time_weight=0.5, priority="balanced",
                use_competition=True, rationale="test")
    return StrategyPlan(**{**base, **kw})


class FakeLLM:
    """Stands in for the model: records the calls and returns a fixed plan."""

    def __init__(self, final: StrategyPlan):
        self.final, self.calls = final, []

    def __call__(self, system, prompt, schema, effort="medium", model=None):
        self.calls.append((schema.__name__, model, prompt))
        if schema is MemberView:
            return MemberView(assessment="ok", recommendation="keep defaults")
        if schema is Critique:
            return Critique(weaknesses=["too soft"], likely_supplier_reaction="holds", suggested_change="open lower")
        return self.final


def result(sid, item, quotes, deal=True):
    t = [Turn(r, "supplier", "offer", Offer(p, 30), "") for r, p in enumerate(quotes)]
    return NegotiationResult(item.sku, sid, "x", "p", deal, Offer(quotes[-1], 30) if deal else None, len(quotes) - 1, t)


def test_memory_keeps_history_and_invalidates_old_values():
    _, item, _ = setup()
    m = SupplierMemory()
    m.record(item, [result("S1", item, [item.avg_price * 1.2, item.avg_price * 1.1])])
    m.record(item, [result("S1", item, [item.avg_price * 1.3, item.avg_price * 1.25])])
    current = [f for f in m.about("S1") if f.relation == "opening_vs_avg"]
    history = [f for f in m.about("S1", history=True) if f.relation == "opening_vs_avg"]
    assert len(current) == 1 and current[0].value == pytest.approx(30.0)
    assert len(history) == 2 and history[1].invalid_at == 1  # the older value is kept, marked invalid
    assert all(m.episodes[f.source] for f in m.facts)  # every fact has a source episode
    assert "[F" in m.brief("S1", item.category)


def test_check_plan_rejects_unsafe_plans():
    _, item, allowed = setup()
    m = SupplierMemory()
    m.record(item, [result(allowed[0].supplier_id, item, [item.avg_price, item.avg_price * 0.98])])
    fid = m.facts[0].id
    assert check_plan(plan(facts_used=[fid]), allowed, m) == []
    assert check_plan(plan(open_below_target=0.3), allowed, m)  # out of range
    assert check_plan(plan(suppliers=[SupplierTactic(supplier_id="NOPE")]), allowed, m)  # not eligible
    assert check_plan(plan(facts_used=["F999"]), allowed, m)  # invented fact
    assert check_plan(plan(facts_used=[fid]), allowed, None)  # no memory at all


def test_council_runs_all_roles_and_accepts_a_valid_plan():
    rules, item, allowed = setup()
    llm = FakeLLM(plan(open_below_target=0.1))
    d = Council(rules, SupplierMemory(), llm=llm).convene(item, allowed)
    assert d.accepted and d.plan.open_below_target == 0.1
    assert d.calls == 7 and [c[0] for c in llm.calls].count("MemberView") == 4
    assert [r for r, _ in d.transcript][-1] == "chair_final"


def test_rejected_plan_falls_back_to_defaults():
    rules, item, allowed = setup()
    d = Council(rules, None, llm=FakeLLM(plan(beta_price=9.0))).convene(item, allowed)
    assert not d.accepted and d.problems
    assert d.plan == default_plan(item, item.slack_days <= rules["urgent_slack_days"])


def test_council_never_sees_hidden_supplier_persona():
    rules, item, allowed = setup()
    text = Council(rules, SupplierMemory(), llm=FakeLLM(plan())).briefing(item, allowed)
    assert "persona" not in text
    for s in allowed:
        assert f"{s.supplier_id} ({s.name}, {s.kind}, {s.country}, quality {s.quality})" in text


def test_plan_moves_buyer_parameters_and_guard_still_holds():
    rules, item, allowed = setup()
    b = CouncilBuyer(item, 8).apply_plan(plan(open_below_target=0.12, priority="price", use_competition=False), "S")
    assert b.open_price == pytest.approx(item.target_price * 0.88) and not b.use_competition
    greedy = plan(open_below_target=0.0, beta_price=3.0, time_weight=1.0)  # concedes as fast as allowed
    for r in negotiate_many(item, allowed, CouncilBuyer, rules, TemplateNarrator(), persona="tough", seed=1, plan=greedy):
        for t in r.transcript:
            if t.speaker == "buyer" and t.offer:
                assert t.offer.unit_price <= item.red_line_price + 1e-9


def test_default_plan_reproduces_competitive_buyer():
    rules, item, allowed = setup()
    d = default_plan(item, item.slack_days <= rules["urgent_slack_days"])
    a = negotiate_many(item, allowed, CompetitiveBuyer, rules, TemplateNarrator(), persona="balanced", seed=2)
    b = negotiate_many(item, allowed, CouncilBuyer, rules, TemplateNarrator(), persona="balanced", seed=2, plan=d)
    assert [r.final_offer for r in a] == [r.final_offer for r in b]


def test_experiment_runs_council_variants_offline_and_needs_a_budget():
    rules = load_rules()
    items = load_items(rules=rules)[:3]
    llm = FakeLLM(plan())
    rows, outcomes = run_experiment(["council", "council_mem"], ["tough"], 1, TemplateNarrator(), items=items,
                                    rules=rules, council_llm=llm)
    assert len(rows) == 6 and rows["council_plan_used"].all() and (rows["council_calls"] == 7).all()
    briefs = [prompt for name, _, prompt in llm.calls if name == "MemberView"]
    assert not any("[F" in b for b in briefs[:16])  # council (3 items), then the first council_mem item
    assert all("[F" in b for b in briefs[16:])  # later items see what earlier ones taught
    with pytest.raises(ValueError):
        run_experiment(["council"], ["tough"], 1, TemplateNarrator(), items=items, rules=rules)
