# VALIDATION_PROJET.md — Validation des 7 étapes MaintiDoc

> NOTE : le fichier `VALIDATION.md` existant (corrections humaines des
> réponses générées) est conservé tel quel. Ce document est le livrable
> de la validation fonctionnelle demandée. Renommer si besoin.

**Date** : 2026-12-24
**Règles appliquées** : aucun code applicatif modifié ; tests sur une
copie de `data/` ; aucun secret affiché.

## Environnement de test

- Copie de travail : `backend/data_test/` (copie de `backend/data/` :
  Qdrant, SQLite MCP, logs, tessdata, corpus).
- Instance de test : `uvicorn maintidoc.api.main:app --port 8001` avec
  surcharges d'environnement :
  `QDRANT_PATH=./data_test/qdrant`, `MCP_DATA_DIR=./data_test/mcp`,
  `SECURITY_LOG=./data_test/logs/security.log`,
  `TRACES_LOG=./data_test/logs/traces.jsonl`,
  `HISTORY_PORT=9765`, `TICKETS_PORT=9766`, `APPROVAL_PORT=9767`
  (ports MCP décalés pour ne pas entrer en conflit avec l'instance :8000),
  `PRELOAD_MODELS=false`.
- **Constaté** : `ingest.py::_save_image` écrit en dur dans
  `BACKEND_DIR/data/images/` (non configurable) et `ocr_image` lit
  `data/tessdata` en dur. Les images extraites d'un PDF de test iront
  donc dans l'original `data/images/` (écriture additive uniquement,
  nommage par sha256 — pas d'écrasement). À corriger : rendre le chemin
  configurable.
- Serveur principal :8000 : était en cours d'arrêt au moment de la
  validation (processus tué lors d'un redémarrage précédent). Les tests
  ci-dessous ont tous été faits sur l'instance :8001 / `data_test`.

## Point de départ — pytest

| Commande | Résultat |
|---|---|
| `cd backend && python -m pytest tests -x -q` | **29 passed**, 0 failed (16,2 s) |

Fichiers : `test_approval_gate.py`, `test_mcp_tools.py`,
`test_retry_loop.py`, `test_security.py`.

---

## Étape 1 — Stockage : ajouter un PDF, redémarrer, réajouter le même PDF

**Statut : PARTIEL**

| Action | Commande / appel | Résultat observé |
|---|---|---|
| Baseline | `GET /api/stats` (instance :8001) | `maintidoc_text: 100`, `maintidoc_images: 1` |
| Upload PDF test | `POST /api/documents` (`step1_test.pdf`, PDF généré par pymupdf, 1 page, texte unique `STEP1-XYZ-123`) | 200 — `chunks: 1`, `sha256: f5816038…`, `revision: 20261224T164335Z` |
| Après upload | `GET /api/stats` | `maintidoc_text: 101` (+1 chunk) |
| Redémarrage serveur | kill + relance uvicorn :8001 (mêmes env) | `GET /api/health` → ok ; `GET /api/stats` → **101** : données persistantes en fichiers Qdrant ✓ |
| Réajout même PDF | `POST /api/documents` (même fichier, même nom) | 200 — nouvelle `revision: 20261224T164654Z`, `chunks: 1` |
| Après réajout | `GET /api/stats` | `maintidoc_text: 102` (**+1**) |
| Vérification Qdrant (serveur arrêté) | `scroll` filtre `metadata.document=step1_test.pdf` | **2 points** : même `evidence_id` (`P01-TEXT-C00`), même `sha256`, révisions et IDs de points différents |

**Problème** : la ré-indexation du même PDF crée un doublon — aucun
contrôle d'idempotence (ni sur `sha256`, ni sur le nom de document).
`purge_document` existe (`POST /api/documents/purge`) mais n'est pas
invoquée automatiquement à l'upload.

**Correction proposée** (à valider avant implémentation) : dans
`index_document` ou l'endpoint `/api/documents`, vérifier si un point
existant porte le même `metadata.sha256` pour ce `document` ; si oui,
soit retourner l'existant (idempotent), soit purger l'ancienne révision
avant indexation. Option minimale : appeler `purge_document(document)`
avant `store.add_documents` pour que la dernière version gagne.

**À noter aussi** : les points Qdrant ont des IDs aléatoires
(`uuid4`-like) et non dérivés du contenu — c'est pourquoi l'upsert ne
déduplique pas.

---

## Étape 2 — Recherche : texte, tableau, schéma, page scannée

**Statut : PARTIEL**

Fixture ajoutée sur la copie : `page_scannee_test.pdf` (page image sans
calque texte, OCR Tesseract installé). Indexation : `pages_text:0,
images:1, chunks:0` — seule la branche image CLIP est alimentée.

| Type | Question | Attendu | Observé | Verdict |
|---|---|---|---|---|
| texte | d01 « combien de contrôleurs actifs… » | manuel_exploitation p1 | `needs_clarification` après ~2 tentatives (308 s) ; la bonne page était dans les `retrieved_pages` mais aucune citation | **PARTIEL** — retrieval OK, génération a refusé de répondre (non déterministe) |
| tableau | d03 « cause du code SAN-E210 » | catalogue_codes_erreur p4 / manuel p2 | `answered` ; citations vérifiées : depannage p1, **catalogue p4**, **manuel p2** (+ image scan parasite) | **OK** |
| schéma | t07 « équipement entre switches FC et contrôleurs » | manuel p2 (diagramme) | `/api/query` → **HTTP 500** ×2 : `prediction aborted, token repeat limit reached` (Ollama). `/api/retrieve` seul → `dense_image` trouve **manuel p2 n°1** et la page scannée n°2 ; RRF inclut manuel p2 | **ÉCHEC côté génération** — retrieval correct, crash LLM |
| scannée | « sonde 2 > 40 °C relevé température » | page_scannee_test p1 | `answered` en 113 s mais pages retenues = guide_maintenance p1, manuel p2, catalogue p3 ; la page scannée arrive **5ᵉ au RRF** (top_pages=3) → hors evidence. `dense_image` la classe bien 2ᵉ | **ÉCHEC** — trouvée par CLIP mais pas assez haut classée ; le texte OCR de l'image n'est pas indexé dans la branche texte |

**Problèmes** :
1. **Crash 500 non géré** : une boucle de répétition du LLM
   (`token repeat limit reached`) remonte en HTTP 500 brut au lieu
   d'un statut `error`/`needs_clarification` propre. `node_generate`
   ne catch pas les exceptions d'`generation.generate`.
2. **Contenu scanné invisible pour la recherche texte** : la légende
   OCR est stockée en payload mais jamais indexée comme texte ; seule
   la similarité pixels CLIP permet de la trouver, avec un ranking
   trop faible pour entrer dans le top-3.
3. **Non-déterminisme** : la question d01 (type `text`, censée être
   « juste » dans l'eval) bascule en `needs_clarification` — à surveiller
   sur l'étape 6 (métriques).

**Corrections proposées** (en attente d'accord) :
- `node_generate` : try/except autour de `generation.generate` →
  retourner `status:'error'` avec message propre au lieu de 500.
- Indexer aussi la légende OCR dans la collection texte (chunk
  `type:'ocr'`) pour rendre les pages scannées recherchables en full-text.
- Envisager de faire remonter les hits `dense_image` dans le RRF
  (poids) ou d'augmenter `top_pages`.

## Étapes 3 à 7 — en attente

Validation interrompue après l'étape 1 conformément à la consigne.
Steps 2–7 non encore exécutés.

## Corrections proposées (en attente d'accord)

1. **[Haute] Déduplication à l'upload** — étape 1 : réajouter un PDF
   duplique les chunks. Proposer idempotence par `sha256` ou purge
   automatique de la révision précédente.
2. **[Moyenne] Chemins `data/` en dur** — `_save_image` et `ocr_image`
   ignorent la configuration ; une instance de test ne peut pas isoler
   `data/images` et `data/tessdata`.
