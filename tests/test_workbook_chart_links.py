"""Cross-sheet chart links in a replayed workbook, the next agent edit and the native download."""

import io
from itertools import pairwise

import pytest
from openpyxl import load_workbook
from openpyxl.chart import Reference, ScatterChart, Series

from birds.harness import officetools
from birds.harness.config import Config, Context
from birds.harness.workbook import agenttool, export, hooks, model, ops
from tests.test_excel_revision import Run, native, sales


def test_chart_follows_insertions_before_the_next_agent_edit(tmp_path):
    path = tmp_path / "budget.xlsx"
    path.write_bytes(native(sales()))
    history = {path.name: [
        {"ops": [{"op": "insert_rows", "sheet": "Ventes", "at": 1, "count": 1}]},
        {"ops": [{"op": "insert_cols", "sheet": "Ventes", "at": "B", "count": 1}]},
    ]}
    state = hooks.stage_xlsx(tmp_path, [path.name], history, None, "fr")
    assert isinstance(state, ops.State) and state.version == 3
    assert state.wb["Bilan"]["B1"].value == "=SUM(Ventes!E3:E5)"
    agenttool.note_state(tmp_path, [path.name], history)
    ctx = Context(config=Config(workspace=tmp_path, audit_file=None), http=None, lang="fr")
    ctx.agent_first = True
    officetools.edit(None, {"path": path.name, "operations": [
        {"op": "set_value", "id": "Ventes!C5", "value": 8},
    ]}, Run(), ctx)
    download, version, _ = officetools.resolve(tmp_path, path.name)
    assert version == 4 and load_workbook(download, data_only=True)["Bilan"]["B1"].value == 106
    wb = load_workbook(download)
    assert wb["Ventes"]["E5"].value == "=C5*D5"
    series = wb["Bilan"]._charts[0].series[0]
    assert series.val.numRef.f == "'Ventes'!$E$3:$E$5"
    assert series.cat.strRef.f == "'Ventes'!$A$3:$A$5"
    assert series.tx.strRef.f == "'Ventes'!E2"
    assert [pt.v for pt in series.val.numRef.numCache.pt] == [30, 28, 48]
    assert series.val.numRef.numCache.formatCode == "#,##0.00"
    assert [pt.v for pt in series.cat.strRef.strCache.pt] == ["Lyon", "Nancy", "Lyon"]


def edited(wb, *changes):
    state = ops.State(model.book_from_openpyxl(wb, "budget.xlsx"))
    ops.replay(state, [{"ops": [op]} for op in changes])
    data, _, _, report = export.save(state)
    assert not report["lost"]
    return load_workbook(io.BytesIO(data))


def test_scatter_on_another_sheet_tracks_deletion_and_independent_source():
    wb = sales()
    source = wb["Ventes"]
    chart = ScatterChart()
    chart.series.append(Series(Reference(source, min_col=4, min_row=2, max_row=4),
                               Reference(source, min_col=2, min_row=2, max_row=4)))
    wb["Bilan"].add_chart(chart, "G4")
    other = wb.create_sheet("Archive")
    other["A2"] = 81
    other["A3"] = 95
    chart.series.append(Series(Reference(other, min_col=1, min_row=2, max_row=3),
                               Reference(other, min_col=1, min_row=2, max_row=3)))
    wb = edited(wb,
                {"op": "delete_rows", "sheet": "Ventes", "at": 3, "count": 1},
                {"op": "delete_cols", "sheet": "Ventes", "at": "A", "count": 1})
    source_series, other_series = wb["Bilan"]._charts[1].series
    assert source_series.xVal.numRef.f == "'Ventes'!$A$2:$A$3"
    assert source_series.yVal.numRef.f == "'Ventes'!$C$2:$C$3"
    assert [pt.v for pt in source_series.yVal.numRef.numCache.pt] == [30, 42]
    assert other_series.yVal.numRef.f == "'Archive'!$A$2:$A$3"
    assert [pt.v for pt in other_series.yVal.numRef.numCache.pt] == [81, 95]
    # The deleted label column must not leave the old cities in the chart cache.
    labels = wb["Bilan"]._charts[0].series[0].cat.strRef
    assert "#REF!" in labels.f and labels.strCache is None


@pytest.mark.parametrize("linked", ["'Ventes'!CA", "'[1]Ventes'!$D$2:$D$4"])
def test_short_defined_name_and_external_chart_sources_are_not_columns(linked):
    wb = sales()
    wb["Bilan"]._charts[0].series[0].val.numRef.f = linked
    wb = edited(wb, {"op": "insert_cols", "sheet": "Ventes", "at": "B", "count": 1})
    values = wb["Bilan"]._charts[0].series[0].val.numRef
    assert values.f == linked
    assert [pt.v for pt in values.numCache.pt] == [30, 28, 42]
    assert ops.shift_formula("=Ventes!CA+Ventes!D2", "Bilan", "Ventes", "c", 2, 1) == "=Ventes!CA+Ventes!E2"


@pytest.mark.parametrize("names", [["L'été"], ["L'été", "Chiffres"], ["ventes"]])
def test_sheet_rename_keeps_formulas_and_chart_links_across_replay(names):
    wb = sales()
    wb["Bilan"]["A2"] = '="Ventes!D2"'
    changes = [dict(op="rename_sheet", name=old, new_name=new) for old, new in pairwise(["Ventes", *names])]
    wb = edited(wb, *changes)
    target = names[-1]
    ref = "'L''été'" if target == "L'été" else target
    assert wb.sheetnames == [target, "Bilan"]
    assert wb["Bilan"]["A2"].value == '="Ventes!D2"'
    assert wb["Bilan"]["B1"].value == f"=SUM({ref}!D2:D4)"
    series = wb["Bilan"]._charts[0].series[0]
    assert series.val.numRef.f == f"{ref}!$D$2:$D$4"
    assert series.cat.strRef.f == f"{ref}!$A$2:$A$4"
    assert [pt.v for pt in series.val.numRef.numCache.pt] == [30, 28, 42]
