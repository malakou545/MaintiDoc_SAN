"""Serveurs MCP locaux MaintiDoc : historique, tickets, approbation humaine.

Trois serveurs MCP (streamable-http) adossés à une base SQLite locale.
Lancement :  python -m maintidoc.mcp_runtime
"""
from __future__ import annotations

import sqlite3
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from mcp.server.fastmcp import FastMCP

from .config import get_settings

DB_LOCK = threading.Lock()


def _db() -> sqlite3.Connection:
    s = get_settings()
    s.mcp_data_abs.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(s.mcp_data_abs / "maintidoc_mcp.db", check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts TEXT NOT NULL, user TEXT, question TEXT, answer TEXT,
            citations TEXT, status TEXT
        );
        CREATE TABLE IF NOT EXISTS tickets (
            id TEXT PRIMARY KEY, ts TEXT NOT NULL, user TEXT, title TEXT,
            description TEXT, page_refs TEXT, status TEXT
        );
        CREATE TABLE IF NOT EXISTS approvals (
            id TEXT PRIMARY KEY, ts TEXT NOT NULL, user TEXT, action TEXT,
            details TEXT, status TEXT, decided_at TEXT
        );
        CREATE TABLE IF NOT EXISTS equipment (
            id TEXT PRIMARY KEY, name TEXT NOT NULL, type TEXT,
            location TEXT, status TEXT
        );
        CREATE TABLE IF NOT EXISTS interventions (
            id TEXT PRIMARY KEY, ts TEXT NOT NULL, equipment_id TEXT,
            user TEXT, description TEXT, page_refs TEXT, status TEXT
        );
    """)
    # Migrations douces
    for ddl in ("ALTER TABLE tickets ADD COLUMN idempotency_key TEXT",
                "ALTER TABLE approvals ADD COLUMN approver TEXT"):
        try:
            conn.execute(ddl)
        except sqlite3.OperationalError:
            pass
    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_tickets_idem "
        "ON tickets(idempotency_key) WHERE idempotency_key IS NOT NULL")
    _seed_san_demo(conn)
    return conn


SAN_EQUIPMENT = [
    ('SAN-VX5000-CTL-A', 'Controleur A', 'controleur', 'Baie VX-5000 slot 0', 'ok'),
    ('SAN-VX5000-CTL-B', 'Controleur B', 'controleur', 'Baie VX-5000 slot 1', 'ok'),
    ('SAN-VX5000-DSK-07', 'Disque slot 7', 'disque', 'Shelf disques slot 7', 'failed'),
    ('SAN-VX5000-PSU-1', 'Alimentation 1', 'alimentation', 'Baie VX-5000', 'ok'),
    ('SAN-VX5000-FAN-03', 'Ventilateur 3', 'ventilateur', 'Baie VX-5000', 'failed'),
]

SAN_INTERVENTIONS = [
    ('INT-0001', '2026-10-14T09:20:00+00:00', 'SAN-VX5000-CTL-A', 'tech1',
     'Bascule A->B suite code SAN-E410, controle materiel slot 0',
     '["manuel_exploitation_vx5000.pdf#p2"]', 'clos'),
    ('INT-0002', '2026-11-02T14:05:00+00:00', 'SAN-VX5000-DSK-07', 'tech2',
     'Hot-swap disque slot 7 + rebuild RAID5 (code SAN-E210)',
     '["guide_maintenance_vx5000.pdf#p1","depannage_vx5000.pdf#p1"]', 'clos'),
    ('INT-0003', '2026-12-10T08:45:00+00:00', 'SAN-VX5000-FAN-03', 'tech1',
     'Remplacement ventilateur 3 en cours (code SAN-E102)',
     '["manuel_exploitation_vx5000.pdf#p2"]', 'en_cours'),
    ('INT-0004', '2026-09-21T16:30:00+00:00', 'SAN-VX5000-PSU-1', 'tech2',
     'Verification cordon et disjoncteur alimentation 1',
     '["manuel_exploitation_vx5000.pdf#p1"]', 'clos'),
]


def _seed_san_demo(conn: sqlite3.Connection):
    """Peuple equipements/interventions de demo (idempotent, corpus VX-5000)."""
    if conn.execute('SELECT COUNT(*) FROM equipment').fetchone()[0]:
        return
    conn.executemany(
        "INSERT OR IGNORE INTO equipment(id,name,type,location,status) "
        "VALUES(?,?,?,?,?)", SAN_EQUIPMENT)
    conn.executemany(
        "INSERT OR IGNORE INTO interventions"
        "(id,ts,equipment_id,user,description,page_refs,status) "
        "VALUES(?,?,?,?,?,?,?)", SAN_INTERVENTIONS)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


# ---------------- Historique ----------------
history_server = FastMCP("maintidoc-history")


@history_server.tool()
def log_query(user: str, question: str, answer: str, citations: str, status: str) -> str:
    """Enregistre une question/réponse dans l'historique."""
    with DB_LOCK, _db() as conn:
        conn.execute(
            "INSERT INTO history(ts,user,question,answer,citations,status) VALUES(?,?,?,?,?,?)",
            (_now(), user, question, answer, citations, status))
    return "ok"


@history_server.tool()
def list_history(user: str = "", limit: int = 20) -> str:
    """Liste les entrées d'historique (récentes d'abord)."""
    with DB_LOCK, _db() as conn:
        if user:
            rows = conn.execute(
                "SELECT * FROM history WHERE user=? ORDER BY id DESC LIMIT ?",
                (user, limit)).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM history ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return "\n".join(
        f"[{r['ts']}] {r['user']} | Q: {r['question'][:120]} | status={r['status']}"
        for r in rows) or "aucun historique"


@history_server.tool()
def list_equipment() -> str:
    """Liste les équipements suivis (baie SAN, contrôleurs, disques...)."""
    with DB_LOCK, _db() as conn:
        rows = conn.execute(
            "SELECT * FROM equipment ORDER BY id").fetchall()
    return "\n".join(
        f"{r['id']} | {r['name']} | {r['type']} | {r['location']} | {r['status']}"
        for r in rows) or "aucun équipement"


@history_server.tool()
def get_equipment_history(equipment_id: str) -> str:
    """Historique des interventions d'un équipement (identifiant exact,
    ex. SAN-VX5000-DSK-07)."""
    with DB_LOCK, _db() as conn:
        eq = conn.execute(
            "SELECT * FROM equipment WHERE id=?", (equipment_id,)).fetchone()
        rows = conn.execute(
            "SELECT * FROM interventions WHERE equipment_id=? "
            "ORDER BY ts DESC", (equipment_id,)).fetchall()
    if not eq:
        return f"équipement introuvable : {equipment_id}"
    head = (f"{eq['id']} | {eq['name']} | {eq['type']} | "
            f"{eq['location']} | statut={eq['status']}")
    if not rows:
        return head + "\naucune intervention enregistrée"
    lines = [f"{r['id']} [{r['status']}] {r['ts']} par {r['user']} : "
             f"{r['description']} (refs: {r['page_refs']})" for r in rows]
    return head + "\n" + "\n".join(lines)


@history_server.tool()
def register_intervention(equipment_id: str, description: str,
                          page_refs: str = "[]", user: str = "tech",
                          status: str = "clos") -> str:
    """Enregistre une intervention sur un équipement (traçabilité)."""
    iid = f"INT-{uuid.uuid4().hex[:6].upper()}"
    with DB_LOCK, _db() as conn:
        conn.execute(
            "INSERT INTO interventions(id,ts,equipment_id,user,description,"
            "page_refs,status) VALUES(?,?,?,?,?,?,?)",
            (iid, _now(), equipment_id, user, description, page_refs, status))
    return f"intervention enregistrée : {iid}"


# ---------------- Tickets ----------------
tickets_server = FastMCP("maintidoc-tickets")


@tickets_server.tool()
def create_ticket(user: str, title: str, description: str,
                  page_refs: str = "[]", idempotency_key: str = "") -> str:
    """Crée un ticket de maintenance (statut 'open'). Si idempotency_key est
    fourni et déjà utilisé, retourne le ticket existant sans en créer un
    doublon."""
    if idempotency_key:
        with DB_LOCK, _db() as conn:
            row = conn.execute(
                "SELECT id FROM tickets WHERE idempotency_key=?",
                (idempotency_key,)).fetchone()
        if row:
            return f"ticket existant (idempotent) : {row['id']}"
    tid = f"TCK-{uuid.uuid4().hex[:8].upper()}"
    try:
        with DB_LOCK, _db() as conn:
            conn.execute(
                "INSERT INTO tickets(id,ts,user,title,description,page_refs,"
                "status,idempotency_key) VALUES(?,?,?,?,?,?,'open',?)",
                (tid, _now(), user, title, description, page_refs,
                 idempotency_key or None))
    except sqlite3.IntegrityError:
        with DB_LOCK, _db() as conn:
            row = conn.execute(
                "SELECT id FROM tickets WHERE idempotency_key=?",
                (idempotency_key,)).fetchone()
        return f"ticket existant (idempotent) : {row['id'] if row else '?'}"
    return f"ticket créé : {tid}"


@tickets_server.tool()
def get_open_tickets(equipment_id: str = "", user: str = "",
                     limit: int = 20) -> str:
    """Liste les tickets ouverts (status='open'), filtrables par équipement
    (via page_refs) et utilisateur."""
    with DB_LOCK, _db() as conn:
        rows = conn.execute(
            "SELECT * FROM tickets WHERE status='open' ORDER BY ts DESC "
            "LIMIT ?", (limit * 4,)).fetchall()
    out = []
    for r in rows:
        if user and r['user'] != user:
            continue
        if equipment_id and equipment_id not in (r['page_refs'] or ''):
            continue
        out.append(f"{r['id']} [{r['status']}] {r['title']} — {r['user']} — {r['ts']}")
        if len(out) >= limit:
            break
    return "\n".join(out) or "aucun ticket ouvert"


@tickets_server.tool()
def list_tickets(user: str = "", limit: int = 20) -> str:
    """Liste les tickets (récent d'abord)."""
    with DB_LOCK, _db() as conn:
        if user:
            rows = conn.execute(
                "SELECT * FROM tickets WHERE user=? ORDER BY ts DESC LIMIT ?",
                (user, limit)).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM tickets ORDER BY ts DESC LIMIT ?", (limit,)).fetchall()
    return "\n".join(
        f"{r['id']} [{r['status']}] {r['title']} — {r['ts']}" for r in rows) or "aucun ticket"


# ---------------- Approbation humaine ----------------
approval_server = FastMCP("maintidoc-approval")


@approval_server.tool()
def request_approval(user: str, action: str, details: str) -> str:
    """Soumet une action à accord humain. Retourne un identifiant d'approbation."""
    aid = f"APR-{uuid.uuid4().hex[:8].upper()}"
    with DB_LOCK, _db() as conn:
        conn.execute(
            "INSERT INTO approvals(id,ts,user,action,details,status) VALUES(?,?,?,?,?,'pending')",
            (aid, _now(), user, action, details))
    return f"approbation demandée : {aid} (statut pending)"


@approval_server.tool()
def get_approval(approval_id: str) -> str:
    """Consulte le statut d'une demande d'approbation."""
    with DB_LOCK, _db() as conn:
        row = conn.execute("SELECT * FROM approvals WHERE id=?", (approval_id,)).fetchone()
    if not row:
        return "approbation introuvable"
    return f"{row['id']} [{row['status']}] {row['action']} — {row['details']}"


@approval_server.tool()
def list_approvals(limit: int = 20) -> str:
    """Liste les demandes d'approbation (récentes d'abord)."""
    with DB_LOCK, _db() as conn:
        rows = conn.execute(
            "SELECT * FROM approvals ORDER BY ts DESC LIMIT ?", (limit,)).fetchall()
    return "\n".join(
        f"{r['id']} [{r['status']}] {r['action']} — {r['user']} — {r['ts']}"
        for r in rows) or "aucune approbation"


@approval_server.tool()
def resolve_approval(approval_id: str, approved: bool,
                     approver: str = "") -> str:
    """Accorde ou refuse une approbation. `approver` = identité authentifiée
    de l'approbateur (transmise par le backend, jamais par le client)."""
    status = "approved" if approved else "rejected"
    with DB_LOCK, _db() as conn:
        cur = conn.execute(
            "UPDATE approvals SET status=?, decided_at=?, approver=? "
            "WHERE id=? AND status='pending'",
            (status, _now(), approver, approval_id))
    return f"approbation {approval_id} → {status} par {approver}" if cur.rowcount \
        else "approbation introuvable ou déjà traitée"
