"""The life of private machines under races, and what happens to them when their account goes (audit of
16/12/2026, docs/AUDIT-2026-12-15-sandbox.md: SBX-2 and SBX-10).

Everything runs on ``MemoryStore`` and, when a throwaway Postgres is offered (``BIRD_TEST_PG``, see
tests/test_workshop.py, with migration 20261216120000 applied), on the real SQL function. The provider is the fake
driver: no machine is ever created anywhere.
"""

from __future__ import annotations

import importlib.util
import json
import random
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi.testclient import TestClient

from birds import workshop
from birds.workshop import lifecycle, store
from birds.workshop.lifecycle import DriverError, FakeDriver, Manager
from tests.test_accounts import EMAIL, make, sign_in
from tests.test_workshop import SECRET, atelier, creates, db, rig  # noqa: F401 - db: the store fixture (memory, SQL)

ROOT = Path(__file__).resolve().parents[1]
WS = "a" * 64
N1, N2 = "1" * 32, "2" * 32


def claim(db, acct, nonce, ws=WS, **kw):  # noqa: F811
    return db.call("machine_claim", acct, {"ws": ws, "nonce": nonce, "policy": "p", "cap": 2, "fleet_cap": 40, **kw})


# ---------------------------------------------------------------- the store's contract (memory, and SQL when offered)


def test_a_row_put_away_is_never_revived_by_the_request_that_was_creating_its_machine(db):  # noqa: F811
    acct = db.new_account()
    assert claim(db, acct, N1)["claimed"]
    # put away while its machine is still being created (the creator has not written the machine's id yet)
    assert db.call("machine_update", acct, {"ws": WS, "nonce": N1, "state": "stored", "machine_id": None})["ok"]
    late = db.call("machine_update", acct, {"ws": WS, "nonce": N1, "state": "preparing", "machine_id": "m1", "url": "https://m.example"})
    assert late["ok"] is False and late["machine"]["state"] == "stored" and late["machine"]["machine_id"] is None
    assert db.call("machine_update", acct, {"ws": WS, "nonce": N1, "state": "ready", "machine_id": "m1"})["ok"] is False
    # the same goes for a row marked failed; a row that is not live can still change among the other states
    assert db.call("machine_update", acct, {"ws": WS, "nonce": N1, "state": "unavailable", "retry_s": 30})["ok"]
    assert db.call("machine_update", acct, {"ws": WS, "nonce": N1, "state": "preparing"})["ok"] is False
    # only a claim, which checks the caps, makes it live again
    assert claim(db, acct, N2, force=True)["claimed"]
    assert db.call("machine_update", acct, {"ws": WS, "nonce": N2, "state": "ready", "machine_id": "m2", "url": "https://m.example"})["ok"]


def test_a_delete_with_a_nonce_only_takes_the_row_that_was_observed(db):  # noqa: F811
    acct = db.new_account()
    assert claim(db, acct, N1)["claimed"]
    assert claim(db, acct, N2, force=True)["claimed"]  # a replacement claimed meanwhile
    assert db.call("machine_delete", acct, {"ws": WS, "nonce": N1}) == {"ok": False}
    assert db.call("machine_get", acct, {"ws": WS})["machine"]["nonce"] == N2
    assert db.call("machine_delete", acct, {"ws": WS, "nonce": N2}) == {"ok": True}
    assert db.call("machine_get", acct, {"ws": WS})["machine"] is None
    assert db.call("machine_delete", acct, {"ws": WS, "nonce": N2}) == {"ok": True}  # already gone: nothing left
    # without a nonce: as before
    assert claim(db, acct, N1)["claimed"] and db.call("machine_delete", acct, {"ws": WS}) == {"ok": True}
    assert db.call("machine_get", acct, {"ws": WS})["machine"] is None


def test_the_new_migration_recreates_the_one_function_for_the_service_role_only():
    sql = (ROOT / "deploy/supabase/migrations/20261216120000_environment_machine_races.sql").read_text(encoding="utf-8")
    for op in store.OPS:
        assert f"'{op}'" in sql, op
    assert "revoke all on function public.bird_environments(text, uuid, jsonb) from public, anon, authenticated" in sql
    assert "grant execute on function public.bird_environments(text, uuid, jsonb) to service_role" in sql
    assert "security definer" in sql and "set search_path = ''" in sql and "m.nonce = args->>'nonce'" in sql


# ---------------------------------------------------------------- the manager


class During(FakeDriver):
    """A provider where a test acts in the middle of a call (``hook(what, id)`` runs before the call returns)."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.hook = None

    def _fire(self, what, mid):
        hook, self.hook = self.hook, None
        if hook is not None:
            hook(what, mid)

    def create(self, spec):
        info = super().create(spec)
        self._fire("create", info.id)
        return info

    def destroy(self, machine_id):
        super().destroy(machine_id)
        self._fire("destroy", machine_id)


def test_putting_away_never_interrupts_a_creation_in_flight_and_nothing_is_orphaned():
    drv = During()
    m, drv, db_, alice = rig(driver=drv, cap=1)
    seen = {}

    def meanwhile(_what, _mid):
        # another request: « put it away » while the machine is being created, then another project is asked for
        seen["sleep"] = m.sleep(alice, "p")
        seen["other"] = m.ensure(alice, "q", atelier())

    drv.hook = meanwhile
    got = m.ensure(alice, "p", atelier())
    assert seen["sleep"] is False  # somebody is creating it: nothing to put away yet
    assert got.ready and (seen["other"].state, seen["other"].reason) == ("queued", "cap")
    rows = db_.call("machine_list", store.account_id(alice), {})["machines"]
    live = [r for r in rows if r["state"] in store.LIVE]
    assert len(live) == 1 and set(drv.machines) == {live[0]["machine_id"]}  # the cap of 1 holds, no orphan


def test_a_creation_whose_row_was_put_away_destroys_its_own_machine():
    drv = During()
    m, drv, db_, alice = rig(driver=drv)
    acct = store.account_id(alice)

    def meanwhile(_what, _mid):  # the row is put away behind the creator's back (an older process, the reaper)
        row = db_.call("machine_get", acct, {"ws": m._ws(alice, "p")[1]})["machine"]
        assert db_.call("machine_update", acct, {"ws": row["ws"], "nonce": row["nonce"], "state": "stored"})["ok"]

    drv.hook = meanwhile
    got = m.ensure(alice, "p", atelier())
    assert not got.ready and drv.machines == {}  # never revived, and the machine it made is not left behind
    assert m.peek(alice, "p").state == "stored"
    assert m.ensure(alice, "p", atelier()).ready and len(drv.machines) == 1


def test_destroy_keeps_the_row_of_a_replacement_claimed_during_the_provider_call():
    drv = During()
    m, drv, db_, alice = rig(driver=drv)
    first = m.ensure(alice, "p", atelier())
    assert first.ready
    replaced = {}

    def meanwhile(what, mid):
        if what == "destroy":  # the machine is gone at the provider: another request prepares its replacement
            m.doubt(alice, "p")
            replaced["got"] = m.ensure(alice, "p", atelier())

    drv.hook = meanwhile
    assert m.destroy(alice, "p") is True
    assert replaced["got"].ready
    now = m.peek(alice, "p")
    assert now.ready and now.url == replaced["got"].url and now.url != first.url  # its row is still there
    rows = db_.call("machine_list", store.account_id(alice), {})["machines"]
    assert set(drv.machines) == {r["machine_id"] for r in rows if r["machine_id"]}


def test_a_machine_nobody_names_is_asked_to_go_more_than_once():
    m, drv, db_, alice = rig()
    real, refusals = drv.destroy, [2]

    def flaky(machine_id):
        if refusals[0]:
            refusals[0] -= 1
            drv.calls.append(("destroy", machine_id))
            raise DriverError("down", "scripted")
        real(machine_id)

    drv.destroy = flaky
    assert m._discard("m0000") is True  # an unknown id is already gone
    m.ensure(alice, "p", atelier())
    mid = next(iter(drv.machines))
    refusals[0] = 2
    assert m._discard(mid) is True and drv.machines == {}
    assert [c for c in drv.calls if c == ("destroy", mid)].__len__() == lifecycle.DISCARD_TRIES


def test_two_processes_under_stress_leave_no_orphan_and_no_account_above_its_cap():
    """Every verb at once (ensure, sleep, reap, doubt, destroy, the provider taking machines), 12 threads on two
    managers: afterwards the provider holds exactly the machines that rows or the pool name."""

    class Locked(FakeDriver):
        def __init__(self, **kw):
            super().__init__(**kw)
            self.lock = threading.RLock()

        def create(self, spec):
            time.sleep(0.005)
            with self.lock:
                return super().create(spec)

        def status(self, machine_id, _count=True):
            with self.lock:
                return super().status(machine_id, _count)

        def start(self, machine_id, spec):
            with self.lock:
                return super().start(machine_id, spec)

        def keepalive(self, machine_id):
            with self.lock:
                return super().keepalive(machine_id)

        def destroy(self, machine_id):
            with self.lock:
                return super().destroy(machine_id)

        def health(self, url, token):
            with self.lock:
                return super().health(url, token)

        def vanish(self, machine_id):
            with self.lock:
                return super().vanish(machine_id)

    for seed, pool in ((0, 0), (1, 2)):
        mem, drv = store.MemoryStore(), Locked(boot_polls=2)

        def make_manager(mem=mem, drv=drv, pool=pool):
            return Manager(mem, drv, SECRET, cap=2, fleet_cap=6, pool=pool, health=drv.health, wait_s=0.5,
                           poll_s=0.01, check_s=0.05, stale_s=1.0)

        managers = [make_manager(), make_manager()]
        owners = ["user:" + store.new_account() for _ in range(3)]
        stop = time.time() + 1.2

        def worker(i, managers=managers, owners=owners, drv=drv, seed=seed, stop=stop):
            r = random.Random(seed * 100 + i)
            while time.time() < stop:
                m, o, p, x = r.choice(managers), r.choice(owners), r.choice("abc"), r.random()
                if x < 0.70:
                    m.ensure(o, p, atelier())
                elif x < 0.78:
                    m.sleep(o, p)
                elif x < 0.84:
                    m.reap()
                elif x < 0.90:
                    m.doubt(o, p)
                elif x < 0.95:
                    with drv.lock:
                        ids = list(drv.machines)
                    if ids:
                        drv.vanish(r.choice(ids))
                else:
                    m.destroy(o, p)

        with ThreadPoolExecutor(12) as ex:
            list(ex.map(worker, range(12)))
        time.sleep(1.1)  # every claim in flight settles or goes stale
        for o in owners:
            for p in "abc":
                managers[0].ensure(o, p, atelier())
        named, per_account = set(), {}
        for o in owners:
            for row in mem.call("machine_list", store.account_id(o), {})["machines"]:
                if row.get("machine_id"):
                    named.add(row["machine_id"])
                if row["state"] in store.LIVE:
                    per_account[o] = per_account.get(o, 0) + 1
        pooled = {r["machine_id"] for r in mem.call("pool_list", None, {})["pool"] if r.get("machine_id")}
        assert set(drv.machines) - named - pooled == set(), (seed, pool)
        assert all(n <= 2 for n in per_account.values()), per_account


# ---------------------------------------------------------------- an account that is deleted


def test_deleting_the_account_destroys_its_private_machines_before_its_rows_go():
    app, fake = make()
    m, drv, mem, _ = rig()
    with TestClient(app) as c:
        sign_in(c)
        uid = fake.user_id(EMAIL)
        owner = "user:" + uid
        assert store.account_id(owner), "the fake account id must be a uuid for this test to mean anything"
        other = "user:" + store.new_account()
        assert m.ensure(owner, "office", atelier()).ready and m.ensure(owner, "projet", atelier()).ready
        assert m.ensure(other, "projet", atelier()).ready and len(drv.machines) == 3
        order = []
        real_rpc = app.state.accounts.auth.rpc
        app.state.accounts.auth.rpc = lambda name, *a, **k: (order.append((name, len(drv.machines))), real_rpc(name, *a, **k))[1]
        app.state.accounts.machines = m
        assert c.post("/api/auth/delete", json={"confirm": True}).json() == {"ok": True}
    assert uid not in fake.users
    assert ("bird_forget", 1) in order  # the machines were gone BEFORE the rows were erased
    assert len(drv.machines) == 1 and m.peek(other, "projet").ready  # another account's machine is untouched
    assert mem.call("machine_list", uid, {})["machines"] == []


def test_a_provider_that_does_not_answer_never_blocks_the_deletion(monkeypatch):
    from birds.web import accounts as accounts_mod

    app, fake = make()
    release = threading.Event()

    class Stuck:
        def destroy_account(self, owner):
            release.wait(10)
            return 0

    monkeypatch.setattr(accounts_mod, "MACHINES_DELETE_S", 0.2)
    with TestClient(app) as c:
        sign_in(c)
        uid = fake.user_id(EMAIL)
        app.state.accounts.machines = Stuck()
        started = time.monotonic()
        assert c.post("/api/auth/delete", json={"confirm": True}).json() == {"ok": True}
        assert time.monotonic() - started < 5 and uid not in fake.users
    release.set()

    class Broken:
        def destroy_account(self, owner):
            raise RuntimeError("provider")

    app, fake = make()
    with TestClient(app) as c:
        sign_in(c)
        app.state.accounts.machines = Broken()
        assert c.post("/api/auth/delete", json={"confirm": True}).json() == {"ok": True}


# ---------------------------------------------------------------- the scheduled pass and the pool's default


def _reap_script():
    spec = importlib.util.spec_from_file_location("atelier_reap", ROOT / "scripts/atelier_reap.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_no_warm_pool_is_promised_unless_it_is_asked_for():
    class S:
        signing_secret = SECRET

    built = workshop.build(S(), env={"BIRD_ATELIER": "1"}, driver=FakeDriver(), db=store.MemoryStore())
    assert built is not None and built.pool == 0
    asked = workshop.build(S(), env={"BIRD_ATELIER": "1", "BIRD_ATELIER_POOL": "2"}, driver=FakeDriver(),
                           db=store.MemoryStore())
    assert asked.pool == 2
    assert "default 0" in workshop.SETTINGS["BIRD_ATELIER_POOL"] and "atelier_reap" in workshop.SETTINGS["BIRD_ATELIER_POOL"]


def test_the_scheduled_pass_puts_idle_machines_away_and_fills_an_asked_pool(capsys):
    reap = _reap_script()
    assert reap.run(None) == {"ok": True, "fleet": False}
    m, drv, mem, alice = rig(pool=1)
    assert m.ensure(alice, "p", atelier()).ready and len(drv.machines) == 1
    out = reap.run(m)
    assert out["put_away"] == 0 and out["pool"]["added"] == 1  # nothing idle yet; the pool is filled
    mem.shift(m.idle_min * 60 + 1)
    assert reap.main(["--no-refill"], manager=m) == 0
    said = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert said["ok"] and said["put_away"] == 1 and "pool" not in said and m.peek(alice, "p").state == "stored"
    assert not any(k in json.dumps(said) for k in ("http", "m000", "token"))
