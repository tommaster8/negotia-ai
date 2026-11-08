"""Managing the live supplier list (data/suppliers_live.csv): validation, import and saving.

The live engine and the "ספקים אמיתיים" tab read this file; the simulation keeps its own
sample suppliers. Validation runs before every save, so a bad row never reaches the agent.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import List, Tuple

import pandas as pd

from .data import LIVE_SUPPLIERS

COLUMNS = ["supplier_id", "name", "email", "country", "kind", "categories", "manufacturers",
           "quality", "as9100", "persona"]
CATEGORIES = {"hardware", "chemical"}
KINDS = {"distributor", "manufacturer"}
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def empty_frame() -> pd.DataFrame:
    return pd.DataFrame(columns=COLUMNS)


def load_frame(path: Path = LIVE_SUPPLIERS) -> pd.DataFrame:
    if not Path(path).exists():
        return empty_frame()
    df = pd.read_csv(path, dtype=str).fillna("")
    for c in COLUMNS:
        if c not in df:
            df[c] = ""
    df["quality"] = pd.to_numeric(df["quality"], errors="coerce").fillna(3.0)
    df["as9100"] = df["as9100"].astype(str).str.strip().str.lower().isin(["true", "1", "yes"])
    return df[COLUMNS]


def _next_id(existing: List[str]) -> str:
    nums = [int(m.group(1)) for i in existing if (m := re.fullmatch(r"R(\d+)", str(i)))]
    return f"R{(max(nums) + 1) if nums else 1:03d}"


def normalize(df: pd.DataFrame) -> pd.DataFrame:
    """Trim text, fill defaults, and give new rows an ID."""
    df = df.copy()
    for c in COLUMNS:
        if c not in df:
            df[c] = ""
    df = df[COLUMNS]
    df = df[~df[["name", "email"]].fillna("").astype(str).apply(lambda r: "".join(r).strip() == "", axis=1)]
    for c in ("supplier_id", "name", "email", "country", "kind", "categories", "manufacturers", "persona"):
        df[c] = df[c].fillna("").astype(str).str.strip()
    df["email"] = df["email"].str.lower()
    df["categories"] = df["categories"].str.lower().str.replace(r"[,\s]+", ";", regex=True).str.strip(";")
    df["manufacturers"] = df["manufacturers"].replace("", "*")
    df["kind"] = df["kind"].str.lower().replace("", "distributor")
    df["persona"] = df["persona"].replace("", "balanced")
    df["quality"] = pd.to_numeric(df["quality"], errors="coerce").fillna(3.0).clip(1, 5).astype(float)
    df["as9100"] = df["as9100"].fillna(False).astype(str).str.lower().isin(["true", "1", "yes"])
    ids = [i for i in df["supplier_id"] if i]
    for idx in df.index[df["supplier_id"] == ""]:
        new = _next_id(ids)
        df.at[idx, "supplier_id"] = new
        ids.append(new)
    return df.reset_index(drop=True)


def validate(df: pd.DataFrame, rules: dict) -> Tuple[List[str], List[str]]:
    """Errors block saving; warnings are shown but allowed."""
    errors, warnings = [], []
    known_countries = set(rules.get("country_risk", {}))
    for _, r in df.iterrows():
        who = r["name"] or r["supplier_id"]
        if not r["name"]:
            errors.append(f"{r['supplier_id']}: חסר שם")
        if not EMAIL_RE.match(r["email"]):
            errors.append(f"{who}: כתובת מייל לא תקינה ({r['email'] or 'ריק'})")
        cats = [c for c in r["categories"].split(";") if c]
        if not cats or any(c not in CATEGORIES for c in cats):
            errors.append(f"{who}: קטגוריות חייבות להיות hardware ו/או chemical")
        if r["kind"] not in KINDS:
            errors.append(f"{who}: סוג חייב להיות distributor או manufacturer")
        if not r["country"]:
            errors.append(f"{who}: חסרה מדינה")
        elif r["country"] in rules.get("banned_countries", []):
            warnings.append(f"{who}: המדינה {r['country']} אסורה לפי החוקים. הספק יישמר אבל לא ייפנו אליו")
        elif r["country"] not in known_countries:
            warnings.append(f"{who}: למדינה {r['country']} אין רמת סיכון מוגדרת, ייעשה שימוש בברירת המחדל")
        if rules.get("require_as9100") and not r["as9100"]:
            warnings.append(f"{who}: אין AS9100, ולכן לא ייפנו אליו כל עוד החוק מופעל")
    for col, label in (("email", "כתובת מייל"), ("supplier_id", "מזהה")):
        dup = df[col][df[col].duplicated() & (df[col] != "")]
        for v in dup.unique():
            errors.append(f"{label} כפול: {v}")
    return errors, warnings


def read_upload(name: str, data: bytes) -> pd.DataFrame:
    import io

    if name.lower().endswith((".xlsx", ".xls")):
        return pd.read_excel(io.BytesIO(data), dtype=str).fillna("")
    return pd.read_csv(io.BytesIO(data), dtype=str).fillna("")


def merge(existing: pd.DataFrame, incoming: pd.DataFrame) -> Tuple[pd.DataFrame, int, int]:
    """Rows with an email already in the list update it; other rows are added. Returns (df, added, updated)."""
    existing = normalize(existing).astype(object) if len(existing) else empty_frame()
    added = updated = 0
    for raw in incoming.fillna("").astype(str).to_dict(orient="records"):
        # Only the columns the file actually fills in overwrite existing values.
        given = {c: raw[c].strip() for c in COLUMNS if c != "supplier_id" and raw.get(c, "").strip()}
        email = given.get("email", "").lower()
        if not email and not given.get("name"):
            continue
        match = existing.index[existing["email"].str.lower() == email] if email else []
        if len(match):
            for c, v in given.items():
                existing.at[match[0], c] = v
            updated += 1
        else:
            row = {c: "" for c in COLUMNS} | given
            row["supplier_id"] = _next_id(list(existing["supplier_id"]))
            existing = pd.concat([existing, pd.DataFrame([row])], ignore_index=True)
            added += 1
    return normalize(existing), added, updated


def save(df: pd.DataFrame, path: Path = LIVE_SUPPLIERS) -> None:
    out = df.copy()
    out["as9100"] = out["as9100"].map(lambda v: "true" if v else "false")
    out.to_csv(path, index=False)
