"""Client Streamlit MaintiDoc — interface de la même API que le web/Telegram.

Lancer : streamlit run streamlit_app.py  (depuis la racine du projet)
"""
import base64
import json
import os
import urllib.request

import streamlit as st

API = os.environ.get("API_BASE", "http://127.0.0.1:8000")

st.set_page_config(page_title="MaintiDoc 🗄️", page_icon="🗄️", layout="wide")

st.markdown("""
<style>
    .block-container { padding-top: 2rem; max-width: 1100px; }
    .hero {
        background: linear-gradient(135deg, #0f2027 0%, #203a43 50%, #2c5364 100%);
        border-radius: 16px; padding: 1.6rem 2rem; margin-bottom: 1.5rem;
        color: #eaf6ff;
    }
    .hero h1 { color: #7fd4ff; margin: 0; font-size: 2rem; }
    .hero p { margin: .4rem 0 0; opacity: .85; }
    .card {
        background: #ffffff; border: 1px solid #e3e8ee; border-radius: 14px;
        padding: 1.2rem 1.4rem; margin-bottom: 1rem;
        box-shadow: 0 2px 10px rgba(15, 32, 39, .06);
    }
    .badge {
        display: inline-block; padding: .25rem .8rem; border-radius: 999px;
        font-weight: 700; font-size: .85rem; color: #fff;
    }
    .b-answered { background: #1f9d6b; }
    .b-pending { background: #e8960f; }
    .b-refused, .b-error { background: #d64545; }
    .b-clarify, .b-other { background: #5b6ee1; }
    .src { font-family: monospace; background: #f0f4f8; border-radius: 6px;
           padding: .1rem .45rem; }
</style>
""", unsafe_allow_html=True)

st.markdown(
    '<div class="hero"><h1>🗄️ MaintiDoc</h1>'
    '<p>Assistant documentaire agentique pour la maintenance SAN — '
    'réponses <b>sourcées</b>, actions <b>validées par un humain</b>.</p></div>',
    unsafe_allow_html=True)

with st.sidebar:
    st.markdown("### 🔐 Session")
    token = st.text_input("Token API", type="password",
                          value=os.environ.get("API_TOKEN", "demo-tech-token"),
                          placeholder="Bearer token")
    st.caption("Rôle selon `AUTH_USERS` : admin / tech / viewer")
    st.divider()
    st.markdown("### ℹ️ Corpus")
    st.caption("Baies VX-5000 · codes SAN-E… · procédures · images CLIP")


def api_post(path: str, body: dict, tok: str) -> tuple[int, dict]:
    req = urllib.request.Request(
        API + path, method="POST", data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {tok}"})
    try:
        with urllib.request.urlopen(req, timeout=600) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, {"detail": e.read()[:400].decode("utf-8", "replace")}


STATUS_META = {
    "answered": ("✅ Répondu", "b-answered"),
    "pending_approval": ("⏳ En attente d'approbation", "b-pending"),
    "needs_clarification": ("❓ Précision demandée", "b-clarify"),
    "refused": ("🚫 Refusé", "b-refused"),
    "error": ("⚠️ Erreur", "b-error"),
}

st.markdown('<div class="card">', unsafe_allow_html=True)
question = st.text_area(
    "💬 Votre question",
    placeholder="Ex : que faire si le disque d'un slot est en défaillance ?",
    height=100)
photo = st.file_uploader(
    "📷 Photo (optionnel — schéma, plaque signalétique, capture d'écran)",
    type=["png", "jpg", "jpeg", "webp"])
send = st.button("🚀 Envoyer", type="primary", disabled=not token,
                 use_container_width=True)
st.markdown('</div>', unsafe_allow_html=True)

if send:
    image_b64 = None
    if photo is not None:
        raw = photo.getvalue()
        mime = photo.type or "image/png"
        image_b64 = f"data:{mime};base64," + base64.b64encode(raw).decode()
        st.image(photo, caption="🖼️ Image transmise au VLM", width=280)

    with st.spinner("🔍 Recherche dans le corpus + génération par le VLM…"):
        st_code, res = api_post("/api/query",
                                {"question": question, "image": image_b64}, token)
    if st_code != 200:
        st.error(f"HTTP {st_code} : {res}")
        st.stop()

    status = res.get("status", "?")
    label, css = STATUS_META.get(status, (f"ℹ️ {status}", "b-other"))

    st.markdown('<div class="card">', unsafe_allow_html=True)
    st.markdown(f'<span class="badge {css}">{label}</span>',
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
                    f"- {mark} <span class='src'>{cit.get('id', '?')}</span> "
                    f"page {cit.get('page', '?')}",
                    unsafe_allow_html=True)

    unc = ans.get("uncertainties") if isinstance(ans, dict) else None
    if unc:
        with st.expander("⚠️ Incertitudes"):
            for u in unc:
                st.write(f"- {u}")

    if status == "pending_approval":
        st.warning("🛡️ **Action à impact** — soumise à validation humaine "
                   f"(`{res.get('approval_id', '?')}`).")
        approved = st.radio("Décision de l'approbateur",
                            ["✅ Approuver", "❌ Rejeter"], horizontal=True)
        if st.button("Confirmer la décision", type="primary"):
            _, r2 = api_post("/api/query/resume",
                             {"approved": approved.startswith("✅"),
                              "thread_id": res.get("thread_id"),
                              "approval_id": res.get("approval_id")}, token)
            st.json(r2)
    st.markdown('</div>', unsafe_allow_html=True)

with st.expander("🩺 Santé API"):
    try:
        st.json(json.loads(
            urllib.request.urlopen(API + "/api/health", timeout=5).read()))
    except Exception as ex:
        st.error(f"API injoignable : {ex}")
