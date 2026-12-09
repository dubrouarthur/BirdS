"""Bird Runner (deploy/runner/runner.py) and its client (birds/harness/runner.py): the remote computer of
run_python. The service is started for real on a local port; nothing here needs a network."""

import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

from birds.harness import runner
from birds.harness.config import Config, Context, python_on
from birds.harness.guard import ToolError
from birds.harness.tools.actions import run_python

ROOT = Path(__file__).resolve().parents[1]
TOKEN = "test-token-0123456789abcdefgh"


def _port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def service(tmp_path_factory):
    work, port = tmp_path_factory.mktemp("runner-work"), _port()
    env = {"PATH": os.environ.get("PATH", ""), "RUNNER_TOKEN": TOKEN, "RUNNER_WORK": str(work), "PORT": str(port),
           "RUNNER_CONCURRENCY": "2"}  # fmt: skip
    p = subprocess.Popen([sys.executable, "-I", str(ROOT / "deploy/runner/runner.py")], env=env,
                         stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)  # fmt: skip
    url = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            if httpx.get(url + "/healthz", timeout=1).status_code == 200:
                break
        except httpx.HTTPError:
            time.sleep(0.1)
    else:
        p.kill()
        pytest.skip("the runner did not start here")
    yield url, work
    p.kill()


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
    assert h["ok"] and h["network"] in ("isolated", "open") and h["user"] in ("sandbox", "same")


def test_token_is_required(service):
    url, _ = service
    assert post(url, {"session": "a", "code": "print(1)"}, token="nope").status_code == 401
    assert httpx.post(url + "/v1/exec", json={"session": "a", "code": "print(1)"}, timeout=5).status_code == 401
    assert post(url, {"session": "a", "code": "print(1)"}, token=TOKEN + "x").status_code == 401


def test_runs_python_and_shell_and_keeps_the_session_folder(service):
    url, _ = service
    r = post(url, {"session": "s1", "code": "open('note.txt','w').write('bonjour')\nprint(6*7)"}).json()
    assert r["ok"] and r["exit_code"] == 0 and r["stdout"].strip() == "42"
    assert {"name": "note.txt", "bytes": 7} in r["files"]
    r = post(url, {"session": "s1", "kind": "shell", "code": "cat note.txt"}).json()
    assert r["stdout"] == "bonjour"
    r = post(url, {"session": "s2", "kind": "shell", "code": "ls"}).json()  # another session: another folder
    assert r["stdout"] == "" and r["files"] == []


def test_child_environment_holds_no_secret(service):
    url, _ = service
    r = post(url, {"session": "env", "code": "import os, json; print(json.dumps(dict(os.environ)))"}).json()
    env = json.loads(r["stdout"])
    assert TOKEN not in json.dumps(env) and "RUNNER_TOKEN" not in env
    assert set(env) <= {"PATH", "LANG", "HOME", "TMPDIR", "PYTHONDONTWRITEBYTECODE", "MPLBACKEND", "PYTHONIOENCODING",
                        "LC_CTYPE"}  # fmt: skip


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
    # a later step of the same conversation finds the file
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
