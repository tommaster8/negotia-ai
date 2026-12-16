"""Knowledge graph of the preliminary design report and what it rests on, for Graphify.

Run: .venv/bin/python report/build_graph.py   (writes report/graphify-out/)

Built by parsing the LaTeX sources, with no language model:
  - the report, its chapters, sections and subsections (chapters/*.tex)
  - every source in references.bib, by kind (article, conference paper, book, website,
    industry report, dataset, course material), with its authors and its venue or publisher
  - which section cites which source (\\cite), and which figures and tables it holds or refers to
  - concepts from the abbreviation list, linked to the sections that use them
  - the internal evidence: the feasibility simulation, the purchase-order dataset, the outline
Graphify then clusters it, writes GRAPH_REPORT.md and draws graph.html.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CHAPTERS = ["01-intro", "02-problem", "03-literature", "04-market", "05-design", "06-plan", "07-risks", "08-summary"]
KINDS = {  # bib entry type -> (node id, Hebrew label)
    "article": ("kind:article", "מאמרי כתב עת"),
    "inproceedings": ("kind:conference", "מאמרי כנס"),
    "book": ("kind:book", "ספרים"),
    "online": ("kind:online", "אתרים ומאמרים ברשת"),
    "report": ("kind:report", "דוחות תעשייה"),
    "misc": ("kind:misc", "חומרי קורס ומאגרי נתונים"),
}
FLAGSHIP = "xia2024bargaining"


# --- parsing -------------------------------------------------------------------------
def braced(s: str, i: int) -> tuple[str, int]:
    """The text inside the brace group that opens at s[i], and the index after it."""
    depth, j = 0, i
    while j < len(s):
        depth += {"{": 1, "}": -1}.get(s[j], 0)
        if depth == 0:
            return s[i + 1:j], j + 1
        j += 1
    return s[i + 1:], len(s)


def plain(tex: str) -> str:
    """LaTeX to readable text: keep the argument of \\en, \\textbf and the like, drop the rest."""
    tex = re.sub(r"\\(?:en|he|textbf|emph|textit|texttt)\{", "{", tex)
    tex = re.sub(r"\\(?:cite|ref|label|eqref)\{[^}]*\}", "", tex)
    tex = re.sub(r"\\[a-zA-Z]+\*?", " ", tex).replace("~", " ").replace("\\%", "%")
    return re.sub(r"\s+", " ", re.sub(r"[{}$\\]", "", tex)).strip()


def parse_bib(text: str) -> dict:
    entries = {}
    for m in re.finditer(r"@(\w+)\s*\{\s*([^,\s]+)\s*,", text):
        body, _ = braced(text, text.index("{", m.start()))
        fields, i = {}, 0
        for f in re.finditer(r"(\w+)\s*=\s*\{", body):
            if f.start() < i:
                continue
            value, i = braced(body, f.end() - 1)
            fields[f.group(1).lower()] = plain(value)
        entries[m.group(2)] = {**fields, "type": m.group(1).lower()}  # the entry type wins over a "type" field
    return entries


def parse_sections(chapter: str, text: str) -> list[dict]:
    """Chapter, sections and subsections, each with its own text (up to the next heading)."""
    heads = list(re.finditer(r"\\(chapter|section|subsection)\*?\{", text))
    out = []
    for k, h in enumerate(heads):
        title, end = braced(text, h.end() - 1)
        body = text[end:heads[k + 1].start() if k + 1 < len(heads) else len(text)]
        out.append({"level": h.group(1), "title": plain(title), "body": body, "file": f"chapters/{chapter}.tex"})
    return out


def floats(body: str) -> list[dict]:
    """Figures and tables in a section: label and caption."""
    out = []
    for env in re.finditer(r"\\begin\{(figure|table)\}(.*?)\\end\{\1\}", body, re.S):
        cap = re.search(r"\\caption\{", env.group(2))
        lab = re.search(r"\\label\{([^}]+)\}", env.group(2))
        if cap and lab:
            out.append({"kind": env.group(1), "label": lab.group(1), "caption": plain(braced(env.group(2), cap.end() - 1)[0])})
    return out


# --- graph ---------------------------------------------------------------------------
def build() -> dict:
    nodes, edges = {}, []

    def node(nid, label, kind, src, **attrs):
        nodes.setdefault(nid, {"id": nid, "label": label, "file_type": "document", "source_file": src,
                               "kind": kind, **attrs})

    def edge(a, b, relation, src):
        edges.append({"source": a, "target": b, "relation": relation, "confidence": "EXTRACTED", "source_file": src})

    bib = parse_bib((HERE / "references.bib").read_text(encoding="utf-8"))
    node("report", "הדוח המכין: סוכן AI למשא ומתן מול ספקים", "report", "main.tex")

    # Sources, their kind, authors and venue.
    for key, e in bib.items():
        kid, klabel = KINDS.get(e["type"], KINDS["misc"])
        if key == "cots2026po":
            kid, klabel = "kind:dataset", "מאגרי נתונים"
        node(kid, klabel, "source_kind", "references.bib")
        year = (e.get("date") or "")[:4]
        title = e.get("title", key)
        node(f"src:{key}", f"{title} ({year})" if year else title, "source", "references.bib", bibkey=key,
             entry_type=e["type"], year=year, url=e.get("url", ""), doi=e.get("doi", ""),
             arxiv=e.get("eprint", ""), flagship=key == FLAGSHIP)
        edge(f"src:{key}", kid, "is_a", "references.bib")
        for name in [a.strip() for a in e.get("author", "").split(" and ") if a.strip()]:
            # Full name as the key: two authors named He or Wang are different people.
            last, _, first = (p.strip() for p in name.partition(","))
            label = f"{last} {first[:1]}." if first else last
            node(f"author:{name.lower()}", label, "author", "references.bib", full_name=name)
            edge(f"src:{key}", f"author:{name.lower()}", "written_by", "references.bib")
        venue = e.get("journaltitle") or e.get("booktitle") or e.get("institution") or e.get("publisher")
        if venue:
            node(f"venue:{venue.lower()}", venue, "venue", "references.bib")
            edge(f"src:{key}", f"venue:{venue.lower()}", "published_in", "references.bib")
    if FLAGSHIP in bib:
        node("flagship", "מאמר הדגל", "role", "references.bib")
        edge(f"src:{FLAGSHIP}", "flagship", "chosen_as", "chapters/03-literature.tex")

    # Concepts from the abbreviation list.
    abbrev = (HERE / "chapters" / "00-abbrev.tex").read_text(encoding="utf-8")
    concepts = {}
    for m in re.finditer(r"\\en\{([^}]+)\}\s*&\s*\\en\{([^}]+)\}\s*&\s*([^\\]+)\\\\", abbrev):
        short, full, meaning = m.group(1), m.group(2), m.group(3).strip()
        concepts[short] = f"concept:{short.lower()}"
        node(concepts[short], f"{short}: {meaning}", "concept", "chapters/00-abbrev.tex", full=full)

    # Internal evidence the report rests on, besides the cited sources.
    node("evidence:simulation", "סימולציית היתכנות: 400 תרחישים, 12 ספקים מדומים", "evidence", "negotia/experiment.py")
    node("evidence:outline", "שלד הדוח ומפת העמודים", "evidence", "work/outline.md")
    edge("report", "evidence:outline", "planned_in", "work/outline.md")

    # Chapters and sections: what each cites, holds, refers to and uses.
    labels = {}
    sections = []
    for ch in CHAPTERS:
        text = (HERE / "chapters" / f"{ch}.tex").read_text(encoding="utf-8")
        chapter_id, section_id = None, None
        for n, s in enumerate(parse_sections(ch, text)):
            if s["level"] == "chapter":
                chapter_id = f"chapter:{ch}"
                node(chapter_id, f"פרק {int(ch[:2])}: {s['title']}", "chapter", s["file"])
                edge("report", chapter_id, "has_chapter", s["file"])
                sid, parent = chapter_id, "report"
            else:
                sid = f"{s['level']}:{ch}:{n}"
                node(sid, s["title"], s["level"], s["file"])
                parent = chapter_id if s["level"] == "section" else (section_id or chapter_id)
                edge(parent, sid, "has_section", s["file"])
                if s["level"] == "section":
                    section_id = sid
            sections.append((sid, s))
            for f in floats(s["body"]):
                fid = f"{f['kind']}:{f['label']}"
                node(fid, ("איור: " if f["kind"] == "figure" else "טבלה: ") + f["caption"], f["kind"], s["file"])
                edge(sid, fid, "contains", s["file"])
                labels[f["label"]] = fid

    for sid, s in sections:
        body, src = s["body"], s["file"]
        for group in re.findall(r"\\cite\w*(?:\[[^\]]*\])?\{([^}]+)\}", body):
            for key in [k.strip() for k in group.split(",")]:
                if key in bib:
                    edge(sid, f"src:{key}", "cites", src)
        for lab in re.findall(r"\\ref\{([^}]+)\}", body):
            if lab in labels and labels[lab] not in {e["target"] for e in edges if e["source"] == sid and e["relation"] == "contains"}:
                edge(sid, labels[lab], "refers_to", src)
        flat = plain(body)
        for short, cid in concepts.items():
            if re.search(rf"(?<![A-Za-z0-9]){re.escape(short)}(?![A-Za-z0-9])", flat):
                edge(sid, cid, "uses_concept", src)
        if "סימולצי" in flat:
            edge(sid, "evidence:simulation", "relies_on", src)

    edges = list({(e["source"], e["target"], e["relation"]): e for e in edges}.values())
    return {"nodes": list(nodes.values()), "edges": edges, "directed": True}


def main() -> None:
    out = HERE / "graphify-out"
    out.mkdir(exist_ok=True)
    graph = build()
    (out / "graph.json").write_text(json.dumps(graph, ensure_ascii=False, indent=1), encoding="utf-8")
    # GRAPHIFY_BACKEND=none: Graphify would otherwise find the API key and name communities with a model.
    env = {**os.environ, "GRAPHIFY_BACKEND": "none", "GRAPHIFY_QUERY_LOG_DISABLE": "1"}
    done = subprocess.run([sys.executable, "-m", "graphify", "cluster-only", str(HERE)], env=env,
                          capture_output=True, text=True)
    if done.returncode != 0:
        sys.exit(done.stderr or done.stdout)
    for backup in out.glob("20*-*-*"):  # Graphify keeps a dated copy of the previous build
        shutil.rmtree(backup, ignore_errors=True)
    kinds = {}
    for n in graph["nodes"]:
        kinds[n["kind"]] = kinds.get(n["kind"], 0) + 1
    print(f"{len(graph['nodes'])} nodes, {len(graph['edges'])} edges: {kinds}\nwrote {out}")


if __name__ == "__main__":
    main()
