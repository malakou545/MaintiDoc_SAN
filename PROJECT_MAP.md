# PROJECT_MAP — MaintiDoc

Assistant documentaire **SAN** (VX-5000 fictif) : RAG multimodal agentique.
Répond en français, citations vérifiées, actions sensibles soumises à
approbation humaine.

## Arborescence

```
MaintiDoc_SAN/
├── backend/
│   ├── maintidoc/                  # code applicatif (package)
│   │   ├── api/main.py             # FastAPI : 18 endpoints + UI statique
│   │   ├── graph.py                # orchestrateur LangGraph (10 nœuds)
│   │   ├── retrieval.py            # 3 branches + RRF + reranker
│   │   ├── generation.py           # Ollama VLM + validation citations
│   │   ├── ingest.py               # PDF → chunks → Qdrant
│   │   ├── images.py               # CLIP images (encode/decode)
│   │   ├── langchain_layer.py      # embeddings, Qdrant, ChatOllama
│   │   ├── mcp_servers.py          # 3 serveurs MCP (SQLite)
│   │   ├── mcp_runtime.py          # lance les MCP en threads + call_tool
│   │   ├── security.py             # auth Bearer, RBAC, ACL, injection, audit, traces
│   │   ├── metrics.py              # compteurs runtime → /api/metrics
│   │   ├── config.py               # Settings (pydantic-settings, .env)
│   │   └── make_san_corpus*.py     # générateurs de corpus fictif (5 scripts)
│   ├── static/index.html           # UI web (login + panneaux)
│   ├── telegram_bot.py             # bot Telegram (long polling, HTML)
│   ├── eval/                       # datasets + scripts d'éval + résultats JSON
│   ├── tests/                      # pytest : 4 fichiers, 29 tests
│   ├── models/mmarco-ft-final/     # reranker fine-tuné (~470 Mo, non versionné)
│   ├── data/                       # Qdrant local, MCP SQLite, logs, corpus, tessdata
│   ├── Dockerfile                  # image API (torch CPU-only)
│   └── requirements.txt
├── streamlit_app.py / app.py       # UIs Streamlit (app.py = ancienne démo médicale)
├── docker-compose.yml              # api + ui (profil optionnel)
├── notebooks/finetune_reranker.ipynb
├── RAPPORT.md / CONCEPTS.md / VALIDATION.md / PLAN_8_SLIDES.md
└── .env (backend/, non versionné)
```

## Points d'entrée

| Usage | Commande / fichier |
|---|---|
| API + UI web | `uvicorn maintidoc.api.main:app --port 8000` → http://127.0.0.1:8000 |
| Bot Telegram | `python backend/telegram_bot.py` (token + user id dans `.env`) |
| Streamlit | `streamlit run streamlit_app.py` (:8501) |
| Docker | `docker compose up --build` (api ; `--profile ui` pour Streamlit) |
| Tests | `cd backend && python -m pytest tests` → **29 passed** |
| Éval retrieval | `python -m eval.run_eval --reranker <none|mmarco|v2-m3>` |
| Éval génération | `python -m eval.run_gen_eval --split dev|test` |

## Modules et relations

```
api/main.py ──► graph.run() / graph.resume()
graph.py ──► retrieval.retrieve() ──► images.search_images()
           ──► generation.generate() ──► langchain_layer.ollama_llm()
           ──► mcp_runtime.call_tool() ──► mcp_servers (3 FastMCP)
           ──► security (auth, injection, audit, trace)
retrieval.py ──► langchain_layer (Qdrant, BGE-M3) + reranker (CrossEncoder)
ingest.py ──► parse_pdf → chunk_text → Qdrant + images.index_images
security.py ──► config, metrics ; écrit data/logs/security.log + traces.jsonl
```

## Technologies réellement utilisées (vérifié dans le code)

FastAPI · LangGraph (StateGraph + MemorySaver/SqliteSaver + `interrupt`)
· MCP (FastMCP, streamable-http, 3 serveurs en threads) · SQLite
· Qdrant **local fichier** (pas de serveur) · Ollama `/api/chat`
· **qwen2.5vl:3b** (VLM — valeur `.env`, pas le défaut `qwen3.8:27b`)
· BGE-M3 (texte, 1024 dims) · CLIP ViT-B/32 (images, 512 dims)
· TF-IDF sklearn · reranker `models/mmarco-ft-final` (CrossEncoder local)
· PyMuPDF · Tesseract OCR (fra+eng, `data/tessdata`) · LangChain
(huggingface/qdrant/ollama) · pydantic-settings · pytest

## Configuration et bases de données

| Élément | Emplacement | Contenu |
|---|---|---|
| `.env` (backend/) | non versionné | AUTH_USERS (tokens **hashés SHA-256**), DOC_ACL, OLLAMA_*, ports MCP, modeles |
| Qdrant | `data/qdrant` | `maintidoc_text` (chunks, 1024d), `maintidoc_images` (512d) — **fichiers locaux** |
| SQLite MCP | `data/mcp/maintidoc_mcp.db` | tables `history`, `tickets`, `approvals`, `equipment`, `interventions` |
| Checkpoints LangGraph | `data/mcp/checkpoints.sqlite` | SqliteSaver (états interrompus persistants) |
| Logs | `data/logs/security.log`, `traces.jsonl` | audit JSONL + trajectoires de décision |
| Images extraites | `data/images/<sha>/` | PNG persistés (chemin **en dur** dans `ingest.py:45`) |
