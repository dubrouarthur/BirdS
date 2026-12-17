"""A browser outage on retry must not silently retire a diagnosed JavaScript error."""

from __future__ import annotations

import json

import pytest

from birds.canvas import pagecheck, work
from birds.web import canvas_work
from tests.test_code_path import CHECKS, PAGE, new, result, say, script_accept, store  # noqa: F401
from tests.test_work_loop import call, fake_runner  # noqa: F401
from tests.test_work_new_project import agent_for, checked, script_checks

ERROR = "Uncaught SyntaxError: Failed to execute 'write' on 'Document': Unexpected end of input"
BROKEN = checked([pagecheck.PageError(ERROR, "index.html", 1)])
TIMEOUT = pagecheck.parse({"ok": True, "timed_out": True, "widths": {}})
DOWN = pagecheck.unavailable("runner_down")


@pytest.mark.usefixtures("fake_runner", "store")
@pytest.mark.parametrize("gap", [TIMEOUT, DOWN], ids=["timeout", "unavailable"])
def test_failed_retry_keeps_a_repair_turn_then_checks_the_new_file(tmp_path, monkeypatch, gap):
    seen = script_checks(monkeypatch, [BROKEN, gap, checked()])
    script_accept(monkeypatch, [result(True, True)])
    page = PAGE.replace("<script>", "<script>t.onkeydown = e => e.key === 'Enter' && add.click();")
    texts = [
        call("project_write", path="index.html", message="Ajoute la page",
             content=page.replace("<script>", "<script>if (true) {")),
        call("check_page", checks=CHECKS),
        call("check_page"),
        say("Je m'arrête ici."),
        call("project_edit", path="index.html", message="Corrige le script",
             edits=[{"old": "<script>if (true) {", "new": "<script>"}]),
        say("Correction appliquée."),
        say("Correction vérifiée."),
    ]
    run = new(agent_for(tmp_path, texts))
    assert len(seen) == 3
    assert "if (true) {" in json.dumps(seen[0]) and "if (true) {" not in json.dumps(seen[-1])
    assert "sans erreur JavaScript" in run.answer
    assert "2/2 passent" in run.answer


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_repeated_gaps_survive_handoff_but_not_an_edit_or_a_complete_render(store, tmp_path, monkeypatch, lang):  # noqa: F811
    token, repo = store.new("Liste", {"kind": "bird"})
    repo.commit({"index.html": PAGE.encode()}, "Page")
    script_checks(monkeypatch, [BROKEN, TIMEOUT, DOWN, checked(), BROKEN, DOWN])
    script_accept(monkeypatch, [result(True, True)])
    project = {}
    tool = canvas_work.check_tool(agent_for(tmp_path, []), token, lang, None, project, "Check")
    policy = work.WorkPolicy()
    loop = work.Loop(None, {"check_page": tool}, policy, lang=lang, extra={"page": True}, project=project, head=repo.ref)
    tool.run({"checks": CHECKS})
    tool.run({})
    tool.run({})
    loop.project = json.loads(json.dumps(project))
    gate = loop._gate({"gates": 0}, "")
    assert gate and gate[0] == "note" and ERROR in gate[1]
    assert ERROR in loop._state_lines({}, lang)
    summary = " ".join(canvas_work.verified_lines(loop.project, repo.ref(), lang))
    assert "JavaScript" in summary and ERROR not in summary
    assert "Non vérifié dans le navigateur" not in summary and "Not verified in the browser" not in summary
    assert "JavaScript" in canvas_work.chips(loop.project, lang)[0]["label"]
    assert not loop.project["last_page"]["checked"]
    assert loop._gate({"gates": 0}, "budget") is None
    assert loop._gate({"gates": policy.end_gates}, "") is None
    loop.project = project
    tool.run({})
    assert loop._gate({"gates": 0}, "") is None
    assert ERROR not in loop._state_lines({}, lang)
    tool.run({})
    repo.commit({"index.html": (PAGE + " ").encode()}, "Correction")
    tool.run({})
    assert loop._gate({"gates": 0}, "") is None
    assert ERROR not in loop._state_lines({}, lang)


def test_prior_error_requires_a_known_revision_and_the_same_entry():
    scope = {"head": "version-1", "entry": "index.html"}
    page = {**scope, "card": BROKEN.card()}
    assert ERROR in canvas_work._prior_js(page, scope)
    assert not canvas_work._prior_js(page, {**scope, "entry": "details.html"})
    assert not canvas_work._prior_js({**page, "head": None}, {**scope, "head": None})
    assert not canvas_work._prior_js({**scope, "card": TIMEOUT.card()}, scope)


def test_compaction_without_a_model_summary_recovers_the_live_diagnosis(store, tmp_path, monkeypatch):  # noqa: F811
    from tests.test_code_loops import loop_for

    token, repo = store.new("Liste", {"kind": "bird"})
    data = "".join(f"const value_{i} = compute({i}, 'padding padding padding padding');\n" for i in range(230))
    repo.commit({"index.html": PAGE.encode(), "data.js": data.encode()}, "Import")
    reads = iter([call("project_read", path="data.js", from_line=i, to_line=i + 115) for i in range(1, 101, 5)])

    def reply(prompt):
        if "résumé de passation" in prompt[-3000:]:
            return ""  # summarizer failed
        return "Diagnostic retrouvé." if ERROR in prompt else next(reads, "Fin.")

    loop, messages, _ = loop_for(store, token, [reply] * 40, tmp_path, window=8000)
    loop.agent.cfg.max_tokens = 2000
    script_checks(monkeypatch, [BROKEN, TIMEOUT])
    script_accept(monkeypatch, [result(True, True)])
    tool = canvas_work.check_tool(loop.agent, token, "fr", None, loop.project, "Teste")
    tool.run({"checks": CHECKS})
    tool.run({})
    run = loop.run(messages)
    assert run.report["work"]["compactions"] >= 1
    assert "Diagnostic retrouvé." in run.answer
    assert any(ERROR in m["content"] for m in run.messages if m["role"] == "user")


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_check_names_an_entry_page_that_is_a_script_and_the_script_that_needs_a_module(store, tmp_path, monkeypatch, lang):  # noqa: F811
    # the browser shows a script saved as index.html as text and reports no error: the harness reads the file itself
    js = "#!/usr/bin/env node\nimport * as THREE from 'three';\nconst scene = new THREE.Scene();\n"
    token, repo = store.new("Jeu", {"kind": "bird"})
    repo.commit({"index.html": js.encode()}, "Jeu")
    module = pagecheck.PageError("Uncaught SyntaxError: Cannot use import statement outside a module", "", 1)
    script_checks(monkeypatch, [checked(), checked([module])])
    project = {}
    tool = canvas_work.check_tool(agent_for(tmp_path, []), token, lang, None, project, "Check")
    text = tool.run({})
    assert "Problems to fix:" in text and "no JavaScript error" not in text
    assert "index.html does not contain HTML: it holds JavaScript" in text and "script.js" in text
    assert project["last_page"]["ok"] is False
    assert project["last_page"]["problems"][0].startswith("index.html does not contain HTML")
    repo.commit({"index.html": PAGE.encode(), "script.js": js.encode()}, "Page")
    text = tool.run({})
    assert 'script.js uses import / export: load it with <script type="module" src="script.js"></script>' in text
    assert "does not contain HTML" not in text
