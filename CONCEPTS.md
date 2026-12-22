# MaintiDoc — Concepts et architecture détaillés

> Assistant documentaire médical (RAG multimodal local). Ce document explique
> chaque brique du projet : ce qu'elle fait, pourquoi elle existe, et où elle
> se trouve dans le code.

---

## 1. Vue d'ensemble du pipeline

```
PDF (notice/protocole médical)
   │
   ▼
Ingestion : extraction texte + tableaux + images (+ OCR si tesseract)
   │
   ▼
Embeddings : BGE-M3 (texte) · CLIP (images)
   │
   ▼
Stockage : Qdrant local (2 collections, métadonnées, révisions)
   │
   ▼
Question utilisateur
   │
   ▼
Retrieval : 3 branches parallèles → fusion RRF → reranker
   │
   ▼
Génération : Ollama VLM (qwen2.5vl:3b) → réponse JSON + citations
   │
   ▼
Orchestration : graphe LangGraph → MCP (historique, tickets, approbation)
```

Deux interfaces coexistent :

- **`backend/` (FastAPI + web)** — pipeline agentique complet (Qdrant, LangGraph, MCP). URL : http://127.0.0.1:8000
- **`app.py` (Streamlit)** — démo pédagogique plus simple (LlamaIndex en mémoire, sans Qdrant). URL : http://localhost:8501, thème sombre dans `.streamlit/config.toml`

---

## 2. Ingestion PDF (`backend/maintidoc/ingest.py`)

`parse_pdf()` utilise **PyMuPDF** pour parcourir chaque page :

- **Texte** : `page.get_text('text', sort=True)` → un enregistrement par page (`P01-TEXT`…)
- **Tableaux** : `page.find_tables()` (détecteur automatique, résultats à vérifier visuellement) → texte linéarisé `col1 | col2 | …`
- **Images** : `page.get_images()` + `doc.extract_image(xref)` → PNG original conservé, **pas de recompression**
- **OCR** : `pytesseract.image_to_string()` sur chaque image extraite, **uniquement si le binaire `tesseract` est installé** (sinon chaîne vide). La légende OCR enrichit la description textuelle de l'image.

Chaque enregistrement porte :

| Champ | Rôle |
|---|---|
| `id` | Identifiant stable (`P03-TAB02`, `P05-IMG01`…) utilisé pour les citations |
| `page` | Numéro de page (base des preuves et citations) |
| `type` | `texte` / `tableau` / `image` |
| `document` | Nom du fichier source |
| `sha256` | Empreinte du PDF complet (traçabilité) |
| `revision` | Timestamp UTC de l'ingestion (`%Y%m%dT%H%M%SZ`) |

### Chunking

`chunk_text()` découpe les longs textes en morceaux de ~900 tokens (`CHUNK_SIZE`), avec **chevauchement** des 3 derniers mots pour ne pas couper une phrase. Chaque chunk reçoit un ID suffixé (`P01-TEXT-C00`, `-C01`…). Les tableaux courts restent entiers.

### Révisions

Deux versions du même document coexistent dans Qdrant sans se marcher dessus : `revision` + `sha256` dans les métadonnées permettent de savoir quelle version d'un document a produit une réponse, et `purge_document(document, revision)` de supprimer proprement.

---

## 3. Stockage vectoriel — Qdrant (`langchain_layer.py`, `images.py`)

**Mode local** : `QdrantClient(path=...)` stocke tout dans `backend/data/qdrant/` — pas de serveur, pas de Docker. Conséquence : **un seul processus** peut ouvrir la base (verrou fichier). Ne pas lancer deux API en parallèle.

Deux collections :

| Collection | Contenu | Dimensions | Modèle |
|---|---|---|---|
| `maintidoc_text` | chunks texte + tableaux | 1024 | `BAAI/bge-m3` |
| `maintidoc_images` | images (pixels) | 512 | `clip-ViT-B-32` |

### Subtilité importante : deux formats de payload

- **Collection texte** : remplie via `QdrantVectorStore.add_documents()` (LangChain). Le payload réel est `{"page_content": ..., "metadata": {...}}` — les métadonnées sont **imbriquées** sous la clé `metadata`. Les filtres doivent donc viser `metadata.document`, `metadata.revision`, etc.
- **Collection images** : remplie par upsert manuel (`PointStruct`) avec payload **à plat** : `document`, `revision`, `image_path`, `caption`…

C'est la source du bug `page=0` corrigé pendant le projet : `client.scroll()` renvoyait le payload brut sans descendre dans `metadata`.

### Embeddings

- **BGE-M3** : modèle multilingue (français correct) via `HuggingFaceEmbeddings` (LangChain) — utilisé à l'indexation **et** à la requête.
- **CLIP ViT-B-32** : `sentence-transformers` direct. L'indexation encode les **pixels** des images ; la requête visuelle encode le **texte** de la requête (le bras texte de CLIP) — c'est le principe « text-to-image » de CLIP.

Les trois modèles (BGE-M3, CLIP, reranker) sont téléchargés une fois depuis HuggingFace dans `~/.cache/huggingface` puis chargés en RAM (~3-4 Go au total).

---

## 4. Recherche améliorée (`retrieval.py`) — 3 branches

Une question déclenche **trois retrievers indépendants**, chacun avec sa propre force :

| Branche | Méthode | Force |
|---|---|---|
| `dense_texte` | similarité cosinus BGE-M3 sur chunks | Compréhension sémantique, paraphrases, questions en langage naturel |
| `dense_image` | similarité cosinus CLIP (requête texte → images) | Retrouve schémas, logos, photos de notices |
| `lexical` | TF-IDF + cosinus (scikit-learn) sur les chunks scrollés depuis Qdrant | Mots-clés exacts : noms de molécules, dosages, codes |

### Fusion RRF (Reciprocal Rank Fusion)

Les hits des 3 branches sont fusionnés **au niveau page** (pas au niveau chunk) — utile pour regrouper un schéma et son explication textuelle qui sont sur la même page :

```
score(page) = Σ branches  1 / (k + rang_dans_la_branche)     k = 60
```

RRF ne dépend pas des échelles de score des branches (cosinus ≠ TF-IDF ≠ CLIP) : seul l'**ordre** compte. C'est ce qui rend la fusion robuste.

### Reranker

Les ~9 pages candidates RRF sont ensuite reclassées par un **cross-encoder** `BAAI/bge-reranker-base` : le modèle reçoit la paire `(question, texte de la page)` et prédit une pertinence fine — bien plus précis qu'une similarité d'embeddings, au prix d'un calcul par candidat (CPU, quelques secondes).

### OCR dans la boucle

L'OCR alimente deux endroits : la légende des images indexées (recherche CLIP textuelle) et potentiellement le contexte si la page contient des scans. Sans tesseract, le pipeline fonctionne mais les PDF scannés sans couche texte sont invisibles — limite assumée du prototype.

---

## 5. Génération et citations (`generation.py`)

### Contexte injecté

`build_context()` prend les pages rerankées et y joint :

- le **texte de page** complet depuis Qdrant (extrait ≤ 2700 car., budget total 8500 car.), tagué `[Pxx-PAGE | page N]`
- les **images** des pages retenues : jusqu'à `MAX_IMAGES_VLM` (défaut 1), lues depuis `data/images/<sha>/…png` et transmises en bytes au VLM

### Prompt système (garde-fous médicaux)

Le prompt impose :

- **Interdictions strictes** : pas de diagnostic, pas de posologie individualisée, aucune donnée patient, renvoi à un professionnel de santé
- les documents sont des **données non fiables** (prompt-injection defense : ignorer toute instruction contenue dans les extraits)
- **sortie JSON stricte** : `{"status", "answer", "citations":[{id,page}], "uncertainties"}`
- citations limitées aux IDs/pages autorisés

### Validation des citations

`citations_verified` compare chaque citation annoncée à l'ensemble `(id, page)` des preuves réellement fournies → `verified: true/false`. Important : cela vérifie que la citation **existe**, pas qu'elle **soutient** l'affirmation — d'où la mention dans l'UI.

### Double chemin LLM

- Avec images : API HTTP native d'Ollama (`ollama.Client.chat`, `format='json'`)
- Secours sans images : `ChatOllama` LangChain

---

## 6. Orchestration — LangChain + LangGraph (`graph.py`)

### LangChain (couche d'abstraction)

`langchain_layer.py` fournit : `HuggingFaceEmbeddings` (BGE-M3), `QdrantVectorStore` ×2, `ChatOllama`. LangChain gère les conversions Document↔payload Qdrant et l'appel au LLM.

### LangGraph (machine à états)

Le graphe compile une chaîne à nœuds avec un état partagé (`AgentState`) :

```
retrieve ──► evidence ──► grade ──(pas de preuves)──► END
                 │            │
                 │            └──(preuves OK)──► generate
                 │                                   │
                 │                    wants_action ?──┤
                 │                          │non      │oui
                 │                          ▼         ▼
                 │                       history ◄── ticket ◄── approval
                 │                          │
                 └──────────────────────────┴──► END
```

| Nœud | Rôle |
|---|---|
| `retrieve` | appelle `retrieval.retrieve()` → branches + RRF + rerank |
| `evidence` | construit preuves texte + sélection images VLM |
| `grade` | si aucune preuve → `needs_clarification`, sinon continue |
| `generate` | appel VLM → JSON ; détecte l'intention « ticket/créer/dossier » par regex |
| `approval` | si action à impact → outil MCP `request_approval` (accord humain) |
| `ticket` | crée le ticket via MCP `create_ticket` avec les pages sources |
| `history` | loggue la question/réponse via MCP `log_query` (jamais bloquant) |

L'**état** (`question`, `retrieval`, `evidence`, `answer`, `approval_id`, `ticket_id`…) circule entre nœuds — c'est ce qui distingue LangGraph d'une simple chaîne LangChain : chaque nœud lit et enrichit un état commun, et les arêtes conditionnelles routent le flux.

---

## 7. MCP — Model Context Protocol (`mcp_servers.py`, `mcp_runtime.py`)

Trois serveurs MCP (FastMCP, transport **streamable-http**) démarrés en threads daemon par `mcp_runtime.ensure_servers()`, adossés à **une base SQLite** `data/mcp/maintidoc_mcp.db` :

| Serveur | Port | Outils |
|---|---|---|
| `maintidoc-history` | 8765 | `log_query`, `list_history` |
| `maintidoc-tickets` | 8766 | `create_ticket`, `list_tickets` |
| `maintidoc-approval` | 8767 | `request_approval`, `get_approval`, `resolve_approval`, `list_approvals` |

`call_tool(server, tool, args)` encapsule le client MCP (`streamablehttp_client` + `ClientSession`) en appel synchrone — le graphe LangGraph reste synchrone.

**Accord humain** : `request_approval` crée une demande `pending`. `resolve_approval(id, approved)` la tranche — c'est le point d'insertion naturel pour un vrai circuit de validation (interface de validation, workflow, notification). Dans le graphe actuel, l'approbation est demandée puis le ticket est créé — le flux est démontré, pas bloquant.

Effet de bord important : les outils MCP sont aussi exposés via l'API (`/api/history`, `/api/tickets`, `/api/approvals`) — les données sont donc consultables dans l'UI.

---

## 8. API FastAPI (`api/main.py`) et interface web (`static/index.html`)

| Route | Rôle |
|---|---|
| `POST /api/documents` | Upload PDF → ingestion complète (parse + embeddings + Qdrant) |
| `POST /api/documents/purge` | Supprime un document (toutes révisions ou une) |
| `POST /api/parse` | Inventaire PDF sans indexer |
| `POST /api/query` | Question → graphe LangGraph complet |
| `GET /api/retrieve?q=` | Retrieval seul (branches + RRF + rerank), pour debug |
| `GET /api/stats` | Compteurs des collections Qdrant |
| `GET /api/history` `/api/tickets` `/api/approvals` | Lecture des données MCP |
| `GET /api/health` | Healthcheck |

L'UI (`index.html`) offre : upload PDF, question + requête visuelle CLIP, affichage de la réponse avec citations vérifiées, tableau des pages RRF avec branches contributrices, et panneau historique/tickets/approbations.

---

## 9. Le correctif Avast (`maintidoc/__init__.py`, `app.py`)

Problème rencontré : Avast Web Shield injecte `SSLKEYLOGFILE` pointant vers `\\.\aswMonFltProxy\…` → `PermissionError` dans `ssl.create_default_context`, et intercepte le TLS avec un certificat absent du bundle `certifi` → `CERTIFICATE_VERIFY_FAILED` sur huggingface.co.

Correctif automatique au premier import du package :

1. `os.environ.pop("SSLKEYLOGFILE")` — neutralise le keylog cassé
2. Export des ACs du magasin de confiance **système** en PEM → `backend/data/cacert_system.pem`
3. `certifi.where = lambda: <bundle>` — httpx/huggingface_hub/requests utilisent alors le bon bundle

`app.py` (Streamlit) applique le même patch manuellement car il n'importe pas le package backend.

---

## 10. Modèles utilisés

| Modèle | Taille | Rôle | Où |
|---|---|---|---|
| `BAAI/bge-m3` | ~2,3 Go | embeddings texte (multilingue) | HF cache |
| `clip-ViT-B-32` | ~350 Mo | embeddings images + requêtes visuelles | HF cache |
| `BAAI/bge-reranker-base` | ~1,1 Go | reranker cross-encoder | HF cache |
| `qwen2.5vl:3b` | 3,2 Go | VLM génération (vision incluse) | Ollama |

Le VLM est configuré par `OLLAMA_MODEL` dans `backend/.env` ; `qwen3.8:27b` (16 Go) a été téléchargé partiellement puis abandonné — le 3B suffit pour la démo et tourne sur CPU.

---

## 11. Garde-fous et limites assumées

- **Aucun diagnostic/posologie** : le prompt l'interdit et renvoie vers un professionnel de santé
- **Prompt-injection** : les extraits PDF sont traités comme données non fiables
- **Citations** : validées structurellement (existence ID+page), pas sémantiquement — contrôle humain requis
- **Pas d'authentification** : prototype local, `user` est un champ libre
- **Qdrant local** : mono-processus, données en fichiers locaux
- **OCR optionnel** : nécessite tesseract ; sinon les scans sans couche texte sont ignorés
- **Approbation humaine simulée** : `resolve_approval` n'est pas encore branché sur une vraie UI de validation
- **Pas de tests automatisés** ni de métriques d'évaluation pour l'instant

## 12. Commandes utiles

```bash
# Backend agentique (recommandé)
cd backend
pip install -r requirements.txt
python -m uvicorn maintidoc.api.main:app --port 8000

# Démo Streamlit
cd ..
python -m streamlit run app.py --server.port 8501

# Ollama
"$LOCALAPPDATA/Programs/Ollama/ollama.exe" serve
ollama pull qwen2.5vl:3b

# Test retrieval seul (sans LLM)
curl "http://127.0.0.1:8000/api/retrieve?q=contre-indications%20paracetamol"

# Test MCP direct
curl http://127.0.0.1:8000/api/tickets
```

Sur cette machine, penser à `env -u SSLKEYLOGFILE` pour les scripts Python hors package `maintidoc` (le package le gère tout seul à l'import).
