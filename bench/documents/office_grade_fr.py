"""Frozen French Office mini-panel. Inspect submitted files without rendering or execution."""

import re
from io import BytesIO
from itertools import combinations
from unicodedata import normalize

from docx import Document
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from openpyxl import load_workbook
from openpyxl.chart import LineChart
from pptx import Presentation

from office_grade import _clean, _legible, _screen

RUBRIC = {
    "xlsx": (
        "visible_sheet",
        "cash_flows",
        "running_sums",
        "minimum",
        "euro_formats",
        "line_chart",
        "chart_links",
        "header",
    ),
    "pptx": (
        "two_wide_slides",
        "cover",
        "native_table",
        "table_data",
        "header",
        "insight",
        "readable_text",
        "geometry",
    ),
    "docx": (
        "outline",
        "priorities",
        "bullet_list",
        "schedule",
        "table_header",
        "running_header",
        "page_field",
        "no_blank_page_proxy",
    ),
}


def _text(value):
    return normalize("NFC", " ".join(value.split()))


def _formula(cell):
    if cell.data_type != "f" or not isinstance(cell.value, str):
        return ""
    return re.sub(r"[ $]", "", cell.value).upper().replace("'TRÉSORERIE'!", "").replace("TRÉSORERIE!", "")


def _chart_source(ref, address):
    name, bang, target = ref.rpartition("!")
    return (not bang or name.upper() in ("'TRÉSORERIE'", "TRÉSORERIE")) and target.replace("$", "").upper() == address


def _xlsx(data, result):
    book = load_workbook(BytesIO(data), keep_links=False)
    names = [name for name in book.sheetnames if book[name].sheet_state == "visible"]
    result["visible_sheet"] = names == ["Trésorerie"]
    if "Trésorerie" not in book:
        return
    sheet = book["Trésorerie"]
    result["cash_flows"] = (
        [c.value for c in sheet["A1:C1"][0]] == ["Mois", "Flux", "Solde"]
        and [tuple(c.value for c in row) for row in sheet["A2:B5"]]
        == [("Janvier", 200), ("Février", -120), ("Mars", 0), ("Avril", 50)]
        and all(sheet[f"B{i}"].data_type == "n" for i in range(2, 6))
    )
    result["running_sums"] = _formula(sheet["C2"]) in ("=SUM(B2)", "=SUM(B2:B2)") and all(
        _formula(sheet[f"C{i}"]) == f"=SUM(B2:B{i})" for i in range(3, 6)
    )
    result["minimum"] = _formula(sheet["E2"]) in ("=MIN(C2:C5)", "=MIN(C2,C3,C4,C5)")
    result["euro_formats"] = all("€" in cell.number_format for row in sheet["B2:C5"] for cell in row)
    result["header"] = sheet.freeze_panes == "A2" and all(c.font.bold for c in sheet["A1:C1"][0])
    if len(sheet._charts) != 1:
        return
    chart = sheet._charts[0]
    result["line_chart"] = isinstance(chart, LineChart) and len(chart._charts) == 1 and chart.anchor._from.row >= 6
    if len(chart.series) == 1:
        series = chart.series[0]
        categories = series.cat.strRef or series.cat.numRef
        result["chart_links"] = _chart_source(categories.f, "A2:A5") and _chart_source(series.val.numRef.f, "C2:C5")


def _bounds_ok(prs, pages):
    for page in pages:
        if len(page) > 100:
            return False
        for s in page:
            if (
                min(s.left, s.top) < 0
                or min(s.width, s.height) <= 0
                or s.left + s.width > prs.slide_width + 1
                or s.top + s.height > prs.slide_height + 1
            ):
                return False
        for a, b in combinations(page, 2):
            if (
                min(a.left + a.width, b.left + b.width) > max(a.left, b.left) + 1
                and min(a.top + a.height, b.top + b.height) > max(a.top, b.top) + 1
            ):
                return False
    return True


def _insight(text):
    text = _clean(text)
    return (
        re.search(r"\bvélo\b", text)
        and re.search(r"(?<![\d.,-])8(?!\d|[.,]\d|\s*%)", text)
        and re.search(r"\+\s*8|progress|hausse|gagn|gain|augmen|plus|croissance|supplémentaire", text)
        and not re.search(r"-\s*8\b", text)
    )


def _pptx(data, result):
    prs = Presentation(BytesIO(data))
    if len(prs.slides) != 2:
        return
    result["two_wide_slides"] = abs(prs.slide_width / prs.slide_height - 16 / 9) < 0.003 and not any(
        slide.element.xpath(".//p:pic|.//a:blip") for slide in prs.slides
    )
    pages = [
        [s for s in slide.shapes if s.has_table or s.has_chart or (s.has_text_frame and s.text.strip())]
        for slide in prs.slides
    ]
    texts = [[s for s in page if s.has_text_frame] for page in pages]
    cover = [s for s in texts[0] if _text(s.text) == "Mobilité"]
    subtitle = [s for s in texts[0] if _text(s.text) == "Bilan annuel"]
    result["cover"] = len(cover) == len(subtitle) == 1 and cover[0].top + cover[0].height <= subtitle[0].top + 1
    result["readable_text"] = all(texts) and all(_legible(s) for page in texts for s in page)
    frames = [s for s in pages[1] if s.has_table]
    if len(frames) != 1:
        return
    frame = frames[0]
    table = frame.table
    result["native_table"] = len(table.columns) == 3 and len(table.rows) == 4
    titles = [s for s in texts[1] if _text(s.text) == "Trajets"]
    below = [s for s in texts[1] if s.top + 1 >= frame.top + frame.height]
    result["insight"] = any(_insight(s.text) for s in below)
    result["geometry"] = (
        len(titles) == 1
        and titles[0].top + titles[0].height <= frame.top + 1
        and cover
        and subtitle
        and below
        and _bounds_ok(prs, pages)
        and not any(s.element.xpath(".//p:grpSp") for s in prs.slides)
    )
    if not result["native_table"]:
        return
    result["table_data"] = [[_text(c.text) for c in row.cells] for row in table.rows] == [
        ["Mode", "2024", "2025"],
        ["Vélo", "10", "18"],
        ["Train", "25", "22"],
        ["Marche", "15", "20"],
    ]
    result["header"] = all(
        c.text.strip()
        and all(
            (r.font.bold if r.font.bold is not None else p.font.bold)
            for p in c.text_frame.paragraphs
            for r in p.runs
            if r.text.strip()
        )
        for c in table.rows[0].cells
    )


def _bullet(paragraph, numbering):
    """Recognize direct numbering and ordinary Word List Bullet styles through their real numbering definition."""
    if numbering is None:
        return False
    for node in (paragraph._p, paragraph.style.element):
        nums = node.xpath("./w:pPr/w:numPr/w:numId/@w:val")
        if not nums:
            continue
        levels = node.xpath("./w:pPr/w:numPr/w:ilvl/@w:val")
        number = nums[0]
        level = levels[0] if levels else "0"
        if not number.isdecimal() or number == "0" or not level.isdecimal():
            return False
        ids = numbering.xpath(f'./w:num[@w:numId="{number}"]/w:abstractNumId/@w:val')
        if not ids or not ids[0].isdecimal():
            return False
        formats = numbering.xpath(
            f'./w:abstractNum[@w:abstractNumId="{ids[0]}"]/w:lvl[@w:ilvl="{level}"]/w:numFmt/@w:val'
        )
        return formats == ["bullet"]
    return False


def _page(root):
    fields = root.xpath(".//w:fldSimple/@w:instr")
    for p in root.xpath(".//w:p"):
        if p.xpath('.//w:fldChar[@w:fldCharType="begin"]') and p.xpath('.//w:fldChar[@w:fldCharType="end"]'):
            fields.append("".join(p.xpath(".//w:instrText/text()")))
    return any(re.match(r"^\s*PAGE\b", f, re.I) for f in fields)


def _docx(data, result):
    doc = Document(BytesIO(data))
    body = doc.element.body
    pars = [p for p in doc.paragraphs if p.text.strip()]
    titles = [(p.style.style_id, _text(p.text)) for p in pars if p.style.style_id in ("Title", "Heading1")]
    result["outline"] = titles == [
        ("Title", "Suivi trimestriel"),
        ("Heading1", "Priorités"),
        ("Heading1", "Calendrier"),
    ]
    result["no_blank_page_proxy"] = (
        len(doc.sections) == 1 and pars and not body.xpath('.//w:br[@w:type="page"]|.//w:pageBreakBefore')
    )
    parts = doc.part.related_parts
    result["running_header"] = any(
        _text("".join(parts[r].element.xpath(".//w:t/text()"))) == "Interne"
        for r in doc.element.xpath(".//w:headerReference/@r:id")
    )
    result["page_field"] = any(_page(parts[r].element) for r in doc.element.xpath(".//w:footerReference/@r:id"))
    pos = {_text(p.text): body.index(p._p) for p in pars}
    tasks = [p for p in pars if pos.get("Priorités", len(body)) < body.index(p._p) < pos.get("Calendrier", -1)]
    result["priorities"] = [_text(p.text) for p in tasks] == [
        "Relire le devis",
        "Valider le budget",
        "Informer le client",
    ]
    numbering = next((rel.target_part.element for rel in doc.part.rels.values() if rel.reltype == RT.NUMBERING), None)
    result["bullet_list"] = len(tasks) == 3 and all(_bullet(p, numbering) for p in tasks)
    if len(doc.tables) != 1:
        return
    table = doc.tables[0]
    if len(table.rows) != 3 or len(table.columns) != 2 or table._tbl.xpath(".//w:gridSpan|.//w:vMerge"):
        return
    result["schedule"] = pos.get("Calendrier", len(body)) < body.index(table._tbl) and [
        [_text(c.text) for c in row.cells] for row in table.rows
    ] == [["Pilote", "Date"], ["Emma", "12 mars 2027"], ["Noah", "14 mars 2027"]]
    result["table_header"] = all(
        c.text.strip() and all(r.bold for p in c.paragraphs for r in p.runs if r.text.strip())
        for c in table.rows[0].cells
    )


def grade(family: str, data: bytes) -> dict[str, bool]:
    """Eight equally weighted checks per file. Never expose candidate data in diagnostics."""
    result = dict.fromkeys(RUBRIC[family], False)
    try:
        _screen(data, family)
        {"xlsx": _xlsx, "pptx": _pptx, "docx": _docx}[family](data, result)
    except Exception:
        pass
    return {name: bool(value) for name, value in result.items()}
