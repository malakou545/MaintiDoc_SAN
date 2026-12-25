# EVALUATION_AND_GIT — MaintiDoc

## 1. Méthodologie d'évaluation

| Script | Mesure | Dataset |
|---|---|---|
| `backend/eval/run_eval.py` | Recall@5, nDCG@5, MRR@10, latence, `forbidden_blocked` | `dataset.jsonl` — **46 questions** (22 dev / 24 test), types : text 20, error_code 11, procedure 5, table 4, ambiguous 2, unanswerable 2, image 1, forbidden 1 |
| `backend/eval/run_gen_eval.py` | keyword_accuracy, citation_verified_rate, latence | mêmes questions, via `/api/query` complet (Ollama requis) |
| `backend/eval/build_rerank_eval_pool.py` + `dev.jsonl`/`train.jsonl` | pool qrels pour fine-tune reranker | paires question/passage labelées |
| `notebooks/finetune_reranker.ipynb` | fine-tune CrossEncoder sur Colab (T4) | → `backend/models/mmarco-ft-final` (~470 Mo, non versionné) |
| `backend/eval/mlflow_log.py` | tracking runs MLflow | `mlflow.db` |
| `VALIDATION.md` + `corrections_a_remplir.csv` | correction humaine des 46 réponses (verdict juste/partielle/fausse) | réponses tronquées à 300c, « correction assistée par IA » |

## 2. Résultats réels (fichiers `eval/results_*.json`)

### Retrieval (n=43 scorées)

| Reranker | Recall@5 | nDCG@5 | MRR@10 | latence moy |
|---|---|---|---|---|
| none | 0,8488 | 0,7304 | 0,7155 | 2,6 s |
| mmarco (base) | 0,9186 | 0,7669 | 0,7256 | 11,3 s |
| **v2-m3** | **0,9419** | **0,8338** | **0,8045** | 82,3 s — **non retenu (CPU)** |

Rapport (`RAPPORT.md`) : mmarco **fine-tuné** = R@5 0,907 / nDCG 0,790 /
MRR 0,759 en **6,9 s** — meilleur compromis ; gain vs base : nDCG +0,023,
MRR +0,033, latence ÷1,6 ; Recall@5 −0,012 (dans le bruit, n=43).
`forbidden_blocked: 1/1` sur les 3 runs.

### Génération (`results_gen_dev.json`, 40 questions notées)

- 27 answered, 8 needs_clarification, 4 pending_approval, **1 error**
  (t01 : « token repeat limit » Ollama 500)
- `keyword_accuracy = 0,4417` ; `citation_verified_rate = 1,0` ;
  latence moyenne **135,7 s**

### Correction humaine (VALIDATION.md)

- **18 juste / 6 partielle / 16 fausse / 6 non évaluée** (sur 40 notables)
- dev : 60 % justes strictes ; test : **30 %** — écart important
- procedures : **0/5 justes** (4 partielles, t19 fausse)
- error_code : 7/11 justes ; 16 erreurs « à vérifier » (retrieval vs
  génération non isolable avec réponses tronquées)

## 3. Tests unitaires

`python -m pytest backend/tests` → **29 passed** (vérifié 2026-12-24,
16 s) : approval gate, MCP tools, retry loop, security (injection,
RBAC, ACL, auth).

## 4. Limites et échecs connus

| Problème | Preuve | Statut |
|---|---|---|
| Crash 500 sur boucle LLM (« token repeat limit reached ») | t01 gen_eval + reproduit 2× en live (question schéma) | **non corrigé** — `node_generate` ne catch pas |
| Question « schéma » → 500 systématique | validation live étape 2 | non corrigé |
| Page scannée non retrouvée en top-3 | validation live : RRF 5ᵉ, CLIP seul | limite CLIP + OCR non indexé en texte |
| Ré-upload PDF = doublons Qdrant | validation live : 100→101→102 | **non corrigé** (pas de dédup sha256) |
| `_save_image`/`ocr_image` chemins `data/` en dur | `ingest.py:28,45` | limite de configurabilité |
| `_threads` mapping approval→thread en mémoire | `graph.py:283` | perdu au restart si thread_id absent |
| Latence génération ~2 min à froid, ~13 s à chaud | RAPPORT.md | keep_alive=30m + preload atténuent |
| Corpus 100% fictif VX-5000 | `make_san_corpus*` | remplacer par le vrai manuel |
| `app.py` = ancienne démo **médicale** Streamlit | `app.py:1` | trompeur, coexiste avec `streamlit_app.py` |
| PGVector mentionné dans l'archi cible | RAPPORT.md « Partiel » | **non implémenté** — Qdrant retenu, « à valider avec l'encadrant » |
| `qwen3.8:27b` défaut config | `config.py:18` | **absent** ; réel = `qwen2.5vl:3b` (`.env`) |
| Tesseract absent de l'image Docker | RAPPORT.md | OCR désactivé en mode conteneur |
| Streamlit non testé en live | RAPPORT.md | partiel |
| Injection réelle via LLM complet | RAPPORT.md « Non fait » | testée au niveau prompt/ACL seulement |
| Tokens démo devinables | `.env` hashés mais `demo-*-token` publics dans README | durcir pour la prod |

## 5. Phases Git (28 commits, tous co-signés Devin)

| Phase | Commits | Contenu |
|---|---|---|
| Noyau RAG | `2638371` | pipeline complet étapes 1-4 + correctifs a-e |
| Sécurité + perf | `61cebb4`, `e376560` | auth Bearer, RBAC, ACL, anti-injection ; bot démo |
| Corpus + éval | `578a3bc` | corpus SAN 100 chunks, dataset 46q, métriques, fine-tune Colab |
| Fix éval reranker | `e584b97`, `1a48ee9` | fuite pool corrigée ; résultats réels |
| Approvals + checkpointer | `a96caba` | SqliteSaver + tokens hashés SHA-256 |
| Éval génération | `ed6f434`, `983a5c7`, `f79e417` | runs partiels→complet 40q |
| Features | `73c81bf`, `00fc488`, `785a9f1`, `2b05312` | clarification + anti-hallucination, OCR Tesseract, photo utilisateur→VLM, perf bot |
| Étape 7 (finalisation) | `d895fd2`, `df39252`, `35a1a0a`, `ce0bb54`, `dac26fe` | /api/metrics, MLflow, Dockerfile+compose, docs |
| UI polish | `7026dab`→`138b4ea` | Streamlit thème, UI web SAN, écran login, bot Telegram HTML |
| Docs éval | `faf2d4d`, `dbf01a5` | VALIDATION.md + retrait d'une cause non prouvée |
| Récent (non commité à ce jour) | — | audit trajectoires LLMography (`traces.jsonl`, `/api/traces`), UI animée |

## 6. Corrections importantes dans l'historique

- `e584b97` : **fuite de données d'éval** corrigée (pool reranker
  aligné sur les qids de dev.jsonl).
- `73c81bf` : hallucination « capitale=Paris » corrigée par garde-fou
  citations + nœud clarify.
- `a96caba` : tokens passés de clair à **SHA-256** + checkpointer
  persistant.
- `dbf01a5` : retrait d'une affirmation non prouvée dans VALIDATION.md
  (rigueur).
- `dac26fe` : Docker vérifié réellement (image 4,97 Go, torch CPU-only,
  `host.docker.internal` pour Ollama).

## 7. Documenté mais non implémenté / non vérifié

- **PGVector** : mentionné comme cible d'architecture, absent du code.
- **Vocal/vidéo Telegram** : listé « Non fait » dans RAPPORT.md.
- **`qwen3.8:27b`** : valeur par défaut dans `config.py`, jamais
  utilisé (modèle absent de la machine).
- **Action `escalate_medical_inquiry`** : nom legacy médical dans les
  approvals — fonctionnel mais sémantiquement faux pour le SAN.
- **Streamlit `app.py`** : documenté comme démo, mais c'est l'ancienne
  version médicale — `streamlit_app.py` est la bonne.
