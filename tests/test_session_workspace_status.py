"""Session distinguishes a dormant private machine from Compute and a failed launch."""
from types import SimpleNamespace as Obj

import pytest

from birds.web import atelier_turn, chat_runner
from birds.web.studio import identity
from birds.workshop.lifecycle import Ensured
from tests.test_atelier_access import UID, private_rollout  # noqa: F401
from tests.test_envs_snapshot import HEALTH
from tests.test_session_panel_web import SECRET, make, new_project, panel_plan

STATE = "/api/session/state"
SETTINGS = "/api/session/environment"


@pytest.fixture
def session(tmp_path, monkeypatch, private_rollout):  # noqa: F811
    monkeypatch.setattr(identity, "current", lambda _: identity.Identity(UID))
    peeks, probes = [], []
    vm = Obj(answer=Ensured("none"), ensure=lambda *_: pytest.fail("opening Session cannot launch a VM"))

    def peek(owner, key):
        peeks.append((owner, key))
        return vm.answer

    def health(cfg, client):
        probes.append(cfg.runner_url)
        return {**HEALTH, "bird_relay": atelier_turn.relay_gate.VERSION, "packages": ["pypi", "npm"]}

    vm.peek = peek
    monkeypatch.setattr(atelier_turn, "manager_for", lambda _: vm)
    client, store = make(tmp_path, health=health)
    panel_plan(client, UID, "pro", access=Obj(chat=True, sandbox=True))
    return client, store, vm, peeks, probes


def test_pre_code_search_idle_start_then_verified_account_vm(session):
    client, _, vm, peeks, probes = session
    first = client.post(STATE, json={}).json()["environment"]
    assert first["kind"] == "dedicated" and first["issue"] == "idle"
    assert first["can_configure_project"] and not first["tools"] and not first["fallback"]
    assert not probes and "package_access" not in first
    vm.answer = Ensured("preparing")
    waiting = client.post(STATE, json={"have": {"environment": first["etag"]}}).json()["environment"]
    assert waiting["issue"] == "starting" and waiting["state"] != "ready" and not probes
    vm.answer = Ensured("ready", "https://machine.invalid", "synthetic-token")
    result = client.post(STATE, json={"have": {"environment": waiting["etag"]}})
    active = result.json()["environment"]
    assert active["state"] == "ready" and "issue" not in active and "browser" in active["tools"]
    owner = "user:" + UID
    key = chat_runner.machine_key(SECRET, owner)
    assert peeks == [(owner, key)] * 3 and probes == [vm.answer.url]
    assert all(v not in result.text for v in (vm.answer.url, vm.answer.token, owner, key))


@pytest.mark.parametrize(("state", "reason", "issue"), [
    ("stored", "", "idle"), ("queued", "cap", "cap"), ("queued", "fleet", "fleet"),
    ("unavailable", "provider-private-details", "not_ready"), ("unavailable", "store", "not_ready"),
])
def test_private_status_is_sanitised_without_a_shared_probe(session, state, reason, issue):
    client, _, vm, _, probes = session
    vm.answer = Ensured(state, reason=reason)
    result = client.post(STATE, json={})
    env = result.json()["environment"]
    assert env["issue"] == issue and env["state"] == "unavailable" and not env["tools"]
    assert not probes and "provider-private-details" not in result.text


@pytest.mark.parametrize("required", [True, None])
def test_project_settings_before_first_command_no_github_and_no_vm(session, required):
    client, store, _, peeks, probes = session
    panel_plan(client, UID, "pro", access=Obj(chat=True, sandbox=required))
    start = client.post(STATE, json={}).json()["environment"]
    assert start["can_configure_project"] and "public_web" not in start and "package_access" not in start
    assert start["kind"] == ("dedicated" if required else "shared")
    assert len(peeks) == int(bool(required))
    probes.clear()
    response = client.post("/api/code/project/new", json={"name": "Loire", "files": [
        {"path": "README.md", "text": "# Loire\n"}]})
    pid = response.json()["project"]
    assert store.owner(pid) == "user:" + UID
    initial = client.post(SETTINGS, json={"project": pid}).json()
    saved = client.post(SETTINGS, json={"project": pid, "revision": initial["revision"], "packages": False,
                                        "ports": [3000], "variables": {"REGION": "Loire"}})
    assert saved.status_code == 200 and saved.json()["ports"] == [3000]
    assert client.post(SETTINGS, json={"project": pid}).json() == saved.json()
    state = client.post(STATE, json={"project": pid}).json()["environment"]
    assert not state["package_access"] and not state["project"]["github"]
    assert state["kind"] == "dedicated" and state["issue"] == "idle" and not probes
    assert peeks[-1] == ("user:" + UID, atelier_turn.project_key(SECRET, pid, packages=False))
    assert "can_configure_project" not in state


def test_no_stale_authority_after_downgrade_or_personal_mode(session):
    client, _, _, peeks, _ = session
    panel_plan(client, UID, "plus")
    first = client.post(STATE, json={}).json()["environment"]
    assert first["can_configure_project"]
    for plan, mode in (("plus", "user"), ("free", "server")):
        panel_plan(client, UID, plan)
        result = client.post(STATE, json={"have": {"environment": first["etag"]}}, headers={"X-Bird-Mode": mode})
        env = result.json()["environment"]
        assert env["kind"] == "shared" and "can_configure_project" not in env
    assert not peeks


@pytest.mark.parametrize("state", ["none", "preparing", "stored"])
def test_idle_private_project_is_not_a_confirmed_fallback(session, state):
    client, _, vm, _, probes = session
    panel_plan(client, UID, "plus")
    vm.answer = Ensured(state)
    env = client.post(STATE, json={"project": new_project(client, 1)}).json()["environment"]
    assert env["issue"] == ("starting" if state == "preparing" else "idle")
    assert env["kind"] == "dedicated" and not env["fallback"] and not probes


@pytest.mark.parametrize("health", [
    {"ok": True}, {**HEALTH, "network": "open"}, {**HEALTH, "sessions": "shared"},
    {**HEALTH, "ready": "yes"},
])
def test_shared_snapshot_only_reports_a_runner_the_code_loop_would_accept(tmp_path, health):
    client, _ = make(tmp_path, health=lambda *_: health)
    env = client.post(STATE, json={"project": new_project(client, 1)}).json()["environment"]
    assert env["kind"] == "shared" and env["state"] == "unavailable" and not env["tools"]


def test_stale_shared_environment_cannot_report_compute_on_an_isolation_only_plan(session, monkeypatch):
    client, store, _, peeks, probes = session
    monkeypatch.setenv("BIRD_ENVIRONMENTS", "1")
    pid = new_project(client, 1)
    store.write_meta(pid, {**store.meta(pid), "env": {"id": "calcul"}})
    env = client.post(STATE, json={"project": pid}).json()["environment"]
    assert env["state"] == "unavailable" and env["issue"] == "policy"
    assert not probes and not peeks and not env["tools"] and "public_web" not in env
