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
from itertools import chain, islice
from typing import NamedTuple
from unicodedata import category

from birds.harness.analysis.cells import date_order, plain
from birds.harness.analysis.table import sniff_separator
from birds.harness.textcodec import decode_bytes, looks_binary

MAX_BYTES = 4 * 1024 * 1024
MAX_ROWS = 50_000
MAX_COLS = 256
MAX_CELLS = 600_000
HEADER_SCAN = 64
MAX_GROUPS = 24
_SHEET_CHOICE = (
    'Plusieurs feuilles sont visibles. Précisez `sur la feuille "Ventes"` pour un seul classeur ou un nom commun '
    'ou `sur les feuilles "Janvier" et "Février"` dans l’ordre des fichiers.',
    'Several sheets are visible. Specify `on sheet "Sales"` for one workbook or a shared name '
    'or `on sheets "January" and "February"` in file order.',
)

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
    "ca ht",
    "ca ttc",
    "recette",
    "sales amount",
    "net sales",
    "net revenue",
    "total sales",
    "total revenue",
    "total amount",
    "chiffre d affaires ht",
    "chiffre d affaires ttc",
    "chiffre d affaires net",
    "montant ht",
    "montant ttc",
    "montant total",
    "montant net",
    "ventes nettes",
    "ventes ht",
    "ventes ttc",
}
_COST = {"total cost", "total costs", "cout total", "couts totaux", "cout", "couts", "depense", "depenses", "charges", "cost", "costs", "expenses", "expense"}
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
    "service",
    "agence",
    "segment",
    "zone",
    "canal",
    "department",
    "channel",
    "status",
    "statut",
}
_TOTAL = {"total", "totaux", "total general", "total global", "grand total", "subtotal", "sous total", "sum", "somme"}
_ID = re.compile(
    r"\b(?:id|ids|identifiant|identifier|uuid|ref|reference|code|numero|matricule|sku|siren|siret|iban|zip|postal|tel|telephone|phone|barcode|index)\b"
)
_RATE = re.compile(
    r"\b(?:taux|ratio|pct|percent(?:age)?|pourcentage|rate|part|moyen(?:ne)?s?|avg|mean|average|score|mediane?|unitaire|unit (?:price|cost)|prix|price|temperature|age|latitude|longitude|cost per|cout par|tarif)\b"
)
_TIME = {"periode", "mois", "annee", "date", "trimestre", "semaine", "period", "year", "month", "quarter", "week"}
_NUMBER = re.compile(r"^[€$£( +−-]*\d[\d., '  ]*(?:€|£|\$|EUR|USD|GBP|%|‰|\))?$", re.I)
_CODES = r"(?:EUR|EUROS?|USD|GBP|CHF|CAD|JPY)\b"
_CURRENCY = re.compile(r"[€$£]|\b" + _CODES, re.I)
_HEADER_UNIT = re.compile(r"(?<!\w)[km]\s*(?:[€$£]|" + _CODES + ")|" + _CURRENCY.pattern, re.I)
_SYMBOL = {"EUR": "€", "EURO": "€", "EUROS": "€", "GBP": "£", "USD": "$"}
_CURRENCY_COLUMNS = {"devise", "monnaie", "currency", "currency code", "code devise"}
_LEVEL = re.compile(r"\b(?:loyers?|rents?|rental|prix|prices?|indices?|index|m2|cout unitaire|unit cost)\b")
_PER_AREA = re.compile(r"(?:/|\bpar\b|\bper\b)\s*m(?:²|\^?2)\b", re.I)
_GENERIC_VALUE = {"value", "valeur", "montant", "amount"}
_SOURCE = re.compile(r"^sources?(?:\s*[:：–—-]|\s*$)", re.I)


def _currency(symbol):
    if symbol[:1].lower() in ("k", "m") and _HEADER_UNIT.fullmatch(symbol):
        return symbol[0].lower() + _currency(symbol[1:].strip())
    return _SYMBOL.get(symbol.upper(), symbol.upper())


class _Error(ValueError):
    """Only our own translated messages may cross the API boundary."""


class _SheetChoice(_Error):
    """Visible tab labels for the picker, kept out of assistant messages."""

    def __init__(self, names, tr):
        self.names = names
        super().__init__(tr(
            "Plusieurs feuilles contiennent des données. Précisez la feuille dans votre demande (sur la feuille « Ventes »).",
            'Several worksheets contain data. Specify a sheet in your request (on sheet "Sales").',
        ))


class _Money(NamedTuple):
    value: int | float
    unit: str
    per_area: bool = False


def _key(label: str) -> str:
    label = re.sub(r" \(\d{1,3}\)$", "", label).replace("’", " ")
    return " ".join(re.findall("[a-z0-9]+", plain(_HEADER_UNIT.sub(" ", label))))


def _label(v) -> str:
    if v is None:
        return ""
    if isinstance(v, _Money):
        return str(v.value)
    if isinstance(v, dt.datetime) and v.time() == dt.time():
        return v.date().isoformat()
    return " ".join(str(v).split())


def _csv_rows(raw, tr):
    text = decode_bytes(raw)[0]
    if looks_binary(raw, text) or "\ufffd" in text:
        raise _Error(tr("Enregistrez le CSV en UTF-8.", "Save the CSV as UTF-8."))
    sep = sniff_separator(
        [line for line in text.split("\n", HEADER_SCAN + 8)[: HEADER_SCAN + 8] if any(c in line for c in ",;\t|")][-40:]
    )
    if text[:4].lower() == "sep=" and text[4:5] in (";", ",", "\t", "|"):
        sep, text = text[4], text.partition("\n")[2]
    yield from csv.reader(io.StringIO(text, newline=""), delimiter=sep, strict=True)


def _header(sample):
    """Prefer named columns above a run of data over titles, notes and repeated headers."""
    best = (-1, 0)
    for i, row in enumerate(sample[:HEADER_SCAN]):
        labels = [_label(v) for v in row]
        present = [v for v in labels if v]
        if not present or i + 1 >= len(sample):
            continue
        if any(_NUMBER.fullmatch(v) and not re.fullmatch(r"(?:19|20)\d{2}", v) for v in present):
            continue
        names = {_key(v) for v in present}
        if len(row) < 2 and not names.intersection(_GROUP | _VALUE):
            continue
        body = [r for r in sample[i + 1 : i + 9] if sum(v not in (None, "") for v in r) >= 2]
        if not body:
            continue
        numerical = set()
        for r in body:
            numerical.update(
                j
                for j, v in enumerate(r)
                if type(v) in (int, float, _Money)
                or isinstance(v, str)
                and len(v) < 80
                and _NUMBER.fullmatch(v.strip())
            )
        score = min(len(present), 8) + min(len(body), 5) + min(len(numerical), 4) * 3
        score += 6 * bool(names & _VALUE) + 4 * bool(names & _GROUP) + 2 * bool(names & (_COST | _TARGET))
        score += 4 * bool(numerical) + 2 * any(_ID.search(n) for n in names)
        if score > best[0]:
            best = (score, i)
        # Do not mistake the next rows of a real numeric table for a later header.
        if (
            len(present) >= 2
            and numerical
            and any(type(v) in (int, float) or _NUMBER.fullmatch(_label(v)) for v in body[0])
        ):
            break
    return best


def _year_label(value):
    if isinstance(value, dt.date):
        return str(value.year)
    label = _label(value)
    return label if re.fullmatch(r"(?:19|20)\d{2}", label) else ""


def _level_cell(value):
    if isinstance(value, _Money) and value.per_area:
        return value._replace(per_area=False)
    if isinstance(value, str):
        return _PER_AREA.sub("", value).strip()
    return value


def _annual_heading(sample, sheet):
    """Only infer a missing header for an explicitly titled, two-column series."""
    title = sheet if _LEVEL.search(_key(sheet)) else ""
    for i, row in enumerate(sample[:HEADER_SCAN]):
        filled = [(j, _label(v)) for j, v in enumerate(row) if _label(v)]
        if len(filled) == 1 and _LEVEL.search(_key(filled[0][1])):
            title = filled[0][1]
        if title and len(filled) == 1 and _year_label(row[filled[0][0]]):
            # Never silently discard a leading year with a missing value.
            return None
        if len(filled) != 2 or not title:
            continue
        (year, _), (measure, _) = filled
        if _year_label(row[year]) and _NUMBER.fullmatch(_label(_level_cell(row[measure]))):
            return i, year, measure, title
    return None


def _possible_measure(value):
    # Look at the original cells. Formulas without cached results still denote
    # data and currency codes in text may be accepted by the amount parser.
    if type(value) in (int, float):
        return True
    if not isinstance(value, str):
        return False
    if value.startswith("="):
        return True
    try:
        _amount(value, ".", set())
        return True
    except (ValueError, InvalidOperation):
        return False


def _select_sheet(book, names, tr):
    if len(names) == 1:
        return names[0]

    # A longer or more detailed table is not necessarily the requested one.
    # Keep automatic selection for a lone data sheet alongside a text cover.
    candidate = None
    best, fallback = -1, names[0]
    for name in names:
        sheet = book[name]
        sheet.reset_dimensions()
        sample = list(islice(sheet.values, HEADER_SCAN + 8))
        if any(len(r) > MAX_COLS for r in sample):
            continue
        score, header = _header(sample)
        if score > best:
            best, fallback = score, name
        if _annual_heading(sample, name) or (score >= 0 and (
            _countable([_key(_label(v)) for v in sample[header]])
            or any(_possible_measure(v) for row in sample[header + 1:] for v in row)
        )):
            if candidate is not None:
                raise _SheetChoice(names, tr)
            candidate = name
    return candidate or fallback


def _unknown_currency_symbol(text):
    return any(c not in "€$£" and category(c) == "Sc" for c in text)


def _styled_number(value, fmt, tr, *, comparison=False):
    if not fmt or fmt == "General" or type(value) not in (int, float):
        return value
    if "%" in fmt or "‰" in fmt:
        return str(Decimal(str(value)) * 100) + "%"
    # A numeric code can be formatted as 0001 while another row is really "1".
    # The raw integer is unchanged if this turns out to be the amount column.
    if comparison and fmt.startswith("00") and not fmt.strip("0") and int(value) == value:
        return ("-" if value < 0 else "") + str(abs(int(value))).zfill(min(len(fmt), 81))
    # Excel formats use [$€-40C] for euros and [$-409] for a locale, not dollars.
    token = r"\[\$([^\]-]*)(?:-[^\]]*)?\]"
    if comparison and (
        any(code and not _HEADER_UNIT.fullmatch(code) for code in re.findall(token, fmt))
        or _unknown_currency_symbol(fmt)
        or re.search(r"(?<![A-Z])(?![KM]\$)[A-Z]{1,3}\$", fmt, re.I)
    ):
        raise _Error(tr(
            "La devise du format est inconnue. Précisez la devise dans une colonne et utilisez des nombres simples.",
            "Unrecognized currency format. Use plain numbers and provide a currency column.",
        ))
    fmt = re.sub(token, r" \1 ", fmt)
    units = _HEADER_UNIT if comparison else _CURRENCY
    symbols = {_currency(s) for s in units.findall(fmt)}
    if len(symbols) > 1:
        raise ValueError
    if _PER_AREA.search(fmt.replace("\\", "").replace('"', "")):
        return _Money(value, symbols.pop() if symbols else "", per_area=True)
    return _Money(value, symbols.pop()) if symbols else value


def _xlsx(raw, requested, tr, warnings, *, comparison=False, names_only=False):
    from openpyxl import load_workbook

    from birds.canvas.officemap import check_zip
    from birds.web.workbook_window import _part

    check_zip(raw)
    hidden_parts = set()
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
                # Read-only worksheets do not expose filters' hidden rows or hidden columns.
                # Check during archive validation but only reject the selected sheet.
                if re.search(rb"""\b(?:hidden|zeroHeight)\s*=\s*["'](?!0["']|false["'])""",
                             xml.replace(b"\0", b"")):
                    hidden_parts.add(name)
                if lower == "[content_types].xml" and b"macroenabled" in xml.lower():
                    raise ValueError

    # Streaming reads cannot expand a bogus worksheet dimension into a full in-memory
    # grid. Ignore the advertised range in both passes so bad metadata cannot clip rows.
    def load(cached):
        return load_workbook(io.BytesIO(raw), read_only=True, data_only=cached, keep_links=False)

    book = load(False)
    try:
        names = [s.title for s in book.worksheets if s.sheet_state == "visible"]
        if len(names) > 64:
            raise _Error(tr("Limitez le classeur à 64 feuilles.", "Use at most 64 worksheets."))
        invalid = tr("Choisissez une feuille visible du classeur.", "Choose a visible worksheet.")
        if not names:
            raise _Error(invalid)
        if names_only:
            return names
        # Chat replies refer to positions among visible sheets only. Never interpolate
        # an uploaded tab title into a command, or count a hidden tab as a choice.
        if type(requested) is int:
            if not 1 <= requested <= len(names):
                raise _Error(invalid)
            requested = names[requested - 1]
        if requested and requested not in names:
            raise _Error(invalid)
        if comparison and not requested and len(names) > 1:
            raise _Error(tr(*_SHEET_CHOICE))
        selected = requested or _select_sheet(book, names, tr)
        original = book[selected]
        if original._worksheet_path in hidden_parts:
            raise _Error(tr(
                "La feuille contient des lignes ou colonnes masquées. Affichez-les ou exportez les données à analyser.",
                "Some rows or columns are hidden. Unhide them or export the data to analyse.",
            ))
        original.reset_dimensions()
        values_book = load(True)
        try:
            sheet = values_book[selected]
            sheet.reset_dimensions()
            cached = False
            rows = []
            cells = 0
            for row, source in zip(sheet, original, strict=True):
                if len(rows) >= MAX_ROWS + HEADER_SCAN:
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
                    # A trailing format comma scales the displayed value by 1,000. Reading
                    # the raw cell with its display suffix would mislabel e.g. 1,000 as 1,000 k€.
                    if (comparison and type(cell.value) in (int, float)
                            and re.search(r"[0#?],+(?![,0#?])", cell.number_format or "")):
                        raise _Error(tr(
                            "Le format change l’échelle des nombres. Utilisez les montants en unités simples.",
                            "Number formatting scales the amounts. Use unscaled amounts in both files.",
                        ))
                    values.append(_styled_number(cell.value, cell.number_format, tr, comparison=comparison))
                while values and values[-1] is None:
                    values.pop()
                cells += len(values)
                if len(values) > MAX_COLS or cells > MAX_CELLS + MAX_COLS * HEADER_SCAN:
                    raise _Error(_size_error(tr))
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
            values_book.close()
    finally:
        book.close()


def _size_error(tr):
    return tr(
        "Limitez le tableau à 50 000 lignes, 256 colonnes et 600 000 cellules.",
        "Use up to 50,000 rows, 256 columns and 600,000 cells.",
    )


def _unique(name, used):
    n, suffix = 1, ""
    while True:
        candidate = name[: 80 - len(suffix)].rstrip() + suffix
        if candidate.casefold() not in used:
            used.add(candidate.casefold())
            return candidate
        n += 1
        suffix = f" ({n})"


def _table(source, tr, warnings, *, sheet=""):
    source = iter(source)
    sample = list(islice(source, HEADER_SCAN + 8))
    if any(len(r) > MAX_COLS for r in sample):
        raise _Error(_size_error(tr))
    score, offset = _header(sample)
    annual = _annual_heading(sample, sheet)
    if annual and (score < 0 or offset >= annual[0] or sum(bool(_label(v)) for v in sample[offset]) < 2):
        start, year, measure, title = annual
        header = [""] * (measure + 1)
        header[year], header[measure] = tr("Année", "Year"), title
        sample = [header, *sample[start:]]
        score, offset = 1, 0
        warnings.append(
            tr(
                "En-têtes déduits du titre et de la colonne des années.",
                "Headers inferred from the title and the year column.",
            )
        )
    if score < 0:
        raise _Error(
            tr(
                "Placez des en-têtes au-dessus des données sur l’une des 64 premières lignes.",
                "Place column headers above the data in the first 64 rows.",
            )
        )
    header = [_label(v) for v in sample[offset]]
    if offset:
        warnings.append(
            tr(
                f"Bird a repéré les en-têtes à la ligne {offset + 1}.",
                f"Bird found the column headers on row {offset + 1}.",
            )
        )
        # Merged headers such as "Service | 2024 |   | 2025 |  " above
        # " | Prévu | Réel | Prévu | Réel". Keep the years visible in the selector.
        previous = list(map(_label, sample[offset - 1]))
        if sum(bool(re.fullmatch(r"(19|20)\d\d", v)) for v in previous) >= 2:
            year = ""
            for i, col in enumerate(header):
                top = previous[i] if i < len(previous) else ""
                if top:
                    year = top if re.fullmatch(r"(19|20)\d\d", top) else ""
                if not col:
                    header[i] = top
                elif year:
                    header[i] = f"{col} {year}"
    rows, used = [], set()
    duplicates = 0
    footer = False
    for row in chain(sample[offset + 1 :], source):
        if len(row) > MAX_COLS:
            raise _Error(_size_error(tr))
        labels = [_label(cell) for cell in row]
        if not any(labels):
            continue
        first = next(label for label in labels if label)
        if rows and _SOURCE.match(first) and not any(_NUMBER.fullmatch(v) for v in labels):
            footer = True
            continue
        if footer:
            raise _Error(
                tr(
                    "Séparez les tableaux placés de part et d’autre de la source.",
                    "Separate the tables above and below the source note.",
                )
            )
        if len(row) > len(header) and any(labels[len(header) :]):
            if not sheet:
                raise _Error(
                    tr(
                        "Des cellules sont en dehors du tableau. Vérifiez les séparateurs.",
                        "Values fall outside the table. Check the separators.",
                    )
                )
            header.extend([""] * (len(row) - len(header)))
        if labels == header:
            duplicates += 1
            continue
        used.update(i for i, text in enumerate(labels) if text)
        rows.append(row)
        if len(rows) > MAX_ROWS or len(rows) * len(header) > MAX_CELLS:
            raise _Error(_size_error(tr))
    if len(used) < 2:
        raise _Error(tr("Ajoutez au moins deux colonnes de données.", "Provide at least two columns of data."))
    if duplicates:
        warnings.append(tr("En-têtes répétés ignorés.", "Repeated headers excluded."))
    if footer:
        warnings.append(
            tr("La mention de source est exclue des données.", "The source note was excluded from the data.")
        )
    indices = sorted(used)
    seen = set()
    columns = [
        _unique(header[i] if header[i] not in ("", "-") else tr(f"Colonne {i + 1}", f"Column {i + 1}"), seen)
        for i in indices
    ]
    if any(header[j] != label for j, label in zip(indices, columns, strict=True)):
        warnings.append(
            tr(
                "Les en-têtes manquants, longs ou identiques ont reçu des libellés distincts.",
                "Missing, long or duplicate headers have been given distinct labels.",
            )
        )
    if len(indices) != len(header):
        warnings.append(tr("Colonnes entièrement vides ignorées.", "Empty columns excluded."))
    title = next(
        (_label(v) for row in sample[:offset] for v in row if isinstance(v, str) and _LEVEL.search(_key(v))),
        "",
    )
    return columns, [[r[i] if i < len(r) else None for i in indices] for r in rows], title


def _decimal_mark(token):
    """Only a single separator in e.g. 1,234 could be either grouping or decimal."""
    if "," in token and "." in token:
        return "," if token.rfind(",") > token.rfind(".") else "."
    sep = "," if "," in token else "."
    if token.count(sep) > 1:  # 1,234,567
        return "." if sep == "," else ","
    if re.fullmatch(r"[1-9]\d{0,2}[.,]\d{3}", token):
        return None
    return sep  # 0,123, 1234,567 and 1,2345 are all unambiguous.


def _amount(v, decimal, units):
    """No float conversion for CSV. Require valid grouping and reject rates, errors and non-finite values."""
    if isinstance(v, _Money):
        if v.per_area:
            raise ValueError  # Only the dedicated series reader can consume levels.
        if v.unit:
            units.add(v.unit)
        v = v.value
    if isinstance(v, str):
        s = v.strip().replace("−", "-")
        if len(s) > 80:
            raise ValueError
        if s.startswith("(") and s.endswith(")"):
            s = "-" + s[1:-1].strip()
        for marker in _CURRENCY.finditer(s):
            if s[: marker.start()].strip() not in ("", "+", "-") and s[marker.end() :].strip():
                raise ValueError
            units.add(_currency(marker.group()))
        s = re.sub(r"[\s\u202f\xa0]", " ", _CURRENCY.sub("", s).strip())
        if s.startswith("(") and s.endswith(")"):
            s = "-" + s[1:-1].strip()
        if "," in s or "." in s:
            decimal = _decimal_mark(s.lstrip("+-")) or decimal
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


def _decimal_style(data, lang):
    """Return the decimal mark and whether only the UI language could decide it."""
    marks = set()
    ambiguous = False
    for cell in data:
        if not isinstance(cell, str) or len(cell) > 80:
            continue
        match = re.search(r"\d[\d.,\s]*", cell)
        if not match:
            continue
        token = match.group().strip()
        if "," in token or "." in token:
            if mark := _decimal_mark(token):
                marks.add(mark)
            else:
                ambiguous = True
    if len(marks) == 1:
        return marks.pop(), False
    if not ambiguous:
        return "", False  # Every value can be read independently.
    if marks:
        return None, False  # Conflicting evidence for at least one ambiguous cell.
    return ("." if lang == "en" else ","), True


def _decimal_warning(tr):
    return tr(
        "Séparateurs ambigus. Bird a utilisé la virgule comme séparateur décimal. Vérifiez les montants.",
        "Ambiguous separators. Bird used the point as the decimal separator. Check the amounts.",
    )


def _amounts(column, data, lang):
    style, _ = _decimal_style(data, lang)
    return _parse_amounts(column, data, style)


def _parse_amounts(column, data, style):
    if style is None or "%" in column or "‰" in column:
        return None
    style = style or "."
    units = {_currency(unit) for unit in _HEADER_UNIT.findall(column)}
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


def _identifier(key):
    return bool(
        _ID.search(key)
        or re.match(r"^(?:n|no|number|num) (?:de )?(?:client|commande|dossier|facture|ticket|order|invoice)", key)
        or key.endswith(("number", "orderid", "ticketid", "userid", "customerid"))
    )


def _temporal(key):
    return key in _TIME or key.startswith(("date ", "year ", "annee ")) or key.endswith((" date", " year"))


def _non_additive(key):
    return _temporal(key) or _identifier(key) or _RATE.search(key) or _LEVEL.search(key)


def _check_currency(keys, detail, units, tr):
    for i, key in enumerate(keys.values()):
        if key not in _CURRENCY_COLUMNS:
            continue
        currencies = {_currency(_label(row[i])) for row in detail}
        declared = {unit.lstrip("km") for unit in units}
        if len(currencies | declared) != 1 or "" in currencies:
            raise _Error(
                tr(
                    "Utilisez une seule devise pour tous les montants. Bird ne convertit pas les devises.",
                    "Use a single currency for all amounts. Bird does not convert currencies.",
                )
            )


def _per_area(v):
    if isinstance(v, _Money):
        return v.per_area
    return isinstance(v, str) and bool(_PER_AREA.search(v))


def _annual_series(detail, keys, context, group, value, cost, target, lang, tr):
    """A level is observed once per period. No synthetic totals, profits or targets."""
    columns = list(keys)
    title = _key(context)
    titled = bool(_LEVEL.search(title))
    area = {c for i, c in enumerate(columns) if _per_area(c) or any(_per_area(row[i]) for row in detail)}
    # A title may identify the intended series among multiple territories.
    # A separate rate/variation column does not make an annual rent additive.
    matches = {
        c
        for c, key in keys.items()
        if titled
        and len(key) >= 3
        and f" {key} " in f" {title} "
        and key not in _VALUE | {"evolution", "variation", "change", "growth", "trend"}
    }
    levels = [
        c
        for c, key in keys.items()
        if (_LEVEL.search(key) or c in area or titled and (key in _GENERIC_VALUE or c in matches))
        and not _temporal(key)
        and "%" not in c
        and "‰" not in c
    ]
    if not levels or value and value not in levels:
        return None
    if not value and any(key in _VALUE for c, key in keys.items() if c not in levels):
        return None
    year = group or next((c for c, key in keys.items() if _temporal(key)), "")
    if not year and len(columns) == 2:
        year = next((c for c in columns if c not in levels), "")
    if not year or year in levels:
        return None
    index = columns.index(year)
    years = [_year_label(row[index]) for row in detail]
    if not any(years):
        return None
    if not all(years) or not 2 <= len(years) <= MAX_GROUPS or len(set(years)) != len(years):
        raise _Error(
            tr(
                "Pour cette évolution, utilisez 2 à 24 années avec une seule valeur par année. Bird ne les additionne pas.",
                "For this trend, use 2 to 24 years with one observation per year. Bird does not sum these values.",
            )
        )
    if cost not in ("", "-") or target not in ("", "-"):
        raise _Error(
            tr(
                "Retirez les coûts et objectifs pour afficher cette évolution.",
                "Remove costs and targets to show this trend.",
            )
        )
    if not value and len(levels) > 1:
        preferred = [c for c in levels if c in matches]
        if not preferred and titled and not any(_LEVEL.search(keys[c]) for c in levels):
            preferred = [c for c in levels if keys[c] in _GENERIC_VALUE]
        if len(preferred) != 1:
            raise _Error(
                tr(
                    "Plusieurs séries annuelles sont possibles. Précisez la colonne à suivre ou gardez une seule série.",
                    "Several annual series are possible. Specify the column to track or keep just one series.",
                )
            )
        value = preferred[0]
    value = value or levels[0]
    series = {}
    for col in levels:
        pos = columns.index(col)
        if col in area:
            # A plain Excel currency format may inherit the denominator from
            # its header. An explicit text amount in euros is never €/m².
            mixed = any(
                isinstance(v, _Money)
                and not v.per_area
                and not _per_area(col)
                or isinstance(v, str)
                and _CURRENCY.search(v)
                and not _per_area(v)
                for v in (row[pos] for row in detail)
            )
            if mixed:
                if col != value:
                    continue
                raise _Error(
                    tr(
                        "La série mélange des montants par m² et des montants sans unité de surface. Utilisez la même unité pour chaque année.",
                        "The series mixes amounts per m² with amounts without an area unit. Use the same unit for each year.",
                    )
                )
        parsed = _amounts(col, [_level_cell(row[pos]) for row in detail], lang)
        if parsed:
            series[col] = parsed
    if value not in series:
        raise _Error(
            tr(
                "Vérifiez les valeurs et les unités de la série annuelle.",
                "Check the annual series for missing values or inconsistent units.",
            )
        )
    observations, units = series[value]
    _check_currency(keys, detail, units, tr)
    unit = ""
    if value in area and not _per_area(value):
        currency = next(iter(units), "")
        unit = f"{currency}/m²" if currency else tr("par m²", "per m²")
    return dict(
        trend=True,
        group=year,
        value=value,
        numeric=list(series),
        cost="",
        target="",
        rows=len(detail),
        items=[
            {"label": y, "value": _json_number(v, tr), "cost": None, "target": None}
            for y, v in sorted(zip(years, observations, strict=True))
        ],
        total=None,
        total_cost=None,
        total_target=None,
        **({"unit": unit} if unit else {}),
    )


def _total_marker(label):
    key = _key(label)
    if (
        key in {"subtotal", "sous total"}
        or key.startswith(("sous total ", "subtotal "))
        or key.endswith((" sous total", " subtotal"))
    ):
        return "subtotal"
    if key in _TOTAL or key in {"total ttc", "total ht"} or key.startswith(("total general ", "grand total ")):
        return "total"
    return ""


def _confirmed_style(column, cells, total):
    """Use a printed total to break a tie only when exactly one reading balances."""
    matches = []
    for style in (",", "."):
        check = _parse_amounts(column, (*cells, total), style)
        if check and sum(check[0][:-1]) == check[0][-1]:
            matches.append(style)
    return matches[0] if len(matches) == 1 else None


def _named_total(row, detail, dimensions, keys, lang, last, start_of_block):
    # "Total Energies" can be a business name. Require independent corroboration
    # from all available measures for a trailing total or a contiguous group.
    if not detail:
        return ""
    for i in dimensions:
        if not isinstance(row[i], str):
            continue
        key = _key(row[i])
        if not (key.startswith("total ") or key.endswith(" total")):
            continue
        group = key.removeprefix("total ").removesuffix(" total")
        start = len(detail)
        while start > start_of_block and isinstance(detail[start - 1][i], str) and _key(detail[start - 1][i]) == group:
            start -= 1
        if start < len(detail) and _balances(row, detail[start:], keys, lang):
            return "subtotal" if start or not last else "total"
        if last and _balances(row, detail, keys, lang):
            return "total"
    return ""


def _balances(row, detail, keys, lang):
    matches = False
    for i, (cell, key) in enumerate(zip(row, keys.values(), strict=True)):
        if _non_additive(key) or cell in (None, "") or not _amounts("", [cell], lang):
            continue
        cells = [r[i] for r in detail]
        style, assumed = _decimal_style(cells, lang)
        if assumed:
            style = _confirmed_style("", cells, cell) or style
        parsed = _parse_amounts("", [*cells, cell], style)
        if parsed:
            if sum(parsed[0][:-1]) != parsed[0][-1]:
                return False
            matches |= parsed[0][-1] != 0
    return matches


def _countable(keys):
    # Count rows only for identifiable records, never as a fallback for failed numeric parsing.
    for key in keys:
        if _identifier(key) and (
            key in ("id", "identifiant", "identifier", "uuid")
            or any(
                word in key
                for word in (
                    "commande",
                    "dossier",
                    "facture",
                    "ticket",
                    "order",
                    "invoice",
                    "record",
                    "client",
                    "projet",
                    "transaction",
                )
            )
        ):
            return True
    return False


def _time_keys(labels, warnings, tr):
    order = "%m/%d/%Y" if date_order(labels) == "mdy" else "%d/%m/%Y"
    months = []
    for value in labels:
        try:
            day = dt.date.fromisoformat(value)
        except ValueError:
            if not re.fullmatch(r"\d{1,2}/\d{1,2}/\d{4}", value):
                return labels
            try:
                day = dt.datetime.strptime(value, order).date()
            except ValueError:
                return labels
        months.append(day.isoformat()[:7])
    if len(set(months)) <= MAX_GROUPS:
        warnings.append(tr("Dates regroupées par mois.", "Dates grouped by month."))
        return months
    warnings.append(tr("Dates regroupées par année.", "Dates grouped by year."))
    return [v[:4] for v in months]


def _include_year(labels, keys, group, detail, warnings, tr):
    if keys[group] not in {"mois", "month", "trimestre", "quarter", "week", "semaine"}:
        return labels
    index = next((i for i, key in enumerate(keys.values()) if key in {"year", "annee"}), None)
    if index is None or any(re.search(r"\b(?:19|20)\d{2}\b", label) for label in labels):
        return labels
    years = [_label(row[index]) for row in detail]
    if len(set(years)) < 2 or not all(re.fullmatch(r"(?:19|20)\d{2}", y) for y in years):
        return labels
    warnings.append(tr("Les périodes sont distinguées par année.", "Periods are separated by year."))
    return [f"{label} {year}" for label, year in zip(labels, years, strict=True)]


def _visible(buckets, measures, value, warnings, tr):
    if len(buckets) <= MAX_GROUPS:
        return buckets
    # The display and the slide chart have 24 positions. Keep every source line
    # and use the same set of groups for the main measure, cost and target.
    keep = set(sorted(buckets, key=lambda key: abs(buckets[key][value]), reverse=True)[: MAX_GROUPS - 1])
    displayed = {k: v for k, v in buckets.items() if k in keep}
    count = len(buckets) - len(keep)
    other = _unique(tr(f"Autres ({count})", f"Other ({count})"), {k.casefold() for k in buckets})
    displayed[other] = {m: sum(v[m] for k, v in buckets.items() if k not in keep) for m in measures}
    warnings.append(
        tr(
            f"Les 23 groupes les plus importants en valeur absolue sont détaillés. Les {count} autres sont réunis sans modifier les totaux.",
            f"The 23 largest groups by absolute value are shown separately. The other {count} are combined without changing totals.",
        )
    )
    return displayed


def _archived_tables(raw: bytes, tr) -> list[tuple[str, bytes]]:
    """Read the bounded table members in memory. No extraction to disk or recursive zip handling."""
    import stat

    if not raw.startswith(b"PK\x03\x04") or raw.count(b"PK\x01\x02") > 256:
        raise _Error(tr("Archive invalide ou trop volumineuse.", "Invalid or oversized archive."))
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        files = archive.infolist()
        if len(files) > 256:
            raise _Error(tr("Trop de fichiers dans le ZIP.", "Too many files in the ZIP archive."))
        tables = []
        for f in files:
            parts = f.orig_filename.replace("\\", "/").split("/")
            if (".." in parts or not parts[0] or ":" in parts[0] or "\x00" in f.orig_filename
                    or stat.S_ISLNK(f.external_attr >> 16) or f.flag_bits & 1):
                raise _Error(tr("Utilisez une archive simple sans mot de passe.", "Use a simple, unencrypted archive."))
            if f.is_dir() or "__MACOSX" in parts or parts[-1].startswith((".", "~$")):
                continue
            if parts[-1].lower().endswith((".csv", ".tsv", ".xlsx")):
                tables.append(f)
        if not tables:
            raise _Error(tr("Joignez un ZIP contenant un tableau CSV, TSV ou XLSX.",
                            "Attach a ZIP containing a CSV, TSV or XLSX table."))
        # One file per order, per month… is one table in several files. The whole set keeps the single-file limit.
        if (any(item.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED) or item.file_size <= 0
                for item in tables) or sum(item.file_size for item in tables) > MAX_BYTES):
            raise _Error(tr("Le tableau doit être lisible et limité à 4 Mio.", "Use a readable table up to 4 MiB."))
        out = []
        for item in tables:
            with archive.open(item) as stream:
                data = stream.read(MAX_BYTES + 1)
            if not data or len(data) != item.file_size:
                raise _Error(tr("Archive incomplète.", "Incomplete archive."))
            out.append((item.filename, data))
        return out


def _same_cell(cell) -> str:
    """One cell as the duplicate guard compares it: a number whatever its type or decimal mark, else its label."""
    text = _label(cell).casefold()
    plain_number = text.replace("\u202f", "").replace("\xa0", "").replace(" ", "")
    for form in (plain_number, plain_number.replace(",", ".")):
        try:
            return repr(round(float(form), 9) + 0.0)
        except ValueError:
            continue
    return text


def _merged_tables(members, tr, warnings) -> list:
    """Several files with the same columns become one table. Anything else is refused by name, never guessed."""
    rows, header, first, seen = [], None, "", {}
    short = lambda n: n.replace("\\", "/").rsplit("/", 1)[-1][:60]  # noqa: E731
    for name, data in sorted(members):
        if name.lower().endswith(".xlsx"):
            source = _xlsx(data, "", tr, [])[2]
        else:
            source = _csv_rows(data, tr)
        table = [list(row) for row in source if any(_label(cell) for cell in row)]
        if not table:
            continue
        key = [_label(cell).casefold() for cell in table[0]]
        while key and not key[-1]:
            key.pop()
        if header is None:
            header, first = key, name
            rows.append(table[0])
        elif key != header:
            raise _Error(tr(
                f"Les fichiers du ZIP n’ont pas les mêmes colonnes (« {short(first)} » et « {short(name)} »). "
                "Joignez des tableaux de même structure, ou un seul tableau.",
                f"The files in the ZIP do not share the same columns (“{short(first)}” and “{short(name)}”). "
                "Attach tables with the same structure, or a single table.",
            ))
        # The same export twice (a.csv and its copy b.tsv) would double every total: never merged.
        # compared as data, not as text: « 10 » in a CSV and 10 in a workbook, another row order, another separator
        body = tuple(sorted(tuple(_same_cell(cell) for cell in row[:len(header)]) for row in table[1:]))
        if body in seen:
            raise _Error(tr(
                f"« {short(seen[body])} » et « {short(name)} » contiennent les mêmes lignes. "
                "Joignez un ZIP contenant un seul exemplaire de chaque tableau.",
                f"“{short(seen[body])}” and “{short(name)}” hold the same rows. "
                "Attach a ZIP containing a single copy of each table.",
            ))
        seen[body] = name
        rows.extend(table[1:])
        if len(rows) > MAX_ROWS + 1:
            raise _Error(_size_error(tr))
    if header is None or len(rows) < 2:
        raise _Error(tr("Ajoutez les lignes de détail.", "Add the underlying data rows."))
    count = len(members)
    warnings.append(tr(f"Bird a regroupé les {count} fichiers du ZIP, qui ont les mêmes colonnes.",
                       f"Bird merged the {count} files of the ZIP, which share the same columns."))
    return rows


def analyze(
    filename: str,
    raw: bytes,
    *,
    sheet: str | int = "",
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
        merged = None
        if filename.lower().endswith(".zip"):
            members = _archived_tables(raw, tr)
            if len(members) == 1:
                filename, raw = members[0]
            else:
                merged = _merged_tables(members, tr, warnings)
        if merged is not None:
            sheets, sheet, source = [], "", merged
        elif filename.lower().endswith(".xlsx"):
            sheets, sheet, source = _xlsx(raw, sheet, tr, warnings)
        elif filename.lower().endswith((".csv", ".tsv")) and not sheet:
            sheets, source = [], _csv_rows(raw, tr)
        else:
            raise _Error(tr("Choisissez un fichier CSV ou XLSX.", "Choose a CSV or XLSX file."))
        columns, rows, title = _table(source, tr, warnings, sheet=sheet)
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
    dimensions = [i for i, col in enumerate(columns) if i < 2 or keys[col] in _GROUP or col == group]
    detail, totals_rows = [], []
    # A group cannot run across a previous subtotal. Bound the total work of
    # matching consecutive groups, even for repeated roll-ups in long files.
    start_of_block = 0
    for row in rows:
        marker = next((kind for i in dimensions if isinstance(row[i], str) and (kind := _total_marker(row[i]))), "")
        if not marker:
            marker = _named_total(row, detail, dimensions, keys, lang, row is rows[-1], start_of_block)
        if not marker:
            detail.append(row)
        else:
            start_of_block = len(detail)
            if marker == "total":
                totals_rows.append(row)
    if not detail:
        raise _Error(tr("Ajoutez les lignes de détail.", "Add the underlying data rows."))
    if len(detail) != len(rows):
        excluded = len(rows) - len(detail)
        warnings.append(
            tr("Bird a exclu une ligne de total.", "Bird excluded one total row.")
            if excluded == 1
            else tr(f"Bird a exclu {excluded} lignes de total.", f"Bird excluded {excluded} total rows.")
        )

    annual = _annual_series(detail, keys, f"{sheet} {title}", group, value, cost, target, lang, tr)
    if annual:
        position = columns.index(annual["value"])
        if _decimal_style((_level_cell(row[position]) for row in detail), lang)[1]:
            warnings.append(_decimal_warning(tr))
        return dict(sheets=sheets, sheet=sheet, columns=columns, warnings=warnings, **annual)

    amounts, rates, assumed, styles = {}, set(), set(), {}
    for i, (column, data) in enumerate(zip(columns, zip(*detail, strict=True), strict=True)):
        additive = not _non_additive(keys[column])
        style, needs_locale = _decimal_style(data, lang) if additive else ("", False)
        if needs_locale and len(totals_rows) == 1:
            if hint := _confirmed_style(column, data, totals_rows[0][i]):
                style, needs_locale = hint, False
        if additive and (parsed := _parse_amounts(column, data, style)):
            amounts[column] = parsed
            styles[column] = style
            if needs_locale:
                assumed.add(column)
        elif "%" in column or "‰" in column or any(isinstance(v, str) and ("%" in v or "‰" in v) for v in data):
            rates.add(column)
    missing = tr(
        "Choisissez des colonnes numériques complètes, sans pourcentage et de même unité. Pour des taux, des moyennes ou du texte, demandez une analyse à Bird dans le chat.",
        "Choose complete numeric columns in one unit, without percentages. For rates, averages or text, ask Bird to analyse the file in chat.",
    )

    def detect(current, aliases, year=""):
        if current:
            return "" if current == "-" else current
        available = [c for c in columns if c != group and c != value and c not in rates]
        if year:
            return next((c for c in available if keys[c].endswith(year) and keys[c][:-5] in aliases), "")
        candidates = [c for c in available if keys[c] in aliases]
        return next((c for c in candidates if c in amounts), candidates[0] if candidates else "")

    if (
        not amounts
        and _countable(keys.values())
        and not set(keys.values()) & (_VALUE | _COST | _TARGET)
        and not rates
        and not any(_RATE.search(key) for key in keys.values())
    ):
        count = _unique(tr("Nombre de lignes", "Row count"), {c.casefold() for c in columns})
        amounts[count] = ([Decimal(1)] * len(detail), set())
        warnings.append(
            tr(
                "Bird compte les lignes de données, sans additionner les identifiants ni supprimer les doublons.",
                "Bird counts source rows without summing IDs or removing duplicates.",
            )
        )

    periods = {
        keys[c][-4:]
        for c in amounts
        if c in keys and keys[c][:-5] in _VALUE and re.search(r" (?:19|20)\d{2}$", keys[c])
    }
    value = (
        value
        or detect("", _VALUE)
        or (periods and detect("", _VALUE, max(periods)))
        or next((name for name in amounts if name != group and keys.get(name) not in _COST | _TARGET | _GROUP), "")
        or next((name for name in amounts if name != group), "")
    )
    year = keys[value][-4:] if keys.get(value, "")[-4:] in periods else ""
    auto_cost, auto_target = not cost, not target
    cost = detect(cost, _COST, year)
    target = detect(target, _TARGET, year)
    value_key = keys.get(value, "").removesuffix(f" {year}")
    negative_cost = cost in amounts and sum(amounts[cost][0]) < 0
    if negative_cost and not auto_cost:
        raise _Error(
            tr(
                "Les coûts sont négatifs. Vérifiez la convention de signe avant de calculer la marge.",
                "Costs are negative. Check their sign convention before calculating margin.",
            )
        )
    if auto_cost and cost and (value_key not in _VALUE or negative_cost):
        # All clients compute (value - cost) / value. Never infer this from
        # visits vs expenses, or interpret signed accounting debits as profit.
        warnings.append(
            tr(
                "Marge non calculée. Vérifiez que la valeur est un revenu et les coûts des dépenses positives.",
                "Margin not calculated. Check that the value is revenue and costs are positive expenses.",
            )
        )
        cost = ""
    if (
        auto_target
        and target in amounts
        and amounts[target][1]
        and value_key not in _VALUE
        and value in amounts
        and not amounts[value][1]
    ):
        warnings.append(
            tr(
                "Objectif monétaire ignoré. Vérifiez l’unité de la valeur sélectionnée.",
                "Monetary target omitted. Check the unit of the selected value.",
            )
        )
        target = ""
    measures = [col for col in (value, cost, target) if col]
    if (
        not value
        or len(set(measures)) != len(measures)
        or group in measures
        or any(name not in amounts for name in measures)
        or len(set().union(*(amounts[name][1] for name in measures))) > 1
    ):
        raise _Error(missing)

    # A declared currency also applies to an unfamiliar measure ("Réalisé",
    # "Revenus TTC"). A synthetic row count is the only non-amount we create.
    if value in columns or cost or target:
        _check_currency(keys, detail, set().union(*(amounts[name][1] for name in measures)), tr)

    groups = (
        [group]
        if group
        else sorted(
            (c for c in columns if c not in measures),
            key=lambda c: (_identifier(keys[c]), c in amounts, keys[c] not in _GROUP and not _temporal(keys[c])),
        )
    )
    fallback = None
    for candidate in groups:
        # Keep an actual dimension even if it needs an Other bucket. Grouping
        # by an unrelated amount or ID merely because it has fewer values is misleading.
        if fallback and (_identifier(keys[candidate]) or (candidate in amounts and keys[candidate] not in _GROUP)):
            continue
        index = columns.index(candidate)
        labels = [_label(row[index]) for row in detail]
        if not all(labels):
            continue
        choices = len(set(labels))
        if choices <= MAX_GROUPS:
            group = candidate
            break
        if not fallback:
            fallback = (candidate, labels)
    else:
        if not fallback:
            raise _Error(
                tr(
                    "Choisissez une colonne de regroupement sans case vide.",
                    "Choose a grouping column with no empty cells.",
                )
            )
        group, labels = fallback
        if _temporal(keys[group]):
            labels = _time_keys(labels, warnings, tr)

    labels = _include_year(labels, keys, group, detail, warnings, tr)
    totals = {name: sum(amounts[name][0]) for name in measures}
    if assumed.intersection(measures):
        warnings.append(_decimal_warning(tr))
    if len(totals_rows) == 1:
        for name in measures:
            if name not in columns:
                continue
            style = styles[name] or ("." if lang == "en" else ",")
            check = _parse_amounts(name, [totals_rows[0][columns.index(name)]], style)
            if check and check[0][0] != totals[name]:
                warnings.append(
                    tr(
                        "Le total indiqué dans le fichier diffère du détail. Bird utilise la somme des lignes.",
                        "The supplied total differs from the data. Bird uses the sum of the detail rows.",
                    )
                )
                break
    buckets = {}
    for i, label in enumerate(labels):
        bucket = buckets.setdefault(label, dict.fromkeys(measures, Decimal(0)))
        for name in measures:
            bucket[name] += amounts[name][0][i]
    combined = len(buckets) > MAX_GROUPS
    buckets = _visible(buckets, measures, value, warnings, tr)
    if any(len(label) > 80 for label in buckets):
        seen = set()
        buckets = {_unique(label, seen): cells for label, cells in buckets.items()}
        warnings.append(
            tr(
                "Les longs libellés des groupes ont été raccourcis sans fusionner les valeurs.",
                "Long group labels were shortened without merging values.",
            )
        )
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
        **({"combined": True} if combined else {}),
    )
