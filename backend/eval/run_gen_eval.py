"""Évaluation génération : exactitude (mots-clés), citations vérifiées, latence.

Usage : python -m eval.run_gen_eval --split dev
Nécessite Ollama + modèles HF (lent : ~15-45 s/question à chaud).
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from .run_eval import DATASET, load_dataset


def keyword_score(answer: str, keywords: list[str]) -> float:
    """Part des mots-clés attendus présents dans la réponse (0-1)."""
    if not keywords:
        return None
    a = answer.lower()
    return sum(1 for k in keywords if k.lower() in a) / len(keywords)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="dev")
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    from maintidoc import graph

    rows = load_dataset(args.split)
    scored = [r for r in rows if r.get("keywords")]
    if args.limit:
        scored = scored[: args.limit]

    # Reprise : les questions déjà dans results_gen_dev.jsonl sont ignorées
    out = Path(__file__).parent / "results_gen_dev.jsonl"
    done_ids, prev_rows = set(), []
    if out.exists():
        for l in out.read_text(encoding="utf-8").splitlines():
            if l.strip():
                r = json.loads(l)
                done_ids.add(r["id"])
                prev_rows.append(r)
    if done_ids:
        scored = [r for r in scored if r["id"] not in done_ids]
        print(f"[resume] {len(done_ids)} questions déjà faites, "
              f"{len(scored)} restantes", flush=True)

    out_rows = list(prev_rows)
    for i, row in enumerate(scored):
        t = time.time()
        try:
            res = graph.run(row["question"], user="eval", role="admin")
        except Exception as ex:
            res = {"status": "error", "answer": {"answer": str(ex)}}
        dt = time.time() - t
        ans = res.get("answer", {})
        text = ans.get("answer", "") if isinstance(ans, dict) else str(ans)
        citations = ans.get("citations_verified", ans.get("citations", []))
        n_verified = sum(1 for c in citations
                         if isinstance(c, dict) and c.get("verified"))
        ks = keyword_score(text, row["keywords"])
        out_rows.append({
            "id": row["id"], "status": res.get("status"),
            "keyword_score": ks, "citations_total": len(citations),
            "citations_verified": n_verified,
            "latency_s": round(dt, 1),
            "answer": text[:300],
        })
        print(f"[{i+1}/{len(scored)}] {row['id']} {res.get('status')} "
              f"kw={ks} cit={n_verified}/{len(citations)} {dt:.0f}s",
              flush=True)
        with out.open('a', encoding='utf-8') as f:
            f.write(json.dumps(out_rows[-1], ensure_ascii=False) + '\n')

    def avg(key):
        vals = [r[key] for r in out_rows if r[key] is not None]
        return round(sum(vals) / len(vals), 4) if vals else None

    summary = {
        "n": len(out_rows),
        "keyword_accuracy": avg("keyword_score"),
        "citation_verified_rate": (
            round(sum(r["citations_verified"] for r in out_rows)
                  / max(1, sum(r["citations_total"] for r in out_rows)), 4)),
        "latency_mean_s": avg("latency_s"),
    }
    out_json = Path(__file__).parent / "results_gen_dev.json"
    out_json.write_text(json.dumps({"summary": summary, "rows": out_rows},
                              indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
