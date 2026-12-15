"""Compare two explicitly ordered CSV/XLSX snapshots. Never treat missing groups as zeros."""
from __future__ import annotations

import csv
import re
from decimal import Decimal
from io import BytesIO
from typing import NamedTuple
from unicodedata import normalize

from xlsxwriter import Workbook

from . import kpi_data as kd


class _Period(NamedTuple):
    source: str
    schema: set[str]
    unit: str
    group: str
    metric: str
    values: dict[str, Decimal]
    decimal: str
    assumed: bool


def _ambiguous(tr):
    return kd._Error(tr(
        "Séparateurs décimaux ambigus. Uniformisez les montants sans séparateur de milliers, par exemple 1234,00.",
        "Ambiguous decimal separators. Use consistent amounts without thousands separators, for example 1234.00.",
    ))


def _period(name, raw, sheet, lang, tr, warnings):
    """Strict headers avoid pairing an inferred, truncated or pooled key with a different period."""
    invalid = tr("Utilisez une colonne de groupes et une colonne de ventes, avec les mêmes en-têtes dans les deux fichiers.",
                 "Use one group column and one sales column with the same headers in both files.")
    if not raw or len(raw) > kd.MAX_BYTES:
        raise kd._Error(tr("Choisissez un fichier non vide de 4 Mio maximum.", "Choose a non-empty file up to 4 MiB."))
    if name.lower().endswith(".xlsx"):
        try:
            _, selected, values = kd._xlsx(raw, sheet, tr, warnings, comparison=True)
        except kd._Error:
            raise
        except Exception:
            # Malformed archives, styles and XML must not leak parser details into the chat.
            raise kd._Error(tr("Classeur illisible. Exportez un XLSX sans macros.",
                               "Cannot read this workbook. Export a macro-free XLSX file.")) from None
        name += " · " + selected
        rows = iter(values)
    elif name.lower().endswith(".csv") and not sheet:
        rows = kd._csv_rows(raw, tr)
    else:
        raise kd._Error(tr("Choisissez un CSV ou un classeur XLSX.", "Choose a CSV or XLSX workbook."))
    row = next((r for r in rows if any(kd._label(v) for v in r)), [])
    if not 2 <= len(row) <= 6 or any(not isinstance(v, str) or len(v) > 80 for v in row):
        raise kd._Error(invalid)
    headers = [kd._label(v) for v in row]
    keys = [kd._key(v) for v in headers]
    if not all(keys) or len(set(keys)) != len(keys):
        raise kd._Error(invalid)
    measures = [i for i, k in enumerate(keys) if k in kd._VALUE]
    currencies = [i for i, k in enumerate(keys) if k in kd._CURRENCY_COLUMNS]
    groups = [i for i, k in enumerate(keys) if k not in kd._VALUE | kd._COST | kd._TARGET | kd._CURRENCY_COLUMNS]
    if len(measures) != 1 or len(groups) != 1 or len(currencies) > 1:
        raise kd._Error(invalid)
    metric, group = measures[0], groups[0]
    if kd._unknown_currency_symbol(headers[metric]):
        raise kd._Error(tr("Précisez la devise dans une colonne séparée.",
                           "Specify the currency in a separate column."))
    labels, values, units = [], [], set()
    for row in rows:
        if not any(kd._label(v) for v in row):
            continue
        if len(labels) >= kd.MAX_ROWS:
            raise kd._Error(kd._size_error(tr))
        if len(row) != len(headers):
            raise kd._Error(invalid)
        label = normalize("NFC", kd._label(row[group]))
        key = kd._key(label)
        if not label or len(label) > 80 or kd._total_marker(label) or key.startswith("total ") or key.endswith(" total"):
            raise kd._Error(tr("Retirez les totaux et utilisez des groupes non vides de 80 caractères maximum.",
                               "Remove totals and provide a group of up to 80 characters on each row."))
        labels.append(label)
        values.append(row[metric])
        if currencies:
            units.add(kd._currency(kd._label(row[currencies[0]])))
    decimal, assumed = kd._decimal_style(values, lang)
    if decimal is None:
        raise _ambiguous(tr)
    parsed = kd._parse_amounts(headers[metric], values, decimal) if values else None
    if not parsed:
        raise kd._Error(tr("Vérifiez les montants et leur devise sur toutes les lignes.",
                           "Check the amounts and their currency on every row."))
    numbers, markers = parsed
    # A second measure (e.g. profit) is not a join key just because two rows share an amount.
    if keys[group] not in kd._GROUP and not kd._identifier(keys[group]) and all(kd._NUMBER.fullmatch(k) for k in labels):
        raise kd._Error(invalid)
    if markers and not units and not kd._HEADER_UNIT.search(headers[metric]) and any(
        not (v.unit if isinstance(v, kd._Money) else kd._CURRENCY.search(str(v))) for v in values
    ):
        raise kd._Error(tr("Précisez la devise dans l’en-tête ou sur chaque ligne.",
                           "Declare the currency in the header or on each row."))
    if units and (len(units | {m.lstrip("km") for m in markers}) != 1
                  or not re.fullmatch(r"[A-Z]{3}|[€$£]", next(iter(units)))):
        raise kd._Error(tr("Utilisez une seule devise par fichier.", "Use one currency per file."))
    by_group = {}
    for label, amount in zip(labels, numbers, strict=True):
        by_group[label] = by_group.get(label, Decimal(0)) + amount
    unit = next(iter(markers or units), "")
    metric_label = headers[metric]
    if unit and not kd._HEADER_UNIT.search(metric_label):
        metric_label += f" ({unit})"
    return _Period(name, set(keys), unit, headers[group], metric_label, by_group, decimal, assumed)


def compare(sources, *, lang, sheets=("", "")):
    def tr(fr, en):
        return en if lang == "en" else fr

    warnings = []
    periods = []
    for (name, raw), sheet in zip(sources, sheets, strict=True):
        try:
            periods.append(_period(name, raw, sheet, lang, tr, warnings))
        except (csv.Error, UnicodeError):
            raise kd._Error(tr("Vérifiez les séparateurs et l’encodage du CSV.",
                               "Check CSV separators and encoding.")) from None
        except kd._Error as exc:
            role = tr("Période comparée", "Comparison period") if periods else tr("Référence", "Baseline")
            raise kd._Error(f"{role} — {exc}") from None
    first, second = periods
    if first.schema != second.schema or first.unit != second.unit:
        raise kd._Error(tr("Les en-têtes ou les unités des deux fichiers diffèrent. Aucune conversion automatique.",
                           "The headers or units differ between the files. No automatic conversion was applied."))
    # Do not silently compare "1,234" against "1,234.00" as a thousandfold change.
    if ((first.assumed or second.assumed) and first.decimal and second.decimal
            and first.decimal != second.decimal):
        raise _ambiguous(tr)
    if first.assumed or second.assumed:
        warnings.append(kd._decimal_warning(tr))
    before, after = first.values, second.values
    common = [k for k in before if k in after]
    if not common:
        raise kd._Error(tr("Aucun groupe commun. Vérifiez l’orthographe des libellés.",
                           "No common groups. Check the spelling of your labels."))
    if len(before.keys() | after.keys()) > kd.MAX_GROUPS:
        raise kd._Error(tr("Limitez la comparaison à 24 groupes distincts au total.",
                           "Compare up to 24 distinct groups in total."))
    labels = [*common, *(k for k in before if k not in after), *(k for k in after if k not in before)]
    items = []
    for k in labels:
        a, b = before.get(k), after.get(k)
        items.append(dict(label=k, before=a, after=b, delta=b - a if a is not None and b is not None else None))
    totals = sum(before.values()), sum(after.values())
    matched = sum(before[k] for k in common), sum(after[k] for k in common)
    # The two native formats use double precision. Fail rather than show different rounded amounts.
    amounts = [*totals, *matched, totals[1] - totals[0], matched[1] - matched[0]]
    amounts.extend(r[k] for r in items for k in ("before", "after", "delta"))
    for v in amounts:
        if v is not None and len(v.normalize().as_tuple().digits) > 15:
            raise kd._Error(tr("Réduisez la précision des montants.", "Reduce the precision of the amounts."))
        kd._json_number(v, tr)
    return dict(group=first.group, value=first.metric, items=items, shared=len(common), totals=totals,
                matched=matched, periods=[first.source, second.source], warnings=list(dict.fromkeys(warnings)))


def workbook(data, *, lang):
    def tr(fr, en):
        return en if lang == "en" else fr

    out = BytesIO()
    with Workbook(out, {"in_memory": True, "strings_to_urls": False, "strings_to_formulas": False}) as book:
        tab = tr("Comparaison", "Comparison")
        sheet = book.add_worksheet(tab)
        sheet.hide_gridlines(2)
        sheet.set_landscape()
        sheet.fit_to_pages(1, 1)
        sheet.freeze_panes(4, 1)
        sheet.set_column("A:A", 36)
        sheet.set_column("B:E", 24)
        heading = book.add_format({"bold": True, "font_color": "white", "bg_color": "#103E36", "valign": "vcenter"})
        note = book.add_format({"bg_color": "#EBF5F1", "font_color": "#103E36", "text_wrap": True, "valign": "vcenter"})
        amount = book.add_format({"num_format": "#,##0.00######", "valign": "vcenter"})
        rate = book.add_format({"num_format": "0.0%", "valign": "vcenter"})
        start, end = tr("Référence", "Baseline"), tr("Période comparée", "Comparison period")
        sheet.merge_range("A1:E1", data["value"], heading)
        sheet.set_row(0, 32)
        for n, label in enumerate((start, end), 1):
            sheet.merge_range(n, 0, n, 4, label + "   /   " + data["periods"][n - 1], note)
            sheet.set_row(n, 30)
        for col, label in enumerate([data["group"], start, end, tr("Écart", "Change"), tr("Variation", "Growth")]):
            sheet.write_string(3, col, label, heading)
        sheet.set_row(3, 28)
        last = 4 + len(data["items"])
        for i, row in enumerate(data["items"], 4):
            sheet.set_row(i, 44 if len(row["label"]) > 30 else 23)
            sheet.write_string(i, 0, row["label"], note)
            for j, key in enumerate(("before", "after"), 1):
                if row[key] is not None:
                    sheet.write_number(i, j, row[key], amount)
        summaries = [("Total", last, data["totals"])]
        if data["shared"] != len(data["items"]):
            summaries.append((tr("À périmètre constant", "Matched groups"), 4 + data["shared"], data["matched"]))
        for index, (label, bottom, totals) in enumerate(summaries, last):
            sheet.set_row(index, 27)
            sheet.write_string(index, 0, label, heading)
            for col, total in zip("BC", totals, strict=True):
                sheet.write_formula(f"{col}{index+1}", f"=SUM({col}5:{col}{bottom})", amount, total)
        pairs = [(r["before"], r["after"]) for r in data["items"]]
        pairs.extend(totals for _, _, totals in summaries)
        for n, (a, b) in enumerate(pairs, 5):
            delta = b - a if a is not None and b is not None else None
            sheet.write_formula(f"D{n}", f'=IF(COUNT(B{n}:C{n})=2,C{n}-B{n},"")',
                                amount, float(delta) if delta is not None else "")
            sheet.write_formula(f"E{n}", f'=IF(AND(COUNT(B{n}:C{n})=2,B{n}>0),D{n}/B{n},"")',
                                rate, float(delta / a) if delta is not None and a > 0 else "")
        footer = 4 + len(pairs)
        sheet.merge_range(footer, 0, footer, 4,
                          tr("Les cases vides signalent des groupes absents ou une variation non calculable.",
                             "Blank cells indicate missing groups or an undefined change."), note)
        if data.get("warnings"):
            sheet.merge_range(footer + 1, 0, footer + 1, 4, " ".join(data["warnings"]), note)
            sheet.set_row(footer + 1, 30)
        chart = book.add_chart({"type": "bar"})
        chart.set_title({"name": tr("Groupes communs", "Matched groups")})
        for i, color in enumerate(("#17806D", "#D6993A"), 1):
            end_row = data["shared"] + 3
            chart.add_series({"name": [tab, 3, i], "categories": [tab, 4, 0, end_row, 0],
                              "values": [tab, 4, i, end_row, i], "fill": {"color": color}})
        chart.set_size({"width": 855, "height": max(315, data["shared"] * 38)})
        chart.set_legend({"position": "bottom"})
        chart.set_y_axis({"reverse": True})
        sheet.insert_chart(footer + 2, 0, chart)
    return out.getvalue()
