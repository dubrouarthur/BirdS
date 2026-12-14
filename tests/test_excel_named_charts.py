"""Named ranges must feed native charts in every downloadable revision of a workbook."""

import io
import shutil
import subprocess

import pytest
from openpyxl import load_workbook
from openpyxl.workbook.defined_name import DefinedName

from birds.harness import officetools
from birds.harness.config import Config, Context
from birds.harness.workbook import agenttool, export, hooks, model, ops
from tests.test_excel_revision import Run, sales


def _named_sales(link):
    wb = sales()
    source = wb["Ventes"]
    summary = wb["Bilan"]
    wb.defined_names.add(DefinedName("CA", attr_text="'Ventes'!$B$2:$B$4"))
    source.defined_names.add(DefinedName("CA", attr_text="'Ventes'!$D$2:$D$4"))
    source.defined_names.add(DefinedName("Villes", attr_text="'Ventes'!$A$2:$A$4"))
    wb.defined_names.add(DefinedName("Montants", attr_text="'Ventes'!$D$2:$D$4"))
    # A same-named local range on the chart's sheet must not shadow a bare chart reference.
    summary.defined_names.add(DefinedName("Montants", attr_text="'Ventes'!$B$2:$B$4"))
    wb.defined_names.add(DefinedName("Entete", attr_text="'Ventes'!$D$1"))
    series = summary._charts[0].series[0]
    series.val.numRef.f = link
    series.cat.strRef.f = "'Ventes'!Villes"
    series.tx.strRef.f = "Entete"
    return wb


def _edit(ctx, path, *pairs):
    changes = [dict(op="set_value", id=cell, value=value) for cell, value in pairs]
    officetools.edit(None, {"path": path.name, "operations": changes}, Run(), ctx)
    return officetools.resolve(path.parent, path.name)


@pytest.mark.parametrize("link", ["'Ventes'!ca", "Montants", "[0]!Montants"])
def test_two_chat_edits_keep_named_chart_consistent_with_formulas_and_reopened_totals(tmp_path, link):
    path = tmp_path / "budget.xlsx"
    _named_sales(link).save(path)
    original = path.read_bytes()
    ctx = Context(config=Config(workspace=tmp_path, audit_file=None), http=None, lang="fr")
    ctx.agent_first = True
    for version, changes, values, title in [
        (2, [("Ventes!B2", 15), ("Ventes!A2", "Metz")], [45, 28, 42], "Total"),
        (3, [("Ventes!D3", "=B3*C3+7"), ("Ventes!D1", "Coût")], [45, 35, 42], "Coût"),
    ]:
        download, n, got = _edit(ctx, path, *changes)
        assert n == version
        assert f"=SUM(Ventes!D2:D4) (= {sum(values)})" in officetools.read_map(ctx, download, n, got)
        data = load_workbook(download, data_only=True)
        assert [data["Ventes"][f"D{i}"].value for i in range(2, 5)] == values
        assert data["Bilan"]["B1"].value == sum(values)
        reopened = load_workbook(download)
        assert reopened["Ventes"]["D3"].value == ("=B3*C3" if version == 2 else "=B3*C3+7")
        series = reopened["Bilan"]._charts[0].series[0]
        assert series.val.numRef.f == link
        assert series.val.numRef.numCache.formatCode == "#,##0.00"
        assert [p.v for p in series.val.numRef.numCache.pt] == values
        assert [p.v for p in series.cat.strRef.strCache.pt] == ["Metz", "Nancy", "Lyon"]
        assert series.tx.strRef.strCache.pt[0].v == title
    assert path.read_bytes() == original


def _replay(wb, *changes):
    state = ops.State(model.book_from_openpyxl(wb, "budget.xlsx"))
    ops.replay(state, [{"ops": [op]} for op in changes])
    return load_workbook(io.BytesIO(export.save(state)[0]))


def test_named_curve_moves_once_then_follows_a_renamed_sheet_and_the_next_chat_edit(tmp_path):
    path = tmp_path / "budget.xlsx"
    _named_sales("Ventes!CA").save(path)
    history = {path.name: [
        {"ops": [dict(op="insert_cols", sheet="Ventes", at="C", count=1)]},
        {"ops": [dict(op="rename_sheet", name="Ventes", new_name="L'été")]},
    ]}
    state = hooks.stage_xlsx(tmp_path, [path.name], history, None, "fr")
    assert isinstance(state, ops.State) and state.version == 3
    agenttool.note_state(tmp_path, [path.name], history)
    ctx = Context(config=Config(workspace=tmp_path, audit_file=None), http=None, lang="fr")
    ctx.agent_first = True
    download, version, _ = _edit(ctx, path, ("'L''été'!B3", 5))
    assert version == 4 and load_workbook(download, data_only=True)["Bilan"]["B1"].value == 107
    wb = load_workbook(download)
    series = wb["Bilan"]._charts[0].series[0]
    assert wb["L'été"].defined_names["CA"].attr_text == "'L''été'!$E$2:$E$4"
    assert series.val.numRef.f == "'L''été'!CA"
    assert series.cat.strRef.f == "'L''été'!Villes"
    assert series.tx.strRef.f == "Entete"
    assert [p.v for p in series.val.numRef.numCache.pt] == [30, 35, 42]


def test_named_source_deleted_or_unverified_cannot_keep_old_values():
    wb = _replay(_named_sales("Montants"), dict(op="delete_cols", sheet="Ventes", at="D", count=1))
    assert wb.defined_names["Montants"].attr_text == "#REF!"
    assert wb["Bilan"]._charts[0].series[0].val.numRef.numCache is None
    original = _named_sales("Montants")
    original["Ventes"]["D3"] = "=OFFSET(B3,0,0)"
    wb = _replay(original)
    assert wb["Bilan"]._charts[0].series[0].val.numRef.numCache is None


@pytest.mark.parametrize("link", [
    "'[1]Ventes'!CA", "Autre.xlsx!Montants", "Ventes!Montants", "Inconnu", "Relatif", "Variable", "Externe",
])
def test_opaque_external_or_relative_links_never_borrow_local_data(link):
    original = _named_sales(link)
    original.defined_names.add(DefinedName("Relatif", attr_text="Ventes!D2:D4"))
    original.defined_names.add(DefinedName("Variable", attr_text="OFFSET(Ventes!$D$2,0,0,3)"))
    original.defined_names.add(DefinedName("Externe", attr_text="'[1]Ventes'!$D$2:$D$4"))
    wb = _replay(original, dict(op="set_values", range="Ventes!B2", values=[[15]]))
    ref = wb["Bilan"]._charts[0].series[0].val.numRef
    assert ref.f == link
    assert [p.v for p in ref.numCache.pt] == [30, 28, 42]


def test_rebinding_a_workbook_name_keeps_the_native_link_live_on_the_next_edit():
    wb = _replay(
        _named_sales("Montants"),
        dict(op="named_range", name="Montants", ref="Ventes!C2:C4"),
        dict(op="set_values", range="Ventes!C4", values=[[18]]),
    )
    ref = wb["Bilan"]._charts[0].series[0].val.numRef
    assert ref.f == "Montants"
    assert [p.v for p in ref.numCache.pt] == [3, 7, 18]


@pytest.mark.skipif(not shutil.which("soffice"), reason="LibreOffice is not installed")
def test_calc_rebuilds_the_same_series_after_removing_all_cached_results(tmp_path):
    source = tmp_path / "budget.xlsx"
    _named_sales("'Ventes'!ca").save(source)
    ctx = Context(config=Config(workspace=tmp_path, audit_file=None), http=None, lang="fr")
    ctx.agent_first = True
    _edit(ctx, source, ("Ventes!B2", 15), ("Ventes!A2", "Metz"))
    download, version, _ = _edit(ctx, source, ("Ventes!D3", "=B3*C3+7"), ("Ventes!D1", "Coût"))
    assert version == 3

    def values(path):
        wb = load_workbook(path, data_only=True)
        series = wb["Bilan"]._charts[0].series[0]
        return (wb["Bilan"]["B1"].value, [p.v for p in series.val.numRef.numCache.pt],
                [p.v for p in series.cat.strRef.strCache.pt], series.tx.strRef.strCache.pt[0].v)

    # Saving formulas through openpyxl clears their cached cell results. Strip the chart caches too.
    wb = load_workbook(download)
    series = wb["Bilan"]._charts[0].series[0]
    series.val.numRef.numCache = series.cat.strRef.strCache = series.tx.strRef.strCache = None
    clean = tmp_path / "uncached.xlsx"
    wb.save(clean)
    assert load_workbook(clean, data_only=True)["Bilan"]["B1"].value is None
    output = tmp_path / "recalculated"
    output.mkdir()
    subprocess.run(
        ["soffice", "--headless", "--norestore", f"-env:UserInstallation={(tmp_path / 'lo').as_uri()}",
         "--convert-to", "xlsx", "--outdir", str(output), str(clean)],
        capture_output=True, timeout=60, check=True,
    )
    assert values(output / clean.name) == values(download) == (122, [45, 35, 42], ["Metz", "Nancy", "Lyon"], "Coût")
