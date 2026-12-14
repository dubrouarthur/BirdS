"""Measure the actual native shapes, not only the palette selected by the agent."""
import json

import pytest
from PIL import Image
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from birds.canvas import birddeck
from birds.harness import deckrender

NEW_THEMES = ("alpine", "lagoon", "dune", "copper", "prism", "orchid", "linen", "signal")
POINTS = [("Apprendre", "Les artisans montrent leurs gestes aux visiteurs."),
          ("Pratiquer", "Les habitants utilisent les outils sur place."),
          ("Partager", "Les écoles exposent les pièces réalisées.")]
SUMMARY = "Ouvrir l’atelier le samedi pour accueillir les familles."


def _native(folder, theme):
    d = birddeck.Deck("Le travail du lin", "De la plante à la toile", theme=theme, folder=folder)
    d.cover(kicker="Matières")
    d.bullets("Un atelier dans chaque quartier", POINTS, kicker="Accès au public",
              message=SUMMARY, source="Calendrier des ateliers")
    d.bullets("Un réseau de proximité", ["Les bibliothèques relaient les inscriptions.",
                                         "Les associations organisent les visites scolaires."])
    d.save(sources_slide=False)
    path = folder / "out.pptx"
    info = json.loads((folder / "deck.json").read_text())
    assert not deckrender.check(path.read_bytes(), info, [], suggestions=[])
    return Presentation(path).slides, info["slides"]


def _groups(slide):
    return [shape for shape in slide.shapes if shape.shape_type == MSO_SHAPE_TYPE.GROUP]


@pytest.mark.parametrize("theme", NEW_THEMES)
def test_new_native_themes_pass_contrast_and_keep_every_fact_editable(tmp_path, theme):
    palette = birddeck.THEMES[theme]
    for background in ("bg", "tint"):
        for ink in ("ink", "head", "accent", "muted"):
            assert birddeck._contrast(palette[ink], palette[background]) >= 4.5
    for ink in ("on-dark", "accent2"):
        assert birddeck._contrast(palette[ink], palette["dark"]) >= 4.5
    series = palette["chart"].split(",")
    assert len(set(series)) == 6 and all(birddeck._contrast(c, palette["bg"]) >= 3 for c in series)
    slides, _ = _native(tmp_path, theme)
    cover, argument, notes = slides
    assert cover.shapes.title.text == "Le travail du lin"
    assert all(sh.shape_type != MSO_SHAPE_TYPE.PICTURE for slide in slides for sh in slide.shapes)
    cells = {sh.text: sh for sh in argument.shapes if sh.has_text_frame and sh.text}
    assert SUMMARY in cells and all(t in cells for row in POINTS for t in row)
    assert "Calendrier des ateliers" in argument.notes_slide.notes_text_frame.text
    if theme in {"alpine", "lagoon", "dune"}:
        horizon, = _groups(cover)
        assert horizon.top > cover.shapes.title.top + cover.shapes.title.height
        assert len(horizon.shapes) == 5
        assert len(_groups(argument)) == len(_groups(notes)) == 1
        assert len({cells[text].top for _, text in POINTS}) == 3
        assert all(cells[text].left >= _groups(argument)[0].width for _, text in POINTS)
    elif theme in {"orchid", "copper", "prism"}:
        plate, = _groups(cover)
        assert plate.left + plate.width < cover.shapes.title.left
        assert len(plate.shapes) >= 12
        assert cells[SUMMARY].top > max(cells[text].top for _, text in POINTS)
        assert len({cells[text].left for _, text in POINTS}) == 3
    else:
        assert not _groups(cover)
        assert cells[SUMMARY].top < min(cells[text].top for _, text in POINTS)
        assert len({cells[text].left for _, text in POINTS}) == 3


def test_replay_preserves_the_original_opening_and_list_before_version_nine(monkeypatch, tmp_path):
    now, _ = _native(tmp_path, "night")
    monkeypatch.setattr(birddeck, "ART_VERSION", 8)
    old, _ = _native(tmp_path, "night")
    assert old[0].shapes.title.left < _groups(old[0])[0].left
    assert now[0].shapes.title.left > _groups(now[0])[0].left
    assert any(" — " in s.text for s in old[1].shapes if s.has_text_frame)
    assert not any(" — " in s.text for s in now[1].shapes if s.has_text_frame)


def test_literal_copy_and_explicit_motif_choice_take_precedence(tmp_path):
    deck = birddeck.Deck("Le site pilote", theme="dune", motif="none", folder=tmp_path)
    deck.cover()
    copy = ["Préparer les plantations", "Réserver un emplacement pour le jardin partagé"]
    deck.bullets("Au programme", copy, literal=True)
    deck.save()
    assert not any(_groups(slide) for slide in Presentation(tmp_path / "out.pptx").slides)
    assert [b["text"] for b in deck.slides[1]["boxes"] if b["role"] == "item"] == copy
    assert len([b for b in deck.slides[1]["boxes"] if b["role"] == "marker"]) == 2


def test_catalogue_cover_keeps_the_complete_media_and_credit(tmp_path):
    credit = "Atelier de tissage, image de démonstration"
    image = tmp_path / "sample.png"
    Image.new("RGB", (580, 820), "navy").save(image)
    (tmp_path / "images.json").write_text(json.dumps([{"id": "img1", "file": image.name, "credit": credit}]))
    d = birddeck.Deck("Le travail du lin", "De la plante à la toile", theme="linen", folder=tmp_path)
    d.cover(image="img1", kicker="Ateliers")
    d.save(sources_slide=False)
    slide = Presentation(tmp_path / "out.pptx").slides[0]
    pic, = (s for s in slide.shapes if s.shape_type == MSO_SHAPE_TYPE.PICTURE)
    text, = (s for s in slide.shapes if s.has_text_frame and s.text == credit)
    assert text.top > pic.top + pic.height
    assert pic.left + pic.width < slide.shapes.title.left
    assert pic.image.blob == image.read_bytes() and credit in slide.notes_slide.notes_text_frame.text
    assert not any((pic.crop_left, pic.crop_right, pic.crop_top, pic.crop_bottom))
