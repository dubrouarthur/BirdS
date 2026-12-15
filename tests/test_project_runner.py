"""Private project routing without waking a model, using local Python and a simulated VM manager."""
import threading
from contextlib import ExitStack, contextmanager
from types import SimpleNamespace as Obj

import pytest

from birds.harness import runner
from birds.web import atelier_turn, canvas_work, catalogue_backend, project_runner, workspace_access
from birds.web.studio import identity
from tests.test_atelier_access import UID, private_rollout  # noqa: F401
from tests.test_session_panel_web import Settings
from tests.test_work_loop import RCfg, call, fake_runner  # noqa: F401
from tests.test_work_new_project import Ctx, Req, agent_for, plan, store  # noqa: F401

PRIVATE = "https://private.invalid"
HEALTH = dict(ok=True, ready=True, network="isolated", sessions="separated", background={"max": 1},
              bird_relay=atelier_turn.relay_gate.VERSION)


@pytest.fixture
def machine(monkeypatch, private_rollout):  # noqa: F811
    attempts, lease = [], []

    @contextmanager
    def heartbeat(owner, project):
        lease.append((owner, project))
        try:
            yield
        finally:
            lease.pop()

    def ensure(owner, project, policy, wait_s):
        assert owner == "user:" + UID and len(project) == 24 and 0 <= wait_s <= 60
        attempts.append(project)
        return Obj(ready=True, url=PRIVATE, token="hidden-machine-auth", pooled=False)

    manager = Obj(ensure=ensure, heartbeat=heartbeat, doubt=lambda *_: None)
    monkeypatch.setattr(atelier_turn, "manager_for", lambda *_a, **_kw: manager)
    monkeypatch.setattr(identity, "current", lambda _: identity.Identity(UID, "user@example.com", "pro"))
    monkeypatch.setattr(catalogue_backend, "ready", lambda rate: rate == {"enabled": True})
    monkeypatch.setattr(runner, "health", lambda _: HEALTH)
    offer = dict(uid=UID, plan_id="plus", remaining_micros=1000000,
                 rates={"bird35": {}, "bird-factory": {}, "ext-test": {"enabled": True}})
    hosted = Obj(on=lambda _: True, backend=lambda _: True)
    web = Obj(app=Obj(state=Obj(hosted=hosted, monthly_offer=lambda _: offer)))
    ctx = Ctx()
    ctx.seconds_left, ctx.cancel, ctx.check = lambda: 160, threading.Event(), lambda: None
    return web, offer, ctx, attempts, lease


@pytest.mark.usefixtures("store")
@pytest.mark.parametrize("model", ["bird-35b", "bird-35b-fast", "bird-35b-factory", "ext-test"])
def test_execution_uses_owned_private_vm_without_a_model_relay(tmp_path, monkeypatch, machine, model,
                                                              fake_runner):  # noqa: F811
    web, _, ctx, attempts, lease = machine
    request = Req()
    request.code_owner = lambda: "user:" + UID
    commands = [call("project_write", path="test.py", content="assert 42 > 0\n", message="Vérifie"),
                call("project_run", command="python test.py"), "</think>Test terminé."]
    agent = agent_for(tmp_path, commands)
    received = []

    def upload(cfg, *args):
        received.append((cfg.runner_url, bool(lease)))
        fake_runner.put_file(cfg, *args)

    monkeypatch.setattr(runner, "put_file", upload)
    with ExitStack() as stack:
        ctx.project_runner = project_runner.bind(web, Settings, workspace_access.Grant(UID, "plus"), model, stack)
        assert not attempts  # no VM for conversation alone
        words = "Écris un test Python et exécute-le."
        result = canvas_work.run_new(agent, plan(), request, ctx, user_sent=words, words=words,
                                     system="Bird", history=[], lang="fr")
        assert lease and result.canvas
        assert ctx.project_environment[1] == "user:" + UID
        assert fake_runner.calls == ["python test.py"] and received == [(PRIVATE, True)]
        command = next(step for step in result.steps if step.tool == "project_run")
        assert command.info["widget"]["runner_kind"] == "private"
        assert agent.cfg.runner_url == RCfg.runner_url  # the shared backend didn't change
    assert len(attempts) == 1 and not lease
    assert [e["state"] for e in ctx.events if e.get("type") == "workspace"] == ["preparing", "ready"]
    assert PRIVATE not in str(ctx.events) and "hidden-machine-auth" not in str(ctx.events)


@pytest.mark.parametrize("condition", ["other", "no_plan", "not_priced", "expired", "local", "insecure", "full"])
def test_verified_shared_fallback_only_before_work(tmp_path, monkeypatch, machine, condition):
    web, offer, ctx, attempts, _ = machine
    grant = workspace_access.Grant(UID, "plus")
    owner = "user:" + UID
    if condition == "other":
        owner = "user:other"
    if condition == "no_plan":
        grant = None
    if condition == "not_priced":
        offer["rates"].clear()
    if condition == "expired":
        offer["remaining_micros"] = 0
    if condition == "local":
        web.app.state.bird_local = True
    if condition == "insecure":
        monkeypatch.setattr(runner, "health", lambda cfg: HEALTH | {"network": "open"}
                            if cfg.runner_url == PRIVATE else HEALTH)
    if condition == "full":
        monkeypatch.setattr(atelier_turn, "manager_for", lambda _: None)
    agent = agent_for(tmp_path, [])
    projects = Obj(owner=lambda token: owner, meta=lambda _: {})
    with ExitStack() as stack:
        select = project_runner.bind(web, Settings, grant, "ext-test", stack)
        ctx.project_environment = ("old", "user:former")
        routed = select(ctx, agent.cfg, projects, "project", {}, {})
        assert ctx.project_environment is None
        assert routed.runner_url == RCfg.runner_url
        assert runner.kind_of(routed) == "shared"
        assert bool(attempts) == (condition == "insecure")
        assert ctx.events[-1]["kind"] == "shared" and ctx.events[-1]["state"] == "ready"
        assert bool(ctx.events[-1].get("fallback")) == (condition in ("insecure", "full"))
        resumed = select(ctx, agent.cfg, projects, "project", {"workspace_kind": "private"}, {})
        assert not runner.configured(resumed)  # a resumed private turn never moves to a shared machine
        assert runner.kind_of(resumed) is None
        assert ctx.events[-1]["state"] == "unavailable"


@pytest.mark.parametrize("changed", [{}, {"network": "open"}, {"sessions": "shared"}])
def test_stale_private_machine_is_replaced_and_rechecked_before_any_command(monkeypatch, changed):
    import httpx

    from birds.workshop import lifecycle
    from birds.workshop.store import MemoryStore

    def clock():
        return 1000.0  # keep the "ready" row inside the manager's trust window

    db, provider = MemoryStore(clock=clock), lifecycle.FakeDriver()
    manager = lifecycle.Manager(db, provider, Settings.signing_secret, health=provider.health,
                                runner_env={"RUNNER_BIRD_RELAY": "1"}, clock=clock,
                                sleep=lambda _: pytest.fail("the fake provider boots immediately"))
    owner = "user:" + UID
    key = atelier_turn.project_key(Settings.signing_secret, "test-project")
    first = manager.ensure(owner, key)
    assert first.ready
    provider.vanish(next(iter(provider.machines)))
    assert manager.peek(owner, key).ready and manager.ensure(owner, key).url == first.url
    requests = []

    def answer(request):
        url = f"https://{request.url.host}"
        requests.append((url, request.url.path))
        if request.url.path == "/healthz":
            if url == first.url:
                raise httpx.ConnectError("the provider removed this machine", request=request)
            # The runner can lose isolation after the manager's initial check.
            return httpx.Response(200, json=HEALTH | changed)
        assert request.url.path == "/v1/exec" and request.method == "POST"
        token = request.headers["authorization"].removeprefix("Bearer ")
        assert lifecycle.serving(provider.health(url, token))
        return httpx.Response(200, json={"ok": True, "exit_code": 0})

    ctx = Obj(seconds_left=lambda: 160, check=lambda: None)
    with httpx.Client(transport=httpx.MockTransport(answer)) as client:
        monkeypatch.setattr(runner, "_client", lambda: client)
        target = project_runner._target(manager, owner, key, ctx)
        fresh = manager.peek(owner, key)
        assert fresh.ready and fresh.url != first.url and fresh.token != first.token
        assert provider.n == 2 and len(provider.machines) == 1
        assert requests == [(first.url, "/healthz"), (fresh.url, "/healthz")]
        if changed:
            assert target is None
            return
        assert target.runner_url == fresh.url and target.runner_token == fresh.token
        assert runner.execute(target, "print(42)")["exit_code"] == 0
        assert requests[2:] == [(fresh.url, "/v1/exec")]


def test_private_runner_cannot_be_granted_by_tier_or_a_stale_price():
    member = Obj(id=UID)
    def grant(key, price, sandbox):
        plan = Obj(id=key, price_cents=price, access=Obj(chat=True, sandbox=sandbox))
        return workspace_access.from_quota(member, Obj(plan=plan))
    assert grant("business", 900, True).eligible
    assert grant("business", 900, True).required
    assert not grant("business", 900, None).required
    assert grant("business", 900, None).eligible
    assert grant("max", 900, False) is None
    assert grant("free", 900, True) is None
    assert grant("plus", 0, True) is None


@pytest.mark.parametrize("reason", ["capacity", "unavailable_route", "isolation"])
def test_required_vm_never_sends_a_project_to_the_shared_runner(tmp_path, monkeypatch, machine, reason):
    web, offer, ctx, _, _ = machine
    grant = workspace_access.Grant(UID, "plus", required=True)
    if reason == "capacity":
        monkeypatch.setattr(atelier_turn, "manager_for", lambda _: None)
    elif reason == "unavailable_route":
        offer["rates"].clear()
    else:
        monkeypatch.setattr(runner, "health", lambda cfg: HEALTH | {"network": "open"})
    projects = Obj(owner=lambda token: "user:" + UID, meta=lambda _: {})
    agent = agent_for(tmp_path, [])
    state = {}
    with ExitStack() as stack:
        select = project_runner.bind(web, Settings, grant, "ext-test", stack)
        routed = select(ctx, agent.cfg, projects, "project", state, {})
        assert not runner.configured(routed)
        assert state["workspace_kind"] == "private"
        expected = {"capacity": {"reason": "unavailable"}, "isolation": {"reason": "health"}}
        assert ctx.events[-1] == dict(type="workspace", kind="private", state="unavailable", **expected.get(reason, {}))
        assert not any(event.get("kind") == "shared" for event in ctx.events)


@pytest.mark.parametrize(("health", "ready"), [([None, HEALTH], True), ([None, None], False),
                                             ([{"ok": True}], False), (["invalid"], False)])
def test_shared_health_required_before_any_command(tmp_path, monkeypatch, machine, health, ready):
    web, _, ctx, _, _ = machine
    replies = list(health)
    monkeypatch.setattr(runner, "health", lambda cfg: replies.pop(0))
    with ExitStack() as stack:
        select = project_runner.bind(web, Settings, None, "ext-test", stack)
        routed = select(ctx, agent_for(tmp_path, []).cfg, None, "project", {}, {})
        assert runner.configured(routed) is ready
        assert not replies
        assert ctx.events[-1]["state"] == ("ready" if ready else "unavailable")


@pytest.mark.parametrize("shared", [False, True])
def test_a_failed_shared_probe_does_not_pin_future_segments_to_shared(tmp_path, monkeypatch, machine, shared):
    web, _, ctx, attempts, _ = machine
    projects = Obj(owner=lambda _: "user:" + UID, meta=lambda _: {})
    cfg = agent_for(tmp_path, []).cfg
    if not shared:
        cfg.runner_url = cfg.runner_token = None
    grant, state = workspace_access.Grant(UID, "plus"), {}
    # No VM could be opened within the first segment's budget. No other runner answered either.
    ctx.seconds_left = lambda: 35
    monkeypatch.setattr(runner, "health", lambda _: None)
    with ExitStack() as stack:
        select = project_runner.bind(web, Settings, grant, "ext-test", stack)
        assert not runner.configured(select(ctx, cfg, projects, "project", state, {}))
        assert not attempts and ctx.events[-1]["state"] == "unavailable"
    ctx.seconds_left = lambda: 160
    monkeypatch.setattr(runner, "health", lambda _: HEALTH)
    with ExitStack() as stack:
        select = project_runner.bind(web, Settings, grant, "ext-test", stack)
        resumed = select(ctx, cfg, projects, "project", state, {})
        assert resumed.runner_url == PRIVATE and len(attempts) == 1
        assert state["workspace_kind"] == "private" and "workspace_reason" not in state
        assert ctx.events[-1]["kind"] == "private" and ctx.events[-1]["state"] == "ready"


def test_required_plan_never_relabels_an_existing_shared_session_as_private(tmp_path, machine):
    web, _, ctx, attempts, _ = machine
    projects = Obj(owner=lambda _: "user:" + UID, meta=lambda _: {})
    cfg = agent_for(tmp_path, []).cfg
    grant = workspace_access.Grant(UID, "plus", required=True)
    state = {"workspace_kind": "shared", "session": "shared-project", "bg": {"b1": {"status": "running"}}}
    for _ in range(2):
        with ExitStack() as stack:
            select = project_runner.bind(web, Settings, grant, "ext-test", stack)
            assert not runner.configured(select(ctx, cfg, projects, "project", state, {}))
            assert ctx.events[-1]["kind"] == "private" and ctx.events[-1]["state"] == "unavailable"
    assert not attempts and state["workspace_kind"] == "shared"


@pytest.mark.parametrize("change", ["none", "url", "token", "legacy"])
def test_a_replaced_private_vm_cannot_inherit_process_ids_on_resume(tmp_path, monkeypatch, machine, change):
    web, _, ctx, _, _ = machine
    grant = workspace_access.Grant(UID, "plus", required=True)
    cfg = agent_for(tmp_path, []).cfg
    projects = Obj(owner=lambda _: "user:" + UID, meta=lambda _: {})
    state = {"head": "existing commit"}
    with ExitStack() as stack:
        select = project_runner.bind(web, Settings, grant, "ext-test", stack)
        assert select(ctx, cfg, projects, "project", state, {}).runner_url == PRIVATE
    state.update(session="prior-session", bg={"b1": {"status": "running"}})
    # A provider can recycle a hostname. A new machine token is also a new binding.
    vm = Obj(ready=True, url=PRIVATE, token="hidden-machine-auth", pooled=False)
    if change == "url":
        vm.url = "https://replacement.invalid"
    if change == "token":
        vm.token = "different-machine-auth"
    if change == "legacy":
        state.pop("workspace_binding")
    manager = atelier_turn.manager_for(None)
    monkeypatch.setattr(manager, "ensure", lambda *a, **kw: vm)
    with ExitStack() as stack:
        select = project_runner.bind(web, Settings, grant, "ext-test", stack)
        assert select(ctx, cfg, projects, "project", state, {}).runner_url == vm.url
        assert state["head"] == "existing commit" and state["workspace_kind"] == "private"
        assert ("session" in state) == ("bg" in state) == (change == "none")
        assert all(v not in str((state, ctx.events)) for v in (PRIVATE, vm.url, vm.token, UID, "hidden-machine-auth"))


@pytest.mark.parametrize(("plan_id", "limit", "eff"), [
    ("plus", None, 2), ("essential", None, 2), ("pro", None, 4), ("max", None, 6),
    ("business", 3, 3), ("pro", 1, 1), ("max", 10, 7),
])
def test_machine_capacity_comes_from_the_paid_plan_not_the_browser(machine, monkeypatch, plan_id, limit, eff):
    web, _, _, _, _ = machine
    manager = Obj(cap=2, fleet_cap=7)
    monkeypatch.setattr(atelier_turn, "manager_for", lambda *_a, **_kw: manager)
    plan = Obj(id=plan_id, price_cents=500, tier="pro", access=Obj(chat=True, sandbox=True, sandbox_limit=limit))
    grant = workspace_access.from_quota(Obj(id=UID), Obj(plan=plan))
    capability = atelier_turn.bind(web, Settings, grant=grant)
    assert capability.required and capability.manager().cap == eff and manager.fleet_cap == 7


@pytest.mark.parametrize(("reason", "public"), [
    ("cap", "cap"), ("fleet", "fleet"), ("timeout", "starting"), ("unexpected private details", "unavailable"),
])
def test_no_hidden_fallback_reason_or_provider_details(tmp_path, monkeypatch, machine, reason, public):
    web, _, ctx, _, _ = machine
    manager = Obj(ensure=lambda *a, **kw: Obj(ready=False, reason=reason))
    monkeypatch.setattr(atelier_turn, "manager_for", lambda _: manager)
    projects = Obj(owner=lambda token: "user:" + UID, meta=lambda _: {})
    with ExitStack() as stack:
        select = project_runner.bind(web, Settings, workspace_access.Grant(UID, "plus"), "ext-test", stack)
        state = {}
        cfg = agent_for(tmp_path, []).cfg
        assert select(ctx, cfg, projects, "project", state, {}).runner_url == RCfg.runner_url
        assert ctx.events[-1] == dict(type="workspace", kind="shared", state="ready", reason=public, fallback=True)
        select(ctx, cfg, projects, "project", state, {})
        assert ctx.events[-1]["reason"] == public and "unexpected private" not in str(ctx.events)
