"""Génère une notice médicale de démonstration (PDF) pour tester le thème santé."""
from pathlib import Path

import pymupdf

OUT = Path(__file__).resolve().parents[2] / "notice_medicale_demo.pdf"

TEXTS = [
    ("NOTICE DEMO — PARACETAMOL 500 mg (document fictif)", [
        "Indications : traitement symptomatique de la douleur et de la fievre.",
        "Contre-indications : hypersensibilite au paracetamol ; insuffisance hepatique severe.",
        "Posologie habituelle adulte : 1 a 3 g par jour, en 3 prises, sans depasser",
        "4 g par 24 h. Respecter un intervalle d'au moins 4 h entre deux prises.",
        "Precautions : deconseille chez l'enfant de moins de 15 kg hors avis medical ;",
        "surveillance renale recommandee en cas d'insuffisance renale.",
        "Effets indifferents frequents : eruption cutanee, nausees rares.",
        "En cas de surdosage : consulter immediatement un medecin ou un centre",
        "antipoison. Ne jamais depasser la dose maximale quotidienne.",
    ]),
    ("NOTICE DEMO — PAGE 2 (document fictif)", [
        "Interactions : alcohol chronique potentialise la hepatotoxicite.",
        "Grossesse : utiliser la dose minimale efficace pendant la duree la plus",
        "courte possible ; demander avis a un professionnel de sante.",
        "Conservation : a temperature ambiante, hors de portee des enfants.",
        "Cette notice est un document de demonstration sans valeur clinique.",
    ]),
]

doc = pymupdf.open()
for title, lines in TEXTS:
    page = doc.new_page(width=595, height=842)
    y = 80
    page.insert_text((60, y), title, fontsize=14, fontname="helv")
    y += 40
    for line in lines:
        page.insert_text((60, y), line, fontsize=11, fontname="helv")
        y += 22
    page.insert_text((60, 800), "MaintiDoc demo medicale — ne pas utiliser en pratique.",
                     fontsize=9, fontname="helv")
doc.save(OUT)
print("PDF genere :", OUT)
