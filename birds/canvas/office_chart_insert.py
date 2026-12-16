"""Insert an editable chart from a table in the actual file. No model-supplied values.

Use explicit row/column coordinates for projections. Never infer missing data,
count a total as one of its own components or run a cell as an Excel formula.
"""
from __future__ import annotations

import io
import re
import zipfile
from dataclasses import dataclass

KINDS = ("column", "bar", "line", "stacked", "pie", "doughnut")
_KEYS = {"op", "id", "table", "kind", "title", "columns", "first_row", "last_row"}
# A cell is one number with at most one unit, before or after it: « 40 k€ », « €40k », « 4,2 M€ », « 12 kg », « 94 % ».
_SCALE = r"(?:k|K|M|Md|Mds|Mrd|bn|m)"
_SIGN = r"[%€$£¥‰]"
_WORD_UNIT = r"(?:kg|g|t|km|m|cm|mm|m²|m2|m³|m3|l|L|h|j|d|min|s|ans?|pts?|pt|kWh|MWh|GWh|TWh|kW|MW|GW|W|°C|ha|ETP|FTE|EUR|USD|GBP|CHF)"
_NUMBER = re.compile(
    rf"(?P<prefix>{_SIGN})?\s*"
    r"(?P<value>[-+−]?(?:\d{1,3}(?:[ \u00a0\u202f]\d{3})+|\d+)(?:[.,]\d+)?)\s*"
    rf"(?P<unit>(?:{_SCALE}\s?)?{_SIGN}|{_SCALE}|{_WORD_UNIT})?"
)
_BAD_LABEL = re.compile(r"^[=+@-]|://|^mailto:|[\x00-\x1f]|\{\{", re.I)
EXAMPLE = '{"op": "insert_chart", "id": "t1", "table": "t1", "kind": "column", "title": "…", "columns": [1, 2]}'
# what models write for the chart's kind (live 16/12/2026: format: "column", type: "bar chart", chart: "histogram")
_KIND_KEYS = ("kind", "chart", "chart_type", "type", "format")
_KIND_WORDS = (
    ("doughnut", "doughnut"), ("donut", "doughnut"), ("anneau", "doughnut"), ("pie", "pie"), ("camembert", "pie"),
    ("secteur", "pie"), ("stack", "stacked"), ("empil", "stacked"), ("line", "line"), ("courbe", "line"),
    ("ligne", "line"), ("hbar", "bar"), ("barh", "bar"), ("horizontal", "bar"), ("column", "column"),
    ("colonne", "column"), ("histogram", "column"), ("vertical", "column"), ("barre", "column"), ("bar", "bar"),
)


def _kind(op):
    given = None
    for key in _KIND_KEYS:
        value = op.get(key)
        if isinstance(value, str) and value.strip():
            word = value.strip().lower()
            if word in KINDS:
                return word
            for part, kind in _KIND_WORDS:
                if part in word:
                    return kind
            given = given or value
    return given or "column"  # a word that names no chart is refused by issue(), never replaced


def normalize(op):
    """Repair what the model really sends before anything is refused: the kind under another key, a table id given
    as the anchor only, a header row counted in first_row, keys of other operations. Values are never touched:
    they are read from the table itself."""
    if not isinstance(op, dict) or op.get("op", "insert_chart") != "insert_chart":
        return op
    if "op" not in op and not (isinstance(op.get("table"), str) and any(k in op for k in _KIND_KEYS)):
        return op
    out = {"op": "insert_chart", "kind": _kind(op)}
    # Anything that would carry figures or text of its own stays, and is refused: a chart only reads the table.
    out.update({k: v for k, v in op.items() if k not in _KEYS and k not in _KIND_KEYS
                and not (k in ("values", "categories", "align", "theme", "style", "layout", "position")
                         and isinstance(v, str | int))})
    table, anchor = op.get("table"), op.get("id")
    if not (isinstance(table, str) and table.strip()) and isinstance(anchor, str) and re.fullmatch(
            r"(?:t[1-9]\d{0,5}|s[1-9]\d{0,5}\.[1-9]\d{0,8})", anchor.strip()):
        table = anchor  # the table given as the anchor only
    if table is not None:
        out["table"] = table.strip() if isinstance(table, str) else table
    if not isinstance(anchor, str) or not anchor.strip():
        anchor = out.get("table")
    if isinstance(anchor, str):
        # a chart slide follows a slide: « s2.3 » (the table itself) means after slide 2
        slide = re.fullmatch(r"(s[1-9]\d{0,5})\.[1-9]\d{0,8}", anchor.strip())
        out["id"] = slide[1] if slide else anchor.strip()
    if isinstance(op.get("title"), str) and op["title"].strip():
        out["title"] = op["title"].strip()[:96]
    cols = op.get("columns")
    if isinstance(cols, list) and cols:
        out["columns"] = cols
    for key in ("first_row", "last_row"):
        if type(op.get(key)) is int:
            out[key] = max(2, op[key])
    return out


def issue(op):
    if set(op) - _KEYS:
        return "use table, never invented values or a spreadsheet range"
    if op.get("kind") not in KINDS:
        return "choose " + " | ".join(KINDS)
    if "table" in op and (not isinstance(op["table"], str) or not re.fullmatch(r"(?:t[1-9]\d{0,5}|s[1-9]\d{0,5}\.[1-9]\d{0,8})", op["table"])):
        return "table needs the exact table id from read_file (t1 or s2.3). Example: " + EXAMPLE
    title = op.get("title")
    if title is not None and (not isinstance(title, str) or not 1 <= len(title.strip()) <= 96
                              or any(not ch.isprintable() and ch not in "\u00a0\u202f" for ch in title)):
        return "supply a short chart title"
    cols = op.get("columns")
    if "columns" in op and not (isinstance(cols, list) and 2 <= len(cols) <= 5 and
                                all(type(i) is int and 1 <= i <= 60 for i in cols) and len(set(cols)) == len(cols)):
        return "columns are distinct 1-based positions: category first, then 1 to 4 series. Example: " + EXAMPLE
    if any(type(op[k]) is not int or not 2 <= op[k] <= 9999 for k in ("first_row", "last_row") if k in op):
        return "first_row and last_row are 1-based data rows, after the header"
    return ""


@dataclass(frozen=True)
class Plot:
    kind: str
    title: str
    categories: list[str]
    series: dict[str, list[float]]
    unit: str


def _number(text):
    m = _NUMBER.fullmatch(text.strip())
    if not m or (m["prefix"] and m["unit"] and re.search(_SIGN, m["unit"])):
        raise ValueError("use complete, numeric cells with a consistent unit")
    value = "".join(m["value"].split()).replace("−", "-").replace(",", ".")
    if re.fullmatch(r"[-+]?[1-9]\d{0,2}\.\d{3}", value):
        raise ValueError("ambiguous thousands separator; use unambiguous source numbers")
    if len(re.sub(r"\D", "", value)) > 15:
        raise ValueError("more than 15 digits would lose precision in Excel")
    # « €40k » and « 40 k€ » are the same unit. The figure itself is never rescaled.
    unit = "".join((m["unit"] or "").split()) + (m["prefix"] or "")
    return float(value), unit


def read(table, op):
    """Read the actual source after earlier operations. A sparse or merged range is ambiguous."""
    if table is None:
        raise ValueError("table not found; read_file lists the available tables")
    nr, nc = len(table.rows), len(table.columns)
    start, stop = op.get("first_row", 2), min(op.get("last_row", nr), nr)
    if start > stop:
        start, stop = 2, nr  # a range outside the table (rows counted in the document): the whole table
    if not 2 <= start <= stop <= nr or stop - start >= 12:
        raise ValueError("select 1 to 12 data rows with first_row and last_row (row 1 contains headers)")
    cols = op.get("columns")
    if not cols:
        if not 2 <= nc <= 5:
            raise ValueError("choose columns: one category and up to four series")
        cols = list(range(1, nc + 1))
    if max(cols) > nc or nc > 128 or nr > 10000:
        raise ValueError("column out of range or table too large")
    cells, seen = [], set()
    for r in (1, *range(start, stop + 1)):
        row = table.rows[r - 1]
        if len(row.cells) != nc:
            raise ValueError("irregular table; choose complete, unmerged rows")
        selected = []
        for j in cols:
            cell = row.cells[j - 1]
            if hasattr(cell, "tables"):
                unsafe = cell.tables or cell._tc.xpath(".//w:gridSpan|.//w:vMerge|.//w:fldChar|.//w:fldSimple")
            else:
                unsafe = cell.is_spanned or cell.is_merge_origin or cell._tc.xpath(".//a:fld")
            if cell._tc in seen or unsafe:
                raise ValueError("merged, nested or computed cells cannot be plotted safely")
            seen.add(cell._tc)
            selected.append(cell.text.strip())
        cells.append(selected)
    names = cells[0][1:]
    categories = [r[0] for r in cells[1:]]
    if any(not label or len(label) > 60 or _BAD_LABEL.search(label) for label in names + categories):
        raise ValueError("chart labels and series must be short, literal, non-empty text")
    if any(len({s.casefold() for s in seq}) != len(seq) for seq in (names, categories)):
        raise ValueError("choose distinct category and series labels")
    if len(categories) > 1 and any(re.fullmatch(r"(?:grand )?tot(?:al|aux)|total général|sous[- ]total|subtotal",
                                                c, re.I) for c in categories):
        raise ValueError("exclude the totals row with first_row and last_row")
    series, units = {}, set()
    for j, name in enumerate(names, 1):
        values = []
        for row in cells[1:]:
            value, unit = _number(row[j])
            values.append(value)
            units.add(unit)
        series[name] = values
    if len(units) != 1:
        raise ValueError("the selected numbers have mixed units")
    if op["kind"] in ("pie", "doughnut"):
        if len(series) != 1 or len(categories) > 8:
            raise ValueError("a pie or doughnut needs one series and up to eight categories")
        amounts = next(iter(series.values()))
        if min(amounts) < 0 or max(amounts) == 0:
            raise ValueError("parts must be non-negative with a positive sum")
    title = (op.get("title") or "").strip()
    if not title:
        # No title given: the table's own headers, nothing invented (« Commandes — Région »).
        head = table.rows[0].cells[cols[0] - 1].text.strip()
        title = (" / ".join(names) + (" — " + head if head and not _BAD_LABEL.search(head) else ""))[:96]
    return Plot(op["kind"], title, categories, series, units.pop())


def _chart_data(plot):
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE

    kinds = {"column": "COLUMN_CLUSTERED", "line": "LINE_MARKERS", "bar": "BAR_CLUSTERED",
             "stacked": "COLUMN_STACKED", "pie": "PIE", "doughnut": "DOUGHNUT"}
    data = CategoryChartData()
    data.categories = plot.categories
    for name, values in plot.series.items():
        data.add_series(name, values, '0.##" ' + plot.unit.replace('"', "") + '"' if plot.unit else "General")
    return XL_CHART_TYPE[kinds[plot.kind]], data


def powerpoint(prs, after, plot):
    """Add a dedicated chart slide on the anchor's master. No pre-existing shape is moved."""
    from pptx.dml.color import RGBColor
    from pptx.enum.chart import XL_LEGEND_POSITION
    from pptx.enum.shapes import PP_PLACEHOLDER
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
    from pptx.util import Inches, Pt

    from .birddeck import _whole_words

    width, height = prs.slide_width, prs.slide_height
    title = plot.title
    if plot.unit and plot.unit not in title:
        title += " (" + plot.unit + ")"
    size = _whole_words([title], width / 914400 - 1.1, 1.12, (34, 30, 28, 26, 22), bold=True)
    if width < Inches(7) or height < Inches(4.5) or not size:
        raise ValueError("the chart title or the slide size does not allow a legible chart")
    # Any imported master may have a custom layout or no named 'Blank' layout.
    # Do not use the index of a template that might not exist.
    layouts = after.slide_layout.slide_master.slide_layouts
    titled = [base for base in layouts if any(ph.placeholder_format.type == PP_PLACEHOLDER.TITLE
                                               for ph in base.placeholders)]
    layout = min(titled or layouts, key=lambda x: (len(x.placeholders), len(x.shapes)))
    kind, source = _chart_data(plot)
    slide = prs.slides.add_slide(layout)
    title_box = slide.shapes.title
    for ph in list(slide.placeholders):
        if title_box is None or ph.shape_id != title_box.shape_id:
            ph._element.getparent().remove(ph._element)
    slide._element.set("showMasterSp", "0")
    slide.background.fill.solid()
    slide.background.fill.fore_color.rgb = RGBColor.from_string("FFFFFF")
    geom = Inches(.49), Inches(.2), width - Inches(1), Inches(1.13)
    if title_box is None:
        title_box = slide.shapes.add_textbox(*geom)
    else:
        title_box.left, title_box.top, title_box.width, title_box.height = geom
    title_box.name = "Chart title"
    frame = title_box.text_frame
    frame.clear()
    frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    frame.paragraphs[0].alignment = PP_ALIGN.LEFT
    frame.word_wrap = True
    frame.margin_left = frame.margin_right = frame.margin_top = frame.margin_bottom = 0
    run = frame.paragraphs[0].add_run()
    run.text = title
    run.font.size, run.font.bold = Pt(size), True
    run.font.color.rgb = RGBColor.from_string("14233B")
    frame = slide.shapes.add_chart(kind, Inches(.39), Inches(1.48), width - Inches(.78), height - Inches(1.84), source)
    chart = frame.chart
    chart.has_title = False
    chart.has_legend = True
    chart.legend.position = XL_LEGEND_POSITION.BOTTOM
    chart.legend.include_in_layout = False
    if plot.kind not in ("pie", "doughnut"):
        chart.value_axis.has_major_gridlines = True
        chart.value_axis.major_gridlines.format.line.color.rgb = RGBColor.from_string("D9DEE8")
        chart.value_axis.format.line.fill.background()
        chart.category_axis.format.line.color.rgb = RGBColor.from_string("D9DEE8")
        if plot.kind in ("column", "bar", "stacked"):
            chart.plots[0].gap_width = 85
    chart.font.size = Pt(14)
    chart.font.color.rgb = RGBColor.from_string("14233B")
    frame._element.nvGraphicFramePr.cNvPr.set("descr", title)


def word(d, anchor, plot):
    """One native inline object. Keep it with its caption, not on top of existing text."""
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Cm, Pt

    from .birddoc import insert_chart

    width = min((s.page_width or Cm(21)) - (s.left_margin or Cm(2)) - (s.right_margin or Cm(2)) for s in d.sections)
    height = min((s.page_height or Cm(29.7)) - (s.top_margin or Cm(2)) - (s.bottom_margin or Cm(2)) for s in d.sections)
    if width < Cm(9) or height < Cm(9) or any(s._sectPr.xpath('./w:cols[@w:num and @w:num!="1"]') for s in d.sections):
        raise ValueError("the section lacks a single printable column wide enough for a chart")
    label = d.add_paragraph()
    anchor.addnext(label._p)
    label.paragraph_format.keep_with_next = True
    text = label.add_run(plot.title + (" (" + plot.unit + ")" if plot.unit and plot.unit not in plot.title else ""))
    text.bold, text.font.size = True, Pt(13)
    p = d.add_paragraph()
    label._p.addnext(p._p)
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.line_spacing = 1.0
    insert_chart(d, p, plot.kind, plot.categories, plot.series, plot.title, plot.unit,
                 int(min(Cm(16), width)), int(min(Cm(10), height * .64)))
    return p._p


def verify(before, after, plots):
    """Check each newly written workbook and existing binary payloads before delivery.

    Embedded workbooks are copies of the table values at insertion time. Do
    not open any embedded workbook supplied by the user or follow a link.
    """
    from openpyxl import load_workbook

    with zipfile.ZipFile(io.BytesIO(before)) as old, zipfile.ZipFile(io.BytesIO(after)) as new:
        original, written = set(old.namelist()), set(new.namelist())
        if len(original) != len(old.namelist()) or len(written) != len(new.namelist()):
            raise ValueError("ambiguous package part names")
        if any(s.lower().startswith("_xmlsignatures/") for s in original):
            raise ValueError("a signed file cannot be changed in place")
        for part in original:
            if not part.endswith("/") and ("/media/" in part or "/embeddings/" in part):
                if part not in written or old.read(part) != new.read(part):
                    raise ValueError("an existing media file or workbook changed")

        def charts(names):
            return {n for n in names if re.fullmatch(r"(ppt|word)/charts/chart\d+\.xml", n)}

        if not charts(original) <= charts(written) or len(charts(written - original)) != len(plots):
            raise ValueError("the inserted chart parts could not be verified")
        from lxml import etree

        def chart_body(xml):
            # Ignore a different XML declaration and insignificant namespace formatting.
            tree = etree.fromstring(xml, etree.XMLParser(resolve_entities=False, no_network=True, remove_blank_text=True))
            return etree.tostring(tree, method="c14n")

        for part in charts(original):
            if old.read(part) != new.read(part) and chart_body(old.read(part)) != chart_body(new.read(part)):
                raise ValueError("the existing chart was modified")
        copies = [n for n in written - original if "/embeddings/" in n and n.endswith(".xlsx")]
        if len(copies) != len(plots):
            raise ValueError("the inserted workbooks could not be verified")
        expected = [tuple([(None, *p.series)] + list(zip(p.categories, *p.series.values(), strict=True))) for p in plots]
        for part in copies:
            book = load_workbook(io.BytesIO(new.read(part)), read_only=True, keep_links=False)
            try:
                values = tuple(book.active.values)
                if len(book.sheetnames) != 1 or values not in expected:
                    raise ValueError("chart values differ from the selected table")
                expected.remove(values)
            finally:
                book.close()
