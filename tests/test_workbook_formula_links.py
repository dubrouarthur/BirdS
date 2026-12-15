"""Formula-based controls must refer to the same values as the chart after native edits."""

import io

from openpyxl import load_workbook
from openpyxl.formatting.rule import ColorScaleRule, FormulaRule
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.table import Table

from birds.harness.workbook import export, model, ops
from tests.test_excel_revision import native, sales


def _reopen(wb, *operations):
    original = load_workbook(io.BytesIO(native(wb)))
    state = ops.State(model.book_from_openpyxl(original, "audit.xlsx"))
    ops.replay(state, [{"ops": [op]} for op in operations])
    saved = export.save(state)[0]
    return load_workbook(io.BytesIO(saved)), load_workbook(io.BytesIO(saved), data_only=True)


def test_insert_and_rename_keep_names_rules_and_chart_together_across_two_exports():
    book = sales()
    book.defined_names.add(DefinedName("TotalVentes", attr_text="SUM(Ventes!$D$2:$D$4)"))
    book["Bilan"].defined_names.add(DefinedName("Extremes", attr_text="Ventes!$D$2,Ventes!$D$4"))
    book.defined_names.add(DefinedName("Source", attr_text="'[1]Ventes'!$D$2"))
    source = book["Ventes"]
    source.conditional_formatting.add("D2:D4", FormulaRule(formula=["$D2>25"]))
    cities = DataValidation(type="list", formula1="$A$2:$A$4")
    cities.add("G2:G4")
    source.add_data_validation(cities)
    limits = DataValidation(type="decimal", operator="between", formula1="=Ventes!$D$2", formula2="Ventes!$D$4+B1")
    limits.add("F2")
    book["Bilan"].add_data_validation(limits)
    legend = DataValidation(type="list", formula1='"Ventes!D2,Ventes!D3"')
    legend.add("G2")
    book["Bilan"].add_data_validation(legend)

    book, cached = _reopen(book, dict(op="insert_rows", sheet="Ventes", at=1, count=2),
                          dict(op="insert_cols", sheet="Ventes", at="A", count=1))
    assert cached["Bilan"]["B1"].value == 100
    assert book.defined_names["TotalVentes"].attr_text == "SUM(Ventes!$E$4:$E$6)"
    book, cached = _reopen(book, dict(op="rename_sheet", name="Ventes", new_name="L'été"),
                          dict(op="set_values", range="'L''été'!C4", values=[[12]]))
    assert cached["Bilan"]["B1"].value == 106
    assert book["Bilan"]["B1"].value == "=SUM('L''été'!E4:E6)"
    ref = book["Bilan"]._charts[0].series[0].val.numRef
    assert ref.f == "'L''été'!$E$4:$E$6"
    assert [p.v for p in ref.numCache.pt] == [36, 28, 42]
    assert book.defined_names["TotalVentes"].attr_text == f"SUM({ref.f})"
    assert book["Bilan"].defined_names["Extremes"].attr_text == "'L''été'!$E$4,'L''été'!$E$6"
    assert book.defined_names["Source"].attr_text == "'[1]Ventes'!$D$2"
    formatting, = book["L'été"].conditional_formatting
    assert str(formatting.sqref) == "E4:E6" and formatting.rules[0].formula == ["$E4>25"]
    cities, = book["L'été"].data_validations.dataValidation
    assert str(cities.sqref) == "H4:H6" and cities.formula1 == "$B$4:$B$6"
    limits, legend = book["Bilan"].data_validations.dataValidation
    assert (limits.formula1, limits.formula2) == ("='L''été'!$E$4", "'L''été'!$E$6+B1")
    assert legend.formula1 == '"Ventes!D2,Ventes!D3"'


def test_removing_a_validated_column_does_not_apply_its_rule_to_a1():
    book = sales()
    for cells in ("F2:F4", "F2:F4 H2:H4"):
        validation = DataValidation(type="list", formula1="$A$2:$A$4", sqref=cells)
        book["Ventes"].add_data_validation(validation)
    book, _ = _reopen(book, dict(op="delete_cols", sheet="Ventes", at="F", count=1))
    remaining, = book["Ventes"].data_validations.dataValidation
    assert str(remaining.sqref) == "G2:G4"


def test_visual_threshold_and_qualified_table_follow_the_sheet():
    book = sales()
    source = book["Ventes"]
    source.add_table(Table(displayName="TVentes", ref="A1:D4"))
    scale = ColorScaleRule(start_type="formula", start_value="$D$2", start_color="FF000000",
                           end_type="max", end_color="FFFFFFFF")
    source.conditional_formatting.add("D2:D4", scale)
    book["Bilan"]["G2"] = "=SUM(Ventes!TVentes[Total])"
    book, _ = _reopen(book, dict(op="insert_rows", sheet="Ventes", at=1, count=1),
                      dict(op="rename_sheet", name="Ventes", new_name="Mes ventes"))
    assert book["Bilan"]["G2"].value == "=SUM('Mes ventes'!TVentes[Total])"
    rule, = book["Mes ventes"].conditional_formatting["D3:D5"]
    assert rule.colorScale.cfvo[0].val == "$D$3"
    assert rule.colorScale.cfvo[1].type == "max"
