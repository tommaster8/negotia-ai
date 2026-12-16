"""Export the supplier memory to Graphify (graphify.net), for viewing and querying.

The memory itself stays in Graphiti (or the local list): Graphify has no notion of time and
is built from files, not written to during a run. This module turns the facts into a
Graphify graph, so the same history can be opened in graph.html and asked with
`graphify query / explain / path --graph <out>/graphify-out/graph.json`.

Every fact becomes a node, not an edge. A supplier often has several facts in one category,
and Graphify keeps one edge per pair of nodes, so facts as edges would be lost. As nodes they
also keep valid_at / invalid_at, and an outdated fact points to the fact that replaced it.

Free and offline: the graph is written by code, clustering is Leiden on the structure, and
communities are named after their hub. No language model is called.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Dict, Optional

from .memory import SupplierMemory

# Graphify treats a node whose source_file has no extension as a side concept and leaves it
# out of the report, so each node names a virtual file: one per supplier, category, episode.
def _src(kind: str, key: str) -> str:
    return f"supplier_memory/{kind}/{key}.json"


def _node(nid: str, label: str, kind: str, source: str, **attrs) -> dict:
    return {"id": nid, "label": label, "file_type": "document", "source_file": source, "kind": kind, **attrs}


def _edge(source: str, target: str, relation: str, src: str) -> dict:
    return {"source": source, "target": target, "relation": relation, "confidence": "EXTRACTED",
            "source_file": src}


def to_extraction(memory: SupplierMemory, names: Optional[Dict[str, str]] = None) -> dict:
    """The memory as a Graphify extraction: suppliers, categories, episodes and facts as nodes."""
    names = names or {}
    facts = memory.all_facts()
    nodes: Dict[str, dict] = {}
    edges = []

    for f in facts:
        sup, cat, fid = f"supplier:{f.supplier_id}", f"category:{f.category}", f"fact:{f.id}"
        src = _src("suppliers", f.supplier_id)
        nodes.setdefault(sup, _node(sup, names.get(f.supplier_id, f.supplier_id), "supplier", src,
                                    supplier_id=f.supplier_id))
        nodes.setdefault(cat, _node(cat, f.category, "category", _src("categories", f.category)))
        label = f"{f.supplier_id} {f.text}" + ("" if f.current else f" (outdated since t={f.invalid_at})")
        nodes[fid] = _node(fid, label, "fact", src, fact_id=f.id, relation=f.relation, value=f.value,
                           category=f.category, valid_at=f.valid_at, invalid_at=f.invalid_at, current=f.current)
        edges += [_edge(sup, fid, f.relation, src), _edge(fid, cat, "in_category", src)]
        if f.source:
            ep = f"episode:{f.source}"
            if ep not in nodes:
                episode = memory.episode(f.source)
                nodes[ep] = _node(ep, episode.name if episode else f.source, "episode", _src("episodes", f.source),
                                  time=episode.time if episode else f.valid_at)
            edges.append(_edge(fid, ep, "learned_from", src))

    # An outdated single-valued fact points to the one that replaced it.
    by_key: Dict[tuple, list] = {}
    for f in facts:
        by_key.setdefault((f.supplier_id, f.relation, f.category), []).append(f)
    for chain in by_key.values():
        chain.sort(key=lambda f: f.valid_at)
        for old, new in zip(chain, chain[1:]):
            if old.invalid_at is not None and old.invalid_at == new.valid_at:
                edges.append(_edge(f"fact:{old.id}", f"fact:{new.id}", "superseded_by",
                                   _src("suppliers", old.supplier_id)))

    return {"nodes": list(nodes.values()), "edges": edges, "directed": True}


def export(memory: SupplierMemory, out_dir: str | Path, names: Optional[Dict[str, str]] = None,
           html: bool = True) -> Path:
    """Write <out_dir>/graphify-out/ (graph.json, GRAPH_REPORT.md, graph.html) and return its path.

    The out folder holds supplier names and negotiation history, so keep it out of Git."""
    out = Path(out_dir) / "graphify-out"
    out.mkdir(parents=True, exist_ok=True)
    (out / "graph.json").write_text(json.dumps(to_extraction(memory, names), ensure_ascii=False, indent=1),
                                    encoding="utf-8")
    # cluster-only builds, clusters, reports and draws the graph. GRAPHIFY_BACKEND=none keeps it
    # from naming communities with a model (it would find our API key); they are named by hub.
    env = {**os.environ, "GRAPHIFY_BACKEND": "none", "GRAPHIFY_QUERY_LOG_DISABLE": "1"}
    cmd = [sys.executable, "-m", "graphify", "cluster-only", str(out_dir)]
    if not html:
        cmd.append("--no-viz")
    done = subprocess.run(cmd, env=env, capture_output=True, text=True)
    if done.returncode != 0:
        raise RuntimeError(f"graphify failed: {done.stderr.strip() or done.stdout.strip()}")
    return out


if __name__ == "__main__":
    import argparse

    from .data import load_rules, load_suppliers
    from .memory import fill_from_simulation, new_memory

    ap = argparse.ArgumentParser(description="Fill the supplier memory from one simulated pass and export it to Graphify.")
    ap.add_argument("--out", default="results/memory_graph")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--persona", default=None)
    args = ap.parse_args()
    rules = load_rules()
    mem = new_memory(rules)
    fill_from_simulation(mem, rules, seed=args.seed, persona=args.persona)
    path = export(mem, args.out, {s.supplier_id: s.name for s in load_suppliers()})
    print(f"{len(mem.all_facts())} facts written to {path}")
    mem.close()
