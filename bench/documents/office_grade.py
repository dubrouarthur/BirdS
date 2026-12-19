"""Fixed local Office mini-panel. Only inspect bytes, never render or recalculate."""

import re
from io import BytesIO
from itertools import combinations
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from docx import Document
from docx.oxml.ns import qn
from openpyxl import load_workbook
from openpyxl.chart import BarChart
from openpyxl.utils import range_boundaries
from pptx import Presentation
from pptx.enum.chart import XL_CHART_TYPE

RUBRIC = {
    "xlsx": (
        "two_sheets",
        "sales_inputs",
        "row_formulas",
        "dashboard_total",
        "editable_columns",
        "chart_links",
        "header",
        "euro_formats",
    ),
    "pptx": (
        "three_wide_slides",
        "cover",
        "editable_columns",
        "chart_data",
        "embedded_workbook",
        "decision",
        "readable_text",
        "geometry",
    ),
    "docx": (
        "outline",
        "native_table",
        "table_data",
        "header",
        "action",
        "owner_deadline",
        "page_field",
        "one_page_proxy",
    ),
}
CITIES = ("Paris", "Lyon", "Lille")
AMOUNTS = (90, 0, -20)
ACTION = re.compile(
    r"\b(recommend\w*|should|must|propos\w+|will|needs? to|review|improve|address|"
    r"investigat\w*|correct|reduc\w+|audit|assess|revisit|prioriti[sz]e|adjust|"
    r"monitor|resolve|recover|mitigat\w+|cut|focus|fix|analy[sz]e|examine|follow up|"
    r"identify|implement|develop|prepare|submit|launch|check|evaluate|target|turn around)\b",
    re.I,
)


def _screen(data, family):
    """Bound ZIP expansion before passing the bytes to the Office readers."""
    if not isinstance(data, bytes) or not 0 < len(data) <= 8_000_000:
        raise ValueError
    main = {"xlsx": "xl/workbook.xml", "pptx": "ppt/presentation.xml", "docx": "word/document.xml"}[family]
    with ZipFile(BytesIO(data)) as archive:
        parts = archive.infolist()
        if (
            len(parts) > 1024
            or len(set(archive.namelist())) != len(parts)
            or sum(p.file_size for p in parts) > 24_000_000
            or main not in archive.namelist()
        ):
            raise ValueError
        merged = 0
        nodes = 0
        for part in parts:
            name = part.filename.lower()
            if (
                part.file_size > 4_000_000
                or name.startswith("/")
                or ".." in name.split("/")
                or "\\" in name
                or (name.endswith((".bin", ".xlsm")) and "/printersettings/" not in name)
                or part.flag_bits & 1
            ):
                raise ValueError
            raw = archive.read(part)
            if not name.endswith((".xml", ".rels")):
                continue
            if (
                b"\x00" in raw
                or b"<!DOCTYPE" in raw
                or b"<!ENTITY" in raw
                or (name == "[content_types].xml" and b"macroenabled" in raw.lower())
            ):
                raise ValueError
            for _, node in ET.iterparse(BytesIO(raw)):
                nodes += 1
                if nodes > 160_000 or node.get("TargetMode") == "External":
                    raise ValueError
                if node.tag.endswith("}mergeCell"):
                    x, y, x2, y2 = range_boundaries(node.attrib["ref"])
                    merged += (x2 - x + 1) * (y2 - y + 1)
                    if merged > 20_000 or x2 < x or y2 < y:
                        raise ValueError
                node.clear()


def _clean(text):
    return " ".join(text.split()).casefold().replace("−", "-")


def _ref(text):
    return re.sub(r"[ $']", "", text or "").upper()


def _xlsx(data, result):
    wb = load_workbook(BytesIO(data), keep_links=False)
    result["two_sheets"] = sorted(wb.sheetnames) == ["Dashboard", "Sales"] and all(
        w.sheet_state == "visible" for w in wb.worksheets
    )
    if "Sales" not in wb or "Dashboard" not in wb:
        return
    s, d = wb["Sales"], wb["Dashboard"]
    expected = [("Paris", 2, 45), ("Lyon", 0, 10), ("Lille", -1, 20)]
    result["sales_inputs"] = (
        [c.value for c in s["A1:D1"][0]] == ["City", "Units", "Price", "Revenue"]
        and [tuple(c.value for c in row) for row in s["A2:C4"]] == expected
        and all(c.data_type == "n" for row in s["B2:C4"] for c in row)
        and not any((c.row > 4 or c.column > 4) and c.value is not None for c in s._cells.values())
    )
    result["row_formulas"] = all(
        s[f"D{i}"].data_type == "f"
        and _ref(s[f"D{i}"].value).replace("SALES!", "")
        in {f"=B{i}*C{i}", f"=C{i}*B{i}", f"=PRODUCT(B{i}:C{i})", f"=PRODUCT(B{i},C{i})"}
        for i in range(2, 5)
    )
    result["dashboard_total"] = (
        d["A2"].data_type == "s"
        and bool(_clean(d["A2"].value))
        and d["B2"].data_type == "f"
        and _ref(d["B2"].value) in {"=SUM(SALES!D2:D4)", "=SUM(SALES!D2,SALES!D3,SALES!D4)"}
    )
    result["header"] = s.freeze_panes == "A2" and all(c.font.bold for c in s["A1:D1"][0])
    result["euro_formats"] = all(
        "€" in cell.number_format or "EUR" in cell.number_format.upper() for row in s["C2:D4"] for cell in row
    )
    if len(d._charts) == 1:
        chart = d._charts[0]
        result["editable_columns"] = (
            isinstance(chart, BarChart)
            and chart.type == "col"
            and len(chart._charts) == 1
            and chart.anchor._from.row >= 3
        )
        if len(chart.series) == 1:
            series = chart.series[0]
            category = series.cat.strRef or series.cat.numRef
            result["chart_links"] = _ref(category.f) == "SALES!A2:A4" and _ref(series.val.numRef.f) == "SALES!D2:D4"


def _legible(shape):
    for paragraph in shape.text_frame.paragraphs:
        for run in paragraph.runs:
            if not run.text.strip():
                continue
            size = run.font.size or paragraph.font.size
            if size is None:
                # A placeholder can inherit its font from the slide master.
                style = "otherStyle"
                if shape.is_placeholder:
                    kind = shape.placeholder_format.type.name
                    style = "titleStyle" if kind in ("TITLE", "CENTER_TITLE") else "bodyStyle"
                level = paragraph.level + 1
                path = f"./p:txStyles/p:{style}/a:lvl{level}pPr/a:defRPr/@sz"
                sizes = shape.part.slide.slide_layout.slide_master.element.xpath(path)
                if not sizes or int(sizes[0]) < 1600:
                    return False
            elif size.pt < 16:
                return False
    return True


def _layout(prs, pages):
    for page, heading in zip(pages, ("quarterly review", "net result", "decision"), strict=True):
        heads = [s for s in page if s.has_text_frame and _clean(s.text) == heading]
        if len(heads) != 1 or len(page) < 2:
            return False
        head = heads[0]
        for s in page:
            if (
                min(s.left, s.top) < 0
                or min(s.width, s.height) <= 0
                or s.left + s.width > prs.slide_width + 1
                or s.top + s.height > prs.slide_height + 1
                or (s is not head and s.top + 1 < head.top + head.height)
            ):
                return False
        for a, b in combinations(page, 2):
            if (
                min(a.left + a.width, b.left + b.width) > max(a.left, b.left) + 1
                and min(a.top + a.height, b.top + b.height) > max(a.top, b.top) + 1
            ):
                return False
    return True


def _pptx(data, result):
    prs = Presentation(BytesIO(data))
    if len(prs.slides) != 3:
        return
    result["three_wide_slides"] = abs(prs.slide_width / prs.slide_height - 16 / 9) < 0.003
    pages = [
        [s for s in slide.shapes if s.has_chart or s.has_table or (s.has_text_frame and s.text.strip())]
        for slide in prs.slides
    ]
    texts = [[_clean(s.text) for s in page if s.has_text_frame] for page in pages]
    result["cover"] = "quarterly review" in texts[0] and "north region" in texts[0]
    decision = " ".join(texts[2])
    result["decision"] = (
        "decision" in texts[2]
        and "lille" in decision
        and ACTION.search(decision)
        and re.search(r"(?<![\d.\-])70(?:[.,]00)?\s*(?:eur\b|€)", decision)
    )
    result["geometry"] = _layout(prs, pages) and not any(
        slide.element.xpath(".//p:pic|.//p:grpSp") for slide in prs.slides
    )
    result["readable_text"] = all(texts) and all(_legible(s) for page in pages for s in page if s.has_text_frame)
    charts = [s.chart for page in pages for s in page if s.has_chart]
    if len(charts) != 1 or not any(s.has_chart for s in pages[1]):
        return
    chart = charts[0]
    embedded = chart.part.chart_workbook.xlsx_part
    result["editable_columns"] = (
        chart.chart_type in {XL_CHART_TYPE.COLUMN_CLUSTERED, XL_CHART_TYPE.COLUMN_STACKED}
        and embedded is not None
        and "net result" in texts[1]
    )
    if len(chart.series) != 1:
        return
    series = chart.series[0]
    result["chart_data"] = (
        series.name == "EUR"
        and tuple(series.values) == AMOUNTS
        and tuple(c.label for c in chart.plots[0].categories) == CITIES
    )
    _screen(embedded.blob, "xlsx")
    wb = load_workbook(BytesIO(embedded.blob), keep_links=False)
    for field, expected in (("cat", CITIES), ("val", AMOUNTS), ("tx", ("EUR",))):
        (ref,) = series._element.xpath(f"./c:{field}/*/c:f/text()")
        name, cells = ref.rsplit("!", 1)
        sheet = wb[name.strip("'").replace("''", "'")]
        x, y, x2, y2 = range_boundaries(cells)
        if (x2 - x + 1) * (y2 - y + 1) != len(expected) or x > x2 or y > y2:
            return
        actual = tuple(sheet.cell(row, col).value for row in range(y, y2 + 1) for col in range(x, x2 + 1))
        if actual != expected:
            return
    result["embedded_workbook"] = True


def _docx(data, result):
    doc = Document(BytesIO(data))
    body = doc.element.body
    pars = [p for p in doc.paragraphs if p.text.strip()]
    titles = [(p.style.style_id, _clean(p.text)) for p in pars if p.style.style_id in ("Title", "Heading1")]
    result["outline"] = titles == [("Title", "revenue review"), ("Heading1", "results"), ("Heading1", "action")]
    result["one_page_proxy"] = (
        len(doc.sections) == 1
        and 4 <= len(pars) <= 8
        and len(doc.tables) == 1
        and sum(len(p.text.split()) for p in pars) <= 170
        and not body.xpath('.//w:br[@w:type="page"]|.//w:pageBreakBefore')
    )
    for footer in doc.element.xpath(".//w:footerReference/@r:id"):
        root = doc.part.related_parts[footer].element
        fields = root.xpath(".//w:fldSimple/@w:instr")
        for p in root.xpath(".//w:p"):
            if p.xpath('.//w:fldChar[@w:fldCharType="begin"]') and p.xpath('.//w:fldChar[@w:fldCharType="end"]'):
                fields.append("".join(p.xpath(".//w:instrText/text()")))
        if any(re.match(r"^\s*PAGE\b", field, re.I) for field in fields):
            result["page_field"] = True
    sections = {_clean(p.text): body.index(p._p) for p in pars}
    action_at = sections.get("action", len(body))
    action = _clean(" ".join(p.text for p in pars if body.index(p._p) > action_at))
    result["action"] = "lille" in action and ACTION.search(action)
    result["owner_deadline"] = re.search(r"\bfinance\b", action) and re.search(r"\b15 march 2027\b", action)
    if len(doc.tables) != 1:
        return
    table = doc.tables[0]
    result["native_table"] = (
        "action" in sections and "results" in sections and sections["results"] < body.index(table._tbl) < action_at
    )
    if len(table.rows) != 5 or len(table.columns) != 2 or table._tbl.xpath(".//w:gridSpan|.//w:vMerge"):
        return
    result["table_data"] = [[_clean(c.text) for c in r.cells] for r in table.rows] == [
        ["city", "eur"],
        ["paris", "90"],
        ["lyon", "0"],
        ["lille", "-20"],
        ["total", "70"],
    ]
    header = table.rows[0]
    marks = header._tr.xpath("./w:trPr/w:tblHeader")
    runs = [r for c in header.cells for p in c.paragraphs for r in p.runs if r.text.strip()]
    result["header"] = (
        bool(marks)
        and marks[0].get(qn("w:val")) not in ("0", "false", "off")
        and bool(runs)
        and all(r.bold for r in runs)
    )


def grade(family: str, data: bytes) -> dict[str, bool]:
    """One equally weighted Boolean per criterion. Unknown families are caller errors."""
    result = dict.fromkeys(RUBRIC[family], False)
    try:
        _screen(data, family)
        {"xlsx": _xlsx, "pptx": _pptx, "docx": _docx}[family](data, result)
    except Exception:
        # Keep independent prior observations. Never include document details in output.
        pass
    return {name: bool(value) for name, value in result.items()}
