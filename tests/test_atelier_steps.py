"""Step shapes observed from the headless CLI 0.29.9, with substitute project paths."""

import json

import pytest

from birds.harness.agent import Run, Step
from birds.web import atelier_turn, canvas_work
from birds.workshop.engine import Mapper, classify, failure


def step(name, args, text, failed=False, lang="fr"):
    mapper = Mapper(lang, {})
    use = {"type": "tool_use", "name": name, "input": args, "id": "call_1"}
    result = {"type": "tool_result", "tool_use_id": "call_1", "content": text, "is_error": failed}
    [running] = mapper.feed(json.dumps({"type": "assistant", "message": {"content": [use]}}))
    events = mapper.feed(json.dumps({"type": "user", "message": {"content": [result]}}))
    assert running["status"] == "running" and running["index"] == events[0]["index"]
    return events[0]


@pytest.mark.parametrize(("body", "other", "fixed"), [
    ("ok…", "ok…", True),
    ("a" * 2300, "a" * 2300, True),
    ("a" * 2300, "a" * 2300 + "b", False),
])
def test_retry_compares_full_edits_without_putting_identity_on_wire(body, other, fixed):
    checks = atelier_turn._Checks()
    mapper = Mapper()
    mapper.on_tool_start = checks.record_start
    for i, text in enumerate([body, other]):
        use = {"type": "tool_use", "name": "edit", "id": str(i),
               "input": {"file_path": "note.txt", "old_string": "x", "new_string": text}}
        result = {"type": "tool_result", "tool_use_id": str(i), "content": "result", "is_error": i == 0}
        [start] = mapper.feed(json.dumps({"type": "assistant", "message": {"content": [use]}}))
        [end] = mapper.feed(json.dumps({"type": "user", "message": {"content": [result]}}))
        assert len(start["arguments"]["new_string"]) <= 2001
        assert "fingerprint" not in json.dumps(start) and "retry_key" not in json.dumps(start)
        checks.observe(start)
        checks.observe(end)
    assert checks.recovered is fixed and bool(checks.failures) is not fixed
    assert not checks.pending and not checks._keys


@pytest.mark.parametrize(("retry", "fixed"), [
    ({"timeout": 30000}, True),
    ({"is_background": False}, True),
    ({"description": "Recheck", "timeout": 60000, "is_background": False}, True),
    ({"timeout": 30000, "command": "python3 -B other.py"}, False),
    ({"timeout": 30000, "directory": "other"}, False),
    ({"timeout": 30000, "is_background": True}, False),
    ({"timeout": True}, False),
    ({"timeout": -1}, False),
    ({"timeout": 0}, False),
    ({"timeout": 600001}, False),
])
def test_only_the_same_foreground_check_can_recover_after_a_timeout(retry, fixed):
    checks = atelier_turn._Checks()
    mapper = Mapper()
    mapper.on_tool_start = checks.record_start
    base = {"command": "python3 -B check.py", "directory": "private"}
    for i, args in enumerate([{**base, "timeout": 25}, {**base, **retry}]):
        use = {"type": "tool_use", "name": "run_shell_command", "id": str(i), "input": args}
        result = {"type": "tool_result", "tool_use_id": str(i), "is_error": i == 0,
                  "content": "Command timed out after 25ms before it could complete." if i == 0 else "ok"}
        [start] = mapper.feed(json.dumps({"type": "assistant", "message": {"content": [use]}}))
        end, widget = mapper.feed(json.dumps({"type": "user", "message": {"content": [result]}}))
        assert widget["widgets"][0]["runner_kind"] == "private"
        checks.observe(start)
        checks.observe(end)
        if not i:
            assert checks.incident()["tool_cause"] == "timeout"
    assert checks.recovered is fixed and bool(checks.failures) is not fixed
    assert not checks.pending and not checks._keys
    assert "private" not in repr(checks.__dict__) and "check.py" not in repr(checks.__dict__)


@pytest.mark.parametrize("target", ["private/app.py", "other/app.py"])
def test_shell_recovery_does_not_cancel_an_unresolved_file_write(target):
    checks = atelier_turn._Checks()
    actions = [
        ("write_file", {"file_path": "private/app.py", "content": "old"}, "error"),
        ("run_shell_command", {"command": "pytest"}, "error"),
        ("write_file", {"file_path": target, "content": "new"}, "done"),
        ("run_shell_command", {"command": "pytest", "timeout": 60000}, "done"),
    ]
    for i, (tool, args, result) in enumerate(actions):
        checks.observe(dict(index=i, tool=tool, arguments=args, status="running"))
        checks.observe(dict(index=i, tool=tool, status=result))
    assert checks.recovered and not checks.pending
    if target == "private/app.py":
        assert not checks.incident() and "nouvel essai" in checks.notice("fr")
    else:
        assert checks.incident()["tool_family"] == "file_write" and checks.incident()["tool_failures"] == 1
        assert "file change failed" in checks.notice("en") and "command" not in checks.notice("en")


def test_shell_errors_have_an_error_code_in_the_saved_conversation():
    details = ("Directory: (root)\nOutput (stdout and stderr combined): diagnostic\nExit Code: 0\n"
               "Execution Error: (none)\nExit Code: 7\nSignal: (none)\nProcess Group PGID: (none)")
    failed = step("run_shell_command", {}, details, failed=True)
    assert failed["status"] == "error" and failed["code"] == "engine_tool"
    assert failed["info"]["work"]["exit"] == 7 and "code 7" in failed["summary"]
    # A successful command can print an earlier command's diagnostics.
    assert step("run_shell_command", {}, "Exit Code: 7")["status"] == "done"
    assert step("run_shell_command", {}, "Command timed out")["status"] == "done"
    assert step("run_shell_command", {}, "Command was cancelled")["status"] == "done"
    assert step("run_shell_command", {}, "Command timed out", failed=True)["code"] == "timeout"
    assert step("run_shell_command", {}, "Command was cancelled", failed=True)["code"] == "cancelled"
    no_exit = step("run_shell_command", {}, "permission denied", failed=True)
    assert no_exit["status"] == "error" and "code" not in no_exit["summary"]
    assert no_exit["info"]["work"]["exit"] is None


@pytest.mark.parametrize("reason", ["relay_down", "quota", "busy", "budget", "context", "crash", "stopped", "timeout"])
def test_engine_failures_cannot_attest_to_a_git_save(reason):
    assert "enregistr" not in failure(reason, "fr")
    assert "saved" not in failure(reason, "en")


@pytest.mark.parametrize("lang,one", [("fr", "1 ligne"), ("en", "1 line")])
def test_one_line_write_uses_the_project_path(lang, one):
    args = {"file_path": "/work/session/project/main.py", "content": "print('Hello')\n"}
    result = step("write_file", args, "ok", lang=lang)
    assert result["summary"].startswith("main.py ") and f"({one})" in result["summary"]


def test_a_crashed_process_never_reports_a_success():
    assert classify(0, {"ok": True}) == ""
    assert classify(137, {"ok": True}) == "crash"


@pytest.mark.parametrize("lang,passed,failed", [
    ("fr", "1 commande terminée sans erreur", "1 échec sur 2 commandes"),
    ("en", "1 command completed without errors", "1 of 2 commands failed"),
])
def test_summary_uses_private_shell_statuses_without_claiming_browser_or_test_coverage(lang, passed, failed):
    from types import SimpleNamespace

    repo = SimpleNamespace(ref=lambda: "head")
    run = Run(steps=[Step(0, "run_shell_command", {"command": "private"}, result="secret output")])
    summary = canvas_work.summary(repo, {"base": "head"}, run, lang, page=False, checker=False)
    assert passed in summary and "test" not in summary and "private" not in summary and "secret" not in summary
    run.steps.append(Step(1, "run_shell_command", {}, error="engine_tool"))
    summary = canvas_work.summary(repo, {"base": "head"}, run, lang, page=True, checker=False)
    assert failed in summary and passed not in summary and "Runner" not in summary
    assert ("Non vérifié dans le navigateur." if lang == "fr" else "Not verified in the browser.") in summary
    run.steps.pop(0)
    summary = canvas_work.summary(repo, {"base": "head"}, run, lang, page=False, checker=False)
    assert ("La commande a échoué" if lang == "fr" else "The command failed") in summary


@pytest.mark.parametrize(("cmd", "label"), [
    ("grep 'red|blue' colors.txt", "No matches"), ("git grep stale", "No matches"),
    ("diff -q old new", "Files differ"), ("test -d output", "Condition is false"),
])
def test_native_negative_checks_keep_their_meaning_without_hiding_errors(cmd, label):
    args = {"command": cmd}
    result = step("run_shell_command", args, "Command exited with code: 1", lang="en")
    assert result["status"] == "done" and result["code"] is None
    assert result["summary"] == label + " (exit 1)" and result["info"]["work"]["exit"] == 1
    for status in (1, 2):
        bad = step("run_shell_command", args, f"Command exited with code: {status}", failed=True)
        assert bad["status"] == "error" and bad["info"]["work"]["exit"] == status


@pytest.mark.parametrize("cmd", ["echo 'Command exited with code: 1'", "grep x file | cat", "test -e x && make test"])
def test_console_echoes_never_override_other_commands(cmd):
    event = step("run_shell_command", {"command": cmd}, "Command exited with code: 1")
    assert event["status"] == "done" and event["info"]["work"]["exit"] == 0


def test_comparison_without_a_reported_exit_never_invents_zero():
    event = step("run_shell_command", {"command": "diff x y"}, "1c1\n< old\n---\n> new")
    assert event["status"] == "done" and event["info"]["work"]["exit"] is None
    assert event["summary"] == "Comparaison effectuée"


@pytest.mark.parametrize(("tool", "code", "exit_code", "family", "cause"), [
    ("run_shell_command", "engine_tool", 192, "shell", "nonzero_exit"),
    ("run_shell_command", "timeout", 192, "shell", "timeout"),
    ("run_shell_command", "cancelled", None, "shell", "cancelled"),
    ("edit", "private-reason", None, "file_write", "failed"),
    ("mcp__private-connector", "private-error", 192, "other", "failed"),
])
def test_unresolved_tool_telemetry_only_emits_fixed_categories(capsys, tool, code, exit_code, family, cause):
    checks = atelier_turn._Checks()
    args = {"file_path": "/private/project/secret", "command": "private-command", "content": "private-text"}
    checks.observe(dict(index=0, status="running", tool=tool, arguments=args))
    checks.observe(dict(index=0, status="error", tool=tool, code=code, summary="private-results",
                        info={"work": {"exit": exit_code, "path": "/private/report"}}))
    checks.observe(dict(index=1, status="running", tool="read_file", arguments=args))
    atelier_turn._trace("finished", "partial", "tool_error", checks=checks, denied=10000)
    assert json.loads(capsys.readouterr().out) == {
        "event": "atelier_turn", "stage": "finished", "outcome": "partial", "reason": "tool_error",
        "ms": 0, "steps": 0, "commits": 0, "tool_family": family, "tool_cause": cause,
        "tool_failures": 1, "tool_pending": 1, "tool_denied": 999,
    }


def test_unresolved_tool_telemetry_excludes_retries_and_counts_only_outstanding_actions():
    checks = atelier_turn._Checks()
    read = dict(tool="read_file", arguments={"file_path": "/private/project/secret"})
    assert checks.incident() == {}
    for i, status in enumerate(("error", "error", "done")):
        checks.observe(dict(read, index=i, status="running"))
        if i == 0:
            assert checks.incident() == {"tool_family": "file_read", "tool_cause": "missing_result",
                                         "tool_failures": 0, "tool_pending": 1, "tool_denied": 0}
        checks.observe(dict(read, index=i, status=status))
        if status == "error":
            assert checks.incident()["tool_failures"] == 1
    assert checks.incident() == {}
    assert checks.incident(2) == {"tool_family": "unknown", "tool_cause": "denied", "tool_failures": 0,
                                  "tool_pending": 0, "tool_denied": 2}
