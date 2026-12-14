"""Auto covers use subject and copy without disturbing photos or an explicit composition."""
import json

import pytest
from PIL import Image
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from birds.canvas import birddeck
from birds.harness import deckrender
from birds.web import native_slides

SUBTITLE = "Histoire, préparation et variantes d'une pâte farcie millénaire"


def _example(folder, *, theme="warm", motif="auto", layout="auto", image=None):
    d = birddeck.Deck("Ravioli", SUBTITLE, theme=theme, motif=motif, folder=folder)
    d.cover(kicker="Spécialité culinaire", layout=layout, image=image)
    d.bullets("Préparation", ["Abaisser la pâte", "Répartir la farce", "Former les carrés"])
    d.save(sources_slide=False)
    path = folder / "out.pptx"
    raw = path.read_bytes()
    info = json.loads((folder / "deck.json").read_text())
    assert not deckrender.check(raw, info, [], suggestions=[])
    slide = Presentation(path).slides[0]
    assert slide.shapes.title.text == d.title
    assert SUBTITLE in [s.text for s in slide.shapes if s.has_text_frame]
    groups = {s.name: s for s in slide.shapes if s.shape_type == MSO_SHAPE_TYPE.GROUP}
    return slide, groups, raw


@pytest.mark.parametrize("motif", ["auto", "arches"])
def test_culinary_cover_is_editable_in_the_export_and_visible_in_the_editor(tmp_path, motif):
    slide, groups, raw = _example(tmp_path, motif=motif)
    plate = groups["Bird · still-life"]
    assert len(plate.shapes) == 19
    assert plate.left + plate.width < slide.shapes.title.left
    assert ("Bird · arches" in groups) == (motif == "arches")
    assert not any(s.shape_type == MSO_SHAPE_TYPE.PICTURE for s in slide.shapes)
    preserved, blocks = native_slides.process(raw, [])
    assert raw == preserved
    thumbs = [b.get("thumb") for b in blocks if b["page"] == 1 and b.get("label") == "group"]
    assert len(thumbs) == len(groups) and all(thumbs)


@pytest.mark.parametrize("motif,layout", [("none", "auto"), ("orbit", "auto"), ("auto", "editorial"),
                                           ("auto", "poster"), ("auto", "gallery")])
def test_user_choices_precede_copy_based_art(tmp_path, motif, layout):
    _, groups, _ = _example(tmp_path, motif=motif, layout=layout)
    expected = {"Bird · orbit"} if motif == "orbit" else {"Bird · arches"} if layout == "gallery" else set()
    assert set(groups) == expected


def test_a_real_picture_and_its_credit_take_precedence_over_derived_art(tmp_path):
    picture = tmp_path / "pasta.png"
    Image.new("RGB", (840, 600), "orange").save(picture)
    credit = "Atelier de cuisine"
    (tmp_path / "images.json").write_text(json.dumps([{"id": "img1", "file": picture.name, "credit": credit}]))
    slide, groups, _ = _example(tmp_path, image="img1")
    image, = [s for s in slide.shapes if s.shape_type == MSO_SHAPE_TYPE.PICTURE]
    assert not groups and image.image.blob == picture.read_bytes()
    assert credit in slide.notes_slide.notes_text_frame.text


def test_older_script_keeps_its_arch_and_title_order(monkeypatch, tmp_path):
    monkeypatch.setattr(birddeck, "ART_VERSION", 9)
    slide, groups, _ = _example(tmp_path)
    assert set(groups) == {"Bird · arches"}
    assert slide.shapes.title.left + slide.shapes.title.width < groups["Bird · arches"].left


@pytest.mark.parametrize("theme", ["linen", "print", "signal"])
def test_culinary_subject_works_in_typographic_themes_unless_art_is_disabled(theme, tmp_path):
    _, groups, _ = _example(tmp_path, theme=theme)
    assert set(groups) == {"Bird · still-life"}
    _, groups, _ = _example(tmp_path, theme=theme, motif="none")
    assert not groups


def test_revenue_is_not_a_recipe():
    deck = birddeck.Deck("Les recettes fiscales", theme="warm")
    deck.cover()
    assert not any(shape.name == "Bird · still-life" for shape in deck.prs.slides[0].shapes)


@pytest.mark.parametrize("theme", ["corporate", "warm", "modern", "forest", "citron", "atlas"])
def test_automatic_composition_follows_the_brief_even_with_a_fixed_palette(theme):
    def cover(title):
        d = birddeck.Deck(title, theme=theme)
        d.cover()
        assert not d.problems
        return d.prs.slides[0]

    report = cover("Bilan annuel")
    art, = [s for s in report.shapes if s.shape_type == MSO_SHAPE_TYPE.GROUP]
    assert art.left + art.width < report.shapes.title.left
    poster = cover("Festival des arts")
    assert str(poster.shapes[1].fill.fore_color.rgb) == birddeck.THEMES[theme]["accent"]
    editorial = cover("Les nouveaux usages du numérique dans les entreprises locales")
    assert str(editorial.shapes[1].fill.fore_color.rgb) == birddeck.THEMES[theme]["bg"]
    assert editorial.shapes.title.width.inches > report.shapes.title.width.inches
