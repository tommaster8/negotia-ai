from datetime import date, timedelta

import pandas as pd

from negotia import item_admin as ia
from negotia.data import load_items, load_rules


def future(days: int) -> str:
    return (date.today() + timedelta(days=days)).isoformat()


def frame(rows):
    return ia.normalize(pd.DataFrame(rows))


def test_validate_flags_missing_and_bad_values():
    df = frame([
        {"sku": "A", "category": "hardware", "quantity": "10", "avg_price": "1", "min_lead_time_days": "7", "need_by_date": future(30)},
        {"sku": "B", "category": "plastic", "quantity": "x", "avg_price": "", "min_lead_time_days": "7", "need_by_date": "not a date"},
        {"sku": "C", "category": "chemical", "quantity": "5", "avg_price": "2", "min_lead_time_days": "40", "need_by_date": future(10)},
        {"sku": "A", "category": "hardware", "quantity": "1", "avg_price": "1", "min_lead_time_days": "1", "need_by_date": future(5)},
    ])
    errors, warnings = ia.validate(df)
    assert any("B" in e and "קטגוריה" in e for e in errors)
    assert any("B" in e and "avg_price" in e for e in errors)
    assert any("B" in e and "quantity" in e for e in errors)
    assert any("כפול" in e and "A" in e for e in errors)
    assert any("C" in w for w in warnings)  # less time left than the minimal lead time


def test_dates_are_normalized_and_drive_need_by_days(tmp_path):
    df = frame([{"sku": "A", "category": "hardware", "quantity": "10", "avg_price": "1.5",
                 "min_lead_time_days": "7", "need_by_date": "20/12/2030"}])
    assert df.iloc[0]["need_by_date"] == "2030-12-20"
    path = tmp_path / "items.csv"
    ia.save(df, path)
    [item] = load_items(path, load_rules())
    assert item.need_by_days == (date(2030, 12, 20) - date.today()).days
    assert item.target_price < item.avg_price < item.red_line_price  # derived from rules


def test_merge_updates_only_filled_columns():
    existing = frame([{"sku": "A", "description": "old", "category": "hardware", "quantity": "10", "avg_price": "1",
                       "min_lead_time_days": "7", "need_by_date": future(30)}])
    incoming = pd.DataFrame([{"sku": "A", "quantity": "20", "description": ""}, {"sku": "B", "category": "chemical"}, {"oops": "1"}])
    merged, added, updated, unknown = ia.merge(existing, incoming)
    assert (added, updated) == (1, 1) and unknown == ["oops"]
    a = merged[merged.sku == "A"].iloc[0]
    assert a["quantity"] == "20" and a["description"] == "old"
