"""birdsheet: Bird's native-Excel workbook library (docs/CANVAS.md § 27, docs/measures/documents-native-2026-12-11.md).

The model (Bird 35B) writes a SHORT Python script against this library; the harness ships this one file to the Bird
Runner, runs the script there (never on Bird's own machine), recalculates the workbook with LibreOffice and checks
every formula's result (birds/harness/docrender.py). A workbook a person can work with:

    from birdsheet import Book
    b = Book("Plan de trésorerie 2027", theme="corporate")
    h = b.inputs("Hypothèses", [("solde_depart", "Solde de départ", 15000, "eur"),
                                ("hausse_loyer", "Hausse du loyer", 0.03, "pct")])
    s = b.sheet("Suivi", title="Suivi mensuel", note="Montants TTC, en euros")
    s.table("Flux", ["Mois", "Entrées", "Sorties", "Solde"],
            [["Janvier", 12000, 9000, "=solde_depart+[Entrées]-[Sorties]"],
             ["Février", 11000, 9500, "=[^Solde]+[Entrées]-[Sorties]"]],
            formats={"Entrées": "eur", "Sorties": "eur", "Solde": "eur"}, total={"Entrées": "sum", "Sorties": "sum"},
            highlight={"Solde": "negative"})
    s.chart("line", "Flux", x="Mois", y=["Solde"], title="Le solde reste positif toute l'année")
    b.save()                                   # out.xlsx + book.json (the manifest the harness reads)

Formulas are real Excel formulas, written with column NAMES that the library turns into cell references when it
saves (so a formula never points at the wrong row): ``[Col]`` this row of this table, ``[^Col]`` the row above,
``[Jan]:[Déc]`` a span of this row, ``Table[Col]`` the whole column of a table (any sheet), and the names of
``inputs`` (real Excel defined names, blue input cells on their own sheet). Every table is a real Excel table
(filters, banded rows) with number formats, a total row in formulas, frozen panes, conditional formats; charts are
native and read the table's cells. openpyxl and the standard library only. Every problem is collected and raised at
``save`` as one ``BookError`` written for the model (« Suivi!E7: [Prix] is not a column of Flux (columns: …) »).
"""

from __future__ import annotations

import json
import math
import os
import re
import textwrap

from openpyxl import Workbook
from openpyxl.chart import (
    AreaChart,
    BarChart,
    BubbleChart,
    DoughnutChart,
    LineChart,
    PieChart,
    RadarChart,
    Reference,
    ScatterChart,
    Series,
)
from openpyxl.chart.axis import ChartLines
from openpyxl.chart.label import DataLabelList
from openpyxl.chart.shapes import GraphicalProperties
from openpyxl.drawing.line import LineProperties
from openpyxl.formatting.rule import CellIsRule, ColorScaleRule, DataBarRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter, quote_sheetname
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.table import Table, TableStyleInfo

__all__ = ["Book", "BookError", "THEMES", "FORMATS"]

THEMES = {  # birddeck.THEMES' colours (tests/test_birdsheet.py checks they are equal)
    "corporate": {"ink": "121A2E", "head": "0B1B3F", "accent": "1E5BD8", "muted": "586078", "soft": "E2E9F8",
                  "tint": "F4F6FB", "hair": "D9DEE8", "chart": "1E5BD8,0B1B3F,0F9E7A,C27A2C,7C83F2,586078"},
    "modern": {"ink": "0F172A", "head": "111827", "accent": "0D9488", "muted": "64748B", "soft": "CCFBF1",
               "tint": "F1F5F9", "hair": "E2E8F0", "chart": "0D9488,6366F1,111827,B3611F,A58418,64748B"},
    "warm": {"ink": "2B1D16", "head": "3B1F14", "accent": "C2410C", "muted": "7C6A5E", "soft": "FDE7D7",
             "tint": "F8EEE4", "hair": "EADFD3", "chart": "C2410C,3B1F14,A58418,9A6B4F,4E8F57,7C6A5E"},
    "forest": {"ink": "14231B", "head": "12301F", "accent": "2E7D52", "muted": "5C6B61", "soft": "DDEED6",
               "tint": "F2F7EF", "hair": "DCE5DA", "chart": "2E7D52,12301F,5B7BB8,A58418,B3611F,5C6B61"},
    "night": {"ink": "121A2E", "head": "070A14", "accent": "3D6FE0", "muted": "586078", "soft": "E2E9F8",
              "tint": "F4F6FB", "hair": "D9DEE8", "chart": "3D6FE0,7C5CE0,0F9E7A,C27A2C,5B8DEF,586078"},
    "atlas": {"ink": "152B2D", "head": "073B40", "accent": "006962", "muted": "4B6261", "soft": "CFEDE3",
              "tint": "EDF6F2", "hair": "CBDDD8", "chart": "006962,DE671C,3457A4,883859,66873E,455459"},
    "iris": {"ink": "231F3B", "head": "292055", "accent": "5D42BD", "muted": "625D76", "soft": "E6E1FA",
             "tint": "F3F0FB", "hair": "DCD6ED", "chart": "5D42BD,00766F,BD543D,31497E,AD497F,645D74"},
    "print": {"ink": "21201C", "head": "1B1B1A", "accent": "B6321E", "muted": "645F55", "soft": "F7E3D7",
              "tint": "F7F3E9", "hair": "DDD5C6", "chart": "B6321E,272724,326477,9E7429,50644C,785A8D"},
    "rosewood": {"ink": "311E25", "head": "532237", "accent": "982753", "muted": "705562", "soft": "F6DBE1",
                 "tint": "FBF0EF", "hair": "E8D2D7", "chart": "982753,176D6D,B06D36,4A5798,684A65,756257"},
    "tide": {"ink": "162C45", "head": "112F67", "accent": "154FC0", "muted": "516280", "soft": "D7E8FE",
             "tint": "EDF5FB", "hair": "C8DAEB", "chart": "154FC0,008272,AD483A,6E4BA4,B47B1A,465669"},
    "citron": {"ink": "20251F", "head": "242F24", "accent": "4C6417", "muted": "525E4C", "soft": "E6F3C1",
               "tint": "F2F6E7", "hair": "D4DFBE", "chart": "4C6417,275B98,B74D29,723866,0E7573,8C621C"},
    "sienna": {"ink": "35251D", "head": "592F21", "accent": "A04124", "muted": "67554D", "soft": "DBEDF6",
               "tint": "F8F1EB", "hair": "E5D5CA", "chart": "A04124,1A6895,697732,693D79,167266,99601C"},
    "lagoon": {"ink": "102E34", "head": "073742", "accent": "006C72", "muted": "4C6264", "soft": "CEEFEA",
               "tint": "E9F7F2", "hair": "BDDAD6", "chart": "006C72,B94916,4D4BAC,926421,994977,30794B"},
    "alpine": {"ink": "162925", "head": "14352D", "accent": "146243", "muted": "485C55", "soft": "D8EDE0",
               "tint": "EDF4EF", "hair": "C5D7D1", "chart": "146243,2368A0,B4552C,69559F,907015,9C406A"},
    "dune": {"ink": "362411", "head": "442918", "accent": "925110", "muted": "6F5843", "soft": "F8E5C5",
             "tint": "FAF0DE", "hair": "D9CDB6", "chart": "925110,1B7577,7A4177,A93627,507328,2F5593"},
    "prism": {"ink": "17192E", "head": "211947", "accent": "4332C1", "muted": "555478", "soft": "DDDCFF",
              "tint": "F1F0FC", "hair": "D5D0ED", "chart": "4332C1,A72866,05796A,A2580D,0761A7,7D438E"},
    "signal": {"ink": "161920", "head": "101936", "accent": "C03016", "muted": "535866", "soft": "FFE1D4",
               "tint": "F9F0EB", "hair": "DECCC2", "chart": "C03016,1E4685,0F766F,88387C,936218,5A6924"},
    "linen": {"ink": "282A22", "head": "29392A", "accent": "475F3E", "muted": "545B50", "soft": "E2EAD7",
              "tint": "F0F1E5", "hair": "D4D8C6", "chart": "475F3E,974C32,225D7C,895980,95670E,066F66"},
    "orchid": {"ink": "332133", "head": "401735", "accent": "8E2868", "muted": "6E5266", "soft": "F6DEEE",
               "tint": "F8EFF5", "hair": "E5D2E0", "chart": "8E2868,1A7874,5848A1,A3541B,587223,226590"},
    "copper": {"ink": "172A2C", "head": "0C343B", "accent": "974525", "muted": "4D6264", "soft": "F3DFCF",
               "tint": "F5F0E9", "hair": "D5DCD9", "chart": "974525,146374,5650A1,8C670B,9C4167,33733D"},
}  # fmt: skip
FONT = "Arial"
FORMATS = {  # number formats: the codes are Excel's, shown in the reader's own locale (« 1 234,50 € » in French)
    "eur": '#,##0 "€";[Red]-#,##0 "€"', "eur2": '#,##0.00 "€";[Red]-#,##0.00 "€"', "keur": '#,##0 "k€"',
    "usd": '"$"#,##0;[Red]-"$"#,##0', "pct": "0.0%", "pct0": "0%", "pct1": "0.0%", "pct2": "0.00%",
    "int": "#,##0", "num": "#,##0.00",
    "num1": "#,##0.0", "date": "dd/mm/yyyy", "month": "mmm yyyy", "text": "@", "hours": "#,##0.0 \"h\"",
}  # fmt: skip
NUMERIC_FORMATS = {k for k in FORMATS if k not in ("date", "month", "text")}
HIGHLIGHTS = ("negative", "positive", "databar", "scale", "top")
CHART_KINDS = ("column", "bar", "line", "pie", "doughnut", "stacked", "area", "stacked_area", "percent_area",
               "stacked_bar", "percent_bar", "percent_column", "radar", "radar_filled", "scatter", "bubble", "combo")
_HORIZONTAL = ("bar", "stacked_bar", "percent_bar")
_XY = ("scatter", "bubble")
_RADAR = ("radar", "radar_filled")
# This library is copied alone into the runner. Match the chat reader's sheet capacity
# (workbook.model.MAX_SHEETS) and keep the previous 400 × 20 data-cell budget per table.
MAX = {"cells": 8_000, "cols": 20, "sheets": 40, "inputs": 30}
KPI_COLUMNS = 4
NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{2,40}$")
CELLISH = re.compile(r"^[A-Za-z]{1,3}\d{1,7}$|^[RrCc]\d*$")
TABLE_NAME = re.compile(r"^[^\W\d][\w]{0,40}$")
PLACEHOLDER = re.compile(
    r"(?i)\b(?:[àa]\s+(?:pr[ée]ciser|compl[ée]ter|chiffrer|d[ée]finir|confirmer|remplir)|tbd|todo|lorem ipsum|"
    r"xxx+)\b|\[[^\]]{0,40}\]$|^\s*\?\?\s*$")
TEXT_NUMBER = re.compile(r"^\s*[+\-−]?\d[\d\s  .,]*\s?(?:€|k€|%|\$|£)\s*$")
WORDS = {"fr": {"total": "Total", "inputs_head": ("Hypothèse", "Valeur", "Note"), "page": "Page",
                "inputs_note": "Les cellules bleues sont les hypothèses : modifiez-les, tout le classeur se "
                               "recalcule.", "source": "Source"},
         "en": {"total": "Total", "inputs_head": ("Assumption", "Value", "Note"), "page": "Page",
                "inputs_note": "Blue cells are the assumptions: change them and the whole workbook recalculates.",
                "source": "Source"}}  # fmt: skip
_STRING = r'"(?:[^"]|"")*"'  # Excel escapes a double quote by doubling it
_TOKEN = re.compile(r"(?<![\w\]])([^\W\d][\w]*)\[([^\[\]]+)\]|\[\^([^\[\]]+)\]|\[([^\[\]^][^\[\]]*)\]"
                    rf"|(?P<literal>{_STRING})")


def _formula_like(v: str, cols: list[str], names: dict) -> bool:
    """A cell text that is a formula written without its « = »: a [Column] or an input name, with an operator."""
    refs = [x.strip().lstrip("^") for x in re.findall(r"\[([^\[\]]+)\]", v)]
    known = [r for r in refs if r in cols or r in names]
    return bool(known) and len(known) == len(refs) and bool(re.search(r"[*/+\-]|\w\(", v))


class BookError(Exception):
    """What the workbook's script must change, one line per problem, written for the model that wrote it."""


def _fill(color: str) -> PatternFill:
    return PatternFill("solid", start_color=color, end_color=color)


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _number_width(value, fmt) -> int:
    """Reserve decimal places, currency/unit and padding in addition to the grouped integer."""
    extra = {"eur2": 7, "keur": 5, "num": 5, "hours": 6, "pct": 7, "pct1": 6, "pct2": 7}.get(fmt, 4)
    return len(f"{value:,.0f}") + extra


def _text_width(text: str) -> int:
    return max(map(len, text.splitlines()), default=0) if "\n" in text or "\r" in text else len(text)


def _table_lines(text: str, width: float, header: bool = False) -> int:
    """Keep hard breaks and leave space for the table's filter button. Excel caps row height at 409 pt."""
    chars = max(6, int(width) - (3 if header else 2))
    if len(text) <= chars and "\n" not in text and "\r" not in text:
        return 1
    lines = 0
    for line in text.splitlines():
        lines += 1 if len(line) <= chars else max(1, len(textwrap.wrap(line, chars, max_lines=30)))
        if lines >= 30:
            break
    return max(1, lines)


def _check_chart_data(ws, kind, top, last, x, ys, sizes):
    if kind not in CHART_KINDS:
        raise BookError(f"chart kind « {kind} » unknown: {', '.join(CHART_KINDS)}")
    if not ys or last <= top:
        raise BookError("a chart needs a header row and at least one series of values")
    if kind in ("pie", "doughnut") and len(ys) != 1:
        raise BookError(f"a {kind} chart takes one column of numbers")
    if kind == "combo" and len(ys) < 2:
        raise BookError("combo needs at least two comparable series: column(s), then one line")
    if kind in _RADAR and last - top < 3:
        raise BookError("a radar chart needs at least three categories")
    if kind == "bubble" and len(sizes) != len(ys):
        raise BookError("bubble needs a positive size column for each Y series")
    if kind != "bubble" and sizes:
        raise BookError("size columns only apply to bubble charts")
    percent = kind.startswith("percent_")
    if kind not in _XY + _RADAR + ("combo",) and not percent:
        return
    # Keep formula cells linked. The Runner resolves them when saving and recalculating the workbook.
    columns = [x, *ys, *sizes] if kind in _XY else ys
    for row in range(top + 1, last + 1):
        all_zero = True
        for col in columns:
            cell = ws.cell(row, col)
            if cell.data_type == "f":
                all_zero = False
                continue
            v = cell.value
            if not _num(v) or not math.isfinite(v):
                raise BookError(f"{kind} needs numeric values at {ws.title}!{cell.coordinate}")
            if col in sizes and v <= 0:
                raise BookError(f"bubble size must be positive at {ws.title}!{cell.coordinate}")
            if percent and v < 0:
                raise BookError(f"percentage shares need non-negative values at {ws.title}!{cell.coordinate}")
            all_zero = all_zero and v == 0
        if percent and all_zero:
            raise BookError(f"{kind} cannot show shares of a zero total on row {row}")


def _axis_label(ws, row, col):
    """Keep XY titles in step with header edits. Excel uses a cell reference and a cached label."""
    from openpyxl.chart.data_source import StrData, StrRef, StrVal
    from openpyxl.chart.text import Text
    from openpyxl.chart.title import Title

    ref = str(Reference(ws, min_col=col, min_row=row))
    cache = StrData(ptCount=1, pt=[StrVal(idx=0, v=str(ws.cell(row, col).value))])
    return Title(tx=Text(strRef=StrRef(f=ref, strCache=cache)))


def native_chart(ws, kind, top, last, x, ys, *, title="", sizes=(), colors=None):
    """Build a linked chart. Inputs are 1-based columns, a header row and the last data row (no totals)."""
    _check_chart_data(ws, kind, top, last, x, ys, sizes)
    colors = colors or THEMES["corporate"]["chart"].split(",")
    percent = kind.startswith("percent_")
    circular = kind in ("pie", "doughnut")
    if circular:
        ch = PieChart() if kind == "pie" else DoughnutChart()
        ch.dataLabels = DataLabelList(showPercent=True, showVal=False, showCatName=False, showSerName=False,
                                      showLeaderLines=False)
    elif kind == "line":
        ch = LineChart()
    elif kind in ("area", "stacked_area", "percent_area"):
        ch = AreaChart(grouping="percentStacked" if percent else "stacked" if kind == "stacked_area" else "standard")
    elif kind in _RADAR:
        ch = RadarChart(radarStyle="filled" if kind == "radar_filled" else "marker")
    elif kind == "bubble":
        ch = BubbleChart(bubble3D=False, bubbleScale=75, sizeRepresents="area", showNegBubbles=False)
    elif kind == "scatter":
        ch = ScatterChart(scatterStyle="marker")
    else:
        ch = BarChart(gapWidth=70)
        ch.type = "bar" if kind in _HORIZONTAL else "col"
        if percent or kind in ("stacked", "stacked_bar"):
            ch.grouping, ch.overlap = ("percentStacked" if percent else "stacked"), 100

    def ref(col, header=False):
        return Reference(ws, min_col=col, min_row=top if header else top + 1, max_row=last)

    def labelled(col):
        return bool(top and ws.cell(top, col).data_type == "s" and ws.cell(top, col).value)

    for i, col in enumerate(ys):
        target = ch
        line = kind == "combo" and i == len(ys) - 1
        if line:
            # One scale. A second axis would suggest a comparison that the data cannot justify.
            target = LineChart()
            target.x_axis, target.y_axis = ch.x_axis, ch.y_axis
            ch += target
        if kind in _XY:
            size = ref(sizes[i]) if sizes else None
            series = Series(ref(col, labelled(col)), ref(x), size, title_from_data=labelled(col))
        else:
            series = Series(ref(col, labelled(col)), title_from_data=labelled(col))
        target.series.append(series)
        if circular:
            from openpyxl.chart.series import DataPoint

            for j in range(last - top):
                point = DataPoint(idx=j)
                point.graphicalProperties.solidFill = colors[j % len(colors)]
                series.dPt.append(point)
            continue
        colour = colors[i % len(colors)]
        props = series.graphicalProperties
        if kind == "scatter":
            props.line.noFill = True
        else:
            props.line.solidFill = colour
        if kind in ("line", "scatter") or line:
            series.smooth = False
        if kind in ("line", "radar") or line:
            props.line.width = 28575
        elif kind == "radar_filled" and len(ys) > 1:
            # Preserve the outlines of overlapping polygons after round-tripping through Excel.
            from openpyxl.drawing.colors import ColorChoice, SchemeColor

            props.solidFill = ColorChoice(schemeClr=SchemeColor(val=f"accent{i % 6 + 1}", alpha=30000))
            props.line.width = 28575
        elif kind != "scatter":
            props.solidFill = colour
        if kind in ("scatter", "radar") or line:
            series.marker.symbol = ("circle", "diamond", "square", "triangle")[i % 4]
            series.marker.size = 6
            series.marker.graphicalProperties.solidFill = colour
            series.marker.graphicalProperties.line.solidFill = "FFFFFF"

    if kind not in _XY:
        for part in ch._charts:
            part.set_categories(ref(x))
    if not circular:
        ch.x_axis.tickLblPos = "low"
        ch.x_axis.axPos, ch.y_axis.axPos = ("l", "b") if kind in _HORIZONTAL else ("b", "l")
        ch.x_axis.delete = ch.y_axis.delete = False
        ch.y_axis.majorGridlines = ChartLines(spPr=GraphicalProperties(ln=LineProperties(solidFill="D3DCE6", w=9600)))
        if kind in _XY:
            ch.x_axis.majorGridlines = None
        fmt = ws.cell(top + 1, ys[0]).number_format
        if percent:
            ch.y_axis.numFmt = "0%"
            ch.y_axis.scaling.min, ch.y_axis.scaling.max = 0, 1
        elif fmt and fmt not in ("General", "@"):
            ch.y_axis.numFmt = fmt.split(";")[0]
        if kind in _XY:
            if labelled(x):
                ch.x_axis.title = _axis_label(ws, top, x)
            if len(ys) == 1 and labelled(ys[0]):
                ch.y_axis.title = _axis_label(ws, top, ys[0])
            xfmt = ws.cell(top + 1, x).number_format
            if xfmt and xfmt not in ("General", "@"):
                ch.x_axis.numFmt = xfmt.split(";")[0]
        ch.legend.position = "b"
        if len(ys) == 1:
            ch.legend = None
    ch.title = str(title) if title else None
    ch.width, ch.height = 17.0, 12.0 if kind in _RADAR else 10.5 if kind in _XY else 8.5
    if kind in _HORIZONTAL:
        from openpyxl.chart.text import RichText
        from openpyxl.drawing.text import CharacterProperties, Paragraph, ParagraphProperties
        from openpyxl.drawing.text import Font as ChartFont

        # Horizontal bars need one line per category. Keep common dashboards legible
        # without forcing hundreds of labels into an A4-sized chart.
        count = last - top
        ch.height = max(ch.height, min(16, 3.8 + count * 0.58))
        if count <= 24:
            ch.x_axis.tickLblSkip = 1
            # Calc drops every other label at its default font metrics on a 24-category plot.
            style = CharacterProperties(sz=850 if count > 16 else 1000, latin=ChartFont(typeface=FONT))
            ch.x_axis.txPr = RichText(p=[Paragraph(pPr=ParagraphProperties(defRPr=style))])
    ch.style = 2
    return ch


class _Sheet:
    """One worksheet: a title, a note, then blocks stacked from row 4 (tables, key figures, charts, text)."""

    def __init__(self, book: Book, name: str, title: str, note: str):
        self.book, self.name = book, name
        self.ws = book.wb.create_sheet(name)
        self.title, self.note = title, note
        self.row = 4  # next free row
        self.widths: dict[int, float] = {1: 2.5}
        # Text-only rows can safely use the sheet's final width. A table source must
        # stop at its own last column, before a possible chart on its right.
        self._text_rows = {1: None, **({2: None} if note else {})}
        self.blocks: list[dict] = []
        self._chart_breaks: list[int] = []
        self.freeze: str | None = None
        self.max_col = 2
        ws = self.ws
        ws.sheet_view.showGridLines = False
        c = book.c
        ws["B1"] = title or name
        ws["B1"].font = Font(name=FONT, size=16, bold=True, color=c["head"])
        ws.row_dimensions[1].height = 26
        if note:
            ws["B2"] = note
            ws["B2"].font = Font(name=FONT, size=9.5, italic=True, color=c["muted"])
        book._check(f"{name}!B1", "title", title)
        book._check(f"{name}!B2", "note", note)

    # ------------------------------------------------------------ blocks

    def text(self, text: str, bold: bool = False) -> None:
        """A line of text (an explanation, a reading guide) at the next row."""
        self.book._check(f"{self.name}!B{self.row}", "text", text)
        c = self.ws.cell(self.row, 2, str(text))
        c.font = Font(name=FONT, size=10, bold=bold, color=self.book.c["ink"])
        self._text_rows[self.row] = None
        self.row += 2
        self.blocks.append({"kind": "text", "text": str(text)})

    def kpis(self, items: list) -> None:
        """Key figures in rows of up to four: (label, formula or value, format), e.g. ("Chiffre
        d'affaires 2027", "=SUM(Ventes[CA])", "eur"). Each is a formula of the workbook: it moves with the data."""
        items = list(items or [])
        if not items or any(not isinstance(x, (list, tuple)) or len(x) < 2 for x in items):
            self.book.problems.append(f"{self.name}!B{self.row} (kpis): provide key figures as (label, value, format)")
            return
        # Balance the rows to avoid a lone indicator below a full row.
        rows = (len(items) + KPI_COLUMNS - 1) // KPI_COLUMNS
        width, extra = divmod(len(items), rows)
        start = 0
        for i in range(rows):
            end = start + width + (i < extra)
            self._kpi_row(items[start:end])
            start = end

    def _kpi_row(self, items: list) -> None:
        where = f"{self.name}!B{self.row}"
        c = self.book.c
        accent = Side(style="medium", color=c["accent"])
        thin = Side(style="thin", color=c["hair"])
        label_lines = 1
        for i, it in enumerate(items):
            label, value = str(it[0]), it[1]
            fmt = str(it[2]) if len(it) > 2 else "num"
            col = 2 + i * 3  # a card is two columns, a narrow gap after it
            self._width(col, 16)
            self._width(col + 1, 14)
            if i:
                # Excel column widths apply to the whole sheet. Never collapse
                # a table's amounts into a spacer between two indicators.
                self.widths.setdefault(col - 1, 2.5)
            self.book._check(where, "label", label)
            lc = self.ws.cell(self.row, col, label)
            lc.font = Font(name=FONT, size=10, bold=True, color=c["head"])
            lc.alignment = Alignment(horizontal="left", indent=1, wrap_text=True, vertical="center")
            # Merged labels do not auto-fit in Excel. Reserve space for the
            # longest one on the row, including deliberate line breaks.
            chars = int(self.widths[col] + self.widths[col + 1]) - 5
            lines = sum(max(1, len(textwrap.wrap(line, chars))) for line in label.split("\n"))
            label_lines = max(label_lines, lines)
            vc = self.ws.cell(self.row + 1, col, value)
            self.book._formula(self, vc, value, None, None)
            vc.font = Font(name=FONT, size=18, bold=True, color=c["head"])
            vc.number_format = self.book._fmt(where, fmt)
            vc.alignment = Alignment(horizontal="left", indent=1, vertical="center", shrink_to_fit=True)
            for r in (self.row, self.row + 1):
                for cc in (col, col + 1):
                    cell = self.ws.cell(r, cc)
                    cell.fill = _fill(c["soft"] if r == self.row else c["tint"])
                    cell.border = Border(top=accent) if r == self.row else Border(bottom=thin)
            self.ws.merge_cells(start_row=self.row + 1, start_column=col, end_row=self.row + 1, end_column=col + 1)
            self.ws.merge_cells(start_row=self.row, start_column=col, end_row=self.row, end_column=col + 1)
            self.max_col = max(self.max_col, col + 1)
        self.ws.row_dimensions[self.row].height = min(408, max(24, 14 * label_lines + 8))
        self.ws.row_dimensions[self.row + 1].height = 34
        self.blocks.append({"kind": "kpis", "items": [str(x[0]) for x in items], "row": self.row})
        self.row += 3

    def table(self, name: str, columns: list, rows: list, formats: dict | None = None, total=False,
              highlight: dict | None = None, widths: dict | None = None, source: str = "") -> None:  # fmt: skip
        """A real Excel table named ``name`` (a word: Ventes, Charges_fixes): ``columns`` its headers, ``rows`` lists
        of values or formulas (« =[Quantité]*[Prix] »), ``formats`` {column: eur | eur2 | keur | pct | pct0 | pct1 | pct2 | int | num |
        date | month | text…}, ``total`` True (sums of the numeric columns) or {column: sum | avg | min | max |
        "=formula"}, ``highlight`` {column: negative | positive | databar | scale | top}, ``source`` one line
        under the table. Requested widths by column name never narrow a column used by another table."""
        b, c = self.book, self.book.c
        where = f"{self.name} (table {name})"
        if not TABLE_NAME.match(str(name or "")) or str(name).lower() in b.tables_lc:
            b.problems.append(f"{where}: the table name must be one word, unique in the workbook (e.g. Ventes, "
                              "Charges_fixes)")  # fmt: skip
        cols = [str(x).strip() for x in columns or []]
        if not 1 <= len(cols) <= MAX["cols"]:
            b.problems.append(f"{where}: {len(cols)} columns, 1 to {MAX['cols']}")
            return
        if len(set(x.lower() for x in cols)) != len(cols) or not all(cols):
            b.problems.append(f"{where}: column names must be non-empty and all different")
        rows = [list(r) for r in rows or [] if isinstance(r, (list, tuple))]
        if not rows:
            b.problems.append(f"{where}: a table needs rows")
        if len(rows) * len(cols) > MAX["cells"]:
            b.problems.append(f"{where}: {len(rows)} × {len(cols)} cells, at most {MAX['cells']} data cells "
                              f"per table. Split it into tables of up to {MAX['cells'] // len(cols)} rows.")
            return
        formats = {str(k): str(v) for k, v in (formats or {}).items()}
        for k in formats:
            if k not in cols:
                b.problems.append(f"{where}: formats names « {k} », not a column ({', '.join(cols)})")
        for k in (highlight or {}):
            if k not in cols:
                b.problems.append(f"{where}: highlight names « {k} », not a column ({', '.join(cols)})")
        top, left = self.row, 2
        if source:
            pass
        t = {"name": str(name), "sheet": self.name, "columns": cols, "top": top, "left": left,
             "first": top + 1, "last": top + len(rows), "formats": formats}  # fmt: skip
        b.tables[str(name)] = t
        b.tables_lc.add(str(name).lower())
        ws = self.ws
        thin = Side(style="thin", color=c["hair"])
        head_side = Side(style="medium", color=c["head"])
        requested = {k: v for k, v in widths.items() if _num(v) and v > 0} if isinstance(widths, dict) else {}
        # A right-aligned amount otherwise touches the text of the next column.
        indents = [int(j > 0 and formats.get(cols[j - 1]) in NUMERIC_FORMATS and formats.get(h) not in NUMERIC_FORMATS)
                   for j, h in enumerate(cols)]
        for j, h in enumerate(cols):
            cell = ws.cell(top, left + j, h)
            cell.font = Font(name=FONT, size=10, bold=True, color="FFFFFF")
            cell.fill = _fill(c["head"])
            numeric = formats.get(h) in NUMERIC_FORMATS
            cell.alignment = Alignment(horizontal="right" if numeric else "left", vertical="center",
                                       wrap_text=True, indent=indents[j])
            self._width(left + j, requested.get(h, _text_width(h) + 3 + 3 * indents[j]))
        for i, r in enumerate(rows):
            rr = top + 1 + i
            row_lines = 1
            if len(r) != len(cols):
                b.problems.append(f"{self.name}!{get_column_letter(left)}{rr}: row {i + 1} of {name} has {len(r)} "
                                  f"values for {len(cols)} columns")  # fmt: skip
            for j, h in enumerate(cols):
                v = r[j] if j < len(r) else None
                cell = ws.cell(rr, left + j)
                fmt = formats.get(h)
                if isinstance(v, str) and not v.startswith("=") and _formula_like(v, cols, b.names):
                    v = "=" + v.strip()  # « [CA HT]*taux » written without its « = »: a formula all the same
                if isinstance(v, str) and not v.startswith("=") and fmt in NUMERIC_FORMATS and v.strip() and \
                        TEXT_NUMBER.match(v):  # fmt: skip
                    b.problems.append(f"{self.name}!{cell.coordinate}: « {v} » is text in the {fmt} column « {h} »: "
                                      "write the number (1200, 0.18) — the format shows the unit")  # fmt: skip
                if isinstance(v, str) and not v.startswith("="):
                    b._check(f"{self.name}!{cell.coordinate}", "cell", v)
                b._formula(self, cell, v, t, i)
                cell.font = Font(name=FONT, size=10, color=c["ink"], bold=(j == 0 and len(cols) > 2))
                cell.number_format = b._fmt(where, fmt) if fmt else "General"
                # Size a formula by its result, never by its source. A requested text width can wrap a label
                # but must not squeeze an amount into a row of hashes.
                shown = 1234567.0 if cell.data_type == "f" else v
                if _num(shown):
                    self._width(left + j, _number_width(shown, fmt))
                else:
                    self._width(left + j, requested.get(h, _text_width(str(shown or "")) + 2 + 3 * indents[j]))
                space = self.widths[left + j] - 3 * indents[j]
                lines = _table_lines(v, space) if cell.data_type == "s" and isinstance(v, str) else 1
                row_lines = max(row_lines, lines)
                cell.alignment = Alignment(horizontal="right" if fmt in NUMERIC_FORMATS or _num(v) else "left",
                                           vertical="center", wrap_text=True if lines > 1 else None,
                                           shrink_to_fit=True if _num(shown) else None,
                                           indent=0 if _num(shown) else indents[j])  # fmt: skip
                cell.border = Border(bottom=thin)
                if i % 2 == 1:
                    cell.fill = _fill(c["tint"])
            if row_lines > 1:
                ws.row_dimensions[rr].height = min(408, 14 * row_lines + 6)
        head_lines = max(_table_lines(h, self.widths[left + j] - 3 * indents[j], header=True)
                         for j, h in enumerate(cols))
        base = 30 if any(len(h) > 14 for h in cols) else 22
        ws.row_dimensions[top].height = min(408, max(base, 14 * head_lines + 8))
        last = top + len(rows)
        ref = f"{get_column_letter(left)}{top}:{get_column_letter(left + len(cols) - 1)}{max(last, top + 1)}"
        if rows and cols and str(name) and TABLE_NAME.match(str(name)):
            tab = Table(displayName=str(name), ref=ref)
            tab.tableStyleInfo = TableStyleInfo(name="TableStyleLight1", showRowStripes=False,
                                                showColumnStripes=False)  # fmt: skip
            ws.add_table(tab)
        # the total row, in formulas, under the table (outside it: the table's filter never hides it)
        if total and rows:
            tr = last + 1
            spec = total if isinstance(total, dict) else {h: "sum" for h in cols[1:] if formats.get(h) in
                                                          NUMERIC_FORMATS - {"pct", "pct0", "pct1", "pct2"}}  # fmt: skip
            for k in spec:
                if k not in cols:
                    b.problems.append(f"{where}: total names « {k} », not a column ({', '.join(cols)})")
            for j, h in enumerate(cols):
                cell = ws.cell(tr, left + j)
                cell.fill = _fill(c["soft"])
                cell.font = Font(name=FONT, size=10, bold=True, color=c["head"])
                cell.border = Border(top=head_side)
                if j == 0:
                    cell.value = WORDS[b.lang]["total"]
                    continue
                how = spec.get(h)
                col = get_column_letter(left + j)
                rng = f"{col}{top + 1}:{col}{last}"
                if how in ("sum", "avg", "min", "max"):
                    cell.value = f"={ {'sum': 'SUM', 'avg': 'AVERAGE', 'min': 'MIN', 'max': 'MAX'}[how]}({rng})"
                    b.formulas[f"{self.name}!{cell.coordinate}"] = cell.value
                elif isinstance(how, str) and how.startswith("="):
                    b._formula(self, cell, how, t, len(rows))  # [Col] = the total row's own cell
                elif how:
                    b.problems.append(f"{where}: total « {how} » for « {h} »: sum, avg, min, max or a formula")
                cell.number_format = b._fmt(where, formats.get(h)) if formats.get(h) else "General"
                if cell.data_type == "f":
                    # The bold aggregate can be wider than every input, especially after an edit.
                    self._width(left + j, _number_width(1234567.0, formats.get(h)) + 2)
                cell.alignment = Alignment(horizontal="right", shrink_to_fit=True)
            t["total_row"] = tr
            last = tr
        for h, how in (highlight or {}).items():
            if h not in cols:
                continue
            j = cols.index(h)
            col = get_column_letter(left + j)
            rng = f"{col}{top + 1}:{col}{top + len(rows)}"
            if how == "negative":
                ws.conditional_formatting.add(rng, CellIsRule(operator="lessThan", formula=["0"],
                                                              font=Font(color="B42318", bold=True),
                                                              fill=_fill("FDECEA")))  # fmt: skip
            elif how == "positive":
                ws.conditional_formatting.add(rng, CellIsRule(operator="greaterThan", formula=["0"],
                                                              font=Font(color="0F7A4F", bold=True)))  # fmt: skip
            elif how == "databar":
                ws.conditional_formatting.add(rng, DataBarRule(start_type="min", end_type="max", color=c["accent"]))
            elif how == "scale":
                ws.conditional_formatting.add(rng, ColorScaleRule(start_type="min", start_color="F8696B",
                                                                  mid_type="percentile", mid_value=50,
                                                                  mid_color="FFEB84", end_type="max",
                                                                  end_color="63BE7B"))  # fmt: skip
            elif how == "top":
                from openpyxl.formatting.rule import Rule
                from openpyxl.styles.differential import DifferentialStyle

                rule = Rule(type="top10", rank=3, dxf=DifferentialStyle(font=Font(bold=True, color=self.book.accent_ink)))
                ws.conditional_formatting.add(rng, rule)
            else:
                b.problems.append(f"{where}: highlight « {how} » unknown: {', '.join(HIGHLIGHTS)}")
        if self.freeze is None:
            self.freeze = f"{get_column_letter(left + 1)}{top + 1}"
        self.max_col = max(self.max_col, left + len(cols) - 1)
        self.row = last + 1
        if source:
            sc = ws.cell(self.row, left, f"{WORDS[b.lang]['source']} : {source}")
            sc.font = Font(name=FONT, size=8.5, italic=True, color=c["muted"])
            self._text_rows[self.row] = left + len(cols) - 1
            self.row += 1
        self.row += 2
        t["end"] = last
        self.blocks.append({"kind": "table", "name": str(name), "columns": cols, "rows": len(rows), "ref": ref,
                            "total": bool(total), "formats": formats})  # fmt: skip

    def chart(self, kind: str, table: str, x: str, y: list | str, title: str = "", where: str = "right",
              unit: str = "", *, sizes: dict | str | None = None) -> None:  # fmt: skip
        """Linked chart beside or below the table. Scatter and bubble take numeric X and Y.
        Bubble sizes maps each Y header to a size header, or takes one header for one series."""
        b, c = self.book, self.book.c
        at = f"{self.name} (chart)"
        ys = [y] if isinstance(y, str) else [str(v) for v in y or []]
        t = b.tables.get(str(table))
        if t is None:
            b.problems.append(f"{at}: no table « {table} » (tables: {', '.join(b.tables) or 'none yet'}); define the "
                              "table before its chart")  # fmt: skip
            return
        if isinstance(sizes, str) and len(ys) == 1:
            sizes = {ys[0]: sizes}
        if sizes is not None and (not isinstance(sizes, dict) or set(sizes) != set(ys)):
            b.problems.append(f"{at}: sizes must map each Y series to a size column")
            return
        size_cols = [sizes[v] for v in ys] if sizes else []
        bad = [v for v in [x, *ys, *size_cols] if v not in t["columns"]]
        if bad:
            b.problems.append(f"{at}: « {bad[0]} » is not a column of {table} ({', '.join(t['columns'])})")
            return
        b._check(at, "title", title)
        cols = {name: t["left"] + i for i, name in enumerate(t["columns"])}
        try:
            ch = native_chart(b.wb[t["sheet"]], kind, t["top"], t["last"], cols[x], [cols[v] for v in ys],
                              title=title, sizes=[cols[v] for v in size_cols], colors=c["chart"].split(","))
        except BookError as exc:
            b.problems.append(f"{at}: {exc}")
            return
        if where == "below" or t["sheet"] != self.name:
            anchor_row, anchor_col = self.row, 2
        else:
            # Only the block immediately after the source table owns its right-hand slot.
            # A later chart keeps the same column but must clear all intervening blocks.
            previous = self.blocks[-1]
            beside = previous["kind"] == "table" and previous["name"] == t["name"]
            anchor_row = t["top"] if beside else self.row
            anchor_col = t["left"] + len(t["columns"]) + 1
        if anchor_row == self.row and anchor_row > 4:
            # On long sheets a standalone chart must not straddle a page break. Keep one
            # blank row before its anchor: Calc otherwise echoes the title on the preceding page.
            self._chart_breaks.append(anchor_row - 2)
        chart_rows = math.ceil(ch.height * 72 / 2.54 / (self.ws.sheet_format.defaultRowHeight or 15))
        self.row = max(self.row, anchor_row + chart_rows + 2)
        self.ws.add_chart(ch, f"{get_column_letter(anchor_col)}{anchor_row}")
        self.max_col = max(self.max_col, anchor_col + 8)
        b.charts += 1
        self.blocks.append({"kind": "chart", "chart": kind, "table": str(table), "x": x, "y": ys,
                            "title": str(title), **({"sizes": sizes} if sizes else {})})  # fmt: skip

    def _width(self, col: int, n: float) -> None:
        self.widths[col] = max(10, self.widths.get(col, 0), min(48.0, float(n)))

    def _fit_text_rows(self) -> None:
        """A long note spilling out of column B shrinks the entire printed worksheet.
        Wrap it inside the used columns and reserve its height before pagination."""
        ws = self.ws
        used = max(self.widths)
        if used <= 2:
            self._width(2, 48)
            used = 2
        for row, limit in self._text_rows.items():
            end = limit or used
            cell = ws.cell(row, 2)
            if not isinstance(cell.value, str) or cell.data_type == "f":
                continue
            size = cell.font.sz or 10
            width = sum(self.widths.get(i, 8) for i in range(2, end + 1))
            chars = width * (8.5 if cell.font.bold else 9.5) / size
            lines = _table_lines(cell.value, chars)
            if lines == 1:
                continue
            if end > 2:
                # A caller may also use the underlying worksheet directly.
                if any(ws.cell(row, col).value is not None for col in range(3, end + 1)):
                    continue
                ws.merge_cells(start_row=row, start_column=2, end_row=row, end_column=end)
            cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
            dim = ws.row_dimensions[row]
            dim.height = min(408, max(dim.height or 0, math.ceil(size * 1.45 * lines + 5)))

    def _finish(self) -> None:
        ws = self.ws
        self._fit_text_rows()
        for col, w in self.widths.items():
            ws.column_dimensions[get_column_letter(col)].width = w
        if self.freeze:
            ws.freeze_panes = self.freeze
        ps = ws.page_setup
        blocks = [block["kind"] for block in self.blocks]
        # Charts extend past the last populated cell. Count their space and the actual
        # height of wrapped table rows, even when both share one worksheet.
        default = ws.sheet_format.defaultRowHeight
        last = max(ws.max_row, self.row - 3) if "chart" in blocks else ws.max_row
        height = last * default + sum((d.height or default) - default for d in ws.row_dimensions.values())
        height_cm = height * 2.54 / 72
        width_cm = sum(self.widths.values()) * 0.2 + (9 if self.max_col > 8 else 0)
        if ps.orientation is None:
            ps.orientation = "landscape" if width_cm > 1.15 * height_cm or width_cm > 30 else "portrait"
        if ps.paperSize is None:
            ps.paperSize = ws.PAPERSIZE_A4
        if ws.sheet_properties.pageSetUpPr.fitToPage is None:
            ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.print_options.horizontalCentered = True
        ws.page_margins.left = ws.page_margins.right = 0.5
        ws.page_margins.top, ws.page_margins.bottom = 0.6, 0.6
        # A few dozen wrapped rows can be several pages tall. Let Excel paginate vertically before
        # fitting the height of a table to one A4 page would reduce 10 pt body text below 8 pt.
        page_cm = 21 if ps.orientation == "landscape" else 29.7
        printable = 72 * (page_cm / 2.54 - ws.page_margins.top - ws.page_margins.bottom)
        if ps.fitToWidth is None:
            ps.fitToWidth = 1
        if ps.fitToHeight is None:
            ps.fitToHeight = 1 if height * 0.8 <= printable else 0
            if not ps.fitToHeight and not ws.row_breaks.brk:
                from openpyxl.worksheet.pagebreak import Break

                for row in self._chart_breaks:
                    ws.row_breaks.append(Break(id=row))
        # Excel repeats print titles across the whole sheet. Repeat only a single table's own headings,
        # not its introductory KPIs, and never put one table's labels above another table.
        if ps.fitToHeight == 0 and not ws.print_title_rows:
            if blocks == ["inputs"]:
                ws.print_title_rows = "4:4"
            elif blocks in (["table"], ["kpis", "table"], ["text", "table"]):
                top = self.book.tables[self.blocks[-1]["name"]]["top"]
                ws.print_title_rows = f"{top}:{top}"
        # A default 0.5-inch footer leaves only 7.2 pt for an 8 pt line in Calc.
        ws.page_margins.footer = min(ws.page_margins.footer, 0.3)
        ws.oddFooter.left.text = self.book.title.replace("&", "&&")[:80] + " — &A"
        ws.oddFooter.right.text = f"{WORDS[self.book.lang]['page']} &P / &N"
        ws.oddFooter.left.size = ws.oddFooter.right.size = 8


def _ink(color: str) -> str:
    """Keep 4.5:1 on white for a custom accent. Scale all channels together."""
    channels = [int(color[i:i + 2], 16) for i in (0, 2, 4)]
    while True:
        r, g, b = [v / 3294.6 if v <= 10 else ((v / 255 + .055) / 1.055) ** 2.4 for v in channels]
        if 1.05 / (.2126 * r + .7152 * g + .0722 * b + .05) >= 4.5:
            return "".join(f"{v:02X}" for v in channels)
        channels = [int(v * .94) for v in channels]


class Book:
    """One Excel workbook. ``theme``: corporate | modern | warm | forest | night; ``lang``: fr | en."""

    def __init__(self, title: str, subtitle: str = "", theme: str = "corporate", lang: str = "fr",
                 folder: str = ".", *, accent: str | None = None):  # fmt: skip
        self.title, self.subtitle = str(title or "").strip(), str(subtitle or "").strip()
        self.lang = "en" if lang == "en" else "fr"
        self.folder = folder
        self.problems: list[str] = []
        self.warnings: list[str] = []  # not refused, said to the model by the harness's checks (docrender)
        if theme not in THEMES:
            self.problems.append(f"Book: unknown theme {theme!r}; use one of {', '.join(THEMES)}")
            theme = "corporate"
        self.theme, self.c = theme, dict(THEMES[theme])
        self.accent_ink = self.c["accent"]
        if accent:
            color = str(accent).removeprefix("#").upper()
            if not re.fullmatch(r"[0-9A-F]{6}", color):
                self.problems.append(f"Book: accent {accent!r} is not a colour RRGGBB")
            else:
                # Keep the actual brand accent on the KPI rule. For text and
                # charts use a darker shade if it would disappear on paper.
                self.c["accent"] = color
                self.accent_ink = _ink(color)
                palette = self.c["chart"].split(",")
                palette = list(dict.fromkeys([self.accent_ink, *palette[1:], palette[0]]))
                self.c["chart"] = ",".join(palette[:6])
        self.wb = Workbook()
        self.wb.remove(self.wb.active)
        self.sheets: list[_Sheet] = []
        self.tables: dict[str, dict] = {}
        self.tables_lc: set[str] = set()
        self.names: dict[str, dict] = {}
        self.formulas: dict[str, str] = {}  # sheet!A1 -> the formula as written by the script (for the checks)
        self._pending: list[tuple] = []
        self._addressed: dict[str, list] = {}  # table -> (cell, formula) of row formulas naming a cell address
        self.charts = 0
        self.inputs_sheet: str | None = None
        if not self.title:
            self.problems.append("Book: the workbook has no title (Book(title, …))")
        props = self.wb.properties
        props.title, props.subject, props.creator = self.title[:250], self.subtitle[:250], "Bird"

    # ------------------------------------------------------------ checks

    def _check(self, where: str, what: str, text) -> None:
        t = str(text or "")
        if PLACEHOLDER.search(t):
            self.problems.append(f"{where}: {what} « {t[:50]} » is a placeholder: write the real value, or make it an "
                                 "input (b.inputs) the person changes")  # fmt: skip

    def _fmt(self, where: str, fmt) -> str:
        if fmt in (None, ""):
            return "General"
        if fmt in FORMATS:
            return FORMATS[fmt]
        self.problems.append(f"{where}: format « {fmt} » unknown: {', '.join(FORMATS)}")
        return "General"

    def _formula(self, sheet: _Sheet, cell, value, table: dict | None, i: int | None) -> None:
        """A value, or a formula kept to be resolved at save (tables defined later may be named in it)."""
        if isinstance(value, str) and value.startswith("="):
            self._pending.append((sheet, cell, value, table, i))
            self.formulas[f"{sheet.name}!{cell.coordinate}"] = value
            cell.value = value
        elif isinstance(value, bool):
            cell.value = "oui" if value and self.lang == "fr" else ("yes" if value else ("non" if self.lang == "fr"
                                                                                        else "no"))  # fmt: skip
        else:
            cell.value = value

    def _resolve(self, sheet: _Sheet, cell, formula: str, table: dict | None, i: int | None) -> str:
        where = f"{sheet.name}!{cell.coordinate}"

        def col_of(t, name):
            if name not in t["columns"]:
                raise ValueError(f"[{name}] is not a column of {t['name']} (columns: {', '.join(t['columns'])})")
            return get_column_letter(t["left"] + t["columns"].index(name))

        def sub(m):
            if m["literal"] is not None:  # e.g. IF([Qté]=0,"[à revoir]","") keeps its text verbatim
                return m["literal"]
            tname, tcol, prev, this = m.group(1), m.group(2), m.group(3), m.group(4)
            if this is not None:  # [@Quantité], [@"Prix unitaire"]: Excel's own « this row », read as [Quantité]
                this = this.strip().lstrip("@").strip().strip('"').strip() or this
            if this is not None and this.strip() in self.names and not (table and this.strip() in table["columns"]):
                return this.strip()  # [taux_tva]: an input written like a column, read as the input
            if tname is not None:
                t = self.tables.get(tname)
                if t is None:
                    raise ValueError(f"{tname}[…]: no table {tname} (tables: {', '.join(self.tables) or 'none'})")
                if tcol.strip().startswith("@"):  # Ventes[@CA HT]: the same row of another table
                    col = col_of(t, tcol.strip()[1:].strip())
                    if i is None or table is None or i > t["last"] - t["first"]:
                        raise ValueError(f"{tname}[@…] needs a row: use it in a table's row with no more rows than "
                                         f"{tname} ({t['last'] - t['first'] + 1})")  # fmt: skip
                    ref = f"{col}{t['first'] + i}"
                    return ref if t["sheet"] == sheet.name else f"{quote_sheetname(t['sheet'])}!{ref}"
                col = col_of(t, tcol.strip())
                rng = f"${col}${t['first']}:${col}${t['last']}"
                return rng if t["sheet"] == sheet.name else f"{quote_sheetname(t['sheet'])}!{rng}"
            if table is None:
                raise ValueError(f"[{(prev or this).strip()}] outside a table: name the table, Table[Column]")
            if prev is not None:
                if i == 0 or i is None or i >= table["last"] - table["first"] + 1:
                    raise ValueError(f"[^{prev}] on the first row of {table['name']}: there is no row above; give "
                                     "the first row its own formula (an input, a value)")  # fmt: skip
                return f"{col_of(table, prev.strip())}{table['first'] + i - 1}"
            row = table["first"] + i if i < table["last"] - table["first"] + 1 else table.get("total_row") or cell.row
            return f"{col_of(table, this.strip())}{row}"

        if table is not None and i is not None and re.search(r"(?<![\w$'!:\[])\$?[A-Z]{1,3}\$?\d{1,7}(?![\w(])",
                                                              re.sub(r'"[^"]*"|[^\W\d]?\w*\[[^\[\]]*\]', "", formula)):  # fmt: skip
            self._addressed.setdefault(table["name"], []).append((where, formula))
        try:
            out = _TOKEN.sub(sub, formula)
        except ValueError as e:
            self.problems.append(f"{where}: {e}")
            return formula
        bare = re.sub(_STRING + r"|'(?:[^']|'')*'!", "", out)  # ignore quoted text and names ('Ventes d''été'!E5)
        # any word, accents included (live 12/12/2026: « =Réalisé-Prévu » passed this check and LibreOffice gave #NAME?
        # in 26 cells, three rounds without a workbook)
        for word in re.findall(r"(?<![\w.$:'!])([^\W\d]\w{2,})(?![\w(!'])", bare):
            if CELLISH.match(word) or word.upper() in ("TRUE", "FALSE", "VRAI", "FAUX"):
                continue
            if word not in self.names:
                fix = f"write [{word}] for this row's {word}" if table and word in table["columns"] else \
                    "use an input of b.inputs, [Column] or Table[Column]"  # fmt: skip
                self.problems.append(f"{where}: « {word} » in {formula!r} is neither an input name ({', '.join(self.names) or 'none'}) "
                                     f"nor a function: {fix}")  # fmt: skip
        if bare.count("(") != bare.count(")"):
            self.problems.append(f"{where}: unbalanced parentheses in {formula!r}")
        return out

    # ------------------------------------------------------------ sheets

    def sheet(self, name: str, title: str = "", note: str = "", first: bool = False) -> _Sheet:
        """A new worksheet (name ≤ 31 characters, no / \\ ? * [ ] :), its ``title`` and ``note`` (units, period,
        how to read it) on top; ``first``: put it before the others (a summary)."""
        name = str(name or "").strip()
        if not name or len(name) > 31 or re.search(r"[\\/?*\[\]:]", name) or name in [s.name for s in self.sheets]:
            self.problems.append(f"sheet « {name} »: a unique name of 1-31 characters without / \\ ? * [ ] :")
            name = f"Feuille{len(self.sheets) + 1}"
        if len(self.sheets) >= MAX["sheets"]:
            self.problems.append(f"sheet « {name} »: at most {MAX['sheets']} sheets")
        s = _Sheet(self, name, str(title or name), str(note or ""))
        if first:
            self.wb.move_sheet(s.ws, offset=-len(self.wb.sheetnames) + 1)
            self.sheets.insert(0, s)
        else:
            self.sheets.append(s)
        return s

    def inputs(self, name: str, items: list, note: str = "") -> _Sheet:
        """The assumptions sheet: [(name, label, value, format[, note])], each a blue input cell with an Excel
        defined name (``name``: letters, digits, _; e.g. prix_moyen) that every formula can use (« =prix_moyen*[Ventes] »)."""
        s = self.sheet(name, title=name, note=note or WORDS[self.lang]["inputs_note"])
        self.inputs_sheet = s.name
        c = self.c
        head = WORDS[self.lang]["inputs_head"]
        top = s.row
        for j, h in enumerate(head):
            cell = s.ws.cell(top, 2 + j, h)
            cell.font = Font(name=FONT, size=10, bold=True, color="FFFFFF")
            cell.fill = _fill(c["head"])
            cell.alignment = Alignment(horizontal="right" if j == 1 else "left", vertical="center", indent=1 if j == 2
                                       else 0)  # fmt: skip
        s.ws.row_dimensions[top].height = 22
        items = [tuple(x) for x in items or [] if isinstance(x, (list, tuple)) and len(x) >= 3]
        if not 1 <= len(items) <= MAX["inputs"]:
            self.problems.append(f"{name}: {len(items)} inputs, 1 to {MAX['inputs']}")
        thin = Side(style="thin", color=c["hair"])
        s._width(3, 16)
        for i, it in enumerate(items[: MAX["inputs"]]):
            key, label, value = str(it[0]), str(it[1]), it[2]
            fmt = str(it[3]) if len(it) > 3 else "num"
            note_ = str(it[4]) if len(it) > 4 else ""
            r = top + 1 + i
            if not NAME.match(key) or CELLISH.match(key) or key in self.names:
                self.problems.append(f"{name}: input name « {key} »: letters, digits and _ (3-40), not like a cell "
                                     "(A1, TVA1), unique — e.g. prix_moyen, taux_tva")  # fmt: skip
            if isinstance(value, str) and not value.startswith("=") and TEXT_NUMBER.match(value):
                self.problems.append(f"{name}: input « {key} » = « {value} » is text: write the number, the format "
                                     "shows the unit")  # fmt: skip
            lc = s.ws.cell(r, 2, label)
            lc.data_type = "s"
            lc.font = Font(name=FONT, size=10, color=c["ink"])
            lc.alignment = Alignment(vertical="center", wrap_text=True)
            vc = s.ws.cell(r, 3)
            self._formula(s, vc, value, None, None)
            vc.font = Font(name=FONT, size=10, bold=True, color="1F4ED8")
            vc.fill = _fill("FFF8DC")
            vc.number_format = self._fmt(f"{name}!C{r}", fmt)
            # A fixed 16-character input column prints large currency amounts as ### in Calc.
            # Size the bold figures before printing, with a fallback for recalculation or later edits.
            value_lines = 1
            if _num(value) or vc.data_type == "f":
                s._width(3, _number_width(value if _num(value) else 1234567.0, fmt) + 2)
                vc.alignment = Alignment(horizontal="right", vertical="center", shrink_to_fit=True)
            else:
                text = str(vc.value or "")
                s._width(3, _text_width(text) + 4)
                value_lines = _table_lines(text, s.widths[3] - 2)
                vc.alignment = Alignment(horizontal="right", vertical="center", wrap_text=True)
            # The native number format already carries the unit. A note is always literal text.
            nc = s.ws.cell(r, 4, note_)
            nc.data_type = "s"
            nc.font = Font(name=FONT, size=9, color=c["muted"])
            nc.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True, indent=1)
            for j in range(3):
                s.ws.cell(r, 2 + j).border = Border(bottom=thin)
            ref = f"{quote_sheetname(s.name)}!$C${r}"
            self.names[key] = {"label": label, "cell": ref, "format": fmt}
            self.wb.defined_names[key] = DefinedName(key, attr_text=ref)
            s._width(2, _text_width(label) + 3)
            s._width(4, _text_width(note_) + 5)
            lines = max(value_lines, _table_lines(label, s.widths[2]), _table_lines(note_, s.widths[4] - 3))
            s.ws.row_dimensions[r].height = min(408, 14 * lines + 6)
        s._width(4, len(head[2]) + 4)
        s.row = top + len(items) + 3
        s.blocks.append({"kind": "inputs", "names": list(self.names)})
        return s

    # ------------------------------------------------------------ the end

    def save(self, path: str = "out.xlsx") -> str:
        """Resolve every formula, write the workbook and its manifest (book.json); problems raise one BookError."""
        if not self.sheets:
            self.problems.append("Book: the workbook has no sheet (b.sheet(…) or b.inputs(…))")
        for sheet, cell, formula, table, i in self._pending:
            cell.value = self._resolve(sheet, cell, formula, table, i)
        for name, cells in self._addressed.items():  # one line a table (live 12/12/2026: =SUM(B2:E2) summed row 2)
            self.problems.append(f"{cells[0][0]}: {len(cells)} formula(s) of table {name} name a cell address "
                                 f"({cells[0][1]!r}) — in a table write [Col] for this row, [^Col] for the row "
                                 "above, [A]:[B] for a span, Table[@Col] for the same row of another table, an "
                                 "input's name; never B2 (its rows are not where you think)")  # fmt: skip
        used = " ".join(f for f in self.formulas.values())
        for key in self.names:
            if not re.search(rf"(?<![\w]){re.escape(key)}(?![\w])", used):
                self.warnings.append(f"input « {key} » is never used by a formula: use it in a formula, or remove it")
        for s in self.sheets:
            s._finish()
        if self.problems:
            raise BookError("\n".join(dict.fromkeys(self.problems)))
        self.wb.active = 0
        out = os.path.join(self.folder, os.path.basename(path))
        self.wb.save(out)
        manifest = {"title": self.title, "subtitle": self.subtitle, "theme": self.theme, "lang": self.lang,
                    "sheets": [{"name": s.name, "title": s.title, "blocks": s.blocks} for s in self.sheets],
                    "tables": {k: {x: v[x] for x in ("sheet", "columns", "first", "last")} for k, v in
                               self.tables.items()},
                    "names": self.names, "formulas": self.formulas, "charts": self.charts,
                    "warnings": self.warnings}  # fmt: skip
        with open(os.path.join(self.folder, "book.json"), "w", encoding="utf-8") as fh:
            json.dump(manifest, fh, ensure_ascii=False)
        return out
