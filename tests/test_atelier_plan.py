"""Plan state through the private Qwen CLI, reconnect and a fresh workspace for the follow-up."""
import threading
import time
from types import SimpleNamespace as Obj

import httpx
import pytest

from birds.canvas.turn import Plan
from birds.web import atelier_plan, atelier_resume, atelier_turn, canvas_work, codegit_web
from birds.workshop.workspace import Workspace
from tests.test_atelier_qwen_cli import CLI, SECRET, _isolated_project, local_machine, local_request  # noqa: F401
from tests.test_atelier_turn import _stream, scenario  # noqa: F401
from tests.test_codegit_store import ALICE, instance


def _tasks(*statuses):
    return ("todo_write", {"todos": [{"id": str(i), "content": f"private-task-{i}", "status": status}
                                     for i, status in enumerate(statuses)]})


@pytest.mark.parametrize("lang,end,done", [("en", "pending", 80), ("fr", "in_progress", 80), ("en", "completed", 81)])
def test_plan_counts_come_from_acknowledged_tasks_before_display_clipping(scenario, lang, end, done):  # noqa: F811
    args, _, _, ws = scenario
    events = []
    args["ctx"].emit = events.append
    _stream(ws, [(*_tasks(*(["completed"] * 80 + [end])), False)], "Done. Notes.")
    run, _ = atelier_turn.drive(**{**args, "lang": lang})
    assert run.steps[-1].result == f"Plan · {done} / 81"
    assert bool(run.report.get("atelier_plan_open")) is (done != 81)
    assert ("Done." in run.answer) is (done == 81)
    assert "private-task-" not in str([run.steps, run.answer, run.report, events])


def test_atelier_offers_plan_even_without_tool_search_and_rejects_failed_completion(scenario):  # noqa: F811
    args, spec, _, ws = scenario
    actions = [(*_tasks("completed", "pending"), False), (*_tasks("completed", "completed"), True)]
    _stream(ws, actions, "Done. Check the latest edit.")
    run, _ = atelier_turn.drive(**{**args, "lang": "en"})
    tools = spec["settings"]["tools"]
    assert not tools["toolSearch"]["enabled"]
    assert tools["todoWrite"]["enabled"] and "todo_write" in tools["eager"]
    assert run.report["atelier_plan_open"] and run.report["atelier_incomplete"]
    assert "1 of 2" in run.answer and "Check the latest edit." in run.answer
    assert "Done." not in run.answer and "private-task-" not in str([run.steps, run.answer, run.report])


@pytest.mark.parametrize("reason", ["Todo creation blocked:", "Todo completion blocked:", "Failed to modify todos."])
@pytest.mark.parametrize("retry", [False, True])
def test_veto_in_a_normal_cli_tool_reply_is_not_a_saved_plan(scenario, reason, retry):  # noqa: F811
    args, _, _, ws = scenario
    events = []
    args["ctx"].emit = events.append
    _stream(ws, [(*_tasks("completed"), False)] * (1 + retry), "Done. Notes.")
    read = ws.read

    def blocked(*a, **kw):
        response = read(*a, **kw)
        response["text"] = response["text"].replace("private-output", reason + " private-reason", 1)
        return response

    ws.read = blocked
    run, _ = atelier_turn.drive(**{**args, "lang": "en"})
    assert run.steps[0].error and "Plan updated" not in run.steps[0].result
    # The private workspace announces its lifecycle before the first tool call.
    steps = [e for e in events if e["type"] == "step"]
    expected = [(0, "running"), (0, "error")]
    if retry:
        expected.extend([(1, "running"), (1, "done")])
    assert [(e["index"], e["status"]) for e in steps] == expected
    assert all(e["tool"] == "todo_write" for e in steps)
    assert steps[1]["code"] == "engine_tool" and steps[1]["summary"] == "Plan unchanged"
    assert bool(run.report.get("atelier_incomplete")) is not retry
    assert ("Done." in run.answer) is retry
    assert ("Plan · 1 / 1" in str(events)) is retry
    assert "private-reason" not in str([run.steps, run.answer, run.report, events])


@pytest.mark.skipif(not CLI, reason="set BIRD_TEST_QWEN_CLI to the pinned Qwen Code entry")
def test_real_cli_recovers_open_plan_before_finishing_in_new_workspace(tmp_path, local_machine, monkeypatch):  # noqa: F811
    machine = local_machine
    req, agent, _, plan, remote, _ = _isolated_project(machine, monkeypatch)
    history = []
    words = "Crée un script de salutation et vérifie qu’il fonctionne."
    with httpx.Client(transport=httpx.MockTransport(lambda r: local_request(machine, r))) as client:
        monkeypatch.setattr(atelier_turn, "Workspace", lambda *a, **kw: Workspace(*a, client=client, **kw))
        for i in range(2):
            machine.home = tmp_path / f"task{i}"
            machine.home.mkdir()
            path = {"file_path": str(machine.home / "project/main.py")}
            if i == 0:
                machine.actions = [_tasks("in_progress", "pending"), ("write_file", {**path, "content": "print(2)\n"}),
                                   _tasks("completed", "in_progress"), None]
            else:
                machine.actions = [("read_file", path), ("run_shell_command", {"command": "python3 main.py"}),
                                   _tasks("completed", "completed"), None]
            events = []
            req.messages = [*history, {"role": "user", "content": words}]
            tid = f"{i:022d}"
            receipt = atelier_resume.Receipt(machine.db, SECRET, ALICE, tid)
            ctx = Obj(seconds_left=lambda: 240, deadline=time.monotonic() + 240,
                      cancel=threading.Event(), emit=events.append, atelier_receipt=receipt)
            projects = instance(remote, tmp_path, f"cache{i}")
            monkeypatch.setattr(codegit_web, "STORE", projects)
            invoke = canvas_work.run_new if i == 0 else canvas_work.run_work
            run = invoke(agent, plan, req, ctx, user_sent=words, words=words, history=history, lang="fr", system=None)
            assert not run.report.get("engine_failure") and not machine.actions
            row = atelier_resume.Receipt(machine.db, SECRET, ALICE, tid).read()
            assert row["end"] and not row["failed"] and row["incomplete"] is (i == 0)
            assert row["plan"] == {"done": 1 + i, "total": 2}
            assert f"{1+i} / 2" in str(events)
            assert "private-task-" not in str([row, events, run.answer, run.report, run.chips])
            if not i:
                assert "Terminé." not in run.answer and "1 étape sur 2" in run.answer
                assert run.chips[0]["label"] == "Reprendre le plan"
                recovered = receipt.events(row, instance(remote, tmp_path, "reconnected"))
                answer = next(e["content"] for e in recovered if e["type"] == "answer")
                chip = next(e["items"][0] for e in recovered if e["type"] == "suggestions")
                assert chip == run.chips[0] and "1 étape sur 2" in answer
                history = [*req.messages, {"role": "assistant", "content": answer}]
                words = chip["prompt"]
                req.canvas = {"project": run.canvas["project"], "doc": run.canvas["doc"]}
                plan = Plan(mode="patch", kind="code", aid=plan.aid, base=run.canvas["doc"], version=1)
            else:
                assert "Terminé." in run.answer and "plan reste ouvert" not in run.answer
                assert not any(c["label"] == "Reprendre le plan" for c in run.chips)
    assert remote.calls.count("commit") == 1


def test_plan_counts_keep_no_text_and_skip_failed_snapshots():
    tool, args = _tasks("pending", "in_progress", "completed")
    step = {"tool": tool, "arguments": args, "status": "done"}
    progress = atelier_plan.Progress.from_step(step)
    assert progress.snapshot() == {"done": 1, "total": 3}
    assert "private-task-" not in str(progress)
    assert progress.open and "1 of 3" in progress.notice("en")
    assert atelier_plan.Progress.restore({"plan": progress.snapshot()}) == progress
    assert not atelier_plan.Progress.from_step({**step, "status": "running"})
    assert not atelier_plan.Progress.from_step({**step, "status": "error"})
    assert not atelier_plan.Progress.from_step({**step, "preview": "Todo completion blocked: denied"})
    assert not atelier_plan.Progress.from_step({**step, "tool": "mcp__other__todo_write"})
    assert not atelier_plan.Progress.from_step({**step, "arguments": {"todos": []}}).open


@pytest.mark.parametrize("plan", [None, "private", [], {"done": "2", "total": 3},
                                  {"done": False, "total": 3}, {"done": 5, "total": 4}])
def test_legacy_or_invalid_progress_is_ignored(plan):
    assert atelier_plan.Progress.restore({"plan": plan}) is None
