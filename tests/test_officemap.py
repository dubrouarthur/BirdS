"""One object model of a real office file (birds/canvas/officemap.py): an outline with ids, edits addressed by id,
the file's own styles, layouts and formulas kept, malformed operations and unknown ids refused by name."""

import io

from birds.canvas import officemap


def _docx() -> bytes:
    from docx import Document
    from docx.shared import Pt

    d = Document()
    d.add_heading("Rapport annuel", 1)
    p = d.add_paragraph()
    r = p.add_run("Le chiffre d'affaires progresse.")
    r.bold, r.font.size = True, Pt(13)
    d.add_paragraph("Deuxième paragraphe.", style="List Bullet")
    t = d.add_table(rows=2, cols=2)
    t.cell(0, 0).text, t.cell(1, 1).text = "Année", "2025"
    out = io.BytesIO()
    d.save(out)
    return out.getvalue()


def _pptx() -> bytes:
    from pptx import Presentation

    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[1])
    s.shapes.title.text = "Bilan"
    s.placeholders[1].text = "Trois points"
    s.notes_slide.notes_text_frame.text = "Dire bonjour"
    out = io.BytesIO()
    prs.save(out)
    return out.getvalue()


def _xlsx() -> bytes:
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "Budget"
    ws["A1"], ws["B1"], ws["B2"], ws["B3"] = "Poste", 100, 250, "=SUM(B1:B2)"
    ws["B1"].number_format = "#,##0.00 €"
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def test_a_docx_outline_names_paragraphs_styles_and_cells():
    o = officemap.outline(_docx(), "r.docx")
    assert o["kind"] == "docx"
    assert "[p1] paragraph (Heading 1): Rapport annuel" in o["text"]
    assert "[p3] paragraph (List Bullet): • Deuxième paragraphe." in o["text"]
    # a table is one item in its place, a row per line (11/12/2026: a cell per line hid that it was a table)
    assert "[t1] table" in o["text"] and "2 rows × 2 columns" in o["text"]
    assert "[t1.r2] (empty) | 2025" in o["text"]


def test_docx_style_cache_is_per_file_and_explicit_alignment_still_wins():
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH as Align

    for alignment, expected in [(Align.CENTER, "centered"), (Align.RIGHT, "aligned right")]:
        doc = Document()
        doc.styles["Normal"].paragraph_format.alignment = alignment
        doc.add_paragraph("Hérité")
        doc.add_paragraph("Local").alignment = Align.LEFT
        doc.add_paragraph("Hérité de nouveau")
        data = io.BytesIO()
        doc.save(data)
        outline = officemap.outline(data.getvalue(), "rapport.docx")
        assert [p["look"] for p in outline["items"]] == [expected, "", expected]


def test_wide_row_never_swamps_the_next_read_offset():
    from docx import Document

    doc = Document()
    for cell in doc.add_table(rows=1, cols=12).rows[0].cells:
        cell.text = "A" * 75
    doc.add_paragraph("Après le tableau")
    data = io.BytesIO()
    doc.save(data)
    page = officemap.outline(data.getvalue(), "large.docx", start=1, max_chars=500)
    assert page["text"].startswith("[t1.r1]") and "next page: start=2" in page["text"]
    assert len(page["text"]) < 560
    last = officemap.outline(data.getvalue(), "large.docx", start=page["next"], max_chars=500)
    assert "Après le tableau" in last["text"] and last["next"] is None


def test_a_docx_edit_keeps_the_run_formatting_and_the_style():
    from docx import Document

    out, log = officemap.apply(_docx(), "r.docx", [
        {"op": "set_text", "id": "p2", "text": "Le chiffre d'affaires double."},
        {"op": "insert_after", "id": "p3", "text": "Un troisième point."},
        {"op": "set_text", "id": "t1.r1.c1", "text": "Exercice"},
        {"op": "set_text", "id": "p99", "text": "x"},
    ])  # fmt: skip
    assert out is not None and "refused set_text on p99: no such item in this file" in log
    d = Document(io.BytesIO(out))
    p = d.paragraphs[1]
    assert p.text == "Le chiffre d'affaires double." and p.runs[0].bold and p.runs[0].font.size.pt == 13
    assert d.paragraphs[3].text == "Un troisième point." and d.paragraphs[3].style.name == "List Bullet"
    assert d.tables[0].cell(0, 0).text == "Exercice"


def test_a_pptx_outline_and_edit_by_shape_id_keep_the_layout():
    from pptx import Presentation

    data = _pptx()
    o = officemap.outline(data, "d.pptx")
    title = next(i for i in o["items"] if i["text"] == "Bilan")
    assert "[s1] slide Title and Content" in o["text"] and "[s1.notes] notes: Dire bonjour" in o["text"]
    out, log = officemap.apply(data, "d.pptx", [{"op": "set_text", "id": title["id"], "text": "Bilan 2025"},
                                                 {"op": "set_text", "id": "s1.notes", "text": "Remercier"}])  # fmt: skip
    prs = Presentation(io.BytesIO(out))
    s = prs.slides[0]
    assert s.shapes.title.text == "Bilan 2025" and s.slide_layout.name == "Title and Content"
    assert s.notes_slide.notes_text_frame.text == "Remercier" and len(log) == 2


def test_an_xlsx_edit_keeps_formulas_and_number_formats():
    from openpyxl import load_workbook

    data = _xlsx()
    o = officemap.outline(data, "b.xlsx")
    assert "[Budget!B3:B3] =SUM(B1:B2)" in o["text"] and "1 formula(s)" in o["text"]
    out, log = officemap.apply(data, "b.xlsx", [{"op": "set_value", "id": "Budget!B1", "value": 120},
                                                {"op": "set_value", "id": "Autre!A1", "value": 1}])  # fmt: skip
    ws = load_workbook(io.BytesIO(out))["Budget"]
    assert ws["B1"].value == 120 and ws["B1"].number_format == "#,##0.00 €" and ws["B3"].value == "=SUM(B1:B2)"
    assert any(x.startswith("refused set_value on Autre!A1") for x in log)


def test_malformed_operations_and_unreadable_files_are_refused_by_name():
    out, log = officemap.apply(_docx(), "r.docx", [{"op": "rewrite_all", "id": "p1"}])
    assert out is None and log == ["operation 1: unknown op"]
    out, log = officemap.apply(_docx(), "r.docx", [{"op": "set_text", "id": "p1", "text": "x", "colour": "red"}])
    assert out is None and "only op / id / text / value" in log[0]
    out, log = officemap.apply(b"not a zip", "r.docx", [])
    assert out is None and "does not open" in log[-1]
    try:
        officemap.outline(b"not a zip", "r.xlsx")
        raise AssertionError("an unreadable file must raise")
    except ValueError as exc:
        assert "unreadable xlsx" in str(exc)
