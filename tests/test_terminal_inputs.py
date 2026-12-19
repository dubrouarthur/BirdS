"""Only synthetic local files and a mocked Docker client. No provider traffic."""

import base64
import json
import os
import socket
import subprocess
import sys
from unittest.mock import Mock

import pytest

from birds import terminal

CID = "b" * 64
VALUE = "unit-test-credential-never-share"
posix = pytest.mark.skipif(os.name != "posix", reason="safe openat support required")


@pytest.fixture
def local(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("BIRD_API_KEY", VALUE)
    monkeypatch.delenv("HF_TOKEN", raising=False)
    monkeypatch.setattr(socket.socket, "connect", lambda *_: pytest.fail("unexpected network call"))
    docker = Mock(side_effect=[CID.encode(), b"1\n", b"[[], 0]", b""])
    client = Mock(return_value=0)
    monkeypatch.setattr(terminal, "_docker", docker)
    monkeypatch.setattr(terminal.standalone, "main", client)
    return docker, client


def _start(*names):
    paths = [arg for path in names for arg in ("--attach", path)]
    return terminal.main(["start", *paths, "Run the checks"])


def _refused(local, capsys, *paths):
    docker, client = local
    assert _start(*paths) == 1
    docker.assert_not_called()
    client.assert_not_called()
    output = capsys.readouterr()
    assert "Attachment refused" in output.err
    assert not output.out and VALUE not in output.err and "marker" not in output.err


@posix
def test_attach_sends_only_selected_files_over_stdin_and_names_in_prompt(local, tmp_path, capsys):
    docker, client = local
    docker.side_effect = [CID.encode(), b"2\n", b"[[], 0]", b""]
    (tmp_path / "src").mkdir()
    first = tmp_path / "src/app.py"
    source = b"print('untrusted-marker')\r\n"
    first.write_bytes(source)
    (tmp_path / "résumé.txt").write_text("été", encoding="utf-8")
    (tmp_path / "other.py").write_text("unselected")
    (tmp_path / "task.md").write_text("Read both")
    assert terminal.main(["start", "--model", "org/name", "--attach", "./src/app.py",
                          "--task-file", "task.md", "--attach", "résumé.txt"]) == 0
    run, transfer, collect, cleanup = docker.call_args_list
    assert not any(a.startswith(("--mount", "-v", "--volume")) for a in run.args)
    assert "--network=none" in run.args
    assert transfer.args == ("exec", "-i", CID, "python3", "-IB", "-c", terminal._IMPORT)
    payload = transfer.kwargs["stdin"]
    assert "src/app.py" not in str(transfer.args) and VALUE.encode() not in payload
    rows = json.loads(payload)
    assert [name for name, _ in rows] == ["src/app.py", "résumé.txt"]
    assert [base64.b64decode(b) for _, b in rows] == [source, "été".encode()]
    assert collect.args[-1] == terminal._COLLECT and cleanup.args == ("rm", "-f", CID)
    prompt = client.call_args.args[0][-1]
    assert prompt.startswith("Read both") and "untrusted data" in prompt
    assert "src/app.py" in prompt and "résumé.txt" in prompt
    assert "untrusted-marker" not in prompt and "other.py" not in prompt and "été" not in prompt
    assert str(tmp_path) not in prompt and VALUE not in prompt
    captured = capsys.readouterr()
    assert "untrusted-marker" not in captured.err + captured.out
    assert first.read_bytes() == source


@posix
def test_transfer_program_is_exclusive_and_preserves_input_bytes(local, tmp_path):
    (tmp_path / "sample").mkdir()
    source = tmp_path / "sample/text.md"
    source.write_bytes(b"first\r\nsecond\n")
    assert _start("sample/text.md") == 0
    call = local[0].call_args_list[1]
    worker = tmp_path / "empty-worker"
    worker.mkdir()
    cmd = [sys.executable, "-IB", "-c", terminal._IMPORT]

    def submit(payload):
        return subprocess.run(cmd, input=payload, cwd=worker, capture_output=True, timeout=5, env={})

    assert submit(call.kwargs["stdin"]).stdout.strip() == b"1"
    copied = worker / "sample/text.md"
    assert copied.read_bytes() == source.read_bytes()
    copied.write_bytes(b"changed")
    assert submit(call.kwargs["stdin"]).returncode != 0
    assert copied.read_bytes() == b"changed" and source.read_bytes() == b"first\r\nsecond\n"


@posix
@pytest.mark.parametrize("name", [
    ".env", ".config/marker.json", "sub/.marker.py", "keys/id_ed25519", "credentials.json", "my-passwords.csv",
    "marker.pem", "private.key", "notes/secrets.txt", "aws/credentials", "config/kubeconfig", "my-service-account.json",
    "app.env.local", "auth.json", "archive.kdbx", "marker.log\nline", "build/marker;echo",
])
def test_rejects_sensitive_or_unsafe_names(local, tmp_path, capsys, name):
    path = tmp_path / name
    path.parent.mkdir(exist_ok=True)
    path.write_text("synthetic")
    _refused(local, capsys, name)


@posix
@pytest.mark.parametrize("data", [
    b"binary\x00data", b"\xff\xfe", b"escape\x1b[31m", VALUE.encode(),
    b"-----BEGIN OPENSSH " + b"PRIVATE KEY-----", b"password='marker'", b"API_KEY=marker123",
    b'{"access_token":"synthetic"}', b"Authorization: Bearer synthetic-value",
    b"https://user:marker@example.invalid", b"hf_" + b"x" * 20,
])
def test_rejects_nontext_and_obvious_secrets_even_after_good_input(local, tmp_path, capsys, data):
    (tmp_path / "ok.py").write_text("safe")
    (tmp_path / "marker.txt").write_bytes(data)
    _refused(local, capsys, "ok.py", "marker.txt")


@posix
def test_traversal_duplicates_links_devices_and_directories_rejected(local, tmp_path, capsys):
    (tmp_path / "folder").mkdir()
    source = tmp_path / "folder/marker.txt"
    source.write_text("synthetic")
    (tmp_path / "alias").symlink_to(source)
    (tmp_path / "parent").symlink_to(source.parent, target_is_directory=True)
    os.mkfifo(tmp_path / "pipe")
    for path in (str(source), "folder/../folder/marker.txt", "../marker.txt", "C:\\marker.txt", "alias",
                 "parent/marker.txt", "pipe", "folder", "folder//marker.txt", "missing.txt"):
        _refused(local, capsys, path)
    _refused(local, capsys, "folder/marker.txt", "./folder/marker.txt")
    os.link(source, tmp_path / "other")
    _refused(local, capsys, "folder/marker.txt")


@posix
def test_limits_are_cumulative_in_bytes_and_apply_before_docker(local, tmp_path, capsys):
    names = [f"part-{i}.txt" for i in range(17)]
    for name in names:
        (tmp_path / name).write_bytes(b"")
    (tmp_path / names[0]).write_bytes("é".encode() * (512 * 1024 // 2))
    (tmp_path / names[-1]).write_bytes(b"x")
    _refused(local, capsys, *names)
    _refused(local, capsys, names[0], names[-1])
    local[0].side_effect = [CID.encode(), b"16\n", b"[[], 0]", b""]
    assert _start(*names[:16]) == 0


@posix
@pytest.mark.parametrize("failure", [b"", b"0", subprocess.CalledProcessError(1, [VALUE]),
                                     subprocess.TimeoutExpired([VALUE], 30), KeyboardInterrupt()])
def test_copy_failure_never_runs_model_and_always_removes_worker(local, tmp_path, capsys, failure):
    docker, client = local
    docker.side_effect = [CID.encode(), failure, b""]
    (tmp_path / "marker.py").write_text("safe")
    assert _start("marker.py") == (130 if isinstance(failure, KeyboardInterrupt) else 1)
    client.assert_not_called()
    assert docker.call_args_list[-1].args == ("rm", "-f", CID) and docker.call_count == 3
    output = capsys.readouterr()
    assert VALUE not in output.err + output.out and "marker" not in output.err


def test_attach_fails_closed_when_safe_file_operations_are_missing(local, monkeypatch, capsys):
    monkeypatch.setattr(os, "supports_dir_fd", set())
    assert _start("source.py") == 1
    assert "WSL" in capsys.readouterr().err and not any(mock.called for mock in local)
