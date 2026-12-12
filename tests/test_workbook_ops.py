"""The workbook module's audit, patches, queries and export (birds/harness/workbook): the 12 seeded faults of
classeur_ventes.xlsx, each op with exact before/after cells, the formula gate, formula injection, undo = replay,
replay determinism, preservation (nothing lost silently) and the query pipeline with its provenance."""

import io
import zipfile
from pathlib import Path

import openpyxl
import pytest

from birds.harness.workbook import audit as A
from birds.harness.workbook import export as E
from birds.harness.workbook import ops as O
from birds.harness.workbook import query as Q
from birds.harness.workbook import summary as S
from birds.harness.workbook.model import build_map, inventory, map_text, open_book

DATA = Path(__file__).parent / "fixtures" / "data"
VENTES = DATA / "classeur_ventes.xlsx"
SEEDED = {  # (code, first cell) of the 12 faults seeded by tests/fixtures/data/make_fixtures.py
    ("INCONS", "Ventes!F9"), ("ERR", "Ventes!F10"), ("HARDCODE", "Ventes!F12"), ("LOOKUP_IDX", "Ventes!G5"),
    ("LOOKUP_APPROX", "Ventes!G7"), ("TEXTNUM", "Ventes!A8"), ("TEXTNUM", "Ventes!D6"), ("SHORT", "Ventes!F16"),
    ("DUP", "Ventes!A15"), ("ABS", "Ventes!H4"), ("ERR", "Ventes!G13"), ("ERR", "Ventes!H11"),
}  # fmt: skip


def state(path=VENTES):
    return O.State(open_book(path))


def first_cell(f) -> str:
    return f["range"].split(":")[0].split(",")[0]


def test_audit_finds_the_seeded_faults_with_full_precision():
    findings = A.run(open_book(VENTES))
    got = {(f["code"], first_cell(f)) for f in findings}
    hits = len(SEEDED & got)
    precision = hits / len(got)
    assert precision == 1.0, got - SEEDED
    assert hits >= 11, SEEDED - got  # target: recall ≥ 11/12 (measured: 12/12)
    assert all(f["text"] and f["id"].startswith("F") for f in findings)
    line = A.summary_line(findings, "fr")
    assert line.startswith("12 points à revoir") and "1 #DIV/0!" in line and "1 formule incohérente" in line
    assert A.summary_line(findings, "en").startswith("12 things to check")


def test_map_header_title_and_regions():
    b = open_book(VENTES)
    m = build_map(b)
    g = m.main_region()
    assert g.id == "Ventes!A3:H16" and g.header == 3 and g.total_row == 16 and g.n == 12
    assert [c.header for c in g.columns][:3] == ["Date", "Région", "Produit"]  # the merged title is not a header
    assert g.col("CA").pattern == "=RC[-2]*RC[-1]" and g.col("Prix").unit == "€"
    prix = m.region("TPrix")
    assert prix.table == "TPrix" and prix.sheet == "Prix"
    text = map_text(m)
    assert "Ventes!A3:H16" in text and "TPrix" in text and "Taux = Prix!$E$2" in text and len(text) < 5200


def test_fix_all_then_nothing_but_the_duplicate_is_left():
    st = state()
    patch = O.validate(O.fix_all(st), st)
    assert O.needs_confirm(patch, st) is None
    res = O.apply(st, patch)
    left = A.run(st.book, st.map)
    assert [f["code"] for f in left] == ["DUP"]
    b = st.book
    assert b.raw("Ventes", 9, 6) == "=D9*E9" and b.value("Ventes", 9, 6) == 330
    assert b.raw("Ventes", 10, 6) == "=D10*E10" and b.raw("Ventes", 12, 6) == "=D12*E12"
    assert b.raw("Ventes", 5, 7) == "=VLOOKUP(C5,Prix!$A$2:$B$4,2,FALSE)" and b.value("Ventes", 5, 7) == 30
    assert b.raw("Ventes", 16, 6) == "=SUM(F4:F15)"
    assert all(b.raw("Ventes", r, 8).endswith("Prix!$E$2") for r in range(4, 16))
    assert b.value("Ventes", 6, 4) == 8 and b.value("Ventes", 8, 1).year == 2025
    lines = S.lines(res["facts"], "fr")
    assert lines[0].startswith("8 formules corrigées dans Ventes!") and any("absolue" in x for x in lines)
    assert res["diff"]["cells"][0]["ref"] == "F9" and res["diff"]["cells"][0]["before"]["f"] == "=D9*E8"
    assert res["version"] == 2


def test_formula_gate_refuses_errors_unknown_names_and_dynamic_arrays():
    st = state()
    for formula, why in (("=D4/0", "#DIV/0!"), ("=Inconnu*2", "nom inconnu"), ("=Nope!A1", "feuille inconnue"),
                         ("=SUM(", "formule refusée"), ("=FILTER(A4:A15,B4:B15=\"Nord\")", "dynamiques")):  # fmt: skip
        with pytest.raises(O.PatchError) as e:
            O.apply(st, O.validate({"ops": [{"op": "set_formula", "range": "Ventes!I4", "formula": formula}]}, st))
        assert why in e.value.fr, (formula, e.value.fr)
    ok = O.apply(st, O.validate({"ops": [{"op": "set_formula", "range": "Ventes!I4:I6",
                                         "formula": "=SIERREUR(D4/0;0)"}]}, st))  # French names are stored in English
    assert st.book.raw("Ventes", 5, 9) == "=IFERROR(D5/0,0)" and ok["facts"][0]["n"] == 3


@pytest.mark.parametrize("bad", ["=1+1", "+cmd", "-2+3", "@SUM(A1)", " =HYPERLINK(\"http://x\")"])
def test_formula_injection_is_refused(bad):
    st = state()
    with pytest.raises(O.PatchError):
        O.validate({"ops": [{"op": "set_values", "range": "Ventes!J4", "values": [[bad]]}]}, st)


def test_negative_numbers_are_values_not_injections():
    st = state()
    O.apply(st, O.validate({"ops": [{"op": "set_values", "range": "Ventes!J4:K4", "values": [["-12,5", "+3"]]}]}, st))
    assert st.book.raw("Ventes", 4, 10) == -12.5 and st.book.raw("Ventes", 4, 11) == 3


def test_unknown_keys_and_ops_are_refused():
    st = state()
    for patch in ({"ops": [{"op": "launch"}]}, {"ops": [{"op": "freeze", "cell": "A2", "evil": 1}]},
                  {"ops": []}, {"ops": [{"op": "freeze"}], "extra": True}):  # fmt: skip
        with pytest.raises(O.PatchError):
            O.validate(patch, st)


def test_formats_style_table_freeze_widths_cf_validation():
    st = state()
    patch = {"ops": [
        {"op": "number_format", "range": "Ventes!D4:D15", "format": "currency_eur"},
        {"op": "style", "range": "Ventes!A3:H3", "bold": True, "fill": "header", "border": "bottom"},
        {"op": "to_table", "range": "Ventes!A3:H15", "name": "TVentes", "style": "medium2"},
        {"op": "freeze", "sheet": "Ventes", "cell": "B4"},
        {"op": "col_width", "sheet": "Ventes", "cols": "A:H", "width": "auto"},
        {"op": "cond_format", "range": "Ventes!F4:F15", "rule": "top_n", "value": 3, "fill": "good"},
        {"op": "validation_list", "range": "Ventes!C4:C15", "from": "Prix!A2:A4"},
        {"op": "named_range", "name": "Remise", "ref": "Prix!E2"},
    ]}  # fmt: skip
    res = O.apply(st, O.validate(patch, st))
    ws = st.wb["Ventes"]
    assert ws["D4"].number_format == '#,##0.00 "€"' and ws["A3"].font.b and ws.freeze_panes == "B4"
    assert ws.tables["TVentes"].ref == "A3:H15" and ws.column_dimensions["A"].width >= 10
    assert sum(len(cf.rules) for cf in ws.conditional_formatting) == 2 and len(ws.data_validations.dataValidation) == 2
    assert st.wb.defined_names["Remise"].attr_text == "Prix!$E$2"
    lines = S.lines(res["facts"], "fr")
    assert "Format monétaire (€) appliqué à Ventes!D4:D15" in lines
    assert "Plage Ventes!A3:H15 convertie en tableau Excel « TVentes »" in lines
    assert "Volets figés sous la ligne 3" in lines
    assert S.lines(res["facts"], "en")[0] == "Currency format (€) applied to Ventes!D4:D15"


def test_dedupe_needs_a_confirmation_and_shifts_every_reference():
    st = state()
    patch = O.validate({"ops": [{"op": "dedupe", "region": "Ventes!A3:H15"}]}, st)
    assert O.needs_confirm(patch, st) == "delete"
    res = O.apply(st, patch)
    ws = st.wb["Ventes"]
    assert res["facts"][0]["n"] == 1 and ws["A15"].value == "Total" and ws["F15"].value == "=SUM(F4:F14)"
    assert [str(c.sqref) for c in ws.conditional_formatting] == ["F4:F14"]
    assert str(ws.data_validations.dataValidation[0].sqref) == "B4:B14"
    assert S.lines(res["facts"], "fr")[0].startswith("1 doublon supprimé (clés : Date, Région")


def test_insert_and_delete_rows_and_columns_follow_formulas():
    st = state()
    O.apply(st, O.validate({"ops": [{"op": "insert_rows", "sheet": "Ventes", "at": 5, "count": 2}]}, st))
    assert st.book.raw("Ventes", 18, 6) == "=SUM(F4:F16)" and st.book.raw("Ventes", 7, 6) == "=D7*E7"
    O.apply(st, O.validate({"ops": [{"op": "insert_cols", "sheet": "Ventes", "at": "A", "count": 1}]}, st))
    assert st.book.raw("Ventes", 18, 7) == "=SUM(G4:G16)" and st.book.raw("Ventes", 4, 8).startswith("=VLOOKUP(D4,")
    O.apply(st, O.validate({"ops": [{"op": "delete_cols", "sheet": "Ventes", "at": "A", "count": 1},
                                    {"op": "delete_rows", "sheet": "Ventes", "at": 5, "count": 2}]}, st))  # fmt: skip
    assert st.book.raw("Ventes", 16, 6) == "=SUM(F4:F14)" and st.book.raw("Ventes", 4, 6) == "=D4*E4"
    prix = st.wb["Prix"]
    O.apply(st, O.validate({"ops": [{"op": "insert_rows", "sheet": "Prix", "at": 2, "count": 1}]}, st))
    assert prix.tables["TPrix"].ref == "A1:B5" and st.wb.defined_names["Taux"].attr_text == "Prix!$E$3"
    assert st.book.raw("Ventes", 4, 7) == "=VLOOKUP(C4,Prix!$A$3:$B$5,2,FALSE)"


def test_sort_add_column_clean_fill_split_merge():
    st = state()
    O.apply(st, O.validate(O.fix_all(st), st))
    O.apply(st, O.validate({"ops": [{"op": "sort_range", "region": "Ventes!A3:H15", "by": [{"col": "CA", "dir": "desc"}]}]},
                           st))  # fmt: skip
    cas = [st.book.value("Ventes", r, 6) for r in range(4, 16)]
    assert cas == sorted(cas, reverse=True) and st.book.raw("Ventes", 4, 6) == "=D4*E4"
    with pytest.raises(O.PatchError) as e:  # « Delta » has no price: the gate names the cell, nothing is written
        O.apply(st, O.validate({"ops": [{"op": "add_column", "region": "Ventes!A3:H15", "header": "Marge",
                                         "formula": "=F4-D4*G4"}]}, st))  # fmt: skip
    assert "#VALEUR!" in e.value.fr
    st = state()
    O.apply(st, O.validate(O.fix_all(st), st))
    O.apply(st, O.validate({"ops": [{"op": "add_column", "region": "Ventes!A3:H15", "header": "Net",
                                     "formula": "=F4-H4"}]}, st))  # fmt: skip
    assert st.book.raw("Ventes", 3, 9) == "Net" and st.book.raw("Ventes", 15, 9) == "=F15-H15"
    O.apply(st, O.validate({"ops": [{"op": "set_values", "range": "Ventes!J4:J6", "values": [["  jean  dupont "], [None],
                                                                                           ["marie curie"]]}]}, st))  # fmt: skip
    O.apply(st, O.validate({"ops": [{"op": "clean", "range": "Ventes!J4:J6", "do": ["trim", "proper"]},
                                    {"op": "fill_blanks", "range": "Ventes!J4:J6", "with": "above"}]}, st))  # fmt: skip
    assert [st.book.raw("Ventes", r, 10) for r in (4, 5, 6)] == ["Jean Dupont", "Jean Dupont", "Marie Curie"]


def test_write_query_as_live_formulas_checked_by_the_engine():
    st = state()
    O.apply(st, O.validate(O.fix_all(st), st))
    q = {"source": {"region": "Ventes!A3:H16"}, "steps": [{"op": "group", "by": ["Région"],
                                                           "aggs": [{"col": "CA", "fn": "sum"}]}]}  # fmt: skip
    res = O.apply(st, O.validate({"ops": [{"op": "write_query", "query": q, "to": "Synthèse!A1", "as": "formulas"}]}, st))
    assert st.book.raw("Synthèse", 2, 2).startswith("=SUMIFS(Ventes!$F$4:$F$15,Ventes!$B$4:$B$15,$A2")
    computed = Q.run_query(st, q)
    for i, row in enumerate(computed["rows"], start=2):
        assert abs(st.book.value("Synthèse", i, 2) - row[1]) < 1e-9
    assert S.lines(res["facts"], "fr")[0] == "Feuille « Synthèse » ajoutée : CA par Région (formules SOMME.SI.ENS)"


def test_replace_lookup_keeps_the_same_results():
    st = state()
    O.apply(st, O.validate(O.fix_all(st), st))
    before = [st.book.value("Ventes", r, 7) for r in range(4, 16)]
    res = O.apply(st, O.validate({"ops": [{"op": "replace_lookup", "range": "Ventes!G4:G15", "to": "xlookup"}]}, st))
    assert [st.book.value("Ventes", r, 7) for r in range(4, 16)] == before
    assert st.book.raw("Ventes", 4, 7) == "=_xlfn.XLOOKUP(C4,Prix!$A$2:$A$4,Prix!$B$2:$B$4)"
    assert "RECHERCHEV remplacée par RECHERCHEX" in S.lines(res["facts"], "fr")[0]
    st2 = state()
    O.apply(st2, O.validate(O.fix_all(st2), st2))
    O.apply(st2, O.validate({"ops": [{"op": "replace_lookup", "range": "Ventes!G4:G15", "to": "index_match"}]}, st2))
    assert st2.book.raw("Ventes", 4, 7) == "=INDEX(Prix!$B$2:$B$4,MATCH(C4,Prix!$A$2:$A$4,0))"


def test_undo_is_the_replay_of_the_previous_patches_and_replay_is_deterministic():
    patches = [{"ops": [{"op": "fix", "finding": "F1"}]},
               {"ops": [{"op": "number_format", "range": "Ventes!D4:D15", "format": "integer"}]},
               {"ops": [{"op": "freeze", "sheet": "Ventes", "cell": "A2"}]}]  # fmt: skip

    def run(n):
        st = state()
        stored = []
        for p in patches[:n]:
            clean = O.validate(p, st)
            stored.append(clean)
            O.apply(st, clean)
        return st, stored

    full, stored = run(3)
    undone, _ = run(2)
    replayed = state()
    O.replay(replayed, stored[:2])
    assert _sheets(E.save(undone)[0]) == _sheets(E.save(replayed)[0])
    assert _sheets(E.save(run(3)[0])[0]) == _sheets(E.save(full)[0])
    assert replayed.version == 3 and full.version == 4


def _sheets(data: bytes) -> dict:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return {n: z.read(n) for n in z.namelist() if n.startswith("xl/") and n.endswith(".xml")}


def test_chart_move_translates_both_markers_of_a_two_cell_anchor():
    from openpyxl.drawing.spreadsheet_drawing import AnchorMarker, TwoCellAnchor

    st = state()
    chart, = st.wb["Ventes"]._charts
    chart.anchor = TwoCellAnchor(
        _from=AnchorMarker(col=6, row=2, colOff=317), to=AnchorMarker(col=14, row=19, rowOff=567),
        editAs="twoCell",
    )
    op = {"op": "move_chart", "sheet": "Ventes", "index": 0, "from": "G3", "at": "XFD1048576"}
    with pytest.raises(O.PatchError):
        O.apply(st, O.validate({"ops": [op]}, st))
    op["at"] = "c18"
    res = O.apply(st, O.validate({"ops": [op]}, st))
    assert S.lines(res["facts"], "en") == ["Chart moved from G3 to C18 on Ventes"]
    data, *_ = E.save(st)
    a = openpyxl.load_workbook(io.BytesIO(data))["Ventes"]._charts[0].anchor
    assert (a._from.row, a._from.col, a._from.colOff) == (17, 2, 317)
    assert (a.to.row, a.to.col, a.to.rowOff) == (34, 10, 567)
    assert a.editAs == "twoCell"


@pytest.mark.parametrize("bad", [
    {"index": -1}, {"index": False}, {"index": 3}, {"index": "0"}, {"at": "J3"}, {"at": "XFE1"},
    {"at": "A0"}, {"at": "A1048577"}, {"at": "Prix!C18"}, {"from": "B7"}, {"from": None}, {"sheet": "Prix"},
])
def test_chart_move_rejects_bad_position_and_stale_reference(bad):
    st = state()
    op = {"op": "move_chart", "sheet": "Ventes", "index": 0, "from": "J3", "at": "C18", **bad}
    with pytest.raises(O.PatchError):
        O.apply(st, O.validate({"ops": [op]}, st))
    a = st.wb["Ventes"]._charts[0].anchor._from
    assert (a.col, a.row, st.version) == (9, 2, 1)


def test_chart_added_in_session_can_move_before_export():
    st = state()
    ops = [{"op": "add_chart", "data": "Ventes!C3:D15", "type": "line", "at": "F30"},
           {"op": "move_chart", "sheet": "Ventes", "index": 1, "from": "F30", "at": "A40"}]
    O.apply(st, O.validate({"ops": ops}, st))
    assert st.wb["Ventes"]._charts[1].anchor == "A40"
    assert "0=J3, 1=A40" in map_text(st.map)
    data, *_ = E.save(st)
    chart = openpyxl.load_workbook(io.BytesIO(data))["Ventes"]._charts[1]
    assert chart.tagname == "lineChart" and (chart.anchor._from.row, chart.anchor._from.col) == (39, 0)


def test_export_keeps_everything_and_writes_cached_values():
    st = state()
    O.apply(st, O.validate(O.fix_all(st), st))
    data, mime, name, report = E.save(st)
    assert name == "classeur_ventes-bird-v2.xlsx" and mime.endswith("sheet") and report["lost"] == {}
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        assert z.testzip() is None
    wb = openpyxl.load_workbook(io.BytesIO(data))
    ws = wb["Ventes"]
    assert ws["F9"].value == "=D9*E9" and ws.freeze_panes == "A4" and "TPrix" in wb["Prix"].tables
    assert len(ws._charts) == 1 and len(list(ws.conditional_formatting)) == 1 and "Taux" in wb.defined_names
    values = openpyxl.load_workbook(io.BytesIO(data), data_only=True)["Ventes"]
    assert values["F9"].value == 330 and values["F16"].value == pytest.approx(3313.5)


def test_macros_are_kept_and_losses_are_never_silent():
    st = state(DATA / "classeur_macros.xlsm")
    data, mime, name, report = E.save(st)
    assert name.endswith(".xlsm") and "macroEnabled" in mime and report["macros"] and report["lost"] == {}
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        assert "xl/vbaProject.bin" in z.namelist()
    st = state(DATA / "classeur_pertes.xlsx")
    before = inventory(DATA / "classeur_pertes.xlsx")
    data, _, _, report = E.save(st)
    assert report["predicted"] == {"shapes": 1, "sparklines": 1, "slicers": 1}
    assert report["lost"] == report["predicted"]  # every part dropped by the save is in the report
    for kind, n in before.items():
        after = report["lost"].get(kind, 0)
        assert after <= n


def test_query_pipeline_with_provenance_join_lookup_compute_pivot():
    st = state()
    O.apply(st, O.validate(O.fix_all(st), st))
    res = Q.run_query(st, {"source": {"region": "Ventes!A3:H16"}, "steps": [
        {"op": "filter", "where": [{"col": "Région", "cmp": "eq", "value": "Nord"}]},
        {"op": "lookup", "key": "Produit", "in": {"table": "TPrix"}, "match": "Produit", "return": "Tarif", "as": "T"},
        {"op": "compute", "as": "Marge", "expr": "=[CA]-[Qté]*[T]"},
        {"op": "select", "cols": ["Date", "Produit", "Marge"]}]})  # fmt: skip
    assert res["n_out"] == 4 and res["columns"] == ["Date", "Produit", "Marge"]
    assert res["rows"][0] == ["2025-01-06", "Alpha", 30.0] and res["cite"][0] == "Ventes!ligne 4 ; Prix!ligne 3"
    piv = Q.run_query(st, {"source": {"region": "Ventes!A3:H16"}, "steps": [
        {"op": "pivot", "rows": "Région", "cols": "Produit", "value": "Qté", "fn": "sum"}]})  # fmt: skip
    assert piv["columns"] == ["Région", "Alpha", "Beta", "Delta", "Gamma"]
    assert piv["rows"][1] == ["Nord", 12.0, 15.0, 4.0, 6.0]
    grp = Q.run_query(st, {"source": {"region": "Ventes!A3:H16"}, "steps": [
        {"op": "group", "by": ["Produit"], "aggs": [{"col": "CA", "fn": "sum"}, {"fn": "count", "as": "Ventes"}]},
        {"op": "sort", "by": [{"col": "CA", "dir": "desc"}]}, {"op": "top", "n": 2}]})  # fmt: skip
    assert [r[0] for r in grp["rows"]] == ["Beta", "Gamma"] and grp["kind"] == "ranking"
    assert Q.chart_of(grp, "fr", "classeur_ventes.xlsx")["type"] in ("bar", "hbar")
    with pytest.raises(Q.QueryError):
        Q.run_query(st, {"source": {"region": "Ventes!A3:H16"}, "steps": [{"op": "group", "by": ["Inconnue"]}]})


def test_csv_opens_as_a_workbook_and_exports_both_ways():
    st = state(DATA / "ventes.csv")
    g = st.map.main_region()
    assert g.n == 480 and g.col("CA (€)").type == "number" and st.book.sheets[0].freeze == "A2"
    data, _, name, _ = E.save(st)
    assert name == "ventes-bird-v1.xlsx"
    ws = openpyxl.load_workbook(io.BytesIO(data)).active
    assert ws["A2"].is_date and isinstance(ws["H2"].value, int | float) and ws["H2"].number_format.endswith('"€"')
    data, _, name, _ = E.save(st, "csv", lang="fr")
    assert name == "ventes-bird-v1.csv" and data.startswith(b"\xef\xbb\xbfDate;R")


def test_sort_puts_errors_after_the_values_in_both_orders():
    from birds.harness.workbook import values as V

    for d in ("desc", "asc"):
        st = state()  # F10 is an error (#DIV/0! or #VALUE!) before any fix
        O.apply(st, O.validate({"ops": [{"op": "sort_range", "region": "Ventes!A3:H15", "by": [{"col": "CA", "dir": d}]}]},
                               st))  # fmt: skip
        cas = [st.book.value("Ventes", r, 6) for r in range(4, 16)]
        errs = [i for i, v in enumerate(cas) if isinstance(v, V.XLError)]
        assert errs and errs == list(range(len(cas) - len(errs), len(cas))), (d, cas)  # as Excel: errors last


def test_style_colours_underline_and_clear_are_validated_applied_and_saved():
    """The grid's « Mise en forme » block: a free text colour, a free fill, underline, alignment, wrap and « clear
    formatting » go through the same validated patch as every other change, and the .xlsx keeps them."""
    st = state()
    patch = O.validate({"ops": [
        {"op": "style", "range": "Ventes!B4:C5", "bold": True, "italic": True, "underline": True, "color": "#c00000",
         "fill": "fff2cc", "align": "center", "wrap": True},
        {"op": "number_format", "range": "Ventes!D4:D5", "format": "custom", "custom": "0.000"},
    ]}, st)  # fmt: skip
    assert patch["ops"][0]["color"] == "C00000" and patch["ops"][0]["fill"] == "FFF2CC"  # normalised once
    res = O.apply(st, patch)
    ws = st.wb["Ventes"]
    f = ws["B4"].font
    assert f.b and f.i and f.underline == "single" and f.color.rgb == "FFC00000"
    assert ws["C5"].fill.fill_type == "solid" and ws["C5"].fill.fgColor.rgb == "00FFF2CC"
    assert ws["B4"].alignment.horizontal == "center" and ws["B4"].alignment.wrap_text
    assert ws["D4"].number_format == "0.000"
    line = S.lines(res["facts"], "fr")[0]
    assert line.startswith("Mise en forme de Ventes!B4:C5") and "italique" in line and "texte #C00000" in line
    assert "underlined" in S.lines(res["facts"], "en")[0]
    # saved in the file, read back by Excel's own reader
    data, _mime, _name, _report = E.save(st, "xlsx", None, "fr")
    back = openpyxl.load_workbook(io.BytesIO(data))["Ventes"]
    assert back["B4"].font.b and back["B4"].font.color.rgb == "FFC00000" and back["C5"].fill.fgColor.rgb == "00FFF2CC"
    assert back["B4"].font.underline == "single" and back["D4"].number_format == "0.000"
    # one property changed: the others stay (italic off keeps the colour, the bold and the underline)
    O.apply(st, O.validate({"ops": [{"op": "style", "range": "Ventes!B4", "italic": False}]}, st))
    f = st.wb["Ventes"]["B4"].font
    assert not f.i and f.b and f.underline == "single" and f.color.rgb == "FFC00000"
    O.apply(st, O.validate({"ops": [{"op": "style", "range": "Ventes!B4", "color": "auto", "underline": False,
                                     "fill": "none"}]}, st))  # fmt: skip
    cell = st.wb["Ventes"]["B4"]
    assert cell.font.color is None and cell.font.underline is None and cell.fill.fill_type is None and cell.font.b
    # clear: the default look again, the values untouched
    value = st.wb["Ventes"]["D4"].value
    res = O.apply(st, O.validate({"ops": [{"op": "style", "range": "Ventes!B4:D5", "clear": True}]}, st))
    ws = st.wb["Ventes"]
    assert not ws["B4"].font.b and ws["C5"].fill.fill_type is None and ws["B4"].alignment.horizontal is None
    assert ws["D4"].number_format == "General" and ws["D4"].value == value
    assert "mise en forme effacée" in S.lines(res["facts"], "fr")[0]


@pytest.mark.parametrize("bad", [
    {"color": "red"}, {"color": "#12345"}, {"fill": "javascript:1"}, {"fill": 7}, {"bold": "yes"}, {"underline": 1},
    {"align": "justify-all"}, {"border": "thick"}, {"clear": "all"}, {"wrap": None}, {}, {"font": "Comic"},
])  # fmt: skip
def test_style_values_are_refused_before_anything_is_applied(bad):
    st = state()
    with pytest.raises(O.PatchError):
        O.validate({"ops": [{"op": "style", "range": "Ventes!B4", **bad}]}, st)
    assert not st.wb["Ventes"]["B4"].font.b  # nothing applied
