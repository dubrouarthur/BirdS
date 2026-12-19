from io import BytesIO

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from openpyxl import Workbook
from openpyxl.chart import LineChart, Reference
from openpyxl.styles import Font
from pptx import Presentation
from pptx.util import Inches, Pt

from office_grade_fr import RUBRIC, grade


def _check(family, obj, *failures):
    stream = BytesIO()
    obj.save(stream)
    result = grade(family, stream.getvalue())
    assert len(result) == 8 and all(type(v) is bool for v in result.values())
    assert {key for key, passed in result.items() if not passed} == set(failures), result


def test_treasury():
    book = Workbook()
    sheet = book.active
    sheet.title = "Trésorerie"
    sheet.append(["Mois", "Flux", "Solde"])
    for column in sheet[1]:
        column.font = Font(bold=True)
    sheet.freeze_panes = "A2"
    for row, name, amount in [(2, "Janvier", 200), (3, "Février", -120), (4, "Mars", 0), (5, "Avril", 50)]:
        sheet.append([name, amount, f"=SUM($B$2:B{row})"])
        for c in sheet[row][1:]:
            c.number_format = '#,##0 "€"'
    sheet["E2"] = "=MIN(C2:C5)"
    chart = LineChart()
    chart.add_data(Reference(sheet, min_col=3, min_row=1, max_row=5), titles_from_data=True)
    chart.set_categories(Reference(sheet, min_col=1, min_row=2, max_row=5))
    sheet.add_chart(chart, "A7")
    _check("xlsx", book)
    sheet["C4"] = "=SUM(B3:B4)"
    sheet["E2"] = 80
    chart.series[0].val.numRef.f = "'Trésorerie'!B2:B5"
    _check("xlsx", book, "running_sums", "minimum", "chart_links")


def test_mobility():
    presentation = Presentation()
    presentation.slide_width, presentation.slide_height = Inches(16), Inches(9)

    def label(slide, y, text):
        s = slide.shapes.add_textbox(Inches(1), Inches(y), Inches(13), Inches(1))
        s.text = text
        s.text_frame.paragraphs[0].font.size = Pt(24)
        return s

    cover = presentation.slides.add_slide(presentation.slide_layouts[6])
    label(cover, 1, "Mobilité")
    label(cover, 3, "Bilan annuel")
    slide = presentation.slides.add_slide(presentation.slide_layouts[6])
    label(slide, 1, "Trajets")
    frame = slide.shapes.add_table(4, 3, Inches(1), Inches(3), Inches(12), Inches(3))
    rows = [["Mode", "2024", "2025"], ["Vélo", "10", "18"], ["Train", "25", "22"], ["Marche", "15", "20"]]
    for i, row in enumerate(rows):
        for j, text in enumerate(row):
            cell = frame.table.cell(i, j)
            cell.text = text
            cell.text_frame.paragraphs[0].font.bold = i == 0
    insight = label(slide, 7, "Le vélo progresse le plus avec un gain de 8 trajets.")
    _check("pptx", presentation)
    insight.text = "Le vélo progresse de 18 trajets."
    insight.text_frame.paragraphs[0].font.size = Pt(14)
    _check("pptx", presentation, "insight", "readable_text")
    frame.top = Inches(1)
    _check("pptx", presentation, "insight", "readable_text", "geometry")


def test_followup():
    doc = Document()
    doc.add_heading("Suivi trimestriel", 0)
    doc.add_heading("Priorités", 1)
    for task in ("Relire le devis", "Valider le budget", "Informer le client"):
        last = doc.add_paragraph(task, style="List Bullet")
    doc.add_heading("Calendrier", 1)
    table = doc.add_table(rows=0, cols=2)
    for name, date in (("Pilote", "Date"), ("Emma", "12 mars 2027"), ("Noah", "14 mars 2027")):
        row = table.add_row()
        row.cells[0].text, row.cells[1].text = name, date
    for cell in table.rows[0].cells:
        cell.paragraphs[0].runs[0].bold = True
    doc.sections[0].header.paragraphs[0].text = "Interne"
    p = doc.sections[0].footer.paragraphs[0]
    for kind in ("begin", "end"):
        element = OxmlElement("w:fldChar")
        element.set(qn("w:fldCharType"), kind)
        p.add_run()._r.append(element)
        if kind == "begin":
            instr = OxmlElement("w:instrText")
            instr.text = " PAGE "
            p.add_run()._r.append(instr)
    _check("docx", doc)
    last.style = "List Number"
    instr.text = " NUMPAGES "
    doc.add_page_break()
    _check("docx", doc, "bullet_list", "page_field", "no_blank_page_proxy")


def test_reject_invalid():
    for family in RUBRIC:
        assert not any(grade(family, b"").values())
