# Plan de fine-tuning du reranker — MaintiDoc (sans GPU local)

## Contexte

Le reranker actuel (`cross-encoder/mmarco-mMiniLMv2-L12-H384-v1`, 470 Mo)
est un modèle générique multilingue non entraîné sur le domaine SAN.
L'objectif : l'adapter aux paires (question, passage SAN) du corpus VX-5000
pour améliorer nDCG@5/MRR@10 mesurés par `eval/run_eval.py`.

Contrainte : PC sans GPU (16 Go RAM, CPU seul). Le fine-tuning d'un
cross-encoder ~110M paramètres est **irréaliste en local** (des heures par
epoch). Solution : **Google Colab** (GPU T4 gratuit) ou un notebook Kaggle.

## Dataset d'entraînement (à produire depuis eval/dataset.jsonl)

Pour chaque question annotée, générer des paires (question, passage) :

- **Positifs** : passages des `relevant` (document, page) → label 1
  (extraits via `page_texts` de retrieval, chunkés à ~512 tokens).
- **Négatifs durs** : top passages non pertinents remontés par la branche
  dense/RRF (ce sont les erreurs que le reranker doit apprendre à rejeter)
  → label 0.
- **Négatifs aléatoires** : passages hors-sujet du corpus → label 0.

Ratio conseillé : 1 positif / 3-5 négatifs. Avec ~40 questions → ~200
positifs, ~800-1000 paires. Suffisant pour un fine-tuning léger
(1-2 epochs, loss BCE sur le logit).

Format : CSV `sentence1` (question), `sentence2` (passage), `score`
(0/1) — compatible `sentence_transformers.CrossEncoderTrainer`.

## Procédure Colab (T4, ~30-60 min)

```python
# 1. Pousser dataset.csv sur Drive ou GitHub
# 2. Installer : pip install sentence-transformers datasets
from sentence_transformers import CrossEncoder, CrossEncoderTrainer
from sentence_transformers.cross_encoder.evaluation import (
    BinaryClassificationEvaluator)
import pandas as pd

df = pd.read_csv("dataset.csv")
model = CrossEncoder("cross-encoder/mmarco-mMiniLMv2-L12-H384-v1")

train_examples = [InputExample(texts=[r.sentence1, r.sentence2],
                               label=float(r.score)) for r in df.itertuples()]
# split 90/10, CrossEncoderTrainer(epochs=2, batch_size=16,
#   warmup_steps=100, eval_steps=50, save_steps=50)
# modèle sauvegardé -> HuggingFace Hub ou Drive
```

Points d'attention :
- `bf16=True` sur T4, `per_device_train_batch_size=16` max (16 Go VRAM).
- Évaluer avec `BinaryClassificationEvaluator` sur le split dev.
- Exporter en `model.safetensors` + configs → dépôt HF privé ou dossier
  `models/bge-reranker-san` dans le projet.

## Intégration dans MaintiDoc

```bash
# .env backend
RERANKER_MODEL=./models/bge-reranker-san   # chemin local HF
# ou RERANKER_MODEL=<user>/bge-reranker-san-v1 si publié sur le Hub
```

`CrossEncoder` charge un chemin local sans modification de code.

## Protocole de comparaison (honnête)

1. Split **test** du dataset jamais utilisé pour le fine-tuning.
2. Mesurer avec `python -m eval.run_eval --reranker <modele>` :
   - baseline actuelle : mmarco (Recall@5 0,919 / nDCG@5 0,767 / MRR@10 0,726)
   - v2-m3 : en cours de mesure
   - fine-tuné : même commande après export
3. Critères de succès proposés : nDCG@5 +≥0,03 **et** MRR@10 +≥0,02
   sur le split test, sans régression Recall@5 > 0,02.
4. Si le fine-tuné ne bat pas la baseline → ne pas l'adopter (documenter).

## Risques

- **Sur-apprentissage** : 40 questions seulement → le modèle peut
  mémoriser les formulations. Mitigation : data augmentation (paraphrases
  des questions, dropout de négatifs), et split strict dev/test.
- **Distribution** : le corpus est fictif ; le fine-tuné peut ne pas
  transférer au vrai manuel SAN. Prévoir ré-entraînement sur le corpus réel.
- **Coût** : gratuit sur Colab mais sessions limitées (~12 h) ; sauvegarder
  les checkpoints sur Drive.
