"""Post-negotiation decision function: rank the deals for one item and explain the choice.

TOPSIS over four criteria (price and lead time from the negotiation, quality and country
risk from the supplier record). Hard limits are checked first. The output is a
recommendation for the buyer, who approves or rejects it (human in the loop).
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Dict, List, Optional

from .models import Item, NegotiationResult, Supplier

CRITERIA = [  # (key, is_benefit, Hebrew label)
    ("price", False, "מחיר"),
    ("lead_time", False, "זמן אספקה"),
    ("quality", True, "איכות"),
    ("country_risk", False, "סיכון מדינה"),
]


@dataclass
class RankedDeal:
    result: NegotiationResult
    supplier: Supplier
    values: Dict[str, float]
    score: float
    weakest: str = ""  # criterion where this deal is furthest from the best


def rank_deals(
    item: Item, results: List[NegotiationResult], suppliers: Dict[str, Supplier], rules: dict
) -> List[RankedDeal]:
    weights = rules["decision_weights"]
    risk = rules.get("country_risk", {})
    default_risk = rules.get("default_country_risk", 0.5)
    deals = []
    for r in results:
        if not r.deal:
            continue
        s = suppliers[r.supplier_id]
        values = {
            "price": item.effective_price(r.final_offer),  # with the cost of paying earlier
            "lead_time": float(r.final_offer.lead_time_days),
            "quality": s.quality,
            "country_risk": risk.get(s.country, default_risk),
        }
        deals.append(RankedDeal(r, s, values, 0.0))
    if not deals:
        return []
    if len(deals) == 1:
        deals[0].score = 1.0
        return deals

    # Vector-normalise, weight, then measure distance to the ideal and anti-ideal points.
    weighted = {d.supplier.supplier_id: {} for d in deals}
    best, worst = {}, {}
    for key, benefit, _ in CRITERIA:
        norm = math.sqrt(sum(d.values[key] ** 2 for d in deals)) or 1.0
        col = []
        for d in deals:
            v = weights[key] * d.values[key] / norm
            weighted[d.supplier.supplier_id][key] = v
            col.append(v)
        best[key], worst[key] = (max(col), min(col)) if benefit else (min(col), max(col))

    for d in deals:
        w = weighted[d.supplier.supplier_id]
        d_best = math.sqrt(sum((w[k] - best[k]) ** 2 for k in best))
        d_worst = math.sqrt(sum((w[k] - worst[k]) ** 2 for k in worst))
        d.score = d_worst / (d_best + d_worst) if (d_best + d_worst) else 1.0
        gaps = {k: abs(w[k] - best[k]) for k in best}
        d.weakest = max(gaps, key=gaps.get) if max(gaps.values()) > 0 else ""
    deals.sort(key=lambda d: d.score, reverse=True)
    return deals


def explain(item: Item, ranked: List[RankedDeal], rejected_suppliers: Optional[list] = None) -> str:
    """Hebrew explanation of the recommendation, for the buyer who approves it."""
    labels = {k: label for k, _, label in CRITERIA}
    lines = []
    if not ranked:
        lines.append(f"לא הושגה עסקה עבור {item.sku} בתוך הקו האדום ותאריך הגג. נדרשת התערבות קניין.")
    else:
        top = ranked[0]
        o = top.result.final_offer
        vs_target = (o.unit_price / item.target_price - 1) * 100
        lines.append(
            f"המלצה עבור {item.sku}: {top.supplier.name} ({top.supplier.country}). "
            f"מחיר ${o.unit_price:,.4f} ליחידה ({vs_target:+.1f}% מול מחיר המטרה), "
            f"אספקה תוך {o.lead_time_days} ימים (יעד {item.target_lead_time_days}, תאריך גג {item.need_by_days}), "
            f"איכות {top.supplier.quality}. ציון {top.score:.2f}."
        )
        for d in ranked[1:]:
            reason = f"חלש יותר ב{labels[d.weakest]}" if d.weakest else ""
            lines.append(f"חלופה: {d.supplier.name}, ציון {d.score:.2f}. {reason}")
        if top.result.escalate:
            lines.append("שימו לב: המחיר קרוב לקו האדום, ולכן העסקה מועברת לאישור קניין לפני הזמנה.")
    for s, reasons in rejected_suppliers or []:
        if "does not carry this item" not in reasons:
            lines.append(f"סונן לפני משא ומתן: {s.name} ({'; '.join(reasons)}).")
    lines.append("ההחלטה הסופית ואישור ההזמנה אצל הקניין.")
    return "\n".join(lines)
