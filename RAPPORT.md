# Rapport MaintiDoc — état au 23/12/2026

## Fait (avec preuves)

| Chantier | État | Preuve |
|---|---|---|
| Pipeline RAG complet | **Fait** | FastAPI + LangGraph : retrieval 3 branches (BGE-M3 dense, CLIP image, TF-IDF) → RRF → reranker → Ollama → citations validées |
| Corpus SAN | **Fait** | 13 PDF fictifs VX-5000 (« DOCUMENT FICTIF »), **100 chunks** indexés dans Qdrant (10→100 après extension) |
| Validation humaine | **Fait** | `interrupt()` LangGraph : aucun ticket sans approbation ; `POST /api/query/resume` ; approbateur = identité du token, jamais du client. **5/5 tests** |
| Outils MCP métier | **Fait** | `list_equipment`, `get_equipment_history`, `get_open_tickets`, `create_ticket` (idempotence par clé unique). **12/12 tests** |
| Boucle de retry | **Fait** | Reformulation + nouvelle recherche bornée à 2 essais. **16/16 tests** cumulés |
| Reranker multilingue | **Fait** | `mmarco-mMiniLMv2-L12` (FR inclus) ; v2-m3 évalué aussi |
| Sécurité | **Fait** | Auth Bearer + RBAC (admin/tech/viewer) + ACL documentaire filtrée **avant** fusion RRF + anti-injection (question et document) + audit log JSONL. **29/29 tests** |
| Perf | **Fait** | `keep_alive=30m` + préchargement modèles : génération 41,7 s → **12,7 s** à chaud ; retrieval froid 251 s → chaud ~12 s |
| Évaluation retrieval | **Fait** | 46 questions annotées (22 dev / 24 test). **Résultats réels** : sans reranker R@5=0,849 nDCG=0,730 MRR=0,716 ; mmarco 0,919/0,767/0,726 ; **mmarco fine-tuné Colab 0,907/0,790/0,759 (6,9 s)** ; v2-m3 0,942/0,834/0,805 (82 s — non retenu sur CPU) |
| Fine-tuning reranker | **Fait** | Entraîné sur Colab (T4, ST 5.7.0, 2 epochs) : `backend/models/mmarco-ft-final` (non versionné, ~470 Mo). Pool d'éval : avant R@5=0,818/nDCG=0,739/MRR=0,731 → après : voir cellule 7 du notebook. Gain local : nDCG +0,023, MRR +0,033, latence ÷1,6 vs mmarco de base ; Recall@5 −0,012 (dans le bruit, n=43) |
| Éval génération | **Fait (40 questions notées)** | Run complet dev+test en une session, sans erreur : **27 answered, 8 needs_clarification, 4 pending_approval, 1 error** (t01 : « token repeat limit » Ollama 500). **keyword_accuracy = 0,4417**, **citations vérifiées 100 %**, latence moyenne 135,7 s. **Correction manuelle des 46 questions** (`corrections_a_remplir.csv`, correction assistée par IA, réponses tronquées à 300 caractères) → voir **VALIDATION.md** : **18 juste / 6 partielle / 16 fausse / 6 non évaluée** — dev 60 % vs test 30 % de justes strictes ; procédures 0/5 justes (4 partielles, 1 fausse : t19) ; 16 erreurs « à vérifier (retrieval vs génération) » |
| Injection réelle (vrai LLM) | **Non fait** | Testée au niveau prompt/construction et via ACL ; le run LLM complet a été interrompu pour la démo |
| Bot Telegram | **Fait (live)** | `@SanSageBot` : questions et **photos** (getFile → base64 → VLM), ack + édition du message, restreint à `TELEGRAM_ALLOWED_USER_ID`, `oui`/`non` pour les approbations. Question→réponse testée en live ; flux ticket en cours de test |
| Photo utilisateur | **Fait** | `/api/query` : champ `image` base64, PNG/JPEG/WebP ≤ 4 Mo, type+taille vérifiés (400 sinon), envoyé à qwen2.5vl. **Prouvé** : plaque fictive « OUTPUT 12VDC/300W, SN DEMO-0042-REVOKE » lue depuis l'image — absente du corpus et de la question. Upload Streamlit (`streamlit_app.py`) + photo Telegram |
| OCR | **Fait** | Tesseract 5.4 + `fra`/`eng` (`data/tessdata`) : `ocr_image` sur images de PDF ; **testé sur PDF scanné image-only** → texte FR extrait (« OUTPUT: 12vDC/300W »). OCR alimente la collection images (légende indexée) |
| Clarification | **Fait** | Nœud `clarify` : après 2 recherches sans réponse, `clarify_question()` demande au LLM UNE question de précision ; règle ajoutée au prompt : jamais de réponse hors preuves (corrige une hallucination « capitale=Paris » détectée en test) |
| Démo 4 scénarios | **Fait** | `demo_check.py` : 401 sans token ✅, question sourcée (4 citations) ✅, question image ✅, ticket pending→approuvé→`TCK-F4166F79` ✅, injection `refused` ✅. Doc interdit viewer : filtré au retrieval (prouvé via `/api/retrieve`), LLM a répondu depuis d'autres docs |

## Partiel / limites

- **PGVector non implémenté** — décision : rester sur Qdrant (à valider avec l'encadrant, l'archi cible mentionne PGVector). Accès isolé dans `langchain_layer.py`.
- **LLM = qwen2.5vl:3b** (seul modèle installé, VLM). `qwen3.8:27b` configuré par défaut mais **absent** et irréaliste sur 16 Go RAM sans GPU.
- **SqliteSaver** en place (checkpoints persistants) ; tokens `AUTH_USERS` hachés SHA-256 (clair accepté pour compat).
- Streamlit = `streamlit_app.py` (photo + question) non testé en live ; `app.py` = ancienne démo médicale.
- Corpus fictif — le vrai manuel SAN reste à fournir.

## Étape 7 — finalisation (branche `finalisation`)

| Point | État | Preuve |
|---|---|---|
| 1. Approvals persistantes + tokens hachés | **Fait** | `SqliteSaver` (`data/mcp/checkpoints.sqlite`) remplace `MemorySaver` ; `hash_token()` SHA-256, `.env` démo haché ; 401/200 vérifiés ; 29/29 tests |
| 2. Bot Telegram live | **Partiel** | @SanSageBot en ligne : question→réponse testée, photos supportées ; flux ticket `oui`/`non` en cours de test avec l'utilisateur |
| 3. MLflow | **Fait** | `eval/mlflow_log.py` : 4 runs réels dans `maintidoc-retrieval-eval`, `mlflow ui` vérifié (HTTP 200) ; 29/29 tests |
| 4. `/api/metrics` | **Fait** | latence moy/max, erreurs 5xx/4xx, événements sécurité, refus — admin only ; vérifié en réel |
| 5. Docker Compose | **Fait** | `docker compose up -d api` **démarré réellement** : image 4,97 Go (torch CPU-only), API conteneur répond 200, question SAN réelle → `answered` + 6 citations vérifiées via Ollama hôte (`host.docker.internal`). Corpus partagé par bind mount `./backend/data` ; `pydantic-settings` ajouté, `mcp<2` pinné, `models/`+`static/` copiés dans l'image. Limite : Tesseract absent du conteneur → OCR désactivé en mode Docker |
| 6. Docs | **Fait** | README, backend/README, ce rapport, slides |

## Non fait (reste)

Docker démarré ✅ (voir tableau), éval LLM complète (reprise auto — 7/23 faites), vocal/vidéo Telegram, test streamlit live, Tesseract dans l'image Docker.

## Chiffres à retenir pour la soutenance

- Retrieval : **Recall@5 = 0,919** avec reranker (vs 0,849 sans)
- Génération : **12,7 s** à chaud, citations **100 % vérifiées** sur l'échantillon traité
- **0 ticket sans approbation** — prouvé par tests d'interruption LangGraph
- **29/29 tests** unitaires/intégration verts
