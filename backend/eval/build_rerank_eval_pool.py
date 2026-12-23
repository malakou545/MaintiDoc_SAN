"""Construit rerank_dev_pool.jsonl : pool de ~30 candidats retrieval par
question de dev, pour évaluer le reranker dans le notebook Colab.

Chaque question de dev (mêmes qids que dev.jsonl) est passée dans le vrai
retrieval MaintiDoc (3 branches + RRF, SANS reranker) ; on garde les 30
premières pages candidates + la page gold + les négatifs durs annotés.
label=1 uniquement pour la page gold — les autres candidats sont des
négatifs implicites (label 0), même s'ils sont partiellement pertinents :
c'est volontaire, le reranker doit apprendre à classer la page gold en tête.

Nécessite Qdrant local (donc pas pendant un run eval/gen en cours).
Usage : python -m eval.build_rerank_eval_pool [--top 30]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .build_finetune_data import QUESTIONS, SIBLING, page_texts as pdf_texts

EVAL_DIR = Path(__file__).resolve().parent


def dev_questions() -> list[tuple]:
    """Questions de dev = exactement les qids présents dans dev.jsonl
    (le split est déjà figé là — pas de second tirage aléatoire)."""
    dev_qids = {json.loads(l)['qid']
                for l in (EVAL_DIR / 'dev.jsonl')
                .read_text(encoding='utf-8').splitlines() if l.strip()}
    return [q for q in QUESTIONS if q[0] in dev_qids]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--top', type=int, default=30)
    args = ap.parse_args()

    from maintidoc import retrieval

    pdf = pdf_texts()  # {(doc,page): texte} depuis les PDF (pas de Qdrant)
    rows, seen = [], set()

    def emit(qid, question, doc, page, label, kind, passage=None):
        key = (qid, doc, page)
        if key in seen:
            return
        seen.add(key)
        text = passage or pdf.get((doc, page))
        if not text:
            return
        rows.append({'qid': qid, 'question': question, 'passage': text,
                     'label': label, 'kind': kind,
                     'document': doc, 'page': page})

    for qid, question, doc, gold_page in dev_questions():
        # 1) Vrais candidats retrieval (RRF sans reranker)
        res = retrieval.retrieve(question, top_pages=args.top,
                                 role='admin', rerank=False)
        texts = res['page_texts']  # {(doc,page): texte}
        for cand in res['pages'][: args.top]:
            cdoc, cpage = cand.get('document', ''), cand.get('page')
            passage = texts.get((cdoc, cpage), '')[:1600]
            if not passage:
                continue
            label = 1 if (cdoc == doc and cpage == gold_page) else 0
            emit(qid, question, cdoc, cpage, label,
                 'pool_gold' if label else 'pool_candidate', passage)

        # 2) Gold garanti + négatifs durs annotés (même recette que train/dev)
        emit(qid, question, doc, gold_page, 1, 'gold')
        siblings = [p for (d, p) in pdf if d == doc and p != gold_page]
        for p in sorted(siblings, key=lambda p: abs(p - gold_page))[:2]:
            emit(qid, question, doc, p, 0, 'neg_same_doc')
        sib = SIBLING.get(doc)
        if sib:
            sp = sorted(p for (d, p) in pdf if d == sib)
            if sp:
                emit(qid, question, sib, sp[len(sp) // 2], 0,
                     'neg_sibling_doc')
        print(f'{qid}: pool={sum(1 for r in rows if r["qid"] == qid)} '
              f'({question[:50]})', flush=True)

    out = EVAL_DIR / 'rerank_dev_pool.jsonl'
    with out.open('w', encoding='utf-8') as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + '\n')
    nq = len({r['qid'] for r in rows})
    pos = sum(r['label'] for r in rows)
    print(f'{out.name}: {len(rows)} paires, {nq} questions, {pos} positives')


if __name__ == '__main__':
    main()
