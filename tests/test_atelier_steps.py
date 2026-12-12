"""Step shapes observed from the headless CLI 0.29.9, with substitute project paths."""

import json

import pytest

from birds.workshop.engine import Mapper, classify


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
    assert step("run_shell_command", {}, "Command timed out", failed=True)["code"] == "timeout"


@pytest.mark.parametrize("lang,one", [("fr", "1 ligne"), ("en", "1 line")])
def test_one_line_write_uses_the_project_path(lang, one):
    args = {"file_path": "/work/session/project/main.py", "content": "print('Hello')\n"}
    result = step("write_file", args, "ok", lang=lang)
    assert result["summary"].startswith("main.py ") and f"({one})" in result["summary"]


def test_a_crashed_process_never_reports_a_success():
    assert classify(0, {"ok": True}) == ""
    assert classify(137, {"ok": True}) == "crash"
