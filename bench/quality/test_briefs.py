import pytest
from briefs import grade
from docx import Document
from docx.enum.text import WD_PARAGRAPH_ALIGNMENT
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Inches, Pt


def test_doc(tmp_path):
    p = tmp_path / "memo.docx"
    doc = Document()
    title = doc.add_paragraph("Bilan des ateliers")
    title.alignment = WD_PARAGRAPH_ALIGNMENT.CENTER
    doc.add_paragraph("48 inscrits et 36 présents, 75%")
    doc.add_page_break()
    doc.add_heading("Prochaine session", 1)
    t = doc.add_table(rows=3, cols=2)
    for i, labels in enumerate([("Action", "Échéance"), ("Invitations", "12 mai"), ("Relance", "19 mai")]):
        for j, label in enumerate(labels):
            t.cell(i, j).paragraphs[0].add_run(label).bold = i == 0
    doc.save(p)
    assert all(grade("word-briefing", p).values())
    title.alignment = WD_PARAGRAPH_ALIGNMENT.RIGHT
    doc.add_page_break()
    doc.save(p)
    checks = grade("word-briefing", p)
    assert not checks["osworld_centering"] and not checks["osworld_page_break"]


def test_deck(tmp_path):
    p = tmp_path / "briefing.pptx"
    deck = Presentation()
    deck.slide_width, deck.slide_height = Inches(16), Inches(9)
    for labels in [("Service recovery", "April review"), ("Backlog", "March 240", "April 180", "Reduction 25%")]:
        page = deck.slides.add_slide(deck.slide_layouts[6])
        for i, label in enumerate(labels):
            box = page.shapes.add_textbox(Inches(1), Inches(i+1), Inches(9), Inches(1))
            box.text = label
            run = box.text_frame.paragraphs[0].runs[0]
            run.font.bold = True
            run.font.size = Pt(40)
        if labels[0] == "Service recovery":
            for y in (1, 3):
                page.shapes.add_shape(MSO_SHAPE.OVAL, Inches(10), Inches(y), Inches(1), Inches(1))
    deck.save(p)
    assert all(grade("slides-briefing", p).values())
    run.text = "Reduction 35%"
    deck.slides[1].shapes[0].text_frame.paragraphs[0].runs[0].font.bold = False
    deck.save(p)
    checks = grade("slides-briefing", p)
    assert not checks["osworld_heading"] and not checks["figures"]
    with pytest.raises(KeyError):
        grade("absent", p)
