"""Offline scripted sessions. All command/worker results and transport are mocked."""
import pytest

from birds import standalone
from birds.canvas import work


def _call(name, **args):
    return {"tool_calls": [{"id": "test", "type": "function", "function": {"name": name, "arguments": args}}]}


def _pages():
    return [_call("project_read", path="test.py", start=n) for n in (1, 200, 399, 598)]


def _write(revision):
    return _call("project_write", path="test.py", content=revision)


def _commands(n):
    return [_call("project_run", command=f"inspect-{i}") for i in range(n)]


def _run(monkeypatch, replies, *, external=True, git=True, mode=""):
    start_loop = work.Loop.run
    revision = "r0"
    calls = []
    executed = []

    def start(self, *args, **kwargs):
        if mode in ("tainted", "ask_runs"):
            setattr(self.policy, mode, True)
        if mode == "page":
            self.extra["page"] = True
        if mode == "custom":
            self.policy.runs_idle = (3, 6)
        if mode == "cap":
            self.policy.execs = 8
        return start_loop(self, *args, **kwargs)

    def fake_rpc(self, name, args):
        nonlocal revision
        if name == "head":
            return {"head": revision}
        if name == "git_receipt":
            return {"head": revision, "status": "dirty" if mode == "dirty" else "clean",
                    "oid": ("2" if args else "1") * 40, "branch": "main", "changed": bool(args)}
        if name == "project_write":
            revision = args["content"]
            return {"head": revision, "output": "updated"}
        if name == "project_read":
            page = args["start"]
            text = "stable" if mode == "stable" else revision
            return {"head": revision, "output": f"{page} content {text}"}
        assert name == "project_run"
        command = args["command"]
        executed.append(command)
        suite = command == "pytest -q"
        output = "1 passed in 0.1s" if suite else "fixture"
        if suite and mode in ("empty", "no-output", "mixed"):
            output = {"empty": "no tests ran", "no-output": "", "mixed": "1 passed\n1 failed"}[mode]
        return {"head": revision, "exit": int(suite and mode == "failed"),
                "timed_out": bool(suite and mode == "timeout"), "output": output}

    def send(payload, timeout):
        assert len(calls) < 64
        response = replies[len(calls)] if len(calls) < len(replies) else {"content": "done"}
        calls.append(payload)
        reason = "tool_calls" if "tool_calls" in response else "stop"
        return {"choices": [{"message": response, "finish_reason": reason}]}

    monkeypatch.setattr(standalone.Project, "rpc", fake_rpc)
    monkeypatch.setattr(work.Loop, "run", start)
    task = "Fix it and commit your changes." if git else "Use the fixture"
    result = standalone.session(task, transport=send, model="fixture", effort="high", prefix=[],
                                max_steps=40, external_limits=external)
    return result["stop"], executed, sum(bool(p.get("tools")) for p in calls)


@pytest.mark.parametrize("external,expected", [(True, "answer"), (False, "no_progress")])
def test_changed_pages_after_a_warning(monkeypatch, external, expected):
    actions = _pages() * 2 + [_write("r1")] + _pages() * 2
    stop, commands, _ = _run(monkeypatch, actions, external=external)
    assert stop == expected and not commands


@pytest.mark.parametrize("external", [True, False])
def test_repeat_reads_still_stop(monkeypatch, external):
    stop, commands, n = _run(monkeypatch, _pages() * 4, external=external)
    assert stop == "no_progress" and not commands and n == 12


def test_rearm_twice_only(monkeypatch):
    actions = _pages() * 2
    for rev in ("r1", "r2", "r3"):
        actions += [_write(rev)] + _pages() * 2
    stop, _, n = _run(monkeypatch, actions)
    assert stop == "no_progress" and n == len(actions)


def test_same_content_after_a_write_is_not_new(monkeypatch):
    actions = _pages() * 2 + [_write("r1")] + _pages() * 2
    stop, _, n = _run(monkeypatch, actions, mode="stable")
    assert stop == "no_progress" and n == len(actions)


def test_rejected_new_proposals_cannot_extend_the_loop(monkeypatch):
    stop, executed, n = _run(monkeypatch, _commands(24))
    assert stop == "no_progress" and len(executed) == 8 and n == 16


@pytest.mark.parametrize("external,git,mode,limit", [
    (True, True, "", 8), (False, True, "", 8), (True, False, "", 8),
    (True, True, "page", 8), (True, True, "tainted", 8), (True, True, "ask_runs", 8),
    (True, True, "dirty", 8), (True, True, "custom", 6), (True, True, "cap", 8),
    (True, True, "timeout", 8), (True, True, "no-output", 8), (True, True, "empty", 8),
    (True, True, "mixed", 8), (True, True, "failed", 8),
])
def test_delivery_window_is_narrow(monkeypatch, external, git, mode, limit):
    actions = [_write("r1"), _call("project_run", command="pytest -q")] + _commands(12)
    _, executed, _ = _run(monkeypatch, actions, external=external, git=git, mode=mode)
    assert executed == ["pytest -q"] + [f"inspect-{n}" for n in range(limit - 1)]


@pytest.mark.parametrize("mode", ["no-check", "no-write", "stale"])
def test_no_window_for_missing_or_stale_evidence(monkeypatch, mode):
    actions = [] if mode == "no-write" else [_write("r1")]
    if mode != "no-check":
        actions.append(_call("project_run", command="pytest -q"))
    if mode == "stale":
        actions.append(_write("r2"))
    _, executed, _ = _run(monkeypatch, actions + _commands(12))
    assert sum(cmd.startswith("inspect-") for cmd in executed) == (7 if mode == "no-write" else 8)
