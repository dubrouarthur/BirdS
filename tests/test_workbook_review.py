"""Adversarial review of the workbook module (birds/harness/workbook): messy real files (group headers, an empty row
inside the data, a « Total » row, a CSV with a BOM, French numbers and dates), data that looks like a formula kept
as text (no injection from the user's cells into the .xlsx or the CSV), values that must match Excel, a sort key
that is refused instead of ignored, and the rules' false friends with the file attached."""

import io
from pathlib import Path

import openpyxl
import pytest
from openpyxl.styles import Font

from birds.harness.workbook import export as E
from birds.harness.workbook import hooks as H
from birds.harness.workbook import ops as O
from birds.harness.workbook import planner as P
from birds.harness.workbook.model import build_map, open_book
from tests.test_workbook_formula import ev

DATA = Path(__file__).parent / "fixtures" / "data"


@pytest.mark.parametrize("invalid_tail", [False, True])
def test_load_replays_history_without_rebuilding_discarded_diffs(tmp_path, monkeypatch, invalid_tail):
    source = _messy_xlsx(tmp_path)
    patches = [{"ops": [{"op": "set_values", "range": "'Données 2026'!C4", "values": [[n]]}]} for n in (10, 12)]
    live = O.State(open_book(source))
    reports = O.replay(live, patches)
    assert all(r["diff"]["total"] >= 3 for r in reports)
    if invalid_tail:
        patches.append({"ops": [{"op": "missing_operation"}]})
    with monkeypatch.context() as m:
        m.setattr(O, "_snapshot", lambda *_: pytest.fail("no diff snapshots when restoring known changes"))
        restored, error = H.load(source, source.name, patches)
    assert bool(error) == invalid_tail
    assert restored.version == live.version == 3 and restored.history == live.history
    for r in (4, 9):
        assert restored.book.value("Données 2026", r, 5) == live.book.value("Données 2026", r, 5)
    # A subsequent live edit still reports changed formulas, including the total.
    patch = {"ops": [{"op": "set_values", "range": "'Données 2026'!D4", "values": [[11]]}]}
    assert O.replay(live, [patch]) == O.replay(restored, [patch])


def _messy_xlsx(tmp_path: Path) -> Path:
    """A report as people make them: a merged title, a group header row above the real header, an empty row in the
    data, a « Total » row, a text cell that reads like a formula."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Données 2026"
    ws["A1"] = "Rapport des ventes"
    ws.merge_cells("A1:F1")
    ws["A2"], ws["C2"] = "Période", "Montants"
    ws.merge_cells("A2:B2")
    ws.merge_cells("C2:E2")
    for j, h in enumerate(["Date", "Région", "Quantité", "Prix", "CA", "Note"], 1):
        ws.cell(3, j, h).font = Font(bold=True)
    r = 4
    for row in [(45000, "Nord", 3, 10.5), (45001, "Sud", 5, 8), None, (45003, "Nord", 2, 12), (45004, "Est", 7, 9.25)]:
        if row is None:
            r += 1
            continue
        d, reg, q, p = row
        ws.cell(r, 1, d).number_format = "dd/mm/yyyy"
        ws.cell(r, 2, reg)
        ws.cell(r, 3, q)
        ws.cell(r, 4, p)
        ws.cell(r, 5, f"=C{r}*D{r}")
        r += 1
    ws.cell(r, 1, "Total")
    ws.cell(r, 5, f"=SUM(E4:E{r - 1})")
    note = ws.cell(4, 6, "=1+1 (à vérifier)")
    note.data_type = "s"  # typed as text in Excel (« '=1+1 »): a string cell, not a formula
    path = tmp_path / "rapport.xlsx"
    wb.save(path)
    return path


def test_group_header_empty_row_and_total_make_one_region(tmp_path):
    book = open_book(_messy_xlsx(tmp_path))
    regs = build_map(book).regions["Données 2026"]
    assert len(regs) == 1
    g = regs[0]
    assert (g.header, g.r0, g.c0, g.c1, g.total_row) == (3, 4, 1, 6, 9)
    assert [c.header for c in g.columns] == ["Date", "Région", "Quantité", "Prix", "CA", "Note"]
    assert g.col("Date").type == "date" and g.col("CA").type == "number"


def test_two_tables_one_empty_row_apart_stay_two(tmp_path):
    wb = openpyxl.Workbook()
    ws = wb.active
    for r, row in enumerate([["Nom", "Ville"], ["Ana", "Lyon"], ["Bo", "Nice"], [], ["Produit", "Prix"], ["A", 3],
                             ["B", 4]], 1):  # fmt: skip
        for c, v in enumerate(row, 1):
            ws.cell(r, c, v)
    wb.save(tmp_path / "deux.xlsx")
    regs = build_map(open_book(tmp_path / "deux.xlsx")).regions[ws.title]
    assert [(g.header, g.r1) for g in regs] == [(1, 3), (5, 7)]


def test_a_text_cell_that_reads_like_a_formula_stays_text(tmp_path):
    path = _messy_xlsx(tmp_path)
    st, err = H.load(path, path.name, [{"ops": [{"op": "sort_range", "region": "'Données 2026'!A3:F9",
                                                 "by": [{"col": "Région", "dir": "asc"}]}]}])  # fmt: skip
    assert err == ""
    data, *_ = E.save(st)
    ws = openpyxl.load_workbook(io.BytesIO(data))["Données 2026"]
    texts = [c for row in ws.iter_rows() for c in row if c.value == "=1+1 (à vérifier)"]
    assert len(texts) == 1 and texts[0].data_type == "s"
    assert not st.book.is_formula("Données 2026", texts[0].row, 6)
    assert st.book.value("Données 2026", texts[0].row, 6) == "=1+1 (à vérifier)"


CSV = ('﻿Date;Client;Montant;Commentaire\r\n01/03/2026;Dupont;1 234,50;ok\r\n;;;\r\n'
       '02/03/2026;"=HYPERLINK(""http://x.example/"";""clic"")";12,00;=1+1\r\n13/03/2026;Martin;-5,25;+33 6 12\r\n'
       '04/03/2026;@SUM(1);7;-x\r\nTotal;;1 248,25;\r\n')  # fmt: skip


def test_csv_with_bom_french_numbers_dates_and_total(tmp_path):
    (tmp_path / "ventes.csv").write_text(CSV, encoding="utf-8")
    book = open_book(tmp_path / "ventes.csv")
    s = book.sheets[0]
    assert s.cells[(1, 1)] == "Date"  # the BOM is gone
    assert hasattr(s.cells[(2, 1)], "year") and s.cells[(4, 1)].day == 13  # dates despite « Total » below
    assert s.cells[(2, 3)] == 1234.5 and s.cells[(4, 3)] == -5.25
    assert s.cells[(6, 1)] == "Total" and s.cells[(6, 3)] == 1248.25
    assert s.fmts.get((6, 1)) is None  # a date format never lands on the « Total » label


def test_csv_cells_never_become_formulas(tmp_path):
    (tmp_path / "ventes.csv").write_text(CSV, encoding="utf-8")
    st = O.State(open_book(tmp_path / "ventes.csv"))
    assert not st.book.is_formula(st.book.sheets[0].name, 3, 2)
    data, *_ = E.save(st)
    ws = openpyxl.load_workbook(io.BytesIO(data)).active
    risky = {c.coordinate: c.data_type for row in ws.iter_rows() for c in row
             if isinstance(c.value, str) and c.value.startswith("=")}  # fmt: skip
    assert risky and set(risky.values()) == {"s"}
    # a query written into the workbook keeps the data as text too, without a visible apostrophe
    st2, err = H.load(tmp_path / "ventes.csv", "ventes.csv", [{"ops": [{"op": "write_query", "to": "Copie!A1",
        "as": "values", "query": {"source": {"region": st.map.main_region().id}, "steps": []}}]}])  # fmt: skip
    assert err == ""
    copy = st2.wb["Copie"]
    vals = [c for row in copy.iter_rows() for c in row if isinstance(c.value, str) and c.value[:1] in "=+-@'"]
    assert vals and all(c.data_type == "s" and not c.value.startswith("'") for c in vals)


def test_csv_export_neutralises_formula_text():
    st = O.State(open_book(DATA / "classeur_ventes.xlsx"))
    ws = st.wb.worksheets[0]
    O.V.put(ws.cell(40, 1), "=HYPERLINK(\"http://x.example\")")
    O.V.put(ws.cell(40, 2), "-5,25")
    st.refresh()
    text = E.save(st, "csv")[0].decode("utf-8-sig")
    line = next(x for x in text.splitlines() if "HYPERLINK" in x)
    assert line.startswith("\"'=HYPERLINK") and ";-5,25" in line


def test_sort_key_with_unknown_field_is_refused():
    st = O.State(open_book(DATA / "classeur_ventes.xlsx"))
    g = st.map.main_region()
    with pytest.raises(O.PatchError):
        O.apply(st, O.validate({"ops": [{"op": "sort_range", "region": g.id, "by": [{"col": "CA", "order": "desc"}]}]}, st))
    with pytest.raises(O.PatchError):
        O.apply(st, O.validate({"ops": [{"op": "sort_range", "region": g.id, "by": [{"col": "CA", "dir": "down"}]}]}, st))


@pytest.mark.parametrize("formula,want", [
    ("=0.1+0.2=0.3", True), ("=1/3*3=1", True), ("=0.1+0.2>0.3", False),
    ('=TEXT(1234.5,"# ##0,00")', "1 234,50"), ('=TEXT(0.5,"0,0")', "0,5"), ('=TEXT(1234.5,"#,##0.00")', "1,234.50"),
])  # fmt: skip
def test_values_match_excel(formula, want):
    assert ev(formula) == want


def test_overflow_is_num_error_not_infinity():
    got = ev("=1E+300*1E+300")
    assert getattr(got, "code", got) == "#NUM!"


@pytest.mark.parametrize("ask", [
    "corrige la formule chimique de l'eau", "explique la formule E=mc2", "convertis 3 euros en dollars",
    "supprime les doublons de cette liste : pomme, poire, pomme", "fige ce moment dans un poème",
    "corrige les erreurs de mon texte", "fix the errors in my email",
])  # fmt: skip
def test_rules_false_friends_with_the_file_attached(ask):
    st = O.State(open_book(DATA / "classeur_ventes.xlsx"))
    assert P.rule_plan(st, ask, []) is None


@pytest.mark.parametrize("ask,op", [
    ("fige la première ligne", "freeze"), ("fige l'en-tête", "freeze"), ("freeze the header row", "freeze"),
    ("mets la colonne CA en euros", "number_format"), ("format CA as currency", "number_format"),
])  # fmt: skip
def test_rules_still_plan_the_clear_asks(ask, op):
    st = O.State(open_book(DATA / "classeur_ventes.xlsx"))
    plan = P.rule_plan(st, ask, [])
    assert plan and plan["intent"] == "edit" and op in {o["op"] for o in plan["patch"]["ops"]}
