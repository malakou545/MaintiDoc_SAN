# Guide — fine-tuner le reranker sur Google Colab

## 1. Fichiers produits (déjà générés)

| Fichier | Contenu |
|---|---|
| `backend/eval/train.jsonl` | 159 paires (45 positives, 114 négatives difficiles) — 45 questions d'entraînement |
| `backend/eval/dev.jsonl` | 41 paires (11 positives, 30 négatives) — 11 questions de validation |
| `backend/eval/rerank_dev_pool.jsonl` | **Pool d'éval reranker** : ~30 vrais candidats retrieval par question de dev (gold garanti), généré par `build_rerank_eval_pool.py` — c'est CE fichier qui rend les métriques du notebook significatives (Recall@5 non trivial) |
| `notebooks/finetune_reranker.ipynb` | Notebook Colab : GPU check → deps → import → métriques avant → fine-tuning → métriques après → export zip |
| `backend/eval/build_finetune_data.py` | Script régénérant les JSONL depuis le corpus PDF fictif |

Format de chaque ligne : `{"question", "passage", "label", "qid", "kind"}`
(`label` 1 = pertinent, 0 = négatif ; `qid` = identifiant de la question ;
`kind` = code_erreur / procedure / composant / tableau / texte).

**Aucune question du jeu de test (`dataset.jsonl`, split `test`) ni paraphrase
n'apparaît dans train/dev** — vérifié par garde-fou dans le script et dans le
notebook (cellule 4 lève une erreur si une fuite est détectée).

Les négatifs sont « difficiles » : pages de documents voisins sur le même
sujet (PROC-07 vs PROC-08, codes SAN-E1xx voisins, fiches composants adjacentes,
mêmes tableaux à colonnes différentes).

## 2. Exécuter le notebook depuis Windsurf

Prérequis : extension **Colab** (Google) installée dans Windsurf/VS Code.

1. Ouvrir `notebooks/finetune_reranker.ipynb`.
2. En haut à droite de l'éditeur : **« Connect »** (ou icône Colab) → choisir
   un runtime **GPU** (Runtime > Change runtime type > T4 GPU si proposé).
3. Exécuter les cellules **dans l'ordre** (Ctrl+Enter ou « exécuter ») :
   - Cellule 1 : vérifie `torch.cuda.is_available()` → doit afficher un GPU.
   - Cellule 2 : installe `sentence-transformers` + `datasets` (compatible ST 3.x/5.x).
   - Cellule 3 : **`files.upload()` ouvre une boîte de dialogue** → sélectionner
     les **3 fichiers** : `train.jsonl`, `dev.jsonl`, `rerank_dev_pool.jsonl`.
     Alternative : déposer les 3 fichiers dans Google Drive
     (`MyDrive/maintidoc-ft/`) et décommenter les lignes Drive de la cellule.
   - Cellule 4 : charge les données + vérifie l'absence de fuite train/dev.
   - Cellule 5 : **évaluation AVANT** — affiche Recall@5 / nDCG@5 / MRR@10 sur dev.
   - Cellule 6 : fine-tuning (2 epochs, batch 16, ~quelques minutes sur T4).
   - Cellule 7 : **évaluation APRÈS** — comparer avec la cellule 5.
   - Cellule 8 : sauvegarde + **`files.download()` du zip**.
4. Dézipper `mmarco-ft-final.zip` dans `backend/models/mmarco-ft/`.

## 3. Évaluer le modèle fine-tuné en local (vrais chiffres retrieval)

```powershell
cd backend
python -m eval.run_eval --reranker local --reranker-model models/mmarco-ft-final --split all
```

Comparer avec les résultats existants :
- `eval/results_none_all.json` — sans reranker
- `eval/results_mmarco_all.json` — mmarco de base
- `eval/results_v2-m3_all.json` — bge-reranker-v2-m3

Le nouveau run écrit `eval/results_local_all.json`. **Seul ce run mesure le
retrieval réel sur les 100 chunks** — les métriques du notebook sont un proxy
sur des pools de ~4 passages par question (signal rapide, pas la métrique finale).

## 4. Pour ré-itérer

- Modifier `build_finetune_data.py` (ajouter des `Q()` dans TRAIN_QUESTIONS,
  ou ajuster le ratio négatifs) puis `python -m eval.build_finetune_data`.
- Régénérer le pool d'éval (nécessite Qdrant libre, hors run eval/gen) :
  `python -m eval.build_rerank_eval_pool --top 30`
- Changer les hyperparamètres dans la cellule 6 (epochs, batch_size, warmup).
