"""A read after verification must neither invalidate it nor create a new pass."""
import copy

import pytest

from birds.canvas import work_evidence as ev


def step(project, prior="", cmd="pytest -q", text="1 passed in 0.02s", *, folder="", rev="abc", **extra):
    args = {"directory": folder, "command": cmd}
    last = {**args, "ok": True, "exit": 0, "complete": True, "head": rev, **extra}
    project.update(head=rev, last_run=last)
    ev.observe(project, args, last, text)
    before = copy.deepcopy(project)
    result = ev.reviewed_head(project, args, text, prior)
    assert project == before
    return result


@pytest.mark.parametrize("check", ["pytest -q", "python3 -m pytest", "python -m pytest -v"])
@pytest.mark.parametrize("footer", ["", "\n[exit code 0]"])
def test_adjacent_reviews_only(check, footer):
    project = {"made": ["abc"]}
    seen = step(project, cmd=check, text="1 passed in 0.02s" + footer)
    assert seen == "abc"
    for cmd in ("git status", "git diff --stat", "cat counter.py"):
        seen = step(project, seen, cmd, "inspection")
        assert seen == "abc"
    assert not step(project, seen, "git status", "clean", rev="xyz")


@pytest.mark.parametrize("cmd", [
    "git commit -m save", "git add .", "git status && true", "git diff --exit-code", "git diff --no-index",
    "echo '1 passed in 0.02s'", "cat f; git status", "git status > file", "git status | head", "git push",
])
def test_other_commands_drop_the_observation(cmd):
    project = {"made": ["abc"]}
    assert not step(project, step(project), cmd, "not a check")


@pytest.mark.parametrize("options", [
    {"unverified": True}, {"timed_out": True}, {"changed_during_run": True}, {"complete": False},
    {"background": True}, {"exit": True}, {"exit": 1}, {"ok": False}, {"folder": "sub"},
    {"cmd": "pytest -q -k start"}, {"cmd": "pytest --lf"}, {"cmd": "pytest -q tests/test_a.py"},
    {"text": "1 passed, 1 skipped in 0.1s"}, {"text": "all tests passed"},
    {"text": "run-last-failure: known failures not in selected tests\n1 passed in 0.02s"},
    {"text": "1 passed in 0.02s\nother output\n[exit code 0]"}, {"text": "1 passed\n[exit code 1]"},
    {"text": "a" * 17000 + "\n1 passed"}, {"text": "2 deselected\n1 passed"},
])
def test_incomplete_or_filtered_runs_get_no_exemption(options):
    assert not step({"made": ["abc"]}, **options)


@pytest.mark.parametrize("project", [{}, {"made": ["old"]}, {"made": ["abc"], "check_overflow": True},
                                    {"made": ["abc"], "script_diagnostic": "unresolved"}])
def test_old_or_unresolved_project(project):
    assert not step(project)
