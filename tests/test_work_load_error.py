"""A broken startup can defer a suite, never certify it or lose it after repair."""

import json

import pytest

from birds.canvas import acceptance, pagecheck
from birds.web import canvas_work
from tests.test_code_path import CHECKS, PAGE, result, script_accept, store  # noqa: F401
from tests.test_work_new_project import agent_for, checked, script_checks

TYPE = "Uncaught TypeError: toast is not a function"
SYNTAX = "Uncaught SyntaxError: Unexpected end of input"
BROKEN = pagecheck.PageError(TYPE, "app.js", 1, 360)
HTML = PAGE.replace("<script>", '<div id="toast"></div><script src="app.js"></script><script>').encode()


@pytest.mark.parametrize("error", [BROKEN, pagecheck.PageError(SYNTAX, "index.html", 1)])
def test_scenarios_wait_for_repair_and_survive_handoff(store, tmp_path, monkeypatch, error):  # noqa: F811
    token, repo = store.new("Liste", {"kind": "bird"})
    repo.commit({"index.html": HTML, "app.js": b"toast('Ready')"}, "Page")
    seen = script_checks(monkeypatch, [checked([error]), checked()])
    played = script_accept(monkeypatch, [result(True, True)])
    project = {}
    agent = agent_for(tmp_path, [])
    tool = canvas_work.check_tool(agent, token, "fr", None, project, "Crée la page")
    text = tool.run({"checks": CHECKS})
    assert error.text in text and "check_page without arguments" in text
    assert len(seen) == 1 and not played and not project.get("uncertain_actions")
    page = project["last_page"]
    assert not page["ok"] and not page["browser_ok"] and page["card"]["status"] == "issues"
    assert page["accept"]["reason"] == "script_load_error"
    assert page["card"]["scenarios"] == {"passed": 0, "total": 2, "pending": 2}
    assert error.text in page["problems"][0]

    project = json.loads(json.dumps(project))
    repo.commit({"index.html": HTML, "app.js": b"document.getElementById('toast').textContent = 'Ready'"}, "Fix")
    canvas_work.check_tool(agent, token, "fr", None, project, "Continue").run({})
    assert len(seen) == 2 and played == [acceptance.clean(CHECKS)]
    assert project["last_page"]["ok"]
    assert project["last_page"]["card"]["scenarios"] == {"passed": 2, "total": 2, "pending": 0}


@pytest.mark.parametrize(("error", "checks", "inspect"), [
    (pagecheck.PageError(TYPE, "app.js", 1, 1280, "click"), CHECKS, False),
    (pagecheck.PageError("The AudioContext was not allowed to start.", "app.js", 1), CHECKS, False),
    (pagecheck.PageError(TYPE), CHECKS, False),
    (pagecheck.PageError(TYPE, "other.js", 1), CHECKS, False),
    (pagecheck.PageError(TYPE, "app.js", 999), CHECKS, False),
    (BROKEN, CHECKS[:1], False),
    (BROKEN, [CHECKS[0], {**CHECKS[1], "page": "other.html"}], False),
    (BROKEN, CHECKS, True),
])
def test_keep_other_diagnostics(store, tmp_path, monkeypatch, error, checks, inspect):  # noqa: F811
    token, repo = store.new("Liste", {"kind": "bird"})
    repo.commit({"index.html": HTML, "app.js": b"toast('Ready')", "other.html": PAGE.encode()}, "Page")
    script_checks(monkeypatch, [checked([error])])
    played = script_accept(monkeypatch, [result(*([True] * len(checks)))])
    project = {}
    tool = canvas_work.check_tool(agent_for(tmp_path, []), token, "fr", None, project, "Page",
                                  base=repo.ref if inspect else None)
    tool.run({"checks": checks})
    assert played == [acceptance.clean(checks)]
    assert not project["last_page"]["ok"]
