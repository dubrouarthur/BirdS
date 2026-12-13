"""Merged Word cells have one visible owner, including after a native edit."""

import io
from zipfile import ZipFile

import pytest
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph
from lxml import etree as ET

from birds.web import docx_text, native_word


def _saved(doc):
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def _regions():
    doc = Document()
    table = doc.add_table(rows=5, cols=4)
    table.style = "Table Grid"
    table.cell(0, 0).merge(table.cell(0, 1)).text = "Région"
    table.cell(0, 2).text = "Mois"
    table.cell(0, 3).text = "Ventes"
    table.cell(1, 0).merge(table.cell(3, 1)).text = "Bretagne"
    for row, name in enumerate(("Janvier", "Février", "Mars", "Avril"), 1):
        table.cell(row, 2).text = name
    table.cell(4, 0).text = "Nord"
    # Both <w:vMerge/> and an explicit "continue" mean the same thing.
    table.rows[2]._tr.tc_lst[0].tcPr.vMerge.set(qn("w:val"), "continue")
    return doc


def _grid(blocks):
    return {(b["cell"]["row"], b["cell"]["col"]): b for b in blocks}


def test_merged_region_edit_and_neighbouring_blank_cell_survive_two_round_trips():
    raw = _saved(_regions())
    data, blocks = native_word.process(raw, [])
    assert data == raw
    for label, amount in (("Normandie", "240"), ("Hauts-de-France", "315")):
        cells = _grid(blocks)
        assert (2, 0) not in cells and (3, 0) not in cells
        assert cells[1, 0]["cell"] == {"table": 0, "row": 1, "col": 0, "span": 2, "rowSpan": 3}
        assert cells[2, 2]["text"] == "Février"
        assert cells[4, 0]["text"] == "Nord"
        assert (4, 1) in cells and cells[4, 1]["text"] == ""
        data, blocks = native_word.process(data, [
            {"id": cells[1, 0]["id"], "text": label, "bold": True},
            {"id": cells[2, 3]["id"], "text": amount},
        ])
        assert native_word.process(data, []) == (data, blocks)
        reopened = Document(io.BytesIO(data)).tables[0]
        assert all(reopened.cell(r, c).text == label for r in range(1, 4) for c in (0, 1))
        assert reopened.cell(1, 0).paragraphs[0].runs[0].bold
        assert reopened.cell(2, 3).text == amount
        assert reopened.cell(2, 2).text == "Février"
        with ZipFile(io.BytesIO(raw)) as before, ZipFile(io.BytesIO(data)) as after:
            assert before.namelist() == after.namelist()
            assert [n for n in before.namelist() if before.read(n) != after.read(n)] == ["word/document.xml"]


def test_old_invisible_edits_stay_in_the_file_but_not_in_the_chat_or_translation():
    doc = _regions()
    table = doc.tables[0]
    continuation = table.rows[2]._tr.tc_lst[0]
    p = continuation.p_lst[0]
    Paragraph(p, table).add_run("Old hidden entry")
    raw = _saved(doc)
    _, blocks = native_word.process(raw, [])
    assert all("Old hidden entry" not in b["text"] for b in blocks)
    texts = docx_text.map_text(raw)
    assert "Old hidden entry" not in texts.values()
    assert list(texts.values()).count("Bretagne") == 1
    # An editor left open on the old version can still send the former block ID.
    stale = blocks[0]["id"].replace("w0-", f"w{doc._element.body.xpath('.//w:p').index(p)}-")
    with pytest.raises(ValueError, match="stale Word paragraph"):
        native_word.process(raw, [{"id": stale, "text": "Would not appear in the rendered document"}])
    key = next(k for k, v in texts.items() if v == "Bretagne")
    translated = docx_text.replace_text(raw, {key: "Brittany"})
    assert Document(io.BytesIO(translated)).tables[0].cell(2, 0).text == "Brittany"
    after = Document(io.BytesIO(translated)).tables[0].rows[2]._tr.tc_lst[0]
    assert ET.tostring(continuation) == ET.tostring(after)


def test_orphan_continuation_does_not_hide_unrelated_visible_text():
    doc = Document()
    table = doc.add_table(rows=2, cols=1)
    table.cell(0, 0).text = "One"
    table.cell(1, 0).text = "Two"
    table.cell(1, 0)._tc.tcPr.append(OxmlElement("w:vMerge"))
    raw = _saved(doc)
    assert [b["text"] for b in native_word.process(raw, [])[1]] == ["One", "Two"]
    assert list(docx_text.map_text(raw).values()) == ["One", "Two"]


@pytest.mark.parametrize("matched", [True, False])
def test_vertical_merge_matches_grid_coordinates_even_when_xml_indices_shift(matched):
    doc = Document()
    table = doc.add_table(rows=2, cols=4)
    table.cell(0, 1).merge(table.cell(0, 2)).text = "Owner"
    table.cell(1, 3).text = "Neighbour"
    if matched:
        table.cell(1, 1).merge(table.cell(1, 2))
    table.cell(1, 1).text = "Continuation"
    start = OxmlElement("w:vMerge")
    start.set(qn("w:val"), "restart")
    table.cell(0, 1)._tc.tcPr.append(start)
    row = table.rows[1]._tr
    row.remove(row.tc_lst[0])
    before = OxmlElement("w:gridBefore")
    before.set(qn("w:val"), "1")
    row.get_or_add_trPr().append(before)
    row.tc_lst[0].tcPr.append(OxmlElement("w:vMerge"))
    raw = _saved(doc)
    cells = _grid(native_word.process(raw, [])[1])
    assert cells[0, 1]["cell"].get("rowSpan", 1) == (2 if matched else 1)
    assert ((1, 1) not in cells) == matched
    assert ("Continuation" not in docx_text.map_text(raw).values()) == matched
    assert cells[1, 3]["text"] == "Neighbour"
