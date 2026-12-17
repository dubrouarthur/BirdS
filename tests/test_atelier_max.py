"""Opt-in Atelier capacity. No real account, cloud service, credentials or paid inference."""
import json
from types import SimpleNamespace as Obj

import pytest

from birds import workshop
from birds.web import atelier_turn as turn
from birds.web.studio import identity
from birds.web.workspace_access import Grant
from birds.workshop import lifecycle, policy, store
from tests.test_atelier_resume import SECRET as RESUME_SECRET
from tests.test_atelier_resume import scenario as recovery  # noqa: F401
from tests.test_atelier_turn import OWNER, SECRET, scenario  # noqa: F401

UID = OWNER[5:]
OFFER = {"uid": UID, "plan_id": "max", "remaining_micros": 1}
MAX = lifecycle.Resources.MAX
ENV = {"BIRD_ATELIER": "1", "BIRD_ATELIER_MAX": "1", "BIRD_ATELIER_RAILWAY_TOKEN": "fake",
       "BIRD_ATELIER_RAILWAY_ENVIRONMENT": turn.ENVIRONMENT, "BIRD_ATELIER_CHECKPOINT": "test"}
SETTINGS = Obj(signing_secret=SECRET, admin_emails=set())


def _bind(monkeypatch, resolve):
    for name in ("BIRD_ATELIER", "BIRD_ATELIER_MAX", "BIRD_ATELIER_RAILWAY_ENVIRONMENT"):
        monkeypatch.setenv(name, ENV[name])
    monkeypatch.setenv("BIRD_ENGINE_MODES", "atelier")
    monkeypatch.setattr(identity, "current", lambda _: identity.Identity(UID, tier="max"))
    request = Obj(app=Obj(state=Obj(cloud_offer=resolve)), plan_id="max", headers={"x-plan": "max"})
    return request, turn.bind(request, SETTINGS, grant=Grant(UID, "max"))


@pytest.mark.parametrize("offer", [
    None, {}, "max", {"plan_id": "max", "remaining_micros": 1}, {**OFFER, "uid": "another"},
    {**OFFER, "plan_id": "free"}, {**OFFER, "plan_id": "Max"}, {"uid": UID, "plan_id": "max"},
    *[{**OFFER, "remaining_micros": v} for v in (0, -1, True, 1.0, "1", None)],
])
def test_bad_offer_never_grants_max_despite_client_and_tier_hints(monkeypatch, offer):
    _, execute = _bind(monkeypatch, lambda _: offer)
    monkeypatch.setattr(turn, "manager_for", lambda settings, resources=None: resources)
    monkeypatch.setattr(turn, "drive", lambda **kw: kw["get_manager"]())
    assert execute(request=Obj(plan_id="max", remaining_micros=100_000_000)) is None


def test_binding_checks_original_http_request_at_execution_and_fails_closed(monkeypatch):
    seen = []
    offers = iter([OFFER, None])

    def resolve(req):
        seen.append(req)
        return next(offers)

    request, execute = _bind(monkeypatch, resolve)
    assert seen == []  # probing the panel does no work
    monkeypatch.setattr(turn, "manager_for", lambda settings, resources=None: resources)
    monkeypatch.setattr(turn, "drive", lambda **kw: kw["get_manager"]())
    monkeypatch.delenv("BIRD_ATELIER_MAX")
    assert execute() is None and not seen
    monkeypatch.setenv("BIRD_ATELIER_MAX", "1")
    assert execute(request=Obj()) is MAX
    assert execute() is None  # balance exhausted or entitlement withdrawn
    assert execute() is None  # resolver raises
    assert seen == [request] * 3
    del request.app.state.cloud_offer
    assert execute() is None
    monkeypatch.setattr(identity, "current", lambda _: identity.ANONYMOUS)
    assert turn.bind(request, SETTINGS, grant=Grant(UID, "max")) is None


def test_provider_payload_has_fixed_ceiling_and_preserves_standard_isolation_and_limits():
    def manager(resources, **env):
        return workshop.build(SETTINGS, env={**ENV, **env}, db=store.MemoryStore(), resources=resources)

    regular = manager(None)
    max_vm = manager(MAX)
    assert max_vm.cap == regular.cap == 2 and max_vm.fleet_cap == regular.fleet_cap == 40
    assert max_vm.pool == 0 and regular.pool == 0  # no warm pool unless BIRD_ATELIER_POOL asks for one
    assert manager(MAX, BIRD_ATELIER_POOL="2").pool == 0 and manager(None, BIRD_ATELIER_POOL="2").pool == 2
    assert max_vm.idle_min == regular.idle_min and max_vm.driver.cpu == regular.driver.cpu
    assert max_vm.driver.memory_gb == 8 and regular.driver.memory_gb == 4
    spec = max_vm._spec("a" * 64, "b" * 32, policy.BUILTIN["atelier"])
    assert max_vm.driver.create_input(spec)["resources"] == {"cpu": 2, "memoryGB": 8}
    assert spec.env["RUNNER_CONCURRENCY"] == spec.env["RUNNER_SESSION_CONCURRENCY"] == "4"
    assert spec.env["RUNNER_BG_MAX_S"] == "1800"
    assert spec.env["RUNNER_NETWORK"] == "off" and spec.env["RUNNER_STRICT"] == "1"
    assert spec.env["RUNNER_MEM_MB"] == regular.runner_env["RUNNER_MEM_MB"] == "1536"
    for other in (manager("max"), manager(MAX, BIRD_ATELIER_MAX="0"), manager(None)):
        assert other.driver.memory_gb == 4 and other.runner_env["RUNNER_CONCURRENCY"] == "2"
        assert other.resources is None and other.runner_env == workshop.RUNNER_ENV


def _machines():
    driver, db = lifecycle.FakeDriver(), store.MemoryStore()

    def build(resources):
        manager = workshop.build(SETTINGS, env={**ENV, "BIRD_ATELIER_POOL": "2"}, db=db, driver=driver,
                                 resources=resources, health=driver.health)  # the warm pool is asked for: off by default
        manager.runner_env["RUNNER_BIRD_RELAY"] = "1"
        return manager

    return build(None), build(MAX), driver


def test_same_project_distinct_machines_shared_caps_and_no_max_warm_pool():
    standard, premium, driver = _machines()
    assert standard.refill()["ready"] == 2
    first = premium.ensure(OWNER, "p")
    assert first.ready and not first.pooled
    assert not standard.peek(OWNER, "p").ready
    assert premium.refill()["dropped"] == 0 and len(driver.machines) == 3
    second = standard.ensure(OWNER, "p")
    assert second.ready and second.pooled and second.url != first.url and second.token != first.token
    assert premium.ensure(OWNER, "p").url == first.url
    assert premium.ensure(OWNER, "other").reason == "cap"
    assert standard.ensure(OWNER, "other").reason == "cap"
    assert standard.peek(OWNER, "p").url == second.url
    assert standard.peek(OWNER, "p", max_result=True).url == first.url


@pytest.mark.parametrize("limit,expected", [(7200, 1800), (90, 90)])
def test_verified_profile_keeps_turn_bounded(scenario, monkeypatch, limit, expected):  # noqa: F811
    args, record, *_ = scenario
    args["ctx"].seconds_left = lambda: 10_000
    budget = {"seconds": limit, "generations": 200, "calls": 500, "file_bytes": 1000, "per_minute": 15}
    monkeypatch.setenv("BIRD_ENGINE_BUDGETS", json.dumps({"atelier": budget}))
    seen = []
    original = turn.session.open_session

    def observe(*a, **kw):
        token, data = original(*a, **kw)
        seen.append(data["limits"])
        return token, data

    monkeypatch.setattr(turn.session, "open_session", observe)
    manager = turn.manager_for(args["settings"])
    manager.resources = MAX
    monkeypatch.setattr(workshop, "build", lambda settings, resources: manager if resources is MAX else None)
    run, _ = turn.drive(**args, get_manager=lambda: turn.manager_for(args["settings"], resources=MAX))
    assert run.answer == "Terminé."
    assert record["max_wall"] == f"{expected}s"
    assert record["max_turns"] == 60 and record["max_tools"] == 120
    assert seen == [{"calls": 120, "file_bytes": 1000, "per_minute": 15}]


def test_sealed_receipt_can_only_collect_its_own_machine_after_downgrade(recovery, monkeypatch):  # noqa: F811
    from birds.web import codegit_web

    _, ticket, _, token, sha = recovery
    settings = Obj(signing_secret=RESUME_SECRET)
    standard, premium, driver = _machines()
    project = turn.project_key(settings.signing_secret, token)
    original = premium.ensure(ticket.user, project)
    replacement = standard.ensure(ticket.user, project)
    assert original.ready and replacement.ready and original.url != replacement.url
    state = {"sync": {"machine": original.url, "mark": {}, "commit": sha, "branch": "main"}, "max_result": True}
    ticket.track(Obj(st=state), "a" * 32, "b01234567")
    ticket.store.update_session(ticket.id, lambda row: {**row, "recover_after": 0})
    monkeypatch.delenv("BIRD_ATELIER_MAX", raising=False)
    monkeypatch.setattr(turn, "manager_for", lambda settings: standard)
    seen = []
    monkeypatch.setattr(turn.runner, "health", lambda target: seen.append(target.runner_url))
    driver.calls.clear()
    assert ticket.resume(settings, codegit_web.STORE)["job"]["max_result"] is True
    assert seen == [original.url] and not driver.calls


def test_session_uses_current_offer_without_losing_work_or_starting_machines(tmp_path, monkeypatch):
    from birds.web import session_web
    from tests.test_session_panel_web import HEALTH, Settings, make, new_project, panel_plan
    from tests.test_session_panel_web import SECRET as PANEL_SECRET

    _bind(monkeypatch, None)
    monkeypatch.setenv(session_web.SWITCH, "1")
    seen = []

    def health(cfg, client):
        seen.append(cfg.runner_url)
        return {**HEALTH, "bird_relay": turn.relay_gate.VERSION}

    client, projects = make(tmp_path, health=health)
    token = new_project(client, 1)
    key = turn.project_key(PANEL_SECRET, token)
    standard, premium, driver = _machines()
    max_vm = premium.ensure(OWNER, key)
    ordinary = standard.ensure(OWNER, key)
    driver.calls.clear()
    monkeypatch.setattr(turn, "manager_for", lambda settings, resources=None: premium if resources is MAX else standard)
    client.app.state.cloud_offer = lambda _: OFFER
    panel_plan(client, UID, "max")
    response = client.post("/api/session/state", json={"project": token})
    assert response.status_code == 200 and seen == [max_vm.url]
    assert max_vm.url not in response.text and max_vm.token not in response.text

    repo = projects.open(token)
    updates = {**repo.files_at(), "changed.txt": b"next version"}
    head, _ = repo.commit(updates, "Before change of plan")
    panel_plan(client, UID, "pro")
    response = client.post("/api/session/state", json={"project": token})
    assert response.status_code == 200 and seen == [max_vm.url, ordinary.url]
    assert ordinary.url not in response.text and ordinary.token not in response.text
    # Even if the price/credit view still reports Max, a downgrade disables private access.
    panel_plan(client, UID, "free")
    response = client.post("/api/session/state", json={"project": token})
    assert response.status_code == 200 and seen == [max_vm.url, ordinary.url, Settings.runner_url]
    assert response.json()["environment"]["id"] == "calcul"
    assert "public_web" not in response.json()["environment"]
    assert not driver.calls and projects.open(token).ref() == head
    assert projects.open(token).files_at() == updates
