"""Two-endpoint sheet qualifiers and escaped table labels must survive native XLSX edits."""

import io

import pytest
from openpyxl import load_workbook
from openpyxl.worksheet.table import Table

from birds.harness.workbook import export, formula, model, ops
from tests.test_excel_revision import native, sales


def _export(raw, *edits):
    wb = load_workbook(io.BytesIO(raw))
    state = ops.State(model.book_from_openpyxl(wb, "audit.xlsx"))
    ops.replay(state, [{"ops": [edit]} for edit in edits])
    updated = export.save(state)[0]
    return updated, load_workbook(io.BytesIO(updated))["Bilan"], load_workbook(io.BytesIO(updated), data_only=True)["Bilan"]


def test_two_exports_follow_both_range_endpoints_and_refresh_chart():
    wb = sales()
    wb["Bilan"]["B2"] = "=SUM(Ventes!$D$2:Ventes!$D$4)"
    wb["Bilan"]["D2"] = "=SUM(Ventes!D$2:'ventes'!$D4)"
    wb["Bilan"]["E2"] = '="Ventes!D2:Ventes!D4"'
    series = wb["Bilan"]._charts[0].series[0]
    series.val.numRef.f = "'Ventes'!$D$2:'Ventes'!$D$4"
    series.cat.strRef.f = "'Ventes'!$A$2:'Ventes'!$A$4"
    raw, sheet, cached = _export(native(wb),
                                 dict(op="insert_rows", sheet="Ventes", at=1, count=1),
                                 dict(op="insert_cols", sheet="Ventes", at="B", count=1))
    assert sheet["B2"].value == "=SUM(Ventes!$E$3:$E$5)"
    assert sheet["D2"].value == "=SUM(Ventes!E$3:$E5)"
    assert cached["B1"].value == cached["B2"].value == cached["D2"].value == 100
    assert sheet._charts[0].series[0].val.numRef.f == "'Ventes'!$E$3:$E$5"
    _, sheet, cached = _export(raw,
                               dict(op="rename_sheet", name="Ventes", new_name="L'été à Tours"),
                               dict(op="set_values", range="'L''été à Tours'!C3", values=[[12]]))
    assert sheet["B2"].value == "=SUM('L''été à Tours'!$E$3:$E$5)"
    assert sheet["E2"].value == '="Ventes!D2:Ventes!D4"'
    assert cached["B1"].value == cached["B2"].value == cached["D2"].value == 106
    series = sheet._charts[0].series[0]
    assert series.val.numRef.f == "'L''été à Tours'!$E$3:$E$5"
    assert series.cat.strRef.f == "'L''été à Tours'!$A$3:$A$5"
    assert [p.v for p in series.val.numRef.numCache.pt] == [36, 28, 42]


@pytest.mark.parametrize(("label", "escaped", "other"), [
    ("Chiffre d'affaires", "Chiffre d''affaires", "Chiffre daffaires"),
    ("Chiffre d'affaires [€]", "Chiffre d''affaires '[€']", "€"),
    ("#All", "'#All", "All"),
])
def test_escaped_structured_column_does_not_read_the_wrong_amount(label, escaped, other):
    wb = sales()
    ws = wb["Ventes"]
    ws["C1"] = other  # Stripping both quotes or the bracketed unit could select another column.
    ws["D1"] = label
    ws.add_table(Table(displayName="TVentes", ref="A1:D4"))
    wb["Bilan"]["A2"] = f"=SUM(TVentes[{escaped}])"
    wb["Bilan"]["B2"] = f"=TVentes[[#This Row],[{escaped}]]"
    wb["Bilan"]["C2"] = f"=SUM(TVentes[[#Data],[{escaped}]])"
    wb["Bilan"]["D2"] = f"=SUM(TVentes[@[{escaped}]])"
    _, sheet, cached = _export(native(wb), dict(op="insert_cols", sheet="Ventes", at="B", count=1),
                               dict(op="rename_sheet", name="Ventes", new_name="L'été à Tours"))
    assert sheet["A2"].value == f"=SUM(TVentes[{escaped}])"
    assert cached["A2"].value == cached["B1"].value == cached["C2"].value == 100
    assert cached["B2"].value == cached["D2"].value == 30


def test_two_endpoint_shift_after_rename_with_exclamation_and_apostrophe():
    ref = "'L''été !'!$D$2:'L''été !'!$D$4"
    f = "=SUM(" + ref + ")"
    assert formula.references(f, "Bilan") == [("L'été !", 2, 4, 4, 4)]
    assert ops.shift_formula(f, "Bilan", "L'été !", "r", 3, -1) == "=SUM('L''été !'!$D$2:$D$3)"
    assert ops.shift_formula(f, "Bilan", "L'été !", "r", 2, -3) == "=SUM('L''été !'!#REF!)"
    assert formula.absolute(f.replace("$", "")) == "=SUM('L''été !'!$D$2:$D$4)"
    assert formula.translate(f.replace("$", ""), "B1", "C2") == "=SUM('L''été !'!E3:E5)"


@pytest.mark.parametrize("ref", [
    "Ventes!A2:Bilan!A4", "'Ventes:Bilan'!A2:A4", "'[1]Ventes'!A2:'[1]Ventes'!A4",
    "Ventes!A2:Ventes!A4", "'[1]Ventes'!A2:A4", "Ventes!CA:Ventes!TVA", "Ventes!ZZZ1:Ventes!ZZZ3",
])
def test_other_sheets_3d_and_external_sources_stay_untouched(ref):
    expression = f"=SUM({ref})"
    assert ops.shift_formula(expression, "Bilan", "Archive", "r", 1, 1) == expression
    if ref != "Ventes!A2:Ventes!A4":
        assert ops.shift_formula(expression, "Bilan", "Ventes", "r", 1, 1) == expression
