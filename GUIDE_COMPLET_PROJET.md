# MaintiDoc — Guide complet du projet

> Assistant documentaire **agentique et multimodal** pour la maintenance de
> baies de stockage SAN (réseau de stockage). Répond en citant les pages des
> manuels, prépare des tickets **validés par un humain**, et trace chaque
> décision pour l'audit.
>
> Corpus : 13 PDF **fictifs** d'une baie « VX-5000 » (générés par les scripts
> `make_san_corpus*.py` à la racine) — pas de vrais documents clients.

---

## 1. Vue d'ensemble en une phrase

```
Question (web / Streamlit / Telegram)
   → sécurité (token + rôle + ACL + anti-injection)
   → retrieval hybride 3 branches → RRF → reranker
   → LLM local (Ollama) répond avec citations vérifiées
   → si action à impact : INTERRUPT → humain approuve → ticket MCP idempotent
   → tout est journalisé (audit + trajectoires par trace_id)
```

## 2. Stack réellement utilisée

| Brique | Choix | Où |
|---|---|---|
| API | FastAPI | `backend/maintidoc/api/main.py` |
| Orchestration agentique | LangGraph (StateGraph + checkpointer SQLite) | `backend/maintidoc/graph.py` |
| Outils métier | MCP (3 serveurs FastMCP, SQLite) | `backend/maintidoc/mcp_servers.py` |
| Base vectorielle | Qdrant local (2 collections : texte/CLIP) | `backend/maintidoc/langchain_layer.py` |
| Embeddings texte | BGE-M3 (via fastembed) | `langchain_layer.py:14` |
| Embeddings image | CLIP | `backend/maintidoc/images.py` |
| LLM + VLM | Ollama `qwen2.5vl:3b` | `backend/maintidoc/generation.py` |
| Reranker | CrossEncoder `mmarco-ft-final` (fine-tuné sur Colab) | `backend/models/mmarco-ft-final` |
| Parsing PDF | PyMuPDF (+ `find_tables`, OCR Tesseract) | `backend/maintidoc/ingest.py` |
| Stockage | SQLite (MCP + checkpoints) + JSONL (logs) | `data/` |
| Éval | Recall@5/nDCG@5/MRR@10, MLflow | `backend/eval/` |
| UIs | HTML statique, Streamlit, bot Telegram | `backend/static/`, `streamlit_app.py`, `backend/telegram_bot.py` |

---

## 3. Les 7 étapes de construction — comment on les a faites

Chaque étape correspond à un bloc de commits Git (historique complet :
`2638371` → `138b4ea`).

### Étape 1 — Corpus + ingestion/indexation
**Commits** : `2638371` (base), `578a3bc` (corpus SAN)
**Objectif** : transformer des PDF en points vectoriels recherchables.

- `make_san_corpus*.py` (racine) : 5 scripts Python qui **génèrent** 13 PDF
  fictifs cohérents (manuels exploitation, licences, firmware, procédures…) —
  crucial : corpus reproductible sans vrais documents.
- `backend/maintidoc/ingest.py` :
  - `parse_pdf` (:52) — PyMuPDF extrait **par page** : texte, **tableaux**
    (`page.find_tables()`), **images** (pixels) + **OCR Tesseract**
    (fra+eng) pour les pages scannées.
  - `chunk_text` (:103) — découpe ~900 mots, recouvrement 3 mots.
  - `index_document` (:122) — embed BGE-M3 → upsert Qdrant ; les images
    passent par CLIP (`images.py:38`).
  - `purge_document` (:144) — suppression propre d'un document (révisions).
- **Résultat** : ~100 points dans 2 collections Qdrant (`data/qdrant`).
- **Limite connue** : pas de dédup à l'upload (ré-ajouter un PDF crée des
  doublons — validé lors des tests, voir VALIDATION_PROJET.md).

### Étape 2 — Retrieval hybride
**Commit** : `2638371`
**Objectif** : trouver les bonnes pages quelles que soient la forme de la
question (texte, code erreur, image, scan).

- `backend/maintidoc/retrieval.py:147` `retrieve()` lance **3 branches en
  parallèle** :
  1. `dense_texte` — similarité sémantrique BGE-M3 sur les chunks ;
  2. `dense_image` — CLIP question↔images (schémas, photos, scans) ;
  3. `lexical` — TF-IDF sklearn (mots exacts : codes SAN-E210…).
- `fuse_rrf` (:82) — **Reciprocal Rank Fusion** : chaque branche vote
  `1/(60+rang)` par page `(document,page)` → la page trouvée par
  plusieurs branches remonte.
- `rerank_pages` (:106) — CrossEncoder `mmarco-ft-final` re-note les
  candidates avec la vraie question → **top 3 pages**.
- L'**ACL documents est appliquée avant la fusion** (`security.py:97`)
  — un utilisateur ne peut pas récupérer un document interdit même en
  forçant la recherche.

### Étape 3 — Orchestration agentique (LangGraph)
**Commits** : `2638371`, `73c81bf` (clarification + anti-hallucination)
**Objectif** : un agent qui décide quoi faire — répondre, chercher
mieux, demander, ou demander une validation humaine.

- `backend/maintidoc/graph.py` — `StateGraph` de **10 nœuds**
  (`build_graph` :238) :
  `retrieve → evidence → grade → {generate | reformulate | clarify}
   → {approval_request → approval_decision → ticket | history}`
- Boucle de retry bornée : `RETRY_MAX=2` (:43).
- **Anti-hallucination** : `generation.py` n'accepte une réponse
  « answered » que si les citations `(id,page)` existent dans les
  preuves — sinon `needs_clarification`.
- **HITL** : `node_approval_decision` (:167) appelle `interrupt()` —
  le graphe **gèle son état** dans le checkpointer SQLite
  (`_checkpointer` :266, `data/mcp/checkpoints.sqlite`) et l'API
  retourne `pending_approval`. `/api/query/resume` le réveille.
- `graph.py:302` `run()` — point d'entrée : check injection →
  `query_received` tracé → invoke → sérialisation.

### Étape 4 — Outils MCP métier
**Commit** : `2638371`
**Objectif** : sortir du « simple chat » — l'agent consulte l'historique
équipements et crée des tickets, sans toucher directement aux données.

- `backend/maintidoc/mcp_servers.py` — **3 serveurs FastMCP** lancés en
  threads par `mcp_runtime.py:30` :
  | Serveur | Port | Outils |
  |---|---|---|
  | history | 8765 | `log_query`, `list_history`, `list_equipment`, `get_equipment_history`, `register_intervention` |
  | tickets | 8766 | `create_ticket` (**idempotent**), `list_tickets`, `get_open_tickets` |
  | approval | 8767 | `request_approval`, `resolve_approval`, `list_approvals` |
- SQLite `data/mcp/maintidoc_mcp.db` — 5 tables + seed SAN
  (`SAN_EQUIPMENT` :64, `SAN_INTERVENTIONS` :72).
- **Idempotence ticket** : `idempotency_key = sha256(user|question)` →
  re-demander le même ticket ne crée pas de doublon (`graph.py:~210`).
- ⚠️ **Limite à assumer** : MCP **in-process** (threads du même
  process), pas de vraie frontière réseau/microservices.

### Étape 5 — Sécurité & gouvernance
**Commits** : `61cebb4`, `a96caba` (checkpointer + tokens hashés)
**Objectif** : authentification, droits par rôle, cloisonnement des
documents, blocage des injections, audit complet.

- `backend/maintidoc/security.py` :
  - `authenticate` (:60) — Bearer token → lookup clair puis **SHA-256**
    dans `AUTH_USERS` (.env) ; audit `auth_ok`/`auth_fail`.
  - Rôles : `admin` / `tech` / `viewer` ; `APPROVER_ROLES` = admin+tech.
  - `document_allowed` (:86) / `filter_hits` (:97) — ACL par globs
    `DOC_ACL`.
  - `detect_injection` (:105) — regex FR/EN sur la question
    (appelée `graph.py:317`).
  - `audit` (:113) → `security.log` ; `trace` (:139) → `traces.jsonl`.
- API : `get_identity` (`api/main.py:53`) sur tous les endpoints
  authentifiés ; 403 + audit `access_denied`.
- **Limite connue** : l'injection dans le **contenu d'un PDF uploadé**
  n'est pas bloquée au code — seule une instruction prompt
  (`generation.py:18`) mitige. Correctif proposé : appeler
  `detect_injection` dans `ingest.index_document`.

### Étape 6 — Évaluation & fine-tuning
**Commits** : `578a3bc`, `1a48ee9`, `e584b97`, `f79e417`, `faf2d4d`
**Objectif** : mesurer honnêtement — pas de chiffres inventés.

- `backend/eval/dataset.jsonl` + `dev.jsonl` : **46 questions annotées**
  (pages attendues).
- `run_eval.py` → `results_*.json` : **Recall@5, nDCG@5, MRR@10** :
  | Config | R@5 | nDCG@5 | MRR@10 | Latence |
  |---|---|---|---|---|
  | sans reranker | 0,849 | 0,730 | 0,716 | 2,6 s |
  | mmarco base | 0,919 | 0,767 | 0,726 | 11,3 s |
  | **mmarco fine-tuné** | **0,907** | **0,790** | **0,759** | **6,9 s** |
  | bge-v2-m3 | 0,942 | 0,834 | 0,805 | 82 s ❌ |
- `run_gen_eval.py` → `results_gen_dev.json` : 46 questions notées —
  **keyword_accuracy 0,44**, **citations vérifiées 100 %**.
- Fine-tuning : `notebooks/finetune_reranker.ipynb` sur Colab (T4) →
  `backend/models/mmarco-ft-final` (~470 Mo, non versionné).
- `mlflow_log.py` + `backend/eval/mlflow` — tracking des runs.
- **Honnêteté documentée** : VALIDATION.md assume l'écart dev/test
  (30 % justes sur test) — point fort pour la soutenance.

### Étape 7 — Finalisation, API, déploiement, UIs
**Commits** : `ce0bb54` → `138b4ea` (docs, métriques, Docker, UIs)
**Objectif** : rendre le système utilisable et démontrable.

- API complète (`api/main.py`) : `/api/query`, `/api/query/resume`,
  `/api/documents`, `/api/stats`, `/api/history`, `/api/tickets`,
  `/api/approvals`, `/api/equipment`, `/api/me`, `/api/metrics` (admin),
  `/api/traces` (admin/tech), `/api/health`.
- `metrics.py` + middleware → latence/erreurs/refus par endpoint.
- **Docker** : `Dockerfile` + `docker-compose.yml` — install propre
  vérifiée (`dac26fe`).
- **3 interfaces** :
  - Web `backend/static/index.html` — login + UI sombre animée +
    bouton Trajectoires ;
  - Streamlit `streamlit_app.py` — 7 pages par rôle, chat, tickets
    filtrables, timelines de traces, comparateur reranker, alertes ;
  - Telegram `backend/telegram_bot.py` — bot avec UI HTML.
- Docs : `README.md`, `RAPPORT.md`, `PLAN_8_SLIDES.md`, les 6 fichiers
  d'audit (`PROJECT_MAP.md`…) et `VALIDATION_PROJET.md`.

---

## 4. La feuille de route (image) → où c'est dans le code

| # | Chantier roadmap | Statut | Fichiers clés |
|---|---|---|---|
| 0 | Prototype RAG (PDF→index→Qwen→UI) | ✅ base | `ingest.py`, `retrieval.py`, `app.py` |
| 1 | **Stockage vectoriel** : PGVector ou Qdrant ; séparation texte/image ; métadonnées+provenance ; persistance/MAJ | ⚠️ partiel | `langchain_layer.py` (Qdrant 2 collections), `ingest.py:122` (métadonnées doc/révision/sha256), `purge_document` (:144). **PGVector jamais implémenté** — Qdrant choisi ; MAJ = purge manuel |
| 2 | **Recherche** : hybride texte+image, reranker multilingue, tableaux+OCR, sélection preuves, validation citations | ✅ fait | `retrieval.py` (3 branches+RRF+rerank), `ingest.py:52` (tableaux+OCR), `generation.py:39` `build_context`, `:162` citations vérifiées |
| 3 | **Orchestration agentique** : LangGraph, état/transitions, boucles contrôlées, clarification, stratégie outillée | ✅ fait | `graph.py` (10 nœuds, `interrupt`, `RETRY_MAX=2`, `clarify`), checkpointer SQLite :266 |
| 4 | **MCP** : historique équipements, tickets ouverts, création ticket, validation humaine, idempotence+traçabilité | ✅ fait | `mcp_servers.py` (5 tables+seed), `mcp_runtime.py`, `graph.py:167/194` (approval+ticket) |
| 5 | **Sécurité & gouvernance** : auth, RBAC, ACL docs, anti-injection, journalisation, secrets | ✅ fait | `security.py` (tout), `api/main.py:53`, `.env` non versionné |
| 6 | **Évaluation & fine-tuning ciblé** : jeu multi-scénarios, R@5/nDCG@5/MRR@10, exactitude, citations, analyse erreurs, adaptation reranker | ✅ fait | `backend/eval/` complet, `notebooks/finetune_reranker.ipynb`, `models/mmarco-ft-final` |
| 7 | **Déploiement & produit** : Docker Compose, MLflow monitoring, app web, client Telegram/**Discord**, docs+soutenance | ⚠️ partiel | `Dockerfile`, `docker-compose.yml`, `metrics.py`, `static/index.html`, `telegram_bot.py`. **Discord absent**, MLflow = logging seulement |

**Objectif final de la roadmap** → réalisé :
« réponses sourcées et explicables » → citations vérifiées +
`traces.jsonl`/`/api/traces` · « consultation historique » → MCP
history · « tickets validés humainement » → interrupt+approval ·
« prototype reproductible » → corpus généré + Docker · « démontrable »
→ 3 UIs + éval chiffrée.

---

## 5. Fichiers à connaître pour la soutenance (top 10)

| # | Fichier:ligne | Pourquoi |
|---|---|---|
| 1 | `graph.py:167` `node_approval_decision` | Le HITL — `interrupt()` est LE mécanisme agentique |
| 2 | `graph.py:238` `build_graph` | La machine à états complète en 10 nœuds |
| 3 | `retrieval.py:82` `fuse_rrf` | La fusion multi-branches — cœur du retrieval |
| 4 | `retrieval.py:147` `retrieve` | Les 3 branches + ACL + rerank orchestrés |
| 5 | `generation.py:133` `generate` | JSON strict + citations vérifiées (anti-hallucination) |
| 6 | `security.py:60` `authenticate` | Token→rôle, base de tout le RBAC |
| 7 | `api/main.py:166` `resume_query` | Là où l'identité approbateur est fixée serveur |
| 8 | `mcp_servers.py` `create_ticket` | Idempotence = pas de doublon de tickets |
| 9 | `ingest.py:122` `index_document` | PDF→vecteurs, la porte d'entrée du savoir |
| 10 | `eval/run_eval.py` + `results_*.json` | Les chiffres réels à citer |

## 6. Comment lancer le projet

```bash
# 1. Services : Ollama (modèle qwen2.5vl:3b) + API + MCP auto-démarrés
cd backend && uvicorn maintidoc.api.main:app --port 8000

# 2. Interfaces (au choix)
streamlit run streamlit_app.py            # http://localhost:8501
python backend/telegram_bot.py           # bot Telegram
# ou ouvrir http://localhost:8000/        # UI web intégrée

# 3. Tests
cd backend && pytest tests/              # 29 tests
```

Tokens de démo dans `backend/.env` (`AUTH_USERS`) — **jamais les
commiter** ; le fichier est gitignoré.

## 7. Limites honnêtes à assumer

1. Corpus **fictif** — pas testé sur un vrai manuel SAN client.
2. **Pas de dédup** à l'upload PDF (doublons possibles).
3. Injection dans le **contenu PDF** non bloquée au code (prompt only).
4. MCP **in-process** — pas de microservices réseau.
5. PGVector de la roadmap **jamais implémenté** (Qdrant choisi).
6. Discord client **absent** ; MLflow = logging, pas de dashboard.
7. Tokens démo **devinables** (`demo-*-token`) — durcir en prod.
8. Écart dev/test assumé : ~30 % justes sur le jeu de test génération.
