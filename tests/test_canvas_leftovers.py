"""Contre-revue du canevas du 03/12/2026 (restes): a move that names another object, a picture's treatment, a picture
copied from another slide, the article of a picture searched, a move that changes nothing.

The fixed set and its numbers: scripts/bench_canvas_leftovers.py, docs/measures/canvas-leftovers-2026-12-03.md."""

import copy
from types import SimpleNamespace

import pytest

from birds.canvas import images, intents, patch, turn
from scripts import bench_canvas_leftovers as B


def _plan(words, lang="fr", doc=None):
    return turn.plan(words, {"aid": "a" + "1" * 12, "version": 1, "doc": copy.deepcopy(doc or B.DECK), "open": True},
                     lang)  # fmt: skip


# 1. another object named: the slides never move -----------------------------------------------------------------


@pytest.mark.parametrize("case", B.MOVE_NO)
def test_a_move_of_another_object_never_moves_the_slides(case):
    assert not B.move_touched(case), B._got(*case)


@pytest.mark.parametrize("case", B.MOVE_YES)
def test_the_slides_moved_by_number_still_move(case):
    assert B.move_ok(case), B._got(case[0], case[1])


def test_the_object_of_a_move_is_read_after_its_verb():
    assert intents.move_object("Move the meeting from the 3 to the 5") == "meeting"
    assert intents.move_object("déplacer le rendez-vous de la 2 à la 4") == "rendez-vous"
    assert intents.move_object("Swap lines 2 and 3") == "lines"
    for words in ("Déplace la diapo 3 à la fin", "Move the last slide to the start", "Inverse la 3 et la 4",
                  "Move the cost slide to the end", "Déplace-la à la fin", "Passe en thème Nuit", "Swap 3 and 4"):
        assert intents.move_object(words) == "", words


def test_a_word_of_a_slide_title_is_that_slide():
    # « déplace méthode à la fin »: a slide named by its title is no other object
    assert not patch._foreign_move("Déplace la méthode après la 6", B.DECK)
    assert patch._foreign_move("Déplace la réunion après la 6", B.DECK)


def test_and_is_no_year():
    # « Swap the 2 and the 4 »: « an » of « and » was read as a year (« 2 ans »)
    assert intents.edit_ask("Swap the 2 and the 4", "deck")


# 2. a picture's treatment: never the accent colour, never a new search --------------------------------------------


@pytest.mark.parametrize("case", B.TREAT)
def test_a_picture_treatment_goes_to_the_model_never_to_the_colours(case):
    p = _plan(*case)
    assert p is not None and p.mode == "patch" and not p.ops and p.target is None, p
    assert p.hint == turn.TREAT_HINT[case[1]]


def test_the_colours_said_alone_are_still_a_design_edit():
    assert intents.design_hint("Mets les couleurs en noir", "deck")
    assert not intents.design_hint("Change l'image de la diapo 1 en noir et blanc", "deck")


def test_a_black_and_white_photo_searched_is_a_search():
    p = _plan("Remplace l'image de la diapo 2 par une photo de vélo en noir et blanc")
    assert p.mode == "direct" and p.ops == [{"op": "image", "id": "b1", "query": "vélo en noir et blanc",
                                             "again": False}]  # fmt: skip
    p = _plan("Remplace la photo de couverture par une photo de vélo ville en noir et blanc")
    assert p.mode == "direct" and p.ops[0]["op"] == "cover_image" and p.ops[0]["query"] == "vélo ville en noir et blanc"


def test_the_treatment_is_said_with_next_steps():
    said, chips = turn.treatment_said("Change l'image de la diapo 1 en noir et blanc", B.DECK, "fr")
    assert "aucun filtre" in said and "noir et blanc" in said
    assert [c["prompt"] for c in chips] == [
        "Remplace la photo de couverture par une photo de vélo ville en noir et blanc",
        "Retire la photo de couverture"]  # fmt: skip
    said, chips = turn.treatment_said("Make the picture on slide 3 black and white", B.DECK, "en")
    assert "no filter" in said and chips[0]["prompt"] == ("Replace the picture on slide 3 with a photo of piste "
                                                          "cyclable in black and white")  # fmt: skip
    # each chip is applied by the harness as said
    p = _plan(chips[0]["prompt"], "en")
    assert p.mode == "direct" and p.ops[0] == {"op": "image", "id": "b2", "query": "piste cyclable in black and white",
                                               "again": False}  # fmt: skip


def test_the_demo_answers_a_treatment_without_a_version():
    from birds.web import canvas_demo

    words = "Change l'image de la diapo 1 en noir et blanc"
    p = _plan(words)
    got = {}
    run = SimpleNamespace(ctx=None, lang="fr", finish=lambda said, **kw: got.update(said=said, **kw))
    canvas_demo.run(run, p, words)
    assert "aucun filtre" in got["said"] and len(got["next_steps"]) == 2


# 3. a picture copied from another slide ------------------------------------------------------------------------------


@pytest.mark.parametrize("case", B.COPY)
def test_a_picture_named_by_its_slide_is_copied(case):
    assert B.copy_ok(case), B._got(case[0], case[1])


def test_the_copy_is_said_and_never_searched():
    p = _plan("Remplace l'image de la diapo 1 par celle de la diapo 3")
    assert p.said == "Image de la diapositive 3 reprise sur la couverture."
    assert p.label == "Image de la diapositive 3 reprise"
    doc = patch.apply_all(copy.deepcopy(B.DECK), p.ops)[0]
    assert doc["cover"] == {"query": "piste cyclable", "media": "w3"}
    assert images.resolve(doc, lambda *a: pytest.fail("no search for a copied picture")) == []
    p = _plan("Replace the picture on slide 2 with the one from slide 3", "en")
    assert p.said == "Picture of slide 3 copied to slide 2."


def test_a_slide_without_a_picture_is_said():
    p = _plan("Remplace l'image de la diapo 2 par celle de la diapo 5")
    assert p.mode == "ask" and p.said == "La diapositive 5 n'a pas d'image : rien à reprendre."
    assert [c["prompt"] for c in p.chips] == ["Remplace l'image de la diapo 2", "Ajoute une image à la diapo 5"]


# 4. no article in a picture searched -----------------------------------------------------------------------------


@pytest.mark.parametrize("case", B.QUERY)
def test_the_subject_searched_has_no_article(case):
    assert B.query_ok(case), B._got(case[0], case[1])


def test_the_search_words_lose_an_english_article():
    assert images.clean_query("a tram") == "tram"
    assert images.clean_query("an old tram") == "old tram"
    assert images.clean_query("La Rochelle") == "La Rochelle"


# 5. a move that changes nothing -----------------------------------------------------------------------------------


@pytest.mark.parametrize("case", B.NOOP)
def test_a_move_that_changes_nothing_is_said(case):
    assert B.noop_ok(case), B._got(case[0], case[1])


def test_slide_2_to_position_1_names_the_cover():
    p = _plan("Déplace la 2 en position 1")
    assert p.said == ("La diapositive 1 est la couverture : elle reste en tête. La diapositive 2 « Contexte » est déjà "
                      "la première après elle : rien à changer.")  # fmt: skip
    assert [c["label"] for c in p.chips] == ["Mettre la diapo 2 à la fin", "Inverser les diapos 2 et 3",
                                             "Changer le titre"]  # fmt: skip
    # each chip is applied as said
    assert _plan(p.chips[0]["prompt"]).ops == [{"op": "move", "id": "b1", "after": "end"}]
    assert _plan(p.chips[1]["prompt"]).ops == [{"op": "swap", "id": "b1", "other": "b2"}]


def test_a_real_move_to_position_1_is_still_applied():
    p = _plan("Déplace la 4 en position 1")
    assert p.mode == "direct" and p.ops == [{"op": "move", "id": "b3", "after": "start"}]
    assert "2e position" in p.said


# 6. contre-revue des restes: false triggers of the treatment, counts, names, the cover's picture ------------------


@pytest.mark.parametrize("case", B.TREAT_NO)
def test_a_remark_a_blurred_picture_or_a_new_picture_is_no_treatment(case):
    assert not B.treat_touched(case), B._got(*case)


def test_a_picture_said_blurred_is_searched_again():
    p = _plan("La photo de la diapo 2 est floue, remplace-la")
    assert p.mode == "direct" and p.ops[0]["op"] == "image" and p.ops[0]["id"] == "b1"


@pytest.mark.parametrize("words", ["Floute la photo de couverture", "Rends la photo floue", "Blur the cover photo",
                                   "Make the picture on slide 2 blurry"])
def test_a_blur_asked_by_a_verb_is_still_a_treatment(words):
    assert intents.picture_treatment(words), words


@pytest.mark.parametrize("words", ["Move 2 slides to the end", "Swap 2 images", "Déplace 2 diapos à la fin"])
def test_a_count_is_not_a_slide_number(words):
    p = _plan(words, "en" if words[0] in "MS" else "fr")
    assert not (p and p.mode == "direct"), B._got(words, "en")


def test_a_name_keeps_its_capital_article():
    assert images.clean_query("The Hague") == "The Hague"
    assert images.clean_query("the old tram") == "old tram"
    assert patch._subject("Des Moines") == "Des Moines"
    assert patch._subject("des montagnes") == "montagnes"
    assert patch._subject("the Eiffel Tower") == "Eiffel Tower"


def test_the_cover_picture_put_on_a_slide_is_copied():
    p = _plan("Mets l'image de couverture sur la diapo 4")
    assert p.ops == [{"op": "image", "id": "b3", "from": "cover"}]
    assert p.said == "Image de la couverture reprise sur la diapositive 4."


def test_a_cover_of_something_else_is_a_subject_searched():
    p = _plan("Remplace l'image de la diapo 2 par la photo de couverture d'un magazine")
    assert p.ops[0].get("from") is None and "magazine" in p.ops[0]["query"]
