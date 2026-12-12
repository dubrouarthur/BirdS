"""Native Word edits on synthetic OOXML, checked again after saving and reopening each revision."""

import io
from types import SimpleNamespace

import pytest
from docx import Document
from docx.enum.text import WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt
from PIL import Image

from birds.canvas import officemap
from birds.harness import officetools
from birds.harness.config import Config, Context
from birds.harness.office_doc import link


def _save(doc):
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _edit(data, *ops):
    updated, log = officemap.apply(data, "rapport.docx", list(ops))
    assert updated and not any(line.startswith("refused") for line in log), log
    return Document(io.BytesIO(updated))


def _replace(find, replace, **kw):
    return {"op": "replace_text", "find": find, "replace": replace, **kw}


def test_replacing_split_words_keeps_inline_picture_break_field_and_styled_suffix():
    doc = Document()
    p = doc.add_paragraph()
    a = p.add_run("Client Ac")
    a.bold = True
    b = p.add_run("me.")
    b.italic = True
    b.add_break(WD_BREAK.PAGE)
    b.add_text("Acme")
    img = io.BytesIO()
    Image.new("RGB", (20, 20), "#228855").save(img, "PNG")
    b.add_picture(img, width=Cm(1))
    b.add_text(" Acme")
    label = doc.sections[0].footer.paragraphs[0].add_run("Acme ")
    for tag in ("begin", "separate", "end"):
        fld = OxmlElement("w:fldChar")
        fld.set(qn("w:fldCharType"), tag)
        label._r.append(fld)
        if tag == "begin":
            instr = OxmlElement("w:instrText")
            instr.text = " PAGE "
            label._r.append(instr)
        if tag == "separate":
            label.add_text("1")
    changed = _edit(_save(doc), _replace("Acme", "Orion"))
    p = changed.paragraphs[0]
    assert p.text == "Client Orion.Orion Orion"
    assert p.runs[0].bold and p.runs[0].text == "Client Orion"
    assert p.runs[1].italic and p.runs[1].text == ".Orion Orion"
    assert len(changed.inline_shapes) == 1
    assert len(p._p.xpath("./w:r/w:br[@w:type='page']")) == 1
    footer = changed.sections[0].footer.paragraphs[0]
    assert footer.text == "Orion 1"
    assert footer._p.xpath(".//w:instrText/text()") == [" PAGE "]
    assert footer._p.xpath(".//w:fldChar/@w:fldCharType") == ["begin", "separate", "end"]


def test_replacing_a_word_never_joins_text_across_a_page_break():
    doc = Document()
    p = doc.add_paragraph("Ac")
    p.runs[0].add_break(WD_BREAK.PAGE)
    p.add_run("me")
    doc.add_paragraph("Acme")
    changed = _edit(_save(doc), _replace("Acme", "Orion"))
    assert [p.text for p in changed.paragraphs] == ["Acme", "Orion"]
    assert changed.paragraphs[0]._p.xpath(".//w:br/@w:type") == ["page"]


@pytest.mark.parametrize("price", ["125", "1000", "100,50", "1 000,50"])
def test_real_turns_preserve_run_styles_and_hyperlinks_in_a_table(tmp_path, price):
    doc = Document()
    table = doc.add_table(rows=1, cols=2)
    table.style = "Table Grid"
    p = table.cell(0, 0).paragraphs[0]
    p.add_run("Prix ").italic = True
    amount = p.add_run("100")
    amount.bold, amount.font.size = True, Pt(13)
    p.add_run(" € HT").underline = True
    link(table.cell(0, 1).paragraphs[0], "https://example.org/details", "Détails 2025")
    first = tmp_path / "rapport.docx"
    original = _save(doc)
    first.write_bytes(original)

    def revise(op):
        ctx = Context(config=Config(workspace=tmp_path, audit_file=None), http=None, lang="fr")
        ctx.agent_first = True
        officetools.edit(None, {"path": first.name, "operations": [op]}, SimpleNamespace(lang="fr", flagged=False), ctx)
        assert not ctx.office_reports[0]["report"]["refused"]
        return tmp_path / ctx.files[0]

    second = revise({"op": "set_text", "id": "t1.r1.c1", "text": f"Prix {price} € HT"})
    third = revise(_replace("2025", "2026", id="t1.r1.c2"))
    assert second.name == "rapport-v2.docx" and third.name == "rapport-v3.docx"
    assert first.read_bytes() == original
    for path, year in [(second, "2025"), (third, "2026")]:
        table = Document(path).tables[0]
        assert table.style.name == "Table Grid"
        a, b, c = table.cell(0, 0).paragraphs[0].runs
        assert a.text == "Prix " and a.italic
        assert b.text == price and b.bold and b.font.size.pt == 13
        assert c.text == " € HT" and c.underline
        label = table.cell(0, 1).paragraphs[0].hyperlinks[0]
        assert label.text == f"Détails {year}" and label.url == "https://example.org/details"


def test_first_even_and_table_headers_are_mapped_and_revised_once_without_unlinking():
    doc = Document()
    doc.settings.odd_and_even_pages_header_footer = True
    sec = doc.sections[0]
    sec.different_first_page_header_footer = True
    sec.header.paragraphs[0].text = "Acme"
    sec.first_page_header.paragraphs[0].text = "Acme couverture"
    sec.even_page_footer.paragraphs[0].text = "Acme verso"
    t = sec.even_page_header.add_table(rows=1, cols=2, width=Cm(10))
    t.cell(0, 0).text = "Acme"
    t.cell(0, 1).paragraphs[0].add_run("Acme Est").bold = True
    doc.add_section()
    original = _save(doc)
    outline = officemap.outline(original, "rapport.docx")["text"]
    assert "[hdr1.p1] header: Acme" in outline
    assert "[hdr1.first.p1] header: Acme couverture" in outline
    assert "[ftr1.even.p1] footer: Acme verso" in outline
    assert "[hdr1.even.t1.p2] header: Acme Est" in outline
    assert "hdr2." not in outline
    v2, log = officemap.apply(original, "rapport.docx", [_replace("Acme", "Acme SA")])
    assert "5 replacement(s)" in log[0]
    assert officemap.report(original, v2, "rapport.docx", log)["counts"]["changed"] == 5
    v3 = _edit(v2, _replace("Est", "Ouest", id="hdr1.even.t1.p2"),
               {"op": "set_text", "id": "ftr1.even.p1", "text": "Page paire"})
    first, following = v3.sections
    assert first.header.paragraphs[0].text == "Acme SA"
    assert first.first_page_header.paragraphs[0].text == "Acme SA couverture"
    assert first.even_page_footer.paragraphs[0].text == "Page paire"
    p = first.even_page_header.tables[0].cell(0, 1).paragraphs[0]
    assert p.text == "Acme SA Ouest" and p.runs[0].bold
    assert following.first_page_header.is_linked_to_previous and following.even_page_footer.is_linked_to_previous


@pytest.mark.parametrize(("find", "replace"), [("AC", "ACME"), ("AC", ""), ("AC", " Nord\tEst\n ")])
def test_adjacent_occurrences_and_literal_whitespace_survive_a_round_trip(find, replace):
    doc = Document()
    p = doc.add_paragraph("ACAC A")
    p.add_run("C / AC").italic = True
    expected = p.text.replace(find, replace)
    new = _edit(_save(doc), _replace(find, replace))
    assert new.paragraphs[0].text == expected
    assert new.paragraphs[0].runs[-1].italic
