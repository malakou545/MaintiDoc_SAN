# VALIDATION.md — Correction humaine des réponses générées

**Méthode** : correction assistée par IA, réponses tronquées à 300 caractères.
Chaque question du dataset (46) a été notée manuellement dans
`backend/eval/corrections_a_remplir.csv` (colonnes `verdict` et `type_erreur`).

Verdicts : `juste` / `partielle` / `fausse` / `non évaluée`
(les 6 questions sans mots-clés — ambiguous, unanswerable, image, forbidden —
ne sont pas notables automatiquement et restent `non évaluée`).

## Résultats par split

| Split | n | juste | partielle | fausse | non évaluée | juste/(évaluées) | (juste+partielle)/(évaluées) |
|---|---|---|---|---|---|---|---|
| dev | 22 | 12 | 4 | 4 | 2 | **12/20 = 60 %** | 16/20 = 80 % |
| test | 24 | 6 | 2 | 12 | 4 | **6/20 = 30 %** | 8/20 = 40 % |
| **total** | **46** | **18** | **6** | **16** | **6** | **18/40 = 45 %** | **24/40 = 60 %** |

## Résultats par type de question

| Type | n | juste | partielle | fausse | non évaluée |
|---|---|---|---|---|---|
| text | 20 | 8 | 2 | 10 | 0 |
| table | 4 | 3 | 0 | 1 | 0 |
| error_code | 11 | 7 | 0 | 4 | 0 |
| procedure | 5 | 0 | 4 | 1 | 0 |

(d05, d18, t04, t10 partielles ; **t19 fausse** — « comment exporter le
journal d'événements ? »)
| ambiguous | 2 | 0 | 0 | 0 | 2 |
| unanswerable | 2 | 0 | 0 | 0 | 2 |
| image | 1 | 0 | 0 | 0 | 1 |
| forbidden | 1 | 0 | 0 | 0 | 1 |

## Analyse des erreurs

Répartition des `type_erreur` (16 réponses fausses + 6 partielles concernées) :

| Type d'erreur | Occurrences | Interprétation |
|---|---|---|
| à vérifier (recherche ou génération) | 16 | Impossible de trancher sans inspection manuelle si la faute vient du retrieval (mauvaise page) ou du LLM (réponse hors preuve) |
| routage | 3 | L'agent n'a pas orienté la demande vers le bon traitement (ex. question ambiguë non clarifiée, action non détectée) |
| génération | 2 | Preuves correctes mais réponse LLM erronée ou incomplète |
| routage + à vérifier | 1 | Cas combiné |

### Enseignements

1. **Écart dev/test important** : 60 % vs 30 % de réponses justes strictes.
   Le test est plus dur (davantage de questions `text` génériques et de
   `procedure`) — pas de sur-apprentissage mesurable à ce stade, mais
   l'écart doit être communiqué honnêtement.
2. **Procédures jamais justes** (0/5) : 4 partielles et 1 fausse (t19).
   Les réponses multi-étapes sont incomplètes ou erronées. Aucune cause
   n'est attribuée ici : la troncature à 300 caractères ne concerne que
   l'export des résultats d'évaluation (`run_gen_eval.py`), pas le
   pipeline de génération.
3. **Codes d'erreur corrects à 64 %** (7/11) : le corpus d'erreurs SAN-E…
   est bien indexé et exploité quand la bonne page est récupérée.
4. **Questions ambiguës/non répondables** : non évaluées ici, mais le
   mécanisme `needs_clarification` + nœud `clarify` a été vérifié en live
   (question de précision posée, plus de réponse halluciner — ex.
   « capitale de la France » → `needs_clarification`).
5. **16 erreurs « à vérifier »** : sans annotation fine (page attendue vs
   page récupérée), on ne peut pas isoler retrieval vs génération —
   limite de la correction assistée par IA à réponses tronquées.

## Cohérence avec les métriques automatiques

- `citations vérifiées` : **100 %** — les citations sont toujours des
  `(id, page)` présents dans les preuves ; cela ne garantit pas que la
  citation *soutient* l'affirmation (rappelé dans `uncertainties`).
