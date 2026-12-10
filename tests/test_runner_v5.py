"""Bird Runner v5 (deploy/runner/runner.py, docs/RUNNER.md « Un vrai poste de travail »): a working computer per
conversation, and the guards that keep it one. The service is started for real on a local port (its sessions in a
folder every session's user can reach, as /work in the image); the gate to the package registries is also driven
in-process against a local server, so nothing here needs the Internet."""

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
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[1]
TOKEN = "test-token-0123456789abcdefgh"


def _port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _start(**env):
    """A real runner with ``env``; (url, work folder, log file, process). Its sessions live under /var/tmp, like /work
    in the image: a folder every session's own user can reach."""
    work = Path(tempfile.mkdtemp(prefix="bird-runner-", dir="/var/tmp" if os.path.isdir("/var/tmp") else None))
    os.chmod(work, 0o711)
    log = work.with_suffix(".log")
    port = _port()
    full = {"PATH": os.environ.get("PATH", ""), "RUNNER_TOKEN": TOKEN, "RUNNER_WORK": str(work), "PORT": str(port),
            "RUNNER_CONCURRENCY": "3", **env}  # fmt: skip
    p = subprocess.Popen([sys.executable, "-I", str(ROOT / "deploy/runner/runner.py")], env=full,
                         stdout=subprocess.DEVNULL, stderr=log.open("wb"))  # fmt: skip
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
    return url, work, log, p


def _stop(work, log, p):
    p.kill()
    p.wait()
    shutil.rmtree(work, ignore_errors=True)
    log.unlink(missing_ok=True)


@pytest.fixture(scope="module")
def computer():
    """Packages allowed (the gate is open to the registries), the image's other defaults."""
    url, work, log, p = _start(RUNNER_PACKAGES="pypi,npm")
    if not httpx.get(url + "/healthz", timeout=5).json().get("loopback"):
        _stop(work, log, p)
        pytest.skip("no separate namespaces on this kernel: the v5 computer needs them")
    yield url, work, log
    _stop(work, log, p)


def sh(url, session, code, timeout=20, token=TOKEN):
    r = httpx.post(url + "/v1/exec", json={"session": session, "kind": "shell", "code": code, "timeout": timeout},
                   headers={"Authorization": f"Bearer {token}"}, timeout=timeout + 30)  # fmt: skip
    return r.status_code, r.json()


def test_health_says_what_the_computer_offers(computer):
    url, _, _ = computer
    h = httpx.get(url + "/healthz", timeout=5).json()
    assert h["version"] >= 5 and h["loopback"] is True and h["tmp"] == "private"
    assert h["packages"] == ["pypi", "npm"] and h["network"] == "isolated"
    assert h["limits"]["timeout_s"] >= 60 and h["limits"]["session_mb"] >= 500


def test_a_local_server_answers_the_run_and_nothing_else(computer):
    """The loopback is up inside the run (a web server it starts answers on 127.0.0.1), and it is the run's own: the
    runner's port on the host is not there, nor is the Internet."""
    url, _, _ = computer
    port = url.rsplit(":", 1)[1]
    code = ("mkdir -p site && echo '<h1>Bonjour</h1>' > site/index.html && cd site && "
            "(python3 -m http.server 8765 >/dev/null 2>&1 &) && sleep 0.8 && curl -sS -m 3 http://127.0.0.1:8765/ ; "
            f"curl -sS -m 2 --noproxy '*' http://127.0.0.1:{port}/healthz >/dev/null 2>&1 && echo HOST-REACHED ; "
            "curl -sS -m 3 --noproxy '*' https://1.1.1.1 >/dev/null 2>&1 && echo INTERNET-REACHED ; echo end")  # fmt: skip
    status, got = sh(url, "srv", code)
    assert status == 200 and "<h1>Bonjour</h1>" in got["stdout"], got
    assert "HOST-REACHED" not in got["stdout"] and "INTERNET-REACHED" not in got["stdout"]
    assert got["stdout"].strip().endswith("end") and got["duration_ms"] < 15000  # the server died with the run


def test_tmp_is_each_runs_own(computer):
    """/tmp, /var/tmp (unless it holds the sessions) and /dev/shm are fresh for every run: nothing passes from one
    conversation to another through them, nor to the host."""
    url, work, _ = computer
    code = "echo secret-a > /tmp/x && echo secret-a > /dev/shm/x && ls /tmp /dev/shm"
    assert sh(url, "tmp-a", code)[1]["exit_code"] == 0
    for session in ("tmp-b", "tmp-a"):
        out = sh(url, session, "cat /tmp/x /dev/shm/x 2>&1; ls -A /tmp")[1]["stdout"]
        assert "secret-a" not in out
    assert not Path("/tmp/x").exists() or "secret-a" not in Path("/tmp/x").read_text(errors="replace")


def test_a_project_lives_in_folders(computer):
    """Files written in subfolders are reported with their path (a project, a site, a build), the package folders
    are not walked, and a program imports the modules it wrote next to it, never in place of a real module."""
    url, _, _ = computer
    code = ("mkdir -p app/src app/node_modules/dep && echo 'x' > app/node_modules/dep/index.js && "
            "printf 'def add(a, b):\\n    return a + b\\n' > calc.py && echo 'BROKEN = 1' > json.py && "
            "echo 'export const a = 1;' > app/src/a.ts && echo top > notes.txt")  # fmt: skip
    status, got = sh(url, "proj", code)
    names = [f["name"] for f in got["files"]]
    assert status == 200 and "app/src/a.ts" in names and "notes.txt" in names
    assert not any("node_modules" in n for n in names) and got["nested"]["changed"] == 1
    r = httpx.post(url + "/v1/exec", headers={"Authorization": f"Bearer {TOKEN}"}, timeout=30,
                   json={"session": "proj", "code": "import calc, json\nprint(calc.add(2, 3), hasattr(json, 'dumps'))"})  # fmt: skip
    assert r.json()["stdout"].split() == ["5", "True"]
    again = sh(url, "proj", "true")[1]
    assert again["nested"] == {"changed": 0, "files": 1}  # nothing new: no file is called changed


@pytest.mark.skipif(os.geteuid() != 0, reason="one uid per session needs the service to run as root")
def test_each_session_is_its_own_user(computer):
    url, work, _ = computer
    sh(url, "uid-a", "true")
    sh(url, "uid-b", "true")
    owners = {d.stat().st_uid for d in work.iterdir() if d.is_dir()}
    assert len(owners) >= 2 and all(u >= 200000 for u in owners)  # never root, never the same one
    assert all(oct(d.stat().st_mode)[-3:] == "700" for d in work.iterdir() if d.is_dir())


def test_memory_is_bounded_but_node_style_reservations_work(computer):
    """RLIMIT_DATA bounds what a process really uses (a 3 GB array fails); reserving address space without using it,
    which Node.js and WebAssembly do, works (under v4's 1 GB address-space limit, npm could not run)."""
    url, _, _ = computer
    code = ("python3 -c \"b = bytearray(3 << 30)\" 2>&1 | tail -1; "
            "python3 -c \"import mmap; m = mmap.mmap(-1, 4 << 30, flags=mmap.MAP_PRIVATE | mmap.MAP_ANONYMOUS, "
            "prot=mmap.PROT_READ); print('reserved')\"")  # fmt: skip
    out = sh(url, "mem", code)[1]["stdout"]
    assert "MemoryError" in out and "reserved" in out


def test_the_gate_lets_out_nothing_but_the_registries(computer):
    """With the registries allowed, a run reaches only them, through the runner's gate: any other host, plain HTTP
    and another port get a refusal that says why; each attempt is in the result and in the operator's log."""
    url, _, log = computer
    code = ("echo \"proxy=$HTTPS_PROXY\"; curl -sS -m 5 https://example.com 2>&1 | tail -1; "
            "curl -sS -m 5 http://example.com/ 2>&1 | tail -1; curl -sS -m 5 https://pypi.org:8443/ 2>&1 | tail -1; "
            "curl -sS -m 5 --noproxy '*' https://pypi.org/ >/dev/null 2>&1 && echo DIRECT-REACHED; echo end")  # fmt: skip
    status, got = sh(url, "gate", code)
    out = got["stdout"]
    assert status == 200 and "proxy=http://127.0.0.1:3128" in out and "DIRECT-REACHED" not in out
    assert "Only the package registries are reachable" in out
    denied = {e["host"]: e["denied"] for e in got["egress"]}
    assert denied.get("example.com") == 1 and any("example.com/" in h for h in denied) and denied.get("pypi.org") == 1
    assert got["packages"] is True and "DENIED example.com" in log.read_text()


def test_the_gate_is_off_unless_the_operator_turns_it_on():
    url, work, log, p = _start()
    try:
        h = httpx.get(url + "/healthz", timeout=5).json()
        if not h.get("loopback"):
            pytest.skip("no separate namespaces on this kernel")
        status, got = sh(url, "nogate", "env | grep -ci proxy; curl -sS -m 3 https://pypi.org/ 2>&1 | tail -1")
        assert h["packages"] == [] and got["packages"] is False and "egress" not in got
        assert got["stdout"].splitlines()[0] == "0" and "pypi" not in log.read_text().replace("pypi.org/", "")
    finally:
        _stop(work, log, p)


def test_a_session_has_a_computing_quota_and_one_run_at_a_time():
    url, work, log, p = _start(RUNNER_SESSION_RUN_S="3", RUNNER_SESSION_CONCURRENCY="1")
    try:
        hold = threading.Thread(target=sh, args=(url, "q", "sleep 1.5"))
        hold.start()
        time.sleep(0.5)
        status, got = sh(url, "q", "echo second")
        hold.join()
        assert status == 429 and got["error"] == "busy"  # one conversation cannot take every slot
        assert sh(url, "other", "echo ok")[1]["stdout"].strip() == "ok"  # another one still runs
        sh(url, "q", "sleep 2")
        status, got = sh(url, "q", "echo late")
        assert status == 429 and got["error"] == "session_quota" and "computing time" in got["message"]
    finally:
        _stop(work, log, p)


# ---- the gate itself, in-process: a local server stands for a registry


@pytest.fixture()
def mod(monkeypatch, tmp_path):
    spec = importlib.util.spec_from_file_location("bird_runner_v5", ROOT / "deploy/runner/runner.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    monkeypatch.setattr(m, "PKG_HOSTS", frozenset({"registry.test"}))
    monkeypatch.setattr(m, "_resolve", lambda host: ["93.184.215.14"] if host == "registry.test" else [])
    return m


@pytest.fixture()
def echo():
    """A stand-in registry: answers each line it gets with the same bytes."""
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(8)

    def serve():
        while True:
            try:
                c, _ = srv.accept()
            except OSError:
                return

            def one(c=c):
                try:
                    while data := c.recv(65536):
                        c.sendall(data)
                except OSError:
                    pass
                c.close()

            threading.Thread(target=one, daemon=True).start()

    threading.Thread(target=serve, daemon=True).start()
    yield srv.getsockname()[1]
    srv.close()


def _gate(m, tmp_path, monkeypatch, port, killed=None):
    d = Path(tempfile.mkdtemp(prefix="g", dir="/tmp"))  # a short path: a Unix socket's must be
    monkeypatch.setattr(m, "_dial", lambda address: socket.create_connection(("127.0.0.1", port), timeout=5))
    g = m.Gate(d, on_abuse=lambda: killed.append(True) if killed is not None else None)
    assert g.start()
    return g, d


def _connect(g, host="registry.test", port=443):
    c = socket.socket(socket.AF_UNIX)
    c.connect(g.path)
    c.settimeout(5)
    c.sendall(f"CONNECT {host}:{port} HTTP/1.1\r\nHost: {host}:{port}\r\n\r\n".encode())
    head = b""
    while b"\r\n\r\n" not in head:
        b = c.recv(4096)
        if not b:
            break
        head += b
    return c, head.decode("latin-1")


def test_gate_tunnels_to_a_registry_and_counts_the_bytes(mod, tmp_path, monkeypatch, echo):
    g, d = _gate(mod, tmp_path, monkeypatch, echo)
    try:
        c, head = _connect(g)
        assert head.startswith("HTTP/1.1 200")
        c.sendall(b"hello registry")
        assert c.recv(100) == b"hello registry"
        c.close()
        time.sleep(0.2)
        row = g.summary()[0]
        assert row["host"] == "registry.test" and row["tunnels"] == 1 and row["up"] == row["down"] == 14
        assert oct(os.stat(g.path).st_mode)[-3:] == "600"  # the session's own user only
    finally:
        g.close()
        shutil.rmtree(d, ignore_errors=True)
    assert not os.path.exists(g.path)  # the door closes with the run


@pytest.mark.parametrize("address", ["127.0.0.1", "10.0.0.5", "169.254.169.254", "192.168.1.1", "::1", "fd00::1"])
def test_gate_never_follows_a_registry_name_inside(mod, tmp_path, monkeypatch, echo, address):
    """A registry name that leads to this machine, the host's private network or the cloud's metadata address (DNS
    rebinding) is refused before any connection."""
    monkeypatch.setattr(mod, "_resolve", lambda host: [address])
    g, d = _gate(mod, tmp_path, monkeypatch, echo)
    try:
        c, head = _connect(g)
        assert head.startswith("HTTP/1.1 403") and "public address" in head + c.recv(4096).decode()
    finally:
        g.close()
        shutil.rmtree(d, ignore_errors=True)
    assert not mod._public(address) and mod._public("93.184.215.14")


def test_gate_kills_the_run_that_sends_too_much_out(mod, tmp_path, monkeypatch, echo):
    """A package download sends little; a tunnel that sends more is taken for exfiltration: every tunnel closes, the
    run is killed, the session stays blocked."""
    monkeypatch.setattr(mod, "PKG_TUNNEL_UP", 4096)
    killed = []
    g, d = _gate(mod, tmp_path, monkeypatch, echo, killed)
    try:
        c, head = _connect(g)
        assert head.startswith("HTTP/1.1 200")
        try:
            for _ in range(8):
                c.sendall(b"x" * 1024)
                time.sleep(0.02)
        except OSError:
            pass
        time.sleep(0.3)
        assert killed and mod.usage(d.name)["blocked"]
        c2, head2 = _connect(g)
        assert head2.startswith("HTTP/1.1 403") and "blocked" in head2 + c2.recv(4096).decode()
    finally:
        g.close()
        shutil.rmtree(d, ignore_errors=True)


def test_gate_limits_tunnels_per_minute(mod, tmp_path, monkeypatch, echo):
    monkeypatch.setattr(mod, "PKG_RATE", 2)
    g, d = _gate(mod, tmp_path, monkeypatch, echo)
    try:
        heads = []
        for _ in range(3):
            c, head = _connect(g)
            heads.append(head.split("\r\n")[0])
            c.close()
        assert heads[:2] == ["HTTP/1.1 200 Connection established"] * 2 and heads[2].startswith("HTTP/1.1 403")
    finally:
        g.close()
        shutil.rmtree(d, ignore_errors=True)


def test_gate_refuses_what_is_not_a_tunnel_to_443(mod, tmp_path, monkeypatch, echo):
    g, d = _gate(mod, tmp_path, monkeypatch, echo)
    try:
        assert _connect(g, port=80)[1].startswith("HTTP/1.1 403")
        assert _connect(g, host="evil.test")[1].startswith("HTTP/1.1 403")
        c = socket.socket(socket.AF_UNIX)
        c.connect(g.path)
        c.sendall(b"GET http://registry.test/ HTTP/1.1\r\n\r\n")
        assert c.recv(4096).startswith(b"HTTP/1.1 403")
        assert {r["host"]: r["denied"] for r in g.summary()}["evil.test"] == 1
    finally:
        g.close()
        shutil.rmtree(d, ignore_errors=True)


# ---- the harness on this computer: a whole turn with a scripted model, the notes the model gets, the profile


def _agent(url, tmp_path, outputs, salt, **cfg):
    from birds.harness import Agent, Config, FakeClient
    from tests.test_console import Tok

    c = Config(workspace=tmp_path, audit_file=None, runner_url=url, runner_token=TOKEN, cache_salt=salt, **cfg)
    return Agent(FakeClient(outputs), Tok(), c, search=None)


def _call(command):
    return "<tool_call>\n" + json.dumps({"name": "run_command", "arguments": {"command": command}}) + "\n</tool_call>"


def _result(a, i):
    return json.loads(a.llm.prompts[i])["messages"][-1]["content"]


def test_a_turn_builds_a_project_tests_it_serves_it_and_hands_it_over(computer, tmp_path):
    """« crée un petit site, teste-le sur un serveur local et donne-le-moi »: files in a folder, a test, a local server
    fetched from inside, an archive at the top handed over; the model is told what stays in the folder and how to give
    it, the console shows each command, the archive is a download."""
    from birds.web.widgets import build_widgets

    url, _, _ = computer
    a = _agent(url, tmp_path, [
        _call("mkdir -p site && printf '<h1>Atelier</h1>\\n' > site/index.html && "
              "printf 'def test_page():\\n    assert \"Atelier\" in open(\"site/index.html\").read()\\n' > test_site.py"
              " && ls -R site"),
        _call("python3 -m pytest -q -p no:cacheprovider test_site.py 2>&1 | tail -1; (cd site && python3 -m http.server "
              "8077 >/dev/null 2>&1 &) && sleep 0.8 && curl -sS http://127.0.0.1:8077/"),
        _call("zip -qr site.zip site && ls -l site.zip"),
        "Le site est prêt : un test passe, la page répond sur le serveur local, et l'archive est à télécharger.",
    ], "v5-site")  # fmt: skip
    run = a.run("crée un petit site, teste-le sur un serveur web local et donne-le-moi")
    assert [s.tool for s in run.steps] == ["run_command"] * 3 and not any(s.error for s in run.steps)
    first = _result(a, 1)
    assert "Written in subfolders" in first and "site/index.html" in first and "zip -qr site.zip site" in first
    assert "Network here: ONLY the package registries" in first  # this computer has the gate open: said once
    second = _result(a, 2)
    assert "<h1>Atelier</h1>" in second and "passed" in second and "Network here" not in second
    assert "bird_out/runner/site.zip" in run.files
    now = datetime(2026, 12, 10, tzinfo=ZoneInfo("Europe/Paris"))
    cards = [w for w in build_widgets(run.steps, "x", "fr", now, b"secret") if w["type"] == "terminal"]
    assert [c["lang"] for c in cards] == ["sh"] * 3 and "site/index.html" in cards[0]["files"]
    assert cards[2]["downloads"] == ["site.zip"] and cards[0]["packages"] is True


def test_the_model_learns_what_the_gate_refused(computer, tmp_path):
    url, _, _ = computer
    a = _agent(url, tmp_path, [_call("curl -sS -m 5 https://example.com/data.json"), "Ce site n'est pas joignable."],
               "v5-refused")  # fmt: skip
    run = a.run("dans ta console, télécharge https://example.com/data.json")
    out = _result(a, 1)
    assert "Refused by the gate (not a package registry): example.com" in out
    assert run.steps[0].info["widget"]["egress"] == [{"host": "example.com", "down": 0, "denied": 1}]


def test_without_the_gate_an_install_is_said_impossible(tmp_path):
    url, work, log, p = _start()
    try:
        a = _agent(url, tmp_path, [_call("pip install --quiet --timeout 3 --retries 0 tabulate"), "Pas de réseau ici."],
                   "v5-nogate")  # fmt: skip
        a.run("fais un pip install tabulate dans ta console")
        out = _result(a, 1)
        assert "[exit code" in out and "has no network: nothing can be installed" in out
        assert "package registries" not in out
    finally:
        _stop(work, log, p)


def test_the_35b_gets_more_time_on_the_computer_than_the_4b(monkeypatch, tmp_path):
    from birds.harness import models, runner
    from birds.harness.config import Config, Context
    from birds.harness.tools import actions

    seen = []
    monkeypatch.setattr(runner, "execute", lambda cfg, code, **kw: seen.append(kw["timeout"]) or
                        {"ok": True, "exit_code": 0, "stdout": "", "stderr": "", "files": []})  # fmt: skip
    monkeypatch.setattr(actions, "_runner_send", lambda *a, **k: {})
    for profile in ({}, models.BIRD_35B.config()):
        cfg = Config(workspace=tmp_path, audit_file=None, runner_url="http://127.0.0.1:9", runner_token=TOKEN, **profile)
        actions.run_command({"command": "true"}, Context(config=cfg, http=None))
    assert seen == [10.0, models.LOOSE.runner_wall_s] and models.LOOSE.runner_wall_s >= 60
    assert models.Autonomy().runner_wall_s == 0.0  # the 4B keeps the deployment's 10 s


def test_a_conversation_out_of_computing_time_is_told_so():
    from birds.harness import runner
    from birds.harness.config import Config

    url, work, log, p = _start(RUNNER_SESSION_RUN_S="1")
    try:
        cfg = Config(workspace=work, audit_file=None, runner_url=url, runner_token=TOKEN)
        runner.execute(cfg, "sleep 1.2", kind="shell", timeout=5, session="quota")
        for stream in (None, lambda piece: None):  # a plain answer, and the streamed one
            with pytest.raises(runner.RunnerError, match="computing time"):
                runner.execute(cfg, "echo again", kind="shell", timeout=5, session="quota", on_output=stream)
    finally:
        _stop(work, log, p)


def test_the_workbench_demo_replays_a_recorded_project_session():
    """« /demo poste de travail »: the session recorded on the real v5 runner (npm through the gate, tsc, tests, an
    archive), through the same events and cards as a live turn."""
    from fastapi.testclient import TestClient

    from birds.web import backends
    from birds.web.server import create_app
    from tests.test_web import chat, settings

    assert backends.pick_scenario("/demo poste de travail") == "workbench"
    assert backends.pick_scenario("/demo console") == "console"
    with TestClient(create_app(settings())) as client:
        events = chat(client, "/demo poste de travail")
    steps = [e for e in events if e["type"] == "step"]
    assert [s["tool"] for s in steps] == ["run_command"] * 6 and [s["status"] for s in steps][:2] == ["running", "done"]
    cards = next(e for e in events if e["type"] == "answer")["widgets"]
    assert [c["lang"] for c in cards] == ["sh"] * 3 and cards[0]["packages"] is True
    assert cards[0]["egress"][0]["host"] == "registry.npmjs.org" and "3 tests réussis" in cards[1]["stdout"]
    assert "calc/src/tva.ts" in cards[1]["files"] and cards[2]["files"] == ["calc.zip"]


def test_real_office_documents_go_in_are_edited_and_come_back(computer, tmp_path):
    """The owner's case (10/12/2026): the person's own .docx, .pptx and .xlsx are put in the working folder, a program
    edits them in place with python-docx, python-pptx and openpyxl, and the edited files come back to the chat as
    downloads (bird_out/runner/, what the viewers open), changed, under their own names."""
    import docx
    import openpyxl
    import pptx

    url, _, _ = computer
    att = tmp_path / "pieces-jointes"
    att.mkdir()
    d = docx.Document()
    d.add_paragraph("Contrat de prestation — version 1")
    d.save(att / "contrat.docx")
    p = pptx.Presentation()
    p.slides.add_slide(p.slide_layouts[1]).shapes.title.text = "Bilan T3"
    p.save(att / "bilan.pptx")
    wb = openpyxl.Workbook()
    wb.active.append(["mois", "ventes"])
    wb.active.append(["octobre", 120])
    wb.save(att / "ventes.xlsx")
    program = (
        "import docx, pptx, openpyxl\n"
        "d = docx.Document('contrat.docx'); d.add_paragraph('Avenant : délai porté à 30 jours.'); d.save('contrat.docx')\n"
        "p = pptx.Presentation('bilan.pptx'); s = p.slides.add_slide(p.slide_layouts[1]); s.shapes.title.text = 'Suite'\n"
        "p.save('bilan.pptx')\n"
        "wb = openpyxl.load_workbook('ventes.xlsx'); wb.active.append(['novembre', 150]); wb.save('ventes.xlsx')\n"
        "print('ok')\n"
    )
    from birds.harness.config import Config, Context
    from birds.harness.tools import actions

    # the call the documents agent makes (docs/RUNNER.md « Documents réels »): the program, the inputs it needs
    cfg = Config(workspace=tmp_path, audit_file=None, runner_url=url, runner_token=TOKEN, cache_salt="v5-office")
    ctx = Context(config=cfg, http=None)
    got, back, text = actions.runner_run(ctx, program, need=["contrat.docx", "bilan.pptx", "ventes.xlsx"])
    assert got["exit_code"] == 0 and sorted(back) == ["bilan.pptx", "contrat.docx", "ventes.xlsx"], text
    assert "Files written and shown to the user as download cards" in text
    assert sorted(f for f in ctx.files if f.startswith("bird_out/runner/")) == [
        "bird_out/runner/bilan.pptx", "bird_out/runner/contrat.docx", "bird_out/runner/ventes.xlsx"]
    out = tmp_path / "bird_out" / "runner"
    assert "Avenant" in "\n".join(par.text for par in docx.Document(out / "contrat.docx").paragraphs)
    assert len(pptx.Presentation(out / "bilan.pptx").slides) == 2
    assert list(openpyxl.load_workbook(out / "ventes.xlsx").active.values)[-1] == ("novembre", 150)
    # the originals the person attached are left as they were
    assert len(pptx.Presentation(att / "bilan.pptx").slides) == 1


def test_command_output_stays_untrusted_data():
    from birds.harness import guard

    assert "run_command" in guard.EXTERNAL_TOOLS and "run_command" in guard.SIDE_EFFECT_TOOLS
