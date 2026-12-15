"""Private chat and Office. Real policy round trips, fake leases, no VM on a panel read."""
from contextlib import ExitStack
from types import SimpleNamespace as Obj

import pytest

from birds.harness import runner
from birds.web import account_vm, atelier_turn, chat_runner
from birds.workshop import policy, store
from tests.test_atelier_access import UID, private_rollout  # noqa: F401
from tests.test_chat_private_runner import bind
from tests.test_project_runner import HEALTH, Settings, machine  # noqa: F401
from tests.test_session_panel_web import SECRET, panel_plan
from tests.test_session_workspace_status import session  # noqa: F401

CLOUD = "/api/session/cloud"
OWNER = "user:" + UID


def test_stale_settings_tab_cannot_change_another_accounts_vm(session):  # noqa: F811
    client, _, vm, _, _ = session
    vm.store = store.MemoryStore()
    headers = {"X-Bird-Workspace": "0" * 16}
    for payload in ({}, {"packages": False, "previous": True}):
        response = client.post(CLOUD, headers=headers, json=payload)
        assert response.status_code == 412 and response.json()["detail"]["code"] == "account_changed"
    assert not vm.store.policies


def test_cloud_policy_lives_in_account_not_on_this_browser(session):  # noqa: F811
    client, _, vm, peeks, probes = session
    vm.store = store.MemoryStore()
    assert client.post(CLOUD, json={}).json() == {"private_chat": True, "projects": True, "packages": True}
    change = {"packages": False, "previous": True}
    assert client.post(CLOUD, json=change).json()["packages"] is False
    assert client.post(CLOUD, json=change).status_code == 409
    assert not client.post(CLOUD, json={}).json()["packages"]
    assert not peeks and not probes
    assert client.post("/api/session/state", json={}).status_code == 200
    assert peeks[-1] == (OWNER, chat_runner.machine_key(SECRET, OWNER, packages=False))
    assert peeks[-1][1] != chat_runner.machine_key(SECRET, OWNER)
    assert client.post(CLOUD, json={"packages": True, "previous": False}).json()["packages"]
    assert len(store.list_policies(vm.store, OWNER)) == 1
    assert client.post(CLOUD, json={"packages": "yes", "previous": True}).status_code == 422
    assert client.post(CLOUD, json={"owner": UID}).status_code == 422


def test_account_origin_and_plan_rechecked(session):  # noqa: F811
    client, _, vm, *_ = session
    vm.store = store.MemoryStore()
    panel_plan(client, UID, "free", access=Obj(chat=True, sandbox=False))
    assert client.post(CLOUD, json={}).json() == {"private_chat": False, "projects": False}
    assert client.post(CLOUD, json={"packages": True, "previous": False}).status_code == 404
    assert not vm.store.policies


def test_no_cross_account_or_project_permission():
    m = Obj(store=store.MemoryStore())
    account_vm.save(m, OWNER, False)
    assert not account_vm.read(m, OWNER).packages
    assert account_vm.read(m, "user:" + store.new_account()).packages
    assert policy.project_policy({}).packages
    assert policy.pick(store.list_policies(m.store, OWNER), project="abc", atelier=True).packages
    m.store.down = True
    with pytest.raises(store.StoreError):
        account_vm.read(m, OWNER)


@pytest.mark.parametrize("registries,allowed", [([], True), (["pypi", "npm"], False), (None, False)])
def test_locked_chat_checks_real_capability(registries, allowed, tmp_path, monkeypatch, machine):  # noqa: F811
    web, _, ctx, attempts, leases = machine
    manager = atelier_turn.manager_for(Settings)
    manager.store = store.MemoryStore()
    account_vm.save(manager, OWNER, False)
    monkeypatch.setattr(runner, "health", lambda _: HEALTH | {"packages": registries})
    with ExitStack() as stack:
        cfg = bind(machine, tmp_path, stack)
        assert not attempts
        assert bool(cfg.runner_lease.acquire()) is allowed
        assert attempts == [chat_runner.machine_key(Settings.signing_secret, OWNER, packages=False)]
        assert bool(leases) is allowed
    assert not leases
