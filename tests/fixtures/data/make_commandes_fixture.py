"""The workbook of scripts/sheet_asks_eval.py: « commandes.xlsx », written the same way at each run.

Sheet « Commandes » (A1:H21): Date, Client, Région, Produit, Qté, Prix unitaire, Statut, Montant (= Qté × Prix
unitaire, a formula); row 21 repeats row 20 (a duplicate to remove). Sheet « Tarifs »: Produit, Tarif, Famille.

    .venv/bin/python tests/fixtures/data/make_commandes_fixture.py
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

HERE = Path(__file__).resolve().parent
HEAD = ["Date", "Client", "Région", "Produit", "Qté", "Prix unitaire", "Statut", "Montant"]
# (date, client, region, product, quantity, unit price, status)
ROWS = [
    ("2025-01-06", "Atelier Morel", "Nord", "Alpha", 12, 14.5, "Payée"),
    ("2025-01-14", "Brasserie Lune", "Sud", "Beta", 5, 31.0, "Payée"),
    ("2025-01-27", "Cycles Verdier", "Est", "Gamma", 8, 44.0, "En attente"),
    ("2025-02-03", "Atelier Morel", "Nord", "Beta", 15, 29.5, "Payée"),
    ("2025-02-11", "Domaine Faure", "Sud", "Alpha", 9, 13.0, "Payée"),
    ("2025-02-24", "Épicerie Blanc", "Est", "Beta", 11, 30.0, "En attente"),
    ("2025-03-04", "Brasserie Lune", "Nord", "Gamma", 6, 43.0, "Payée"),
    ("2025-03-17", "Cycles Verdier", "Sud", "Alpha", 20, 12.5, "Payée"),
    ("2025-03-28", "Domaine Faure", "Est", "Gamma", 7, 41.0, "Annulée"),
    ("2025-04-08", "Atelier Morel", "Nord", "Alpha", 4, 15.0, "Payée"),
    ("2025-04-15", "Épicerie Blanc", "Sud", "Beta", 13, 28.0, "Payée"),
    ("2025-04-29", "Brasserie Lune", "Ouest", "Gamma", 3, 45.0, "En attente"),
    ("2025-05-06", "Cycles Verdier", "Ouest", "Beta", 16, 29.0, "Payée"),
    ("2025-05-19", "Domaine Faure", "Nord", "Alpha", 25, 12.0, "Payée"),
    ("2025-05-27", "Atelier Morel", "Est", "Beta", 10, 30.5, "Payée"),
    ("2025-06-03", "Épicerie Blanc", "Ouest", "Alpha", 18, 13.5, "En attente"),
    ("2025-06-10", "Brasserie Lune", "Sud", "Gamma", 2, 46.0, "Payée"),
    ("2025-06-17", "Cycles Verdier", "Nord", "Beta", 14, 29.0, "Payée"),
    ("2025-06-24", "Domaine Faure", "Ouest", "Gamma", 9, 42.0, "Payée"),
    ("2025-06-24", "Domaine Faure", "Ouest", "Gamma", 9, 42.0, "Payée"),
]
TARIFS = [("Alpha", 14.0, "Standard"), ("Beta", 30.0, "Standard"), ("Gamma", 44.0, "Premium")]
NAME = "commandes.xlsx"


def records() -> list[dict]:
    """The rows as plain values (the truth of the evaluation, computed without Bird's reader)."""
    return [{"row": i + 2, "Date": d, "Client": c, "Région": r, "Produit": p, "Qté": q, "Prix unitaire": u,
             "Statut": s, "Montant": round(q * u, 2)} for i, (d, c, r, p, q, u, s) in enumerate(ROWS)]  # fmt: skip


def build(path: Path | None = None) -> Path:
    from openpyxl import Workbook
    from openpyxl.styles import Font

    path = path or HERE / NAME
    wb = Workbook()
    ws = wb.active
    ws.title = "Commandes"
    ws.append(HEAD)
    for c in ws[1]:
        c.font = Font(bold=True)
    for i, (d, c, r, p, q, u, s) in enumerate(ROWS):
        n = i + 2
        ws.append([dt.datetime.fromisoformat(d), c, r, p, q, u, s, f"=E{n}*F{n}"])
        ws.cell(n, 1).number_format = "DD/MM/YYYY"
    ws.column_dimensions["B"].width = 18
    tw = wb.create_sheet("Tarifs")
    tw.append(["Produit", "Tarif", "Famille"])
    for row in TARIFS:
        tw.append(list(row))
    wb.properties.creator = "Bird fixtures"
    wb.properties.created = wb.properties.modified = dt.datetime(2025, 7, 1)
    wb.save(path)
    return path


if __name__ == "__main__":
    print(build())
