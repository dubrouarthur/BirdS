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

from birds.harness.analysis.cells import date_order, number_style, plain
from birds.harness.analysis.table import sniff_separator
from birds.harness.textcodec import decode_bytes, looks_binary

MAX_BYTES = 4 * 1024 * 1024
MAX_ROWS = 50_000
MAX_COLS = 256
MAX_CELLS = 600_000
HEADER_SCAN = 64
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
    "ca ht",
    "ca ttc",
    "recette",
    "sales amount",
    "net sales",
    "net revenue",
    "total sales",
    "total revenue",
    "chiffre d affaires ht",
    "montant ht",
    "montant ttc",
    "montant total",
    "montant net",
    "ventes nettes",
    "ventes ht",
    "ventes ttc",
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
    r"\b(?:taux|ratio|pct|percent(?:age)?|pourcentage|rate|part|moyen(?:ne)?s?|avg|mean|average|score|mediane?|unitaire|unit price|prix|price|temperature|age|latitude|longitude)\b"
)
_TIME = {"periode", "mois", "annee", "date", "trimestre", "semaine", "period", "year", "month", "quarter", "week"}
_NUMBER = re.compile(r"^[€$£( +−-]*\d[\d., '  ]*(?:€|£|\$|EUR|USD|GBP|%|‰|\))?$", re.I)
_CURRENCY = re.compile(r"€|\$|£|\b(?:EUR|USD|GBP)\b", re.I)
_SYMBOL = {"EUR": "€", "GBP": "£", "USD": "$"}


class _Error(ValueError):
    """Only our own translated messages may cross the API boundary."""


def _key(label: str) -> str:
    label = re.sub(r" \(\d+\)$", "", label)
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
                if type(v) in (int, float) or isinstance(v, str) and len(v) < 80 and _NUMBER.fullmatch(v.strip())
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


def _select_sheet(book, names):
    if len(names) == 1:
        return names[0]

    def score(name):
        sheet = book[name]
        sheet.reset_dimensions()
        sample = list(islice(sheet.values, HEADER_SCAN + 8))
        if any(len(r) > MAX_COLS for r in sample):
            return -1
        return _header(sample)[0]

    return max(names, key=score)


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
        selected = requested or _select_sheet(book, names)
        sheet = book[selected]
        sheet.reset_dimensions()
        formulas = load(False)
        try:
            original = formulas[selected]
            original.reset_dimensions()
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
                    if isinstance(cell.value, (int, float)) and "%" in (cell.number_format or ""):
                        # A rate must never become an additive KPI by accident.
                        values.append(str(cell.value * 100) + "%")
                    else:
                        values.append(cell.value)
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
            formulas.close()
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


def _table(source, tr, warnings, *, xlsx=False):
    source = iter(source)
    sample = list(islice(source, HEADER_SCAN + 8))
    if any(len(r) > MAX_COLS for r in sample):
        raise _Error(_size_error(tr))
    score, offset = _header(sample)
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
    for row in chain(sample[offset + 1 :], source):
        if len(row) > MAX_COLS:
            raise _Error(_size_error(tr))
        labels = [_label(cell) for cell in row]
        if not any(labels):
            continue
        if len(row) > len(header) and any(labels[len(header) :]):
            if not xlsx:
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
    return columns, [[r[i] if i < len(r) else None for i in indices] for r in rows]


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
        if s.startswith("(") and s.endswith(")"):
            s = "-" + s[1:-1].strip()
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


def _identifier(key):
    return bool(
        _ID.search(key)
        or re.match(r"^(?:n|no|number|num) (?:de )?(?:client|commande|dossier|facture|ticket|order|invoice)", key)
        or key.endswith(("number", "orderid", "ticketid", "userid", "customerid"))
    )


def _non_additive(key):
    return key in _TIME or _identifier(key) or _RATE.search(key) or key.startswith(("date ", "year "))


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
        elif filename.lower().endswith((".csv", ".tsv")) and not sheet:
            sheets, source = [], _csv_rows(raw, tr)
        else:
            raise _Error(tr("Choisissez un fichier CSV ou XLSX.", "Choose a CSV or XLSX file."))
        columns, rows = _table(source, tr, warnings, xlsx=bool(sheets))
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
    for row in rows:
        marker = next((key for i in dimensions if isinstance(row[i], str) and (key := _key(row[i])) in _TOTAL), "")
        if not marker:
            detail.append(row)
        elif marker not in {"subtotal", "sous total"}:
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

    amounts = {}
    for column, data in zip(columns, zip(*detail, strict=True), strict=True):
        if not _non_additive(keys[column]) and (parsed := _amounts(column, data, lang)):
            amounts[column] = parsed
    missing = tr(
        "Choisissez des colonnes numériques complètes, sans pourcentage et de même unité. Pour des taux, des moyennes ou du texte, demandez une analyse à Bird dans le chat.",
        "Choose complete numeric columns in one unit, without percentages. For rates, averages or text, ask Bird to analyse the file in chat.",
    )

    def detect(current, aliases, year=""):
        if current:
            return "" if current == "-" else current
        available = [c for c in columns if c != group and c != value]
        if year:
            return next((c for c in available if keys[c].endswith(year) and keys[c][:-5] in aliases), "")
        candidates = [c for c in available if keys[c] in aliases]
        return next((c for c in candidates if c in amounts), candidates[0] if candidates else "")

    if (
        not amounts
        and _countable(keys.values())
        and not set(keys.values()) & (_VALUE | _COST | _TARGET)
        and not any(_RATE.search(key) or "%" in col or "‰" in col for col, key in keys.items())
        and not any(isinstance(v, str) and ("%" in v or "‰" in v) for row in detail for v in row)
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
    cost = detect(cost, _COST, year)
    target = detect(target, _TARGET, year)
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
        else sorted(
            (c for c in columns if c not in measures),
            key=lambda c: (_identifier(keys[c]), c in amounts, keys[c] not in _GROUP),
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
        if keys[group] in _TIME:
            labels = _time_keys(labels, warnings, tr)

    totals = {name: sum(amounts[name][0]) for name in measures}
    if len(totals_rows) == 1:
        for name in measures:
            if name not in columns:
                continue
            check = _amounts(name, [totals_rows[0][columns.index(name)]], lang)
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
