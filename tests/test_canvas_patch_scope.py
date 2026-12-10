"""A patch never duplicates what the document already holds (live 10/12/2026, docs_session_eval s1-t3: « Passe tout
le document dans un ton plus formel » wrote two sub-parts of a section again as ``@after`` sections, 7 → 9 sections,
and a ``@replace`` of an unknown id was silently inserted)."""

from __future__ import annotations

from birds.canvas import dsl, patch

DOC = dsl.parse("# Rapport\n\n## Introduction\nLe contexte.\n\n## Parcs en construction\n### Acteurs et gouvernance\n"
                "Les acteurs.\n### Calendrier et étapes\nLe calendrier.\n\n## Conclusion\nLa fin.", "doc", "fr")


def ids():
    return [b["id"] for b in DOC["blocks"]]


def test_the_fixture_has_sub_headings():
    b = DOC["blocks"][1]
    assert b["title"] == "Parcs en construction"
    assert any(p["t"] == "heading" and p["text"] == "Acteurs et gouvernance" for p in b["parts"])


def test_a_section_written_again_on_a_tone_ask_replaces_it():
    first = ids()[0]
    rep: list[str] = []
    ops, _ = patch.parse_patch(f"@after {first}\n## Introduction\nLe contexte, exposé avec formalité.",
                               DOC, "Passe tout le document dans un ton plus formel", repairs=rep)  # fmt: skip
    assert [o["op"] for o in ops] == ["replace"] and ops[0]["id"] == first
    new, _, _ = patch.apply_all(DOC, ops)
    assert len(new["blocks"]) == len(DOC["blocks"]) and "formalité" in dsl.block_dsl(new["blocks"][0])


def test_a_sub_heading_written_again_as_a_section_is_refused():
    rep: list[str] = []
    ops, _ = patch.parse_patch(f"@after {ids()[1]}\n## Acteurs et gouvernance\nLes acteurs, formellement.",
                               DOC, "Passe tout le document dans un ton plus formel", repairs=rep)  # fmt: skip
    assert ops == [] and any("repeating a title" in r for r in rep)


def test_an_add_ask_still_adds():
    ops, _ = patch.parse_patch(f"@after {ids()[1]}\n## Risques\n- coût", DOC, "Ajoute une section sur les risques")
    assert [o["op"] for o in ops] == ["insert"]


def test_a_replace_of_an_unknown_block_adds_whatever_the_verb():
    """The model's block decides, not the ask's verb (review 10/12/2026: « Intègre / Complète avec / Crée une diapo »
    changed nothing): a new title is inserted, whatever the words."""
    for words in ("Intègre une section sur les coûts", "Complète avec une partie sur les coûts",
                  "Crée une partie sur les coûts", "Ajoute une section sur les coûts", "Rends le ton plus formel"):
        rep: list[str] = []
        ops, _ = patch.parse_patch("@replace b99\n## Coûts\nLe budget.", DOC, words, repairs=rep)
        assert [o["op"] for o in ops] == ["insert"], words
        new, _, _ = patch.apply_all(DOC, ops)
        assert len(new["blocks"]) == len(DOC["blocks"]) + 1


def test_a_replace_of_an_unknown_block_under_an_existing_title_replaces_it():
    rep: list[str] = []
    last = ids()[-1]
    ops, _ = patch.parse_patch("@replace b99\n## Conclusion\nLa fin, dite formellement.", DOC,
                               "Rends le ton plus formel", repairs=rep)  # fmt: skip
    assert ops == [{"op": "replace", "id": last, "block": ops[0]["block"]}]
    # the same section twice in one answer: the second copy is refused, never a duplicate
    ops, _ = patch.parse_patch(f"@replace {last}\n## Conclusion\nLa fin.\n@replace b99\n## Conclusion\nEncore.",
                               DOC, "Ajoute une conclusion plus forte", repairs=rep)  # fmt: skip
    assert [o["op"] for o in ops] == ["replace"] and any("repeating" in r for r in rep)


def test_a_sub_part_made_a_section_of_its_own_is_kept():
    b = ids()[1]
    answer = (f"@replace {b}\n## Parcs en construction\nLe calendrier et ses étapes.\n"
              f"@after {b}\n## Acteurs et gouvernance\nLes acteurs.")
    ops, _ = patch.parse_patch(answer, DOC, "Fais de la sous-partie Acteurs et gouvernance une section à part")
    assert [o["op"] for o in ops] == ["replace", "insert"]
    new, _, _ = patch.apply_all(DOC, ops)
    assert [x["title"] for x in new["blocks"]][1:3] == ["Parcs en construction", "Acteurs et gouvernance"]


DECK = dsl.parse("# Pitch\n\n# Le problème\n- trop de déchets\n\n# La solution\n- une appli\n\n# L'équipe\n- trois "
                 "fondateurs", "deck", "fr")


def test_notes_set_the_speaker_notes_alone():
    a, b = DECK["blocks"][0]["id"], DECK["blocks"][1]["id"]
    ops, mode = patch.parse_patch(f"@notes {a}\nCommencer par un chiffre parlant.\n@notes {b}\nNotes : montrer "
                                  "l'appli en direct.", DECK, "Ajoute des notes de l'orateur sur chaque diapo")  # fmt: skip
    assert mode == "ops" and [o["op"] for o in ops] == ["notes", "notes"]
    new, done, failed = patch.apply_all(DECK, ops)
    assert not failed and new["blocks"][1]["notes"] == "montrer l'appli en direct."
    for old, nb in zip(DECK["blocks"], new["blocks"], strict=True):
        assert {k: v for k, v in nb.items() if k != "notes"} == {k: v for k, v in old.items() if k != "notes"}


def test_the_free_canvas_tells_the_notes_line():
    from birds.canvas import free

    assert "@notes" in free.patch_note("deck", "fr") and "@notes" in free.patch_note("deck", "en")


NOTED = dsl.parse("# Pitch\n\n# Le problème\n- trop de déchets\n\n# La solution\n- une appli", "deck", "fr")
for _b in NOTED["blocks"]:
    _b["notes"] = "Commencer par un chiffre parlant, puis montrer la démonstration de l'application."


def test_an_empty_notes_line_removes_the_notes():
    a = NOTED["blocks"][0]["id"]
    ops, _ = patch.parse_patch(f"@notes {a}", NOTED, "Supprime les notes de l'orateur de la première diapo")
    assert ops == [{"op": "notes", "id": a, "text": ""}]
    new, done, failed = patch.apply_all(NOTED, ops)
    assert not failed and "notes" not in new["blocks"][0] and new["blocks"][1]["notes"]


def test_notes_written_on_the_line_itself_are_the_notes():
    """Live 10/12/2026 (35B Fast): « @notes b2 Insister sur… » on one line was read as an empty text and « ajoute
    des notes d'orateur à chaque diapo » cleared all eleven slides' notes."""
    a, b = NOTED["blocks"][0]["id"], NOTED["blocks"][1]["id"]
    ops, _ = patch.parse_patch(f"@notes {a} Insister sur le besoin réel.\n@notes {b}: Montrer l'appli.", NOTED,
                               "Ajoute des notes d'orateur à chaque diapo")  # fmt: skip
    assert [(o["id"], o["text"]) for o in ops] == [(a, "Insister sur le besoin réel."), (b, "Montrer l'appli.")]
    new, _, failed = patch.apply_all(NOTED, ops)
    assert not failed and new["blocks"][0]["notes"] == "Insister sur le besoin réel."


def test_notes_are_kept_on_a_rewrite_but_never_in_another_language():
    a = NOTED["blocks"][0]["id"]
    ops, _ = patch.parse_patch(f"@replace {a}\n# Le problème\n- trop de déchets dans les rues", NOTED,
                               "Précise la première diapo")  # fmt: skip
    new, _, _ = patch.apply_all(NOTED, ops)
    assert new["blocks"][0]["notes"] == NOTED["blocks"][0]["notes"]  # a rewrite that did not mention them
    ops, _ = patch.parse_patch(f"@replace {a}\n# The problem\n- there is far too much waste in the streets of the "
                               "city and it is getting worse", NOTED, "Translate the deck into English")  # fmt: skip
    new, _, _ = patch.apply_all(NOTED, ops)
    assert not new["blocks"][0].get("notes")  # never French notes under an English slide
