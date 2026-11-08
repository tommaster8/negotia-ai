import pandas as pd

from negotia import supplier_admin as sa
from negotia.data import load_rules, load_suppliers


def frame(rows):
    return sa.normalize(pd.DataFrame(rows))


def test_normalize_assigns_ids_and_defaults():
    df = frame([{"name": "A", "email": " A@X.com ", "country": "USA", "categories": "Hardware, chemical"}])
    r = df.iloc[0]
    assert r["supplier_id"] == "R001" and r["email"] == "a@x.com"
    assert r["categories"] == "hardware;chemical" and r["manufacturers"] == "*" and r["kind"] == "distributor"


def test_validate_catches_bad_rows():
    rules = load_rules()
    df = frame([
        {"name": "Good", "email": "g@x.com", "country": "USA", "categories": "hardware", "as9100": True},
        {"name": "BadMail", "email": "nope", "country": "USA", "categories": "hardware", "as9100": True},
        {"name": "Dup", "email": "g@x.com", "country": "USA", "categories": "plastic", "as9100": True},
        {"name": "Banned", "email": "b@x.com", "country": "China", "categories": "hardware", "as9100": False},
    ])
    errors, warnings = sa.validate(df, rules)
    assert any("BadMail" in e for e in errors)
    assert any("Dup" in e and "קטגוריות" in e for e in errors)
    assert any("g@x.com" in e for e in errors)  # duplicate email
    assert any("China" in w for w in warnings) and any("AS9100" in w for w in warnings)


def test_merge_updates_by_email_and_adds_new():
    existing = frame([{"name": "Old", "email": "a@x.com", "country": "USA", "categories": "hardware", "quality": 3}])
    incoming = pd.DataFrame([
        {"name": "Old renamed", "email": "A@x.com", "quality": "4.5"},
        {"name": "New", "email": "n@x.com", "country": "Germany", "categories": "chemical"},
    ])
    merged, added, updated = sa.merge(existing, incoming)
    assert (added, updated) == (1, 1)
    a = merged[merged.email == "a@x.com"].iloc[0]
    assert a["name"] == "Old renamed" and a["quality"] == 4.5 and a["country"] == "USA"
    assert set(merged.supplier_id) == {"R001", "R002"}


def test_saved_file_loads_for_the_agent(tmp_path):
    path = tmp_path / "s.csv"
    sa.save(frame([{"name": "S", "email": "s@x.com", "country": "Israel", "categories": "hardware",
                    "as9100": True, "quality": 4}]), path)
    [s] = load_suppliers(path)
    assert s.email == "s@x.com" and s.as9100 and s.categories == ["hardware"] and s.manufacturers == ["*"]


def test_find_suppliers_marks_status_without_api():
    from negotia.discover import CandidateList, SupplierCandidate, find_suppliers
    from negotia.data import load_items

    item = load_items()[0]
    rules = load_rules()

    def fake_search(item, banned, n):
        return "notes", ["https://example.com"]

    def fake_extract(system, prompt, schema, **kw):
        mk = lambda **k: SupplierCandidate(kind="distributor", source_url="https://example.com", evidence="sells it",
                                           confidence="high", **k)
        return CandidateList(candidates=[
            mk(name="Good", country="USA", email="Sales@Good.com", as9100=True),
            mk(name="NoMail", country="UK", email=None),
            mk(name="Banned", country="China", email="x@cn.com"),
            mk(name="Known", country="USA", email="known@example.com"),
        ])

    rows = find_suppliers(item, rules, ["known@example.com"], search=fake_search, extract=fake_extract)
    by = {r["name"]: r for r in rows}
    assert by["Good"]["add"] and by["Good"]["email"] == "sales@good.com" and by["Good"]["as9100"]
    assert not by["NoMail"]["add"] and "מייל" in by["NoMail"]["status"]
    assert by["Banned"]["status"] == "מדינה אסורה" and not by["Banned"]["add"]
    assert by["Known"]["status"] == "כבר ברשימה"
