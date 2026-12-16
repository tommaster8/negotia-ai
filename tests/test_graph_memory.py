from negotia.buyer import CompetitiveBuyer
from negotia.council import StrategyPlan, check_plan
from negotia.data import load_items, load_rules, load_suppliers
from negotia.graph_memory import GraphitiMemory
from negotia.memory import SupplierMemory, new_memory
from negotia.narrator import TemplateNarrator
from negotia.negotiation import negotiate_many
from negotia.rules import eligible_suppliers


def fill(memories, n=8):
    rules = load_rules()
    sups = load_suppliers()
    for item in load_items(rules=rules)[:n]:
        allowed, _ = eligible_suppliers(item, sups, rules)
        results = negotiate_many(item, allowed, CompetitiveBuyer, rules, TemplateNarrator(), seed=0)
        for m in memories:
            m.record(item, results)


def key(f):
    return f.id, f.relation, f.category, f.value, f.valid_at, f.invalid_at


def test_graphiti_holds_the_same_facts_as_the_local_memory():
    local, graph = SupplierMemory(), GraphitiMemory()
    fill([local, graph])
    for sid in {f.supplier_id for f in local.facts}:
        assert sorted(map(key, local.about(sid, history=True))) == sorted(map(key, graph.about(sid, history=True)))
    assert any(not f.current for f in graph.about("S01", history=True))  # old values kept, marked invalid
    assert graph.brief("S01", "hardware") == local.brief("S01", "hardware")
    graph.close()


def test_graphiti_lookup_and_search():
    graph = GraphitiMemory()
    fill([graph], n=3)
    assert graph.get("F1").supplier_id and graph.get("F99999") is None
    hits = graph.search("competing offer", limit=3)
    assert hits and all(f.relation == "reacts_to_competition" for f in hits)
    allowed = [s for s in load_suppliers() if s.supplier_id == graph.get("F1").supplier_id]
    plan = StrategyPlan(open_below_target=0.05, beta_price=1, beta_lead=1, time_weight=0.5, priority="price",
                        use_competition=True, rationale="t", facts_used=["F1"])
    assert check_plan(plan, allowed, graph) == []
    graph.close()


def test_graphiti_keeps_the_graph_between_runs(tmp_path):
    path = str(tmp_path / "graph")
    first = GraphitiMemory(path)
    fill([first], n=2)
    count, clock = len(first.about("S01", history=True)), first.clock
    first.close()
    again = GraphitiMemory(path)
    assert len(again.about("S01", history=True)) == count and again.clock == clock
    again.close()


def test_backend_comes_from_the_rules():
    assert isinstance(new_memory({"memory": {"backend": "graphiti"}}), GraphitiMemory)
    assert type(new_memory({"memory": {"backend": "local"}})) is SupplierMemory


def test_memory_api_builds_lists_and_searches():
    from fastapi.testclient import TestClient

    import api.server as server

    client = TestClient(server.app)  # no "with": the inbox watcher does not start
    data = client.get("/api/memory").json()
    assert data["backend"] == "GraphitiMemory" and len(data["items"]) == 20 and data["facts"]
    assert {f["supplier_id"] for f in data["facts"]} == {s["supplier_id"] for s in data["suppliers"]}
    rebuilt = client.post("/api/memory/build", json={"seed": 1, "persona": "tough"}).json()
    assert rebuilt["persona"] == "tough" and rebuilt["facts"]
    assert client.post("/api/memory/build", json={"persona": "nope"}).status_code == 400
    hits = client.get("/api/memory/search", params={"q": "walked away"}).json()["results"]
    assert hits and all(h["relation"] == "no_deal" for h in hits)
    page = client.get("/api/memory/graphify")
    assert page.status_code == 200 and "graphify" in page.text.lower()
