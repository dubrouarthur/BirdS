"""Rapprochement local, sans connexion bancaire ni écriture dans Bird.

    python -I scripts/prototype_rapprochement.py factures.csv reglements.csv pointage.xlsx

CSV UTF-8, séparateur point-virgule, sans ligne de total.
Factures      facture;montant;devise
Règlements    reglement;facture;montant;devise

Une facture par référence, un règlement par identifiant de transaction.
Les références sont sensibles aux majuscules et aux zéros initiaux.
Montants strictement positifs, par exemple 1200,50. Devises acceptées
EUR, CHF, GBP, USD, CAD et AUD. Aucun taux de change ni arrondi.
Le classeur est un instantané. Relancer avec les sources corrigées pour le mettre à jour.
"""

from __future__ import annotations

import argparse
import csv
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal
from io import BytesIO, StringIO
from pathlib import Path

from xlsxwriter import Workbook

MAX_BYTES = 4 * 1024 * 1024
MAX_ROWS = 25_000
CURRENCIES = ("EUR", "CHF", "GBP", "USD", "CAD", "AUD")
AMOUNT = re.compile(r"([0-9]{1,13})(?:[,.]([0-9]{1,2}))?")


@dataclass(frozen=True)
class Entry:
    line: int
    reference: str
    cents: int
    currency: str
    payment: str = ""


def _amount(value: str) -> int:
    match = AMOUNT.fullmatch(value)
    if match:
        cents = int(match[1]) * 100 + int((match[2] or "").ljust(2, "0"))
        if cents:
            return cents
    raise ValueError("montant positif attendu, sans séparateur de milliers et avec deux décimales au plus")


def _identifier(value: str) -> str:
    if not 1 <= len(value) <= 80 or value != value.strip() or any(
        unicodedata.category(c).startswith("C") for c in value
    ):
        raise ValueError("identifiant vide, trop long ou contenant des caractères invisibles")
    # openpyxl strips this substring from shared strings. Two distinct IDs could
    # become identical when the workbook is reopened in Bird.
    if "x005F_" in value:
        raise ValueError("identifiant contenant une séquence réservée au format XLSX")
    return value


def _read(raw: bytes, *, payments: bool) -> list[Entry]:
    source = "Règlements" if payments else "Factures"
    fields = ["facture", "montant", "devise"]
    if payments:
        fields.insert(0, "reglement")
    if len(raw) > MAX_BYTES:
        raise ValueError(f"{source} — fichier supérieur à 4 Mio")
    try:
        data = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError(f"{source} — encodage UTF-8 requis") from None

    reader = csv.reader(StringIO(data, newline=""), delimiter=";", strict=True)
    rows, seen = [], {}
    try:
        header = [s.lower() for s in next(reader, [])]
        if header and header[0] == "règlement":
            header[0] = "reglement"
        if header != fields:
            raise ValueError("en-tête attendu — " + ";".join(fields))
        for row in reader:
            if not row:
                continue
            if len(rows) >= MAX_ROWS:
                raise ValueError(f"limite de {MAX_ROWS} lignes atteinte")
            if len(row) != len(fields):
                raise ValueError(f"{len(fields)} colonnes attendues")
            key = _identifier(row[0])
            if key in seen:
                raise ValueError(f"identifiant déjà présent à la ligne {seen[key]}")
            seen[key] = reader.line_num
            ref, amount, currency = row[-3:]
            if currency not in CURRENCIES:
                raise ValueError("devise attendue parmi " + ", ".join(CURRENCIES))
            rows.append(Entry(reader.line_num, _identifier(ref), _amount(amount), currency, key if payments else ""))
    except (ValueError, csv.Error) as exc:
        raise ValueError(f"{source}, ligne {reader.line_num} — {exc}") from None
    return rows


def _money(cents: int) -> Decimal:
    # Keep every cent within the 15 significant digits of common spreadsheet readers.
    if cents >= 10**15:
        raise ValueError("Montant cumulé trop élevé pour conserver les centimes dans le tableur")
    return Decimal(f"{cents}e-2")  # Do not round to the caller’s current decimal precision.


def _match(invoices: list[Entry], payments: list[Entry]):
    if not invoices and not payments:
        raise ValueError("Les deux fichiers sont vides")
    by_ref = {row.reference: row for row in invoices}
    paid, counts, unmatched, conflicts = Counter(), Counter(), Counter(), Counter()
    transactions = []
    for p in payments:
        invoice = by_ref.get(p.reference)
        if invoice is None:
            unmatched[p.currency] += p.cents
            state = "Sans facture"
        elif p.currency != invoice.currency:
            conflicts[p.currency] += p.cents
            state = "Devise incompatible"
        else:
            paid[p.reference] += p.cents
            counts[p.reference] += 1
            state = "Affecté"
        transactions.append((p.line, p.payment, p.reference, p.currency, _money(p.cents), state,
                             invoice.line if invoice else None))

    billed, applied, due, excess = Counter(), Counter(), Counter(), Counter()
    details = []
    for invoice in invoices:
        cur, ref = invoice.currency, invoice.reference
        balance = invoice.cents - paid[ref]
        # Never offset one invoice's debt with another invoice's excess payment.
        billed[cur] += invoice.cents
        applied[cur] += paid[ref]
        due[cur] += max(0, balance)
        excess[cur] += max(0, -balance)
        if not counts[ref]:
            state = "Non réglée"
        elif balance > 0:
            state = "Partielle"
        elif balance < 0:
            state = "Trop-perçu"
        else:
            state = "Soldée"
        details.append((invoice.line, ref, cur, _money(invoice.cents), counts[ref], _money(paid[ref]),
                        _money(max(0, balance)), _money(max(0, -balance)), state))

    summary = []
    for cur in sorted(billed.keys() | unmatched.keys() | conflicts.keys()):
        received = applied[cur] + unmatched[cur] + conflicts[cur]
        amounts = billed[cur], received, applied[cur], due[cur], excess[cur], unmatched[cur], conflicts[cur]
        summary.append((cur, *map(_money, amounts)))
    return summary, details, transactions


def reconcile(invoices_csv: bytes, payments_csv: bytes) -> bytes:
    """Return an XLSX snapshot with one row per currency, invoice and payment respectively."""
    summary, invoices, payments = _match(_read(invoices_csv, payments=False), _read(payments_csv, payments=True))
    output = BytesIO()
    with Workbook(output, {"in_memory": True, "strings_to_urls": False, "strings_to_formulas": False}) as book:
        title = book.add_format({"bold": True, "font_size": 16, "font_color": "white", "bg_color": "#123E35",
                                 "valign": "vcenter", "indent": 1})
        note = book.add_format({"font_color": "#254C46", "bg_color": "#EBF5F1", "valign": "vcenter",
                                "text_wrap": True, "indent": 1})
        header = {"bold": True, "font_color": "white", "bg_color": "#23675B", "text_wrap": True,
                  "valign": "vcenter", "indent": 1}
        heading = book.add_format(header)
        numeric_heading = book.add_format({**header, "align": "right"})
        base = {"font_color": "#183C38", "valign": "vcenter", "indent": 1}
        text = book.add_format({**base, "text_wrap": True})
        number = book.add_format({**base, "align": "right", "num_format": "#,##0.00"})
        integer = book.add_format({**base, "align": "right", "num_format": "0"})
        warning = book.add_format({**base, "font_color": "#834415", "bg_color": "#FFF1DC", "bold": True})
        stripe = book.add_format({"bg_color": "#F3F8F7"})

        def table(name, label, hint, columns, widths, rows):
            sheet = book.add_worksheet(name)
            last = len(columns) - 1
            sheet.hide_gridlines(2)
            sheet.set_landscape()
            sheet.fit_to_pages(1, 0)
            sheet.freeze_panes(3, 1)
            sheet.repeat_rows(0, 2)
            sheet.merge_range(0, 0, 0, last, label, title)
            sheet.merge_range(1, 0, 1, last, hint, note)
            sheet.set_row(0, 36)
            sheet.set_row(1, 32)
            sheet.set_row(2, 34)
            for col, (header, width) in enumerate(zip(columns, widths, strict=True)):
                sheet.set_column(col, col, width)
                is_text = header in {"Facture", "Règlement", "Devise", "État"}
                sheet.write_string(2, col, header, heading if is_text else numeric_heading)
            if rows:
                sheet.autofilter(2, 0, 2 + len(rows), last)
                sheet.conditional_format(3, 0, 2 + len(rows), columns.index("État") - 1 if "État" in columns else last,
                                         {"type": "formula", "criteria": "=MOD(ROW(),2)=1", "format": stripe})
            for i, row in enumerate(rows, 3):
                sheet.set_row(i, 70 if any(isinstance(v, str) and len(v) > 22 for v in row) else 24)
                for j, cell in enumerate(row):
                    if isinstance(cell, str):
                        flagged = columns[j] == "État" and cell not in ("Affecté", "Soldée")
                        # Identifiers are always literal, even when resembling formulas or URLs.
                        sheet.write_string(i, j, cell, warning if flagged else text)
                    elif cell is not None:
                        sheet.write_number(i, j, cell, number if isinstance(cell, Decimal) else integer)

        table("Synthèse", "Rapprochement des règlements",
              f"{len(invoices)} facture{'s' if len(invoices) > 1 else ''} et "
              f"{len(payments)} règlement{'s' if len(payments) > 1 else ''}   •   "
              "Instantané par devise. Les trop-perçus ne compensent pas les restes à payer.",
              ["Devise", "Facturé", "Encaissé", "Affecté", "Reste à payer", "Trop-perçu", "Sans facture",
               "Devise incompatible"], [14, 23, 23, 23, 23, 23, 23, 23], summary)
        table("Factures", "Situation de chaque facture",
              "La ligne désigne la ligne du CSV des factures. Seuls les règlements de même référence et devise comptent.",
              ["Ligne", "Facture", "Devise", "Montant", "Règlements affectés", "Réglé", "Reste à payer",
               "Trop-perçu", "État"], [13, 30, 14, 24, 18, 24, 24, 24, 20], invoices)
        table("Règlements", "Journal des règlements",
              "Retrouvez chaque transaction dans le CSV des règlements. Les lignes avec un état orange restent à vérifier.",
              ["Ligne", "Règlement", "Facture", "Devise", "Montant", "État", "Ligne facture"],
              [13, 30, 30, 14, 24, 26, 17], payments)
    return output.getvalue()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("factures", type=Path)
    parser.add_argument("reglements", type=Path)
    parser.add_argument("sortie", type=Path)
    args = parser.parse_args()
    if args.sortie.suffix.lower() != ".xlsx":
        parser.error("Choisissez un fichier de sortie .xlsx")
    try:
        with args.factures.open("rb") as a, args.reglements.open("rb") as b:
            data = reconcile(a.read(MAX_BYTES + 1), b.read(MAX_BYTES + 1))
        with args.sortie.open("xb") as out:
            out.write(data)
    except FileExistsError:
        parser.error("Le fichier de sortie existe déjà. Choisissez un nouveau nom.")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
