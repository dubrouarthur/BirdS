"""Contradictory or entirely skipped runs never settle an earlier failed check."""
import json
import shutil
import subprocess
import sys

import pytest

from birds.canvas import work
from birds.canvas import work_evidence as evidence


def record(project, command, report, exit_code=0):
    args = {"command": command}
    last = dict(args, exit=exit_code, ok=not exit_code, head="rev", complete=True)
    project["last_run"] = last
    evidence.observe(project, args, last, report)
    return last


@pytest.mark.parametrize(("cmd", "report", "outcome"), [
    ("pytest -q", "1 skipped in 0.01s", "skipped"),
    ("python3 -m pytest", "=== 19 skipped, 5 warnings in 1.01s ===", "skipped"),
    ("env MODE=x pytest", "1 skipped, 4 deselected in 0.1s", "skipped"),
    ("pytest", "== 12 failed, 1 passed, 1 warning in 4.00s ==", "conflict"),
    ("pytest", "\033[31m3 passed, 1 error in 2.40s\033[0m\r\n", "conflict"),
    ("pytest", "1 failed", "conflict"),
    ("python -m unittest", "Ran 13 tests in 0.1s\n\nOK (skipped=13)", "skipped"),
    ("python3 -m unittest", "Ran 1 test in 0.002s\r\n\r\nOK (skipped=1)", "skipped"),
    ("python3 -m unittest", "FAILED (failures=1, skipped=2)", "conflict"),
    ("python -m unittest", "Ran 1 test in 0.02s\nFAILED (unexpected successes=1)", "conflict"),
    ("node --test", "# tests 10\n# pass 0\n# fail 0\n# skipped 1\n# todo 9", "skipped"),
    ("node --test", "ℹ tests 3\nℹ pass 0\nℹ fail 0\nℹ skipped 3", "skipped"),
    ("node --test", "# tests 2\n# pass 1\n# fail 1", "conflict"),
    ("node --test", "ℹ tests 8\nℹ pass 7\nℹ fail 0\nℹ cancelled 1", "conflict"),
])
def test_unresolved_even_after_zero_exit_or_handoff(cmd, report, outcome):
    project, errors = {"head": "rev"}, {}
    failed = record(project, cmd, "", exit_code=1)
    assert work.command_failure_count(errors, failed, failed) == 1
    last = record(project, cmd, "sensitive_diagnostic\n" + report)
    assert last["exit"] == 0 and last["ok"] and last["suite_issue"] == outcome
    original = errors.copy()
    work.command_failure_count(errors, last, last)
    assert original == errors
    assert not evidence.replayable(last)
    state = json.loads(json.dumps(project))
    assert "sensitive_diagnostic" not in json.dumps(state)
    assert evidence.pending(state, "rev")[0]["status"] == outcome
    assert evidence.retry(state, "next", subdirectories=True) is None
    for lang in ("fr", "en"):
        loop = work.Loop(None, {"project_run": object()}, work.WorkPolicy(), lang=lang,
                         project=state, head=lambda: "rev")
        mem = {"gates": 0}
        assert loop._gate(mem, "")[0] == "note"
        assert loop._gate(mem, "") is None
        assert evidence.suite_notice(last, lang) in work.check_line(state, lang)
        assert "passes" not in loop._state_lines({}, lang)
    record(state, "pwd", "/app")
    assert len(evidence.pending(state, "rev")) == 1
    record(state, cmd, "OK")
    assert not evidence.pending(state, "rev")


@pytest.mark.parametrize(("cmd", "report"), [
    ("pytest", "1 failed\n1 passed, 1 xpassed in 0.02s"),
    ("pytest", "1 failed\n1 passed in 65.01s (0:01:05)"),
    ("python -m unittest", "Ran 1 test in 0.01s\n\nFAILED (failures=1)\nRan 1 test in 0.02s\n\nOK"),
    ("python -m unittest", "Ran 1 test in 0.01s\n\nOK (skipped=1)\nRan 1 test in 0.02s\n\nOK"),
    ("pytest", "2 passed, 1 skipped in 0.01s"),
    ("pytest", "Logged user-supplied label: 1 failed\n2 passed"),
    ("pytest", "1 failed\n2 passed in 1.00s"),
    ("pytest", "Traceback (most recent call last):\n1 passed"),
    ("pytest", "1 xfailed in 0.03s"),
    ("python -m unittest", "Ran 2 tests in 0.2s\n\nOK (skipped=1)"),
    ("node --test", "# tests 3\n# pass 2\n# fail 0\n# skipped 1"),
    ("node --test", "# fail 0\n# skipped 1"),
    ("node --test", "# fail 1\n# tests 3\n# pass 3\n# fail 0"),
])
def test_mixed_and_non_summary_lines(cmd, report):
    project = {}
    assert not record(project, cmd, report).get("suite_issue")
    assert not evidence.pending(project, "rev")


@pytest.mark.parametrize("runner", ["pytest", "unittest", "node"])
def test_real_runner_exit_zero_can_mean_every_test_was_skipped(tmp_path, runner):
    if runner == "node":
        if not shutil.which("node"):
            pytest.skip("Node unavailable")
        argv = ["node", "--test", "sample.cjs"]
        (tmp_path / "sample.cjs").write_text("require('node:test').skip('demo', () => {});")
        cmd = " ".join(argv)
    else:
        argv = [sys.executable, "-B", "-m", runner]
        if runner == "pytest":
            argv += ["-p", "no:cacheprovider", "-q"]
        argv += ["test_sample.py"]
        cmd = " ".join(["python3", *argv[1:]])
        (tmp_path / "test_sample.py").write_text(
            "import unittest\nclass Case(unittest.TestCase):\n"
            "    @unittest.skip('demo')\n    def test_skip(self): pass\n")
    report = subprocess.run(argv, cwd=tmp_path, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, timeout=30, check=True).stdout
    assert record({}, cmd, report).get("suite_issue") == "skipped"


@pytest.mark.parametrize(("cmd", "report", "outcome"), [
    ("npx jest", "Test Suites: 1 failed, 1 passed, 2 total\nTests:       2 passed, 2 total", "conflict"),
    ("npm test", "Test Suites: 1 failed, 1 total\nTests:       0 total", "conflict"),
    ("jest", "Tests:       1 skipped, 1 todo, 2 total", "skipped"),
    ("pnpm exec vitest run", "Test Files  1 failed | 1 passed (2)\nTests  1 passed (1)", "conflict"),
    ("npm run test:unit", "Tests  3 passed (3)\nErrors  1 error", "conflict"),
    ("vitest run", "Tests  2 skipped | 1 todo (3)", "skipped"),
    ("cargo test", "test result: ok. 0 passed; 0 failed; 1 ignored; 0 measured; 0 filtered out;", "skipped"),
    ("cargo test", "test result: FAILED. 1 passed; 1 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.02s",
     "conflict"),
])
def test_additional_runner_summaries(cmd, report, outcome):
    data = {}
    last = record(data, cmd, report)
    assert last["suite_issue"] == outcome
    assert evidence.pending(data, "rev")[0]["status"] == outcome
    assert evidence.retry(data, "revised", subdirectories=True) is None
    assert evidence.command_issue("cd app && " + cmd, report) == outcome
    assert not evidence.command_issue("echo " + cmd, report)
    assert not evidence.command_issue(cmd + " || true", report)


@pytest.mark.parametrize(("cmd", "report"), [
    ("jest", "Tests:       1 skipped, 1 passed, 2 total"),
    ("jest", "Tests:       1 skipped, 2 total"),
    ("jest", "Tests:       1 skipped, 1 skipped, 2 total"),
    ("jest", "Heading Tests: 2 failed, 2 total"),
    ("pnpm exec vitest run", "Tests  2 passed | 1 todo (3)"),
    ("pnpm test", "Errors occur when: 1 error"),
    ("cargo test", "test result: ok. 1 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out;\n"
                   "test result: ok. 0 passed; 0 failed; 2 ignored; 0 measured; 0 filtered out;"),
    ("python -m unittest", "Tests:       1 skipped, 1 total"),
])
def test_additional_runner_summaries_do_not_block_other_output(cmd, report):
    assert not record({}, cmd, report).get("suite_issue")
    assert not evidence.command_issue(cmd, report)
