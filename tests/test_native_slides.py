"""Round-trip checks against real native slide parts and python-pptx."""

import base64
import io
import posixpath
import random
import zipfile

import pytest
from lxml import etree as ET
from PIL import Image
from pptx import Presentation
from pptx.chart.data import ChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN
from pptx.oxml import parse_xml
from pptx.oxml.ns import nsdecls
from pptx.util import Inches, Pt

from birds.harness import deckcode
from birds.web.native_slides import process


def _bytes(p):
    buffer = io.BytesIO()
    p.save(buffer)
    return buffer.getvalue()


def _parts(data):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return {name: z.read(name) for name in z.namelist()}


@pytest.fixture(scope="module")
def deck():
    p = Presentation()
    s = p.slides.add_slide(p.slide_layouts[6])
    s.notes_slide.notes_text_frame.text = "À conserver"
    frame = s.shapes.add_textbox(Inches(1), Inches(2), Inches(5), Inches(1)).text_frame
    para = frame.paragraphs[0]
    run = para.add_run()
    run.text = "Bonjour "
    run.font.name = "Georgia"
    run.font.bold = True
    run.font.size = Pt(19)
    run.font.color.rgb = RGBColor.from_string("CC1144")
    run = para.add_run()
    run.text = "Bird"
    run.font.italic = True
    run.hyperlink.address = "https://example.org"
    frame.add_paragraph().text = "Deuxième"
    img = io.BytesIO()
    Image.new("RGB", (5, 5), "red").save(img, format="PNG")
    s.shapes.add_picture(img, Inches(1), Inches(4), Inches(1), Inches(1))
    chart = ChartData()
    chart.categories = ["A", "B"]
    chart.add_series("Mesure", (2, 3))
    s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(4), Inches(4), Inches(3), Inches(3), chart)
    s2 = p.slides.add_slide(p.slide_layouts[0])
    s2.shapes.title.text = "Titre"
    data = _bytes(p)
    return deckcode.embed(data, "print('never run')", {"fp": deckcode.fingerprint(data)})


def test_read_only_then_edit_real_part(deck):
    data, blocks = process(deck, [])
    assert data is deck and deckcode.embedded(data)
    a, photo, chart, title, *_ = blocks
    assert a["text"] == "Bonjour Bird\nDeuxième"
    assert not {"bold", "color", "size", "italic"}.intersection(a)
    assert a["runs"] == [
        {"start": 0, "end": 8, "bold": True, "size": 19, "color": "#CC1144"},
        {"start": 8, "end": 12, "italic": True},
    ]
    assert a["x"] == 0.1 and photo["kind"] == "image" and chart["kind"] == "shape"
    assert chart["label"] == "chart"
    assert photo["thumb"].startswith("data:image/jpeg;base64,")
    assert title["page"] == 2 and title["text"] == "Titre"
    out, revised = process(
        deck,
        [
            dict(id=a["id"], text="Salut Bird\nDeuxième\nFin", x=0.15),
            dict(id=photo["id"], y=0.2, w=0.15),
            dict(id=chart["id"], x=0.25),
        ],
    )
    assert revised == process(out, [])[1]
    assert deckcode.embedded(out) is None
    parts = _parts(out)
    for k, v in _parts(deck).items():
        if k not in (
            "[Content_Types].xml",
            "ppt/_rels/presentation.xml.rels",
            "customXml/birdDeck.xml",
            "ppt/slides/slide1.xml",
        ):
            assert parts[k] == v
    for part in ("[Content_Types].xml", "ppt/_rels/presentation.xml.rels"):
        assert b"birdDeck.xml" not in parts[part]
    slide = Presentation(io.BytesIO(out)).slides[0]
    box, image, graph = slide.shapes
    assert box.text == "Salut Bird\nDeuxième\nFin"
    assert box.left == Inches(1.5) and image.top == Inches(1.5) and image.width == Inches(1.5)
    assert graph.left == Inches(2.5) and graph.chart.series[0].values == (2, 3)
    assert slide.notes_slide.notes_text_frame.text == "À conserver"
    r1, r2 = box.text_frame.paragraphs[0].runs
    assert r1.text == "Salut " and r1.font.bold and r1.font.name == "Georgia"
    assert r2.text == "Bird" and r2.font.italic and r2.hyperlink.address == "https://example.org"


NEW = dict(id="new:abc-123", page=2, x=0.13, y=0.05, w=0.55, h=0.2, text="Un <deux> & trois")


def test_add_style_and_move_placeholder(deck):
    title = next(b for b in process(deck, [])[1] if b["text"] == "Titre")
    out, result = process(
        deck,
        [
            dict(id=title["id"], x=0, text="Texte de titre"),
            dict(NEW, size=24.5, bold=True, italic=False, color="#aa1122"),
        ],
    )
    item = result[-1]
    assert item["text"] == NEW["text"] and item["color"] == "#AA1122"
    assert item["page"] == 2 and item["size"] == 24.5 and item["bold"] and not item["italic"]
    slide = Presentation(io.BytesIO(out)).slides[1]
    assert slide.shapes.title.left == 0 and slide.shapes.title.text == "Texte de titre"
    assert slide.shapes[-1].text == NEW["text"]
    out, updated = process(out, [dict(id=item["id"], text="Révisé", italic=True, bold=False, size=12)])
    assert updated[-1]["text"] == "Révisé" and updated[-1]["italic"] and not updated[-1]["bold"]


def test_reordered_slides(deck):
    p = Presentation(io.BytesIO(deck))
    order = p.slides._sldIdLst
    order.insert(0, order[-1])
    data = _bytes(p)
    b = process(data, [])[1][0]
    assert b["text"] == "Titre" and b["page"] == 1
    out, _ = process(data, [dict(id=b["id"], text="Page 1")])
    assert Presentation(io.BytesIO(out)).slides[0].shapes.title.text == "Page 1"


@pytest.mark.parametrize(
    "change",
    [
        dict(x=-0.001),
        dict(x=0.9),
        dict(y=2),
        dict(y=float("nan")),
        dict(w=0),
        dict(h=float("inf")),
        dict(h=True),
        dict(text=12),
        dict(text="x" * 20001),
        dict(text="\x00"),
        dict(size=False),
        dict(size=401),
        dict(bold=1),
        dict(italic="true"),
        dict(color="#gg0000"),
        dict(color="red"),
        dict(page=2, text="x"),
        dict(id="wrong", x=0.1),
        dict(content="test"),
        dict(id="new:test", text="x"),
        dict(id="new:test2", page=0),
    ],
)
def test_invalid_edits(deck, change):
    first = process(deck, [])[1][0]
    with pytest.raises(ValueError):
        process(deck, [{"id": first["id"], **change}])


def test_invalid_targets(deck):
    a, pic, chart, *_ = process(deck, [])[1]
    for edits in (
        [dict(id=pic["id"], text="x")],
        [dict(id=chart["id"], bold=True)],
        [NEW, NEW],
        [dict(id=a["id"])],
        [dict(NEW, page=True)],
    ):
        with pytest.raises(ValueError):
            process(deck, edits)


def test_no_dtd(deck):
    parts = _parts(deck)
    key = "ppt/slides/slide1.xml"
    parts[key] = parts[key].replace(b"<p:sld ", b'<!DOCTYPE sld [<!ENTITY x "x">]><p:sld ', 1)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        for name, value in parts.items():
            z.writestr(name, value)
    with pytest.raises(ValueError, match="DTD"):
        process(buffer.getvalue(), [])


def _image_deck(image, count=1, crop=0):
    p = Presentation()
    slide = p.slides.add_slide(p.slide_layouts[6])
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    for _ in range(count):
        pic = slide.shapes.add_picture(buf, Inches(1), Inches(1), Inches(2), Inches(1))
        pic.crop_left = crop
    return _bytes(p)


def test_thumbnail_is_cropped_reencoded_and_bounded():
    source = Image.new("RGBA", (800, 400), (255, 0, 0, 255))
    source.paste((0, 0, 255, 128), (400, 0, 800, 400))
    data = _image_deck(source, crop=0.5)
    out, blocks = process(data, [])
    assert data == out
    thumb = blocks[0]["thumb"]
    assert thumb.startswith("data:image/png;base64,")
    with Image.open(io.BytesIO(base64.b64decode(thumb.split(",")[1], validate=True))) as image:
        assert image.size == (256, 256) and image.getpixel((0, 0)) == (0, 0, 255, 128)
        assert not image.getexif()


def test_repeated_thumbnails_count_toward_response_budget():
    image = Image.frombytes("RGB", (256, 256), random.Random(7).randbytes(256 * 256 * 3))
    deck = _image_deck(image, count=20)
    _, blocks = process(deck, [])
    assert len(blocks) == 20
    assert "thumb" in blocks[0] and "thumb" not in blocks[-1]
    assert sum(len(b.get("thumb", "")) for b in blocks) <= 150000


@pytest.mark.parametrize("broken", ["external", "invalid"])
def test_external_or_unreadable_picture_never_gets_a_thumbnail(deck, broken):
    parts = _parts(deck)
    if broken == "external":
        name = "ppt/slides/_rels/slide1.xml.rels"
        parts[name] = parts[name].replace(
            b'Target="../media/image1.png"', b'TargetMode="External" Target="../media/image1.png"'
        )
    else:
        parts["ppt/media/image1.png"] = b"<svg></svg>"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        for name, value in parts.items():
            archive.writestr(name, value)
    _, blocks = process(buf.getvalue(), [])
    assert "thumb" not in next(b for b in blocks if b["kind"] == "image")


def test_object_labels_and_simple_shape_fill():
    p = Presentation()
    slide = p.slides.add_slide(p.slide_layouts[6])
    for i, shape_type in enumerate([MSO_SHAPE.OVAL, MSO_SHAPE.RECTANGLE, MSO_SHAPE.ROUNDED_RECTANGLE]):
        sp = slide.shapes.add_shape(shape_type, Inches(i + 1), Inches(2), Inches(1), Inches(1))
        sp.fill.solid()
        sp.fill.fore_color.rgb = RGBColor.from_string("7B75EA")
    group = slide.shapes.add_group_shape()
    group.shapes.add_shape(MSO_SHAPE.OVAL, Inches(1), Inches(3), Inches(1), Inches(1))
    _, blocks = process(_bytes(p), [])
    assert [(b["preset"], b["fill"]) for b in blocks[:-1]] == [(k, "#7b75ea") for k in ("ellipse", "rect", "roundRect")]
    assert blocks[-1]["label"] == "group"


@pytest.fixture(scope="module")
def table_deck():
    p = Presentation()
    slide = p.slides.add_slide(p.slide_layouts[6])
    frame = slide.shapes.add_table(3, 3, Inches(1), Inches(1.5), Inches(6), Inches(3))
    table = frame.table
    table.columns[0].width, table.columns[1].width = Inches(1), Inches(3)
    table.rows[0].height, table.rows[1].height = Inches(0.5), Inches(1.5)
    table.cell(0, 0).merge(table.cell(1, 1))
    table.cell(0, 0).text = "Chiffre d’affaires"
    table.cell(0, 0).text_frame.paragraphs[0].runs[0].font.name = "Georgia"
    table.cell(2, 1).text = "À conserver"
    return _bytes(p)


def test_native_table_cells_merged_and_editable(table_deck):
    _, blocks = process(table_deck, [])
    parent, cell = blocks[:2]
    assert len(blocks) == 7 and parent["label"] == "table"
    assert cell["id"] == parent["id"] + ":r0c0" and cell["table"] == parent["id"]
    assert cell["row"] == cell["col"] == 0
    assert cell["w"] == pytest.approx(0.4) and cell["h"] == pytest.approx(2 / 7.5)
    assert cell["text"] == "Chiffre d’affaires"
    assert blocks[-1]["text"] == ""  # empty cells are also editable
    out, revised = process(
        table_deck,
        [dict(id=cell["id"], text="Ventes\n2026", bold=True, color="#AA1122"), dict(id=blocks[-1]["id"], text="17")],
    )
    assert [b["id"] for b in blocks] == [b["id"] for b in revised]
    table = Presentation(io.BytesIO(out)).slides[0].shapes[0].table
    assert table.cell(0, 0).is_merge_origin and table.cell(1, 1).is_spanned
    assert table.cell(0, 0).text == "Ventes\n2026"
    font = table.cell(0, 0).text_frame.paragraphs[0].runs[0].font
    assert font.name == "Georgia" and font.bold and str(font.color.rgb) == "AA1122"
    assert table.cell(2, 1).text == "À conserver" and table.cell(2, 2).text == "17"
    assert [c.width for c in table.columns] == [Inches(1), Inches(3), Inches(2)]
    assert [r.height for r in table.rows] == [Inches(0.5), Inches(1.5), Inches(1)]


def test_table_resize_preserves_proportions_and_ids(table_deck):
    _, blocks = process(table_deck, [])
    out, revised = process(
        table_deck, [dict(id=blocks[0]["id"], x=0.2, y=0.1, w=0.3, h=0.2), dict(id=blocks[1]["id"], text="Déplacé")]
    )
    assert revised == process(out, [])[1]
    assert [b["id"] for b in blocks] == [b["id"] for b in revised]
    assert (revised[1]["x"], revised[1]["y"], revised[1]["w"]) == pytest.approx((0.2, 0.1, 0.2))
    frame = Presentation(io.BytesIO(out)).slides[0].shapes[0]
    assert frame.left == Inches(2) and frame.top == Inches(0.75)
    assert frame.table.cell(0, 0).text == "Déplacé"
    assert [c.width for c in frame.table.columns] == [Inches(0.5), Inches(1.5), Inches(1)]
    assert [r.height for r in frame.table.rows] == [Inches(0.25), Inches(0.75), Inches(0.5)]
    assert sum(c.width for c in frame.table.columns) == frame.width
    assert sum(r.height for r in frame.table.rows) == frame.height


def test_single_cell_cannot_be_moved_or_edited_behind_merge(table_deck):
    parent, cell, *_ = process(table_deck, [])[1]
    for edit in [dict(id=cell["id"], x=0.35), dict(id=parent["id"] + ":r1c1", text="x")]:
        with pytest.raises(ValueError):
            process(table_deck, [edit])


def test_partial_link_formatting_preserves_native_structure_and_other_parts(deck):
    a = process(deck, [])[1][0]
    selection = [dict(start=9, end=11, bold=True, color="#77aacc")]
    out, revised = process(deck, [dict(id=a["id"], inline=selection)])
    parts = _parts(out)
    for key, original in _parts(deck).items():
        if key.startswith(("ppt/media/", "ppt/notesSlides/", "ppt/charts/", "ppt/slides/_rels/")):
            assert parts[key] == original
    slide = Presentation(io.BytesIO(out)).slides[0]
    assert slide.shapes[0].text == a["text"] == revised[0]["text"]
    first, before, selected, after = slide.shapes[0].text_frame.paragraphs[0].runs
    assert first.text == "Bonjour " and first.font.name == "Georgia"
    assert [r.text for r in (before, selected, after)] == ["B", "ir", "d"]
    for run in (before, selected, after):
        assert run.hyperlink.address == "https://example.org" and run.font.italic
    assert selected.font.bold and str(selected.font.color.rgb) == "77AACC"
    assert before.font.bold is None and after.font.bold is None
    assert revised == process(out, [])[1]
    assert revised[0]["runs"][2] == dict(start=9, end=11, italic=True, bold=True, color="#77AACC")


def test_utf16_overlaps_apply_to_rewritten_text_after_global_style(deck):
    text = "A🐦Bc\néZ"
    a = process(deck, [])[1][0]
    selection = [
        dict(start=1, end=4, color="#cc1122", bold=False),
        dict(start=3, end=7, size=22, italic=True),
        dict(start=3, end=4, color="#001122"),
    ]
    out, blocks = process(deck, [dict(id=a["id"], text=text, size=16, bold=True, color="#112233", inline=selection)])
    assert blocks[0]["text"] == text
    assert blocks[0]["runs"] == [
        dict(start=0, end=1, bold=True, size=16, color="#112233"),
        dict(start=1, end=3, bold=False, size=16, color="#CC1122"),
        dict(start=3, end=4, bold=False, italic=True, size=22, color="#001122"),
        dict(start=4, end=5, bold=True, italic=True, size=22, color="#112233"),
        dict(start=6, end=7, bold=True, italic=True, size=22, color="#112233"),
        dict(start=7, end=8, bold=True, size=16, color="#112233"),
    ]
    assert not {"size", "bold", "color", "italic"}.intersection(blocks[0])
    first, second = Presentation(io.BytesIO(out)).slides[0].shapes[0].text_frame.paragraphs
    assert [run.text for run in first.runs if run.text] == ["A", "🐦", "B", "c"]
    assert second.runs[0].font.size.pt == 22 and second.runs[1].font.size.pt == 16


def test_inline_new_text_box_and_merged_table_cell(table_deck):
    _, blocks = process(table_deck, [])
    merged = blocks[1]
    assert "runs" not in merged
    out, changed = process(
        table_deck,
        [
            dict(id=merged["id"], text="Ventes 2026", inline=[dict(start=7, end=11, bold=True, size=19.5)]),
            dict(NEW, page=1, text="Zone 2026", inline=[dict(start=0, end=4, italic=True)]),
        ],
    )
    table, added = Presentation(io.BytesIO(out)).slides[0].shapes
    assert table.table.cell(0, 0).is_merge_origin and table.table.cell(1, 1).is_spanned
    before, selected = table.table.cell(0, 0).text_frame.paragraphs[0].runs
    assert before.text == "Ventes " and before.font.bold is None and before.font.name == "Georgia"
    assert selected.text == "2026" and selected.font.bold and selected.font.name == "Georgia"
    assert changed[1]["runs"] == [dict(start=7, end=11, bold=True, size=19.5)]
    assert changed[-1]["runs"] == [dict(start=0, end=4, italic=True)]
    assert added.text_frame.paragraphs[0].runs[0].font.italic


def test_soft_line_breaks_keep_their_xml_and_count_one_unit():
    p = Presentation()
    slide = p.slides.add_slide(p.slide_layouts[6])
    slide.shapes.add_textbox(Inches(1), Inches(1), Inches(5), Inches(2)).text = "A🐦\vBC"
    data = _bytes(p)
    block = process(data, [])[1][0]
    assert block["text"] == "A🐦\nBC"
    out, blocks = process(data, [dict(id=block["id"], text=block["text"], inline=[dict(start=4, end=5, bold=True)])])
    assert blocks[0]["runs"] == [dict(start=4, end=5, bold=True)]
    frame = Presentation(io.BytesIO(out)).slides[0].shapes[0].text_frame
    assert frame.text == "A🐦\vBC" and len(frame.paragraphs) == 1
    assert frame.paragraphs[0].runs[1].font.bold


@pytest.mark.parametrize(
    "selection",
    [
        None,
        [],
        {},
        ["bold"],
        [{"start": 0, "end": 1}],
        [{"start": 0, "end": 1, "color": "blue"}],
        [dict(start=True, end=2, bold=True)],
        [dict(start=0, end=3.0, bold=True)],
        [dict(start=-1, end=1, bold=True)],
        [dict(start=2, end=3, bold=True)],
        [dict(start=1, end=2, bold=True)],
        [dict(start=3, end=3, bold=True)],
        [dict(start=3, end=4, bold=True)],
        [dict(start=1, end=20, bold=True)],
        [dict(start=0, end=1, italic=1)],
        [dict(start=0, end=1, bold=False, url="https://invalid.invalid")],
        [dict(start=0, end=1, size=float("inf"))],
        [dict(start=0, end=1, size=12)] * 501,
    ],
)
def test_inline_rejects_bad_formats_empty_ranges_and_half_surrogates(deck, selection):
    with pytest.raises(ValueError):
        process(deck, [dict(NEW, text="A🐦\nB", inline=selection)])


def test_exposed_ranges_are_bounded_without_truncating_native_runs():
    p = Presentation()
    slide = p.slides.add_slide(p.slide_layouts[6])
    para = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(5), Inches(2)).text_frame.paragraphs[0]
    for i in range(501):
        run = para.add_run()
        run.text = "A"
        run.font.bold = bool(i % 2)
    data = _bytes(p)
    out, blocks = process(data, [])
    assert data == out and blocks[0]["text"] == "A" * 501 and len(blocks[0]["runs"]) == 500


@pytest.mark.parametrize(
    "align,native",
    [
        ("left", PP_ALIGN.LEFT),
        ("center", PP_ALIGN.CENTER),
        ("right", PP_ALIGN.RIGHT),
        ("justify", PP_ALIGN.JUSTIFY),
    ],
)
def test_alignment_roundtrips_all_paragraphs_and_new_box(deck, align, native):
    a = process(deck, [])[1][0]
    out, revised = process(deck, [dict(id=a["id"], align=align), dict(NEW, align=align, text="A\nB")])
    assert revised == process(out, [])[1]
    assert revised[0]["align"] == revised[-1]["align"] == align
    assert revised[0]["runs"] == a["runs"]
    doc = Presentation(io.BytesIO(out))
    for frame in (doc.slides[0].shapes[0].text_frame, doc.slides[1].shapes[-1].text_frame):
        assert [p.alignment for p in frame.paragraphs] == [native, native]
    assert doc.slides[0].shapes[0].text_frame.paragraphs[0].runs[1].hyperlink.address == "https://example.org"


def test_mixed_and_inherited_alignment_survive_other_edits():
    p = Presentation()
    slide = p.slides.add_slide(p.slide_layouts[6])
    frame = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(5), Inches(3)).text_frame
    frame.text = "Titre\nSous-titre"
    frame.paragraphs[0].alignment = PP_ALIGN.CENTER
    frame.paragraphs[1].alignment = PP_ALIGN.RIGHT
    frame.paragraphs[1].level = 2
    other = slide.shapes.add_textbox(Inches(1), Inches(5), Inches(4), Inches(1))
    other.text = "Liste"
    styles = other._element.txBody.find("{*}lstStyle")
    styles.append(parse_xml(f'<a:lvl1pPr {nsdecls("a")} algn="ctr"/>'))
    data = _bytes(p)
    mixed, inherited = process(data, [])[1]
    assert "align" not in mixed and inherited["align"] == "center"
    out, changed = process(data, [dict(id=mixed["id"], text="Titre\nSous-titre\nConclusion", italic=True)])
    paras = Presentation(io.BytesIO(out)).slides[0].shapes[0].text_frame.paragraphs
    assert [p.alignment for p in paras] == [PP_ALIGN.CENTER, PP_ALIGN.RIGHT, PP_ALIGN.RIGHT]
    assert "align" not in changed[0] and paras[1].level == 2
    out, _ = process(out, [dict(id=mixed["id"], align="justify")])
    changed = Presentation(io.BytesIO(out)).slides[0].shapes[0].text_frame.paragraphs
    assert all(p.alignment == PP_ALIGN.JUSTIFY for p in changed) and changed[1].level == 2


def test_table_alignment_affects_only_selected_cell(table_deck):
    _, blocks = process(table_deck, [])
    out, changed = process(
        table_deck,
        [
            dict(id=blocks[1]["id"], text="Ventes\n2026", align="center", inline=[dict(start=7, end=11, bold=True)]),
            dict(id=blocks[-1]["id"], align="right"),
        ],
    )
    assert changed[1]["align"] == "center" and changed[-1]["align"] == "right"
    assert "align" not in changed[-2]
    table = Presentation(io.BytesIO(out)).slides[0].shapes[0].table
    assert table.cell(0, 0).is_merge_origin and table.cell(1, 1).is_spanned
    paras = table.cell(0, 0).text_frame.paragraphs
    assert paras[1].runs[0].font.bold and all(p.alignment == PP_ALIGN.CENTER for p in paras)
    assert table.cell(2, 2).text_frame.paragraphs[0].alignment == PP_ALIGN.RIGHT
    assert table.cell(2, 1).text_frame.paragraphs[0].alignment is None


def test_simple_fill_changes_background_only_and_respects_shape_z_order():
    p = Presentation()
    slide = p.slides.add_slide(p.slide_layouts[6])
    for i, shape_type in enumerate([MSO_SHAPE.OVAL, MSO_SHAPE.RECTANGLE, MSO_SHAPE.ROUNDED_RECTANGLE]):
        shape = slide.shapes.add_shape(shape_type, Inches(i + 1), Inches(1), Inches(1), Inches(1))
        shape.line.color.rgb = RGBColor.from_string("9900AA")
        if i == 0:
            shape.fill.background()
        if i == 1:
            shape.fill.solid()
            shape.fill.fore_color.rgb = RGBColor.from_string("FFFFFF")
    data = _bytes(p)
    blocks = process(data, [])[1]
    out, revised = process(data, [dict(id=b["id"], fill="#aAaB4C") for b in blocks])
    assert revised == [dict(b, fill="#aaab4c") for b in blocks] == process(out, [])[1]
    for shape in Presentation(io.BytesIO(out)).slides[0].shapes:
        assert str(shape.fill.fore_color.rgb) == "AAAB4C"
        assert str(shape.line.color.rgb) == "9900AA"
        tags = [c.tag.rsplit("}", 1)[-1] for c in shape._element.spPr]
        assert tags == ["xfrm", "prstGeom", "solidFill", "ln"]


def test_picture_filled_shapes_cannot_be_overwritten():
    p = Presentation()
    slide = p.slides.add_slide(p.slide_layouts[6])
    shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(1), Inches(2), Inches(3), Inches(1))
    shape._element.spPr.append(parse_xml(f'<a:blipFill {nsdecls("a", "r")}><a:blip r:embed="rId3"/></a:blipFill>'))
    data = _bytes(p)
    block = process(data, [])[1][0]
    assert block["kind"] == "shape" and "preset" not in block
    with pytest.raises(ValueError):
        process(data, [dict(id=block["id"], fill="#112233")])


def test_fill_and_alignment_reject_invalid_values_and_non_targets(deck, table_deck):
    box, image, chart, *_ = process(deck, [])[1]
    table, cell, *_ = process(table_deck, [])[1]
    for data, block in [(deck, box), (deck, image), (deck, chart), (table_deck, table), (table_deck, cell)]:
        with pytest.raises(ValueError):
            process(data, [dict(id=block["id"], fill="#112233")])
        if block["kind"] != "text":
            with pytest.raises(ValueError):
                process(data, [dict(id=block["id"], align="left")])
    for align in (None, {}, "", "Center", "ctr", True):
        with pytest.raises(ValueError):
            process(deck, [dict(id=box["id"], align=align)])
    p = Presentation()
    slide = p.slides.add_slide(p.slide_layouts[6])
    slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(1), Inches(2), Inches(3), Inches(1))
    data = _bytes(p)
    block = process(data, [])[1][0]
    for value in (False, None, "white", "#xyz123", "FF0000", "#12345678"):
        with pytest.raises(ValueError):
            process(data, [dict(id=block["id"], fill=value)])


def _package(parts):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for key, raw in parts.items():
            z.writestr(key, raw)
    return out.getvalue()


def _verify_structure(data, blocks):
    from birds.web.native_office import _check_package

    _check_package(data, "pptx")
    assert process(data, []) == (data, blocks)
    parts = _parts(data)
    for path, raw in parts.items():
        if not path.endswith(".rels"):
            continue
        rels = ET.fromstring(raw)
        assert len({rel.get("Id") for rel in rels}) == len(rels)
        for rel in rels:
            if rel.get("TargetMode") != "External":
                base = posixpath.dirname(posixpath.dirname(path))
                assert posixpath.normpath(posixpath.join(base, rel.get("Target"))).lstrip("/") in parts
    overrides = [
        entry.get("PartName") for entry in ET.fromstring(parts["[Content_Types].xml"]) if entry.get("PartName")
    ]
    assert len(set(overrides)) == len(overrides)
    for name in parts:
        if name.startswith(("ppt/slides/", "ppt/notesSlides/", "ppt/slideLayouts/")) and name.endswith(".xml"):
            assert "/" + name in overrides
    doc = Presentation(io.BytesIO(data))
    assert len({s.slide_id for s in doc.slides}) == len(doc.slides)
    return doc


def test_move_preserves_graphs_notes_order_and_prior_edit_ids(deck):
    title = next(b for b in process(deck, [])[1] if b["text"] == "Titre")
    out, blocks = process(
        deck,
        [
            {"id": "deck", "action": "move", "page": 2, "to": 1},
            {"id": title["id"], "page": 2, "text": "Nouveau titre"},
            dict(NEW, page=1, text="Note de synthèse"),
        ],
    )
    assert deckcode.embedded(out) is None
    doc = _verify_structure(out, blocks)
    assert (doc.slide_width, doc.slide_height) == (Inches(10), Inches(7.5))
    assert [s.slide_id for s in doc.slides] == [257, 256]
    assert doc.slides[0].shapes.title.text == "Nouveau titre"
    assert blocks[0]["text"] == "Nouveau titre" and blocks[0]["id"].startswith("s1:")
    assert blocks[-1]["text"] == "Note de synthèse" and blocks[-1]["page"] == 2
    second = doc.slides[1]
    assert second.notes_slide.notes_text_frame.text == "À conserver"
    assert second.shapes[2].chart.series[0].values == (2, 3)
    assert second.shapes[0].text_frame.paragraphs[0].runs[1].hyperlink.address == "https://example.org"
    parts = _parts(out)
    for key, value in _parts(deck).items():
        if key.startswith(("ppt/media/", "ppt/notesSlides/", "ppt/charts/", "ppt/embeddings/", "ppt/slides/_rels/")):
            assert parts[key] == value
    restored, blocks = process(out, [dict(id="deck", action="move", page=1, to=2)])
    assert [s.slide_id for s in _verify_structure(restored, blocks).slides] == [256, 257]
    assert process(restored, [dict(id="deck", action="move", page=2, to=2)])[0] == restored


def test_insert_real_blank_and_edit_it_on_next_save(deck):
    out, blocks = process(deck, [dict(id="deck", action="insert", page=1)])
    assert deckcode.embedded(out) is None
    doc = _verify_structure(out, blocks)
    assert [s.slide_id for s in doc.slides] == [256, 258, 257]
    assert doc.slides[1].slide_layout._element.get("type") == "blank"
    assert len(doc.slides[1].shapes) == 0 and not doc.slides[1].has_notes_slide
    assert {b["page"] for b in blocks} == {1, 3}
    for name, old in _parts(deck).items():
        if name.startswith(("ppt/slides/", "ppt/notesSlides/", "ppt/charts/", "ppt/embeddings/", "ppt/media/")):
            assert _parts(out)[name] == old
    updated, result = process(out, [dict(NEW, page=2, text="Interlude")])
    assert _verify_structure(updated, result).slides[1].shapes[0].text == "Interlude"
    assert next(b for b in result if b["text"] == "Interlude")["page"] == 2


@pytest.mark.parametrize("missing", [False, True])
def test_blank_layout_is_reused_or_created_on_matching_master(deck, missing):
    parts = _parts(deck)
    if missing:
        key = "ppt/slideLayouts/slideLayout7.xml"
        parts[key] = parts[key].replace(b'type="blank"', b'type="obj"')
    out, blocks = process(_package(parts), [dict(id="deck", action="insert", page=2)])
    doc = _verify_structure(out, blocks)
    assert len(doc.slides) == 3 and not doc.slides[2].shapes
    layout = doc.slides[2].slide_layout
    assert layout._element.get("type") == "blank"
    assert layout.slide_master is doc.slides[1].slide_layout.slide_master
    assert layout in list(doc.slide_layouts) and len(doc.slide_layouts) == 11 + int(missing)
    assert "deck" not in {b["id"] for b in blocks}


def test_duplicate_is_independent_preserves_notes_and_internal_and_external_links():
    p = Presentation()
    p.slide_width = Inches(13)
    first = p.slides.add_slide(p.slide_layouts[6])
    final = p.slides.add_slide(p.slide_layouts[0])
    final.shapes.title.text = "Fin"
    title = first.shapes.add_textbox(Inches(1), Inches(1), Inches(4), Inches(1))
    title.text = "Début"
    title.text_frame.paragraphs[0].runs[0].hyperlink.address = "https://example.org/cours"
    first.notes_slide.notes_text_frame.text = "Notes privées"
    image = io.BytesIO()
    Image.new("RGB", (10, 10), "blue").save(image, format="PNG")
    first.shapes.add_picture(image, Inches(1), Inches(3), Inches(1), Inches(1)).click_action.target_slide = final
    first.shapes.add_table(1, 1, Inches(1), Inches(5), Inches(3), Inches(1)).table.cell(0, 0).text = "Total"
    data = _bytes(p)
    heading = process(data, [])[1][0]
    out, blocks = process(data, [dict(id="deck", action="duplicate", page=1), dict(id=heading["id"], text="Ouverture")])
    doc = _verify_structure(out, blocks)
    assert doc.slide_width == Inches(13)
    assert [s.slide_id for s in doc.slides] == [256, 258, 257]
    a, b, c = doc.slides
    assert c.shapes.title.text == "Fin"
    for slide in (a, b):
        assert slide.shapes[0].text == "Ouverture"
        assert slide.shapes[0].text_frame.paragraphs[0].runs[0].hyperlink.address == "https://example.org/cours"
        assert slide.shapes[1].click_action.target_slide is c
        assert slide.notes_slide.notes_text_frame.text == "Notes privées"
        assert slide.notes_slide.part.related_part("rId2").slide is slide
    assert a.notes_slide is not b.notes_slide
    assert len([name for name in _parts(out) if name.startswith("ppt/media/")]) == 1
    cell = next(x for x in blocks if x.get("table") and x["page"] == 2)
    changed, fresh = process(out, [dict(id=cell["id"], text="Nouveau")])
    first, clone, _ = _verify_structure(changed, fresh).slides
    assert first.shapes[2].table.cell(0, 0).text == "Total"
    assert clone.shapes[2].table.cell(0, 0).text == "Nouveau"


@pytest.mark.parametrize(
    "operation",
    [
        dict(action="delete", page=1),
        dict(action="move", page=1),
        dict(action="move", page=1, to=0),
        dict(action="move", page=1, to=3),
        dict(action="move", page=1, to=True),
        dict(action="insert", page=True),
        dict(action="insert", page=1, to=2),
        dict(action="insert", page=0),
        dict(action="insert", page=3),
        dict(action="duplicate"),
        dict(action="duplicate", page=1),
        dict(action="move", page=1, to=2, text="oops"),
    ],
)
def test_reject_invalid_actions_and_unsafe_chart_duplication(deck, operation):
    with pytest.raises(ValueError):
        process(deck, [dict(id="deck", **operation)])


def test_one_deck_operation_only_and_slide_cap(deck, monkeypatch):
    add = dict(id="deck", action="insert", page=1)
    with pytest.raises(ValueError):
        process(deck, [add, dict(id="deck", action="move", page=1, to=2)])
    monkeypatch.setattr("birds.web.native_slides.MAX_SLIDES", 2)
    with pytest.raises(ValueError, match="too many slides"):
        process(deck, [add])


def test_sections_track_insertion_and_cross_section_movement(deck):
    p14 = "{http://schemas.microsoft.com/office/powerpoint/2010/main}"
    p = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
    parts = _parts(deck)
    pres = ET.fromstring(parts["ppt/presentation.xml"])
    ext = ET.SubElement(ET.SubElement(pres, p + "extLst"), p + "ext", uri="{521415D9-36F7-43E2-AB2F-B90AF26B5E84}")
    sections = ET.SubElement(ext, p14 + "sectionLst")
    for i, sid in enumerate(("256", "257")):
        item = ET.SubElement(
            sections, p14 + "section", name=f"Section {i}", id="{00000000-0000-0000-0000-00000000000" + str(i) + "}"
        )
        ET.SubElement(ET.SubElement(item, p14 + "sldIdLst"), p14 + "sldId", id=sid)
    parts["ppt/presentation.xml"] = ET.tostring(pres)
    data = _package(parts)
    for action, expected in [
        (dict(id="deck", action="insert", page=2), [["256"], ["257", "258"]]),
        (dict(id="deck", action="move", page=3, to=1), [["258", "256"], ["257"]]),
        (dict(id="deck", action="move", page=1, to=3), [["256"], ["257", "258"]]),
    ]:
        data, blocks = process(data, [action])
        doc = _verify_structure(data, blocks)
        pres = ET.fromstring(_parts(data)["ppt/presentation.xml"])
        actual = [[node.get("id") for node in section.iter(p14 + "sldId")] for section in pres.iter(p14 + "section")]
        assert actual == expected
        assert [str(slide.slide_id) for slide in doc.slides] == [sid for group in actual for sid in group]


def test_theme_and_slide_background_follow_reordering_and_blank_slides():
    from pptx.enum.dml import MSO_THEME_COLOR

    p = Presentation()
    slide = p.slides.add_slide(p.slide_layouts[6])
    slide.background.fill.solid()
    slide.background.fill.fore_color.theme_color = MSO_THEME_COLOR.DARK_1
    run = slide.shapes.add_textbox(0, 0, Inches(4), Inches(1)).text_frame.paragraphs[0].add_run()
    run.text = "Monument"
    run.font.color.theme_color = MSO_THEME_COLOR.LIGHT_1
    blank = p.slides.add_slide(p.slide_layouts[6])
    blank.background.fill.solid()
    blank.background.fill.fore_color.rgb = RGBColor.from_string("3B1F14")
    raw = _bytes(p)
    backgrounds = {}
    out, blocks = process(raw, [], backgrounds=backgrounds)
    assert raw == out and backgrounds == {"1": "#000000", "2": "#3b1f14"}
    assert blocks[0]["color"] == blocks[0]["runs"][0]["color"] == "#FFFFFF"
    backgrounds = {}
    _, blocks = process(raw, [dict(id="deck", action="move", page=2, to=1)], backgrounds=backgrounds)
    assert backgrounds == {"1": "#3b1f14", "2": "#000000"} and blocks[0]["page"] == 2


def test_native_bird_curves_use_the_actual_strokes_and_leave_files_untouched():
    from birds.canvas.birddeck import Deck

    deck = Deck("La tour Eiffel", theme="warm", motif="arches", accent="A04620")
    deck.cover()
    raw = _bytes(deck.prs)
    out, blocks = process(raw, [])
    assert raw == out and blocks[0]["fill"] == "#3b1f14"
    assert next(b for b in blocks if b["text"] == "La tour Eiffel")["color"] == "#FFFFFF"
    group = next(b for b in blocks if b.get("label") == "group")
    thumb = Image.open(io.BytesIO(base64.b64decode(group["thumb"].split(",")[1])))
    colors = {tuple(c[:3]) for _, c in thumb.getcolors() if c[3]}
    assert len(colors) == 7 and (160, 70, 32) in colors
    parts = _parts(raw)
    name = "ppt/slides/slide1.xml"
    parts[name] = parts[name].replace(b'val="A04620"', b'val="AABBCC"')
    changed = process(_package(parts), [])[1]
    assert next(b["thumb"] for b in changed if b.get("label") == "group") != group["thumb"]
    parts[name] = parts[name].replace(b'x="60" y="1000"', b'x="invalid" y="1000"')
    assert all("thumb" not in b for b in process(_package(parts), [])[1])


def test_native_dimension_drawing_survives_drag_and_skips_malformed_strokes():
    from birds.canvas.birddeck import Deck

    deck = Deck("La tour Eiffel", theme="warm", motif="arches")
    deck.cover()
    deck.bullets("Une tour aux dimensions hors normes", [
        "Hauteur de 330 m avec les antennes",
        "Base de 125 m de côté au niveau du sol",
        "Premier étage de 4 220 m² pour accueillir les visiteurs",
    ], kicker="Architecture")
    raw = _bytes(deck.prs)
    out, blocks = process(raw, [])
    assert raw == out
    group = next(b for b in blocks if b["page"] == 2 and b.get("label") == "group")
    thumb = Image.open(io.BytesIO(base64.b64decode(group["thumb"].split(",")[1])))
    assert thumb.mode == "RGBA" and max(thumb.size) == 512
    assert thumb.getextrema()[3] == (0, 255)
    assert any(b.get("vertical") == "center" for b in blocks if b["page"] == 2)
    out, moved = process(raw, [dict(id=group["id"], x=0.15)])
    after = next(b for b in moved if b["id"] == group["id"])
    assert after["x"] == pytest.approx(0.15) and after["thumb"] == group["thumb"]
    parts = _parts(raw)
    assert parts["ppt/slides/slide1.xml"] == _parts(out)["ppt/slides/slide1.xml"]
    name = "ppt/slides/slide2.xml"
    parts[name] = parts[name].replace(b'x="100" y="55"', b'x="9999999" y="55"', 1)
    _, skipped = process(_package(parts), [])
    assert "thumb" not in next(b for b in skipped if b["id"] == group["id"])
    assert any(b["text"] == "330 m" for b in skipped)


@pytest.mark.parametrize("table", [False, True])
def test_edit_after_translation_preserves_link_on_soft_line_and_next_paragraph(table):
    from birds.canvas import pptx_text

    doc = Presentation()
    slide = doc.slides.add_slide(doc.slide_layouts[6])
    bounds = (Inches(1), Inches(1), Inches(6), Inches(4))
    shape = slide.shapes.add_table(1, 1, *bounds) if table else slide.shapes.add_textbox(*bounds)
    body = shape.table.cell(0, 0).text_frame if table else shape.text_frame
    first = body.paragraphs[0]
    first.add_run().text = "Projet"
    first.add_line_break()
    link = first.add_run()
    link.text = "Bilan annuel"
    link.hyperlink.address = "https://example.invalid/annual"
    link.font.bold = True
    second = body.add_paragraph()
    second.alignment = PP_ALIGN.RIGHT
    second.add_run().text = "Prévision 2027"
    slide.notes_slide.notes_text_frame.text = "Voir le bilan"
    data = pptx_text.replace_text(_bytes(doc), {
        "s1.p1": "Project", "s1.p2": "Annual report", "s1.p3": "Forecast 2027", "s1.notes.p1": "See report",
    })
    block = next(b for b in process(data, [])[1] if b["kind"] == "text")
    text = "Pilot project\nAnnual report\nForecast 2028"
    out, blocks = process(data, [dict(id=block["id"], text=text)])
    assert next(b for b in blocks if b["id"] == block["id"])["text"] == text
    reopened = Presentation(io.BytesIO(out)).slides[0]
    target = reopened.shapes[0]
    frame = target.table.cell(0, 0).text_frame if table else target.text_frame
    assert frame.text == "Pilot project\vAnnual report\nForecast 2028"
    assert frame.paragraphs[1].alignment == PP_ALIGN.RIGHT
    label = frame.paragraphs[0].runs[-1]
    assert label.text == "Annual report" and label.font.bold
    assert label.hyperlink.address == "https://example.invalid/annual"
    assert reopened.notes_slide.notes_text_frame.text == "See report"
    assert pptx_text.map_text(out) == pptx_text.map_text(data) | {"s1.p1": "Pilot project", "s1.p3": "Forecast 2028"}


@pytest.mark.parametrize("prefix", ["", "New line\n"])
def test_new_text_cannot_inherit_a_link_when_an_unchanged_linked_line_moves(prefix):
    doc = Presentation()
    slide = doc.slides.add_slide(doc.slide_layouts[6])
    body = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(5), Inches(2)).text_frame
    p = body.paragraphs[0]
    p.add_run().text = "Read "
    link = p.add_run()
    link.text = "the report"
    link.hyperlink.address = "https://example.invalid/report"
    p.add_run().text = " by May"
    data = _bytes(doc)
    block = process(data, [])[1][0]
    text = prefix + ("Read the report by May" if prefix else "Check the report by June")
    out, _ = process(data, [dict(id=block["id"], text=text)])
    box = Presentation(io.BytesIO(out)).slides[0].shapes[0]
    assert box.text == text
    assert [(r.text, r.hyperlink.address) for p in box.text_frame.paragraphs for r in p.runs if r.hyperlink.address] == [
        ("the report", "https://example.invalid/report")
    ]


@pytest.mark.parametrize(("before", "expected"), [
    ("Read ", "Read also the report"),
    ("", "Read the report"),
    ("", "the report today"),
    ("", "Intro\nthe report"),
])
def test_new_words_outside_a_link_do_not_become_clickable(before, expected):
    doc = Presentation()
    slide = doc.slides.add_slide(doc.slide_layouts[6])
    p = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(8), Inches(3)).text_frame.paragraphs[0]
    if before:
        p.add_run().text = before
    link = p.add_run()
    link.text = "the report"
    link.hyperlink.address = "https://example.invalid/report"
    data = _bytes(doc)
    block = process(data, [])[1][0]
    out, _ = process(data, [dict(id=block["id"], text=expected)])
    box = Presentation(io.BytesIO(out)).slides[0].shapes[0]
    assert box.text == expected
    assert [r.text for p in box.text_frame.paragraphs for r in p.runs if r.hyperlink.address] == ["the report"]


@pytest.mark.parametrize(("edited", "native"), [
    ("Intro\nNew\nReport", "Intro\vNew\vReport"),
    ("Intro\nNew\nReport\nEnd", "Intro\vNew\vReport\nEnd"),
    ("Report\nEnd", "Report\nEnd"),
    ("Intro\n\nReport\nEnd", "Intro\v\vReport\nEnd"),
    ("Report\nNew\nEnd", "Report\nNew\nEnd"),
])
def test_insert_delete_and_replace_near_a_soft_break(edited, native):
    doc = Presentation()
    slide = doc.slides.add_slide(doc.slide_layouts[6])
    body = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(8), Inches(3)).text_frame
    first = body.paragraphs[0]
    first.add_run().text = "Intro"
    first.add_line_break()
    link = first.add_run()
    link.text = "Report"
    link.hyperlink.address = "https://example.invalid/report"
    body.add_paragraph().text = "End"
    data = _bytes(doc)
    block = process(data, [])[1][0]
    out, _ = process(data, [dict(id=block["id"], text=edited)])
    box = Presentation(io.BytesIO(out)).slides[0].shapes[0]
    assert box.text == native
    assert [r.text for p in box.text_frame.paragraphs for r in p.runs if r.hyperlink.address] == ["Report"]


def test_typing_after_erasing_a_link_keeps_font_but_not_action():
    doc = Presentation()
    slide = doc.slides.add_slide(doc.slide_layouts[6])
    p = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(8), Inches(3)).text_frame.paragraphs[0]
    run = p.add_run()
    run.text = "Report"
    run.hyperlink.address = "https://example.invalid/report"
    run.font.size = Pt(25)
    run.font.name = "Georgia"
    data = _bytes(doc)
    block = process(data, [])[1][0]
    for content in ("Reports", "", "Forecast"):
        data, _ = process(data, [dict(id=block["id"], text=content)])
        frame = Presentation(io.BytesIO(data)).slides[0].shapes[0].text_frame
        visible = [r for r in frame.paragraphs[0].runs if r.text]
        if content:
            assert len(visible) == 1 and visible[0].text == content
            assert visible[0].font.name == "Georgia" and visible[0].font.size.pt == 25
            assert bool(visible[0].hyperlink.address) == (content == "Reports")
