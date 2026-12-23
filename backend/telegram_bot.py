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


def handle(msg: dict):
    chat_id = msg["chat"]["id"]
    user_id = str(msg["from"]["id"])
    text = (msg.get("text") or "").strip()
    if not text:
        return

    # Pending approval en attente pour ce chat ?
    pend = _pending.get(chat_id)
    if pend and text.lower() in ("oui", "non", "yes", "no", "o", "n"):
        approved = text.lower() in ("oui", "yes", "o")
        _, res = api("/api/query/resume",
                     {"approved": approved,
                      "thread_id": pend["thread_id"],
                      "approval_id": pend.get("approval_id")})
        _pending.pop(chat_id, None)
        send(chat_id, fmt_answer(res))
        return

    _, res = api("/api/query", {"question": text})
    if res.get("status") == "pending_approval":
        appr = res.get("approval") or {}
        _pending[chat_id] = {
            "thread_id": res.get("thread_id") or appr.get("thread_id"),
            "approval_id": res.get("approval_id") or appr.get("id"),
        }
    send(chat_id, fmt_answer(res))


def main():
    if not BOT_TOKEN or not ALLOWED_USER:
        sys.exit("Définir TELEGRAM_BOT_TOKEN et TELEGRAM_ALLOWED_USER_ID")
    offset = 0
    print(f"Bot MaintiDoc démarré — autorisé : user {ALLOWED_USER} "
          f"→ {API_BASE}", flush=True)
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
