"""Native .xlsx revisions must agree in the agent's map, the downloaded file and its chart caches."""

from __future__ import annotations

import io

import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.chart.data_source import NumData, NumVal, StrData, StrRef, StrVal

from birds.canvas import officemap
from birds.harness import officetools
from birds.harness.config import Config, Context
from birds.harness.workbook import export, model
from birds.harness.workbook.ops import State


class Run:
    lang, flagged = "fr", False


def sales():
    wb = Workbook()
    ws = wb.active
    ws.title = "Ventes"
    ws.freeze_panes = "B2"
    ws.append(["Ville", "Quantité", "Prix", "Total"])
    ws.append(["Lyon", 10, 3, "=B2*C2"])
    ws.append(["Nancy", 4, 7, "=B3*C3"])
    ws.append(["Lyon", 7, 6, "=B4*C4"])
    ws["D3"].number_format = "#,##0.00"
    summary = wb.create_sheet("Bilan")
    summary.append(["Total", "=SUM(Ventes!D2:D4)", "=B1*1.2"])
    chart = BarChart()
    chart.add_data(Reference(ws, min_col=4, min_row=1, max_row=4), titles_from_data=True)
    chart.set_categories(Reference(ws, min_col=1, min_row=2, max_row=4))
    series = chart.series[0]
    series.val.numRef.numCache = NumData(
        formatCode="#,##0.00", ptCount=3, pt=[NumVal(idx=i, v=v) for i, v in enumerate([30, 28, 42])]
    )
    series.cat.numRef = None
    labels = [StrVal(idx=i, v=v) for i, v in enumerate(["Lyon", "Nancy", "Lyon"])]
    series.cat.strRef = StrRef(f="'Ventes'!$A$2:$A$4", strCache=StrData(ptCount=3, pt=labels))
    summary.add_chart(chart, "A4")
    return wb


def native(wb):
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def annual():
    wb = Workbook()
    ws = wb.active
    ws.title = "Suivi"
    ws.append(["Année", "Nord", "Sud"])
    ws.append([2023, 100, 10])
    ws.append([2024, 111, 12])
    wb.create_sheet("Bilan").append(["=Suivi!B3", "=Suivi!C3"])
    return wb


def test_yearly_hints_use_sheet_coordinates_and_skip_ambiguous_axes():
    wb = annual()
    ws = wb.active
    ws.append([2025, 120, 11])
    text = officemap.outline(native(wb), "series.xlsx")["text"]
    assert "D3:D4 =B3/B2-1" in text and "E3:E4 =C3/C2-1" in text
    for cell, value in [("A4", 2026), ("A1", "ID"), ("C2", 0), ("C2", None)]:
        original = ws[cell].value
        ws[cell].value = value
        assert "year-on-year" not in officemap.outline(native(wb), "series.xlsx")["text"]
        ws[cell].value = original


@pytest.mark.parametrize("target,formula,reason", [
    ("D3", "=D2/B2", "D2"), ("D3", "=B4/B3-1", "B4"),
    ("D3", "=(B4-B3)/B3", "B4"), ("C3", "=C3/B3-1", "circular"),
])
def test_agent_corrects_bad_percentage_before_first_delivery(tmp_path, target, formula, reason):
    from birds.harness.guard import ToolError

    ctx = Context(config=Config(workspace=tmp_path, audit_file=None), http=None, lang="fr")
    ctx.agent_first = True
    path = tmp_path / "series.xlsx"
    original = native(annual())
    path.write_bytes(original)

    def revise(*pairs):
        ops = [{"op": "set_value", "id": "Suivi!" + cell, "value": expr, "format": "0.0%"}
               for cell, expr in pairs]
        return officetools.edit(None, {"path": path.name, "operations": ops}, Run(), ctx)

    with pytest.raises(ToolError, match=reason):
        revise((target, formula))
    assert not ctx.files and path.read_bytes() == original
    revise(("D3", "=B3/B2-1"), ("E3", "=C3/C2-1"))
    assert ctx.files == ["bird_out/series-v2.xlsx"]
    result = load_workbook(tmp_path / ctx.files[0], data_only=True)
    assert result["Suivi"]["D3"].value == pytest.approx(.11)
    assert result["Suivi"]["E3"].value == pytest.approx(.20)
    assert result["Bilan"]["A1"].value == 111 and result["Bilan"]["B1"].value == 12


@pytest.mark.parametrize("expr", ["=IF(D2=\"\",\"\",D2/B2)", "=B3/B2-1", "=SUM(B2:B3)/C3"])
def test_conditional_or_populated_percentages_do_not_trigger_false_refusals(expr):
    wb = annual()
    wb.active["B3"] = 0
    issues = []
    data, _ = officemap.apply(native(wb), "series.xlsx", [
        {"op": "set_value", "id": "Suivi!D3", "value": expr, "format": "0.0%"},
    ], formula_checks=issues)
    assert data and not issues


def test_ratio_checks_read_the_whole_batch_and_keep_intentional_placeholders(tmp_path):
    from birds.harness.guard import ToolError

    ctx = Context(config=Config(workspace=tmp_path, audit_file=None), http=None, lang="en")
    ctx.agent_first = True
    path = tmp_path / "series.xlsx"
    path.write_bytes(native(annual()))
    operation = {"op": "set_value", "id": "Suivi!D3", "value": "=D2/B2", "format": "0.0%"}
    issues = []
    data, _ = officemap.apply(path.read_bytes(), path.name, [
        operation, {"op": "set_value", "id": "Suivi!D2", "value": 20},
    ], formula_checks=issues)
    assert data and not issues
    args = {"path": path.name, "operations": [operation]}
    with pytest.raises(ToolError, match="D2"):
        officetools.edit(None, args, Run(), ctx)
    assert not ctx.files
    officetools.edit(None, args, Run(), ctx)
    assert load_workbook(tmp_path / ctx.files[0])["Suivi"]["D3"].value == "=D2/B2"


def test_version_read_and_download_after_two_native_edits(tmp_path):
    ctx = Context(config=Config(workspace=tmp_path, audit_file=None), http=None, lang="fr")
    ctx.agent_first = True
    name = "budget.xlsx"
    original = native(sales())
    (tmp_path / name).write_bytes(original)

    def revise(version, ops, amount, total):
        report = officetools.edit(None, {"path": name, "operations": ops}, Run(), ctx)
        path, n, got = officetools.resolve(tmp_path, name)
        assert n == version and path.name == f"budget-v{version}.xlsx" and path.name in report
        text = officetools.read_map(ctx, path, n, got)
        assert f"=SUM(Ventes!D2:D4) (= {total})" in text
        download = load_workbook(path, data_only=True)
        assert download["Ventes"]["D3"].value == amount
        assert download["Bilan"]["B1"].value == total
        assert download["Bilan"]["C1"].value == pytest.approx(total * 1.2)
        wb = load_workbook(path)
        sheet = wb["Ventes"]
        assert sheet["A2"].value == "Metz" and sheet["A4"].value == "Lyon"
        assert sheet["D3"].value == ("=B3*C3" if version == 2 else "=B3*C3+7")
        assert sheet["D3"].number_format == "#,##0.00" and sheet.freeze_panes == "B2"
        series = wb["Bilan"]._charts[0].series[0]
        assert series.val.numRef.f == "'Ventes'!$D$2:$D$4"
        assert series.val.numRef.numCache.formatCode == "#,##0.00"
        assert [p.v for p in series.val.numRef.numCache.pt] == [45, amount, 42]
        assert [p.v for p in series.cat.strRef.strCache.pt] == ["Metz", "Nancy", "Lyon"]
        return path.read_bytes()

    second = revise(2, [
        {"op": "set_value", "id": "Ventes!B2", "value": 15},
        {"op": "replace_text", "id": "Ventes!A2", "find": "Lyon", "replace": "Metz"},
    ], 28, 115)
    revise(3, [{"op": "set_value", "id": "Ventes!D3", "value": "=B3*C3+7"}], 35, 122)
    assert (tmp_path / name).read_bytes() == original
    assert (tmp_path / "bird_out" / "budget-v2.xlsx").read_bytes() == second


def test_bad_target_or_merged_range_cannot_overwrite_other_values():
    wb = sales()
    wb["Ventes"].merge_cells("A5:B5")
    wb["Ventes"]["A5"] = "Entête"
    data, log = officemap.apply(native(wb), "budget.xlsx", [
        {"op": "replace_text", "id": "Ventes!A", "find": "Lyon", "replace": "Oups"},
        {"op": "replace_text", "id": "Ventes!B4:A2", "find": "Lyon", "replace": "Oups"},
        {"op": "set_value", "id": "Ventes!B2"},
        {"op": "set_value", "id": "Ventes!A4:B5", "value": 0},
        {"op": "replace_text", "id": "'Ventes'!A2:A3", "find": "Lyon", "replace": "=1+1"},
    ])
    assert sum(line.startswith("refused") for line in log) == 4, log
    ws = load_workbook(io.BytesIO(data))["Ventes"]
    assert ws["A2"].value == "=1+1" and ws["A2"].data_type == "s"
    assert ws["A4"].value == "Lyon" and ws["B2"].value == 10 and ws["A5"].value == "Entête"


@pytest.mark.parametrize("agent", [True, False])
def test_uncomputed_formula_never_certifies_its_dependents_or_a_stale_chart(agent):
    wb = sales()
    wb["Ventes"]["D3"] = "=OFFSET(B3,0,0)"
    if agent:
        data, _ = officemap.apply(native(wb), "budget.xlsx", [{"op": "set_value", "id": "Ventes!B3", "value": 9}])
    else:
        book = model.book_from_openpyxl(wb, "budget.xlsx")
        book.cache[("Ventes", 3, 4)] = 500  # cache of the previous revision, helpful only when reading it
        assert book.value("Ventes", 3, 4) == 500
        data = export.save(State(book))[0]
    wb = load_workbook(io.BytesIO(data), data_only=True)
    assert wb["Ventes"]["D3"].value is None and wb["Ventes"]["D2"].value == 30
    assert wb["Bilan"]["B1"].value is None and wb["Bilan"]["C1"].value is None
    assert wb["Bilan"]._charts[0].series[0].val.numRef.numCache is None
    assert "=SUM(Ventes!D2:D4) (=" not in officemap.outline(data, "budget.xlsx")["text"]


def test_native_chart_text_categories_and_sparse_data_keep_indices():
    wb = sales()
    series = wb["Bilan"]._charts[0].series[0]
    series.cat.strRef = None
    wb["Bilan"]._charts[0].set_categories(Reference(wb["Ventes"], min_col=1, min_row=2, max_row=4))
    wb["Ventes"]["D3"] = None
    wb["Ventes"]["D2"] = 0
    data = export.save(State(model.book_from_openpyxl(wb, "budget.xlsx")))[0]
    chart = load_workbook(io.BytesIO(data))["Bilan"]._charts[0]
    assert [pt.v for pt in chart.series[0].cat.strRef.strCache.pt] == ["Lyon", "Nancy", "Lyon"]
    values = chart.series[0].val.numRef.numCache
    assert values.ptCount == 3 and [(pt.idx, pt.v) for pt in values.pt] == [(0, 0), (2, 42)]


def test_replacement_would_truncate_a_cell_reject_before_changing_anything():
    wb = sales()
    wb["Ventes"]["A3"] = "Lyon" * 8000
    data, log = officemap.apply(native(wb), "budget.xlsx", [
        {"op": "replace_text", "id": "Ventes!A2:A4", "find": "Lyon", "replace": "Lyon Est"},
    ])
    assert any("refused replace_text" in line for line in log)
    ws = load_workbook(io.BytesIO(data))["Ventes"]
    assert ws["A2"].value == "Lyon" and ws["A3"].value == "Lyon" * 8000


def test_unverified_written_formula_and_dependents_are_reported_for_recalculation():
    data, log = officemap.apply(native(sales()), "budget.xlsx", [
        {"op": "set_value", "id": "Ventes!D3", "value": "=OFFSET(B3,0,0)"},
        {"op": "set_value", "id": "Bilan!C1", "value": "=B1*1.1"},
    ])
    assert data and any("warning Bilan!C1" in line for line in log), log
    assert not any(line.startswith("values ") for line in log)


def test_create_then_edit_chart_on_a_quoted_sheet():
    wb = Workbook()
    ws = wb.active
    ws.title = "Données d'entrée de l'année N-1"  # 31 characters, more when quoted
    quoted = "'Données d''entrée de l''année N-1'!"
    ws.append(["Ville", "Total"])
    ws.append(["Lyon", 3])
    ws.append(["Metz", 10])
    wb.create_sheet("Bilan")
    version, log = officemap.apply(native(wb), "budget.xlsx", [
        {"op": "add_chart", "id": "Bilan!B2", "values": quoted + "A1:B3", "chart": "line"},
    ])
    data, log2 = officemap.apply(version, "budget.xlsx", [
        {"op": "set_value", "id": quoted + "B2", "value": "=B3+1"},
        {"op": "replace_text", "id": quoted + "B1", "find": "Total", "replace": "Visites"},
    ])
    assert not any(line.startswith("refused") for line in log + log2), log + log2
    series = load_workbook(io.BytesIO(data))["Bilan"]._charts[0].series[0]
    assert [pt.v for pt in series.tx.strRef.strCache.pt] == ["Visites"]
    assert [pt.v for pt in series.cat.strRef.strCache.pt] == ["Lyon", "Metz"]
    assert [pt.v for pt in series.val.numRef.numCache.pt] == [11, 10]
