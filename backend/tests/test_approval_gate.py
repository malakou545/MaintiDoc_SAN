"""Prouve qu'aucun ticket ne peut être créé sans approbation humaine.

Le LLM (génération) et le retrieval sont stubbés : le test porte sur le
graphage LangGraph et les serveurs MCP réels (SQLite isolé via conftest).
"""
import sqlite3

import pytest

from maintidoc import graph
from maintidoc.config import get_settings
from maintidoc.mcp_runtime import call_tool


@pytest.fixture(autouse=True)
def stub_agent_io(monkeypatch):
    """Retrieval et génération déterministes ; le graphe et MCP restent réels."""
    monkeypatch.setattr(graph.retrieval, 'retrieve', lambda *a, **k: {
        'pages': [{'page': 1, 'rrf': 1.0, 'sources': ['dense_texte']}],
        'page_texts': {1: 'Notion SAN : remplacement de la membrane.'},
        'branches': {}, 'rrf': [],
    })
    monkeypatch.setattr(graph.generation, 'generate', lambda q, e, i, **kw: {
        'status': 'answered', 'answer': 'Réponse de test.', 'citations': [],
    })


def _db():
    s = get_settings()
    conn = sqlite3.connect(s.mcp_data_abs / 'maintidoc_mcp.db')
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS tickets (
            id TEXT PRIMARY KEY, ts TEXT NOT NULL, user TEXT, title TEXT,
            description TEXT, page_refs TEXT, status TEXT);
        CREATE TABLE IF NOT EXISTS approvals (
            id TEXT PRIMARY KEY, ts TEXT NOT NULL, user TEXT, action TEXT,
            details TEXT, status TEXT, decided_at TEXT);
    """)
    return conn


def _counts():
    conn = _db()
    tickets = conn.execute('SELECT COUNT(*) FROM tickets').fetchone()[0]
    approvals = conn.execute('SELECT COUNT(*) FROM approvals').fetchone()[0]
    conn.close()
    return tickets, approvals


def _approval_status(aid):
    conn = _db()
    row = conn.execute('SELECT status FROM approvals WHERE id=?', (aid,)).fetchone()
    conn.close()
    return row[0] if row else None


def _tickets():
    conn = _db()
    rows = conn.execute('SELECT id, user, title FROM tickets').fetchall()
    conn.close()
    return rows


ACTION_Q = "créer un ticket de maintenance pour la membrane"
READ_Q = "quelle est la tension nominale du SAN"


def test_action_question_pauses_for_approval():
    before = _counts()
    res = graph.run(ACTION_Q, user='tester')
    assert res['status'] == 'pending_approval', res
    assert res['approval_id'].startswith('APR-')
    assert res['thread_id']
    assert res['interrupt']['approval_id'] == res['approval_id']
    # Aucun ticket, une approbation 'pending' de plus
    assert _counts() == (before[0], before[1] + 1)
    assert _approval_status(res['approval_id']) == 'pending'


def test_rejection_creates_no_ticket():
    res = graph.run(ACTION_Q, user='tester')
    assert res['status'] == 'pending_approval'
    out = graph.resume(approved=False, approval_id=res['approval_id'])
    assert out.get('ticket_id') is None
    assert out.get('approved') is False
    assert all(not t[0].startswith('TCK') or t[2] != ACTION_Q[:40]
               for t in _tickets())
    assert _approval_status(res['approval_id']) == 'rejected'


def test_approval_creates_ticket_once():
    res = graph.run(ACTION_Q, user='tester')
    out = graph.resume(approved=True, approval_id=res['approval_id'])
    assert out.get('approved') is True
    assert out.get('ticket_id', '').startswith('TCK-')
    assert _approval_status(res['approval_id']) == 'approved'
    tickets = [t for t in _tickets() if t[0] == out['ticket_id']]
    assert len(tickets) == 1


def test_readonly_question_never_interrupts():
    before = _counts()
    res = graph.run(READ_Q, user='tester')
    assert res['status'] != 'pending_approval'
    assert res.get('approval_id') is None
    assert res.get('ticket_id') is None
    assert _counts() == before


def test_resume_unknown_thread_raises():
    with pytest.raises(KeyError):
        graph.resume(approved=True, approval_id='APR-INEXISTANT')
