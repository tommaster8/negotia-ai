import pytest

from negotia.buyer import CompetitiveBuyer, LearningBuyer
from negotia.data import load_items, load_rules, load_suppliers
from negotia.experiment import run_experiment
from negotia.learner import ProfileBook, SupplierProfile, fit_beta, observations, predict_ask
from negotia.models import Offer, Turn
from negotia.narrator import TemplateNarrator
from negotia.negotiation import negotiate_many
from negotia.rules import eligible_suppliers
from negotia.supplier_sim import PERSONAS


def curve(beta, n, a=10.0, d=0.01, lead=30):
    return [(r, a - d * r ** (1 / beta), lead) for r in range(n)]


def test_recovers_concession_style_and_predicts():
    for beta in (0.35, 1.0, 2.2):
        assert fit_beta(curve(beta, 6)) == beta
        assert predict_ask(curve(beta, 4), beta, 8, 30) == pytest.approx(10 - 0.01 * 8 ** (1 / beta))


def test_abstains_when_it_should():
    assert predict_ask(curve(1.0, 2), 1.0, 8, 30) is None  # too few offers
    assert predict_ask(curve(1.0, 5), 1.0, 8, 20) is None  # faster delivery than ever quoted
    flat = [(r, 10.0, 30) for r in range(5)]
    assert fit_beta(flat) is None and predict_ask(flat, 1.0, 8, 30) is None  # supplier did not move
    noisy = [(0, 10.0, 30), (1, 9.0, 30), (2, 9.9, 30), (3, 8.0, 30), (4, 9.5, 30)]
    assert predict_ask(noisy, 1.0, 8, 30) is None  # does not follow the curve


def test_observations_stop_at_first_cite():
    o = Offer(1.0, 30)
    turns = [Turn(0, "supplier", "offer", o, ""), Turn(1, "buyer", "offer", o, ""), Turn(1, "supplier", "offer", o, ""),
             Turn(2, "buyer", "offer", o, "", cites=o), Turn(2, "supplier", "offer", o, "")]
    assert [x[0] for x in observations(turns)] == [0, 1]


def test_profile_last_round():
    p = SupplierProfile()
    p.update([Turn(0, "supplier", "offer", Offer(1, 30), ""), Turn(3, "supplier", "offer", Offer(1, 30), "")])
    assert p.last_round(8) == 4  # seen answering in round 3, so round 4 is the careful guess
    p.update([Turn(6, "supplier", "walk_away", None, "")])
    assert p.last_round(8) == 6


def test_no_history_means_same_as_competitive():
    rules = load_rules()
    items, suppliers = load_items(rules=rules), load_suppliers()
    it = items[0]
    allowed, _ = eligible_suppliers(it, suppliers, rules)
    for persona in PERSONAS:
        a = negotiate_many(it, allowed, CompetitiveBuyer, rules, TemplateNarrator(), persona)
        b = negotiate_many(it, allowed, LearningBuyer, rules, TemplateNarrator(), persona, book=ProfileBook())
        assert [(r.deal, r.final_offer, r.rounds) for r in a] == [(r.deal, r.final_offer, r.rounds) for r in b]


def test_learning_improves_and_respects_limits():
    rows, outcomes = run_experiment(["hybrid_comp", "hybrid_learn"], list(PERSONAS), 2, TemplateNarrator())
    means = rows.groupby("buyer")[["met_both", "deal"]].mean()
    assert means.loc["hybrid_learn", "met_both"] > means.loc["hybrid_comp", "met_both"]
    assert means.loc["hybrid_learn", "deal"] > means.loc["hybrid_comp", "deal"]
    deals = rows[rows.deal]
    assert (deals.unit_price <= deals.red_line_price + 1e-9).all()
    assert rows.guard_interventions.sum() == 0


def test_state_survives_restart():
    rules = load_rules()
    it = load_items(rules=rules)[0]
    b = LearningBuyer(it, 8)
    b.obs, b.cited = [(0, 1.0, 30), (1, 0.9, 30)], True
    c = LearningBuyer(it, 8).load_state(b.to_dict())
    assert c.obs == b.obs and c.cited
