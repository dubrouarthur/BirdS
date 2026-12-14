"""Local Excel names must keep their scope through successive chat edits and chart refreshes."""

import io

import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.workbook.defined_name import DefinedName

from birds.harness import officetools
from birds.harness.config import Config, Context
from birds.harness.workbook import export, model, ops


class Run:
    lang, flagged = "fr", False


def regional_budget():
    wb = Workbook()
    summary = wb.active
    summary.title = "Bilan"
    summary.column_dimensions["A"].width = 18
    summary.append(["Région", "Montant"])
    for region, revenue, rate in [("Nord", 100, 0.1), ("Sud", 200, 0.2)]:
        ws = wb.create_sheet(region)
        ws.append(["Ventes", revenue])
        ws.append(["Taux", rate])
        ws.append(["Montant", "=B1*Taux"])
        ws.defined_names.add(DefinedName("Taux", attr_text=f"{region}!$B$2"))
        summary.append([region, f"={region}!B3"])
    summary.append(["Total", "=SUM(B2:B3)"])
    summary.append(["Taux général", 0.5])
    wb.defined_names.add(DefinedName("Taux", attr_text="Bilan!$B$5"))
    summary.append(["Autre", "=100*Taux"])
    chart = BarChart()
    chart.width = 9
    chart.legend = None
    chart.add_data(Reference(summary, min_col=2, min_row=2, max_row=3))
    chart.set_categories(Reference(summary, min_col=1, min_row=2, max_row=3))
    summary.add_chart(chart, "A8")
    return wb


def test_local_rates_override_global_per_sheet_across_two_chat_edits(tmp_path):
    ctx = Context(config=Config(workspace=tmp_path, audit_file=None), http=None, lang="fr")
    ctx.agent_first = True
    name = "budget.xlsx"
    regional_budget().save(tmp_path / name)
    for version, cell, rate, amounts in [(2, "Nord!B2", 0.3, [30, 40]), (3, "Sud!B2", 0.4, [30, 80])]:
        op = {"op": "set_value", "id": cell, "value": rate}
        officetools.edit(None, {"path": name, "operations": [op]}, Run(), ctx)
        path, n, got = officetools.resolve(tmp_path, name)
        assert n == version
        data = load_workbook(path, data_only=True)
        assert [data[region]["B3"].value for region in ("Nord", "Sud")] == amounts
        assert data["Bilan"]["B4"].value == sum(amounts)
        assert data["Bilan"]["B6"].value == 50
        assert f"=SUM(B2:B3) (= {sum(amounts)})" in officetools.read_map(ctx, path, n, got)
        wb = load_workbook(path)
        assert wb["Nord"]["B3"].value == wb["Sud"]["B3"].value == "=B1*Taux"
        cache = wb["Bilan"]._charts[0].series[0].val.numRef.numCache
        assert [p.v for p in cache.pt] == amounts


def test_local_name_follows_insert_then_quoted_sheet_rename_on_replay():
    wb = regional_budget()
    state = ops.State(model.book_from_openpyxl(wb, "budget.xlsx"))
    ops.replay(state, [
        {"ops": [{"op": "insert_rows", "sheet": "Nord", "at": 2, "count": 1}]},
        {"ops": [{"op": "rename_sheet", "name": "Nord", "new_name": "L'Est"}]},
        {"ops": [{"op": "set_formula", "range": "Bilan!B7", "formula": "=100*'L''Est'!taux"}]},
    ])
    raw = export.save(state)[0]
    saved = load_workbook(io.BytesIO(raw))
    assert saved["L'Est"].defined_names["Taux"].attr_text == "'L''Est'!$B$3"
    assert saved["Sud"].defined_names["Taux"].attr_text == "Sud!$B$2"
    assert saved.defined_names["Taux"].attr_text == "Bilan!$B$5"
    data = load_workbook(io.BytesIO(raw), data_only=True)
    assert data["Bilan"]["B7"].value == 10
    assert data["Bilan"]["B4"].value == 50


def test_short_local_name_is_neither_a_whole_column_nor_visible_to_other_sheets():
    wb = regional_budget()
    wb["Nord"].defined_names.add(DefinedName("CA", attr_text="Nord!$B$1"))
    wb["Nord"]["CA1"] = 7
    state = ops.State(model.book_from_openpyxl(wb, "budget.xlsx"))
    ops.replay(state, [{"ops": [{"op": "set_formula", "range": "Nord!B4", "formula": "=SUM(CA)+SUM(CA:CA)"}]}])
    assert state.book.value("Nord", 4, 2) == 107
    with pytest.raises(ops.PatchError, match="CA"):
        ops.replay(state, [{"ops": [{"op": "set_formula", "range": "Sud!B4", "formula": "=SUM(CA)"}]}])


def test_missing_sheet_never_falls_back_to_global_name_even_inside_iferror():
    state = ops.State(model.book_from_openpyxl(regional_budget(), "budget.xlsx"))
    op = {"op": "set_formula", "range": "Bilan!B7", "formula": "=IFERROR(Absent!Taux,0)"}
    with pytest.raises(ops.PatchError, match="Absent"):
        ops.replay(state, [{"ops": [op]}])
