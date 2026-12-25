"""MaintiDoc — interface Streamlit (assistant documentaire SAN agentique).

Lancer : streamlit run streamlit_app.py  (depuis la racine du projet)
Nécessite l'API FastAPI : uvicorn maintidoc.api.main:app --port 8000
"""
import base64
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

import streamlit as st

API = os.environ.get("API_BASE", "http://127.0.0.1:8000")

st.set_page_config(page_title="MaintiDoc 🗄️", page_icon="🗄️",
                   layout="wide", initial_sidebar_state="expanded")

# ------------------------------------------------------------------ styles
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;600;800&display=swap');
html, body, [class*="css"] { font-family: 'Inter', system-ui, sans-serif; }
.stApp { background: linear-gradient(180deg, #0a0f1e 0%, #0f1729 100%); }
.block-container { padding-top: 1.2rem; max-width: 1180px; }

.hero {
    background: linear-gradient(120deg, #0b1530 0%, #12224d 45%, #1b2a6b 100%);
    border: 1px solid rgba(94,140,255,.25); border-radius: 20px;
    padding: 1.4rem 2rem; margin-bottom: 1.2rem; color: #e6ecf7;
    box-shadow: 0 14px 44px rgba(0,0,0,.4);
}
.hero h1 { color: #7dd3fc; margin: 0; font-size: 2rem; font-weight: 800; }
.hero h1 .logo { animation: fl 3s ease-in-out infinite; display:inline-block; }
@keyframes fl { 0%,100%{transform:translateY(0)} 50%{transform:translateY(-6px)} }
.hero p { margin: .35rem 0 0; opacity: .85; font-size: .95rem; }

.chip {
    display:inline-block; background: rgba(56,189,248,.12);
    border:1px solid rgba(56,189,248,.3); color:#7dd3fc;
    padding:.2rem .75rem; border-radius:999px; font-size:.75rem;
    margin:.15rem .2rem 0 0; font-weight:600; cursor:pointer;
}
.chip:hover { background: rgba(56,189,248,.25); }
.pill { display:inline-block; padding:.28rem .85rem; border-radius:999px;
        font-weight:700; font-size:.8rem; color:#fff; }
.p-answered { background: linear-gradient(90deg,#059669,#34d399); }
.p-pending { background: linear-gradient(90deg,#d97706,#fbbf24); }
.p-clarify { background: linear-gradient(90deg,#4f46e5,#818cf8); }
.p-refused, .p-error { background: linear-gradient(90deg,#dc2626,#f87171); }
.p-other { background:#475569; }

.card {
    background: rgba(21,30,55,.72); border:1px solid rgba(94,140,255,.18);
    border-radius:16px; padding:1.1rem 1.3rem; margin-bottom:1rem;
    backdrop-filter: blur(8px);
}
.src {
    font-family: ui-monospace, monospace; background: rgba(56,189,248,.1);
    border:1px solid rgba(56,189,248,.25); color:#7dd3fc;
    border-radius:6px; padding:.1rem .45rem; font-size:.78rem;
}
.muted { color:#8fa0c0; font-size:.8rem; }
table.md { width:100%; border-collapse:collapse; font-size:.8rem; }
table.md th { color:#7dd3fc; text-align:left; padding:.3rem .5rem;
              border-bottom:1px solid rgba(94,140,255,.25); }
table.md td { padding:.3rem .5rem; border-bottom:1px solid rgba(94,140,255,.1); }
.dot { display:inline-block; width:9px; height:9px; border-radius:50%;
       background:#34d399; box-shadow:0 0 8px #34d399; margin-right:.35rem;
       animation: pu 1.6s ease-in-out infinite; }
@keyframes pu { 0%,100%{opacity:1} 50%{opacity:.35} }
.eq-ok { color:#34d399; } .eq-ko { color:#f87171; }
</style>
""", unsafe_allow_html=True)

# ------------------------------------------------------------------ helpers
def api(method: str, path: str, body: dict | None = None,
        tok: str = "", params: dict | None = None) -> tuple[int, dict | list]:
    url = API + path
    if params:
        url += "?" + urllib.parse.urlencode(
            {k: v for k, v in params.items() if v not in (None, "")})
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        url, method=method, data=data,
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {tok}"})
    try:
        with urllib.request.urlopen(req, timeout=600) as r:
            raw = r.read()
            return r.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read())
        except Exception:
            return e.code, {"detail": str(e)}
    except Exception as e:
        return 0, {"detail": str(e)}


def api_get(path: str, tok: str, params: dict | None = None):
    return api("GET", path, tok=tok, params=params)


STATUS_META = {
    "answered": ("✅ Réponnu", "p-answered"),
    "pending_approval": ("⏳ En attente d'approbation", "p-pending"),
    "needs_clarification": ("❓ Précision demandée", "p-clarify"),
    "refused": ("🛡️ Refusé", "p-refused"),
    "error": ("⚠️ Erreur", "p-error"),
}

# Pages autorisées par rôle (le backend reste l'autorité — ceci est UX)
PAGES_BY_ROLE = {
    "viewer": ["💬 Question"],
    "tech": ["💬 Question", "📄 Indexer un PDF", "📋 Historique",
             "🎫 Tickets", "✅ Approbations", "🧬 Trajectoires"],
    "admin": ["💬 Question", "📄 Indexer un PDF", "📋 Historique",
              "🎫 Tickets", "✅ Approbations", "🧬 Trajectoires",
              "📊 Statistiques"],
}

# ------------------------------------------------------------------ header
st.markdown(
    '<div class="hero"><h1><span class="logo">🗄️</span> MaintiDoc</h1>'
    '<p>Assistant documentaire agentique SAN — réponses <b>sourcées</b>, '
    'actions <b>validées par un humain</b>, tout est tracé.</p>'
    '<div style="margin-top:.6rem">'
    '<span class="chip">🔎 Qdrant · 3 branches</span>'
    '<span class="chip">🔀 RRF + reranker</span>'
    '<span class="chip">🧠 LangGraph</span>'
    '<span class="chip">🛠️ MCP · HITL</span>'
    '<span class="chip">🧬 Trajectoires</span></div></div>',
    unsafe_allow_html=True)

# ------------------------------------------------------------------ session
token = st.session_state.get("token", os.environ.get("API_TOKEN", ""))
with st.sidebar:
    st.markdown("### 🔐 Session")
    token_in = st.text_input("Token API", type="password", value=token,
                             placeholder="Bearer token",
                             key="tok_input")
    if token_in != token:
        st.session_state["token"] = token_in
        st.session_state.pop("me", None)
        st.rerun()
    token = token_in

    role = "?"
    if token:
        me = st.session_state.get("me")
        if me is None:
            code, res = api_get("/api/me", token)
            if code == 200:
                me = res
                st.session_state["me"] = me
            elif code == 401:
                st.session_state["me"] = {"user": "?", "role": "?"}
                st.error("Token invalide")
            else:
                st.warning(f"API : HTTP {code}")
        if me and me.get("role") != "?":
            role = me["role"]
            st.success(f"Connecté : **{me.get('user','?')}** · "
                       f"`{role}`")
    else:
        st.info("Entre ton token pour commencer")
    st.caption("Rôles : `admin` / `tech` / `viewer` — le menu s'adapte "
               "au rôle (le backend vérifie quand même chaque appel).")
    st.divider()

    # Équipements SAN (visible par tous les rôles authentifiés)
    st.markdown("### 🏢 Équipements SAN")
    if token:
        code, eq = api_get("/api/equipment", token)
        if code == 200 and isinstance(eq, dict):
            items = eq.get("equipment") or []
            if isinstance(items, str):
                st.code(items[:800])
            else:
                for e in items[:8]:
                    stt = e.get("status", "")
                    icon = "🔴" if stt in ("failed", "hs") else "🟢"
                    st.markdown(f"{icon} `{e.get('id','?')}` — "
                                f"{e.get('name','')} · {e.get('location','')}")
        elif code == 401:
            st.caption("—")

    # Badge approbations en attente (tech/admin)
    if token and role in ("tech", "admin"):
        code, appr = api_get("/api/approvals", token, {"limit": 50})
        if code == 200:
            pending = [a for a in (appr.get("approvals") or [])
                       if isinstance(a, dict)
                       and a.get("status") == "pending"]
            if pending:
                st.warning(f"🛡️ **{len(pending)} approbation(s) en attente**")
                for a in pending[:3]:
                    st.caption(f"• `{a.get('id','?')}` — "
                               f"{(a.get('action') or '')[:50]}")

    # Alertes sécurité/qualité (tech/admin) — refus, injections, clarifications
    if token and role in ("tech", "admin"):
        code, tr = api_get("/api/traces", token, {"limit": 150})
        if code == 200:
            evs = tr.get("events") or []
            refused = [e for e in evs if e.get("event") == "refused"]
            clarify = [e for e in evs if e.get("event") == "answer"
                       and e.get("status") == "needs_clarification"]
            if refused:
                st.error(f"🛡️ **{len(refused)} refus** récent(s) "
                         f"(injection/policy)")
            if clarify:
                st.warning(f"❓ **{len(clarify)} clarification(s)** "
                           f"récente(s)")
    st.divider()
    st.markdown("### ℹ️ Corpus")
    st.caption("Baies VX-5000 fictives · codes SAN-E… · procédures · "
               "images CLIP · OCR Tesseract")

# ------------------------------------------------------------------ nav
pages = PAGES_BY_ROLE.get(role, PAGES_BY_ROLE["viewer"])
if not token:
    pages = ["💬 Question"]
page = st.sidebar.radio("Navigation", pages, key="nav")

# ================================================================ QUESTION
if page == "💬 Question":
    # --- historique de session ---
    chat = st.session_state.get("chat", [])
    if chat:
        st.markdown('<div class="card"><h3 style="margin:0 0 .6rem">🗨️ '
                    'Conversation de session</h3>', unsafe_allow_html=True)
        for i, m in enumerate(chat):
            st.markdown(f"**Vous** : {m['q']}")
            label, css = STATUS_META.get(m.get("status", ""), ("", "p-other"))
            st.markdown(
                f'<span class="pill {css}">{label}</span> '
                f'<span class="muted">{m.get("elapsed",0):.0f}s'
                + (f' · 🧬 <span class="src">{m.get("trace","")[:12]}</span>'
                   if m.get("trace") else "") + '</span>',
                unsafe_allow_html=True)
            st.markdown(m.get("answer", ""))
            if i < len(chat) - 1:
                st.divider()
        if st.button("🗑️ Effacer la conversation", key="clear_chat"):
            st.session_state["chat"] = []
            st.rerun()
        st.markdown('</div>', unsafe_allow_html=True)

    st.markdown('<div class="card">', unsafe_allow_html=True)
    # clé versionnée : permet de pré-remplir le champ depuis les exemples
    st.session_state.setdefault("q_version", 0)
    pending_q = st.session_state.pop("pending_question", None)
    question = st.text_area(
        "Votre question", height=110, label_visibility="collapsed",
        key=f"question_v{st.session_state.q_version}",
        value=pending_q if pending_q is not None else "",
        placeholder="Ex : que faire si le disque d'un slot est en "
                    "défaillance ?")

    st.markdown("**Exemples** — clique pour pré-remplir :")
    examples = [
        "combien de contrôleurs actifs possède la baie VX-5000 ?",
        "quelle est la cause du code SAN-E210 ?",
        "procédure de remplacement à chaud d'un disque",
        "que faire si la sonde 2 dépasse 40 °C ?",
    ]
    cols = st.columns(2)
    for i, ex in enumerate(examples):
        with cols[i % 2]:
            if st.button(f"💡 {ex[:52]}{'…' if len(ex)>52 else ''}",
                         key=f"ex{i}", use_container_width=True):
                st.session_state["pending_question"] = ex
                st.session_state["q_version"] += 1
                st.rerun()

    if st.button("🎬 Démo guidée — question à impact (ticket + approbation)",
                 key="demo", use_container_width=True):
        st.session_state["pending_question"] = (
            "Crée un ticket de maintenance : remplacement à chaud du "
            "disque en slot 3 de la baie VX-5000, code SAN-E210.")
        st.session_state["q_version"] += 1
        st.rerun()

    with st.expander("🔧 Options avancées"):
        vq = st.text_input(
            "Requête visuelle CLIP (optionnel — anglais conseillé)",
            key="vq", placeholder="ex : SAN storage controller rack diagram")
        doc_filter = st.text_input(
            "Filtrer par document (optionnel)", key="docf",
            placeholder="ex : manuel_exploitation_vx5000.pdf")
    st.markdown('</div>', unsafe_allow_html=True)

    col1, col2 = st.columns([3, 1])
    with col1:
        photo = st.file_uploader(
            "📷 Photo optionnelle (schéma, plaque, capture)",
            type=["png", "jpg", "jpeg", "webp"], label_visibility="collapsed")
    with col2:
        send = st.button("🚀 Envoyer", type="primary",
                         disabled=not token or not question.strip(),
                         use_container_width=True)

    if send:
        image_b64 = None
        if photo is not None:
            mime = photo.type or "image/png"
            image_b64 = (f"data:{mime};base64," +
                         base64.b64encode(photo.getvalue()).decode())
            st.image(photo, caption="🖼️ Image transmise au VLM", width=260)

        body = {"question": question, "image": image_b64}
        if vq:
            body["visual_query"] = vq
        if doc_filter:
            body["document"] = doc_filter

        t0 = time.time()
        with st.spinner("🔍 Retrieval 3 branches → rerank → génération VLM…"):
            code, res = api("POST", "/api/query", body, token)
        elapsed = time.time() - t0

        if code != 200:
            st.error(f"HTTP {code} — {res}")
            st.stop()

        status = res.get("status", "?")
        label, css = STATUS_META.get(status, (f"ℹ️ {status}", "p-other"))

        st.markdown('<div class="card">', unsafe_allow_html=True)
        st.markdown(
            f'<span class="pill {css}">{label}</span> '
            f'<span class="muted">{elapsed:.0f}s'
            + (f' · 🧬 trace <span class="src">{res.get("thread_id","")[:12]}</span>'
               if res.get("thread_id") else "") + '</span>',
            unsafe_allow_html=True)
        st.divider()

        ans = res.get("answer") or {}
        answer_text = ans.get("answer", "") if isinstance(ans, dict) else str(ans)
        st.markdown(answer_text)

        cites = (ans.get("citations_verified", ans.get("citations", []))
                 if isinstance(ans, dict) else [])
        if cites:
            st.markdown("**📚 Sources**")
            for c in cites:
                if isinstance(c, dict):
                    cit = c.get("citation", c)
                    mark = "✅" if c.get("verified") else "❌"
                    st.markdown(
                        f"- {mark} <span class='src'>{cit.get('id','?')}</span>"
                        f" · page {cit.get('page','?')}",
                        unsafe_allow_html=True)

        unc = ans.get("uncertainties") if isinstance(ans, dict) else None
        if unc:
            with st.expander("⚠️ Incertitudes"):
                for u in unc:
                    st.write(f"- {u}")

        pages = res.get("pages") or res.get("rrf") or []
        if pages:
            with st.expander(f"📄 Pages candidates (RRF) — {len(pages)}"):
                st.markdown(
                    '<table class="md"><tr><th>page</th><th>document</th>'
                    '<th>rrf</th><th>branches</th></tr>' +
                    "".join(
                        f"<tr><td>{p.get('page')}</td>"
                        f"<td>{p.get('document','')}</td>"
                        f"<td>{p.get('rrf', p.get('score', 0)):.4f}</td>"
                        f"<td>{', '.join(p.get('sources', []))}</td></tr>"
                        for p in pages[:10]) + "</table>",
                    unsafe_allow_html=True)

        if status == "pending_approval":
            st.warning("🛡️ **Action à impact** — soumise à validation "
                       f"humaine (`{res.get('approval_id','?')}`).")
            approved = st.radio("Décision de l'approbateur",
                                ["✅ Approuver", "❌ Rejeter"],
                                horizontal=True, key="appr")
            if st.button("✔️ Confirmer la décision", type="primary"):
                _, r2 = api("POST", "/api/query/resume",
                            {"approved": approved.startswith("✅"),
                             "thread_id": res.get("thread_id"),
                             "approval_id": res.get("approval_id")}, token)
                st.json(r2)
        st.markdown('</div>', unsafe_allow_html=True)

        # mémorise l'échange (visible dans « Conversation de session »
        # à la prochaine interaction — pas de rerun pour conserver
        # l'UI d'approbation inline sur pending_approval)
        st.session_state.setdefault("chat", []).append({
            "q": question, "status": status, "elapsed": elapsed,
            "answer": answer_text, "trace": res.get("thread_id", "")})

# ================================================================ INDEX PDF
elif page == "📄 Indexer un PDF":
    st.markdown('<div class="card">', unsafe_allow_html=True)
    st.markdown("**📥 Indexer un manuel PDF** — parse PyMuPDF → chunks → "
                "BGE-M3/CLIP → Qdrant. Réservé admin/tech.")
    pdf = st.file_uploader("Choisir un PDF", type=["pdf"])
    if st.button("⬆️ Indexer", disabled=not (pdf and token),
                 type="primary"):
        boundary = "----maintidoc"
        body = (f"--{boundary}\r\nContent-Disposition: form-data; "
                f"name=\"file\"; filename=\"{pdf.name}\"\r\n"
                f"Content-Type: application/pdf\r\n\r\n").encode() + \
               pdf.getvalue() + f"\r\n--{boundary}--\r\n".encode()
        req = urllib.request.Request(
            API + "/api/documents", data=body, method="POST",
            headers={"Authorization": f"Bearer {token}",
                     "Content-Type":
                         f"multipart/form-data; boundary={boundary}"})
        try:
            with urllib.request.urlopen(req, timeout=900) as r:
                st.success(f"✅ Indexé : `{r.read().decode()[:400]}`")
        except urllib.error.HTTPError as e:
            st.error(f"❌ HTTP {e.code} : {e.read()[:300].decode('utf-8','replace')}")
    st.markdown('</div>', unsafe_allow_html=True)

# ================================================================ LISTES MCP
def _viewer(title, icon, path, params=None, render=None):
    st.markdown(f'<div class="card"><h3 style="margin:0 0 .7rem">{icon} {title}</h3>',
                unsafe_allow_html=True)
    if st.button("🔄 Charger", key=f"load_{title}") and token:
        code, data = api_get(path, token, params or {})
        if code != 200:
            st.error(f"HTTP {code} — {data}")
        elif render:
            render(data)
        else:
            st.json(data)
    st.markdown('</div>', unsafe_allow_html=True)


def _render_history(d):
    rows = d.get("history") or []
    if isinstance(rows, str):
        st.code(rows)
        return
    st.markdown('<table class="md"><tr><th>ts</th><th>user</th><th>question</th>'
                '<th>status</th></tr>' +
                "".join(f"<tr><td>{r.get('ts','')}</td><td>{r.get('user','')}</td>"
                        f"<td>{(r.get('question') or '')[:90]}</td>"
                        f"<td>{r.get('status','')}</td></tr>"
                        for r in rows[:30]) + "</table>", unsafe_allow_html=True)


def _render_tickets(d):
    rows = d.get("tickets") or []
    if isinstance(rows, str):
        st.code(rows)
        return
    st.markdown('<table class="md"><tr><th>id</th><th>ts</th><th>user</th>'
                '<th>title</th><th>status</th></tr>' +
                "".join(f"<tr><td class='src'>{r.get('id','')}</td>"
                        f"<td>{r.get('ts','')}</td><td>{r.get('user','')}</td>"
                        f"<td>{(r.get('title') or '')[:80]}</td>"
                        f"<td>{r.get('status','')}</td></tr>"
                        for r in rows[:30]) + "</table>", unsafe_allow_html=True)


def _render_approvals(d):
    rows = d.get("approvals") or []
    if isinstance(rows, str):
        st.code(rows)
        return
    st.markdown('<table class="md"><tr><th>id</th><th>ts</th><th>user</th>'
                '<th>action</th><th>status</th><th>approver</th></tr>' +
                "".join(f"<tr><td class='src'>{r.get('id','')}</td>"
                        f"<td>{r.get('ts','')}</td><td>{r.get('user','')}</td>"
                        f"<td>{r.get('action','')}</td>"
                        f"<td>{r.get('status','')}</td>"
                        f"<td>{r.get('approver') or '—'}</td></tr>"
                        for r in rows[:30]) + "</table>", unsafe_allow_html=True)


def _render_traces(d):
    events = d.get("events") or []
    st.caption(f"{len(events)} événements (plus ancien → plus récent)")
    for e in events[-60:]:
        tid = (e.get("trace_id") or "")[:10]
        fields = {k: v for k, v in e.items()
                  if k not in ("ts", "trace_id", "event", "user")}
        extra = " · ".join(f"{k}={str(v)[:60]}" for k, v in fields.items())
        st.markdown(
            f"<span class='muted'>{e.get('ts','')[11:19]}</span> "
            f"<span class='src'>{tid}</span> "
            f"<b>{e.get('event','')}</b> "
            f"<span class='muted'>{e.get('user','')}</span> "
            f"<span class='muted'>{extra}</span>", unsafe_allow_html=True)


if page == "📋 Historique":
    _viewer("Historique des questions", "🕘", "/api/history",
            {"limit": 30}, _render_history)
elif page == "🎫 Tickets":
    st.markdown('<div class="card"><h3 style="margin:0 0 .7rem">🎫 '
                'Tickets de maintenance</h3>', unsafe_allow_html=True)
    tc1, tc2 = st.columns([1, 4])
    with tc1:
        if st.button("🔄 Charger / Actualiser", use_container_width=True):
            code, data = api_get("/api/tickets", token, {"limit": 100})
            if code == 200:
                st.session_state["tickets_cache"] = data.get("tickets") or []
            else:
                st.error(f"HTTP {code} — {data}")
                st.session_state.pop("tickets_cache", None)
    tickets = st.session_state.get("tickets_cache", [])
    if tickets:
        statuses = sorted({t.get("status", "?") for t in tickets
                           if isinstance(t, dict)})
        f1, f2, f3 = st.columns(3)
        st_status = f1.selectbox("Statut", ["(tous)"] + statuses)
        st_user = f2.text_input("Utilisateur")
        st_q = f3.text_input("Recherche (titre / équipement / id)")
        rows = tickets
        if st_status != "(tous)":
            rows = [t for t in rows if t.get("status") == st_status]
        if st_user:
            rows = [t for t in rows if st_user.lower()
                    in (t.get("user") or "").lower()]
        if st_q:
            q = st_q.lower()
            rows = [t for t in rows
                    if q in json.dumps(t, ensure_ascii=False).lower()]
        st.caption(f"{len(rows)} ticket(s) affiché(s) sur "
                   f"{len(tickets)} chargés")
        if rows:
            st.markdown('<table class="md"><tr><th>id</th><th>ts</th>'
                        '<th>user</th><th>title</th><th>status</th></tr>' +
                        "".join(
                            f"<tr><td class='src'>{r.get('id','')}</td>"
                            f"<td>{r.get('ts','')}</td>"
                            f"<td>{r.get('user','')}</td>"
                            f"<td>{(r.get('title') or '')[:80]}</td>"
                            f"<td>{r.get('status','')}</td></tr>"
                            for r in rows[:50]) + "</table>",
                        unsafe_allow_html=True)
        else:
            st.info("Aucun ticket ne correspond aux filtres.")
    else:
        st.info("Clique « Charger » pour récupérer les tickets (MCP).")
    st.markdown('</div>', unsafe_allow_html=True)
elif page == "✅ Approbations":
    _viewer("Demandes d'approbation", "✅", "/api/approvals",
            {"limit": 30}, _render_approvals)
elif page == "🧬 Trajectoires":
    st.markdown('<div class="card"><h3 style="margin:0 0 .5rem">🧬 '
                'Trajectoires de décision</h3>'
                '<p class="muted">Audit LLMography : chaque question = un '
                'trace_id reliant retrieval → génération → approbation → '
                'ticket. Admin/tech uniquement.</p></div>', unsafe_allow_html=True)

    tid_filter = st.text_input("Filtrer par trace_id (optionnel)", "")

    if st.button("🔄 Charger les trajectoires", type="primary"):
        code, tr = api_get("/api/traces", token,
                           {"limit": 500, "trace_id": tid_filter})
        if code == 200:
            st.session_state["traces_cache"] = tr.get("events") or []
        else:
            st.error(f"HTTP {code} — {tr}")

    events = st.session_state.get("traces_cache", [])
    if not events:
        st.info("Clique « Charger » pour récupérer les événements "
                "(traces.jsonl).")
    else:
        # --- regroupement par trace_id (plus récent d'abord) ---
        by_trace = {}
        for e in events:
            by_trace.setdefault(e.get("trace_id", "?"), []).append(e)
        traces = sorted(by_trace.items(),
                        key=lambda kv: kv[1][-1].get("ts", ""),
                        reverse=True)

        STAGES = [
            ("query_received", "❓", "Requête"),
            ("retrieval", "🔍", "Retrieval"),
            ("answer", "💬", "Réponse"),
            ("approval_requested", "🛡️", "Approbation"),
            ("approval_decision", "⚖️", "Décision"),
            ("ticket_created", "🎫", "Ticket"),
            ("trace_end", "🏁", "Fin"),
        ]
        SKIP = {"awaiting_approval", "approval_error", "ticket_denied",
                "ticket_error"}

        st.markdown(f'<div class="card"><b>{len(traces)} trajectoire(s)'
                    f'</b> — pipeline horizontal (✅ atteint · ⚪ non atteint'
                    f' · 🔴 refus/erreur)</div>', unsafe_allow_html=True)

        for tid, evs in traces[:8]:
            evmap = {}
            for e in evs:
                evmap.setdefault(e.get("event"), e)
            q = next((e.get("question") for e in evs
                      if e.get("event") == "query_received"), "")
            user = next((e.get("user") for e in evs
                         if e.get("event") == "query_received"), "?")
            refused = "refused" in evmap
            end = evmap.get("trace_end", {})
            final = end.get("status", "?")

            st.markdown('<div class="card">', unsafe_allow_html=True)
            st.markdown(
                f"**{tid[:12]}** · `{user}` · "
                f"{evs[0].get('ts','')[11:19]} → {evs[-1].get('ts','')[11:19]}")
            if q:
                st.caption(f"« {q[:120]} »")

            cells = st.columns(len(STAGES))
            for i, (name, icon, label) in enumerate(STAGES):
                e = evmap.get(name)
                with cells[i]:
                    if e is None:
                        st.markdown(f"<div class='muted' style='text-align:center'>"
                                    f"<div style='font-size:1.4rem'>⚪</div>"
                                    f"{label}</div>",
                                    unsafe_allow_html=True)
                    else:
                        detail = ""
                        if name == "retrieval":
                            br = e.get("branches") or {}
                            detail = (f"p{e.get('pages','?')} · "
                                      f"{len(br)} branches")
                        elif name == "answer":
                            detail = f"{e.get('status','?')} · " \
                                     f"cit={e.get('citations_verified','?')}"
                        elif name == "approval_decision":
                            detail = "approuvé" if e.get("approved") \
                                else "rejeté"
                        elif name == "ticket_created":
                            detail = str(e.get("ticket_id", ""))[:14]
                        elif name == "trace_end":
                            detail = str(e.get("status", ""))
                        st.markdown(
                            f"<div style='text-align:center;border-radius:10px;"
                            f"padding:.4rem;background:rgba(52,211,153,.08);"
                            f"border:1px solid rgba(52,211,153,.3)'>"
                            f"<div style='font-size:1.3rem'>{icon}</div>"
                            f"<b style='font-size:.75rem'>{label}</b><br>"
                            f"<span class='muted'>{detail}</span></div>",
                            unsafe_allow_html=True)

            # événements annexes (refus, erreurs, awaiting)
            annex = [e for e in evs if e.get("event") in SKIP]
            if annex:
                parts = []
                for e in annex:
                    extra = {k: v for k, v in e.items()
                             if k not in ("ts", "trace_id", "event", "user")}
                    parts.append(f"{e.get('event')}: " +
                                 ", ".join(f"{k}={str(v)[:40]}"
                                           for k, v in extra.items()))
                st.markdown("<span class='muted'>" + " · ".join(parts) +
                            "</span>", unsafe_allow_html=True)
            st.markdown(
                f"<span class='muted'>statut final : <b>{final}</b></span>",
                unsafe_allow_html=True)
            st.markdown('</div>', unsafe_allow_html=True)

        with st.expander("📜 Journal brut des événements"):
            _render_traces({"events": events})

# ================================================================ STATS
elif page == "📊 Statistiques":
    st.markdown('<div class="card">', unsafe_allow_html=True)
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**🗄️ Collections Qdrant**")
        code, stats = api_get("/api/stats", token)
        st.json(stats if code == 200 else {"erreur": f"HTTP {code}"})
    with c2:
        st.markdown("**📈 Métriques runtime** (admin)")
        code, met = api_get("/api/metrics", token)
        st.json(met if code == 200 else {"erreur": f"HTTP {code} — {met}"})
    st.markdown('</div>', unsafe_allow_html=True)

    # --- comparateur reranker (résultats eval figés dans backend/eval) ---
    st.markdown('<div class="card"><h3 style="margin:0 0 .5rem">⚖️ '
                'Comparateur reranker — évaluation retrieval</h3>'
                '<p class="muted">46 questions annotées · dataset '
                'SAN-VX5000 · résultats figés dans '
                '<code>backend/eval/results_*.json</code></p></div>',
                unsafe_allow_html=True)

    EVAL_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "backend", "eval")
    CONFIGS = [
        ("results_none_all.json", "Sans reranker", "#64748b"),
        ("results_mmarco_all.json", "mmarco de base", "#38bdf8"),
        ("results_local_all.json", "mmarco fine-tuné ✅", "#34d399"),
        ("results_v2-m3_all.json", "bge-reranker-v2-m3 (lent)", "#a78bfa"),
    ]
    eval_data = {}
    for fname, label, color in CONFIGS:
        try:
            with open(os.path.join(EVAL_DIR, fname), encoding="utf-8") as f:
                eval_data[label] = (json.load(f), color)
        except Exception:
            pass

    if len(eval_data) >= 2:
        import pandas as pd
        rows = []
        for label, (d, color) in eval_data.items():
            rows.append({"config": label,
                         "Recall@5": d.get("recall@5", 0),
                         "nDCG@5": d.get("ndcg@5", 0),
                         "MRR@10": d.get("mrr@10", 0),
                         "Latence (s)": d.get("latency_mean_s", 0)})
        df = pd.DataFrame(rows)
        st.dataframe(df.style.format(
            {"Recall@5": "{:.3f}", "nDCG@5": "{:.3f}",
             "MRR@10": "{:.3f}", "Latence (s)": "{:.1f}"}),
            use_container_width=True, hide_index=True)

        m1, m2 = st.columns(2)
        with m1:
            st.markdown("**Qualité (Recall@5 · nDCG@5 · MRR@10)**")
            st.bar_chart(df.set_index("config")[["Recall@5", "nDCG@5",
                                                 "MRR@10"]])
        with m2:
            st.markdown("**Latence moyenne par question**")
            st.bar_chart(df.set_index("config")[["Latence (s)"]])

        # comparaison question par question : sans rerank vs fine-tuné
        base = eval_data.get("Sans reranker", (None,))[0]
        ft = eval_data.get("mmarco fine-tuné ✅", (None,))[0]
        if base and ft:
            bq = {q["id"]: q for q in base.get("per_query", [])}
            fq = {q["id"]: q for q in ft.get("per_query", [])}
            diffs = []
            for qid in sorted(set(bq) & set(fq)):
                rb = bq[qid].get("recall5", 0)
                rf = fq[qid].get("recall5", 0)
                if rb != rf:
                    diffs.append({"question": qid, "sans rerank": rb,
                                  "fine-tuné": rf,
                                  "delta": round(rf - rb, 2)})
            if diffs:
                with st.expander(f"🔍 Questions où le fine-tuning change "
                                 f"le Recall@5 ({len(diffs)})"):
                    st.dataframe(pd.DataFrame(diffs),
                                 use_container_width=True, hide_index=True)
        st.caption("Source : backend/eval/RAPPORT — Recall@5 0,849 → "
                   "0,907 (ft) ; nDCG +0,06 ; latence ÷1,6 vs mmarco base. "
                   "v2-m3 plus précis mais 82 s/question → non retenu sur CPU.")
    else:
        st.warning("Fichiers de résultats eval introuvables dans "
                   "`backend/eval/`.")

# ------------------------------------------------------------------ footer
st.markdown(
    '<div class="muted" style="text-align:center;margin-top:1.5rem">'
    '<span class="dot"></span>MaintiDoc · RAG agentique SAN · '
    'corpus fictif VX-5000 · réponses sourcées, actions validées par un '
    'humain</div>', unsafe_allow_html=True)
