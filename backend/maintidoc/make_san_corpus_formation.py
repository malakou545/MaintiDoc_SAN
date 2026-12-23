"""Module de formation VX-5000 — complète le corpus au-delà de 100 chunks."""
from .make_san_corpus import CORPUS, MARK, _page

MODULES = [
    ("Module 1 - Architecture SAN", [
        "Comprendre la difference SAN/NAS/DAS.",
        "Identifier controleurs, shelves, switches FC, hotes.",
        "Lire un plan d'implantation de baie VX-5000.",
        "Expliquer les roles ACTIF et STANDBY.",
    ]),
    ("Module 2 - Composants et LED", [
        "Identifier chaque voyant LED face avant.",
        "Interpreter STAT, DISK, NET, PWR.",
        "Associer un code couleur a une action.",
        "Utiliser la commande show system pour le diagnostic.",
    ]),
    ("Module 3 - RAID et LUN", [
        "Expliquer RAID 0/1/5/6/10.",
        "Decrire la reconstruction apres hot-swap.",
        "Expliquer le masquage LUN par zone FC.",
        "Identifier un etat degraded.",
    ]),
    ("Module 4 - Procedures critiques", [
        "Realiser un arret propre (PROC-13).",
        "Effectuer un hot-swap disque (PROC-02).",
        "Gerer une bascule controleur (PROC-03).",
        "Documenter chaque intervention.",
    ]),
    ("Module 5 - Depannage", [
        "Utiliser le catalogue des codes SAN-E/W.",
        "Appliquer l'arbre de decision panne hote.",
        "Savoir quand escalader vers N2 ou N3.",
        "Exporter le journal d'evenements.",
    ]),
    ("Module 6 - Evaluation", [
        "QCM sur les codes erreur frequents.",
        "Mise en situation remplacement disque.",
        "Revision des procedures PROC-01 a PROC-15.",
        "Passation vers le niveau superieur.",
    ]),
]


def main():
    import pymupdf
    doc = pymupdf.open()
    for title, lines in MODULES:
        _page(doc, "FORMATION VX-5000 — " + title,
              [MARK] + [f"{i+1}. {l}" for i, l in enumerate(lines)] +
              ["Support pedagogique MaintiDoc."])
    doc.save(CORPUS / "formation_vx5000.pdf")
    print("PDF: formation_vx5000.pdf")


if __name__ == "__main__":
    main()
