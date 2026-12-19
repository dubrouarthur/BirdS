"""Trace interoperability and privacy. No network or provider required."""

import json
import stat

import pytest

from birds.standalone_trace import write_trajectory


def test_native_trace(tmp_path, monkeypatch):
    folder = tmp_path / "logs"
    folder.mkdir(mode=0o700)
    path = folder / "trajectory.json"
    monkeypatch.setenv("BIRD_API_KEY", "not-an-actual-credential")
    records = [
        {"tool": "project_read", "arguments": {"path": "résumé.py"}, "result": "body", "thinking": "private"},
        {"tool": "project_run", "arguments": {"command": "pytest", "headers": {"Authorization": "private"}},
         "result": "not-an-actual-credential", "reasoning_content": "private"},
        {"answer": "Terminé", "reasoning": "private"},
    ]
    write_trajectory(path, "Fix the program", "sample/model", records)
    raw = path.read_text()
    assert "private" not in raw and "not-an-actual-credential" not in raw
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    obj = json.loads(raw)
    assert obj["agent"]["model_name"] == "sample/model"
    assert [s["step_id"] for s in obj["steps"]] == [1, 2, 3, 4]
    assert [s["source"] for s in obj["steps"]] == ["user", "agent", "agent", "agent"]
    assert obj["steps"][3]["message"] == "Terminé"
    for step in obj["steps"][1:3]:
        assert step["tool_calls"][0]["tool_call_id"] == step["observation"]["results"][0]["source_call_id"]
    assert obj["steps"][1]["observation"]["results"][0]["content"] == "body"
    assert obj["steps"][2]["observation"]["results"][0]["content"] == "[redacted]"
    assert records[1]["result"] == "not-an-actual-credential"
    with pytest.raises(FileExistsError):
        write_trajectory(path, "other", "model", [])


def test_refuse_workspace_and_symlinks(tmp_path, monkeypatch):
    workspace = tmp_path / "work"
    workspace.mkdir()
    monkeypatch.chdir(workspace)
    target = tmp_path / "logs"
    target.mkdir(mode=0o700)
    alias = tmp_path / "fake"
    alias.symlink_to(target)
    link = tmp_path / "link.json"
    link.symlink_to(target / "trajectory.json")
    for path in ["trajectory.json", workspace / "trace", alias / "trace", link, workspace / ".." / "outside"]:
        with pytest.raises((ValueError, OSError)):
            write_trajectory(path, "task", "model", [])
    assert not list(target.iterdir())
    target.chmod(0o777)
    with pytest.raises(PermissionError):
        write_trajectory(target / "trajectory.json", "task", "model", [])


def test_reject_out_of_order_record(tmp_path):
    with pytest.raises(ValueError):
        write_trajectory(tmp_path / "trace", "task", "model", [{"answer": "done"}, {"answer": "other"}])
    assert not (tmp_path / "trace").exists()


def test_harbor_interoperability(tmp_path):
    trajectory = pytest.importorskip("harbor.models.trajectories").Trajectory
    path = tmp_path / "trajectory.json"
    write_trajectory(path, "task", "model", [
        {"tool": "shell", "arguments": {"cmd": "pwd"}, "result": "/app"}, {"answer": "done"},
    ])
    obj = trajectory.model_validate_json(path.read_bytes())
    assert obj.schema_version == "ATIF-v1.8"
    assert obj.to_json_dict() == json.loads(path.read_bytes())


def test_checkpoints_survive_hard_exit(tmp_path):
    import subprocess
    import sys
    from pathlib import Path

    path = tmp_path / "trajectory.json"
    code = """
import os, sys
sys.path.insert(0, sys.argv[1])
from birds.standalone_trace import Trajectory
trace = Trajectory(sys.argv[2], 'task', 'model')
trace.append({'tool': 'project_read', 'arguments': {'path': 'a'}, 'result': 'seen'})
os._exit(73)
"""
    proc = subprocess.run([sys.executable, "-IB", "-c", code, str(Path(__file__).resolve().parents[1]), str(path)],
                          timeout=10)
    assert proc.returncode == 73
    steps = json.loads(path.read_bytes())["steps"]
    assert len(steps) == 2 and steps[1]["observation"]["results"][0]["content"] == "seen"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert list(tmp_path.iterdir()) == [path]


@pytest.mark.parametrize("change", ["symlink", "replaced", "modified", "missing", "permissions", "parent"])
def test_checkpoints_never_resume_changed_paths(tmp_path, change):
    from birds.standalone_trace import Trajectory

    folder = tmp_path / "logs"
    folder.mkdir(mode=0o700)
    path = folder / "trajectory.json"
    records = Trajectory(path, "task", "model")
    other = tmp_path / "other"
    other.write_text("untouched")
    if change == "symlink":
        path.unlink()
        path.symlink_to(other)
    elif change == "replaced":
        path.rename(tmp_path / "saved")
        path.write_text("untouched")
    elif change == "modified":
        path.write_text("untouched")
    elif change == "missing":
        path.unlink()
    elif change == "permissions":
        folder.chmod(0o777)
    else:
        folder.rename(tmp_path / "saved")
        folder.symlink_to(tmp_path / "saved")
    before = path.read_bytes() if path.exists() else None
    with pytest.raises(OSError):
        records.append({"tool": "project_read", "arguments": {}, "result": "data"})
    with pytest.raises(ValueError):
        records.append({"answer": "no retry"})
    assert other.read_text() == "untouched"
    assert (path.read_bytes() if path.exists() else None) == before
    assert not list(folder.glob(".bird-*"))


def test_last_good_checkpoint_retained_on_write_failure(tmp_path, monkeypatch):
    from birds import standalone_trace

    path = tmp_path / "trajectory.json"
    records = standalone_trace.Trajectory(path, "task", "model")
    before = path.read_bytes()

    def fail(*args, **kwargs):
        raise OSError("no space")

    monkeypatch.setattr(standalone_trace.os, "replace", fail)
    with pytest.raises(OSError, match="no space"):
        records.append({"answer": "not published"})
    assert path.read_bytes() == before and list(tmp_path.iterdir()) == [path]


def test_checkpoint_exceptions_and_answer(tmp_path, monkeypatch):
    from birds.harness import guard
    from birds.standalone import Project
    from birds.standalone_trace import Trajectory

    path = tmp_path / "trajectory.json"
    monkeypatch.setenv("HLB_SANDBOX_KEY", "dummy-credential")
    records = Trajectory(path, "task", "model")
    first = json.loads(path.read_bytes())
    assert len(first["steps"]) == 1 and len(records) == 0

    def fake_rpc(self, name, args):
        if name == "head":
            return {"head": "a"}
        if args["path"] == "lost":
            raise guard.ToolError("cannot read dummy-credential")
        if args["path"] == "broken":
            raise RuntimeError("private host traceback")
        return {"head": "a", "output": "contents"}

    monkeypatch.setattr(Project, "rpc", fake_rpc)
    project = Project([], records)
    for name, kind in [("lost", guard.ToolError), ("broken", RuntimeError)]:
        with pytest.raises(kind):
            project.execute("project_read", {"path": name})
        assert len(json.loads(path.read_bytes())["steps"]) == len(records) + 1
    with pytest.raises(guard.ToolError):
        project.execute("project_edit", {"path": "exists", "edits": [{"old": "not here", "new": "update"}]})
    assert project.execute("project_read", {"path": "exists"}) == "contents"
    records.append({"answer": "done"})
    raw = path.read_text()
    assert "private host traceback" not in raw and "dummy-credential" not in raw
    final = json.loads(raw)
    assert final["session_id"] == first["session_id"] and len(records) == 5
    results = [s["observation"]["results"][0]["content"] for s in final["steps"][1:-1]]
    assert results[:2] == ["Error: cannot read [redacted]", "Error: RuntimeError"]
    assert results[2].startswith("Error:") and results[3] == "contents"
    assert final["steps"][-1]["message"] == "done"


def test_session_checkpoints_before_next_model_call(tmp_path, monkeypatch):
    from birds import standalone

    path = tmp_path / "trajectory.json"

    def fake_rpc(self, name, args):
        return {"head": "a", "output": "read from task"}

    seen = []

    def send(data, timeout):
        trace = json.loads(path.read_bytes())
        seen.append(len(trace["steps"]))
        if len(seen) == 1:
            tool = {"id": "request", "type": "function",
                    "function": {"name": "project_read", "arguments": '{"path":"README"}'}}
            return {"choices": [{"message": {"tool_calls": [tool]}, "finish_reason": "tool_calls"}]}
        assert trace["steps"][-1]["observation"]["results"][0]["content"] == "read from task"
        return {"choices": [{"message": {"content": "ready"}, "finish_reason": "stop"}]}

    monkeypatch.setattr(standalone.Project, "rpc", fake_rpc)
    result = standalone.session("Read README.", model="fixture", effort="default", prefix=["unused"],
                                transport=send, trajectory=path)
    assert seen == [1, 2] and result["calls"] == 1
    assert json.loads(path.read_text())["steps"][-1]["message"] == "ready"


def test_concurrent_reads_have_distinct_steps(tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    from birds.standalone_trace import Trajectory

    path = tmp_path / "trajectory.json"
    records = Trajectory(path, "task", "model")
    reads = [{"tool": "project_read", "arguments": {"path": str(i)}, "result": str(i)} for i in range(12)]
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(records.append, reads))
    steps = json.loads(path.read_text())["steps"][1:]
    assert [s["step_id"] for s in steps] == list(range(2, 14))
    assert {s["observation"]["results"][0]["content"] for s in steps} == {str(i) for i in range(12)}
