import dataclasses

from negotia.autonomy import needs_approval
from negotia.buyer import BUYERS, CompetitiveBuyer, ModelBuyer, PackageBuyer, is_within_limits
from negotia.critic import check_outgoing
from negotia.data import load_items, load_rules, load_suppliers
from negotia.experiment import run_experiment
from negotia.learner import ProfileBook
from negotia.models import Offer, Turn
from negotia.narrator import SimNarrator, TemplateNarrator
from negotia.negotiation import Session
from negotia.rules import eligible_suppliers
from negotia.supplier_sim import PERSONAS, SupplierAgent


def item(payment=False):
    rules = load_rules()
    if payment:
        rules["packages"]["default_issues"] = ["price", "lead_time", "payment"]
    return load_items(rules=rules)[4], rules


def supplier_for(it, rules):
    return eligible_suppliers(it, load_suppliers(), rules)[0][0]


def test_payment_terms_need_approval_and_cost_the_company():
    it, _ = item()
    early = Offer(it.target_price, it.target_lead_time_days, 30)
    assert not is_within_limits(it, early)  # payment is not an approved issue by default
    it2, _ = item(payment=True)
    assert is_within_limits(it2, early)
    assert not is_within_limits(it2, dataclasses.replace(early, payment_days=10))  # sooner than allowed
    assert it2.effective_price(early) > early.unit_price
    assert it2.effective_price(Offer(1.0, 10)) == 1.0


def test_supplier_picks_the_package_that_leaves_it_the_most():
    it, rules = item(payment=True)
    sup = SupplierAgent(supplier_for(it, rules), it, persona="balanced", seed=0)
    lead = sup.params.standard_lead
    ask = sup.asking_price(lead, 3)
    main = Offer(round(ask * 0.97, 4), lead)
    # Paying earlier is worth more to it than the 1% discount, so it takes that package.
    early = Offer(round(ask * 0.99 * (1 - sup.params.capital_rate * 30 / 365) + ask * 0.002, 4), lead, 30)
    action, chosen = sup.respond(main, 3, alternatives=[early])
    assert action in ("accept", "offer") and chosen.payment_days == 30
    # Without alternatives it behaves exactly as before.
    assert sup.respond(main, 3)[1].payment_days is None


def test_package_buyer_offers_payment_only_when_approved():
    for payment in (False, True):
        it, rules = item(payment)
        ses = Session(it, supplier_for(it, rules), PackageBuyer, rules, TemplateNarrator(), "balanced", 0)
        ses.step(1)
        buyer_turn = [t for t in ses.result.transcript if t.speaker == "buyer" and t.action == "offer"][0]
        pays = [a.payment_days for a in buyer_turn.alternatives]
        assert (30 in pays) == payment
        assert all(it.effective_price(a) < it.effective_price(buyer_turn.offer) for a in buyer_turn.alternatives)
        assert not check_outgoing(buyer_turn.message, "offer", buyer_turn.offer, it, ses.result.transcript[:-1],
                                  alternatives=buyer_turn.alternatives)


def test_payment_packages_always_wait_for_approval():
    it, _ = item(payment=True)
    t = Turn(1, "buyer", "offer", Offer(it.target_price * 0.9, 10), "", alternatives=[Offer(it.target_price * 0.8, 10, 30)])
    assert all(needs_approval(t, it, lv) for lv in (1, 2, 3))


def test_model_buyer_estimates_the_minimum_from_this_negotiation_alone():
    it, rules = item()
    book = ProfileBook()
    s = supplier_for(it, rules)
    ses = Session(it, s, ModelBuyer, rules, TemplateNarrator(), "balanced", 0, book.get(s.supplier_id), None, book)
    for rnd in range(1, rules["max_rounds"] + 1):
        if ses.done:
            break
        ses.step(rnd)
    est = ses.buyer.estimate
    assert est is not None
    assert abs(est["minimum"] / ses.sup.params.min_price - 1) < 0.03
    # It never reads the simulator's hidden parameters: two offers are not enough to estimate.
    b = ModelBuyer(it, 8)
    b.obs = [(0, 1.0, 10), (1, 0.98, 10)]
    assert b.minimum_at(2, 10) is None


def test_new_buyers_beat_the_competitive_buyer_and_stay_within_limits():
    rules = load_rules()
    rules["packages"]["default_issues"] = ["price", "lead_time", "payment"]
    items = load_items(rules=rules)
    rows, _ = run_experiment(["hybrid_comp", "hybrid_model", "hybrid_plus"], list(PERSONAS), 1, SimNarrator(), items,
                             rules=rules)
    rate = rows.groupby("buyer").met_both.mean()
    assert rate["hybrid_model"] > rate["hybrid_comp"] and rate["hybrid_plus"] > rate["hybrid_comp"]
    assert rows.guard_interventions.sum() == 0 and rows.critic_flags.sum() == 0
    deals = rows[rows.deal]
    assert (deals.effective_price <= deals.red_line_price + 1e-9).all()
    assert {"hybrid_model", "hybrid_pkg", "hybrid_plus"} <= set(BUYERS)
    assert issubclass(PackageBuyer, CompetitiveBuyer)
