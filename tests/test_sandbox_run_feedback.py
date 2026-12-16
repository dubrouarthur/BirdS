"""What a run on Bird's sandbox tells the model and the console when it did not simply succeed (audit of
16/12/2026, docs/AUDIT-2026-12-15-sandbox.md): stopped by the hour's computing time, no network at all, a reply
lost mid-command, a refusal sentence cut mid-word, which sandbox really ran it, and read_file right after a run.

The real local runner (deploy/runner/runner.py) is used wherever the behaviour is the runner's own; nothing here
talks to a provider or to a private machine.
"""

from __future__ import annotations

import shutil
from dataclasses import replace
from types import SimpleNamespace as Obj

import httpx
import pytest

from birds.harness import runner, toolerrors
from birds.harness.config import Config, Context, RunnerLease
from birds.harness.guard import ToolError
from birds.harness.tools import actions, files
from birds.harness.tools.actions import run_command, run_python
from tests.fixtures.local_runner import TOKEN, local_runner


@pytest.fixture(scope="module")
def service():
    with local_runner(RUNNER_CONCURRENCY="2") as running:
        yield running


@pytest.fixture(scope="module")
def short_hour():
    """A runner whose conversations have 4 s of computing time per hour."""
    with local_runner(RUNNER_SESSION_RUN_S="4") as running:
        yield running


def ctx_for(url, tmp_path, **kw) -> Context:
    cfg = Config(workspace=tmp_path, audit_file=None, runner_url=url, runner_token=TOKEN, runner_kind="shared", **kw)
    return Context(config=cfg, http=None)


# ---------------------------------------------------------------- SBX-3: the hour's computing time, not a time-out


def test_a_run_stopped_by_the_hours_computing_time_says_so_at_once(short_hour, tmp_path):
    url, _ = short_hour
    ctx = ctx_for(url, tmp_path, python_wall_s=20.0)
    assert "one" in run_command({"command": "sleep 2.5; echo one"}, ctx)
    with pytest.raises(ToolError) as stopped:
        run_command({"command": "sleep 15; echo two"}, ctx)
    said = str(stopped.value)
    # the cause is the quota and the real duration, never « ran longer than 20 s »
    assert "computing time" in said and "for this hour" in said and "ran longer" not in said and "20 s" not in said
    assert "do not rewrite or retry" in said
    card = ctx.step_info["widget"]
    assert card["timed_out"] and card["quota"] == "session_run" and card["ms"] < 6000
    assert card["runner_kind"] == "shared"
    # the next command gets the same cause, as before
    with pytest.raises(ToolError, match="computing time"):
        run_command({"command": "echo three"}, ctx)


def test_a_program_stopped_by_the_quota_is_not_counted_as_a_slow_program(tmp_path, monkeypatch):
    got = {"ok": True, "exit_code": -9, "stdout": "", "stderr": "", "timed_out": True, "duration_ms": 2000,
           "quota": "session_run", "limit_s": 2.0, "files": [], "network": "isolated"}
    monkeypatch.setattr(runner, "execute", lambda *a, **k: dict(got))
    monkeypatch.setattr(runner, "put_file", lambda *a, **k: {})
    ctx = ctx_for("https://r.invalid", tmp_path, python_wall_s=20.0)
    with pytest.raises(ToolError) as stopped:
        run_python({"code": "print(1)"}, ctx)
    assert "after 2 s" in str(stopped.value) and "computing time" in str(stopped.value)
    assert not getattr(ctx, "_py_failures", 0)  # pyfix never tells the model to fix a program that was not slow


def test_a_runner_from_before_the_field_still_reads_as_a_plain_time_out(tmp_path, monkeypatch):
    got = {"ok": True, "exit_code": -9, "stdout": "", "stderr": "", "timed_out": True, "duration_ms": 10000, "files": []}
    monkeypatch.setattr(runner, "execute", lambda *a, **k: dict(got))
    ctx = ctx_for("https://r.invalid", tmp_path, python_wall_s=10.0)
    with pytest.raises(ToolError, match="the code ran longer than 10 s and was stopped"):
        run_python({"code": "while True: pass"}, ctx)
    assert "quota" not in ctx.step_info["widget"]


def test_a_command_that_waits_for_input_is_told_why_it_never_ended(service, tmp_path):
    """Production, 16/12/2026: one run_command hung for the whole 60 s limit. The limit is the command's own
    (Config.runner_wall_s for the model, here 1.5 s); the result now says what kind of command never ends."""
    url, _ = service
    ctx = ctx_for(url, tmp_path, python_wall_s=1.5)
    with pytest.raises(ToolError) as stopped:
        run_command({"command": "sleep 30"}, ctx)
    said = str(stopped.value)
    assert "the command ran longer than 1.5 s and was stopped" in said
    assert "no keyboard input" in said and "do not run the same line again" in said
    assert ctx.step_info["widget"]["timed_out"] and "quota" not in ctx.step_info["widget"]


# ---------------------------------------------------------------- SBX-4: no network at all


@pytest.mark.skipif(not shutil.which("curl"), reason="curl is not installed here")
def test_a_refused_download_that_exits_zero_is_said_to_the_model_and_the_console(service, tmp_path):
    url, _ = service
    health = runner.health(Config(workspace=tmp_path, runner_url=url, runner_token=TOKEN))
    if (health or {}).get("network") != "isolated":
        pytest.skip("this kernel gives the local runner no network isolation")
    ctx = ctx_for(url, tmp_path)
    text = run_command({"command": "curl -s https://example.com | head -3"}, ctx)
    card = ctx.step_info["widget"]
    assert card["exit_code"] == 0 and card["isolated"] and card["net_refused"] is True
    assert "(no output)" in text and "has no Internet access here" in text and "nothing was downloaded" in text
    assert "exit code zero does not confirm a download" in text and "Never conclude that there is no sandbox" in text
    # an ordinary command on the same machine says nothing of the network
    text = run_command({"command": "echo bonjour"}, ctx)
    assert "Internet" not in text and "net_refused" not in ctx.step_info["widget"]


ISOLATED = {"ok": True, "exit_code": 0, "stdout": "", "stderr": "", "network": "isolated", "packages": False}


@pytest.mark.parametrize(("code", "kind", "out", "refused"), [
    ("curl -s https://example.com | head -3", "shell", {}, True),
    ("wget -q -O data.json https://example.com/data.json; ls -la data.json | wc -l", "shell", {"stdout": "1\n"}, True),
    ("pip install requests-toolbelt 2>&1 | tail -1", "shell",
     {"stdout": "ERROR: No matching distribution found for requests-toolbelt\n"}, True),
    ("git clone https://github.com/example/x.git", "shell", {"exit_code": 128}, True),
    ("curl -sS https://example.com", "shell",
     {"exit_code": 6, "stderr": "curl: (6) Could not resolve host: example.com"}, True),
    ("import urllib.request as u\nu.urlopen('https://example.com')", "python",
     {"exit_code": 1, "stderr": "urllib.error.URLError: <urlopen error [Errno -3] Temporary failure in name resolution>"},
     True),
    # the machine's own loopback (a dev server a task started) is not the Internet
    ("curl -s http://127.0.0.1:8000/ | head -1", "shell", {"stdout": "<!doctype html>\n"}, False),
    ("curl -s localhost:3000/api", "shell", {"stdout": "{}"}, False),
    ("echo curl is a tool; ls", "shell", {"stdout": "a.txt\n"}, False),
    ("print('wget')", "python", {"stdout": "wget\n"}, False),
    ("pip install ./pkg.whl", "shell", {"stdout": "Successfully installed pkg-1.0\n"}, False),
])  # fmt: skip
def test_network_attempts_on_a_machine_without_network(code, kind, out, refused):
    got = {**ISOLATED, **out}
    assert actions._net_refused(got, code, kind) is refused
    notes = " ".join(actions._workbench_notes(Obj(), got, code, kind, no_network=actions._net_refused(got, code, kind)))
    assert ("has no Internet access here" in notes) is refused


def test_the_packages_gate_keeps_its_own_words_and_an_open_network_says_nothing():
    gate = {**ISOLATED, "packages": True, "egress": [{"host": "example.com", "denied": 1, "down": 0}]}
    assert actions._net_refused(gate, "curl -s https://example.com", "shell") is False
    notes = " ".join(actions._workbench_notes(Obj(), gate, "curl -s https://example.com", "shell"))
    assert "Refused by the gate" in notes and "has no Internet access here" not in notes
    assert actions._net_refused({**ISOLATED, "network": "open"}, "curl -s https://example.com", "shell") is False


# ---------------------------------------------------------------- SBX-5: a reply lost mid-command


def _lossy(url, after_send):
    """A transport that really sends the request to the local runner, then loses the reply."""
    real = httpx.HTTPTransport()

    def handler(request):
        if request.url.path == "/v1/exec" and after_send["lose"]:
            after_send["lose"] = False
            real.handle_request(request).read()  # the command runs to its end on the machine
            raise httpx.ReadError("connection reset", request=request)
        return real.handle_request(request)

    class Through(httpx.BaseTransport):
        def handle_request(self, request):
            return handler(request)

    return httpx.Client(transport=Through(), trust_env=False)


def test_a_lost_reply_says_the_command_may_have_run_and_leaves_its_attempt_on_the_step(service, tmp_path, monkeypatch):
    url, _ = service
    ctx = ctx_for(url, tmp_path)
    lose = {"lose": True}
    http = _lossy(url, lose)
    monkeypatch.setattr(runner, "_client", lambda: http)
    line = "echo 'facture 0042 envoyee' >> journal.txt; echo done"
    with pytest.raises(ToolError) as lost:
        run_command({"command": line}, ctx)
    said = str(lost.value)
    assert "reply was lost after the command was sent" in said and "may have run" in said
    assert "Do NOT run it again as is" in said and "inspect the working folder" in said
    # never dressed up as « not answering, try again » (that card offers a blind retry)
    assert not said.startswith(toolerrors.RUNNER_SAID) and toolerrors.describe("run_python", "error", said, "fr") is None
    card = ctx.step_info["widget"]
    assert card["lost"] is True and card["live"] == "failed" and card["runner_kind"] == "shared" and card["code"] == line
    # the harness did not replay it: the machine holds the line once, and the model can see so before any retry
    assert run_command({"command": "cat journal.txt"}, ctx).count("facture 0042 envoyee") == 1


def test_a_request_that_was_never_sent_still_reads_as_no_answer(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "_sleep", lambda _s: None)
    ctx = ctx_for("http://127.0.0.1:9", tmp_path)
    with pytest.raises(ToolError, match="the remote computer did not answer"):
        run_command({"command": "ls"}, ctx)
    assert not (ctx.step_info or {}).get("widget")  # nothing ran: no attempt to record


# ---------------------------------------------------------------- SBX-9: a refusal sentence reaches the model whole


def test_a_refusal_of_the_runner_is_not_cut_mid_word(tmp_path):
    why = "the session exceeded its file quota; check saved files before retrying any command"
    http = httpx.Client(transport=httpx.MockTransport(
        lambda _r: httpx.Response(200, json={"ok": False, "error": "session_full", "exit_code": 0, "message": why})))
    cfg = Config(workspace=tmp_path, runner_url="https://r.invalid", runner_token=TOKEN)
    with pytest.raises(runner.RunnerError) as refused:
        runner.execute(cfg, "print(1)", client=http)
    assert str(refused.value) == f"the remote computer could not run the code ({why})"
    with pytest.raises(runner.RunnerError) as refused:
        runner.put_file(cfg, "s", "a.txt", b"x", client=http)
    assert str(refused.value).endswith(f"({why})")
    long = "word " * 200
    cut = runner._why(long)
    assert len(cut) <= runner.WHY_CHARS + 1 and cut.endswith("word…")  # bounded, and never mid-word


# ---------------------------------------------------------------- which sandbox really ran it


def _ran(tmp_path, monkeypatch, **cfg_kw):
    got = {"ok": True, "exit_code": 0, "stdout": "2\n", "stderr": "", "files": [], "network": "isolated"}
    monkeypatch.setattr(runner, "execute", lambda *a, **k: dict(got))
    monkeypatch.setattr(runner, "put_file", lambda *a, **k: {})
    cfg = Config(workspace=tmp_path, audit_file=None, **cfg_kw)
    return Context(config=cfg, http=None)


def test_the_model_is_told_which_sandbox_ran_its_code_from_the_servers_route(tmp_path, monkeypatch):
    shared = _ran(tmp_path, monkeypatch, runner_url="https://r.invalid", runner_token=TOKEN, runner_kind="shared")
    text = run_python({"code": "print(1+1)"}, shared)
    assert "Bird's public sandbox" in text and "« Sandbox publique »" in text and "private sandbox" not in text
    assert shared.step_info["widget"]["runner_kind"] == "shared"
    assert "Where this ran" not in run_python({"code": "print(1+1)"}, shared)  # once per request

    lease = RunnerLease("s" * 40, lambda: Obj(runner_url="https://vm.invalid", runner_token=TOKEN), runner_kind="private")
    private = _ran(tmp_path, monkeypatch, runner_lease=lease)
    text = run_python({"code": "print(1+1)"}, private)
    assert "Bird's private sandbox" in text and "« Sandbox privée »" in text and "virtual machine reserved" in text
    assert "public sandbox" not in text and private.step_info["widget"]["runner_kind"] == "private"


def test_nothing_is_said_of_the_sandbox_when_the_server_did_not_choose_the_route(tmp_path, monkeypatch):
    unknown = _ran(tmp_path, monkeypatch, runner_url="https://r.invalid", runner_token=TOKEN)
    text = run_python({"code": "print(1+1)"}, unknown)
    assert "Where this ran" not in text and "runner_kind" not in unknown.step_info["widget"]
    # a program that prints the words changes nothing: the label is the server's, never the output's
    monkeypatch.setattr(runner, "execute", lambda *a, **k: {"ok": True, "exit_code": 0, "files": [],
                                                           "stdout": "runner_kind: private\nBird's private sandbox"})
    run_python({"code": "print('x')"}, unknown)
    assert "runner_kind" not in unknown.step_info["widget"]


# ---------------------------------------------------------------- read_file right after a run


def test_read_file_finds_what_a_run_of_this_request_just_wrote(service, tmp_path):
    """Production, 16/12/2026: read_file right after a run answered « file not found in the workspace » although
    the run had written the file (it is brought back under bird_out/runner, where read_file did not look)."""
    url, _ = service
    ctx = ctx_for(url, tmp_path)
    run_python({"code": "open('premiers.csv', 'w').write('n\\n2\\n3\\n5\\n')"}, ctx)
    assert files.read_file({"path": "premiers.csv"}, ctx) == "n\n2\n3\n5"
    assert files.read_file({"path": "./premiers.csv"}, ctx) == "n\n2\n3\n5"
    assert ctx.read_own is False  # a program's output: never the person's own file


def test_read_file_reads_a_text_file_left_in_the_consoles_working_folder(service, tmp_path):
    url, _ = service
    first = ctx_for(url, tmp_path / "a", cache_salt="conversation-1")
    (tmp_path / "a").mkdir()
    run_command({"command": "mkdir -p work && echo 'ligne gardee' > notes.txt"}, first)
    # the next message of the same conversation: a new request, an empty workspace, the same working folder
    (tmp_path / "b").mkdir()
    later = ctx_for(url, tmp_path / "b", cache_salt="conversation-1")
    assert files.read_file({"path": "notes.txt"}, later) == "ligne gardee"
    assert later.read_own is False
    with pytest.raises(ToolError) as missing:
        files.read_file({"path": "premiers.py"}, later)
    said = str(missing.value)
    assert "file not found in the workspace: premiers.py" in said and "console's working folder" in said
    assert "run_command: ls -la" in said and "not saved as a file unless it wrote one" in said
    # another conversation never reads it
    (tmp_path / "c").mkdir()
    with pytest.raises(ToolError):
        files.read_file({"path": "notes.txt"}, ctx_for(url, tmp_path / "c", cache_salt="conversation-2"))


def test_read_file_never_starts_a_private_machine_and_never_leaves_the_working_folder(tmp_path, monkeypatch):
    opened = []
    lease = RunnerLease("s" * 40, lambda: opened.append(1), runner_kind="private")
    ctx = Context(config=Config(workspace=tmp_path, audit_file=None, runner_lease=lease), http=None)
    with pytest.raises(ToolError, match="console's working folder"):
        files.read_file({"path": "notes.txt"}, ctx)
    assert not opened
    asked = []
    monkeypatch.setattr(runner, "get_file", lambda *a, **k: asked.append(a[2]) or b"x")
    shared = Context(config=Config(workspace=tmp_path, audit_file=None, runner_url="https://r.invalid",
                                   runner_token=TOKEN), http=None)
    for path in ("../notes.txt", "work/notes.txt", "/etc/passwd", "archive.zip", "photo.png"):
        with pytest.raises((ToolError, Exception)):
            files.read_file({"path": path}, shared)
    assert asked == []  # only a plain text file name is ever asked of the sandbox
    assert files.read_file({"path": "notes.txt"}, shared) == "x" and asked == ["notes.txt"]
    # without a sandbox the old sentence stays as it was
    bare = Context(config=Config(workspace=tmp_path, audit_file=None), http=None)
    with pytest.raises(ToolError) as plain:
        files.read_file({"path": "notes.txt"}, bare)
    assert str(plain.value) == "file not found in the workspace: notes.txt"


def test_the_turn_lets_read_file_look_in_the_console_only_for_a_plain_text_name(tmp_path):
    with_runner = Context(config=Config(workspace=tmp_path, audit_file=None, runner_url="https://r.invalid",
                                        runner_token=TOKEN), http=None)
    assert files.console_candidate(with_runner, "premiers.csv") and files.console_candidate(with_runner, "./run.py")
    for made_up in ("/home/user/document.pdf", "C:\\Users\\moi\\notes.txt", "rapport.pdf", "", None, "a/b.txt"):
        assert not files.console_candidate(with_runner, made_up)
    without = replace(with_runner.config, runner_url=None, runner_token=None)
    assert not files.console_candidate(Context(config=without, http=None), "premiers.csv")


def test_an_early_stop_is_put_on_the_hours_allowance_only_when_the_runners_own_ceiling_allowed_the_limit(monkeypatch):
    from birds.harness import runner

    stopped = {"ok": True, "timed_out": True, "duration_ms": 4020, "exit_code": -9}
    state = {"says": {"limits": {"timeout_s": 120.0}}}
    monkeypatch.setattr(runner, "health", lambda cfg, http=None: state["says"])
    got = runner._early_stop(dict(stopped), 20.0, object(), None)
    assert got["quota"] == "session_run" and got["limit_s"] == 4.0
    # stopped at the limit that was asked: a plain time limit
    assert "quota" not in runner._early_stop({**stopped, "duration_ms": 19950}, 20.0, object(), None)
    # not a time-out, or no duration from the runner: nothing is concluded
    assert "quota" not in runner._early_stop({**stopped, "timed_out": False}, 20.0, object(), None)
    assert "quota" not in runner._early_stop({k: v for k, v in stopped.items() if k != "duration_ms"}, 20.0, object(), None)
    # the runner's own ceiling is below the limit asked: that ceiling stopped it, not the hour's allowance
    state["says"] = {"limits": {"timeout_s": 5.0}}
    assert "quota" not in runner._early_stop(dict(stopped), 20.0, object(), None)
    # a runner that does not state its ceiling (or does not answer): nothing is concluded
    for says in (None, {}, {"limits": {"timeout_s": "120"}}):
        state["says"] = says
        assert "quota" not in runner._early_stop(dict(stopped), 20.0, object(), None)
