"""Compound edits must reach the requested pages, not merely the speaker notes."""

import json

import pytest
from pptx import Presentation

from birds.canvas.birddeck import Deck
from birds.harness import deckrender

ACTION = "Revoir le contrat des transporteurs avant le 30 juin"
EDIT = f"Sur la diapo 2, remplace 18 % par 23 %. Sur la diapo 3, ajoute « {ACTION} »."


def _deck(folder, rate="18 %", message="", revised=False):
    d = Deck("Distribution à vélo", lang="fr", theme="forest", folder=str(folder))
    d.cover()
    d.big_number(rate, "des livraisons sont faites à vélo", title="Part des livraisons à vélo",
                 notes="Part des livraisons à vélo : 23 %." if revised else "")
    d.bullets("Actions à engager", ["Élargir la zone pilote aux quartiers nord.",
                                   "Ouvrir des créneaux de livraison le samedi."],
              message=message, notes=ACTION if revised else "")
    d.save()
    return json.loads((folder / "deck.json").read_text())


@pytest.mark.parametrize("prompt", [
    EDIT,
    f"Sur la diapo 2, remplace 18 % par 23 % et sur la diapo 3, ajoute « {ACTION} ».",
    f"Replace 18% with 23% on slide 2 and add “{ACTION}” on slide 3.",
])
def test_each_edit_must_be_visible_even_when_notes_are_correct(tmp_path, prompt):
    old = _deck(tmp_path)
    notes = _deck(tmp_path, revised=True)
    pages = Presentation(tmp_path / "out.pptx").slides
    assert ACTION in pages[2].notes_slide.notes_text_frame.text
    assert ACTION not in " ".join(s.text for s in pages[2].shapes if s.has_text_frame)
    assert "23 %" in pages[1].notes_slide.notes_text_frame.text
    first, second = deckrender.structure_problems(prompt, notes, old)
    assert "slide 2 must show 23" in first
    assert "slide 3" in second and "notes" in second and ACTION not in second
    partial = _deck(tmp_path, "23 %", revised=True)
    assert deckrender.structure_problems(prompt, partial, old) == [second]
    corrected = _deck(tmp_path, "23 %", ACTION, revised=True)
    assert not deckrender.structure_problems(prompt, corrected, old)


def test_multiple_explicit_data_edits_do_not_cancel_each_other():
    old = {"slides": [{"layout": "table", "data": ["Atelier 4.35 MW"]},
                      {"layout": "chart", "data": ["École 3.25 MW"]}]}
    partly = {"slides": [{"layout": "table", "data": ["Atelier 4.75 MW"]},
                         {**old["slides"][1], "notes": "3.75 MW"}]}
    for prompt in ("Sur la diapo 1, remplace 4,35 MW par 4,75 MW ; sur la diapo 2, remplace 3,25 MW par 3,75 MW.",
                   "Replace 4.35 MW with 4.75 MW on slide 1, then replace 3.25 MW with 3.75 MW on slide 2."):
        error, = deckrender.structure_problems(prompt, partly, old)
        assert "slide 2 must show" in error


def test_actions_joined_on_one_slide_share_the_target_but_not_across_sentences(tmp_path):
    old = _deck(tmp_path)
    partial = _deck(tmp_path, "23 %", revised=True)
    prompt = f"Sur la diapo 2, remplace 18 % par 23 % et ajoute « {ACTION} »."
    problem, = deckrender.structure_problems(prompt, partial, old)
    assert "slide 2" in problem and ACTION not in problem
    assert not deckrender.structure_problems(prompt.replace(" et ajoute", ". Ajoute"), partial, old)


def test_quoted_text_is_not_an_instruction_and_typography_does_not_change_the_target(tmp_path):
    old = _deck(tmp_path)
    text = "Vérifier l’accès. Sur la diapo 2, remplace 18 % par 23 %."
    revised = _deck(tmp_path, message=text.replace("’", "'"))
    assert not deckrender.structure_problems(f"Sur la diapo 3, ajoute « {text} ».", revised, old)


def test_quoted_replacement_and_preserving_original_notes_are_independent():
    old = {"slides": [{"boxes": [{"text": "18 %"}], "notes": "18 %"}, {"title": "North"}]}
    revised = {"slides": [{"boxes": [{"text": "23 %"}], "notes": "18 %"}, {"title": "North", "notes": "West"}]}
    prompt = 'Replace 18% with 23% on slide 1. Keep the notes. On slide 2, replace "North" with "West".'
    error, = deckrender.structure_problems(prompt, revised, old)
    assert "slide 2" in error and "only in the notes" in error
    revised["slides"][1]["title"] = "West"
    assert not deckrender.structure_problems(prompt, revised, old)


@pytest.mark.parametrize("prompt", [
    "Sur la diapo 2, ajoute « Prise de contact » dans les notes.",
    "On slide 2, replace 18% with 23% in the speaker notes only.",
    "Ne remplace pas 18 % par 23 % en diapo 2 et n'ajoute pas « À suivre » en diapo 3.",
    "On slide 2, compare 18% with 23% and add a third slide about the costs.",
    "Sur la diapo 3, ajoute une photo de « Paris ».",
])
def test_do_not_guess_a_visible_change_or_override_notes(tmp_path, prompt):
    original = _deck(tmp_path)
    assert not deckrender.structure_problems(prompt, original, original)
