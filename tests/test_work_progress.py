"""What counts as progress, with the PRODUCTION policy (no ``no_progress=99``): reading the next page of a long file
and ticking the plan are steps forward; the same call sent again is not.

Production, 17/12/2026 (« mini jeu 3D »): the turn stopped twice on « Arrêté : le travail n'avançait plus » while
the model paged through a 1062-line file and kept its to-do list. Scripted model, local project: no browser.
"""
import pytest

from birds.canvas import work as workmod
from birds.canvas.work import _target
from birds.web import codegit_web
from tests.test_work_qwen import SECRET, call, loop_for

LONG = "".join(f"const v{i} = {i};\n" for i in range(1062))


@pytest.fixture
def project(tmp_path):
    store = codegit_web.Store(tmp_path / "p", SECRET)
    token, repo = store.new("Jeu", {"kind": "zip"})
    repo.commit({"script.js": LONG.encode(), "README.md": b"# Jeu\n"}, "Importe")
    return store, token


def go(project, tmp_path, texts):
    store, token = project
    loop, msgs, llm = loop_for(store, token, [*texts, "Fini."], tmp_path, policy=workmod.WorkPolicy(end_gates=0),
                               max_tokens=20000)  # fmt: skip
    run = loop.run(msgs)
    nudged = any(workmod.NUDGE["fr"] in str(m.get("content")) for m in run.messages)
    return run, nudged, llm


def test_the_default_policy_is_the_one_measured():
    assert workmod.WorkPolicy().no_progress == 4


def test_nine_pages_of_one_long_file_are_nine_steps_forward(project, tmp_path):
    reads = [call("project_read", path="script.js", from_line=1 + i * 120, to_line=120 + i * 120) for i in range(9)]
    run, nudged, llm = go(project, tmp_path, reads)
    assert run.stop_reason == "answer" and not nudged
    assert [s.tool for s in run.steps] == ["project_read"] * 9 and len(llm.seen) == 10


def test_nine_updates_of_the_plan_that_change_a_status_are_nine_steps_forward(project, tmp_path):
    def todos(done):
        return [{"text": f"Étape {k}", "status": "completed" if k < done else "pending"} for k in range(9)]

    run, nudged, _ = go(project, tmp_path, [call("todo_write", todos=todos(i + 1)) for i in range(9)])
    assert run.stop_reason == "answer" and not nudged
    assert sum(s.tool == "todo_write" and not s.error for s in run.steps) == 9


def test_the_same_page_read_again_and_again_still_stops_the_turn(project, tmp_path):
    same = [call("project_read", path="script.js", from_line=1, to_line=120) for _ in range(12)]
    run, _, llm = go(project, tmp_path, same)
    assert run.stop_reason in ("no_progress", "stuck")
    assert len(llm.seen) < 12


def test_the_same_plan_sent_again_and_again_is_not_progress(project, tmp_path):
    plan = [{"text": "Écrire la page", "status": "pending"}, {"text": "Vérifier", "status": "pending"}]
    run, nudged, llm = go(project, tmp_path, [call("todo_write", todos=plan) for _ in range(12)])
    assert run.stop_reason == "no_progress" and nudged
    assert len(llm.seen) == 10  # one new target, four idle generations, the nudge, four more, the wrap-up


def test_targets():
    assert _target("project_read", {"path": "a.js"}) == "project_read:a.js"
    assert _target("project_read", {"path": "a.js", "from_line": 121, "to_line": 240}) == "project_read:a.js:121-240"
    assert _target("project_read", {"path": "a.js", "from_line": 121}) == "project_read:a.js:121-"
    assert _target("project_edit", {"path": "a.js", "edits": []}) == "project_edit:a.js"
    a = _target("todo_write", {"todos": [{"text": "x", "status": "pending"}]})
    b = _target("todo_write", {"todos": [{"text": "x", "status": "completed"}]})
    assert a != b and a == _target("todo_write", {"todos": [{"status": "pending", "text": "x"}]})
    assert _target("check_page", {}) == "check_page"
    assert _target("check_page", {"checks": [{"name": "a"}]}) != _target("check_page", {"checks": [{"name": "b"}]})
    assert _target("project_run", {"command": "node --test"}) == "project_run:node --test"
