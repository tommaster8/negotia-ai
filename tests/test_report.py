from fastapi.testclient import TestClient

import api.server as server
from test_live import SID, SKU, make_engine, offer_reply  # noqa: F401  (fixture)


def test_report_has_thread_reasons_and_comparison(make_engine, monkeypatch):
    e = make_engine([offer_reply(0.05, 20), offer_reply(0.11, 30)])
    monkeypatch.setattr(server, "engine", e)
    cheap, pricey = e.start(SKU, "S01"), e.start(SKU, SID)
    for d in e.store.drafts("pending_approval"):
        e.approve(d["id"])
    for out in list(e.channel.outbox):
        e.channel.reply(out["message_id"], out["to"], "Re: " + out["subject"], "(quote)")
    e.tick()
    for d in e.store.drafts("pending_approval"):  # accept the cheap one (needs approval)
        if d["negotiation_id"] == cheap["id"]:
            e.approve(d["id"])

    r = TestClient(server.app).get(f"/api/negotiations/{pricey['id']}/report").json()
    assert r["tag"] == pricey["tag"] and r["supplier"]["supplier_id"] == SID
    first_out = next(m for m in r["messages"] if m["direction"] == "out")
    assert first_out["action"] == "rfq" and first_out["approval_reason"] == "מייל ראשון לספק הזה"
    comp = r["comparison"]
    assert comp["final"] and {row["tag"] for row in comp["rows"]} == {cheap["tag"], pricey["tag"]}
    top = comp["rows"][0]
    assert top["tag"] == cheap["tag"] and top["agreed"] and top["score"] == 1.0
    assert "המלצה" in comp["explanation"]
    assert TestClient(server.app).get("/api/negotiations/9999/report").status_code == 404


def test_research_scenario_returns_each_conversation():
    client = TestClient(server.app)
    run = client.post("/api/research/run", json={"buyers": ["hybrid_comp"], "personas": ["flexible"], "seeds": 1}).json()
    assert len(run["scenarios"]) == run["runs"] == 20
    first = run["scenarios"][0]
    s = client.get(f"/api/research/scenario/{first['index']}").json()
    assert s["item"]["sku"] == first["sku"] and len(s["negotiations"]) == first["suppliers"]
    turns = s["negotiations"][0]["turns"]
    assert turns[0]["action"] == "rfq" and turns[1]["speaker"] == "supplier" and turns[1]["offer"]
    assert any(t["cites"] for n in s["negotiations"] for t in n["turns"])  # competition shows in the thread
    assert client.get("/api/research/scenario/99999").status_code == 404
