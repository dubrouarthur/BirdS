"""Reopen the delivered versions after several operations on a Word document or a slide deck."""

import io
import zipfile

import pytest
from docx import Document
from pptx import Presentation
from pptx.util import Inches

from birds.canvas import officemap


def _save(file):
    buf = io.BytesIO()
    file.save(buf)
    return buf.getvalue()


@pytest.fixture(params=["docx", "pptx"])
def office_table(request):
    if request.param == "docx":
        doc = Document()
        table = doc.add_table(rows=3, cols=3)
    else:
        doc = Presentation()
        s = doc.slides.add_slide(doc.slide_layouts[6])
        table = s.shapes.add_table(3, 3, Inches(1), Inches(1), Inches(7), Inches(1)).table
    for i, row in enumerate([["Ville", "Prévision", "Réalisé"], ["Lyon", "120", "120"], ["Paris", "120", "115"]]):
        for j, value in enumerate(row):
            table.cell(i, j).text = value
    name = "bilan." + request.param
    data = _save(doc)
    tid = next(item["id"] for item in officemap.outline(data, name)["items"] if item["type"] == "table")
    return name, data, tid


def _rows(data, name):
    return [i["cells"] for i in officemap.outline(data, name)["items"] if i["type"] == "row"]


def test_cell_and_row_replacements_never_escape_their_scope(office_table):
    name, v1, tid = office_table
    v2, log = officemap.apply(v1, name, [
        {"op": "replace_text", "id": tid + ".r2.c3", "find": "120", "replace": "125"},
        {"op": "replace_text", "id": tid + ".r3", "find": "120", "replace": "130"},
        {"op": "replace_text", "id": tid + ".r9.c9", "find": "120", "replace": "999"},
        {"op": "set_text", "id": tid + ".r3.c0", "text": "999"},
        {"op": "add_rows", "id": tid + ".r99", "rows": [["bad"]]},
    ])
    assert sum(line.startswith("refused") for line in log) == 3
    assert _rows(v2, name)[1:] == [["Lyon", "120", "125"], ["Paris", "130", "115"]]


def test_original_row_ids_hold_during_one_batch_and_refresh_between_turns(office_table):
    name, v1, tid = office_table
    v2, log = officemap.apply(v1, name, [
        {"op": "add_rows", "id": tid + ".r2", "rows": [["Toulouse", 90, 93]]},
        {"op": "add_rows", "id": tid + ".r2", "rows": [["Rennes", 50, 45]]},
        {"op": "set_text", "id": tid + ".r3.c3", "text": "119"},
    ])
    assert _rows(v2, name)[2:] == [["Toulouse", "90", "93"], ["Rennes", "50", "45"], ["Paris", "120", "119"]], log
    v3, log = officemap.apply(v2, name, [
        {"op": "delete", "id": tid + ".r3"},
        {"op": "set_text", "id": tid + ".r3.c3", "text": "999"},
        {"op": "set_text", "id": tid + ".r4.c3", "text": "46"},
    ])
    assert log[1].startswith("refused")
    assert _rows(v3, name)[2:] == [["Rennes", "50", "46"], ["Paris", "120", "119"]]


def test_empty_find_refused_before_replacement_loop():
    for find in ("", None, 1):
        assert officemap.check_ops([{"op": "replace_text", "find": find, "replace": "x"}])


def test_delete_then_append_preserves_every_surviving_slide_and_notes():
    deck = Presentation()
    for title in ("A", "B", "C"):
        slide = deck.slides.add_slide(deck.slide_layouts[1])
        slide.shapes.title.text = title
        slide.notes_slide.notes_text_frame.text = "Notes " + title
    v2, log = officemap.apply(_save(deck), "plan.pptx", [
        {"op": "add_slide", "id": "s1", "layout": "Blank", "title": "X", "bullets": ["Point 1"]},
        {"op": "add_slide", "id": "s1", "title": "Y"},
        {"op": "add_slide", "title": "Z"},
    ])
    assert v2, log
    v3, log = officemap.apply(v2, "plan.pptx", [
        {"op": "delete", "id": "s4"},
        {"op": "add_slide", "id": "s4", "title": "Impossible"},
        {"op": "add_slide", "title": "Fin", "notes": "Notes Fin"},
        {"op": "add_slide", "title": "Annexe"},
    ])
    assert v3 and log[1].startswith("refused"), log
    with zipfile.ZipFile(io.BytesIO(v3)) as archive:
        assert len(archive.namelist()) == len(set(archive.namelist()))
    slides = Presentation(io.BytesIO(v3)).slides
    assert [s.shapes[0].text for s in slides] == ["A", "X", "Y", "C", "Z", "Fin", "Annexe"]
    assert slides[1].shapes[1].text == "Point 1"
    assert slides[3].notes_slide.notes_text_frame.text == "Notes C"
    assert slides[5].notes_slide.notes_text_frame.text == "Notes Fin"


@pytest.mark.parametrize(("theme", "lang", "unit"), [("corporate", "fr", "diapositives"), ("warm", "en", "slides")])
def test_bird_deck_keeps_its_layout_and_renumbers_after_structural_revisions(tmp_path, theme, lang, unit):
    from birds.harness import office

    p = tmp_path / "plan.pptx"
    office.build_pptx(p, "Bilan", [{"title": "Objectifs", "bullets": ["Paris", "Lyon"]}], lang=lang, theme=theme)
    v2, log = officemap.apply(p.read_bytes(), p.name, [
        {"op": "add_slide", "title": "Priorités", "bullets": ["Valider les montants", "Confirmer le calendrier"]},
        {"op": "add_slide", "title": "Ventes", "bullets": ["2 / 3"], "layout": "Blank"},
        {"op": "add_slide", "title": "Excessif", "bullets": ["Trop de texte " * 40] * 20},
    ])
    assert log[-1].startswith("refused add_slide: too much text")
    slides = Presentation(io.BytesIO(v2)).slides
    assert len(slides) == 4
    assert slides[2].shapes.title.text == "Priorités"
    assert slides[2].shapes.title.left == slides[1].shapes.title.left
    assert slides[2].shapes.title.top == slides[1].shapes.title.top
    assert slides[2].shapes.title.text_frame.paragraphs[0].runs[0].font.bold
    assert f"4 {unit}" in [sh.text for sh in slides[0].shapes if sh.has_text_frame]
    v3, log = officemap.apply(v2, p.name, [
        {"op": "move_slide", "id": "s4", "position": 2},
        {"op": "delete", "id": "s2"},
    ])
    slides = Presentation(io.BytesIO(v3)).slides
    assert len(slides) == 3
    assert f"3 {unit}" in [sh.text for sh in slides[0].shapes if sh.has_text_frame]
    assert [sh.text for sh in slides[1].shapes if sh.has_text_frame].count("2 / 3") == 2  # literal + footer
    assert "3 / 3" in [sh.text for sh in slides[2].shapes if sh.has_text_frame]


def test_word_insertions_copy_formatting_without_duplicating_links_or_bookmarks():
    from birds.harness.office_doc import _bookmark, link

    d = Document()
    p = d.add_paragraph(style="List Bullet")
    p.add_run("Télécharger le ").italic = True
    link(p, "https://example.org", "rapport")
    _bookmark(p, "Titre", 1)
    t = d.add_table(rows=1, cols=2)
    t.cell(0, 0).text = "Lyon"
    link(t.cell(0, 1).paragraphs[0], "https://example.org", "Ventes")
    v2, log = officemap.apply(_save(d), "plan.docx", [
        {"op": "insert_after", "id": "p1", "text": "À relire"},
        {"op": "set_text", "id": "p1", "text": "Synthèse"},
        {"op": "add_rows", "id": "t1", "rows": [["Paris", "Objectifs"]]},
        {"op": "set_text", "id": "t1.r1.c2", "text": "Bilan"},
    ])
    assert v2, log
    doc = Document(io.BytesIO(v2))
    assert [p.text for p in doc.paragraphs] == ["Synthèse", "À relire"]
    assert doc.paragraphs[1].style.name == "List Bullet" and doc.paragraphs[1].runs[0].italic
    assert len(doc.element.xpath("//w:bookmarkStart")) == len(doc.element.xpath("//w:bookmarkEnd")) == 1
    assert _rows(v2, "plan.docx") == [["Lyon", "Bilan"], ["Paris", "Objectifs"]]
    assert len(doc.element.xpath("//w:hyperlink")) == 1
    assert doc.tables[0].cell(0, 1).paragraphs[0].hyperlinks[0].text == "Bilan"


def test_word_rows_with_merged_or_excess_cells_do_not_overwrite_values_silently():
    d = Document()
    t = d.add_table(rows=2, cols=2)
    t.cell(0, 0).merge(t.cell(0, 1)).text = "Villes"
    t.cell(1, 0).text = "Lyon"
    v2, log = officemap.apply(_save(d), "plan.docx", [
        {"op": "add_rows", "id": "t1.r1", "rows": [["Paris", 100]]},
        {"op": "add_rows", "id": "t1.r2", "rows": [["Nice", 90, 12]]},
        {"op": "add_rows", "id": "t1.r2", "rows": [["Nantes", 80]]},
    ])
    assert sum(line.startswith("refused") for line in log) == 2, log
    assert _rows(v2, "plan.docx")[1:] == [["Lyon", ""], ["Nantes", "80"]]


def test_word_header_replacement_honours_scope_and_rejects_an_inherited_id():
    d = Document()
    d.add_paragraph("Rapport 2025")
    d.sections[0].header.paragraphs[0].text = "Rapport 2025"
    d.add_section()
    v2, log = officemap.apply(_save(d), "plan.docx", [
        {"op": "replace_text", "id": "hdr1.p1", "find": "2025", "replace": "2026"},
        {"op": "set_text", "id": "hdr2.p1", "text": "Test"},
    ])
    assert log[1].startswith("refused")
    doc = Document(io.BytesIO(v2))
    assert doc.paragraphs[0].text == "Rapport 2025"
    assert doc.sections[0].header.paragraphs[0].text == "Rapport 2026"
    assert doc.sections[1].header.is_linked_to_previous
