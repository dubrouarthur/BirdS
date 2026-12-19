"""Reproduce the portable scheduler stopping after 140 s of a 420 s turn."""
import json
from types import SimpleNamespace

import pytest

from birds import standalone
from birds.canvas import work


def replay(monkeypatch, elapsed, *, timeout=None):
    original = work.Loop.run
    seconds, runs, calls = [0.0], [], []

    def start(self, *args, **kwargs):
        self.clock = lambda: seconds[0]
        return original(self, *args, **kwargs)

    def send(payload, remaining):
        calls.append(remaining)
        if len(calls) <= 3:
            seconds[0] += elapsed / 3
            name = "project_run" if len(calls) == 3 else "project_read"
            args = {"command": "python3 make.py"} if name == "project_run" else {"path": f"part{len(calls)}"}
            if name == "project_run" and timeout is not None:
                args["timeout_s"] = timeout
            msg = {"function": {"name": name, "arguments": json.dumps(args)}}
            return {"choices": [{"message": {"tool_calls": [msg]}, "finish_reason": "tool_calls"}]}
        return {"choices": [{"message": {"content": "Done."}, "finish_reason": "stop"}]}

    def rpc(self, name, args):
        if name == "project_run":
            runs.append(args)
            return dict(head="b", exit=0, timed_out=False, output="saved")
        return dict(head="a", output="input")

    monkeypatch.setattr(work.Loop, "run", start)
    monkeypatch.setattr(standalone.Project, "rpc", rpc)
    result = standalone.session("Use the two inputs and run the export.", model="fixture",
                                effort="default", transport=send, prefix=[], seconds=420, max_steps=16)
    return result["stop"], runs


@pytest.mark.parametrize("elapsed", [144.6, 155.4, 201, 275])
def test_default_command_fits(monkeypatch, elapsed):
    stop, runs = replay(monkeypatch, elapsed)
    assert len(runs) == 1
    assert stop == "answer"


@pytest.mark.parametrize("elapsed,limit", [(155, 300), (240, 260)])
def test_requested_long_command_is_not_shortened(monkeypatch, elapsed, limit):
    _, runs = replay(monkeypatch, elapsed, timeout=limit)
    assert not runs


def test_budget_does_not_change_other_runners():
    loop = work.Loop(SimpleNamespace(cfg=SimpleNamespace(runner_wall_s=300)), {}, work.WorkPolicy())
    tool = SimpleNamespace(name="project_run", kind="exec")
    assert loop._call_time(tool, {}) == 310
    assert loop._call_time(tool, {"timeout_s": 10}) == 20
    assert loop._call_time(tool, {"background": True}) == 30
