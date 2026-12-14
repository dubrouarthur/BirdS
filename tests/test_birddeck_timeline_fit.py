"""A long caption should use the spare height in the other timeline rows."""

import json

import pytest
from pptx import Presentation

from birds.canvas import birddeck
from birds.harness import deckrender

BUILD = [
    ("1884", "Les ingénieurs dessinent le premier projet."),
    ("1886", "Le concours retient la proposition de l’entreprise Eiffel."),
    ("Janvier 1887", "Les ouvriers creusent les fondations."),
    ("Décembre 1887", "Les quatre piliers inclinés se rejoignent au niveau du premier étage. Les équipes ajustent "
                      "l’assemblage au moyen de vérins hydrauliques placés sous les pieds de la tour afin de faire "
                      "coïncider les points de fixation."),
    ("1888", "Le deuxième étage est achevé."),
    ("Mars 1889", "Gustave Eiffel inaugure la tour."),
]
RADIO = [
    ("1889", "Les premières observations météorologiques commencent au sommet."),
    ("1898", "Eugène Ducretet établit une liaison de télégraphie sans fil entre la tour Eiffel et le Panthéon. "
             "L’expérience démontre l’intérêt du monument pour transmettre des signaux à distance sans installer "
             "de fil entre les deux édifices."),
    ("1903", "Gustave Ferrié poursuit les essais radio."),
    ("1921", "Radio Tour Eiffel diffuse ses premières émissions."),
    ("1935", "Les premiers essais de télévision ont lieu."),
    ("2022", "Une nouvelle antenne est installée au sommet."),
]


def test_two_dense_timelines_keep_the_requested_eight_slides_and_the_editable_copy(tmp_path):
    deck = birddeck.Deck("La tour Eiffel", folder=str(tmp_path))
    deck.cover()
    deck.bullets("La structure ajourée", ["Quatre piliers", "Des poutres en treillis"])
    deck.timeline("La tour prend forme en cinq ans", BUILD, notes="Chronologie du chantier.")
    deck.big_number("18 038", "pièces métalliques", title="Des pièces préparées en usine")
    deck.two_columns("Une structure ajourée", ("Les poutres", ["Éléments rivetés"]), ("Le vent", ["Surface réduite"]))
    deck.timeline("Les usages scientifiques de la tour", RADIO, notes="Chronologie de la radio.")
    deck.steps("Le parcours", ["Le parvis", "Le premier étage", "Le sommet"])
    deck.closing("Un monument en constante évolution", ["La structure ajourée", "Les usages scientifiques"])
    deck.save(sources_slide=False)
    manifest = json.loads((tmp_path / "deck.json").read_text())
    output = tmp_path / "out.pptx"
    slides = Presentation(output).slides
    assert len(slides) == 8
    assert not deckrender.check(output.read_bytes(), manifest, [], "Fais 8 diapositives.", suggestions=[])
    for index, events in ((2, BUILD), (5, RADIO)):
        slide = slides[index]
        assert "Chronologie" in slide.notes_slide.notes_text_frame.text
        texts = [s.text for s in slide.shapes if s.has_text_frame and s.text]
        assert texts[1:13] == [part for pair in events for part in pair]
        rows = [b for b in manifest["slides"][index]["boxes"] if b["role"] == "event"]
        assert len(rows) == 6 and len({b["pt"] for b in rows}) == 1
        assert rows[0]["pt"] >= 16
        assert max(b["h"] for b in rows) > 2 * min(b["h"] for b in rows)
        assert all(b["y"] + b["h"] <= birddeck.CONTENT_BOTTOM for b in rows)
        for box, (_, text) in zip(rows, events, strict=True):
            assert birddeck.text_height([text], box["w"], box["pt"]) <= box["h"] + .001


def test_timeline_that_still_cannot_fit_is_never_delivered(tmp_path):
    deck = birddeck.Deck("La tour Eiffel", folder=str(tmp_path))
    deck.cover()
    deck.timeline("La vie du monument", [(d, t * 5) for d, t in BUILD])
    with pytest.raises(birddeck.DeckError, match="event text .* does not fit"):
        deck.save()
    assert not (tmp_path / "out.pptx").exists()
