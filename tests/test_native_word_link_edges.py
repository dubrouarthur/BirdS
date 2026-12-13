"""Text typed next to a Word link must remain ordinary text across saves."""

import io
from zipfile import ZipFile

import pytest
from docx import Document
from docx.enum.text import WD_BREAK
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from birds.web.native_word import process


def _link(p, label, name):
    link = OxmlElement("w:hyperlink")
    link.set(qn("r:id"), p.part.relate_to("https://example.invalid/" + name, RT.HYPERLINK, is_external=True))
    for word in label.split(" "):
        run = p.add_run((" " if len(link) else "") + word)
        run.underline = True
        if len(link):
            run.bold = True
        link.append(run._r)
    p._p.append(link)


def _open(doc):
    stream = io.BytesIO()
    doc.save(stream)
    return process(stream.getvalue(), [])


@pytest.mark.parametrize("table", [False, True])
def test_plain_text_before_and_after_a_styled_link_survives_two_saves(table):
    doc = Document()
    p = doc.add_table(rows=1, cols=1).cell(0, 0).paragraphs[0] if table else doc.add_paragraph()
    _link(p, "le rapport", "rapport")
    raw, (block,) = _open(doc)
    original = raw
    for text in ("Voir le rapport", "Voir le rapport avant mardi."):
        raw, (block,) = process(raw, [{
            "id": block["id"], "text": text, "inline": [{"start": 0, "end": 4, "italic": True}],
        }])
        assert process(raw, []) == (raw, [block])
        reopened = Document(io.BytesIO(raw))
        p = reopened.tables[0].cell(0, 0).paragraphs[0] if table else reopened.paragraphs[0]
        assert p.text == block["text"] == text
        link, = p.hyperlinks
        assert (link.text, link.address) == ("le rapport", "https://example.invalid/rapport")
        assert [(r.text, r.underline, r.bold) for r in link.runs] == [("le", True, None), (" rapport", True, True)]
        assert [r.text for r in p.runs if r.italic] == ["Voir"]
        assert all(not r.underline for r in p.runs)
        with ZipFile(io.BytesIO(original)) as before, ZipFile(io.BytesIO(raw)) as after:
            assert before.namelist() == after.namelist()
            assert [name for name in before.namelist() if before.read(name) != after.read(name)] == ["word/document.xml"]


def test_distinct_adjacent_links_do_not_capture_insertions_or_new_lines():
    doc = Document()
    p = doc.add_paragraph()
    _link(p, "PDF", "first")
    _link(p, "PDF", "second")
    raw, (block,) = _open(doc)
    for text in ("PDF or PDF", "PDF or PDF\nSee details."):
        raw, (block,) = process(raw, [{"id": block["id"], "text": text}])
        p = Document(io.BytesIO(raw)).paragraphs[0]
        assert p.text == block["text"] == text
        assert [(link.text, link.address) for link in p.hyperlinks] == [
            ("PDF", "https://example.invalid/first"), ("PDF", "https://example.invalid/second"),
        ]
        assert "".join(r.text for r in p.runs) == text.replace("PDF", "")


def test_renaming_a_link_still_edits_its_label():
    doc = Document()
    _link(doc.add_paragraph(), "Rapport", "rapport")
    raw, (block,) = _open(doc)
    for text in ("Rapports", "Bilans"):
        raw, (block,) = process(raw, [{"id": block["id"], "text": text}])
        p = Document(io.BytesIO(raw)).paragraphs[0]
        assert p.hyperlinks[0].text == p.text == text
        assert p.hyperlinks[0].address == "https://example.invalid/rapport"


def test_link_spanning_a_page_break_keeps_edits_on_their_own_pages():
    doc = Document()
    p = doc.add_paragraph()
    _link(p, "Partie", "rapport")
    run = p.hyperlinks[0].runs[0]
    run.add_break(WD_BREAK.PAGE)
    run.add_text("Suite")
    raw, (first, second) = _open(doc)
    raw, blocks = process(raw, [
        {"id": first["id"], "text": "Partie I"}, {"id": second["id"], "text": "II. Suite"},
    ])
    assert [(b["page"], b["text"]) for b in blocks] == [(1, "Partie I"), (2, "II. Suite")]
    assert process(raw, []) == (raw, blocks)
    link, = Document(io.BytesIO(raw)).paragraphs[0].hyperlinks
    assert link.address == "https://example.invalid/rapport"
