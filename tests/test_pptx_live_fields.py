"""Reopen two native revisions. An automatic field must not become a second, static copy."""

import io
from types import SimpleNamespace

import pytest
from pptx import Presentation
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Inches

from birds.canvas import officemap
from birds.harness import officetools
from birds.harness.config import Config, Context


def _field(paragraph, kind, value, n=1):
    node = OxmlElement("a:fld")
    node.set("id", f"{{00000000-0000-0000-0000-{n:012d}}}")
    node.set("type", kind)
    text = OxmlElement("a:t")
    text.text = value
    node.append(text)
    paragraph._p.append(node)
    return node


def _edit(folder, source, target, text, lang):
    ctx = Context(config=Config(workspace=folder, audit_file=None), http=None, lang=lang)
    op = {"op": "set_text", "id": target, "text": text}
    msg = officetools.edit(None, {"path": source.name, "operations": [op]}, SimpleNamespace(lang=lang), ctx)
    assert "REFUSED" not in msg and len(ctx.files) == 1, msg
    return folder / ctx.files[0]


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_grouped_text_keeps_one_dynamic_number_and_a_link_through_two_turns(tmp_path, lang):
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    slide.notes_slide.notes_text_frame.text = "Notes"
    box = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(8), Inches(2))
    heading = box.text_frame.paragraphs[0]
    heading.add_run().text = "Page "
    number = _field(heading, "slidenum", "1")
    heading.add_run().text = " – "
    link = heading.add_run()
    link.text = "Sources"
    link.font.bold = True
    link.hyperlink.address = "https://example.org/data"
    slide.shapes.add_group_shape([box])
    src = tmp_path / "Plan.pptx"
    deck.save(src)
    source_field = number.xml
    for label in (["Diapositive 1", "Bilan 2026 • Diapositive 1"] if lang == "fr"
                  else ["Slide 1", "Review 2026 • Slide 1"]):
        requested = label + " – Sources"
        src = _edit(tmp_path, src, f"s1.{box.shape_id}", requested, lang)
        current, = Presentation(src).slides
        edited = current.shapes[0].shapes[0].text_frame
        assert edited.text == requested
        live, = edited._txBody.xpath(".//a:fld")
        assert live.xml == source_field
        reference = edited.paragraphs[0].runs[-1]
        assert reference.font.bold and reference.hyperlink.address == link.hyperlink.address
        assert current.notes_slide.notes_text_frame.text == "Notes"
    assert src.name == "Plan-v3.pptx"


def test_number_in_a_cell_keeps_its_identity_when_the_same_value_occurs_twice():
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    table = slide.shapes.add_table(1, 1, 0, 0, Inches(6), Inches(1))
    p = table.table.cell(0, 0).text_frame.paragraphs[0]
    p.add_run().text = "Lot 1 – Page "
    _field(p, "slidenum", "1")
    data = io.BytesIO()
    deck.save(data)
    requested = "Lot 1 – Slide 1 sur 3"
    op = {"op": "set_text", "id": f"s1.{table.shape_id}.r1.c1", "text": requested}
    out, log = officemap.apply(data.getvalue(), "Plan.pptx", [op])
    assert out, log
    para = Presentation(io.BytesIO(out)).slides[0].shapes[0].table.cell(0, 0).text_frame.paragraphs[0]
    assert para.text == requested
    para._p.xpath("./a:fld/a:t")[0].text = "2"
    assert para.text == "Lot 1 – Slide 2 sur 3"


@pytest.mark.parametrize(("requested", "updated"), [
    ("Groupe 1 – Diapositive 1", "Groupe 1 – Diapositive 2"),
    ("Page 1 • Groupe 1", "Page 2 • Groupe 1"),
])
def test_automatic_number_does_not_move_to_an_unrelated_group_label(requested, updated):
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    shape = slide.shapes.add_textbox(0, 0, Inches(8), Inches(1))
    shape.text = "Page "
    _field(shape.text_frame.paragraphs[0], "slidenum", "1")
    data = io.BytesIO()
    deck.save(data)
    op = {"op": "set_text", "id": f"s1.{shape.shape_id}", "text": requested}
    out, log = officemap.apply(data.getvalue(), "Plan.pptx", [op])
    assert out, log
    result = Presentation(io.BytesIO(out)).slides[0].shapes[0]
    assert result.text == requested
    result._element.xpath(".//a:fld/a:t")[0].text = "2"
    assert result.text == updated


def test_note_with_only_automatic_fields_accepts_text_around_them():
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    p = slide.notes_slide.notes_text_frame.paragraphs[0]
    _field(p, "datetime1", "13/12/2026")
    _field(p, "slidenum", "1", 2)
    data = io.BytesIO()
    deck.save(data)
    value = "Date 13/12/2026 • Page 1."
    out, log = officemap.apply(data.getvalue(), "Plan.pptx", [{"op": "set_text", "id": "s1.notes", "text": value}])
    assert out, log
    edited = Presentation(io.BytesIO(out)).slides[0].notes_slide.notes_text_frame
    assert edited.text == value and len(edited._txBody.xpath(".//a:fld")) == 2


def test_added_table_row_inherits_formatting_without_copying_live_fields_or_links():
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    table = slide.shapes.add_table(1, 1, 0, 0, Inches(6), Inches(1))
    origin = table.table.cell(0, 0).text_frame.paragraphs[0]
    link = origin.add_run()
    link.text = "Source "
    link.font.italic = True
    link.hyperlink.address = "https://example.org/source"
    _field(origin, "slidenum", "1")
    data = io.BytesIO()
    deck.save(data)
    op = {"op": "add_rows", "id": f"s1.{table.shape_id}", "rows": [["Annexe"]]}
    out, log = officemap.apply(data.getvalue(), "Plan.pptx", [op])
    assert out, log
    edited = Presentation(io.BytesIO(out)).slides[0].shapes[0].table
    first = edited.cell(0, 0).text_frame
    assert first.text == "Source 1" and first.paragraphs[0].runs[0].hyperlink.address == link.hyperlink.address
    second = edited.cell(1, 0).text_frame
    assert second.text == "Annexe" and second.paragraphs[0].runs[0].font.italic
    assert not second._txBody.xpath(".//a:fld|.//a:hlinkClick")


@pytest.mark.parametrize("requested", ["Autre titre", "Autre titre\nPage 12", "Autre titre\nPage 2"])
def test_unresolved_field_never_loses_the_original_or_half_applies_the_edit(requested):
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    box = slide.shapes.add_textbox(0, 0, Inches(6), Inches(2))
    box.text = "Titre\nPage "
    _field(box.text_frame.paragraphs[-1], "slidenum", "1")
    data = io.BytesIO()
    deck.save(data)
    op = {"op": "set_text", "id": f"s1.{box.shape_id}", "text": requested}
    out, log = officemap.apply(data.getvalue(), "Plan.pptx", [op, {"op": "set_theme", "id": "s1", "background": "245566"}])
    assert log[0].startswith("refused") and "field" in log[0]
    page = Presentation(io.BytesIO(out)).slides[0]
    assert page.shapes[0].text == "Titre\nPage 1" and str(page.background.fill.fore_color.rgb) == "245566"
