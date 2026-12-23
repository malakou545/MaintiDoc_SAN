"""Client Streamlit MaintiDoc — interface de la même API que le web/Telegram.

Lancer : streamlit run streamlit_app.py  (depuis la racine du projet)
"""
import base64
import json
import os
import urllib.request

import streamlit as st

API = os.environ.get("API_BASE", "http://127.0.0.1:8000")

st.set_page_config(page_title="MaintiDoc", page_icon="🗄️", layout="wide")
st.title("MaintiDoc · Assistant documentaire SAN")
st.caption("Réponses sourcées sur le corpus VX-5000 — validation humaine pour toute action.")

with st.sidebar:
    st.header("Session")
    token = st.text_input("Token API", type="password",
                          value=os.environ.get("API_TOKEN", ""))
    role_hint = st.caption("admin / tech / viewer selon AUTH_USERS")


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


question = st.text_area("Question", placeholder="Ex : que faire si le disque d'un slot est en défaillance ?")
photo = st.file_uploader("Photo (optionnel — schéma, plaque signalétique, capture d'écran)",
                         type=["png", "jpg", "jpeg", "webp"])

if st.button("Envoyer", disabled=not token):
    image_b64 = None
    if photo is not None:
        raw = photo.getvalue()
        mime = photo.type or "image/png"
        image_b64 = f"data:{mime};base64," + base64.b64encode(raw).decode()
        st.image(photo, caption="Image envoyée au VLM", width=300)
    with st.spinner("Recherche + génération en cours (1-3 min sur CPU)…"):
        st_code, res = api_post("/api/query",
                                {"question": question, "image": image_b64}, token)
    if st_code != 200:
        st.error(f"HTTP {st_code} : {res}")
        st.stop()

    status = res.get("status", "?")
    st.subheader(f"Statut : {status}")
    ans = res.get("answer") or {}
    st.write(ans.get("answer", "") if isinstance(ans, dict) else ans)

    cites = ans.get("citations_verified", ans.get("citations", [])) if isinstance(ans, dict) else []
    if cites:
        st.markdown("**Sources**")
        for c in cites:
            if isinstance(c, dict):
                cit = c.get("citation", c)
                st.write(f"- `{cit.get('id', '?')}` page {cit.get('page', '?')} "
                         f"({'✓ vérifiée' if c.get('verified') else '✗ non vérifiée'})")

    if status == "pending_approval":
        st.warning("Action soumise à validation humaine.")
        approved = st.radio("Décision", ["Approuver", "Rejeter"], horizontal=True)
        if st.button("Confirmer la décision"):
            _, r2 = api_post("/api/query/resume",
                             {"approved": approved == "Approuver",
                              "thread_id": res.get("thread_id"),
                              "approval_id": res.get("approval_id")}, token)
            st.json(r2)

with st.expander("Santé API"):
    try:
        st.json(urllib.request.urlopen(API + "/api/health", timeout=5).read())
    except Exception as ex:
        st.error(f"API injoignable : {ex}")
