"""Web adapter with a real Git store and scripted runner and model responses."""
import pytest

from birds.canvas import work
from tests import test_code_loops as scenarios
from tests.test_code_loops import RUNNER, call, fake_runs, loop_for

project = scenarios.project
_no_background = scenarios._no_background


@pytest.mark.parametrize(("mode", "expected"), [
    ("ordinary", 9), ("no_write", 8), ("ask", 8), ("exec_limit", 8), ("custom", 8),
    ("disabled", 8), ("already_tested", 8),
])
def test_web_reserve_is_for_an_unchecked_saved_revision_only(mode, expected, project, tmp_path, monkeypatch):
    store, token, _ = project
    ran = fake_runs(monkeypatch, lambda _: {"exit_code": 0, "stdout": "1 passed in 0.01s"})
    policy = work.WorkPolicy(no_progress=99)
    if mode == "ask":
        policy.ask_runs = True
    if mode == "custom":
        policy.runs_idle = (3, 8)
    if mode == "exec_limit":
        policy.execs = 8
    if mode == "disabled":
        policy.end_gates = 0
    actions = [call("project_run", command=f"echo look-{i}") for i in range(8)]
    if mode == "already_tested":
        actions[0] = call("project_run", command="pytest -q")
    if mode != "no_write":
        actions.insert(0, call("project_edit", path="js/app.js", edits=[{"old": "200", "new": "250"}],
                               message="Ralentit"))
    for cmd in ("node --test", "pytest tests/test_sample.py", "echo other"):
        actions.append(call("project_run", command=cmd))
    loop, msgs, _ = loop_for(store, token, [*actions, "Fini."], tmp_path, cfg_kw=RUNNER, policy=policy)
    loop.run(msgs)
    assert len(ran) == expected
    assert loop.policy.ran == expected
