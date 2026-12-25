# TECHNICAL_CONCEPTS — MaintiDoc

## 1. RAG hybride (implémenté, testé)

- **Rôle** : répondre depuis les manuels SAN avec citations, sans
  halluciner.
- **Implémentation** : `retrieval.retrieve` (`retrieval.py:147`) orchestre
  3 branches ; `generation.generate` (`generation.py:133`) produit un JSON
  `{status, answer, citations, uncertainties}`.
- **Interaction** : retrieval → `build_context` (preuves bornées) →
  Ollama VLM → validation `(id,page)` contre evidence.
- **Limite** : le reranker cross-encoder tourne sur CPU (~11 s/requête
  avec mmarco de base, ~83 s avec v2-m3 — non retenu, cf. EVALUATION).

## 2. Retrieval 3 branches (implémenté, testé)

- **Rôle** : couvrir texte dense, visuel et lexical — un même corpus
  contient texte, tableaux, schémas et pages scannées.
- **Implémentation** : `branch_text` BGE-M3 (`retrieval.py:15`),
  `branch_image` CLIP (`images.py:63` — la **requête texte** est encodée
  par le bras texte CLIP), `branch_lexical` TF-IDF sklearn refait à
  chaque appel sur scroll Qdrant (`retrieval.py:37-79`).
- **Interaction** : chaque branche retourne des hits `{id,page,rank,
  score,type,document,revision}` ; `filter_hits` applique l'ACL par rôle
  avant fusion.
- **Limite** : la branche lexicale **reconstruit le vectorizer TF-IDF à
  chaque requête** (scroll 2000 points + fit) — coûteux, non caché.

## 3. BGE-M3 (implémenté)

- **Rôle** : embeddings texte multilingues (FR) pour chunks et requêtes.
- **Implémentation** : `text_embeddings` (`langchain_layer.py:14`),
  collection `maintidoc_text` dimension 1024 (`langchain_layer.py:54`).
- **Limite** : modèle chargé en RAM CPU (~2 Go), cold start long sans
  `PRELOAD_MODELS`.

## 4. CLIP ViT-B/32 (implémenté, partiellement vérifié)

- **Rôle** : indexer les **pixels** des images/schèmes/scans et les
  retrouver par similarité avec une requête texte.
- **Implémentation** : `images.index_images` (`images.py:38`, encode
  pixels→512d) et `search_images` (`images.py:63`, encode requête→hits).
- **Interaction** : hits `dense_image` fusionnés en pages par le RRF ;
  les images top sont envoyées en base64 au VLM
  (`generation.build_context` `generation.py:58`).
- **Limite** : CLIP est faible sur le **texte dans les images** — une
  page scannée n'est retrouvée que par similarité visuelle globale,
  pas par son contenu OCR (la légende OCR est en payload, non indexée
  en full-text — vérifié : page scannée classée 5ᵉ au RRF, hors top-3).

## 5. RRF — Reciprocal Rank Fusion (implémenté, testé)

- **Rôle** : fusionner les classements hétérogènes (scores non
  comparables) au niveau **page** `(document,page)` — évite de mélanger
  la page 2 de deux PDF différents.
- **Implémentation** : `fuse_rrf` (`retrieval.py:82`), `k=60`, déduplique
  par page au sein de chaque branche, score `Σ 1/(k+rank)`.
- **Limite** : aucun poids par branche — un hit lexical rank 1 vaut un
  hit dense rank 1 ; les branches image sont sous-représentées (1
  collection vs 2).

## 6. Reranker cross-encoder (implémenté, testé + fine-tuné)

- **Rôle** : re-noter les ~9-18 pages candidates RRF avec un modèle
  `(query, passage) → score` plus précis qu'un bi-encodeur.
- **Implémentation** : `reranker` (`retrieval.py:100`, CrossEncoder CPU),
  `rerank_pages` (`retrieval.py:106`) sur `fused[:max(top_pages*3,6)]`.
- **Modèle actif** : `models/mmarco-ft-final` (`.env RERANKER_MODEL`)
  — fine-tuné sur Colab (`notebooks/finetune_reranker.ipynb`), non
  versionné (~470 Mo).
- **Limite** : latence CPU dominante du retrieval (~7-12 s) ; le
  fine-tuning a gagné nDCG/MRR mais **perdu un peu de Recall@5** (dans
  le bruit, n=43).

## 7. Qdrant local (implémenté)

- **Rôle** : store vectoriel embarqué (fichiers, pas de serveur).
- **Implémentation** : `qdrant_client` (`langchain_layer.py:35`,
  `QdrantClient(path=...)`), collections via `_ensure_collection`.
  Métadonnées : `metadata.*` pour le texte (langchain-qdrant), payload
  à plat pour les images.
- **Limite** : **mono-instance** — verrou de fichier ; pas de
  concurrence multi-processus ; sauvegarde = copier le dossier.

## 8. LangGraph (implémenté, testé)

- **Rôle** : orchestrer retrieve→evidence→grade→generate→approval→
  ticket→history avec **interruptions** pour l'humain.
- **Implémentation** : `build_graph` (`graph.py:238`), `interrupt()`
  (`graph.py:173`), `Command(resume=...)` (`graph.py:368`),
  checkpointer `SqliteSaver` (`graph.py:266`, fallback MemorySaver).
- **Limite** : `_threads` (`graph.py:283`) est un dict **en mémoire** —
  un restart perd le mapping approval_id→thread_id si on n'a pas le
  thread_id (le checkpointer garde l'état, mais la correspondance non).

## 9. MCP — Model Context Protocol (implémenté, testé)

- **Rôle** : outils métier découplés (historique, tickets, approbation)
  exposés en streamable-http, appelés par le graphe via `call_tool`.
- **Implémentation** : 3 `FastMCP` dans `mcp_servers.py` (history
  :8765, tickets :8766, approval :8767), lancés en threads daemon par
  `mcp_runtime.ensure_servers` (`mcp_runtime.py:30`), client
  `streamablehttp_client` (`mcp_runtime.py:45`).
- **Interaction** : tools = fonctions Python décorées `@*_server.tool()`
  adossées à SQLite (`_db` `mcp_servers.py:22`, 5 tables + migrations
  douces + seed SAN).
- **Limite** : les serveurs sont **in-process** (threads du même
  process API) — pas un vrai découplage réseau/déploiement ; les ports
  peuvent collisionner si 2 instances tournent.

## 10. SQLite (implémenté)

- **Rôle** : persistance tickets/approvals/history/équipements +
  checkpoints LangGraph.
- **Implémentation** : `sqlite3.connect` par appel (`mcp_servers.py:25`),
  `DB_LOCK` global (`mcp_servers.py:19`), `check_same_thread=False` ;
  `SqliteSaver` pour les checkpoints (`graph.py:247`).
- **Limite** : une connexion **par appel d'outil** (pas de pool) ;
  `DB_LOCK` global sérialise tout ; WAL non activé explicitement.

## 11. Sécurité (implémenté, testé — 29/29 pytest)

- **Rôle** : authn/authz + injection + audit.
- **Implémentation** : `get_identity` (`main.py:53`) → `security.authenticate`
  (`security.py:60`, tokens SHA-256, clair accepté compat) ; rôles
  admin/tech/viewer (`APPROVER_ROLES` `security.py:20`) ; ACL documents
  `DOC_ACL` filtrée **au retrieval** (`retrieval.py:161`,
  `security.filter_hits` `security.py:97`) ; `detect_injection`
  (`security.py:105`, motifs FR/EN) sur question **et** document uploadé ;
  `audit` JSONL (`security.py:113`) + `trace` trajectoires
  (`security.py:139`).
- **Limite** : tokens démo en `.env` (hashés mais devinables :
  `demo-tech-token`…) ; ACL = liste de globs simple, pas de
  filtrage plein-texte des réponses.

## 12. Citations vérifiées (implémenté, testé)

- **Rôle** : chaque affirmation doit citer une preuve existante —
  garde-fou anti-hallucination.
- **Implémentation** : IDs autorisés injectés dans le prompt
  (`generation.py:79-83`) ; `citations_verified` ne retient que les
  `(id,page)` présents dans evidence (`generation.py:152-157`) ;
  statut `answered` sans citation → `needs_clarification`
  (`generation.py:162-166`).
- **Limite** : la vérification prouve que la **citation existe**, pas
  qu'elle **soutient** l'affirmation (rappelé dans `uncertainties` du
  prompt `INSTRUCTIONS` `generation.py:31`) — d'où 16 erreurs
  « à vérifier » dans VALIDATION.md.

## 13. Trajectoires de décision / audit LLMography (implémenté, testé)

- **Rôle** : reconstruire qui a demandé quoi, quelles étapes, quelle
  décision — auditabilité type LLMography.
- **Implémentation** : `security.trace` JSONL par `trace_id`=thread_id
  (`graph.py:311` `query_received` … `trace_end` `graph.py:353`) ;
  endpoint `GET /api/traces` (`main.py:263`, admin/tech).
- **Limite** : pas de rotation de fichier ; les questions sont en clair ;
  lecture = scan des 20 000 dernières lignes.
