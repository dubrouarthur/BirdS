"""Verification follows the tested command, directory and saved revision."""
import json

import pytest

from birds import standalone
from birds.canvas import work_evidence as evidence
from birds.harness import guard


def record(state, cmd="pytest -q", cwd="", code=0, head="r1", output="1 passed", **extra):
    args = {"command": cmd, "directory": cwd}
    last = {**args, "head": head, "exit": code, "complete": True, "ok": code == 0, **extra}
    state.update(head=head, last_run=last)
    evidence.observe(state, args, last, output)
    return last


@pytest.mark.parametrize("cmd", [
    "cd pkg && pytest -q", "cd ./pkg && node --test", "cd -- pkg && python -m unittest",
    'cd "sample dir" && cargo test', "cd 'sample dir'&&npm test", "cd team/a && env CI=1 pytest",
])
def test_literal_cd_keeps_its_own_scope_without_replay_or_retaining_paths(cmd):
    state = {}
    receipt = record(state, cmd, code=1)
    assert not evidence.replayable(receipt)
    assert "failed" in evidence.summary(state, "r1", "en")
    ledger = json.dumps(state["check_evidence"])
    assert "cd " not in ledger and "sample dir" not in ledger and "CI=" not in ledger
    state = json.loads(json.dumps(state))
    for other in ("pwd", "cd other && pytest", "pytest"):
        record(state, other)
        assert len(evidence.pending(state, "r1")) == 1
    assert evidence.retry(state, "r2", subdirectories=True)["command"] == "pytest"
    record(state, cmd)
    assert not evidence.pending(state, "r1")


@pytest.mark.parametrize("cmd", [
    "cd ../pkg && pytest", "cd /tmp && pytest", "cd - && pytest", "cd a; pytest",
    "cd $HERE && pytest", "cd a || pytest", "cd lib && pytest --collect-only", "cd a && pwd",
])
def test_no_interpretation_of_dynamic_or_unrelated_shell_prefixes(cmd):
    state = {}
    assert not evidence.replayable(record(state, cmd))
    assert not state.get("check_evidence")


@pytest.mark.parametrize("suffix", [" | cat", " || true", " && pwd", "; true", " > log", "\npwd"])
def test_wrapped_exit_cannot_clear_a_failure_or_cause_a_replay(suffix):
    state = {}
    cmd = "cd service && pytest -q"
    record(state, cmd, code=1)
    record(state, cmd + suffix)
    assert [r["status"] for r in evidence.pending(state, "r1")] == ["failed", "unknown"]
    assert evidence.retry(state, "r2", subdirectories=True) is None


@pytest.mark.parametrize(("a", "b"), [("./", ""), ("api/.//", "api"), ("./a//b/", "a/b")])
def test_only_aliases_merge_and_exact_receipt_validation_is_first(a, b):
    state = {}
    first = record(state, cwd=a, code=1)
    evidence.observe(state, {"command": "pytest -q", "directory": b}, {**first, "ok": True, "exit": 0})
    assert evidence.pending(state, "r1")[0]["status"] == "failed"
    record(state, cwd=b, head="r2")
    assert len(state["check_evidence"]) == 1 and not evidence.pending(state, "r2")
    assert evidence.retry(state, "r3", subdirectories=True)["directory"] == b


@pytest.mark.parametrize("directory", ["a/../api", "/api", "API", "api/a", "other", "api-v2"])
def test_do_not_collapse_other_directories(directory):
    state = {}
    record(state, cwd=directory, code=1)
    record(state, cwd="api")
    assert len(evidence.pending(state, "r1")) == 1


@pytest.mark.parametrize("code", [0, 1])
def test_changed_during_test_does_not_authorize_another_execution(code):
    state = {}
    last = record(state, code=code, changed_during_run=True)
    assert not evidence.replayable(last)
    assert evidence.pending(state, "r1") and not evidence.current_test(state, "r1")
    assert not evidence.retry(state, "r2", subdirectories=True)
    restored = json.loads(json.dumps(state))
    record(restored, head="r2")
    assert evidence.current_test(restored, "r2")
    assert not evidence.retry(restored, "r3", subdirectories=True)


@pytest.mark.parametrize("final", ["r1", "r2", None, "lost"])
def test_final_read_only_check_rejects_stale_or_missing_worker(monkeypatch, final):
    seen = []

    def rpc(self, kind, args):
        assert kind == "head" and not args
        seen.append(kind)
        if len(seen) == 1:
            return {"head": "r1"}
        if final == "lost":
            raise guard.ToolError("private error")
        return {"head": final}

    monkeypatch.setattr(standalone.Project, "rpc", rpc)
    project = standalone.Project([], [])
    assert not project.final_checks()
    record(project.state)
    answer = project.final_checks()
    assert bool(answer) == (final != "r1") and "private error" not in answer
    assert seen == ["head", "head"]
    assert project.state["made"] == [] and project.state["head"] == "r1"
