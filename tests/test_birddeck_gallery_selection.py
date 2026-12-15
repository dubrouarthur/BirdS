"""Reproduce the historic title-only cover through the native writer and editor."""
import ast
import io
import json
from types import SimpleNamespace

import pytest
from PIL import Image
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from birds.canvas import birddeck, deck_directions
from birds.harness import deckcode, deckrender
from birds.web import native_slides

TITLE = "La tour Eiffel"
SUB = "De la contestation des artistes à l’emblème technique de la France"
KICKER = "Paris, 5 avenue Anatole-France"
REFERENCE = "Fais une présentation sur les ventes dans le style de « Terres d’ocre » de la galerie Bird."


def _groups(slide):
    return [s.name for s in slide.shapes if s.shape_type == MSO_SHAPE_TYPE.GROUP]


@pytest.mark.parametrize("title,theme,name", [
    (TITLE, "print", "eiffel"), (TITLE, "linen", "eiffel"), (TITLE, "auto", "eiffel"),
    ("Les châteaux de la Loire", "print", "chateau"), ("The castles of the Loire", "auto", "chateau"),
    ("The Eiffel Tower", "corporate", "eiffel"),
])
def test_native_poster_survives_reopen_recolour_and_thumbnail(tmp_path, title, theme, name):
    deck = birddeck.Deck(title, SUB, theme=theme, folder=tmp_path)
    deck.cover(kicker=KICKER)
    deck.bullets("Une tour née dans la controverse", [
        ("La lettre", "Des artistes s’opposent à son érection."),
        ("Le retournement", "L'ouverture de la tour attire des visiteurs."),
    ], message="Une structure industrielle entre au cœur de la capitale.")
    deck.bullets("Une prouesse, étage par étage", [
        "Premier étage à 57 m du sol", "Deuxième étage à 115 m du sol", "Troisième étage à 276 m du sol"])
    deck.save(sources_slide=False)
    raw = (tmp_path / "out.pptx").read_bytes()
    meta = json.loads((tmp_path / "deck.json").read_text())
    assert not deckrender.check(raw, meta, [], "3 slides")
    first = meta["slides"][0]
    assert first["illustration"] == name
    for shape in first["boxes"]:
        if shape["role"] in {"kicker", "title", "subtitle"}:
            assert shape["x"] + shape["w"] < 7.99
            assert shape["y"] + shape["h"] <= 5.3
    pages = Presentation(io.BytesIO(raw)).slides
    assert _groups(pages[0]) == ["Bird · quays", f"Bird · {name}"]
    assert _groups(pages[1]) == ["Bird · quays"]
    assert _groups(pages[2]) == ["Bird · Dimensions"]
    assert pages[0].shapes.title.text == title
    assert SUB in [s.text for s in pages[0].shapes if s.has_text_frame]
    assert "57 m" in pages[2].notes_slide.notes_text_frame.text
    original, blocks = native_slides.process(raw, [])
    assert original == raw
    revised, updated = native_slides.process(raw, [{"id": "deck", "theme": "prism"}])
    assert Presentation(io.BytesIO(revised)).slides[0].shapes.title.text == title
    for result in (blocks, updated):
        thumbs = [b.get("thumb") for b in result if b.get("label") == "group"]
        assert len(thumbs) == 4 and all(thumbs)
    assert [b.get("thumb") for b in updated] != [b.get("thumb") for b in blocks]


@pytest.mark.parametrize("title,theme,motif", [
    ("Les forêts d’altitude", "alpine", "horizon"),
    ("La forme des fleurs", "orchid", "rosette"),
    ("Le verre en couleurs", "prism", "facets"),
    ("L’art de la gravure", "copper", "engraving"),
    ("Une saison au jardin", "modern", "orbit"),
    ("Terres d’ocre", "dune", "horizon"),
    ("Affiches en ville", "signal", "none"),
    ("Jardins du littoral", "lagoon", "horizon"),
])
def test_about_artworks_available_to_the_auto_writer_by_title(title, theme, motif):
    deck = birddeck.Deck(title, theme="auto")
    deck.cover()
    assert not deck.problems
    assert deck.theme == theme and deck.motif == motif
    assert _groups(deck.prs.slides[0]) == ([] if motif == "none" else ["Bird · " + motif])


@pytest.mark.parametrize("theme,layout,motif", [
    ("print", "auto", "none"), ("print", "poster", "auto"), ("print", "editorial", "auto"),
    ("print", "gallery", "auto"), ("dune", "auto", "auto"), ("print", "auto", "orbit"),
])
def test_explicit_choices_win_over_subject(theme, layout, motif):
    deck = birddeck.Deck(TITLE, SUB, theme=theme, motif=motif)
    deck.cover(kicker=KICKER, layout=layout)
    assert not deck.problems
    assert not deck._city and "Bird · eiffel" not in _groups(deck.prs.slides[0])


def test_picture_legacy_and_false_positive(tmp_path, monkeypatch):
    Image.new("RGB", (880, 660), "white").save(tmp_path / "photo.png")
    (tmp_path / "images.json").write_text(json.dumps([{"id": "img1", "file": "photo.png", "credit": "Collection"}]))
    deck = birddeck.Deck(TITLE, SUB, theme="print", folder=tmp_path)
    deck.cover(image="img1")
    assert not _groups(deck.prs.slides[0])
    assert any(s.shape_type == MSO_SHAPE_TYPE.PICTURE for s in deck.prs.slides[0].shapes)
    other = birddeck.Deck("Gustave Eiffel et les ponts", theme="print")
    other.cover()
    assert not other._city
    monkeypatch.setattr(birddeck, "ART_VERSION", 10)
    old = birddeck.Deck(TITLE, SUB, theme="print")
    old.cover(kicker=KICKER)
    assert not _groups(old.prs.slides[0])


@pytest.mark.parametrize("params", [', theme="linen", motif="none"', '', ',\n    theme="corporate",\n'])
def test_user_named_gallery_overrides_literal_model_default_without_retyping_data(params):
    source = f'''from birddeck import Deck
d = Deck("Été à l’atelier"{params})
d.cover(kicker="Résultats", layout="editorial")
d.bullets("Ventes", ["Les commandes progressent."])  # Garder le texte
'''
    ctx = SimpleNamespace(office_photos=[object()], request=REFERENCE)
    revised = deckcode.finish_draft(ctx, source)
    assert 'theme="dune"' in revised and 'layout="auto"' in revised and 'motif="none"' not in revised
    assert "img1" not in revised and revised.endswith("d.save()")
    assert "Été à l’atelier" in revised and '["Les commandes progressent."])  # Garder le texte' in revised
    assert deckcode.finish_draft(ctx, revised) == revised
    assert not deckcode.check(revised)


@pytest.mark.parametrize("ask", ["Refais le fichier joint. ", "Sans image. ", "Avec un fond noir. "])
def test_reference_does_not_override_edits_or_brand(ask):
    request = ask + REFERENCE
    assert not deck_directions.requested_cover(request)
    source = 'from birddeck import Deck\nd=Deck("Ventes",theme="linen")\nd.cover()\nd.save()'
    assert deckcode.finish_draft(SimpleNamespace(request=request), source) == source


@pytest.mark.parametrize("arg", ['image="img1"', 'image="generated"', '**opts'])
def test_gallery_source_does_not_discard_images_or_dynamic_code(arg):
    source = f'from birddeck import Deck\nd=Deck("Ventes",theme="linen")\nd.cover({arg})\nd.save()'
    ast.parse(source)
    assert deckcode.finish_draft(SimpleNamespace(request=REFERENCE), source) == source


def test_landmark_prompt_preserves_the_auto_path_and_stays_out_of_editor_and_style_requests():
    prompt = "Crée des diapositives sur la tour Eiffel"
    hint = deck_directions.suggest(prompt, "fr", native=True)
    assert 'theme="print", motif="auto", d.cover(layout="auto")' in hint
    assert 'theme="auto", motif="auto"' in deckcode.GUIDE
    assert "layout=" not in deck_directions.suggest(prompt, "fr", native=False)
    assert "motif=" not in deck_directions.suggest(prompt + " avec un fond blanc", "fr", native=True)
    assert not deck_directions.suggest(prompt + " sans illustration", "fr", native=True)
