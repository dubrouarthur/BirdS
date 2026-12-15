"""Private VM recovery under capacity, a changed policy or an intermittent provider.

Interleave two requests deterministically at the store boundary. The clock, database and provider are local.
"""
import pytest

from birds.workshop import lifecycle
from tests.test_workshop import SECRET, atelier, creates, rig


def test_a_waiter_cannot_inherit_a_new_claim_with_a_different_network(monkeypatch):
    manager, provider, db, owner = rig()
    account, ws = manager._ws(owner, "project")
    offline = atelier(network="none")
    db.call("machine_claim", account, {"ws": ws, "nonce": "1" * 32, "policy": manager._fingerprint(offline)})
    original = db.call
    gets = 0

    def change_policy(op, acct, args):
        nonlocal gets
        if op == "machine_get":
            gets += 1
            if gets == 2:  # waiting for the id of the first claim
                assert manager.ensure(owner, "project", atelier(network="packages")).ready
        return original(op, acct, args)

    monkeypatch.setattr(db, "call", change_policy)
    stale = manager.ensure(owner, "project", offline)
    assert not stale.ready and stale.url is None and stale.token is None
    current = manager.ensure(owner, "project", atelier(network="packages"))
    assert current.ready and current.packages and creates(provider) == 1


def test_parallel_replacement_does_not_destroy_the_newly_healthy_runner(monkeypatch):
    manager, provider, db, owner = rig()
    old = manager.ensure(owner, "p")
    provider.vanish("m0001")
    db.shift(30)
    second = lifecycle.Manager(db, provider, SECRET, health=provider.health, clock=db.now, sleep=db.now.sleep)
    newer = []

    def lost_reply(url, token):
        if url == old.url and not newer:
            newer.append(second.ensure(owner, "p"))
        return provider.health(url, token)

    monkeypatch.setattr(manager, "health", lost_reply)
    result = manager.ensure(owner, "p")
    assert creates(provider) == 2 and newer[0].ready
    assert not result.ready or result.token == newer[0].token
    assert manager.ensure(owner, "p").token == newer[0].token
    assert provider.health(newer[0].url, newer[0].token)


def test_failed_retirement_keeps_the_old_machine_accounted_for(monkeypatch):
    manager, provider, db, owner = rig()
    first = manager.ensure(owner, "p")

    def refused(_):
        raise lifecycle.DriverError("down")

    monkeypatch.setattr(provider, "destroy", refused)
    result = manager.ensure(owner, "p", atelier(network="none"))
    assert not result.ready and not result.url and not result.token
    assert manager.peek(owner, "p").token == first.token and creates(provider) == 1


@pytest.mark.parametrize("listing", ["machine_list", "machine_idle"])
def test_idle_snapshot_must_not_terminate_a_resumed_task(monkeypatch, listing):
    manager, provider, db, owner = rig(cap=1)
    first = manager.ensure(owner, "p")
    db.shift(1801)
    original = db.call

    def resumed(op, acct, args):
        out = original(op, acct, args)
        if op == listing:
            assert manager.ensure(owner, "p").token == first.token
        return out

    monkeypatch.setattr(db, "call", resumed)
    if listing == "machine_idle":
        assert manager.reap() == 0
    else:
        assert manager.ensure(owner, "q").reason == "cap"
    assert manager.peek(owner, "p").token == first.token
    assert provider.health(first.url, first.token) and not any(op == "destroy" for op, _ in provider.calls)


def test_account_cap_recovers_without_waiting_for_the_idle_timer(monkeypatch):
    manager, provider, db, owner = rig(cap=2)
    active = manager.ensure(owner, "working")
    manager.ensure(owner, "vanished")
    provider.vanish("m0002")
    db.shift(30)
    original, probes = provider.status, []

    def record(mid, **kwargs):
        if mid == "m0002":
            probes.append(mid)
        return original(mid, **kwargs)

    monkeypatch.setattr(provider, "status", record)
    recovered = manager.ensure(owner, "new")
    assert recovered.ready and manager.peek(owner, "vanished").state == "stored"
    assert manager.peek(owner, "working").token == active.token
    assert list(provider.machines) == ["m0001", "m0003"]
    assert provider.calls.count(("status", "m0001")) == 1  # only on boot
    assert probes == ["m0002", "m0002"]
    assert ("destroy", "m0002") not in provider.calls


@pytest.mark.parametrize("case", ["unreachable", "reappeared", "wrong_id", "not_confirmed", "heartbeat", "out_of_time"])
def test_no_eviction_on_ambiguous_capacity_probe(case, monkeypatch):
    manager, provider, db, owner = rig(cap=1)
    first = manager.ensure(owner, "existing")
    db.shift(30)
    provider.dead_urls.add(first.url)
    calls = []

    def status(mid):
        calls.append(mid)
        if case == "unreachable":
            raise lifecycle.DriverError("down")
        if case == "reappeared" and len(calls) == 2:
            return lifecycle.MachineInfo(mid, lifecycle.RUNNING)
        if case == "wrong_id":
            return lifecycle.MachineInfo("another", lifecycle.GONE)
        if case == "not_confirmed":
            return lifecycle.MachineInfo(mid, lifecycle.CREATING)
        if case == "heartbeat" and len(calls) == 2:
            acct, ws = manager._ws(owner, "existing")
            db.call("machine_touch", acct, {"ws": ws, "kept": True})
        return lifecycle.MachineInfo(mid, lifecycle.GONE)

    monkeypatch.setattr(provider, "status", status)
    assert manager.ensure(owner, "new", wait_s=0 if case == "out_of_time" else 10).reason == "cap"
    assert len(calls) == {"out_of_time": 0, "heartbeat": 2, "reappeared": 2}.get(case, 1)
    assert manager.peek(owner, "existing").token == first.token
    assert creates(provider) == 1 and not any(op == "destroy" for op, _ in provider.calls)


def test_lost_touch_cannot_return_a_machine_already_put_away(monkeypatch):
    manager, provider, db, owner = rig()
    assert manager.ensure(owner, "p").ready
    original = db.call

    def sleeping(op, acct, args):
        if op == "machine_touch":
            assert manager.sleep(owner, "p")
        return original(op, acct, args)

    monkeypatch.setattr(db, "call", sleeping)
    result = manager.ensure(owner, "p")
    assert not result.ready and result.token is None and result.url is None
    assert provider.machines == {}


def test_gone_heartbeat_overrides_a_recent_health_response(monkeypatch):
    manager, provider, db, owner = rig(keepalive_s=5, check_s=20)
    old = manager.ensure(owner, "p")
    db.shift(6)
    provider.vanish("m0001")

    def gone(mid):
        raise lifecycle.DriverError("gone")

    monkeypatch.setattr(provider, "keepalive", gone)
    fresh = manager.ensure(owner, "p")
    assert fresh.ready and fresh.token != old.token and provider.health(fresh.url, fresh.token)


@pytest.mark.parametrize("provider_down", [True, False])
def test_short_health_outage_preserves_the_original_long_task(monkeypatch, provider_down):
    manager, provider, db, owner = rig()
    initial = manager.ensure(owner, "working")
    db.shift(30)
    responses = []

    def intermittent(url, token):
        responses.append(url)
        if len(responses) > 2:
            return provider.health(url, token)

    def down(mid):
        raise lifecycle.DriverError("down")

    monkeypatch.setattr(manager, "health", intermittent)
    with monkeypatch.context() as transient:
        if provider_down:
            transient.setattr(provider, "status", down)
        result = manager.ensure(owner, "working")
        if provider_down:
            assert not result.ready and not result.token
        else:
            assert result.ready and result.token == initial.token and len(responses) == 3
    assert manager.ensure(owner, "working").token == initial.token
    assert creates(provider) == 1 and not any(op == "destroy" for op, _ in provider.calls)


def test_permanently_stopped_runner_can_still_be_replaced():
    manager, provider, db, owner = rig()
    initial = manager.ensure(owner, "working")
    db.shift(30)
    provider.dead_urls.add(initial.url)
    result = manager.ensure(owner, "working")
    assert result.ready and result.token != initial.token
    assert creates(provider) == 2 and list(provider.machines) == ["m0002"]


def test_full_fleet_admission_leaves_time_for_boot_and_keeps_the_warm_pool(monkeypatch):
    manager, provider, db, owner = rig(cap=2, fleet_cap=3, pool=1)
    assert manager.ensure(owner, "project").ready
    assert manager.ensure(owner, "other").ready
    db.shift(1801)
    assert manager.refill()["ready"] == 1
    original = provider.destroy

    def slow(mid):
        db.shift(7)
        original(mid)

    monkeypatch.setattr(provider, "destroy", slow)
    newcomer = "user:" + db.new_account()
    assert manager.ensure(newcomer, "closed", atelier(network="none")).ready
    assert sum(op == "destroy" for op, _ in provider.calls) == 1
    assert manager.pool_status()["ready"] == 1
    assert manager.reap(refill=False) == 1


def test_a_doubted_recent_runner_needs_a_fresh_health_confirmation(monkeypatch):
    manager, provider, db, owner = rig()
    initial = manager.ensure(owner, "p")
    manager.doubt(owner, "p")

    def down(mid):
        raise lifecycle.DriverError("down")

    with monkeypatch.context() as transient:
        transient.setattr(provider, "status", down)
        transient.setattr(manager, "health", lambda *_: None)
        assert not manager.ensure(owner, "p").ready
        assert not manager.ensure(owner, "p").ready
    assert manager.ensure(owner, "p").token == initial.token and creates(provider) == 1
