"""Revue du canevas du 03/12/2026 (2e passe): a move said « en 2 », a slide added « à la fin », the cover's picture
replaced, the wording of a picture added, and a phone's deliverable kept in hand after an answer with no card.

The fixed set and its numbers: scripts/bench_slide_numbers.py, docs/measures/canvas-review-pass2-2026-12-03.md."""

import pytest

from birds.canvas import intents, patch, turn
from scripts.bench_slide_numbers import _canvas, _deck


def _plan(words, lang="fr", **canvas):
    return turn.plan(words, {**_canvas(_deck()), **canvas}, lang)


@pytest.mark.parametrize("words,lang,after", [
    ("Déplace la 7 en 2", "fr", "start"),
    ("Déplace la diapo 7 en 2", "fr", "start"),
    ("Déplace la 3 en 5", "fr", "b4"),
    ("Passe la diapo 6 en 3e position", "fr", "b1"),
    ("Move slide 7 to 2", "en", "start"),
])  # fmt: skip
def test_a_move_to_a_bare_position_is_applied(words, lang, after):
    p = _plan(words, lang)
    assert p is not None and p.mode == "direct", p
    assert p.ops[0]["op"] == "move" and p.ops[0]["after"] == after


def test_a_bare_position_is_an_edit_of_the_open_deck_but_not_a_count():
    assert intents.edit_ask("Déplace la 7 en 2", "deck")
    # « en 2 colonnes » is a layout, never a move
    p = _plan("Mets la diapo 3 en 2 colonnes")
    assert p.mode == "direct" and p.ops[0]["op"] == "layout"
    # a move relative to another slide keeps its anchor (« avant la 2 »), the position reader stays out of it
    assert patch.position_said("Déplace la 5 avant la 2") is None


@pytest.mark.parametrize("words,lang", [
    ("Ajoute une diapo sur les coûts à la fin", "fr"),
    ("Ajoute une diapositive tout à la fin sur les coûts", "fr"),
    ("Add a slide about costs at the end", "en"),
])  # fmt: skip
def test_at_the_end_is_after_the_closing_slide(words, lang):
    ops, _ = patch.parse_patch("# Les coûts\n- Achat", _deck(), words)
    assert ops and ops[0]["after"] == "end"


def test_with_no_place_said_a_new_slide_still_goes_before_the_closing_one():
    ops, _ = patch.parse_patch("# Les coûts\n- Achat", _deck(), "Ajoute une diapo sur les coûts")
    assert ops[0]["after"] == "b5"


@pytest.mark.parametrize("words,lang,said", [
    ("Remplace l'image de la diapo 1", "fr", "Je cherche une autre photo de couverture."),
    ("Change la photo de couverture", "fr", "Je cherche une autre photo de couverture."),
    ("Replace the picture on slide 1", "en", "Looking for another cover picture."),
])  # fmt: skip
def test_the_cover_picture_is_searched_again(words, lang, said):
    p = _plan(words, lang)
    assert p.mode == "direct" and p.ops == [{"op": "cover_image", "query": "", "again": True}]
    assert p.said == said
    doc, done, failed = patch.apply_all(_deck(), p.ops)
    assert done == ["cover_image"] and not failed
    assert doc["cover"] == {"query": "vélo ville", "exclude": ["w1"]}  # the one shown is never found again


def test_a_cover_picture_put_back_after_it_was_removed():
    deck = _deck()
    deck["cover"]["off"] = True
    p = turn.plan("Remplace la photo de couverture par une photo de tramway", _canvas(deck), "fr")
    assert p.ops == [{"op": "cover_image", "query": "tramway", "again": False}]
    assert p.said == "Je cherche une photo de couverture."
    doc, _, _ = patch.apply_all(deck, p.ops)
    assert doc["cover"] == {"query": "tramway"}


@pytest.mark.parametrize("words,lang,said,label", [
    ("Ajoute une image à la diapositive 4", "fr", "Je cherche une image pour la diapositive 4.", "Image ajoutée"),
    ("Remplace l'image de la diapo 2", "fr", "Je cherche une autre image pour la diapositive 2.", "Image remplacée"),
    ("Add a picture to slide 4", "en", "Looking for a picture for slide 4.", "Picture added"),
])  # fmt: skip
def test_a_picture_for_a_slide_without_one_is_not_another_one(words, lang, said, label):
    p = _plan(words, lang)
    assert p.mode == "direct" and p.said == said and p.label == label


def test_a_phone_sends_the_deck_in_hand_and_a_named_edit_applies():
    # canvas.js payload: a phone's sheet closed, the deliverable in hand goes whole with ``open`` False
    p = _plan("Remplace l'image de la diapo 1", open=False)
    assert p.mode == "direct" and p.ops[0]["op"] == "cover_image"
    p = _plan("Déplace la 7 en 2", open=False)
    assert p.mode == "direct" and p.ops[0]["op"] == "move"
    # an ordinary message stays an ordinary turn, the deck being held is no reason to edit it
    assert _plan("Quel temps fera-t-il demain à Lyon ?", open=False) is None
    # a reference alone (a laptop whose panel was closed by hand) still reopens it
    ref = {"ref": True, "aid": "a" + "1" * 12, "kind": "deck", "version": 1, "open": False}
    assert turn.plan("Remplace l'image de la diapo 1", ref, "fr").mode == "reopen"


# Contre-revue du 03/12/2026: the new readings never catch ordinary chat, nor another object than the deck


@pytest.mark.parametrize("words", [
    "Déplace le 15 en 16",  # a date
    "Je voudrais déplacer le rendez-vous de la 2 à la 4",
    "Move the meeting from the 3 to the 5",
    "échange la 4 et la 5 de mon tableau Excel",
    "Inverse le 2 et le 3 dans la liste",
])  # fmt: skip
def test_a_move_of_something_else_is_no_edit_of_the_held_deck(words):
    assert not intents.edit_ask(words, "deck", shown=False)
    assert _plan(words, open=False) is None


def test_another_object_is_no_move_of_the_shown_deck_either():
    assert _plan("échange la 4 et la 5 de mon tableau Excel") is None
    # the slides by number stay a move on a phone, the deck named or not
    for words in ("Inverse la 3 et la 4 de ma présentation", "Swap slides 3 and 4", "Déplace la diapo 7 en 2"):
        assert intents.edit_ask(words, "deck", shown=False), words


@pytest.mark.parametrize("words", [
    "Ajoute une diapo sur les coûts, en fin de compte c'est le plus important",
    "Ajoute une diapo sur les risques à la fin de la diapo 3",
    "Add a slide at the end of the methods part",
])  # fmt: skip
def test_the_end_of_something_else_is_not_the_end_of_the_deck(words):
    ops, _ = patch.parse_patch("# Les coûts\n- Achat", _deck(), words)
    assert ops and ops[0]["after"] != "end"


def test_the_end_of_the_deck_said_in_full_is_the_end():
    for words in ("Ajoute une diapo à la fin de la présentation", "Add a slide at the end of the deck"):
        ops, _ = patch.parse_patch("# Les coûts\n- Achat", _deck(), words)
        assert ops[0]["after"] == "end", words


@pytest.mark.parametrize("words", [
    "Change la légende de la photo de couverture",
    "Mets l'image de couverture à droite",
    "Agrandis la photo de couverture",
])  # fmt: skip
def test_a_change_of_the_cover_picture_itself_is_no_new_search(words):
    p = _plan(words)
    assert not (p and p.ops and p.ops[0].get("op") == "cover_image"), p


@pytest.mark.parametrize("words,query", [
    ("Mets une photo de tramway en couverture", "tramway"),
    ("Mets une photo du Vieux-Port comme couverture", "Vieux-Port"),
])  # fmt: skip
def test_the_cover_picture_named_is_the_one_searched(words, query):
    p = _plan(words)
    assert p.ops == [{"op": "cover_image", "query": query, "again": False}]


def test_another_cover_drawn_in_the_demo_gets_its_own_id():
    # the demo draws « g<n> » for « w<n> »: the cover searched again took « g1 », the id of the picture it replaced,
    # the browser kept that one and the panel never went back to the cover (contre-revue 03/12/2026)
    from birds.canvas import images

    deck = _deck()
    deck["cover"] = {"query": "vélo ville", "media": "g1"}
    deck["media"] = {"g1": {"kind": "gen", "alt": "vélo ville"}}
    doc, _, _ = patch.apply_all(deck, [{"op": "cover_image", "query": "", "again": True}])
    images.resolve(doc, images.finder("demo"))
    assert doc["cover"]["media"] not in (None, "g1")
