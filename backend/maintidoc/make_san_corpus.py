"""Génère le corpus SAN fictif de test (baie VX-5000) — DOCUMENTS FICTIFS.

Produit 3 PDF dans backend/data/corpus/ :
  1. manuel_exploitation_vx5000.pdf   — architecture, LED, codes erreur, procédures
  2. guide_maintenance_vx5000.pdf     — périodicités, checklists, remplacements
  3. depannage_vx5000.pdf             — codes erreur, LED, arbre de décision

Le schéma d'architecture est une image PNG générée par PIL et insérée dans le
PDF pour alimenter la branche de recherche visuelle CLIP.
"""
from pathlib import Path

import pymupdf
from PIL import Image, ImageDraw

CORPUS = Path(__file__).resolve().parents[1] / "data" / "corpus"
MARK = "DOCUMENT FICTIF — corpus de test MaintiDoc, sans valeur réelle"


def _diagram_png() -> bytes:
    """Schéma simple : hotes -> switches FC -> contrôleurs -> shelf disques."""
    img = Image.new("RGB", (720, 380), "white")
    d = ImageDraw.Draw(img)
    boxes = [
        (30, 150, "Hotes SAN", "2 serveurs + 1 station admin"),
        (230, 150, "Switches FC", "2 switches 16 Gb/s"),
        (430, 60, "Controleur A", "VX-5000 slot 0"),
        (430, 220, "Controleur B", "VX-5000 slot 1"),
        (600, 140, "Shelf disques", "12 disques 10k SAS"),
    ]
    for x, y, title, sub in boxes:
        d.rectangle([x, y, x + 160, y + 70], outline="black", width=2)
        d.text((x + 8, y + 8), title, fill="black")
        d.text((x + 8, y + 34), sub, fill="black")
    for x1, y1 in [(190, 185), (390, 95), (390, 255), (590, 175)]:
        pass
    # flèches approximatives
    d.line([190, 185, 230, 185], fill="black", width=3)
    d.line([390, 185, 430, 95], fill="black", width=3)
    d.line([390, 185, 430, 255], fill="black", width=3)
    d.line([590, 95, 600, 175], fill="black", width=3)
    d.line([590, 255, 600, 205], fill="black", width=3)
    d.text((30, 20), "Architecture SAN VX-5000 (schema fictif)", fill="black")
    import io
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _page(doc, title, lines, footer=MARK):
    page = doc.new_page(width=595, height=842)
    y = 60
    page.insert_text((50, y), title, fontsize=13, fontname="hebo")
    page.insert_text((50, y + 16), footer, fontsize=7, fontname="helv")
    y += 40
    for line in lines:
        if isinstance(line, tuple):  # (texte, taille)
            page.insert_text((50, y), line[0], fontsize=line[1], fontname="helv")
        else:
            page.insert_text((50, y), line, fontsize=9.5, fontname="helv")
        y += 14 if isinstance(line, tuple) else 15
    page.insert_text((50, 810), "MaintiDoc corpus SAN fictif", fontsize=8, fontname="helv")
    return page


def _table(page, x, y, rows, col_w, row_h=14, fontsize=8):
    """Dessine un tableau simple (lignes + texte) detectable par find_tables."""
    ncol = len(rows[0])
    width = sum(col_w)
    page.draw_rect(pymupdf.Rect(x, y, x + width, y + row_h * len(rows)))
    for r, row in enumerate(rows):
        for c, cell in enumerate(row):
            cx = x + sum(col_w[:c])
            cy = y + r * row_h
            page.draw_line((cx, cy), (cx + width, cy))
            page.draw_line((cx, cy), (cx, cy + row_h))
            page.insert_text((cx + 3, cy + row_h - 5), str(cell),
                             fontsize=fontsize, fontname="helv")
    page.draw_line((x, y + row_h * len(rows)), (x + width, y + row_h * len(rows)))
    for c in range(1, ncol):
        cx = x + sum(col_w[:c])
        page.draw_line((cx, y), (cx, y + row_h * len(rows)))


def build_manual_exploitation():
    doc = pymupdf.open()
    _page(doc, "MANUEL D'EXPLOITATION — BAIE SAN VX-5000", [
        "1. PRESENTATION",
        "La baie SAN VX-5000 (fiction) est un systeme de stockage en reseau",
        "SAN (Storage Area Network) destinee aux environnements critiques.",
        "Capacite : 12 emplacements disques 10k SAS, 2 controleurs actifs/actifs,",
        "2 ports Fibre Channel 16 Gb/s par controleur, 2 alimentations redondantes,",
        "6 ventilateurs redondants. Configuration RAID matérielle (0,1,5,6,10).",
        "",
        "2. COMPOSANTS PRINCIPAUX",
        "- Controleurs A et B (slots 0 et 1) : actifs en permanence, bascule",
        "  automatique en moins de 30 s en cas de defaillance.",
        "- Shelf disques : 12 baies 2,5 pouces, remplacement a chaud possible",
        "  sans interruption de service (hot-swap).",
        "- Switches FC : 2 switches pour la redondance des chemins hote.",
        "- LUN : volumes logiques presentés aux hotes via masquage par controleur.",
        "",
        "3. VOYANTS LED — FACE AVANT",
        ("LED", 9),
        "PWR  : vert fixe = alimentation OK ; orange = surchauffe ou defaillance",
        "STAT : vert fixe = fonctionnement normal ; clignotant = initialisation",
        "      ou bascule controleur en cours ; rouge = defaillance majeure",
        "DISK : vert = disque sain ; orange = reconstruction RAID en cours ;",
        "      rouge = disque en defaillance",
        "NET  : vert = lien FC actif ; orange = liaison degradee ; eteint = pas de lien",
        "",
        "4. PROCEDURES DE BASE",
        "- Allumer : verifier alimentations, attendre 3 min, verifier STAT vert.",
        "- Arreter proprement : utiliser la commande d'arret gracieuse de la CLI",
        "  (jamais l'interruption brutale des deux alimentations).",
        "- Consulter les evenements : CLI 'show events' ou interface web d'admin.",
    ])
    # Page 2 : schéma + tableau codes erreur
    page = doc.new_page(width=595, height=842)
    page.insert_text((50, 55), "5. SCHEMA D'ARCHITECTURE", fontsize=13, fontname="hebo")
    page.insert_text((50, 70), MARK, fontsize=7, fontname="helv")
    rect = page.rect
    page.insert_image(pymupdf.Rect(60, 95, 60 + 475, 95 + 250),
                      stream=_diagram_png())
    y = 370
    page.insert_text((50, y), "6. CODES ERREUR COURANTS (extrait)", fontsize=11,
                     fontname="hebo")
    _table(page, 50, y + 15,
           [["Code", "Signification", "Action"],
            ["SAN-E101", "Alimentation A perdue", "Verifier cordon et disjoncteur"],
            ["SAN-E102", "Ventilateur 3 en defaillance", "Remplacer ventilateur"],
            ["SAN-E210", "Disque slot 7 hors service", "Remplacer disque a chaud"],
            ["SAN-W305", "Temperature baie > 40 C", "Verifier ventilation clim"],
            ["SAN-E410", "Bascule controleur A->B", "Controler materiel slot 0"]],
           col_w=[80, 220, 175])
    doc.save(CORPUS / "manuel_exploitation_vx5000.pdf")


def build_guide_maintenance():
    doc = pymupdf.open()
    _page(doc, "GUIDE DE MAINTENANCE PREVENTIVE — VX-5000", [
        "1. PERIODICITES",
        ("Frequence", 9),
        "Hebdomadaire : inspection visuelle LED, ecoute ventilateurs,",
        "  verification evenements critiques dans la CLI.",
        "Mensuel : nettoyage filtres a air, verification temperatures",
        "  (doivent rester < 35 C en fonctionnement normal).",
        "Trimestriel : test de bascule controleur planifie en fenetre",
        "  de maintenance, verification des sauvegardes.",
        "Annuel : remplacement preventif ventilateurs > 40 000 h,",
        "  mise a jour firmware controleurs et shelf.",
        "",
        "2. REMPLACEMENT A CHAUD D'UN DISQUE",
        "1. Identifier le slot via 'show disks' (etat FAILED ou PREDICT).",
        "2. Verifier qu'aucune reconstruction n'est deja en cours.",
        "3. Ouvrir la poignee, extraire le disque defaillant.",
        "4. Inserer le disque de rechange, attendre l'allumage automatique.",
        "5. Lancer la reconstruction : 'rebuild start slot <n>'.",
        "6. Suivre la progression : 'show rebuild' (compter ~2 h pour 600 Go).",
        "",
        "3. MISE A JOUR FIRMWARE",
        "- Toujours deux controleurs : mettre a jour le controleur B d'abord,",
        "  basculer, puis controleur A. Jamais les deux simultanement.",
        "- Verifier la compatibilite version/shelf avant application.",
        "- Conserver la version precedente pour retour arriere.",
        "",
        "4. CHECKLIST VISITE TECHNIQUE",
        "- [ ] LED PWR vert sur les 2 alimentations",
        "- [ ] Aucun code SAN-E non resolu dans 'show events'",
        "- [ ] Temperatures normees (< 35 C sonde 1, < 40 C sonde 2)",
        "- [ ] Reconstruction RAID terminee",
        "- [ ] Journal d'intervention mis a jour",
    ])
    doc.save(CORPUS / "guide_maintenance_vx5000.pdf")


def build_depannage():
    doc = pymupdf.open()
    _page(doc, "AIDE AU DEPANNAGE — VX-5000", [
        "1. ARBRE DE DECISION — PANNE HOTE",
        "Pas de LUN visible -> verifier chemin FC (NET LED) -> verifier",
        "masquage LUN sur le controleur -> verifier zone de host.",
        "Performances degradees -> verifier reconstruction RAID ->",
        "verifier erreurs CRC sur les ports FC -> saturer les files.",
        "",
        "2. TABLEAU DES CODES D'ERREUR (extrait)",
    ])
    page = doc[-1]
    _table(page, 50, 190,
           [["Code", "Priorite", "Cause probable", "Resolution"],
            ["SAN-E101", "Haute", "Alim A HS", "Remplacer alimentation"],
            ["SAN-E102", "Moyenne", "Ventilateur HS", "Remplacer en 48 h"],
            ["SAN-E210", "Haute", "Disque HS", "Hot-swap + rebuild"],
            ["SAN-W305", "Basse", "Surchauffe", "Ameliorer climatisation"],
            ["SAN-E410", "Critique", "Bascule A->B", "Analyser slot 0"],
            ["SAN-E501", "Critique", "Perte des 2 controleurs", "Appel support N2"]],
           col_w=[70, 60, 190, 175])
    _page(doc, "AIDE AU DEPANNAGE — VX-5000 (suite)", [
        "3. ETATS LED DE DIAGNOSTIC",
        "STAT orange fixe : mode maintenance, hotes en lecture seule.",
        "STAT rouge clignotant : POST en cours ou echec materiel.",
        "DISK orange : reconstruction en cours, ne pas extraire le disque.",
        "NET eteint sur les 2 ports : verifier cables LC et switch FC.",
        "",
        "4. CONTACTS ET ESCALADE",
        "- N1 : technicien site (hot-swap, ventilateurs, filtres).",
        "- N2 : support editeur (firmware, bascule controleur).",
        "- N3 : ingenierie (perte double controleur, corruption RAID).",
        "En cas de doute : ne jamais forcer l'arret, ouvrir un ticket.",
    ])
    doc.save(CORPUS / "depannage_vx5000.pdf")


def main():
    CORPUS.mkdir(parents=True, exist_ok=True)
    build_manual_exploitation()
    build_guide_maintenance()
    build_depannage()
    for f in sorted(CORPUS.glob("*.pdf")):
        print("PDF genere :", f.name)


if __name__ == "__main__":
    main()
