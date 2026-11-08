"""Managing the real item list (data/items.csv): validation, import and saving.

Each item is a part the buyer needs: SKU, quantity, market price, minimal lead time and the
date it must arrive by. Target price, red line and target lead time are optional; when empty
they are derived from rules.json (see data.build_targets).
"""
from __future__ import annotations

import io
from datetime import date
from pathlib import Path
from typing import List, Tuple

import pandas as pd

from .data import ITEMS

COLUMNS = ["sku", "description", "category", "manufacturer", "quantity", "avg_price", "price_spread",
           "min_lead_time_days", "need_by_date", "target_price", "red_line_price", "target_lead_time_days"]
REQUIRED = ["sku", "category", "quantity", "avg_price", "min_lead_time_days", "need_by_date"]
NUMERIC = ["quantity", "avg_price", "price_spread", "min_lead_time_days", "target_price", "red_line_price",
           "target_lead_time_days"]


def load_frame(path: Path = ITEMS) -> pd.DataFrame:
    if not Path(path).exists():
        return pd.DataFrame(columns=COLUMNS)
    df = pd.read_csv(path, dtype=str).fillna("")
    for c in COLUMNS:
        if c not in df:
            df[c] = ""
    return df[COLUMNS]


def normalize(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy().fillna("").astype(str)
    for c in COLUMNS:
        if c not in df:
            df[c] = ""
    df = df[COLUMNS]
    for c in COLUMNS:
        df[c] = df[c].str.strip()
    df = df[df["sku"] != ""]
    df["category"] = df["category"].str.lower()
    df["need_by_date"] = df["need_by_date"].map(lambda v: _iso_date(v) or v)
    return df.reset_index(drop=True)


def _iso_date(v: str) -> str:
    if not v:
        return ""
    try:
        return pd.to_datetime(v, dayfirst=True).date().isoformat()
    except (ValueError, TypeError):
        return ""


def validate(df: pd.DataFrame) -> Tuple[List[str], List[str]]:
    errors, warnings = [], []
    for _, r in df.iterrows():
        sku = r["sku"]
        for c in REQUIRED:
            if not r[c]:
                errors.append(f"{sku}: חסר {c}")
        if r["category"] and r["category"] not in ("hardware", "chemical"):
            errors.append(f"{sku}: קטגוריה חייבת להיות hardware או chemical")
        for c in NUMERIC:
            if r[c]:
                try:
                    if float(r[c]) < 0:
                        errors.append(f"{sku}: {c} שלילי")
                except ValueError:
                    errors.append(f"{sku}: {c} אינו מספר ({r[c]})")
        if r["need_by_date"]:
            iso = _iso_date(r["need_by_date"])
            if not iso:
                errors.append(f"{sku}: תאריך לא תקין ({r['need_by_date']})")
            else:
                days = (date.fromisoformat(iso) - date.today()).days
                try:
                    min_lead = int(float(r["min_lead_time_days"] or 0))
                except ValueError:
                    min_lead = 0
                if days < 0:
                    warnings.append(f"{sku}: תאריך הגג כבר עבר")
                elif days < min_lead:
                    warnings.append(f"{sku}: נשארו {days} ימים, פחות מזמן האספקה המינימלי ({min_lead})")
        try:
            if r["red_line_price"] and r["target_price"] and float(r["red_line_price"]) < float(r["target_price"]):
                errors.append(f"{sku}: הקו האדום נמוך ממחיר המטרה")
        except ValueError:
            pass
    for sku in df["sku"][df["sku"].duplicated()].unique():
        errors.append(f"מק\"ט כפול: {sku}")
    return errors, warnings


def read_upload(name: str, data: bytes) -> pd.DataFrame:
    if name.lower().endswith((".xlsx", ".xls")):
        return pd.read_excel(io.BytesIO(data), dtype=str).fillna("")
    return pd.read_csv(io.BytesIO(data), dtype=str).fillna("")


def merge(existing: pd.DataFrame, incoming: pd.DataFrame) -> Tuple[pd.DataFrame, int, int, List[str]]:
    """Rows with a known SKU update it (only filled columns); others are added.
    Returns (df, added, updated, unknown_columns)."""
    unknown = [c for c in incoming.columns if c not in COLUMNS]
    existing = normalize(existing).astype(object)
    added = updated = 0
    for raw in incoming.fillna("").astype(str).to_dict(orient="records"):
        given = {c: raw[c].strip() for c in COLUMNS if raw.get(c, "").strip()}
        if not given.get("sku"):
            continue
        match = existing.index[existing["sku"] == given["sku"]]
        if len(match):
            for c, v in given.items():
                existing.at[match[0], c] = v
            updated += 1
        else:
            existing = pd.concat([existing, pd.DataFrame([{c: "" for c in COLUMNS} | given])], ignore_index=True)
            added += 1
    return normalize(existing), added, updated, unknown


def save(df: pd.DataFrame, path: Path = ITEMS) -> None:
    normalize(df).to_csv(path, index=False)
