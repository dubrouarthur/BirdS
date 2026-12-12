"""One spreadsheet system (owner, 12/12/2026: « c'est quoi cette histoire ! j'ai l'ancienne version du tableur »,
« tout doit s'ouvrir comme un tableau excel et être géré en code natif »).

Production gave « crée un tableau des ventes d'une boutique par mois » a canvas mini-sheet whose « Variation » column
was empty in its 12 rows, and the answer said « Le tableur est prêt » (docs/audit/2026-12-12/tableur-diagnostic.md).
Now: every new table is a real Excel workbook written in native code (make_excel, birdsheet, run on Bird Runner),
checked column by column by Bird's own bounded formula engine (birds/harness/workbook/made.py), sent back to the
model ONCE with the exact defect, said plainly when still there (never « prêt »), and opened in the Classeur with
« Valeurs d'exemple » when the harness found no source for its figures. The canvas mini-sheet only shows old
conversations. These tests run the real tool on a real local Bird Runner (the render is switched off: the checks
must hold without it)."""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

import httpx
import openpyxl
import pytest

from birds.harness import agentfirst, doccode, docrender, guard
from birds.harness.config import Config, Context
from birds.harness.workbook import made

ROOT = Path(__file__).resolve().parents[1]
TOKEN = "test-token-tableur-0123456789ab"
OWNER = "crée un tableau des ventes d'une boutique par mois"

MONTHS = ("Janvier", "Février", "Mars", "Avril", "Mai", "Juin", "Juillet", "Août", "Septembre", "Octobre",
          "Novembre", "Décembre")  # fmt: skip
SALES = (12400, 13100, 12800, 14200, 15100, 16800, 17900, 16300, 15400, 16100, 18700, 21300)

# the owner's case as the model wrote it in production: « Variation » named, "" in all its 12 rows
EMPTY = f"""from birdsheet import Book
MOIS = {list(MONTHS)!r}
VENTES = {list(SALES)!r}
b = Book("Ventes d'une boutique par mois", theme="corporate", lang="fr")
s = b.sheet("Ventes", title="Ventes mensuelles", note="Montants en euros, exemple à remplacer")
s.table("Ventes", ["Mois", "Ventes", "Variation"], [[m, v, ""] for m, v in zip(MOIS, VENTES)],
        formats={{"Ventes": "eur", "Variation": "pct"}}, total={{"Ventes": "sum"}})
b.save()
"""
# the fix the defect asks for: its formula ([^Col] is the row above; the first month has none)
FIXED = EMPTY.replace('[[m, v, ""] for m, v in zip(MOIS, VENTES)]',
                      '[[m, v, "" if i == 0 else "=([Ventes]-[^Ventes])/[^Ventes]"] '
                      'for i, (m, v) in enumerate(zip(MOIS, VENTES))]')  # fmt: skip
CHART = 's.chart("line", "Ventes", x="Mois", y=["Ventes"], title="Les ventes montent en fin d\'année")\nb.save()'


def _port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def runner_cfg(tmp_path_factory):
    work, port = Path(tempfile.mkdtemp(prefix="bird-tableur-runner-")), _port()
    work.chmod(0o755)  # the runner's per-session user walks to its folder (production: /work, 0711)
    env = {"PATH": os.environ.get("PATH", ""), "RUNNER_TOKEN": TOKEN, "RUNNER_WORK": str(work), "PORT": str(port)}
    p = subprocess.Popen([sys.executable, "-I", str(ROOT / "deploy/runner/runner.py")], env=env,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)  # fmt: skip
    url = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            if httpx.get(url + "/healthz", timeout=1).status_code == 200:
                break
        except httpx.HTTPError:
            time.sleep(0.1)
    else:
        p.kill()
        pytest.skip("the runner did not start here")
    yield Config(workspace=tmp_path_factory.mktemp("ws"), audit_file=None, runner_url=url, runner_token=TOKEN)
    p.kill()
    shutil.rmtree(work, ignore_errors=True)


@pytest.fixture(autouse=True)
def no_render(monkeypatch):
    """No LibreOffice: every check of a workbook holds without its render (and the tool says it was not rendered)."""

    def fail(*_a, **_k):
        raise RuntimeError("no render here")

    monkeypatch.setattr(docrender, "render", fail)


class _Run:
    lang = "fr"


def _ctx(cfg, ws: Path, request: str = OWNER) -> Context:
    c = Config(workspace=ws, audit_file=None, runner_url=cfg.runner_url, runner_token=cfg.runner_token)
    ctx = Context(config=c, http=None)
    ctx.request = ctx.message = request
    ctx.agent_first = ctx.docs_native = True
    return ctx


def _book(path: Path, rows: list[list], heads=("Mois", "Ventes", "Variation")) -> Path:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Ventes"
    ws.append(list(heads))
    for r in rows:
        ws.append(r)
    wb.save(path)
    return path


# ---------------------------------------------------------------- the check: Bird's own engine, column by column


def test_a_named_column_left_empty_is_found_and_said_with_its_fix(tmp_path):
    p = _book(tmp_path / "v.xlsx", [[m, v, ""] for m, v in zip(MONTHS, SALES, strict=True)])
    (d,) = made.check_file(p)
    assert (d["code"], d["col"], d["head"], d["n"]) == ("empty", "C", "Variation", 12)
    (text,) = made.model_text([d])
    assert 'column C "Variation"' in text and "write its formula" in text and "12 data rows" in text
    assert made.person_text([d], "fr") == ["Colonne C « Variation » vide (12 lignes)"]
    assert made.person_text([d], "en") == ["Column C “Variation” is empty (12 rows)"]


def test_formulas_count_as_filled_once_birds_engine_computes_them(tmp_path):
    # openpyxl writes no cached value: an Excel viewer without calculation would show blanks; Bird's engine computes
    rows = [[m, v, None if i == 0 else f"=(B{i + 2}-B{i + 1})/B{i + 1}"] for i, (m, v) in
            enumerate(zip(MONTHS, SALES, strict=True))]  # fmt: skip
    p = _book(tmp_path / "f.xlsx", rows)
    assert made.check_file(p) == []
    book = made.open_checked(p)
    assert round(book.value("Ventes", 3, 3), 4) == round((13100 - 12400) / 12400, 4)
    # all zeros, and a formula that gives an error, are defects too; the error names its cell and its formula
    zeros = _book(tmp_path / "z.xlsx", [[m, 0, 1] for m in MONTHS])
    assert [(d["code"], d["col"]) for d in made.check_file(zeros)] == [("zeros", "B")]
    err = _book(tmp_path / "e.xlsx", [[m, v, f"=B{i + 2}/0"] for i, (m, v) in enumerate(zip(MONTHS, SALES, strict=True))])
    codes = {d["code"] for d in made.check_file(err)}
    assert "error" in codes and "#DIV/0!" in " ".join(made.model_text(made.check_file(err)))


def test_a_short_table_or_an_asked_blank_column_is_never_called_empty(tmp_path):
    assert made.check_file(_book(tmp_path / "s.xlsx", [["Janvier", 10, ""], ["Février", 12, ""]])) == []
    assert made.check_file(_book(tmp_path / "n.xlsx", [[m, v, ""] for m, v in zip(MONTHS, SALES, strict=True)],
                                 heads=("Mois", "Ventes", None))) == []  # fmt: skip


def test_the_cards_next_steps_follow_the_workbook_it_is(tmp_path):
    bare = made.open_checked(_book(tmp_path / "b.xlsx", [[m, v, 1] for m, v in zip(MONTHS, SALES, strict=True)]))
    labels = [c["label"] for c in made.chips(bare, "Ventes", [], "fr")]
    assert "Ajoute une ligne Total" in labels and "Fais-en un graphique" in labels
    wb = openpyxl.load_workbook(tmp_path / "b.xlsx")
    ws = wb["Ventes"]
    ws.append(["Total", "=SUM(B2:B13)", None])
    from openpyxl.chart import LineChart, Reference

    ch = LineChart()
    ch.add_data(Reference(ws, min_col=2, min_row=1, max_row=13), titles_from_data=True)
    ws.add_chart(ch, "E2")
    wb.save(tmp_path / "t.xlsx")
    done = made.open_checked(tmp_path / "t.xlsx")
    labels = [c["label"] for c in made.chips(done, "Ventes", [], "fr")]
    assert "Ajoute une ligne Total" not in labels and "Fais-en un graphique" not in labels  # it has both already
    fix = made.chips(done, "Ventes", [{"code": "empty", "head": "Variation", "col": "C", "n": 12}], "en")[0]
    assert fix["label"] == "Fill the Variation column" and fix.get("fix")


# ---------------------------------------------------------------- make_excel: re-plan once, then said plainly


def test_make_excel_sends_the_empty_column_back_once_and_delivers_the_fix_in_the_classeur(runner_cfg, tmp_path):
    ctx = _ctx(runner_cfg, tmp_path)
    with pytest.raises(guard.ToolError) as e:
        doccode.run(None, {"code": EMPTY}, _Run(), ctx, "xlsx")
    said = str(e.value)
    assert 'column D "Variation"' in said and "write its formula" in said and "nothing was delivered" in said
    assert not ctx.files and not ctx.widgets
    text = doccode.run(None, {"code": FIXED}, _Run(), ctx, "xlsx")
    assert "opened for the person in Bird's spreadsheet (the Classeur)" in text
    assert "pages as rendered" not in text and "could not be rendered" in text  # honest: no render here
    assert "Still seen" not in text and "Valeurs d'exemple" in text
    (card,) = ctx.widgets
    assert card["type"] == "workbook" and card["made"]["file"] == Path(ctx.files[0]).name and card["version"] == 1
    assert card["sample"] is True and card["missing"] == []
    data = (tmp_path / ctx.files[0]).read_bytes()
    assert doccode.embedded(data)[1]["sample"] is True  # the harness's verdict, kept in the file's manifest
    assert made.check_bytes(data) == []


def test_a_column_still_empty_after_its_fix_round_is_said_never_ready(runner_cfg, tmp_path):
    ctx = _ctx(runner_cfg, tmp_path)
    with pytest.raises(guard.ToolError):
        doccode.run(None, {"code": EMPTY}, _Run(), ctx, "xlsx")
    text = doccode.run(None, {"code": EMPTY}, _Run(), ctx, "xlsx")  # the model did not fix it: delivered, said
    assert "Still seen by Bird's check" in text and "Never call the workbook ready" in text
    (card,) = ctx.widgets
    assert card["missing"] == ["Colonne D « Variation » vide (12 lignes)"]
    run = SimpleNamespace(widgets=ctx.widgets, chips=[{"label": "Ajoute un onglet", "prompt": "Ajoute un onglet."}],
                          steps=[], files=ctx.files)  # fmt: skip
    made.finish(run, None, "fr")
    assert [c["label"] for c in run.chips] == ["Remplis la colonne Variation", "Ajoute un onglet"]
    assert all("fix" not in c for c in run.chips)
    # the answer that does not name the column left empty says it, plainly, after the model's own words
    run.answer = "Le classeur des ventes a 12 mois et un total."
    made.finish(run, None, "fr")
    assert run.answer == ("Le classeur des ventes a 12 mois et un total.\n\n"
                          "À compléter dans le classeur : Colonne D « Variation » vide (12 lignes).")  # fmt: skip
    run.answer = "La colonne Variation reste à remplir : dites-moi si je calcule l'écart d'un mois à l'autre."
    made.finish(run, None, "fr")
    assert "À compléter" not in run.answer  # named by the model already: said once


def test_the_answer_around_a_made_workbook_has_no_file_line_and_never_ends_empty():
    card = {"made": {"file": "conges-20261212-1.xlsx", "title": "Congés"}, "stats": {"sheets": 2, "rows": 1},
            "missing": ["Column C “Days” is empty (4 rows)"]}  # fmt: skip
    assert made.said("[congés-20261212.xlsx](//)", card, "en") == (
        "The workbook “Congés” is open in the Classeur: 2 sheets, 1 row.\n\n"
        "Still to complete in the workbook: Column C “Days” is empty (4 rows).")  # fmt: skip
    assert made.said("Fichier : conges-20261212-1.xlsx\nLes jours de congé, à remplir (Days).", card, "fr") == \
        "Les jours de congé, à remplir (Days)."  # fmt: skip


def test_a_next_version_keeps_the_sample_label_and_path_alone_shows_it_again(runner_cfg, tmp_path):
    ctx = _ctx(runner_cfg, tmp_path)
    doccode.run(None, {"code": FIXED}, _Run(), ctx, "xlsx")
    name = Path(ctx.files[0]).name
    # « fais-en un graphique »: v2, its figures read back from v1 — still Bird's example, still labelled
    ctx2 = _ctx(runner_cfg, tmp_path, "fais-en un graphique")
    text = doccode.run(None, {"path": name, "replace": [{"old": "b.save()", "new": CHART}]}, _Run(), ctx2, "xlsx")
    assert "version 2" in text
    (card2,) = ctx2.widgets
    assert card2["version"] == 2 and card2["sample"] is True
    v2 = Path(ctx2.files[0]).name
    assert len(openpyxl.load_workbook(tmp_path / ctx2.files[0])["Ventes"]._charts) == 1
    # « ajoute une ligne Total » on a workbook that has it: shown again as it is, no needless version 3
    ctx3 = _ctx(runner_cfg, tmp_path, "ajoute une ligne Total")
    text = doccode.run(None, {"path": v2}, _Run(), ctx3, "xlsx")
    assert text.startswith("Unchanged:") and "shown again" in text
    (card3,) = ctx3.widgets
    assert card3["version"] == 2 and card3["made"]["file"] == v2 and card3["sample"] is True
    assert ctx3.files == [f"bird_out/{v2}"] and ctx3.step_info["workbook"]["unchanged"] is True
    assert not list(tmp_path.glob("bird_out/*-v3.xlsx"))
    # the person's own figures replace the example: no label any more
    ctx4 = _ctx(runner_cfg, tmp_path, "mes ventes de janvier étaient de 9999 euros")
    doccode.run(None, {"path": v2, "replace": [{"old": "12400", "new": "9999"}]}, _Run(), ctx4, "xlsx")
    assert ctx4.widgets[0]["sample"] is True  # one figure of theirs among Bird's eleven: still example values
    assert made.sample_of_version(None, ctx4, {"sample": False}) is False


def test_birds_computer_unreachable_is_said_plainly_with_a_retry_and_no_other_tool(tmp_path):
    cfg = Config(workspace=tmp_path, audit_file=None, runner_url=f"http://127.0.0.1:{_port()}", runner_token=TOKEN)
    ctx = _ctx(cfg, tmp_path)
    with pytest.raises(guard.ToolError) as e:
        doccode.run(None, {"code": FIXED}, _Run(), ctx, "xlsx")
    assert "unreachable" in str(e.value) and "never make the file another way" in str(e.value)
    assert ctx.step_info.get("unreachable") is True and not ctx.files
    step = SimpleNamespace(tool="make_excel", error=str(e.value), info=ctx.step_info)
    run = SimpleNamespace(widgets=[], chips=[], steps=[step], files=[])
    made.finish(run, SimpleNamespace(request=OWNER), "fr")
    assert run.chips == [{"label": "Réessayer", "prompt": OWNER}]


def test_every_script_refused_by_its_checks_leaves_a_retry_first():
    # live 12/12/2026 (budget-asso): three make_excel refused (#NAME?), no file, « Je reprends… » and no way to
    failed = [SimpleNamespace(tool="make_excel", error="the workbook was not made", info={}) for _ in range(3)]
    own = [{"label": "Ajoute un onglet", "prompt": "Ajoute un onglet."}]
    run = SimpleNamespace(widgets=[], chips=list(own), steps=failed, files=[])
    made.finish(run, SimpleNamespace(request="Fais un tableau de suivi du budget"), "fr")
    assert run.chips == [{"label": "Réessayer", "prompt": "Fais un tableau de suivi du budget"}, *own]
    # one script refused, the next one delivered: nothing to retry
    ok = SimpleNamespace(tool="make_excel", error=None, info={})
    run = SimpleNamespace(widgets=[], chips=[], steps=[failed[0], ok], files=["budget.xlsx"])
    made.finish(run, SimpleNamespace(request="x"), "fr")
    assert run.chips == []


# ---------------------------------------------------------------- one system: the model is offered one table tool


def _tool(name: str) -> dict:
    return {"type": "function", "function": {"name": name, "description": name, "parameters": {"properties": {}}}}


def test_where_native_excel_runs_make_sheet_is_not_offered_nor_runs():
    shown, later = agentfirst.split([_tool("make_sheet"), _tool("make_document"), _tool("web_search")], docs=True)
    assert "make_sheet" not in shown and "make_sheet" not in {t["function"]["name"] for t in later}
    canvas = next(t for t in agentfirst.schemas([], True, None, docs=True) if t["function"]["name"] == "create_in_canvas")
    assert "sheet" not in canvas["function"]["parameters"]["properties"]["kind"]["enum"]
    assert "never a table or a spreadsheet" in canvas["function"]["description"]
    assert "a table of figures" in agentfirst.DOCS_SEARCH and "make_excel" in agentfirst.DOCS_SEARCH
    from birds.harness.tools.files import make_sheet

    ctx = SimpleNamespace(agent_first=True, docs_native=True)
    with pytest.raises(guard.ToolError, match="make_excel"):
        make_sheet({"title": "Ventes", "columns": ["Mois"], "rows": [["Janvier"]]}, ctx)
    assert "already has (a total, a chart)" in doccode.GUIDE_EXCEL  # path alone: shown again as it is


def test_without_birds_computer_make_sheet_is_checked_the_same_and_opens_in_the_classeur(tmp_path):
    from birds.harness.tools.files import make_sheet

    ctx = Context(config=Config(workspace=tmp_path, audit_file=None), http=None)
    ctx.request = OWNER
    args = {"title": "Ventes d'une boutique par mois", "columns": ["Mois", "Ventes", "Variation"],
            "rows": [[m, v, ""] for m, v in zip(MONTHS, SALES, strict=True)]}  # fmt: skip
    with pytest.raises(guard.ToolError) as e:
        make_sheet(args, ctx)
    assert 'column C "Variation"' in str(e.value) and not ctx.files
    text = make_sheet(args, ctx)  # not fixed: delivered with the defect said, never « ready »
    assert "never call the sheet ready" in text and "opened for the person in Bird's spreadsheet" in text
    (card,) = ctx.widgets
    assert card["made"]["tool"] == "make_sheet" and card["missing"] == ["Colonne C « Variation » vide (12 lignes)"]


def test_a_new_table_never_lands_in_the_canvas_mini_sheet(monkeypatch):
    from birds.canvas import turn
    from birds.web import canvas_web

    run = SimpleNamespace(canvas=None, chips=[], widgets=[], files=["bird_out/ventes.xlsx"], answer="Voilà.",
                          steps=[SimpleNamespace(tool="make_sheet", error=None, info={},
                                                 arguments={"title": "Ventes", "columns": ["Mois", "Ventes"],
                                                            "rows": [["Janvier", 12400]]})])  # fmt: skip
    canvas_web.adopt_files(run, None, "fr")
    assert run.canvas is None  # the file stays the turn's, opened in the Classeur by its card
    for mode in ("create", "patch"):
        monkeypatch.setattr(canvas_web, "_plan_for", lambda *a, _m=mode, **k: turn.Plan(_m, "sheet", "a1"))
        assert canvas_web.plan_for(SimpleNamespace(canvas=None, resume=None, messages=[]), "un tableau", "fr") is None
    monkeypatch.setattr(canvas_web, "_plan_for", lambda *a, **k: turn.Plan("create", "doc", "a1"))
    assert canvas_web.plan_for(SimpleNamespace(canvas=None, resume=None, messages=[]), "un rapport", "fr") is not None


def test_a_chart_of_invented_figures_points_to_the_workbook_of_the_conversation(runner_cfg, tmp_path):
    from birds.harness.tools.chart import make_chart

    ctx = _ctx(runner_cfg, tmp_path)
    doccode.run(None, {"code": FIXED}, _Run(), ctx, "xlsx")
    ctx2 = _ctx(runner_cfg, tmp_path, "fais-en un graphique")
    with pytest.raises(guard.ToolError) as e:
        make_chart({"title": "CA", "columns": ["Mois", "CA"], "rows": [["Janvier", 3000], ["Février", 3500]]}, ctx2)
    name = Path(ctx.files[0]).name
    assert f'make_excel path="{name}"' in str(e.value) and "Do not call make_chart" in str(e.value)


# ---------------------------------------------------------------- the owner's prompt is an evaluation case


def test_the_owners_prompt_is_an_evaluation_case_of_the_one_spreadsheet():
    cases = json.loads((ROOT / "evals/tableur/cases.json").read_text("utf-8"))["cases"]
    owner = next(c for c in cases if c.get("owner"))
    assert owner["ask"] == OWNER and owner["runs"] >= 3
    assert owner["want"] == ["make_excel"] and {"make_sheet", "canvas:sheet"} <= set(owner["never"])
    assert owner["follow"] == ["ajoute une ligne Total", "fais-en un graphique"]
    assert sum(1 for c in cases if not c.get("owner")) >= 3 and {c["lang"] for c in cases} == {"fr", "en"}


def test_the_grid_shows_each_formulas_value_computed_by_bird_and_the_bar_the_formula(tmp_path):
    """A workbook written in code has no cached values (openpyxl writes none, Excel computes them on opening): the
    Classeur's grid still shows each formula's result, computed by Bird's bounded engine, and its formula bar the
    formula (workbook_api.window: [col, display text, flags, edit text])."""
    from birds.harness.workbook import hooks
    from birds.web import workbook_api

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Ventes"
    ws.append(["Mois", "Quantité", "Prix", "CA"])
    ws.append(["Janvier", 120, 12.5, "=B2*C2"])
    ws.append(["Février", 80, 12.5, "=B3*C3"])
    ws.append(["Total", "=SUM(B2:B3)", None, "=SUM(D2:D3)"])
    p = tmp_path / "ventes.xlsx"
    wb.save(p)
    st, _err = hooks.load(p, p.name, [], "fr")
    win = workbook_api.window(st, "Ventes", 1, 10, "fr")
    cells = {(row["r"], c[0]): c for row in win["rows"] for c in row["cells"]}
    assert cells[(2, 4)][1] == "1500"  # the General format: the number as Excel shows it
    assert cells[(2, 4)][3] == "=B2*C2"
    assert cells[(4, 4)][1] == "2500"
    assert cells[(4, 2)][1] == "200" and cells[(4, 4)][3] == "=SOMME(D2:D3)"  # French names in a French bar
    assert "f" in cells[(4, 4)][2]
