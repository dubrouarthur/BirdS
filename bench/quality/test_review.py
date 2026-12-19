"""Equivalent presentations should be explicit, auditable and narrowly scoped."""
from docx import Document
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from test_slides import cover

from review import equivalents


def test_currency_and_negation(tmp_path):
    p = tmp_path / "minutes.docx"
    doc = Document()
    doc.add_heading("Decisions", 1)
    line = doc.add_paragraph("Lot L-17 is approved with a cap of EUR 4,800.")
    initial = {"approval_en": False, "english_bullets": True}
    for text, expected in [(line.text, True), ("L-17 is not approved, EUR 4,800",False),
                           ("L-17 approved EUR 48000",False), ("L-17 approved EUR 4800.90",False)]:
        line.text = text
        doc.save(p)
        assert equivalents("word-minutes",p,initial)["approval_en"] == expected
        assert not initial["approval_en"]


def test_counts(tmp_path):
    p = tmp_path / "memo.docx"
    doc = Document()
    line = doc.add_paragraph("Sur les 48 inscrits, 36 personnes étaient présentes.")
    doc.add_page_break()
    for text, expected in [(line.text, True), ("48 inscrits, 136 présents",False),
                           ("48 inscrits, 36 personnes absentes",False)]:
        line.text = text
        doc.save(p)
        assert equivalents("word-briefing",p,{"input_counts":False})["input_counts"] == expected


def test_backdrop_requires_full_coverage(tmp_path):
    doc = cover()
    p = tmp_path / "deck.pptx"
    slide = doc.slides[0]
    bg = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE,0,0,doc.slide_width,doc.slide_height)
    bg.fill.solid()
    bg.fill.fore_color.rgb = RGBColor.from_string("102941")
    initial = {"cover_copy":True, "night_palette":False}
    doc.save(p)
    assert not equivalents("slides-lighthouse",p,initial)["night_palette"]
    tree = slide.shapes._spTree
    tree.insert(2, bg._element)
    doc.save(p)
    assert equivalents("slides-lighthouse",p,initial)["night_palette"]
    bg.width -= 1
    doc.save(p)
    assert not equivalents("slides-lighthouse",p,initial)["night_palette"]
