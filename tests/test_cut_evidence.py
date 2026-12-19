"""Empty length stops use the existing retry and preserve observed side effects."""
import json

import pytest

from birds import standalone


@pytest.mark.parametrize("mode", ["stale", "failed", "current", "double_cut"])
def test_cut_recovery_on_saved_revision(monkeypatch, mode):
    sent, writes = [], []
    head = "before"

    def rpc(self, name, args):
        nonlocal head
        if name == "head":
            return {"head": head}
        if name == "project_write":
            head = "after"
            writes.append(args["path"])
            return {"head": head, "output": "updated"}
        assert name == "project_run"
        return {"head": head, "exit": int(mode == "failed"), "timed_out": False, "output": "from_tool"}

    def action(name, **args):
        return {"tool_calls": [{"id": name, "type": "function", "function": {"name": name, "arguments": args}}]}

    monkeypatch.setattr(standalone.Project, "rpc", rpc)
    write = action("project_write", path="fixture.txt", content="unique", append=True)
    check = action("project_run", command="inspect-keyword")
    calls = [check, write] if mode == "stale" else [write, check]
    calls += [{}, {}] if mode == "double_cut" else [{}, write, {"content": "Note."}]
    calls.extend([{"content": "Nothing else."}] * 3)

    def send(payload, timeout):
        m = calls[len(sent)]
        sent.append(payload)
        reason = "length" if not m else "tool_calls" if "tool_calls" in m else "stop"
        return {"choices": [{"message": m, "finish_reason": reason}]}

    out = standalone.session("Use the fixture", transport=send, model="fixture", effort="high", prefix=[])
    retry = sent[3]["messages"][-1]["content"]
    assert "first unverified requirement" in retry and "editing tools: 1" in retry
    assert "inspect-keyword" not in retry and "fixture.txt" not in retry and "from_tool" not in retry
    assert ("No confirmed command result" in retry) == (mode == "stale")
    assert ("last command failed" in retry) == (mode == "failed")
    assert writes == ["fixture.txt"]
    assert "Use the fixture" in json.dumps(sent[3])
    if mode == "double_cut":
        assert out["stop"] == "empty_output" and len(sent) == 4
