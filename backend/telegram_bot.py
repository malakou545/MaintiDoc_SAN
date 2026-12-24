"""Bot Telegram MaintiDoc — interface soignée (HTML + emojis).

Appelle l'API FastAPI locale. Restreint à un seul identifiant Telegram.
Zéro dépendance externe : urllib + Bot API getUpdates (long polling).

Configuration (.env ou variables d'environnement) :
  TELEGRAM_BOT_TOKEN        token BotFather
  TELEGRAM_ALLOWED_USER_ID  ton identifiant Telegram (user id numérique)
  API_BASE                  défaut http://127.0.0.1:8000
  API_TOKEN                 token Bearer pour l'API (rôle tech pour la démo)

Usage : python telegram_bot.py
Pending approvals : si la réponse est pending_approval, le bot affiche
l'approval_id et attend "oui"/"non" en message suivant pour /api/query/resume.
"""
from __future__ import annotations

import html
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parent / ".env")
except ImportError:
    pass

API_BASE = os.environ.get("API_BASE", "http://127.0.0.1:8000")
API_TOKEN = os.environ.get("API_TOKEN", "demo-tech-token")
BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
ALLOWED_USER = os.environ.get("TELEGRAM_ALLOWED_USER_ID", "")
API = f"https://api.telegram.org/bot{BOT_TOKEN}"

_pending: dict[int, dict] = {}  # chat_id -> {thread_id, approval_id}


def tg(method: str, **params):
    data = urllib.parse.urlencode(params).encode()
    req = urllib.request.Request(f"{API}/{method}", data=data)
    with urllib.request.urlopen(req, timeout=70) as r:
        return json.loads(r.read())


def api(path: str, body: dict) -> tuple[int, dict]:
    req = urllib.request.Request(
        API_BASE + path, method="POST",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {API_TOKEN}"})
    try:
        with urllib.request.urlopen(req, timeout=600) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, {"detail": e.read()[:300].decode("utf-8", "replace")}


def send(chat_id: int, text: str, parse_html: bool = True):
    # Telegram : 4096 caractères max par message
    for i in range(0, len(text), 4000):
        params = {"chat_id": chat_id, "text": text[i:i + 4000]}
        if parse_html:
            params["parse_mode"] = "HTML"
            params["disable_web_page_preview"] = "true"
        tg("sendMessage", **params)


def send_typing(chat_id: int) -> int | None:
    """Accusé de réception immédiat ; retourne message_id pour édition."""
    try:
        r = tg("sendMessage", chat_id=chat_id,
               text="⏳ <b>Recherche en cours…</b>\n<i>peut prendre 1-3 min</i>",
               parse_mode="HTML")
        return (r.get("result") or {}).get("message_id")
    except Exception:
        return None


def edit(chat_id: int, message_id: int | None, text: str):
    """Remplace le message d'attente par la réponse ; sinon envoie."""
    if message_id:
        try:
            tg("editMessageText", chat_id=chat_id, message_id=message_id,
               text=text[:4000], parse_mode="HTML",
               disable_web_page_preview=True)
            if len(text) <= 4000:
                return
        except Exception:
            pass
    send(chat_id, text)


STATUS_META = {
    "answered": ("✅ Répondu", "#1f9d6b"),
    "pending_approval": ("⏳ Validation requise", "#e8960f"),
    "needs_clarification": ("❓ Précision demandée", "#5b6ee1"),
    "refused": ("🚫 Refusé", "#d64545"),
    "error": ("⚠️ Erreur", "#d64545"),
}

WELCOME = (
    "🗄️ <b>MaintiDoc</b> — assistant documentaire SAN\n\n"
    "Pose-moi une question sur les baies <b>VX-5000</b>, les codes "
    "<b>SAN-E…</b>, les procédures… Je réponds avec des <b>sources</b> "
    "vérifiables.\n\n"
    "📷 Tu peux aussi envoyer une <b>photo</b> (schéma, plaque, écran).\n"
    "🛡️ Toute action à impact demande <b>ta validation</b> "
    "(<code>oui</code>/<code>non</code>).\n\n"
    "<i>Corpus : documentation SAN fictive de démonstration.</i>")


def _esc(s) -> str:
    return html.escape(str(s), quote=False)


def fmt_answer(res: dict) -> str:
    status = res.get("status", "?")
    label, color = STATUS_META.get(status, (f"ℹ️ {status}", "#888888"))
    ans = res.get("answer") or {}
    text = ans.get("answer", "") if isinstance(ans, dict) else str(ans)
    cites = ans.get("citations_verified", ans.get("citations", []))

    lines = [
        f"<b>{label}</b>",
        "",
        _esc(text),
    ]

    if cites:
        refs = []
        for c in cites:
            if isinstance(c, dict):
                cit = c.get("citation", c)
                refs.append(f"• <code>{_esc(cit.get('id', '?'))}</code> "
                            f"p.{_esc(cit.get('page', '?'))}")
        if refs:
            lines += ["", "📚 <b>Sources</b>", *refs]

    unc = ans.get("uncertainties") if isinstance(ans, dict) else None
    if unc:
        lines += ["", "⚠️ " + "<br>⚠️ ".join(_esc(u) for u in unc)]

    if status == "pending_approval":
        aid = res.get("approval_id") or (res.get("approval") or {}).get("id")
        lines += [
            "",
            "🛡️ <b>Action à impact</b> — en attente de ta décision "
            f"(<code>{_esc(aid or '?')}</code>)",
            "Réponds <b>oui</b> pour approuver ou <b>non</b> pour rejeter.",
        ]
    return "\n".join(lines)


def fetch_photo_b64(msg: dict) -> str | None:
    """Télécharge la plus grande taille d'une photo Telegram -> base64."""
    import base64
    photos = msg.get("photo") or []
    if not photos:
        return None
    file_id = photos[-1]["file_id"]  # la plus grande résolution
    try:
        info = tg("getFile", file_id=file_id)
        fpath = (info.get("result") or {}).get("file_path")
        if not fpath:
            return None
        url = f"https://api.telegram.org/file/bot{BOT_TOKEN}/{fpath}"
        with urllib.request.urlopen(url, timeout=60) as r:
            return base64.b64encode(r.read()).decode()
    except Exception as ex:
        print(f"photo download error: {ex}", flush=True)
        return None


def handle(msg: dict):
    chat_id = msg["chat"]["id"]
    text = (msg.get("text") or msg.get("caption") or "").strip()
    has_photo = bool(msg.get("photo"))

    if text in ("/start", "/help", "start", "aide"):
        send(chat_id, WELCOME)
        return
    if not text and not has_photo:
        return
    image_b64 = fetch_photo_b64(msg) if has_photo else None
    if has_photo and not text:
        text = "Decris ce document et reponds a la question."

    # Pending approval en attente pour ce chat ?
    pend = _pending.get(chat_id)
    if pend and text.lower() in ("oui", "non", "yes", "no", "o", "n"):
        approved = text.lower() in ("oui", "yes", "o")
        ack = send_typing(chat_id)
        _, res = api("/api/query/resume",
                     {"approved": approved,
                      "thread_id": pend["thread_id"],
                      "approval_id": pend.get("approval_id")})
        _pending.pop(chat_id, None)
        edit(chat_id, ack, fmt_answer(res))
        return

    ack = send_typing(chat_id)
    _, res = api("/api/query", {"question": text, "image": image_b64})
    if res.get("status") == "pending_approval":
        appr = res.get("approval") or {}
        _pending[chat_id] = {
            "thread_id": res.get("thread_id") or appr.get("thread_id"),
            "approval_id": res.get("approval_id") or appr.get("id"),
        }
    edit(chat_id, ack, fmt_answer(res))


def main():
    if not BOT_TOKEN or not ALLOWED_USER:
        sys.exit("Définir TELEGRAM_BOT_TOKEN et TELEGRAM_ALLOWED_USER_ID")
    offset = 0
    print(f"Bot MaintiDoc demarre - autorise : user {ALLOWED_USER} "
          f"-> {API_BASE}", flush=True)
    while True:
        try:
            updates = tg("getUpdates", offset=offset, timeout=50)
        except Exception as ex:
            print(f"getUpdates erreur : {ex} — retry 5s", flush=True)
            time.sleep(5)
            continue
        for u in updates.get("result", []):
            offset = u["update_id"] + 1
            msg = u.get("message") or u.get("edited_message")
            if not msg:
                continue
            if str(msg["from"]["id"]) != ALLOWED_USER:
                continue  # silencieux pour les autres utilisateurs
            try:
                handle(msg)
            except Exception as ex:
                send(msg["chat"]["id"],
                     f"⚠️ Erreur : {_esc(type(ex).__name__)}")


if __name__ == "__main__":
    main()
