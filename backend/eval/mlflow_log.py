"""Importe les résultats d'évaluation RÉELS dans MLflow.

Chaque results_*.json de eval/ devient un run MLflow (expérience
"maintidoc-retrieval-eval") avec les métriques réellement mesurées.

Usage : python -m eval.mlflow_log [--tracking-uri <uri>]
Défaut : store local ./mlruns (lancer `mlflow ui` pour visualiser).
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

EVAL_DIR = Path(__file__).resolve().parent
EXPERIMENT = "maintidoc-retrieval-eval"

# results_<config>_<split>.json -> run name
CONFIGS = {
    "results_none_all.json": "sans reranker",
    "results_mmarco_all.json": "mmarco base",
    "results_v2-m3_all.json": "bge-reranker-v2-m3",
    "results_local_all.json": "mmarco fine-tune Colab",
}

METRICS = ["recall@5", "ndcg@5", "mrr@10", "latency_mean_s", "latency_max_s"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tracking-uri", default=None,
                    help="ex. http://127.0.0.1:5000 ou chemin local")
    args = ap.parse_args()

    import mlflow
    if args.tracking_uri:
        mlflow.set_tracking_uri(args.tracking_uri)
    mlflow.set_experiment(EXPERIMENT)

    logged = []
    for fname, label in CONFIGS.items():
        path = EVAL_DIR / fname
        if not path.exists():
            print(f"ignoré (absent) : {fname}")
            continue
        res = json.loads(path.read_text(encoding="utf-8"))
        metrics = {k.replace("@", "_"): v for k, v in res.items()
                   if k in METRICS and v is not None}
        with mlflow.start_run(run_name=f"{label} / all-46q"):
            mlflow.set_tags({"reranker": label, "split": "all",
                             "n_questions": str(res.get("n_scored", ""))})
            mlflow.log_metrics(metrics)
            mlflow.log_text(json.dumps(
                {k: v for k, v in res.items() if k != "per_query"},
                indent=2, ensure_ascii=False), "summary.json")
            # Détail par question en artifact
            mlflow.log_text(json.dumps(res.get("per_query", []),
                                       indent=2, ensure_ascii=False),
                            "per_query.json")
        logged.append((label, metrics))
        print(f"run loggé : {label} -> {metrics}")

    print(f"\n{len(logged)} runs dans l'expérience '{EXPERIMENT}'")
    print("Visualiser : mlflow ui  (puis http://127.0.0.1:5000)")


if __name__ == "__main__":
    main()
