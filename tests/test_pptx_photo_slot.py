"""Revisions to an existing deck with a free, off-centre area between native elements."""

import io
from types import SimpleNamespace
from zipfile import ZipFile

import pytest
from PIL import Image
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.util import Inches

from birds.canvas.pptx_style import _between
from birds.harness import guard, officetools
from birds.harness.config import Config, Context


def _edit(folder, source, op, lang):
    ctx = Context(config=Config(workspace=folder, audit_file=None), http=None, lang=lang)
    result = officetools.edit(None, {"path": source.name, "operations": [op]}, SimpleNamespace(lang=lang), ctx)
    assert "REFUSED" not in result and len(ctx.files) == 1, result
    return folder / ctx.files[0]


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_attach_picture_between_group_and_existing_photo_after_title_edit(tmp_path, lang):
    deck = Presentation()
    deck.slide_width = Inches(13.333)
    page = deck.slides.add_slide(deck.slide_layouts[6])
    page.notes_slide.notes_text_frame.text = "Notes"

    def label(x, y, w, h, text):
        shape = page.shapes.add_textbox(*map(Inches, [x, y, w, h]))
        shape.text = text
        return shape

    title = label(.55, .4, 7.1, .9, "2025")
    key = label(.55, 1.65, 1.7, 2.5, "01")
    link = label(.55, 4.65, 7.1, 2.25, "Sources")
    link.text_frame.paragraphs[0].runs[0].hyperlink.address = "https://example.org/sources"
    page.shapes.add_group_shape([title, key, link])
    original = io.BytesIO()
    Image.new("RGB", (240, 320), "navy").save(original, "PNG")
    page.shapes.add_picture(original, Inches(8), Inches(.4), Inches(4.8), Inches(6.5))
    src = tmp_path / "Plan.pptx"
    deck.save(src)
    new = "Énergie 2026" if lang == "fr" else "Energy 2026"
    revised = _edit(tmp_path, src, {"op": "set_text", "id": f"s1.{title.shape_id}", "text": new}, lang)
    before = revised.read_bytes()
    Image.new("RGB", (450, 300), "seagreen").save(tmp_path / "site.png")
    photo = {"op": "insert_image", "id": "s1", "image": "site.png", "text": "Site"}
    final = _edit(tmp_path, revised, photo, lang)
    assert revised.read_bytes() == before and final.name.endswith("-v3.pptx")
    slide, = Presentation(final).slides
    group, previous, added = slide.shapes
    assert group._element.xml == Presentation(io.BytesIO(before)).slides[0].shapes[0]._element.xml
    assert group.shape_type == MSO_SHAPE_TYPE.GROUP and group.shapes[0].text == new
    assert group.shapes[2].text_frame.paragraphs[0].runs[0].hyperlink.address == "https://example.org/sources"
    assert previous.image.blob == original.getvalue()
    assert added.width / added.height == pytest.approx(1.5, abs=.001)
    assert Inches(2.25) < added.left < added.left + added.width < Inches(8)
    assert Inches(1.3) < added.top < added.top + added.height < Inches(4.65)
    with ZipFile(revised) as old, ZipFile(final) as after:
        for part in ["ppt/notesSlides/notesSlide1.xml", "ppt/slideMasters/slideMaster1.xml"]:
            assert old.read(part) == after.read(part)
    with pytest.raises(guard.ToolError, match="already"):
        _edit(tmp_path, final, photo, lang)


def test_staggered_shapes_keep_their_gutters_even_at_an_exact_fit():
    # Expanded edges (top, left, right, bottom) leave an off-centre gap and two narrow strips.
    obstacles = [(0, 0, 14, 3), (2, 8, 15, 11), (3, 0, 3, 12), (7, 2, 9, 12)]
    assert _between(14, 11, 1, 5, 4, obstacles) == (3, 3, 5, 4)
    assert _between(14, 11, 1, 6, 4, obstacles) is None
    assert _between(14, 11, 1, 5, 5, obstacles) is None
