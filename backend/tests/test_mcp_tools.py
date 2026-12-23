"""Tests des outils MCP métier : équipements, historique, tickets ouverts,
idempotence de create_ticket."""
import sqlite3

import pytest

from maintidoc import graph
from maintidoc.config import get_settings
from maintidoc.mcp_runtime import call_tool


@pytest.fixture
def stub_agent_io(monkeypatch):
    monkeypatch.setattr(graph.retrieval, 'retrieve', lambda *a, **k: {
        'pages': [{'page': 1, 'rrf': 1.0, 'sources': ['dense_texte']}],
        'page_texts': {1: 'Notion SAN.'},
        'branches': {}, 'rrf': [],
    })
    monkeypatch.setattr(graph.generation, 'generate', lambda q, e, i, **kw: {
        'status': 'answered', 'answer': 'Réponse.', 'citations': [],
    })


def _conn():
    return sqlite3.connect(get_settings().mcp_data_abs / 'maintidoc_mcp.db')


def _ticket_count():
    conn = _conn()
    n = conn.execute('SELECT COUNT(*) FROM tickets').fetchone()[0]
    conn.close()
    return n


def test_list_equipment_seeded():
    out = call_tool('history', 'list_equipment', {})
    assert 'SAN-VX5000-CTL-A' in out
    assert 'SAN-VX5000-DSK-07' in out
    assert 'SAN-VX5000-FAN-03' in out


def test_get_equipment_history():
    out = call_tool('history', 'get_equipment_history',
                    {'equipment_id': 'SAN-VX5000-DSK-07'})
    assert 'Disque slot 7' in out
    assert 'INT-0002' in out and 'rebuild' in out


def test_get_equipment_history_unknown():
    out = call_tool('history', 'get_equipment_history',
                    {'equipment_id': 'SAN-INEXISTANT'})
    assert 'introuvable' in out


def test_register_intervention():
    out = call_tool('history', 'register_intervention', {
        'equipment_id': 'SAN-VX5000-PSU-1',
        'description': 'Test intervention pytest',
        'page_refs': '["manuel_exploitation_vx5000.pdf#p1"]'})
    assert 'INT-' in out
    hist = call_tool('history', 'get_equipment_history',
                     {'equipment_id': 'SAN-VX5000-PSU-1'})
    assert 'Test intervention pytest' in hist


def test_get_open_tickets_only_open():
    call_tool('tickets', 'create_ticket', {
        'user': 'u1', 'title': 'Ticket ouvert test', 'description': 'd'})
    out = call_tool('tickets', 'get_open_tickets', {'user': 'u1'})
    assert 'Ticket ouvert test' in out
    out_other = call_tool('tickets', 'get_open_tickets', {'user': 'personne'})
    assert 'Ticket ouvert test' not in out_other


def test_create_ticket_idempotent():
    before = _ticket_count()
    args = {'user': 'u2', 'title': 'Idempotent', 'description': 'd',
            'idempotency_key': 'CLE-TEST-123'}
    r1 = call_tool('tickets', 'create_ticket', args)
    r2 = call_tool('tickets', 'create_ticket', args)
    assert 'idempotent' in r2
    assert r1.split(' : ')[-1] == r2.split(' : ')[-1]
    assert _ticket_count() == before + 1


def test_graph_ticket_idempotent_across_runs(stub_agent_io):
    """Deux questions identiques approuvées → un seul ticket (clé dédupliquée)."""
    q = 'créer un ticket pour ventilateur 3'
    before = _ticket_count()
    tids = []
    for _ in range(2):
        res = graph.run(q, user='idem-user')
        assert res['status'] == 'pending_approval'
        out = graph.resume(approved=True, approval_id=res['approval_id'])
        tids.append(out['ticket_id'])
    assert tids[0] == tids[1]
    assert _ticket_count() == before + 1
