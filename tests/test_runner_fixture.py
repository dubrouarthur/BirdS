"""Accounting in the development server only. Never change the deployed Runner."""
import resource
from types import SimpleNamespace

from tests.fixtures import serve_local


def test_only_unreaped_orphans_of_the_same_user_are_counted(tmp_path, monkeypatch):
    monkeypatch.setattr(serve_local.sys, "platform", "linux")
    monkeypatch.setattr(serve_local.os, "getuid", lambda: 1707)
    for i, (state, parent, uid) in enumerate([("Z", 1, 1707), ("S", 1, 1707), ("Z", 67, 1707), ("Z", 1, 1708)]):
        folder = tmp_path / str(i + 100)
        folder.mkdir()
        (folder / "status").write_text(f"State:\t{state} (test)\nPPid:\t{parent}\nUid:\t{uid}\t{uid}\n")
    assert serve_local.orphaned_zombies(tmp_path) == 1
    monkeypatch.setattr(serve_local.os, "getuid", lambda: 0)
    assert serve_local.orphaned_zombies(tmp_path) == 0


def test_preserves_live_process_budget_and_all_other_limits():
    calls = []
    actual = SimpleNamespace(RLIMIT_NPROC=resource.RLIMIT_NPROC, setrlimit=lambda k, v: calls.append((k, v)))
    local = serve_local.local_limits(actual, 400)
    local.setrlimit(resource.RLIMIT_NPROC, (256, 256))
    local.setrlimit(resource.RLIMIT_CPU, (9, 10))
    actual.setrlimit(resource.RLIMIT_NPROC, (256, 256))
    assert calls == [(resource.RLIMIT_NPROC, (656, 656)), (resource.RLIMIT_CPU, (9, 10)),
                     (resource.RLIMIT_NPROC, (256, 256))]
