"""Git delivery after a repair. No model, command, filesystem or Git access."""
import pytest

from birds import standalone
from birds.canvas import work

_TEST = "pytest -q"
_COMMIT = "git commit -m repair -- fixture.py"


def _session(monkeypatch, script, *, external=False, refuse=False, failed=True, task="Fix it and commit your changes."):
    current = committed = "r0"
    commands, prompts, receipts, denied = [], [], [], []
    original = work.Loop.run

    def start(self, *args, **kwargs):
        if refuse:
            self.policy.ask_runs = True

            def decline(name, args):
                denied.append(args["command"])
                return False

            self.agent.confirm = decline
        return original(self, *args, **kwargs)

    def fake_rpc(self, name, args):
        nonlocal current, committed
        if name == "head":
            return {"head": current}
        if name == "git_receipt":
            status = "clean" if current == committed else "dirty"
            receipts.append((current, status))
            return {"head": current, "status": status, "oid": ("1" if committed == "r0" else "2") * 40,
                    "changed": committed != "r0", "branch": "main"}
        if name == "project_write":
            current = args["content"]
            return {"head": current, "output": "Saved."}
        assert name == "project_run"
        cmd = args["command"]
        commands.append(cmd)
        if cmd == _COMMIT:
            # Even in a scripted test a commit is valid only on the model's own turn.
            assert script[len(prompts) - 1] == _COMMIT
            committed = current
            return {"head": current, "exit": 0, "timed_out": False, "output": "Committed."}
        if cmd.startswith("echo inspect-"):
            return {"head": current, "exit": 0, "timed_out": False, "output": cmd}
        assert cmd == _TEST
        bad = failed and current == "r1"
        return {"head": current, "exit": int(bad), "timed_out": False,
                "output": "1 failed in 0.02s" if bad else "1 passed in 0.02s"}

    def send(payload, timeout):
        assert len(prompts) < 18, "The same Git reminder must not loop."
        index = len(prompts)
        action = script[index] if index < len(script) else "done"
        prompts.append(payload["messages"])
        if action == "done":
            return {"choices": [{"message": {"content": "Done."}, "finish_reason": "stop"}]}
        if action in ("r1", "r2"):
            tool, args = "project_write", {"path": "fixture.py", "content": action}
        else:
            tool, args = "project_run", {"command": action}
        call = {"id": "test", "type": "function", "function": {"name": tool, "arguments": args}}
        return {"choices": [{"message": {"tool_calls": [call]}, "finish_reason": "tool_calls"}]}

    monkeypatch.setattr(standalone.Project, "rpc", fake_rpc)
    monkeypatch.setattr(work.Loop, "run", start)
    result = standalone.session(task, transport=send, model="fixture", effort="high", prefix=[],
                                max_steps=40, external_limits=external)
    return result, commands, prompts, receipts, denied


@pytest.mark.parametrize("external", [False, True])
@pytest.mark.parametrize("path", ["manual", "replay", "initial"])
def test_a_verified_revision_gets_a_git_reminder_after_premature_done(monkeypatch, path, external):
    script = ["done"] if path == "initial" else ["r1", _TEST, "done"]
    script.append("r2")
    if path != "replay":
        script.append(_TEST)
    else:
        script.append("done")  # the gate replays the original literal test on the repair
    script.extend(["done", _COMMIT, "done"])
    result, commands, prompts, receipts, _ = _session(monkeypatch, script, external=external)
    assert commands == [_TEST] * (1 if path == "initial" else 2) + [_COMMIT]
    reminder = prompts[script.index(_COMMIT)][-1]
    assert reminder["role"] != "system" and "commit" in reminder["content"].lower()
    assert receipts[-1] == ("r2", "clean")
    assert result["stop"] == "answer" and result["answer"] == "Done." and not result["outstanding"]


@pytest.mark.parametrize("external", [False, True])
def test_no_automatic_commit_or_unbounded_retry(monkeypatch, external):
    script = ["r1", _TEST, "done", "r2", _TEST, "done"]
    result, commands, prompts, receipts, _ = _session(monkeypatch, script, external=external)
    assert commands == [_TEST, _TEST] and receipts[-1] == ("r2", "dirty")
    assert 6 < len(prompts) <= 8
    assert result["outstanding"] and result["answer"] == result["outstanding"]


def test_repeated_done_without_project_progress_gets_only_one_note(monkeypatch):
    result, commands, prompts, _, _ = _session(monkeypatch, ["done"])
    assert not commands and len(prompts) == 2 and result["outstanding"]


def test_declined_execution_cannot_trigger_a_git_repair_reminder(monkeypatch):
    result, commands, prompts, _, denied = _session(monkeypatch, ["r2", _TEST, "done"], refuse=True)
    assert denied == [_TEST] and not commands and result["outstanding"]
    assert not any("commit" in m.get("content", "").lower() for p in prompts[2:]
                   for m in p if m["role"] == "user" and m["content"] != "Fix it and commit your changes.")


def test_no_git_contract_never_asks_to_commit(monkeypatch):
    result, commands, prompts, receipts, _ = _session(
        monkeypatch, ["r1", _TEST, "done", "r2", _TEST, "done"], task="Repair and test the code.")
    assert not receipts and commands == [_TEST, _TEST] and not result["outstanding"]
    assert not any("commit" in m.get("content", "").lower() for p in prompts for m in p if m["role"] == "user")


@pytest.mark.parametrize(("has_commit", "writes", "expected"), [
    (True, True, 1), (False, True, 1), (True, False, 0),
])
def test_review_during_inspection_is_bounded_and_host_scoped(monkeypatch, has_commit, writes, expected):
    calls, messages = [], []
    head = "base"

    def rpc(self, name, args):
        nonlocal head
        if name == "git_receipt":
            calls.append(name)
            return {"head": head, "status": "clean" if head == "base" else "dirty",
                    "oid": "1" * 40, "branch": "main"}
        if name == "project_write":
            head = "next"
        assert name in {"head", "project_read", "project_write"}
        return {"head": head, "output": str(args.get("start", "saved"))}

    def send(payload, timeout):
        i = len(messages)
        messages.append(payload["messages"][-1])
        if i >= 14:
            return {"choices": [{"message": {"content": "Done."}, "finish_reason": "stop"}]}
        if writes and i == 0:
            tool, args = "project_write", {"path": "sample.py", "content": "x=3"}
        else:
            tool, args = "project_read", {"path": "sample.py", "start": i + 1}
        call = {"id": "test", "type": "function", "function": {"name": tool, "arguments": args}}
        return {"choices": [{"message": {"tool_calls": [call]}, "finish_reason": "tool_calls"}]}

    monkeypatch.setattr(standalone.Project, "rpc", rpc)
    task = "Fix it and commit your changes." if has_commit else "Check the file."
    standalone.session(task, transport=send, model="fixture", effort="high", prefix=[], external_limits=True)
    reminders = [m["content"] for m in messages if "After these reads" in m.get("content", "")]
    assert len(reminders) == expected
    assert bool(calls) is has_commit
    if reminders:
        assert ("commit" in reminders[0]) is has_commit


@pytest.mark.parametrize("external", [False, True])
@pytest.mark.parametrize("n", [7, 8])
@pytest.mark.parametrize("success", [False, True])
def test_git_handoff_at_inspection_limit(monkeypatch, n, success, external):
    reads = [f"echo inspect-{i}" for i in range(n)]
    # Only a green suite on the current revision earns a last delivery opportunity.
    # A model that tries another command after the commit is still stopped.
    script = ["r1", *reads, _TEST, "done", _COMMIT, "echo inspect-extra", "done"]
    result, commands, _, _, _ = _session(monkeypatch, script, external=external, failed=not success)
    assert commands == [*reads, _TEST] + ([_COMMIT] if success else [])
    assert bool(result["outstanding"]) is not success
