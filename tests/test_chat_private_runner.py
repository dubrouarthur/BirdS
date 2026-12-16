"""Strict hosted plans must never disclose tool inputs to the shared runner."""

import base64
import io
import json
import zipfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, nullcontext
from dataclasses import replace
from types import SimpleNamespace as Obj

import httpx
import pytest
from fastapi.testclient import TestClient

from birds.canvas import acceptance, pagecheck
from birds.harness import runner
from birds.harness.config import Config, Context, RunnerLease, python_on
from birds.harness.tools import actions, site
from birds.web import atelier_turn, canvas_work, chat_runner, delivery_previews, project_runner, workspace_access
from birds.web.backends import HarnessBackend
from tests.test_account_plan_quota import Plans
from tests.test_accounts import MSG, Model, make, sign_in
from tests.test_atelier_access import UID, private_rollout  # noqa: F401
from tests.test_project_runner import HEALTH, PRIVATE, Settings, machine  # noqa: F401
from tests.test_session_panel_web import make as make_panel
from tests.test_session_panel_web import new_project, panel_plan

GRANT = workspace_access.Grant(UID, "plus", required=True)


def configuration(tmp_path, chat, ctx):
    base = Obj(config={"runner_url": "https://shared.invalid", "runner_token": "shared-key", "allow_python": True},
               workspace=None, cache_isolation=True, model_key=None)
    return HarnessBackend._config(base, tmp_path, chat, ctx)


def bind(fixture, tmp_path, stack, cid="thread", *, grant=GRANT):
    web, _, ctx, *_ = fixture
    chat = Obj(conversation_id=cid)
    ctx.max_inline_file_bytes = 1000000
    ctx.project_runner = project_runner.bind(web, Settings, grant, "ext-test", stack)
    chat_runner.attach(ctx, web, Settings, grant, chat, stack)
    return configuration(tmp_path, chat, ctx)


def test_authoritative_plan_is_read_without_provisioning_a_vm_for_hello(tmp_path, monkeypatch):
    app, db = make(Plans())
    original, seen = Model.run, []

    def observe(self, request, ctx):
        cfg = configuration(tmp_path, request, ctx)
        seen.append((bool(cfg.runner_lease), cfg.runner_url, cfg.allow_python))
        original(self, request, ctx)

    monkeypatch.setattr(Model, "run", observe)
    with TestClient(app) as client:
        assert sign_in(client).status_code == 200
        for value in (True, False, None):
            db.plan["access"] = {**db.plan["access"], "sandbox": value}
            response = client.post("/api/chat", json=MSG)
            assert response.status_code == 200 and '"workspace"' not in response.text
    assert seen == [(True, None, False), (False, "https://shared.invalid", True), (False, "https://shared.invalid", True)]


def test_first_real_tool_opens_one_machine_until_the_segment_ends(tmp_path, monkeypatch, machine):  # noqa: F811
    _, _, ctx, attempts, leases = machine
    calls = []

    def answer(request):
        assert leases and request.url.host == "private.invalid"
        assert request.headers["authorization"] == "Bearer hidden-machine-auth"
        data = json.loads(request.content)
        calls.append((request.url.path, data["session"]))
        return httpx.Response(200, json={"ok": True, "exit_code": 0, "data": "b2s=", "files": [], "stdout": "42"})

    with ExitStack() as stack:
        http = stack.enter_context(httpx.Client(transport=httpx.MockTransport(answer)))
        monkeypatch.setattr(runner, "_client", lambda: http)
        monkeypatch.setattr(runner, "health", lambda target: HEALTH | {"packages": ["pypi", "npm"]})
        cfg = bind(machine, tmp_path, stack)
        session = runner.session_of(cfg)
        assert not attempts and not leases and not cfg.allow_python and python_on(cfg)
        assert cfg.runner_url is None and cfg.runner_token is None
        assert runner.background_offered(cfg) is None and not attempts
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(lambda name: runner.put_file(replace(cfg), session, name, b"secret"), ("a", "b")))
        tool = Context(cfg, None)
        actions.run_python({"code": "print(42)"}, tool)
        assert tool.step_info["widget"]["runner_kind"] == "private"
        assert runner.get_file(cfg, session, "test.docx") == b"ok"
        runner.background(cfg, session, "list")
        assert [p for p, _ in calls] == ["/v1/files", "/v1/files", "/v1/exec", "/v1/file", "/v1/bg"]
        assert {directory for _, directory in calls} == {session}
        assert len(attempts) == len(leases) == 1
        assert ctx.events[-1] == {"type": "workspace", "kind": "private", "state": "ready",
                                  "packages": True, "web_mode": "off"}
        assert not any(token in str(ctx.events) for token in (session, PRIVATE, UID, "hidden-machine-auth"))
    assert not leases
    with pytest.raises(runner.RunnerDown):
        runner.execute(cfg, "late")


def test_session_is_bound_to_both_account_and_conversation(tmp_path, machine):  # noqa: F811
    with ExitStack() as stack:
        def sid(cid, uid=UID):
            return runner.session_of(bind(machine, tmp_path, stack, cid, grant=replace(GRANT, uid=uid)))

        assert sid("a") == sid("a")
        assert len({sid("a"), sid("b"), sid(None), sid(None), sid("a", "22222222-2222-4222-8222-222222222222")}) == 5
        assert not machine[3]


def test_public_command_sse_keeps_the_route_and_network_receipt(monkeypatch):
    from birds.web import server
    from tests.test_web import _tool_call, chat, harness_app, one

    def answer(request):
        assert request.url.host == "shared.invalid" and request.url.path == "/v1/exec"
        assert json.loads(request.content)["kind"] == "shell"
        return httpx.Response(200, json={"ok": True, "exit_code": 0, "stdout": "OK", "packages": True,
                                        "egress": [{"host": "example.org", "denied": 1}]})

    settings = server.Settings(runner_url="https://shared.invalid", runner_token="shared-token")
    app, _ = harness_app([_tool_call("run_command", command="echo OK"), "Terminé."],
                         config=server.harness_config(settings))
    with httpx.Client(transport=httpx.MockTransport(answer)) as http, TestClient(app) as client:
        monkeypatch.setattr(runner, "_client", lambda: http)
        events = chat(client, "Dans le terminal, lance la commande echo OK.")
    start, end = [e for e in events if e["type"] == "step" and e["tool"] == "run_command"]
    assert start["status"] == "running" and end["status"] == "done"
    assert "widget" not in start["info"]
    for card in (end["info"]["widget"], one(events, "widget")["widgets"][0], one(events, "answer")["widgets"][0]):
        assert card["type"] == "terminal" and card["runner_kind"] == "shared"
        assert card["stdout"] == "OK" and card["egress"][0]["denied"] == 1
    assert settings.runner_token not in str(events) and settings.runner_url not in str(events)


def test_shared_terminal_card_ignores_the_preview_lease(tmp_path, monkeypatch):
    from birds.web import server

    def answer(request):
        assert request.url.host == "shared.invalid"
        # A reply cannot attest to the selected endpoint. The web server chose it.
        return httpx.Response(200, json={"ok": True, "exit_code": 0, "runner_kind": "private",
                                        "packages": True, "egress": [{"host": "example.org", "denied": 1}]})

    settings = server.Settings(runner_url="https://shared.invalid", runner_token="shared-token")
    lease = RunnerLease("preview", lambda: pytest.fail("unexpected preview"), runner_kind="private")
    cfg = Config(workspace=tmp_path, preview_lease=lease, **server.harness_config(settings))
    with httpx.Client(transport=httpx.MockTransport(answer)) as client:
        monkeypatch.setattr(runner, "_client", lambda: client)
        for kind in ("shared", None, "invalid"):
            tool = Context(replace(cfg, runner_kind=kind), None)
            actions.run_command({"command": "echo OK"}, tool)
            card = tool.step_info["widget"]
            assert card.get("runner_kind") == ("shared" if kind == "shared" else None)
            assert card["egress"][0]["denied"] == 1
            assert settings.runner_token not in str(card) and settings.runner_url not in str(card)
        tool = Context(cfg, None)
        actions.run_python({"code": "if :"}, tool)
        card = tool.step_info["widget"]
        assert card["checked"] == "syntax" and "runner_kind" not in card


def test_office_render_and_browser_requests_use_private_credentials(tmp_path, monkeypatch, machine):  # noqa: F811
    from docx import Document

    doc, source, rendered = Document(), io.BytesIO(), io.BytesIO()
    doc.add_paragraph("Private")
    doc.save(source)
    with zipfile.ZipFile(rendered, "w") as archive:
        archive.writestr("page-1.jpg", b"page")
        archive.writestr("pages.json", json.dumps({"pages": 1, "text": ["Private"]}))
    calls = []

    def answer(request):
        assert request.url.host == "private.invalid"
        assert request.headers["authorization"] == "Bearer hidden-machine-auth"
        payload = json.loads(request.content)
        calls.append((request.url.path, payload["session"]))
        if request.url.path == "/v1/file":
            return httpx.Response(200, json={"ok": True, "data": base64.b64encode(rendered.getvalue()).decode()})
        return httpx.Response(200, json={"ok": True, "exit_code": 0, "rendered": True,
                                         "accept": [{"name": "load", "ran": True, "pass": True}]})

    with ExitStack() as stack:
        http = stack.enter_context(httpx.Client(transport=httpx.MockTransport(answer)))
        monkeypatch.setattr(runner, "_client", lambda: http)
        monkeypatch.setattr(pagecheck, "_HEALTH", {})
        health = HEALTH | {"check": {"accept": {}}, "browser": True, "look": True}
        monkeypatch.setattr(runner, "health", lambda *_: health)
        cfg = replace(bind(machine, tmp_path, stack), runner_ask=False)
        preview = delivery_previews.render_copy("rapport.docx", source.getvalue(), cfg, "fr", lambda: 160)
        assert preview and preview["rendered"]
        html = "<!doctype html><html><body>test</body></html>"
        page = canvas_work.page_doc({"index.html": html})
        frame = ("<html></html>", "default-src 'none'")
        session = runner.session_of(cfg)
        assert site.on_runner(cfg, html, session, client=http)[1] == ""
        pagecheck.check(cfg, page, frame, client=http)
        checks = [{"name": "load", "steps": [{"do": "wait", "ms": 100}], "expect": {"text": "test"}}]
        assert acceptance.run(cfg, page, frame, checks, client=http).ok
        assert [p for p, _ in calls[:3]] == ["/v1/files", "/v1/exec", "/v1/file"]
        assert len({sid for _, sid in calls[:3]}) == 1 and calls[0][1] != session
        assert calls[3:] == [("/v1/look-site", session), ("/v1/check-page", session), ("/v1/check-page", session)]
        assert len(machine[3]) == 1


@pytest.mark.parametrize("reason", ["health", "budget", "cap", "unavailable"])
def test_no_local_or_shared_fallback_on_refusal(reason, tmp_path, monkeypatch, machine):  # noqa: F811
    _, _, ctx, attempts, leases = machine
    if reason == "health":
        monkeypatch.setattr(runner, "health", lambda _: HEALTH | {"network": "open"})
    elif reason == "budget":
        ctx.seconds_left = lambda: 10
    elif reason == "cap":
        m = Obj(ensure=lambda *a, **k: Obj(ready=False, reason="cap"))
        monkeypatch.setattr(atelier_turn, "manager_for", lambda *_: m)
    else:
        monkeypatch.setattr(atelier_turn, "manager_for", lambda *_: None)
    with ExitStack() as stack:
        transport = httpx.MockTransport(lambda req: pytest.fail("unexpected runner request"))
        http = stack.enter_context(httpx.Client(transport=transport))
        monkeypatch.setattr(runner, "_client", lambda: http)
        cfg = bind(machine, tmp_path, stack)
        with pytest.raises(runner.RunnerDown):
            runner.put_file(cfg, runner.session_of(cfg), "client.xlsx", b"private")
        with pytest.raises(runner.RunnerDown):
            runner.execute(cfg, "test")
        assert site.on_runner(cfg, "private", runner.session_of(cfg)) == (None, "runner_down")
        with pytest.raises(actions.ToolError):
            actions.run_python({"code": "print(42)"}, Context(cfg, None))
        assert not leases and len(attempts) <= 1
        assert [ev["state"] for ev in ctx.events] == ["preparing", "unavailable"]
        assert ctx.events[-1]["reason"] == reason


@pytest.mark.parametrize("owns", [True, False])
def test_project_does_not_open_or_inherit_the_generic_lease(owns, tmp_path, machine):  # noqa: F811
    _, _, ctx, attempts, leases = machine
    with ExitStack() as stack:
        cfg = bind(machine, tmp_path, stack)
        projects = Obj(owner=lambda _: "user:" + UID if owns else "other", meta=lambda _: {})
        project_cfg = ctx.project_runner(ctx, cfg, projects, "project", {}, {})
        assert project_cfg.runner_lease is None
        assert project_cfg.runner_url == (PRIVATE if owns else None)
        assert runner.configured(project_cfg) is owns
        assert len(attempts) == len(leases) == int(owns)

def test_automatic_browser_for_single_file_game_uses_eligible_vm(tmp_path, machine):  # noqa: F811
    from birds.web import canvas_web

    request, _, ctx, attempts, lease = machine
    chat = Obj(conversation_id="mini-jeu")
    ctx.max_inline_file_bytes = 1000000
    with ExitStack() as stack:
        chat_runner.attach(ctx, request, Settings, workspace_access.Grant(UID, "pro"), chat, stack, preview_only=True)
        original = configuration(tmp_path, chat, ctx)
        assert original.runner_url == "https://shared.invalid" and not attempts
        browser = canvas_web._preview_config(original, ctx)
        assert browser.runner_url is None and browser.runner_token is None and not browser.allow_python
        assert runner.endpoint(browser).runner_url == PRIVATE and lease
        assert runner.endpoint(browser).runner_url == PRIVATE and len(attempts) == 1
        assert [e["state"] for e in ctx.events if e.get("type") == "workspace"] == ["preparing", "ready"]
    assert not lease


@pytest.mark.parametrize("prompt, handoff, quota", [
    ("cree un mini jeu snake", False, False),
    ("Crée un mini-site sur les châteaux de la Loire", True, False),
    ("Create a mini-site about the Loire castles", True, False),
    ("Je veux une carte HTML des châteaux de la Loire", True, True),
    # Work-loop models now start an explicit website in the project directly.
    ("Crée un mini-site sur les châteaux de la Loire", False, True),
])
def test_session_without_git_reads_the_same_private_machine_as_the_game(monkeypatch, prompt, handoff, quota):
    from threading import Event

    from birds.canvas import codekit
    from birds.canvas.gitrepo import GitError
    from birds.envs import snapshot
    from birds.harness import FakeClient, models
    from birds.web import canvas_web, codegit_web
    from tests import test_accounts
    from tests.test_agent_first import call
    from tests.test_canvas import _chat
    from tests.test_pagecheck import FIXED, GOOD
    from tests.test_web import _Tok

    starting = Event()
    during_write = []

    class Writer(FakeClient):
        def generate(self, *args, **kwargs):
            if len(self.outputs) == 1:
                during_write.append(starting.wait(2))
            elif handoff and not self.prompts:
                assert not starting.is_set()  # no warm-up before the general chat chooses a site
            return super().generate(*args, **kwargs)

    outputs = [call("create_in_canvas", kind="code", request=prompt)] if handoff else []
    if quota:  # the provider profile also makes a router call for the direct writer
        outputs.append('{"modules":[],"agent":"off","needs_web":false}')
    llm = Writer([*outputs, f"```html\n{FIXED}\n```"])
    monkeypatch.setattr(codekit, "decide", lambda *a, **k: codekit.Picked(images=quota))
    monkeypatch.delenv("BIRD_AGENT_FIRST", raising=False)
    monkeypatch.delenv("BIRD_WORK_LOOP", raising=False)
    llm.model_spec = models.BIRD_35B_FACTORY if quota else models.BIRD_35B
    config = models.BIRD_35B_FACTORY.config() if quota else {"agent_first": handoff}
    monkeypatch.setattr(test_accounts, "Model", lambda: HarnessBackend(llm, _Tok(), model="bird-test", config=config))
    app, db = make(Plans())
    preparation = []
    if quota:
        def full(*a, **k):
            preparation.append("reserve")
            raise GitError("quota")

        def photos(*a, **k):
            preparation.append("photos")
            return canvas_web.CodePictures()

        monkeypatch.setattr(codegit_web.STORE, "new", full)
        monkeypatch.setattr(canvas_web, "plan_code_pictures", photos)
    db.plan["access"] = {**db.plan["access"], "sandbox": True}
    vm = Obj(ready=True, url=PRIVATE, token="hidden-machine-auth", pooled=False)
    opened, peeks, checks = [], [], []

    def ensure(owner, key, *args, **kwargs):
        opened.append((owner, key))
        starting.set()
        return vm

    def peek(owner, key):
        peeks.append((owner, key))
        return vm

    def post(url, **kw):
        assert url == PRIVATE + "/v1/check-page" and kw["headers"]["Authorization"] == "Bearer " + vm.token
        checks.append([f["name"] for f in kw["json"]["doc"]["code"]["files"]])
        return httpx.Response(200, json=GOOD)

    manager = Obj(ensure=ensure, peek=peek, heartbeat=lambda *_: nullcontext())
    monkeypatch.setattr(atelier_turn, "manager_for", lambda _: manager)
    monkeypatch.setattr(snapshot, "_FACTS", {})
    monkeypatch.setattr(pagecheck, "_HEALTH", {})
    health = HEALTH | {"version": 10, "browser": True, "packages": ["npm", "pypi"]}
    monkeypatch.setattr(runner, "health", lambda *_: health)
    monkeypatch.setattr(httpx, "post", post)
    with TestClient(app) as client:
        assert sign_in(client).status_code == 200
        events = _chat(client, prompt)
        assert checks == [["index.html"]]
        assert during_write == [True]
        assert preparation == (["reserve", "photos"] if quota else [])
        answer = next(e for e in events if e["type"] == "answer")
        assert ("projets est plein" in answer["content"]) is quota
        assert [(e["kind"], e["state"]) for e in events if e["type"] == "workspace"] == [
            ("private", "preparing"), ("private", "ready")]
        first = client.post("/api/session/state", json={}).json()["environment"]
        assert (first["kind"], first["state"], first["project"]) == ("dedicated", "ready", None)
        assert "votre compte" in first["place"]
        assert first["network"]["registries"] == ["npm", "pypi"] and "browser" in first["tools"]
        assert "package_access" not in first and "public_web" not in first
        assert not any(secret in str(first) for secret in (PRIVATE, vm.token, *opened[0]))
        # A cached response must not survive a downgrade or a switch to personal inference.
        for sandbox, mode in ((True, "user"), (False, "server"), (None, "server")):
            db.plan["access"] = {**db.plan["access"], "sandbox": sandbox}
            result = client.post("/api/session/state", headers={"X-Bird-Mode": mode},
                                 json={"have": {"environment": first["etag"]}})
            assert result.json()["environment"]["kind"] == "shared"
    assert len(opened) == 1 and peeks == opened


@pytest.mark.parametrize("enabled", [True, False])
@pytest.mark.parametrize("project", [True, False])
def test_session_never_advertises_compute_or_opens_a_machine_for_strict_chat(
        tmp_path, monkeypatch, machine, enabled, project):  # noqa: F811
    _, _, _, attempts, leases = machine
    probes = []
    client, _ = make_panel(tmp_path, health=lambda cfg, client: probes.append(cfg.runner_url))
    panel_plan(client, UID, "plus", access=Obj(chat=True, sandbox=True))
    if enabled:
        monkeypatch.setattr(atelier_turn, "manager_for", lambda _: Obj(peek=lambda *_: Obj(ready=False)))
    else:
        monkeypatch.setenv("BIRD_ATELIER", "0")
    body = {"project": new_project(client, 1)} if project else {}
    env = client.post("/api/session/state", json=body).json()["environment"]
    assert (env["kind"], env["state"], env["fallback"]) == ("dedicated", "unavailable", None)
    assert not env["tools"] and not probes and not attempts and not leases


def test_optional_preview_lease_survives_backend_config_without_opening(tmp_path, machine):  # noqa: F811
    web, _, ctx, attempts, leases = machine
    chat = Obj(conversation_id="presentation")
    ctx.max_inline_file_bytes = 1_000_000
    with ExitStack() as stack:
        chat_runner.attach(ctx, web, Settings, replace(GRANT, required=False), chat, stack, preview_only=True)
        cfg = configuration(tmp_path, chat, ctx)
        assert cfg.preview_lease is ctx.preview_lease and not attempts and not leases
        assert cfg.runner_lease is None and cfg.runner_url == "https://shared.invalid"
    assert cfg.preview_lease.acquire() is None and not attempts


@pytest.mark.parametrize("case", ["disabled", "python", "shell", "project", "variants", "budget", "optional"])
def test_warming_a_private_preview_stays_scoped_to_the_page(tmp_path, monkeypatch, machine, case):  # noqa: F811
    from birds.canvas import codekit, turn
    from birds.harness.agent import Hooks
    from birds.web import canvas_web

    web, _, ctx, attempts, leases = machine
    ctx.max_inline_file_bytes = 1000000
    chat = Obj(conversation_id="page")
    request = Obj(repo={"id": "project"} if case == "project" else None)
    words = {"python": "Écris un script Python", "shell": "Écris un script bash"}.get(case, "Crée un mini-site")
    plan = turn.Plan("create", "code", "a", variants=2 if case == "variants" else 0)
    monkeypatch.setenv("BIRD_PAGECHECK", "off" if case == "disabled" else "on")
    monkeypatch.setenv("BIRD_WORK_LOOP", "0")
    monkeypatch.setattr(codekit, "decide", lambda *a, **k: codekit.Picked())
    if case == "budget":
        ctx.seconds_left = lambda: 25

    # End the request at the writer boundary, before any page or browser call.
    def stop(*args, **kwargs):
        raise StopIteration

    monkeypatch.setattr(turn, "derive_agent", stop)
    with ExitStack() as stack:
        chat_runner.attach(ctx, web, Settings, replace(GRANT, required=False), chat, stack, preview_only=True)
        cfg = replace(configuration(tmp_path, chat, ctx), free_code=True)
        agent = Obj(cfg=cfg, llm=None, hooks=Hooks(), tok=None)
        with pytest.raises(StopIteration):
            canvas_web.run_canvas(agent, plan, request, ctx, user_sent=words, words=words, system="",
                                  history=[], lang="fr", mode="server")
        assert len(attempts) == len(leases) == int(case == "optional")
    assert not leases


# ---------------------------------------------------------------- a slow boot, a machine lost mid-turn (SBX-1)


def _vm_manager(monkeypatch, answers):
    """A manager whose ``ensure`` gives ``answers`` in order (the last one for ever); what it was asked."""
    seen = Obj(ensures=0, doubts=0)

    def ensure(owner, project, policy, wait_s):
        seen.ensures += 1
        return answers[min(seen.ensures, len(answers)) - 1]

    def doubt(*_):
        seen.doubts += 1

    manager = Obj(ensure=ensure, heartbeat=lambda *_: nullcontext(), doubt=doubt)
    monkeypatch.setattr(atelier_turn, "manager_for", lambda *_a, **_kw: manager)
    return seen


STARTING = Obj(ready=False, reason="timeout", state="preparing")


def test_a_machine_still_starting_is_asked_again_by_a_later_tool_call(tmp_path, monkeypatch, machine):  # noqa: F811
    _, _, ctx, *_ = machine
    seen = _vm_manager(monkeypatch, [STARTING, Obj(ready=True, url=PRIVATE, token="hidden-machine-auth", pooled=False)])
    ok = {"ok": True, "exit_code": 0, "stdout": "42", "files": []}
    with ExitStack() as stack:
        http = stack.enter_context(httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200, json=ok))))
        monkeypatch.setattr(runner, "_client", lambda: http)
        cfg = bind(machine, tmp_path, stack)
        with pytest.raises(runner.RunnerDown):
            runner.execute(cfg, "first")
        assert [(e["state"], e.get("reason")) for e in ctx.events] == [("preparing", None), ("unavailable", "starting")]
        # one second later the machine is ready: the next tool call of the SAME turn reaches it
        assert runner.execute(cfg, "second")["stdout"] == "42"
        assert seen.ensures == 2 and ctx.events[-1]["state"] == "ready"
        assert runner.execute(cfg, "third")["stdout"] == "42" and seen.ensures == 2  # then kept for the segment


def test_a_machine_that_never_starts_is_asked_a_bounded_number_of_times(tmp_path, monkeypatch, machine):  # noqa: F811
    _, _, ctx, *_ = machine
    seen = _vm_manager(monkeypatch, [STARTING])
    with ExitStack() as stack:
        cfg = bind(machine, tmp_path, stack)
        for _ in range(chat_runner.MAX_OPENS + 3):
            with pytest.raises(runner.RunnerDown):
                runner.execute(cfg, "again")
        assert seen.ensures == chat_runner.MAX_OPENS
        assert {e.get("reason") for e in ctx.events if e["state"] == "unavailable"} == {"starting"}


def test_an_account_limit_is_not_asked_again_in_the_same_segment(tmp_path, monkeypatch, machine):  # noqa: F811
    seen = _vm_manager(monkeypatch, [Obj(ready=False, reason="cap", state="queued")])
    with ExitStack() as stack:
        cfg = bind(machine, tmp_path, stack)
        for _ in range(3):
            with pytest.raises(runner.RunnerDown):
                runner.execute(cfg, "again")
        assert seen.ensures == 1


def test_a_machine_lost_mid_turn_is_replaced_once_and_its_command_is_never_replayed(tmp_path, monkeypatch, machine):  # noqa: F811
    _, _, ctx, *_ = machine
    other = "https://replacement.invalid"
    seen = _vm_manager(monkeypatch, [Obj(ready=True, url=PRIVATE, token="hidden-machine-auth", pooled=False),
                                     Obj(ready=True, url=other, token="hidden-machine-auth", pooled=False)])
    alive, sent = {"private.invalid", "replacement.invalid"}, []

    def answer(request):
        if request.url.host not in alive:
            raise httpx.ConnectError("gone", request=request)
        sent.append((request.url.host, json.loads(request.content)["code"]))
        return httpx.Response(200, json={"ok": True, "exit_code": 0, "stdout": "ok", "files": []})

    monkeypatch.setattr(runner, "_sleep", lambda _s: None)
    monkeypatch.setattr(runner, "health", lambda t: HEALTH | {"packages": ["pypi", "npm"]}
                        if httpx.URL(t.runner_url).host in alive else None)
    with ExitStack() as stack:
        http = stack.enter_context(httpx.Client(transport=httpx.MockTransport(answer)))
        monkeypatch.setattr(runner, "_client", lambda: http)
        cfg = bind(machine, tmp_path, stack)
        runner.execute(cfg, "one")
        alive.discard("private.invalid")  # the provider took the machine
        with pytest.raises(runner.RunnerDown):
            runner.execute(cfg, "two")
        # the next command is not handed the same dead address: the machine is checked, then prepared again once
        assert runner.execute(cfg, "three")["stdout"] == "ok"
        assert sent == [("private.invalid", "one"), ("replacement.invalid", "three")]  # « two » was never replayed
        assert seen.ensures == 2 and seen.doubts == 1
        assert [e["state"] for e in ctx.events] == ["preparing", "ready", "preparing", "ready"]
        # a second loss in the same segment is said, not papered over with a third machine
        alive.discard("replacement.invalid")
        with pytest.raises(runner.RunnerDown):
            runner.execute(cfg, "four")
        with pytest.raises(runner.RunnerDown):
            runner.execute(cfg, "five")
        assert seen.ensures == 2 and ctx.events[-1] == {"type": "workspace", "kind": "private", "state": "unavailable",
                                                        "reason": "health"}


def test_one_lost_reply_on_a_live_machine_keeps_the_machine(tmp_path, monkeypatch, machine):  # noqa: F811
    seen = _vm_manager(monkeypatch, [Obj(ready=True, url=PRIVATE, token="hidden-machine-auth", pooled=False)])
    fail = [True]

    def answer(request):
        if fail[0]:
            fail[0] = False
            raise httpx.ReadError("cut", request=request)
        return httpx.Response(200, json={"ok": True, "exit_code": 0, "stdout": "ok", "files": []})

    monkeypatch.setattr(runner, "health", lambda _t: HEALTH | {"packages": ["pypi", "npm"]})
    with ExitStack() as stack:
        http = stack.enter_context(httpx.Client(transport=httpx.MockTransport(answer)))
        monkeypatch.setattr(runner, "_client", lambda: http)
        cfg = bind(machine, tmp_path, stack)
        with pytest.raises(runner.RunnerLost, match="may have run"):
            runner.execute(cfg, "write")
        assert runner.execute(cfg, "ls")["stdout"] == "ok"
        assert seen.ensures == 1 and seen.doubts == 0
