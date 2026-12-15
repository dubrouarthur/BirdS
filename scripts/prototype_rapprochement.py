"""Rapprochement local, sans connexion bancaire ni écriture dans Bird.

    python -I scripts/prototype_rapprochement.py factures.csv reglements.csv pointage.xlsx
    python -I scripts/prototype_rapprochement.py factures.csv reglements.csv pointage.xlsx --avoirs avoirs.csv

CSV UTF-8, séparateur point-virgule, sans ligne de total.
Factures      facture;montant;devise
Règlements    reglement;facture;montant;devise
Avoirs        avoir;facture;montant;devise
Avec annulations, ajouter une colonne annule à droite. La laisser vide pour
l'émission d'un avoir. Pour une contrepassation, saisir un identifiant inédit
dans avoir et l'identifiant de l'avoir initial dans annule. Exemple

    avoir;facture;montant;devise;annule
    AV1;F01;30,00;EUR;
    AC1;F01;10,00;EUR;AV1

Le montant déduit de F01 est de 20,00 EUR. L'ordre des lignes est indifférent.
Les avoirs ne modifient jamais les encaissements. Les remboursements bancaires
et les annulations de paiements ne sont pas pris en charge.

Une facture par référence, un règlement par identifiant de transaction.
Les références sont sensibles aux majuscules et aux zéros initiaux.
Montants strictement positifs, par exemple 1200,50. Devises acceptées
EUR, CHF, GBP, USD, CAD et AUD. Aucun taux de change ni arrondi.
Chaque montant et chaque cumul affiché doit rester inférieur à 1 000 000 000 000.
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
    document: str
    reverses: str = ""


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


def _read(raw: bytes, source: str) -> list[Entry]:
    fields = ["facture", "montant", "devise"]
    if source == "Règlements":
        fields.insert(0, "reglement")
    elif source == "Avoirs":
        fields.insert(0, "avoir")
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
        if source == "Avoirs" and header == fields + ["annule"]:
            fields.append("annule")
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
            reverses = row.pop() if fields[-1] == "annule" else ""
            ref, amount, currency = row[-3:]
            if currency not in CURRENCIES:
                raise ValueError("devise attendue parmi " + ", ".join(CURRENCIES))
            rows.append(Entry(reader.line_num, _identifier(ref), _amount(amount), currency, key,
                              _identifier(reverses) if reverses else ""))
    except (ValueError, csv.Error) as exc:
        raise ValueError(f"{source}, ligne {reader.line_num} — {exc}") from None
    return rows


def _money(cents: int) -> Decimal:
    # Leave one guard digit. LibreOffice can render 9999999999999.99 as
    # 10000000000000.00 even when the XLSX contains the exact 15-digit value.
    if abs(cents) >= 10**14:
        raise ValueError("Montant ou cumul trop élevé pour conserver les centimes à l’impression")
    return Decimal(f"{cents}e-2")  # Do not round to the caller’s current decimal precision.


def _credits(notes: list[Entry], invoices: dict[str, Entry]):
    # Resolve the whole register first. A reversal cannot target a payment,
    # another reversal, itself or a credit note on a different invoice.
    originals = {note.document: note for note in notes if not note.reverses}
    cancelled = Counter()
    for note in notes:
        if not note.reverses:
            continue
        original = originals.get(note.reverses)
        source = f"Avoirs, ligne {note.line}"
        if not original:
            raise ValueError(f"{source} — la colonne annule doit désigner un avoir initial")
        if (original.reference, original.currency) != (note.reference, note.currency):
            raise ValueError(f"{source} — facture ou devise différente de l'avoir ligne {original.line}")
        cancelled[note.reverses] += note.cents
        if cancelled[note.reverses] > original.cents:
            raise ValueError(f"{source} — annulations supérieures à l'avoir ligne {original.line}")

    deducted, applied = Counter(), Counter()
    issued, reversed_amount, missing, conflicts = Counter(), Counter(), Counter(), Counter()
    journal = []
    for note in notes:
        ref, cur, number = note.reference, note.currency, note.document
        invoice = invoices.get(ref)
        if note.reverses:
            reversed_amount[cur] += note.cents
            state = "Contrepassation"
            net = None  # Count the remaining credit exactly once, on its original row.
        else:
            issued[cur] += note.cents
            remaining = note.cents - cancelled[number]
            net = _money(remaining)
            if not remaining:
                state = "Annulé"
            elif not invoice:
                missing[cur] += remaining
                state = "Sans facture"
            elif invoice.currency != cur:
                conflicts[cur] += remaining
                state = "Devise incompatible"
            else:
                deducted[ref] += remaining
                if deducted[ref] > invoice.cents:
                    raise ValueError(
                        f"Avoirs, ligne {note.line} — avoirs nets supérieurs à la facture ligne {invoice.line}"
                    )
                applied[cur] += remaining
                state = "Déduit"
        journal.append((note.line, number, ref, cur, _money(note.cents), note.reverses or None, net, state,
                        invoice.line if invoice else None))

    summary = []
    for cur in sorted(issued):
        amounts = (issued[cur], reversed_amount[cur], issued[cur] - reversed_amount[cur], applied[cur],
                   missing[cur], conflicts[cur])
        summary.append((cur, *map(_money, amounts)))
    return deducted, applied, summary, journal


def _match(invoices: list[Entry], payments: list[Entry], notes: list[Entry]):
    if not invoices and not payments and not notes:
        raise ValueError("Les fichiers sont vides")
    by_ref = {row.reference: row for row in invoices}
    deducted, discounts, credit_summary, credits = _credits(notes, by_ref)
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
        transactions.append((p.line, p.document, p.reference, p.currency, _money(p.cents), state,
                             invoice.line if invoice else None))

    billed, applied, due, excess = Counter(), Counter(), Counter(), Counter()
    details = []
    for invoice in invoices:
        cur, ref = invoice.currency, invoice.reference
        net = invoice.cents - deducted[ref]
        balance = net - paid[ref]
        # Never offset one invoice's debt with another invoice's excess payment.
        billed[cur] += invoice.cents
        applied[cur] += paid[ref]
        due[cur] += max(0, balance)
        excess[cur] += max(0, -balance)
        if balance < 0:
            state = "Trop-perçu"
        elif not net:
            state = "Soldée par avoir"
        elif not counts[ref] and not deducted[ref]:
            state = "Non réglée"
        elif balance > 0:
            state = "Partielle"
        else:
            state = "Soldée"
        reductions = (_money(deducted[ref]), _money(net)) if notes else ()
        details.append((invoice.line, ref, cur, _money(invoice.cents), *reductions, counts[ref], _money(paid[ref]),
                        _money(max(0, balance)), _money(max(0, -balance)), state))

    summary = []
    for cur in sorted(billed.keys() | unmatched.keys() | conflicts.keys() | {note.currency for note in notes}):
        received = applied[cur] + unmatched[cur] + conflicts[cur]
        reductions = (discounts[cur], billed[cur] - discounts[cur]) if notes else ()
        amounts = (billed[cur], *reductions, received, applied[cur], due[cur], excess[cur],
                   unmatched[cur], conflicts[cur])
        summary.append((cur, *map(_money, amounts)))
    return summary, details, transactions, credit_summary, credits


def reconcile(invoices_csv: bytes, payments_csv: bytes, credits_csv: bytes | None = None) -> bytes:
    """Return an XLSX snapshot, optionally with a separate register for credit notes."""
    summary, invoices, payments, credit_summary, credits = _match(
        _read(invoices_csv, "Factures"), _read(payments_csv, "Règlements"),
        _read(credits_csv, "Avoirs") if credits_csv is not None else [],
    )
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
                is_text = header in {"Facture", "Règlement", "Devise", "État", "Pièce", "Annule"}
                sheet.write_string(2, col, header, heading if is_text else numeric_heading)
            if rows:
                sheet.autofilter(2, 0, 2 + len(rows), last)
                sheet.conditional_format(3, 0, 2 + len(rows), columns.index("État") - 1 if "État" in columns else last,
                                         {"type": "formula", "criteria": "=MOD(ROW(),2)=1", "format": stripe})
            for i, row in enumerate(rows, 3):
                sheet.set_row(i, 70 if any(isinstance(v, str) and len(v) > 22 for v in row) else 24)
                for j, cell in enumerate(row):
                    if isinstance(cell, str):
                        flagged = columns[j] == "État" and cell in {
                            "Trop-perçu", "Partielle", "Non réglée", "Devise incompatible", "Sans facture",
                        }
                        # Identifiers are always literal, even when resembling formulas or URLs.
                        sheet.write_string(i, j, cell, warning if flagged else text)
                    elif cell is not None:
                        sheet.write_number(i, j, cell, number if isinstance(cell, Decimal) else integer)

        reductions = ["Avoirs déduits", "Facturé net"] if credits else []
        widths = [23, 23] if credits else []
        note_credits = f"{len(credits)} opération{'s' if len(credits) > 1 else ''} sur avoirs   •   " if credits else ""
        pending = (["Règlements sans facture", "Règlements hors devise"] if credits
                   else ["Sans facture", "Devise incompatible"])
        table("Synthèse", "Rapprochement des règlements",
              f"{len(invoices)} facture{'s' if len(invoices) > 1 else ''} et "
              f"{len(payments)} règlement{'s' if len(payments) > 1 else ''}   •   "
              f"{note_credits}Instantané par devise. Les trop-perçus ne compensent pas les restes à payer.",
              ["Devise", "Facturé", *reductions, "Encaissé", "Affecté", "Reste à payer", "Trop-perçu",
               *pending], [14, 23, *widths, 23, 23, 23, 23, 23, 23], summary)
        table("Factures", "Situation de chaque facture",
              "La ligne désigne la ligne du CSV des factures. Seules les opérations de même référence et devise comptent.",
              ["Ligne", "Facture", "Devise", "Montant", *reductions, "Règlements affectés", "Réglé", "Reste à payer",
               "Trop-perçu", "État"], [13, 30, 14, 24, *widths, 18, 24, 24, 24, 23], invoices)
        table("Règlements", "Journal des règlements",
              "Retrouvez chaque transaction dans le CSV des règlements. Les lignes avec un état orange restent à vérifier.",
              ["Ligne", "Règlement", "Facture", "Devise", "Montant", "État", "Ligne facture"],
              [13, 30, 30, 14, 24, 26, 17], payments)
        if credits:
            table("Bilan des avoirs", "Avoirs par devise",
                  "Les avoirs nets diminuent le facturé uniquement si la facture existe et si la devise correspond.",
                  ["Devise", "Émis", "Annulé", "Avoirs nets", "Avoirs déduits", "Sans facture", "Devise incompatible"],
                  [14, 23, 23, 23, 23, 23, 23], credit_summary)
            table("Avoirs", "Journal des avoirs et des contrepassations",
                  "La colonne Annule indique la pièce corrigée. Seul le montant net de chaque avoir initial est retenu.",
                  ["Ligne", "Pièce", "Facture", "Devise", "Montant", "Annule", "Avoir net", "État", "Ligne facture"],
                  [13, 30, 30, 14, 23, 30, 23, 27, 17], credits)
    return output.getvalue()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("factures", type=Path)
    parser.add_argument("reglements", type=Path)
    parser.add_argument("sortie", type=Path)
    parser.add_argument("--avoirs", type=Path, help="CSV facultatif des avoirs et de leurs annulations")
    args = parser.parse_args()
    if args.sortie.suffix.lower() != ".xlsx":
        parser.error("Choisissez un fichier de sortie .xlsx")
    try:
        def read(path: Path) -> bytes:
            with path.open("rb") as stream:
                return stream.read(MAX_BYTES + 1)

        data = reconcile(read(args.factures), read(args.reglements), read(args.avoirs) if args.avoirs else None)
        with args.sortie.open("xb") as out:
            out.write(data)
    except FileExistsError:
        parser.error("Le fichier de sortie existe déjà. Choisissez un nouveau nom.")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
