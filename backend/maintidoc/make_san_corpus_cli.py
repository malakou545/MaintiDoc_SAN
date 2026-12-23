"""Référence CLI VX-5000 — pages de commandes pour atteindre ≥100 chunks."""
from .make_san_corpus import CORPUS, MARK, _page

COMMANDS = [
    ("show system", "Version firmware, uptime, etat global de la baie."),
    ("show controllers", "Role ACTIF/STANDBY, etat santé, temperature."),
    ("show disks", "Etat de chaque emplacement : ONLINE, FAILED, PREDICTIVE."),
    ("show rebuild", "Progression et debit de la reconstruction RAID."),
    ("show fc-hosts", "Hotes FC visibles et leur etat de masquage."),
    ("show fc-ports", "Debit, erreurs CRC et compteurs par port FC."),
    ("show lun performance", "Latence et debit par LUN."),
    ("show snapshots", "Liste des snapshots et leur etat."),
    ("show events", "Journal d'evenements filtrable par code SAN-E/W."),
    ("show environment", "Temperatures et etat des sondes."),
    ("show power", "Etat des alimentations et redondance."),
    ("show fans", "Vitesse RPM et etat de chaque ventilateur."),
    ("show licenses", "Options actives et expirees."),
    ("show management", "Configuration IP et acces web."),
    ("rebuild start slot <n>", "Lance la reconstruction d'un disque slot."),
    ("rebuild stop slot <n>", "Interrompt une reconstruction en cours."),
    ("failover test", "Declenche une bascule controleur de test."),
    ("failover back", "Revient au controleur initial apres test."),
    ("firmware upgrade <package>", "Applique une mise a jour firmware."),
    ("firmware downgrade <package>", "Revient a la version precedente."),
    ("license install <cle>", "Active une option sous licence."),
    ("shutdown prepare", "Draine les hotes avant arret."),
    ("shutdown poweroff", "Arrete proprement la baie."),
]


def main():
    doc = __import__('pymupdf').open()
    for i in range(0, len(COMMANDS), 4):
        chunk = COMMANDS[i:i + 4]
        page = doc.new_page(width=595, height=842)
        title = f"REFERENCE CLI VX-5000 — commandes {i // 4 + 1}"
        page.insert_text((50, 55), title, fontsize=13, fontname="hebo")
        page.insert_text((50, 70), MARK, fontsize=7, fontname="helv")
        y = 100
        for cmd, desc in chunk:
            page.insert_text((50, y), cmd, fontsize=10, fontname="hebo")
            page.insert_text((50, y + 14), desc, fontsize=9, fontname="helv")
            y += 42
        page.insert_text((50, 800), "Executer 'help <commande>' pour le detail.",
                         fontsize=8, fontname="helv")
    doc.save(CORPUS / "reference_cli_vx5000.pdf")
    print("PDF: reference_cli_vx5000.pdf")


if __name__ == "__main__":
    main()
