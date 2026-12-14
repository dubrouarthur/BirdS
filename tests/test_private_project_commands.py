"""Only an authorised private project may supply non-sensitive command variables and local preview ports."""
import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from types import SimpleNamespace

import pytest

from birds.envs import sync
from birds.harness import guard, runner
from birds.web import atelier_turn, canvas_work, codegit_tools, codegit_web
from birds.workshop import project_env
from birds.workshop.workspace import WorkspaceError
from tests.test_atelier_turn import OWNER, scenario  # noqa: F401
from tests.test_work_loop import RCfg, fake_runner  # noqa: F401
from tests.test_workshop_workspace import project, ws_with  # noqa: F401

TITLE = "L'été à Paris ; $(echo substitution) & Lyon"
SETTINGS = {"variables": {"APP_TITLE": TITLE}, "ports": [5191, 5192]}


@pytest.fixture
def owned(project, monkeypatch):  # noqa: F811
    store, token, _ = project
    store.write_meta(token, {**store.meta(token), "owner": OWNER, project_env.KEY: SETTINGS})
    monkeypatch.setattr(codegit_web, "STORE", store)
    monkeypatch.setattr(codegit_tools, "background_offer", lambda _: {"max_s": 90, "join": True})
    return project


def _shell(owned, state, grant=True):
    _, token, _ = owned
    ctx = SimpleNamespace(emit=lambda ev: None, project_environment=(token, OWNER) if grant else None)
    return next(t for t in canvas_work._tools(token, "fr", RCfg(), ctx, state, {}) if t.name == "project_run")


def test_shell_receives_literal_values_after_sync_but_neither_state_nor_host_inherits_them(owned, fake_runner):  # noqa: F811
    store, token, _ = owned
    state = {"workspace_kind": "private"}
    tool = _shell(owned, state)
    desc = tool.schema["function"]["description"]
    assert "APP_TITLE" in desc and "5191, 5192" in desc and TITLE not in desc
    old = os.environ.get("APP_TITLE"), os.environ.get("PORT")
    command = 'printf "%s" "$APP_TITLE" | grep -q -F "substitution" && test "$PORT" = "5191"'
    assert "exit code 0" in tool.run({"command": command})
    assert (os.environ.get("APP_TITLE"), os.environ.get("PORT")) == old
    assert "substitution) & Lyon" not in str(state) and state["last_run"]["command"] == command
    store.write_meta(token, {**store.meta(token), project_env.KEY: {}})
    assert "exit code 0" in tool.run({"command": 'test -z "$APP_TITLE$PORT"'})
    assert fake_runner.calls[-1] == 'test -z "$APP_TITLE$PORT"'


@pytest.mark.parametrize(("kind", "grant"), [("private", False), ("shared", True), ("shared", False)])
def test_signed_checkpoint_or_unrelated_private_grant_alone_cannot_enable_settings(owned, fake_runner, kind, grant):  # noqa: F811
    state = {"workspace_kind": kind, project_env.KEY: SETTINGS}
    tool = _shell(owned, state, grant)
    assert "APP_TITLE" not in str(tool.schema)
    assert "exit code 0" in tool.run({"command": 'test -z "$APP_TITLE$PORT"'})
    assert fake_runner.calls == ['test -z "$APP_TITLE$PORT"']


def test_background_launch_and_a_lost_join_never_replay_with_withdrawn_settings(owned, fake_runner, monkeypatch):  # noqa: F811
    store, token, _ = owned
    state, sent = {"workspace_kind": "private"}, []
    tool = _shell(owned, state)

    def background(cfg, session, action, **kw):
        assert action == "start" and "PORT=5191" in kw["code"] and "APP_TITLE" in kw["code"]
        return {"id": "b12345678"}

    def execute(cfg, code, **kw):
        sent.append(code)
        if kw.get("join"):
            store.write_meta(token, {**store.meta(token), project_env.KEY: {"ports": [6351]}})
            raise runner.RunnerError("not running")
        return {"exit_code": 0}

    monkeypatch.setattr(runner, "background", background)
    monkeypatch.setattr(runner, "execute", execute)
    assert "b12345678" in tool.run({"command": "npm run dev", "background": True})
    assert "exit code 0" in tool.run({"command": "npm test"})
    assert len(sent) == 2 and "APP_TITLE" in sent[0] and "APP_TITLE" not in sent[1]
    assert "PORT=6351" in sent[1] and "5191" not in sent[1] and "APP_TITLE" not in str(state)


def test_changed_owner_refuses_before_sending_the_repository(owned, fake_runner):  # noqa: F811
    store, token, _ = owned
    tool = _shell(owned, {"workspace_kind": "private"})
    store.write_meta(token, {**store.meta(token), "owner": "user:someone-else"})
    with pytest.raises(guard.ToolError, match="forbidden"):
        tool.run({"command": "npm test"})
    assert not fake_runner.zip and not fake_runner.calls


def test_engine_background_gets_the_environment_but_the_launch_record_keeps_only_the_command(owned):
    ok = {"exit_code": 0, "ok": True, "stdout": "", "stderr": "", "files": []}
    ws, rec, state = ws_with(owned, {"/v1/files": {"ok": True, "name": sync.PUSH_NAME},
                                    "/v1/exec": ok, "/v1/bg": {"ok": True, "id": "b12345678"}},
                             environment_owner=OWNER)
    command = "exec /usr/local/bin/bird-engine-turn bird_engine_turn.json"
    tid = ws.start(command)["id"]
    route, body = rec.seen[-1]
    assert route == "/v1/bg" and "PORT=5191" in body["code"] and "APP_TITLE" in body["code"]
    assert body["code"].endswith(command + "\n") and "APP_TITLE" not in str(state)
    assert state["tasks"][tid]["command"] == command
    with pytest.raises(WorkspaceError, match="configured local preview port"):
        ws.screenshot("http://127.0.0.1:6000/")
    with pytest.raises(WorkspaceError, match="configured local preview port"):
        ws.fetch(6000)
    assert rec.seen[-1][0] == "/v1/bg"
    ws.run("npm test")
    assert "cd project && export" in rec.seen[-1][1]["code"]
    assert rec.seen[-1][1]["join"] == tid


def test_atelier_system_instruction_contains_names_and_local_ports_without_values(scenario):  # noqa: F811
    args, record, *_ = scenario
    args["projects"].meta = lambda _: {"name": "Sample", "owner": OWNER, project_env.KEY: SETTINGS}
    run, _ = atelier_turn.drive(**args)
    assert run.answer == "Terminé."
    assert "APP_TITLE" in record["system_prompt"] and "5191, 5192" in record["system_prompt"]
    assert TITLE not in json.dumps(record, ensure_ascii=False)


def test_live_loopback_preview_follows_only_configured_ports(owned, monkeypatch, tmp_path):
    """Run the exact generated fetch program against two local servers, never an external URL."""
    store, token, _ = owned
    requested = []

    class Page(BaseHTTPRequestHandler):
        def do_GET(self):
            requested.append(self.path)
            if self.path == "/allowed":
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"preview")
                return
            self.send_response(302)
            self.send_header("Location", "/allowed" if self.path == "/same" else
                             f"http://127.0.0.1:{other.server_port}/allowed")
            self.end_headers()

    def execute(_target, code, **_kw):
        script = code.split("\n", 1)[1].removesuffix("BIRD_PY\n")
        res = subprocess.run([sys.executable, "-I", "-"], input=script, cwd=tmp_path, env={"HOME": str(tmp_path)},
                             check=True, capture_output=True, timeout=5, text=True)
        return {"stdout": res.stdout, "exit_code": 0}

    monkeypatch.setattr(runner, "execute", execute)
    monkeypatch.setattr(runner, "get_file", lambda t, sid, name, **_: (tmp_path / name).read_bytes())
    ws, _, _ = ws_with(owned, {}, environment_owner=OWNER)
    with HTTPServer(("127.0.0.1", 0), Page) as primary, HTTPServer(("127.0.0.1", 0), Page) as other:
        for server in (primary, other):
            if server.server_port in project_env.RESERVED_PORTS:
                pytest.skip("OS assigned a reserved preview port")
        servers = [primary, other]
        threads = [threading.Thread(target=s.serve_forever, kwargs={"poll_interval": .03}) for s in servers]
        for t in threads:
            t.start()
        try:
            port = primary.server_port
            store.write_meta(token, {**store.meta(token), project_env.KEY: {"ports": [port]}})
            assert ws.fetch(port, "/same")["body"] == b"preview"
            with pytest.raises(WorkspaceError, match="fetch"):
                ws.fetch(port, "/different")
            assert requested == ["/same", "/allowed", "/different"]
            store.write_meta(token, {**store.meta(token), project_env.KEY: {"ports": [port, other.server_port]}})
            assert ws.fetch(port, "/different")["body"] == b"preview"
            assert requested[-2:] == ["/different", "/allowed"]
        finally:
            for server, thread in zip(servers, threads, strict=True):
                server.shutdown()
                thread.join(timeout=3)
