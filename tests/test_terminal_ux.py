"""User-facing CLI contracts, independent of Docker, user credentials and inference."""

import json
import socket
import subprocess
import sys
from unittest.mock import Mock

import httpx
import pytest

from birds import terminal

CID = "b" * 64
PRIVATE = "private-fixture-do-not-print"


@pytest.fixture
def local(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("HF_TOKEN", raising=False)
    monkeypatch.setenv("BIRD_API_KEY", PRIVATE)
    monkeypatch.setattr(socket.socket, "connect", lambda *_: pytest.fail("unexpected network call"))
    docker = Mock(side_effect=[CID.encode(), b"[[], 0]", b""])
    client = Mock(return_value=0)
    monkeypatch.setattr(terminal, "_docker", docker)
    monkeypatch.setattr(terminal.standalone, "main", client)
    return docker, client


def _output(capsys):
    seen = capsys.readouterr()
    assert PRIVATE not in seen.err + seen.out
    return seen


@pytest.mark.parametrize("argv", [[], ["--help"], ["-h"], ["--no-color", "--help"]])
def test_root_help_is_offline_and_lists_local_tools(argv, local, monkeypatch, capsys):
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    assert terminal.main(argv) == 0
    text = _output(capsys).out
    assert all(term in text for term in ("bird doctor", "bird start", "bird check", "--container"))
    assert "\033" not in text
    assert not any(mock.called for mock in local)


@pytest.mark.parametrize(("argv", "color"), [
    (["doctor"], True), (["--no-color", "doctor"], False), (["doctor", "--no-color"], False),
])
def test_color_is_tty_only_and_optional(argv, color, local, monkeypatch, capsys):
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setenv("TERM", "xterm")
    assert terminal.main(argv) == 0
    assert ("\033" in _output(capsys).out) == color
    monkeypatch.setenv("NO_COLOR", "1")
    assert terminal.main(["--help"]) == 0
    assert "\033" not in _output(capsys).out


@pytest.mark.parametrize(("info", "state"), [
    (FileNotFoundError(PRIVATE), "missing"),
    (subprocess.CalledProcessError(1, ["docker", PRIVATE]), "unreachable"),
    (subprocess.TimeoutExpired([PRIVATE], 30), "timeout"),
])
def test_doctor_json_skips_image_without_docker(info, state, local, capsys):
    docker, client = local
    docker.side_effect = info
    assert terminal.main(["doctor", "--json"]) == 1
    output = _output(capsys)
    report = json.loads(output.out)
    assert not report["ok"] and not output.err
    assert report["checks"]["credential"]["status"] == "ok"
    assert report["checks"]["docker"]["status"] == state
    assert report["checks"]["image"]["status"] == "skipped"
    assert docker.call_count == 1 and not client.called


@pytest.mark.parametrize(("key", "image", "ready"), [
    ("  ", b"local", False), (PRIVATE, b"local", True),
    (PRIVATE, subprocess.CalledProcessError(1, [PRIVATE]), False),
])
def test_doctor_json_is_machine_readable_even_on_a_tty(key, image, ready, local, monkeypatch, capsys):
    docker, client = local
    docker.side_effect = [PRIVATE.encode(), image]
    monkeypatch.setenv("BIRD_API_KEY", key)
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
    assert terminal.main(["doctor", "--json"]) == int(not ready)
    output = _output(capsys)
    report = json.loads(output.out)
    assert not output.err and "\033" not in output.out
    assert report["ok"] is ready and report["version"] == terminal.standalone.VERSION
    assert report["checks"]["credential"]["status"] == ("ok" if key.strip() else "missing")
    assert [call.args[0] for call in docker.call_args_list] == ["info", "image"]
    assert not client.called


def test_local_check_verifies_a_real_file_without_key_or_worker(local, monkeypatch, capsys, tmp_path):
    from openpyxl import Workbook

    monkeypatch.delenv("BIRD_API_KEY")
    path = tmp_path / (PRIVATE + ".xlsx")
    book = Workbook()
    book.active.title = PRIVATE
    book.active["A1"] = "Example"
    book.save(path)
    original = path.read_bytes()
    for minimum, code in [("0", "ok"), ("1", "incomplete")]:
        result = terminal.main(["check", str(path), "--sheet", PRIVATE, "--charts", minimum])
        assert result == int(code != "ok")
        assert json.loads(_output(capsys).out)["code"] == code
    assert path.read_bytes() == original
    assert not any(mock.called for mock in local)


@pytest.mark.parametrize("argv", [["start", "--invalid", PRIVATE], ["doctor", "--secret", PRIVATE],
                                  ["check", PRIVATE + ".xlsx", "--charts", PRIVATE]])
def test_bad_flags_do_not_print_raw_arguments(argv, local, capsys):
    with pytest.raises(SystemExit) as exc:
        terminal.main(argv)
    assert exc.value.code == 2 and "--help" in _output(capsys).err
    assert not any(mock.called for mock in local)


@pytest.mark.parametrize(("failure", "hint"), [
    (401, "key"), (402, "credit"), (403, "access"), (404, "model"), (429, "quota"), (503, "provider status"),
    (httpx.ReadTimeout(PRIVATE), "billed"),
    (httpx.ConnectError(PRIVATE), "connection"),
    (terminal.EndpointError("context_full", PRIVATE), "context"),
])
def test_failure_gives_a_safe_next_action_and_never_resends(failure, hint, local, capsys):
    docker, client = local
    if isinstance(failure, int):
        request = httpx.Request("POST", "https://example.invalid/" + PRIVATE)
        failure = httpx.HTTPStatusError(PRIVATE, request=request, response=httpx.Response(failure, text=PRIVATE))
    client.side_effect = failure
    assert terminal.main(["start", PRIVATE]) == 1
    assert hint in _output(capsys).err
    assert client.call_count == 1 and docker.call_args_list[-1].args == ("rm", "-f", CID)


def test_task_file_error_or_missing_executable_has_a_specific_hint(local, capsys, tmp_path):
    docker, client = local
    path = tmp_path / PRIVATE
    for message in ("path", "UTF-8"):
        assert terminal.main(["start", "--task-file", str(path)]) == 1
        assert message in _output(capsys).err
        path.write_bytes(b"\xff")
    docker.assert_not_called()
    docker.side_effect = FileNotFoundError(PRIVATE)
    assert terminal.main(["start", "task"]) == 1
    assert "Docker CLI" in _output(capsys).err
    client.assert_not_called()


def test_start_discloses_billing_before_prompt_and_can_cancel(local, monkeypatch, capsys):
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda _: "")
    assert terminal.main(["start", "--no-color"]) == 0
    output = _output(capsys).out
    assert "charges" in output and "bird-output-" in output and "\033" not in output
    assert not any(mock.called for mock in local)


def test_export_failure_does_not_expose_provider_text_or_hide_cleanup(local, capsys):
    docker, client = local
    client.side_effect = lambda _: print("partial\033[31m" + PRIVATE) or 1
    docker.side_effect = [CID.encode(), subprocess.CalledProcessError(1, [PRIVATE]), b""]
    assert terminal.main(["start", "task"]) == 1
    output = _output(capsys)
    assert "Export incomplete" in output.err and "Task incomplete" in output.err
    assert "\033" not in output.out and "partial" in output.out
    assert docker.call_args_list[-1].args == ("rm", "-f", CID)
