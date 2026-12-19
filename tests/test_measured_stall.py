"""Simulate provider limits without credentials, command execution or customer data."""
import json

import pytest

from birds import standalone
from birds.canvas import work, work_evidence


def _action(tool, **kw):
    return {"tool_calls": [{"id": "sample", "type": "function", "function": {"name": tool, "arguments": kw}}]}


def _replay(monkeypatch, *, mode="", steps=10, recover=True, first=8192, second=8192):
    sent, writes = [], []
    original = work.Loop.run

    def start(self, *a, **kw):
        if mode in {"tainted", "ask_runs"}:
            setattr(self.policy, mode, True)
        if mode == "unsaved":
            self.project["save_uncertain"] = True
        if mode == "low":
            self.policy.out_tokens = 2 * 8192 + 1024
        return original(self, *a, **kw)

    def fake(self, name, args):
        if name == "project_write":
            writes.append(args["path"])
        return {"head": "after" if writes else "base", "output": "untrusted diagnostic"}

    change = _action("project_write", path="fixture.txt", content="one", append=True)
    data = [(change, "tool_calls", 10), ({}, "length", first)]
    if not recover:
        data += [({}, "length", second)]
    else:
        data += [(change, "tool_calls", 10), ({"content": "Saved"}, "stop", 4)]

    def send(payload, timeout):
        m, why, used = data[len(sent)]
        sent.append(payload)
        return {"choices": [{"message": m, "finish_reason": why}], "usage": {"completion_tokens": used}}

    monkeypatch.setattr(standalone.Project, "rpc", fake)
    monkeypatch.setattr(work.Loop, "run", start)
    out = standalone.session("Append once", model="fixture", effort="high", transport=send, prefix=[],
                             max_steps=steps, max_output_tokens=8192)
    assert writes == ["fixture.txt"]
    assert all(p["reasoning_effort"] == "high" and p["max_tokens"] <= 8192 for p in sent)
    return out, sent


def test_metered_cut_changes_objective_without_duplicate_append(monkeypatch):
    result, sent = _replay(monkeypatch)
    assert result["stop"] == "answer" and len(sent) == 4
    assert "Keep existing changes" in sent[2]["messages"][-1]["content"]
    goal = sent[2]["messages"][-1]["content"]
    assert "one permitted tool call" in goal and "fixture.txt" not in goal and "untrusted" not in goal
    assert "Append once" in json.dumps(sent[3])


def test_second_empty_never_enters_a_retry_loop(monkeypatch):
    result, sent = _replay(monkeypatch, recover=False)
    assert result["stop"] == "empty_output" and len(sent) == 3


@pytest.mark.parametrize("opts", [
    {"steps": 4}, {"mode": "tainted"}, {"mode": "unsaved"}, {"mode": "ask_runs"},
    {"mode": "low"}, {"first": 0}, {"second": 0}, {"first": 128}, {"second": 1024},
])
def test_no_additional_spend_on_stall(monkeypatch, opts):
    result, sent = _replay(monkeypatch, recover=False, **opts)
    assert result["stop"] == "empty_output" and len(sent) == 3


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_scoped_recovery_notes(lang):
    assert "3" in work_evidence.reserve_goal(lang, 3)
    assert len({work_evidence.restart_goal(lang, c) for c in (False, True)}) == 2
