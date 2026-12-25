# CODE_MASTER_MAP — MaintiDoc (25 points clés)

## API / sécurité

1. **`backend/maintidoc/api/main.py:53` `get_identity()`**
   Bearer→`{'user','role','token'}` via `security.authenticate` ; 401 sinon.
   *Tout endpoint authentifié en dépend.* Défense : le `user` vient du
   token, jamais du body.

2. **`main.py:150` `query()`** — POST `/api/query` : valide question,
   `_validate_image` (png/jpeg/webp ≤4 Mo, `main.py:67`), appelle
   `graph.run(user=identity['user'], role=identity['role'])`.
   Sortie : dict `_serialize` ou `pending_approval`.

3. **`main.py:166` `resume_query()`** — POST `/api/query/resume` :
   rôle ∈ APPROVER_ROLES (admin/tech) sinon 403+audit ; passe
   `approver=identity['user']` à `graph.resume`. **Point critique** :
   c'est ici que l'identité approbateur est fixée côté serveur.

4. **`main.py:105` `upload_document()`** — POST `/api/documents` :
   admin/tech only → `ingest.index_document`. **Pas de dédup** (bug
   validé : ré-upload = doublons).

5. **`main.py:44` `metrics_middleware`** — enveloppe chaque requête :
   `metrics.record_request(path,status,latency)` → `/api/metrics`
   (`main.py:295`, admin only).

6. **`backend/maintidoc/security.py:60` `authenticate(token)`** —
   lookup clair puis SHA-256 dans AUTH_USERS ; retourne
   `{user,role,token}` ; audit `auth_ok`/`auth_fail`.

7. **`security.py:97` `filter_hits(hits, role)`** + `document_allowed`
   (:86) — ACL `DOC_ACL` (globs) appliquée **avant** fusion RRF ;
   rôle viewer ne voit que ses documents.

8. **`security.py:105` `detect_injection(text)`** — regex FR/EN
   (« ignore tes instructions… ») ; appelée dans `graph.run`
   (`graph.py:317`) et à l'ingest document.

9. **`security.py:113` `audit()` / `:139` `trace()`** — deux journaux
   JSONL : `security.log` (événements sécu) et `traces.jsonl`
   (trajectoires par trace_id). Jamais bloquants (try/except global).

## Orchestration

10. **`backend/maintidoc/graph.py:238` `build_graph()`** — StateGraph :
    retrieve→evidence→grade→{generate|reformulate|clarify}→
    {approval_request→approval_decision→ticket|history}→END.
    `RETRY_MAX=2` (`graph.py:43`) borne la boucle.

11. **`graph.py:167` `node_approval_decision()`** — le cœur du HITL :
    `interrupt({...})` gèle le graphe ; au resume, `resolve_approval`
    consigne la décision côté MCP ; retourne `approved`.

12. **`graph.py:194` `node_ticket()`** — garde `role=='viewer'` →
    `ticket_denied` ; sinon `create_ticket` MCP avec
    `idempotency_key=sha256(user|question)[:24]` (`graph.py:~210`).

13. **`graph.py:302` `run()`** — point d'entrée : injection check →
    trace `query_received` → `graph.invoke` → si `__interrupt__` :
    mémorise `_threads[approval_id]=thread_id` et retourne
    `pending_approval` ; sinon `_serialize` + `trace_end`.

14. **`graph.py:360` `resume()`** — retrouve le thread (param ou
    `_threads`), `Command(resume={approved,approver})`, re-sérialise,
    purge `_threads`. **Limite** : `_threads` en mémoire volatile.

15. **`graph.py:266` `_checkpointer()`** — `SqliteSaver` sur
    `data/mcp/checkpoints.sqlite` (persistant) ; fallback `MemorySaver`.
    C'est ce qui permet de reprendre un graphe après restart.

## Retrieval / génération

16. **`backend/maintidoc/retrieval.py:147` `retrieve()`** — orchestrateur :
    3 branches → `filter_hits` (ACL) → `fuse_rrf` → `rerank_pages`
    (candidats `max(top_pages*3,6)`) → `{branches, rrf, pages,
    page_texts}`.

17. **`retrieval.py:82` `fuse_rrf()`** — `Σ 1/(60+rank)` par
    `(document,page)`, dédup par page dans chaque branche, retourne
    trié par score. *La fusion au niveau page est LA décision clé.*

18. **`retrieval.py:37` `branch_lexical()`** — TF-IDF sklearn reconstruit
    à chaque appel (scroll ≤2000 points, `fit_transform`, cosine).
    *Comprendre : simple mais O(corpus) par requête.*

19. **`retrieval.py:106` `rerank_pages()`** — CrossEncoder
    `mmarco-ft-final` prédit `(query, passage[:2000])` sur les
    candidates, trie, top `top_pages=3`.

20. **`backend/maintidoc/generation.py:133` `generate()`** — appelle
    `_ollama_chat_with_images` → parse JSON → `citations_verified`
    (id,page ∈ evidence) → garde-fou anti-hallucination
    (`:162` : answered sans citation → needs_clarification).

21. **`generation.py:72` `_ollama_chat_with_images()`** — API Ollama
    native `/api/chat` (pas ChatOllama pour les images) ; prompt
    `INSTRUCTIONS` (:13) JSON strict + IDs autorisés ; `num_ctx`
    8192 si images sinon 4096, `num_predict=600`, `temperature=0`,
    `keep_alive=30m`.

22. **`generation.py:39` `build_context()`** — transforme pages RRF en
    `evidence` (excerpts ≤2700c, budget 6000c) + sélectionne ≤1 image
    (`max_images_vlm`) dont le **fichier PNG** est relu et envoyé au VLM.

## Ingestion / MCP / divers

23. **`backend/maintidoc/ingest.py:122` `index_document()`** —
    parse→chunk→embed→upsert ; `parse_pdf` (:52) extrait texte+tables
    (`find_tables`)+images(+OCR) ; `chunk_text` (:103) ~900 mots,
    recouvrement 3. **`purge_document` (:144)** existe pour l'ACL/admin.

24. **`backend/maintidoc/mcp_servers.py:22` `_db()` + `:186
    create_ticket()`** — SQLite par appel, 5 tables, seed SAN
    (`SAN_EQUIPMENT` :64, `SAN_INTERVENTIONS` :72), idempotence ticket
    par index unique `idx_tickets_idem` (:57).

25. **`backend/maintidoc/mcp_runtime.py:30` `ensure_servers()` +
    `call_tool()`** — 3 FastMCP en threads daemon (ports
    8765/8766/8767), client streamable-http avec retry de connexion.
    *Le « MCP » est in-process : pas de vraie frontière réseau.*

### Annexes utiles

- `langchain_layer.py:14` `text_embeddings` (BGE-M3), `:35`
  `qdrant_client` (local path), `:51` `text_vector_store`.
- `images.py:38` `index_images` / `:63` `search_images` (CLIP).
- `config.py` — tous les réglages via `.env` (pydantic-settings).
- `metrics.py` — compteurs en mémoire → snapshot JSON.
- `tests/conftest.py` + 4 fichiers de tests (29 tests verts).
