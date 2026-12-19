"""Public-facing claims follow the same evidence as the terminal agent."""
import pytest

from birds.canvas import work
from birds.web import canvas_work, codegit_web
from tests import test_code_loops as scenarios
from tests import test_edit_failures as editor
from tests.test_code_loops import RUNNER, call, fake_runs, loop_for

project = scenarios.project
_no_background = scenarios._no_background


@pytest.mark.parametrize(("cmd", "output", "status"), [
    ("node --test", "# tests 3\n# pass 0\n# fail 0\n# skipped 3", "skipped"),
    ("python -m unittest", "Ran 1 test in 0.02s\n\nOK (skipped=1)", "skipped"),
    ("pytest -q", "1 passed, 1 failed in 0.03s", "conflict"),
])
def test_zero_exit_with_open_checks_is_not_a_pass(cmd, output, status, project, tmp_path, monkeypatch):
    ran = fake_runs(monkeypatch, lambda _: {"exit_code": 0, "stdout": output})
    store, token, _ = project
    texts = [call("project_run", command=cmd), "Tous les tests passent.", "Le contrôle reste à faire."]
    loop, msgs, _ = loop_for(store, token, texts, tmp_path, policy=work.WorkPolicy(), cfg_kw=RUNNER)
    run = loop.run(msgs)
    assert len(ran) == 1
    assert run.report["work"]["open_checks"] == 1
    last = loop.project["last_run"]
    assert last["suite_issue"] == status and last["exit"] == 0
    monkeypatch.setattr(codegit_web, "STORE", store)
    for lang in ("fr", "en"):
        summary = " ".join(canvas_work.verified_lines(loop.project, loop.head(), lang, page=False))
        assert "ended without error" not in summary and "sans erreur" not in summary
        assert summary.count(work.work_evidence.suite_notice(last, lang)) == 1
    loop.extra["reasked"] = True
    loop.project["base"] = loop.head()
    run.answer = "Tous les tests passent."
    assert "Tous les tests passent." not in canvas_work.finish(run, loop, None, "fr").answer


def test_stale_line_is_rejected_by_the_web_git_store(tmp_path):
    source = "check();\nif (ready) check();\nend();\n"
    store, token = editor.project(tmp_path, source)
    tools = editor.tools_of(store, token)
    tools["project_read"].run({"path": "index.html"})
    arg = {"old": "check();", "new": "start();", "line": 3}
    edit = {"path": "index.html", "edits": [arg], "message": "Modifier le démarrage"}
    assert "No match covers line 3" in editor.edit(tools, edit)
    assert editor.text_of(store, token) == source
    assert "Saved as version" in editor.edit(tools, {**edit, "edits": [{**arg, "line": 2}]})
    assert editor.text_of(store, token) == "check();\nif (ready) start();\nend();\n"
