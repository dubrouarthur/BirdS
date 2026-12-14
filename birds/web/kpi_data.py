"""Bounded, read-only imports for the KPI dashboard and its native presentation.

The browser chooses columns by name, never by a formula. Recompute from the original
upload on export. Aggregate with Decimal before converting the final cells to JSON.
"""

from __future__ import annotations

import csv
import datetime as dt
import io
import re
import zipfile
from decimal import Decimal, InvalidOperation

from birds.harness.analysis.cells import number_style, plain
from birds.harness.analysis.table import sniff_separator
from birds.harness.textcodec import decode_bytes, looks_binary

MAX_BYTES = 4 * 1024 * 1024
MAX_ROWS = 10_000
MAX_COLS = 60
MAX_GROUPS = 24

_VALUE = {
    "ca",
    "chiffre d affaires",
    "ventes",
    "vente",
    "revenu",
    "revenus",
    "recettes",
    "montant",
    "valeur",
    "sales",
    "revenue",
    "turnover",
    "income",
    "amount",
    "value",
    "actual",
    "reel",
}
_COST = {"cout", "couts", "depense", "depenses", "charges", "cost", "costs", "expenses", "expense"}
_TARGET = {"objectif", "objectifs", "cible", "budget", "prevu", "goal", "goals", "target", "targets"}
_GROUP = {
    "periode",
    "mois",
    "trimestre",
    "annee",
    "region",
    "pays",
    "produit",
    "categorie",
    "date",
    "equipe",
    "period",
    "month",
    "quarter",
    "year",
    "country",
    "product",
    "category",
    "team",
}
_TOTAL = {"total", "totaux", "total general", "total global", "grand total", "subtotal", "sous total", "sum", "somme"}
_CURRENCY = re.compile(r"€|\$|£|\b(?:EUR|USD|GBP)\b", re.I)
_SYMBOL = {"EUR": "€", "GBP": "£", "USD": "$"}


class _Error(ValueError):
    """Only our own translated messages may cross the API boundary."""


def _key(label: str) -> str:
    return " ".join(re.findall("[a-z0-9]+", plain(_CURRENCY.sub("", label))))


def _label(v) -> str:
    if v is None:
        return ""
    if isinstance(v, dt.datetime) and v.time() == dt.time():
        return v.date().isoformat()
    return " ".join(str(v).split())


def _csv_rows(raw, tr):
    text = decode_bytes(raw)[0]
    if looks_binary(raw, text) or "\ufffd" in text:
        raise _Error(tr("Enregistrez le CSV en UTF-8.", "Save the CSV as UTF-8."))
    sep = sniff_separator(text.split("\n", 50)[:50])
    if text[:4].lower() == "sep=" and text[4:5] in (";", ",", "\t", "|"):
        sep, text = text[4], text.partition("\n")[2]
    yield from csv.reader(io.StringIO(text, newline=""), delimiter=sep, strict=True)


def _xlsx(raw, requested, tr, warnings):
    from openpyxl import load_workbook

    from birds.canvas.officemap import check_zip
    from birds.web.workbook_window import _part

    check_zip(raw)
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        names = archive.namelist()
        if len(names) > 1024 or len(set(names)) != len(names):
            raise ValueError
        for name in names:
            lower = name.lower()
            if lower.endswith(".bin") or "macrosheets/" in lower:
                raise ValueError
            if lower.endswith((".xml", ".rels")):
                xml = _part(archive, name)  # reject entities and document type declarations
                if lower == "[content_types].xml" and b"macroenabled" in xml.lower():
                    raise ValueError

    # Streaming reads cannot expand a bogus worksheet dimension into a full in-memory
    # grid. Ignore the advertised range in both passes so bad metadata cannot clip rows.
    def load(cached):
        return load_workbook(io.BytesIO(raw), read_only=True, data_only=cached, keep_links=False)

    book = load(True)
    try:
        names = [s.title for s in book.worksheets if s.sheet_state == "visible"]
        if not names or requested and requested not in names:
            raise _Error(tr("Choisissez une feuille visible du classeur.", "Choose a visible worksheet."))
        if len(names) > 64:
            raise _Error(tr("Limitez le classeur à 64 feuilles.", "Use at most 64 worksheets."))
        selected = requested or next(
            (
                s.title
                for s in book.worksheets
                if s.title in names and (s.max_column or 2) >= 2 and (s.max_row or 2) >= 2
            ),
            names[0],
        )
        sheet = book[selected]
        sheet.reset_dimensions()
        formulas = load(False)
        try:
            original = formulas[selected]
            original.reset_dimensions()
            cached = False
            rows = []
            for row, source in zip(sheet, original, strict=True):
                if len(rows) > MAX_ROWS or len(row) > MAX_COLS:
                    raise _Error(_size_error(tr))
                values = []
                for cell, inp in zip(row, source, strict=True):
                    if inp.data_type == "f":
                        if cell.value is None:
                            raise _Error(
                                tr(
                                    "Recalculez et enregistrez le classeur avant l’import. Une formule est sans résultat.",
                                    "Recalculate and save the workbook before importing. A formula has no saved result.",
                                )
                            )
                        cached = True
                    if cell.data_type == "e":
                        raise _Error(
                            tr("Corrigez les cellules en erreur dans la feuille.", "Fix worksheet cell errors.")
                        )
                    if isinstance(cell.value, (int, float)) and "%" in (cell.number_format or ""):
                        # A rate must never become an additive KPI by accident.
                        values.append(str(cell.value * 100) + "%")
                    else:
                        values.append(cell.value)
                rows.append(values)
            if cached:
                warnings.append(
                    tr(
                        "Les formules utilisent les résultats enregistrés dans le classeur.",
                        "Formula values are from the last saved calculation.",
                    )
                )
            return names, selected, rows
        finally:
            formulas.close()
    finally:
        book.close()


def _size_error(tr):
    return tr("Utilisez au plus 10 000 lignes de données et 60 colonnes.", "Use up to 10,000 data rows and 60 columns.")


def _table(source, tr, warnings):
    rows = []
    header = None
    duplicates = 0
    for index, row in enumerate(source):
        if index > MAX_ROWS or len(row) > MAX_COLS:
            raise _Error(_size_error(tr))
        labels = [_label(cell) for cell in row]
        if not any(labels):
            continue
        if header is None:
            header = labels
            if (
                len(header) < 2
                or not all(header)
                or "-" in header
                or max(map(len, header)) > 80
                or len(set(s.casefold() for s in header)) != len(header)
            ):
                raise _Error(
                    tr(
                        "Utilisez une ligne d’en-têtes uniques et non vides (80 caractères maximum).",
                        "Use unique, non-empty column headers of up to 80 characters.",
                    )
                )
        elif labels == header:
            duplicates += 1
        elif len(row) > len(header) and any(labels[len(header) :]):
            raise _Error(
                tr(
                    "Des cellules sont en dehors du tableau. Vérifiez les séparateurs.",
                    "Values fall outside the table. Check the separators.",
                )
            )
        else:
            rows.append(row[: len(header)] + [None] * (len(header) - len(row)))
    if not header or not rows:
        raise _Error(tr("Ajoutez des données sous les en-têtes.", "Add data below the column headers."))
    if duplicates:
        warnings.append(tr("En-têtes répétés ignorés.", "Repeated headers excluded."))
    return header, rows


def _amount(v, decimal, units):
    """No float conversion for CSV. Require valid grouping and reject rates, errors and non-finite values."""
    if isinstance(v, str):
        s = v.strip().replace("−", "-")
        if len(s) > 80:
            raise ValueError
        if s.startswith("(") and s.endswith(")"):
            s = "-" + s[1:-1].strip()
        for marker in _CURRENCY.finditer(s):
            if s[: marker.start()].strip() not in ("", "+", "-") and s[marker.end() :].strip():
                raise ValueError
            unit = marker.group().upper()
            units.add(_SYMBOL.get(unit, unit))
        s = re.sub(r"[\s\u202f\xa0]", " ", _CURRENCY.sub("", s).strip())
        # Both separators together disambiguate the decimal mark regardless of locale.
        if "," in s and "." in s:
            decimal = "," if s.rfind(",") > s.rfind(".") else "."
        elif "," in s and len(s.rsplit(",", 1)[1]) != 3:
            decimal = ","
        elif "." in s and len(s.rsplit(".", 1)[1]) != 3:
            decimal = "."
        sep = "," if decimal == "." else "."
        whole, _, fraction = s.partition(decimal)
        if not re.fullmatch(r"[+-]?(?:\d+|\d{1,3}(?:[ " + sep + r"]\d{3})+)", whole):
            raise ValueError
        if decimal in s and not fraction.isdecimal():
            raise ValueError
        v = whole.replace(sep, "").replace(" ", "") + ("." + fraction if fraction else "")
    elif type(v) not in (int, float):
        raise ValueError
    n = Decimal(str(v))
    if not n.is_finite() or abs(n) > 9_007_199_254_740_991 or n.as_tuple().exponent < -8:
        raise ValueError
    return n


def _amounts(column, data, lang):
    if "%" in column or "‰" in column:
        return None
    style = number_style(v for v in data if isinstance(v, str) and len(v) <= 80)
    # English 1,234 and French 1,234 convey different amounts with no other clues.
    if (
        lang == "en"
        and style == ","
        and not any(isinstance(v, str) and re.search(r",\d{1,2}(?:\D|$)", v) for v in data)
    ):
        style = "."
    units = {_SYMBOL.get(unit.upper(), unit) for unit in _CURRENCY.findall(column)}
    try:
        values = [_amount(v, style, units) for v in data]
    except (ValueError, InvalidOperation):
        return None
    return (values, units) if len(units) <= 1 else None


def _json_number(value, tr):
    if value is None:
        return None
    if abs(value) > 9_007_199_254_740_991 or Decimal(str(float(value))) != value:
        raise _Error(
            tr("Réduisez la taille ou la précision des montants.", "Use smaller numbers or fewer decimal places.")
        )
    return int(value) if value == int(value) else float(value)


def analyze(
    filename: str,
    raw: bytes,
    *,
    sheet: str = "",
    group: str = "",
    value: str = "",
    cost: str = "",
    target: str = "",
    lang: str = "fr",
) -> dict:
    """Compute one shared source of truth for the preview and exported slides."""

    def tr(fr, en):
        return en if lang == "en" else fr

    if not isinstance(raw, bytes) or not raw or len(raw) > MAX_BYTES:
        raise _Error(tr("Choisissez un fichier non vide de 4 Mio maximum.", "Choose a non-empty file up to 4 MiB."))
    warnings = []
    try:
        if filename.lower().endswith(".xlsx"):
            sheets, sheet, source = _xlsx(raw, sheet, tr, warnings)
        elif filename.lower().endswith(".csv") and not sheet:
            sheets, source = [], _csv_rows(raw, tr)
        else:
            raise _Error(tr("Choisissez un fichier CSV ou XLSX.", "Choose a CSV or XLSX file."))
        columns, rows = _table(source, tr, warnings)
    except _Error:
        raise
    except Exception:
        raise _Error(
            tr(
                "Fichier illisible. Vérifiez le format et exportez un CSV ou XLSX sans macros.",
                "Cannot read this file. Export a CSV or macro-free XLSX file.",
            )
        ) from None

    keys = {name: _key(name) for name in columns}
    if group and group not in keys:
        raise _Error(tr("Vérifiez la colonne de regroupement.", "Check the grouping column."))
    # Exclude explicit subtotals even if their label is not the grouping column.
    dimensions = [i for i, col in enumerate(columns) if i == 0 or keys[col] in _GROUP or col == group]
    detail = [row for row in rows if not any(isinstance(row[i], str) and _key(row[i]) in _TOTAL for i in dimensions)]
    if not detail:
        raise _Error(tr("Ajoutez les lignes de détail.", "Add the underlying data rows."))
    if len(detail) != len(rows):
        excluded = len(rows) - len(detail)
        warnings.append(tr(f"Bird a exclu {excluded} ligne(s) de total.", f"Bird excluded {excluded} total row(s)."))

    amounts = {}
    for column, data in zip(columns, zip(*detail, strict=True), strict=True):
        if parsed := _amounts(column, data, lang):
            amounts[column] = parsed
    missing = tr(
        "Choisissez des colonnes numériques complètes, sans pourcentage et de même unité.",
        "Choose complete numeric columns in one unit, without percentages.",
    )

    def detect(current, aliases):
        if current:
            return "" if current == "-" else current
        return next((col for col in columns if keys[col] in aliases and col != group and col != value), "")

    value = (
        value
        or detect("", _VALUE)
        or next((name for name in amounts if name != group and keys[name] not in _COST | _TARGET | _GROUP), "")
    )
    if not value:
        value = next((name for name in amounts if name != group), "")
    cost = detect(cost, _COST)
    target = detect(target, _TARGET)
    measures = [col for col in (value, cost, target) if col]
    if (
        not value
        or len(set(measures)) != len(measures)
        or group in measures
        or any(name not in amounts for name in measures)
        or len(set().union(*(amounts[name][1] for name in measures))) > 1
    ):
        raise _Error(missing)

    groups = (
        [group]
        if group
        else sorted((c for c in columns if c not in measures), key=lambda c: (keys[c] not in _GROUP, c in amounts))
    )
    for candidate in groups:
        index = columns.index(candidate)
        labels = [_label(row[index]) for row in detail]
        if all(labels) and max(map(len, labels)) <= 80 and len(set(labels)) <= MAX_GROUPS:
            group = candidate
            break
    else:
        raise _Error(
            tr(
                "Choisissez une colonne complète avec 24 groupes maximum et des libellés de 80 caractères ou moins.",
                "Choose a complete column with up to 24 groups and labels of up to 80 characters.",
            )
        )

    totals = {name: sum(amounts[name][0]) for name in measures}
    buckets = {}
    for i, label in enumerate(labels):
        bucket = buckets.setdefault(label, dict.fromkeys(measures, Decimal(0)))
        for name in measures:
            bucket[name] += amounts[name][0][i]
    items = [
        {
            "label": label,
            "value": _json_number(bucket[value], tr),
            "cost": _json_number(bucket.get(cost), tr),
            "target": _json_number(bucket.get(target), tr),
        }
        for label, bucket in buckets.items()
    ]
    return dict(
        sheets=sheets,
        sheet=sheet,
        columns=columns,
        numeric=list(amounts),
        group=group,
        value=value,
        cost=cost,
        target=target,
        rows=len(detail),
        items=items,
        total=_json_number(totals[value], tr),
        total_cost=_json_number(totals.get(cost), tr),
        total_target=_json_number(totals.get(target), tr),
        warnings=warnings,
    )
