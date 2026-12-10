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


def test_a_replace_of_an_unknown_block_is_refused_unless_something_is_added():
    rep: list[str] = []
    ops, _ = patch.parse_patch("@replace b99\n## Nouvelle partie\nTexte.", DOC, "Rends le ton plus formel", repairs=rep)
    assert ops == [] and any("unknown block b99: refused" in r for r in rep)
    ops, _ = patch.parse_patch("@replace b99\n## Risques\n- coût", DOC, "Ajoute une section sur les risques")
    assert [o["op"] for o in ops] == ["insert"]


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
