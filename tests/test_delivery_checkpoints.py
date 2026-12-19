"""Offline scripted sessions. Only fake command receipts, no execution or provider."""
import pytest

from birds import standalone
from birds.canvas import work


def _call(name, **args):
    return {"tool_calls": [{"id": "sample", "type": "function", "function": {"name": name, "arguments": args}}]}


def _run(monkeypatch, replies, *, enabled=True, mode="", steps=10, failure=False):
    prompts = []
    executed = []
    real = work.Loop.run
    revision = "r0"

    def start(self, *args, **kwargs):
        if mode in ("tainted", "ask_runs"):
            setattr(self.policy, mode, True)
        if mode == "page":
            self.extra["page"] = True
        return real(self, *args, **kwargs)

    def fake_rpc(self, name, args):
        nonlocal revision
        if name == "head":
            return {"head": revision}
        executed.append(name)
        if name == "project_write":
            revision = "r1"
            return {"head": revision, "output": "updated"}
        assert name == "project_run"
        return {"head": revision, "exit": int(failure), "timed_out": mode == "timeout", "output": "fixture"}

    def send(payload, timeout):
        assert len(prompts) < len(replies)
        response = replies[len(prompts)]
        prompts.append(payload)
        reason = "length" if not response else "tool_calls" if "tool_calls" in response else "stop"
        return {"choices": [{"message": response, "finish_reason": reason}]}

    monkeypatch.setattr(standalone.Project, "rpc", fake_rpc)
    monkeypatch.setattr(work.Loop, "run", start)
    result = standalone.session("Use the fixture", transport=send, model="fixture", effort="high", prefix=[],
                                max_steps=steps, max_output_tokens=8192, delivery_checkpoints=enabled)
    assert all(p["model"] == "fixture" and p["reasoning_effort"] == "high" and p["max_tokens"] == 8192
               for p in prompts)
    return result, prompts, executed


def _notes(prompt):
    return [m["content"] for m in prompt["messages"] if m["role"] == "user"]


def _commands(n):
    return [_call("project_run", command=f"inspect-{i}") for i in range(n)]


@pytest.mark.parametrize("enabled,mode,expected", [
    (True, "", True), (False, "", False), (True, "ask_runs", False), (True, "tainted", False),
    (True, "page", False), (True, "timeout", False),
])
def test_one_inspection_checkpoint_without_tool_dispatch(monkeypatch, enabled, mode, expected):
    result, prompts, executed = _run(monkeypatch, [*_commands(4), *[{"content": "done"}] * 3],
                                     mode=mode, enabled=enabled)
    assert len(prompts) == 5 + 2 * int(mode == "timeout") and executed == ["project_run"] * 4
    assert not any("working first part" in n for n in _notes(prompts[2]))
    notes = [n for n in _notes(prompts[-1]) if "working first part" in n]
    assert len(notes) == int(expected)
    if expected:
        assert "read-only" in notes[0] and "inspect-" not in notes[0]
    assert result["stop"] == "answer"


@pytest.mark.parametrize("enabled", [False, True])
def test_existing_retry_gets_a_concrete_goal_without_extra_attempts(monkeypatch, enabled):
    result, prompts, executed = _run(monkeypatch, [*_commands(1), {}, {}], enabled=enabled)
    assert len(prompts) == 3 and executed == ["project_run"]
    assert result["stop"] == "empty_output"
    assert any("one short complete next action" in n for n in _notes(prompts[-1])) == enabled


def test_recovery_does_not_repeat_a_successful_effect(monkeypatch):
    once = _commands(1)[0]
    result, prompts, executed = _run(monkeypatch, [once, {}, once, {"content": "done"}])
    assert len(prompts) == 4 and executed == ["project_run"]
    assert result["stop"] == "answer"


def test_repair_prompt_once_before_last_step_keeps_existing_limit(monkeypatch):
    change = _call("project_write", path="fixture.txt", content="example")
    result, prompts, executed = _run(monkeypatch, [change, *_commands(2), *[{"content": "incomplete"}] * 3],
                                     steps=6, failure=True)
    assert len(prompts) == 6 and executed == ["project_write", "project_run", "project_run"]
    assert len([n for n in _notes(prompts[-1]) if "fix the cause now" in n]) == 1
    assert result["stop"] == "answer"


def test_budget_ends_without_extra_empty_retry(monkeypatch):
    result, prompts, executed = _run(monkeypatch, [*_commands(1), {}], steps=2)
    assert result["stop"] == "empty_output" and executed == ["project_run"] and len(prompts) == 2


@pytest.mark.parametrize("flag", [[], ["--delivery-checkpoints"]])
def test_cli_checkpoints_require_opt_in(monkeypatch, capsys, flag):
    seen = []

    def capture(*args, **kwargs):
        seen.append(kwargs["delivery_checkpoints"])
        return {"stop": "answer", "answer": "done", "outstanding": ""}

    monkeypatch.setattr(standalone, "session", capture)
    monkeypatch.setenv("BIRD_API_KEY", "dummy")
    monkeypatch.delenv("HF_TOKEN", raising=False)
    assert standalone.main(["--container", "box", *flag, "fixture"]) == 0
    assert seen == [bool(flag)]
    capsys.readouterr()
