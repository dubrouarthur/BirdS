"""Classic web loop and Git store with scripted model and Runner responses."""

import pytest

from birds.canvas import work
from birds.web import canvas_work, codegit_web
from tests import test_code_loops as scenarios
from tests.test_code_loops import RUNNER, call, fake_runs, loop_for

project = scenarios.project
_no_background = scenarios._no_background


@pytest.mark.parametrize(("lang", "claim", "failed", "skipped", "stale"), [
    ("fr", "Tous les tests passent.", "échec", "tous les tests ont été ignorés", "version antérieure"),
    ("en", "All tests passed.", "failed", "all tests were skipped", "earlier revision"),
], ids=["fr", "en"])
@pytest.mark.parametrize(("suite", "green", "ignored"), [
    ("node --test", "# tests 1\n# pass 1\n# fail 0", "# tests 1\n# pass 0\n# fail 0\n# skipped 1"),
    ("pytest -q", "1 passed in 0.02s", "1 skipped in 0.02s"),
], ids=["node", "pytest"])
@pytest.mark.parametrize("case", ["probe", "other_folder", "root", "skipped", "edited", "repaired"])
def test_web_scoped_suite_verdict(project, tmp_path, monkeypatch, lang, claim, failed, skipped, stale,
                                  suite, green, ignored, case):
    store, token, repo = project
    repo.commit({"app/rate.py": b"rate = 3\n", "other/rate.py": b"rate = 4\n"}, "Seed packages")
    initial = repo.ref()
    scoped = f"cd app && {suite}"
    first = {"exit_code": 1, "stdout": "suite failed"}
    expected = failed
    if case == "skipped":
        first = {"exit_code": 0, "stdout": ignored}
        expected = skipped
    elif case == "edited":
        first = {"exit_code": 0, "stdout": green}
        expected = stale

    commands = [scoped]
    actions = [call("project_run", command=scoped)]
    if case in {"edited", "repaired"}:
        actions.append(call("project_edit", path="app/rate.py", edits=[{"old": "3", "new": "5"}], message="Fix"))
    second = {"other_folder": f"cd other && {suite}", "root": suite, "repaired": scoped}.get(case, "pwd")
    commands.append(second)
    actions.append(call("project_run", command=second))
    replies = iter([first, {"exit_code": 0, "stdout": "/project" if second == "pwd" else green}])
    ran = fake_runs(monkeypatch, lambda _: next(replies))
    monkeypatch.setattr(codegit_web, "STORE", store)
    loop, msgs, _ = loop_for(store, token, [*actions, claim, claim], tmp_path, cfg_kw=RUNNER,
                             policy=work.WorkPolicy(end_gates=2), extra={"reasked": True})
    loop.lang = lang
    loop.project["base"] = initial
    run = loop.run(msgs)
    assert (loop.head() != initial) is (case in {"edited", "repaired"})
    assert run.stop_reason == "answer"
    assert len(ran) == len(commands)
    assert all(code.endswith(cmd) for code, cmd in zip(ran, commands, strict=True))
    assert not any(step.info.get("gate") for step in run.steps)
    answer = canvas_work.finish(run, loop, None, lang).answer
    if case == "repaired":
        assert claim in answer
        assert not any(label in answer for label in (failed, skipped, stale))
    else:
        assert expected in answer and claim not in answer
        assert any(expected in msg["content"] for msg in run.messages if msg["role"] == "user")
    assert run.report["work"].get("open_checks", 0) == int(case != "repaired")
