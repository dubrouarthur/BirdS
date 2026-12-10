"""A free model edits a sheet on its Excel grid (turn.FREE_SHEET_PATCH): letters, row numbers, titles in row 1, so
a computed cell is a formula with the addresses it knows (live 10/12/2026, Bird 35B, docs_session_eval s3-t2: with the
plain table it wrote 0,138 / -0,18 as values and turned the totals into constants). Bird S 4B keeps SHEET_PATCH."""

from __future__ import annotations

from types import SimpleNamespace

from birds.canvas import turn
from birds.web import canvas_web

DOC = {"kind": "sheet", "title": "Budget", "lang": "fr", "sheet": {"columns": ["Poste", "Prévu", "Réel"], "rows": [
    ["Loyer", "800", "800"], ["Courses", "400", "455"], ["Total", "=SUM(B1:B2)", "=SUM(C1:C2)"]]}}  # fmt: skip

# Bird 35B's answer to the grid prompt (the shape it wrote live, figures of this fixture)
ANSWER = """Voici le tableau avec la colonne d'écart.

| Poste | Prévu | Réel | Écart % |
|---|---|---|---|
| Loyer | 800 | 800 | =C2/B2-1 |
| Courses | 400 | 455 | =C3/B3-1 |
| Total | =SUM(B2:B3) | =SUM(C2:C3) | =C4/B4-1 |"""


def test_the_grid_shows_excel_addresses():
    g = turn.grid_table(DOC)
    lines = g.split("\n")
    assert lines[0] == "|   | A | B | C |" and lines[2] == "| 1 | Poste | Prévu | Réel |"
    assert lines[5] == "| 4 | Total | =SUM(B2:B3) | =SUM(C2:C3) |"  # stored B1:B2 is Excel's B2:B3


def test_the_answer_comes_back_to_the_panel_addresses():
    sh = turn.sheet_from_answer(ANSWER, DOC, grid=True)["sheet"]
    assert sh["columns"] == ["Poste", "Prévu", "Réel", "Écart %"]
    assert [r[3] for r in sh["rows"]] == ["=C1/B1-1", "=C2/B2-1", "=C3/B3-1"]
    assert sh["rows"][2][1] == "=SUM(B1:B2)"  # the totals stay formulas, in the stored convention


def test_a_kept_letters_row_and_numbers_column_are_dropped():
    kept = ("|   | A | B | C |\n|---|---|---|---|\n| 1 | Poste | Prévu | Réel |\n| 2 | Loyer | 800 | 800 |\n"
            "| 3 | Total | =SUM(B2:B2) | =SUM(C2:C2) |")  # fmt: skip
    sh = turn.sheet_from_answer(kept, DOC, grid=True)["sheet"]
    assert sh["columns"] == ["Poste", "Prévu", "Réel"] and sh["rows"][1] == ["Total", "=SUM(B1:B1)", "=SUM(C1:C1)"]


def test_only_a_free_model_gets_the_grid(monkeypatch):
    from birds.canvas import free

    p = turn.Plan("patch", "sheet", "a1", DOC, 2)
    monkeypatch.setattr(free, "enabled", lambda llm: False)
    canvas_web.free_for(p, SimpleNamespace(llm=None))
    assert not p.grid and "[Canevas] Le tableau ouvert (3 lignes, 3 colonnes) :\n" in \
        turn.turn_message(p, "Ajoute une colonne Écart %", "fr")  # fmt: skip
    monkeypatch.setattr(free, "enabled", lambda llm: True)
    canvas_web.free_for(p, SimpleNamespace(llm=None))
    msg = turn.turn_message(p, "Ajoute une colonne Écart %", "fr")
    assert p.grid and "| 1 | Poste | Prévu | Réel |" in msg and "=C2/B2-1" in msg
    assert turn.compute_for(p, "x", "fr")(ANSWER)["sheet"]["rows"][0][3] == "=C1/B1-1"


def test_a_real_header_of_short_capitals_is_kept():
    """Review 10/12/2026: « | | FR | DE | » was taken for the letters row and dropped."""
    for head in (["", "FR", "DE"], ["", "HT", "TTC"], ["", "CA", "UK"]):
        cells = [head, ["Ventes", "10", "20"], ["Coûts", "5", "6"]]
        assert turn._from_grid(cells)[0] == head
    kept = [["", "A", "B", ""], ["1", "Mois", "Ventes", ""], ["2", "Jan", "10", ""]]
    assert turn._from_grid(kept)[0] == ["Mois", "Ventes", ""]  # Excel's letters, the last cell empty
