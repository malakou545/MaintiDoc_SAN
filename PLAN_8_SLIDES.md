# Plan de présentation — 8 slides MaintiDoc

## Slide 1 — Titre
MaintiDoc : assistant documentaire agentique pour la maintenance SAN.
Question → réponse sourcée → ticket validé par un humain.
Nom, rôle, date.

## Slide 2 — Problème & objectifs
- Les techniciens SAN cherchent dans des centaines de pages de manuels (codes d'erreur, procédures proches les unes des autres).
- Objectifs : réponse **sourcée et vérifiable**, jamais d'action sans validation humaine, sécurité (droits par rôle et par document).

## Slide 3 — Architecture
Schéma : PDF → parsing (texte/tableaux/OCR/images) → Qdrant (2 collections : texte BGE-M3, images CLIP)
→ retrieval 3 branches + RRF → reranker multilingue → LLM local (Ollama, VLM)
→ graphe LangGraph (retry borné, interrupt approbation) → outils MCP (historique SAN, tickets).
Mentionner : FastAPI unique, clients = interface web / Telegram.

## Slide 4 — Ce qui a été réalisé (preuves)
- Corpus fictif SAN : 13 PDF, 100 chunks.
- Retrieval mesuré : Recall@5 0,919 / nDCG@5 0,767 / MRR@10 0,726 (reranker) sur 46 questions annotées.
- Génération : réponses avec citations vérifiées contre les pages autorisées.
- **Validation humaine** : interrupt LangGraph — 0 ticket sans approbation (tests).
- Sécurité : auth, RBAC, ACL documentaire, anti-injection, audit log — 29/29 tests.
- Démo live : 4 scénarios (`demo_check.py`).

## Slide 5 — Évaluation & limites mesurées
- Tableau : sans reranker / mmarco / v2-m3 (Recall, nDCG, MRR, latence — v2-m3 écarté : 82 s/question sur CPU).
- Limites honnêtes : corpus fictif, LLM 3B (petit), Qdrant local mono-process, checkpointer en mémoire, éval génération partielle (2/23).

## Slide 6 — Choix techniques & compromis
- Qdrant conservé (PGVector envisagé — à arbitrer avec l'encadrant).
- Ollama local qwen2.5vl:3b : zéro coût, VLM, mais lent sur CPU → keep_alive + préchargement (÷3 sur la génération).
- Reranker mmarco multilingue vs v2-m3 : latence CPU décisive.
- Fine-tuning reranker prévu sur Colab (données prêtes, sans fuite train/test).

## Slide 7 — Déploiement & suite
- Fait : API FastAPI, interface web, bot Telegram texte (restreint à un user id), checkpointer persistant, tokens hachés, MLflow (4 runs d'éval), `/api/metrics`, Dockerfile + compose (validés, non démarrés).
- Suite : démarrage Docker réel, store MLflow serveur, vocal/vidéo Telegram (whisper/Piper), Streamlit rebranché.

## Slide 8 — Conclusion
MaintiDoc démontre une boucle RAG agentique **sûre par construction** :
preuves sourcées, actions humaines validées, accès filtrés dès la recherche.
Prochaine étape : industrialisation (persistance, observabilité, corpus réel).
