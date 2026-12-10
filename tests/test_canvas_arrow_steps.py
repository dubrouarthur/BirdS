"""A process written with arrows (« Réservation → Retrait → Utilisation → Retour ») is the diagram the model meant:
it becomes a steps part, drawn with real arrows in the .pptx (live 10/12/2026, Bird 35B Fast, docs_session_eval
s2-t2: « quatre formes reliées par des flèches » came out as one line of text, 0 arrow)."""

from __future__ import annotations

import sys
from pathlib import Path

from birds.canvas import deck_pptx, dsl, layouts

ROOT = Path(__file__).resolve().parents[1]

DECK = """---
title: Vélos cargo
---
# Le problème
Les familles manquent de solutions.

# Processus de location
Réservation → Retrait → Utilisation → Retour
"""


GRID_PATCH = """@after b2
# Le processus de location {grid}
::: grid 4
at="1,2,3,2" fill=accent | Réservation | Sélection du vélo et du créneau en ligne
at="4,2,3,2" fill=accent | Retrait | Déverrouillage à la station ou livraison à domicile
at="7,2,3,2" fill=accent | Utilisation | Assistance électrique, enfants et courses transportés
at="10,2,3,2" fill=accent | Retour | Station de recharge ou dépôt en ville
:::
"""


def test_a_grid_written_one_box_a_line_is_a_process_slide_with_arrows(tmp_path):
    """Bird 35B Fast's own answer to « ajoute une diapo avec un schéma du processus : quatre formes reliées par des
    flèches » (live 10/12/2026): read as a table whose first column was the boxes, the slide came out empty."""
    from birds.canvas import patch

    base = dsl.parse(DECK, "deck", "fr", [])
    ops, _how = patch.parse_patch(GRID_PATCH, base, "Ajoute une diapo avec un schéma du processus")
    new, done, _failed = patch.apply_all(base, ops)
    slide = new["blocks"][-1]
    assert slide["title"] == "Le processus de location" and slide["parts"][0]["t"] == "steps"
    assert [x["title"] for x in slide["parts"][0]["items"]] == ["Réservation", "Retrait", "Utilisation", "Retour"]
    sys.path.insert(0, str(ROOT / "scripts"))
    from docs_session_eval import _probe_pptx

    out = tmp_path / "deck.pptx"
    deck_pptx.build(out, dsl.validate(new), [])
    assert _probe_pptx(out.read_bytes())["arrows"] >= 3
    two_rows = GRID_PATCH.replace('at="7,2,3,2"', 'at="1,4,3,2"')
    assert dsl.grid_rows(two_rows.splitlines()[3:7])["t"] == "cards"  # boxes on two rows: cards, no arrows


def test_an_arrow_chain_is_a_process():
    assert dsl.arrow_chain("Réservation → Retrait → Utilisation → Retour") == [
        "Réservation", "Retrait", "Utilisation", "Retour"]  # fmt: skip
    assert dsl.arrow_chain("Idée -> Prototype -> Test") == ["Idée", "Prototype", "Test"]


def test_a_sentence_with_an_arrow_stays_text():
    assert dsl.arrow_chain("Le taux passe de 3 % → 5 % en un an.") is None  # two segments
    assert dsl.arrow_chain("A → B") is None
    long = "Le client réserve son vélo en ligne depuis son téléphone → il le retire → il roule → il le rend"
    assert dsl.arrow_chain(long) is None
    assert dsl.arrow_chain("Un texte ordinaire, sans flèche.") is None


def test_the_slide_becomes_steps_with_arrows(tmp_path):
    repairs: list[str] = []
    doc = dsl.parse(DECK, "deck", "fr", repairs)
    slide = next(b for b in doc["blocks"] if b["title"] == "Processus de location")
    assert slide["parts"] == [{"t": "steps", "items": [{"title": x, "text": ""} for x in
                                                       ("Réservation", "Retrait", "Utilisation", "Retour")]}]  # fmt: skip
    assert any("arrows" in r for r in repairs)
    assert layouts.pick(slide, 1, 2) == "steps"
    sys.path.insert(0, str(ROOT / "scripts"))
    from docs_session_eval import _probe_pptx

    out = tmp_path / "deck.pptx"
    deck_pptx.build(out, dsl.validate(doc), [])
    probe = _probe_pptx(out.read_bytes())
    assert probe["arrows"] >= 3 and probe["connectors"] >= 3
