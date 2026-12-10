"""Bird Runner v8 (deploy/runner/runner.py, docs/RUNNER.md « Tâches en arrière-plan »): a long command started in the
background, read by pages, stopped; a run that joins it reaches the server it started on its loopback. The service is
started for real on a local port, like tests/test_runner_v5.py."""

import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[1]
TOKEN = "test-token-0123456789abcdefgh"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


def _port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def computer():
    work = Path(tempfile.mkdtemp(prefix="bird-runner-bg-", dir="/var/tmp" if os.path.isdir("/var/tmp") else None))
    os.chmod(work, 0o711)
    port = _port()
    env = {"PATH": os.environ.get("PATH", ""), "RUNNER_TOKEN": TOKEN, "RUNNER_WORK": str(work), "PORT": str(port),
           "RUNNER_CONCURRENCY": "3", "RUNNER_BG_PER_SESSION": "2", "RUNNER_BG_MAX_S": "20"}  # fmt: skip
    p = subprocess.Popen([sys.executable, "-I", str(ROOT / "deploy/runner/runner.py")], env=env,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)  # fmt: skip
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
    yield url
    p.kill()
    p.wait()
    shutil.rmtree(work, ignore_errors=True)


def bg(url, session, **body):
    r = httpx.post(url + "/v1/bg", json={"session": session, **body}, headers=AUTH, timeout=30)
    return r.status_code, r.json()


def until(url, session, tid, done=lambda v: v["status"] != "running", wait=15.0):
    end = time.monotonic() + wait
    while True:
        v = bg(url, session, action="read", id=tid, offset=0)[1]
        if done(v) or time.monotonic() > end:
            return v
        time.sleep(0.2)


def test_health_says_background_tasks_are_offered(computer):
    h = httpx.get(computer + "/healthz", timeout=5).json()
    assert h["version"] >= 8 and h["background"]["per_session"] == 2 and h["background"]["max_s"] == 20


def test_a_task_runs_in_the_background_and_is_read_by_pages(computer):
    code, got = bg(computer, "bg-a", action="start", code="for i in 1 2 3; do echo line-$i; sleep 0.2; done; exit 3")
    assert code == 200 and got["status"] == "running" and got["id"].startswith("b")
    v = until(computer, "bg-a", got["id"])
    assert v["status"] == "done" and v["exit_code"] == 3 and v["text"].split() == ["line-1", "line-2", "line-3"]
    # a page: from an offset, at most ``limit`` bytes, and where the next one starts
    page = bg(computer, "bg-a", action="read", id=got["id"], offset=7, limit=7)[1]
    assert page["text"] == "line-2\n" and page["next"] == 14 and page["size"] == 21
    # another session sees nothing of it
    assert bg(computer, "bg-b", action="read", id=got["id"])[0] == 404


def test_a_run_joins_the_task_and_reaches_its_server(computer):
    h = httpx.get(computer + "/healthz", timeout=5).json()
    serve = "mkdir -p site && echo '<h1>Atelier</h1>' > site/index.html && cd site && exec python3 -m http.server 8777"
    code, got = bg(computer, "bg-srv", action="start", code=serve)
    assert code == 200
    until(computer, "bg-srv", got["id"], done=lambda v: "Serving" in v["text"] or v["status"] != "running", wait=10)
    r = httpx.post(computer + "/v1/exec", headers=AUTH, timeout=30, json={
        "session": "bg-srv", "kind": "shell", "join": got["id"], "timeout": 10,
        "code": "curl -sS -m 3 http://127.0.0.1:8777/index.html"})  # fmt: skip
    assert r.status_code == 200 and "<h1>Atelier</h1>" in r.json()["stdout"], r.json()
    if h.get("loopback"):  # separate namespaces: a run that does not join has a loopback of its own
        alone = httpx.post(computer + "/v1/exec", headers=AUTH, timeout=30, json={
            "session": "bg-srv", "kind": "shell", "timeout": 10,
            "code": "curl -sS -m 2 http://127.0.0.1:8777/ >/dev/null 2>&1 && echo REACHED; echo end"}).json()  # fmt: skip
        assert "REACHED" not in alone["stdout"]
    # the server printed its log in the task's output; stop ends it, and a join then is refused
    stopped = bg(computer, "bg-srv", action="stop", id=got["id"])[1]
    assert stopped["status"] == "stopped" and stopped["exit_code"] is None
    v = until(computer, "bg-srv", got["id"])
    assert "GET /index.html" in v["text"]
    r = httpx.post(computer + "/v1/exec", headers=AUTH, timeout=30, json={
        "session": "bg-srv", "kind": "shell", "join": got["id"], "code": "true"})  # fmt: skip
    assert r.status_code == 409 and r.json()["error"] == "not_running"


def test_limits_per_session_and_in_time(computer):
    ids = [bg(computer, "bg-cap", action="start", code="sleep 30")[1]["id"] for _ in range(2)]
    code, got = bg(computer, "bg-cap", action="start", code="sleep 30")
    assert code == 429 and got["error"] == "bg_full"
    listed = bg(computer, "bg-cap", action="list")[1]["tasks"]
    assert {t["id"] for t in listed} == set(ids) and all(t["status"] == "running" for t in listed)
    for tid in ids:
        bg(computer, "bg-cap", action="stop", id=tid)
    assert bg(computer, "bg-cap", action="start", code="true")[0] == 200  # a slot is free again
    # the runner's own ceiling (RUNNER_BG_MAX_S=20 here, asked 2): timed out, killed
    tid = bg(computer, "bg-time", action="start", code="echo go; sleep 30", timeout=2)[1]["id"]
    v = until(computer, "bg-time", tid, wait=10)
    assert v["status"] == "timed_out" and v["text"].strip() == "go"


def test_bad_requests_are_refused(computer):
    assert bg(computer, "bg-x", action="start", code="  ")[0] == 400
    assert bg(computer, "bg-x", action="nope")[0] == 400
    r = httpx.post(computer + "/v1/exec", headers=AUTH, timeout=30, json={
        "session": "bg-x", "kind": "python", "join": "b12345678", "code": "print(1)"})  # fmt: skip
    assert r.status_code == 400  # only a shell command joins a task
    r = httpx.post(computer + "/v1/bg", json={"session": "bg-x", "action": "list"}, timeout=10)
    assert r.status_code == 401


def test_the_work_loop_serves_a_project_in_the_background_and_checks_it(computer, tmp_path, monkeypatch):
    """The work tools on the real service: the project's server started in the background, a foreground run reaches
    it on the loopback, its log is read by pages, and the turn's end stops it."""
    from birds.harness import runner
    from birds.harness.config import Config
    from birds.web import codegit_tools, codegit_web

    monkeypatch.setattr(runner, "_FEATURES", {})
    monkeypatch.delenv("BIRD_WORK_BG", raising=False)
    store = codegit_web.Store(tmp_path / "p", b"s" * 32)
    token, repo = store.new("Atelier", {"kind": "zip"})
    repo.commit({"index.html": b"<h1>Atelier</h1>\n"}, "v1")
    st, live = {}, {}
    cfg = Config(workspace=tmp_path, audit_file=None, runner_url=computer, runner_token=TOKEN, runner_wall_s=20)
    tools = {t.name: t for t in codegit_tools.work_tools(store, token, cfg=cfg, state=st, live=live)}
    out = tools["project_run"].run({"command": "python3 -m http.server 8790", "background": True})
    tid = next(iter(st["bg"]))
    assert f"task {tid}" in out
    page = ""
    for _ in range(20):
        got = tools["project_run"].run({"command": "curl -sS -m 2 http://127.0.0.1:8790/index.html"})
        if "<h1>Atelier</h1>" in got:
            page = got
            break
        time.sleep(0.3)
    assert "<h1>Atelier</h1>" in page and "[exit code 0]" in page
    log = tools["project_output"].run({"id": tid, "wait_s": 2})
    assert "GET /index.html" in log and "running for" in log
    live["bg_end"]([])
    assert st["bg"][tid]["status"] == "stopped"
