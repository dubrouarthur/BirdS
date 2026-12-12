"""Step shapes observed from the headless CLI 0.29.9, with substitute project paths."""

import json

import pytest

from birds.harness.agent import Run, Step
from birds.web import canvas_work
from birds.workshop.engine import Mapper, classify, failure


def step(name, args, text, failed=False, lang="fr"):
    mapper = Mapper(lang, {})
    use = {"type": "tool_use", "name": name, "input": args, "id": "call_1"}
    result = {"type": "tool_result", "tool_use_id": "call_1", "content": text, "is_error": failed}
    [running] = mapper.feed(json.dumps({"type": "assistant", "message": {"content": [use]}}))
    events = mapper.feed(json.dumps({"type": "user", "message": {"content": [result]}}))
    assert running["status"] == "running" and running["index"] == events[0]["index"]
    return events[0]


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
