"""No Docker daemon or model provider needed. The collector runs over a temporary fixture only."""
import base64
import json
import os
import subprocess
import sys
from unittest.mock import Mock

import pytest

from birds import terminal

CID = "b" * 64


def encoded(name, body=b"print(1)"):
    return [name, base64.b64encode(body).decode()]


@pytest.fixture
def offline(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("BIRD_API_KEY", "dummy-not-for-docker")
    client = Mock(return_value=0)
    monkeypatch.setattr(terminal.standalone, "main", client)
    docker = Mock(side_effect=[CID.encode(), json.dumps([[encoded("src/main.py")], 0]).encode(), b""])
    monkeypatch.setattr(terminal, "_docker", docker)
    return client, docker


@pytest.mark.parametrize("argv", [["--version"], ["--task-file", "request", "--container", "worker"],
                                  ["--isolated", "task"]])
def test_pass_through(argv, offline):
    client, docker = offline
    assert terminal.main(argv) == 0
    client.assert_called_once_with(argv)
    docker.assert_not_called()


def test_doctor_is_local_and_hides_secrets(offline, capsys):
    client, docker = offline
    assert terminal.main(["doctor"]) == 0
    assert [c.args[0] for c in docker.call_args_list] == ["info", "image"]
    assert "dummy-not-for-docker" not in capsys.readouterr().out
    client.assert_not_called()


def test_start_is_disposable_and_gets_a_new_output_directory(offline, tmp_path, monkeypatch, capsys):
    client, docker = offline
    (tmp_path / "request").write_text("--isolated")
    (tmp_path / "src").mkdir()
    (tmp_path / "src/main.py").write_text("unchanged")
    client.side_effect = lambda _: print("Result\033[31m") or 0
    assert terminal.main(["start", "--model", "org/name:provider", "--task-file", "request"]) == 0
    client.assert_called_once_with(["--container", CID, "--model", "org/name:provider", "--", "--isolated"])
    opts = docker.call_args_list[0].args
    assert {"--read-only", "--cap-drop=ALL", "--network=none", "--pull=never", "--user=65532:65532"} <= set(opts)
    assert not any(a.startswith(("--mount", "-v", "--volume")) for a in opts)
    assert "dummy-not-for-docker" not in str(docker.call_args_list)
    assert docker.call_args_list[-1].args == ("rm", "-f", CID)
    assert (tmp_path / "src/main.py").read_text() == "unchanged"
    assert next(tmp_path.glob("bird-output-*/src/main.py")).read_text() == "print(1)"
    assert "\033" not in capsys.readouterr().out


def test_prompt_and_interrupt_cleanup(offline, monkeypatch):
    client, docker = offline
    answers = iter(["", "Make a tool"])
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))
    client.side_effect = KeyboardInterrupt
    assert terminal.main(["start"]) == 130
    client.assert_called_once_with(["--container", CID, "--", "Make a tool"])
    assert docker.call_args_list[-1].args == ("rm", "-f", CID)


def test_refuse_unsafe_paths_and_duplicates(offline, tmp_path):
    rows = [encoded(p) for p in ("../escape", "/abs", "C:/bad", "foo\\bar", ".git/config", "nul.py", "a/.x",
                                 "a/../tmp", "a//bad", "bad\nname", "a/good.py")]
    terminal._save(json.dumps([rows + [encoded("a/good.py", b"different")], 0]))
    files = list(tmp_path.rglob("*.*"))
    assert len(files) == 1 and files[0].name == "good.py" and files[0].read_bytes() == b"print(1)"


def test_export_size_cap(offline, tmp_path, monkeypatch):
    monkeypatch.setattr(terminal, "MAX_BYTES", 1)
    with pytest.raises(ValueError):
        terminal._save(json.dumps([[encoded("too-big")], 0]))
    assert not list(tmp_path.iterdir())


@pytest.mark.skipif(sys.platform != "linux", reason="collector runs inside a Linux container")
def test_collect_skips_links_devices_and_hidden_files(tmp_path):
    data = tmp_path / "data"
    data.write_bytes(b"ok")
    (tmp_path / "alias").symlink_to(data)
    (tmp_path / ".git").mkdir()
    (tmp_path / "copy").write_bytes(b"skip")
    os.link(tmp_path / "copy", tmp_path / "hardlink")
    os.mkfifo(tmp_path / "pipe")
    got = subprocess.run([sys.executable, "-IB", "-c", terminal._COLLECT], cwd=tmp_path, env={},
                         check=True, capture_output=True, timeout=5)
    assert json.loads(got.stdout) == [[encoded("data", b"ok")], 5]


def test_real_cli_parser_preserves_task_text_and_container(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("BIRD_API_KEY", "dummy")
    monkeypatch.setattr(terminal, "_docker", Mock(side_effect=[CID.encode(), b"[[], 0]", b""]))
    fake = Mock(return_value={"answer": "ok", "stop": "answer", "outstanding": ""})
    monkeypatch.setattr(terminal.standalone, "session", fake)
    assert terminal.main(["start", "--model", "org/name:provider", "--", "--isolated"]) == 0
    assert fake.call_args.args == ("--isolated",)
    assert fake.call_args.kwargs["prefix"] == ["docker", "exec", "-i", CID]
    assert fake.call_args.kwargs["model"] == "org/name:provider"


def test_doctor_suggests_installation_without_pulling(offline, capsys):
    client, docker = offline
    docker.side_effect = [b"ok", subprocess.CalledProcessError(1, ["docker", "image", "inspect"])]
    assert terminal.main(["doctor"]) == 1
    assert "docker pull" in capsys.readouterr().out
    assert len(docker.call_args_list) == 2
    client.assert_not_called()


def test_provider_error_removes_container_without_printing_sensitive_details(offline, capsys):
    client, docker = offline
    client.side_effect = terminal.httpx.HTTPError("sensitive details")
    assert terminal.main(["start", "New request"]) == 1
    assert "sensitive details" not in capsys.readouterr().err
    assert docker.call_args_list[-1].args == ("rm", "-f", CID)
