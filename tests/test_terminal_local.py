"""Offline demo and sandbox lifecycle. No Docker daemon or model access."""
import json
import socket
import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

from birds import office_check, terminal, terminal_local as local

PRIVATE = "private-fixture-do-not-print"
CID = "b" * 64


@pytest.fixture(autouse=True)
def offline(monkeypatch, tmp_path):
    def forbidden(*args, **kwargs):
        pytest.fail("unexpected Docker, network or model access")

    monkeypatch.chdir(tmp_path)
    for name in ("HF_TOKEN", "BIRD_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(terminal, "_docker", forbidden)
    monkeypatch.setattr(terminal.standalone, "main", forbidden)
    monkeypatch.setattr(socket.socket, "connect", forbidden)


def test_demo_uses_saved_files_and_restores_project(monkeypatch, tmp_path, capsys):
    Path("sales.py").write_text(PRIVATE)
    Path("sales.xlsx").write_text(PRIVATE)
    Path("bird-output-example").mkdir()
    diff = Mock(wraps=terminal._diff)
    monkeypatch.setattr(terminal, "_diff", diff)
    seen = []
    check = office_check.main

    def observe(argv):
        book = Path(argv[0])
        assert book.is_file() and Path.cwd() != tmp_path
        seen.append((book.absolute(), check(argv)))
        return seen[-1][1]

    monkeypatch.setattr(office_check, "main", observe)
    assert local.demo([], True) == 0
    diff.assert_called_once_with(["bird-output-example"])
    assert [code for _, code in seen] == [1, 0]
    assert all(not file.parent.exists() for file, _ in seen)
    assert Path.cwd() == tmp_path
    assert {p.name for p in tmp_path.iterdir()} == {"sales.py", "sales.xlsx", "bird-output-example"}
    assert all(Path(name).read_text() == PRIVATE for name in ("sales.py", "sales.xlsx"))
    assert not list(Path("bird-output-example").iterdir())
    out, err = capsys.readouterr()
    assert not err and PRIVATE not in out and "\033" not in out
    assert "bird diff" in out and "bird check" in out and "bird doctor" in out
    assert "chart" in out and "modified" in out


@pytest.mark.parametrize("failure", ["diff", "office", "exception", "unsupported"])
def test_demo_failures_restore_the_project(monkeypatch, tmp_path, capsys, failure):
    seen = []

    def fail(_):
        seen.append(Path.cwd())
        print(PRIVATE, file=sys.stderr)
        print(PRIVATE)
        if failure == "exception":
            raise ValueError(PRIVATE)
        if failure == "unsupported":
            raise SystemExit(2)
        return 2

    if failure == "office":
        monkeypatch.setattr(office_check, "main", fail)
    else:
        monkeypatch.setattr(terminal, "_diff", fail)
    assert local.demo([], False) == 1
    assert Path.cwd() == tmp_path and not list(tmp_path.iterdir())
    assert len(seen) == 1 and not seen[0].exists()
    out, err = capsys.readouterr()
    assert PRIVATE not in out + err and "Demo stopped" in err
    assert "passed" not in out


def test_demo_rejects_extra_arguments_without_disclosing_them(capsys):
    with pytest.raises(SystemExit) as exc:
        local.demo([PRIVATE], True)
    assert exc.value.code == 2
    out, err = capsys.readouterr()
    assert not out and PRIVATE not in err


def test_sandbox_executes_real_probe_in_a_disposable_directory(monkeypatch, tmp_path, capsys):
    # Only the Docker transport is replaced. Run the exact import, test and export scripts.
    worker = tmp_path / "workspace"
    worker.mkdir()
    calls = []

    def transport(*args, stdin=None):
        calls.append(args[0])
        if args[0] == "run":
            assert "--pull=never" in args and "--network=none" in args and "--read-only" in args
            return CID.encode()
        if args[0] == "rm":
            assert args == ("rm", "-f", CID)
            return CID.encode()
        assert args[0] == "exec" and args[args.index("python3") - 1] == CID
        assert PRIVATE not in str(args) + str(stdin)
        cmd = [sys.executable, *args[args.index("python3") + 1:]]
        return subprocess.run(cmd, input=stdin, env={}, cwd=worker, timeout=10,
                              check=True, capture_output=True).stdout

    monkeypatch.setenv("HF_TOKEN", PRIVATE)
    monkeypatch.setattr(terminal, "_docker", transport)
    status, detail = local.sandbox()
    assert status == "ok" and "removed" in detail and PRIVATE not in detail
    assert not any(capsys.readouterr())
    assert (worker / "total.txt").read_bytes() == b"42"
    assert calls == ["run", "exec", "exec", "exec", "rm"]


@pytest.mark.parametrize("failed,cleanup,expected", [
    ("start", False, "failed"),
    ("import", False, "failed"),
    ("python", False, "failed"),
    ("export", False, "failed"),
    ("malformed", False, "failed"),
    ("wrong", False, "failed"),
    ("skipped", False, "failed"),
    ("python", True, "cleanup"),
    ("", True, "cleanup"),
])
def test_sandbox_failures_and_cleanup(monkeypatch, capsys, failed, cleanup, expected):
    calls = []
    files = []

    def docker(*args, stdin=None):
        calls.append(args[0])
        if args[0] == "run":
            if failed == "start":
                raise subprocess.TimeoutExpired(PRIVATE, 30)
            return CID.encode()
        if args[0] == "rm":
            if cleanup:
                raise OSError(PRIVATE)
            return CID.encode()
        if args[-1] == terminal._IMPORT:
            files.extend(json.loads(stdin))
            return b"0" if failed == "import" else b"2"
        if args[-1] == "probe.py":
            if failed == "python":
                raise subprocess.CalledProcessError(1, PRIVATE, stderr=PRIVATE)
            return b""
        assert args[-1] == terminal._COLLECT
        if failed == "export":
            raise subprocess.TimeoutExpired(PRIVATE, 30)
        if failed == "malformed":
            return PRIVATE.encode()
        total = ["total.txt", PRIVATE if failed == "wrong" else "NDI="]
        return json.dumps([[files[0], total, files[1]], int(failed == "skipped")]).encode()

    monkeypatch.setattr(terminal, "_docker", docker)
    status, detail = local.sandbox()
    assert status == expected and PRIVATE not in detail and not any(capsys.readouterr())
    assert calls.count("rm") == int(failed != "start")
    if cleanup:
        assert "not confirmed" in detail and "removed" not in detail
        assert ("Test failed" in detail) == bool(failed)
    if failed and failed != "start":
        assert "failed" in detail and calls[-1] == "rm"


def test_interrupted_probe_still_cleans_up(monkeypatch):
    docker = Mock(side_effect=[CID.encode(), KeyboardInterrupt(), CID.encode()])
    monkeypatch.setattr(terminal, "_docker", docker)
    with pytest.raises(KeyboardInterrupt):
        local.sandbox()
    assert docker.call_args.args == ("rm", "-f", CID)
