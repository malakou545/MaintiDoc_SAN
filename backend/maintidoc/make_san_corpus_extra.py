"""Corpus SAN complémentaire : bonnes pratiques, journal d'interventions,
licences/options — vise à porter le total au-delà de 100 chunks."""
from pathlib import Path

import pymupdf

from .make_san_corpus import CORPUS, MARK, _page


def build_bonnes_pratiques():
    topics = [
        ("Alimentation et onduleur", [
            "La baie doit etre alimentee via un onduleur protege.",
            "Verifier mensuellement l'etat de l'onduleur amont.",
            "Ne jamais partager la prise avec des charges inductives.",
            "Tester le basculement onduleur une fois par an.",
            "Documenter toute coupure brutale meme de quelques secondes.",
        ]),
        ("Climatisation et flux d'air", [
            "Temperature ambiante cible : 18-27 C, humidite 40-60 %.",
            "Respecter le flux front-to-back, aucune obstruction.",
            "Nettoyer les filtres a air selon la procedure PROC-12.",
            "Verifier les seuils SAN-E091/E092 sur les sondes.",
            "Une surchauffe repetee degrade la duree de vie des disques.",
        ]),
        ("Cablage Fibre Channel", [
            "Utiliser des cables LC optiques ou DAC testes.",
            "Verifier les LED NET : vert = lien nominal.",
            "Eviter les boucles de cables pres des ventilateurs.",
            "Documenter tout remplacement de cable LC ou SFP.",
            "Une liaison degradee (LED orange) doit etre traitee sous 48 h.",
        ]),
        ("Gestion des hotes", [
            "Chaque hote doit avoir deux chemins FC (deux switches).",
            "Verifier les masquages LUN apres toute modification.",
            "Ne jamais presenter le meme LUN a deux hotes sans cluster.",
            "Tester les chemins apres chaque intervention sur le reseau.",
            "Les multipath doivent etre verifies avant mise en prod.",
        ]),
        ("Sauvegardes et snapshots", [
            "Planifier les snapshots selon la politique de retention.",
            "Tester la restauration trimestriellement sur LUN de test.",
            "Verifier l'espace disponible avant chaque snapshot.",
            "Une restauration en prod est une decision de changement.",
            "Documenter chaque test de restauration realise.",
        ]),
        ("Acces et securite", [
            "Comptes administrateurs individuels, jamais partages.",
            "Rotater les mots de passe tous les 90 jours.",
            "Restreindre l'acces reseau a l'interface de management.",
            "Journaliser toute session d'administration.",
            "Appliquer le moindre privilege sur les roles de la baie.",
        ]),
        ("Documentation et traçabilite", [
            "Chaque intervention doit avoir un ticket associe.",
            "Noter les codes SAN-E/W observes avant et apres action.",
            "Archiver les exports du journal d'evenements 12 mois.",
            "Mettre a jour le plan d'implantation apres modification.",
            "La traçabilite prime sur la rapidite d'intervention.",
        ]),
        ("Gestion des stocks", [
            "Maintenir un disque de rechange par type utilise.",
            "Verifier la compatibilite des pieces de rechange.",
            "Stocker les modules dans un environnement sec.",
            "Controler les dates de peremption des batteries.",
            "Commander les pieces critiques 4 semaines a l'avance.",
        ]),
    ]
    doc = pymupdf.open()
    for title, lines in topics:
        _page(doc, f"BONNES PRATIQUES — {title}", [MARK] + lines +
              ["", "Voir aussi les procedures PROC-01 a PROC-15."])
    doc.save(CORPUS / "bonnes_pratiques_exploitation_vx5000.pdf")


def build_journal_interventions():
    entries = [
        ("2026-01-12", "tech1", "Verification mensuelle", "aucun code, temperatures OK"),
        ("2026-02-10", "tech2", "Nettoyage filtres", "filtres remplaces, PROC-12"),
        ("2026-03-08", "tech1", "Test bascule controleur", "bascule 22 s, aucun impact hote"),
        ("2026-04-15", "tech2", "Remplacement ventilateur 2", "SAN-E041 resolu"),
        ("2026-05-20", "tech1", "Mise a jour firmware B", "8.1.1 -> 8.1.2 controleur B"),
        ("2026-06-05", "tech2", "Mise a jour firmware A", "8.1.1 -> 8.1.2 controleur A"),
        ("2026-07-11", "tech1", "Verification trimestrielle", "aucun evenement critique"),
        ("2026-08-19", "tech2", "Test restauration snapshot", "OK sur LUN test"),
        ("2026-09-21", "tech2", "Verification cordon alim 1", "cordon remplace, INT-0004"),
        ("2026-10-14", "tech1", "Bascule A->B SAN-E410", "controle slot 0, INT-0001"),
        ("2026-11-02", "tech2", "Hot-swap disque slot 7", "rebuild OK, INT-0002"),
        ("2026-12-10", "tech1", "Remplacement ventilateur 3", "SAN-E102, en cours INT-0003"),
    ]
    doc = pymupdf.open()
    for i in range(0, len(entries), 4):
        chunk = entries[i:i + 4]
        rows = [["Date", "Technicien", "Intervention", "Resultat"]] + [list(e) for e in chunk]
        page = doc.new_page(width=595, height=842)
        page.insert_text((50, 55), "JOURNAL D'INTERVENTIONS VX-5000 (fictif)", fontsize=13, fontname="hebo")
        page.insert_text((50, 70), MARK, fontsize=7, fontname="helv")
        y = 100
        for r, row in enumerate(rows):
            for c, cell in enumerate(row):
                page.insert_text((50 + c * 130, y + r * 30), str(cell)[:38],
                                 fontsize=8, fontname="helv")
        doc[-1].draw_rect(pymupdf.Rect(45, 85, 555, 85 + 30 * len(rows)))
    doc.save(CORPUS / "journal_interventions_vx5000.pdf")


def build_licences():
    doc = pymupdf.open()
    _page(doc, "LICENCES ET OPTIONS — VX-5000", [
        "Fonctions de base (incluses) :",
        "- 2 controleurs actifs/actifs, 12 emplacements disques.",
        "- RAID 0/1/5/6/10, snapshots locaux, masquage LUN.",
        "- Journal d'evenements et interface web d'administration.",
        "",
        "Options sous licence :",
        "- VX-REPL : replication synchrone vers site distant.",
        "- VX-SNAP+ : snapshots avances et planification fine.",
        "- VX-CRYPTO : chiffrement at-rest des LUN.",
        "- VX-PERF : analyse de performance et rapports SLA.",
        "",
        "Regles : une option non licenciee renvoie SAN-E150 a la",
        "creation de snapshot ou SAN-E160 en replication.",
    ])
    _page(doc, "LICENCES — TABLEAU DES OPTIONS", [
        "Option      | Fonction                     | Code si absente",
        "VX-REPL     | Replication synchrone        | SAN-E160",
        "VX-SNAP+    | Snapshots avances            | SAN-E150",
        "VX-CRYPTO   | Chiffrement at-rest          | SAN-E150",
        "VX-PERF     | Rapports SLA                | aucun code",
        "",
        "Le renouvellement des licences est annuel. Conserver les",
        "cles de licence dans le coffre de l'administrateur.",
    ])
    _page(doc, "LICENCES — PROCEDURE D'ACTIVATION", [
        "1. Recuperer la cle de licence auprès de l'editeur.",
        "2. Executer 'license install <cle>' sur le controleur actif.",
        "3. Verifier avec 'show licenses' que l'option est ACTIVE.",
        "4. Redemarrer le service concerne si demande par la licence.",
        "5. Documenter l'activation dans le journal de maintenance.",
    ])
    _page(doc, "LICENCES — DEPANNAGE", [
        "Cle refusee : verifier la saisie et le modele VX-5000.",
        "Option inactive apres install : relire 'show licenses'.",
        "Perte de licence : contacter le support avec le serial.",
        "Ne jamais partager les cles entre sites de production.",
    ])
    doc.save(CORPUS / "licences_et_options_vx5000.pdf")


def main():
    build_bonnes_pratiques()
    build_journal_interventions()
    build_licences()
    for f in sorted(CORPUS.glob("*.pdf")):
        print("PDF:", f.name)


if __name__ == "__main__":
    main()
