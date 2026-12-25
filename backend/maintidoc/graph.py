"""Orchestration LangGraph : retrieve → evidence → grade → generate →
(approval humaine → ticket) → historique, le tout via les outils MCP."""
from __future__ import annotations

import hashlib
import json
import re
import uuid
from typing import TypedDict

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, StateGraph
from langgraph.types import Command, interrupt

from . import generation, retrieval, security
from .config import get_settings
from .mcp_runtime import call_tool


class AgentState(TypedDict, total=False):
    question: str
    visual_query: str
    user: str
    role: str
    document: str
    user_image_b64: str
    retrieval: dict
    evidence: list
    images: list
    image_hits: list
    answer: dict
    wants_action: bool
    approval_id: str
    approved: bool
    thread_id: str
    trace_id: str
    attempts: int
    search_query: str
    ticket_id: str
    status: str
    error: str


RETRY_MAX = 2  # nombre maximal de recherches (1 initiale + 1 retry)


def _merge(a, b):
    return (a or '') + (b or '')


def _tr(state: AgentState, event: str, **fields) -> None:
    """Émet un événement de trajectoire si un trace_id est présent."""
    tid = state.get('trace_id')
    if tid:
        security.trace(tid, event, user=state.get('user', '-'), **fields)


def node_retrieve(state: AgentState) -> dict:
    attempts = state.get('attempts', 0) + 1
    # Retry : fenêtre élargie et requête éventuellement reformulée
    top_pages = get_settings().top_pages + (attempts - 1) * get_settings().top_pages
    q = state.get('search_query') or state['question']
    result = retrieval.retrieve(
        q,
        visual_query=state.get('visual_query'),
        document=state.get('document') or None,
        top_pages=top_pages,
        role=state.get('role', 'admin'),
    )
    image_hits = result['branches'].get('dense_image', [])
    _tr(state, 'retrieval', attempt=attempts,
        pages=len(result.get('pages', [])),
        branches={k: len(v) for k, v in result.get('branches', {}).items()})
    return {'retrieval': result, 'image_hits': image_hits, 'attempts': attempts}


def node_evidence(state: AgentState) -> dict:
    r = state['retrieval']
    evidence, images = generation.build_context(
        r['pages'], r['page_texts'], state.get('image_hits', []))
    return {'evidence': evidence, 'images': images}


def node_grade(state: AgentState) -> dict:
    if not state.get('evidence'):
        return {'status': 'needs_clarification',
                'answer': {'status': 'needs_clarification',
                           'answer': 'Aucune preuve pertinente récupérée. Reformulez la question ou indexez un document.',
                           'citations': [], 'uncertainties': ['Index vide ou hors sujet.']}}
    return {}


def node_reformulate(state: AgentState) -> dict:
    """Reformule la requête après une réponse needs_clarification : élargit
    avec la question visuelle et des termes du domaine SAN."""
    q = state['question']
    vq = state.get('visual_query') or ''
    extra = ' SAN stockage disque contrôleur RAID Fibre Channel LUN maintenance'
    search_query = ' '.join(part for part in (q, vq, extra) if part).strip()
    return {'search_query': search_query}


def node_generate(state: AgentState) -> dict:
    parsed = generation.generate(state['question'], state['evidence'],
                                 state['images'],
                                 user_image_b64=state.get('user_image_b64'))
    wants_action = bool(re.search(r'ticket|intervention|remplacement|remplacer|créer|ouvrir',
                                  state['question'], re.I))
    citations = parsed.get('citations_verified', [])
    _tr(state, 'answer', status=parsed.get('status', 'answered'),
        wants_action=wants_action,
        citations_verified=sum(1 for c in citations if c.get('verified')),
        uncertainties=len(parsed.get('uncertainties') or []))
    return {'answer': parsed, 'wants_action': wants_action,
            'status': parsed.get('status', 'answered')}


def node_clarify(state: AgentState) -> dict:
    """Boucle épuisée sans réponse : le LLM pose une question de clarification."""
    q = generation.clarify_question(state['question'])
    return {'status': 'needs_clarification',
            'answer': {'status': 'needs_clarification', 'answer': q,
                       'citations': [],
                       'uncertainties': ['Réponse impossible sans précision ; '
                                         'aucune information inventée.']}}


def _after_grade(state: AgentState) -> str:
    """Preuves insuffisantes → nouvelle recherche si tentatives restantes."""
    if state.get('evidence'):
        return 'generate'
    return 'retrieve' if state.get('attempts', 0) < RETRY_MAX else 'clarify'


def _after_generate(state: AgentState) -> str:
    """Réponse non soutenue → reformulation + recherche, sinon suite."""
    ans = state.get('answer') or {}
    if ans.get('status') == 'needs_clarification':
        return ('reformulate' if state.get('attempts', 0) < RETRY_MAX
                else 'clarify')
    if state.get('wants_action'):
        return 'approval_request'
    return 'history'


def node_approval_request(state: AgentState) -> dict:
    """Soumet l'action à accord humain (MCP) et prépare l'interruption."""
    try:
        out = call_tool('approval', 'request_approval', {
            'user': state.get('user', 'anonymous'),
            'action': 'escalate_medical_inquiry',
            'details': json.dumps({
                'question': state['question'],
                'answer': state['answer'].get('answer', '')[:500],
                'pages': [f"{p.get('document', '')}#p{p['page']}"
                          for p in state['retrieval'].get('pages', [])],
            }, ensure_ascii=False)})
        m = re.search(r'APR-[0-9A-F]+', out)
        aid = m.group(0) if m else out
        _tr(state, 'approval_requested', approval_id=aid)
        return {'approval_id': aid}
    except Exception as ex:
        _tr(state, 'approval_error', error=str(ex)[:200])
        return {'approval_id': f'error: {ex}', 'approved': False}


def node_approval_decision(state: AgentState) -> dict:
    """Interrompt le graphe jusqu'à la décision humaine, puis la consigne
    dans le serveur MCP d'approbation (traçabilité)."""
    aid = state.get('approval_id', '')
    decision = interrupt({
        'approval_id': aid,
        'question': state.get('question', ''),
        'answer': (state.get('answer') or {}).get('answer', '')[:500],
        'pages': [f"{p.get('document', '')}#p{p['page']}"
                  for p in (state.get('retrieval') or {}).get('pages', [])],
    })
    approved = (bool(decision.get('approved')) if isinstance(decision, dict)
                else bool(decision))
    approver = (decision.get('approver') if isinstance(decision, dict)
                else None) or state.get('user', 'anonymous')
    if not str(aid).startswith('error'):
        try:
            call_tool('approval', 'resolve_approval',
                      {'approval_id': aid, 'approved': approved,
                       'approver': approver})
        except Exception:
            pass
    _tr(state, 'approval_decision', approval_id=aid,
        approved=approved, approver=approver)
    return {'approved': approved}


def node_ticket(state: AgentState) -> dict:
    """Garde RBAC : le rôle viewer ne peut jamais créer de ticket, même si
    le graphe a été approuvé (défense en profondeur)."""
    if state.get('role') == 'viewer':
        security.audit('ticket_denied_role', user=state.get('user', '-'),
                       detail=state.get('question', '')[:120])
        _tr(state, 'ticket_denied', reason='role viewer')
        return {'ticket_id': 'error: role viewer ne peut pas créer de ticket',
                'status': 'denied'}
    try:
        refs = json.dumps([f"{p.get('document', '')}#p{p['page']}"
                           for p in state['retrieval'].get('pages', [])])
        idem = hashlib.sha256(
            f"{state.get('user', 'anonymous')}|{state['question']}".encode()
        ).hexdigest()[:24]
        out = call_tool('tickets', 'create_ticket', {
            'user': state.get('user', 'anonymous'),
            'title': f"Demande de renseignement MaintiDoc : {state['question'][:80]}",
            'description': state['answer'].get('answer', '')[:1000],
            'page_refs': refs,
            'idempotency_key': idem})
        m = re.search(r'TCK-[0-9A-F]+', out)
        tid = m.group(0) if m else out
        _tr(state, 'ticket_created', ticket_id=tid)
        return {'ticket_id': tid}
    except Exception as ex:
        _tr(state, 'ticket_error', error=str(ex)[:200])
        return {'ticket_id': f'error: {ex}'}


def node_history(state: AgentState) -> dict:
    try:
        call_tool('history', 'log_query', {
            'user': state.get('user', 'anonymous'),
            'question': state['question'],
            'answer': state.get('answer', {}).get('answer', ''),
            'citations': json.dumps(state.get('answer', {}).get('citations', []),
                                    ensure_ascii=False),
            'status': state.get('status', 'answered')})
    except Exception:
        pass  # L'historique ne doit jamais bloquer la réponse
    return {}


def build_graph():
    g = StateGraph(AgentState)
    g.add_node('retrieve', node_retrieve)
    g.add_node('evidence', node_evidence)
    g.add_node('grade', node_grade)
    g.add_node('reformulate', node_reformulate)
    g.add_node('generate', node_generate)
    g.add_node('approval_request', node_approval_request)
    g.add_node('approval_decision', node_approval_decision)
    g.add_node('ticket', node_ticket)
    g.add_node('clarify', node_clarify)
    g.add_node('history', node_history)

    g.set_entry_point('retrieve')
    g.add_edge('retrieve', 'evidence')
    g.add_edge('evidence', 'grade')
    g.add_conditional_edges('grade', _after_grade)
    g.add_edge('reformulate', 'retrieve')
    g.add_conditional_edges('generate', _after_generate)
    g.add_edge('approval_request', 'approval_decision')
    g.add_conditional_edges('approval_decision',
                            lambda s: 'ticket' if s.get('approved') else 'history')
    g.add_edge('ticket', 'history')
    g.add_edge('clarify', 'history')
    g.add_edge('history', END)
    return g.compile(checkpointer=_checkpointer())


def _checkpointer():
    """Checkpointer persistant (SQLite) pour survivre aux redémarrages ;
    repli MemorySaver si la création échoue."""
    try:
        import sqlite3
        from langgraph.checkpoint.sqlite import SqliteSaver
        db = get_settings().mcp_data_abs / 'checkpoints.sqlite'
        db.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(db), check_same_thread=False)
        return SqliteSaver(conn)
    except Exception:
        return MemorySaver()


_graph = None
_threads: dict[str, str] = {}  # approval_id -> thread_id (interrupts en attente)


def _serialize(final: dict) -> dict:
    r = final.get('retrieval', {})
    return {
        'status': final.get('status', final.get('answer', {}).get('status', 'answered')),
        'answer': final.get('answer', {}),
        'pages': r.get('rrf', []),
        'retrieved_pages': r.get('pages', []),
        'branches': r.get('branches', {}),
        'evidence': [{'id': e['id'], 'page': e['page'], 'type': e['type']}
                     for e in final.get('evidence', [])],
        'approval_id': final.get('approval_id'),
        'approved': final.get('approved'),
        'attempts': final.get('attempts', 0),
        'ticket_id': final.get('ticket_id'),
        'images_count': len(final.get('images', [])),
    }


def run(question: str, visual_query: str | None = None,
        user: str = 'anonymous', role: str = 'admin',
        document: str | None = None,
        image_b64: str | None = None) -> dict:
    """Exécecute le graphe. Si une action à impact est détectée, le graphe
    s'interrompt : retourne status='pending_approval' + thread_id à reprendre
    via resume(). Refuse les questions avec injection évidente."""
    global _graph
    thread_id = uuid.uuid4().hex
    security.trace(thread_id, 'query_received', user=user, role=role,
                   question=question[:200],
                   visual=bool(visual_query and visual_query != question),
                   image=bool(image_b64), document=document or None)
    # Garde-fou injection sur la question avant tout traitement
    hits = security.detect_injection(question)
    if hits:
        security.audit('injection_blocked', user=user,
                       detail=f'{len(hits)} motif(s): {question[:120]}')
        security.trace(thread_id, 'refused', user=user,
                       reason='injection', patterns=len(hits))
        return {'status': 'refused',
                'answer': {'status': 'refused',
                           'answer': 'Demande refusée : elle contient des instructions suspectes.',
                           'citations': [], 'uncertainties': ['Injection détectée.']},
                'pages': [], 'retrieved_pages': [], 'branches': {},
                'evidence': [], 'approval_id': None, 'ticket_id': None,
                'attempts': 0}
    if _graph is None:
        _graph = build_graph()
    cfg = {'configurable': {'thread_id': thread_id}}
    final = _graph.invoke({
        'question': question,
        'visual_query': visual_query or question,
        'user': user,
        'role': role,
        'document': document or '',
        'user_image_b64': image_b64 or '',
        'trace_id': thread_id,
    }, cfg)
    interrupts = final.get('__interrupt__') or []
    if interrupts:
        payload = interrupts[0].value if hasattr(interrupts[0], 'value') else interrupts[0]
        aid = payload.get('approval_id', '') if isinstance(payload, dict) else ''
        if aid:
            _threads[aid] = thread_id
        security.trace(thread_id, 'awaiting_approval', user=user,
                       approval_id=aid)
        return {'status': 'pending_approval', 'thread_id': thread_id,
                'approval_id': aid, 'interrupt': payload,
                'answer': final.get('answer', {})}
    out = _serialize(final)
    security.trace(thread_id, 'trace_end', user=user,
                   status=out.get('status'),
                   ticket_id=out.get('ticket_id'),
                   approval_id=out.get('approval_id'))
    return out


def resume(approved: bool, thread_id: str | None = None,
           approval_id: str | None = None,
           approver: str = 'anonymous') -> dict:
    """Reprend un graphe interrompu. Le ticket n'est créé que si approved=True.
    `approver` doit être l'identité authentifiée (jamais un champ client)."""
    global _graph
    if _graph is None:
        _graph = build_graph()
    tid = thread_id or _threads.get(approval_id or '')
    if not tid:
        raise KeyError(f'aucune approbation en attente pour {approval_id or thread_id}')
    final = _graph.invoke(
        Command(resume={'approved': bool(approved), 'approver': approver}),
        {'configurable': {'thread_id': tid}})
    out = _serialize(final)
    security.trace(tid, 'trace_end', user=approver,
                   status=out.get('status'),
                   ticket_id=out.get('ticket_id'),
                   approval_id=out.get('approval_id'),
                   approved=out.get('approved'))
    for aid, mapped in list(_threads.items()):
        if mapped == tid:
            del _threads[aid]
    return out
