"""Rule-based supplier filtering, applied before any negotiation (the 'general tool' layer)."""
from __future__ import annotations

from typing import List, Tuple

from .models import Item, Supplier


def check_supplier(item: Item, supplier: Supplier, rules: dict) -> List[str]:
    """Return the reasons a supplier is not allowed for this item (empty list = allowed)."""
    reasons = []
    if not supplier.carries(item):
        reasons.append("does not carry this item")
    if supplier.country in rules.get("banned_countries", []):
        reasons.append(f"country {supplier.country} is banned")
    if rules.get("require_as9100") and not supplier.as9100:
        reasons.append("no AS9100 certification")
    if supplier.quality < rules.get("min_quality", 0):
        reasons.append(f"quality {supplier.quality} below minimum {rules['min_quality']}")
    return reasons


def eligible_suppliers(
    item: Item, suppliers: List[Supplier], rules: dict
) -> Tuple[List[Supplier], List[Tuple[Supplier, List[str]]]]:
    """Split suppliers into allowed (best quality first, capped) and rejected with reasons."""
    allowed, rejected = [], []
    for s in suppliers:
        reasons = check_supplier(item, s, rules)
        if reasons:
            rejected.append((s, reasons))
        else:
            allowed.append(s)
    allowed.sort(key=lambda s: s.quality, reverse=True)
    cap = rules.get("max_suppliers_per_item")
    return (allowed[:cap] if cap else allowed), rejected
