"""Workbooks written by the ordinary console use the real spreadsheet viewer and preserve the original bytes."""

import base64
import io
import zipfile
from types import SimpleNamespace

import openpyxl
from fastapi.testclient import TestClient

from birds.harness.agent import Run
from birds.web import console_workbooks
from birds.web.backends import ChatRequest, inline_file
from tests.test_runner import service  # noqa: F401 - real local runner
from tests.test_runner_web import attached, of, turn
from tests.test_web import _tool_call, harness_app


def _book(value=12):
    wb = openpyxl.Workbook()
    sheet = wb.active
    sheet.title = "Suivi"
    sheet.append(["Lot", "Base", "Total"])
    sheet.append(["A", value, "=B2*2"])
    sheet.append(["B", 0, "=B3*2"])
    wb.create_sheet("Notes")["A1"] = "Données révisées"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _publish(tmp_path, outputs, *, attachments=(), previous=(), failed=(), limit=3_000_000):
    request = ChatRequest(messages=[], attachments=list(attachments), made=list(previous))
    candidates = []
    steps = []
    for name, raw in outputs.items():
        path = tmp_path / name
        path.write_bytes(raw)
        candidates.append((path, inline_file(path, None, limit)))
        steps.append(SimpleNamespace(tool="run_python", error=None,
                                     info={"runner": {"back": [name]}, "widget": {"type": "terminal",
                                           "exit_code": int(name in failed), "downloads": [name]}}))
    run = Run(steps=steps, stop_reason="answer")
    files = [entry for _, entry in candidates]
    console_workbooks.publish(run, files, candidates, request, "fr")
    return files, run


def test_a_console_spreadsheet_opens_with_its_actual_cells_and_formulas(service):  # noqa: F811
    original = _book()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("data.xlsx", original)
        archive.writestr("tmp.xlsx", _book(99))
        archive.writestr("damaged.xlsx", b"unfinished")
    events, _ = turn(service[0], "Dézippe mon archive et retrouve les données.", [
        _tool_call("run_command", command="exec unzip -o releves.zip"), "Le fichier est extrait.",
    ], attachments=[attached("releves.zip", buf.getvalue())])
    answer, = of(events, "answer")
    assert answer["files"], [(w.get("stderr"), w.get("stdout")) for w in answer["widgets"]]
    entry, = answer["files"]
    assert entry["name"] == "data.xlsx" and base64.b64decode(entry["data"]) == original
    assert entry["preview"]["columns"] == ["Lot", "Base", "Total"]
    assert entry["preview"]["rows"] == [["A", "12", "24"], ["B", "0", "0"]]
    card, = [w for w in answer["widgets"] if w["type"] == "workbook"]
    assert card["made"]["file"] == card["name"] == entry["name"]
    assert card["made"]["tool"] == "run_command" and card["stats"]["formulas"] == 2
    assert [s["name"] for s in card["sheets"]] == ["Suivi", "Notes"]
    terminal = next(w for w in answer["widgets"] if w["type"] == "terminal")
    assert terminal["downloads"] == ["data.xlsx"]
    app, _ = harness_app([])
    with TestClient(app) as client:
        response = client.post("/api/workbook/open", json={"name": card["name"], "content": entry["data"],
                                                            "encoding": "base64"})
    assert response.status_code == 200 and response.json()["active"] == "Suivi"
    cells = next(r["cells"] for r in response.json()["window"]["rows"] if r["r"] == 2)
    assert cells[2][1] == "24" and cells[2][3] == "=B2*2"


def test_revised_in_place_gets_a_new_name_and_untouched_copies_never_return(tmp_path):
    original, second, result = _book(), _book(16), _book(23)
    files, run = _publish(tmp_path, {"ventes.xlsx": result, "copie.xlsx": original, "backup.xlsx": second},
                          attachments=[attached("ventes.xlsx", original)],
                          previous=[attached("ventes-v2.xlsx", second)])
    assert [f["name"] for f in files] == ["ventes-v3.xlsx"]
    assert base64.b64decode(files[0]["data"]) == result
    assert run.widgets[0]["made"]["file"] == "ventes-v3.xlsx" and run.widgets[0]["version"] == 3
    assert run.steps[0].info["widget"]["downloads"] == ["ventes-v3.xlsx"]


def test_working_files_failed_writes_and_invalid_archives_never_get_a_card(tmp_path):
    empty = io.BytesIO()
    openpyxl.Workbook().save(empty)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("word/document.xml", b"not a workbook")
    files, run = _publish(tmp_path, {"failed.xlsx": _book(), "source.xlsx": buf.getvalue(),
                                    "blank.xlsx": empty.getvalue(), "test.part.xlsx": _book(19),
                                    "copie.xlsm": b"not an office file"}, failed=["failed.xlsx"])
    assert not files and not run.widgets
    assert all(not s.info["widget"]["downloads"] for s in run.steps)


def test_xlsm_keeps_its_bytes_and_sanitized_name_and_an_oversize_file_has_no_card(tmp_path):
    raw = _book()
    files, run = _publish(tmp_path, {"Étude 2026.XLSM": raw})
    assert files[0]["mime"] == "application/vnd.ms-excel.sheet.macroEnabled.12"
    assert files[0]["name"] == run.widgets[0]["made"]["file"] == "Etude-2026.XLSM"
    assert base64.b64decode(files[0]["data"]) == raw and run.widgets[0]["kind"] == "xlsm"
    files, run = _publish(tmp_path, {"export.xlsx": raw}, limit=150)
    assert not run.widgets and files[0]["error"] == "too_large"

def test_an_online_workbook_over_the_viewer_limit_stays_a_download(tmp_path, monkeypatch):
    from birds.web import workbook_api

    monkeypatch.setattr(workbook_api, "MAX_B64", 256)
    raw = _book()
    files, run = _publish(tmp_path, {"data.xlsx": raw})
    assert not run.widgets and files[0]["workbook_too_large"] and base64.b64decode(files[0]["data"]) == raw


def test_console_warns_model_then_keeps_only_the_final_corrected_workbook(monkeypatch, tmp_path):
    from birds.harness import runner
    from birds.harness.tools import actions
    from tests.test_filejobs import ctx_for

    original = _book()
    (tmp_path / "input.xlsx").write_bytes(original)
    ctx = ctx_for("http://127.0.0.1:18080", tmp_path, "workbook")
    current = {}
    monkeypatch.setattr(runner, "put_file", lambda *args, **kw: None)
    monkeypatch.setattr(runner, "get_file", lambda cfg, session, name, **kw: current[name])

    def execute(cfg, code, **kw):
        return {"exit_code": int(code == "failed"),
                "files": [{"name": n, "bytes": len(b), "changed": True} for n, b in current.items()]}

    monkeypatch.setattr(runner, "execute", execute)
    current.update({"copy.xlsx": original, "data.xlsx": b"partial workbook", "tmp.xlsx": _book(7)})
    _, back, text = actions.runner_run(ctx, "first", kind="shell")
    assert not back and not ctx.files and "Workbooks NOT delivered" in text
    assert "unchanged copy" in text and "invalid Excel workbook" in text and "temporary file" in text
    current.clear()
    current["data.xlsx"] = _book(13)
    _, back, text = actions.runner_run(ctx, "fixed", kind="shell")
    assert back == ["data.xlsx"] and "NOT delivered" not in text and ctx.files == ["bird_out/runner/data.xlsx"]
    current["data.xlsx"] = _book(14)
    _, back, text = actions.runner_run(ctx, "failed", kind="shell")
    assert not back and not ctx.files and "command failed" in text and "data.xlsx" not in ctx._runner_made
    actions.runner_run(ctx, "corrected", kind="shell")
    current["final.xlsx"] = current.pop("data.xlsx")
    _, back, text = actions.runner_run(ctx, "renamed", kind="shell")
    assert back == ["final.xlsx"] and ctx.files == ["bird_out/runner/final.xlsx"] and ctx._runner_made == ["final.xlsx"]
