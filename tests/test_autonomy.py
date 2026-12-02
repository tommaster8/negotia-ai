import pytest

from negotia.autonomy import assess, needs_approval
from negotia.data import load_items, load_rules
from negotia.experiment import run_experiment, summarize
from negotia.models import NegotiationResult, Offer, Turn
from negotia.narrator import TemplateNarrator


def item():
    return load_items(rules=load_rules())[0]


def turn(action, price=None):
    return Turn(1, "buyer", action, Offer(price, 10) if price is not None else None, "")


def test_levels_decide_which_messages_wait():
    it = item()
    below, above = it.target_price * 0.99, (it.target_price + it.red_line_price) / 2
    cases = {  # action, price -> waits at level 1, 2, 3
        ("rfq", None): (True, True, False),
        ("offer", below): (True, False, False),
        ("offer", above): (True, True, False),
        ("accept", None): (True, True, False),
        ("walk_away", None): (True, True, True),
    }
    for (action, price), expected in cases.items():
        got = tuple(needs_approval(turn(action, price), it, lv) for lv in (1, 2, 3))
        assert got == expected, (action, got)
    supplier = Turn(1, "supplier", "offer", Offer(1.0, 10), "")
    assert not needs_approval(supplier, it, 1)
    with pytest.raises(ValueError):
        needs_approval(turn("rfq"), it, 4)


def test_assess_counts_approvals_delay_and_unreviewed_deals():
    it = item()
    r = NegotiationResult(it.sku, "S1", "hybrid", "market", True, Offer(it.target_price, 10), 2,
                          [turn("rfq"), turn("offer", it.target_price * 0.9), turn("accept")])
    assert assess(it, r, 1, 1.0).approvals == 3
    c2 = assess(it, r, 2, 0.5)
    assert (c2.approvals, c2.delay_days, c2.unreviewed_binding) == (2, 1.0, 0)
    c3 = assess(it, r, 3, 1.0)
    assert (c3.approvals, c3.unreviewed_binding) == (0, 1)


def test_experiment_scores_every_level_from_one_run():
    rules = load_rules()
    items = load_items(rules=rules)[:4]
    rows, outcomes = run_experiment(["hybrid_comp"], [None], 1, TemplateNarrator(), items, rules=rules,
                                    autonomy=[1, 2, 3], approval_delays=[1.0, 2.0])
    assert len(outcomes) == 4 and len(rows) == 4 * 3 * 2
    by = rows.groupby("autonomy")
    assert (by.approvals.mean()[1] >= by.approvals.mean()[2] >= by.approvals.mean()[3])
    assert by.unreviewed_binding.sum()[1] == 0
    # More autonomy never makes an order later.
    assert (by.delay_days.mean()[1] >= by.delay_days.mean()[3])
    assert not rows[rows.late].met_both.any()
    s = summarize(rows, ["buyer"])
    assert {"approvals_per_item", "unreviewed_binding", "late"} <= set(s.columns)
