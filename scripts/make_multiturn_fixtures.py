"""The fixtures of the multi-turn document journeys (evals/office_edit/multiturn.json), written once and kept.

    .venv/bin/python -I scripts/make_multiturn_fixtures.py

* ``ventes_mensuelles_2026.xlsx``: one sheet « Ventes », months in A2:A13, two channels (Boutique, En ligne) as
  plain numbers, no total, no format, no chart: what the journey adds is all measurable.
* ``contrat_prestation.docx``: a short service contract with a title (style Title, not bold, left aligned), four
  articles (Heading 1), a price table, a header and a footer, and 12 deliberate spelling / agreement mistakes
  (``TYPOS``: wrong form -> right form, read by the bench)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "evals/office_edit/fixtures"
MONTHS = ["Janvier", "Février", "Mars", "Avril", "Mai", "Juin", "Juillet", "Août", "Septembre", "Octobre",
          "Novembre", "Décembre"]  # fmt: skip
SHOP = [12400, 11800, 13950, 14200, 15100, 16800, 18250, 17400, 14900, 15600, 17200, 21900]
ONLINE = [8300, 7900, 9100, 9800, 10400, 11200, 12100, 11800, 10300, 11000, 13400, 17800]
# wrong form as written in the fixture -> the right form (the bench counts both)
TYPOS = {
    "s'engage a réaliser": "s'engage à réaliser", "les prestation décrites": "les prestations décrites",
    "dévelopement": "développement", "conformement": "conformément", "a compter du": "à compter du",
    "renouvellable": "renouvelable", "sont payable": "sont payables", "un délais de": "un délai de",
    "Chaque parties": "Chaque partie", "informations confidentiel ": "informations confidentielles ",
    "aquisition": "acquisition", "néccessaire": "nécessaire",
}  # fmt: skip


def xlsx() -> Path:
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "Ventes"
    ws.append(["Mois", "Boutique", "En ligne"])
    for m, a, b in zip(MONTHS, SHOP, ONLINE, strict=True):
        ws.append([m, a, b])
    ws.column_dimensions["A"].width = 14
    p = OUT / "ventes_mensuelles_2026.xlsx"
    wb.save(p)
    return p


def docx() -> Path:
    from docx import Document

    d = Document()
    d.sections[0].header.paragraphs[0].text = "Société Verrier & Fils — document contractuel"
    d.sections[0].footer.paragraphs[0].text = "Contrat n° 2026-114 — confidentiel"
    d.add_paragraph("Contrat de prestation de services", style="Title")
    d.add_paragraph("Entre la société Verrier & Fils, ci-après « le client », et la société Atelier Numérique, "
                    "ci-après « le prestataire ».")
    d.add_heading("Article 1 – Objet", level=1)
    d.add_paragraph("Le prestataire s'engage a réaliser les prestation décrites ci-dessous : le dévelopement d'un "
                    "site de vente en ligne, conformement au cahier des charges annexé.")
    d.add_heading("Article 2 – Durée", level=1)
    d.add_paragraph("Le présent contrat prend effet a compter du 1er février 2027 pour une durée de douze mois, "
                    "renouvellable par accord écrit des deux parties.")
    d.add_heading("Article 3 – Prix et paiement", level=1)
    d.add_paragraph("Les prix sont indiqués dans le tableau suivant. Les factures sont payable dans un délais de "
                    "30 jours à réception.")
    t = d.add_table(rows=1, cols=2)
    t.style = "Table Grid"
    t.rows[0].cells[0].text, t.rows[0].cells[1].text = "Prestation", "Prix HT"
    for a, b in (("Conception et maquettes", "6 500 €"), ("Développement du site", "18 000 €"),
                 ("Maintenance annuelle", "3 200 €")):  # fmt: skip
        r = t.add_row().cells
        r[0].text, r[1].text = a, b
    d.add_heading("Article 4 – Confidentialité", level=1)
    d.add_paragraph("Chaque parties s'engage à garder les informations confidentiel échangées pendant le contrat, "
                    "y compris après l'aquisition éventuelle de l'une des sociétés, sauf accord néccessaire de "
                    "l'autre partie.")
    p = OUT / "contrat_prestation.docx"
    d.save(p)
    return p


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    for f in (xlsx(), docx()):
        print(f.relative_to(ROOT), f.stat().st_size)
