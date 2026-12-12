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
