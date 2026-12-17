"""The Atelier's warm pool, its heartbeats and who may have a machine (birds/workshop/lifecycle.py, resolver.py).

Pool: machines started and checked in advance, assigned to nobody; ``ensure`` takes one in the atomic claim; a pool
machine's token is derived from the pool nonce and reaches one account only; it is never given back nor reused;
``reap`` replaces old ones and refills; the pool counts in the fleet cap and gives way to a person.
Heartbeat: at most one provider call per machine per ``keepalive_s``, whoever asks; a background helper that never
raises. Access: signed-in accounts only, per-account and fleet caps with a clear refusal.

The store contract runs on ``MemoryStore`` and, with ``BIRD_TEST_PG`` (see tests/test_workshop.py), on the real SQL
function of migrations 0022 + 0023. The recorded Railway answers pin the heartbeat a taken machine receives.
"""

from __future__ import annotations

import json
import threading
import time

import httpx
import pytest

from birds import workshop
from birds.workshop import facts, lifecycle, policy, railway, resolver, store
from birds.workshop.lifecycle import FakeDriver, Manager
from tests.test_workshop import CFG, PG, SECRET, WS, Clock, Mem, PgStore

POL = policy.BUILTIN["atelier"]
WANT = policy.fingerprint(POL)


def rig(**kw):
    db = Mem()
    drv = kw.pop("driver", None) or FakeDriver(boot_polls=kw.pop("boot_polls", 0), quota=kw.pop("quota", None))
    opts = dict(health=drv.health, clock=db.now, sleep=db.now.sleep, wait_s=25, poll_s=1, pool=2)
    m = Manager(db, drv, SECRET, **{**opts, **kw})
    return m, drv, db, f"user:{db.new_account()}"


def creates(drv) -> int:
    return sum(1 for c in drv.calls if c[0] == "create")


# ================================================================== the store's pool contract (memory and SQL)


@pytest.fixture(params=["memory", pytest.param("postgres", marks=pytest.mark.skipif(not PG, reason="no BIRD_TEST_PG"))])
def db(request):
    s = Mem() if request.param == "memory" else PgStore(PG)
    s.clean()
    yield s
    s.clean()


def test_store_pool_add_respects_its_size_and_the_fleet(db):
    a = db.new_account()
    n = [f"{i:032x}" for i in range(1, 6)]
    assert db.call("pool_add", None, {"nonce": n[0], "policy": WANT, "size": 2, "fleet_cap": 3})["added"]
    assert db.call("pool_add", None, {"nonce": n[1], "policy": WANT, "size": 2, "fleet_cap": 3})["added"]
    assert db.call("pool_add", None, {"nonce": n[2], "policy": WANT, "size": 2, "fleet_cap": 3}) == {"added": False,
                                                                                                      "reason": "full"}
    # an account machine + 2 pool machines = the fleet of 3: a third pool machine has no room even in a bigger pool
    assert db.call("machine_claim", a, {"ws": WS, "nonce": n[3], "cap": 2, "fleet_cap": 3})["claimed"]
    assert db.call("pool_add", None, {"nonce": n[4], "policy": WANT, "size": 5, "fleet_cap": 3})["reason"] == "fleet"
    rows = db.call("pool_list", None, {})["pool"]
    assert [r["nonce"] for r in rows] == n[:2] and all(r["state"] == "preparing" for r in rows)
    with pytest.raises(store.StoreError):
        db.call("pool_add", None, {"nonce": "not-a-nonce", "policy": WANT})
    with pytest.raises(store.StoreError):
        db.call("pool_update", None, {"nonce": n[0], "state": "stored"})  # a pool row is preparing or ready, never more


def test_store_a_pool_machine_goes_to_one_account_once_and_is_never_given_back(db):
    a, b = db.new_account(), db.new_account()
    p = "1" * 32
    db.call("pool_add", None, {"nonce": p, "policy": WANT, "size": 2, "fleet_cap": 40})
    # preparing: not offered
    got = db.call("machine_claim", a, {"ws": WS, "nonce": "2" * 32, "policy": WANT, "pool": True})
    assert got["claimed"] and not got.get("pooled") and got["machine"]["machine_id"] is None
    db.call("machine_delete", a, {"ws": WS})
    assert db.call("pool_update", None, {"nonce": p, "state": "ready", "machine_id": "m-pool-1",
                                         "url": "https://pool-1.machines.invalid"})["ok"]  # fmt: skip
    # another policy: not offered either
    got = db.call("machine_claim", a, {"ws": WS, "nonce": "3" * 32, "policy": "other", "pool": True})
    assert got["claimed"] and not got.get("pooled")
    db.call("machine_delete", a, {"ws": WS})
    got = db.call("machine_claim", a, {"ws": WS, "nonce": "4" * 32, "policy": WANT, "pool": True})
    assert got["claimed"] and got["pooled"] is True
    row = got["machine"]
    assert (row["machine_id"], row["url"], row["pool"], row["state"]) == (
        "m-pool-1", "https://pool-1.machines.invalid", p, "preparing")
    assert db.call("pool_list", None, {})["pool"] == []  # gone from the pool in the same statement
    other = db.call("machine_claim", b, {"ws": WS, "nonce": "5" * 32, "policy": WANT, "pool": True})
    assert other["claimed"] and not other.get("pooled") and other["machine"]["machine_id"] is None
    # the account's row keeps the pool nonce until a fresh machine replaces it
    upd = db.call("machine_update", a, {"ws": WS, "nonce": "4" * 32, "state": "ready", "machine_id": "m-pool-1",
                                        "url": "https://pool-1.machines.invalid"})  # fmt: skip
    assert upd["ok"] and upd["machine"]["pool"] == p
    again = db.call("machine_claim", a, {"ws": WS, "nonce": "6" * 32, "policy": WANT, "pool": True, "force": True})
    assert again["previous"] == "m-pool-1" and again["machine"]["pool"] is None and not again.get("pooled")


def test_store_an_old_pool_machine_is_not_handed_out(db):
    a = db.new_account()
    p = "7" * 32
    db.call("pool_add", None, {"nonce": p, "policy": WANT})
    db.call("pool_update", None, {"nonce": p, "state": "ready", "machine_id": "m-old", "url": "https://old.invalid"})
    db.shift_pool(2000)
    got = db.call("machine_claim", a, {"ws": WS, "nonce": "8" * 32, "policy": WANT, "pool": True,
                                       "pool_max_age_s": 1500})  # fmt: skip
    assert got["claimed"] and not got.get("pooled") and len(db.call("pool_list", None, {})["pool"]) == 1


def test_store_the_pool_counts_in_the_fleet_and_a_taken_machine_does_not_add_to_it(db):
    a, b = db.new_account(), db.new_account()
    p = "9" * 32
    db.call("pool_add", None, {"nonce": p, "policy": WANT, "fleet_cap": 2})
    db.call("pool_update", None, {"nonce": p, "state": "ready", "machine_id": "m-p", "url": "https://p.invalid"})
    assert db.call("machine_claim", a, {"ws": WS, "nonce": "a" * 32, "fleet_cap": 2})["claimed"]  # 1 + pool 1 = 2
    full = db.call("machine_claim", b, {"ws": WS, "nonce": "b" * 32, "fleet_cap": 2, "policy": "other", "pool": True})
    assert full == {"claimed": False, "reason": "fleet", "machine": None}
    # the same account of b, with the pool's policy: the pool machine is converted, the fleet stays at 2
    took = db.call("machine_claim", b, {"ws": WS, "nonce": "c" * 32, "fleet_cap": 2, "policy": WANT, "pool": True})
    assert took["claimed"] and took["pooled"]


# ================================================================== the manager's pool


def test_refill_starts_and_checks_pool_machines_with_their_own_tokens():
    m, drv, db, _ = rig(pool=2)
    out = m.refill()
    assert out == {"dropped": 0, "added": 2, "ready": 2, "pending": 0, "refused": ""}
    rows = db.call("pool_list", None, {})["pool"]
    assert [r["state"] for r in rows] == ["ready", "ready"]
    tokens = {drv.machines[r["machine_id"]]["spec"].env[lifecycle.TOKEN_VAR] for r in rows}
    assert tokens == {lifecycle.pool_token(SECRET, r["nonce"]) for r in rows} and len(tokens) == 2
    for r in rows:  # a pool machine is created for nobody: no account, no project in its label
        assert drv.machines[r["machine_id"]]["spec"].label == "bird-pool-" + r["nonce"][:8]
        assert drv.machines[r["machine_id"]]["started"] and drv.machines[r["machine_id"]]["spec"].idle_min == m.idle_min
    assert m.refill()["added"] == 0 and creates(drv) == 2  # full: nothing more
    assert m.pool_status() == {"size": 2, "ready": 2, "preparing": 0, "store": True}


def test_ensure_takes_a_pool_machine_without_waiting_for_a_boot():
    m, drv, db, alice = rig(pool=1, boot_polls=4)
    m.refill(wait_s=60)
    pool_row = db.call("pool_list", None, {})["pool"][0]
    t0, before = db.now.t, len(drv.calls)
    got = m.ensure(alice, "proj-1", POL)
    assert got.ready and got.pooled and got.url == pool_row["url"]
    assert got.token == lifecycle.pool_token(SECRET, pool_row["nonce"]) == drv.machines[pool_row["machine_id"]]["spec"].env[lifecycle.TOKEN_VAR]
    assert db.now.t == t0  # no poll, no sleep: the machine was ready
    calls = [c[0] for c in drv.calls[before:]]
    assert calls == ["keepalive"]  # one heartbeat (Railway's idle timer restarts in full), no create, no start
    assert db.call("pool_list", None, {})["pool"] == []
    # the next call finds it as the account's own machine, same token
    again = m.ensure(alice, "proj-1", POL)
    assert again.ready and again.token == got.token and creates(drv) == 1


def test_a_pool_machine_never_serves_two_accounts_and_is_destroyed_after_use():
    m, drv, db, alice = rig(pool=1)
    bob = f"user:{db.new_account()}"
    m.refill()
    a = m.ensure(alice, "proj", POL)
    b = m.ensure(bob, "proj", POL)  # the pool is empty now: Bob gets a machine made for him
    assert a.pooled and not b.pooled and a.url != b.url and a.token != b.token
    assert drv.health(a.url, b.token) is None and drv.health(b.url, a.token) is None
    mid = next(k for k, v in drv.machines.items() if v["url"] == a.url)
    assert m.sleep(alice, "proj")
    assert mid not in drv.machines  # destroyed, not returned
    assert all(r["machine_id"] != mid for r in db.call("pool_list", None, {})["pool"])
    m.refill()
    assert all(r["machine_id"] != mid for r in db.call("pool_list", None, {})["pool"])


def test_a_pool_machine_gone_meanwhile_is_replaced_by_a_fresh_one():
    m, drv, db, alice = rig(pool=1)
    m.refill()
    dead = db.call("pool_list", None, {})["pool"][0]["machine_id"]
    drv.vanish(dead)  # Railway's own idle timeout
    got = m.ensure(alice, "proj", POL)
    assert got.ready and not got.pooled and dead not in drv.machines
    ws = lifecycle.workspace_key(SECRET, store.account_id(alice), "proj")
    row = db.call("machine_get", store.account_id(alice), {"ws": ws})["machine"]
    assert row["pool"] is None and got.token == lifecycle.machine_token(SECRET, ws, row["nonce"])


def test_a_policy_other_than_the_pools_never_takes_a_pool_machine():
    m, drv, db, alice = rig(pool=1)
    m.refill()
    closed = policy.validate(policy.Policy("env_" + "1" * 16, "Sans paquets", "atelier", "none"))
    got = m.ensure(alice, "proj", closed)
    assert got.ready and not got.pooled and len(db.call("pool_list", None, {})["pool"]) == 1
    assert got.packages is False


def test_reap_replaces_old_pool_machines_and_refills():
    m, drv, db, _ = rig(pool=2, idle_min=30)
    m.refill()
    first = {r["machine_id"] for r in db.call("pool_list", None, {})["pool"]}
    assert m.pool_max_age_s == 1500  # 25 min: a taken machine still has 5 min for its first heartbeat
    db.now.t += 1000
    m.reap()
    assert {r["machine_id"] for r in db.call("pool_list", None, {})["pool"]} == first  # still young
    db.now.t += 600
    m.reap()
    now = {r["machine_id"] for r in db.call("pool_list", None, {})["pool"]}
    assert len(now) == 2 and not (now & first) and not (first & set(drv.machines))


def test_pool_zero_disables_and_empties_the_pool():
    m, drv, db, alice = rig(pool=2)
    m.refill()
    m.pool = 0
    out = m.refill()
    assert out["dropped"] == 2 and db.call("pool_list", None, {})["pool"] == [] and drv.machines == {}
    got = m.ensure(alice, "proj", POL)
    assert got.ready and not got.pooled


def test_the_pool_gives_way_to_a_person_when_the_fleet_is_full():
    m, drv, db, alice = rig(pool=2, fleet_cap=2)
    m.refill()
    closed = policy.validate(policy.Policy("env_" + "2" * 16, "Sans paquets", "atelier", "none"))
    got = m.ensure(alice, "proj", closed)  # no pool machine fits this policy, the fleet (2) is all pool
    assert got.ready and not got.pooled
    assert len(db.call("pool_list", None, {})["pool"]) == 1  # one pool machine gave its place
    assert len(drv.machines) == 2


def test_refill_bounded_by_the_fleet_and_the_provider():
    m, drv, db, alice = rig(pool=3, fleet_cap=2)
    assert m.refill()["refused"] == "fleet" and len(db.call("pool_list", None, {})["pool"]) == 2
    m2, drv2, db2, _ = rig(pool=2, quota=1)
    out = m2.refill()
    assert out["added"] == 1 and out["refused"] == "fleet" and len(db2.call("pool_list", None, {})["pool"]) == 1


def test_a_pool_machine_that_will_not_start_is_dropped_and_a_slow_one_waits():
    class NoStart(FakeDriver):
        def start(self, machine_id, spec):
            self.calls.append(("start", machine_id))
            raise lifecycle.DriverError("refused", "start: runner-not-ready")

    m, drv, db, _ = rig(pool=1, driver=NoStart())
    out = m.refill()
    assert out["ready"] == 0 and db.call("pool_list", None, {})["pool"] == [] and drv.machines == {}
    m2, drv2, db2, _ = rig(pool=1, boot_polls=100)
    out = m2.refill(wait_s=5)
    rows = db2.call("pool_list", None, {})["pool"]
    assert out["pending"] == 1 and rows[0]["state"] == "preparing" and rows[0]["machine_id"]
    drv2.boot_polls = 0
    assert m2.refill()["ready"] == 1  # found again and finished by the next refill


def test_the_store_being_away_never_breaks_a_refill_or_a_reap():
    m, drv, db, _ = rig(pool=2)
    db.down = True
    assert m.refill()["refused"] == "store" and m.reap() == 0 and m.pool_status()["store"] is False


# ================================================================== heartbeats


def test_keepalive_sends_at_most_one_heartbeat_per_machine_per_period():
    m, drv, db, alice = rig(pool=0, idle_min=30)
    assert not m.keepalive(alice, "proj")  # no machine yet
    m.ensure(alice, "proj", POL)
    beats = lambda: sum(1 for c in drv.calls if c[0] == "keepalive")  # noqa: E731
    db.now.t += 700  # > keepalive_s (600)
    assert m.keepalive(alice, "proj") and beats() == 1
    for _ in range(20):
        db.now.t += 10
        assert m.keepalive(alice, "proj")
    assert beats() == 1
    db.now.t += 600
    assert m.keepalive(alice, "proj") and beats() == 2
    assert m.keepalive_s < m.idle_min * 60  # always well inside the provider's idle limit


def test_keepalive_follows_another_server_process_through_the_row():
    m, drv, db, alice = rig(pool=0)
    other = Manager(db, drv, SECRET, health=drv.health, clock=db.now, sleep=db.now.sleep)
    m.ensure(alice, "proj", POL)
    db.now.t += 700
    assert other.keepalive(alice, "proj")
    n = sum(1 for c in drv.calls if c[0] == "keepalive")
    assert m.keepalive(alice, "proj") and sum(1 for c in drv.calls if c[0] == "keepalive") == n  # the row said so


def test_keepalive_on_a_machine_the_provider_took_says_so():
    m, drv, db, alice = rig(pool=0)
    got = m.ensure(alice, "proj", POL)
    drv.vanish(next(k for k, v in drv.machines.items() if v["url"] == got.url))
    db.now.t += 700
    assert m.keepalive(alice, "proj") is False
    assert m.keepalive("visitor-123", "proj") is False


def test_a_machine_a_caller_saw_stop_answering_is_asked_again_before_it_is_handed_out():
    m, drv, db, alice = rig(pool=0)
    got = m.ensure(alice, "proj", POL)
    dead = next(k for k, v in drv.machines.items() if v["url"] == got.url)
    drv.vanish(dead)
    assert m.ensure(alice, "proj", POL).url == got.url  # used a moment ago: trusted without asking (check_s)
    m.doubt(alice, "proj")
    m.doubt("visitor-123", "proj")  # nobody's machine: nothing to doubt, nothing raised
    again = m.ensure(alice, "proj", POL)
    assert again.ready and again.url != got.url and creates(drv) == 2
    assert m.ensure(alice, "proj", POL).url == again.url  # one doubt, one check: the new machine is trusted again


def test_the_heartbeat_helper_runs_in_the_background_and_stops():
    db = store.MemoryStore()
    drv = FakeDriver()
    m = Manager(db, drv, SECRET, health=drv.health, idle_min=1, keepalive_s=0.05, check_s=0)
    owner = f"user:{store.new_account()}"
    assert m.ensure(owner, "proj", POL).ready
    with m.heartbeat(owner, "proj", every_s=0.02) as hb:
        time.sleep(0.3)  # a « long command »
    n = hb.beats
    assert n >= 3 and hb.kept and sum(1 for c in drv.calls if c[0] == "keepalive") >= 2
    time.sleep(0.1)
    assert hb.beats == n  # stopped with the block
    assert not any(t.name == "atelier-heartbeat" and t.is_alive() for t in threading.enumerate())


def test_the_heartbeat_helper_never_raises():
    class Broken:
        keepalive_s = 600.0

        def keepalive(self, owner, project_key):
            raise RuntimeError("boom")

    with lifecycle.Heartbeat(Broken(), "user:x", "p", every_s=0.01) as hb:
        time.sleep(0.05)
    assert hb.beats >= 1 and hb.kept is False
    assert lifecycle.Heartbeat(Broken(), "u", "p").every_s == 60.0  # default: a sixth of keepalive_s, at most 60 s


def test_a_taken_pool_machine_gets_one_real_heartbeat_on_the_recorded_answers():
    from tests.test_workshop_railway_live import REC, SID, driver

    drv, seen = driver({"sandboxHeartbeat": "heartbeat"}, checkpoint="golden")
    db = store.MemoryStore()
    m = Manager(db, drv, SECRET, health=lambda url, token: {"ok": True, "ready": True, "network": "isolated",
                                                            "sessions": "separated"}, pool=1)  # fmt: skip
    p = "d" * 32
    db.call("pool_add", None, {"nonce": p, "policy": WANT})
    db.call("pool_update", None, {"nonce": p, "state": "ready", "machine_id": SID,
                                  "url": "https://bird-atelier-88e1fde776039033.up.railway.app"})  # fmt: skip
    got = m.ensure(f"user:{store.new_account()}", "proj", POL)
    assert got.ready and got.pooled
    assert [json.loads(json.dumps(b))["query"].split("(")[0] for _, _, b in seen] == ["mutation sandboxHeartbeat"]
    assert seen[0][2]["variables"] == {"environmentId": "7c63619a-f7e4-4c9e-8883-63dd4fafd923", "id": SID}
    assert REC["heartbeat"]["data"]["sandboxHeartbeat"]["status"] == "RUNNING"


# ================================================================== access and caps


def test_the_atelier_is_for_signed_in_accounts_only():
    env = {"BIRD_ATELIER": "1"}
    assert resolver.atelier_open(f"user:{store.new_account()}", env=env)
    for visitor in ("", "anon:3f2a", "visitor-123", "ip:1.2.3.4", "user:not-a-uuid"):
        assert not resolver.atelier_open(visitor, env=env), visitor
    assert not resolver.atelier_open(f"user:{store.new_account()}", env={"BIRD_ATELIER": "0"})
    assert resolver.atelier_open(f"user:{store.new_account()}", is_owner=True, env={"BIRD_ATELIER": "owner"})
    assert not resolver.atelier_open(f"user:{store.new_account()}", env={"BIRD_ATELIER": "owner"})


def test_a_visitor_never_gets_a_machine_even_with_the_switch_open():
    m, drv, db, _ = rig(pool=1)
    m.refill()
    before = list(drv.calls)
    for visitor in ("anon:3f2a", "visitor-123", ""):
        r = resolver.resolve(CFG, owner=visitor, project_key="proj", policy=POL, manager=m, atelier_open=True,
                             needs=resolver.Needs(install=("pip",)))  # fmt: skip
        assert (r.level, r.fallback) == ("calcul", "not_account") and r.refusal.code == "install_needs_project"
    assert drv.calls == before and len(db.call("pool_list", None, {})["pool"]) == 1  # nothing created, nothing taken


def test_full_account_and_full_fleet_are_said_clearly():
    m, drv, db, alice = rig(pool=0, cap=2, fleet_cap=40)
    for p in ("p1", "p2"):
        assert m.ensure(alice, p, POL).ready
    need = resolver.Needs(install=("npm",))
    r = resolver.resolve(CFG, owner=alice, project_key="p3", policy=POL, manager=m, needs=need)
    assert (r.level, r.fallback, r.state, r.reason) == ("calcul", "atelier_queued", "queued", "cap")
    assert r.refusal.code == "install_atelier_full_account" and "vos 2 environnements" in r.refusal.message("fr")
    assert "your 2" in r.refusal.message("en")
    note = facts.session_facts(r)["note"]
    assert "rangez-en un" in note and "Calcul" in note
    m2, drv2, db2, bob = rig(pool=0, cap=2, fleet_cap=1)
    carol = f"user:{db2.new_account()}"
    assert m2.ensure(bob, "p", POL).ready
    r = resolver.resolve(CFG, owner=carol, project_key="p", policy=POL, manager=m2, needs=need)
    assert (r.fallback, r.reason, r.refusal.code) == ("atelier_queued", "fleet", "install_atelier_full_fleet")
    assert "quelques minutes" in r.refusal.message("fr") and "busy" in facts.session_facts(r, "en")["note"]
    for code in ("install_atelier_full_account", "install_atelier_full_fleet"):
        for lang in ("fr", "en"):  # never where or on what it runs
            text = resolver.Refusal(code, ("pip",)).message(lang).lower()
            assert not any(w in text for w in ("railway", "sandbox", "vm", "machine id", "region"))


def test_build_reads_the_pool_and_memory_settings():
    from types import SimpleNamespace

    s = SimpleNamespace(signing_secret=SECRET)
    db = store.MemoryStore()
    env = {"BIRD_ATELIER": "1", "BIRD_ATELIER_RAILWAY_TOKEN": "t", "BIRD_ATELIER_CHECKPOINT": "golden",
           "BIRD_ATELIER_RAILWAY_ENVIRONMENT": "7c63619a-f7e4-4c9e-8883-63dd4fafd923"}
    m = workshop.build(s, env=env, db=db)
    # no warm pool unless it is asked for: nothing refills one without a scheduled reap (scripts/atelier_reap.py)
    assert m.pool == 0 and m.cap == 2 and m.fleet_cap == 40 and m.driver.memory_gb == 4.0
    m = workshop.build(s, env={**env, "BIRD_ATELIER_POOL": "2", "BIRD_ATELIER_MEMORY_GB": "64"}, db=db)
    assert m.pool == 2 and m.driver.memory_gb == 8.0  # the plan's maximum
    assert workshop.RUNNER_ENV["RUNNER_MEM_MB"] == "1536" and workshop.RUNNER_ENV["RUNNER_CONCURRENCY"] == "2"
    # two runs at their ceiling and their memory /tmp stay under what a 4 GB machine lets programs hold (≈ 3.9 GB)
    assert 2 * (1536 + 128) < 0.85 * railway.DEFAULT_MEMORY_GB * 1000


def test_no_secret_in_a_pool_row_or_a_repr():
    m, drv, db, alice = rig(pool=1)
    m.refill()
    row = db.call("pool_list", None, {})["pool"][0]
    token = lifecycle.pool_token(SECRET, row["nonce"])
    assert token not in json.dumps(row) and token not in repr(m)
    got = m.ensure(alice, "proj", POL)
    assert token not in repr(got) and got.token == token
    acct = store.account_id(alice)
    assert token not in json.dumps(db.call("machine_list", acct, {}))
    assert lifecycle.pool_token(SECRET, row["nonce"]) != lifecycle.pool_token(b"z" * 32, row["nonce"])


def test_live_pool_client_strips_only_the_placeholder():
    from tests.test_workshop_railway_live import _client

    c = _client()  # the hook alone: no request leaves the test
    hooks = c.event_hooks["request"]
    url = "https://backboard.railway.com/graphql/v2"
    placeholder = httpx.Request("POST", url, headers={"Project-Access-Token": "proxy-injected"})
    real = httpx.Request("POST", url, headers={"Project-Access-Token": "a-real-one"})
    for h in hooks:
        h(placeholder)
        h(real)
    assert "project-access-token" not in placeholder.headers
    assert real.headers["project-access-token"] == "a-real-one"
    c.close()


_ = Clock  # the shared clock of tests/test_workshop.py (Mem uses it)


# ================================================================== review 11/12/2026: drop vs claim, a lost record


def test_store_pool_delete_says_whether_it_took_the_row(db):
    n = "c" * 32
    assert db.call("pool_add", None, {"nonce": n, "policy": WANT, "size": 2, "fleet_cap": 40})["added"]
    assert db.call("pool_delete", None, {"nonce": n}) == {"ok": True}
    assert db.call("pool_delete", None, {"nonce": n}) == {"ok": False}  # gone already (taken by a claim, dropped)


def test_dropping_a_pool_machine_an_account_took_meanwhile_never_destroys_it():
    # refill / _shrink_pool read the pool, then a claim hands the oldest machine to Bob, then the drop comes: the
    # machine is Bob's now, the drop must leave it alone (before: destroyed under Bob's feet)
    m, drv, db, bob = rig(pool=1)
    m.refill()
    seen = db.call("pool_list", None, {})["pool"][0]
    got = m.ensure(bob, "proj", POL)
    assert got.pooled and seen["machine_id"] in drv.machines
    assert m._pool_drop(seen) is False
    assert seen["machine_id"] in drv.machines and drv.health(got.url, got.token)


def test_the_fleet_shrink_racing_a_claim_never_destroys_the_claimed_machine():
    m, drv, db, alice = rig(pool=1, fleet_cap=1)
    bob = f"user:{db.new_account()}"
    m.refill()
    real = db.call

    def racing(op, owner, args):
        out = real(op, owner, args)
        if op == "pool_list" and out["pool"] and not racing.done:  # Bob's claim lands right after the read
            racing.done = True
            m.ensure(bob, "proj", POL)
        return out

    racing.done = False
    db.call = racing
    closed = policy.validate(policy.Policy("env_" + "3" * 16, "Sans paquets", "atelier", "none"))
    m.ensure(alice, "proj", closed)
    db.call = real
    b = m.peek(bob, "proj")
    assert b.ready and b.pooled and drv.health(b.url, b.token)


def test_a_pool_machine_created_but_not_recorded_is_destroyed():
    m, drv, db, _ = rig(pool=1)
    real = db.call

    def lost(op, owner, args):
        if op == "pool_update" and args.get("machine_id"):
            raise store.StoreError("store_down")
        return real(op, owner, args)

    db.call = lost
    assert m.refill()["refused"] == "store"
    assert drv.machines == {}  # nobody would ever put it away: it goes at once, not at the provider's idle timeout


def test_a_burst_of_twenty_accounts_and_their_hour_stay_far_under_the_railway_rate_limit():
    # Railway: 1 000 API calls an hour (RateLimit-Policy q=1000;w=3600). 20 accounts arrive at once (pool of 2,
    # boot ≈ 3 status reads as measured), then each works one turn a minute for an hour with a heartbeat helper,
    # the reaper every 5 minutes. Counted: every call to the provider (measured 92 then 154 on 11/12/2026).
    m, drv, db, first = rig(pool=2, boot_polls=3)
    m.refill()
    users = [first] + [f"user:{db.new_account()}" for _ in range(19)]
    n0 = len(drv.calls)
    got = [m.ensure(u, "proj", POL) for u in users]
    assert all(g.ready for g in got) and sum(g.pooled for g in got) == 2
    assert len({g.token for g in got}) == 20 and len({g.url for g in got}) == 20  # 20 machines, 20 tokens
    burst = len(drv.calls) - n0
    for minute in range(60):
        db.now.t += 60
        for u in users:
            m.ensure(u, "proj", POL)
            m.keepalive(u, "proj")
        if minute % 5 == 4:
            m.reap()
    hour = len(drv.calls) - n0 - burst
    assert burst <= 150 and hour <= 300 and burst + hour < 1000 / 2
