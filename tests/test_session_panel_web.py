"""``POST /api/session/state`` (birds/web/session_web.py): the snapshot of a plain conversation and of a code
project, who may read it, the switch, and the health flag of the real app."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from birds.envs import snapshot
from birds.web import codegit_web, session_web
from tests.test_envs_snapshot import FORBIDDEN, HEALTH

SECRET = b"s" * 32


class Settings:
    signing_secret = SECRET
    pin_dns = False
    runner_url = "https://bird-runner-production-1a2b.up.railway.app"
    runner_token = "tok-very-secret"
    admin_emails = ("owner@example.com",)


class NoRunner(Settings):
    runner_url = None
    runner_token = None


def make(tmp_path, settings=Settings, health=lambda cfg, client=None: HEALTH, guard=lambda r: None):
    snapshot._FACTS.clear()
    app = FastAPI()
    store = codegit_web.Store(tmp_path / "projects", SECRET)
    codegit_web.register(app, settings(), guard_request=guard, check_access=lambda r: None,
                         rate_allow=lambda r: True, store=store)  # fmt: skip
    session_web.register(app, settings(), guard_request=guard, check_access=lambda r: None, health=health)
    return TestClient(app), store


def panel_plan(client, uid, plan_id, **plan_details):
    """Provide an account and the current server-side assignment, independent of the cookie's tier."""
    state = client.app.state
    member = SimpleNamespace(id=uid, tier="free")
    state.account_of = lambda _: member
    state.quota_clock = lambda: 10
    state.accounts = SimpleNamespace(enabled=True, policy=lambda _: object())

    def usage(account, policy, now, *, fresh=False):
        assert account is member and fresh
        return SimpleNamespace(plan=SimpleNamespace(id=plan_id, **plan_details))

    state.accounts.usage = usage


def new_project(c, n=2):
    files = [{"path": "index.html", "text": "<h1>Bonjour</h1>\n"}]
    st = c.post("/api/code/project/new", json={"name": "Mon café", "files": files}).json()
    for i in range(1, n):
        files = [*files, {"path": f"p{i}.html", "text": "<p>x</p>\n"}]
        r = c.post("/api/code/project/commit", json={"project": st["project"], "files": files, "message": f"Page {i}"})
        assert r.status_code == 200, r.text
    return st["project"]


def test_a_plain_conversation_gets_the_environment_only(tmp_path):
    c, _ = make(tmp_path)
    got = c.post("/api/session/state", json={}).json()
    assert set(got) == {"v", "generated_at", "environment"}
    env = got["environment"]
    assert (env["id"], env["name"], env["kind"], env["state"], env["mode"]) == ("calcul", "Calcul", "shared", "ready", "online")
    assert env["network"] == {"level": "none", "hosts": [], "declared": "none"} and env["project"] is None
    assert env["tools"] == ["python", "commands", "background", "browser"] and env["secrets"] == []
    assert c.post("/api/session/state", json={"lang": "en"}).json()["environment"]["name"] == "Compute"


def test_without_a_runner_the_panel_is_told_so(tmp_path):
    asked = []
    c, _ = make(tmp_path, NoRunner, health=lambda cfg, client=None: asked.append(1))
    env = c.post("/api/session/state", json={}).json()["environment"]
    assert env["state"] == "not_configured" and env["tools"] == [] and asked == []


def test_a_runner_that_does_not_answer_is_unavailable(tmp_path):
    c, _ = make(tmp_path, health=lambda cfg, client=None: None)
    assert c.post("/api/session/state", json={}).json()["environment"]["state"] == "unavailable"


def test_a_project_brings_its_changes(tmp_path):
    c, store = make(tmp_path)
    pid = new_project(c, 3)
    got = c.post("/api/session/state", json={"project": pid}).json()
    assert got["environment"]["project"] == {"name": "Mon café", "github": None, "branch": "main",
                                             "unpublished_versions": None}  # fmt: skip
    ch = got["changes"]
    assert ch["versions"] == 3 and ch["published"] is None
    assert [(u["kind"], u["add"], u["del"]) for u in ch["units"]] == [("last", 1, 0), ("project", 2, 0)]
    # linked to GitHub by the publish route (meta["github"]): what is not published is counted
    meta = store.meta(pid)
    first = c.post("/api/code/project/state", json={"project": pid}).json()["log"][-1]["sha"]
    meta["github"] = {"full_name": "ada/cafe", "branch": "main", "url": "https://github.com/ada/cafe/tree/main",
                      "at": 1765400000, "head": first}  # fmt: skip
    store.write_meta(pid, meta)
    got2 = c.post("/api/session/state", json={"project": pid, "have": {"environment": got["environment"]["etag"]}}).json()
    assert got2["changes"]["units"][0] == {"kind": "unpublished", "versions": 2, "add": 2, "del": 0, "files": 2}
    assert got2["changes"]["published"]["repo"] == "ada/cafe"
    assert got2["environment"]["project"]["unpublished_versions"] == 2  # the block changed: sent whole
    got3 = c.post("/api/session/state", json={"project": pid, "have": {
        "environment": got2["environment"]["etag"], "changes": got2["changes"]["etag"]}}).json()  # fmt: skip
    assert got3["environment"] == {"etag": got2["environment"]["etag"], "same": True} and got3["changes"]["same"] is True
    raw = json.dumps(got2, ensure_ascii=False).lower()
    for word in FORBIDDEN:
        assert word not in raw, word


def test_another_persons_project_does_not_exist(tmp_path, monkeypatch):
    from birds.web.studio import identity

    c, store = make(tmp_path)
    alice = identity.Identity("11111111-1111-4111-8111-111111111111", "alice@example.com", None)
    bob = identity.Identity("22222222-2222-4222-8222-222222222222", "bob@example.com", None)
    monkeypatch.setattr(identity, "current", lambda request: alice)
    pid = new_project(c, 1)
    assert store.owner(pid) == f"user:{alice.user_id}"
    assert c.post("/api/session/state", json={"project": pid}).status_code == 200
    monkeypatch.setattr(identity, "current", lambda request: bob)
    assert c.post("/api/session/state", json={"project": pid}).status_code == 404
    assert c.post("/api/code/project/state", json={"project": pid}).status_code == 404  # the same rule as the Projet tab
    monkeypatch.setattr(identity, "current", lambda request: identity.ANONYMOUS)
    assert c.post("/api/session/state", json={"project": pid}).status_code == 404
    assert c.post("/api/session/state", json={"project": "cp_" + "f" * 32}).status_code == 404
    assert c.post("/api/session/state", json={"project": "../../etc"}).status_code == 404


def test_the_switch(tmp_path, monkeypatch):
    from birds.web.studio import identity

    c, _ = make(tmp_path)
    monkeypatch.setenv("BIRD_SESSION_PANEL", "0")
    assert session_web.mode() == "0" and c.post("/api/session/state", json={}).status_code == 404
    monkeypatch.setenv("BIRD_SESSION_PANEL", "owner")
    assert c.post("/api/session/state", json={}).status_code == 404
    owner = identity.Identity("11111111-1111-4111-8111-111111111111", "Owner@example.com", None)
    monkeypatch.setattr(identity, "current", lambda request: owner)
    assert c.post("/api/session/state", json={}).status_code == 200
    monkeypatch.delenv("BIRD_SESSION_PANEL")
    assert session_web.mode() == "1"


def test_the_route_is_guarded(tmp_path):
    from fastapi import HTTPException

    def guard(request):
        if request.headers.get("sec-fetch-site") == "cross-site":
            raise HTTPException(403, "cross-site")

    c, _ = make(tmp_path, guard=guard)
    assert c.post("/api/session/state", json={}, headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert c.get("/api/session/state").status_code == 405  # the capability never travels in a URL
    assert c.post("/api/session/state", json={"project": "x" * 200}).status_code == 422


def test_the_real_app_registers_the_route_and_says_so_in_health(tmp_path, monkeypatch):
    from birds.web.server import create_app
    from tests.test_web import settings

    monkeypatch.setenv("BIRD_CODE_DIR", str(tmp_path / "code"))
    with TestClient(create_app(settings())) as c:
        assert c.get("/api/health").json()["session_panel"] == "1"
        got = c.post("/api/session/state", json={})
        assert got.status_code == 200, got.text
        assert got.json()["environment"]["state"] == "not_configured"  # the test settings have no runner
        r = c.post("/api/code/project/new", json={"name": "Démo", "files": [{"path": "a.py", "text": "print(1)\n"}]})
        got = c.post("/api/session/state", json={"project": r.json()["project"]}).json()
        assert got["changes"]["versions"] == 1 and got["environment"]["project"]["name"] == "Démo"
        evil = {"Origin": "https://evil.example", "Sec-Fetch-Site": "cross-site"}
        assert c.post("/api/session/state", json={}, headers=evil).status_code == 403


@pytest.mark.parametrize("name", ["session-panel.js", "session-panel-data.js", "session-panel-i18n.js", "session-panel.css",
                                  "env-settings.js", "canvas-vfs.js"])  # fmt: skip
def test_the_static_files_exist(name):
    from birds.web.assets import STATIC_DIR

    assert (STATIC_DIR / name).is_file(), name


def test_session_panel_node_unit_tests():
    """tests/js/session-panel.test.mjs: the chip, the six blocks, empty states, merge, FR/EN parity."""
    import os
    import shutil
    import subprocess
    from pathlib import Path

    if shutil.which("node") is None:
        pytest.skip("Node not installed")
    result = subprocess.run(["node", "--test", str(Path(__file__).parent / "js" / "session-panel.test.mjs")],
                            capture_output=True, text=True, timeout=60, env={**os.environ, "CI": "1"})  # fmt: skip
    assert result.returncode == 0, result.stdout[-3000:] + result.stderr[-1000:]


def test_the_panel_loads_after_the_first_screen_and_keeps_the_csp():
    """One import() in app.js, nothing in the first screen's graph; no inline style or handler (CSP: 'self' only)."""
    from birds.web import assets

    app = (assets.STATIC_DIR / "app.js").read_text()
    assert app.count('import("./session-panel.js")') == 1
    assert "session-panel.js" not in assets.static_graph("app.js")
    graph = assets.static_graph("session-panel.js")
    assert {"session-panel-data.js", "session-panel-i18n.js", "core.js", "terminal-data.js"} <= set(graph)
    src = (assets.STATIC_DIR / "session-panel.js").read_text()
    assert "style=" not in src and ".style." not in src and "onclick=" not in src and "eval(" not in src
    assert "http://" not in src.replace("http://www.w3.org/2000/svg", "") and "https://" not in src


def test_panel_finds_the_chat_machine_without_launching_another(tmp_path, monkeypatch):
    from birds.web import atelier_turn
    from birds.web.studio import identity

    c, _ = make(tmp_path)
    alice = identity.Identity("11111111-1111-4111-8111-111111111111", "owner@example.com", None)
    panel_plan(c, alice.user_id, "plus")
    monkeypatch.setattr(identity, "current", lambda request: alice)
    monkeypatch.setenv("BIRD_ATELIER", "owner")
    monkeypatch.setenv("BIRD_ENGINE_MODES", "atelier:owner")
    monkeypatch.setenv("BIRD_ATELIER_RAILWAY_ENVIRONMENT", atelier_turn.ENVIRONMENT)
    seen = []

    def peek(owner, key):
        seen.append((owner, key))
        return SimpleNamespace(ready=True, url="https://machine.invalid", token="private")

    monkeypatch.setattr(atelier_turn, "manager_for", lambda settings: SimpleNamespace(peek=peek))
    token = new_project(c, 1)
    response = c.post("/api/session/state", json={"project": token})
    assert response.json()["environment"]["id"] == "atelier"
    assert seen[0][0] == alice.owner and len(seen[0][1]) == 24
    assert "private" not in response.text and "machine.invalid" not in response.text


@pytest.mark.parametrize(("changes", "reason"), [
    ({"ready": False}, "not_ready"), ({"ok": False}, "not_ready"),
    ({"network": "open"}, "isolation"), ({"sessions": "shared"}, "isolation"),
    ({"background": None}, "background"), ({"bird_relay": 0}, "relay_version"),
    ({}, ""),
])
def test_private_runner_must_also_be_usable_by_chat(tmp_path, monkeypatch, changes, reason):
    from birds.web import atelier_turn
    from birds.web.studio import identity

    calls = []

    def health(cfg, client):
        calls.append(True)
        return {**HEALTH, "bird_relay": atelier_turn.relay_gate.VERSION,
                "packages": ["pypi", "npm", "npm", "https://machine.invalid", {"token": "private"}], **changes}

    c, _ = make(tmp_path, health=health)
    alice = identity.Identity("11111111-1111-4111-8111-111111111111", "owner@example.com", None)
    panel_plan(c, alice.user_id, "essential")
    monkeypatch.setattr(identity, "current", lambda request: alice)
    monkeypatch.setenv("BIRD_ATELIER", "owner")
    monkeypatch.setenv("BIRD_ENGINE_MODES", "atelier:owner")
    monkeypatch.setenv("BIRD_ATELIER_RAILWAY_ENVIRONMENT", atelier_turn.ENVIRONMENT)
    machine = SimpleNamespace(ready=True, url="https://machine.invalid", token="private")
    monkeypatch.setattr(atelier_turn, "manager_for", lambda settings: SimpleNamespace(peek=lambda *_: machine))
    c.app.state.engine_relay = lambda: SimpleNamespace(
        health=lambda: {"upstream": True}, cfg=SimpleNamespace(profile="bird-35b-fast"))
    c.app.state.engine = {"store": object()}
    token = new_project(c, 1)

    def state(tag=""):
        body = {"project": token, "have": {"environment": tag} if tag else {}}
        return c.post("/api/session/state", json=body).json()["environment"]

    first = state()
    if reason:
        assert first["issue"] == reason and first["state"] == "unavailable" and not first["tools"]
        assert "registries" not in first["network"]
        return
    assert first["state"] == "ready" and "issue" not in first
    assert first["network"] == {"level": "none", "hosts": [], "declared": "none", "registries": ["npm", "pypi"]}
    assert "private" not in json.dumps(first) and "machine.invalid" not in json.dumps(first)
    c.app.state.engine["store"] = None
    changed = state(first["etag"])
    assert changed["state"] == "unavailable" and changed["issue"] == "no_store"
    assert "registries" not in changed["network"]
    c.app.state.engine_relay = None
    assert state(changed["etag"])["issue"] == "no_relay"
    assert len(calls) == 1  # recheck configuration even when the machine facts are cached


@pytest.fixture
def private_panel(tmp_path, monkeypatch):
    from birds.web import atelier_turn
    from birds.web.studio import identity

    alice = identity.Identity("11111111-1111-4111-8111-111111111111", "owner@example.com", None)
    monkeypatch.setattr(identity, "current", lambda _: alice)
    monkeypatch.setenv("BIRD_ATELIER", "owner")
    monkeypatch.setenv("BIRD_ENGINE_MODES", "atelier:owner")
    monkeypatch.setenv("BIRD_ATELIER_RAILWAY_ENVIRONMENT", atelier_turn.ENVIRONMENT)
    monkeypatch.setenv("BIRD_ATELIER_PUBLIC_WEB", "1")
    machine = SimpleNamespace(ready=True, url="https://machine.invalid", token="private")
    monkeypatch.setattr(atelier_turn, "manager_for", lambda _: SimpleNamespace(peek=lambda *_: machine))
    c, _ = make(tmp_path, health=lambda *_: {**HEALTH, "bird_relay": atelier_turn.relay_gate.VERSION, "packages": ["npm"]})
    panel_plan(c, alice.user_id, "plus")
    return c, alice.user_id, new_project(c)


def test_model_change_rechecks_private_execution_but_keeps_project_and_settings(private_panel):
    c, _, token = private_panel
    app = c.app.state
    app.engine = {"store": object()}
    app.engine_profile = "bird-35b"
    app.engine_relay = lambda: SimpleNamespace(health=lambda: {"upstream": True},
                                              cfg=SimpleNamespace(profile=app.engine_profile))
    app.hosted = SimpleNamespace(on=lambda _: True, backend=lambda _: object(),
                                 choose=lambda *_: pytest.fail("opening Session must not probe a model"))

    def read(selected, tag="", mode="server"):
        res = c.post("/api/session/state", headers={"X-Bird-Mode": mode},
                     json={"project": token, "model": selected, "have": {"environment": tag}})
        assert res.status_code == 200 and res.json()["changes"]
        for secret in (token, "machine.invalid", "private", "owner@example.com", "bird-35b", "ext-test"):
            assert secret not in res.text
        return res.json()["environment"]

    first = read("bird-35b")
    assert first["state"] == "ready" and first["public_web"]
    for selected in ("bird-35b-factory", "ext-test", "gpt-oss-120b", "bird-35b-fast", "", None):
        off = read(selected, first["etag"])
        assert off["state"] == "unavailable" and off["issue"] == "model"
        assert not off["tools"] and "registries" not in off["network"]
        assert off["project"] == first["project"] and off["public_web"] == first["public_web"]
    assert read("bird-35b", off["etag"]) == first
    assert read("bird-35b", mode="user")["issue"] == "model"
    app.hosted.on = lambda _: False
    assert read("bird-35b")["issue"] == "model"
    app.hosted.on = lambda _: True
    for profile in ("bird-35b-factory", "ext-test", "gpt-oss-120b"):
        app.engine_profile = profile
        assert read(profile)["issue"] == "model"  # not even a misconfigured relay permits external routes


@pytest.mark.parametrize("selected", ["bird-35b", "bird-35b-fast", "bird-35b-factory", "ext-test"])
def test_provider_uses_existing_private_runner_without_inference_relay(private_panel, monkeypatch, selected):
    from birds.web import atelier_turn, cloud_usage, vault

    c, uid, token = private_panel
    app = c.app.state
    plan = "business" if selected == "ext-test" else "plus"
    panel_plan(c, uid, plan, price_cents=500, access=SimpleNamespace(chat=True, sandbox=True))
    rate = {"id": cloud_usage.rate_id(selected), "label": "Test", "provider": "ovh",
            "remote_model": "Test-35B", "context": 32768, "vision": False, "enabled": True}
    offer = {"uid": uid, "plan_id": plan, "remaining_micros": 50, "rates": {rate["id"]: rate}}
    app.monthly_offer = app.cloud_offer = lambda _: offer
    key = "fictitious.ovh.token"
    monkeypatch.setattr(vault, "setting", {"BIRD_CATALOGUE_OVH_TOKEN": key}.get)
    app.hosted = SimpleNamespace(on=lambda model: model == selected, backend=lambda _: object(),
                                 choose=lambda *_: pytest.fail("viewing Session must not wake a model"))

    def read(tag="", mode="server"):
        response = c.post("/api/session/state", headers={"X-Bird-Mode": mode},
                          json={"project": token, "model": selected, "have": {"environment": tag}})
        assert response.status_code == 200 and response.json()["changes"]
        assert not any(value in response.text for value in (token, uid, selected, key, "machine.invalid", "private"))
        return response.json()["environment"]

    # The fixture's manager only implements peek. There is no model relay or relay store.
    with monkeypatch.context() as patch:
        patch.setattr(atelier_turn, "services", lambda _: pytest.fail("this provider does not use a model relay"))
        first = read()
    assert first["id"] == "atelier" and first["state"] == "ready" and "issue" not in first
    assert first["tools"] == ["python", "commands", "background", "browser"]
    assert first["network"]["registries"] == ["npm"]
    assert read(mode="user")["issue"] == "model"
    # Entitlements and route availability must be refreshed even if the runner facts are cached.
    offer["uid"] = "another-user"
    assert read(first["etag"])["state"] == "unavailable"
    offer["uid"] = uid
    offer["remaining_micros"] = 0
    assert read(first["etag"])["state"] == "unavailable"
    offer["remaining_micros"] = 50
    offer["rates"].clear()
    unavailable = read(first["etag"])
    assert unavailable["state"] == "unavailable" and unavailable["issue"] == "model" and not unavailable["tools"]
    offer["rates"][rate["id"]] = rate
    assert read(unavailable["etag"]) == first
    if selected == "ext-test":
        monkeypatch.setattr(vault, "setting", lambda _: None)
    else:
        app.hosted.on = lambda _: False
        assert read()["state"] == "unavailable"
        app.hosted.on = lambda _: True
        app.hosted.backend = lambda _: None
    assert read()["state"] == "unavailable"


def test_provider_never_overrides_runner_checks_or_workspace_entitlement(private_panel, monkeypatch):
    from birds.web import atelier_turn

    c, uid, token = private_panel
    data = {"project": token, "model": "ext-test"}

    def forbidden(*_):
        pytest.fail("Do not consult a provider before the runner and account checks succeed")

    monkeypatch.setattr(atelier_turn, "project_tools_supported", forbidden)
    monkeypatch.setattr(atelier_turn, "runner_issue", lambda _: "isolation")
    env = c.post("/api/session/state", json=data).json()["environment"]
    assert env["id"] == "atelier" and env["issue"] == "isolation" and not env["tools"]
    monkeypatch.setattr(atelier_turn, "manager_for", forbidden)
    for plan, price, sandbox in (("free", 0, True), ("plus", 500, False), ("business", 0, True)):
        panel_plan(c, uid, plan, price_cents=price, access=SimpleNamespace(chat=True, sandbox=sandbox))
        assert c.post("/api/session/state", json=data).json()["environment"]["id"] == "calcul"
    panel_plan(c, uid, "plus")
    c.app.state.bird_local = object()
    assert c.post("/api/session/state", json=data).json()["environment"]["mode"] == "local"
