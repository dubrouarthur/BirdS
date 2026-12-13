"""Use the spreadsheet tools actually offered to the agent, including after a stale canvas call."""

from types import SimpleNamespace

import pytest
from openpyxl import Workbook

from birds.harness import agentfirst, guard
from birds.harness.agent import Hooks
from birds.harness.config import Config, Context
from birds.harness.workbook import agenttool


def _session(root, native, lang, *names):
    for name in names:
        if name.endswith(".xlsx"):
            book = Workbook()
            book.active.append(["Item", "Cost"])
            book.active.append(["Coffee", 4])
            book.save(root / name)
        else:
            (root / name).write_text("Item,Cost\nTea,2\nJuice,3\n", encoding="utf-8")
    agenttool.note_state(root, list(names), {})
    cfg = Config(workspace=root, audit_file=None, agent_first=True)
    ctx = Context(config=cfg, http=None, lang=lang)
    ctx.agent_first = True
    ctx.docs_native = native
    ctx.office = agentfirst.office_on(ctx, cfg)
    agent = SimpleNamespace(_meta=agentfirst.schemas([], True, ctx.office, docs=native),
                            _canvas_ok=True, hooks=Hooks(), audit=SimpleNamespace(log=lambda *a, **k: None))
    return agent, SimpleNamespace(steps=[], lang=lang), ctx


def _obsolete_call(agent, run, ctx):
    canvas = next(t["function"] for t in agent._meta if t["function"]["name"] == "create_in_canvas")
    assert "sheet" not in canvas["parameters"]["properties"]["kind"]["enum"]
    args = {"kind": "sheet", "request": "Budget"}
    step, text = agentfirst.call(agent, "create_in_canvas", args, 1, run, ctx)
    assert step.decision == "rejected" and not getattr(run, "canvas_ask", None) and not ctx.widgets
    return text


@pytest.mark.parametrize("lang", ["fr", "en"])
@pytest.mark.parametrize("native", [False, True])
def test_new_workbook_guidance_matches_the_deployed_writer(tmp_path, lang, native):
    agent, run, ctx = _session(tmp_path, native, lang)
    writer, absent = ("make_excel", "make_sheet") if native else ("make_sheet", "make_excel")
    method = agentfirst.method(lang, deck=False, docs=native)
    assert writer in method and absent not in method and "create_in_canvas" not in method
    result = _obsolete_call(agent, run, ctx)
    assert writer in result and absent not in result
    assert "edit_workbook" not in result and "edit_office_file" not in result


@pytest.mark.parametrize("lang", ["fr", "en"])
@pytest.mark.parametrize("native", [False, True])
def test_open_table_guidance_and_recovery_use_the_same_table(tmp_path, lang, native):
    agent, run, ctx = _session(tmp_path, native, lang, "table.csv")
    writer, absent = ("make_excel", "make_sheet") if native else ("make_sheet", "make_excel")
    note = agentfirst.context_note(ctx, lang)
    assert "edit_workbook" in note and "table.csv" in note
    assert writer in note and absent not in note and "create_in_canvas" not in note
    assert "create_in_canvas" not in agenttool.schema()["function"]["description"]
    result = _obsolete_call(agent, run, ctx)
    assert "edit_workbook" in result and "edit_office_file" not in result
    assert writer in result and absent not in result
    args = {"operations": [{"op": "add_rows", "rows": [["Water", 1]]}]}
    step, _ = agentfirst.call(agent, "edit_workbook", args, 2, run, ctx)
    assert not step.error
    card, = ctx.widgets
    assert card["name"] == "table.csv" and card["version"] == 2 and card["patch"]["applied"]


@pytest.mark.parametrize("native", [False, True])
def test_xlsx_recovery_uses_the_office_editor(tmp_path, native):
    agent, run, ctx = _session(tmp_path, native, "fr", "Budget.xlsx")
    result = _obsolete_call(agent, run, ctx)
    assert "read_file" in result and "edit_office_file" in result and "edit_workbook" not in result
    if native:
        assert "make_excel" in result and "path" in result and "replace" in result


def test_xlsx_name_never_falls_back_to_the_only_open_csv(tmp_path):
    agent, run, ctx = _session(tmp_path, True, "en", "table.csv", "Budget.xlsx")
    args = {"name": "BUDGET.XLSX", "operations": [{"op": "add_rows", "rows": [["Water", 1]]}]}
    step, result = agentfirst.call(agent, "edit_workbook", args, 1, run, ctx)
    assert step.error and "edit_office_file" in result and "read_file" in result
    assert not ctx.widgets and not getattr(ctx, "workbook_done", None)


@pytest.mark.parametrize("asked, files", [
    ("absent.csv", ("original.csv",)),
    ("archived.xlsm", ("original.csv",)),
    ("", ("original.csv", "second.csv")),
])
def test_missing_or_ambiguous_target_never_modifies_the_first_available_file(tmp_path, asked, files):
    agent, run, ctx = _session(tmp_path, True, "en", *files)
    args = {"operations": [{"op": "add_rows", "rows": [["Water", 1]]}]}
    if asked:
        args["name"] = asked
    step, result = agentfirst.call(agent, "edit_workbook", args, 1, run, ctx)
    assert step.error and "original.csv" in result
    assert not ctx.widgets and not getattr(ctx, "workbook_done", None)
    step, _ = agentfirst.call(agent, "edit_workbook", {**args, "name": "original.csv"}, 2, run, ctx)
    assert not step.error and [card["name"] for card in ctx.widgets] == ["original.csv"]


def test_stale_schema_cannot_reopen_the_old_sheet_editor(tmp_path):
    agent, run, ctx = _session(tmp_path, True, "fr", "table.csv")
    canvas = next(t["function"] for t in agent._meta if t["function"]["name"] == "create_in_canvas")
    canvas["parameters"]["properties"]["kind"]["enum"].append("sheet")
    _obsolete_call_args = {"kind": "sheet", "request": "Ajouter une ligne"}
    for gen in (1, 2):
        step, result = agentfirst.call(agent, "create_in_canvas", _obsolete_call_args, gen, run, ctx)
        assert step.error and "edit_workbook" in result and "make_excel" in result
        assert not getattr(run, "canvas_ask", None)
    with pytest.raises(guard.ToolError, match="call make_excel"):
        agenttool.no_new_table(ctx, "create_in_canvas")
