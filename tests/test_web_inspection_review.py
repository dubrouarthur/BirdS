"""One real project store, fixed Runner receipts and a scripted chat transport."""
import pytest

from birds.canvas import work
from tests import test_code_loops as scenarios
from tests.test_code_loops import RUNNER, call, fake_runs, loop_for

project = scenarios.project
_no_background = scenarios._no_background


@pytest.mark.parametrize("inspect", ["git status", "git diff --stat", "cat js/app.js"])
@pytest.mark.parametrize(("cmd", "summary", "skip"), [
    ("pytest -q", "1 passed in 0.02s", True),
    ("python -m pytest", "==== 2 passed in 1.00s ====", True),
    ("pytest -q", "1 passed, 1 skipped in 0.02s", False),
    ("pytest -q -k start", "1 passed in 0.02s", False),
    ("pytest -q", "run-last-failure: known failures not in selected tests\n1 passed in 0.02s", False),
    ("pytest -q", "", False),
])
def test_review_does_not_repeat_a_current_check(project, tmp_path, monkeypatch, inspect, cmd, summary, skip):
    store, token, _ = project
    replies = iter([summary, "inspection"])
    ran = fake_runs(monkeypatch, lambda _: {"exit_code": 0, "stdout": next(replies)})
    first = call("project_edit", path="js/app.js", edits=[{"old": "200", "new": "201"}], message="Edit")
    texts = [first, call("project_run", command=cmd), call("project_run", command=inspect),
             "Modifié.", "Limites signalées."]
    loop, msgs, llm = loop_for(store, token, texts, tmp_path, policy=work.WorkPolicy(end_gates=2), cfg_kw=RUNNER)
    run = loop.run(msgs)
    assert run.stop_reason == "answer"
    assert len(ran) == 2
    assert len(llm.seen) == 5 - skip
