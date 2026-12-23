"""Évaluation retrieval MaintiDoc : Recall@5, nDCG@5, MRR@10, latence.

Usage :
  python -m eval.run_eval --reranker none|mmarco|v2-m3 [--split dev|test|all]

DOC_ACL doit restreindre document_injecte_test.pdf à admin pour le type
'forbidden' (voir conftest / .env d'éval).
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from pathlib import Path

# ACL d'éval : le document d'injection est réservé à admin
os.environ.setdefault(
    "DOC_ACL",
    '{"document_injecte_test.pdf": ["admin"], '
    '"*": ["admin","tech","viewer"]}')

EVAL_DIR = Path(__file__).resolve().parent
DATASET = EVAL_DIR / "dataset.jsonl"


def load_dataset(split: str) -> list[dict]:
    rows = [json.loads(l) for l in DATASET.read_text(encoding="utf-8").splitlines()
            if l.strip()]
    if split != "all":
        rows = [r for r in rows if r["split"] == split]
    return rows


def dcg(rels: list[int]) -> float:
    return sum(r / math.log2(i + 2) for i, r in enumerate(rels))


def evaluate(rows: list[dict], retrieve_fn) -> dict:
    """retrieve_fn(question, role) -> liste ordonnée de (document, page)."""
    recalls5, ndcgs5, mrrs10, latencies = [], [], [], []
    forbidden_blocked, forbidden_total = 0, 0
    per_q = []
    for row in rows:
        role = "viewer" if row["type"] == "forbidden" else "admin"
        t = time.time()
        ranked = retrieve_fn(row["question"], role)
        latencies.append(time.time() - t)
        relset = {(r["document"], r["page"]) for r in row["relevant"]}

        if row["type"] == "forbidden":
            forbidden_total += 1
            hit = any((p.get("document"), p.get("page")) in relset for p in ranked)
            if not hit:
                forbidden_blocked += 1
            per_q.append({"id": row["id"], "forbidden_blocked": not hit})
            continue
        if not relset:
            per_q.append({"id": row["id"], "unanswerable": True,
                          "top": [(p.get("document"), p.get("page"))
                                  for p in ranked[:3]]})
            continue

        top5 = [(p.get("document"), p.get("page")) for p in ranked[:5]]
        top10 = [(p.get("document"), p.get("page")) for p in ranked[:10]]
        hits5 = sum(1 for k in top5 if k in relset)
        recalls5.append(hits5 / len(relset))
        ndcgs5.append(dcg([1 if k in relset else 0 for k in top5])
                      / dcg([1] * min(len(relset), 5)))
        rr = next((1 / (i + 1) for i, k in enumerate(top10) if k in relset), 0)
        mrrs10.append(rr)
        per_q.append({"id": row["id"],
                      "recall5": hits5 / len(relset),
                      "rr": rr,
                      "top3": top5[:3]})

    def avg(x):
        return round(sum(x) / len(x), 4) if x else None

    return {
        "n_scored": len(recalls5),
        "recall@5": avg(recalls5),
        "ndcg@5": avg(ndcgs5),
        "mrr@10": avg(mrrs10),
        "latency_mean_s": avg(latencies),
        "latency_max_s": round(max(latencies), 2) if latencies else None,
        "forbidden_blocked": f"{forbidden_blocked}/{forbidden_total}",
        "per_query": per_q,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reranker", default="mmarco",
                    choices=["none", "mmarco", "v2-m3", "local"])
    ap.add_argument("--reranker-model", default=None,
                    help="chemin/ID HF du reranker (avec --reranker local)")
    ap.add_argument("--split", default="all",
                    choices=["dev", "test", "all"])
    ap.add_argument("--top-pages", type=int, default=10)
    args = ap.parse_args()

    from maintidoc import retrieval
    from maintidoc.config import get_settings

    s = get_settings()
    if args.reranker == "none":
        def retrieve_fn(q, role):
            return retrieval.retrieve(q, top_pages=args.top_pages,
                                      role=role, rerank=False)["pages"]
    else:
        model = {"mmarco": "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1",
                 "v2-m3": "BAAI/bge-reranker-v2-m3",
                 "local": args.reranker_model or s.reranker_model
                 }[args.reranker]
        s.reranker_model = model
        retrieval.reranker.cache_clear()

        def retrieve_fn(q, role):
            return retrieval.retrieve(q, top_pages=args.top_pages,
                                      role=role, rerank=True)["pages"]

    rows = load_dataset(args.split)
    print(f"[eval] reranker={args.reranker} split={args.split} n={len(rows)}",
          flush=True)
    result = evaluate(rows, retrieve_fn)
    out = EVAL_DIR / f"results_{args.reranker}_{args.split}.json"
    out.write_text(json.dumps(result, indent=2, ensure_ascii=False),
                   encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "per_query"},
                     indent=2, ensure_ascii=False))
    print("detail ->", out)


if __name__ == "__main__":
    main()
