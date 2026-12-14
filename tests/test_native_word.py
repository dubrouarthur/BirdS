"""The native Word editor edits only the chosen blocks of the original file."""

import base64
import io
import zipfile

import pytest
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor, Twips
from lxml import etree as ET
from PIL import Image

from birds.canvas import birddoc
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


def test_imported_blank_table_cells_remain_addressable_and_keep_their_run_format():
    doc = Document()
    table = doc.add_table(rows=2, cols=3)
    for cell, label in zip(table.rows[0].cells, ("Site", "Ventes", "Note"), strict=True):
        cell.text = label
    table.cell(1, 0).text = "Lyon"
    table.cell(1, 1).text = ""  # python-docx emits an empty w:r, without a w:t
    p = table.cell(1, 2).paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    run = p.add_run()
    run.bold = True
    run.font.name = "Georgia"
    run.font.color.rgb = RGBColor.from_string("176056")
    raw = saved(doc)
    source, blocks = process(raw, [])
    assert source == raw and len(blocks) == 6
    assert [b["text"] for b in blocks[-2:]] == ["", ""]
    assert blocks[-1]["bold"] and blocks[-1]["font"] == "Georgia" and blocks[-1]["color"] == "#176056"
    assert process(raw, [{"id": blocks[-1]["id"], "text": ""}])[0] == raw
    for amount, note in (("1 200 €", "Validé"), ("1 500 €", "Revu")):
        source, blocks = process(source, [{"id": blocks[-2]["id"], "text": amount},
                                          {"id": blocks[-1]["id"], "text": note}])
        assert process(source, []) == (source, blocks)
        reopened = Document(io.BytesIO(source)).tables[0]
        assert [c.text for c in reopened.rows[1].cells] == ["Lyon", amount, note]
        para = reopened.cell(1, 2).paragraphs[0]
        assert para.alignment == WD_ALIGN_PARAGRAPH.RIGHT
        (only,) = para.runs
        assert only.bold and only.font.name == "Georgia" and str(only.font.color.rgb) == "176056"


def test_blank_run_detection_skips_hidden_content_fields_and_nontext_elements():
    doc = Document()
    row = doc.add_table(rows=1, cols=5).rows[0]
    row.cells[0].text = ""
    row.cells[1].paragraphs[0].add_run().font.hidden = True
    row.cells[2].paragraphs[0].add_run("Invisible").font.hidden = True
    row.cells[3].paragraphs[0]._p.append(OxmlElement("w:fldSimple"))
    row.cells[4].paragraphs[0].add_run()._r.append(OxmlElement("w:sym"))
    raw = saved(doc)
    _, blocks = process(raw, [])
    assert [(b["cell"]["col"], b["text"]) for b in blocks] == [(0, "")]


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


def test_runs_expose_explicit_character_formatting_in_javascript_offsets():
    doc = Document()
    p = doc.add_paragraph("🌊 ")
    p.add_run("ab").bold = True
    p.add_run("c").bold = True
    end = p.add_run("é")
    end.italic = False
    end.font.color.rgb = RGBColor.from_string("8A5302")
    doc.add_paragraph("Sans style")
    busy = doc.add_paragraph()
    for i in range(510):
        busy.add_run("A").italic = i % 2 == 0
    raw = saved(doc)
    _, (styled, plain, clipped) = process(raw, [])
    assert styled["runs"] == [
        {"start": 3, "end": 6, "bold": True},
        {"start": 6, "end": 7, "italic": False, "color": "#8A5302"},
    ]
    assert "runs" not in plain and len(clipped["runs"]) == 500
    # A range already formatted as requested must not split runs or drop source metadata.
    assert process(raw, [{"id": styled["id"], "inline": [{"start": 4, "end": 6, "bold": True}]}])[0] == raw


def test_overlapping_selections_after_replacing_text_survive_the_api_and_reopen():
    from birds.web import native_office
    from birds.web.office_edit import NativeBody
    from birds.web.settings import Settings

    doc = Document()
    doc.add_paragraph("Old")
    settings = Settings(rate_limit=0, demo_delay=0)
    body = NativeBody(name="Exemple.docx", data=base64.b64encode(saved(doc)).decode(), runner_ask=True)
    source = native_office.apply(body, settings)
    text = "A😀B\nC\tD"
    edits = [{"id": source["blocks"][0]["id"], "text": text, "bold": True, "inline": [
        {"start": 1, "end": 6, "color": "#abcdef"},
        {"start": 3, "end": 7, "italic": True},
        {"start": 5, "end": 8, "bold": False, "size": 16.5},
        {"start": 3, "end": 4, "color": "#345678"},
    ]}, {"id": "new:footer", "text": "Ajout", "inline": [{"start": 1, "end": 4, "bold": True}]}]
    request = body.model_copy(update={"edits": edits, "sha256": source["sha256"]})
    result = native_office.apply(request, settings)
    out = base64.b64decode(result["data"])
    first, added = result["blocks"]
    assert first["text"] == text == Document(io.BytesIO(out)).paragraphs[0].text
    assert first["runs"] == [
        {"start": 0, "end": 1, "bold": True},
        {"start": 1, "end": 3, "bold": True, "color": "#ABCDEF"},
        {"start": 3, "end": 4, "bold": True, "color": "#345678", "italic": True},
        {"start": 4, "end": 5, "bold": True, "color": "#ABCDEF", "italic": True},
        {"start": 5, "end": 6, "bold": False, "color": "#ABCDEF", "italic": True, "size": 16.5},
        {"start": 6, "end": 7, "bold": False, "italic": True, "size": 16.5},
        {"start": 7, "end": 8, "bold": False, "size": 16.5},
    ]
    assert "bold" not in first
    assert added["runs"] == [{"start": 1, "end": 4, "bold": True}]
    assert process(out, [])[1] == result["blocks"]


def test_selection_crossing_an_image_and_link_never_duplicates_media_or_notes():
    doc = Document()
    p = doc.add_paragraph()
    r = p.add_run("A B")
    r.underline = True
    r.add_picture(picture())
    r.add_text("CD")
    note = OxmlElement("w:footnoteReference")
    note.set(qn("w:id"), "2")
    r._r.append(note)
    link = OxmlElement("w:hyperlink")
    link.set(qn("r:id"), doc.part.relate_to("https://example.org/", RT.HYPERLINK, is_external=True))
    link.append(p.add_run("EF")._r)
    p._p.append(link)
    raw = saved(doc)
    _, (block,) = process(raw, [])
    patch = {"start": 1, "end": 6, "bold": True}
    out, (fresh,) = process(raw, [{"id": block["id"], "inline": [patch]}])
    assert fresh["text"] == "A BCDEF" and "underline" not in fresh
    assert fresh["runs"] == [
        {"start": 0, "end": 1, "underline": True},
        {"start": 1, "end": 5, "bold": True, "underline": True},
        {"start": 5, "end": 6, "bold": True},
    ]
    opened = Document(io.BytesIO(out))
    assert len(opened.inline_shapes) == 1
    assert fresh["imageCount"] == 1 and fresh["thumbnail"] == block["thumbnail"]
    assert all(r.underline for r in opened.paragraphs[0].runs)
    citation = opened.paragraphs[0].hyperlinks[0]
    assert citation.address == "https://example.org/"
    assert [(r.text, r.bold) for r in citation.runs] == [("E", True), ("F", None)]
    before, after = parts(raw), parts(out)
    assert [k for k in before if before[k] != after[k]] == ["word/document.xml"]
    assert after["word/document.xml"].count(b"<w:footnoteReference") == 1
    assert b'xml:space="preserve"> B</w:t>' in after["word/document.xml"]


def test_both_sides_of_a_hard_break_in_one_run_are_independently_styled():
    doc = Document()
    r = doc.add_paragraph().add_run("AB")
    r.add_break(WD_BREAK.PAGE)
    r.add_text("CD")
    raw = saved(doc)
    _, (one, two) = process(raw, [])
    out, (a, b) = process(raw, [
        {"id": one["id"], "inline": [{"start": 1, "end": 2, "bold": True}]},
        {"id": two["id"], "text": "XYZ", "italic": True, "inline": [{"start": 1, "end": 2, "size": 21}]},
    ])
    assert (a["page"], a["text"], b["page"], b["text"]) == (1, "AB", 2, "XYZ")
    assert a["runs"] == [{"start": 1, "end": 2, "bold": True}]
    assert b["italic"] and not any("bold" in s for s in b["runs"])
    assert b["runs"][1] == {"start": 1, "end": 2, "italic": True, "size": 21}
    assert parts(out)["word/document.xml"].count(b'w:type="page"') == 1


@pytest.mark.parametrize("theme,kicker,accent", [
    ("corporate", "Union européenne", None),
    ("forest", "", "#6d38d5"),
])
def test_bird_word_cover_and_table_keep_their_own_palette_after_edit(tmp_path, monkeypatch, theme, kicker, accent):
    monkeypatch.setattr(birddoc, "WORD_LAYOUT", 1)
    doc = birddoc.Doc("La CSRD en Europe", "Calendrier", theme=theme, accent=accent, folder=str(tmp_path))
    doc.cover(kicker, facts=[("Période", "2026")])
    doc.table(["Entreprise", "Année"], [["Lyon", "2026"], ["Paris", "2027"]], widths=[7, 3])
    with open(doc.save(), "rb") as f:
        original = f.read()
    untouched, blocks = process(original, [])
    assert untouched == original
    expected = {"fill": "#" + doc.c["dark"], "accent": "#" + doc.c["accent"]}
    cover = [("La CSRD en Europe", "title"), ("Calendrier", "subtitle")]
    if kicker:
        cover.insert(0, (kicker.upper(), "kicker"))
    assert [(b["text"], b["cover"]) for b in blocks if "cover" in b] == [
        (text, {**expected, "part": part}) for text, part in cover]
    title = next(b for b in blocks if b["text"] == "La CSRD en Europe")
    assert title["color"] == "#FFFFFF"
    cells = [b["cell"] for b in blocks if "cell" in b]
    assert cells[0]["widths"] == pytest.approx([0.7, 0.3], abs=0.0001)
    assert all("widths" not in cell for cell in cells[1:])
    assert [cell.get("fill") for cell in cells] == ["#" + doc.c["head"]] * 2 + [None] * 2 + ["#" + doc.c["tint"]] * 2
    out, fresh = process(original, [{"id": title["id"], "text": "Calendrier de la CSRD"}])
    assert process(out, [])[1] == fresh
    assert [b.get("cover") for b in fresh] == [b.get("cover") for b in blocks]
    assert [b["cell"] for b in fresh if "cell" in b] == cells
    reopened = Document(io.BytesIO(out))
    assert reopened.paragraphs[1].text == "Calendrier de la CSRD"
    assert len(reopened.paragraphs[0]._p.findall(".//" + qn("wp:anchor"))) == 2


def test_bird_cover_without_anchored_shapes_does_not_get_a_synthetic_band():
    doc = birddoc.Doc("Rapport", "Synthèse")
    doc.cover("Données", summary="Le calendrier de publication.")
    assert not any("cover" in b for b in process(saved(doc.doc), [])[1])


def test_word_does_not_treat_an_invalid_anchor_fill_as_a_css_color(monkeypatch):
    monkeypatch.setattr(birddoc, "WORD_LAYOUT", 1)
    doc = birddoc.Doc("Rapport")
    doc.cover("Europe")
    doc.doc.paragraphs[0]._p.find(".//" + qn("a:srgbClr")).set("val", "001122;background:url(x)")
    _, blocks = process(saved(doc.doc), [])
    assert blocks[1]["text"] == "Rapport"
    assert not any("cover" in b for b in blocks)


def test_word_cell_metadata_is_safe_and_does_not_repeat_the_whole_grid():
    doc = Document()
    first = doc.add_table(rows=1, cols=1).cell(0, 0)
    first.text = "Titre"
    first._tc.tcPr.append(ET.Element(qn("w:shd"), {qn("w:fill"): "1a0bCd"}))
    table = doc.add_table(rows=1, cols=3)
    table.columns[0].width = Twips(2000)
    table.columns[1].width = Twips(3000)
    table.columns[2].width = Twips(5000)
    for cell, fill in zip(table.rows[0].cells, ("auto", "ff0", "00ff00;background:url(x)"), strict=True):
        cell._tc.tcPr.append(ET.Element(qn("w:shd"), {qn("w:fill"): fill}))
    table.cell(0, 0).add_paragraph("Deuxième")
    _, blocks = process(saved(doc), [])
    assert blocks[0]["cell"]["fill"] == "#1A0BCD"
    assert blocks[1]["cell"]["widths"] == [0.2, 0.3, 0.5]
    assert all("fill" not in b["cell"] for b in blocks[1:])
    assert all("widths" not in b["cell"] for b in blocks[2:])
    table._tbl.tblGrid.gridCol_lst[1].set(qn("w:w"), "0")
    assert all("widths" not in b["cell"] for b in process(saved(doc), [])[1])


def test_cell_grid_coordinates_include_horizontal_merges_and_multiple_paragraphs():
    doc = Document()
    doc.add_paragraph("Titre")
    table = doc.add_table(rows=2, cols=3)
    merged = table.cell(0, 0).merge(table.cell(0, 1))
    merged.text = "En-tête"
    merged.add_paragraph("Sous-titre")
    table.cell(0, 2).text = "Total"
    table.cell(1, 1).text = "Valeur"
    doc.add_table(rows=1, cols=1).cell(0, 0).text = "Second tableau"
    raw = saved(doc)
    _, blocks = process(raw, [])
    by_text = {b["text"]: b for b in blocks}
    assert "cell" not in by_text["Titre"]
    for text in ("En-tête", "Sous-titre"):
        assert by_text[text]["cell"] == {"table": 0, "row": 0, "col": 0, "span": 2}
    assert by_text["Total"]["cell"] == {"table": 0, "row": 0, "col": 2, "span": 1}
    assert by_text["Valeur"]["cell"] == {"table": 0, "row": 1, "col": 1, "span": 1}
    assert by_text["Second tableau"]["cell"] == {"table": 1, "row": 0, "col": 0, "span": 1}
    span = {"start": 0, "end": 2, "bold": True}
    out, updated = process(raw, [{"id": by_text["Sous-titre"]["id"], "inline": [span]}])
    assert [b.get("cell") for b in updated] == [b.get("cell") for b in blocks]
    assert next(b for b in updated if b["text"] == "Sous-titre")["runs"] == [span]
    assert Document(io.BytesIO(out)).tables[0].cell(0, 1).text == "En-tête\nSous-titre"


def test_invalid_or_unbounded_inline_ranges_are_rejected():
    doc = Document()
    doc.add_paragraph("😀X")
    raw = saved(doc)
    _, (block,) = process(raw, [])
    patch = {"start": 0, "end": 2, "bold": True}
    for bad in (None, {}, [None], [patch] * 501, [{"start": 0, "end": 2}],
                *[[{**patch, **extra}] for extra in (
                    {"start": -1}, {"start": 1}, {"end": 1}, {"end": 4}, {"start": 2},
                    {"start": False}, {"end": 2.0}, {"size": 10.25}, {"color": "white"},
                    {"italic": 1}, {"bold": None}, {"rank": 0}, {"after": "abc"},
                )]):
        with pytest.raises(ValueError):
            process(raw, [{"id": block["id"], "inline": bad}])
    with pytest.raises(ValueError):
        process(raw, [{"id": block["id"], "text": "", "inline": [patch]}])


@pytest.mark.parametrize(("family", "factor"), [
    ("Arial", 1), ("Aptos", 1.15), ("Calibri", 1.5), ("Georgia", 2), ("Times New Roman", 1), ("Verdana", 1.5),
])
def test_word_paragraph_font_and_spacing_survive_text_and_range_edits(family, factor):
    doc = Document()
    p = doc.add_paragraph()
    p.paragraph_format.line_spacing = Pt(19)
    p.paragraph_format.space_before = Pt(7)
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.left_indent = Pt(12)
    p.add_run("Deux ").font.name = "Arial"
    r = p.add_run("polices")
    r.font.name = "Georgia"
    fonts = r._r.rPr.rFonts
    for attr in ("asciiTheme", "hAnsiTheme"):
        fonts.set(qn("w:" + attr), "majorHAnsi")
    fonts.set(qn("w:eastAsia"), "Yu Gothic")
    fonts.set(qn("w:cs"), "Tahoma")
    raw = saved(doc)
    _, (original,) = process(raw, [])
    assert "spacing" not in original and "font" not in original
    edit = {"id": original["id"], "font": family, "spacing": factor,
            "inline": [{"start": 1, "end": 7, "underline": True}]}
    out, (updated,) = process(raw, [edit])
    assert updated["font"] == family and updated["spacing"] == factor
    assert updated["runs"] == edit["inline"]
    assert process(out, [])[1] == [updated]
    assert process(out, [{"id": updated["id"], "font": family, "spacing": factor}])[0] == out
    p = Document(io.BytesIO(out)).paragraphs[0]
    assert p.text == "Deux polices" and all(r.font.name == family for r in p.runs)
    prop = p.paragraph_format
    assert prop.line_spacing == factor and prop.left_indent == Pt(12)
    assert (prop.space_before, prop.space_after) == (Pt(7), Pt(4))
    for run in p.runs:
        attrs = run._r.rPr.rFonts.attrib
        assert attrs[qn("w:hAnsi")] == family and qn("w:asciiTheme") not in attrs and qn("w:hAnsiTheme") not in attrs
    last = p.runs[-1]._r.rPr.rFonts
    assert (last.get(qn("w:eastAsia")), last.get(qn("w:cs"))) == ("Yu Gothic", "Tahoma")


def test_word_inherited_spacing_and_font_and_unknown_styles_stay_native():
    doc = Document()
    doc.styles["Normal"].font.name = "Georgia"
    doc.styles["Normal"].paragraph_format.line_spacing = 1.5
    doc.add_paragraph("Hérité").paragraph_format.space_before = Pt(6)
    mixed = doc.add_paragraph("A")
    mixed.add_run("B").font.name = "Arial"
    p = doc.add_paragraph("Personnalisé")
    p.runs[0].font.name = "Arial;background:url(x)"
    p.paragraph_format.line_spacing = Pt(18)  # 360 twips, absolute, never a 1.5 multiplier
    raw = saved(doc)
    _, (base, mixed, custom) = process(raw, [])
    assert base["font"] == "Georgia" and base["spacing"] == 1.5
    assert "font" not in mixed
    assert "spacing" not in custom and "font" not in custom and "background" not in str(custom)
    out, fresh = process(raw, [
        {"id": custom["id"], "bold": True},
        {"id": "new:paragraph", "text": "Suite", "font": "Aptos", "spacing": 2, "align": "right"},
    ])
    opened = Document(io.BytesIO(out))
    assert opened.paragraphs[2].runs[0].font.name == "Arial;background:url(x)"
    assert opened.paragraphs[2].paragraph_format.line_spacing == Pt(18)
    assert fresh[-1]["font"] == "Aptos" and fresh[-1]["spacing"] == 2
    assert opened.paragraphs[-1].alignment == WD_ALIGN_PARAGRAPH.RIGHT
    assert process(out, [])[1] == fresh


def test_word_font_and_spacing_are_validated_as_block_options_only():
    doc = Document()
    doc.add_paragraph("Texte")
    raw = saved(doc)
    _, (block,) = process(raw, [])
    for invalid in ({"font": "Arial, serif"}, {"font": 1}, {"font": None}, {"spacing": True}, {"spacing": "1.5"},
                    {"spacing": 1.25}, {"spacing": float("nan")}, {"inline": [{"start": 0, "end": 2, "font": "Arial"}]},
                    {"inline": [{"start": 0, "end": 1, "spacing": 2}]}):
        with pytest.raises(ValueError):
            process(raw, [{"id": block["id"], **invalid}])


def test_chat_addresses_target_the_selected_duplicate_and_cell_after_a_native_insertion():
    from birds.canvas import officemap

    doc = Document()
    doc.add_paragraph("Même texte")
    table = doc.add_table(rows=2, cols=3)
    for cell in table._cells:
        cell.text = "Même texte"
    doc.add_page_break()
    doc.add_paragraph("Même texte")
    raw = saved(doc)
    _, blocks = process(raw, [])
    assert [(b["mapId"], b["page"]) for b in blocks if "cell" not in b] == [("p1", 1), ("p3", 2)]
    raw, blocks = process(raw, [{"id": "new:before", "after": blocks[0]["id"], "text": "Inséré"}])
    assert process(raw, [])[1] == blocks
    last = next(b for b in blocks if b["page"] == 2)
    cell = next(b for b in blocks if b.get("cell", {}).get("row") == 1 and b["cell"]["col"] == 2)
    assert last["mapId"] == "p4" and cell["mapId"] == "t1.r2.c3"
    items = {it["id"]: it for it in officemap.items_of(raw, "test.docx")[1]}
    assert items["p4"]["text"] == last["text"] == items["t1.r2"]["cells"][2] == cell["text"]
    out, _ = officemap.apply(raw, "test.docx", [
        {"op": "set_text", "id": last["mapId"], "text": "Page deux"},
        {"op": "set_text", "id": cell["mapId"], "text": "Cellule cible"},
    ])
    opened = Document(io.BytesIO(out))
    assert [p.text for p in opened.paragraphs] == ["Même texte", "Inséré", "", "Page deux"]
    assert [c.text for c in opened.tables[0]._cells] == ["Même texte"] * 5 + ["Cellule cible"]


def test_no_chat_address_for_split_linked_or_incomplete_text_or_complex_grids():
    doc = Document()
    run = doc.add_paragraph().add_run("Avant")
    run.add_break(WD_BREAK.PAGE)
    run.add_text("Après")
    p = doc.add_paragraph("Texte et ")
    link = OxmlElement("w:hyperlink")
    link.set(qn("r:id"), doc.part.relate_to("https://example.org", RT.HYPERLINK, is_external=True))
    link.append(p.add_run("lien")._r)
    p._p.append(link)
    doc.add_paragraph("Trait").runs[0]._r.append(OxmlElement("w:noBreakHyphen"))
    nested = doc.add_table(rows=1, cols=1).cell(0, 0)
    nested.text = "Externe"
    nested.add_table(rows=1, cols=1).cell(0, 0).text = "Interne"
    horizontal = doc.add_table(rows=1, cols=2)
    horizontal.cell(0, 0).merge(horizontal.cell(0, 1)).text = "Fusion"
    vertical = doc.add_table(rows=2, cols=1)
    vertical.cell(0, 0).merge(vertical.cell(1, 0)).text = "Vertical"
    shifted = doc.add_table(rows=1, cols=1)
    shifted.cell(0, 0).text = "Décalé"
    before = OxmlElement("w:gridBefore")
    before.set(qn("w:val"), "1")
    shifted.rows[0]._tr.get_or_add_trPr().append(before)
    simple = doc.add_table(rows=1, cols=2)
    simple.cell(0, 0).text = "Un"
    simple.cell(0, 0).add_paragraph("Deux")
    simple.cell(0, 1).text = "Simple"
    doc.add_paragraph("Fin")
    _, blocks = process(saved(doc), [])
    assert [(b["text"], b["mapId"]) for b in blocks if "mapId" in b] == [("Simple", "t5.r1.c2"), ("Fin", "p4")]


def test_native_paragraph_styles_align_and_create_without_overwriting_other_properties():
    doc = Document()
    p = doc.add_heading("Rapport", 2)
    p.paragraph_format.keep_together = True
    p.paragraph_format.space_after = Pt(19)
    p.runs[0].italic = True
    doc.styles["Heading 2"].paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
    doc.add_paragraph("Puces", style="List Bullet")
    doc.add_paragraph("Numéros", style="List Number")
    raw = saved(doc)
    _, (heading, bullet, number) = process(raw, [])
    assert heading["paragraphStyle"] == "heading2" and heading["align"] == "center"
    assert bullet["paragraphStyle"] == "bullet" and number["paragraphStyle"] == "number"
    assert process(raw, [{"id": heading["id"], "paragraphStyle": "heading2", "align": "center"}])[0] == raw
    out, fresh = process(raw, [
        {"id": heading["id"], "paragraphStyle": "title", "align": "justify"},
        {"id": bullet["id"], "paragraphStyle": "heading1", "align": "right"},
        {"id": number["id"], "paragraphStyle": "normal"},
        {"id": "new:one", "text": "Suite", "paragraphStyle": "heading3", "align": "center"},
    ])
    assert [(b["paragraphStyle"], b["align"]) for b in fresh] == [
        ("title", "justify"), ("heading1", "right"), ("normal", "left"), ("heading3", "center")]
    paragraphs = Document(io.BytesIO(out)).paragraphs
    assert paragraphs[0].alignment == WD_ALIGN_PARAGRAPH.JUSTIFY and paragraphs[0].style.name == "Title"
    assert paragraphs[0].paragraph_format.keep_together and paragraphs[0].paragraph_format.space_after == Pt(19)
    assert paragraphs[0].runs[0].italic and paragraphs[1].style.name == "Heading 1"
    assert paragraphs[2].style.name == "Normal" and paragraphs[3].style.name == "Heading 3"
    before, after = parts(raw), parts(out)
    assert [k for k in before if before[k] != after[k]] == ["word/document.xml"]
    assert process(out, [])[1] == fresh


def without_parts(raw, missing):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path, data in parts(raw).items():
            if path in missing:
                continue
            if path in ("word/_rels/document.xml.rels", "[Content_Types].xml"):
                root = ET.fromstring(data)
                for item in list(root):
                    if "word/" + item.get("Target", "") in missing or item.get("PartName", "").lstrip("/") in missing:
                        root.remove(item)
                data = ET.tostring(root)
            archive.writestr(path, data)
    return out.getvalue()


@pytest.mark.parametrize("keep_styles", [False, True])
def test_missing_style_or_numbering_parts_are_added_and_linked_on_demand(keep_styles):
    from birds.web import native_office

    doc = Document()
    doc.add_paragraph("Résumé")
    removed = {"word/numbering.xml"}
    if not keep_styles:
        removed.add("word/styles.xml")
    raw = without_parts(saved(doc), removed)
    _, (p,) = process(raw, [])
    assert p["paragraphStyle"] == "normal" and p["align"] == "left"
    edits = [{"id": p["id"], "paragraphStyle": "heading1"}]
    for i, kind in enumerate(("bullet", "number", "number", "title", "heading2", "heading3")):
        edits.append({"id": f"new:{i}", "text": f"Texte {i}", "paragraphStyle": kind})
    out, fresh = process(raw, edits)
    native_office._check_package(out, "docx")
    assert [b["paragraphStyle"] for b in fresh] == [e["paragraphStyle"] for e in edits]
    assert process(out, [])[1] == fresh
    package = parts(out)
    assert all(name in package for name in removed)
    if keep_styles:
        assert package["word/styles.xml"] == parts(raw)["word/styles.xml"]
    num = ET.fromstring(package["word/numbering.xml"])
    assert {el.get(qn("w:val")) for el in num.iter(qn("w:numFmt"))} == {"bullet", "decimal"}
    assert len(list(num.iter(qn("w:num")))) == 2
    reopened = Document(io.BytesIO(out))
    assert [p.style.style_id for p in reopened.paragraphs] == [
        "Heading1", "ListBullet", "ListNumber", "ListNumber", "Title", "Heading2", "Heading3"]
    assert reopened.part.numbering_part is not None


def test_direct_numbering_is_read_and_removed_on_paragraph_style_change():
    doc = Document()
    p = doc.add_paragraph("Détail")
    p.paragraph_format.left_indent = Pt(24)
    num = p._p.get_or_add_pPr().get_or_add_numPr()
    num.get_or_add_numId().val = 1
    raw = saved(doc)
    _, (block,) = process(raw, [])
    assert block["paragraphStyle"] == "bullet"
    out, (updated,) = process(raw, [{"id": block["id"], "paragraphStyle": "number"}])
    assert updated["paragraphStyle"] == "number"
    p = Document(io.BytesIO(out)).paragraphs[0]
    assert p.style.style_id == "ListNumber" and p.paragraph_format.left_indent == Pt(24)
    assert p._p.pPr.numPr is None


def test_dangling_style_reference_can_be_repaired_without_rewriting_the_paragraph():
    doc = Document()
    doc.add_heading("Titre existant", 1)
    raw = without_parts(saved(doc), {"word/styles.xml"})
    _, (heading,) = process(raw, [])
    out, (fresh,) = process(raw, [{"id": heading["id"], "paragraphStyle": "heading1"}])
    assert fresh["paragraphStyle"] == "heading1"
    assert Document(io.BytesIO(out)).paragraphs[0].style.style_id == "Heading1"
    assert ET.tostring(ET.fromstring(parts(raw)["word/document.xml"])) == ET.tostring(
        ET.fromstring(parts(out)["word/document.xml"]))


def test_conflicting_or_unsafe_paragraph_changes_fail_closed():
    doc = Document()
    run = doc.add_paragraph().add_run("A")
    run.add_break(WD_BREAK.PAGE)
    run.add_text("B")
    tracked = doc.add_paragraph("Suivi")
    tracked._p.get_or_add_pPr().append(OxmlElement("w:pPrChange"))
    raw = saved(doc)
    _, (one, two, reviewed) = process(raw, [])
    for bad in ({"align": "both"}, {"align": False}, {"paragraphStyle": "Other"}, {"paragraphStyle": []}):
        with pytest.raises(ValueError):
            process(raw, [{"id": one["id"], **bad}])
    with pytest.raises(ValueError):
        process(raw, [{"id": reviewed["id"], "align": "center"}])
    with pytest.raises(ValueError):
        process(raw, [{"id": one["id"], "align": "center"}, {"id": two["id"], "align": "right"}])
    out, changed = process(raw, [{"id": two["id"], "align": "center"}])
    assert [b["align"] for b in changed] == ["center", "center", "left"]
    assert b"w:pPrChange" in parts(out)["word/document.xml"]


def test_native_table_is_editable_after_saving_and_has_one_transient_focus_target(docx):
    from birds.web import native_office
    from birds.web.office_edit import NativeBody
    from birds.web.settings import Settings

    settings = Settings(rate_limit=0, demo_delay=0)

    def apply(raw, edits=None, sha=None):
        body = NativeBody(name="Bilan.docx", data=base64.b64encode(raw).decode(), runner_ask=True,
                          edits=edits or [], sha256=sha)
        return native_office.apply(body, settings)

    source = apply(docx)
    title = source["blocks"][0]["id"]
    key = "new:708d521e-3cda-428c-8386-d6b21970fe86"
    first = apply(docx, [
        {"id": key, "kind": "table", "rows": 3, "cols": 2, "after": title},
        {"id": "new:caption", "after": title, "text": "Sources", "italic": True},
        {"id": title, "text": "Bilan", "align": "center"},
        {"id": source["blocks"][2]["id"], "text": "Paris"},
    ], source["sha256"])
    fresh = first["blocks"]
    assert fresh[0]["text"] == "Bilan" and fresh[0]["align"] == "center"
    assert [b["id"] for b in fresh if b.get("insertedBy") == key] == [fresh[1]["id"]]
    cells = fresh[1:7]
    assert all(b["kind"] == "text" and not b["text"] and b["page"] == 1 for b in cells)
    assert [b["cell"] for b in cells] == [
        {"table": 0, "row": r, "col": c, "span": 1, **({"fill": "#EDF3F9"} if r == 0 else {})}
        for r in range(3) for c in range(2)]
    assert fresh[7]["text"] == "Sources" and fresh[7]["italic"]
    raw = base64.b64decode(first["data"])
    assert key.encode() not in parts(raw)["word/document.xml"]
    reopened = apply(raw)
    assert reopened["blocks"] == [{k: v for k, v in b.items() if k != "insertedBy"} for b in fresh]
    values = ["Ville", "Revenus", "Lyon", "40 €", "Paris", "80 €"]
    edits = [{"id": b["id"], "text": value, "bold": b["cell"]["row"] == 0}
             for b, value in zip(cells, values, strict=True)]
    second = apply(raw, edits, first["sha256"])
    out = base64.b64decode(second["data"])
    assert process(out, [])[1] == second["blocks"]
    doc = Document(io.BytesIO(out))
    assert len(doc.tables) == 2 and len(doc.inline_shapes) == 1
    assert [c.text for r in doc.tables[0].rows for c in r.cells] == values
    assert doc.tables[0].cell(0, 0).paragraphs[0].runs[0].bold
    assert doc.tables[1].cell(0, 0).text == "Paris"
    before, after = parts(docx), parts(out)
    assert before.keys() == after.keys()
    assert [k for k in before if before[k] != after[k]] == ["word/document.xml"]


def test_table_borders_header_and_width_follow_the_section_and_column():
    doc = Document()
    doc.add_paragraph("Gauche")
    doc.add_section()
    doc.add_paragraph("Droite")
    for section, width in zip(doc.sections, (12001, 9900), strict=True):
        section.page_width = Twips(width)
        section.left_margin = section.right_margin = Twips(1000)
        section.gutter = Twips(100)
    columns = doc.sections[1]._sectPr.find(qn("w:cols"))
    columns.set(qn("w:num"), "2")
    columns.set(qn("w:space"), "600")
    raw = saved(doc)
    _, blocks = process(raw, [])
    out, _ = process(raw, [
        {"id": "new:a", "kind": "table", "rows": 2, "cols": 3, "after": blocks[0]["id"]},
        {"id": "new:b", "kind": "table", "rows": 2, "cols": 3},
    ])
    opened = Document(io.BytesIO(out))
    assert len(opened.sections) == 2
    for table, expected in zip(opened.tables, (9901, 3600), strict=True):
        props = table._tbl.tblPr
        preferred = props.find(qn("w:tblW"))
        assert preferred.get(qn("w:type")) == "pct" and preferred.get(qn("w:w")) == "5000"
        assert not table.autofit and len(props.find(qn("w:tblBorders"))) == 6
        widths = [c.width.twips for c in table.columns]
        assert sum(widths) == expected and max(widths) - min(widths) <= 1
        assert all([c.width.twips for c in row.cells] == widths for row in table.rows)
        header, body = table.rows
        assert header._tr.find(".//" + qn("w:tblHeader")) is not None
        assert all(c._tc.tcPr.find(qn("w:shd")) is not None for c in header.cells)
        assert all(c._tc.tcPr.find(qn("w:shd")) is None for c in body.cells)


def test_adjacent_insertions_preserve_existing_tables_and_their_media():
    doc = Document()
    doc.add_paragraph("Début")
    table = doc.add_table(rows=1, cols=2)
    cell = table.cell(0, 0).merge(table.cell(0, 1))
    cell.text = "Indépendant"
    cell.paragraphs[0].add_run().add_picture(picture())
    raw = saved(doc)
    _, (anchor, original) = process(raw, [])
    insert = {"kind": "table", "rows": 1, "cols": 1}
    out, fresh = process(raw, [
        {**insert, "id": "new:one", "after": anchor["id"]},
        {**insert, "id": "new:two", "after": anchor["id"]},
        {**insert, "id": "new:last"},
    ])
    assert [(b["cell"]["table"], b.get("insertedBy")) for b in fresh if "cell" in b] == [
        (0, "new:one"), (1, "new:two"), (2, None), (3, "new:last")]
    assert fresh[3]["thumbnail"] == original["thumbnail"] and fresh[3]["cell"]["span"] == 2
    opened = Document(io.BytesIO(out))
    assert len(opened.tables) == 4 and len(opened.inline_shapes) == 1
    assert ET.tostring(opened.tables[2]._tbl) == ET.tostring(table._tbl)
    assert opened._element.body[-1].tag == qn("w:sectPr")
    assert not any(t._tbl.getnext().tag == qn("w:tbl") for t in opened.tables)


def test_maximum_native_table_can_be_added_to_a_blank_document():
    raw = saved(Document())
    out, blocks = process(raw, [{"id": "new:blank", "kind": "table", "rows": 12, "cols": 8}])
    assert len(blocks) == 96 and len({b["id"] for b in blocks}) == 96
    assert blocks[0]["insertedBy"] == "new:blank"
    assert blocks[-1]["cell"] == {"table": 0, "row": 11, "col": 7, "span": 1}
    out, _ = process(out, [{"id": blocks[-1]["id"], "text": "Dernière cellule"}])
    assert Document(io.BytesIO(out)).tables[0].cell(11, 7).text == "Dernière cellule"


def test_new_table_validation_forbids_nesting_stale_anchors_and_unbounded_insertions(docx):
    _, blocks = process(docx, [])
    table = {"id": "new:test", "kind": "table", "rows": 2, "cols": 3}
    for bad in ({"rows": True}, {"cols": False}, {"rows": 3.0}, {"cols": "2"},
                {"rows": 0}, {"cols": -1}, {"rows": 13}, {"cols": 9}, {"rows": None}, {"cols": None},
                {"after": None}, {"after": "unknown"}, {"after": blocks[2]["id"]},
                {"text": "not allowed"}, {"id": blocks[0]["id"]}, {"id": "new:"}, {"id": "new:a b"},
                {"rank": 0}, {"bold": True}, {"inline": []}, {"kind": "object"}):
        with pytest.raises(ValueError):
            process(docx, [{**table, **bad}])
    with pytest.raises(ValueError):
        process(docx, [table, table])
    with pytest.raises(ValueError, match="too many Word paragraphs"):
        process(docx, [{**table, "rows": 12, "cols": 8, "id": f"new:{i}"} for i in range(53)])
