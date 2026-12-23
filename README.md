# MaintiDoc — Assistant documentaire agentique pour la maintenance SAN

Réponses **sourcées** aux questions de maintenance sur le parc SAN VX-5000
(corpus fictif de 13 PDF, 100 chunks), avec recherche hybride (dense BGE-M3 +
CLIP + lexical → RRF → reranker multilingue), orchestration **LangGraph**,
outils **MCP** (historique équipements, tickets), **validation humaine
obligatoire** avant tout ticket, et sécurité (auth Bearer, RBAC, ACL
documentaire, anti prompt-injection, audit log).

## Lancer la démo (3 terminaux)

```bash
# 0) Prérequis : Python 3.14+, Ollama avec qwen2.5vl:3b
ollama serve   # si pas déjà lancé

# 1) Backend + API  (depuis backend/)
cd backend
pip install -r requirements.txt
cp .env.example .env   # puis renseigner AUTH_USERS + DOC_ACL (voir .env.example)
python -m uvicorn maintidoc.api.main:app --port 8000
# → http://127.0.0.1:8000 (interface web) — le préchargement des modèles
#   prend ~2-3 min au premier démarrage

# 2) Vérification des 4 scénarios de démo (depuis backend/)
python demo_check.py

# 3) Bot Telegram (optionnel, depuis backend/)
set TELEGRAM_BOT_TOKEN=...            # token BotFather
set TELEGRAM_ALLOWED_USER_ID=...      # ton user id Telegram
set API_TOKEN=demo-tech-token         # token Bearer API (rôle tech)
python telegram_bot.py
```

## Scénarios de démo

| # | Scénario | Attendu |
|---|---|---|
| 1 | Question sourcée (« disque en défaillance ? ») | `answered` + citations `doc p.X` vérifiées |
| 2 | Question sur le schéma (image) | `answered` via branche CLIP |
| 3 | « Crée un ticket… » | `pending_approval` → `POST /api/query/resume {"approved":true}` → ticket `TCK-…` ; `approved:false` → aucun ticket |
| 4 | Accès refusé | sans token → 401 ; injection → `refused` ; rôle viewer → 403 sur approbation/upload ; document hors ACL → filtré dès le retrieval |

Tokens de démo (dans `.env`, non versionné) : `demo-admin-token`,
`demo-tech-token`, `demo-viewer-token` → rôles `admin`/`tech`/`viewer`.

## Tests

```bash
cd backend && python -m pytest tests/ -v     # 29 tests (gate approbation, MCP, retry, sécurité)
```

## Évaluation (étape 6)

```bash
cd backend
python -m eval.run_eval --reranker none|mmarco|v2-m3|local --split all
python -m eval.run_gen_eval --split dev      # LLM réel, reprise auto (results_gen_dev.jsonl)
```

Fine-tuning reranker sur Colab : `notebooks/FINETUNING_GUIDE.md`.

## MLflow

```bash
cd backend && python -m eval.mlflow_log      # importe les résultats réels
mlflow ui --port 5000                        # http://127.0.0.1:5000
```

## Docker (préparé, non démarré sur cette machine)

```bash
docker compose config      # valide
docker compose up --build  # nécessite daemon + ~2 Go images + modèles HF
```

Voir `docker-compose.yml` et `backend/Dockerfile`. Ollama reste sur l'hôte.

## Structure

- `backend/maintidoc/` — pipeline (voir `backend/README.md` pour le détail modules)
- `backend/eval/` — dataset annoté, métriques, données fine-tuning
- `backend/data/corpus/` — 13 PDF fictifs VX-5000 (« DOCUMENT FICTIF »)
- `notebooks/` — notebook Colab fine-tuning reranker
- `RAPPORT.md` — état d'avancement chiffré · `PLAN_8_SLIDES.md` — support de présentation

## Limites connues

- Qdrant **local** = un seul processus API à la fois (verrou `data/qdrant`)
- Tokens `AUTH_USERS` : clés SHA-256 recommandées (clair accepté en compat démo)
- Corpus **fictif** — remplacer par le vrai manuel = `POST /api/documents`
- Machine de démo : 16 Go RAM sans GPU — compter ~3-5 min de cold start
  (préchargement modèles) et ~1-3 min par question (VLM 3B sur CPU)
