import json

from negotia.graph_memory import GraphitiMemory
from negotia.graphify_export import export, to_extraction
from negotia.memory import SupplierMemory
from test_graph_memory import fill

from graphify.validate import validate_extraction


def test_extraction_keeps_every_fact_and_its_time_span():
    mem = SupplierMemory()
    fill([mem], n=4)
    ex = to_extraction(mem)
    assert validate_extraction(ex) == []
    facts = {n["fact_id"]: n for n in ex["nodes"] if n["kind"] == "fact"}
    assert set(facts) == {f.id for f in mem.facts}
    old = next(f for f in mem.facts if not f.current)
    assert facts[old.id]["invalid_at"] == old.invalid_at and "outdated" in facts[old.id]["label"]
    assert any(e["relation"] == "superseded_by" and e["source"] == f"fact:{old.id}" for e in ex["edges"])
    assert all(n["label"] != n["id"] for n in ex["nodes"] if n["kind"] == "episode")  # episodes named


def test_graphiti_and_local_export_the_same_graph():
    local, graph = SupplierMemory(), GraphitiMemory()
    fill([local, graph], n=3)
    shape = lambda ex: sorted((e["relation"], e["source"].split(":")[0], e["target"].split(":")[0]) for e in ex["edges"])
    assert shape(to_extraction(local)) == shape(to_extraction(graph))
    graph.close()


def test_export_writes_a_graphify_graph_without_a_model(tmp_path):
    mem = SupplierMemory()
    fill([mem], n=3)
    out = export(mem, tmp_path, html=False)
    g = json.loads((out / "graph.json").read_text())
    assert len([n for n in g["nodes"] if n.get("kind") == "fact"]) == len(mem.facts)
    assert "Token cost: 0 input · 0 output" in (out / "GRAPH_REPORT.md").read_text()
