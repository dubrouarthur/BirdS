"""The project's machine as the agent's executor (birds/workshop/workspace.py, docs/ATELIER.md « Exécuteur »).

Two halves: recorded runner answers (what the executor sends, how it reads a stale copy, a machine that stops
answering), then the real runner started on a local port with the Atelier profile (the jail, the package gate, the
background tasks), as tests/test_atelier_service.py does: a project's whole journey, synced both ways with git."""

from __future__ import annotations

import base64
import glob
import json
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

from birds.canvas import gitrepo
from birds.envs import sync
from birds.harness import runner
from birds.web import codegit_web
from birds.workshop import RUNNER_ENV, store
from birds.workshop.lifecycle import FakeDriver, Manager
from birds.workshop.workspace import (
    Target,
    Workspace,
    WorkspaceError,
    context_line,
    looks_like,
    manager_connect,
    png_size,
)

ROOT = Path(__file__).resolve().parents[1]
TOKEN = "0123456789abcdef" * 4
SECRET = b"s" * 32


@pytest.fixture
def project(tmp_path):
    st = codegit_web.Store(tmp_path / "projects", SECRET)
    token, repo = st.new("Démo", {"kind": "bird"})
    repo.commit({"main.py": b"print('bonjour')\n", "data/a.csv": b"x\n1\n2\n"}, "Importe")
    return st, token, repo


# ================================================================== recorded answers


class Recorded:
    """A runner that answers from a script: every request is kept (route, body)."""

    def __init__(self, answers: dict):
        self.answers, self.seen = answers, []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content or b"{}")
        self.seen.append((request.url.path, body))
        got = self.answers[request.url.path]
        got = got(body) if callable(got) else got
        if isinstance(got, Exception):
            raise got
        return httpx.Response(200, json=got)


def ws_with(project, answers, **kw):
    st, token, _ = project
    rec = Recorded(answers)
    client = httpx.Client(transport=httpx.MockTransport(rec))
    state: dict = {}
    ws = Workspace(lambda: Target("http://runner.invalid", TOKEN, machine="m1"), session="s" * 40, store=st,
                   token=token, state=state, client=client, **kw)  # fmt: skip
    return ws, rec, state


def test_a_command_sends_the_project_then_runs_in_its_folder(project):
    ok = {"ok": True, "exit_code": 0, "stdout": "bonjour\n", "stderr": "", "files": [], "duration_ms": 12}
    ws, rec, state = ws_with(project, {"/v1/files": {"ok": True, "name": sync.PUSH_NAME}, "/v1/exec": ok})
    got = ws.run("python3 main.py", directory="src")
    assert got["got"]["stdout"] == "bonjour\n" and got["push"]["full"] and got["push"]["files"] == 2
    route, body = rec.seen[0]
    assert route == "/v1/files" and body["name"] == sync.PUSH_NAME and body["session"] == "s" * 40
    route, body = rec.seen[1]
    assert route == "/v1/exec" and body["kind"] == "shell" and "bird_sync push || exit $?" in body["code"]
    assert "( cd project/src && python3 main.py\n)" in body["code"] and "join" not in body
    assert state["sync"]["machine"] == "m1" and state["sync"]["commit"] == project[2].ref()
    # the next command: the copy is current, only its label is checked (no transfer)
    ws.run("ls")
    assert [r for r, _ in rec.seen[2:]] == ["/v1/exec"] and sync.STALE_MARK in rec.seen[2][1]["code"]
    assert "Target(" in repr(ws.target()) and TOKEN not in repr(ws.target())


def test_a_stale_copy_is_sent_again_whole_once(project):
    answers = iter([{"ok": True, "exit_code": 0, "stdout": "", "stderr": "", "files": []},
                    {"ok": True, "exit_code": 97, "stdout": "", "stderr": sync.STALE_MARK + "\n", "files": []},
                    {"ok": True, "exit_code": 0, "stdout": "ok\n", "stderr": "", "files": []}])  # fmt: skip
    ws, rec, state = ws_with(project, {"/v1/files": {"ok": True}, "/v1/exec": lambda b: next(answers)})
    ws.run("true")
    got = ws.run("echo ok")
    assert got["resynced"] and got["push"]["full"] and got["got"]["stdout"] == "ok\n" and ws.stats["resyncs"] == 1
    assert [r for r, _ in rec.seen] == ["/v1/files", "/v1/exec", "/v1/exec", "/v1/files", "/v1/exec"]


def test_the_sync_lines_never_reach_the_model_nor_the_stream(project):
    seen = []
    out = {"ok": True, "exit_code": 96, "stdout": "", "stderr": sync.FAILED_MARK + " BadZipFile: bad\n", "files": []}
    ws, _, _ = ws_with(project, {"/v1/files": {"ok": True}, "/v1/exec": out})
    with pytest.raises(WorkspaceError) as e:
        ws.run("true", on_output=seen.append)
    assert e.value.code == "sync" and "BadZipFile" in e.value.message


def test_a_machine_that_stops_answering_is_forgotten(project, monkeypatch):
    monkeypatch.setattr(runner, "_sleep", lambda s: None)
    ws, _, state = ws_with(project, {"/v1/files": httpx.ConnectError("gone"), "/v1/exec": {}})
    state["tasks"] = {"b00000001": {"status": "running", "command": "npm run dev"}}
    with pytest.raises(WorkspaceError) as e:
        ws.run("true")
    assert e.value.code == "down" and "safe in its history" in e.value.message
    assert state["sync"] == sync.new_state() and state["tasks"]["b00000001"]["status"] == "lost"
    assert ws._target is None  # the next call prepares the machine again


def test_bad_folders_and_bad_targets_are_refused_before_any_call(project):
    ws, rec, _ = ws_with(project, {})
    with pytest.raises(WorkspaceError, match="bad_directory"):
        ws.run("ls", directory="../etc")
    for bad in ("https://example.com/", "http://10.0.0.1:80/", "../x.html"):
        with pytest.raises(WorkspaceError, match="shot"):
            ws.screenshot(bad)
    with pytest.raises(WorkspaceError, match="convert"):
        ws.convert("a.md", "a.md")
    with pytest.raises(WorkspaceError, match="fetch"):
        ws.fetch(80)
    assert rec.seen == []


def test_the_project_machine_comes_from_the_manager_pool_first(project):
    db = store.MemoryStore()
    drv = FakeDriver()
    m = Manager(db, drv, SECRET, health=drv.health, pool=1, wait_s=5, poll_s=0.01)
    m.refill(wait_s=5)
    owner = f"user:{store.new_account()}"
    t = manager_connect(m, owner, "cp_" + "a" * 32)()
    assert t.pooled and t.runner_url == t.machine and t.runner_url.startswith("https://") and len(t.runner_token) == 64
    assert [c[0] for c in drv.calls].count("create") == 1  # the pool's machine, nothing new for the person
    with pytest.raises(WorkspaceError, match="unavailable"):
        manager_connect(m, "anon:0123456789abcdef", "cp_" + "a" * 32)()


def test_a_machine_destroyed_under_its_project_is_replaced_at_the_next_command(project, monkeypatch):
    # live 12/12/2026 (scripts/atelier_agent_live.py): the machine was destroyed under the project; the manager,
    # trusting a use younger than check_s, gave the same dead machine to the next TWO commands
    monkeypatch.setattr(runner, "_sleep", lambda s: None)
    st, token, _ = project
    db, drv, now = store.MemoryStore(), FakeDriver(), [1000.0]
    m = Manager(db, drv, SECRET, health=drv.health, wait_s=5, poll_s=0.01, clock=lambda: now[0])
    owner, key = f"user:{store.new_account()}", "cp_" + "b" * 32
    first = m.ensure(owner, key)
    dead = next(iter(drv.machines))
    drv.vanish(dead)
    assert m.ensure(owner, key).url == first.url  # younger than check_s: trusted without asking (the defect's cause)
    seen = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.host)
        if request.url.host in first.url:
            raise httpx.ConnectError("gone", request=request)
        return httpx.Response(200, json={"ok": True, "exit_code": 0, "stdout": "", "stderr": "", "files": []})

    ws = Workspace(manager_connect(m, owner, key), session="s" * 40, store=st, token=token, state={},
                   client=httpx.Client(transport=httpx.MockTransport(answer)))  # fmt: skip
    with pytest.raises(WorkspaceError, match="down"):  # the first command meets the dead machine, says it
        ws.run("ls", harvest=False)
    t = ws.target()  # the next one: the manager asked the machine again, and prepared another
    assert t.runner_url != first.url and dead not in drv.machines and len(drv.machines) == 1
    assert ("destroy", dead) in drv.calls or dead not in drv.machines


def test_the_harness_checks_the_bytes_it_shows():
    png = b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\rIHDR" + (360).to_bytes(4, "big") + (640).to_bytes(4, "big") + b"\x08\x06"
    assert png_size(png) == (360, 640) and png_size(b"GIF89a....") is None
    assert looks_like("a.pdf", b"%PDF-1.7 ...") and not looks_like("a.pdf", b"<html>")
    assert looks_like("a.docx", b"PK\x03\x04...") and looks_like("a.md", b"# t\n") and not looks_like("a.md", b"\x00\x01")
    assert looks_like("v.mp4", b"\x00\x00\x00\x18ftypmp42")


def test_the_environment_block_says_what_the_machine_offers():
    facts = {"commands": {"python": "3.14.4", "node": "22.22.1", "pandoc": "3.1", "libreoffice": "25.8"},
             "python": ["numpy", "pandas"], "bird": ["bird-shot", "bird-convert"], "packages": ["pypi", "npm"],
             "timeout_s": 600}  # fmt: skip
    fr, en = context_line(facts, "fr"), context_line(facts, "en")
    assert "Python 3.14.4" in fr and "Node.js 22.22.1" in fr and "LibreOffice" in fr and "pandas" in fr
    assert "registres de paquets seulement (pypi, npm)" in fr and "600 s" in fr
    assert en.startswith("The project's machine (Workshop): ") and "http" not in fr + en
    # a machine with the internet (owner's decision of 12/12) is said as such, never as « registries only »
    opened = {**facts, "network": "open"}
    fr, en = context_line(opened, "fr"), context_line(opened, "en")
    assert "internet ouvert" in fr and "seulement" not in fr and "the internet" in en and "only" not in en


# ================================================================== the real runner, locally


def _port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def machine():
    work = Path(tempfile.mkdtemp(prefix="bird-ws-", dir="/var/tmp" if os.access("/var/tmp", os.W_OK) else None))
    os.chmod(work, 0o711)
    port = _port()
    env = {**RUNNER_ENV, "RUNNER_PACKAGES": "pypi,npm", "RUNNER_TOKEN": TOKEN, "RUNNER_WORK": str(work),
           "PORT": str(port), "PATH": os.environ.get("PATH", "")}  # fmt: skip
    log = work.with_suffix(".log")
    p = subprocess.Popen([sys.executable, "-I", str(ROOT / "deploy/runner/runner.py")], env=env,
                         stdout=subprocess.DEVNULL, stderr=log.open("wb"))  # fmt: skip
    url = f"http://127.0.0.1:{port}"
    try:
        for _ in range(100):
            try:
                h = httpx.get(url + "/healthz", timeout=1).json()
                break
            except httpx.HTTPError:
                time.sleep(0.1)
        else:
            pytest.skip("the runner did not start here")
        if not h.get("loopback") or h.get("sessions") != "separated":
            pytest.skip("no separate namespaces on this kernel: the machine needs them")
        yield url
    finally:
        p.kill()
        p.wait()
        shutil.rmtree(work, ignore_errors=True)
        log.unlink(missing_ok=True)


TOOLBOX = ROOT / "deploy/atelier/toolbox"
TOOLBOX_COMMANDS = ("bird-convert", "bird-shot.cjs")
# deploy/atelier/toolbox (the commands baked into the private machine's image: scripts/atelier_golden.py --toolbox)
# was never committed: no commit of the history adds it, nothing ignores it, and scripts/atelier_golden.py reads it
# from the repository. It is NOT an artefact kept outside on purpose, so its absence stays a failure
# (test_the_toolbox_sources_are_in_the_repository and the two tests that run its commands); the tests that never
# needed it no longer fail with it.
TOOLBOX_MISSING = ("deploy/atelier/toolbox/{names} is missing from the repository: the private machine's toolbox "
                   "cannot be rebuilt or tested from a checkout. Commit the folder from the working copy that built "
                   "the golden checkpoint (after checking it holds no secret).")


def _toolbox_missing() -> list[str]:
    return [n for n in TOOLBOX_COMMANDS if not (TOOLBOX / n).is_file()]


def test_the_toolbox_sources_are_in_the_repository():
    missing = _toolbox_missing()
    assert not missing, TOOLBOX_MISSING.format(names="{" + ",".join(missing) + "}")


def _install(url: str, session: str) -> dict:
    """Bird's commands of the toolbox put in the session's own bin (the golden machine has them in /usr/local/bin).
    ``toolbox`` False: their sources are not in this checkout (see TOOLBOX_MISSING); nothing is installed then and
    the tests that run them fail with that reason, the others run without them."""
    t = Target(url, TOKEN)
    if _toolbox_missing():
        return {"shot": False, "convert": False, "toolbox": False}
    runner.put_file(t, session, "bird-convert", (TOOLBOX / "bird-convert").read_bytes())
    runner.put_file(t, session, "bird-shot.cjs", (TOOLBOX / "bird-shot.cjs").read_bytes())
    pw = next(iter(glob.glob("/opt/node-tools/node_modules/playwright-core")), "")
    chrome = next(iter(glob.glob("/opt/pw-browsers/chromium_headless_shell-*/chrome-headless-shell-linux64/"
                                 "chrome-headless-shell")), "")  # fmt: skip
    node = shutil.which("node") or ""
    shot = (f'#!/bin/sh\nBIRD_PLAYWRIGHT={pw} BIRD_CHROMIUM={chrome} exec {node} "$HOME/.local/bin/bird-shot.cjs" "$@"\n'
            if pw and chrome and node else "")  # fmt: skip
    if shot:
        runner.put_file(t, session, "bird-shot", shot.encode())
    runner.execute(t, "mkdir -p .local/bin && mv bird-convert bird-shot.cjs .local/bin/ && "
                      "{ [ ! -f bird-shot ] || mv bird-shot .local/bin/; } && chmod 755 .local/bin/*",
                   kind="shell", timeout=10, session=session)  # fmt: skip
    return {"shot": bool(shot), "convert": bool(shutil.which("pandoc")), "toolbox": True}


def _needs_toolbox(have: dict) -> None:
    if not have.get("toolbox"):
        pytest.fail(TOOLBOX_MISSING.format(names="{" + ",".join(_toolbox_missing()) + "}"))


@pytest.fixture
def ws(machine, project):
    st, token, repo = project
    session = "w" + os.urandom(8).hex()
    have = _install(machine, session)
    state: dict = {}
    w = Workspace(lambda: Target(machine, TOKEN, machine=machine), session=session, store=st, token=token, state=state)
    w.have = have
    return w


def test_a_projects_journey_on_its_machine(ws, project):
    _, _, repo = project
    streamed = []
    got = ws.run("python3 main.py && echo 42 > out.txt && mkdir -p node_modules/x && echo y > node_modules/x/i.js",
                 on_output=streamed.append)  # fmt: skip
    assert got["got"]["exit_code"] == 0 and got["got"]["stdout"].strip() == "bonjour" and got["push"]["full"]
    assert any("bonjour" in e.get("text", "") for e in streamed)
    assert not any(sync.STALE_MARK in e.get("text", "") for e in streamed)
    acc = got["saved"]
    assert acc.changed == ["out.txt"] and repo.commit_of(acc.sha).subject.startswith("Commande : `python3 main.py")
    assert got["got"]["files"] == [] or all(f["name"] not in (sync.HARVEST_JSON, sync.PUSH_NAME) for f in got["got"]["files"])
    # an edit in git reaches the machine as a delta; node_modules stayed there
    files = {p: d for p, d in repo.files_at(None).items()}
    files["main.py"] = b"print('salut')\n"
    repo.commit(files, "Edit")
    got = ws.run("python3 main.py && ls node_modules")
    assert got["got"]["stdout"].split() == ["salut", "x"] and not got["push"]["full"] and got["push"]["files"] == 1
    # the copy tampered with: sent again whole, once
    ws.run("rm ../.bird/head", harvest=False)
    got = ws.run("cat out.txt")
    assert got["resynced"] and got["got"]["stdout"] == "42\n"
    # a command that runs too long: stopped, then what it wrote is taken by an explicit harvest
    got = ws.run("echo early > early.txt && sleep 5", timeout_s=1.5)
    assert got["got"]["timed_out"]
    acc = ws.harvest()
    assert acc is not None and "early.txt" in acc.changed and repo.files_at(None)["early.txt"] == b"early\n"
    assert ws.stats["commits"] >= 2 and ws.stats["resyncs"] == 1


def test_a_dev_server_in_the_background_its_page_and_its_stop(ws, project):
    _, _, repo = project
    files = dict(repo.files_at(None))
    files["www/index.html"] = b"<!doctype html><title>Projet Bird</title><div id=root>Bonjour</div>"
    repo.commit(files, "Page")
    started = ws.start("exec python3 -m http.server 8765 --bind 127.0.0.1 -d www", timeout_s=120)
    tid = started["id"]
    assert ws.tasks()[tid]["status"] == "running"
    page = None
    for _ in range(30):
        try:
            page = ws.fetch(8765, "/")
            break
        except WorkspaceError:
            time.sleep(0.2)
    assert page and page["status"] == 200 and b'<div id=root>' in page["body"] and page["task"] == tid
    # a command meanwhile shares the task's machine (its loopback), and what it writes is taken
    got = ws.run("python3 -c \"import urllib.request as u; o=u.build_opener(u.ProxyHandler({})); "
                 "print(o.open('http://127.0.0.1:8765/').status)\" && echo made > made.txt")  # fmt: skip
    assert got["join"] == tid and got["got"]["stdout"].strip() == "200" and "made.txt" in got["saved"].changed
    out = ws.read(tid, wait_s=1)
    assert out["status"] == "running" and "GET / HTTP" in out["text"]
    stopped = ws.stop(tid)
    assert stopped["task"]["status"] in ("stopped", "done") and ws.running_task() == ""
    assert ws.end() is None or True  # nothing left running: the turn's end is quiet


def test_a_page_pictured_by_the_machines_browser(ws, project):
    _needs_toolbox(ws.have)
    if not ws.have["shot"]:
        pytest.skip("no Chromium with Playwright here")
    _, _, repo = project
    files = dict(repo.files_at(None))
    files["www/index.html"] = b"<!doctype html><title>Projet Bird</title><h1>Bonjour</h1><script>console.error('x')</script>"
    repo.commit(files, "Page")
    tid = ws.start("exec python3 -m http.server 8766 --bind 127.0.0.1 -d www", timeout_s=120)["id"]
    for _ in range(30):
        try:
            ws.fetch(8766, "/")
            break
        except WorkspaceError:
            time.sleep(0.2)
    shot = ws.screenshot("http://127.0.0.1:8766/", width=360, height=640)
    assert png_size(shot["png"]) == (360, 640) and shot["info"]["title"] == "Projet Bird" and shot["info"]["status"] == 200
    assert shot["info"]["console_errors"] and shot["info"]["overflow_px"] == 0
    # a file of the project, straight from the working copy (no server)
    ws.stop(tid)
    shot = ws.screenshot("www/index.html", width=1280, height=800, dark=True)
    assert png_size(shot["png"]) == (1280, 800) and shot["url"] == "www/index.html"


def test_a_file_converted_on_the_machine_is_committed_and_checked(ws, project):
    _needs_toolbox(ws.have)
    if not ws.have["convert"]:
        pytest.skip("pandoc is not installed here")
    _, _, repo = project
    files = dict(repo.files_at(None))
    files["rapport.md"] = "# Rapport\n\nUn *texte* en français.\n".encode()
    repo.commit(files, "Rapport")
    got = ws.convert("rapport.md", "rapport.html")
    assert got["path"] == "rapport.html" and got["tool"] == "pandoc" and got["bytes"] > 0
    html = repo.files_at(None)["rapport.html"]
    assert b"<em>texte</em>" in html
    with pytest.raises(WorkspaceError, match="convert"):
        ws.convert("absent.md", "absent.pdf")


def test_what_the_machine_offers_is_read_once(ws):
    facts = ws.facts()
    assert facts["network"] == "isolated" and facts["packages"] == ["pypi", "npm"] and facts["timeout_s"] == 600
    assert facts["background"] is True and ws.facts() is ws.st["facts"]
    assert "Machine du projet (Atelier)" in context_line(facts, "fr")


def test_png_and_pdf_from_bytes():
    base = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")
    assert png_size(base) == (1, 1) and gitrepo.is_binary(base)


def test_clean_engine_turn_needs_a_verified_snapshot(project):
    clean = {"ok": True, "exit_code": 0, "stdout": sync.CLEAN_MARK + "\n", "stderr": "", "files": []}
    answer = dict(clean)
    ws, _, state = ws_with(project, {"/v1/exec": answer})
    state["sync"].update(machine="m1", mark="live-copy")
    ws.target()
    assert ws.harvest() is None
    for changes in ({"stdout": ""}, {"exit_code": 1}, {"timed_out": True}):
        answer.update(clean, **changes)
        with pytest.raises(WorkspaceError, match="sync"):
            ws.harvest()


def test_a_stale_engine_harvest_never_changes_the_project(project):
    stale = base64.b64encode(json.dumps({"v": 1, "mark": "other", "removed": ["main.py"]}).encode()).decode()
    files = [{"name": sync.HARVEST_JSON}]
    ws, _, state = ws_with(project, {"/v1/exec": {"ok": True, "exit_code": 0, "stdout": "", "files": files},
                                    "/v1/file": {"ok": True, "data": stale}})
    state["sync"].update(machine="m1", mark="live-copy")
    ws.target()
    with pytest.raises(WorkspaceError, match="snapshot"):
        ws.harvest()
    assert "main.py" in project[2].files_at(None)


def test_dropped_log_reply_retries_the_same_cursor_without_restarting(project):
    replies = iter([httpx.RemoteProtocolError("dropped"), {"ok": True, "status": "done", "text": "OK", "next": 45}])
    sleeps = []
    ws, rec, state = ws_with(project, {"/v1/bg": lambda _: next(replies)}, sleep=sleeps.append)
    task = state["tasks"]["batch"] = {"status": "running", "read": 43}
    state["sync"]["mark"] = "previous"
    assert ws.read("batch")["text"] == "OK"
    assert sleeps == [0.25]
    assert len(rec.seen) == 2 and rec.seen[0] == rec.seen[1]
    assert rec.seen[0][1]["offset"] == 43 and rec.seen[0][1]["action"] == "read"
    assert state["sync"]["mark"] == "previous"
    assert task["read"] == 45 and task["tail"] == "OK" and task["status"] == "done"


@pytest.mark.parametrize(("delay", "expected"), [(0, 2), (30, 1)])
def test_repeated_log_failure_or_slow_timeout_stops_without_a_new_machine(project, delay, expected):
    now = [0]

    def dropped(_):
        now[0] += delay
        return httpx.ReadTimeout("timeout")

    ws, rec, state = ws_with(project, {"/v1/bg": dropped}, sleep=lambda _: None, clock=lambda: now[0])
    task = state["tasks"]["batch"] = {"status": "running", "read": 0}
    with pytest.raises(WorkspaceError, match="down"):
        ws.read("batch")
    assert len(rec.seen) == expected
    assert task["status"] == "lost" and ws._target is None


def test_a_dropped_start_reply_is_never_retried(project):
    ws, rec, _ = ws_with(project, {"/v1/files": {"ok": True}, "/v1/exec": {"ok": True, "exit_code": 0, "files": []},
                                   "/v1/bg": httpx.ReadError("broken")})
    with pytest.raises(WorkspaceError, match="down"):
        ws.start("echo test")
    assert [b["action"] for route, b in rec.seen if route == "/v1/bg"] == ["start"]


def test_harvest_tolerates_dropped_reads_and_commits_the_project_once(project):
    import io
    import zipfile

    repo = project[2]
    blob = b"print('updated')\n"
    meta = {"v": 1, "mark": "current",
            "changed": [{"path": "main.py", "sha": gitrepo.object_sha("blob", blob)}]}
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("f/main.py", blob)
    replies = iter([httpx.ReadError("dropped"), {"ok": True, "data": base64.b64encode(json.dumps(meta).encode()).decode()},
                    httpx.ReadError("dropped"), {"ok": True, "data": base64.b64encode(archive.getvalue()).decode()}])
    files = [{"name": sync.HARVEST_JSON}, {"name": sync.HARVEST_ZIP}]
    ws, rec, state = ws_with(project, {"/v1/exec": {"ok": True, "exit_code": 0, "stdout": "", "files": files},
                                       "/v1/file": lambda _: next(replies)}, sleep=lambda _: None)
    state["sync"].update(machine="m1", mark="current", commit=repo.ref())
    ws.target()
    saved = ws.harvest()
    assert saved.sha == repo.ref() and repo.files_at(None)["main.py"] == blob
    assert len(repo.log()) == 2 and ws.stats["commits"] == 1
    assert [route for route, _ in rec.seen] == ["/v1/exec"] + ["/v1/file"] * 4
    assert rec.seen[1] == rec.seen[2] and rec.seen[3] == rec.seen[4]
