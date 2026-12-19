"""Git and text inspection must not stand in for testing the saved code."""

import pytest

from birds.canvas import work, work_evidence


@pytest.mark.parametrize("cmd", [
    "git status -sb", "git log --oneline -1", "git --no-pager diff --stat", "git show HEAD",
    "git branch --show-current", "git ls-files", "git add -- report.py", 'git commit -m "Save edits"',
    "head -20 result.py", "tail -n 10 result.py", "cat 'a b.py'", "nl -ba a.py", "sed -n '35,72p' source.py",
])
def test_inspection_after_writing_prompts_once_without_replay(cmd):
    receipt = {"head": "r3", "command": cmd, "complete": True, "ok": True, "exit": 0}
    assert not work_evidence.replayable(receipt)
    project = {"made": ["r3"], "head": "r3", "last_run": receipt}
    loop = work.Loop(None, {"project_run": object()}, work.WorkPolicy(), project=project, head=lambda: "r3")
    mem = {"gates": 0}
    assert loop._gate(mem, "")[0] == "note"
    assert loop._gate(mem, "") is None
    assert loop._gate({"gates": 0}, "budget") is None


@pytest.mark.parametrize("cmd", [
    "git diff --check", "git diff --cached --exit-code", "git diff --quiet", "git diff --ext-diff",
    "git status && pytest", "python3 -m pytest -q", "grep -q expected output", "node check.js",
    "git show HEAD | python check.py", "cat $(python check.py)", "git log; make test", "cat x > y",
    "sed -n '1q2' path", "sed -n '1p' -e 'q1' file", "git diff\npytest", "git add 'unfinished", "",
])
def test_inspection_advisory_leaves_checks_and_unknown_commands_alone(cmd):
    assert not work_evidence.probe({"command": cmd})
