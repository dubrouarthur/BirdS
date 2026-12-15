"""Atelier command checks use the real project store and loop gate, with a simulated machine."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from birds.canvas import work
from birds.envs.sync import Accepted
from birds.harness import guard
from birds.harness.agent import Agent
from birds.harness.config import Config
from birds.workshop.agent_tools import atelier_tools
from birds.workshop.workspace import WorkspaceError
from tests import test_work_loop

project = test_work_loop.project


@pytest.fixture(params=["project", "qwen"])
def workshop(request, project):
    store, token, repo = project
    state = {}
    ws = SimpleNamespace(st={}, run=Mock(return_value={"got": {"exit_code": 0}, "saved": None, "head": repo.ref()}))
    tools = {t.name: t for t in atelier_tools(store, token, ws, state=state, arm=request.param)}
    tool = tools["project_run" if request.param == "project" else "run_shell_command"]
    loop = work.Loop(None, tools, work.WorkPolicy(), project=state, head=repo.ref)
    return tool, ws, repo, loop


@pytest.mark.parametrize("reply", [{}, {"exit_code": None}, {"exit_code": False}, {"exit_code": True},
                                   {"exit_code": "0"}, {"exit_code": 0.0}, WorkspaceError("down")])
def test_an_interruption_cannot_reuse_a_success_or_replay_a_write(workshop, reply):
    tool, ws, repo, loop = workshop
    tool.run({"command": "echo OK"})
    assert loop.project["last_run"]["ok"]
    if isinstance(reply, Exception):
        ws.run.side_effect = reply
    else:
        ws.run.return_value["got"] = reply
    command = "echo text >> report.txt"
    with pytest.raises(guard.ToolError, match="down|No exit status"):
        tool.run({"command": command})
    assert not tool.after()
    receipt = loop.project["last_run"]
    assert receipt["command"] == command and receipt["head"] == repo.ref()
    assert not receipt["ok"] and receipt["unverified"]
    assert "indisponible" in work.check_line(loop.project, "fr")
    repo.commit({"report.txt": b"text\n"}, "Save")
    mem = {"gates": 0}
    assert loop._gate(mem, "") == ("note", work.GATE_UNVERIFIED["fr"])
    assert loop._gate(mem, "") is None
    assert ws.run.call_count == 2
    ws.run.side_effect = None
    ws.run.return_value.update(got={"exit_code": 0}, head=repo.ref())
    tool.run({"command": "cat report.txt"})
    assert loop.project["last_run"]["ok"] and not loop.project["last_run"].get("unverified")


def test_a_long_command_keeps_its_suffix_and_directory(workshop):
    tool, ws, _, loop = workshop
    command = "echo " + "x" * 300 + " && python3 check.py"
    tool.run({"command": command, "directory": "src"})
    receipt = loop.project["last_run"]
    assert receipt["command"] == command and receipt["complete"] and receipt["directory"] == "src"
    assert ws.run.call_args.kwargs["directory"] == "src"


def test_the_gate_repeats_the_entire_check_in_the_same_directory_after_an_edit(project, tmp_path):
    store, token, repo = project
    state = {}
    ws = SimpleNamespace(st={}, run=Mock(side_effect=lambda *a, **kw: {
        "got": {"exit_code": 0}, "saved": None, "head": repo.ref(),
    }))
    tools = atelier_tools(store, token, ws, state=state, arm="project")
    command = "echo " + "x" * 300 + " && python3 check.py"
    llm = test_work_loop.Scripted([
        test_work_loop.call("project_run", command=command, directory="src"),
        test_work_loop.call("project_write", path="src/check.py", content="pass", message="Edit"),
        "Terminé.",
    ])
    agent = Agent(llm, test_work_loop.Tok(), Config(workspace=tmp_path, audit_file=None), extras=tools)
    loop = work.Loop(agent, {t.name: t for t in tools}, work.WorkPolicy(), thinking=False, project=state, head=repo.ref)
    loop.run([{"role": "system", "content": "sys"}, {"role": "user", "content": "Vérifie le projet."}])
    assert [(c.args[0], c.kwargs["directory"]) for c in ws.run.call_args_list] == [(command, "src")] * 2
    assert state["last_run"]["head"] == repo.ref()


@pytest.mark.parametrize("outcome", ["saved", "lost", "skipped", "conflict"])
def test_writing_a_file_does_not_verify_the_resulting_revision_or_repeat_the_write(workshop, outcome):
    tool, ws, repo, loop = workshop
    before = repo.ref()
    if outcome == "saved":
        head, _ = repo.commit({"report.txt": b"text\n"}, "Save")
        ws.on_commit(head)
        ws.run.return_value["saved"] = Accepted(head, changed=["report.txt"])
    elif outcome == "lost":
        ws.run.return_value["harvest_error"] = "machine unavailable"
    elif outcome == "skipped":
        ws.run.return_value["saved"] = Accepted(None, skipped=[{"path": "report.txt", "why": "large"}])
    else:
        ws.run.return_value["saved"] = Accepted(None, conflicts=["report.txt"], branch="other")
    out = tool.run({"command": "echo text >> report.txt"})
    assert "Exit code: 0" in out
    assert loop.project["last_run"]["head"] == before
    assert "passes" not in work.check_line(loop.project, "en")
    assert loop._gate({"gates": 0}, "")[0] == "note"
    assert ws.run.call_count == 1


@pytest.mark.parametrize(("command", "result", "ok"), [
    ("python3 check.py", {"timed_out": True}, False),
    ("python3 check.py", {"exit_code": 1}, False),
    ("grep needle report.txt", {"exit_code": 1}, True),
])
def test_timeout_failure_and_search_answer_remain_distinct(workshop, command, result, ok):
    tool, ws, _, loop = workshop
    ws.run.return_value["got"] = result
    tool.run({"command": command})
    receipt = loop.project["last_run"]
    assert receipt["complete"] and receipt["ok"] is ok and not receipt.get("unverified")
    assert receipt["timed_out"] is bool(result.get("timed_out"))
    result_info = tool.after()
    assert result_info["work"]["ok"] is ok
    assert result_info["widget"]["runner_kind"] == "private"
