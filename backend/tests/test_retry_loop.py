"""Tests de la boucle de recherche bornée (RETRY_MAX = 2 tentatives max)."""
import pytest

from maintidoc import graph

GOOD_RETRIEVAL = {
    'pages': [{'page': 1, 'document': 'doc.pdf', 'rrf': 1.0,
               'sources': ['dense_texte']}],
    'page_texts': {('doc.pdf', 1): 'Contenu SAN pertinent.'},
    'branches': {}, 'rrf': [],
}
EMPTY_RETRIEVAL = {'pages': [], 'page_texts': {}, 'branches': {}, 'rrf': []}


@pytest.fixture
def counters(monkeypatch):
    state = {'retrieve': 0, 'generate': 0}

    def make_retrieve(seq):
        def fake(*a, **k):
            state['retrieve'] += 1
            return seq[min(state['retrieve'] - 1, len(seq) - 1)]
        return fake

    monkeypatch.setattr(graph.generation, 'build_context',
                        lambda pages, texts, images: ([{'id': 'E1', 'page': 1,
                                                        'type': 'page',
                                                        'content': 'x'}]
                                                      if pages else [], []))
    monkeypatch.setattr(graph.generation, 'clarify_question',
                        lambda q: 'Question de clarification de test ?')
    return state, make_retrieve


def _gen_answered(q, e, i, **kw):
    return {'status': 'answered', 'answer': 'OK', 'citations': []}


def test_no_evidence_retries_once_then_clarifies(counters, monkeypatch):
    state, make = counters
    monkeypatch.setattr(graph.retrieval, 'retrieve', make([EMPTY_RETRIEVAL]))
    monkeypatch.setattr(graph.generation, 'generate', _gen_answered)
    res = graph.run('question hors sujet', user='t')
    assert res['status'] == 'needs_clarification'
    assert state['retrieve'] == graph.RETRY_MAX == 2


def test_retry_recovers_when_second_search_finds_evidence(counters, monkeypatch):
    state, make = counters
    monkeypatch.setattr(graph.retrieval, 'retrieve',
                        make([EMPTY_RETRIEVAL, GOOD_RETRIEVAL]))
    monkeypatch.setattr(graph.generation, 'generate', _gen_answered)
    res = graph.run('question difficile', user='t')
    assert state['retrieve'] == 2
    assert res['status'] == 'answered'


def test_needs_clarification_answer_triggers_reformulation(counters, monkeypatch):
    state, make = counters
    queries = []

    def fake_retrieve(q, **k):
        state['retrieve'] += 1
        queries.append(q)
        return GOOD_RETRIEVAL

    answers = iter([
        {'status': 'needs_clarification', 'answer': '?', 'citations': []},
        {'status': 'answered', 'answer': 'OK', 'citations': []},
    ])
    monkeypatch.setattr(graph.retrieval, 'retrieve', fake_retrieve)
    monkeypatch.setattr(graph.generation, 'generate',
                        lambda q, e, i, **kw: next(answers))
    res = graph.run('question ambiguë', user='t')
    assert state['retrieve'] == 2
    assert 'question ambiguë' in queries[0]
    assert 'SAN' in queries[1]  # requête reformulée avec termes du domaine
    assert res['status'] == 'answered'


def test_retry_is_bounded(counters, monkeypatch):
    """Réponses toujours needs_clarification → exactement 2 recherches max."""
    state, make = counters
    monkeypatch.setattr(graph.retrieval, 'retrieve', make([GOOD_RETRIEVAL]))
    monkeypatch.setattr(graph.generation, 'generate', lambda q, e, i, **kw: {
        'status': 'needs_clarification', 'answer': '?', 'citations': []})
    res = graph.run('question sans réponse', user='t')
    assert state['retrieve'] == 2
    assert res['status'] == 'needs_clarification'
