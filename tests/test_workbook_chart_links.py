"""Cross-sheet chart links in a replayed workbook, the next agent edit and the native download."""

import io
import zipfile
from itertools import pairwise
from xml.etree import ElementTree

import pytest
from openpyxl import load_workbook
from openpyxl.chart import Reference, ScatterChart, Series
from openpyxl.chart.data_source import StrData, StrRef, StrVal
from openpyxl.chart.text import Text
from openpyxl.chart.title import Title
from openpyxl.utils.units import cm_to_EMU

from birds.harness import officetools
from birds.harness.config import Config, Context
from birds.harness.workbook import agenttool, export, hooks, model, ops
from tests.test_excel_revision import Run, native, sales


def _dashboard(where):
    def title(ref, cached):
        labels = StrData(ptCount=1, pt=[StrVal(idx=0, v=cached)])
        return Title(tx=Text(strRef=StrRef(f="'Ventes'!" + ref, strCache=labels)))

    wb = sales()
    wb["Ventes"]["E1"] = '="Budget "&B2'
    chart = wb["Bilan"]._charts.pop()
    chart.title = title("$E$1", "Budget 10")
    chart.y_axis.title = title("$D$1", "Total")
    if where == "Graphique":
        wb.create_chartsheet(title=where).add_chart(chart)
        chart.anchor.ext.cx = cm_to_EMU(chart.width)
        chart.anchor.ext.cy = cm_to_EMU(chart.height)
    else:
        wb[where].add_chart(chart, "H1")
        if where == "Ventes":
            chart.series[0].val.numRef.f = "$D$2:$D$4"
    return wb


@pytest.mark.parametrize("where", ["Bilan", "Ventes", "Graphique"])
def test_native_chart_and_linked_titles_follow_each_edit(tmp_path, where):
    path = tmp_path / "budget.xlsx"
    path.write_bytes(native(_dashboard(where)))
    ctx = Context(config=Config(workspace=tmp_path, audit_file=None), http=None, lang="fr")
    ctx.agent_first = True
    for version, qty in enumerate((15, 19), 2):
        label = f"Ventes {qty}"
        officetools.edit(None, {"path": path.name, "operations": [
            {"op": "set_value", "id": "Ventes!B2", "value": qty},
            {"op": "set_value", "id": "Ventes!D1", "value": label},
        ]}, Run(), ctx)
        download, n, _ = officetools.resolve(tmp_path, path.name)
        assert n == version
        values = load_workbook(download, data_only=True)
        assert values["Ventes"]["E1"].value == f"Budget {qty}"
        assert values["Bilan"]["B1"].value == 3 * qty + 70
        wb = load_workbook(download)
        assert wb["Ventes"]["D2"].value == "=B2*C2"
        chart, = wb[where]._charts
        ref = chart.series[0].val.numRef
        assert ref.f == ("$D$2:$D$4" if where == "Ventes" else "'Ventes'!$D$2:$D$4")
        assert [p.v for p in ref.numCache.pt] == [3 * qty, 28, 42]
        assert chart.title.tx.strRef.strCache.pt[0].v == f"Budget {qty}"
        assert chart.y_axis.title.tx.strRef.strCache.pt[0].v == label


def test_standalone_chart_does_not_disappear_when_saved_twice():
    wb = _dashboard("Graphique")
    wb["Graphique"]._charts[0].anchor.ext.cx = cm_to_EMU(12)
    for save in range(2):
        state = ops.State(model.book_from_openpyxl(wb, "budget.xlsx"))
        raw = export.save(state)[0]
        # Inspect the package itself. Loading it in openpyxl resets this anchor to zero.
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            drawing = ElementTree.fromstring(z.read("xl/drawings/drawing1.xml"))
            ext = drawing.find("{*}absoluteAnchor/{*}ext")
            assert int(ext.get("cx")) > 0 and int(ext.get("cy")) > 0
            if save == 0:
                assert int(ext.get("cx")) == cm_to_EMU(12)
        wb = load_workbook(io.BytesIO(raw))


def test_chartsheet_without_formulas_still_needs_a_refresh(tmp_path):
    wb = _dashboard("Graphique")
    del wb["Bilan"]
    for n, value in enumerate((30, 28, 42), 2):
        wb["Ventes"][f"D{n}"] = value
    wb["Ventes"]["E1"] = "Budget"
    path = tmp_path / "budget.xlsx"
    path.write_bytes(native(wb))
    ctx = Context(config=Config(workspace=tmp_path, audit_file=None), http=None, lang="fr")
    ctx.agent_first = True
    officetools.edit(None, {"path": path.name, "operations": [
        {"op": "set_value", "id": "Ventes!D3", "value": 55},
    ]}, Run(), ctx)
    chart, = load_workbook(tmp_path / ctx.files[-1])["Graphique"]._charts
    assert [p.v for p in chart.series[0].val.numRef.numCache.pt] == [30, 55, 42]


def test_replay_moves_the_linked_title_and_discards_an_unverifiable_cache(tmp_path):
    wb = _dashboard("Graphique")
    wb["Ventes"]["E1"] = "=OFFSET(B2,0,0)"
    path = tmp_path / "budget.xlsx"
    path.write_bytes(native(wb))
    history = {path.name: [
        {"ops": [{"op": "insert_rows", "sheet": "Ventes", "at": 1, "count": 1}]},
        {"ops": [{"op": "rename_sheet", "name": "Ventes", "new_name": "L'été"}]},
    ]}
    state = hooks.stage_xlsx(tmp_path, [path.name], history, None, "fr")
    assert isinstance(state, ops.State) and state.version == 3
    chart, = load_workbook(path)["Graphique"]._charts
    assert chart.title.tx.strRef.f == "'L''été'!$E$2"
    assert chart.title.tx.strRef.strCache is None
    assert chart.y_axis.title.tx.strRef.f == "'L''été'!$D$2"
    assert chart.series[0].val.numRef.f == "'L''été'!$D$3:$D$5"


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
