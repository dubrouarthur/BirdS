"""birddoc: Bird's native-Word document library (docs/CANVAS.md § 27, docs/measures/documents-native-2026-12-11.md).

The model (Bird 35B) writes a SHORT Python script against this library; the harness ships this one file into the
script's folder on the Bird Runner with ``sources.json``, ``images.json`` and the pictures, runs the script there
(never on Bird's own machine), then renders and checks the result (birds/harness/docrender.py). One method per
intent, each designed here on Bird's tokens:

    from birddoc import Doc
    d = Doc("Bilan 2026", subtitle="Une année de croissance maîtrisée", kind="report", theme="corporate")
    d.cover(facts=[("Période", "2026"), ("Rédigé par", "{{Nom}}")])
    d.toc()
    d.heading("L'essentiel")
    d.kpis([("1 240", "adhérents", "+8 % sur un an"), ("36", "événements")], source="Chiffres communiqués")
    d.para("Texte rédigé, avec du **gras** et un champ à remplir {{Date de l'assemblée}}.")
    d.chart("column", ["2024", "2025", "2026"], {"Adhérents": [980, 1150, 1240]}, title="Adhérents par année")
    d.table(["Poste", "Montant (€)"], [["Subventions", 42000], ["Cotisations", 18600]], total=True)
    d.save()                                    # out.docx + doc.json (the manifest the harness reads)

Five kinds share one look and change the page: ``report`` (cover, contents, running header, « page X / Y »),
``memo`` (title block, no cover), ``letter`` (one page: ``d.letter(...)``), ``cv`` (a band and two columns:
``cv_header``, ``cv_side``, ``cv_section``, ``cv_entry``) and ``contract`` (parties, numbered articles, signatures,
initials in the footer). Python-docx and python-pptx (for the chart XML) and the standard library only. Everything is
NATIVE and editable in Word: real heading styles (the navigation pane, the contents), real tables with a repeated
header row, native charts with their workbook, page fields, bookmarks. Facts about the person the model was not
given are FIELDS (``{{Nom de la société}}``): highlighted, listed in the manifest, never invented. Every problem is
collected and raised at ``save`` as one ``DocError`` written for the model (« block 7 (table): … »).
"""

from __future__ import annotations

import copy
import datetime as _dt
import json
import os
import re
from decimal import Decimal
from itertools import islice

from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_LINE_SPACING, WD_TAB_ALIGNMENT, WD_TAB_LEADER
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import qn
from docx.shared import Cm, Emu, Pt, RGBColor

__all__ = ["Doc", "DocError", "THEMES", "KINDS", "insert_chart"]
WORD_LAYOUT = 4  # doccode pins old scripts to their original pagination and table geometry.

# ---------------------------------------------------------------- design tokens
# the palettes of birddeck.THEMES (tests/test_birddoc.py checks they are equal): one Bird look, decks and documents
THEMES = {
    "corporate": {"ink": "121A2E", "head": "0B1B3F", "accent": "1E5BD8", "muted": "586078", "soft": "E2E9F8",
                  "tint": "F4F6FB", "hair": "D9DEE8", "dark": "0B1B3F", "on-dark": "C9D3EA",
                  "chart": "1E5BD8,0B1B3F,0F9E7A,C27A2C,7C83F2,586078"},
    "modern": {"ink": "0F172A", "head": "111827", "accent": "0D9488", "muted": "64748B", "soft": "CCFBF1",
               "tint": "F1F5F9", "hair": "E2E8F0", "dark": "111827", "on-dark": "CBD5E1",
               "chart": "0D9488,6366F1,111827,B3611F,A58418,64748B"},
    "warm": {"ink": "2B1D16", "head": "3B1F14", "accent": "C2410C", "muted": "7C6A5E", "soft": "FDE7D7",
             "tint": "F8EEE4", "hair": "EADFD3", "dark": "3B1F14", "on-dark": "F3E5D8",
             "chart": "C2410C,3B1F14,A58418,9A6B4F,4E8F57,7C6A5E"},
    "forest": {"ink": "14231B", "head": "12301F", "accent": "2E7D52", "muted": "5C6B61", "soft": "DDEED6",
               "tint": "F2F7EF", "hair": "DCE5DA", "dark": "12301F", "on-dark": "D3E6D5",
               "chart": "2E7D52,12301F,5B7BB8,A58418,B3611F,5C6B61"},
    "night": {"ink": "121A2E", "head": "070A14", "accent": "3D6FE0", "muted": "586078", "soft": "E2E9F8",
              "tint": "F4F6FB", "hair": "D9DEE8", "dark": "070A14", "on-dark": "C9D3EA",
              "chart": "3D6FE0,7C5CE0,0F9E7A,C27A2C,5B8DEF,586078"},
    "atlas": {"ink": "152B2D", "head": "073B40", "accent": "006962", "muted": "4B6261", "soft": "CFEDE3",
              "tint": "EDF6F2", "hair": "CBDDD8", "dark": "073337", "on-dark": "C7E8DE",
              "chart": "006962,DE671C,3457A4,883859,66873E,455459"},
    "iris": {"ink": "231F3B", "head": "292055", "accent": "5D42BD", "muted": "625D76", "soft": "E6E1FA",
             "tint": "F3F0FB", "hair": "DCD6ED", "dark": "251E51", "on-dark": "E1DBFC",
             "chart": "5D42BD,00766F,BD543D,31497E,AD497F,645D74"},
    "print": {"ink": "21201C", "head": "1B1B1A", "accent": "B6321E", "muted": "645F55", "soft": "F7E3D7",
              "tint": "F7F3E9", "hair": "DDD5C6", "dark": "1B1B1A", "on-dark": "EDE5D2",
              "chart": "B6321E,272724,326477,9E7429,50644C,785A8D"},
    "rosewood": {"ink": "311E25", "head": "532237", "accent": "982753", "muted": "705562", "soft": "F6DBE1",
                 "tint": "FBF0EF", "hair": "E8D2D7", "dark": "44192C", "on-dark": "F4DBDF",
                 "chart": "982753,176D6D,B06D36,4A5798,684A65,756257"},
    "tide": {"ink": "162C45", "head": "112F67", "accent": "154FC0", "muted": "516280", "soft": "D7E8FE",
             "tint": "EDF5FB", "hair": "C8DAEB", "dark": "092B61", "on-dark": "CFE3FF",
             "chart": "154FC0,008272,AD483A,6E4BA4,B47B1A,465669"},
    "citron": {"ink": "20251F", "head": "242F24", "accent": "4C6417", "muted": "525E4C", "soft": "E6F3C1",
               "tint": "F2F6E7", "hair": "D4DFBE", "dark": "191F1C", "on-dark": "D8E6CB",
               "chart": "4C6417,275B98,B74D29,723866,0E7573,8C621C"},
    "sienna": {"ink": "35251D", "head": "592F21", "accent": "A04124", "muted": "67554D", "soft": "DBEDF6",
               "tint": "F8F1EB", "hair": "E5D5CA", "dark": "492418", "on-dark": "FFE2D0",
               "chart": "A04124,1A6895,697732,693D79,167266,99601C"},
    "lagoon": {"ink": "102E34", "head": "073742", "accent": "006C72", "muted": "4C6264", "soft": "CEEFEA",
               "tint": "E9F7F2", "hair": "BDDAD6", "dark": "042F39", "on-dark": "BFEFE9",
               "chart": "006C72,B94916,4D4BAC,926421,994977,30794B"},
    "alpine": {"ink": "162925", "head": "14352D", "accent": "146243", "muted": "485C55", "soft": "D8EDE0",
               "tint": "EDF4EF", "hair": "C5D7D1", "dark": "0D2B26", "on-dark": "DEF1E1",
               "chart": "146243,2368A0,B4552C,69559F,907015,9C406A"},
    "dune": {"ink": "362411", "head": "442918", "accent": "925110", "muted": "6F5843", "soft": "F8E5C5",
             "tint": "FAF0DE", "hair": "D9CDB6", "dark": "341D10", "on-dark": "F7E6C7",
             "chart": "925110,1B7577,7A4177,A93627,507328,2F5593"},
    "prism": {"ink": "17192E", "head": "211947", "accent": "4332C1", "muted": "555478", "soft": "DDDCFF",
              "tint": "F1F0FC", "hair": "D5D0ED", "dark": "1C123D", "on-dark": "E6DBFF",
              "chart": "4332C1,A72866,05796A,A2580D,0761A7,7D438E"},
    "signal": {"ink": "161920", "head": "101936", "accent": "C03016", "muted": "535866", "soft": "FFE1D4",
               "tint": "F9F0EB", "hair": "DECCC2", "dark": "101936", "on-dark": "DDE7FF",
               "chart": "C03016,1E4685,0F766F,88387C,936218,5A6924"},
    "linen": {"ink": "282A22", "head": "29392A", "accent": "475F3E", "muted": "545B50", "soft": "E2EAD7",
              "tint": "F0F1E5", "hair": "D4D8C6", "dark": "242F26", "on-dark": "DDE8CD",
              "chart": "475F3E,974C32,225D7C,895980,95670E,066F66"},
    "orchid": {"ink": "332133", "head": "401735", "accent": "8E2868", "muted": "6E5266", "soft": "F6DEEE",
               "tint": "F8EFF5", "hair": "E5D2E0", "dark": "321329", "on-dark": "FAE2F1",
               "chart": "8E2868,1A7874,5848A1,A3541B,587223,226590"},
    "copper": {"ink": "172A2C", "head": "0C343B", "accent": "974525", "muted": "4D6264", "soft": "F3DFCF",
               "tint": "F5F0E9", "hair": "D5DCD9", "dark": "072F35", "on-dark": "CCECE7",
               "chart": "974525,146374,5650A1,8C670B,9C4167,33733D"},
}  # fmt: skip
# a printed page is white whatever the deck theme: « night » keeps its dark cover and band, light pages
FONT = "Arial"  # Liberation Sans on the runner is its metric twin: the page breaks there are Word's
SIZE = {"title": 30, "subtitle": 14, "h1": 17, "h2": 13, "h3": 11.5, "body": 10.5, "small": 9, "meta": 8.5,
        "kpi": 22, "cv_name": 26, "cv_role": 13, "contract": 19}  # fmt: skip
LINE = 1.22
KINDS = {  # page margins (cm): top, bottom, left, right
    "report": (2.4, 2.2, 2.3, 2.3), "memo": (2.2, 2.0, 2.3, 2.3), "letter": (2.0, 2.0, 2.5, 2.3),
    "cv": (1.3, 1.2, 1.4, 1.4), "contract": (2.3, 2.2, 2.5, 2.5),
}  # fmt: skip
PAGE_W, PAGE_H = 21.0, 29.7
# Word reflows prose and paginates lists and tables. Bound expansion of generated data, not editorial style.
MAX = {"items": 480, "cols": 8, "table_cells": 480, "chart_values": 4_096, "text_chars": 1_000_000}
FIELD = re.compile(r"\{\{\s*([^{}]{1,60}?)\s*\}\}")
REFERENCE = re.compile(r"\[([0-9]{1,5})\]")
PLACEHOLDER = re.compile(
    r"(?i)\b(?:[àa]\s+(?:pr[ée]ciser|compl[ée]ter|chiffrer|d[ée]finir|confirmer|venir|d[ée]terminer|remplir)|tbd|tbc|"
    r"todo|lorem ipsum|xxx+|to be (?:defined|confirmed|completed))\b|\[[^\]]{0,40}\]|\?\?|_{3,}|\.{5,}|…{2,}")
CHART_KINDS = {
    "column": "COLUMN_CLUSTERED", "bar": "BAR_CLUSTERED", "line": "LINE_MARKERS",
    "pie": "PIE", "doughnut": "DOUGHNUT", "stacked": "COLUMN_STACKED",
    "stacked_bar": "BAR_STACKED", "percent_bar": "BAR_STACKED_100", "percent_column": "COLUMN_STACKED_100",
    "area": "AREA", "stacked_area": "AREA_STACKED", "percent_area": "AREA_STACKED_100",
    "radar": "RADAR_MARKERS", "radar_filled": "RADAR_FILLED", "scatter": "XY_SCATTER", "bubble": "BUBBLE",
}
NUMERIC = re.compile(r"^[\s+−\-]?[\d\s  .,]+(?:\s?(?:%|€|k€|M€|Md€|\$|£|h|j|ans?|kg|t|km|m²|m|pts?))?\s*$")
WORDS = {
    "fr": {"toc": "Sommaire", "sources": "Sources", "page": "Page", "of": "sur", "table": "Tableau",
           "figure": "Figure", "source": "Source", "credit": "Crédit", "total": "Total", "between": "ENTRE LES SOUSSIGNÉS",
           "agreed": "IL A ÉTÉ CONVENU CE QUI SUIT :", "article": "Article", "initials": "Paraphes",
           "signature": "Date et signature, précédées de la mention « Lu et approuvé »", "and": "ET",
           "made": "Fait en deux exemplaires originaux.", "months": ("janvier", "février", "mars", "avril", "mai",
           "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre")},
    "en": {"toc": "Contents", "sources": "Sources", "page": "Page", "of": "of", "table": "Table", "figure": "Figure",
           "source": "Source", "credit": "Credit", "total": "Total", "between": "BETWEEN THE UNDERSIGNED",
           "agreed": "IT IS AGREED AS FOLLOWS:", "article": "Article", "initials": "Initials",
           "signature": "Date and signature, preceded by « Read and approved »", "and": "AND",
           "made": "Made in two original copies.", "months": ("January", "February", "March", "April", "May",
           "June", "July", "August", "September", "October", "November", "December")},
}  # fmt: skip
_C = "http://schemas.openxmlformats.org/drawingml/2006/chart"
_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


class DocError(Exception):
    """What the document's script must change, one line per problem, written for the model that wrote it."""


def _rgb(hexa: str) -> RGBColor:
    return RGBColor.from_string(str(hexa).lstrip("#").upper())


def _words(text) -> int:
    return len(str(text or "").split())


def _written_words(parts) -> int:
    """Include actual explanations in native lists, captions and cells in the report length check.
    Rows of numbers, punctuation and empty fields cannot substitute for prose."""
    return sum(any(c.isalpha() for c in word) for part in parts
               for word in FIELD.sub("", str(part or "")).split())


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def fmt_number(v, lang: str = "fr", dec: int | None = None) -> str:
    """« 42 000 », « 3,5 » (fr: narrow no-break space for thousands, comma for decimals); « 42,000 », « 3.5 » (en)."""
    if dec is None:
        dec = 0 if float(v).is_integer() else min(2, len(repr(round(float(v), 2)).split(".")[1]))
    value = v if isinstance(v, Decimal) else float(v)
    s = f"{value:,.{dec}f}"
    if lang == "fr":
        s = s.replace(",", " ").replace(".", ",")
    return s


# A cell is parsed as a whole. Never pick the number out of a date, percentage,
# range or comment. Spaces in thousands groups may be ordinary, NBSP or narrow NBSP.
_AMOUNT = re.compile(
    r"(?P<sign>[-+−]?) *(?P<prefix>[$£€]|EUR|USD|GBP)? *"
    r"(?P<number>[0-9][0-9 .,]*) *(?P<suffix>[$£€]|EUR|USD|GBP|k€|M€|Md€|h|j|kg|t|km|m²|m)?")
_NON_ADDITIVE = re.compile(r"^(?:dates?|années?|years?|mois|months?|id|code|référence|taux|rate)\b|%", re.I)


def _column_total(header: str, values: list, lang: str) -> str:
    """Sum a complete, compatible column. An unknown value must never yield a partial sum."""
    if _NON_ADDITIVE.search(header.strip()):
        return ""
    numbers, unit, prefix, places = [], "", False, 0
    for cell in values:
        if _num(cell):
            number = Decimal(str(cell))
            if not number.is_finite():
                return ""
        else:
            text = " ".join(str(cell).split())
            if not text:
                continue
            if text.startswith("**") and text.endswith("**"):
                text = text[2:-2].strip()
            match = _AMOUNT.fullmatch(text)
            if not match or (match["prefix"] and match["suffix"]):
                return ""
            token = match["prefix"] or match["suffix"]
            if token:
                if unit and token != unit:
                    return ""
                if not unit:
                    unit, prefix = token, bool(match["prefix"])
            raw = match["number"].rstrip()
            # A bare comma in English separates thousands, in French it means decimals.
            if lang == "en" and "," in raw:
                if not re.fullmatch(r"[0-9]{1,3}(?:,[0-9]{3})+(?:\.[0-9]{1,2})?", raw):
                    return ""
                raw = raw.replace(",", "")
            if not re.fullmatch(r"(?:[0-9]+|[0-9]{1,3}(?: [0-9]{3})+)(?:[,.][0-9]{1,2})?", raw):
                return ""
            number = Decimal(match["sign"].replace("−", "-") + raw.replace(" ", "").replace(",", "."))
        numbers.append(number)
        places = max(places, min(2, -number.as_tuple().exponent))
    if not numbers:
        return ""
    text = fmt_number(sum(numbers), lang, places)
    if prefix:
        return unit + (" " if unit.isalpha() else "") + text
    return text + (" " + unit if unit else "")


def _quantity(text: str) -> bool:
    """Alignment only. Never feed an inferred quantity into a calculation."""
    text = text.strip().removeprefix("**").removesuffix("**").strip()
    return bool(re.fullmatch(
        r"[+−-]?\s*(?:[$£€]|USD|EUR|GBP)?\s*\d+(?:[., \xa0\u202f]\d+)*"
        r"(?:\s*(?:%|[$£€]|USD|EUR|GBP|k€|M€|Md€|h|j|ans?|kg|t|km|m²|m|pts?))?", text))


def _table_weights(header, columns, totals, numeric, page_cm):
    """Reserve room for intact words and amounts before giving prose the space left on the page."""
    # Approximate Arial advances in em. Include both 5 pt insets and a rounding allowance.
    advances = {c: w for w, chars in ((.28, " ilIjt.,:;/'\xa0\u202f"), (.34, "fr()"), (.72, "ABCDEFGHKLNOPQRSTUVXYZ"),
                                     (.9, "MWmw%")) for c in chars}

    def points(text, bold):
        scale = (SIZE["small"] + .5) * (1.07 if bold else 1)
        return 12 + scale * sum(advances.get(c, .57) for c in text)

    available = page_cm * 72 / 2.54
    minimum, preferred = [], []
    for j, col in enumerate(columns):
        width = full = 36
        for i, text in enumerate((header[j], *col, totals[j])):
            bold = i in (0, len(col) + 1) or (j == 0 and len(header) > 2) or "**" in text
            text = text.replace("**", "")
            full = max(full, points(text, bold))
            if not numeric[j]:
                for word in re.split(r"[ \t\r\n]+", text):
                    width = max(width, points(word, bold))
        # A long identifier should not consume all the space needed by neighbouring columns.
        minimum.append(min(130, full if numeric[j] else width))
        preferred.append(min(310, full))
    # At high density let prose wrap first, then share any unavoidable compression.
    if sum(minimum) > available:
        spare = available - 36 * len(header)
        weights = [36] * len(header)
        for numbers in (True, False):
            ids = [j for j, n in enumerate(numeric) if n == numbers]
            need = sum(minimum[j] - 36 for j in ids)
            factor = min(1., spare / (need or 1))
            for j in ids:
                weights[j] += (minimum[j] - 36) * factor
            spare = max(0., spare - need)
        return weights
    if sum(preferred) <= available:
        return preferred
    fraction = (available - sum(minimum)) / (sum(preferred) - sum(minimum))
    return [lo + (hi - lo) * fraction for lo, hi in zip(minimum, preferred, strict=True)]


# ---------------------------------------------------------------- low-level XML helpers


def _shade(cell, color: str) -> None:
    tcPr = cell._tc.get_or_add_tcPr()
    for old in tcPr.findall(qn("w:shd")):
        tcPr.remove(old)
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), color)
    tcPr.append(shd)


def _borders(el, tag: str, sides: dict) -> None:
    """``sides``: {"top": (size_eighths, color) | None, …} on a tblPr / tcPr / pPr element."""
    holder = el.find(qn(f"w:{tag}"))
    if holder is None:
        holder = OxmlElement(f"w:{tag}")
        el.append(holder)
    for side, spec in sides.items():
        b = OxmlElement(f"w:{side}")
        if spec is None:
            b.set(qn("w:val"), "nil")
        else:
            b.set(qn("w:val"), "single")
            b.set(qn("w:sz"), str(spec[0]))
            b.set(qn("w:space"), str(spec[2] if len(spec) > 2 else 0))
            b.set(qn("w:color"), spec[1])
        holder.append(b)


def _cell_margins(table, top=60, bottom=60, left=100, right=100) -> None:
    tblPr = table._tbl.tblPr
    mar = OxmlElement("w:tblCellMar")
    for side, v in (("top", top), ("left", left), ("bottom", bottom), ("right", right)):
        e = OxmlElement(f"w:{side}")
        e.set(qn("w:w"), str(v))
        e.set(qn("w:type"), "dxa")
        mar.append(e)
    tblPr.append(mar)


def _no_split(row) -> None:
    trPr = row._tr.get_or_add_trPr()
    e = OxmlElement("w:cantSplit")
    trPr.append(e)


def _header_row(row) -> None:
    trPr = row._tr.get_or_add_trPr()
    e = OxmlElement("w:tblHeader")
    trPr.append(e)


def _keep_row(row) -> None:
    for cell in row.cells:
        for paragraph in cell.paragraphs:
            paragraph.paragraph_format.keep_with_next = True


def _compact_row(row, width_cm: float) -> bool:
    # Keep short boxes intact, but let long prose flow. Otherwise Writer can
    # push a multi-page row to a fresh page, leaving only its source behind.
    # Allow roughly four body characters per cm and at most a third of a page.
    wrap = max(1, int(width_cm * 4))
    return all(sum(max(1, (len(line) + wrap - 1) // wrap) for line in cell.text.splitlines()) <= 12
               for cell in row.cells)


def _list_links(count: int, cite: str) -> set[int]:
    """Keep the first and last pairs together without chaining the entire list."""
    if WORD_LAYOUT < 4:
        return set()
    links = {0, count - 2} if count > 1 else set()
    if cite:
        links.add(count - 1)
    return links


def _table_flow(table, count: int, total: bool, has_note: bool) -> None:
    """Keep the first and last pairs of data rows together, with their caption or total.

    Apply keepNext to every cell of the preceding row. Leave the middle of a long table
    free to wrap naturally as Word's page size, fonts or the cell contents change.
    """
    linked = {0}  # caption already keeps with the repeating header
    if count > 1:
        linked.update((1, count - 1))
    if total:
        linked.add(count)
    if has_note:
        linked.add(count + int(total))
    for i in linked:
        for cell in table.rows[i].cells:
            cell.paragraphs[0].paragraph_format.keep_with_next = True


def _widths(table, cms: list[float]) -> None:
    """Column widths in cm, in the grid (LibreOffice reads it) and on every cell (Word reads it)."""
    grid = table._tbl.tblGrid
    for gc, w in zip(grid.findall(qn("w:gridCol")), cms, strict=False):
        gc.set(qn("w:w"), str(int(w / 2.54 * 1440)))
    for row in table.rows:
        for cell, w in zip(row.cells, cms, strict=False):
            cell.width = Cm(w)
    tblPr = table._tbl.tblPr
    for old in tblPr.findall(qn("w:tblW")):
        tblPr.remove(old)
    tw = OxmlElement("w:tblW")
    tw.set(qn("w:w"), str(int(sum(cms) / 2.54 * 1440)))
    tw.set(qn("w:type"), "dxa")
    tblPr.append(tw)
    lay = OxmlElement("w:tblLayout")
    lay.set(qn("w:type"), "fixed")
    tblPr.append(lay)


def _only_field(text: str) -> bool:
    """The text is one field and nothing else (« {{Nombre}} »): a blank, not content."""
    return bool(FIELD.fullmatch(str(text or "").strip()))


def _fld(paragraph, instr: str, cached: str = "", size=None, color=None, bold=False) -> None:
    """A Word field (PAGE, NUMPAGES, PAGEREF…) with its cached result, in runs Word and LibreOffice both update."""
    def run(child):
        r = OxmlElement("w:r")
        rpr = OxmlElement("w:rPr")
        if bold:
            rpr.append(OxmlElement("w:b"))
        if color:
            c = OxmlElement("w:color")
            c.set(qn("w:val"), color)
            rpr.append(c)
        if size:
            s = OxmlElement("w:sz")
            s.set(qn("w:val"), str(int(size * 2)))
            rpr.append(s)
        r.append(rpr)
        r.append(child)
        paragraph._p.append(r)

    b = OxmlElement("w:fldChar")
    b.set(qn("w:fldCharType"), "begin")
    run(b)
    t = OxmlElement("w:instrText")
    t.set(qn("xml:space"), "preserve")
    t.text = f" {instr} "
    run(t)
    s = OxmlElement("w:fldChar")
    s.set(qn("w:fldCharType"), "separate")
    run(s)
    v = OxmlElement("w:t")
    v.text = cached
    run(v)
    e = OxmlElement("w:fldChar")
    e.set(qn("w:fldCharType"), "end")
    run(e)


def _bookmark(paragraph, name: str, bid: int) -> None:
    s = OxmlElement("w:bookmarkStart")
    s.set(qn("w:id"), str(bid))
    s.set(qn("w:name"), name)
    e = OxmlElement("w:bookmarkEnd")
    e.set(qn("w:id"), str(bid))
    ppr = paragraph._p.pPr
    paragraph._p.insert(1 if ppr is not None else 0, s)
    paragraph._p.append(e)


def _plain_style_fonts(style) -> None:
    """The style's font is FONT, never the theme's (python-docx's template ties headings to the theme fonts)."""
    rpr = style.element.get_or_add_rPr()
    fonts = rpr.find(qn("w:rFonts"))
    if fonts is None:
        fonts = OxmlElement("w:rFonts")
        rpr.insert(0, fonts)
    for k in list(fonts.attrib):
        del fonts.attrib[k]
    for k in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        fonts.set(qn(k), FONT)
    for k in ("w:color",):
        for old in rpr.findall(qn(k)):
            rpr.remove(old)


# ---------------------------------------------------------------- the document


def place_picture(paragraph, source, width, max_height, alt: str) -> None:
    """Embed a picture in the document (never linked). Bound both axes in EMUs, without stretching or cropping."""
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    shape = paragraph.add_run().add_picture(source, width=width)
    if shape.height > max_height:
        shape.width = Emu(max(1, round(shape.width * max_height / shape.height)))
        shape.height = Emu(max_height)
    label = " ".join(str(alt or "").split())[:300]
    if label:
        shape._inline.docPr.set("descr", label)


def insert_chart(doc, paragraph, kind, categories, series, title, unit, width_emu, height_emu, *,
                 sizes=None, palette=None) -> None:  # fmt: skip
    """Append a native, editable chart to a body paragraph. The caller validates the data
    and places any visible caption. Keep existing chart parts, drawings and workbook links intact."""

    import io

    from docx.opc.packuri import PackURI
    from docx.opc.part import Part
    from lxml import etree
    from pptx.chart.chart import Chart
    from pptx.chart.data import BubbleChartData, CategoryChartData, XyChartData
    from pptx.chart.xlsx import BubbleWorkbookWriter, CategoryWorkbookWriter, XyWorkbookWriter
    from pptx.chart.xmlwriter import ChartXmlWriter
    from pptx.dml.color import RGBColor as PRGB
    from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION, XL_MARKER_STYLE, XL_TICK_LABEL_POSITION
    from pptx.oxml import parse_xml as pptx_xml
    from pptx.util import Pt as PPt
    from xlsxwriter import Workbook

    palette = palette or THEMES["corporate"]
    cats, ser = categories, series
    ct = getattr(XL_CHART_TYPE, CHART_KINDS[kind])
    xy = kind in ("scatter", "bubble")
    radar = kind in ("radar", "radar_filled")
    percent = kind.startswith("percent_")
    if xy:
        data = BubbleChartData() if sizes else XyChartData()
        for name, vals in ser.items():
            points = data.add_series(name)
            for i, (x, y) in enumerate(zip(cats, vals, strict=True)):
                if sizes:
                    points.add_data_point(x, y, sizes[name][i])
                else:
                    points.add_data_point(x, y)
        workbook = BubbleWorkbookWriter(data) if sizes else XyWorkbookWriter(data)
    else:
        data = CategoryChartData()
        data.categories = cats
        for name, vals in ser.items():
            data.add_series(name, [float(v) for v in vals])
        workbook = CategoryWorkbookWriter(data)
    cs = pptx_xml(ChartXmlWriter(ct, data).xml.encode("utf-8"))
    # Keep axis IDs positive and small. Writer can merge XY formats for IDs above INT_MAX.
    ids = {}
    for axis in cs.xpath(".//c:axId|.//c:crossAx"):
        axis.set("val", ids.setdefault(axis.get("val"), str(len(ids) + 1)))
    # python-pptx emits line-only smooth flags on radar series.
    for extra in cs.xpath(".//c:radarChart/c:ser/c:smooth"):
        extra.getparent().remove(extra)
    if kind == "scatter":
        cs.xpath(".//c:scatterStyle")[0].set("val", "marker")
    chart = Chart(cs, None)

    def _prgb(h):
        return PRGB.from_string(str(h).lstrip("#").upper())

    colors = palette["chart"].split(",")
    chart.has_title = False
    chart.font.name, chart.font.size = FONT, PPt(9)
    chart.font.color.rgb = _prgb(palette["ink"])
    dec = 0
    for v in ser.values():
        for x in v:
            if isinstance(x, float) and not x.is_integer():
                dec = max(dec, min(2, len(repr(round(x, 2)).split(".")[1])))
    fmt = "#,##0" + ("." + "0" * dec if dec else "") + (f' "{unit}"' if unit else "")
    plot = chart.plots[0]
    if kind in ("pie", "doughnut"):
        chart.has_legend = True
        chart.legend.position, chart.legend.include_in_layout = XL_LEGEND_POSITION.RIGHT, False
        for i, pt in enumerate(plot.series[0].points):
            pt.format.fill.solid()
            pt.format.fill.fore_color.rgb = _prgb(colors[i % len(colors)])
        plot.has_data_labels = True
        dl = plot.data_labels
        dl.number_format, dl.number_format_is_linked = fmt, False
        dl.font.size, dl.font.bold = PPt(9), True
        dl.font.color.rgb = _prgb("FFFFFF")
    else:
        chart.has_legend = len(ser) > 1
        if chart.has_legend:
            chart.legend.position, chart.legend.include_in_layout = XL_LEGEND_POSITION.BOTTOM, False
        for i, s in enumerate(plot.series):
            col = _prgb(colors[i % len(colors)])
            if kind in ("line", "radar", "scatter"):
                marker = s.marker
                marker.style = (XL_MARKER_STYLE.CIRCLE, XL_MARKER_STYLE.DIAMOND,
                                XL_MARKER_STYLE.TRIANGLE, XL_MARKER_STYLE.SQUARE)[i % 4]
                marker.size = 7 if len(cats) <= 25 else 4
                marker.format.fill.solid()
                marker.format.fill.fore_color.rgb = col
                marker.format.line.color.rgb = _prgb("FFFFFF")
                marker.format.line.width = PPt(0.75)
            if kind == "scatter":
                s.format.line.fill.background()
            elif kind in ("line", "radar"):
                s.format.line.color.rgb = col
                s.format.line.width = PPt(2.25)
                if kind == "line":
                    s.smooth = False
            else:
                s.format.fill.solid()
                s.format.fill.fore_color.rgb = col
                # The areas can overlap. Keep the outlines distinct and show the layers underneath.
                if kind in ("area", "radar_filled", "bubble"):
                    alpha = {"area": "50000", "radar_filled": "33000", "bubble": "65000"}[kind]
                    for rgb in s._element.xpath("./c:spPr/a:solidFill/a:srgbClr"):
                        rgb.append(rgb.makeelement(qn("a:alpha"), {"val": alpha}))
                    s.format.line.color.rgb = col
                    s.format.line.width = PPt(1.25)
        if kind in ("column", "bar", "stacked", "stacked_bar", "percent_bar", "percent_column"):
            plot.gap_width = 70
            if kind not in ("column", "bar"):
                plot.overlap = 100
        if len(ser) == 1 and len(cats) <= 12 and kind in ("column", "bar", "stacked"):
            plot.has_data_labels = True
            dl = plot.data_labels
            dl.number_format, dl.number_format_is_linked = fmt, False
            dl.font.size = PPt(8.5)
            dl.font.color.rgb = _prgb(palette["ink"])
        va = chart.value_axis
        va.has_major_gridlines = True
        va.major_gridlines.format.line.color.rgb = _prgb(palette["hair"])
        va.format.line.fill.background()
        if percent or radar:
            va.minimum_scale = 0
        if percent:
            va.maximum_scale, va.major_unit = 1, 0.2
        va.tick_labels.number_format, va.tick_labels.number_format_is_linked = "0%" if percent else fmt, False
        va.tick_labels.font.color.rgb = _prgb(palette["muted"])
        ca = chart.category_axis
        ca.format.line.color.rgb = _prgb(palette["hair"])
        ca.tick_labels.font.color.rgb = _prgb(palette["muted"])
        ca.has_major_gridlines = radar or xy
        if ca.has_major_gridlines:
            ca.major_gridlines.format.line.color.rgb = _prgb(palette["hair"])
        if xy:
            ca.tick_labels.number_format, ca.tick_labels.number_format_is_linked = "General", False
            ca.tick_label_position = va.tick_label_position = XL_TICK_LABEL_POSITION.LOW
    # Keep literal labels literal even when they start with "=" or look like a URL.
    out = io.BytesIO()
    with Workbook(out, {"in_memory": True, "strings_to_urls": False, "strings_to_formulas": False}) as book:
        workbook._populate_worksheet(book, book.add_worksheet())
    pkg = doc.part.package
    names = {str(part.partname).casefold() for part in pkg.iter_parts()}
    k = 1
    while f"/word/charts/chart{k}.xml" in names or f"/word/embeddings/microsoft_excel_sheet{k}.xlsx" in names:
        k += 1
    xpart = Part(PackURI(f"/word/embeddings/Microsoft_Excel_Sheet{k}.xlsx"),
                 "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                 out.getvalue(), pkg)  # fmt: skip
    cpart = Part(PackURI(f"/word/charts/chart{k}.xml"),
                 "application/vnd.openxmlformats-officedocument.drawingml.chart+xml", b"", pkg)  # fmt: skip
    rid_x = cpart.relate_to(xpart, f"{_R}/package")
    ext = cs.makeelement(f"{{{_C}}}externalData", {f"{{{_R}}}id": rid_x})
    ext.append(ext.makeelement(f"{{{_C}}}autoUpdate", {"val": "0"}))
    cs.append(ext)
    cpart._blob = etree.tostring(cs, xml_declaration=True, encoding="UTF-8", standalone=True)
    rid = paragraph.part.relate_to(cpart, f"{_R}/chart")
    occupied = {
        el.get("id") for part in pkg.iter_parts() if hasattr(part, "element")
        for el in part.element.iter(qn("wp:docPr"))
    }
    shape_id = 1
    while str(shape_id) in occupied:
        shape_id += 1
    alt_x = re.sub(r'[<>&"]', " ", str(title))[:200]
    paragraph._p.append(parse_xml(
        f'<w:r xmlns:w="{_W}"><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0" xmlns:wp="http://'
        f'schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"><wp:extent cx="{int(width_emu)}" '
        f'cy="{int(height_emu)}"/><wp:effectExtent l="0" t="0" r="0" b="0"/><wp:docPr id="{shape_id}" name="'
        f'Chart {k}" descr="{alt_x}"/><wp:cNvGraphicFramePr/><a:graphic xmlns:a="http://schemas.openxmlformats.'
        f'org/drawingml/2006/main"><a:graphicData uri="{_C}"><c:chart xmlns:c="{_C}" xmlns:r="{_R}" r:id="'
        f'{rid}"/></a:graphicData></a:graphic></wp:inline></w:drawing></w:r>'))  # fmt: skip

class Doc:
    """One Word document. ``kind``: report | memo | letter | cv | contract; ``theme``: corporate | modern | warm |
    forest | night; ``accent``: an RRGGBB colour that replaces the theme's (the person asked for one); ``lang``: fr |
    en (the words Bird adds: Sommaire, Sources, page X sur Y); ``author`` and ``date`` (« 11 décembre 2026 » by
    default) go on the cover and in the file's properties."""

    def __init__(self, title: str, subtitle: str = "", kind: str = "report", theme: str = "corporate",
                 accent: str | None = None, lang: str = "fr", author: str = "", date: str = "", folder: str = ".",
                 serif: bool | None = None):  # fmt: skip
        self.title, self.subtitle = str(title or "").strip(), str(subtitle or "").strip()
        self.lang = "en" if lang == "en" else "fr"
        self.w = WORDS[self.lang]
        self.folder = folder
        self.problems: list[str] = []
        self._text_chars = 0
        if kind not in KINDS:
            self.problems.append(f"Doc: unknown kind {kind!r}; use one of {', '.join(KINDS)}")
            kind = "report"
        self.kind = kind
        if theme not in THEMES:
            self.problems.append(f"Doc: unknown theme {theme!r}; use one of {', '.join(THEMES)}")
            theme = "corporate"
        self.theme = theme
        self.editorial = WORD_LAYOUT >= 2 and kind in ("report", "memo")
        self.serif = self.editorial and (theme in ("warm", "forest", "rosewood", "print", "sienna")
                                        if serif is None else serif is True)
        self.c = dict(THEMES[theme])
        if accent:
            a = str(accent).lstrip("#")
            if re.fullmatch(r"[0-9A-Fa-f]{6}", a):
                self.c["accent"] = a.upper()
                self.c["chart"] = ",".join([a.upper(), *self.c["chart"].split(",")[1:]])
            else:
                self.problems.append(f"Doc: accent {accent!r} is not a colour RRGGBB")
        today = _dt.date.today()
        self.date = str(date or "").strip() or (
            f"{today.day} {self.w['months'][today.month - 1]} {today.year}" if self.lang == "fr"
            else f"{self.w['months'][today.month - 1]} {today.day}, {today.year}")  # fmt: skip
        self.author = str(author or "").strip()
        self.doc = Document()
        self.blocks: list[dict] = []  # the manifest
        self.sources: dict[int, dict] = {}
        self.images: dict[str, dict] = {}
        self.cited: list[int] = []
        self.credited: list[str] = []
        self._lead_credits: set[str] = set()
        self.fields: list[str] = []
        self.toc_entries: list[dict] = []
        self._toc_at = None
        self._bid = 100
        self._shape_id = 1000
        self._n = {"table": 0, "figure": 0, "article": 0}
        self._cv = {"header": None, "side": [], "main": []}
        self._has_cover = False
        self._load()
        self._setup()
        if not self.title:
            self.problems.append("Doc: the document has no title (Doc(title, …))")
        self._check("Doc", "title", self.title)
        self._check("Doc", "subtitle", self.subtitle)

    # ------------------------------------------------------------ files the harness put in the folder

    def _load(self) -> None:
        p = os.path.join(self.folder, "sources.json")
        if os.path.exists(p):
            try:
                for s in json.load(open(p, encoding="utf-8")):  # noqa: SIM115
                    self.sources[int(s["n"])] = {"title": str(s.get("title") or ""), "url": str(s.get("url") or "")}
            except (ValueError, KeyError, TypeError):
                pass
        p = os.path.join(self.folder, "images.json")
        if os.path.exists(p):
            try:
                for m in json.load(open(p, encoding="utf-8")):  # noqa: SIM115
                    f = os.path.join(self.folder, os.path.basename(str(m["file"])))
                    if os.path.exists(f):
                        self.images[str(m["id"])] = {**m, "path": f}
            except (ValueError, KeyError, TypeError):
                pass

    def source(self, n: int, title: str, url: str = "") -> int:
        """Add a source the document cites (a page your tools read: its title and https address); returns n."""
        n = int(n)
        if url and not str(url).startswith(("https://", "http://")):
            self.problems.append(f"source {n}: {url!r} is not a web address")
            url = ""
        self.sources[n] = {"title": str(title)[:160], "url": str(url)[:300]}
        return n

    # ------------------------------------------------------------ the page and the styles

    def _setup(self) -> None:
        d = self.doc
        top, bottom, left, right = KINDS[self.kind]
        s = d.sections[0]
        s.orientation = WD_ORIENT.PORTRAIT
        s.page_width, s.page_height = Cm(PAGE_W), Cm(PAGE_H)
        s.top_margin, s.bottom_margin, s.left_margin, s.right_margin = Cm(top), Cm(bottom), Cm(left), Cm(right)
        s.header_distance, s.footer_distance = Cm(1.1), Cm(1.0)
        self.text_w = PAGE_W - left - right  # cm
        st = d.styles
        normal = st["Normal"]
        _plain_style_fonts(normal)
        normal.font.size = Pt(SIZE["body"])
        normal.font.color.rgb = _rgb(self.c["ink"])
        pf = normal.paragraph_format
        pf.space_before, pf.space_after = Pt(0), Pt(6)
        pf.line_spacing_rule, pf.line_spacing = WD_LINE_SPACING.MULTIPLE, LINE
        pf.widow_control = True
        lang = OxmlElement("w:lang")
        lang.set(qn("w:val"), "fr-FR" if self.lang == "fr" else "en-GB")
        normal.element.get_or_add_rPr().append(lang)
        for name, size, before, after, color in (
                ("Title", SIZE["title"], 0, 6, self.c["head"]), ("Subtitle", SIZE["subtitle"], 0, 18, self.c["muted"]),
                ("Heading 1", SIZE["h1"], 20, 8, self.c["head"]), ("Heading 2", SIZE["h2"], 14, 5, self.c["head"]),
                ("Heading 3", SIZE["h3"], 10, 3, self.c["accent"])):  # fmt: skip
            sty = st[name]
            _plain_style_fonts(sty)
            sty.font.size, sty.font.bold, sty.font.italic = Pt(size), name != "Subtitle", False
            sty.font.color.rgb = _rgb(color)
            spf = sty.paragraph_format
            spf.space_before, spf.space_after = Pt(before), Pt(after)
            spf.keep_with_next = name.startswith("Heading") or name == "Title"
            spf.line_spacing_rule, spf.line_spacing = WD_LINE_SPACING.MULTIPLE, 1.08
            ppr = sty.element.get_or_add_pPr()
            for old in ppr.findall(qn("w:pBdr")):
                ppr.remove(old)
        if self.editorial:
            st["Title"].font.color.rgb = _rgb("000000")
            st["Title"].font.size = Pt(24 if len(self.title) > 60 else 28 if self.kind == "memo" else 32)
            st["Heading 1"].paragraph_format.space_before = Pt(15)
            st["Heading 1"].paragraph_format.space_after = Pt(5)
            if self.serif:
                # Liberation Serif on the runner is the metric twin of Times New Roman in Word.
                for name in ("Title", "Heading 1", "Heading 2"):
                    st[name].font.name = "Times New Roman"
        else:
            h1 = st["Heading 1"].element.get_or_add_pPr()
            _borders(h1, "pBdr", {"bottom": (6, self.c["hair"], 4)})
        for name in ("List Bullet", "List Number", "Caption", "Quote", "Header", "Footer"):
            sty = st[name]
            _plain_style_fonts(sty)
            sty.font.color.rgb = _rgb(self.c["ink"])
        for name in ("List Bullet", "List Number"):
            spf = st[name].paragraph_format
            spf.space_after, spf.line_spacing = Pt(3), LINE
            st[name].font.size = Pt(SIZE["body"])
        cap = st["Caption"]
        cap.font.size, cap.font.bold, cap.font.italic = Pt(SIZE["small"]), True, False
        cap.font.color.rgb = _rgb(self.c["head"])
        cap.paragraph_format.space_before, cap.paragraph_format.space_after = Pt(10), Pt(4)
        cap.paragraph_format.keep_with_next = True
        for name in ("Header", "Footer"):
            st[name].font.size = Pt(SIZE["meta"])
            st[name].font.color.rgb = _rgb(self.c["muted"])
            ppr = st[name].element.get_or_add_pPr()
            for old in ppr.findall(qn("w:tabs")):  # the template's centre / right tabs (16.5 cm): ours instead
                ppr.remove(old)
        for lvl in (1, 2):
            name = f"TOC {lvl}"
            sty = st[name] if name in [x.name for x in st] else st.add_style(name, 1)
            sty.base_style = st["Normal"]
            sty.font.size = Pt(SIZE["body"] + (0.5 if lvl == 1 else 0))
            sty.font.bold = lvl == 1
            sty.font.color.rgb = _rgb(self.c["ink"] if lvl == 1 else self.c["muted"])
            spf = sty.paragraph_format
            spf.left_indent = Cm(0 if lvl == 1 else 0.6)
            spf.space_before, spf.space_after = Pt(6 if lvl == 1 else 0), Pt(2)
            spf.tab_stops.add_tab_stop(Cm(self.text_w), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)
        cp = d.core_properties
        cp.title, cp.subject = self.title[:250], self.subtitle[:250]
        cp.author = self.author or "Bird"
        cp.language = "fr-FR" if self.lang == "fr" else "en-GB"
        if self.kind in ("report", "memo", "contract"):
            self._header_footer()

    def _header_footer(self) -> None:
        s = self.doc.sections[0]
        s.different_first_page_header_footer = self.kind == "report" or self.editorial
        hp = s.header.paragraphs[0]
        hp.style = self.doc.styles["Header"]
        if self.kind != "contract":
            r = hp.add_run(self.title)
            r.font.size = Pt(SIZE["meta"])
            r.font.color.rgb = _rgb(self.c["muted"])
            _borders(hp._p.get_or_add_pPr(), "pBdr", {"bottom": (4, self.c["hair"], 4)})
        fp = s.footer.paragraphs[0]
        fp.style = self.doc.styles["Footer"]
        fp.paragraph_format.tab_stops.add_tab_stop(Cm(self.text_w), WD_TAB_ALIGNMENT.RIGHT)
        left = f"{self.w['initials']} : ……… / ………" if self.kind == "contract" else \
            ("" if FIELD.search(self.author) else self.author)  # fmt: skip
        if left:
            fp.add_run(left)
        fp.add_run("\t" + self.w["page"] + " ")
        _fld(fp, "PAGE", "1", size=SIZE["meta"], color=self.c["muted"])
        fp.add_run(f" {self.w['of']} ")
        _fld(fp, "NUMPAGES", "1", size=SIZE["meta"], color=self.c["muted"])
        if s.different_first_page_header_footer:  # the cover: nothing
            s.first_page_header.paragraphs[0].text = ""
            s.first_page_footer.paragraphs[0].text = ""

    # ------------------------------------------------------------ checks and inline text

    def _where(self, kind: str) -> str:
        return f"block {len(self.blocks) + 1} ({kind})"

    def _check(self, where: str, what: str, text) -> None:
        raw = str(text or "")
        self._text_chars += len(raw)
        if self._text_chars > MAX["text_chars"]:
            raise DocError(f"{where}: document exceeds the {MAX['text_chars']} character budget; split it into files")
        t = FIELD.sub("F", raw)
        # A reference belongs to its sentence, even in the middle of a paragraph. Keep the
        # marker there, register its source and exclude only numeric markers from placeholder checks.
        if "[" in t:
            for ref in dict.fromkeys(REFERENCE.findall(t)):
                self._cite(where, int(ref), inline=True)
            t = REFERENCE.sub("", t)
        m = PLACEHOLDER.search(t)
        if self.editorial and not m:
            m = re.fullmatch(r"\s*(?:\.{3,}|…)\s*", t)
        if m:
            self.problems.append(f"{where}: {what} holds « {m.group(0)} », a placeholder: write the real text; a fact "
                                 "about the person you were not given (name, address, company, date, figure of "
                                 "theirs) is a field: {{Nom de la société}}")  # fmt: skip

    def _runs(self, p, text, size=None, color=None, bold=False, italic=False) -> None:
        """``text`` into ``p``: **bold** spans and {{fields}} (highlighted, bracketed: the person fills them in)."""
        parts = re.split(r"(\*\*[^*]+\*\*|\{\{[^{}]{1,60}?\}\})", str(text or ""))
        for part in parts:
            if not part:
                continue
            fb, fh = bold, False
            if part.startswith("**") and part.endswith("**") and len(part) > 4:
                part, fb = part[2:-2], True
            m = FIELD.fullmatch(part)
            if m:
                label = m.group(1).strip()
                self.fields.append(label)
                part, fh = f"[{label}]", True
            r = p.add_run(part)
            r.bold = fb or None
            r.italic = italic or None
            if size:
                r.font.size = Pt(size)
            if color or fh:
                r.font.color.rgb = _rgb("121A2E" if fh else color)  # a field reads dark on its highlight
            if fh:
                rpr = r._r.get_or_add_rPr()
                hl = OxmlElement("w:highlight")
                hl.set(qn("w:val"), "yellow")
                rpr.append(hl)

    def _cite(self, where: str, source, *, inline: bool = False) -> str:
        """« Source : [1] Insee ; Chiffres communiqués » for a block, from numbers of sources.json or short texts."""
        out = []
        for s in source if isinstance(source, (list, tuple)) else [source] if source not in (None, "") else []:
            if isinstance(s, bool):
                continue
            if isinstance(s, str) and (ref := REFERENCE.fullmatch(s.strip())):
                s = int(ref[1])
            if isinstance(s, int) or (isinstance(s, str) and s.strip().isdecimal()):
                n = int(s)
                if n not in self.sources:
                    known = ", ".join(str(k) for k in sorted(self.sources)) or "none"
                    self.problems.append(f"{where}: source {n} is unknown (sources: {known}); add it with "
                                         "d.source(n, title, url) or write the source as a short text")  # fmt: skip
                    continue
                if n not in self.cited:
                    self.cited.append(n)
                # The bibliography already contains the full names. Avoid repeating a whole source title
                # after every sentence. Keep plain-text attributions (e.g. data supplied by the user).
                out.append(f"[{n}]" if inline else f"[{n}] {self.sources[n]['title']}")
            else:
                if "[" in str(s) or "]" in str(s):
                    self.problems.append(f"{where}: use a source number or a list of numbers for references")
                    continue
                out.append(str(s)[:140])
        return " ; ".join(out)

    def _attribution(self, p, where: str, text, source) -> None:
        """Append only references not already placed in this paragraph by the author."""
        if source is None or source == "":
            return
        seen = {int(n) for n in REFERENCE.findall(FIELD.sub("", str(text)))}
        refs = []
        for item in source if isinstance(source, (list, tuple)) else [source]:
            token = str(item).strip()
            match = REFERENCE.fullmatch(token)
            if match or token.isdecimal():
                item = int(match[1] if match else token)
                if item in seen:
                    continue
                seen.add(item)
            refs.append(item)
        inline = self.editorial and all(isinstance(n, int) for n in refs)
        cite = self._cite(where, refs, inline=inline)
        if cite:
            r = p.add_run(" " + cite if inline else f"  ({cite})")
            r.font.size = Pt(SIZE["meta"])
            r.font.color.rgb = _rgb(self.c["muted"])

    def _source_line(self, text: str, align=WD_ALIGN_PARAGRAPH.LEFT, *, above=False) -> None:
        if not text:
            return
        p = self.doc.add_paragraph()
        if WORD_LAYOUT >= 4:
            p.paragraph_format.keep_together = True
        p.alignment = align
        if above:
            p.paragraph_format.keep_with_next = True
            p.paragraph_format.space_before, p.paragraph_format.space_after = Pt(6), Pt(2)
        else:
            p.paragraph_format.space_before, p.paragraph_format.space_after = Pt(2), Pt(10)
        r = p.add_run(f"{self.w['source']} : {text}")
        r.font.size, r.italic = Pt(SIZE["meta"]), True
        r.font.color.rgb = _rgb(self.c["muted"])

    def _block(self, kind: str, **facts) -> dict:
        b = {"n": len(self.blocks) + 1, "kind": kind, **facts}
        self.blocks.append(b)
        return b

    def _p(self, style: str | None = None):
        return self.doc.add_paragraph(style=style) if style else self.doc.add_paragraph()

    # ------------------------------------------------------------ the cover, the contents

    def cover(self, kicker: str = "", facts: list | None = None, image: str | None = None,
              summary: str = "") -> None:  # fmt: skip
        """Optional opening page for a long report. All parts stay in normal Word flow, including a portrait
        picture or a long title. Older documents retain their original title band when re-opened."""
        where = self._where("cover")
        if self.blocks:
            self.problems.append(f"{where}: cover() must be the first call")
        if self.kind not in ("report", "memo"):
            self.problems.append(f"{where}: a {self.kind} has no cover (reports and memos only)")
            return
        self._check(where, "kicker", kicker)
        self._has_cover = True
        if self.editorial or summary:
            self._front_page(where, kicker, facts, image, summary)
            return
        band_h = 12.5 if not image else 10.5
        p = self._p()
        self._anchor_rect(p, 0, 0, PAGE_W, band_h, self.c["dark"])
        self._anchor_rect(p, KINDS[self.kind][2], band_h - 0.9, 3.2, 0.22, self.c["accent"])
        p.paragraph_format.space_before = Pt(70)
        if kicker:
            self._runs(p, str(kicker).upper(), SIZE["small"] + 1, self.c["on-dark"], bold=True)
        t = self._p("Title")
        t.paragraph_format.space_before = Pt(18 if kicker else 0)
        self._runs(t, self.title, color="FFFFFF")
        t.paragraph_format.line_spacing = 1.05
        if self.subtitle:
            s = self._p("Subtitle")
            self._runs(s, self.subtitle, color=self.c["on-dark"])
        used = None
        if image:
            m = self._image(where, image)
            if m:
                ip = self._p()
                ip.paragraph_format.space_before = Pt(90)
                # Leave room for the title band, the credit and the facts even for a portrait.
                place_picture(ip, m["path"], Cm(self.text_w), Cm(8.5), m.get("alt", ""))
                self._credit_line(m)
                used = m["id"]
        foot = self._p()
        foot.paragraph_format.space_before = Pt(250 if not image else 18)
        rows = [(str(a), str(b)) for a, b in (facts or [])] or [("Date", self.date)]
        if not any(a.lower() == "date" for a, _ in rows) and len(rows) < 5:
            rows.append(("Date", self.date))
        for label, value in rows:
            self._check(where, "fact", value)
            fp = self._p()
            fp.paragraph_format.space_after = Pt(2)
            self._runs(fp, label.upper() + "   ", SIZE["meta"], self.c["muted"], bold=True)
            self._runs(fp, value, SIZE["body"], self.c["ink"])
        brk = self._p()
        brk.add_run().add_break(WD_BREAK.PAGE)
        self._cover_break = brk._p
        self._block("cover", title=self.title, image=used, facts=len(rows))

    def _front_page(self, where, kicker, facts, image, summary) -> None:
        # A photograph can take up the upper half of the page. A text-only opening gives the hierarchy
        # to the title and the finding. No absolute coordinates or white text on a floating background.
        used = None
        rows = [(str(a), str(b)) for a, b in (facts or [])]
        if not any(a.casefold() == "date" for a, _ in rows) and len(rows) < 5:
            rows.append(("Date", self.date))
        if image and (m := self._image(where, image)):
            ip = self._p()
            ip.paragraph_format.keep_with_next = True
            place_picture(ip, m["path"], Cm(self.text_w), Cm(8.5), m.get("alt", ""))
            self._credit_line(m)
            used = m["id"]
        if kicker:
            p = self._p()
            p.paragraph_format.space_before = Pt(16 if used else 68)
            p.paragraph_format.keep_with_next = True
            self._runs(p, str(kicker).upper(), 10, self.c["accent"], bold=True)
        p = self._p("Title")
        p.paragraph_format.space_before = Pt(4 if kicker else 18 if used else 80)
        self._runs(p, self.title, 36 if len(self.title) <= 42 else 26)
        if self.subtitle:
            self._runs(self._p("Subtitle"), self.subtitle)
        if summary:
            self._check(where, "summary", summary)
            self._runs(self._p(), summary, 12, self.c["ink"])
        for i, (label, value) in enumerate(rows):
            self._check(where, "fact", value)
            p = self._p()
            p.paragraph_format.space_before = Pt(18 if used or summary else 40) if i == 0 else Pt(0)
            p.paragraph_format.space_after = Pt(4)
            self._runs(p, label.upper() + "   ", SIZE["meta"], self.c["muted"], bold=True)
            self._runs(p, value)
        brk = self._p()
        brk.add_run().add_break(WD_BREAK.PAGE)
        self._cover_break = brk._p
        self._block("cover", title=self.title, image=used, facts=len(rows), text=str(summary))

    def toc(self) -> None:
        """The contents (« Sommaire »): one line per heading of level 1 and 2 with its page number (Word page
        fields, clickable), on a page of its own after the cover."""
        where = self._where("toc")
        if self._toc_at is not None:
            self.problems.append(f"{where}: toc() is called twice")
            return
        p = self._p()
        p.paragraph_format.space_after = Pt(14)
        self._runs(p, self.w["toc"], SIZE["h1"] + 3, self.c["head"], bold=True)
        self._toc_at = len(self.doc.element.body) - 1  # entries are inserted after this paragraph at save()
        self._toc_par = p
        self._block("toc")

    def _toc_fill(self) -> None:
        if self._toc_par is None:
            return
        anchor = self._toc_par._p
        for e in reversed(self.toc_entries):
            p = self.doc.add_paragraph(style=f"TOC {e['level']}")
            el = p._p
            link = OxmlElement("w:hyperlink")
            link.set(qn("w:anchor"), e["bookmark"])
            r = OxmlElement("w:r")
            t = OxmlElement("w:t")
            t.text = e["text"]
            t.set(qn("xml:space"), "preserve")
            r.append(t)
            link.append(r)
            el.append(link)
            tab = OxmlElement("w:r")
            tab.append(OxmlElement("w:tab"))
            el.append(tab)
            _fld(p, f"PAGEREF {e['bookmark']} \\h", "")
            anchor.addnext(el)
        last = anchor
        for _ in self.toc_entries:
            last = last.getnext()
        brk = OxmlElement("w:p")
        r = OxmlElement("w:r")
        b = OxmlElement("w:br")
        b.set(qn("w:type"), "page")
        r.append(b)
        brk.append(r)
        last.addnext(brk)

    # ------------------------------------------------------------ text blocks

    def heading(self, text: str, level: int = 1) -> None:
        """A real Word heading (level 1-3): the navigation pane and the contents read it. In a contract, a level-1
        heading is an article title (prefer d.article)."""
        where = self._where("heading")
        level = int(level) if str(level).isdigit() else 1
        if level not in (1, 2, 3):
            self.problems.append(f"{where}: level {level}, use 1, 2 or 3")
            level = 1
        self._check(where, "heading", text)
        if not str(text or "").strip():
            self.problems.append(f"{where}: an empty heading")
        prev = [b for b in self.blocks if b["kind"] == "heading"]
        if level > 1 and not prev:
            self.problems.append(f"{where}: a level-{level} heading before any level-1 heading")
        if prev and prev[-1]["level"] < level - 1:
            self.problems.append(f"{where}: level {level} right after level {prev[-1]['level']}: do not skip a level")
        p = self._p(f"Heading {level}")
        self._runs(p, text)
        self._bid += 1
        mark = f"_Toc_bird_{self._bid}"
        _bookmark(p, mark, self._bid)
        if level <= 2:  # exactly the contents lines, with the heading as Word displays it (bold spans, fields)
            self.toc_entries.append({"text": p.text, "level": level, "bookmark": mark})
        self._block("heading", level=level, text=str(text))

    def lead(self, text: str, source=None, image: str | None = None) -> None:
        """A short opening statement. Still a paragraph in the manifest, for introduction-preserving edits."""
        self._para(text, source, "left", lead=True, image=image)

    def _illustrated_lead(self, m: dict):
        """One editable row. A portrait beside its explanation leaves room for evidence on a one-page brief."""
        t = self.doc.add_table(rows=1, cols=2)
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        _cell_margins(t, 90, 90, 0, 0)
        _widths(t, [self.text_w - 5.6, 5.6])
        _borders(t._tbl.tblPr, "tblBorders", dict.fromkeys(("top", "bottom", "left", "right", "insideH", "insideV")))
        _no_split(t.rows[0])
        left, right = t.rows[0].cells
        left.vertical_alignment = right.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        p, pic = left.paragraphs[0], right.paragraphs[0]
        p.style = "Lead"
        p.paragraph_format.right_indent = Cm(0.45)
        pic.paragraph_format.space_after = Pt(3)
        try:
            place_picture(pic, m["path"], Cm(5.1), Cm(5.4), m.get("alt", ""))
        except Exception:  # noqa: BLE001 - a corrupt image must reach the script repair loop
            self.problems.append("lead: the picture could not be placed")
        if m.get("credit"):
            self._credit_line(m, right.add_paragraph())
            self._lead_credits.add(str(m["id"]))
        return p

    def para(self, text: str, source=None, align: str = "left") -> None:
        """A paragraph of real sentences: **bold** for the key words, {{field}} for what the person
        fills in. ``align``: left | justify | center."""
        self._para(text, source, align, lead=False)

    def _para(self, text, source, align, *, lead: bool, image=None) -> None:
        where = self._where("lead" if lead else "para")
        self._check(where, "paragraph", text)
        if not str(text or "").strip():
            self.problems.append(f"{where}: an empty paragraph")
        if lead and "Lead" not in self.doc.styles:
            style = self.doc.styles.add_style("Lead", 1)
            style.base_style = self.doc.styles["Normal"]
            style.font.size = Pt(13)
            style.font.color.rgb = _rgb(self.c["head"])
            style.paragraph_format.keep_together = True
            style.paragraph_format.space_before = Pt(7)
            style.paragraph_format.space_after = Pt(12)
        media = self._image(where, image) if image else None
        p = self._illustrated_lead(media) if media else self._p("Lead" if lead else None)
        p.alignment = {"justify": WD_ALIGN_PARAGRAPH.JUSTIFY, "center": WD_ALIGN_PARAGRAPH.CENTER}.get(
            align, WD_ALIGN_PARAGRAPH.LEFT)
        self._runs(p, text)
        self._attribution(p, where, text, source)
        block = self._block("para", text=str(text), words=_words(text))
        if lead:
            block["style"] = "lead"
            if media:
                block["image"] = str(image)

    def timeline(self, events: list, source=None) -> None:
        """Paired dates and events in the author's order. Each milestone stays together across page breaks."""
        where = self._where("timeline")
        max_events = MAX["table_cells"] // 2
        rows = list(islice(events or [], max_events + 1))
        if len(rows) > max_events:
            self.problems.append(f"{where}: more than {max_events} events; split the timeline into sections")
            return
        if not rows or any(not isinstance(x, (list, tuple)) or len(x) != 2 or
                           not all(str(v or "").strip() for v in x) for x in rows):
            self.problems.append(f"{where}: use (date, event) pairs, each with a date and a description")
            return
        above = WORD_LAYOUT >= 4 and len(rows) == 1
        if above:
            self._source_line(self._cite(where, source), above=True)
        t = self.doc.add_table(rows=len(rows), cols=2)
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        _cell_margins(t, 100, 100, 80, 80)
        _borders(t._tbl.tblPr, "tblBorders", {"top": None, "bottom": None, "left": None, "right": None,
                                              "insideH": (4, self.c["hair"]), "insideV": None})
        date_w = max(2.5, min(5.2, max(len(str(a)) for a, _ in rows) * 0.26 + 0.6))
        _widths(t, [date_w, self.text_w - date_w])
        for row, (date, event) in zip(t.rows, rows, strict=True):
            self._check(where, "date", date)
            self._check(where, "event", event)
            left, right = (c.paragraphs[0] for c in row.cells)
            left.paragraph_format.space_after = right.paragraph_format.space_after = Pt(0)
            self._runs(left, date, SIZE["body"], self.c["accent"], bold=True)
            self._runs(right, event)
            if WORD_LAYOUT < 4 or _compact_row(row, self.text_w - date_w):
                _no_split(row)
        cite = "" if above else self._cite(where, source)
        for i in _list_links(len(rows), cite):
            _keep_row(t.rows[i])
        self._source_line(cite)
        self._block("timeline", text=" ".join(f"{date} {event}" for date, event in rows))

    def bullets(self, items: list, numbered: bool = False, source=None) -> None:
        """A native list of strings or (label, text) pairs shown « **label** — text »."""
        where = self._where("bullets")
        items = list(islice(items or [], MAX["items"] + 1))
        if not 1 <= len(items) <= MAX["items"]:
            self.problems.append(f"{where}: use 1 to {MAX['items']} items per list; split longer lists into sections")
            return
        texts, paragraphs = [], []
        for it in items:
            label, text = (it[0], it[1]) if isinstance(it, (list, tuple)) and len(it) >= 2 else ("", it)
            self._check(where, "item", f"{label} {text}")
            p = self._p("List Number" if numbered else "List Bullet")
            paragraphs.append(p)
            if label:
                self._runs(p, str(label), bold=True)
                self._runs(p, " — " + str(text))
            else:
                self._runs(p, str(text))
            texts.append(f"{label} {text}".strip())
        seen = [t.lower() for t in texts]
        if len(set(seen)) < len(seen):
            self.problems.append(f"{where}: the same item twice")
        cite = self._cite(where, source)
        for i in _list_links(len(items), cite):
            paragraphs[i].paragraph_format.keep_with_next = True
        self._source_line(cite)
        self._block("bullets", items=texts, words=_written_words(texts))

    def callout(self, text: str, kind: str = "key", title: str = "", source=None) -> None:
        """A framed box: ``kind`` key (the message to remember) | note | warning."""
        where = self._where("callout")
        self._check(where, "callout", f"{title} {text}")
        color = {"warning": "C27A2C", "note": self.c["muted"]}.get(kind, self.c["accent"])
        t = self.doc.add_table(rows=1, cols=1)
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        _widths(t, [self.text_w])
        cell = t.cell(0, 0)
        _shade(cell, self.c["tint"] if kind != "warning" else "FFF4E0")
        tcPr = cell._tc.get_or_add_tcPr()
        _borders(tcPr, "tcBorders", {"left": (24, color), "top": None, "bottom": None, "right": None})
        _cell_margins(t, 120, 120, 220, 180)
        p = cell.paragraphs[0]
        p.paragraph_format.space_after = Pt(2)
        if title:
            self._runs(p, title, SIZE["body"] + 0.5, color, bold=True)
            p = cell.add_paragraph()
        self._runs(p, text)
        self._attribution(p, where, f"{title} {text}", source)
        if WORD_LAYOUT >= 4 and _compact_row(t.rows[0], self.text_w):
            _no_split(t.rows[0])
        self._p().paragraph_format.space_after = Pt(2)
        self._block("callout", text=f"{title} {text}".strip(), style=kind)

    def quote(self, text: str, author: str = "", source=None) -> None:
        """A real quotation, with its author (never one you are not sure of)."""
        where = self._where("quote")
        self._check(where, "quote", text)
        p = self._p()
        ppr = p._p.get_or_add_pPr()
        _borders(ppr, "pBdr", {"left": (18, self.c["accent"], 12)})
        p.paragraph_format.left_indent = Cm(0.6)
        p.paragraph_format.space_before, p.paragraph_format.space_after = Pt(8), Pt(2)
        self._runs(p, f"« {text} »" if self.lang == "fr" else f"“{text}”", SIZE["body"] + 1.5, self.c["head"],
                   italic=True)  # fmt: skip
        cite = self._cite(where, source)
        if WORD_LAYOUT >= 4 and (author or cite):
            p.paragraph_format.keep_with_next = True
        if author:
            a = self._p()
            if WORD_LAYOUT >= 4:
                a.paragraph_format.keep_together = True
                if cite:
                    a.paragraph_format.keep_with_next = True
            a.paragraph_format.left_indent = Cm(0.6)
            self._runs(a, "— " + str(author), SIZE["small"], self.c["muted"])
        self._source_line(cite)
        self._block("quote", text=str(text), author=str(author))

    def page_break(self) -> None:
        self._p().add_run().add_break(WD_BREAK.PAGE)
        self._block("page_break")

    # ------------------------------------------------------------ figures: key figures, tables, charts, pictures

    def kpis(self, items: list, source=None) -> None:
        """Key figures, at most four across: (value, label) or (value, label, context)."""
        where = self._where("kpis")
        items = list(islice(items or [], MAX["table_cells"] + 1))
        if not items or len(items) > MAX["table_cells"]:
            self.problems.append(f"{where}: use 1 to {MAX['table_cells']} key figures per group")
            return
        if any(not isinstance(x, (list, tuple)) or len(x) not in (2, 3) for x in items):
            self.problems.append(f"{where}: each key figure needs a value and label, with optional context")
            return
        blank = [str(it[0]) for it in items if FIELD.search(str(it[0])) and not re.search(r"\d", FIELD.sub("", str(it[0])))]
        if blank:
            self.problems.append(f"{where}: « {blank[0]} » as a key figure is no figure — kpis show figures you have "
                                 "(given or read by a tool); without them leave kpis out and say it in a sentence "
                                 "with a field where the person writes their figure")  # fmt: skip
        # Balance the rows (e.g. 3+2 rather than 4+1) and let Word break between them.
        rows = (len(items) + 3) // 4
        width, extra = divmod(len(items), rows)
        # Writer can detach a trailing source from a single-row table even with
        # keepNext on each cell. Introduce the entire group on its first page.
        if WORD_LAYOUT >= 4:
            cite = self._cite(where, source)
            self._source_line(cite, above=True)
        start = 0
        for i in range(rows):
            stop = start + width + (i < extra)
            if start:
                gap = self._p()
                gap.paragraph_format.line_spacing = Pt(3)
                gap.paragraph_format.space_after = Pt(0)
            self._kpi_row(where, items[start:stop])
            start = stop
        if WORD_LAYOUT < 4:
            cite = self._cite(where, source)
            self._source_line(cite)
        if not cite:
            self._p().paragraph_format.space_after = Pt(4)
        labels = [" ".join(str(x) for x in it) for it in items]
        self._block("kpis", items=labels, words=_written_words(labels))

    def _kpi_row(self, where, items):
        t = self.doc.add_table(rows=1, cols=len(items))
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        t.autofit = False
        _cell_margins(t, 140, 140, 140, 140)
        tblPr = t._tbl.tblPr
        _borders(tblPr, "tblBorders", {"insideV": (24, "FFFFFF"), "top": None, "bottom": None, "left": None,
                                       "right": None, "insideH": None})  # fmt: skip
        _widths(t, [self.text_w / len(items)] * len(items))
        for i, it in enumerate(items):
            value, label = str(it[0]), str(it[1])
            context = str(it[2]) if len(it) > 2 else ""
            self._check(where, "value", value)
            self._check(where, "label", f"{label} {context}")
            cell = t.cell(0, i)
            _shade(cell, self.c["tint"])
            p = cell.paragraphs[0]
            p.paragraph_format.space_after = Pt(0)
            self._runs(p, value, SIZE["kpi"], self.c["accent"], bold=True)
            q = cell.add_paragraph()
            q.paragraph_format.space_after = Pt(0)
            self._runs(q, label, SIZE["small"] + 0.5, self.c["head"], bold=True)
            if context:
                c = cell.add_paragraph()
                c.paragraph_format.space_after = Pt(0)
                self._runs(c, context, SIZE["meta"], self.c["muted"])
        if WORD_LAYOUT >= 4 and _compact_row(t.rows[0], self.text_w / len(items)):
            _no_split(t.rows[0])

    def table(self, header: list, rows: list, title: str = "", total: bool | str = False, widths: list | None = None,
              source=None, note: str = "") -> None:  # fmt: skip
        """A real Word table: ``header`` the column names, ``rows`` lists of cells (numbers as numbers: 42000 shows
        « 42 000 », right-aligned), ``title`` its caption (« Tableau 2 — Budget par poste »), ``total`` True: a total
        row summing numeric columns, including amounts such as « 80 000 € » with a consistent unit. The first
        column holds the total's label. ``widths`` relative widths. ≤ 8 columns, ≤ 480 data cells. The header repeats."""
        where = self._where("table")
        header = [str(h) for h in header or []]
        rows = [list(r) for r in rows or [] if isinstance(r, (list, tuple))]
        if not 1 <= len(header) <= MAX["cols"]:
            self.problems.append(f"{where}: {len(header)} columns, 1 to {MAX['cols']}")
            return
        if not rows:
            self.problems.append(f"{where}: a table needs rows")
        # A narrow appendix flows onto subsequent pages. Bound the total work by
        # the same cell budget as the original 60 rows × 8 columns.
        max_rows = MAX["table_cells"] // len(header)
        if len(rows) > max_rows:
            self.problems.append(f"{where}: {len(rows)} rows, at most {max_rows} for {len(header)} columns. "
                                 "Split the table into sections with their own headings")
            return
        for i, r in enumerate(rows, 1):
            if len(r) != len(header):
                self.problems.append(f"{where}: row {i} has {len(r)} cells for {len(header)} columns")
        empty = sum(1 for r in rows for c in r[1:] if str(c).strip() in ("", "—", "-", "–", "?", "n.c.", "N/A"))
        cells = sum(max(0, len(r) - 1) for r in rows)
        if cells and empty > cells / 3:
            self.problems.append(f"{where}: {empty} of {cells} cells are empty or « — »: keep the columns you can "
                                 "fill, or write a field {{…}} where the person fills a value in")  # fmt: skip
        # A reusable form can be built as a memo. A report should have some actual data in the row labels.
        if self.kind == "report" and rows and sum(1 for r in rows if r and _only_field(str(r[0]))) > len(rows) / 2:
            self.problems.append(f"{where}: the rows are named by fields: a grid of blanks is a form, not content — "
                                 "name the rows yourself (the usual items, activities, steps) and keep a field only "
                                 "for a value the person alone has, or leave the table out")  # fmt: skip
        for h in header:
            self._check(where, "header", h)
        columns = [[r[j] for r in rows if j < len(r)] for j in range(len(header))]
        totals = [_column_total(header[j], col, self.lang) if total and j else "" for j, col in enumerate(columns)]
        if total and not any(totals):
            self.problems.append(f"{where}: total=True but no column can be summed. Put numbers in a column "
                                 "after the row labels, with one common unit in the header, or omit total.")
        numeric = [bool(totals[j]) or (any(_num(v) for v in col)
                   and all(_num(v) or NUMERIC.match(str(v)) or not str(v).strip() for v in col))
                   for j, col in enumerate(columns)]  # fmt: skip
        designed = self.editorial and WORD_LAYOUT >= 3
        if designed:
            shown = [[self._show(v) for v in col] for col in columns]
            for j, col in enumerate(shown):
                values = [value for value in col if value.strip() not in ("", "—", "–", "-")]
                if values and all(_quantity(value) for value in values):
                    numeric[j] = True
        if total and totals:
            totals[0] = str(total) if isinstance(total, str) else self.w["total"]
        if title:
            self._n["table"] += 1
            self._check(where, "title", title)
            cp = self._p("Caption")
            self._runs(cp, f"{self.w['table']} {self._n['table']} — {title}")
        n_rows = len(rows) + 1 + (1 if total else 0)
        t = self.doc.add_table(rows=n_rows, cols=max(1, len(header)))
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        t.autofit = False
        padding = 80 if designed and len(rows) <= 8 else 50
        _cell_margins(t, padding, padding, 100, 100)
        _borders(t._tbl.tblPr, "tblBorders", {"top": None, "left": None, "right": None, "insideV": None,
                                              "bottom": (8, self.c["head"]), "insideH": (4, self.c["hair"])})  # fmt: skip
        ws = list(widths or [])
        if len(ws) != len(header) or not all(_num(x) and x > 0 for x in ws):
            if designed:
                ws = _table_weights(header, shown, totals, numeric, self.text_w)
            else:
                ws = [max(4, min(30, max([len(header[j]), len(totals[j])] + [len(self._show(v)) for v in col])))
                      for j, col in enumerate(columns)]
        tot = float(sum(ws)) or 1.0
        _widths(t, [self.text_w * wj / tot for wj in ws])
        for j, (h, c) in enumerate(zip(header, t.rows[0].cells, strict=True)):
            _shade(c, self.c["head"])
            if designed:
                c.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            p = c.paragraphs[0]
            p.paragraph_format.space_after = Pt(0)
            p.alignment = WD_ALIGN_PARAGRAPH.RIGHT if numeric[j] else WD_ALIGN_PARAGRAPH.LEFT
            self._runs(p, h, SIZE["small"] + 0.5, "FFFFFF", bold=True)
        if self.editorial:
            _no_split(t.rows[0])
        _header_row(t.rows[0])
        # Table.cell walks the whole grid on each access. Resolve each row once.
        for i, (r, row) in enumerate(zip(rows, t.rows[1:len(rows) + 1], strict=True), 1):
            _no_split(row)
            for j, c in enumerate(row.cells):
                v = r[j] if j < len(r) else ""
                self._check(where, "cell", v)
                if i % 2 == 0:
                    _shade(c, self.c["tint"])
                if designed:
                    c.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
                p = c.paragraphs[0]
                p.paragraph_format.space_after = Pt(0)
                p.alignment = WD_ALIGN_PARAGRAPH.RIGHT if numeric[j] else WD_ALIGN_PARAGRAPH.LEFT
                self._runs(p, self._show(v), SIZE["small"] + 0.5, bold=(j == 0 and len(header) > 2))
        if total:
            i = n_rows - 1
            if self.editorial:
                _no_split(t.rows[i])
            for j, c in enumerate(t.rows[i].cells):
                if designed:
                    _borders(c._tc.get_or_add_tcPr(), "tcBorders", {"top": (8, self.c["accent"])})
                _shade(c, self.c["soft"])
                p = c.paragraphs[0]
                p.paragraph_format.space_after = Pt(0)
                p.alignment = WD_ALIGN_PARAGRAPH.RIGHT if numeric[j] else WD_ALIGN_PARAGRAPH.LEFT
                self._runs(p, totals[j], SIZE["small"] + 0.5, self.c["head"], bold=True)
        cite = self._cite(where, source)
        if self.editorial and rows:
            _table_flow(t, len(rows), bool(total), bool(note or cite))
        if note or cite:
            np_ = self._p()
            if self.editorial:
                np_.paragraph_format.keep_together = True
            np_.paragraph_format.space_before, np_.paragraph_format.space_after = Pt(3), Pt(10)
            r = np_.add_run(" ".join(x for x in [note, f"{self.w['source']} : {cite}" if cite else ""] if x))
            r.font.size, r.italic = Pt(SIZE["meta"]), True
            r.font.color.rgb = _rgb(self.c["muted"])
        else:
            self._p().paragraph_format.space_after = Pt(4)
        self._block("table", title=str(title), header=header, rows=len(rows), cols=len(header),
                    words=_written_words([title, note, *header]) + _written_words(c for r in rows for c in r),
                    cells=[self._show(c) for r in rows for c in r])  # fmt: skip

    def _show(self, v) -> str:
        return fmt_number(v, self.lang) if _num(v) else str(v if v is not None else "")

    def chart(self, kind: str, categories: list, series: dict, title: str = "", unit: str = "", source=None,
              height: float = 7.5, *, sizes: dict | None = None) -> None:  # fmt: skip
        """A native Word chart with an editable workbook. Pass a kind from CHART_KINDS and
        series as {name: [numbers]}. For scatter or bubble, categories are numeric X values.
        For bubble, sizes maps each series name to one positive number per point.
        Percent charts use original amounts. Office calculates each category's shares.
        ``title`` the caption that says the point (« Figure 1 — Les adhésions ont doublé en trois ans »);
        ``unit`` on the labels (« € », « % »); ``height`` in cm."""
        where = self._where("chart")
        start = len(self.problems)
        xy = kind in ("scatter", "bubble")
        cats = list(categories or []) if xy else [str(c) for c in categories or []]
        ser = {str(k): list(v or []) for k, v in dict(series or {}).items()}

        def finite(x):
            return _num(x) and -1e308 <= x <= 1e308

        if kind not in CHART_KINDS:
            self.problems.append(f"{where}: chart kind {kind!r} unknown: {', '.join(CHART_KINDS)}")
            kind = "column"
        if not cats or not ser:
            self.problems.append(f"{where}: a chart needs categories and at least one series")
        for name, vals in ser.items():
            if len(vals) != len(cats):
                self.problems.append(f"{where}: series « {name} » has {len(vals)} values for {len(cats)} categories")
            if not all(finite(v) for v in vals):
                self.problems.append(f"{where}: series « {name} » must hold numbers only (finite, no text or unit)")
        if xy and not all(finite(c) for c in cats):
            self.problems.append(f"{where}: {kind} needs finite numeric X values in categories, not labels")
        if kind == "bubble":
            if not isinstance(sizes, dict) or set(sizes) != set(ser) or any(
                not isinstance(v, (list, tuple)) or len(v) != len(cats)
                or not all(finite(n) and n > 0 for n in v) for v in sizes.values()
            ):
                self.problems.append(f"{where}: bubble needs sizes={{series name: [positive number per point]}}")
        elif sizes is not None:
            self.problems.append(f"{where}: sizes is only for bubble charts")
        if len(self.problems) == start and kind.startswith("percent_"):
            if any(min(row) < 0 or max(row) == 0 for row in zip(*ser.values(), strict=True)):
                self.problems.append(f"{where}: {kind} needs nonnegative amounts and a positive total per category")
        if len(self.problems) == start and kind in ("radar", "radar_filled"):
            if len(cats) < 3 or any(min(v) < 0 for v in ser.values()):
                self.problems.append(f"{where}: radar needs at least three categories and nonnegative values")
        if kind in ("pie", "doughnut") and len(ser) != 1:
            self.problems.append(f"{where}: a {kind} chart takes exactly one series")
        if any(FIELD.search(str(x)) for x in [*cats, *ser, unit, title]):
            self.problems.append(f"{where}: a chart with fields ({{{{…}}}}) draws figures nobody gave — a chart shows "
                                 "real figures only (given or read by a tool); without them, leave the chart out")  # fmt: skip
        if len(cats) * len(ser) > MAX["chart_values"]:
            self.problems.append(f"{where}: more than {MAX['chart_values']} chart values; split the series")
            return
        self._check(where, "title", title)
        ok = len(self.problems) == start
        if title:
            self._n["figure"] += 1
            cp = self._p("Caption")
            self._runs(cp, f"{self.w['figure']} {self._n['figure']} — {title}")
        if ok:
            p = self._p()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.keep_with_next = True
            insert_chart(self.doc, p, kind, cats, ser, title or self.title, unit, Cm(self.text_w),
                         Cm(max(4.0, min(12.0, float(height)))), sizes=sizes, palette=self.c)  # fmt: skip
        self._source_line(self._cite(where, source))
        if not self._cite(where, source):
            self._p().paragraph_format.space_after = Pt(2)
        self._block("chart", chart=kind, title=str(title), categories=cats, series={k: v for k, v in ser.items()},
                    words=_written_words([title]), **({"sizes": sizes} if sizes is not None else {}))

    def _image(self, where: str, image) -> dict | None:
        m = self.images.get(str(image))
        if m is None:
            known = ", ".join(sorted(self.images)) or "none in this document"
            self.problems.append(f"{where}: image {image!r} is unknown: use an id of images.json ({known}); never a "
                                 "file name of your own")  # fmt: skip
            return None
        if str(image) not in self.credited:
            self.credited.append(str(image))
        return m

    def _credit_line(self, m: dict, paragraph=None) -> None:
        credit = str(m.get("credit") or "").strip()
        if credit:
            p = self._p() if paragraph is None else paragraph
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.space_after = Pt(10)
            label = self.w["credit"]
            r = p.add_run(credit if credit.lower().startswith((label.lower(), "photo", "graphique", "chart", "©"))
                          else f"{label} : {credit}")  # fmt: skip
            r.font.size, r.italic = Pt(SIZE["meta"]), True
            r.font.color.rgb = _rgb(self.c["muted"])

    def image(self, image: str, caption: str = "", width: float = 0.0) -> None:
        """A picture Bird's tools found (an id of images.json, e.g. "img1"), its caption above, its credit below;
        ``width`` in cm (the text width by default)."""
        where = self._where("image")
        m = self._image(where, image)
        if caption:
            self._n["figure"] += 1
            self._check(where, "caption", caption)
            cp = self._p("Caption")
            cp.paragraph_format.keep_with_next = True
            self._runs(cp, f"{self.w['figure']} {self._n['figure']} — {caption}")
        if m:
            p = self._p()
            p.paragraph_format.keep_with_next = bool(m.get("credit"))
            w = float(width) if _num(width) and 2 <= float(width) <= self.text_w else self.text_w
            try:
                place_picture(p, m["path"], Cm(w), Cm(16), caption or m.get("alt", ""))
            except Exception:  # noqa: BLE001 - a picture python-docx cannot read
                self.problems.append(f"{where}: image {image!r} could not be placed")
            self._credit_line(m)
        self._block("image", image=str(image), caption=str(caption), words=_written_words([caption]))

    def _anchor_rect(self, p, x_cm, y_cm, w_cm, h_cm, color) -> None:
        """A filled rectangle anchored to the PAGE behind the text (a cover band, a CV band)."""
        self._shape_id += 1
        e = 360000  # EMU per cm
        p._p.append(parse_xml(
            f'<w:r xmlns:w="{_W}"><w:drawing><wp:anchor xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/'
            f'wordprocessingDrawing" distT="0" distB="0" distL="0" distR="0" simplePos="0" relativeHeight="'
            f'{self._shape_id}" behindDoc="1" locked="1" layoutInCell="1" allowOverlap="1"><wp:simplePos x="0" y="0"/>'
            f'<wp:positionH relativeFrom="page"><wp:posOffset>{int(x_cm * e)}</wp:posOffset></wp:positionH>'
            f'<wp:positionV relativeFrom="page"><wp:posOffset>{int(y_cm * e)}</wp:posOffset></wp:positionV>'
            f'<wp:extent cx="{int(w_cm * e)}" cy="{int(h_cm * e)}"/><wp:effectExtent l="0" t="0" r="0" b="0"/>'
            f'<wp:wrapNone/><wp:docPr id="{self._shape_id}" name="Band {self._shape_id}"/><wp:cNvGraphicFramePr/>'
            f'<a:graphic xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><a:graphicData uri="http://'
            f'schemas.microsoft.com/office/word/2010/wordprocessingShape"><wps:wsp xmlns:wps="http://schemas.'
            f'microsoft.com/office/word/2010/wordprocessingShape"><wps:cNvSpPr/><wps:spPr><a:xfrm><a:off x="0" y="0"/>'
            f'<a:ext cx="{int(w_cm * e)}" cy="{int(h_cm * e)}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/>'
            f'</a:prstGeom><a:solidFill><a:srgbClr val="{color}"/></a:solidFill><a:ln><a:noFill/></a:ln></wps:spPr>'
            f'<wps:bodyPr/></wps:wsp></a:graphicData></a:graphic></wp:anchor></w:drawing></w:r>'))  # fmt: skip

    # ------------------------------------------------------------ a letter

    def letter(self, sender: list, recipient: list, subject: str, body: list, salutation: str = "",
               closing: str = "", signature: str = "", place_date: str = "", ps: str = "") -> None:  # fmt: skip
        """A whole letter on one page (kind="letter"), French layout: ``sender`` lines top left, ``recipient``
        lines on the right, ``place_date`` (« Lyon, le 11 décembre 2026 »), ``subject`` (« Objet : … » is added),
        ``salutation`` (« Madame, Monsieur, »), ``body`` 3-6 paragraphs of real sentences, ``closing`` (the
        formula of politeness), ``signature`` (the name). Unknown facts of the person are {{fields}}."""
        where = self._where("letter")
        if self.kind != "letter":
            self.problems.append(f"{where}: d.letter() needs Doc(…, kind=\"letter\")")
        body = [str(x) for x in body or [] if str(x).strip()]
        if not 1 <= len(body) <= MAX["items"]:
            self.problems.append(f"{where}: use 1 to {MAX['items']} body paragraphs")
            return
        for x in body:
            self._check(where, "paragraph", x)
        for x in [*sender, *recipient]:
            self._check(where, "address line", x)
        self._check(where, "subject", subject)
        fr = self.lang == "fr"
        for line in sender or []:
            p = self._p()
            p.paragraph_format.space_after = Pt(0)
            self._runs(p, line, bold=(line == (sender or [""])[0]))
        gap = self._p()
        gap.paragraph_format.space_after = Pt(14)
        for line in recipient or []:
            p = self._p()
            p.paragraph_format.left_indent = Cm(9.0)
            p.paragraph_format.space_after = Pt(0)
            self._runs(p, line, bold=(line == (recipient or [""])[0]))
        pd = self._p()
        pd.paragraph_format.left_indent = Cm(9.0)
        pd.paragraph_format.space_before, pd.paragraph_format.space_after = Pt(16), Pt(22)
        self._runs(pd, place_date or (f"{{{{Ville}}}}, le {self.date}" if fr else self.date))
        sp = self._p()
        sp.paragraph_format.space_after = Pt(16)
        subj = str(subject or "").strip()
        if fr and not subj.lower().startswith("objet"):
            subj = "Objet : " + subj
        self._runs(sp, subj, bold=True, color=self.c["head"])
        if salutation:
            s = self._p()
            s.paragraph_format.space_after = Pt(10)
            self._runs(s, salutation)
        for x in body:
            p = self._p()
            p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
            p.paragraph_format.space_after = Pt(8)
            p.paragraph_format.first_line_indent = Cm(0) if not fr else Cm(0.8)
            self._runs(p, x)
        if closing:
            c = self._p()
            c.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
            c.paragraph_format.first_line_indent = Cm(0.8) if fr else Cm(0)
            c.paragraph_format.space_after = Pt(26)
            self._runs(c, closing)
        if signature:
            g = self._p()
            g.paragraph_format.left_indent = Cm(9.0)
            self._runs(g, signature, bold=True)
        if ps:
            q = self._p()
            q.paragraph_format.space_before = Pt(18)
            self._runs(q, ("P.-S. : " if fr else "P.S. ") + ps, SIZE["small"], self.c["muted"])
        self._block("letter", subject=subj, paragraphs=len(body), words=sum(_words(x) for x in body),
                    text=" ".join([subj, *body]))  # fmt: skip

    # ------------------------------------------------------------ a CV: a band, two columns

    def cv_header(self, name: str, role: str, contacts: list | None = None, summary: str = "") -> None:
        """The CV's band (kind="cv"): ``name``, ``role`` (the job sought), ``contacts`` (email, phone, city, links:
        {{fields}} when not given), ``summary`` 2-3 sentences of profile."""
        where = self._where("cv_header")
        if self.kind != "cv":
            self.problems.append(f"{where}: cv_header needs Doc(…, kind=\"cv\")")
        self._check(where, "summary", summary)
        self._cv["header"] = {"name": str(name), "role": str(role), "contacts": [str(c) for c in contacts or []],
                              "summary": str(summary)}  # fmt: skip
        self._block("cv_header", text=f"{name} {role} {summary}")

    def cv_side(self, title: str, items: list) -> None:
        """A block of the side column: skills, languages, tools, interests (short items: « JavaScript (ES2023) »,
        ("Anglais", "B2"))."""
        where = self._where("cv_side")
        items = list(items or [])
        if not 1 <= len(items) <= MAX["items"]:
            self.problems.append(f"{where}: use 1 to {MAX['items']} items per section")
            return
        for it in items:
            self._check(where, "item", " ".join(map(str, it)) if isinstance(it, (list, tuple)) else it)
        self._cv["side"].append({"title": str(title), "items": items})
        self._block("cv_side", title=str(title), items=[" ".join(map(str, i)) if isinstance(i, (list, tuple)) else
                                                        str(i) for i in items])  # fmt: skip

    def cv_section(self, title: str) -> None:
        """A section of the main column: Expérience, Formation, Projets…"""
        self._check(self._where("cv_section"), "title", title)
        self._cv["main"].append({"section": str(title)})
        self._block("cv_section", title=str(title))

    def cv_entry(self, title: str, org: str = "", dates: str = "", place: str = "", bullets: list | None = None,
                 text: str = "") -> None:  # fmt: skip
        """One line of experience, education or project: ``title`` (the role, the diploma), ``org``, ``dates``
        (« 2024 – 2025 »), ``place``, ``bullets`` 1-4 achievements (a verb, a result), or ``text``."""
        where = self._where("cv_entry")
        bl = [str(b) for b in bullets or []]
        if len(bl) > MAX["items"]:
            self.problems.append(f"{where}: at most {MAX['items']} bullets per entry")
            return
        for b in bl:
            self._check(where, "bullet", b)
        self._check(where, "text", text)
        self._cv["main"].append({"title": str(title), "org": str(org), "dates": str(dates), "place": str(place),
                                 "bullets": bl, "text": str(text)})  # fmt: skip
        self._block("cv_entry", text=" ".join([str(title), str(org), str(dates), *bl, str(text)]))

    def _cv_build(self) -> None:
        h = self._cv["header"]
        if h is None:
            self.problems.append("cv: call d.cv_header(name, role, contacts, summary) first")
            return
        p = self._p()
        self._anchor_rect(p, 0, 0, PAGE_W, 4.4, self.c["dark"])
        self._anchor_rect(p, 0, 4.4, 6.6, PAGE_H - 4.4, self.c["tint"])
        p.paragraph_format.space_before = Pt(6)
        p.paragraph_format.space_after = Pt(0)
        self._runs(p, h["name"], SIZE["cv_name"], "FFFFFF", bold=True)
        r = self._p()
        r.paragraph_format.space_after = Pt(4)
        self._runs(r, h["role"], SIZE["cv_role"], self.c["on-dark"], bold=True)
        if h["contacts"]:
            c = self._p()
            c.paragraph_format.space_after = Pt(0)
            for i, x in enumerate(h["contacts"]):
                self._runs(c, ("   ·   " if i else "") + x, SIZE["small"], self.c["on-dark"])
        gap = self._p()
        gap.paragraph_format.space_after = Pt(18)
        t = self.doc.add_table(rows=1, cols=2)
        t.autofit = False
        _borders(t._tbl.tblPr, "tblBorders", {k: None for k in ("top", "left", "bottom", "right", "insideH",
                                                                 "insideV")})  # fmt: skip
        _cell_margins(t, 0, 0, 0, 200)
        side_w, main_w = 5.0, self.text_w - 5.0
        _widths(t, [side_w, main_w])
        left, right = t.cell(0, 0), t.cell(0, 1)
        first = True
        for blk in self._cv["side"]:
            hp = left.paragraphs[0] if first else left.add_paragraph()
            first = False
            hp.paragraph_format.space_before, hp.paragraph_format.space_after = Pt(0 if hp is left.paragraphs[0]
                                                                                   else 12), Pt(4)  # fmt: skip
            self._runs(hp, blk["title"].upper(), SIZE["small"], self.c["accent"], bold=True)
            for it in blk["items"]:
                ip = left.add_paragraph()
                ip.paragraph_format.space_after = Pt(2)
                if isinstance(it, (list, tuple)) and len(it) >= 2:
                    self._runs(ip, str(it[0]), SIZE["small"] + 0.5, self.c["ink"], bold=True)
                    self._runs(ip, "  " + str(it[1]), SIZE["small"] + 0.5, self.c["muted"])
                else:
                    self._runs(ip, str(it), SIZE["small"] + 0.5, self.c["ink"])
        para = right.paragraphs[0]
        if h["summary"]:
            self._runs(para, h["summary"], SIZE["body"], self.c["ink"])
            para.paragraph_format.space_after = Pt(6)
            para = None
        for item in self._cv["main"]:
            if "section" in item:
                sp = para if para is not None else right.add_paragraph()
                para = None
                sp.paragraph_format.space_before, sp.paragraph_format.space_after = Pt(10), Pt(4)
                sp.paragraph_format.keep_with_next = True
                _borders(sp._p.get_or_add_pPr(), "pBdr", {"bottom": (6, self.c["hair"], 2)})
                self._runs(sp, item["section"].upper(), SIZE["body"], self.c["head"], bold=True)
                continue
            tp = para if para is not None else right.add_paragraph()
            para = None
            tp.paragraph_format.space_before, tp.paragraph_format.space_after = Pt(6), Pt(0)
            tp.paragraph_format.keep_with_next = True
            tp.paragraph_format.tab_stops.add_tab_stop(Cm(main_w - 0.4), WD_TAB_ALIGNMENT.RIGHT)
            self._runs(tp, item["title"], SIZE["body"] + 0.5, self.c["ink"], bold=True)
            if item["dates"]:
                self._runs(tp, "\t" + item["dates"], SIZE["small"], self.c["muted"], bold=True)
            sub = " · ".join(x for x in (item["org"], item["place"]) if x)
            if sub:
                op = right.add_paragraph()
                op.paragraph_format.space_after = Pt(2)
                op.paragraph_format.keep_with_next = bool(item["bullets"] or item["text"])
                self._runs(op, sub, SIZE["small"] + 0.5, self.c["accent"])
            if item["text"]:
                xp = right.add_paragraph()
                xp.paragraph_format.space_after = Pt(2)
                self._runs(xp, item["text"], SIZE["small"] + 0.5)
            for b in item["bullets"]:
                bp = right.add_paragraph(style="List Bullet")
                bp.paragraph_format.space_after = Pt(1)
                self._runs(bp, b, SIZE["small"] + 0.5)

    # ------------------------------------------------------------ a contract

    def parties(self, parties: list) -> None:
        """The contract's parties (kind="contract"): [(role, [lines])], e.g. ("Le Prestataire", ["{{Raison
        sociale}}, SAS au capital de {{montant}} €", "SIRET {{SIRET}}", "représentée par {{Nom}}, {{qualité}}"])."""
        where = self._where("parties")
        if self.kind != "contract":
            self.problems.append(f"{where}: d.parties() needs Doc(…, kind=\"contract\")")
        if len(parties or []) < 2:
            self.problems.append(f"{where}: a contract has at least two parties")
        t = self._p()
        t.alignment = WD_ALIGN_PARAGRAPH.CENTER
        t.paragraph_format.space_before, t.paragraph_format.space_after = Pt(6), Pt(10)
        self._runs(t, self.w["between"], SIZE["small"] + 0.5, self.c["muted"], bold=True)
        for i, (role, lines) in enumerate(parties or []):
            if i:
                a = self._p()
                a.alignment = WD_ALIGN_PARAGRAPH.CENTER
                a.paragraph_format.space_before, a.paragraph_format.space_after = Pt(4), Pt(4)
                self._runs(a, self.w["and"], SIZE["small"], self.c["muted"], bold=True)
            box = self.doc.add_table(rows=1, cols=1)
            box.alignment = WD_TABLE_ALIGNMENT.CENTER
            _cell_margins(box, 100, 100, 200, 160)
            _widths(box, [self.text_w])
            cell = box.cell(0, 0)
            _shade(cell, self.c["tint"])
            _borders(cell._tc.get_or_add_tcPr(), "tcBorders", {"left": (18, self.c["accent"]), "top": None,
                                                               "bottom": None, "right": None})  # fmt: skip
            p = cell.paragraphs[0]
            p.paragraph_format.space_after = Pt(2)
            for j, line in enumerate(lines or []):
                self._check(where, "line", line)
                q = p if j == 0 else cell.add_paragraph()
                q.paragraph_format.space_after = Pt(1)
                self._runs(q, line)
            q = cell.add_paragraph()
            q.paragraph_format.space_after = Pt(0)
            self._runs(q, f"ci-après dénommé « {role} »" if self.lang == "fr" else f"hereinafter « {role} »",
                       SIZE["small"], self.c["muted"], italic=True)  # fmt: skip
        c = self._p()
        c.alignment = WD_ALIGN_PARAGRAPH.CENTER
        c.paragraph_format.space_before, c.paragraph_format.space_after = Pt(14), Pt(6)
        self._runs(c, self.w["agreed"], SIZE["small"] + 0.5, self.c["head"], bold=True)
        self._block("parties", parties=[str(r) for r, _ in parties or []], text=" ".join(
            str(x) for _, lines in parties or [] for x in lines))

    def article(self, title: str, paragraphs: list | str, items: list | None = None) -> None:
        """One numbered article: « Article 3 — Prix et modalités de paiement », its paragraphs (real clauses; the
        amounts and dates the person did not give are {{fields}}), ``items`` an optional list inside it."""
        where = self._where("article")
        self._n["article"] += 1
        n = self._n["article"]
        paras = [paragraphs] if isinstance(paragraphs, str) else [str(x) for x in paragraphs or []]
        if not paras:
            self.problems.append(f"{where}: an article needs its text")
        self._check(where, "title", title)
        p = self._p("Heading 2")
        self._runs(p, f"{self.w['article']} {n} — {title}")
        self._bid += 1
        mark = f"_Toc_bird_{self._bid}"
        _bookmark(p, mark, self._bid)
        self.toc_entries.append({"text": p.text, "level": 2, "bookmark": mark})
        for x in paras:
            self._check(where, "paragraph", x)
            q = self._p()
            q.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
            self._runs(q, x)
        for it in items or []:
            self._check(where, "item", it)
            q = self._p("List Bullet")
            self._runs(q, str(it))
        self._block("article", n=n, title=str(title), text=" ".join(paras + [str(i) for i in items or []]))

    def signatures(self, roles: list, place_date: str = "") -> None:
        """The signature block: one column per party (« Pour le Prestataire », « Pour le Client »), the place and
        the date (« Fait à {{Ville}}, le {{date}} »), the mention to write by hand."""
        where = self._where("signatures")
        roles = [str(r) for r in roles or []]
        if not 2 <= len(roles) <= 4:
            self.problems.append(f"{where}: {len(roles)} signatories, 2 to 4")
            roles = roles[:4] or ["—", "—"]
        p = self._p()
        p.paragraph_format.space_before = Pt(18)
        p.paragraph_format.keep_with_next = True
        self._runs(p, place_date or ("Fait à {{Ville}}, le {{Date}}" if self.lang == "fr"
                                     else "Made in {{City}}, on {{Date}}"))  # fmt: skip
        m = self._p()
        m.paragraph_format.keep_with_next = True
        self._runs(m, self.w["made"], SIZE["small"], self.c["muted"])
        t = self.doc.add_table(rows=2, cols=len(roles))
        t.autofit = False
        _borders(t._tbl.tblPr, "tblBorders", {k: None for k in ("top", "left", "bottom", "right", "insideH",
                                                                 "insideV")})  # fmt: skip
        _widths(t, [self.text_w / len(roles)] * len(roles))
        for j, role in enumerate(roles):
            c = t.cell(0, j)
            q = c.paragraphs[0]
            q.paragraph_format.keep_with_next = True
            self._runs(q, role, bold=True, color=self.c["head"])
            q2 = c.add_paragraph()
            self._runs(q2, self.w["signature"], SIZE["meta"], self.c["muted"], italic=True)
            box = t.cell(1, j)
            _borders(box._tc.get_or_add_tcPr(), "tcBorders", {"bottom": (6, self.c["hair"])})
            box.paragraphs[0].paragraph_format.space_before = Pt(56)
        self._block("signatures", roles=roles)

    # ------------------------------------------------------------ the end

    def _sources_part(self) -> None:
        cited = [n for n in self.cited if n in self.sources]
        # A generated illustration is labelled immediately below the picture. It is not a cited source.
        credits = [i for i in self.credited if i not in self._lead_credits and self.images[i].get("credit")
                   and self.images[i].get("kind") != "generated"]
        if not cited and not credits:
            return
        p = self._p("Heading 2" if self.kind != "report" else "Heading 1")
        self._runs(p, self.w["sources"])
        for n in cited:
            s = self.sources[n]
            q = self._p()
            q.paragraph_format.space_after = Pt(2)
            self._runs(q, f"[{n}] {s['title']}", SIZE["small"])
            if s["url"]:
                r = q.add_run(" — " + s["url"])
                r.font.size = Pt(SIZE["small"])
                r.font.color.rgb = _rgb(self.c["accent"])
        for i in credits:
            m = self.images[i]
            q = self._p()
            q.paragraph_format.space_after = Pt(2)
            self._runs(q, f"{self.w['credit']} — {m.get('alt') or i} : {m['credit']}", SIZE["small"], self.c["muted"])

    def save(self, path: str = "out.docx") -> str:
        """Write the document and its manifest (doc.json); every problem found raises one DocError."""
        if self.kind == "cv":
            self._cv_build()
        if self.kind == "report" and not self._has_cover:
            pass  # a report may open on its title: the model decides; the render check says when a cover helps
        if self.kind in ("report", "memo") and not self._has_cover and self.blocks:
            first = self.doc.element.body[0]
            t = self.doc.add_paragraph(style="Title")
            self._runs(t, self.title)
            first.addprevious(t._p)
            if self.subtitle:
                s = self.doc.add_paragraph(style="Subtitle")
                self._runs(s, self.subtitle)
                t._p.addnext(s._p)
        if self.kind == "contract" and self.blocks:
            first = self.doc.element.body[0]
            t = self.doc.add_paragraph()
            t.alignment = WD_ALIGN_PARAGRAPH.CENTER
            t.paragraph_format.space_after = Pt(4)
            self._runs(t, self.title.upper(), SIZE["contract"], self.c["head"], bold=True)
            first.addprevious(t._p)
            if self.subtitle:
                s = self.doc.add_paragraph()
                s.alignment = WD_ALIGN_PARAGRAPH.CENTER
                s.paragraph_format.space_after = Pt(12)
                self._runs(s, self.subtitle, SIZE["body"] + 1, self.c["muted"])
                t._p.addnext(s._p)
        self._sources_part()
        self._toc_par = getattr(self, "_toc_par", None)
        if self._toc_par is not None:
            if not self.toc_entries:
                self.problems.append("toc: no headings found. Add d.heading() after d.toc() or remove d.toc()")
            self._toc_fill()
        content = [b for b in self.blocks if b["kind"] not in ("cover", "toc", "page_break")]
        if len(self.blocks) == 1 and self.blocks[0]["kind"] == "cover":
            # A standalone cover needs no trailing blank page. The host checks the
            # original request before accepting a cover as the whole deliverable.
            parent = self._cover_break.getparent()
            if parent is not None:
                parent.remove(self._cover_break)
        elif not content:
            self.problems.append("Doc: the document is empty")
        if self.problems:
            raise DocError("\n".join(dict.fromkeys(self.problems)))
        # a stable body: python-docx leaves an empty first paragraph in a fresh document only if nothing was added
        out = os.path.join(self.folder, os.path.basename(path))
        self.doc.save(out)
        manifest = {"title": self.title, "subtitle": self.subtitle, "kind": self.kind, "theme": self.theme,
                    "word_layout": WORD_LAYOUT,
                    "lang": self.lang, "blocks": self.blocks, "fields": sorted(set(self.fields)),
                    "field_uses": len(self.fields),
                    "toc": self.toc_entries if self._toc_par is not None else [],
                    "sources": {str(n): self.sources[n] for n in self.cited if n in self.sources},
                    "images": [{"id": i, "credit": (self.images.get(i) or {}).get("credit", "")}
                               for i in self.credited],
                    "words": sum(int(b.get("words") or _words(b.get("text") or "")) for b in self.blocks)}  # fmt: skip
        with open(os.path.join(self.folder, "doc.json"), "w", encoding="utf-8") as fh:
            json.dump(manifest, fh, ensure_ascii=False)
        return out


def copy_of(obj):  # noqa: D401 - kept for scripts that copy a block list before changing it
    return copy.deepcopy(obj)


EMU = Emu
