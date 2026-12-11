"""Physical quantities in a table are figures too (live 10/12/2026, docs_session_eval s1-t2: « 480 MW », « 500 MW »
of offshore parks written from memory on an edit passed the unsourced-figure net as text)."""

from __future__ import annotations

from birds.canvas import dsl, figures


def table_doc():
    return dsl.parse("# Éolien en mer\n\n## Comparatif\n| Parc | Puissance | Production | Mise en service |\n|---|---|---|---|"
                     "\n| Saint-Nazaire | 480 MW | 1,7 TWh | 2022 |\n| Fécamp | 497 MW | 1,8 TWh | 2023 |", "doc", "fr")


def test_unsourced_units_become_to_complete():
    doc = table_doc()
    n = figures.cells(doc, "Ajoute un tableau comparatif des parcs", None, "fr")
    rows = doc["blocks"][0]["parts"][0]["rows"]
    assert n == 4 and rows[1][1] == figures.TODO["fr"] and rows[1][3] == "2022" and rows[1][0] == "Saint-Nazaire"


def test_sourced_units_are_kept():
    doc = table_doc()
    said = "Saint-Nazaire : 480 MW, 1,7 TWh par an. Fécamp : 497 MW et 1,8 TWh."
    assert figures.cells(doc, said, None, "fr") == 0


def test_text_cells_stay_text():
    for t in ("Semaine 3", "7h-19h", "Fécamp", "En service"):
        assert not figures._AMOUNT.match(t), t
    for t in ("480 MW", "1,2 GW", "3 TWh", "12 km", "40 ha", "5 kt"):
        assert figures._AMOUNT.match(t), t
