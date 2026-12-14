"""Private VM package policy, independent of both the model route and public web readers."""
from contextlib import ExitStack
from types import SimpleNamespace as Obj

import pytest

from birds.harness import runner
from birds.web import atelier_turn, project_runner, workspace_access
from birds.web.studio import identity
from birds.workshop.policy import PROJECT_PACKAGES, project_policy
from tests.test_atelier_access import UID, private_rollout  # noqa: F401
from tests.test_atelier_public_web import GET, SET, USER, project  # noqa: F401
from tests.test_atelier_resume import SECRET, URL
from tests.test_atelier_resume import scenario as recovery  # noqa: F401
from tests.test_atelier_turn import scenario  # noqa: F401
from tests.test_project_runner import HEALTH, PRIVATE, Settings, machine  # noqa: F401
from tests.test_session_panel_web import make, new_project, panel_plan
from tests.test_work_new_project import agent_for
from tests.test_workshop import rig


def test_packages_are_local_to_the_project_and_do_not_reset_web_access(project, monkeypatch):  # noqa: F811
    client, store, pid = project
    other = new_project(client, 1)
    head = store.open(pid).ref()
    before = client.post(GET, json={"project": pid}).json()["environment"]
    assert before["package_access"] is True
    assert client.post(SET, json={"project": pid, "packages": "false"}).status_code == 422
    changed = client.post(SET, json={"project": pid, "packages": False, "mode": "auto"}).json()
    assert not changed["package_access"] and changed["public_web"]["mode"] == "auto"
    after = client.post(GET, json={"project": pid, "have": {"environment": before["etag"]}}).json()["environment"]
    assert after["package_access"] is False and before["etag"] != after["etag"]
    assert project_policy(store.meta(other)).packages and store.open(pid).ref() == head
    assert not client.post(SET, json={"project": pid, "mode": "ask"}).json()["package_access"]
    monkeypatch.setenv("BIRD_ATELIER_PUBLIC_WEB", "0")
    assert client.post(SET, json={"project": pid, "packages": True}).json() == {"package_access": True}
    env = client.post(GET, json={"project": pid}).json()["environment"]
    assert "public_web" not in env and env["package_access"] is True
    monkeypatch.setenv("BIRD_ATELIER_PUBLIC_WEB", "1")
    assert client.post(GET, json={"project": pid}).json()["environment"]["public_web"]["mode"] == "ask"


def test_package_settings_require_current_private_owner(project, monkeypatch):  # noqa: F811
    client, store, pid = project
    for user in (None, identity.Identity("22222222-2222-4222-8222-222222222222", USER.email, None), USER):
        monkeypatch.setattr(identity, "current", lambda _, ident=user: ident or identity.Identity(None, None, None))
        if user:
            panel_plan(client, user.user_id, "free" if user == USER else "pro")
        assert client.post(SET, json={"project": pid, "packages": False}).status_code == 404
        assert PROJECT_PACKAGES not in store.meta(pid)


@pytest.mark.parametrize("registries", [None, ["npm"], ["unknown"], []])
def test_snapshot_verifies_closed_gate_and_uses_restricted_machine_key(tmp_path, monkeypatch, registries):
    seen = []
    client, _ = make(tmp_path, health=lambda *_: HEALTH | {"version": 10, "packages": registries})
    panel_plan(client, USER.user_id, "plus")
    monkeypatch.setattr(identity, "current", lambda _: USER)
    ready = Obj(ready=True, url=PRIVATE, token="hidden-machine-auth")
    manager = Obj(peek=lambda owner, key: seen.append(key) or ready)
    monkeypatch.setattr(atelier_turn, "manager_for", lambda settings: manager)
    client.app.state.engine_relay = lambda: Obj(health=lambda: {"upstream": True}, cfg=Obj(profile="bird-35b"))
    client.app.state.engine = {"store": object()}
    token = new_project(client, 1)
    assert client.post(SET, json={"project": token, "packages": False}).status_code == 200
    env = client.post(GET, json={"project": token}).json()["environment"]
    assert seen == [atelier_turn.project_key(Settings.signing_secret, token, packages=False)]
    assert env["package_access"] is False and "registries" not in env["network"]
    assert (env["state"] == "ready") == bool(env["tools"]) == (registries == [])


@pytest.mark.parametrize("cap", [1, 2])
def test_distinct_lease_keys_keep_running_machine_alive_and_respect_account_cap(cap):
    manager, driver, _, owner = rig(cap=cap)
    original = atelier_turn.project_key(SECRET, "site")
    restricted = atelier_turn.project_key(SECRET, "site", packages=False)
    assert original != restricted and original == atelier_turn.project_key(SECRET, "site", packages=True)
    first = manager.ensure(owner, original, project_policy({}))
    assert first.ready and driver.machines["m0001"]["spec"].env["RUNNER_PACKAGES"] == "pypi,npm"
    manager.runner_env["RUNNER_PACKAGES"] = "npm"  # cannot override an explicit denial
    new = manager.ensure(owner, restricted, project_policy({PROJECT_PACKAGES: False}))
    if cap == 1:
        assert not new.ready and new.reason == "cap" and len(driver.machines) == 1
    else:
        assert new.ready and first.url != new.url
        assert driver.machines["m0002"]["spec"].env["RUNNER_PACKAGES"] == ""
        assert driver.health(new.url, new.token)["packages"] == []
    assert manager.peek(owner, original).url == first.url
    assert not [entry for entry in driver.calls if entry[0] == "destroy"]


@pytest.mark.parametrize("registries", [None, False, "npm", ["pypi"], ["npm", "pypi"], []])
def test_external_project_tools_refuse_missing_or_mismatched_attestation(machine, monkeypatch, tmp_path, registries):  # noqa: F811
    web, _, ctx, attempts, lease = machine
    monkeypatch.setattr(runner, "health", lambda _: HEALTH | {"packages": registries})
    projects = Obj(owner=lambda _: "user:" + UID, meta=lambda _: {PROJECT_PACKAGES: False})
    state = {}
    with ExitStack() as stack:
        select = project_runner.bind(web, Settings, workspace_access.Grant(UID, "plus"), "ext-test", stack)
        cfg = agent_for(tmp_path, []).cfg
        routed = select(ctx, cfg, projects, "site", state, {})
        assert attempts == [atelier_turn.project_key(Settings.signing_secret, "site", packages=False)]
        assert ctx.events[-1]["kind"] == "private"
        if registries == []:
            assert routed.runner_url == PRIVATE and lease and ctx.events[-1]["packages"] is False
            projects.meta = lambda _: {PROJECT_PACKAGES: True}
            assert not runner.configured(select(ctx, cfg, projects, "site", state, {}))
            assert len(attempts) == 1 and lease  # never move a running continuation to a different machine
        else:
            assert not runner.configured(routed) and not lease and ctx.events[-1]["state"] == "unavailable"


@pytest.mark.parametrize("registries", [None, ["npm", "pypi"], []])
def test_native_cli_checks_registry_attestation_before_launch(scenario, monkeypatch, registries):  # noqa: F811
    args, spec, *_ = scenario
    args["projects"].meta = lambda _: {PROJECT_PACKAGES: False}
    monkeypatch.setattr(atelier_turn.runner, "health", lambda *_: HEALTH | {"packages": registries})
    got = atelier_turn.drive(**args, get_manager=lambda: atelier_turn.workshop.build(args["settings"]))
    assert bool(got) == bool(spec) == (registries == [])


def test_resume_collects_the_original_vm_even_after_policy_changed(recovery, monkeypatch):  # noqa: F811
    client, ticket, _, token, sha = recovery
    ws = Obj(st={"sync": {"commit": sha, "machine": "https://vm.invalid", "branch": "main", "mark": "test"},
                 "packages": False})
    ticket.track(ws, "a" * 32, "b01234567")
    ticket.store.update_session(ticket.id, lambda row: {**row, "recover_after": 0})
    seen = []
    m = Obj(peek=lambda owner, key: seen.append(key))
    monkeypatch.setattr(atelier_turn, "manager_for", lambda *_: m)
    client.get(URL)
    assert seen == [atelier_turn.project_key(SECRET, token, packages=False)]
