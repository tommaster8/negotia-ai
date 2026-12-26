"""Loading items, suppliers and rules, and deriving the buyer's guidelines per item.

Two separate data sets:
  data/items.csv + data/suppliers_live.csv          - the real system (CRM, live email)
  data/research/items_sample.csv + suppliers_sample - synthetic data for the research experiments
Real items carry a need_by_date; the research data uses need_by_days. If target price / red
line / target lead time columns are filled, they are used as-is; otherwise they are derived
from avg_price using rules.json.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import List

import pandas as pd

from .models import Item, Supplier

ROOT = Path(__file__).resolve().parent.parent
# Research (simulation) data
DEFAULT_ITEMS = ROOT / "data" / "research" / "items_sample.csv"
DEFAULT_SUPPLIERS = ROOT / "data" / "research" / "suppliers_sample.csv"
# Real system data
ITEMS = ROOT / "data" / "items.csv"
LIVE_SUPPLIERS = ROOT / "data" / "suppliers_live.csv"
DEFAULT_RULES = ROOT / "config" / "rules.json"


def load_rules(path: Path = DEFAULT_RULES) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def build_targets(item: Item, rules: dict) -> Item:
    """Fill in target price, red line and target lead time when the data does not provide them."""
    if not item.target_price:
        item.target_price = round(item.avg_price * (1 - rules["target_price_discount"]), 4)
    if not item.red_line_price:
        item.red_line_price = round(item.avg_price * (1 + rules["red_line_markup"]), 4)
    if not item.target_lead_time_days:
        buffer = rules["target_lead_time_buffer_days"]
        item.target_lead_time_days = max(item.min_lead_time_days, item.need_by_days - buffer)
    return item


def _num(row: dict, key: str, cast=float, default=0):
    v = row.get(key, default)
    return cast(v) if pd.notna(v) and str(v).strip() != "" else default


def days_until(need_by_date: str, today: date | None = None) -> int:
    return (date.fromisoformat(str(need_by_date)[:10]) - (today or date.today())).days


def package_terms(row: dict, rules: dict) -> dict:
    """The issues the buyer approved for an item (optional columns issues, e.g. "price;lead_time;payment",
    and min_payment_days), with the company's payment terms from the rules."""
    pk = rules.get("packages", {})
    issues = str(row.get("issues", "") or "").strip() if pd.notna(row.get("issues", "")) else ""
    issues = [i.strip() for i in issues.split(";") if i.strip()] or pk.get("default_issues", ["price", "lead_time"])
    min_pay = _num(row, "min_payment_days", int, None) or pk.get("min_payment_days")
    return dict(issues=tuple(dict.fromkeys(["price", "lead_time", *issues])),
                min_payment_days=min_pay if "payment" in issues else None,
                standard_payment_days=pk.get("standard_payment_days", 60),
                cost_of_capital=pk.get("cost_of_capital", 0.08))


def load_items(path: Path = DEFAULT_ITEMS, rules: dict | None = None) -> List[Item]:
    rules = rules or load_rules()
    if not Path(path).exists():  # real data files are not in the repo; a fresh clone starts empty
        return []
    df = pd.read_csv(path)
    items = []
    for row in df.to_dict(orient="records"):
        if "need_by_date" in row and pd.notna(row["need_by_date"]) and str(row["need_by_date"]).strip():
            need_by = days_until(row["need_by_date"])
        else:
            need_by = int(row["need_by_days"])
        item = Item(
            sku=str(row["sku"]),
            description=str(row.get("description", "")),
            category=str(row.get("category", "hardware")),
            manufacturer=str(row.get("manufacturer", "")),
            quantity=_num(row, "quantity", int, 1),
            avg_price=float(row["avg_price"]),
            price_spread=_num(row, "price_spread"),
            min_lead_time_days=int(row["min_lead_time_days"]),
            need_by_days=need_by,
            target_price=_num(row, "target_price"),
            red_line_price=_num(row, "red_line_price"),
            target_lead_time_days=_num(row, "target_lead_time_days", int),
            **package_terms(row, rules),
        )
        items.append(build_targets(item, rules))
    return items


def load_suppliers(path: Path = DEFAULT_SUPPLIERS) -> List[Supplier]:
    if not Path(path).exists():  # real data files are not in the repo; a fresh clone starts empty
        return []
    df = pd.read_csv(path)
    suppliers = []
    for row in df.to_dict(orient="records"):
        suppliers.append(
            Supplier(
                supplier_id=str(row["supplier_id"]),
                name=str(row["name"]),
                country=str(row["country"]),
                kind=str(row.get("kind", "distributor")),
                categories=[c.strip() for c in str(row["categories"]).split(";")],
                manufacturers=[m.strip() for m in str(row["manufacturers"]).split(";")],
                quality=float(row["quality"]),
                as9100=str(row["as9100"]).strip().lower() in ("true", "1", "yes"),
                persona=str(row.get("persona", "balanced")),
                email=str(row.get("email", "") or "").strip() if pd.notna(row.get("email", "")) else "",
            )
        )
    return suppliers
