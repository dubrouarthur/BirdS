"""Round-trip checks against real native slide parts and python-pptx."""

import base64
import io
import random
import zipfile

import pytest
from PIL import Image
from pptx import Presentation
from pptx.chart.data import ChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE
from pptx.enum.shapes import MSO_SHAPE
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
    assert (a["bold"], a["color"], a["size"]) == (True, "#CC1144", 19)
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
