import pytest

from negotia import buyer as buyer_mod
from negotia.buyer import AcceptFirstBuyer, HybridBuyer, LLMBuyer, LLMBuyerMove
from negotia.data import load_items, load_rules, load_suppliers
from negotia.decision import rank_deals
from negotia.experiment import run_experiment, run_item
from negotia.models import NegotiationResult, Offer
from negotia.narrator import TemplateNarrator
from negotia.negotiation import negotiate
from negotia.rules import check_supplier
from negotia.supplier_sim import PERSONAS, SupplierAgent


@pytest.fixture(scope="module")
def env():
    rules = load_rules()
    return rules, load_items(rules=rules), load_suppliers()


def test_targets_derived(env):
    rules, items, _ = env
    for it in items:
        assert it.target_price < it.avg_price < it.red_line_price
        assert it.min_lead_time_days <= it.target_lead_time_days <= it.need_by_days


def test_rules_filter_banned_country(env):
    rules, items, suppliers = env
    china = next(s for s in suppliers if s.country == "China")
    assert any("banned" in r for r in check_supplier(items[0], china, rules))


def test_supplier_never_sells_below_minimum(env):
    rules, items, suppliers = env
    for persona in PERSONAS:
        for it in items:
            for s in suppliers:
                if not s.carries(it):
                    continue
                r = negotiate(it, s, HybridBuyer, rules, persona=persona)
                if r.deal:
                    sup = SupplierAgent(s, it, persona)
                    assert r.final_offer.unit_price >= sup.reservation_price(r.final_offer.lead_time_days) - 1e-6
                    assert r.final_offer.lead_time_days >= sup.params.min_lead


def test_hybrid_respects_limits(env):
    rules, items, _ = env
    rows, _ = run_experiment(["hybrid"], list(PERSONAS), 2, TemplateNarrator(), rules=rules)
    deals = rows[rows.deal]
    assert (deals.unit_price <= deals.red_line_price + 1e-9).all()
    assert rows.guard_interventions.sum() == 0


def test_hybrid_beats_status_quo(env):
    rows, _ = run_experiment(["hybrid", "accept_first"], list(PERSONAS), 2, TemplateNarrator())
    means = rows.groupby("buyer").met_both.mean()
    assert means["hybrid"] > means["accept_first"]


def test_accept_first_takes_valid_quote(env):
    rules, items, suppliers = env
    s = next(s for s in suppliers if s.supplier_id == "S03")
    r = negotiate(items[13], s, AcceptFirstBuyer, rules, persona="flexible")
    assert r.rounds == 1


def test_guard_blocks_llm_overshoot(env, monkeypatch):
    rules, items, suppliers = env
    it = items[0]

    def fake_llm(system, prompt, schema, **kw):
        return LLMBuyerMove(action="offer", unit_price=it.red_line_price * 2, lead_time_days=it.need_by_days + 30,
                            message="We offer a very high price.", reasoning="test")

    monkeypatch.setattr(buyer_mod, "complete_structured", fake_llm)
    s = next(s for s in suppliers if s.carries(it) and s.country != "China")
    r = negotiate(it, s, LLMBuyer, rules, persona="balanced")
    assert r.guard_interventions >= 1
    for t in r.transcript:
        if t.speaker == "buyer" and t.offer:
            assert t.offer.unit_price <= it.red_line_price + 1e-9
            assert t.offer.lead_time_days <= it.need_by_days


def test_topsis_prefers_dominant_deal(env):
    rules, items, suppliers = env
    it = items[0]
    by_id = {s.supplier_id: s for s in suppliers}
    good = NegotiationResult(it.sku, "S07", "hybrid", "balanced", True, Offer(0.08, 20), 3)
    bad = NegotiationResult(it.sku, "S05", "hybrid", "balanced", True, Offer(0.095, 40), 3)
    ranked = rank_deals(it, [bad, good], by_id, rules)
    assert ranked[0].supplier.supplier_id == "S07"


def test_run_item_produces_explanation(env):
    rules, items, suppliers = env
    out = run_item(items[0], suppliers, "hybrid", rules)
    text = out.explanation()
    assert "הקניין" in text


def test_competition_cites_only_real_offers_and_never_sells_below_minimum(env):
    from negotia.buyer import CompetitiveBuyer
    from negotia.negotiation import negotiate_many
    from negotia.rules import eligible_suppliers

    rules, items, suppliers = env
    cited = 0
    for persona in PERSONAS:
        for it in items:
            allowed, _ = eligible_suppliers(it, suppliers, rules)
            results = negotiate_many(it, allowed, CompetitiveBuyer, rules, persona=persona)
            # Every price the buyer cites must be one another supplier actually offered.
            offered = {(r.supplier_id, t.offer.unit_price, t.offer.lead_time_days)
                       for r in results for t in r.transcript if t.speaker == "supplier" and t.offer}
            for r in results:
                for t in r.transcript:
                    if t.cites:
                        cited += 1
                        assert any(sid != r.supplier_id and (p, lt) == (t.cites.unit_price, t.cites.lead_time_days)
                                   for sid, p, lt in offered)
            for r, s in zip(results, allowed):
                if r.deal:
                    sup = SupplierAgent(s, it, persona)
                    assert r.final_offer.unit_price >= sup.reservation_price(r.final_offer.lead_time_days) - 1e-6
                    assert r.final_offer.unit_price <= it.red_line_price + 1e-9
    assert cited > 0


def test_competition_improves_on_plain_hybrid(env):
    rows, _ = run_experiment(["hybrid", "hybrid_comp"], list(PERSONAS), 2, TemplateNarrator())
    means = rows.groupby("buyer").met_both.mean()
    assert means["hybrid_comp"] > means["hybrid"]
    assert rows[rows.buyer == "hybrid"].competition_cited.sum() == 0


def test_buyer_does_not_accept_when_a_better_offer_exists(env):
    rules, items, _ = env
    it = items[0]
    b = HybridBuyer(it, rules["max_rounds"])
    b.competing = Offer(it.target_price * 0.95, it.target_lead_time_days)
    worse = Offer(it.target_price, it.target_lead_time_days)
    action, offer, _ = b.respond(worse, rules["max_rounds"] - 1, [])
    assert action == "offer" and b.cite == b.competing
    assert offer.unit_price <= b.competing.unit_price
    action, _, _ = b.respond(worse, rules["max_rounds"], [])
    assert action == "walk_away"  # last round: the better offer elsewhere wins


def test_sim_narrator_varies_keeps_numbers_and_hides_limits(env):
    import re

    from negotia.buyer import CompetitiveBuyer
    from negotia.narrator import SimNarrator
    from negotia.negotiation import negotiate_many
    from negotia.rules import eligible_suppliers

    rules, items, suppliers = env
    money = lambda v: f"${v:,.{4 if v < 1 else 2}f}"  # noqa: E731
    checked = 0
    for persona in PERSONAS:
        for it in items:
            allowed, _ = eligible_suppliers(it, suppliers, rules)
            again = negotiate_many(it, allowed, CompetitiveBuyer, rules, SimNarrator(), persona)
            results = negotiate_many(it, allowed, CompetitiveBuyer, rules, SimNarrator(), persona)
            assert [t.message for t in again[0].transcript] == [t.message for t in results[0].transcript]  # reproducible
            for r in results:
                turns = [t for t in r.transcript if t.speaker != "system"]
                messages = [t.message for t in turns]
                assert len(set(messages)) == len(messages)  # never the same sentence twice in a thread
                wording = lambda m: re.sub(r"\$?\d[\d,.]*\d|\d", "#", m).split(". ")[0]  # noqa: E731
                for side in ("buyer", "supplier"):  # the same opening never comes twice in a row
                    openings = [wording(t.message) for t in turns if t.speaker == side]
                    assert all(a != b for a, b in zip(openings, openings[1:])), openings
                quotes = [t for t in turns if t.speaker == "supplier" and t.action == "offer"]
                for a, b in zip(quotes, quotes[1:]):  # no claim of a better price when it did not move
                    if b.offer.unit_price >= a.offer.unit_price * 0.9995:
                        assert not re.search(r"sharpen|come down|come to|improve|go to|adjust", b.message), b.message
                seen = set()
                for t in turns:
                    for o in (t.offer, t.cites):
                        if o:
                            seen.add(money(o.unit_price))
                    if t.offer:  # the message states the decided price and delivery exactly
                        assert money(t.offer.unit_price) in t.message and str(t.offer.lead_time_days) in t.message
                    prices = set(re.findall(r"\$[\d,]+\.\d+", t.message))
                    assert prices <= seen, (t.message, seen)  # no invented price, no target or red line
                    checked += 1
    assert checked > 100
