"""The native Word editor edits only the chosen blocks of the original file."""

import base64
import io
import zipfile

import pytest
from docx import Document
from docx.enum.text import WD_BREAK
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor
from PIL import Image

from birds.harness import doccode
from birds.web.native_word import process


def saved(doc):
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def parts(data):
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return {name: archive.read(name) for name in archive.namelist()}


@pytest.fixture
def docx():
    doc = Document()
    doc.sections[0].header.paragraphs[0].text = "En-tête"
    doc.sections[0].footer.paragraphs[0].text = "Pied de page"
    doc.add_heading("Rapport", 1)
    p = doc.add_paragraph()
    p.add_run("Ventes à ")
    p.add_run("Lyon").bold = True
    p.add_run(" en 2025").italic = True
    pic = io.BytesIO()
    Image.new("RGB", (4, 4), "orange").save(pic, "PNG")
    p.add_run().add_picture(io.BytesIO(pic.getvalue()))
    doc.add_page_break()
    t = doc.add_table(rows=1, cols=2)
    t.cell(0, 0).text = "Lyon"
    doc.add_paragraph("Conclusion").paragraph_format.page_break_before = True
    return saved(doc)


def test_read_is_lossless_and_edits_preserve_unaddressed_runs_and_parts(docx):
    raw, blocks = process(docx, [])
    assert raw == docx
    assert [(b["text"], b["page"]) for b in blocks] == [
        ("Rapport", 1), ("Ventes à Lyon en 2025", 1), ("Lyon", 2), ("", 2), ("Conclusion", 3)]
    assert blocks[0]["style"] == "Heading1" and all(b["kind"] == "text" for b in blocks)
    assert "bold" not in blocks[1] and "italic" not in blocks[1]
    changed, fresh = process(docx, [
        {"id": blocks[1]["id"], "text": "Ventes à Paris en 2026"},
        {"id": blocks[3]["id"], "text": "25 %", "bold": True, "size": 12.5, "color": "#2b34ce"},
    ])
    before, after = parts(docx), parts(changed)
    assert before.keys() == after.keys()
    assert [k for k in before if before[k] != after[k]] == ["word/document.xml"]
    opened = Document(io.BytesIO(changed))
    runs = opened.paragraphs[1].runs
    assert runs[0].text == "Ventes à " and runs[1].bold and runs[1].text == "Paris"
    assert runs[2].text == " en 2026" and runs[2].italic and len(opened.inline_shapes) == 1
    assert opened.tables[0].cell(0, 0).text == "Lyon"
    value = opened.tables[0].cell(0, 1).paragraphs[0].runs[0]
    assert value.text == "25 %" and value.bold and value.font.size == Pt(12.5)
    assert value.font.color.rgb == RGBColor.from_string("2B34CE")
    assert fresh[3]["size"] == 12.5 and fresh[3]["color"] == "#2B34CE" and fresh[3]["bold"]
    assert process(changed, []) == (changed, fresh)
    with pytest.raises(ValueError):
        process(changed, [{"id": blocks[1]["id"], "text": "Ancienne version"}])


def test_new_paragraphs_line_breaks_and_second_edit(docx):
    _, blocks = process(docx, [])
    out, fresh = process(docx, [
        {"id": "new:one", "after": blocks[0]["id"], "text": " A\tB\nC ", "italic": True},
        {"id": "new:two", "after": blocks[0]["id"], "text": "Deuxième"},
        {"id": "new:last", "text": "Fin"},
    ])
    assert [b["text"] for b in fresh[:3]] == ["Rapport", " A\tB\nC ", "Deuxième"]
    assert fresh[-1]["text"] == "Fin" and fresh[-1]["page"] == 3
    opened = Document(io.BytesIO(out))
    assert opened.paragraphs[1].text == " A\tB\nC "
    assert opened._element.body[-1].tag == qn("w:sectPr")
    out, fresh = process(out, [{"id": fresh[1]["id"], "text": "Suite", "italic": False}])
    assert fresh[1]["text"] == "Suite" and not fresh[1]["italic"]
    assert Document(io.BytesIO(out)).paragraphs[1].text == "Suite"


def test_field_results_and_explicit_breaks_survive():
    doc = Document()
    run = doc.add_paragraph().add_run("Avant")
    run.add_break(WD_BREAK.PAGE)
    run.add_text("Après")
    field = doc.add_paragraph().add_run()
    node = OxmlElement("w:fldSimple")
    node.set(qn("w:instr"), "PAGE")
    field._r.addnext(node)
    doc.add_paragraph("Fin")
    raw = saved(doc)
    _, blocks = process(raw, [])
    assert [(b["page"], b["text"]) for b in blocks] == [(1, "Avant"), (2, "Après"), (2, "Fin")]
    out, fresh = process(raw, [{"id": blocks[1]["id"], "text": "Page deux"}])
    assert [b["text"] for b in fresh] == ["Avant", "Page deux", "Fin"]
    xml = parts(out)["word/document.xml"]
    assert b'w:type="page"' in xml and b'w:instr="PAGE"' in xml


def test_edit_invalidates_only_bird_script_and_noop_keeps_it(docx):
    original = doccode.embed(docx, "never execute this", {"fp": doccode.fingerprint(docx)}, "docx")
    _, blocks = process(original, [])
    assert process(original, [{"id": blocks[0]["id"], "text": "Rapport"}])[0] == original
    assert process(original, [{"id": blocks[3]["id"], "text": ""}])[0] == original
    changed, _ = process(original, [{"id": blocks[0]["id"], "text": "Rapport modifié"}])
    package = parts(changed)
    assert doccode.embedded(changed) is None and doccode.PART not in package
    for name in ("word/_rels/document.xml.rels", "[Content_Types].xml"):
        assert b"birdDoc.xml" not in package[name]
    for name, content in parts(docx).items():
        if name.startswith("customXml/"):
            assert package[name] == content
    assert Document(io.BytesIO(changed)).paragraphs[0].text == "Rapport modifié"


@pytest.mark.parametrize("invalid", [
    {}, {"size": True}, {"size": 11.25}, {"size": float("nan")}, {"color": "white"}, {"bold": 1},
    {"italic": "false"}, {"text": "a\0b"}, {"text": "a" * 20001}, {"after": "invalid"}, {"image": "url"},
    {"id": "missing"}, {"id": "new:"}, {"id": "new:one", "text": "More", "after": "missing"},
])
def test_bad_changes_are_rejected(docx, invalid):
    _, blocks = process(docx, [])
    with pytest.raises(ValueError):
        process(docx, [{"id": blocks[0]["id"], **invalid}])


def test_no_xml_entities_or_invalid_files():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("word/document.xml", b'<!DOCTYPE document [<!ENTITY x "no">]>'
                         b'<document xmlns="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                         b'<body><p><r><t>&x;</t></r></p></body></document>')
    for raw in (b"not a DOCX", buf.getvalue()):
        with pytest.raises(ValueError):
            process(raw, [])


def picture(fmt="PNG"):
    buf = io.BytesIO()
    Image.new("RGB", (480, 300), "orange").save(buf, fmt)
    buf.seek(0)
    return buf


def test_native_reorder_moves_whole_paragraphs_inline_media_and_links():
    from birds.web import native_office
    from birds.web.office_edit import NativeBody
    from birds.web.settings import Settings

    doc = Document()
    doc.add_heading("Rapport", 1)
    p = doc.add_paragraph()
    link = OxmlElement("w:hyperlink")
    link.set(qn("r:id"), doc.part.relate_to("https://example.org/", RT.HYPERLINK, is_external=True))
    run = p.add_run("Source")
    run.bold = True
    link.append(run._r)
    p._p.append(link)
    doc.add_picture(picture())
    caption = doc.add_paragraph("Carte")
    caption.add_run().add_picture(picture("JPEG"))
    raw = saved(doc)
    settings = Settings(rate_limit=0, demo_delay=0)
    body = NativeBody(name="Carte.docx", data=base64.b64encode(raw).decode(), runner_ask=True)
    first = native_office.apply(body, settings)
    title, source, image, mixed = first["blocks"]
    assert [b["rank"] for b in first["blocks"]] == [0, 1, 2, 3]
    assert len({b["moveGroup"] for b in first["blocks"]}) == 1
    assert image["kind"] == "image" and mixed["kind"] == "text"
    for b in (image, mixed):
        assert b["imageCount"] == 1 and len(b["thumbnail"]) <= 40_000
        prefix, encoded = b["thumbnail"].split(",")
        assert prefix == "data:image/jpeg;base64"
        with Image.open(io.BytesIO(base64.b64decode(encoded, validate=True))) as thumb:
            assert thumb.format == "JPEG" and thumb.size == (320, 200)
    edits = [
        {"id": source["id"], "rank": 3},
        {"id": image["id"], "rank": 0},
        {"id": title["id"], "rank": 1},
        {"id": "new:insert", "after": image["id"], "text": "Légende"},
        {"id": mixed["id"], "rank": 2, "text": "Paris", "italic": True},
    ]
    result = native_office.apply(body.model_copy(update={"edits": edits, "sha256": first["sha256"]}), settings)
    changed = base64.b64decode(result["data"])
    assert [b["text"] for b in result["blocks"]] == ["", "Légende", "Rapport", "Paris", "Source"]
    assert [b["rank"] for b in result["blocks"]] == [0, 1, 2, 3, 4]
    assert result["blocks"] == process(changed, [])[1]
    reopened = Document(io.BytesIO(changed))
    assert len(reopened.inline_shapes) == 2
    assert reopened.paragraphs[2].style.style_id == "Heading1"
    assert reopened.paragraphs[3].runs[0].italic
    citation = reopened.paragraphs[-1].hyperlinks[0]
    assert citation.address == "https://example.org/" and citation.runs[0].bold
    before, after = parts(raw), parts(changed)
    assert before.keys() == after.keys()
    assert [k for k in before if before[k] != after[k]] == ["word/document.xml"]


def test_moves_cannot_cross_cell_table_section_or_note_boundaries():
    doc = Document()
    doc.add_paragraph("Début")
    doc.add_paragraph("Suite")
    t = doc.add_table(rows=1, cols=2)
    for i, cell in enumerate(t.rows[0].cells):
        cell.text = f"A{i}"
        cell.add_paragraph(f"B{i}")
    doc.add_paragraph("Fin")
    note = doc.add_paragraph("Note")
    ref = OxmlElement("w:footnoteReference")
    ref.set(qn("w:id"), "1")
    note.add_run()._r.append(ref)
    doc.add_paragraph("Autre")
    doc.add_section()
    doc.add_paragraph("Nouveau")
    doc.add_paragraph("Dernier")
    out = io.BytesIO(saved(doc))
    with zipfile.ZipFile(out, "a") as z:
        z.writestr("word/footnotes.xml", b'<w:footnotes xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"/>')
    raw = out.getvalue()
    _, blocks = process(raw, [])
    assert len({b["moveGroup"] for b in blocks if "moveGroup" in b}) == 4
    assert [b["text"] for b in blocks if "moveGroup" not in b] == ["Fin", "Note", "Autre"]
    with pytest.raises(ValueError):
        process(raw, [{"id": blocks[2]["id"], "rank": 1}, {"id": blocks[5]["id"], "rank": 0}])
    patches = [{"id": b["id"], "rank": 1 - b["rank"]} for b in blocks if "moveGroup" in b]
    changed, fresh = process(raw, patches)
    assert [b["text"] for b in fresh] == [
        "Suite", "Début", "B0", "A0", "B1", "A1", "Fin", "Note", "Autre", "Dernier", "Nouveau"]
    reopened = Document(io.BytesIO(changed))
    assert len(reopened.sections) == 2
    assert reopened.tables[0].cell(0, 0).text == "B0\nA0"
    assert reopened.tables[0].cell(0, 1).text == "B1\nA1"
    assert b'w:footnoteReference w:id="1"' in parts(changed)["word/document.xml"]
    assert parts(changed)["word/footnotes.xml"] == parts(raw)["word/footnotes.xml"]


def test_no_move_through_fields_revisions_bookmarks_or_page_breaks():
    doc = Document()
    doc.add_paragraph("Avant")
    for mark in ("fldSimple", "ins", "bookmarkStart", "bookmarkEnd", "commentRangeStart", "commentRangeEnd"):
        doc.add_paragraph("Ancre")._p.append(OxmlElement("w:" + mark))
        doc.add_paragraph("Après")
    doc.add_paragraph("Début de page").paragraph_format.page_break_before = True
    doc.add_paragraph("Fin").add_run().add_break(WD_BREAK.PAGE)
    doc.add_paragraph("Seul")
    raw = saved(doc)
    _, blocks = process(raw, [])
    assert blocks and all("moveGroup" not in b and "rank" not in b for b in blocks)
    with pytest.raises(ValueError):
        process(raw, [{"id": blocks[0]["id"], "rank": 0}])


def test_permutations_require_all_ranks_and_no_forged_properties():
    doc = Document()
    doc.add_paragraph("Titre")
    doc.add_picture(picture())
    raw = saved(doc)
    _, (a, b) = process(raw, [])
    first, second = {"id": a["id"], "rank": 1}, {"id": b["id"], "rank": 0}
    for edits in (
        [first], [second], [second, second], [first, {**second, "rank": 1}],
        [first, {**second, "rank": False}], [first, {**second, "rank": -1}],
        [first, {**second, "text": "Interdit"}], [first, {**second, "color": "#000000"}],
        [{**first, "moveGroup": "group"}, second], [{"id": "new:p", "text": "Test", "rank": 0}],
    ):
        with pytest.raises(ValueError):
            process(raw, edits)
    assert process(raw, [{**first, "rank": 0}, {**second, "rank": 1}])[0] == raw
    moved, _ = process(raw, [first, second])
    with pytest.raises(ValueError):
        process(moved, [first, second])


def test_thumbnail_budget_is_global_and_invalid_media_is_never_passed_through():
    doc = Document()
    for _ in range(160):
        doc.add_picture(picture())
    raw = saved(doc)
    _, blocks = process(raw, [])
    sizes = [len(b.get("thumbnail", "")) for b in blocks]
    assert 0 < sum(sizes) <= 256_000 and sizes[0] and not sizes[-1]
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        for name, payload in parts(raw).items():
            archive.writestr(name, b"<svg/>" if name.startswith("word/media/") else payload)
    original = out.getvalue()
    returned, blocks = process(original, [])
    assert returned == original and len(blocks) == 160
    assert all(b["kind"] == "image" and "thumbnail" not in b for b in blocks)
