# MaintiDoc backend — RAG agentique

Pipeline : PDF → extraction (texte/tableaux/images/OCR) → embeddings → **Qdrant local** → retrieval **3 branches** (dense BGE-M3, dense CLIP, TF-IDF) → **RRF** → **reranker** → génération **Ollama** (citations JSON validées) → orchestration **LangGraph** (boucle de retry bornée à 2) → outils **MCP** (historique, tickets, approbation humaine **interrupt()** — aucun ticket sans approbation).

## Lancer

```bash
cd backend
pip install -r requirements.txt
cp .env.example .env        # renseigner AUTH_USERS, DOC_ACL, OLLAMA_MODEL
python -m uvicorn maintidoc.api.main:app --port 8000
```

Interface : http://127.0.0.1:8000 — Streamlit (ancienne démo) : `streamlit run ../app.py` (thème sombre dans `../.streamlit/config.toml`).

## Prérequis externes

- **Ollama** : `ollama serve` puis `ollama pull qwen2.5vl:3b` (Surchargeable via `OLLAMA_MODEL` — voir `.env.example`)
- **Tesseract** (optionnel, pour l'OCR des images) : binaire `tesseract` dans le PATH

## Sécurité

- `Authorization: Bearer <token>` requis sur tous les endpoints sauf `/api/health` (`AUTH_USERS` = JSON token→{user,role}, **clés SHA-256 recommandées** : `python -c "from maintidoc.security import hash_token; print(hash_token('x'))"`)
- Checkpointer LangGraph **persistant** : `data/mcp/checkpoints.sqlite` (SqliteSaver) — les approvals en attente survivent au restart
- Rôles : `admin` / `tech` / `viewer` — upload/purge et approbation réservés admin+tech
- `DOC_ACL` = JSON glob→rôles, filtrage des hits **avant** fusion RRF ; document non listé = refusé
- Anti prompt-injection sur la question (`status: refused`) + extraits marqués « données non fiables » dans le prompt
- Audit : `data/logs/security.log` (JSONL)

## API

| Route | Rôle |
|---|---|
| `POST /api/documents` | Upload PDF → indexation Qdrant |
| `POST /api/parse` | Inventaire PDF sans indexer |
| `POST /api/query` | Question → graphe LangGraph complet (peut retourner `pending_approval`) |
| `POST /api/query/resume` | `{approved, thread_id\|approval_id}` — crée le ticket si approuvé |
| `GET /api/retrieve?q=` | Retrieval seul (branches + RRF + rerank) |
| `GET /api/stats` | Compteurs des collections Qdrant |
| `GET /api/history` `/api/tickets` `/api/tickets/open` | Données des serveurs MCP |
| `GET /api/equipment` `/api/equipment/{id}/history` | Inventaire + historique SAN |
| `GET /api/approvals` | Demandes d'approbation |
| `GET /api/metrics` | Métriques runtime (admin) : latence, erreurs, refus |
| `GET /api/health` | Healthcheck (seul endpoint public) |

## Modules

- `config.py` — settings (`.env`)
- `ingest.py` — parsing PDF, OCR, chunking, upsert Qdrant, révisions
- `langchain_layer.py` — embeddings LangChain, QdrantVectorStore, ChatOllama
- `images.py` — CLIP pixels → collection image Qdrant
- `retrieval.py` — 3 branches, RRF, reranker cross-encoder
- `generation.py` — prompt citations JSON + validation
- `graph.py` — StateGraph LangGraph (retrieve→evidence→grade→generate→[reformulate]→approval_request→interrupt→ticket→history)
- `mcp_servers.py` — 3 serveurs MCP streamable-http (SQLite `data/mcp/`)
- `mcp_runtime.py` — démarrage threads + `call_tool()`
- `metrics.py` — compteurs runtime (latence, erreurs, refus) → `/api/metrics`
- `api/main.py` — FastAPI + `static/index.html`

## Limites connues

- Qdrant local = **un seul processus** (verrou sur `data/qdrant`) ; ne pas lancer deux API en parallèle
- Tokens `AUTH_USERS` : préférer les clés SHA-256 (`hash_token()`) — le clair reste accepté en compat
- `SSLKEYLOGFILE` (Avast) est neutralisé et les ACs système exportés dans `data/cacert_system.pem` au premier import
