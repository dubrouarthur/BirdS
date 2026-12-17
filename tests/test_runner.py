"""Bird Runner (deploy/runner/runner.py) and its client (birds/harness/runner.py): the remote computer of
run_python. The service is started for real on a local port; nothing here needs a network."""

import contextlib
import errno
import importlib.util
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest

from birds.harness import runner
from birds.harness.config import Config, Context, python_on
from birds.harness.guard import ToolError
from birds.harness.tools.actions import run_python
from tests.fixtures.local_runner import TOKEN, local_runner
from tests.runner_workdir import runner_workdir

ROOT = Path(__file__).resolve().parents[1]


def test_runner_workdir_falls_back_on_read_only_mount(tmp_path, monkeypatch):
    create = tempfile.mkdtemp

    def make(*, prefix, dir=None):
        if dir == "/var/tmp":
            raise OSError(errno.EROFS, "read-only mount")
        return create(prefix=prefix, dir=dir)

    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    monkeypatch.setattr(tempfile, "mkdtemp", make)
    work = runner_workdir("bird-runner-check-")
    assert work.parent == tmp_path and work.name.startswith("bird-runner-check-")
    assert work.stat().st_mode & 0o777 == 0o711


def test_runner_workdir_does_not_hide_unrelated_errors(monkeypatch):
    def make(*, prefix, dir):
        assert dir == "/var/tmp"
        raise OSError(errno.ENOSPC, "disk full")

    monkeypatch.setattr(tempfile, "mkdtemp", make)
    with pytest.raises(OSError) as exc:
        runner_workdir()
    assert exc.value.errno == errno.ENOSPC


@pytest.mark.parametrize("when", ["startup", "setup", "close", "atelier"])
def test_local_runner_reaps_its_child_even_if_interrupted(monkeypatch, tmp_path, when):
    from tests.fixtures import local_runner as launcher

    class Factory:
        def mktemp(self, name):
            if name == "ws" and when == "setup":
                raise OSError(errno.ENOSPC, "workspace full")
            path = tmp_path / name
            path.mkdir()
            return path

    work = tmp_path / "runner"
    work.mkdir()
    children = []

    def record(*args, **kwargs):
        child = subprocess.Popen(*args, **kwargs)
        children.append(child)
        return child

    monkeypatch.setattr(launcher, "Popen", record)
    monkeypatch.setattr(launcher, "runner_workdir", lambda: work)
    try:
        if when == "startup":
            monkeypatch.setattr(httpx.Client, "get", lambda *args, **kwargs: httpx.Response(200, text="{"))
            with pytest.raises(json.JSONDecodeError), local_runner():
                pytest.fail("a malformed health reply was accepted")
        elif when == "atelier":
            from tests.test_atelier_service import _machine

            volume = tmp_path / "volume"
            volume.mkdir()
            marker = volume / "keep"
            marker.write_text("before restart")
            monkeypatch.setattr(httpx, "get", lambda *args, **kwargs: httpx.Response(200, text="{"))
            with pytest.raises(json.JSONDecodeError), _machine(volume):
                pytest.fail("a malformed health reply was accepted")
            assert marker.read_text() == "before restart"
        else:
            fixture = launcher.office_runner.__wrapped__(Factory())
            if when == "setup":
                with pytest.raises(OSError, match="workspace full"):
                    next(fixture)
            else:
                next(fixture)
                fixture.close()  # no normal second next() after the yield
        [child] = children
        assert child.returncode is not None  # wait() ran before returning control to the caller
        if when != "atelier":
            assert not work.exists()
    finally:
        for child in children:
            if child.poll() is None:
                child.kill()
            child.wait(timeout=5)


@pytest.fixture(scope="module")
def service():
    with local_runner(RUNNER_CONCURRENCY="2") as running:
        yield running


def _seed_as_session_user(module):
    """Started as root, the runner gives each session its own uid (production's configuration), while a test seeds
    the session's folder as root: hand those files to the session's user before each run, as an upload would. The
    tests then pass whoever runs them, and as root they exercise the per-session uids for real."""
    if os.geteuid() != 0 or not getattr(module, "PER_UID", False):
        return
    real = module.execute

    def execute(session, *args, **kwargs):
        folder = module.session_dir(session)
        ids = module.ids_for(folder)
        if ids:
            for path in folder.rglob("*"):
                with contextlib.suppress(OSError):
                    if path.lstat().st_uid == 0:
                        os.lchown(path, *ids)
        return real(session, *args, **kwargs)

    module.execute = execute


@pytest.fixture
def machine():
    """The real runner, in-process to control launch order and inject disk errors."""
    work = runner_workdir()
    try:
        spec = importlib.util.spec_from_file_location("bird_runner", ROOT / "deploy/runner/runner.py")
        module = importlib.util.module_from_spec(spec)
        with patch.dict(os.environ, {"PATH": os.environ.get("PATH", ""), "RUNNER_WORK": str(work)}, clear=True):
            spec.loader.exec_module(module)
        _seed_as_session_user(module)
        yield module
    finally:
        shutil.rmtree(work, ignore_errors=True)


@pytest.mark.parametrize("status", ["running", "done"])
@pytest.mark.parametrize("prefix", [b"", "�".encode(), b"\xff"])
def test_background_page_keeps_the_entire_next_character(machine, status, prefix):
    task = machine.BgTask(machine.ROOT, {}, "", 10)
    task.status = status
    task.buf.extend(prefix + b"a" * (machine.BG_PAGE - len(prefix) - 1) + "été".encode())
    first = task.view(0)
    assert first["next"] == machine.BG_PAGE - 1
    second = task.view(first["next"])
    assert first["text"] + second["text"] == task.buf.decode("utf-8", errors="replace")
    assert second["next"] == second["size"] == len(task.buf)


@pytest.mark.parametrize("end", ["done", "stopped", "timed_out"])
def test_background_page_waits_for_live_bytes_then_flushes_incomplete_tail(machine, end):
    task = machine.BgTask(machine.ROOT, {}, "", 10)
    task.base = 19
    task.buf.extend(b"ok\xf0\x9f")
    first = task.view(0)
    assert first["offset"] == 19 and first["next"] == 21 and first["text"] == "ok"
    assert task.view(21)["next"] == 21
    task.buf.extend(b"\x90\xa6\xff\xc3")
    task.status = end
    assert task.view(21, 0)["next"] == 21
    emoji = task.view(21, 1)
    assert emoji["text"] == "🐦" and emoji["next"] == 25
    invalid = task.view(25, 1)
    assert invalid["text"] == "�" and invalid["next"] == 26
    last = task.view(26)
    assert last["text"] == "�" and last["next"] == last["size"] == 27


def test_background_page_invalid_lead_does_not_consume_the_following_byte(machine):
    task = machine.BgTask(machine.ROOT, {}, "", 10)
    task.buf.extend(b"\xc3A")
    first = task.view(0, 1)
    assert first["text"] == "�" and first["next"] == 1
    assert task.view(first["next"], 1)["text"] == "A"


@pytest.mark.parametrize("command", [
    "Path('one').write_bytes(b'1'*54); Path('two').write_bytes(b'2'*54)",
    "Path('data/out').write_bytes(b'1'*100)",
    "Path('a/b').mkdir(parents=True); Path('a/b/new').write_bytes(b'2'*100)",
    "Path('data/source').write_bytes(b'3'*100)",
    "Path('data/source').write_bytes(b'4'*50); Path('out').write_bytes(b'5'*70)",
    "Path('data/source').unlink(); Path('out').write_bytes(b'6'*100)",
    "Path('data').rename('history'); Path('out').write_bytes(b'6'*100)",
    "Path('data/source').unlink(); Path('data').rmdir(); Path('out').write_bytes(b'6'*100)",
    "Path('notes').write_bytes(b'7'*100); raise SystemExit(7)",
])
def test_quota_recovery_protects_file_contents_and_permissions(machine, command):
    machine.SESSION_BYTES = 100
    root = machine.session_dir("tidy")
    (root / "data").mkdir()
    initial = {"data/source": b"\0\xff\x80\x01", "notes": b"abc", ".hidden": b"x"}
    for name, content in initial.items():
        (root / name).write_bytes(content)
    (root / "data/source").chmod(0o750)
    result = machine.execute("tidy", "python", "from pathlib import Path\n" + command, 10)
    assert result["error"] == "session_full"
    assert result["exit_code"] == (7 if "SystemExit" in command else 0)
    assert machine._size(root) <= 100
    for name, content in initial.items():
        assert (root / name).read_bytes() == content
    assert (root / "data/source").stat().st_mode & 0o777 == 0o750
    assert machine.execute("tidy", "python", "print(42)", 10)["ok"]
    assert list(machine.ROOT.iterdir()) == [root]


def test_quota_recovery_keeps_acknowledged_parallel_edit(machine):
    machine.SESSION_BYTES = 100
    root = machine.session_dir("overlap")
    for i in range(machine.LIST_TOP + 1):
        (root / str(i)).touch()
    (root / "notes").write_bytes(b"draft")
    (root / "data").mkdir()
    def update(*_):
        out = machine.execute("overlap", "python", "open('notes','w').write('approved'); open('data/a','w').write('B')", 10)
        assert out["ok"] and out["exit_code"] == 0
        (root / "go").touch()
    code = ("import time, os\nprint('ready')\nwhile not os.path.exists('go'): time.sleep(.02)\n"
            "open('notes','wb').write(b'z'*150); open('data/a','w').write('wrong')")
    assert machine.execute("overlap", "python", code, 10, on_chunk=update)["error"] == "session_full"
    assert (root / "notes").read_bytes() == b"approved"
    assert (root / "data/a").read_text() == "B"


@pytest.mark.parametrize("limit", [100, 9])
def test_quota_recovery_keeps_only_acknowledged_move_targets(machine, limit):
    machine.SESSION_BYTES = limit
    root = machine.session_dir("moves")
    (root / "data").mkdir()
    (root / "data/.bin").write_bytes(b"\0\xff\x80\x01")
    (root / "data/.bin").chmod(0o750)
    (root / "notes").write_bytes(b"draft")

    def move(*_):
        for command in ("Path('notes').rename('done'); Path('data').rename('archive')", "Path('done').rename('final')"):
            out = machine.execute("moves", "python", "from pathlib import Path\n" + command, 10)
            assert out["ok"] and out["exit_code"] == 0, out
        (root / "go").touch()

    code = (
        "import time, os\nprint('ready')\nwhile not os.path.exists('go'): time.sleep(.02)\n"
        "open('final','wb').write(b'x'*101); open('archive/.bin','wb').close()"
    )
    assert machine.execute("moves", "python", code, 10, on_chunk=move)["error"] == "session_full"
    assert not any((root / path).exists() for path in ("data", "notes", "done"))
    assert (root / "final").read_bytes() == b"draft"
    assert (root / "archive/.bin").read_bytes() == b"\0\xff\x80\x01"
    assert (root / "archive/.bin").stat().st_mode & 0o777 == 0o750
    assert machine._size(root) == 9


@pytest.mark.parametrize("change", ["copy", "edited", "hardlink", "inflight"])
def test_quota_recovery_preserves_original_when_move_is_uncertain(machine, change):
    machine.SESSION_BYTES = 100
    root = machine.session_dir("uncertain")
    old, new = root / "before", root / "after"
    old.write_bytes(b"prior")
    if change == "hardlink":
        os.link(old, root / "alias")
    checkpoint = machine._Checkpoint(root)
    try:
        checkpoint.capture()
        initial = old.stat()
        if change == "inflight":
            old.write_bytes(b"other")
        before = {path: machine._identity(info) for path, _, _, info in machine._project_files(root)}
        if change == "copy":
            shutil.copy2(old, new)
            old.unlink()
        else:
            old.rename(new)
        if change == "edited":
            new.write_bytes(b"other")
            os.utime(new, ns=(initial.st_atime_ns, initial.st_mtime_ns))
        checkpoint.confirm(before, checkpoint.upload_id)
        (root / "export").write_bytes(b"x" * 101)
        checkpoint.restore()
        assert old.read_bytes() == b"prior"
        assert new.read_bytes() == (b"other" if change in ("edited", "inflight") else b"prior")
    finally:
        checkpoint.archive.close()


def test_quota_recovery_rejects_an_incomplete_move_without_changing_the_archive(machine, monkeypatch):
    machine.SESSION_BYTES = 5
    root = machine.session_dir("incomplete")
    (root / "file").write_bytes(b"prior")
    checkpoint = machine._Checkpoint(root)
    try:
        checkpoint.capture()
        before = {path: item.identity for path, item in checkpoint.files.items()}
        (root / "file").rename(root / "moved")
        with monkeypatch.context() as patcher:
            pread = machine.os.pread
            patcher.setattr(
                machine.os, "pread", lambda fd, n, pos: b"" if fd == checkpoint.archive.fileno() else pread(fd, n, pos)
            )
            with pytest.raises(OSError, match="cannot be confirmed"):
                checkpoint.confirm(before, checkpoint.upload_id)
        assert set(checkpoint.files) == {"file"} and checkpoint.size == 5
        (root / "export").write_bytes(b"x" * 100)
        checkpoint.restore()
        assert (root / "file").read_bytes() == b"prior"
    finally:
        checkpoint.archive.close()


@pytest.mark.parametrize("when", ["earlier", "later", "directory"])
def test_quota_recovery_distinguishes_a_move_from_reuse_of_its_name(machine, monkeypatch, when):
    machine.SESSION_BYTES = 100
    root = machine.session_dir("reuse-name")
    (root / "a").write_bytes(b"first")
    launch = machine.subprocess.Popen

    def overlap(*args, **kwargs):
        monkeypatch.setattr(machine.subprocess, "Popen", launch)
        if when == "earlier":
            assert machine.put_file("reuse-name", "a", b"first")["ok"]

        def upload(*_):
            # An identical upload was acknowledged at the old path after the move.
            assert machine.put_file("reuse-name", "a", b"first")["ok"]
            (root / "a").unlink()

        code = "from pathlib import Path\nPath('a').rename('b')\nprint('done')"
        if when == "directory":
            code += "\nPath('a').mkdir(); Path('a/sub').write_bytes(b'new')"
        saved = machine.execute("reuse-name", "python", code, 10, on_chunk=upload if when == "later" else None)
        assert saved["ok"] and saved["exit_code"] == 0
        return launch(*args, **kwargs)

    monkeypatch.setattr(machine.subprocess, "Popen", overlap)
    result = machine.execute("reuse-name", "python", "open('out','wb').write(b'x'*101)", 10)
    assert result["error"] == "session_full"
    assert (root / "b").read_bytes() == b"first"
    if when == "directory":
        assert (root / "a/sub").read_bytes() == b"new"
    elif when == "later":
        assert (root / "a").read_bytes() == b"first"
    else:
        assert not (root / "a").exists()


def test_quota_recovery_after_lost_stream(machine):
    machine.SESSION_BYTES = 100
    root = machine.session_dir("stream")
    (root / "draft").write_bytes(b"kept")
    def broken(*_):
        raise ConnectionError()
    out = machine.execute("stream", "python", "open('draft','wb').write(b'x'*101); print('written')", 10, on_chunk=broken)
    assert out["error"] == "session_full"
    assert (root / "draft").read_bytes() == b"kept"


def test_quota_recovery_unavailable_before_launch(machine, monkeypatch):
    root = machine.session_dir("disk")
    (root / "draft").write_bytes(b"kept")
    def fail(*_):
        raise OSError(errno.ENOSPC, "disk full")
    monkeypatch.setattr(machine, "_copy_bytes", fail)
    assert machine.execute("disk", "python", "open('draft','w').close()", 10)["error"] == "checkpoint_failed"
    assert (root / "draft").read_bytes() == b"kept"


def test_quota_recovery_retry_does_not_replay_commands(machine, monkeypatch):
    machine.SESSION_BYTES = 100
    root = machine.session_dir("retry")
    (root / "notes").write_bytes(b"kept")
    command = "open('notes','wb').write(b'X'*101); open('runs','a').write('1')"
    with monkeypatch.context() as patcher:
        def fail(*_):
            raise OSError(errno.ENOSPC, "disk full")
        patcher.setattr(machine.os, "fsync", fail)
        assert machine.execute("retry", "python", command, 10)["error"] == "recovery_pending"
        assert machine.execute("retry", "python", command, 10)["error"] == "recovery_pending"
        assert machine.put_file("retry", "more", b"x")["error"] == "recovery_pending"
    assert machine.put_file("retry", "more", b"x")["ok"]
    assert (root / "notes").read_bytes() == b"kept"
    assert (root / "runs").read_bytes() == b"1"
    assert "recovery" not in machine.usage(root.name)


def test_quota_recovery_skips_replaced_parent_and_restores_other_files(machine):
    machine.SESSION_BYTES = 100
    root = machine.session_dir("links")
    (root / "data").mkdir()
    (root / "data/one").write_bytes(b"safe")
    (root / "two").write_bytes(b"kept")
    code = ("from pathlib import Path\nPath('data').rename('save'); Path('other').mkdir(); "
            "Path('data').symlink_to('other'); Path('two').write_bytes(b'x'*150)")
    assert machine.execute("links", "python", code, 10)["error"] == "recovery_pending"
    assert not (root / "other/one").exists()
    assert (root / "two").read_bytes() == b"kept"
    (root / "data").unlink()
    assert machine.execute("links", "python", "pass", 10)["ok"]
    assert (root / "data/one").read_bytes() == b"safe"


def test_quota_recovery_rechecks_private_archive_across_runs(machine, monkeypatch):
    machine.SESSION_BYTES = 1000
    root = machine.session_dir("reuse")
    (root / "node_modules").mkdir()
    for i in range(260):
        (root / "node_modules" / str(i)).write_bytes(b"x")
    script = "open('node_modules/42','w').write('y'); open('new','w').write('1')"
    assert machine.execute("reuse", "python", script, 10)["ok"]
    assert machine.put_file("reuse", "new", b"2")["ok"]
    changed = []
    copy = machine._copy_bytes
    def count(*args):
        changed.append(args[-1])
        copy(*args)
    monkeypatch.setattr(machine, "_copy_bytes", count)
    assert machine.execute("reuse", "python", "pass", 10)["ok"]
    assert changed == [1, 1]
    script = "open('node_modules/42','w').write('z'*1000); open('new','w').close()"
    assert machine.execute("reuse", "python", script, 10)["error"] == "session_full"
    assert (root / "node_modules/42").read_text() == "y"
    assert (root / "new").read_bytes() == b"2"
    assert root not in machine._WARM


def test_quota_recovery_session_expiry_skips_busy_projects(machine):
    root = machine.session_dir("busy")
    state = machine.usage(root.name)
    for key in ("running", "bg"):
        state[key] = 1
        machine._expire_sessions(time.time() + 2 * machine.SESSION_TTL)
        assert root.exists() and machine.usage(root.name) is state
        state[key] = 0
    with state["uploads"]:
        machine._expire_sessions(time.time() + 2 * machine.SESSION_TTL)
        assert root.exists()
    machine._expire_sessions(time.time() + 2 * machine.SESSION_TTL)
    assert not root.exists()


def test_quota_after_upload_and_command_rewrite_uses_the_acknowledged_bytes(machine, monkeypatch):
    machine.SESSION_BYTES = 100
    folder = machine.session_dir("live")
    (folder / "data.bin").write_bytes(b"old")
    launch = machine.subprocess.Popen

    def upload(*args, **kwargs):
        for i in range(24):
            assert machine.put_file("live", "data.bin", bytes([i])*16)["ok"]
        assert machine.put_file("live", "notes", b"abc")["ok"]
        return launch(*args, **kwargs)

    monkeypatch.setattr(machine.subprocess, "Popen", upload)
    out = machine.execute("live", "python", "open('data.bin','wb').write(b'x'*99)", 10)
    assert out["error"] == "session_full"
    assert (folder / "data.bin").read_bytes() == bytes([23])*16
    assert (folder / "notes").read_bytes() == b"abc"


def test_quota_recovery_does_not_need_a_complete_visible_listing(machine, monkeypatch):
    monkeypatch.setattr(machine, "WALK_FILES", 2)
    machine.SESSION_BYTES = 100
    root = machine.session_dir("many")
    for i in range(10):
        (root / str(i)).write_bytes(b"a")
    assert machine.execute("many", "python", "open('out','wb').write(b'x'*96)", 10)["error"] == "session_full"
    assert machine._size(root) == 10
    assert all((root / str(i)).read_bytes() == b"a" for i in range(10))


@pytest.mark.parametrize("overflow", [False, True])
@pytest.mark.parametrize("filename", ["out.csv", "Bilan d’avril – été.csv", "資料.xlsx", ".result"])
def test_existing_work_survives_a_single_large_export(machine, overflow, filename):
    machine.SESSION_BYTES = 100
    folder = machine.session_dir("report")
    (folder / "notes.txt").write_bytes(b"abc")
    (folder / ".state").write_bytes(b"1234")
    amount = 94 if overflow else 93
    code = f"open({filename!r}, 'wb').write(b'a' * {amount})"
    result = machine.execute("report", "python", code, 10)
    assert result.get("error") == ("session_full" if overflow else None)
    assert (folder / "notes.txt").read_bytes() == b"abc"
    assert (folder / ".state").read_bytes() == b"1234"
    assert (folder / filename).exists() is not overflow
    assert machine._size(folder) <= machine.SESSION_BYTES
    assert machine.execute("report", "python", "print(42)", 10)["stdout"].strip() == "42"


@pytest.mark.parametrize("initial, replacement, export", [(0, 10, 90), (8, 10, 89), (15, 10, 88)])
def test_export_does_not_erase_a_concurrent_upload(machine, monkeypatch, initial, replacement, export):
    machine.SESSION_BYTES = 100
    folder = machine.session_dir("report")
    (folder / "notes.txt").write_bytes(b"abc")
    if initial:
        (folder / "upload.csv").write_bytes(b"a" * initial)
    launch = machine.subprocess.Popen

    def upload(*args, **kwargs):
        assert machine.put_file("report", "upload.csv", b"b" * replacement)["ok"]
        return launch(*args, **kwargs)

    monkeypatch.setattr(machine.subprocess, "Popen", upload)
    code = f"open('out.csv', 'wb').write(b'a' * {export})"
    result = machine.execute("report", "python", code, 10)
    assert result["error"] == "session_full"
    assert (folder / "notes.txt").read_bytes() == b"abc"
    assert (folder / "upload.csv").read_bytes() == b"b" * replacement
    assert not (folder / "out.csv").exists()


@pytest.mark.parametrize("finish_first", ["report", "receipt"])
def test_shared_quota_incident_keeps_the_receipt_in_both_orders(machine, monkeypatch, finish_first):
    machine.SESSION_BYTES = 100
    folder = machine.session_dir("report")
    (folder / "notes.txt").write_bytes(b"abc")
    ready = threading.Event()
    done = threading.Event()
    first = threading.Event()
    launch = subprocess.Popen

    def interleave(*args, **kwargs):
        proc = launch(*args, **kwargs)
        communicate = proc.communicate

        def wait(**options):
            out, err = communicate(**options)
            who = out.decode().strip()
            if who == "report":
                ready.set()
                assert done.wait(10)
            else:
                done.set()
            if who != finish_first:
                assert first.wait(10)
            return out, err

        proc.communicate = wait
        return proc

    monkeypatch.setattr(machine.subprocess, "Popen", interleave)
    with ThreadPoolExecutor(max_workers=2) as pool:
        report = pool.submit(machine.execute, "report", "python", "open('out.csv', 'wb').write(b'a'); print('report')", 10)
        assert ready.wait(10)
        receipt = pool.submit(machine.execute, "report", "python",
                              "open('receipt.txt','w').write('ok'); open('out.csv','ab').write(b'a'*99); print('receipt')", 10)
        earliest, latest = (report, receipt) if finish_first == "report" else (receipt, report)
        one = earliest.result(15)
        first.set()
        two = latest.result(15)
    for result in (one, two):
        assert result["error"] == "session_full" and result["exit_code"] == 0
        assert "session" in result["message"] and "retry" in result["message"]
    assert (folder / "notes.txt").read_bytes() == b"abc"
    assert (folder / "receipt.txt").read_bytes() == b"ok"
    assert not (folder / "out.csv").exists()
    assert machine.execute("report", "python", "print(42)", 10)["ok"]


def test_two_python_runs_of_one_session_each_execute_their_own_source(machine, monkeypatch):
    # Hold the first launch until the second has also prepared its program. No sleeps or race on disk speed.
    launch = subprocess.Popen
    prepared = threading.Event()
    both = threading.Barrier(2, timeout=10)

    def together(*args, **kwargs):
        prepared.set()
        both.wait()
        return launch(*args, **kwargs)

    chunks = []
    monkeypatch.setattr(machine.subprocess, "Popen", together)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(machine.execute, "club", "python", "print(5 + 6)", 10)
        assert prepared.wait(10)
        second = pool.submit(machine.execute, "club", "python", "print(6 * 7)", 10, lambda _, text: chunks.append(text))
        a, b = first.result(), second.result()
    assert a["exit_code"] == b["exit_code"] == 0
    assert (a["stdout"], b["stdout"], "".join(chunks)) == ("11\n", "42\n", "42\n")
    assert not list(machine.session_dir("club").iterdir())


def test_python_source_keeps_its_name_and_trace_without_leaving_a_file(machine):
    # Longer than a single process argument on Linux, still below the request limit.
    code = "#" + "x" * 140_000 + "\nimport sys\nprint(__file__, sys.argv, repr(sys.stdin.read()))\nraise ValueError('été')"
    result = machine.execute("script", "python", code, 10)
    assert result["stdout"].strip() == ".bird_run.py ['.bird_run.py'] ''"
    assert 'File ".bird_run.py", line 4' in result["stderr"] and "raise ValueError('été')" in result["stderr"]
    assert not list(machine.session_dir("script").iterdir())
    assert machine.execute("script", "python", "import time; time.sleep(10)", 1)["timed_out"]
    assert not list(machine.session_dir("script").iterdir())


def cfg_for(url, tmp_path, **kw) -> Config:
    return Config(workspace=tmp_path, audit_file=None, runner_url=url, runner_token=TOKEN, **kw)


def post(url, body, token=TOKEN):
    return httpx.post(url + "/v1/exec", json=body, headers={"Authorization": f"Bearer {token}"}, timeout=30)


def test_refuses_to_start_without_a_real_token():
    p = subprocess.run([sys.executable, "-I", str(ROOT / "deploy/runner/runner.py")], capture_output=True, text=True,
                       env={"PATH": os.environ.get("PATH", ""), "RUNNER_TOKEN": "short"}, timeout=20)  # fmt: skip
    assert p.returncode != 0 and "RUNNER_TOKEN" in p.stderr


def test_health_says_what_is_true(service):
    url, _ = service
    h = httpx.get(url + "/healthz", timeout=5).json()
    assert h["ok"] and h["network"] in ("isolated", "open") and h["user"] in ("per_session", "sandbox", "same")


@pytest.mark.skipif(sys.platform != "linux", reason="Linux reserves all of 127/8 for loopback")
def test_local_runner_does_not_listen_on_all_interfaces(service):
    url, _ = service
    # A wildcard listener would occupy this loopback address as well. No traffic leaves the machine.
    with socket.socket() as other:
        other.bind(("127.0.0.2", httpx.URL(url).port))


def test_token_is_required(service):
    url, _ = service
    assert post(url, {"session": "a", "code": "print(1)"}, token="nope").status_code == 401
    assert httpx.post(url + "/v1/exec", json={"session": "a", "code": "print(1)"}, timeout=5).status_code == 401
    assert post(url, {"session": "a", "code": "print(1)"}, token=TOKEN + "x").status_code == 401


def test_runs_python_and_shell_and_keeps_the_session_folder(service):
    url, _ = service
    r = post(url, {"session": "s1", "code": "open('note.txt','w').write('bonjour')\nprint(6*7)"}).json()
    assert r["ok"] and r["exit_code"] == 0 and r["stdout"].strip() == "42"
    assert {"name": "note.txt", "bytes": 7, "changed": True} in r["files"]
    r = post(url, {"session": "s1", "kind": "shell", "code": "cat note.txt"}).json()
    assert r["stdout"] == "bonjour"
    r = post(url, {"session": "s2", "kind": "shell", "code": "ls"}).json()  # another session: another folder
    assert r["stdout"] == "" and r["files"] == []


def test_child_environment_holds_no_secret(service):
    url, _ = service
    r = post(url, {"session": "env", "code": "import os, json; print(json.dumps(dict(os.environ)))"}).json()
    env = json.loads(r["stdout"])
    assert TOKEN not in json.dumps(env) and "RUNNER_TOKEN" not in env
    assert set(env) <= {"PATH", "LANG", "HOME", "TMPDIR", "PWD", "PYTHONDONTWRITEBYTECODE", "MPLBACKEND", "PYTHONIOENCODING",
                        "LC_CTYPE", "PYTHONUSERBASE", "NPM_CONFIG_PREFIX", "NPM_CONFIG_CACHE"}  # fmt: skip
    # v5: what a session installs stays in its own folder (pip --user, npm -g, npm's cache)
    assert all(env[k].startswith(env["HOME"]) for k in ("PYTHONUSERBASE", "NPM_CONFIG_PREFIX", "NPM_CONFIG_CACHE"))
    assert not any("proxy" in k.lower() for k in env)  # the gate to the registries is off unless the operator opens it


def test_deadline_kills_the_whole_group(service):
    url, _ = service
    t = time.time()
    r = post(url, {"session": "slow", "kind": "shell", "code": "sleep 30 & sleep 30", "timeout": 1}).json()
    assert r["timed_out"] and time.time() - t < 8


def test_errors_and_limits(service):
    url, _ = service
    r = post(url, {"session": "e", "code": "raise SystemExit(3)"}).json()
    assert r["exit_code"] == 3
    r = post(url, {"session": "e", "code": "print('x' * 500000)"}).json()
    assert r["truncated"] and len(r["stdout"]) < 70000
    assert post(url, {"session": "e", "kind": "ruby", "code": "1"}).status_code == 400
    assert post(url, {"session": "", "code": "1"}).status_code == 400
    assert post(url, {"code": "1"}).status_code == 400
    assert post(url, {"session": "e", "code": "x" * 300000}).status_code == 413
    assert httpx.get(url + "/v1/exec", timeout=5).status_code == 404


def test_no_network_when_isolated(service):
    url, _ = service
    if httpx.get(url + "/healthz", timeout=5).json()["network"] != "isolated":
        pytest.skip("this kernel does not let the runner cut the network: the service says « open »")
    code = "import socket\ntry:\n    socket.create_connection(('1.1.1.1', 80), 2); print('NET')\nexcept OSError: print('none')"
    assert post(url, {"session": "net", "code": code}).json()["stdout"].strip() == "none"


def test_session_folder_name_hides_the_session(service):
    url, work = service
    post(url, {"session": "conversation-secret-42", "code": "print(1)"})
    assert all("conversation-secret-42" not in p.name for p in work.iterdir())


# ---------------------------------------------------------------- the harness side


def test_run_python_goes_to_the_runner(service, tmp_path):
    url, _ = service
    cfg = cfg_for(url, tmp_path, cache_salt="conv-1")
    assert python_on(cfg) and not cfg.allow_python
    ctx = Context(config=cfg, http=None)
    assert run_python({"code": "import statistics; print(statistics.mean([1, 2, 3, 6]))"}, ctx) == "3"
    assert ctx.step_info["runner"]["remote"] is True
    card = ctx.step_info["widget"]
    assert card["type"] == "terminal" and card["stdout"] == "3" and card["exit_code"] == 0 and not card["cut"]
    assert card["code"].startswith("import statistics") and isinstance(card["ms"], int) and card["files"] == []
    run_python({"code": "open('data.csv', 'w').write('a,b\\n1,2\\n')"}, ctx)
    assert ctx.files == ["bird_out/runner/data.csv"]
    # a later step of the same conversation finds the file (and does not hand it over a second time)
    assert run_python({"code": "print(open('data.csv').read().splitlines()[1])"}, Context(config=cfg, http=None)) == "1,2"
    # another conversation does not
    other = cfg_for(url, tmp_path, cache_salt="conv-2")
    assert "No such file" in run_python({"code": "print(open('data.csv').read())"}, Context(config=other, http=None))


def test_run_python_reports_failures_as_tool_errors(service, tmp_path):
    url, _ = service
    ctx = Context(config=cfg_for(url, tmp_path, python_wall_s=1.0), http=None)
    with pytest.raises(ToolError, match="stopped"):
        run_python({"code": "import time; time.sleep(20)"}, ctx)
    out = run_python({"code": "1/0"}, ctx)
    assert "[exit code 1]" in out and "ZeroDivisionError" in out
    bad = Config(workspace=tmp_path, audit_file=None, runner_url=url, runner_token="wrong-token-wrong-token-wrong")
    with pytest.raises(ToolError, match="refused"):
        run_python({"code": "print(1)"}, Context(config=bad, http=None))
    gone = Config(workspace=tmp_path, audit_file=None, runner_url="http://127.0.0.1:9", runner_token=TOKEN)
    with pytest.raises(ToolError, match="did not answer"):
        run_python({"code": "print(1)"}, Context(config=gone, http=None))


def test_error_messages_never_carry_the_token(service, tmp_path):
    gone = Config(workspace=tmp_path, audit_file=None, runner_url="http://127.0.0.1:9", runner_token=TOKEN)
    with pytest.raises(runner.RunnerError) as e:
        runner.execute(gone, "print(1)")
    assert TOKEN not in str(e.value) and TOKEN not in repr(gone)


def test_without_a_runner_the_tool_stays_off(tmp_path):
    cfg = Config(workspace=tmp_path, audit_file=None)
    assert not python_on(cfg)
    with pytest.raises(ToolError, match="not enabled"):
        run_python({"code": "print(1)"}, Context(config=cfg, http=None))
    assert not python_on(Config(workspace=tmp_path, audit_file=None, runner_url="https://r.example"))  # no token


def test_settings_accept_only_https_or_this_machine():
    from birds.web.settings import _runner_url

    assert _runner_url("https://runner.example.app/") == "https://runner.example.app"
    assert _runner_url("http://127.0.0.1:8080") == "http://127.0.0.1:8080"
    assert _runner_url("http://runner.example.app") is None  # the token would travel in clear
    assert _runner_url("ftp://x") is None and _runner_url("") is None and _runner_url(None) is None


def test_the_agent_offers_the_tool_only_with_a_runner(tmp_path):
    from birds.harness import Agent
    from birds.harness.template import TemplateTokenizer

    class Llm:
        def generate(self, prompt, max_tokens=64, temperature=0.0, stop=None):
            return ""

    def names(cfg):
        return {t["function"]["name"] for t in Agent(Llm(), TemplateTokenizer(), cfg).tools}

    assert "run_python" not in names(Config(workspace=tmp_path, audit_file=None))
    assert "run_python" in names(Config(workspace=tmp_path, audit_file=None, runner_url="https://r.example",
                                        runner_token=TOKEN))  # fmt: skip


def test_terminal_card_keeps_the_end_of_a_long_output_and_fits_the_history(service, tmp_path):
    import json
    from types import SimpleNamespace

    from birds.harness.tools.actions import TERMINAL_OUT
    from birds.web.widgets import MAX_WIDGET_BYTES, build_widgets

    url, _ = service
    ctx = Context(config=cfg_for(url, tmp_path, cache_salt="conv-card"), http=None)
    out = run_python({"code": "open('r.txt', 'w').write('x')\nfor i in range(3000): print('ligne', i)\nimport sys; sys.exit(3)"}, ctx)
    card = ctx.step_info["widget"]
    assert "[exit code 3]" in out and card["exit_code"] == 3 and card["cut"] and card["files"] == ["r.txt"]
    assert card["stdout"].endswith("ligne 2999") and len(card["stdout"]) <= TERMINAL_OUT
    assert len(json.dumps(card, ensure_ascii=False).encode()) <= MAX_WIDGET_BYTES
    from datetime import datetime

    step = SimpleNamespace(tool="run_python", error=None, info={"widget": card})
    shown = build_widgets([step], "calcule", "fr", datetime(2026, 12, 9, 12, 0), b"k" * 32)
    assert [w["type"] for w in shown] == ["terminal"]
    # a failed step (tool error) never leaves a card
    step.error = "boom"
    assert build_widgets([step], "calcule", "fr", datetime(2026, 12, 9, 12, 0), b"k" * 32) == []


def files_post(url, route, body, token=TOKEN):
    return httpx.post(url + route, json=body, headers={"Authorization": f"Bearer {token}"}, timeout=30)


@pytest.mark.parametrize("at", ["first_write", "partial_write", "fsync", "replace"])
def test_failed_upload_preserves_the_previous_version(machine, monkeypatch, at):
    assert machine.put_file("edit", "note.txt", b"original")["ok"]
    folder = machine.session_dir("edit")
    write = os.write

    def fail(*args, **kwargs):
        if at == "partial_write" and len(args[1]) == 8:
            return write(args[0], args[1][:4])
        raise OSError(errno.ENOSPC, "disk full")

    with monkeypatch.context() as m:
        m.setattr(machine.os, at if at in ("fsync", "replace") else "write", fail)
        with pytest.raises(OSError, match="disk full"):
            machine.put_file("edit", "note.txt", b"revision")
    assert (folder / "note.txt").read_bytes() == b"original"
    assert list(folder.iterdir()) == [folder / "note.txt"]
    assert list(machine.ROOT.iterdir()) == [folder]


def test_in_flight_replacement_never_looks_like_a_quota_overrun(machine, monkeypatch):
    # A concurrent command checks the folder size before returning and removes an oversized session.
    machine.SESSION_BYTES = 8
    assert machine.put_file("edit", "note.txt", b"original")["ok"]
    d = machine.session_dir("edit")
    replace = os.replace

    def publish(*args, **kwargs):
        assert machine._size(d) == 8
        assert (d / "note.txt").read_bytes() == b"original"
        replace(*args, **kwargs)

    monkeypatch.setattr(machine.os, "replace", publish)
    assert machine.put_file("edit", "note.txt", b"revision")["ok"]
    assert (d / "note.txt").read_bytes() == b"revision"
    assert list(machine.ROOT.iterdir()) == [d]


def test_replacing_a_link_charges_its_nested_namesake_but_never_follows_it(machine):
    machine.SESSION_BYTES = 9
    d = machine.session_dir("edit")
    (d / "folder").mkdir()
    nested = d / "folder/note.txt"
    nested.write_bytes(b"x")
    (d / "note.txt").symlink_to("folder/note.txt")
    assert machine.put_file("edit", "note.txt", b"123456789")["error"] == "session_full"
    assert machine.put_file("edit", "note.txt", b"12345678")["ok"]
    assert nested.read_bytes() == b"x" and not (d / "note.txt").is_symlink()


def test_upload_charges_only_the_replacement_and_preserves_a_full_folder(machine):
    machine.SESSION_BYTES = 10
    assert machine.put_file("edit", "a.txt", b"12345678")["ok"]
    assert machine.put_file("edit", "b.txt", b"99")["ok"]
    assert machine.put_file("edit", "a.txt", b"abcd")["ok"]
    assert machine.put_file("edit", "a.txt", b"abcdefgh")["ok"]
    assert machine.put_file("edit", "a.txt", b"abcdefghi")["error"] == "session_full"
    d = machine.session_dir("edit")
    assert (d / "a.txt").read_bytes() == b"abcdefgh" and (d / "b.txt").read_bytes() == b"99"
    (d / "notes").mkdir()
    assert machine.put_file("edit", "notes", b"")["error"] == "bad_request"
    assert (d / "notes").is_dir()


def test_files_go_in_and_come_back(service):
    import base64

    url, _ = service
    data = base64.b64encode(b"a,b\n1,2\n").decode()
    assert files_post(url, "/v1/files", {"session": "f1", "name": "t.csv", "data": data}).json() == {
        "ok": True, "name": "t.csv", "bytes": 8}  # fmt: skip
    r = post(url, {"session": "f1", "code": "open('out.txt','w').write(open('t.csv').read().upper())"}).json()
    assert {"name": "out.txt", "bytes": 8, "changed": True} in r["files"]
    assert {"name": "t.csv", "bytes": 8, "changed": False} in r["files"]
    got = files_post(url, "/v1/file", {"session": "f1", "name": "out.txt"}).json()
    assert base64.b64decode(got["data"]) == b"A,B\n1,2\n"
    assert files_post(url, "/v1/file", {"session": "other", "name": "out.txt"}).status_code == 404
    assert files_post(url, "/v1/files", {"session": "f1", "name": "t.csv", "data": data}, token="x" * 30).status_code == 401


@pytest.mark.parametrize("name", ["../x", "a/b.txt", ".hidden", "", "..", "x\x00y", "a" * 130, "/etc/passwd"])
def test_file_names_are_plain(service, name):
    url, _ = service
    assert files_post(url, "/v1/files", {"session": "f2", "name": name, "data": "aGk="}).status_code == 400
    assert files_post(url, "/v1/file", {"session": "f2", "name": name}).status_code == 400


def test_the_service_never_follows_a_link_left_by_the_code(service, tmp_path):
    url, _ = service
    victim = tmp_path / "victim.txt"
    victim.write_text("intact")
    code = (f"import os\nfor n in ('.bird_run.py', 'up.txt', 'leak.txt'):\n"
            f"    os.path.lexists(n) and os.unlink(n)\n    os.symlink({str(victim)!r}, n)")  # fmt: skip
    post(url, {"session": "f3", "code": code})
    # the next run writes its script, an upload writes a file, a read opens one: none goes through the link
    assert post(url, {"session": "f3", "code": "print('ok')"}).json()["stdout"].strip() == "ok"
    assert files_post(url, "/v1/files", {"session": "f3", "name": "up.txt", "data": "cGlyYXRl"}).json()["ok"]
    assert files_post(url, "/v1/file", {"session": "f3", "name": "leak.txt"}).status_code == 404
    assert victim.read_text() == "intact"


def test_sessions_do_not_see_each_other(service):
    url, work = service
    if httpx.get(url + "/healthz").json()["sessions"] != "separated":
        pytest.skip("this kernel does not let the runner separate sessions")
    post(url, {"session": "s-one", "code": "open('secret.txt','w').write('s1')"})
    code = ("import os, subprocess\nroot = os.path.dirname(os.getcwd())\nprint(len(os.listdir(root)))\n"
            "subprocess.run(['umount', '-l', root], capture_output=True)\nprint(len(os.listdir(root)))\n"
            "print(len([p for p in os.listdir('/proc') if p.isdigit()]) < 8)")  # fmt: skip
    out = post(url, {"session": "s-two", "code": code}).json()["stdout"].split()
    assert out == ["1", "1", "True"]  # its own folder only, even after trying to lift the cover; its own processes only


def test_strict_mode_refuses_to_run_without_isolation():
    # No unshare on this PATH, so isolation cannot be enabled.
    with local_runner(PATH="/nonexistent", RUNNER_STRICT="1") as (url, _):
        health = httpx.get(url + "/healthz", timeout=1).json()
        assert health["network"] == "open" and health["ready"] is False
        r = post(url, {"session": "x", "code": "print(1)"})
        assert r.status_code == 503 and r.json()["error"] == "not_isolated"


def test_attachments_reach_the_run_and_results_come_back_as_downloads(service, tmp_path):
    url, _ = service
    (tmp_path / "ventes.csv").write_text("region,ca\nA,10\nB,32\n")
    cfg = cfg_for(url, tmp_path, cache_salt="conv-files")
    ctx = Context(config=cfg, http=None)
    out = run_python({"code": "import csv\nrows = list(csv.DictReader(open('ventes.csv')))\n"
                              "open('total.txt', 'w').write(str(sum(int(r['ca']) for r in rows)))\nprint('fait')"}, ctx)  # fmt: skip
    assert out.startswith("fait") and "ventes.csv" in out and "download cards: total.txt" in out
    assert ctx.files == ["bird_out/runner/total.txt"]
    assert (tmp_path / "bird_out/runner/total.txt").read_text() == "42"
    assert ctx.step_info["widget"]["downloads"] == ["total.txt"]
    # a second run that changes nothing brings nothing back twice; a changed file comes back again
    out = run_python({"code": "print('rien')"}, ctx)
    assert "download cards" not in out and ctx.files == ["bird_out/runner/total.txt"]
    run_python({"code": "open('total.txt', 'w').write('4200')"}, ctx)
    assert (tmp_path / "bird_out/runner/total.txt").read_text() == "4200" and len(ctx.files) == 1


def test_a_figure_left_open_comes_back_and_is_shown_in_the_card(service, tmp_path):
    pytest.importorskip("seaborn")
    url, _ = service
    ctx = Context(config=cfg_for(url, tmp_path, cache_salt="fig-1"), http=None)
    code = ("import seaborn as sns, matplotlib.pyplot as plt, pandas as pd\n"
            "df = pd.DataFrame({'x': [1, 2, 3, 4], 'y': [2, 3, 5, 8]})\n"
            "sns.lineplot(data=df, x='x', y='y')\nplt.title('Ventes')\nplt.show()\nprint('tracé')\n")  # fmt: skip
    out = run_python({"code": code}, ctx)
    assert "tracé" in out and "The user sees these pictures under your answer: figure-1.png" in out
    assert ctx.files == ["bird_out/runner/figure-1.png"]
    card = ctx.step_info["widget"]
    assert card["stderr"] == "" and [i["name"] for i in card["images"]] == ["figure-1.png"]
    import base64

    raw = base64.b64decode(card["images"][0]["data"])
    assert raw[:8] == b"\x89PNG\r\n\x1a\n" and raw == (tmp_path / "bird_out/runner/figure-1.png").read_bytes()
    assert card["images"][0]["mime"] == "image/png"


def test_a_picture_the_code_saved_itself_is_not_doubled_and_errors_keep_their_lines(service, tmp_path):
    pytest.importorskip("matplotlib")
    url, _ = service
    ctx = Context(config=cfg_for(url, tmp_path, cache_salt="fig-2"), http=None)
    run_python({"code": "import matplotlib.pyplot as plt\nplt.plot([1, 2])\nplt.savefig('courbe.png')\n"}, ctx)
    assert ctx.files == ["bird_out/runner/courbe.png"]
    assert [i["name"] for i in ctx.step_info["widget"]["images"]] == ["courbe.png"]
    # another picture written by the code (a QR code, a photo) does not hide a figure left open
    run_python({"code": "from PIL import Image\nimport matplotlib.pyplot as plt\nImage.new('RGB', (4, 4)).save('qr.png')\n"
                        "plt.bar(['a', 'b'], [1, 2])\nplt.show()\n"}, ctx)  # fmt: skip
    assert sorted(i["name"] for i in ctx.step_info["widget"]["images"]) == ["figure-1.png", "qr.png"]
    out = run_python({"code": "x = 1\n\nraise ValueError('boum')\n"}, ctx)
    # the model reads the error located in its program (birds/harness/pyfix.py), the card keeps the raw traceback
    assert "ValueError at line 3 of your program: boum" in out and "<string>" not in out
    card = ctx.step_info["widget"]
    assert 'File ".bird_run.py", line 3' in card["stderr"] and "<string>" not in card["stderr"]
    assert card["images"] == [] and card["exit_code"] == 1
    r = post(url, {"code": "import sys\nprint(__name__, sys.argv)\nsys.exit(3)", "session": "launch"}).json()
    assert r["exit_code"] == 3 and r["stdout"].strip() == "__main__ ['.bird_run.py']"


# ---------------------------------------------------------------- the output while the program runs ("stream": true)


def stream_post(url, body, token=TOKEN):
    """(status, content type, [the JSON lines], [seconds since the request at which each line arrived])."""
    lines, at, t0 = [], [], time.monotonic()
    with httpx.stream("POST", url + "/v1/exec", json={**body, "stream": True},
                      headers={"Authorization": f"Bearer {token}"}, timeout=30) as r:  # fmt: skip
        for line in r.iter_lines():
            if line.strip():
                lines.append(json.loads(line))
                at.append(time.monotonic() - t0)
        return r.status_code, r.headers.get("content-type", ""), lines, at


def test_stream_sends_the_output_while_the_program_runs_then_the_same_result(service):
    url, _ = service
    assert httpx.get(url + "/healthz", timeout=5).json()["stream"] is True
    code = ("import sys, time\nprint('un')\ntime.sleep(1.2)\nprint('deux')\nprint('oups', file=sys.stderr)\n"
            "open('s.txt', 'w').write('x')")  # fmt: skip
    status, kind, lines, at = stream_post(url, {"session": "st1", "code": code})
    assert status == 200 and "ndjson" in kind
    *chunks, result = lines
    assert chunks and all(set(c) == {"stream", "text"} for c in chunks)
    assert chunks[0]["stream"] == "stdout" and chunks[0]["text"].startswith("un") and at[0] < at[-1] - 0.8  # « un » came before the end
    assert "".join(c["text"] for c in chunks if c["stream"] == "stdout") == "un\ndeux\n" == result["stdout"]
    assert "".join(c["text"] for c in chunks if c["stream"] == "stderr") == "oups\n" == result["stderr"]
    assert result["ok"] and result["exit_code"] == 0 and not result["timed_out"] and not result["truncated"]
    assert {"name": "s.txt", "bytes": 1, "changed": True} in result["files"]
    # a client that does not ask for the stream gets the one answer it always got, with the same fields
    plain = post(url, {"session": "st1", "code": code})
    assert plain.headers["content-type"].startswith("application/json")
    assert set(plain.json()) == set(result) and plain.json()["stdout"] == result["stdout"]
    only_true = post(url, {"session": "st1", "code": "print(1)", "stream": "yes"})
    assert only_true.headers["content-type"].startswith("application/json") and only_true.json()["stdout"] == "1\n"


def test_stream_keeps_the_deadline_the_limits_and_the_token(service):
    url, _ = service
    t = time.time()
    status, _, lines, _ = stream_post(url, {"session": "st2", "kind": "shell", "timeout": 1,
                                            "code": "echo avant; sleep 30 & sleep 30"})  # fmt: skip
    assert status == 200 and lines[0]["text"].startswith("avant")
    assert lines[-1]["timed_out"] and lines[-1]["stdout"] == "avant\n" and time.time() - t < 8
    # a flood: the stream stops at its own ceiling, the result is cut as without the stream
    status, _, lines, _ = stream_post(url, {"session": "st2", "code": "print('é' * 500000)"})
    sent = "".join(c["text"] for c in lines[:-1])
    assert 0 < len(sent) <= 32_000 and set(sent) <= {"é", "\n"}  # whole characters, never half of one
    assert lines[-1]["truncated"] and len(lines[-1]["stdout"]) < 70000 and lines[-1]["exit_code"] == 0
    assert lines[-1]["stdout"] == post(url, {"session": "st2", "code": "print('é' * 500000)"}).json()["stdout"]
    # refusals are plain answers, before anything runs
    assert stream_post(url, {"session": "st2", "code": "print(1)"}, token="nope")[0] == 401
    assert stream_post(url, {"session": "st2", "kind": "ruby", "code": "1"})[0] == 400
    status, kind, lines, _ = stream_post(url, {"session": "st2", "code": "raise SystemExit(3)"})
    assert status == 200 and len(lines) == 1 and lines[0]["exit_code"] == 3


def test_a_client_that_leaves_ends_the_run(service):
    url, _ = service
    code = "import time\nfor i in range(300):\n    print('tourne', i)\n    open('n.txt', 'a').write('x')\n    time.sleep(0.1)"
    with httpx.stream("POST", url + "/v1/exec", headers={"Authorization": f"Bearer {TOKEN}"}, timeout=30,
                      json={"session": "st3", "stream": True, "timeout": 30, "code": code}) as r:  # fmt: skip
        for line in r.iter_lines():
            if line.strip():
                break  # the first piece arrived: leave
    # the program is stopped well before the 30 s it would have run: the file it adds to ten times a second no
    # longer grows, and the slots are free
    time.sleep(1.0)
    seen = post(url, {"session": "st3", "kind": "shell", "code": "wc -c < n.txt; sleep 1; wc -c < n.txt"}).json()
    first, second = seen["stdout"].split()
    assert first == second and int(first) < 30
    for _ in range(3):
        assert post(url, {"session": "st3b", "kind": "shell", "code": "true"}).status_code == 200


def test_the_harness_forwards_the_output_and_gets_the_same_result(service, tmp_path):
    url, _ = service
    cfg = cfg_for(url, tmp_path, cache_salt="conv-stream")
    seen = []
    got = runner.execute(cfg, "import time\nprint('a')\ntime.sleep(0.6)\nprint('b')", on_output=seen.append)
    assert len(seen) >= 2 and {s["stream"] for s in seen} == {"stdout"} and "".join(s["text"] for s in seen) == "a\nb\n"
    plain = runner.execute(cfg, "print('a')\nprint('b')")
    assert got["stdout"] == "a\nb\n" and {**got, "duration_ms": 0} == {**plain, "duration_ms": 0}
    # the tool: what the agent set as ``ctx.progress`` receives the pieces; the card is the one of a plain run
    ctx = Context(config=cfg, http=None)
    ctx.progress = seen.append
    seen.clear()
    assert run_python({"code": "print('x' * 10)"}, ctx) == "x" * 10
    assert "".join(s["text"] for s in seen) == "x" * 10 + "\n" and ctx.step_info["widget"]["stdout"] == "x" * 10

    # a listener that fails is no longer told; the run still gives its result
    def boom(_):
        raise RuntimeError("the page went away")

    assert runner.execute(cfg, "print(1)\nprint(2)", on_output=boom)["stdout"] == "1\n2\n"
    # a run stopped at the time limit leaves what it printed in the step (the console shows it), and is an error
    slow = Context(config=cfg_for(url, tmp_path, python_wall_s=1.0), http=None)
    slow.progress = seen.append
    with pytest.raises(ToolError, match="stopped"):
        run_python({"code": "import time\nprint('début')\ntime.sleep(20)"}, slow)
    card = slow.step_info["widget"]
    assert card["timed_out"] and card["stdout"] == "début" and "début" in "".join(s["text"] for s in seen)


def test_a_runner_from_before_the_stream_still_answers(tmp_path):
    """The harness asks for the stream; a runner that does not know it answers once, as JSON: same result."""
    result = {"ok": True, "exit_code": 0, "stdout": "42\n", "stderr": "", "timed_out": False, "truncated": False,
              "duration_ms": 3, "files": [], "network": "isolated"}  # fmt: skip
    asked = []

    def handler(request):
        asked.append(json.loads(request.content))
        return httpx.Response(200, json=result)

    cfg = Config(workspace=tmp_path, audit_file=None, runner_url="https://r.example", runner_token=TOKEN)
    seen = []
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        assert runner.execute(cfg, "print(42)", client=client, on_output=seen.append) == result
        assert asked[0]["stream"] is True and seen == []
        assert runner.execute(cfg, "print(42)", client=client) == result and "stream" not in asked[1]
    busy = httpx.MockTransport(lambda request: httpx.Response(429, json={"ok": False, "error": "busy"}))
    with httpx.Client(transport=busy) as client, pytest.raises(runner.RunnerError, match="busy"):
        runner.execute(cfg, "print(42)", client=client, on_output=seen.append)
    # a stream that ends without its result is a failure, never an empty success
    cut = httpx.MockTransport(lambda request: httpx.Response(
        200, headers={"content-type": "application/x-ndjson"}, content=b'{"stream": "stdout", "text": "a"}\n'))  # fmt: skip
    with httpx.Client(transport=cut) as client, pytest.raises(runner.RunnerError, match="could not run"):
        runner.execute(cfg, "print(42)", client=client, on_output=seen.append)
    assert seen == [{"stream": "stdout", "text": "a"}]


def test_the_page_sees_the_command_then_the_output_then_the_card(service):
    """The whole channel, model call to browser events: the step says from its start that it runs on Bird Runner
    (the page opens its console with the command), « step_output » carries what the program prints before it
    ends, and the card of the run arrives when it does. A run stopped at the time limit keeps what it printed."""
    from fastapi.testclient import TestClient

    from tests.test_web import _tool_call, chat, harness_app

    url, _ = service
    code = "import time\nprint('étape 1')\ntime.sleep(0.5)\nprint('étape 2')"
    slow = "import time\nprint('avant')\ntime.sleep(20)"
    app, _ = harness_app(
        [_tool_call("run_python", code=code), _tool_call("run_python", code=slow), "C'est fait."],
        config={"runner_url": url, "runner_token": TOKEN, "python_wall_s": 1.0},
    )
    with TestClient(app) as client:
        events = chat(client, "Lance ce programme Python puis l'autre")
    steps = [e for e in events if e["type"] == "step" and e["tool"] == "run_python"]
    assert [(s["index"], s["status"]) for s in steps] == [(0, "running"), (0, "done"), (1, "running"), (1, "error")]
    assert all(s["info"]["runner"]["remote"] is True for s in steps)
    assert steps[0]["arguments"] == {"code": code} and "widget" not in steps[0]["info"]
    # the output while it runs, numbered like its step, between the step's start and its end
    out = [e for e in events if e["type"] == "step_output"]
    assert out and all(set(e) == {"type", "index", "stream", "text"} for e in out)
    assert "".join(e["text"] for e in out if e["index"] == 0) == "étape 1\nétape 2\n"
    assert "".join(e["text"] for e in out if e["index"] == 1) == "avant\n"
    first = [i for i, e in enumerate(events) if e["type"] == "step_output" and e["index"] == 0][0]
    assert events.index(steps[0]) < first < events.index(steps[1])
    # the card when the run ends, and in the answer; the stopped run is no card of the answer, its step keeps it
    live = [e for e in events if e["type"] == "widget"]
    assert [(e["index"], [w["type"] for w in e["widgets"]]) for e in live] == [(0, ["terminal"])]
    answer = next(e for e in events if e["type"] == "answer")
    assert [w["stdout"] for w in answer["widgets"] if w["type"] == "terminal"] == ["étape 1\nétape 2"]
    left = steps[3]["info"]["widget"]
    assert left["type"] == "terminal" and left["timed_out"] and left["stdout"] == "avant"


def test_a_run_on_the_application_s_own_machine_is_not_shown_as_the_remote_computer():
    from birds.web.backends import runner_mark, step_event, step_output_hook

    local = Config(workspace=Path("."), audit_file=None, allow_python=True)
    far = Config(workspace=Path("."), audit_file=None, runner_url="https://r.example", runner_token=TOKEN)
    assert "runner" not in runner_mark(step_event(0, "run_python", {"code": "1"}, "running"), local)["info"]
    assert runner_mark(step_event(0, "run_python", {"code": "1"}, "running"), far)["info"]["runner"] == {"remote": True}
    assert runner_mark(step_event(0, "file_job", {"job": "merge_pdf"}, "running"), far)["info"]["runner"]
    assert "runner" not in runner_mark(step_event(0, "web_search", {"query": "x"}, "running"), far)["info"]
    turned_down = step_event(0, "run_python", {}, "error", info={"internal": True})
    assert "runner" not in runner_mark(turned_down, far)["info"]
    kept = step_event(0, "run_python", {}, "done", info={"runner": {"remote": True, "ms": 12}})
    assert runner_mark(kept, far)["info"]["runner"]["ms"] == 12
    # the output sent to the page is bounded per run, and only a run on the remote computer has one
    from birds.web.backends import STEP_OUTPUT_CHARS

    sent = []
    hook = step_output_hook(sent.append, lambda: 2)
    hook(0, "run_python", {"stream": "stderr", "text": "a"})
    hook(0, "web_search", {"stream": "stdout", "text": "b"})
    hook(0, "run_python", {"stream": "other", "text": "x" * (STEP_OUTPUT_CHARS + 50)})
    hook(0, "run_python", {"stream": "stdout", "text": "more"})
    hook(1, "file_job", {"stream": "stdout", "text": "c"})
    assert sent[0] == {"type": "step_output", "index": 2, "stream": "stderr", "text": "a"}
    assert len(sent) == 3 and sent[1]["stream"] == "stdout" and len(sent[1]["text"]) == STEP_OUTPUT_CHARS - 1
    assert sent[2] == {"type": "step_output", "index": 3, "stream": "stdout", "text": "c"}


def test_the_demo_replays_a_recorded_run_with_the_live_events():
    """« /demo console »: the run recorded on the real runner, through the same events as a live turn."""
    from fastapi.testclient import TestClient

    from birds.web import backends
    from birds.web.server import create_app
    from tests.test_web import chat, settings

    assert backends.pick_scenario("/demo console") == "console"
    assert backends.pick_scenario("simule la console") == "console"
    assert backends.pick_scenario("écris un programme pour la console") != "console"
    with TestClient(create_app(settings())) as client:
        events = chat(client, "/demo console")
    steps = [e for e in events if e["type"] == "step"]
    assert [s["status"] for s in steps] == ["running", "done"] and all(s["info"]["runner"]["remote"] for s in steps)
    printed = "".join(e["text"] for e in events if e["type"] == "step_output")
    card = next(e for e in events if e["type"] == "answer")["widgets"][0]
    assert card["type"] == "terminal" and card["stdout"] == printed.strip("\n") and card["code"] == steps[0]["arguments"]["code"]
    assert card["exit_code"] == 0 and card["ms"] == backends._DEMO_RUN_MS and card["isolated"] is True
    compile(card["code"], "demo", "exec")  # the program shown is a real program


def test_the_work_loop_keeps_the_project_folder_between_runs(service, tmp_path):
    """birds/web/codegit_tools.SYNC on the real service: the project unzipped over the folder of the last run, what a
    run made (node_modules, a build) kept, a file the project dropped removed."""
    from birds.canvas import gitrepo
    from birds.web import codegit_tools, codegit_web

    url, _ = service
    store = codegit_web.Store(tmp_path / "p", b"s" * 32)
    token, repo = store.new("Démo", {"kind": "zip"})
    repo.commit({"a.txt": b"A\n", "b.txt": b"B\n", "run.sh": (gitrepo.MODE_EXEC, b"echo ran\n")}, "v1")
    st, live = {}, {}
    cfg = cfg_for(url, tmp_path, runner_wall_s=20)
    tools = {t.name: t for t in codegit_tools.work_tools(store, token, cfg=cfg, state=st, live=live)}
    out = tools["project_run"].run({"command": "mkdir -p node_modules && touch node_modules/kept && ./run.sh"})
    assert "ran" in out and "[exit code 0]" in out and st["last_run"]["ok"]
    tools["project_delete"].run({"paths": ["b.txt"], "message": "Retire b.txt"})
    out = tools["project_run"].run({"command": "ls; ls node_modules"})
    assert "a.txt" in out and "b.txt" not in out and "kept" in out
    out = tools["project_run"].run({"command": "cat missing.txt"})
    assert "[exit code 1]" in out and st["last_run"]["ok"] is False
