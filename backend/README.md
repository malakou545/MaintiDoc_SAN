# MaintiDoc backend — RAG agentique

Pipeline : PDF → extraction (texte/tableaux/images/OCR) → embeddings → **Qdrant local** → retrieval **3 branches** (dense BGE-M3, dense CLIP, TF-IDF) → **RRF** → **reranker** → génération **Ollama** (citations JSON validées) → orchestration **LangGraph** → outils **MCP** (historique, tickets, approbation humaine).

## Lancer

```bash
cd backend
pip install -r requirements.txt
cp .env.example .env        # adapter OLLAMA_MODEL si besoin
python -m uvicorn maintidoc.api.main:app --port 8000
```

Interface : http://127.0.0.1:8000 — Streamlit (ancienne démo) : `streamlit run ../app.py` (thème sombre dans `../.streamlit/config.toml`).

## Prérequis externes

- **Ollama** : `ollama serve` puis `ollama pull <modèle>` (défaut `qwen3.8:27b`, surchargeable via `OLLAMA_MODEL`)
- **Tesseract** (optionnel, pour l'OCR des images) : binaire `tesseract` dans le PATH

## API

| Route | Rôle |
|---|---|
| `POST /api/documents` | Upload PDF → indexation Qdrant |
| `POST /api/parse` | Inventaire PDF sans indexer |
| `POST /api/query` | Question → graphe LangGraph complet |
| `GET /api/retrieve?q=` | Retrieval seul (branches + RRF + rerank) |
| `GET /api/stats` | Compteurs des collections Qdrant |
| `GET /api/history` `/api/tickets` | Données des serveurs MCP |
| `GET /api/health` | Healthcheck |

## Modules

- `config.py` — settings (`.env`)
- `ingest.py` — parsing PDF, OCR, chunking, upsert Qdrant, révisions
- `langchain_layer.py` — embeddings LangChain, QdrantVectorStore, ChatOllama
- `images.py` — CLIP pixels → collection image Qdrant
- `retrieval.py` — 3 branches, RRF, reranker cross-encoder
- `generation.py` — prompt citations JSON + validation
- `graph.py` — StateGraph LangGraph (retrieve→evidence→grade→generate→approval→ticket→history)
- `mcp_servers.py` — 3 serveurs MCP streamable-http (SQLite `data/mcp/`)
- `mcp_runtime.py` — démarrage threads + `call_tool()`
- `api/main.py` — FastAPI + `static/index.html`

## Limites connues

- Qdrant local = **un seul processus** (verrou sur `data/qdrant`) ; ne pas lancer deux API en parallèle
- L'accord humain MCP est simulé : `request_approval` crée une demande `pending`, résolvable via `resolve_approval`
- `SSLKEYLOGFILE` (Avast) est neutralisé et les ACs système exportés dans `data/cacert_system.pem` au premier import
