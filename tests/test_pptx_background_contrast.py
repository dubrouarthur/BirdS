"""Reopen consecutive native slide edits. Only text on the changed surface should adapt."""

import io
from types import SimpleNamespace
from zipfile import ZipFile

import pytest
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Inches

from birds.canvas import birddeck, officemap, pptx_style
from birds.harness import officetools
from birds.harness.config import Config, Context
from birds.web import office_slides

NAVY = "0B1B3F"
WHITE = "FFFFFF"


def _file(prs):
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def _edit(data, color):
    out, log = officemap.apply(data, "Réseau.pptx", [{"op": "set_theme", "id": "s1", "background": color}])
    assert out and not any("refused" in line for line in log)
    return Presentation(io.BytesIO(out))


def _ink(shape):
    return str(shape.text_frame.paragraphs[0].runs[0].font.color.rgb)


def _label(slide, left, top, value, color=NAVY):
    shape = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(2), Inches(0.5))
    shape.text = value
    shape.text_frame.paragraphs[0].runs[0].font.color.rgb = RGBColor.from_string(color)
    return shape


def _fill(shape, color):
    shape.fill.solid()
    shape.fill.fore_color.rgb = RGBColor.from_string(color)


def _bird(tmp_path):
    deck = birddeck.Deck("Cap 2027", "Investir dans les réseaux régionaux", folder=tmp_path)
    deck.cover(kicker="Comité de direction", notes="Conserver la feuille de route.")
    deck.kpis("Les données du réseau", [("82 %", "Trajets à l’heure"), ("28", "Départs quotidiens")])
    deck.save("Cap.pptx", sources_slide=False)
    return tmp_path / "Cap.pptx"


def test_split_cover_reports_the_visible_paper_instead_of_the_artwork_behind_it(tmp_path):
    src = _bird(tmp_path)
    deck = Presentation(src)
    assert pptx_style.background(deck.slides[0], deck.slide_width, deck.slide_height) == WHITE
    assert "background=#FFFFFF" in officemap.outline(src.read_bytes(), src.name, slide=1)["text"]
    assert office_slides.missing(deck, deck, [(1, "#" + NAVY.casefold(), None, False)]) == [
        (1, "background", "#" + NAVY.casefold()),
    ]


def test_repeated_cover_edits_keep_title_and_subtitle_legible_and_preserve_every_other_slide(tmp_path):
    src = _bird(tmp_path)
    original = src.read_bytes()
    path = src.name
    for i, color in enumerate([NAVY, WHITE, "F37021"]):
        ctx = Context(config=Config(workspace=tmp_path, audit_file=None), http=None, lang="fr")
        ops = [{"op": "set_theme", "id": "s1", "background": color}]
        if i == 0:
            ops.append({"op": "format_text", "id": "s1", "font": "Georgia"})
        result = officetools.edit(None, {"path": path, "operations": ops}, SimpleNamespace(lang="fr"), ctx)
        assert "REFUSED" not in result, result
        path, = ctx.files
        deck = Presentation(tmp_path / path)
        slide = deck.slides[0]
        assert len(deck.slides) == 2 and slide.shapes.title.text == "Cap 2027"
        assert slide.notes_slide.notes_text_frame.text == "Conserver la feuille de route."
        assert pptx_style.background(slide, deck.slide_width, deck.slide_height) == color
        visible = [s for s in slide.shapes if s.has_text_frame and s.text]
        assert len(visible) == 3
        assert all(s.text_frame.paragraphs[0].runs[0].font.name == "Georgia" for s in visible)
        assert all(birddeck._contrast(_ink(s), color) >= 4.5 for s in visible)
        if i == 1:
            assert _ink(slide.shapes.title) == NAVY
        with ZipFile(io.BytesIO(original)) as before, ZipFile(tmp_path / path) as after:
            for part in ["slides/slide2.xml", "notesSlides/notesSlide1.xml", "slideMasters/slideMaster1.xml"]:
                assert before.read("ppt/" + part) == after.read("ppt/" + part)
    assert src.read_bytes() == original


@pytest.mark.parametrize("color", [NAVY, "101020", "F37021"])
def test_clear_native_text_adapts_without_repainting_insets_links_or_invisible_shapes(color):
    doc = Presentation()
    slide = doc.slides.add_slide(doc.slide_layouts[6])
    _fill(slide.background, WHITE)
    title = _label(slide, 0.5, 0.5, "Budget")
    title.text_frame.paragraphs[0].runs[0].font.bold = True
    link = title.text_frame.paragraphs[0].add_run()
    link.text = " 2027"
    link.hyperlink.address = "https://example.invalid/2027"
    link.font.color.rgb = RGBColor.from_string(NAVY)
    box = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(4), 0, Inches(4), Inches(3))
    _fill(box, WHITE)
    _label(slide, 5, 0.5, "Sur un encart")
    _label(slide, 3, 1, "À cheval")
    filled = _label(slide, 1, 3, "Avec son fond")
    _fill(filled, WHITE)
    hidden = _label(slide, 1, 4, "Masqué")
    hidden._element.nvSpPr.cNvPr.set("hidden", "1")
    faded = _label(slide, 1, 5, "Filigrane")
    alpha = OxmlElement("a:alpha")
    alpha.set("val", "50000")
    faded._element.xpath(".//a:rPr/a:solidFill/a:srgbClr")[0].append(alpha)
    _label(slide, 1, 6, "Texte blanc", WHITE)
    result = _edit(_file(doc), color).slides[0]
    after = result.shapes[0]
    runs = after.text_frame.paragraphs[0].runs
    assert after.text == "Budget 2027" and runs[0].font.bold
    assert runs[1].hyperlink.address == link.hyperlink.address
    assert all(birddeck._contrast(str(r.font.color.rgb), color) >= 4.5 for r in runs)
    if color == "F37021":
        assert _ink(after) == NAVY  # already readable on orange
    assert [s._element.xml for s in list(result.shapes)[1:]] == [s._element.xml for s in list(slide.shapes)[1:]]


@pytest.mark.parametrize("level", ["layout", "master"])
def test_a_title_with_an_inherited_panel_keeps_its_own_ink(level):
    doc = Presentation()
    slide = doc.slides.add_slide(doc.slide_layouts[5])
    _fill(slide.background, WHITE)
    title = slide.shapes.title
    title.text = "Décisions"
    title.text_frame.paragraphs[0].runs[0].font.color.rgb = RGBColor.from_string(NAVY)
    inherited = title._base_placeholder
    if level == "master":
        inherited = inherited._base_placeholder
    _fill(inherited, WHITE)
    before = _file(doc)
    edited = _edit(before, NAVY)
    assert _ink(edited.slides[0].shapes.title) == NAVY
    with ZipFile(io.BytesIO(before)) as first, ZipFile(io.BytesIO(_file(edited))) as second:
        for path in first.namelist():
            if path.startswith(("ppt/slideLayouts/", "ppt/slideMasters/")):
                assert first.read(path) == second.read(path)


def test_native_chart_table_photo_and_notes_remain_bound_to_the_same_data_after_two_edits():
    from tests.test_pptx_text import _deck

    doc = Presentation(io.BytesIO(_deck()))
    slide = doc.slides[0]
    _fill(slide.background, WHITE)
    for run in slide.shapes[0].text_frame.paragraphs[0].runs:
        run.font.color.rgb = RGBColor.from_string(NAVY)
    before = _file(doc)
    first = _edit(before, NAVY)
    assert _ink(first.slides[0].shapes[0]) == WHITE
    second = _edit(_file(first), WHITE)
    assert _ink(second.slides[0].shapes[0]) == NAVY
    assert second.slides[0].shapes[2].table.cell(1, 1).text == "125"
    assert second.slides[0].shapes[4].chart.series[0].values == (40, 85)
    with ZipFile(io.BytesIO(before)) as src, ZipFile(io.BytesIO(_file(second))) as dst:
        for path in src.namelist():
            if path.startswith(("ppt/notesSlides/", "ppt/charts/", "ppt/embeddings/", "ppt/media/")):
                assert src.read(path) == dst.read(path)


def test_layout_artwork_under_one_caption_does_not_change_with_the_slide_background():
    doc = Presentation()
    slide = doc.slides.add_slide(doc.slide_layouts[6])
    _fill(slide.background, WHITE)
    panel = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(4), 0, Inches(4), Inches(3))
    _fill(panel, WHITE)
    panel._element.nvSpPr.cNvPr.set("id", "18")
    slide.slide_layout.shapes._spTree.append(panel._element)
    _label(slide, 0.5, 0.5, "Budget")
    _label(slide, 5, 0.5, "Sur un encart")
    edited = _edit(_file(doc), NAVY)
    assert [_ink(shape) for shape in edited.slides[0].shapes] == [WHITE, NAVY]


@pytest.mark.parametrize("theme", birddeck.THEMES)
def test_return_to_original_paper_restores_the_title_color_for_each_bird_palette(tmp_path, theme):
    source = birddeck.Deck("Cap 2027", "Transport régional", theme=theme, folder=tmp_path)
    source.cover(kicker="Comité de direction")
    source.save(sources_slide=False)
    doc = Presentation(tmp_path / "out.pptx")
    paper = pptx_style.background(doc.slides[0], doc.slide_width, doc.slide_height)
    title = _ink(doc.slides[0].shapes.title)
    assert title != paper
    for target in [title, paper]:
        doc = _edit(_file(doc), target)
        for shape in doc.slides[0].shapes:
            if shape.has_text_frame and shape.text.strip():
                assert birddeck._contrast(_ink(shape), target) >= 4.5
    assert _ink(doc.slides[0].shapes.title) == title


@pytest.mark.parametrize("level", ["layout", "master"])
def test_a_known_solid_background_can_be_inherited_without_repainting_the_template(level):
    doc = Presentation()
    slide = doc.slides.add_slide(doc.slide_layouts[6])
    owner = slide.slide_layout if level == "layout" else slide.slide_layout.slide_master
    _fill(owner.background, WHITE)
    _label(slide, 1, 1, "Décisions")
    sibling = doc.slides.add_slide(slide.slide_layout)
    _label(sibling, 1, 1, "Calendrier")
    before = _file(doc)
    edited = _edit(before, NAVY)
    assert _ink(edited.slides[0].shapes[0]) == WHITE
    assert _ink(edited.slides[1].shapes[0]) == NAVY
    with ZipFile(io.BytesIO(before)) as first, ZipFile(io.BytesIO(_file(edited))) as second:
        for path in first.namelist():
            if path.startswith(("ppt/slideLayouts/", "ppt/slideMasters/", "ppt/slides/slide2.xml")):
                assert first.read(path) == second.read(path)
