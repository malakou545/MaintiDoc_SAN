# ARCHITECTURE_AND_FLOWS — MaintiDoc

## Vue globale

```mermaid
flowchart TD
    subgraph Clients
        WEB["Web UI<br/>static/index.html"]
        TG["Bot Telegram<br/>telegram_bot.py"]
        ST["Streamlit<br/>streamlit_app.py"]
    end

    subgraph API["FastAPI :8000 (api/main.py)"]
        AUTH["get_identity()<br/>Bearer → user/role"]
        UP["/api/documents → ingest"]
        Q["/api/query → graph.run()"]
        RES["/api/query/resume → graph.resume()"]
    end

    subgraph Agent["Graphe LangGraph (graph.py)"]
        RET["retrieve"] --> EVD["evidence"] --> GRD["grade"]
        GRD -->|preuves| GEN["generate"]
        GRD -->|rien| RET
        GEN -->|needs_clarification| REF["reformulate→retrieve"]
        GEN -->|wants_action| APRQ["approval_request"]
        APRQ --> APRD["approval_decision<br/>⏸ interrupt()"]
        APRD -->|approved| TCK["ticket"]
        APRD -->|refused| HIS["history"]
        TCK --> HIS
        GEN -->|réponse| HIS
    end

    subgraph Retrieval["retrieval.py"]
        BT["dense_texte<br/>BGE-M3 → Qdrant"]
        BI["dense_image<br/>CLIP → Qdrant"]
        BL["lexical TF-IDF"]
        RRF["fuse_rrf (document,page)"] --> RR["rerank_pages<br/>CrossEncoder"]
    end

    subgraph MCP["3 serveurs FastMCP (threads)"]
        H["history :8765"]
        T["tickets :8766"]
        A["approval :8767"]
    end

    subgraph Stores
        QD["Qdrant local<br/>data/qdrant"]
        SQ["SQLite<br/>data/mcp/*.db + checkpoints"]
        OL["Ollama :11434<br/>qwen2.5vl:3b"]
        FS["data/logs/*.jsonl"]
    end

    WEB & TG & ST --> AUTH --> Q & UP & RES
    UP --> QD
    Q --> RET
    RET --> BT & BI & BL
    BT & BI & BL --> QD
    RET --> RRF
    RRF --> GEN
    GEN --> OL
    APRQ & TCK & HIS --> MCP
    MCP --> SQ
    AUTH -.audit/trace.-> FS
```

## Flux 1 — Ingestion PDF

`POST /api/documents` (`main.py:105`, rôles admin/tech) →
`ingest.index_document(data, filename)` (`ingest.py:122`) :

1. `parse_pdf` (`ingest.py:52`) : PyMuPDF page par page →
   `texts[]` (pièces jointes texte), `tables[]` (`page.find_tables()`),
   `images[]` (extraction pixels + `ocr_image` Tesseract `ingest.py:23`
   + `_save_image` → `data/images/<sha>/`).
2. `chunk_text` (`ingest.py:103`) : découpe ~`chunk_size=900` mots avec
   chevauchement de 3 mots → IDs `P{page}-TEXT-C{nn}`.
3. `store.add_documents` → collection `maintidoc_text` (BGE-M3, 1024d).
4. `images.index_images` (`images.py:38`) : pixels encodés CLIP →
   collection `maintidoc_images` (512d), payload avec légende OCR.
5. Retour : `{document, sha256, revision, pages_text, tables, images, chunks}`.

**Pas de dédup** : chaque upload crée une nouvelle `revision`
(`ingest.py:56`) et des IDs de points neufs → doublons possibles
(validé en test : 2 chunks identiques après ré-upload).

## Flux 2 — Question / retrieval

`POST /api/query` (`main.py:150`) : `get_identity` (Bearer→user/role,
`main.py:53`) → `security.detect_injection` → `graph.run()` (`graph.py:302`).

Dans le graphe :

1. `node_retrieve` (`graph.py:58`) → `retrieval.retrieve` (`retrieval.py:147`) :
   - `branch_text` : similarité dense BGE-M3 sur chunks (`retrieval.py:15`)
   - `branch_image` : CLIP encode la **requête texte** → images (`images.py:63`)
   - `branch_lexical` : TF-IDF sklearn sur les chunks scrollés (`retrieval.py:37`)
   - `security.filter_hits` applique l'ACL **avant** fusion (`retrieval.py:161`)
   - `fuse_rrf` (`retrieval.py:82`) : score `Σ 1/(60+rank)` par
     `(document, page)` — déduplique les pages multi-documents
   - `rerank_pages` (`retrieval.py:106`) : CrossEncoder sur
     `fused[:max(top_pages*3,6)]` → top `top_pages=3`
2. `node_evidence` (`graph.py:77`) → `generation.build_context`
   (`generation.py:39`) : excerpts ≤2700 chars/page, budget 6000 chars,
   + jusqu'à `max_images_vlm=1` image → bytes pour le VLM.
3. `node_grade` (`graph.py:84`) : pas d'evidence → retry
   (`reformulate` élargit la requête `graph.py:93`) ou `clarify`
   (`node_clarify` → `clarify_question` LLM `generation.py:103`).
4. `node_generate` (`graph.py:103`) → `_ollama_chat_with_images`
   (`generation.py:72`) : prompt `INSTRUCTIONS` JSON strict, IDs autorisés
   injectés, `format='json'`, `num_predict=600`, images en base64 →
   parsing + `citations_verified` (id,page ∈ evidence, `generation.py:152`).
   Garde-fou : `answered` sans citation vérifiable → `needs_clarification`
   (`generation.py:162`).
5. `node_history` (`graph.py:224`) → MCP `log_query` (jamais bloquant).

Sortie `_serialize` (`graph.py:284`) : status, answer, pages RRF,
branches, evidence, approval_id, ticket_id, attempts.

## Flux 3 — Agent / MCP (action à impact)

Déclencheur : `wants_action` = regex `ticket|intervention|remplacement|
remplacer|créer|ouvrir` sur la question (`graph.py:~140`).

1. `node_approval_request` (`graph.py:146`) → MCP `request_approval`
   → `APR-XXXXXXXX`, stocké `status='pending'` (`mcp_servers.py:256`).
2. `node_approval_decision` (`graph.py:167`) → `interrupt(payload)` :
   le graphe **se fige**, checkpoint SQLite conserve l'état
   (`graph.py:266` `_checkpointer`). `run()` retourne
   `status='pending_approval'` + `thread_id` (`graph.py:~345`).
3. Humain décide via `POST /api/query/resume` (`main.py:166`) —
   **approbateur = identité du token** (admin/tech, jamais un champ
   client ; `main.py:170`).
4. `resume()` (`graph.py:360`) → `Command(resume={approved, approver})`
   → `resolve_approval` (`mcp_servers.py:288`, UPDATE conditionnel
   `status='pending'` → une seule décision possible) → si approved :
   `node_ticket` (`graph.py:194`) → `create_ticket` idempotent
   (`mcp_servers.py:186`) ; si refused : directement `history`.
5. Garde RBAC : `role=='viewer'` → `ticket_denied` même si approuvé
   (`graph.py:197`).

## Traçabilité (ajout récent)

`security.trace` (`security.py:139`) écrit `data/logs/traces.jsonl` :
`trace_id` = `thread_id` du graphe, événements `query_received`,
`retrieval`, `answer`, `approval_*`, `ticket_*`, `trace_end`
(`graph.py:51` `_tr`). Consultable via `GET /api/traces`
(`main.py:263`, admin/tech).
