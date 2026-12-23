"""Retrieval 3 branches : dense texte (BGE-M3/Qdrant), dense image (CLIP/Qdrant),
lexical TF-IDF. Fusion RRF au niveau page, puis reranker cross-encoder.
"""
from __future__ import annotations

from functools import lru_cache

from qdrant_client.http.models import FieldCondition, Filter, MatchValue

from .config import get_settings
from .images import search_images
from .langchain_layer import qdrant_client, text_vector_store


def branch_text(query: str, top_k: int = 10, document: str | None = None) -> list[dict]:
    """Branche 1 : recherche dense sur les chunks texte/tableaux (BGE-M3)."""
    store = text_vector_store()
    kwargs = {'k': top_k}
    if document:
        kwargs['filter'] = {"document": document}
    hits = store.similarity_search_with_score(query, **kwargs)
    return [{
        'id': (d.metadata or {}).get('evidence_id', ''),
        'page': int((d.metadata or {}).get('page', 0)),
        'rank': r, 'score': float(s), 'type': (d.metadata or {}).get('type', 'texte'),
        'document': (d.metadata or {}).get('document', ''),
        'revision': (d.metadata or {}).get('revision', ''),
        'text': d.page_content,
    } for r, (d, s) in enumerate(hits, 1)]


def branch_image(query: str, top_k: int = 6) -> list[dict]:
    """Branche 2 : recherche visuelle CLIP."""
    return search_images(query, top_k=top_k)


def branch_lexical(query: str, top_k: int = 10, document: str | None = None) -> list[dict]:
    """Branche 3 : recherche lexicale TF-IDF sur les chunks stockés dans Qdrant."""
    try:
        from sklearn.feature_extraction.text import TfidfVectorizer
        from sklearn.metrics.pairwise import cosine_similarity
        s = get_settings()
        client = qdrant_client()
        must = []
        if document:
            must.append(FieldCondition(key='metadata.document',
                                       match=MatchValue(value=document)))
        flt = Filter(must=must) if must else None
        points, _ = client.scroll(
            collection_name=s.qdrant_text_collection,
            scroll_filter=flt, limit=2000,
            with_payload=True, with_vectors=False,
        )
        docs = []
        for p in points:
            payload = p.payload or {}
            meta = dict(payload.get('metadata') or {})
            meta.setdefault('page', payload.get('page', 0))
            meta.setdefault('document', payload.get('document', ''))
            text = payload.get('page_content') or payload.get('text') or ''
            if text:
                docs.append((text, meta))
        if not docs:
            return []
        vec = TfidfVectorizer(stop_words='english', ngram_range=(1, 2), max_features=20000)
        X = vec.fit_transform([d[0] for d in docs])
        qv = vec.transform([query])
        scores = cosine_similarity(qv, X).ravel()
        order = scores.argsort()[::-1][:top_k]
        return [{
            'id': docs[i][1].get('evidence_id', ''), 'page': int(docs[i][1].get('page', 0)),
            'rank': r, 'score': float(scores[i]),
            'type': docs[i][1].get('type', 'texte'),
            'document': docs[i][1].get('document', ''),
            'revision': docs[i][1].get('revision', ''),
            'text': docs[i][0],
        } for r, i in enumerate(order, 1) if scores[i] > 0]
    except Exception:
        return []


def fuse_rrf(branches: dict[str, list[dict]], k: int = 60) -> list[dict]:
    """Fusion RRF au niveau (document, page) — évite de mélanger les pages
    de même numéro issues de documents différents."""
    totals, contributors = {}, {}
    for source, hits in branches.items():
        keys_seen = set()
        for h in hits:
            key = (h.get('document', ''), h['page'])
            if key in keys_seen:
                continue
            keys_seen.add(key)
            totals[key] = totals.get(key, 0) + 1.0 / (k + h['rank'])
            contributors.setdefault(key, []).append(source)
    return [{'document': d, 'page': p, 'rrf': s,
             'sources': sorted(set(contributors[(d, p)]))}
            for (d, p), s in sorted(totals.items(), key=lambda x: -x[1])]


@lru_cache
def reranker():
    from sentence_transformers import CrossEncoder
    return CrossEncoder(get_settings().reranker_model, device='cpu')


def rerank_pages(query: str, pages: list[dict], texts_by_key: dict,
                 top_k: int) -> list[dict]:
    """Rerank des pages candidates avec un cross-encoder. texts_by_key est
    indexé par (document, page)."""
    if not pages:
        return []
    model = reranker()
    pairs = [(query, texts_by_key.get((p.get('document', ''), p['page']),
                                     texts_by_key.get(p['page'], ''))[:2000])
             for p in pages]
    scores = model.predict(pairs)
    for p, sc in zip(pages, scores):
        p['rerank_score'] = float(sc)
    return sorted(pages, key=lambda x: -x['rerank_score'])[:top_k]


def page_texts(document: str | None = None) -> dict:
    """Retourne {(document, page): texte concaténé} depuis la collection
    texte Qdrant. La clé tuple évite les collisions entre documents."""
    s = get_settings()
    client = qdrant_client()
    must = []
    if document:
        must.append(FieldCondition(key='metadata.document',
                                   match=MatchValue(value=document)))
    flt = Filter(must=must) if must else None
    points, _ = client.scroll(collection_name=s.qdrant_text_collection,
                              scroll_filter=flt, limit=5000,
                              with_payload=True, with_vectors=False)
    out: dict[tuple[str, int], list[str]] = {}
    for p in points:
        payload = p.payload or {}
        meta = payload.get('metadata') or {}
        doc = meta.get('document', payload.get('document', ''))
        page = int(meta.get('page', payload.get('page', 0)))
        txt = payload.get('page_content') or payload.get('text') or ''
        if txt:
            out.setdefault((doc, page), []).append(txt)
    return {k: '\n\n'.join(parts) for k, parts in out.items()}


def retrieve(query: str, visual_query: str | None = None,
             document: str | None = None, top_pages: int | None = None,
             role: str = "admin", rerank: bool = True) -> dict:
    """Point d'entrée retrieval : 3 branches → RRF → reranker.
    Les hits sont filtrés par ACL documentaire (RBAC) avant fusion."""
    from . import security
    s = get_settings()
    vq = visual_query or query
    branches = {
        'dense_texte': branch_text(query, document=document),
        'dense_image': branch_image(vq),
        'lexical': branch_lexical(query, document=document),
    }
    # Contrôle d'accès : filtrage dès la recherche, avant fusion/génération
    for name, hits in branches.items():
        branches[name] = security.filter_hits(hits, role)
    fused = fuse_rrf(branches)
    if not rerank:
        ranked = fused[: top_pages or s.top_pages]
        texts = page_texts(document)
        return {'branches': {k: v[:5] for k, v in branches.items()},
                'rrf': fused, 'pages': ranked, 'page_texts': texts}
    candidates = fused[: max((top_pages or s.top_pages) * 3, 6)]
    texts = page_texts(document)
    ranked = rerank_pages(query, candidates, texts, top_pages or s.top_pages)
    return {'branches': {k: v[:5] for k, v in branches.items()},
            'rrf': fused, 'pages': ranked, 'page_texts': texts}
