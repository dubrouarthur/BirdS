from io import BytesIO
from zipfile import ZipFile

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.styles import Font
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Inches, Pt

from office_grade import RUBRIC, grade


def dump(obj):
    out = BytesIO()
    obj.save(out)
    return out.getvalue()


def test_sheet():
    b = Workbook()
    s = b.active
    s.title = "Sales"
    s.append(["City", "Units", "Price", "Revenue"])
    for row in [["Paris", 2, 45, "=B2*C2"], ["Lyon", 0, 10, "=B3*C3"], ["Lille", -1, 20, "=B4*C4"]]:
        s.append(row)
    for c in s[1]:
        c.font = Font(bold=True)
    s.freeze_panes = "A2"
    for row in s["C2:D4"]:
        for cell in row:
            cell.number_format = "€0.00"
    d = b.create_sheet("Dashboard")
    d["A2"], d["B2"] = "Total", "=SUM(Sales!D2:D4)"
    chart = BarChart()
    chart.add_data(Reference(s, min_col=4, min_row=2, max_row=4))
    chart.set_categories(Reference(s, min_col=1, min_row=2, max_row=4))
    d.add_chart(chart, "A5")
    results = grade("xlsx", dump(b))
    assert all(results.values()), results
    s["D4"], d["B2"] = -20, 70
    chart.series[0].val.numRef.f = "Sales!C2:C4"
    results = grade("xlsx", dump(b))
    assert not results["row_formulas"] and not results["dashboard_total"] and not results["chart_links"]


def test_presentation():
    p = Presentation()
    p.slide_width, p.slide_height = Inches(16), Inches(9)
    for i, (head, text) in enumerate(
        [
            ("Quarterly review", "North region"),
            ("Net result", ""),
            ("Decision", "We should review Lille. Net result 70 EUR."),
        ]
    ):
        slide = p.slides.add_slide(p.slide_layouts[6])
        for y, t in [(1, head), (3, text)]:
            if t:
                shape = slide.shapes.add_textbox(Inches(1), Inches(y), Inches(13), Inches(1))
                shape.text = t
                shape.text_frame.paragraphs[0].font.size = Pt(24)
        if i == 1:
            series = CategoryChartData()
            series.categories = ["Paris", "Lyon", "Lille"]
            series.add_series("EUR", [90, 0, -20])
            chart = slide.shapes.add_chart(
                XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(1), Inches(3), Inches(10), Inches(5), series
            ).chart
    results = grade("pptx", dump(p))
    assert all(results.values()), results
    shape.top = Inches(1)
    shape.text_frame.paragraphs[0].font.size = Pt(12)
    chart.part.chart_workbook.xlsx_part.blob = dump(Workbook())
    results = grade("pptx", dump(p))
    assert not results["readable_text"] and not results["geometry"]
    assert results["chart_data"] and not results["embedded_workbook"]


def test_memo():
    d = Document()
    d.add_heading("Revenue review", 0)
    d.add_heading("Results", 1)
    table = d.add_table(0, 2)
    for city, val in [("City", "EUR"), ("Paris", "90"), ("Lyon", "0"), ("Lille", "-20"), ("Total", "70")]:
        row = table.add_row()
        row.cells[0].text, row.cells[1].text = city, val
    for cell in table.rows[0].cells:
        cell.paragraphs[0].runs[0].bold = True
    table.rows[0]._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
    d.add_heading("Action", 1)
    d.add_paragraph("Finance should investigate Lille by 15 March 2027.")
    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), " PAGE ")
    d.sections[0].footer.paragraphs[0]._p.append(field)
    results = grade("docx", dump(d))
    assert all(results.values()), results
    field.set(qn("w:instr"), " NUMPAGES ")
    d.add_page_break()
    results = grade("docx", dump(d))
    assert not results["page_field"] and not results["one_page_proxy"]


def test_limits():
    for family in RUBRIC:
        for data in (b"", b"bad zip"):
            result = grade(family, data)
            assert len(result) == 8 and not any(result.values())
    stream = BytesIO(dump(Document()))
    with ZipFile(stream, "a") as archive:
        archive.writestr("word/unsafe.xml", b"<!DOCTYPE test><test/>")
    assert not any(grade("docx", stream.getvalue()).values())
