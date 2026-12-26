"""Principle simulation for the progress report: three knobs, two gauges, many runs.

    .venv/bin/python -m negotia.principle_sim            # 10,000 purchases, about a minute
    .venv/bin/python -m negotia.principle_sim --runs 800 # quick look

Every run is one purchase: an item, a supplier type and a seed. The seed draws the suppliers'
hidden cost, opening price and lead times (supplier_sim.py). All items, suppliers and ranges are
fictitious. No model calls, no network.

Writes to results/progress/: summary.json (every number the report quotes) and the CSV files its
figures are drawn from.
"""
from __future__ import annotations

import argparse
import copy
import csv
import json
import random
import statistics as st
import subprocess
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path
from typing import Dict, List

from .data import ROOT, build_targets, load_items, load_rules, load_suppliers
from .decision import rank_deals
from .experiment import run_item
from .models import Item
from .rules import eligible_suppliers
from .supplier_sim import PERSONAS, SupplierAgent

DATA = ROOT / "data" / "research"
OUT = ROOT / "results" / "progress"
SEED = 8

# knob: (minimum, base, maximum, unit). The first three are the dashboard; the last two are
# assumptions of the model that the sensitivity check also moves.
KNOBS = {
    "red_line_markup": (0.05, 0.10, 0.15, "% above the average price"),
    "max_suppliers_per_item": (1, 3, 3, "suppliers per item"),
    "max_rounds": (5, 8, 10, "rounds"),
    "target_price_discount": (0.05, 0.08, 0.11, "% below the average price"),
    "leave_prob": (0.0, 0.03, 0.08, "chance per round"),
}
BUYERS = ("accept_first", "og_narrator", "hybrid_comp")


def rules_for(knobs: Dict[str, float]) -> dict:
    rules = copy.deepcopy(load_rules())
    for k, v in knobs.items():
        if k == "leave_prob":
            rules.setdefault("simulation", {})["leave_prob"] = v
        else:
            rules[k] = v
    return rules


def purchases(runs: int, personas=tuple(PERSONAS)) -> List[tuple]:
    """(item index, persona, seed) for every run: all combinations in turn, then shuffled, so any
    prefix is a random sample and two settings are always compared on the same purchases."""
    n_items = len(load_items())
    combos = [(i, p) for i in range(n_items) for p in personas]
    out = [(*combos[k % len(combos)], k // len(combos)) for k in range(runs)]
    random.Random(SEED).shuffle(out)
    return out


def simulate(job: tuple) -> List[dict]:
    """Run a list of purchases with one buyer at one knob setting."""
    buyer, knobs, todo = job
    rules = rules_for(knobs)
    items, suppliers = load_items(rules=rules), load_suppliers()
    by_id = {s.supplier_id: s for s in suppliers}
    out = []
    for i, persona, seed in todo:
        item = items[i]
        o = run_item(item, suppliers, buyer, rules, persona=persona, seed=seed)
        rec = o.recommended
        price = rec.result.final_offer.unit_price if rec else None
        first = o.results[0]  # the best-quality supplier, for the one-on-one profit of the paper
        cost = SupplierAgent(by_id[first.supplier_id], item, persona, seed).params.min_price
        budget = item.red_line_price
        paid = first.final_offer.unit_price if first.deal else None
        out.append({
            "sku": item.sku, "persona": persona, "seed": seed, "deal": rec is not None,
            "saving": (1 - price / item.avg_price) * 100 if rec else None,
            "at_target": bool(rec and price <= item.target_price + 1e-9),
            "both": bool(rec and price <= item.target_price + 1e-9
                         and rec.result.final_offer.lead_time_days <= item.target_lead_time_days),
            "left": sum(r.ended_by == "supplier walked away" for r in o.results),
            "talks": len(o.results),
            "over_red_line": bool(rec and price > item.red_line_price + 1e-9),
            "guard": sum(r.guard_interventions for r in o.results),
            "one_deal": first.deal,
            "possible": budget > cost,
            "np": (budget - paid) / abs(budget - cost) if first.deal else 0.0,  # eq. 3 of the paper
        })
    return out


def run(pool, buyer: str, knobs: dict, todo: List[tuple], parts: int = 8) -> List[dict]:
    size = -(-len(todo) // parts)
    jobs = [(buyer, knobs, todo[k:k + size]) for k in range(0, len(todo), size)]
    return [r for part in pool.map(simulate, jobs) for r in part]


def pct(values: List[float], q: float) -> float:
    s = sorted(values)
    return s[min(len(s) - 1, int(q * len(s)))]


def gauges(rows: List[dict]) -> dict:
    n = len(rows)
    saving = [r["saving"] for r in rows if r["deal"]]
    p = sum(r["deal"] for r in rows) / n
    return {
        "runs": n, "deal_rate": p * 100, "deal_se": (p * (1 - p) / n) ** 0.5 * 100,
        "saving": st.mean(saving) if saving else None,
        "saving_p5": pct(saving, .05) if saving else None, "saving_p50": pct(saving, .5) if saving else None,
        "saving_p95": pct(saving, .95) if saving else None,
        "above_average": sum(s < 0 for s in saving) / n * 100,
        "at_target": sum(r["at_target"] for r in rows) / n * 100,
        "both": sum(r["both"] for r in rows) / n * 100,
        "left": sum(r["left"] for r in rows) / sum(r["talks"] for r in rows) * 100,
        "over_red_line": sum(r["over_red_line"] for r in rows), "guard": sum(r["guard"] for r in rows),
        "one_deal_rate": sum(r["one_deal"] for r in rows) / n * 100,
        "one_deal_rate_possible": (sum(r["one_deal"] and r["possible"] for r in rows)
                                   / max(1, sum(r["possible"] for r in rows)) * 100),
        "possible": sum(r["possible"] for r in rows) / n * 100,
        "mean_np": st.mean(r["np"] for r in rows),
    }


def dice(rounds: int = 10) -> List[dict]:
    """The paper simulator: two dice per round and one line of arithmetic. Prices are a percentage
    of the item's average price. Die 1 is the supplier's lowest price, die 2 its opening price;
    they settle a quarter of the way up from the lowest to the opening price."""
    rng = random.Random(SEED)
    level = lambda d: (d - 1) // 2  # noqa: E731  1-2 low, 3-4 likely, 5-6 high
    out = []
    for k in range(1, rounds + 1):
        a, b = rng.randint(1, 6), rng.randint(1, 6)
        low, opening = (88, 94, 106)[level(a)], (108, 115, 125)[level(b)]
        price = low + 0.25 * (opening - low)
        out.append({"round": k, "die1": a, "die2": b, "lowest": low, "opening": opening,
                    "price": round(price, 2), "deal": price <= 110})
    return out


CHEMICAL = ("Coating", "Chemical", "Adhesive", "Sealant", "Lubricant", "Paint")


def order_rows() -> List[dict]:
    """The first 30 order lines (synthetic) as simulator inputs. Three columns enter: quantity,
    catalogue average price and requested days. The fastest possible delivery is not in the file,
    so it is assumed to be 60% of the requested days."""
    with open(DATA / "po_first_30.csv", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def order_item(r: dict, rules: dict) -> Item:
    days = int(r["requested_days"])
    chemical = any(w.lower() in r["family"].lower() for w in CHEMICAL)
    return build_targets(Item("row" + r["row"], r["description"], "chemical" if chemical else "hardware", "-",
                              int(r["quantity"]), float(r["catalog_avg_usd"]), 0.0, max(1, round(days * 0.6)), days), rules)


def simulate_orders(seeds: int = 25) -> List[dict]:
    rules = rules_for({k: v[1] for k, v in KNOBS.items()})
    suppliers = load_suppliers()
    out = []
    for r in order_rows():
        item = order_item(r, rules)
        got = [run_item(item, suppliers, "hybrid_comp", rules, persona=p, seed=s).recommended
               for p in PERSONAS for s in range(seeds)]
        paid = [(g.result.final_offer.unit_price / item.avg_price - 1) * 100 for g in got if g]
        out.append({"row": int(r["row"]), "deal_rate": len(paid) / len(got) * 100,
                    "sim_vs_avg": st.mean(paid) if paid else None, "paid_vs_avg": float(r["paid_vs_avg_pct"])})
    return out


def first_quotes(todo: List[tuple]) -> List[float]:
    """The first quote of every supplier asked, in % above the item's average price."""
    rules = rules_for({})
    items, suppliers = load_items(rules=rules), load_suppliers()
    out = []
    for i, persona, seed in todo:
        allowed, _ = eligible_suppliers(items[i], suppliers, rules)
        out += [(SupplierAgent(s, items[i], persona, seed).quote(items[i].need_by_days).unit_price
                 / items[i].avg_price - 1) * 100 for s in allowed]
    return out


def scale_check(factor: float, seeds: int = 50) -> dict:
    """The same purchases with every price multiplied: the percentages should not move."""
    rules = rules_for({k: v[1] for k, v in KNOBS.items()})
    suppliers, out = load_suppliers(), {}
    for name, f in (("as assumed", 1.0), ("scaled", factor)):
        items = load_items(rules=rules)
        item = items[0]
        item = build_targets(replace(item, avg_price=item.avg_price * f, target_price=0, red_line_price=0), rules)
        got = [run_item(item, suppliers, "hybrid_comp", rules, persona=p, seed=s).recommended
               for p in PERSONAS for s in range(seeds)]
        paid = [(1 - g.result.final_offer.unit_price / item.avg_price) * 100 for g in got if g]
        out[name] = {"deal_rate": len(paid) / len(got) * 100, "saving": st.mean(paid)}
    return out


def write_csv(path: Path, rows: List[dict]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--runs", type=int, default=10_000)
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    base = {k: v[1] for k, v in KNOBS.items()}
    todo = purchases(args.runs)
    small = todo[: max(400, args.runs // 5)]
    res: dict = {"seed": SEED, "runs": args.runs, "sensitivity_runs": len(small), "knobs": KNOBS}
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True)
    res["git"] = commit.stdout.strip() + " + uncommitted changes" * bool(subprocess.run(
        ["git", "status", "--porcelain", "negotia", "config"], cwd=ROOT, capture_output=True, text=True).stdout)

    with ProcessPoolExecutor() as pool:
        main_rows = {b: run(pool, b, base, todo) for b in BUYERS}
        res["buyers"] = {b: gauges(r) for b, r in main_rows.items()}
        ours = main_rows["hybrid_comp"]
        res["by_persona"] = {p: gauges([r for r in ours if r["persona"] == p]) for p in PERSONAS}
        res["convergence"] = {n: gauges(ours[:n]) for n in (10, 100, 1000, 10_000) if n <= len(ours)}
        # The published rule without our leaving assumption, and the same buyers one on one.
        res["no_leaving"] = {b: gauges(run(pool, b, {**base, "leave_prob": 0.0}, small)) for b in BUYERS}
        # The paper's own setting: one seller, nobody leaves on a whim.
        res["one_seller"] = {b: gauges(run(pool, b, {**base, "leave_prob": 0.0, "max_suppliers_per_item": 1}, small))
                             for b in ("accept_first", "og_narrator", "hybrid")}
        res["base_small"] = gauges(ours[: len(small)])
        res["sensitivity"] = {}
        # The rounds knob is not monotone, so its whole range is swept.
        res["rounds_sweep"] = {n: gauges(run(pool, "hybrid_comp", {**base, "max_rounds": n}, small))
                               for n in range(4, 11)}
        for k, (lo, _, hi, _) in KNOBS.items():
            low, high = (gauges(run(pool, "hybrid_comp", {**base, k: v}, small)) for v in (lo, hi))
            seen = [low, res["base_small"], high]
            if k == "max_rounds":
                seen = [g for n, g in res["rounds_sweep"].items() if lo <= n <= hi]
            span = lambda key: max(g[key] for g in seen) - min(g[key] for g in seen)  # noqa: B023, E731
            res["sensitivity"][k] = {"low": low, "high": high, "deal_span": span("deal_rate"),
                                     "saving_span": span("saving"), "both_span": span("both")}
        # Extreme values: a red line far below any supplier, and one far above.
        res["extreme"] = {
            "red_line_-30%": gauges(run(pool, "hybrid_comp", {**base, "red_line_markup": -0.30,
                                                              "target_price_discount": 0.35}, small[:400])),
            "red_line_+100%": gauges(run(pool, "hybrid_comp", {**base, "red_line_markup": 1.0, "leave_prob": 0.0}, small[:400])),
            "always_leaves": gauges(run(pool, "hybrid_comp", {**base, "leave_prob": 1.0}, small[:400])),
        }

    quotes = first_quotes(small)
    res["first_quote"] = {"p5": pct(quotes, .05), "p50": pct(quotes, .5), "p95": pct(quotes, .95),
                          "within_red_line": sum(q <= 10 for q in quotes) / len(quotes) * 100}
    # Public price of the first item: $4.78 for about 164 rivets, against the assumed $0.09.
    res["public_price"] = {"usd": 4.78 / 164, "assumed": 0.09, "scale_check": scale_check(4.78 / 164 / 0.09)}
    res["orders"] = simulate_orders()
    res["dice"] = dice()
    many = dice(10_000)
    res["dice_10000_no_deal"] = sum(not d["deal"] for d in many) / len(many) * 100
    hist = []
    for lo in range(-10, 18):
        hist.append({"saving": lo, **{b: sum(r["deal"] and lo <= r["saving"] < lo + 1 for r in main_rows[b])
                                      / args.runs * 100 for b in BUYERS}})
    write_csv(args.out / "histogram.csv", hist)
    write_csv(args.out / "dice.csv", res["dice"])
    write_csv(args.out / "runs_hybrid_comp.csv", ours)
    (args.out / "summary.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
