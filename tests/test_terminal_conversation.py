"""Exercise the CLI through the real loop with local Docker and inference doubles."""

import base64
import json
import os
import socket
import subprocess
import sys
from unittest.mock import Mock, call

import pytest

from birds import standalone, terminal, terminal_session

TOKEN = "fixture-only-host-credential"
CID = "c" * 64
MODEL = "team/model:fastest"


def _forbid(*args, **kwargs):
    pytest.fail("unexpected host process, prompt, network request or model call")


@pytest.fixture(autouse=True)
def isolate(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for key in ("HF_TOKEN", "BIRD_API_KEY", "BIRD_RUNNER_ASK"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("NO_COLOR", "1")
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(terminal_session, "interactive", lambda: sys.stdin.isatty())
    monkeypatch.setattr(socket.socket, "connect", _forbid)
    monkeypatch.setattr(subprocess, "run", _forbid)
    monkeypatch.setattr(terminal, "_docker", _forbid)
    monkeypatch.setattr(standalone, "_post_completion", _forbid)
    monkeypatch.setattr(standalone.Project, "rpc", _forbid)
    monkeypatch.setattr(terminal_session.getpass, "getpass", _forbid)
    monkeypatch.setattr("builtins.input", _forbid)


def _export(text):
    return json.dumps([[["app.py", base64.b64encode(text.encode()).decode()]], 0]).encode()


def _reply(text):
    return {"choices": [{"message": {"content": text}, "finish_reason": "stop"}]}


def _private(capsys):
    out, err = capsys.readouterr()
    assert TOKEN not in out + err and "\033" not in out + err
    return out, err


@pytest.mark.parametrize("prompted", [True, False])
def test_two_turns_one_worker_and_two_local_diffs(monkeypatch, tmp_path, capsys, prompted):
    # One attachment upload, two model requests. Neither local review sends another request.
    (tmp_path / "app.py").write_text("initial")
    tty = Mock(side_effect=["Review app.py", "/diff", "Add tests", "/diff", "/quit"])
    monkeypatch.setattr("builtins.input", tty)
    if prompted:
        monkeypatch.setattr(terminal_session.getpass, "getpass", Mock(return_value=TOKEN))
    else:
        monkeypatch.setenv("HF_TOKEN", TOKEN)
    docker = Mock(side_effect=[b"ready", b"image", CID.encode(), b"1", _export("first"), _export("second"), b""])
    monkeypatch.setattr(terminal, "_docker", docker)
    diff = Mock(wraps=terminal._diff)
    monkeypatch.setattr(terminal, "_diff", diff)
    heads, payloads = [], []

    def rpc(self, name, args):
        assert name == "head" and not args
        heads.append(self.prefix)
        return {"head": f"rev-{len(heads)}"}

    def respond(http, url, payload, timeout):
        assert http.headers["Authorization"] == "Bearer " + TOKEN
        assert url == standalone.HF_ROUTER + "/chat/completions" and timeout > 0
        assert TOKEN not in str(payload)
        assert payload["model"] == MODEL
        payloads.append(payload["messages"])
        return _reply("Reviewed.\033 " + TOKEN if len(payloads) == 1 else "Updated.")

    monkeypatch.setattr(standalone.Project, "rpc", rpc)
    monkeypatch.setattr(standalone, "_post_completion", respond)
    assert terminal.main(["-a", "app.py", "-m", MODEL]) == 0
    assert heads == [["docker", "exec", "-i", CID]] * 2
    assert [row.args[0] for row in docker.call_args_list] == ["info", "image", "run", "exec", "exec", "exec", "rm"]
    assert "--network=none" in docker.call_args_list[2].args
    assert docker.call_args_list[3].args[:3] == ("exec", "-i", CID)
    assert all(row.args[:2] == ("exec", CID) for row in docker.call_args_list[4:6])
    assert docker.call_args == call("rm", "-f", CID) and TOKEN not in str(docker.call_args_list)
    if prompted:
        assert TOKEN not in os.environ.values()
        terminal_session.getpass.getpass.assert_called_once()
    assert len(payloads) == 2
    assert [m["role"] for m in payloads[1]] == ["system", "user", "assistant", "user"]
    assert payloads[1][1] == payloads[0][-1] and "Review app.py" in payloads[1][1]["content"]
    assert "Reviewed." in payloads[1][2]["content"] and "\033" not in payloads[1][2]["content"]
    assert payloads[1][-1]["content"] == "Add tests"
    assert diff.call_count == 2
    assert [(tmp_path / c.args[0][0] / "app.py").read_text() for c in diff.call_args_list] == ["first", "second"]
    assert (tmp_path / "app.py").read_text() == "initial"
    assert len(list(tmp_path.iterdir())) == 3
    assert _private(capsys)[0].count("1 modified") == 2


@pytest.mark.parametrize("line", ["/quit", "", "  "])
def test_cancel_before_key_or_transfer(monkeypatch, tmp_path, line):
    (tmp_path / "note.txt").write_text("not sent")
    monkeypatch.setattr("builtins.input", Mock(side_effect=["/files", line]))
    assert terminal.main(["-a", "note.txt"]) == 0
    assert not list(tmp_path.glob("bird-output-*"))


@pytest.mark.parametrize(("ending", "code"), [(EOFError(), 0), (KeyboardInterrupt(), 130), ("/quit", 0)])
def test_end_cleans_up_without_sending_more(monkeypatch, capsys, ending, code):
    monkeypatch.setenv("HF_TOKEN", TOKEN)
    monkeypatch.setattr("builtins.input", Mock(side_effect=["Summarize", "/diff", TOKEN, "/bad", ending]))
    docker = Mock(side_effect=[b"ready", b"image", CID.encode(), b"[[],0]", b""])
    monkeypatch.setattr(terminal, "_docker", docker)
    session = Mock(return_value={"answer": "Done.", "stop": "answer", "outstanding": ""})
    monkeypatch.setattr(standalone, "session", session)
    assert terminal.main([]) == code
    session.assert_called_once()
    assert docker.call_args == call("rm", "-f", CID)
    assert TOKEN not in str(docker.call_args_list)
    assert "no files" in _private(capsys)[0].lower()


@pytest.mark.parametrize("failure", [KeyboardInterrupt(), OSError(TOKEN)])
def test_failure_during_a_request_always_removes_container(monkeypatch, capsys, failure):
    monkeypatch.setenv("BIRD_API_KEY", TOKEN)
    docker = Mock(side_effect=[b"ready", b"image", CID.encode(), b""])
    monkeypatch.setattr(terminal, "_docker", docker)
    monkeypatch.setattr(standalone, "session", Mock(side_effect=failure))
    assert terminal.main(["Review this code"]) == (130 if isinstance(failure, KeyboardInterrupt) else 1)
    assert docker.call_args == call("rm", "-f", CID) and docker.call_count == 4
    _private(capsys)


def test_prepared_worker_preserves_options_and_keeps_credentials_private(monkeypatch, capsys):
    monkeypatch.setenv("HF_TOKEN", TOKEN)
    session = Mock(return_value={"answer": "Done. " + TOKEN, "stop": "answer", "outstanding": ""})
    monkeypatch.setattr(standalone, "session", session)
    assert terminal.main(["--container", "worker-a", "--model", MODEL, "--effort", "high",
                          "--max-output-tokens", "2048", "--context-window", "32768", "--delivery-checkpoints",
                          "--", "Inspect this project"]) == 0
    session.assert_called_once()
    args = session.call_args.kwargs
    assert args["prefix"] == ["docker", "exec", "-i", "worker-a"]
    assert args["model"] == MODEL and args["effort"] == "high" and args["delivery_checkpoints"]
    assert args["max_output_tokens"] == 2048 and args["context_window"] == 32768
    assert not args.get("conversation") and TOKEN not in str(session.call_args)
    assert "Done." in _private(capsys)[0]


def test_tty_header_and_answer_mask_resolved_and_environment_keys(monkeypatch, capsys):
    hf, dedicated = "local-hf-secret", "local-router-secret"
    monkeypatch.setenv("HF_TOKEN", " " + hf + " ")
    monkeypatch.setenv("BIRD_API_KEY", dedicated)
    monkeypatch.setattr(standalone, "_resolve_auth", lambda *a, **k: (standalone.HF_ROUTER, TOKEN))
    monkeypatch.setattr(sys.stderr, "isatty", lambda: True)
    split = TOKEN[:5] + "\x1b[31m" + TOKEN[5:]
    answer = f"Done. {TOKEN} {split} {hf} {dedicated}\nNext\tstep"
    monkeypatch.setattr(standalone, "session", Mock(return_value={
        "answer": answer, "stop": "answer", "outstanding": "",
    }))
    assert terminal.main(["--container", dedicated, "--model", f"{hf}/{split}", "Task"]) == 0
    out, err = _private(capsys)
    assert "Bird" in err and "Done." in out and "Next\tstep" in out
    for raw in (hf, dedicated, TOKEN, "[31m"):
        assert raw not in out + err
    assert TOKEN not in terminal._clean(TOKEN[:4] + "\u200b" + TOKEN[4:], TOKEN)


@pytest.mark.parametrize("fails", [True, False])
def test_real_tool_step_keeps_stdout_clean_and_reports_failures(monkeypatch, capsys, fails):
    from birds.harness.guard import ToolError

    def rpc(self, name, args):
        if name == "head":
            return {"head": "current"}
        assert name == "project_read"
        if fails:
            raise ToolError("private diagnostic " + TOKEN)
        return {"head": "current", "output": "Example"}

    action = {"id": "read1", "type": "function",
              "function": {"name": "project_read", "arguments": {"path": "example.py"}}}
    generation = {"choices": [{"message": {"tool_calls": [action]}, "finish_reason": "tool_calls"}]}
    monkeypatch.setattr(standalone.Project, "rpc", rpc)
    result = standalone.session("Read the file", model=MODEL, prefix=["docker", "exec", "-i", CID],
                                transport=Mock(side_effect=[generation, _reply("Finished.")]), effort="default",
                                verbose=True)
    assert result["calls"] == 1
    out, err = _private(capsys)
    assert not out and "1 action ·" in err and "1 actions" not in err
    assert '"event"' not in err and "private diagnostic" not in err
    assert ("Tool execution failed" in err) is fails


@pytest.mark.parametrize("change", ["model", "worker", "external_limits"])
def test_history_stays_in_one_sandbox_and_one_model(monkeypatch, change):
    monkeypatch.setattr(standalone.Project, "rpc", lambda *args: {"head": "current"})
    prefix = ["docker", "exec", "-i", CID]
    state = {"worker": tuple(prefix), "model": MODEL, "history": [{"role": "user", "content": "Prior task"}]}
    if change != "external_limits":
        state[change] = "different"
    with pytest.raises(ValueError):
        standalone.session("Next", model=MODEL, prefix=prefix, transport=_forbid, effort="default",
                           conversation=state, external_limits=change == "external_limits")


def test_prior_commit_request_is_context_only_and_old_test_is_stale(monkeypatch):
    from birds.canvas import work_evidence

    commands, sent = [], []
    prefix = ["docker", "exec", "-i", CID]
    prior = [{"role": "user", "content": "Commit your changes."}, {"role": "assistant", "content": "Checked."}]
    state = {"worker": tuple(prefix), "model": MODEL, "history": prior}
    args = {"command": "pytest -q"}
    work_evidence.observe(state, args, dict(args, head="old", ok=True, complete=True, exit=0), "1 passed")

    def rpc(self, name, args):
        commands.append(name)
        assert name == "head"
        return {"head": "current"}

    def reply(payload, timeout):
        sent.append(payload["messages"])
        return _reply("All tests passed.")

    monkeypatch.setattr(standalone.Project, "rpc", rpc)
    result = standalone.session("What was tested?", model=MODEL, prefix=prefix, transport=reply,
                                effort="default", conversation=state)
    assert sent[0][1:3] == prior and sent[0][-1]["content"] == "What was tested?"
    assert commands == ["head"]
    assert "earlier revision" in result["outstanding"] and "All tests passed." not in result["answer"]


def test_history_is_bounded_and_new_session_starts_empty(monkeypatch):
    monkeypatch.setenv("HF_TOKEN", TOKEN)
    monkeypatch.setattr("builtins.input", Mock(side_effect=[*(f"Task {i}" for i in range(6)), "/quit", "Fresh", "/quit"]))
    histories = []

    def run(task, **options):
        histories.append(list(options["conversation"]["history"]))
        return {"answer": "Start" + "x" * 3000 + "End", "stop": "answer", "outstanding": ""}

    def docker(*args):
        return CID.encode() if args[0] == "run" else b"[[],0]"

    monkeypatch.setattr(terminal, "_docker", docker)
    monkeypatch.setattr(standalone, "session", run)
    assert terminal.main([]) == 0 and terminal.main([]) == 0
    assert [len(rows) for rows in histories] == [0, 2, 4, 6, 8, 8, 0]
    assert [m["content"] for m in histories[5][::2]] == ["Task 1", "Task 2", "Task 3", "Task 4"]
    for row in histories[5][1::2]:
        assert len(row["content"]) < 2600 and row["content"].startswith("Start") and row["content"].endswith("End")


def test_doctor_sandbox_checks_files_without_a_provider(monkeypatch, capsys):
    files = []

    def local(*args, stdin=None):
        if args[0] == "run":
            assert "--network=none" in args
            return CID.encode()
        if args[-1] == terminal._IMPORT:
            files.extend(json.loads(stdin))
            return b"2"
        if args[-1] == terminal._COLLECT:
            return json.dumps([[files[0], ["total.txt", "NDI="], files[1]], 0]).encode()
        return b""

    docker = Mock(side_effect=local)
    monkeypatch.setattr(terminal, "_docker", docker)
    # The sandbox can pass while the key check is missing.
    assert terminal.main(["doctor", "--sandbox", "--json"]) == 1
    checks = json.loads(_private(capsys)[0])["checks"]
    assert checks["sandbox"]["status"] == "ok" and checks["credential"]["status"] == "missing"
    assert docker.call_args == call("rm", "-f", CID)


@pytest.mark.parametrize("reply", ["", "no", "yes", None])
def test_setup_never_pulls_without_interactive_consent(monkeypatch, capsys, reply):
    pull = Mock()
    monkeypatch.setattr(subprocess, "run", pull)
    docker = Mock(side_effect=[b"ready", subprocess.CalledProcessError(1, ["docker"], stderr=TOKEN), b"image"])
    monkeypatch.setattr(terminal, "_docker", docker)
    if reply is None:
        monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    else:
        monkeypatch.setattr("builtins.input", lambda _: reply)
    assert terminal.main(["setup"]) == int(reply != "yes")
    if reply == "yes":
        pull.assert_called_once()
        assert pull.call_args.args[0] == ["docker", "pull", terminal.IMAGE]
        assert docker.call_args.args[:2] == ("image", "inspect")
    else:
        pull.assert_not_called()
    _private(capsys)
