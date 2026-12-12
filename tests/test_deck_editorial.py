"""First-draft feedback from native scripts. No language guessing or whole-deck rewrite."""

import json

import pytest
from pptx import Presentation

from birds.canvas.birddeck import Deck
from birds.engine import skills
from birds.harness import deckrender

POINTS = ["L’atelier du matin accueille les familles du quartier",
          "Les réservations en ligne ferment le vendredi soir"]


def _render(folder, repeated):
    deck = Deck("Les ateliers du musée", lang="fr", folder=str(folder))
    deck.cover()
    deck.bullets("Avant la visite", POINTS)
    deck.big_number("15 min", "de préparation", title="La salle ouvre avant la séance")
    left = [POINTS[1].upper() + ".", POINTS[0].replace("’", "'")] if repeated else [
        "Les familles repartent avec une carte du musée", "Une visite guidée précède la mise en pratique"]
    deck.two_columns("Deux parcours au choix", ("Open Studio", left),
                     ("Design Lab", ["Les adultes dessinent leur premier objet sur place"]))
    deck.save()
    return (folder / "out.pptx").read_bytes(), json.loads((folder / "deck.json").read_text())


def test_native_two_columns_prompts_one_local_fix_on_a_new_deck_only(tmp_path):
    raw, meta = _render(tmp_path, True)
    issues = deckrender.check(raw, meta, [], "Prépare 4 diapositives.")
    assert len(issues) == 1 and "slide 4: 2 points repeat slide 2" in issues[0]
    assert "d.compare" in issues[0] and "requested language" in issues[0]
    assert not deckrender.check(raw, meta, [], "Modifie le titre.", previous=meta)
    meta["slides"].append(meta["slides"][-1])
    assert len(deckrender.editorial_issues(meta)) == 1
    for request in ("Répète les consignes", "Reproduis les puces mot pour mot", "Repeat the instructions"):
        assert not deckrender.editorial_issues(meta, request)


def test_proper_names_are_printed_verbatim_and_never_trigger_a_fix(tmp_path):
    raw, meta = _render(tmp_path, False)
    assert not deckrender.check(raw, meta, [], "Prépare 4 diapositives.")
    slide = Presentation(tmp_path / "out.pptx").slides[3]
    assert {"Open Studio", "Design Lab"} <= {s.text for s in slide.shapes if s.has_text_frame}


def test_recap_single_echo_short_labels_and_different_amounts_are_not_duplicates():
    def slide(lines, title="Les horaires"):
        return {"layout": "bullets", "title": title, "boxes": [{"role": "item", "text": t} for t in lines]}

    cost = "La visite de groupe coûte désormais %s euros"
    first = slide([*POINTS, cost % "12,50", "Matin", "Soir"])
    for second in (slide(POINTS, "Récapitulatif"), slide([POINTS[1], cost % "12,05", "Matin", "Soir"]),
                   slide(["Matin", "Soir"]), slide([*POINTS, "Salle verte", "Salle bleue"])):
        assert not deckrender.editorial_issues({"slides": [first, second]})


@pytest.mark.parametrize(("lang", "phrase"), [("fr", "dans la langue demandée"), ("en", "in the requested language")])
def test_first_draft_guidance_covers_headers_and_shared_criteria(lang, phrase):
    guide = skills.render("bird-deck", lang)
    assert phrase in guide and "d.compare" in guide
    hint = deckrender.draft_hint("Prépare une présentation pour choisir un trajet.")
    assert "headers in the requested language" in hint and "d.compare" in hint
