"""DOC-10: the table open in Bird's spreadsheet is handed over as an Excel file, chart included, by the tool that
changes it (live 16/12/2026: « exporte ce tableau en Excel avec le graphique » was refused after a chart on a CSV)."""

import io
from types import SimpleNamespace

import pytest
from openpyxl import load_workbook

from birds.harness import agentfirst, guard
from birds.harness.agent import Hooks
from birds.harness.config import Config, Context
from birds.harness.workbook import agenttool


def _session(root, lang="fr"):
    (root / "ventes.csv").write_text("Mois,Ventes\nJanvier,120\nFévrier,95\nMars,143\n", encoding="utf-8")
    agenttool.note_state(root, ["ventes.csv"], {})
    cfg = Config(workspace=root, audit_file=None, agent_first=True)
    ctx = Context(config=cfg, http=None, lang=lang)
    ctx.agent_first = True
    ctx.office = agentfirst.office_on(ctx, cfg)
    agent = SimpleNamespace(_meta=agentfirst.schemas([], True, ctx.office), _canvas_ok=True, hooks=Hooks(),
                            audit=SimpleNamespace(log=lambda *a, **k: None))
    return agent, SimpleNamespace(steps=[], lang=lang, flagged=False), ctx


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_export_after_a_chart_delivers_one_workbook_with_the_chart(tmp_path, lang):
    agent, run, ctx = _session(tmp_path, lang)
    step, text = agentfirst.call(agent, "edit_workbook", {"operations": [
        {"op": "add_chart", "data": "A1:B4", "type": "bar"}]}, 1, run, ctx)
    assert not step.error, text
    run.steps.append(step)
    step, text = agentfirst.call(agent, "edit_workbook", {"export": "xlsx"}, 2, run, ctx)
    assert not step.error and "File delivered" in text and "1 chart(s) included" in text, text
    assert len(ctx.files) == 1 and ctx.files[0].endswith(".xlsx")
    book = load_workbook(io.BytesIO((tmp_path / ctx.files[0]).read_bytes()))
    sheet = book.worksheets[0]
    assert [c.value for c in sheet["A"]][:4] == ["Mois", "Janvier", "Février", "Mars"]
    assert [c.value for c in sheet["B"]][1:4] == [120, 95, 143]
    assert len(sheet._charts) == 1
    assert ctx.widgets[-1]["type"] == "workbook" and ctx.widgets[-1]["version"] == 2  # the table shown again
    assert step.info["workbook"]["export"].endswith(".xlsx")
    # the table itself did not move: no new version for an export
    assert len(ctx.workbook_done["ventes.csv"]) == 1


def test_export_csv_and_a_call_with_nothing_to_do(tmp_path):
    agent, run, ctx = _session(tmp_path)
    step, text = agentfirst.call(agent, "edit_workbook", {"export": "csv"}, 1, run, ctx)
    assert not step.error and ctx.files[0].endswith(".csv"), text
    assert "Janvier" in (tmp_path / ctx.files[0]).read_text(encoding="utf-8-sig")
    step, text = agentfirst.call(agent, "edit_workbook", {}, 2, run, ctx)
    assert step.error and "operations" in text and "export" in text
    assert len(ctx.files) == 1


def test_the_model_is_told_the_table_can_be_exported(tmp_path):
    _agent, _run, ctx = _session(tmp_path)
    assert "export" in agenttool.DESC and "edit_workbook avec export" in agenttool.context_line(ctx, "fr")
    assert "edit_workbook with export" in agenttool.context_line(ctx, "en")
    assert guard  # the tool's refusals stay ToolErrors


def test_a_chart_plan_over_text_columns_goes_back_to_the_model(tmp_path):
    """Live 16/12/2026: the planner charted the whole order table (client and product names as series)."""
    from openpyxl import Workbook

    from birds.harness.workbook import hooks, planner

    book = Workbook()
    for row in (["Date", "Client", "Produit", "Quantité", "Prix unitaire", "Région"],
                ["2026-01-02", "Durand", "Lampe", 2, 30.5, "Nord"], ["2026-01-03", "Petit", "Table", 1, 120, "Sud"],
                ["2026-01-04", "Roux", "Lampe", 4, 30.5, "Nord"]):
        book.active.append(row)
    book.active.title = "Commandes"
    book.save(tmp_path / "commandes.xlsx")
    state, err = hooks.load(tmp_path / "commandes.xlsx", "commandes.xlsx", [], "fr")
    assert not err

    def why(data):
        return planner.check(state, {"intent": "edit", "patch": {"title": "g", "ops": [
            {"op": "add_chart", "data": data, "type": "bar"}]}})[1]

    assert "« Client »" in why("Commandes!A1:F4") and "intent query" in why("Commandes!A1:F4")
    assert why("Commandes!C1:E4") == "" and why("Commandes!D1:E4") == ""
