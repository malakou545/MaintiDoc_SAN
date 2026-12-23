"""Bot Telegram MaintiDoc — version texte simple (démo).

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


def send(chat_id: int, text: str):
    # Telegram : 4096 caractères max par message
    for i in range(0, len(text), 4000):
        tg("sendMessage", chat_id=chat_id, text=text[i:i + 4000])


def send_typing(chat_id: int) -> int | None:
    """Accusé de réception immédiat ; retourne message_id pour édition."""
    try:
        r = tg("sendMessage", chat_id=chat_id,
               text="⏳ Recherche en cours… (peut prendre 1-3 min)")
        return (r.get("result") or {}).get("message_id")
    except Exception:
        return None


def edit(chat_id: int, message_id: int | None, text: str):
    """Remplace le message d'attente par la réponse ; sinon envoie."""
    if message_id:
        try:
            tg("editMessageText", chat_id=chat_id,
               message_id=message_id, text=text[:4000])
            if len(text) <= 4000:
                return
        except Exception:
            pass
    send(chat_id, text)


def fmt_answer(res: dict) -> str:
    status = res.get("status", "?")
    ans = res.get("answer") or {}
    text = ans.get("answer", "") if isinstance(ans, dict) else str(ans)
    cites = ans.get("citations_verified", ans.get("citations", []))
    refs = ", ".join(f"{c.get('document', '?')} p.{c.get('page', '?')}"
                     for c in cites if isinstance(c, dict)) or "aucune"
    out = f"[{status}]\n{text}\n\nSources : {refs}"
    if status == "pending_approval":
        appr = res.get("approval") or {}
        out += (f"\n\nAction soumise à validation. approval_id="
                f"{res.get('approval_id') or appr.get('id')} — "
                "répondez 'oui' pour approuver ou 'non' pour rejeter.")
    return out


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
    user_id = str(msg["from"]["id"])
    text = (msg.get("text") or msg.get("caption") or "").strip()
    has_photo = bool(msg.get("photo"))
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
                send(msg["chat"]["id"], f"Erreur : {type(ex).__name__}: {ex}")


if __name__ == "__main__":
    main()
