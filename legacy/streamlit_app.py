"""Negotia UI (Hebrew). Run: .venv/bin/streamlit run app.py"""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

import pandas as pd
import streamlit as st

from negotia.buyer import BUYERS
from negotia.channels import EmailChannel, MemoryChannel, email_configured
from negotia.live import ConfigError, LiveEngine
from negotia.models import Offer
from negotia.rules import check_supplier
from negotia.store import DEFAULT_DB, Store, offer_from_json
from negotia.data import DEFAULT_RULES, LIVE_SUPPLIERS, load_items, load_rules, load_suppliers
from negotia.experiment import run_experiment, run_item, summarize
from negotia.llm import MODEL, llm_available
from negotia.narrator import ClaudeNarrator, TemplateNarrator
from negotia import supplier_admin
from negotia.discover import find_suppliers
from negotia.llm import LLMError
from negotia.supplier_sim import PERSONA_LABELS_HE, PERSONAS

st.set_page_config(page_title="Negotia: סוכן משא ומתן", layout="wide")
st.markdown(
    """<style>
    .stApp, .stMarkdown, .stSelectbox, .stRadio, .stMultiSelect {direction: rtl; text-align: right;}
    .msg {direction: ltr; text-align: left; padding: 8px 12px; border-radius: 10px; margin: 4px 0; font-size: 0.92rem;}
    .buyer {background: #e8f0fe; margin-right: 18%;}
    .supplier {background: #f1f3f4; margin-left: 18%;}
    .system {background: #fde7e9; font-style: italic;}
    .meta {font-size: 0.75rem; opacity: 0.7;}
    </style>""",
    unsafe_allow_html=True,
)

BUYER_LABELS = {"hybrid": "היברידי (פונקציית החלטה + LLM מנסח)", "llm": "LLM בלבד", "accept_first": "מקבל הצעה ראשונה (מצב קיים)"}
PERSONA_OPTIONS = {"market": "לפי נתוני הספקים"} | {p: PERSONA_LABELS_HE[p] for p in PERSONAS}
CRITERIA_HE = {"price": "מחיר", "lead_time": "זמן אספקה", "quality": "איכות", "country_risk": "סיכון מדינה"}


def save_upload(upload) -> Path | None:
    if upload is None:
        return None
    tmp = Path(tempfile.mkdtemp()) / upload.name
    tmp.write_bytes(upload.getvalue())
    return tmp


# --- sidebar: data and settings -------------------------------------------------
with st.sidebar:
    st.header("נתונים והגדרות")
    items_file = save_upload(st.file_uploader("קובץ פריטים (CSV)", type="csv"))
    suppliers_file = save_upload(st.file_uploader("קובץ ספקים (CSV)", type="csv"))
    st.caption("בלי העלאה משתמשים בנתוני הדוגמה שבתיקייה data.")

    rules = load_rules()
    with st.expander("חוקים ומשקלים"):
        rules["banned_countries"] = st.multiselect(
            "מדינות אסורות", sorted(rules["country_risk"]), default=rules["banned_countries"])
        rules["require_as9100"] = st.checkbox("חובת AS9100", value=rules["require_as9100"])
        rules["max_rounds"] = st.slider("מקסימום סבבים", 3, 15, rules["max_rounds"])
        st.caption("משקלי פונקציית ההחלטה (TOPSIS)")
        w = {k: st.slider(CRITERIA_HE[k], 0.0, 1.0, v, 0.05) for k, v in rules["decision_weights"].items()}
        total = sum(w.values()) or 1.0
        rules["decision_weights"] = {k: v / total for k, v in w.items()}

    use_claude = st.toggle("ניסוח הודעות עם Claude", value=False, disabled=not llm_available())
    if not llm_available():
        st.caption("לא הוגדר ANTHROPIC_API_KEY: ההודעות נכתבות מתבנית, וסוכן ה-LLM בלבד לא זמין.")
    else:
        st.caption(f"מודל: {MODEL}")

items = load_items(items_file, rules) if items_file else load_items(rules=rules)
suppliers = load_suppliers(suppliers_file) if suppliers_file else load_suppliers()
narrator = ClaudeNarrator() if use_claude else TemplateNarrator()
buyer_names = [b for b in BUYERS if b != "llm" or llm_available()]

st.title("Negotia: סימולציית משא ומתן אוטונומי לפריטי מדף")
tab_single, tab_exp, tab_live, tab_suppliers, tab_data = st.tabs(
    ["משא ומתן על פריט", "ניסוי השוואתי", "ספקים אמיתיים", "ניהול ספקים", "נתונים"])

# --- tab 1: one item -------------------------------------------------------------
with tab_single:
    c1, c2, c3 = st.columns(3)
    sku = c1.selectbox("פריט", [i.sku for i in items],
                       format_func=lambda s: f"{s} | {next(i.description for i in items if i.sku == s)}")
    buyer = c2.selectbox("סוכן קונה", buyer_names, format_func=BUYER_LABELS.get)
    persona = c3.selectbox("פרופיל ספקים", list(PERSONA_OPTIONS), format_func=PERSONA_OPTIONS.get)
    item = next(i for i in items if i.sku == sku)

    m = st.columns(5)
    m[0].metric("מחיר ממוצע", f"${item.avg_price:,.4f}")
    m[1].metric("מחיר מטרה", f"${item.target_price:,.4f}")
    m[2].metric("קו אדום", f"${item.red_line_price:,.4f}")
    m[3].metric("זמן אספקה מטרה", f"{item.target_lead_time_days} ימים")
    m[4].metric("תאריך גג", f"{item.need_by_days} ימים")

    if st.button("הרץ משא ומתן", type="primary"):
        with st.spinner("מנהל משא ומתן מול הספקים..."):
            st.session_state["outcome"] = run_item(item, suppliers, buyer, rules, narrator,
                                                   None if persona == "market" else persona)
            st.session_state.pop("approval", None)

    outcome = st.session_state.get("outcome")
    if outcome and outcome.item.sku == item.sku:
        st.subheader("המלצה")
        st.info(outcome.explanation())
        if outcome.recommended:
            a1, a2, _ = st.columns([1, 1, 4])
            if a1.button("אישור הזמנה"):
                st.session_state["approval"] = "אושר על ידי הקניין"
            if a2.button("דחייה"):
                st.session_state["approval"] = "נדחה על ידי הקניין"
            if "approval" in st.session_state:
                st.success(st.session_state["approval"])

        if outcome.ranked:
            st.subheader("דירוג העסקאות")
            st.dataframe(pd.DataFrame([{
                "ספק": d.supplier.name, "מדינה": d.supplier.country,
                "מחיר ליחידה": d.result.final_offer.unit_price, "זמן אספקה": d.result.final_offer.lead_time_days,
                "איכות": d.supplier.quality, "ציון": round(d.score, 3), "לאישור קניין": d.result.escalate,
            } for d in outcome.ranked]), hide_index=True, use_container_width=True)

        st.subheader("פרוטוקולי השיחות")
        for r in outcome.results:
            sup = next(s for s in suppliers if s.supplier_id == r.supplier_id)
            status = f"עסקה: {r.final_offer}" if r.deal else "ללא עסקה"
            with st.expander(f"{sup.name} ({sup.country}) | פרופיל {PERSONA_LABELS_HE[r.persona]} | {status} | {r.ended_by}"):
                for t in r.transcript:
                    offer = f" | {t.offer}" if t.offer else ""
                    st.markdown(
                        f'<div class="msg {t.speaker}"><div class="meta">round {t.round} · {t.speaker} · {t.action}{offer}</div>{t.message}</div>',
                        unsafe_allow_html=True)

# --- tab 2: experiment -----------------------------------------------------------
with tab_exp:
    st.caption("מריץ את כל הפריטים מול כל פרופיל ספקים, עם כמה חזרות, ומשווה בין סוכני הקנייה.")
    e1, e2, e3 = st.columns(3)
    exp_buyers = e1.multiselect("סוכני קנייה", buyer_names, default=[b for b in ("hybrid", "accept_first") if b in buyer_names],
                                format_func=BUYER_LABELS.get)
    exp_personas = e2.multiselect("פרופילי ספקים", list(PERSONA_OPTIONS), default=list(PERSONAS), format_func=PERSONA_OPTIONS.get)
    seeds = e3.number_input("חזרות", 1, 20, 3)
    if "llm" in exp_buyers:
        st.warning("סוכן ה-LLM קורא ל-API בכל סבב. ריצה מלאה עולה כסף; כדאי להתחיל עם מעט חזרות.")
    if st.button("הרץ ניסוי", type="primary", disabled=not exp_buyers or not exp_personas):
        bar = st.progress(0.0)
        rows, _ = run_experiment(exp_buyers, [None if p == "market" else p for p in exp_personas], int(seeds),
                                 narrator, items, suppliers, rules, progress=lambda i, n: bar.progress(i / n))
        st.session_state["rows"] = rows

    rows = st.session_state.get("rows")
    if rows is not None:
        pct = {c: st.column_config.ProgressColumn(c, min_value=0.0, max_value=1.0, format="percent")
               for c in ("deal_rate", "met_price_rate", "met_lead_time_rate", "met_both_rate")}
        st.subheader("לפי סוכן קונה")
        st.dataframe(summarize(rows, ["buyer"]), hide_index=True, use_container_width=True, column_config=pct)
        st.subheader("לפי סוכן קונה ופרופיל ספק")
        st.dataframe(summarize(rows, ["buyer", "persona"]), hide_index=True, use_container_width=True, column_config=pct)
        st.download_button("הורדת כל השורות (CSV)", rows.to_csv(index=False).encode(), "negotia_rows.csv", "text/csv")

# --- tab 3: live email negotiations ----------------------------------------------
with tab_live:
    real_ready = email_configured()
    dry = st.toggle("מצב ניסיון (בלי מיילים אמיתיים)", value=not real_ready, disabled=not real_ready,
                    help="במצב ניסיון המיילים נשמרים בזיכרון, ואתם כותבים את תשובות הספק בעצמכם.")
    if not real_ready:
        st.info("המייל עוד לא מוגדר, ולכן רק מצב ניסיון זמין. כדי לשלוח באמת, הוסיפו NEGOTIA_EMAIL "
                "ו-NEGOTIA_EMAIL_PASSWORD לקובץ .env (ההוראות ב-README).")

    key = "live_dry" if dry else "live_real"
    if key not in st.session_state:
        live_rules = load_rules()
        live_suppliers = load_suppliers() if dry else load_suppliers(LIVE_SUPPLIERS)
        if dry:
            store = Store(DEFAULT_DB.with_name("negotiations_dryrun.db"))
            for s in live_suppliers:
                s.email = s.email or f"{s.supplier_id.lower()}@supplier.test"
            sender = live_rules["sender"]
            live_rules["sender"] = {"org": sender["org"] or "Negotia test", "name": sender["name"] or "Test Buyer",
                                    "signature": sender["signature"] or "Test Buyer\nNegotia test"}
        else:
            store = Store()
        # The engine builds its own narrator with the configured sender identity.
        st.session_state[key] = LiveEngine(MemoryChannel() if dry else EmailChannel(), store, live_rules,
                                           items, live_suppliers)
    engine: LiveEngine = st.session_state[key]
    store = engine.store

    s1, s2, s3 = st.columns(3)
    s1.metric("נשלחו היום", f"{store.sent_today()} / {engine.policy_cfg['daily_cap']}")
    s2.metric("ממתינים לאישור", len(store.drafts("pending_approval")))
    paused = s3.toggle("השהיית כל השליחות", value=store.paused)
    if paused != store.paused:
        store.set_setting("paused", "1" if paused else "0")
    if not dry and not (engine.sender.get("org") and engine.sender.get("name")):
        st.warning("יש למלא sender.org ו-sender.name בקובץ config/rules.json לפני פנייה לספקים.")

    st.subheader("פתיחת משא ומתן")
    l1, l2 = st.columns(2)
    live_sku = l1.selectbox("פריט", list(engine.items), key="live_sku")
    allowed = [s for s in engine.suppliers.values()
               if s.email and not check_supplier(engine.items[live_sku], s, engine.rules)]
    picked = l2.multiselect("ספקים (רק ספקים מורשים עם כתובת מייל)", [s.supplier_id for s in allowed],
                            format_func=lambda i: f"{engine.suppliers[i].name} <{engine.suppliers[i].email}>")
    b1, b2 = st.columns([1, 1])
    if b1.button("פתח משא ומתן", type="primary", disabled=not picked):
        notes = []
        for sid in picked:
            try:
                notes.append(("success", f"נפתח {engine.start(live_sku, sid)['tag']} מול {sid}"))
            except ConfigError as e:
                notes.append(("error", str(e)))
        st.session_state["live_flash"] = notes
        st.rerun()
    if b2.button("בדוק תיבת דואר ושלח את מה שבתור"):
        with st.spinner("קורא מיילים..."):
            st.session_state["live_flash"] = [("success", f"עובדו {engine.tick()} תשובות")]
        st.rerun()
    for kind, text in st.session_state.pop("live_flash", []):
        getattr(st, kind)(text)

    st.subheader("ממתינים לאישור")
    pending = store.drafts("pending_approval")
    if not pending:
        st.caption("אין טיוטות שממתינות.")
    for d in pending:
        neg = store.negotiation(d["negotiation_id"])
        with st.container(border=True):
            st.markdown(f"**{neg['tag']}** · {neg['sku']} · {engine.suppliers[neg['supplier_id']].name} "
                        f"<{neg['supplier_email']}> · פעולה: `{d['action']}` · סיבה: {d['reason']}")
            body = st.text_area("נוסח המייל", d["body"], key=f"body{d['id']}", height=160)
            c1, c2, _ = st.columns([1, 1, 4])
            if c1.button("שלח", key=f"send{d['id']}", type="primary"):
                engine.approve(d["id"], body)
                st.rerun()
            if c2.button("דחה", key=f"rej{d['id']}"):
                engine.reject(d["id"])
                st.rerun()

    queued = store.drafts("queued")
    if queued:
        st.subheader("בתור לשליחה אוטומטית")
        st.caption("טיוטות שמותר לשלוח אוטומטית, אבל אחד מבלמי הבטיחות מעכב אותן. הן יישלחו בבדיקה הבאה.")
    for d in queued:
        neg = store.negotiation(d["negotiation_id"])
        with st.container(border=True):
            st.markdown(f"**{neg['tag']}** · {neg['sku']} · `{d['action']}` · {offer_from_json(d['offer']) or ''} · "
                        f"ממתין בגלל: {d['reason']}")
            st.markdown(f'<div class="msg buyer">{d["body"]}</div>'.replace("\n", "<br>"), unsafe_allow_html=True)
            q1, q2, _ = st.columns([1, 1, 4])
            if q1.button("שלח עכשיו", key=f"now{d['id']}"):
                engine.approve(d["id"])
                st.rerun()
            if q2.button("בטל", key=f"cancel{d['id']}"):
                engine.reject(d["id"])
                st.rerun()

    attention = store.negotiations("needs_attention")
    if attention:
        st.subheader("דורש התערבות")
    for neg in attention:
        with st.container(border=True):
            st.markdown(f"**{neg['tag']}** · {neg['sku']} · {neg['supplier_id']} · {neg['note']}")
            last_in = store.last_inbound(neg["id"])
            if last_in:
                st.markdown(f'<div class="msg supplier">{last_in["body"]}</div>', unsafe_allow_html=True)
                if last_in["extraction"]:
                    st.json(json.loads(last_in["extraction"]), expanded=False)
            prev = offer_from_json(neg["last_supplier_offer"])
            n1, n2, n3, n4 = st.columns(4)
            price = n1.number_input("מחיר ליחידה (USD)", min_value=0.0, value=prev.unit_price if prev else 0.0,
                                    format="%.4f", key=f"p{neg['id']}")
            lead = n2.number_input("זמן אספקה (ימים)", min_value=0, value=prev.lead_time_days if prev else 0,
                                   key=f"l{neg['id']}")
            if n3.button("המשך עם ההצעה הזו", key=f"go{neg['id']}", disabled=price <= 0 or lead <= 0):
                engine.continue_with_offer(neg["id"], Offer(price, int(lead)))
                st.rerun()
            if n4.button("סגור משא ומתן", key=f"close{neg['id']}"):
                engine.close(neg["id"])
                st.rerun()

    st.subheader("כל המשאים והמתנים")
    for neg in store.negotiations():
        sup = engine.suppliers.get(neg["supplier_id"])
        with st.expander(f"{neg['tag']} · {neg['sku']} · {sup.name if sup else neg['supplier_id']} · "
                         f"{neg['status']} · סבב {neg['round']} {('· ' + neg['note']) if neg['note'] else ''}",
                         expanded=neg["status"] in ("active", "needs_attention")):
            for m in store.messages(neg["id"]):
                who = "buyer" if m["direction"] == "out" else "supplier"
                tag = " · נשלח אוטומטית" if m["auto"] else ""
                offer = offer_from_json(m["offer"])
                st.markdown(
                    f'<div class="msg {who}"><div class="meta">{m["created_at"]} · {who} · {m["action"] or ""}'
                    f'{" | " + str(offer) if offer else ""}{tag}</div>{m["body"]}</div>'.replace("\n", "<br>"),
                    unsafe_allow_html=True)
            if dry and neg["status"] in ("active", "needs_attention"):
                last_out = store.last_outbound(neg["id"])
                reply = st.text_area("תשובת הספק (מצב ניסיון)", key=f"reply{neg['id']}",
                                     placeholder="We can do $0.095 per unit with 30 days lead time.")
                if st.button("שלח כתשובת ספק", key=f"r{neg['id']}", disabled=not reply or not last_out):
                    engine.channel.reply(last_out["message_id"], neg["supplier_email"], f"Re: {last_out['subject']}", reply)
                    engine.tick()
                    st.rerun()

# --- tab 4: supplier management --------------------------------------------------
with tab_suppliers:
    st.caption("רשימת הספקים האמיתיים שהסוכן פונה אליהם במייל. הסימולציה משתמשת ברשימה נפרדת של ספקים מומצאים.")
    if "supplier_df" not in st.session_state:
        st.session_state["supplier_df"] = supplier_admin.load_frame()
    base_rules = load_rules()

    up = st.file_uploader("ייבוא ספקים מקובץ CSV או Excel", type=["csv", "xlsx"], key="supplier_upload")
    if up is not None and st.button("מזג לרשימה"):
        incoming = supplier_admin.read_upload(up.name, up.getvalue())
        merged, added, updated = supplier_admin.merge(st.session_state["supplier_df"], incoming)
        st.session_state["supplier_df"] = merged
        st.session_state.pop("supplier_editor", None)
        st.success(f"נוספו {added} ספקים, עודכנו {updated}. בדקו את הטבלה ולחצו 'שמירה'.")

    with st.expander("מצא ספקים באינטרנט לפריט", expanded="candidates" in st.session_state):
        st.caption("Claude מחפש באינטרנט מפיצים ויצרנים שמוכרים את המק\"ט. שום ספק לא נכנס לרשימה בלי שתסמנו אותו. "
                   "כל חיפוש עולה בערך כמה סנטים עד דולר. ספק שלא נמצא לו אישור AS9100 נשמר בלי הסימון, "
                   "והסוכן לא יפנה אליו עד שתאמתו ותסמנו.")
        f1, f2 = st.columns([3, 1])
        find_sku = f1.selectbox("פריט", [i.sku for i in items], key="find_sku",
                                format_func=lambda s: f"{s} | {next(i.description for i in items if i.sku == s)}")
        if f2.button("מצא ספקים", disabled=not llm_available()):
            item = next(i for i in items if i.sku == find_sku)
            with st.spinner("מחפש באינטרנט (עד דקה או שתיים)..."):
                try:
                    st.session_state["candidates"] = find_suppliers(
                        item, base_rules, list(st.session_state["supplier_df"]["email"]))
                except LLMError as e:
                    st.error(f"החיפוש נכשל: {e}")
        cands = st.session_state.get("candidates")
        if cands is not None:
            if not cands:
                st.info("לא נמצאו ספקים.")
            else:
                picked_df = st.data_editor(
                    pd.DataFrame(cands), key="cand_editor", hide_index=True, use_container_width=True,
                    column_order=["add", "name", "email", "country", "kind", "as9100", "status", "confidence",
                                  "source_url", "evidence"],
                    disabled=["name", "email", "country", "kind", "as9100", "status", "confidence", "source_url", "evidence"],
                    column_config={
                        "add": st.column_config.CheckboxColumn("להוסיף"),
                        "name": "שם", "email": "מייל", "country": "מדינה", "kind": "סוג", "status": "סטטוס",
                        "confidence": "ביטחון", "evidence": "ממצא",
                        "source_url": st.column_config.LinkColumn("מקור"),
                    })
                chosen = picked_df[picked_df["add"] & (picked_df["status"] == "אפשר להוסיף")]
                if st.button(f"הוסף {len(chosen)} ספקים לטבלה", disabled=chosen.empty):
                    merged, added, _ = supplier_admin.merge(
                        st.session_state["supplier_df"],
                        chosen.drop(columns=["add", "status", "confidence", "source_url", "evidence"]))
                    st.session_state["supplier_df"] = merged
                    st.session_state.pop("supplier_editor", None)
                    st.session_state.pop("candidates", None)
                    st.success(f"נוספו {added} ספקים לטבלה. בדקו אותם ולחצו 'שמירה'.")
                    st.rerun()

    # Usage per supplier, from the live negotiations database
    usage = {}
    live_store = Store()
    for n in live_store.negotiations():
        u = usage.setdefault(n["supplier_email"].lower(), {"count": 0, "last": ""})
        u["count"] += 1
        u["last"] = max(u["last"], n["updated_at"][:10])

    view = st.session_state["supplier_df"].copy()
    view["negotiations"] = view["email"].str.lower().map(lambda e: usage.get(e, {}).get("count", 0))
    view["last_contact"] = view["email"].str.lower().map(lambda e: usage.get(e, {}).get("last", ""))
    countries = sorted(set(base_rules["country_risk"]) | set(view["country"].dropna()) - {""})

    edited = st.data_editor(
        view,
        key="supplier_editor",
        num_rows="dynamic",
        hide_index=True,
        use_container_width=True,
        column_order=["supplier_id", "name", "email", "country", "kind", "categories", "manufacturers",
                      "quality", "as9100", "negotiations", "last_contact"],
        column_config={
            "supplier_id": st.column_config.TextColumn("מזהה", disabled=True, help="נקבע אוטומטית"),
            "name": st.column_config.TextColumn("שם", required=True),
            "email": st.column_config.TextColumn("מייל", required=True),
            "country": st.column_config.SelectboxColumn("מדינה", options=countries, required=True),
            "kind": st.column_config.SelectboxColumn("סוג", options=sorted(supplier_admin.KINDS), default="distributor"),
            "categories": st.column_config.TextColumn("קטגוריות", default="hardware;chemical",
                                                      help="hardware ו/או chemical, מופרדים ב-;"),
            "manufacturers": st.column_config.TextColumn("יצרנים", default="*",
                                                         help="* = כל היצרנים, או רשימה מופרדת ב-;"),
            "quality": st.column_config.NumberColumn("איכות", min_value=1.0, max_value=5.0, step=0.1, default=3.5),
            "as9100": st.column_config.CheckboxColumn("AS9100", default=True),
            "negotiations": st.column_config.NumberColumn("משאים ומתנים", disabled=True),
            "last_contact": st.column_config.TextColumn("פנייה אחרונה", disabled=True),
        },
    )

    candidate = supplier_admin.normalize(edited.drop(columns=["negotiations", "last_contact"]))
    errors, warnings = supplier_admin.validate(candidate, base_rules)
    for e in errors:
        st.error(e)
    for w in warnings:
        st.warning(w)

    c1, c2, _ = st.columns([1, 1, 4])
    if c1.button("שמירה", type="primary", disabled=bool(errors)):
        supplier_admin.save(candidate)
        st.session_state["supplier_df"] = candidate
        st.session_state.pop("supplier_editor", None)
        st.session_state.pop("live_real", None)  # the live engine reloads the list
        st.success(f"נשמרו {len(candidate)} ספקים.")
        st.rerun()
    c2.download_button("הורדה כ-CSV", candidate.to_csv(index=False).encode(), "suppliers_live.csv", "text/csv")

# --- tab 5: data -----------------------------------------------------------------
with tab_data:
    st.subheader("פריטים והקווים המנחים")
    st.dataframe(pd.DataFrame([vars(i) for i in items]), hide_index=True, use_container_width=True)
    st.subheader("ספקים")
    st.dataframe(pd.DataFrame([vars(s) for s in suppliers]), hide_index=True, use_container_width=True)
    st.subheader("חוקים")
    st.code(json.dumps(rules, ensure_ascii=False, indent=2), language="json")
    st.caption(f"קובץ החוקים: {DEFAULT_RULES}")
