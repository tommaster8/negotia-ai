import pytest

from negotia import principle_sim as ps
from negotia.buyer import OGBuyer
from negotia.data import load_items, load_rules, load_suppliers
from negotia.models import Offer
from negotia.negotiation import negotiate
from negotia.supplier_sim import SupplierAgent

BASE = {k: v[1] for k, v in ps.KNOBS.items()}


@pytest.fixture(scope="module")
def item():
    return load_items()[0]


def test_og_rule_matches_the_paper(item):
    b = OGBuyer(item, 8)
    high = Offer(item.red_line_price * 2, item.need_by_days)
    prices = [b.respond(high, t, [])[1].unit_price for t in range(1, 9)]
    assert prices[3] == pytest.approx(0.75 * item.red_line_price, abs=1e-4)  # (0.5 + 0.5 * 4/8) * B
    assert prices[-1] == pytest.approx(item.red_line_price, abs=1e-4)
    assert b.respond(Offer(prices[3], item.need_by_days), 4, [])[0] == "accept"


def test_leaving_is_off_by_default_and_does_not_move_hidden_costs(item):
    s = next(s for s in load_suppliers() if s.carries(item))
    assert load_rules().get("simulation", {}).get("leave_prob", 0) == 0
    assert SupplierAgent(s, item).params == SupplierAgent(s, item, leave_prob=0.5).params
    r = negotiate(item, s, OGBuyer, {**load_rules(), "simulation": {"leave_prob": 1.0}})
    assert not r.deal and r.ended_by == "supplier walked away" and r.rounds == 1


def test_same_seed_same_result_and_never_above_the_red_line():
    todo = ps.purchases(80)
    rows = ps.simulate(("hybrid_comp", BASE, todo))
    assert rows == ps.simulate(("hybrid_comp", BASE, todo))
    assert not any(r["over_red_line"] for r in rows)


def test_impossible_red_line_closes_nothing():
    rows = ps.simulate(("hybrid_comp", {**BASE, "red_line_markup": -0.30, "target_price_discount": 0.35}, ps.purchases(80)))
    assert not any(r["deal"] for r in rows)


def test_dice_by_hand():
    d = ps.dice()[0]
    assert d["price"] == d["lowest"] + 0.25 * (d["opening"] - d["lowest"])
    assert len(ps.dice()) == 10
