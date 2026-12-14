"""Opt-in local test of the pinned headless CLI and three private Atelier turns.

Install @qwen-code/qwen-code@0.29.9 with --omit=optional --ignore-scripts in a
temporary folder and set BIRD_TEST_QWEN_CLI to its cli-entry.js. Linux, Node
and OpenSSL are required. No cloud credentials. The model streams a fixed
script and the runner HTTP transport executes only this fixture's local
commands. The launcher, MCP tools, model relay, worktree sync and Git are real.
Each turn reads the project from a fresh cache backed by a fake Supabase.
"""

import base64
import json
import os
import runpy
import shlex
import shutil
import ssl
import subprocess
import threading
import time
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace as Obj

import httpx
import pytest

from birds.canvas import code
from birds.canvas.turn import Plan
from birds.engine import execute, mcp_server, session
from birds.engine.store import EngineStore, MemoryCalls
from birds.web import atelier_resume, canvas_work, codegit_web
from birds.web import atelier_turn as turn
from birds.web.workspace.crypto import Keyring
from birds.workshop import engine, lifecycle, relay, relay_gate, store
from birds.workshop.workspace import Workspace
from tests.test_codegit_store import ALICE, FakeSupabase, instance

CLI = os.getenv("BIRD_TEST_QWEN_CLI")
pytestmark = pytest.mark.skipif(not CLI, reason="set BIRD_TEST_QWEN_CLI to the pinned Qwen Code entry")
IMAGE = Path(__file__).resolve().parents[1] / "deploy/atelier/engine"
SECRET = b"a" * 32


def prepare_launcher(root):
    entry = Path(CLI).resolve()
    assert json.loads((entry.parent / "package.json").read_text())["version"] == "0.29.9"
    original = IMAGE / "bird-engine-turn"
    launcher = root / "launch"
    launcher.write_text(original.read_text().replace("/opt/bird-engine", str(root)).replace("/etc/bird-engine", str(root)))
    launcher.chmod(0o700)
    fixed = runpy.run_path(str(original))["deep"](json.loads((IMAGE / "settings.system.json").read_text()),
                                                 json.loads((IMAGE / "bird/settings.bird.json").read_text()))
    (root / "settings.json").write_text(json.dumps(fixed))
    manifest = {"entry": str(entry), "sha256": "1" * 64, "node": shutil.which("node")}
    (root / "manifest.json").write_text(json.dumps(manifest))
    (root / ".verified").write_text(manifest["sha256"])


def stream_reply(request, number, action):
    content = {"role": "assistant"}
    if isinstance(action, str):
        content["content"] = action
        action = None
    elif action:
        name, args = action
        assert name in {tool["function"]["name"] for tool in request["tools"]}
        content["tool_calls"] = [{"index": 0, "type": "function", "id": f"call_{number}",
                                  "function": {"name": name, "arguments": json.dumps(args)}}]
    else:
        content["content"] = "Terminé."
    for delta, reason in [(content, None), ({}, "tool_calls" if action else "stop")]:
        chunk = {"object": "chat.completion.chunk", "created": int(time.time()), "id": f"chatcmpl-{number}",
                 "model": request["model"], "choices": [{"index": 0, "delta": delta, "finish_reason": reason}]}
        yield b"data: " + json.dumps(chunk).encode()
    yield (b'data: {"id":"usage","object":"chat.completion.chunk","choices":[],'
           b'"usage":{"prompt_tokens":250,"completion_tokens":12,"total_tokens":262}}')
    yield b"data: [DONE]"
    yield b""


@pytest.fixture
def local_machine(tmp_path):
    prepare_launcher(tmp_path)
    cert, key = tmp_path / "cert.pem", tmp_path / "key.pem"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                    "-subj", "/CN=relay.test", "-addext", "subjectAltName=DNS:relay.test",
                    "-keyout", key, "-out", cert], check=True, capture_output=True, timeout=15)
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain(cert, key)
    db = EngineStore(MemoryCalls(), Keyring([("k1", SECRET)]))
    backend = Obj(config={}, llm=None, tok=None, http=None, search=None, model_key=None)
    mcp = mcp_server.Server(db, session.token_key(SECRET), execute.Executor(db, lambda _: backend))
    machine = Obj(requests=[], db=db, backend=backend)

    def upstream(request):
        machine.requests.append(request)
        action = machine.actions.pop(0)
        return relay.Upstream(200, lines=stream_reply(request, len(machine.requests), action))

    machine.gateway = relay.Relay(relay.Config(key=relay.relay_key(SECRET)), relay.Counters(None), upstream=upstream)

    class Handler(BaseHTTPRequestHandler):
        def do_CONNECT(self):
            if self.path != "relay.test:443":
                self.send_error(403)
                return
            self.send_response(200)
            self.end_headers()
            with tls.wrap_socket(self.connection, server_side=True) as conn:
                Handler(conn, self.client_address, self.server)

        def do_POST(self):
            body = self.rfile.read(int(self.headers["content-length"]))
            if self.path == "/api/engine/mcp":
                reply = mcp.handle(body, dict(self.headers))
                self.send_response(reply.status)
                for k, v in reply.headers.items():
                    self.send_header(k, v)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                if reply.body:
                    self.wfile.write(json.dumps(reply.body).encode())
            elif self.path == engine.RELAY_PATH + "/chat/completions":
                response = machine.gateway.complete(self.headers["Authorization"], body)
                self.send_response(response.status)
                self.send_header("Content-Type", "text/event-stream" if response.stream else "application/json")
                self.end_headers()
                self.wfile.write(b"".join(response.stream) if response.stream else json.dumps(response.body).encode())
            else:
                self.send_error(404)

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        proxy = f"http://127.0.0.1:{server.server_port}"
        machine.env = {"PATH": os.environ["PATH"], "LANG": "C.UTF-8", "NODE_EXTRA_CA_CERTS": str(cert),
                       "https_proxy": proxy, "http_proxy": proxy, "HTTP_PROXY": proxy, "HTTPS_PROXY": proxy,
                       "NO_PROXY": "localhost,127.0.0.1,::1"}
        try:
            yield machine
        finally:
            server.shutdown()


def local_request(machine, request):
    root, home = machine.home.parent, machine.home
    body = json.loads(request.content)
    url = request.url.path
    out = {"ok": True}
    if url in ("/v1/files", "/v1/file"):
        assert Path(body["name"]).name == body["name"]
        file = home / body["name"]
        if url == "/v1/files":
            file.write_bytes(base64.b64decode(body["data"]))
        else:
            out.update(data=base64.b64encode(file.read_bytes()).decode())
    elif url in ("/v1/exec", "/v1/bg"):
        if body.get("action") == "read":
            return httpx.Response(200, json=machine.result)
        code = body["code"]
        for path, target in [(engine.LAUNCHER, "launch"), (engine.MANIFEST, "manifest.json"), (engine.SEAL, ".verified")]:
            code = code.replace(path, shlex.quote(str(root / target)))
        proc = subprocess.run(["/bin/sh", "-c", code], cwd=home, text=True, capture_output=True,
                              env={**machine.env, "HOME": str(home)}, timeout=60, check=True)
        files = [{"name": f.name, "bytes": f.stat().st_size} for f in home.iterdir() if f.is_file()]
        out.update(exit_code=proc.returncode, stdout=proc.stdout, stderr=proc.stderr, files=files)
        if url == "/v1/bg":
            size = len(proc.stdout.encode())
            machine.result = dict(ok=True, status="done", text=proc.stdout, exit_code=0, next=size, size=size)
            out["id"] = "b0000abcd"
    else:
        raise AssertionError(url)
    return httpx.Response(200, json=out)


def test_qwen_real_cli_edit_resume_and_read_only(tmp_path, local_machine, monkeypatch):
    from birds.harness import guard
    from birds.harness.tools import search

    machine = local_machine
    machine.backend.search = object()
    lookups = []

    def lookup(_, terms, *a, **kw):
        lookups.extend(terms)
        return [{"url": "https://docs.example/python", "title": "Python", "snippet": "Official documentation"}], {}

    pages = []

    def fetch(ctx, target, **kw):
        pages.append(target)
        return target, "text/plain", b"The print function writes strings to the standard output stream."

    monkeypatch.setattr(search, "search_many", lookup)
    monkeypatch.setattr(guard, "fetch", fetch)
    driver = lifecycle.FakeDriver(boot_polls=0)
    manager = lifecycle.Manager(store.MemoryStore(), driver, SECRET, health=driver.health, poll_s=0.01)
    monkeypatch.setattr(turn.workshop, "build", lambda _: manager)
    monkeypatch.setattr(turn, "ORIGIN", "https://relay.test")
    health = dict(ok=True, ready=True, network="isolated", sessions="separated", background={"max_s": 7200},
                  bird_relay=relay_gate.VERSION)
    monkeypatch.setattr(turn.runner, "health", lambda _: health)
    monkeypatch.setattr(engine, "served_context", lambda _: 32768)
    owner, remote = "user:" + ALICE, FakeSupabase()
    agent = Obj(_allowed=lambda: {"calculator", "web_search", "read_page"}, cfg=Obj(runner_url="", runner_token=""))
    state = Obj(engine_relay=lambda: machine.gateway, engine={"store": machine.db})
    request = Obj(code_owner=lambda: owner, runner_ask=False, canvas=None,
                  atelier_turn=partial(turn.drive, settings=Obj(signing_secret=SECRET), owner=owner, state=state))
    plan = Plan(mode="create", kind="code", aid="a0123456789ab")
    history = []
    prompts = ["Crée et teste main.py, et calcule 19,99 € HT avec TVA 20 %.", "Traduis en anglais et teste.",
               "Cherche sur le web la documentation Python puis relis le fichier sans le modifier."]
    run_test = ("run_shell_command", {"command": "python3 main.py", "description": "Tester la sortie"})
    with httpx.Client(transport=httpx.MockTransport(lambda req: local_request(machine, req))) as client:
        monkeypatch.setattr(turn, "Workspace", lambda *a, **kw: Workspace(*a, client=client, **kw))
        for i, prompt in enumerate(prompts):
            request.messages = [*history, {"role": "user", "content": prompt}]
            machine.home = tmp_path / f"turn{i}"
            machine.home.mkdir()
            path = {"file_path": str(machine.home / "project/main.py")}
            read = ("read_file", path)
            machine.actions = [
                [("mcp__bird__calculate", {"question": "19,99 € HT avec TVA 20 %"}),
                 ("write_file", {**path, "content": 'print("Bonjour")\n'}), run_test, None],
                [read, ("edit", {**path, "old_string": "Bonjour", "new_string": "Hello"}), run_test, None],
                [read, ("mcp__bird__web_search", {"query": "Python"}),
                 ("mcp__bird__read_page", {"url": "https://docs.example/python"}), None],
            ][i]
            events = []
            ctx = Obj(seconds_left=lambda: 240, deadline=time.monotonic() + 240, cancel=threading.Event(), emit=events.append)
            turn_id = f"{i:022d}"
            ctx.atelier_receipt = atelier_resume.Receipt(machine.db, SECRET, ALICE, turn_id)
            projects = instance(remote, tmp_path, f"cache{i}")
            monkeypatch.setattr(codegit_web, "STORE", projects)
            invoke = canvas_work.run_new if i == 0 else canvas_work.run_work
            run = invoke(agent, plan, request, ctx, user_sent=prompt, words=prompt, history=history, lang="fr", system=None)
            assert run.sources == (["https://docs.example/python"] if i == 2 else [])
            assert not run.report.get("engine_failure") and run.answer.startswith("Terminé.") and run.usage
            steps = [e for e in events if e["type"] == "step"]
            assert steps and not machine.actions and not any(e["status"] == "error" for e in steps)
            assert not any(e["arguments"] or e["preview"] for e in steps)
            expected = 'print("Hello")\n' if i else 'print("Bonjour")\n'
            if i == 0:
                token = run.canvas["project"]["id"]
            repo = projects.open(token)
            assert len(repo.log()) == min(i + 1, 2)
            assert repo.files_at(None)["main.py"] == expected.encode()
            canvases = [e for e in events if e["type"] == "canvas"]
            # The browser reconnects on a different worker with neither Git nor the run in memory.
            reader = atelier_resume.Receipt(EngineStore(machine.db.raw, machine.db.ring), SECRET, ALICE, turn_id)
            saved = reader.read()
            assert saved and saved.get("end") and not saved.get("failed")
            recovered = reader.events(saved, instance(remote, tmp_path, f"reconnect{i}"))
            if i < 2:
                assert saved["head"] == repo.ref()
                assert [e["type"] for e in recovered] == ["project", "canvas", "answer", "final", "done"]
                assert code.files_of(recovered[1]["doc"])[0]["text"] == expected
                assert "1 commande terminée sans erreur" in run.answer and "aucun test ni programme" not in run.answer
                assert "python3 main.py" not in run.answer
                assert len(canvases) == 1 and canvases[0]["phase"] == "final"
                assert code.files_of(canvases[0]["doc"])[0]["text"] == expected
                assert run.canvas["version"] == i + 1
                request.canvas = {"project": {"id": token, "head": repo.ref()}, "doc": run.canvas["doc"]}
                plan = Plan(mode="patch", kind="code", aid=plan.aid, base=run.canvas["doc"], version=i + 1)
            else:
                assert not recovered and not canvases and "Aucun fichier modifié." in run.answer
            history += [dict(role="user", content=prompt), dict(role="assistant", content=run.answer)]
    assert remote.gets == 4 and remote.calls.count("commit") == 2 and len(remote.rows) == 1
    assert len(machine.requests) == 12
    assert "python" in lookups and "docs.example/python" in json.dumps(machine.requests[-2]["messages"][-1])
    assert pages == ["https://docs.example/python"] and "standard output" in json.dumps(machine.requests[-1]["messages"][-1])
    for i, body in enumerate(machine.requests):
        names = {tool["function"]["name"] for tool in body["tools"]}
        assert not names & {"web_fetch", "web_search"}
        assert ("mcp__bird__web_search" in names) == (i >= 8)
    assert "Bonjour" in json.dumps(machine.requests[3]["messages"][-1])
    assert "Hello" in json.dumps(machine.requests[7]["messages"][-1])


def _isolated_project(local_machine, monkeypatch):
    machine = local_machine
    driver = lifecycle.FakeDriver(boot_polls=0)
    manager = lifecycle.Manager(store.MemoryStore(), driver, SECRET, health=driver.health, poll_s=0.01)
    monkeypatch.setattr(turn.workshop, "build", lambda _: manager)
    monkeypatch.setattr(turn, "ORIGIN", "https://relay.test")
    health = dict(ok=True, ready=True, network="isolated", sessions="separated", background={"max_s": 7200},
                  bird_relay=relay_gate.VERSION)
    monkeypatch.setattr(turn.runner, "health", lambda _: health)
    monkeypatch.setattr(engine, "served_context", lambda _: 32768)
    owner, remote = "user:" + ALICE, FakeSupabase()
    agent = Obj(_allowed=lambda: set(), cfg=Obj(runner_url="", runner_token=""))
    state = Obj(engine_relay=lambda: machine.gateway, engine={"store": machine.db})
    settings = Obj(signing_secret=SECRET)
    req = Obj(code_owner=lambda: owner, runner_ask=False, canvas=None,
              atelier_turn=partial(turn.drive, settings=settings, owner=owner, state=state))
    plan = Plan(mode="create", kind="code", aid="a0123456789ab")
    return req, agent, settings, plan, remote, manager


def test_real_cli_keeps_verbose_test_log_local_and_sends_a_preview(tmp_path, local_machine, monkeypatch):
    machine = local_machine
    req, agent, _, plan, remote, _ = _isolated_project(machine, monkeypatch)
    monkeypatch.setattr(engine, "served_context", lambda _: 160_000)
    prompt = "Lance le test verbeux puis corrige le fichier."
    req.messages = [{"role": "user", "content": prompt}]
    machine.home = tmp_path / "turn"
    machine.home.mkdir()
    # 24k characters: too small for the CLI's default shell truncation (30k).
    cmd = "python3 -c \"print('BEGIN'); print(('0123456789abcdef'*5+chr(10))*295); print('FINAL ERROR 42')\""
    machine.actions = [("run_shell_command", {"command": cmd}),
                       ("write_file", {"file_path": str(machine.home / "project/main.py"), "content": "print(42)\n"}), None]
    ctx = Obj(seconds_left=lambda: 240, deadline=time.monotonic() + 240, cancel=threading.Event(), emit=lambda _: None)
    projects = instance(remote, tmp_path, "writing")
    monkeypatch.setattr(codegit_web, "STORE", projects)
    with httpx.Client(transport=httpx.MockTransport(lambda req: local_request(machine, req))) as client:
        monkeypatch.setattr(turn, "Workspace", lambda *a, **kw: Workspace(*a, client=client, **kw))
        run = canvas_work.run_new(agent, plan, req, ctx, user_sent=prompt, words=prompt, history=[], lang="fr", system=None)
    assert not machine.actions and len(machine.requests) == 3
    assert projects.open(run.canvas["project"]["id"]).files_at(None) == {"main.py": b"print(42)\n"}
    for request in machine.requests[1:]:
        preview = str(request["messages"][3]["content"])
        assert len(preview) < 7000 and "BEGIN" in preview and "FINAL ERROR 42" in preview and "read_file" in preview
    logs = list((machine.home / ".bird").rglob("run_shell_command_*.output"))
    assert len(logs) == 1 and logs[0].read_text().count("0123456789abcdef") == 295 * 5


def test_recover_first_qwen_edit_after_worker_dies_before_git(tmp_path, local_machine, monkeypatch):
    """The CLI finished on the VM. Another worker must save the files without another model turn."""
    machine = local_machine
    req, agent, settings, plan, remote, manager = _isolated_project(machine, monkeypatch)
    prompt = "Crée un script de salutation."
    req.messages = [{"role": "user", "content": prompt}]
    machine.home = tmp_path / "turn"
    machine.home.mkdir()
    content = 'print("Bonjour")\n'
    machine.actions = [("write_file", {"file_path": str(machine.home / "project/main.py"), "content": content}), None]
    tid = "z" * 22
    ctx = Obj(seconds_left=lambda: 240, deadline=time.monotonic() + 240, cancel=threading.Event(),
              emit=lambda _: None, atelier_receipt=atelier_resume.Receipt(machine.db, SECRET, ALICE, tid))
    monkeypatch.setattr(codegit_web, "STORE", instance(remote, tmp_path, "first"))

    def interrupted(*args, **kwargs):
        raise SystemExit("lost worker")

    monkeypatch.setattr(engine.EngineTurn, "finish", interrupted)
    with httpx.Client(transport=httpx.MockTransport(lambda req: local_request(machine, req))) as client:
        monkeypatch.setattr(turn, "Workspace", lambda *a, **kw: Workspace(*a, client=client, **kw))
        with pytest.raises(SystemExit, match="lost worker"):
            canvas_work.run_new(agent, plan, req, ctx, user_sent=prompt, words=prompt, history=[], lang="fr", system=None)
        assert not machine.actions and remote.calls.count("commit") == 0
        reader = atelier_resume.Receipt(EngineStore(machine.db.raw, machine.db.ring), SECRET, ALICE, tid)
        row = reader.read()
        assert row and row.get("job") and not row.get("end")
        assert prompt not in str(row) and "Bonjour" not in str(row) and "https://" not in str(row)
        fresh = instance(remote, tmp_path, "fresh")
        monkeypatch.setattr(manager, "ensure", lambda *_a, **_kw: pytest.fail("must not start another machine"))
        reader.store.update_session(reader.id, lambda row: {**row, "recover_after": 0})
        saved = reader.resume(settings, fresh)
        assert saved.get("head") and saved["end"]
        assert reader.resume(settings, fresh) == saved
        repo = fresh.open(row["project"])
        assert len(repo.log()) == 1 and repo.files_at(None)["main.py"] == content.encode()
        events = reader.events(saved, instance(remote, tmp_path, "viewer"))
        assert [e["type"] for e in events] == ["project", "canvas", "answer", "final", "done"]
        assert events[1]["aid"] == plan.aid and "Bonjour" in str(events[1]["doc"])
        assert len(machine.requests) == 2 and remote.calls.count("commit") == 1


@pytest.mark.parametrize("outage", ["output", "archive", "still_running"])
def test_real_cli_recovers_completed_files_after_runner_read_outage(tmp_path, local_machine, monkeypatch, outage):
    """Two reads fail. Collect now, or from a new instance once the task has actually stopped."""
    machine = local_machine
    req, agent, settings, plan, remote, manager = _isolated_project(machine, monkeypatch)
    prompt = "Crée un calcul de total et son test dans deux fichiers, puis lance le test."
    req.messages = [{"role": "user", "content": prompt}]
    machine.home = tmp_path / "turn"
    machine.home.mkdir()
    files = {"prices.py": "def total(q, p):\n    return q * p\n",
             "check.py": "from prices import total\nassert total(4, 3) == 12\n"
                         "with open('runs.txt', 'a') as log:\n    log.write('pass\\n')\n"}
    machine.actions = [("write_file", {"file_path": str(machine.home / "project" / name), "content": content})
                       for name, content in files.items()]
    machine.actions += [("run_shell_command", {"command": "python3 -B check.py"}), None]
    turn_id = "p" * 22
    events, calls, failures = [], [], []
    ctx = Obj(seconds_left=lambda: 240, deadline=time.monotonic() + 240, cancel=threading.Event(),
              emit=events.append, atelier_receipt=atelier_resume.Receipt(machine.db, SECRET, ALICE, turn_id))
    monkeypatch.setattr(codegit_web, "STORE", instance(remote, tmp_path, "writing"))

    def transport(request):
        body = json.loads(request.content)
        if request.url.path == "/v1/bg":
            calls.append(body["action"])
            if outage == "still_running" and calls.count("read") == 3:
                return httpx.Response(200, json={"ok": True, "status": "running"})
        lost = (body.get("name") == "bird_harvest.zip" and request.url.path == "/v1/file"
                if outage == "archive" else request.url.path == "/v1/bg" and body["action"] == "read")
        if lost and len(failures) < 2:
            failures.append(True)
            raise httpx.ReadError("outage-private-detail")
        return local_request(machine, request)

    with httpx.Client(transport=httpx.MockTransport(transport)) as client:
        monkeypatch.setattr(turn, "Workspace", lambda *a, **kw: Workspace(*a, client=client, **kw))
        run = canvas_work.run_new(agent, plan, req, ctx, user_sent=prompt, words=prompt, history=[], lang="fr", system=None)
        assert not machine.actions and len(machine.requests) == 4 and len(failures) == 2
        assert calls == ["start"] + ["read"] * (2 if outage == "archive" else 3)
        row = ctx.atelier_receipt.read()
        reader = atelier_resume.Receipt(machine.db, SECRET, ALICE, turn_id)
        fresh = instance(remote, tmp_path, "reading")
        if outage == "still_running":
            assert not row.get("end") and remote.calls.count("commit") == 0
            assert run.report["atelier_recovery_pending"] and "Reprendre" in run.answer and not run.chips
            assert not getattr(run, "canvas", None) and "Terminé" not in run.answer
            monkeypatch.setattr(manager, "ensure", lambda *_a, **_kw: pytest.fail("must not start another machine"))
            row = reader.resume(settings, fresh)
        else:
            assert "Terminé" not in run.answer and "Vérifiez" in run.answer
            assert run.canvas["project"]["head"] == row["head"]
        assert row["end"] and row["failed"] and row["head"] and row["collecting"]
        assert "outage-private-detail" not in str([row, run.answer, events])
        assert "python3 -B" not in str(row) and "def total" not in str(row)
        assert reader.resume(settings, fresh) == row
        assert "Vérifiez" in reader.events(row, fresh)[-3]["content"]
        repo = fresh.open(row["project"])
        assert len(repo.log()) == 1 and remote.calls.count("commit") == 1
        assert repo.files_at(None) == {**{k: v.encode() for k, v in files.items()}, "runs.txt": b"pass\n"}


def test_real_cli_passes_web_design_guide_to_model_for_creation_and_revision(tmp_path, local_machine, monkeypatch):
    """Check the actual system message after the launcher, CLI and relay, not only the turn file."""
    from starlette.requests import Request

    from birds.web import accounts, workspace_access

    machine = local_machine
    req, agent, settings, plan, remote, _ = _isolated_project(machine, monkeypatch)
    monkeypatch.setenv("BIRD_ATELIER", "1")
    monkeypatch.setenv("BIRD_ENGINE_MODES", "atelier,work-docs")
    monkeypatch.setenv("BIRD_ATELIER_RAILWAY_ENVIRONMENT", turn.ENVIRONMENT)
    settings.admin_emails = {"admin@example.org"}
    member = accounts.Member(id=ALICE, email="member@example.org", tier="free")
    state = Obj(account_of=lambda _: member, engine_relay=lambda: machine.gateway, engine={"store": machine.db})
    web = Request({"type": "http", "method": "POST", "path": "/api/chat", "app": Obj(state=state)})
    req.atelier_turn = turn.bind(web, settings, grant=workspace_access.Grant(ALICE, "pro"))
    assert callable(req.atelier_turn) and callable(req.atelier_turn.office)
    site = ('<!doctype html><html lang="fr"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
            '<title>Herbier</title><main><h1>Herbier</h1><p>Feuilles</p></main></html>')
    revised = "<details><summary>Feuilles</summary><p>Observez les nervures.</p></details>"
    history = []
    with httpx.Client(transport=httpx.MockTransport(lambda req: local_request(machine, req))) as client:
        monkeypatch.setattr(turn, "Workspace", lambda *a, **kw: Workspace(*a, client=client, **kw))
        for i, (lang, words, expected) in enumerate([
            ("fr", "Crée une page web sur un herbier.", "Si tu crées ou modifies une interface web"),
            ("en", "Make the leaf section expandable, keeping the title.", "When building or editing a web interface"),
        ]):
            machine.home = tmp_path / f"web-{lang}"
            machine.home.mkdir()
            path = {"file_path": str(machine.home / "project/index.html")}
            machine.actions = [
                [("write_file", {**path, "content": site}), None],
                [("read_file", path), ("edit", {**path, "old_string": "<p>Feuilles</p>", "new_string": revised}), None],
            ][i]
            before = len(machine.requests)
            req.messages = [*history, {"role": "user", "content": words}]
            ctx = Obj(seconds_left=lambda: 240, deadline=time.monotonic() + 240,
                      cancel=threading.Event(), emit=lambda _: None)
            projects = instance(remote, tmp_path, f"cache-{lang}")
            monkeypatch.setattr(codegit_web, "STORE", projects)
            invoke = canvas_work.run_new if i == 0 else canvas_work.run_work
            run = invoke(agent, plan, req, ctx, user_sent=words, words=words, history=history, lang=lang, system=None)
            assert not run.report.get("engine_failure") and not machine.actions
            guide = (machine.home / ".bird/skills/bird-code-project/SKILL.md").read_text()
            assert expected in guide
            calls = machine.requests[before:]
            assert len(calls) == 2 + i
            for body in calls:
                system = json.dumps([m["content"] for m in body["messages"] if m["role"] == "system"],
                                    ensure_ascii=False)
                assert expected in system and "index.html" in system and "SVG" in system and "1280" in system
            doc = run.canvas["doc"]
            text = code.files_of(doc)[0]["text"]
            assert "<h1>Herbier</h1>" in text and (revised in text) == bool(i)
            if not i:
                token = run.canvas["project"]["id"]
            repo = projects.open(token)
            assert len(repo.log()) == i + 1 and repo.files_at(None)["index.html"].decode() == text
            req.canvas = {"project": {"id": token, "head": repo.ref()}, "doc": doc}
            plan = Plan(mode="patch", kind="code", aid=plan.aid, base=doc, version=i + 1)
            history += [dict(role="user", content=words), dict(role="assistant", content=run.answer)]


@pytest.mark.parametrize("lang,delayed", [("fr", False), ("en", True)])
def test_real_cli_verifies_a_lost_git_reply_without_replaying_the_write(
    tmp_path, local_machine, monkeypatch, lang, delayed,
):
    machine = local_machine
    req, agent, settings, plan, remote, _ = _isolated_project(machine, monkeypatch)
    rpc = remote.rpc
    disconnected = False

    def lose_reply(op, args):
        nonlocal disconnected
        if disconnected and op == "get":
            raise httpx.ReadTimeout("simulated offline storage")
        result = rpc(op, args)
        if op == "commit" and result.get("ok"):
            disconnected = delayed
            raise httpx.ReadTimeout("simulated lost reply after publication")
        return result

    monkeypatch.setattr(remote, "rpc", lose_reply)
    with httpx.Client(transport=httpx.MockTransport(lambda req: local_request(machine, req))) as client:
        monkeypatch.setattr(turn, "Workspace", lambda *a, **kw: Workspace(*a, client=client, **kw))
        machine.home = tmp_path / "task"
        machine.home.mkdir()
        path = str(machine.home / "project/main.py")
        machine.actions = [("write_file", {"file_path": path, "content": "print('OK')\n"}), None]
        words = "Écris le script." if lang == "fr" else "Write the script."
        req.messages = [{"role": "user", "content": words}]
        ctx = Obj(seconds_left=lambda: 240, deadline=time.monotonic() + 240,
                  cancel=threading.Event(), emit=lambda _: None)
        ctx.atelier_receipt = atelier_resume.Receipt(machine.db, SECRET, ALICE, "0" * 22)
        monkeypatch.setattr(codegit_web, "STORE", instance(remote, tmp_path, "initial"))
        run = canvas_work.run_new(agent, plan, req, ctx, user_sent=words, words=words, history=[], lang=lang, system=None)
        assert not machine.actions and "Terminé." not in run.answer
        if delayed:
            assert run.report.get("atelier_recovery_pending") and not run.chips
            assert not getattr(run, "canvas", None)
        else:
            assert run.report.get("atelier_incomplete") and run.canvas["project"]["head"]
        disconnected = False
        second = atelier_resume.Receipt(machine.db, SECRET, ALICE, "0" * 22)
        projects = instance(remote, tmp_path, "reconnect")
        row = second.resume(settings, projects)
        events = second.events(row, projects)
        assert [e["type"] for e in events] == ["project", "canvas", "answer", "final", "done"]
        assert events[2]["stop_reason"] == "interrupted"
        repo = projects.open(row["project"])
        assert repo.ref() == row["head"] == row["candidate"] and remote.calls.count("commit") == 1
        assert repo.files_at(None)["main.py"] == b"print('OK')\n"


@pytest.mark.parametrize("rerun", [False, True])
@pytest.mark.parametrize("shell_edit", [False, True])
def test_real_cli_only_keeps_verdict_after_rerunning_current_revision(
        tmp_path, local_machine, monkeypatch, rerun, shell_edit):
    machine = local_machine
    req, agent, _, plan, remote, _ = _isolated_project(machine, monkeypatch)
    machine.home = tmp_path / "turn"
    machine.home.mkdir()
    path = {"file_path": str(machine.home / "project/main.py")}
    command = ("run_shell_command", {"command": "python3 main.py"})
    claim = "Tous les tests passent."
    prompt = "Écris un script puis change le message et vérifie la dernière version."
    req.messages = [{"role": "user", "content": prompt}]
    plan_done = rerun or shell_edit
    todos = [{"content": f"private-task-{i}", "id": str(i),
              "status": "completed" if i < 80 or plan_done else "in_progress"} for i in range(81)]
    edit = (("run_shell_command", {"command": """printf "%s\\n" "print('B')" > main.py"""}) if shell_edit else
            ("edit", {**path, "old_string": "print('A')", "new_string": "print('B')"}))
    machine.actions = [
        ("write_file", {**path, "content": "print('A')\n"}), command, ("read_file", path), edit,
        *([command] if rerun else []), ("todo_write", {"todos": todos}), claim,
    ]
    count = len(machine.actions)
    events = []
    receipt = atelier_resume.Receipt(machine.db, SECRET, ALICE, "1" * 22)
    ctx = Obj(seconds_left=lambda: 240, deadline=time.monotonic() + 240, cancel=threading.Event(),
              emit=events.append, atelier_receipt=receipt)
    projects = instance(remote, tmp_path, "writing")
    monkeypatch.setattr(codegit_web, "STORE", projects)
    with httpx.Client(transport=httpx.MockTransport(lambda req: local_request(machine, req))) as client:
        monkeypatch.setattr(turn, "Workspace", lambda *a, **kw: Workspace(*a, client=client, **kw))
        run = canvas_work.run_new(agent, plan, req, ctx, user_sent=prompt, words=prompt, history=[], lang="fr", system=None)
    assert not machine.actions and len(machine.requests) == count
    assert projects.open(run.canvas["project"]["id"]).files_at(None)["main.py"] == b"print('B')\n"
    assert remote.calls.count("commit") == 1
    row = receipt.read()
    assert row["plan"] == {"done": 81 if plan_done else 80, "total": 81}
    assert row["end"] and not row["failed"] and row["incomplete"] is not rerun
    assert (claim in run.answer) is rerun
    assert ("confirmer les tests" in run.answer) is not rerun
    assert "private-task-" not in str([row, events, run.answer, run.report, run.chips])


def test_real_cli_test_predates_a_concurrent_change_in_another_file(tmp_path, local_machine, monkeypatch):
    """The machine's check succeeds, but after a concurrent edit the same check really fails."""
    from tests.test_codegit_store import commit, make

    machine = local_machine
    req, agent, _, plan, remote, _ = _isolated_project(machine, monkeypatch)
    projects = instance(remote, tmp_path, "writing")
    editor = instance(remote, tmp_path, "editing")
    token = make(projects, {"value.txt": b"1"}, owner="user:" + ALICE)
    doc = canvas_work.files_doc({"value.txt": "1"})
    req.canvas = {"project": {"id": token, "head": projects.open(token).ref()}, "doc": doc}
    plan = Plan(mode="patch", kind="code", aid=plan.aid, base=doc, version=1)
    machine.home = tmp_path / "turn"
    machine.home.mkdir()
    claim = "All tests passed."
    prompt = "Write a check for the current value and run it."
    req.messages = [{"role": "user", "content": prompt}]
    check = "assert open('value.txt').read() == '1'\nprint('checked one')\n"
    machine.actions = [
        ("write_file", {"file_path": str(machine.home / "project/check.py"), "content": check}),
        ("run_shell_command", {"command": "python3 check.py"}), claim,
    ]
    receipt = atelier_resume.Receipt(machine.db, SECRET, ALICE, "2" * 22)
    ctx = Obj(seconds_left=lambda: 240, deadline=time.monotonic() + 240, cancel=threading.Event(),
              emit=lambda _: None, atelier_receipt=receipt)
    monkeypatch.setattr(codegit_web, "STORE", projects)

    def transport(request):
        response = local_request(machine, request)
        if request.url.path == "/v1/bg" and json.loads(request.content).get("action") == "read":
            # The other user's edit lands just before the snapshot is collected.
            commit(editor, token, {"value.txt": b"2"}, "Manual update")
        return response

    with httpx.Client(transport=httpx.MockTransport(transport)) as client:
        monkeypatch.setattr(turn, "Workspace", lambda *a, **kw: Workspace(*a, client=client, **kw))
        run = canvas_work.run_work(agent, plan, req, ctx, user_sent=prompt, words=prompt, history=[], lang="en", system=None)
    assert not machine.actions and len(machine.requests) == 3
    assert "checked one" in str(machine.requests[-1]["messages"][-1])
    files = projects.open(token).files_at(None)
    assert files == {"check.py": check.encode(), "value.txt": b"2"} and remote.calls.count("commit") == 3
    merged = tmp_path / "merged"
    merged.mkdir()
    for path, data in files.items():
        (merged / path).write_bytes(data)
    result = subprocess.run(["python3", "check.py"], cwd=merged, capture_output=True, timeout=5)
    assert result.returncode == 1 and b"AssertionError" in result.stderr
    assert claim not in run.answer and run.report["atelier_incomplete"]
    row = receipt.read()
    assert row["end"] and row["incomplete"] and not row["failed"]
    assert "Check the result." in receipt.events(row, instance(remote, tmp_path, "resume"))[-3]["content"]


def test_real_cli_failed_check_unrelated_success_and_retry(tmp_path, local_machine, monkeypatch):
    """The model says 'Terminé.' on every turn, even when its own final tool call failed."""
    machine = local_machine
    req, agent, _, plan, remote, _ = _isolated_project(machine, monkeypatch)
    history, results = [], []
    check = ("run_shell_command", {"command": "python3 main.py", "description": "Exécuter le test"})
    with httpx.Client(transport=httpx.MockTransport(lambda req: local_request(machine, req))) as client:
        monkeypatch.setattr(turn, "Workspace", lambda *a, **kw: Workspace(*a, client=client, **kw))
        for i, words in enumerate(["Écris puis vérifie le script.", "Corrige la sortie.", "Corrige et teste à nouveau."]):
            machine.home = tmp_path / f"task{i}"
            machine.home.mkdir()
            path = {"file_path": str(machine.home / "project/main.py")}
            read = ("read_file", path)
            machine.actions = [
                [("write_file", {**path, "content": "raise SystemExit(4)\n"}), check,
                 ("run_shell_command", {"command": "echo OK", "description": "Afficher du texte"}), None],
                [read, ("edit", {**path, "old_string": "nonexistent_value", "new_string": "x"}), None],
                # The CLI is free to change the wait budget after correcting the program.
                [check, read, ("edit", {**path, "old_string": "raise SystemExit(4)", "new_string": "print('OK')"}),
                 ("run_shell_command", {**check[1], "description": "Vérifier après correction", "timeout": 30000}), None],
            ][i]
            expected_commands = sum(1 for action in machine.actions if action and action[0] == "run_shell_command")
            req.messages = [*history, {"role": "user", "content": words}]
            events = []
            ctx = Obj(seconds_left=lambda: 240, deadline=time.monotonic() + 240,
                      cancel=threading.Event(), emit=events.append)
            ctx.atelier_receipt = atelier_resume.Receipt(machine.db, SECRET, ALICE, f"{i:022d}")
            projects = instance(remote, tmp_path, f"cache{i}")
            monkeypatch.setattr(codegit_web, "STORE", projects)
            invoke = canvas_work.run_new if i == 0 else canvas_work.run_work
            run = invoke(agent, plan, req, ctx, user_sent=words, words=words, history=history, lang="fr", system=None)
            assert not run.report.get("engine_failure") and not machine.actions
            assert len([e for e in events if e["type"] == "step" and e["status"] == "error"]) == 1
            assert sum(1 for e in events if e.get("tool") == "run_shell_command"
                       and e.get("status") == "running") == expected_commands
            row = ctx.atelier_receipt.read()
            assert row["end"] and not row["failed"] and row["incomplete"] is (i != 2)
            assert "python3 main.py" not in str(row) and "nonexistent_value" not in str(row)
            recovered = ctx.atelier_receipt.events(row, instance(remote, tmp_path, f"reconnect{i}"))
            if i != 1:
                assert ("Vérifiez le résultat" in recovered[-3]["content"]) is (i == 0)
                if i == 0:
                    token = run.canvas["project"]["id"]
                repo = projects.open(token)
                req.canvas = {"project": {"id": token, "head": repo.ref()}, "doc": run.canvas["doc"]}
                plan = Plan(mode="patch", kind="code", aid=plan.aid, base=run.canvas["doc"], version=1 + i // 2)
            else:
                assert not recovered and not getattr(run, "canvas", None)
            assert "python3 main.py" not in run.answer and "nonexistent_value" not in run.answer
            history += [dict(role="user", content=words), dict(role="assistant", content=run.answer)]
            results.append(run.answer)
    assert remote.calls.count("commit") == 2 and repo.files_at(None)["main.py"] == b"print('OK')\n"
    assert "Terminé." not in results[0] and "commande" in results[0] and "code 4" in results[0]
    assert "Terminé." not in results[1] and "Aucun fichier modifié." in results[1]
    assert "nouvel essai" in results[2] and "1 échec sur 2 commandes" in results[2]


def test_real_cli_uses_only_project_web_sources_until_disabled(tmp_path, local_machine, monkeypatch):
    """Set BIRD_TEST_ATELIER_LIVE_DOCS=1 to also read a real page from docs.python.org via the server."""
    from contextlib import ExitStack

    from birds.envs import public_web
    from birds.harness import guard
    from birds.harness.tools import search
    from birds.web.server import fetch_client
    from tests.test_codegit_store import make

    machine = local_machine
    machine.backend.search = object()
    request, agent, _, plan, remote, _ = _isolated_project(machine, monkeypatch)
    agent._allowed = lambda: {"calculator", "lookup_entity", "get_statistics", "web_search", "read_page"}
    prefs = instance(remote, tmp_path, "preferences")
    token = make(prefs, {"main.py": b"print(0)\n"}, owner="user:" + ALICE)
    doc = canvas_work.files_doc({"main.py": "print(0)\n"})
    request.canvas = {"project": {"id": token, "head": prefs.open(token).ref()}, "doc": doc}
    plan = Plan(mode="patch", kind="code", aid=plan.aid, base=doc, version=1)
    words = "Cherche sur le web la documentation Python."
    request.messages = [{"role": "user", "content": words}]
    host = "docs.python.org"
    url = "https://" + host + "/3/library/functions.html"
    lookups, pages = [], []
    live = os.getenv("BIRD_TEST_ATELIER_LIVE_DOCS") == "1"
    original = guard.fetch

    def lookup(_, terms, *a, **kw):
        lookups.extend(terms)
        return [{"url": "https://other.org/python", "title": "Rejected", "snippet": "Other source"},
                {"url": url, "title": "Python", "snippet": "Official documentation"}], {}

    def fetch(ctx, target, **kw):
        pages.append(target)
        if live:
            assert target == url
            return original(ctx, target, **kw)
        return target, "text/plain", b"The print function writes strings to the standard output stream."

    monkeypatch.setattr(search, "search_many", lookup)
    monkeypatch.setattr(guard, "fetch", fetch)
    with httpx.Client(transport=httpx.MockTransport(lambda req: local_request(machine, req))) as client, ExitStack() as stack:
        if live and os.getenv("BIRD_PIN_DNS") == "0":  # filtering HTTP proxy, as configured for the web server
            machine.backend.config = {"pin_dns": False}
            machine.backend.http = stack.enter_context(fetch_client(Obj(pin_dns=False)))
        monkeypatch.setattr(turn, "Workspace", lambda *a, **kw: Workspace(*a, client=client, **kw))
        for mode, hosts in [("hosts", [host]), ("off", [])]:
            prefs.write_meta(token, {**prefs.meta(token), public_web.KEY: {"mode": mode, "hosts": hosts}})
            projects = instance(remote, tmp_path, "cache-" + mode)
            monkeypatch.setattr(codegit_web, "STORE", projects)
            machine.home = tmp_path / ("machine-" + mode)
            machine.home.mkdir()
            machine.actions = [("mcp__bird__web_search", {"query": "Python"}),
                               ("mcp__bird__read_page", {"url": url}), None] if hosts else [None]
            ctx = Obj(seconds_left=lambda: 240, deadline=time.monotonic() + 240,
                      cancel=threading.Event(), emit=lambda _: None)
            before = len(machine.requests)
            run = canvas_work.run_work(agent, plan, request, ctx, user_sent=words, words=words, history=[],
                                       lang="fr", system=None)
            assert not run.report.get("engine_failure") and not machine.actions
            if hosts:
                assert len(run.sources) == 1 and run.sources[0].startswith(f"https://{host}/")
            else:
                assert not run.sources
            assert len(machine.requests) > before
            for body in machine.requests[before:]:
                names = {tool["function"]["name"] for tool in body["tools"]}
                assert not names & {"web_fetch", "web_search", "mcp__bird__lookup_entity", "mcp__bird__get_statistics"}
                assert ("mcp__bird__read_page" in names) == bool(hosts)
                assert ("mcp__bird__web_search" in names) == bool(hosts)
                system = str([msg for msg in body["messages"] if msg["role"] == "system"])
                assert (host in system) == bool(hosts)
                assert "https://other.org" not in str(body)
    assert any("site:" + host in q for q in lookups) and pages == [url]


def test_real_cli_read_cycle_hint_leaves_the_following_edit_to_qwen(tmp_path, local_machine, monkeypatch):
    machine = local_machine
    req, agent, _, plan, remote, _ = _isolated_project(machine, monkeypatch)
    prompt = "Prépare deux fichiers, compare-les et corrige le premier."
    req.messages = [{"role": "user", "content": prompt}]
    machine.home = tmp_path / "read-cycle"
    machine.home.mkdir()
    a, b = ({"file_path": str(machine.home / "project" / name)} for name in ("a.py", "b.py"))
    machine.actions = [
        ("write_file", {**a, "content": "print(1)\n"}),
        ("write_file", {**b, "content": "print(2)\n"}),
        # Qwen returns the original text first, then a different response for unchanged files.
        *([("read_file", a), ("read_file", b)] * 4),
        ("edit", {**a, "old_string": "print(1)", "new_string": "print(3)"}),
        None,
    ]
    ctx = Obj(seconds_left=lambda: 240, deadline=time.monotonic() + 240, cancel=threading.Event(), emit=lambda _: None)
    projects = instance(remote, tmp_path, "writing")
    monkeypatch.setattr(codegit_web, "STORE", projects)
    with httpx.Client(transport=httpx.MockTransport(lambda req: local_request(machine, req))) as client:
        monkeypatch.setattr(turn, "Workspace", lambda *a, **kw: Workspace(*a, client=client, **kw))
        run = canvas_work.run_new(agent, plan, req, ctx, user_sent=prompt, words=prompt, history=[], lang="fr", system=None)
    assert not machine.actions and len(machine.requests) == 12
    hints = [i for i, body in enumerate(machine.requests) if "The latest sequence of read-only" in
             str(body["messages"][0]["content"])]
    assert hints == [10]
    files = projects.open(run.canvas["project"]["id"]).files_at(None)
    assert files == {"a.py": b"print(3)\n", "b.py": b"print(2)\n"} and remote.calls.count("commit") == 1


def test_real_cli_negative_search_and_diff_are_results(tmp_path, local_machine, monkeypatch):
    """No TODO and two different versions are both useful answers. Neither means the edit failed."""
    machine = local_machine
    req, agent, _, plan, remote, _ = _isolated_project(machine, monkeypatch)
    prompt = "Crée deux versions, cherche les TODO puis compare les fichiers."
    req.messages = [{"role": "user", "content": prompt}]
    machine.home = tmp_path / "compare"
    machine.home.mkdir()
    machine.actions = [
        ("write_file", {"file_path": str(machine.home / "project/v1.py"), "content": "print(1)\n"}),
        ("write_file", {"file_path": str(machine.home / "project/v2.py"), "content": "print(2)\n"}),
        ("run_shell_command", {"command": "grep -n TODO v1.py v2.py"}),
        ("run_shell_command", {"command": "diff -u v1.py v2.py"}),
        None,
    ]
    events = []
    ctx = Obj(seconds_left=lambda: 240, deadline=time.monotonic() + 240,
              cancel=threading.Event(), emit=events.append)
    ctx.atelier_receipt = atelier_resume.Receipt(machine.db, SECRET, ALICE, "7" * 22)
    projects = instance(remote, tmp_path, "writing")
    monkeypatch.setattr(codegit_web, "STORE", projects)
    with httpx.Client(transport=httpx.MockTransport(lambda req: local_request(machine, req))) as client:
        monkeypatch.setattr(turn, "Workspace", lambda *a, **kw: Workspace(*a, client=client, **kw))
        run = canvas_work.run_new(agent, plan, req, ctx, user_sent=prompt, words=prompt, history=[], lang="fr", system=None)
    assert not machine.actions and len(machine.requests) == 5
    assert remote.calls.count("commit") == 1
    shell = [e for e in events if e.get("tool") == "run_shell_command" and e["status"] != "running"]
    assert [s["status"] for s in shell] == ["done", "done"], [s["summary"] for s in shell]
    assert shell[0]["summary"] == "Aucune correspondance (code 1)" and shell[1]["summary"] == "Comparaison effectuée"
    assert not run.report.get("atelier_incomplete") and not ctx.atelier_receipt.read()["incomplete"]
    assert "échoué" not in run.answer and "TODO" not in str(shell)
