"""Construit train.jsonl / dev.jsonl pour le fine-tuning Colab du reranker.

Questions NOUVELLES (aucune reprise ni paraphrase de eval/dataset.jsonl).
Positif = page annotée ; négatifs durs = pages voisines du même document
et pages du document « confusable » (catalogue<->depannage, fiches<->fiches).
"""
from __future__ import annotations

import json
import random
from pathlib import Path

EVAL_DIR = Path(__file__).resolve().parent
random.seed(42)

# (qid, question, document, page_positive)
# Page map : voir commentaires en tête de chaque bloc.
QUESTIONS = [
    # --- manuel_exploitation (p1 composantes/LED, p2 schéma+codes) ---
    ("n001", "quel est le nombre de ports Fibre Channel par contrôleur ?",
     "manuel_exploitation_vx5000.pdf", 1),
    ("n002", "que signale le voyant NET éteint ?",
     "manuel_exploitation_vx5000.pdf", 1),
    ("n003", "que doit-on vérifier avant d'éteindre la baie ?",
     "manuel_exploitation_vx5000.pdf", 1),
    ("n004", "que montre le schéma d'architecture de la baie ?",
     "manuel_exploitation_vx5000.pdf", 2),
    ("n005", "quelle action pour le code SAN-E102 ?",
     "manuel_exploitation_vx5000.pdf", 2),
    ("n006", "que signifie SAN-E410 ?",
     "manuel_exploitation_vx5000.pdf", 2),
    ("n007", "quel code indique une surchauffe au-delà de 40 degrés ?",
     "manuel_exploitation_vx5000.pdf", 2),
    # --- guide_maintenance (p1) ---
    ("n008", "que contrôler lors de la visite mensuelle ?",
     "guide_maintenance_vx5000.pdf", 1),
    ("n009", "combien de temps dure environ une reconstruction de 600 Go ?",
     "guide_maintenance_vx5000.pdf", 1),
    ("n010", "peut-on mettre à jour les deux contrôleurs en même temps ?",
     "guide_maintenance_vx5000.pdf", 1),
    ("n011", "quels éléments sont dans la checklist de visite technique ?",
     "guide_maintenance_vx5000.pdf", 1),
    # --- depannage (p1 arbre+table, p2 LED+contacts) ---
    ("n012", "par quoi commencer si aucun LUN n'est visible côté hôte ?",
     "depannage_vx5000.pdf", 1),
    ("n013", "quel niveau de support pour une perte des deux contrôleurs ?",
     "depannage_vx5000.pdf", 1),
    ("n014", "que signifie STAT orange fixe en diagnostic ?",
     "depannage_vx5000.pdf", 2),
    ("n015", "que faire si NET est éteint sur les deux ports ?",
     "depannage_vx5000.pdf", 2),
    # --- catalogue codes erreur (5 pages, 12 codes/page) ---
    ("n016", "cause du code SAN-E003 ?",
     "catalogue_codes_erreur_vx5000.pdf", 1),
    ("n017", "action recommandée pour SAN-E021 ?",
     "catalogue_codes_erreur_vx5000.pdf", 1),
    ("n018", "priorité du code SAN-E052 ?",
     "catalogue_codes_erreur_vx5000.pdf", 2),
    ("n019", "que signifie SAN-E080 ?",
     "catalogue_codes_erreur_vx5000.pdf", 3),
    ("n020", "résolution pour SAN-E150 ?",
     "catalogue_codes_erreur_vx5000.pdf", 4),
    ("n021", "code pour une replication suspendue ?",
     "catalogue_codes_erreur_vx5000.pdf", 4),
    ("n022", "action pour SAN-E260 rebuild en échec ?",
     "catalogue_codes_erreur_vx5000.pdf", 5),
    ("n023", "priorité de SAN-E001 ?",
     "catalogue_codes_erreur_vx5000.pdf", 1),
    ("n024", "code pour ventilateur 4 sous le seuil RPM ?",
     "catalogue_codes_erreur_vx5000.pdf", 2),
    ("n025", "que faire pour SAN-E110 capteur humidité ?",
     "catalogue_codes_erreur_vx5000.pdf", 3),
    # --- fiches composants (16 pages) ---
    ("n026", "spécification du contrôleur B ?",
     "fiches_composants_vx5000.pdf", 2),
    ("n027", "combien d'emplacements dans le shelf disques 9 à 12 ?",
     "fiches_composants_vx5000.pdf", 5),
    ("n028", "type de l'alimentation 2 ?",
     "fiches_composants_vx5000.pdf", 7),
    ("n029", "emplacement du ventilateur 5 ?",
     "fiches_composants_vx5000.pdf", 12),
    ("n030", "rôle de la carte management ETH0 ?",
     "fiches_composants_vx5000.pdf", 14),
    ("n031", "poids et format du châssis VX-5000 ?",
     "fiches_composants_vx5000.pdf", 16),
    # --- procedures (15 pages) ---
    ("n032", "étapes du test PROC-01 post-installation ?",
     "procedures_maintenance_vx5000.pdf", 1),
    ("n033", "que vérifier avant de lancer un rebuild ?",
     "procedures_maintenance_vx5000.pdf", 2),
    ("n034", "étapes d'une bascule contrôleur planifiée ?",
     "procedures_maintenance_vx5000.pdf", 3),
    ("n035", "procédure de remplacement d'une nappe backplane ?",
     "procedures_maintenance_vx5000.pdf", 8),
    ("n036", "que faire en diagnostic performance LUN ?",
     "procedures_maintenance_vx5000.pdf", 9),
    ("n037", "étapes du nettoyage des filtres à air ?",
     "procedures_maintenance_vx5000.pdf", 12),
    ("n038", "comment drainer les hotes avant arrêt ?",
     "procedures_maintenance_vx5000.pdf", 13),
    # --- firmware ---
    ("n039", "version recommandée du contrôleur VX-5000-CTL ?",
     "firmware_compatibilite_vx5000.pdf", 1),
    ("n040", "règle de retour arrière firmware ?",
     "firmware_compatibilite_vx5000.pdf", 2),
    # --- glossaire ---
    ("n041", "définition de RAID ?",
     "glossaire_san_vx5000.pdf", 1),
    ("n042", "définition de snapshot ?",
     "glossaire_san_vx5000.pdf", 2),
    ("n043", "définition de masquage ?",
     "glossaire_san_vx5000.pdf", 2),
    # --- bonnes pratiques (8 pages) ---
    ("n044", "recommandation sur l'onduleur amont ?",
     "bonnes_pratiques_exploitation_vx5000.pdf", 1),
    ("n045", "température ambiante cible recommandée ?",
     "bonnes_pratiques_exploitation_vx5000.pdf", 2),
    ("n046", "règle de câblage Fibre Channel ?",
     "bonnes_pratiques_exploitation_vx5000.pdf", 3),
    ("n047", "fréquence de rotation des mots de passe admin ?",
     "bonnes_pratiques_exploitation_vx5000.pdf", 6),
    # --- journal interventions (3 pages) ---
    ("n048", "quelle intervention a été faite le 2026-10-14 ?",
     "journal_interventions_vx5000.pdf", 3),
    ("n049", "résultat du test de restauration snapshot ?",
     "journal_interventions_vx5000.pdf", 2),
    # --- licences (4 pages) ---
    ("n050", "que fait l'option VX-REPL ?",
     "licences_et_options_vx5000.pdf", 1),
    ("n051", "étapes d'activation d'une licence ?",
     "licences_et_options_vx5000.pdf", 3),
    # --- reference CLI (6 pages) ---
    ("n052", "à quoi sert la commande show rebuild ?",
     "reference_cli_vx5000.pdf", 2),
    ("n053", "syntaxe pour lancer une reconstruction ?",
     "reference_cli_vx5000.pdf", 5),
    ("n054", "commande pour voir les LUN et leur latence ?",
     "reference_cli_vx5000.pdf", 2),
    # --- formation (6 pages) ---
    ("n055", "que couvre le module 3 de la formation ?",
     "formation_vx5000.pdf", 3),
    ("n056", "sujet du module 5 de formation ?",
     "formation_vx5000.pdf", 5),
]

# Documents « confusables » pour les négatifs durs
SIBLING = {
    "catalogue_codes_erreur_vx5000.pdf": "depannage_vx5000.pdf",
    "depannage_vx5000.pdf": "catalogue_codes_erreur_vx5000.pdf",
    "fiches_composants_vx5000.pdf": "manuel_exploitation_vx5000.pdf",
    "procedures_maintenance_vx5000.pdf": "guide_maintenance_vx5000.pdf",
    "bonnes_pratiques_exploitation_vx5000.pdf": "guide_maintenance_vx5000.pdf",
    "licences_et_options_vx5000.pdf": "firmware_compatibilite_vx5000.pdf",
    "reference_cli_vx5000.pdf": "procedures_maintenance_vx5000.pdf",
    "formation_vx5000.pdf": "guide_maintenance_vx5000.pdf",
    "journal_interventions_vx5000.pdf": "licences_et_options_vx5000.pdf",
    "glossaire_san_vx5000.pdf": "manuel_exploitation_vx5000.pdf",
    "firmware_compatibilite_vx5000.pdf": "guide_maintenance_vx5000.pdf",
    "manuel_exploitation_vx5000.pdf": "depannage_vx5000.pdf",
    "guide_maintenance_vx5000.pdf": "procedures_maintenance_vx5000.pdf",
}


def page_texts() -> dict:
    """{(doc,page): texte} en parsant directement les PDF du corpus
    (indépendant de Qdrant — pas de verrou)."""
    from maintidoc.ingest import parse_pdf
    corpus = Path(__file__).resolve().parents[1] / 'data' / 'corpus'
    out: dict[tuple[str, int], list[str]] = {}
    for pdf in sorted(corpus.glob('*.pdf')):
        texts, tables, _ = parse_pdf(pdf.read_bytes(), pdf.name)
        for rec in texts + tables:
            key = (rec['document'], rec['page'])
            out.setdefault(key, []).append(rec['text'])
    return {k: '\n\n'.join(v)[:1600] for k, v in out.items()}


def pages_of(texts: dict, doc: str) -> list[int]:
    return sorted(p for (d, p) in texts if d == doc)


def build_pairs(texts: dict) -> list[dict]:
    pairs = []
    for qid, q, doc, page in QUESTIONS:
        pos = texts.get((doc, page))
        if not pos:
            print(f"!! page manquante {doc} p{page} pour {qid}")
            continue
        pairs.append({'question': q, 'passage': pos, 'label': 1,
                      'qid': qid, 'kind': 'pos'})
        # Négatifs durs : pages adjacentes du même doc (max 2)
        siblings = [p for p in pages_of(texts, doc) if p != page]
        near = sorted(siblings, key=lambda p: abs(p - page))[:2]
        for p in near:
            t = texts.get((doc, p))
            if t:
                pairs.append({'question': q, 'passage': t, 'label': 0,
                              'qid': qid, 'kind': 'neg_same_doc'})
        # Négatif confusable : 1 page du document frère
        sib_doc = SIBLING.get(doc)
        if sib_doc:
            sib_pages = pages_of(texts, sib_doc)
            if sib_pages:
                p = sib_pages[len(sib_pages) // 2]
                t = texts.get((sib_doc, p))
                if t:
                    pairs.append({'question': q, 'passage': t, 'label': 0,
                                  'qid': qid, 'kind': 'neg_sibling_doc'})
    return pairs


def main():
    texts = page_texts()
    pairs = build_pairs(texts)
    # Split par question (80/20) pour éviter la fuite train/dev
    qids = sorted({p['qid'] for p in pairs})
    random.shuffle(qids)
    dev_qids = set(qids[: max(1, len(qids) // 5)])
    train = [p for p in pairs if p['qid'] not in dev_qids]
    dev = [p for p in pairs if p['qid'] in dev_qids]
    for name, rows in (('train', train), ('dev', dev)):
        out = EVAL_DIR / f'{name}.jsonl'
        with out.open('w', encoding='utf-8') as f:
            for r in rows:
                f.write(json.dumps({k: r[k] for k in
                                    ('question', 'passage', 'label',
                                     'qid', 'kind')},
                                   ensure_ascii=False) + '\n')
        pos = sum(1 for r in rows if r['label'] == 1)
        print(f'{name}.jsonl: {len(rows)} paires ({pos} positifs, '
              f'{len(rows) - pos} négatifs) — {len(dev_qids) if name == "dev" else len(qids) - len(dev_qids)} questions')


if __name__ == '__main__':
    main()
