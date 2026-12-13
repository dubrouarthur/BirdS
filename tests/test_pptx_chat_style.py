"""Reopen the real slide edited by edit_office_file, including pictures and notes."""

import io
from types import SimpleNamespace
from zipfile import ZipFile

import pytest
from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE, MSO_SHAPE_TYPE
from pptx.util import Inches

from birds.canvas import birddeck, officemap
from birds.harness import guard, office_media, officetools
from birds.harness.config import Config, Context

STYLE = [{"op": "set_theme", "id": "s2", "background": "#F37021"},
         {"op": "format_text", "id": "s2", "font": "Georgia"}]
PHOTO = {"op": "insert_image", "id": "s2", "image": "jumping.png", "text": "Jumping"}


def original(root):
    prs = Presentation()
    for i in range(3):
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        slide.notes_slide.notes_text_frame.text = f"Notes {i}"
        if i == 1:
            panel = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, prs.slide_width, prs.slide_height)
            panel.fill.solid()
            panel.fill.fore_color.rgb = RGBColor.from_string("001133")
        tf = slide.shapes.add_textbox(Inches(.5), Inches(1), Inches(4), Inches(2)).text_frame
        tf.text = f"Collection {i}"
        run = tf.paragraphs[0].add_run()
        run.text, run.font.bold = " Jumping", True
        run.hyperlink.address = "https://example.org/collection"
    path = root / "Mode.pptx"
    prs.save(path)
    return path


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_targeted_powerpoint_edits_keep_the_existing_slide_notes_and_links(tmp_path, lang):
    src = original(tmp_path)
    before = src.read_bytes()
    Image.new("RGB", (240, 360), "sienna").save(tmp_path / "jumping.png")
    ctx = Context(config=Config(workspace=tmp_path, audit_file=None), http=None, lang=lang)
    ops = [*STYLE, PHOTO]
    assert not officemap.check_ops(ops)
    result = officetools.edit(None, {"path": src.name, "operations": ops}, SimpleNamespace(lang=lang), ctx)
    assert "REFUSED" not in result and len(ctx.files) == 1 and src.read_bytes() == before
    revision = tmp_path / ctx.files[0]
    with ZipFile(src) as old, ZipFile(revision) as new:
        for path in ["slides/slide1.xml", "slides/slide3.xml", "notesSlides/notesSlide2.xml",
                     "slideMasters/slideMaster1.xml"]:
            assert old.read("ppt/" + path) == new.read("ppt/" + path)
        assert b'typeface="Georgia"' in new.read("ppt/slides/slide2.xml")
        assert b'r:embed=' in new.read("ppt/slides/slide2.xml")
    deck = Presentation(revision)
    assert len(deck.slides) == 3 and deck.slides[1].notes_slide.notes_text_frame.text == "Notes 1"
    slide = deck.slides[1]
    assert str(slide.background.fill.fore_color.rgb) == str(slide.shapes[0].fill.fore_color.rgb) == "F37021"
    runs = slide.shapes[1].text_frame.paragraphs[0].runs
    assert [r.font.name for r in runs] == ["Georgia", "Georgia"]
    assert runs[1].font.bold and runs[1].hyperlink.address == "https://example.org/collection"
    picture, = [sh for sh in slide.shapes if sh.shape_type == MSO_SHAPE_TYPE.PICTURE]
    assert picture.width / picture.height == pytest.approx(2 / 3, abs=.001)
    assert picture.left >= Inches(4.5) or picture.top >= Inches(3)
    assert picture.left + picture.width <= deck.slide_width and picture.top + picture.height <= deck.slide_height
    with Image.open(io.BytesIO(picture.image.blob)) as im:
        assert im.size == (240, 360)
    outline = officemap.outline(revision.read_bytes(), src.name, slide=2)["text"]
    assert "Georgia" in outline and "F37021" in outline and "Jumping" in outline
    with pytest.raises(guard.ToolError, match="already"):
        officetools.edit(None, {"path": revision.name, "operations": [PHOTO]}, SimpleNamespace(lang=lang), ctx)
    assert len(ctx.files) == 1


def test_missing_picture_is_a_named_refusal_and_never_a_new_slide(tmp_path):
    src = original(tmp_path)
    ctx = Context(config=Config(workspace=tmp_path, audit_file=None), http=None, lang="en")
    result = officetools.edit(None, {"path": src.name, "operations": [*STYLE, PHOTO]}, SimpleNamespace(lang="en"), ctx)
    assert "REFUSED" in result and "insert_image" in result
    rep = ctx.office_reports[-1]["report"]
    assert len(rep["refused"]) == 1 and rep["facts"]["pictures"] == 0 and rep["facts"]["slides"] == 3
    assert "Georgia" in str(rep["changes"]) and "F37021" in str(rep["changes"])


def test_wrong_slide_never_falls_back_to_repainting_the_master(tmp_path):
    src = original(tmp_path)
    data = src.read_bytes()
    out, log = officemap.apply(data, src.name, [{**STYLE[0], "id": "s42"}])
    assert log[0].startswith("refused") and officemap.report(data, out, src.name)["same"]
    assert officemap.check_ops([{"op": "format_text", "id": "s1", "font": "Bad\nfont"}])
    assert officemap.check_ops([{"op": "set_text", "id": "s2.3", "font": "Georgia", "text": "New"}])
    assert officemap.check_ops([{"op": "add_slide", "id": "s2", "title": "Collection", "image": "img1"}])


def test_native_bird_cover_accepts_attachment_without_losing_native_artwork(tmp_path):
    source = birddeck.Deck("Énergie", theme="corporate", folder=tmp_path)
    source.cover(notes="Conserver ces notes")
    source.save("Plan.pptx")
    (tmp_path / ".bird_images").mkdir()
    Image.new("RGB", (480, 394), "green").save(tmp_path / ".bird_images/1-ile.png")
    ctx = Context(config=Config(workspace=tmp_path, audit_file=None), http=None, lang="fr")
    ops = [{**op, "id": "s1"} for op in STYLE] + [{**PHOTO, "id": "s1", "image": "img1"}]
    officetools.edit(None, {"path": "Plan.pptx", "operations": ops}, SimpleNamespace(lang="fr"), ctx)
    deck = Presentation(tmp_path / ctx.files[0])
    slide, = deck.slides
    assert slide.notes_slide.notes_text_frame.text == "Conserver ces notes"
    assert slide.shapes.title.text_frame.paragraphs[0].runs[0].font.name == "Georgia"
    assert [str(slide.shapes[i].fill.fore_color.rgb) for i in [0, 1]] == ["F37021"] * 2
    assert any(s.shape_type == MSO_SHAPE_TYPE.GROUP for s in slide.shapes)
    image, = [s for s in slide.shapes if s.shape_type == MSO_SHAPE_TYPE.PICTURE]
    assert image.left >= slide.shapes.title.left + slide.shapes.title.width


def test_full_page_picture_blocks_palette_change_and_overlay(tmp_path):
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    Image.new("RGB", (100, 75), "red").save(tmp_path / "page.png")
    slide.shapes.add_picture(str(tmp_path / "page.png"), 0, 0, prs.slide_width, prs.slide_height)
    src = tmp_path / "Plan.pptx"
    prs.save(src)
    Image.new("RGB", (200, 200), "blue").save(tmp_path / "jumping.png")
    ctx = Context(config=Config(workspace=tmp_path, audit_file=None), http=None, lang="en")
    ops = [{**op, "id": "s1"} for op in [*STYLE, PHOTO]]
    with pytest.raises(guard.ToolError, match="full-slide picture") as exc:
        officetools.edit(None, {"path": src.name, "operations": ops}, SimpleNamespace(lang="en"), ctx)
    assert "no free space" in str(exc.value) and not ctx.files


def test_table_only_slide_reports_a_real_font_change():
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    slide.shapes.add_table(1, 1, 0, 0, Inches(4), Inches(1)).table.cell(0, 0).text = "Collection"
    data = io.BytesIO()
    prs.save(data)
    old = data.getvalue()
    new, _ = officemap.apply(old, "Plan.pptx", [{**STYLE[1], "id": "s1"}])
    change, = officemap.report(old, new, "Plan.pptx")["changes"]
    assert change["type"] == "row" and "Georgia" in change["after"]


def test_nested_scaled_group_keeps_its_text_links_and_real_background(tmp_path):
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    slide.notes_slide.notes_text_frame.text = "Retain the notes"
    panel = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(1), Inches(1), Inches(5), Inches(3.75))
    panel.fill.solid()
    panel.fill.fore_color.rgb = RGBColor.from_string("001133")
    title = slide.shapes.add_textbox(Inches(1.25), Inches(1.25), Inches(2), Inches(3.25))
    title.text = "Collection"
    run = title.text_frame.paragraphs[0].add_run()
    run.text, run.font.italic = " 2026", True
    run.hyperlink.address = "https://example.org/collection"
    inner = slide.shapes.add_group_shape([panel, title])
    outer = slide.shapes.add_group_shape([inner])
    outer.left, outer.top, outer.width, outer.height = 0, 0, prs.slide_width, prs.slide_height
    src = tmp_path / "Plan.pptx"
    prs.save(src)
    Image.new("RGB", (240, 360), "sienna").save(tmp_path / "jumping.png")
    ctx = Context(config=Config(workspace=tmp_path, audit_file=None), http=None, lang="en")
    ops = [{**op, "id": "s1"} for op in [*STYLE, PHOTO]]
    result = officetools.edit(None, {"path": src.name, "operations": ops}, SimpleNamespace(lang="en"), ctx)
    assert "REFUSED" not in result, result
    deck = Presentation(tmp_path / ctx.files[0])
    edited, = deck.slides
    group, image = edited.shapes
    assert group.shape_id == outer.shape_id and group.shapes[0].shape_id == inner.shape_id
    assert group._element.grpSpPr.xml == outer._element.grpSpPr.xml
    panel2, title2 = group.shapes[0].shapes
    assert str(panel2.fill.fore_color.rgb) == "F37021"
    assert title2.text == title.text and title2.shape_id == title.shape_id
    runs = title2.text_frame.paragraphs[0].runs
    assert [r.font.name for r in runs] == ["Georgia", "Georgia"]
    assert runs[1].font.italic and runs[1].hyperlink.address == run.hyperlink.address
    assert image.left >= Inches(4.5) and image.left + image.width <= deck.slide_width
    assert edited.notes_slide.notes_text_frame.text == "Retain the notes"


@pytest.mark.parametrize("full", [False, True])
def test_grouped_picture_is_not_duplicated_or_silently_repainted_behind(tmp_path, full):
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    img = tmp_path / "jumping.png"
    Image.new("RGB", (240, 180), "green").save(img)
    # A previous insertion by Bird stores a sanitized copy of the attachment, without its EXIF.
    placed = office_media.prepare(img.read_bytes(), "img1", "user")
    picture = slide.shapes.add_picture(io.BytesIO(placed.data), Inches(2), Inches(1), Inches(2), Inches(1.5))
    group = slide.shapes.add_group_shape([picture])
    if full:
        group.left, group.top, group.width, group.height = 0, 0, prs.slide_width, prs.slide_height
    src = tmp_path / "Plan.pptx"
    prs.save(src)
    ctx = Context(config=Config(workspace=tmp_path, audit_file=None), http=None, lang="en")
    ops = [{**(STYLE[0] if full else PHOTO), "id": "s1"}]
    with pytest.raises(guard.ToolError, match="full-slide picture" if full else "already"):
        officetools.edit(None, {"path": src.name, "operations": ops}, SimpleNamespace(lang="en"), ctx)
    assert not ctx.files


def test_native_background_photo_survives_partial_revision(tmp_path):
    from pptx.oxml.xmlchemy import OxmlElement

    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    img = tmp_path / "Photo.png"
    Image.new("RGB", (240, 180), "green").save(img)
    original = slide.shapes.add_picture(str(img), 0, 0)
    fill = OxmlElement("a:blipFill")
    fill.append(original._element.blipFill.blip)
    props = slide._element.cSld.get_or_add_bgPr()
    props.remove(props.noFill)
    props.insert(0, fill)
    slide.shapes._spTree.remove(original._element)
    slide.shapes.add_textbox(Inches(1), Inches(1), Inches(2), Inches(1)).text = "Collection"
    data = io.BytesIO()
    prs.save(data)
    out, log = officemap.apply(data.getvalue(), "Plan.pptx", [{**op, "id": "s1"} for op in STYLE])
    assert log[0].startswith("refused") and "background picture" in log[0]
    with ZipFile(io.BytesIO(out)) as result:
        assert result.read("ppt/media/image1.png") == img.read_bytes()
        slide_xml = result.read("ppt/slides/slide1.xml")
        assert b"<a:blipFill" in slide_xml and b'r:embed=' in slide_xml and b'typeface="Georgia"' in slide_xml


def test_custom_side_panel_is_not_a_background_and_cannot_be_covered(tmp_path):
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    for width, color in [(prs.slide_width, "001133"), (Inches(6), "44BBAA")]:
        panel = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, width, prs.slide_height)
        panel.fill.solid()
        panel.fill.fore_color.rgb = RGBColor.from_string(color)
    src = tmp_path / "Plan.pptx"
    prs.save(src)
    Image.new("RGB", (240, 360), "green").save(tmp_path / "jumping.png")
    ctx = Context(config=Config(workspace=tmp_path, audit_file=None), http=None, lang="en")
    ops = [{**op, "id": "s1"} for op in [STYLE[0], PHOTO]]
    officetools.edit(None, {"path": src.name, "operations": ops}, SimpleNamespace(lang="en"), ctx)
    base, block, image = Presentation(tmp_path / ctx.files[0]).slides[0].shapes
    assert str(base.fill.fore_color.rgb) == "F37021" and str(block.fill.fore_color.rgb) == "44BBAA"
    assert image.left > block.left + block.width


@pytest.mark.parametrize(("old", "new"), [
    ("Budget\v2026", "Budget 2027"),
    ("Budget\v2026", "Budget\v2027"),
    ("Energy \vat home", "Renewable\venergy"),
    ("Budget\v2026", "Budget\n2027"),
    ("Budget 2026", "Budget\v2027"),
    ("Budget\v2026", "Budget\v\v2027\v"),
    ("Budget\v2026", ""),
])
def test_shape_rewrite_preserves_real_line_breaks_and_rich_text(old, new):
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    shape = slide.shapes.add_textbox(0, 0, Inches(4), Inches(3))
    shape.text = old
    title = shape.text_frame.paragraphs[0].runs[0]
    title.font.bold = True
    title.hyperlink.address = "https://example.org/budget"
    if "\v" in old:
        shape.text_frame.paragraphs[0].runs[1].font.italic = True
    src = io.BytesIO()
    prs.save(src)
    edited, log = officemap.apply(src.getvalue(), "Plan.pptx", [
        {"op": "set_text", "id": f"s1.{shape.shape_id}", "text": new},
    ])
    assert edited, log
    frame = Presentation(io.BytesIO(edited)).slides[0].shapes[0].text_frame
    assert frame.text == new
    assert len(frame._txBody.xpath(".//a:br")) == new.count("\v")
    if new:
        kept = frame.paragraphs[0].runs[0]
        assert kept.font.bold and kept.hyperlink.address == title.hyperlink.address
    if "\n" in new:
        assert not frame.paragraphs[1]._p.xpath(".//a:hlinkClick")
    if old.count("\v") == new.count("\v") == 1:
        last = frame.paragraphs[0].runs[-1]
        assert last.font.italic and not last.hyperlink.address


def test_replace_text_can_split_a_native_link_without_losing_its_destination():
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    shape = slide.shapes.add_textbox(0, 0, Inches(4), Inches(3))
    shape.text = "More information"
    link = shape.text_frame.paragraphs[0].runs[0]
    link.hyperlink.address = "https://example.org/details"
    data = io.BytesIO()
    prs.save(data)
    edited, log = officemap.apply(data.getvalue(), "Plan.pptx", [
        {"op": "replace_text", "id": "s1", "find": shape.text, "replace": "Learn\vmore"},
    ])
    assert edited, log
    title = Presentation(io.BytesIO(edited)).slides[0].shapes[0]
    assert title.text == "Learn\vmore"
    runs = title.text_frame.paragraphs[0].runs
    assert [r.hyperlink.address for r in runs] == [link.hyperlink.address] * 2
