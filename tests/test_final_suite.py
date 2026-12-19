"""A single, already-requested suite after inspection. No command execution in these unit tests."""
import json

import pytest

from birds.canvas import work_evidence as evidence


def project(**kw):
    return {"head": "new", "made": ["new"], **kw}


@pytest.mark.parametrize("cmd", [
    "pytest -q", "python3 -m pytest tests/a.py", "node --test check.mjs", "python -m unittest",
])
def test_one_final_literal_suite(cmd):
    args = {"command": cmd, "directory": "src"}
    saved = project()
    assert evidence.final_suite(saved, args, "new")
    assert not evidence.final_suite(saved, args, "old")
    assert not evidence.final_suite(saved, {**args, "directory": "../src"}, "new")
    assert not evidence.final_suite(saved, {**args, "background": True}, "new")
    assert not evidence.final_suite(project(made=[]), args, "new")
    assert not evidence.final_suite(project(check_overflow=True), args, "new")
    receipt = dict(args, head="new", complete=True, ok=False, exit=1)
    evidence.observe(saved, args, receipt, "failure")
    restored = json.loads(json.dumps(saved))
    assert not evidence.final_suite(restored, {"command": "node --test"}, "new")


@pytest.mark.parametrize("cmd", [
    "echo ok && pytest", "python3 check.py", "npm test", "node -e true", "pytest | cat", "pytest; true",
    "pytest --version", "pytest --collect-only", "pytest -p custom", "node --test && true", "true", 1, None,
])
def test_no_shell_script_or_probe_gets_a_reservation(cmd):
    assert not evidence.final_suite(project(), {"command": cmd}, "new")


@pytest.mark.parametrize(("cmd", "summary", "valid"), [
    ("pytest -q", "1 passed in 0.02s", True),
    ("node --test", "# tests 3\n# pass 3\n# fail 0", True),
    ("node --test", "ℹ tests 3\nℹ pass 3\nℹ fail 0", True),
    ("python -m unittest", "Ran 1 test in 0.02s\n\nOK", True),
    ("python -m unittest", "Ran 0 tests in 0.02s\n\nOK", False),
    ("pytest -q", "1 skipped", False),
    ("pytest -q", "1 failed\n1 passed", False),
    ("pytest -q", "", False),
    ("node --test", "# pass 3\n# fail 1", False),
    ("cat test.txt", "1 passed", False),
])
def test_verified_revision_is_not_just_a_zero_exit(cmd, summary, valid):
    saved = project()
    args = {"command": cmd}
    receipt = dict(args, head="new", complete=True, ok=True, exit=0)
    saved["last_run"] = receipt
    evidence.observe(saved, args, receipt, summary)
    restored = json.loads(json.dumps(saved))
    assert evidence.current_test(restored, "new") is valid
    assert not evidence.current_test(restored, "old")
    for changes in ({"exit": False}, {"complete": False}, {"timed_out": True}, {"unverified": True}):
        assert not evidence.current_test({**saved, "last_run": {**receipt, **changes}}, "new")
    assert not evidence.current_test({**saved, "check_overflow": True}, "new")


def test_real_worker_reimports_same_size_repair_without_reusing_old_bytecode(tmp_path, monkeypatch):
    import os

    from birds import standalone

    monkeypatch.chdir(tmp_path)
    project = standalone.Project([], [])
    for value in (1, 2):
        project.execute("project_write", {"path": "sample.py", "content": f"answer = {value}\n"})
        os.utime("sample.py", (1700000000, 1700000000))
        out = project.execute("project_run", {"command": "python3 -c 'from sample import answer; print(answer)'"})
        assert out.strip().splitlines()[-1] == str(value)
    assert not (tmp_path / "__pycache__").exists()
