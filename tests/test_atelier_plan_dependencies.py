"""Counts reflect completed prerequisites, without retaining Qwen's private plan."""

import pytest

from birds.web import atelier_plan, atelier_turn
from tests.test_atelier_turn import _stream, scenario  # noqa: F401


def task(key, *parents, status="completed"):
    return {"id": key, "status": status, "content": "private text", "blockedBy": list(parents)}


def progress(*todos):
    return atelier_plan.Progress.from_step({"status": "done", "tool": "todo_write", "arguments": {"todos": list(todos)}})


@pytest.mark.parametrize("status,expected", [("pending", 1), ("in_progress", 1), ("done", 4), ("completed", 4)])
def test_fan_in_counts_each_ready_step_once_regardless_of_order(status, expected):
    plan = progress(task("finish", "left", "right"), task("left", "start"),
                    task("right"), task("start", status=status))
    assert plan.snapshot() == {"done": expected, "total": 4}
    assert plan.open == (expected < 4)
    assert vars(plan) == plan.snapshot()
    assert atelier_plan.Progress.restore({"plan": plan.snapshot()}) == plan


def test_unresolved_cycles_and_unknown_references_leave_independent_tasks_intact():
    plan = progress(task("a", "b"), task("b", "c"), task("c", "a"), task("child", "c"),
                    task("self", "self"), task("missing", "unknown"), task("grandchild", "missing"),
                    task("ok"), task("ready", "ok"))
    assert plan.snapshot() == {"done": 2, "total": 9}
    assert "2 étapes sur 9" in plan.notice("fr") and "2 of 9" in plan.notice("en")


@pytest.mark.parametrize("refs", [None, "source", {}, [" "], [1], ["source", "source"], [[]], ["x" * 501]])
def test_invalid_dependency_data_cannot_unlock_descendants(refs):
    plan = progress(task("source"), {**task("dependent"), "blockedBy": refs}, task("end", "dependent"))
    assert plan.snapshot() == {"done": 1, "total": 3}


def test_duplicate_ids_cannot_unlock_other_tasks_and_legacy_counts_are_unchanged():
    assert progress(task("same"), task("same", status="pending"), task("end", "same")).done == 1
    assert progress({"status": "done"}, {"status": "completed"}, {"status": "pending"}).done == 2
    assert progress().snapshot() == {"done": 0, "total": 0}
    assert progress({"status": "completed", "id": []}, task("open", "unknown")).done == 1


def test_long_reverse_chain_above_display_limit_is_iterative_and_not_clipped():
    chain = [task(str(i), str(i - 1)) for i in range(2500, 0, -1)]
    assert progress(*chain, task("0", status="in_progress")).snapshot() == {"done": 0, "total": 2501}
    assert progress(*chain, task("0")).snapshot() == {"done": 2501, "total": 2501}


@pytest.mark.parametrize("fixed", [False, True])
def test_cli_counts_the_full_acknowledged_graph_and_can_correct_it_later(scenario, fixed):  # noqa: F811
    args, _, _, ws = scenario
    events = []
    args["ctx"].emit = events.append
    todos = [task("private-final", "private-start"), *[task(f"private-{i}") for i in range(80)]]
    actions = [("todo_write", {"todos": [*todos, task("private-start", status="pending")]}, False)]
    if fixed:
        actions.append(("todo_write", {"todos": [*todos, task("private-start")]}, False))
    _stream(ws, actions, "Done. Notes.")
    run, _ = atelier_turn.drive(**{**args, "lang": "en"})
    assert run.steps[0].result == "Plan · 80 / 82"
    assert bool(run.report.get("atelier_plan_open")) is not fixed
    assert ("Done." in run.answer) is fixed
    if fixed:
        assert run.steps[-1].result == "Plan · 82 / 82"
    # Only the two exact workspace notices may contain the public kind "private".
    assert events[:2] == [
        {"type": "workspace", "kind": "private", "state": "preparing"},
        {"type": "workspace", "kind": "private", "state": "ready", "packages": False, "web_mode": "ask"},
    ]
    assert "private" not in str([run.steps, run.answer, run.report, events[2:]])


def test_cycle_keeps_summary_open_without_stopping_the_following_tool(scenario):  # noqa: F811
    args, _, _, ws = scenario
    todos = [task("scan", "review"), task("review", "scan"), task("independent")]
    _stream(ws, [("todo_write", {"todos": todos}, False), ("read_file", {"file_path": "index.html"}, False)],
            "Terminé. La page est lisible.")
    run, _ = atelier_turn.drive(**args)
    assert [s.tool for s in run.steps] == ["todo_write", "read_file"] and not run.steps[-1].error
    assert run.report["atelier_plan_open"] and run.report["atelier_incomplete"]
    assert "Terminé." not in run.answer and "1 étape sur 3" in run.answer
