"""An editable timeline conclusion must clear all captions and their source line."""

import json

import pytest
from pptx import Presentation

from birds.canvas import birddeck
from birds.harness import deckrender

TITLE = "Six décennies d'histoire"
MESSAGE = "Une ligne à fréquence métronomique, pensée comme un métro de surface"
NOTE = "Exemple de mise en page sur les transports."
EVENTS = [
    ("1963", "Création du premier réseau"),
    ("1975", "Ouverture de la gare routière"),
    ("1989", "Des bus pour les quartiers nord"),
    ("2000", "Création du service de nuit"),
    ("2010", "De nouvelles correspondances"),
    ("2019", "Mise en service du bus express"),
]


def _deck(folder):
    deck = birddeck.Deck("Les bus à Aix-en-Provence", folder=str(folder))
    deck.source(2, "Chronologie")
    deck.source(3, "Transports")
    deck.cover()
    return deck


def _read(deck, folder):
    deck.save(sources_slide=False)
    file = folder / "out.pptx"
    manifest = json.loads((folder / "deck.json").read_text())
    assert not deckrender.check(file.read_bytes(), manifest, [], suggestions=[])
    return list(Presentation(file).slides)[1:]


def _texts(slide):
    return [s.text for s in slide.shapes if s.has_text_frame and s.text]


@pytest.mark.parametrize("events", [EVENTS[:3], EVENTS, ["1963", "2019"]])
def test_timeline_with_a_takeaway_keeps_dates_captions_and_sources_editable(tmp_path, events):
    deck = _deck(tmp_path)
    deck.timeline(TITLE, events, message=MESSAGE, source=[2, 3], notes=NOTE)
    slide, = _read(deck, tmp_path)
    expected = [part for ev in events for part in ([ev] if isinstance(ev, str) else ev)]
    assert _texts(slide)[:len(expected) + 2] == [TITLE, *expected, MESSAGE]
    assert NOTE in slide.notes_slide.notes_text_frame.text
    boxes = deck.slides[1]["boxes"]
    takeaway, = [b for b in boxes if b["role"] == "message"]
    source, = [b for b in boxes if b["role"] == "source"]
    assert "[2] Chronologie" in source["text"] and "[3] Transports" in source["text"]
    assert takeaway["y"] + takeaway["h"] < source["y"]
    assert all(b["y"] + b["h"] < takeaway["y"] for b in boxes if b["role"] in ("date", "event"))


def test_takeaway_can_wrap_over_two_lines_without_hiding_sources(tmp_path):
    deck = _deck(tmp_path)
    message = MESSAGE + " et adaptée aux heures de pointe sur les axes les plus fréquentés."
    deck.timeline(TITLE, EVENTS, message=message, source=[2, 3])
    slide, = _read(deck, tmp_path)
    assert message in _texts(slide)
    takeaway, = [b for b in deck.slides[1]["boxes"] if b["role"] == "message"]
    assert len(birddeck.wrap(message, takeaway["w"], takeaway["pt"], True)) == 2
    assert birddeck.text_height([message], takeaway["w"], takeaway["pt"], True) <= takeaway["h"]


@pytest.mark.parametrize("count,dense", [(13, False), (6, True)])
def test_timeline_paginates_before_drawing_and_closes_only_the_last_page(tmp_path, count, dense):
    deck = _deck(tmp_path)
    detail = " Les équipes adaptent le parcours aux nouveaux arrêts et aux besoins des habitants."
    events = [(str(2000 + i), f"Ligne {i + 1}" + (detail * 2 if dense else "")) for i in range(count)]
    deck.timeline(TITLE, events, message=MESSAGE, source=[2, 3], notes=NOTE)
    slides = _read(deck, tmp_path)
    assert len(slides) >= 2
    expected = [part for ev in events for part in ev]
    assert [s for slide in slides for s in _texts(slide) if s in expected] == expected
    for i, slide in enumerate(slides):
        assert _texts(slide).count(MESSAGE) == int(i == len(slides) - 1)
        assert (NOTE in slide.notes_slide.notes_text_frame.text) == (i == 0)
        assert any("[2] Chronologie" in s and "[3] Transports" in s for s in _texts(slide))
        assert bool(deck.slides[i + 1].get("continuation")) == bool(i)


def test_earlier_positional_arguments_and_empty_message_keep_the_same_slide(tmp_path):
    deck = _deck(tmp_path)
    deck.timeline(TITLE, EVENTS, "Historique", [2, 3], NOTE)
    original, = _read(deck, tmp_path)
    revised = _deck(tmp_path)
    revised.timeline(TITLE, EVENTS, "Historique", [2, 3], NOTE, message="")
    same, = _read(revised, tmp_path)
    assert original._element.xml == same._element.xml
