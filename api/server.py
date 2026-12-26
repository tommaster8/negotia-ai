"""HTTP API for the Negotia CRM (Next.js frontend in web/).

Wraps the existing engine: real items and suppliers, live email negotiations, approvals,
supplier discovery, settings, and the research experiments (on the separate sample data).
A background thread checks the inbox every few minutes while the server runs.

    .venv/bin/uvicorn api.server:app --port 8000 --reload
"""
from __future__ import annotations

import json
import threading
import time
from datetime import datetime, timezone
from typing import List, Optional

import pandas as pd
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel

from negotia import item_admin, supplier_admin
from negotia.autonomy import LEVELS
from negotia.buyer import BUYERS
from negotia.channels import EmailChannel, email_configured
from negotia.data import DEFAULT_RULES, ITEMS, ROOT, load_items, load_rules, load_suppliers
from negotia.decision import CRITERIA, explain, rank_deals
from negotia.discover import find_suppliers
from negotia.experiment import run_experiment, summarize
from negotia.live import ConfigError, LiveEngine
from negotia.llm import MODEL, LLMError, llm_available
from negotia.models import NegotiationResult, Offer
from negotia.narrator import SimNarrator
from negotia.rules import check_supplier
from negotia.store import Store, offer_from_json
from negotia.supplier_sim import PERSONAS
from negotia.telegram import TelegramBot, TelegramClient, allowed_chats, telegram_configured

app = FastAPI(title="Negotia API")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:3000"], allow_methods=["*"], allow_headers=["*"])

lock = threading.RLock()
engine = LiveEngine(EmailChannel() if email_configured() else None, Store())
watcher = {"last_check": None, "last_error": None, "processed": 0}
bot = TelegramBot(engine, TelegramClient(), allowed_chats(), lock) if telegram_configured() else None
telegram_state = {"last_error": None}


# --- helpers ----------------------------------------------------------------------
def row(r) -> dict:
    d = dict(r)
    for k in ("offer", "last_supplier_offer", "last_buyer_offer"):
        if k in d:
            o = offer_from_json(d[k])
            d[k] = vars(o) if o else None
    if d.get("extraction"):
        d["extraction"] = json.loads(d["extraction"])
    if "buyer_state" in d:
        d.pop("buyer_state")
    return d


def require_email() -> None:
    if engine.channel is None:
        raise HTTPException(503, "תיבת המייל לא מוגדרת. הוסיפו NEGOTIA_EMAIL ו-NEGOTIA_EMAIL_PASSWORD ל-.env והפעילו מחדש את השרת.")


def item_dict(item) -> dict:
    return {**vars(item), "days_left": item.need_by_days}


def negotiation_summary(n) -> dict:
    d = row(n)
    item = engine.items.get(n["sku"])
    sup = engine.suppliers.get(n["supplier_id"])
    d["item"] = item_dict(item) if item else None
    d["supplier_name"] = sup.name if sup else n["supplier_id"]
    last = engine.store.db.execute(
        "SELECT created_at, direction FROM messages WHERE negotiation_id=? ORDER BY id DESC LIMIT 1", (n["id"],)).fetchone()
    d["last_activity"] = last["created_at"] if last else n["created_at"]
    d["last_direction"] = last["direction"] if last else None
    d["open_drafts"] = len(engine.store.open_drafts(n["id"]))
    return d


def watch_loop() -> None:
    while True:
        interval = engine.policy_cfg.get("watch_interval_minutes", 5) * 60
        if engine.channel is not None:
            try:
                incoming = engine.channel.fetch_new()  # outside the lock: a slow mailbox must not freeze the screens
                with lock:
                    watcher["processed"] += engine.tick(incoming)
                watcher["last_error"] = None
            except Exception as e:  # network hiccups must not kill the watcher
                watcher["last_error"] = str(e)
            watcher["last_check"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        time.sleep(interval)


def telegram_loop() -> None:
    """Long-polls Telegram for button presses and commands."""
    while True:
        try:
            bot.poll_once()
            with lock:
                bot.maybe_send_daily()
            telegram_state["last_error"] = None
        except Exception as e:
            telegram_state["last_error"] = str(e)
            time.sleep(10)


@app.on_event("startup")
def start_watcher() -> None:
    threading.Thread(target=watch_loop, daemon=True).start()
    if bot is not None:
        threading.Thread(target=telegram_loop, daemon=True).start()


# --- status & dashboard -------------------------------------------------------------
@app.get("/api/status")
def status():
    return {
        "email_configured": engine.channel is not None,
        "email": engine.channel.address if engine.channel else None,
        "llm_available": llm_available(),
        "model": MODEL,
        "paused": engine.store.paused,
        "sender": engine.sender,
        "sent_today": engine.store.sent_today(),
        "daily_cap": engine.policy_cfg.get("daily_cap", 20),
        "watcher": watcher,
        "telegram": {"configured": bot is not None, "chats": len(bot.chat_ids) if bot else 0, **telegram_state},
    }


@app.get("/api/dashboard")
def dashboard():
    with lock:
        negs = engine.store.negotiations()
        deals = [n for n in negs if n["status"] == "deal"]
        savings = 0.0
        spend = 0.0
        for n in deals:
            item = engine.items.get(n["sku"])
            msgs = [m for m in engine.store.messages(n["id"]) if m["direction"] == "out" and m["action"] in ("accept", "confirm")]
            offer = offer_from_json(msgs[-1]["offer"]) if msgs else None
            if item and offer:
                spend += offer.unit_price * item.quantity
                savings += (item.avg_price - offer.unit_price) * item.quantity
        recent = engine.store.db.execute(
            "SELECT m.*, n.tag, n.sku, n.supplier_id FROM messages m JOIN negotiations n ON m.negotiation_id=n.id"
            " ORDER BY m.id DESC LIMIT 12").fetchall()
        return {
            "counts": {
                "active": sum(n["status"] == "active" for n in negs),
                "needs_attention": sum(n["status"] == "needs_attention" for n in negs),
                "deals": len(deals),
                "closed": sum(n["status"] == "closed" for n in negs),
                "pending_approval": len(engine.store.drafts("pending_approval")),
                "queued": len(engine.store.drafts("queued")),
                "items": len(engine.items),
                "suppliers": len(engine.suppliers),
            },
            "spend": round(spend, 2),
            "savings_vs_market": round(savings, 2),
            "recent": [{**row(m), "supplier_name": getattr(engine.suppliers.get(m["supplier_id"]), "name", m["supplier_id"])}
                       for m in recent],
        }


# --- negotiations & approvals --------------------------------------------------------
class StartRequest(BaseModel):
    sku: str
    supplier_ids: List[str]


class OfferBody(BaseModel):
    unit_price: float
    lead_time_days: int


class ApproveBody(BaseModel):
    body: Optional[str] = None


@app.get("/api/negotiations")
def negotiations(status: Optional[str] = None):
    with lock:
        return [negotiation_summary(n) for n in engine.store.negotiations(status)]


@app.get("/api/negotiations/{nid}")
def negotiation(nid: int):
    with lock:
        n = engine.store.negotiation(nid)
        if n is None:
            raise HTTPException(404, "משא ומתן לא נמצא")
        d = negotiation_summary(n)
        d["messages"] = [row(m) for m in engine.store.messages(nid)]
        d["drafts"] = [row(x) for x in engine.store.open_drafts(nid)]
        return d


def deal_offer(n) -> Optional[Offer]:
    """The agreed terms of a closed deal: the offer in our accept / confirm email."""
    sent = [m for m in engine.store.messages(n["id"]) if m["direction"] == "out" and m["action"] in ("accept", "confirm")]
    return offer_from_json(sent[-1]["offer"]) if sent else None


@app.get("/api/negotiations/{nid}/report")
def report(nid: int):
    """Everything for the negotiation protocol: the thread, who approved what and why, and how
    this supplier compares with the others for the same item (the decision function)."""
    with lock:
        n = engine.store.negotiation(nid)
        if n is None:
            raise HTTPException(404, "משא ומתן לא נמצא")
        d = negotiation_summary(n)
        sup = engine.suppliers.get(n["supplier_id"])
        d["supplier"] = {k: getattr(sup, k) for k in ("supplier_id", "name", "country", "kind", "quality", "as9100")} if sup else None

        # Each email we sent came from a draft; pair them in order to show why it needed approval.
        sent_drafts = [x for x in engine.store.db.execute(
            "SELECT * FROM drafts WHERE negotiation_id=? AND status='sent' ORDER BY id", (nid,)).fetchall()]
        messages = [row(m) for m in engine.store.messages(nid)]
        outs = [m for m in messages if m["direction"] == "out"]
        for m, dr in zip(outs, sent_drafts):
            m["approval_reason"] = dr["reason"]
        d["messages"] = messages
        d["rejected_drafts"] = [row(x) for x in engine.store.db.execute(
            "SELECT * FROM drafts WHERE negotiation_id=? AND status='rejected' ORDER BY id", (nid,)).fetchall()]

        # Decision function over every supplier negotiated for this item.
        item = engine.items.get(n["sku"])
        rows, results, by_id = [], [], {}
        final = False
        for other in engine.store.negotiations():
            if other["sku"] != n["sku"]:
                continue
            s = engine.suppliers.get(other["supplier_id"])
            agreed = deal_offer(other) if other["status"] == "deal" else None
            standing = agreed or (offer_from_json(other["last_supplier_offer"]) if other["status"] != "closed" else None)
            rows.append({"id": other["id"], "tag": other["tag"], "supplier_id": other["supplier_id"],
                         "supplier_name": s.name if s else other["supplier_id"],
                         "status": other["status"], "offer": vars(standing) if standing else None, "agreed": agreed is not None})
            final = final or agreed is not None
            if s and standing:
                results.append((other["status"] == "deal", NegotiationResult(other["sku"], s.supplier_id, "hybrid", "",
                                                                            True, standing, other["round"])))
                by_id[s.supplier_id] = s
        # With at least one deal, rank only the deals; before that, rank the offers on the table.
        candidates = [r for is_deal, r in results if is_deal] if final else [r for _, r in results]
        ranked = rank_deals(item, candidates, by_id, engine.rules) if item and candidates else []
        score = {r.supplier.supplier_id: round(r.score, 3) for r in ranked}
        for r in rows:
            r["score"] = score.get(r["supplier_id"]) if (r["agreed"] or not final) else None
        d["comparison"] = {
            "final": final,
            "rows": sorted(rows, key=lambda r: -(r["score"] or -1)),
            "explanation": explain(item, ranked) if item else "",
            "weights": {label: engine.rules["decision_weights"][k] for k, _, label in CRITERIA},
        }
        d["policy"] = {k: engine.rules.get(k) for k in ("max_rounds", "escalation_zone_share")}
        d["generated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        return d


@app.post("/api/negotiations")
def start(req: StartRequest):
    require_email()
    results = []
    with lock:
        for sid in req.supplier_ids:
            try:
                n = engine.start(req.sku, sid)
                results.append({"supplier_id": sid, "ok": True, "tag": n["tag"], "id": n["id"]})
            except (ConfigError, KeyError) as e:
                results.append({"supplier_id": sid, "ok": False, "error": str(e)})
    return results


@app.post("/api/negotiations/{nid}/continue")
def continue_with(nid: int, body: OfferBody):
    require_email()
    with lock:
        engine.continue_with_offer(nid, Offer(body.unit_price, body.lead_time_days))
    return {"ok": True}


@app.post("/api/negotiations/{nid}/close")
def close(nid: int):
    with lock:
        engine.close(nid)
    return {"ok": True}


@app.get("/api/drafts")
def drafts(status: str = "pending_approval"):
    with lock:
        out = []
        for d in engine.store.drafts(status):
            n = engine.store.negotiation(d["negotiation_id"])
            out.append({**row(d), "negotiation": negotiation_summary(n)})
        return out


@app.post("/api/drafts/{did}/approve")
def approve(did: int, body: ApproveBody):
    require_email()
    with lock:
        sent = engine.approve(did, body.body)
    return {"sent": sent}


@app.post("/api/drafts/{did}/reject")
def reject(did: int):
    with lock:
        engine.reject(did)
    return {"ok": True}


@app.post("/api/inbox/check")
def check_inbox():
    require_email()
    incoming = engine.channel.fetch_new()  # outside the lock, as in watch_loop
    with lock:
        n = engine.tick(incoming)
    watcher["last_check"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    return {"processed": n}


class PauseBody(BaseModel):
    paused: bool


@app.post("/api/pause")
def pause(body: PauseBody):
    engine.store.set_setting("paused", "1" if body.paused else "0")
    return {"paused": engine.store.paused}


# --- items ------------------------------------------------------------------------
class RowsBody(BaseModel):
    rows: List[dict]


@app.get("/api/items")
def items():
    with lock:
        frame = item_admin.load_frame()
        computed = {i.sku: i for i in engine.items.values()}
        open_by_sku = {}
        for n in engine.store.negotiations():
            if n["status"] in ("active", "needs_attention"):
                open_by_sku[n["sku"]] = open_by_sku.get(n["sku"], 0) + 1
        out = []
        for r in frame.to_dict(orient="records"):
            it = computed.get(r["sku"])
            out.append({**r, "computed": item_dict(it) if it else None, "open_negotiations": open_by_sku.get(r["sku"], 0)})
        return out


@app.put("/api/items")
def save_items(body: RowsBody):
    df = item_admin.normalize(pd.DataFrame(body.rows))
    errors, warnings = item_admin.validate(df)
    if errors:
        raise HTTPException(422, {"errors": errors, "warnings": warnings})
    with lock:
        item_admin.save(df)
        engine.reload()
    return {"saved": len(df), "warnings": warnings}


@app.post("/api/items/import")
async def import_items(file: UploadFile = File(...)):
    incoming = item_admin.read_upload(file.filename, await file.read())
    merged, added, updated, unknown = item_admin.merge(item_admin.load_frame(), incoming)
    errors, warnings = item_admin.validate(merged)
    return {"rows": merged.to_dict(orient="records"), "added": added, "updated": updated,
            "unknown_columns": unknown, "errors": errors, "warnings": warnings}


@app.delete("/api/items/{sku}")
def delete_item(sku: str):
    with lock:
        if any(n["sku"] == sku and n["status"] in ("active", "needs_attention") for n in engine.store.negotiations()):
            raise HTTPException(409, "יש משא ומתן פתוח על הפריט הזה. סגרו אותו קודם.")
        df = item_admin.load_frame()
        item_admin.save(df[df["sku"] != sku])
        engine.reload()
    return {"ok": True}


# --- suppliers --------------------------------------------------------------------
@app.get("/api/suppliers")
def suppliers():
    with lock:
        df = supplier_admin.load_frame()
        usage = {}
        for n in engine.store.negotiations():
            u = usage.setdefault(n["supplier_email"].lower(), {"negotiations": 0, "deals": 0, "last_contact": ""})
            u["negotiations"] += 1
            u["deals"] += n["status"] == "deal"
            u["last_contact"] = max(u["last_contact"], n["updated_at"])
        rules = engine.rules
        out = []
        for r in df.to_dict(orient="records"):
            sup = engine.suppliers.get(r["supplier_id"])
            blocked = []
            if sup:
                blocked = [x for x in check_supplier_any(sup, rules)]
            out.append({**r, **usage.get(str(r["email"]).lower(), {"negotiations": 0, "deals": 0, "last_contact": ""}),
                        "blocked_reasons": blocked})
        return out


def check_supplier_any(sup, rules) -> List[str]:
    """Rule problems that do not depend on a specific item (country, certification, quality)."""
    reasons = []
    if sup.country in rules.get("banned_countries", []):
        reasons.append(f"מדינה אסורה ({sup.country})")
    if rules.get("require_as9100") and not sup.as9100:
        reasons.append("אין AS9100")
    if sup.quality < rules.get("min_quality", 0):
        reasons.append("איכות מתחת למינימום")
    return reasons


@app.put("/api/suppliers")
def save_suppliers(body: RowsBody):
    df = supplier_admin.normalize(pd.DataFrame(body.rows))
    errors, warnings = supplier_admin.validate(df, engine.rules)
    if errors:
        raise HTTPException(422, {"errors": errors, "warnings": warnings})
    with lock:
        supplier_admin.save(df)
        engine.reload()
    return {"saved": len(df), "warnings": warnings}


@app.post("/api/suppliers/import")
async def import_suppliers(file: UploadFile = File(...)):
    incoming = supplier_admin.read_upload(file.filename, await file.read())
    merged, added, updated = supplier_admin.merge(supplier_admin.load_frame(), incoming)
    errors, warnings = supplier_admin.validate(merged, engine.rules)
    return {"rows": merged.to_dict(orient="records"), "added": added, "updated": updated,
            "errors": errors, "warnings": warnings}


class DiscoverBody(BaseModel):
    sku: str


@app.post("/api/suppliers/discover")
def discover(body: DiscoverBody):
    if not llm_available():
        raise HTTPException(503, "אין מפתח API של Claude")
    item = engine.items.get(body.sku)
    if item is None:
        raise HTTPException(404, "פריט לא נמצא")
    try:
        return find_suppliers(item, engine.rules, list(supplier_admin.load_frame()["email"]))
    except LLMError as e:
        raise HTTPException(502, f"החיפוש נכשל: {e}")


@app.get("/api/suppliers/eligible/{sku}")
def eligible(sku: str):
    with lock:
        item = engine.items.get(sku)
        if item is None:
            raise HTTPException(404, "פריט לא נמצא")
        return [{"supplier_id": s.supplier_id, "name": s.name, "email": s.email, "country": s.country,
                 "reasons": check_supplier(item, s, engine.rules)} for s in engine.suppliers.values()]


# --- settings ---------------------------------------------------------------------
EDITABLE = ["sender", "send_policy", "banned_countries", "require_as9100", "min_quality", "max_suppliers_per_item",
            "target_price_discount", "red_line_markup", "target_lead_time_buffer_days", "decision_weights",
            "max_rounds", "escalation_zone_share"]


@app.get("/api/settings")
def get_settings():
    rules = load_rules()
    return {k: rules[k] for k in EDITABLE if k in rules} | {"countries": sorted(rules["country_risk"])}


@app.put("/api/settings")
def put_settings(body: dict):
    rules = load_rules()
    for k in EDITABLE:
        if k in body:
            rules[k] = body[k]
    with open(DEFAULT_RULES, "w", encoding="utf-8") as f:
        json.dump(rules, f, ensure_ascii=False, indent=2)
    with lock:
        engine.reload()
    return {"ok": True}


# --- research (simulation on the synthetic sample data) -----------------------------
research_run: dict = {"outcomes": []}


class ResearchBody(BaseModel):
    buyers: List[str] = ["hybrid", "accept_first"]
    personas: List[str] = list(PERSONAS)
    seeds: int = 3
    approval_delay: float = 1.0  # days each approval adds, for the autonomy table
    issues: List[str] = []  # extra issues approved for every item, e.g. ["payment"]


@app.post("/api/research/run")
def research(body: ResearchBody):
    if "llm" in body.buyers and not llm_available():
        raise HTTPException(503, "סוכן ה-LLM דורש מפתח API")
    if any(BUYERS[b].council for b in body.buyers if b in BUYERS):
        raise HTTPException(400, "סוכן המועצה רץ כרגע רק משורת הפקודה, עם תקציב (--budget)")
    personas = [None if p == "market" else p for p in body.personas]
    rules = load_rules()
    rules.setdefault("packages", {})["default_issues"] = ["price", "lead_time", *body.issues]
    rows, outcomes = run_experiment(body.buyers, personas, body.seeds, SimNarrator(),
                                    items=load_items(rules=rules), rules=rules)
    research_run["outcomes"] = outcomes  # kept in memory for the conversation viewer
    # The same negotiations scored at each autonomy level (the decisions do not depend on it).
    autonomy = pd.DataFrame([o.autonomy_row(lv, body.approval_delay) for o in outcomes for lv in LEVELS])

    def records(df: pd.DataFrame) -> list:
        return df.astype(object).where(pd.notna(df), None).to_dict(orient="records")  # NaN is not valid JSON

    return {
        "by_buyer": records(summarize(rows, ["buyer"])),
        "by_buyer_persona": records(summarize(rows, ["buyer", "persona"])),
        "autonomy": records(summarize(autonomy, ["buyer"])) if len(autonomy) else [],
        "runs": len(rows),
        "scenarios": [{"index": i, "buyer": o.buyer, "persona": o.persona, "seed": o.seed, "sku": o.item.sku,
                       "description": o.item.description, "suppliers": len(o.results),
                       "deal": o.recommended is not None,
                       "supplier": o.recommended.supplier.name if o.recommended else None,
                       "offer": vars(o.recommended.result.final_offer) if o.recommended else None,
                       "met_both": bool(o.row()["met_both"])}
                      for i, o in enumerate(outcomes)],
    }


@app.get("/api/research/scenario/{index}")
def research_scenario(index: int):
    """One item from the last experiment: the full conversation with each supplier."""
    outcomes = research_run["outcomes"]
    if not 0 <= index < len(outcomes):
        raise HTTPException(404, "התרחיש לא נמצא. הריצו את הניסוי שוב.")
    o = outcomes[index]
    names = {s.supplier_id: s for s in load_suppliers()}
    scores = {d.supplier.supplier_id: round(d.score, 3) for d in o.ranked}
    top = o.recommended.supplier.supplier_id if o.recommended else None
    return {
        "buyer": o.buyer, "persona": o.persona, "seed": o.seed,
        "item": vars(o.item),
        "explanation": o.explanation(),
        "negotiations": [{
            "supplier_id": r.supplier_id,
            "supplier_name": names[r.supplier_id].name if r.supplier_id in names else r.supplier_id,
            "country": names[r.supplier_id].country if r.supplier_id in names else "",
            "persona": r.persona, "deal": r.deal, "ended_by": r.ended_by, "rounds": r.rounds,
            "final_offer": vars(r.final_offer) if r.final_offer else None,
            "score": scores.get(r.supplier_id), "recommended": r.supplier_id == top,
            "turns": [{"round": t.round, "speaker": t.speaker, "action": t.action, "message": t.message,
                       "offer": vars(t.offer) if t.offer else None, "cites": vars(t.cites) if t.cites else None,
                       "alternatives": [vars(a) for a in t.alternatives]}
                      for t in r.transcript],
        } for r in o.results],
    }


# --- supplier memory (Graphiti, filled from the simulation) ---------------------------
memory_view: dict = {"memory": None, "items": [], "seed": 0, "persona": None}
memory_lock = threading.Lock()


class MemoryBody(BaseModel):
    seed: int = 0
    persona: Optional[str] = None  # None = each supplier's own persona


def _fact_json(f) -> dict:
    return {"id": f.id, "supplier_id": f.supplier_id, "relation": f.relation, "value": f.value, "text": f.text,
            "category": f.category, "source": f.source, "valid_at": f.valid_at, "invalid_at": f.invalid_at}


def _build_memory(seed: int, persona: Optional[str]) -> None:
    from negotia.memory import fill_from_simulation, new_memory

    rules = load_rules()
    old = memory_view["memory"]
    memory = new_memory({**rules, "memory": {**rules.get("memory", {}), "graphiti_path": None}})
    items = fill_from_simulation(memory, rules, seed=seed, persona=persona)
    memory_view.update(memory=memory, items=items, seed=seed, persona=persona)
    if old is not None:
        old.close()


def _memory_payload() -> dict:
    memory = memory_view["memory"]
    names = {s.supplier_id: s for s in load_suppliers()}
    facts = memory.all_facts()
    used = sorted({f.supplier_id for f in facts})
    return {
        "backend": type(memory).__name__, "seed": memory_view["seed"], "persona": memory_view["persona"],
        "items": [{"sku": i.sku, "description": i.description, "category": i.category} for i in memory_view["items"]],
        "suppliers": [{"supplier_id": s, "name": names[s].name if s in names else s,
                       "kind": names[s].kind if s in names else "", "country": names[s].country if s in names else ""}
                      for s in used],
        "facts": [_fact_json(f) for f in facts],
    }


@app.get("/api/memory")
def memory_get():
    """The supplier memory, built on first use from one simulated pass over the sample items."""
    with memory_lock:
        if memory_view["memory"] is None:
            _build_memory(0, None)
        return _memory_payload()


@app.post("/api/memory/build")
def memory_build(body: MemoryBody):
    if body.persona is not None and body.persona not in PERSONAS:
        raise HTTPException(400, "פרופיל ספק לא מוכר")
    with memory_lock:
        _build_memory(body.seed, body.persona)
        return _memory_payload()


@app.get("/api/memory/graphify")
def memory_graphify():
    """The current supplier memory as a Graphify graph (graph.html), built locally with no model calls."""
    from negotia.graphify_export import export

    with memory_lock:
        if memory_view["memory"] is None:
            _build_memory(0, None)
        names = {s.supplier_id: s.name for s in load_suppliers()}
        out = export(memory_view["memory"], ROOT / "results" / "memory_graph", names)
    return FileResponse(out / "graph.html", media_type="text/html")


@app.get("/api/memory/search")
def memory_search(q: str, history: bool = False):
    """Graphiti's hybrid search (keywords + vectors) over the facts."""
    with memory_lock:
        if memory_view["memory"] is None:
            _build_memory(0, None)
        memory = memory_view["memory"]
        if not hasattr(memory, "search"):
            raise HTTPException(400, "החיפוש זמין רק בזיכרון של Graphiti")
        return {"results": [_fact_json(f) for f in memory.search(q, limit=15, current_only=not history)]}


# --- knowledge graph of the preliminary design report (Graphify) ---------------------
report_lock = threading.Lock()


@app.get("/api/report/graph")
def report_graph(rebuild: bool = False):
    """Graphify's graph.html of the report and its sources, rebuilt when a chapter or the
    reference list changed since the last build (report/build_graph.py, no model calls)."""
    import subprocess
    import sys

    report = ROOT / "report"
    out = report / "graphify-out" / "graph.html"
    sources = [report / "references.bib", *(report / "chapters").glob("*.tex")]
    with report_lock:
        stale = not out.exists() or max(p.stat().st_mtime for p in sources) > out.stat().st_mtime
        if rebuild or stale:
            done = subprocess.run([sys.executable, str(report / "build_graph.py")], capture_output=True, text=True)
            if done.returncode != 0:
                raise HTTPException(500, f"בניית הגרף נכשלה: {(done.stderr or done.stdout)[-500:]}")
    return FileResponse(out, media_type="text/html", headers={"Cache-Control": "no-store"})
