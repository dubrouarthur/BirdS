"""Reopen the native Office shapes, including replays from before the layout change."""

import json

import pytest
from PIL import Image
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from birds.canvas import birddeck
from birds.harness import deckcode, deckrender


def test_single_takeaway_does_not_require_padding(tmp_path):
    d = birddeck.Deck("Les horaires du musée", folder=tmp_path)
    d.cover()
    d.closing("Les horaires s’allongent le samedi", ["Les visites sont possibles jusqu’à 20 heures."])
    d.save()
    _, meta = _read(tmp_path)
    roles = [b["role"] for b in meta["slides"][1]["boxes"]]
    assert "index" not in roles and "takeaway" in roles
    assert not deckrender.conflicts(meta)


def test_incompatible_counts_are_caught_in_the_actual_shapes(tmp_path):
    d = birddeck.Deck("Le chantier", folder=tmp_path)
    d.cover()
    d.closing("Bilan du chantier", ["Un seul accident mortel durant la construction",
                                   "Aucun accident mortel durant la construction"])
    d.save()
    _, meta = _read(tmp_path)
    assert "slide 2: conflicting counts" in deckrender.conflicts(meta)[0]
    for b in meta["slides"][1]["boxes"]:
        if b.get("text", "").startswith("Aucun"):
            b["text"] = "Aucun accident mortel durant la rénovation"
    assert not deckrender.conflicts(meta)


def _read(folder):
    data = (folder / "out.pptx").read_bytes()
    manifest = json.loads((folder / "deck.json").read_text())
    prs = Presentation(folder / "out.pptx")
    assert not deckrender.check(data, manifest, [], f"{len(prs.slides)} slides")
    return prs, manifest


def _roles(entry, role):
    return [b for b in entry["boxes"] if b["role"] == role]


@pytest.mark.parametrize("theme", ["warm", "night", "corporate"])
def test_short_statements_and_long_dates_use_their_own_measure(tmp_path, theme):
    deck = birddeck.Deck("Navigation", theme=theme, folder=str(tmp_path))
    deck.cover()
    deck.big_number("88 m", "de hauteur", context="Mesure prise depuis le quai", title="Le mât domine le port")
    deck.timeline("Dates de construction", [("18 février 1691", "Commande du navire"),
                                           ("1695", "Essai en mer"), ("1695", "Première traversée")])
    deck.timeline("Années clés", [("1691", "Commande"), ("1695", "Traversée")])
    deck.two_columns("Temps de traversée", ("Voile", ["Sept semaines"]), ("Vapeur", ["Douze jours"]),
                     message="La liaison devient plus régulière.")
    deck.closing("Les traversées", ["Un trajet plus court", "Un horaire régulier"], call="Le prochain pas")
    deck.save()
    prs, manifest = _read(tmp_path)
    _, stat, dates, years, comparison, end = manifest["slides"]
    assert manifest["art_version"] == 3
    metric, = _roles(stat, "value")
    assert metric["pt"] >= 158 and metric["y"] + metric["h"] <= _roles(stat, "label")[0]["y"]
    date_rows = _roles(dates, "date")
    assert [b["text"] for b in date_rows] == ["18 février 1691", "1695", "1695"]
    assert len({b["y"] for b in date_rows}) == 3
    assert [b["y"] for b in date_rows] == [b["y"] for b in _roles(dates, "event")]
    assert not _roles(dates, "line")
    assert min(b["pt"] for b in _roles(years, "date")) >= 38
    assert len({b["y"] for b in _roles(years, "date")}) == 1
    left, right = _roles(comparison, "item")
    assert left["pt"] == right["pt"] >= 34 and not _roles(comparison, "marker")
    assert not _roles(end, "call") and "Le prochain pas" not in end["notes"]
    assert "Sept semaines" in [s.text for s in prs.slides[4].shapes if s.has_text_frame]
    assert all(sh.shape_type != MSO_SHAPE_TYPE.PICTURE for slide in prs.slides for sh in slide.shapes)


def test_portrait_spans_the_cover_without_cropping_or_obscuring_the_credit(tmp_path):
    Image.new("RGB", (480, 900), "silver").save(tmp_path / "view.png")
    credit = "Photographie du port · CC BY 4.0"
    (tmp_path / "images.json").write_text(json.dumps([{"id": "img1", "file": "view.png", "credit": credit}]))
    deck = birddeck.Deck("Le port au fil du temps", "Histoire du commerce maritime", folder=str(tmp_path))
    deck.cover(image="img1", kicker="Nantes")
    deck.closing("Navigation", ["Les marées", "Les vents"], call="Prochaine étape : choisir le jour du départ.")
    deck.save(sources_slide=False)
    prs, manifest = _read(tmp_path)
    cover = prs.slides[0]
    picture, = (s for s in cover.shapes if s.shape_type == MSO_SHAPE_TYPE.PICTURE)
    assert picture.height == prs.slide_height and picture.top == 0
    assert picture.left + picture.width == pytest.approx(prs.slide_width, abs=1)
    assert picture.image.blob == (tmp_path / "view.png").read_bytes()
    assert not any((picture.crop_left, picture.crop_right, picture.crop_top, picture.crop_bottom))
    assert all(s.left + s.width <= picture.left for s in cover.shapes if s.has_text_frame and s.text)
    assert credit in cover.notes_slide.notes_text_frame.text
    assert _roles(manifest["slides"][1], "call")[0]["text"].startswith("Prochaine étape : choisir")


def test_replaying_a_previously_delivered_file_keeps_its_layout(monkeypatch, tmp_path):
    script = "from birddeck import Deck"
    assert deckcode._runnable(script) == deckcode._runnable(script, {"art_version": 3})
    assert "_m.ART_VERSION = 2;" in deckcode._runnable(script, {"art_version": 2})
    assert "_m.ART_VERSION = 1;" in deckcode._runnable(script, {})
    assert "untrusted" not in deckcode._runnable(script, {"art_version": "untrusted"})
    monkeypatch.setattr(birddeck, "ART_VERSION", 1)
    deck = birddeck.Deck("Navigation", folder=str(tmp_path))
    deck.cover()
    deck.two_columns("Deux époques", ("Voile", ["Sept semaines"]), ("Vapeur", ["Douze jours"]))
    deck.save()
    _, manifest = _read(tmp_path)
    assert manifest["art_version"] == 1
    assert len(_roles(manifest["slides"][1], "marker")) == 2


@pytest.mark.parametrize("index", [True, False])
def test_title_and_closing_accept_sources_like_other_slide_methods(tmp_path, index):
    deck = birddeck.Deck("Navigation", folder=str(tmp_path))
    deck.source(1, "Archives", "https://example.org/archives")
    deck.cover(notes="Plan de la visite", source=1)
    deck.section("Cartes", source="Atlas du port", notes="Localiser les passes.")
    deck.closing("Deux itinéraires", ["Vers la côte", "Au large"], source=1)
    deck.save(sources_slide=index)
    prs, manifest = _read(tmp_path)
    assert len(prs.slides) == (4 if index else 3)
    assert "Archives" in prs.slides[0].notes_slide.notes_text_frame.text
    assert "Atlas du port" in prs.slides[1].notes_slide.notes_text_frame.text
    assert "Localiser les passes." in prs.slides[1].notes_slide.notes_text_frame.text
    assert "Archives" in _roles(manifest["slides"][2], "source")[0]["text"]
    references = (_roles(manifest["slides"][-1], "source-list")[0]["text"] if index
                  else prs.slides[-1].notes_slide.notes_text_frame.text)
    assert "https://example.org/archives" in references
