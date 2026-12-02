"""Exchanges that ended in a dead end (audit « échanges parfaits », 02/12/2026): each test replays one of them."""

from __future__ import annotations

import pytest

from birds.canvas import dsl, patch, turn


def _deck():
    from scripts.canvas_eval import BASE_DECK

    return dsl.parse(BASE_DECK, "deck", "fr")


# ---- 1. « supprime les diapositives 1 à 4 » deleted slide 1 only and said « C'est supprimé. »


@pytest.mark.parametrize(
    "words,ids",
    [
        ("supprime les diapositives 1 à 4", ["b1", "b2", "b3", "b4"]),
        ("supprime les diapos 2 à 4", ["b2", "b3", "b4"]),
        ("delete slides 2-4", ["b2", "b3", "b4"]),
        ("delete slides 2 through 4", ["b2", "b3", "b4"]),
        ("supprime les slides 2 à 5", ["b2", "b3", "b4", "b5"]),
        ("supprime les diapos de 2 à 4", ["b2", "b3", "b4"]),
        ("supprime la diapositive 2 et la 3", ["b2", "b3"]),
        ("supprime les diapositives 1, 2, 3 et 4", ["b1", "b2", "b3", "b4"]),
        ("supprime la diapo 3", ["b3"]),
    ],
)
def test_direct_delete_covers_ranges_and_lists(words, ids):
    ops, what = patch.direct_ops(words, _deck())
    assert what == "delete" and [o["id"] for o in ops] == ids


@pytest.mark.parametrize("words", ["supprime les diapos 2 à 9", "supprime la diapo 3 et la 9"])
def test_direct_delete_never_partial_when_a_number_is_out_of_reach(words):
    assert patch.direct_ops(words, _deck()) is None


def test_direct_delete_answer_names_what_was_removed():
    d = _deck()
    canvas = {"aid": "a0123456789ab", "version": 2, "doc": d, "open": True}
    p = turn.plan("supprime les diapos 2 à 4", canvas, "fr")
    assert p.mode == "direct"
    assert p.said == "Diapositives 2 à 4 supprimées : la présentation compte maintenant 2 diapositives."
    p = turn.plan("delete slide 3", canvas, "en")
    assert p.said == "Slide 3 (“Outils”) removed: the deck now has 4 slides."
