"""Environment policies, the resolver and the life of Atelier machines (birds/workshop, docs/ENVIRONMENTS-POLICY.md).

The store's contract is run twice when a throwaway Postgres is offered (``BIRD_TEST_PG="-h <socket dir> -p <port>
-d <db>"``, migrations 0022 and 0023 applied, roles anon / authenticated / service_role and ``auth.users`` present): once on
``MemoryStore`` and once on the real SQL function, so the two cannot drift. Without it, memory only.
Nothing here talks to Railway: the driver is the fake one, or the real one over a mock transport.
"""

from __future__ import annotations

import json
import logging
import os
import shlex
import subprocess
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from birds import workshop
from birds.envs import model, route
from birds.envs.model import EnvError
from birds.workshop import facts, lifecycle, policy, railway, resolver, store
from birds.workshop.lifecycle import FakeDriver, Manager
from birds.workshop.policy import Policy

ROOT = Path(__file__).resolve().parents[1]
SECRET = b"k" * 32
WS = "a" * 64
PG = os.environ.get("BIRD_TEST_PG", "")
CFG = SimpleNamespace(runner_url="https://calcul.invalid", runner_token="shared-token-of-the-test")


def env_id(n: int = 1) -> str:
    return f"env_{n:016x}"


def atelier(**kw) -> Policy:
    base = dict(id=env_id(), name="Site vitrine", level="atelier", network="packages")
    return policy.validate(Policy(**{**base, **kw}))


class Clock:
    def __init__(self, t: float = 1_800_000_000.0):
        self.t = t

    def __call__(self) -> float:
        return self.t

    def sleep(self, s: float) -> None:
        self.t += s


# ================================================================== the policy


def test_a_policy_is_validated_and_normalised():
    p = policy.validate(Policy(env_id(), "  Site   vitrine ", "atelier", "hosts", ("api.example.com", "api.example.com"),
                               (("NODE_ENV", "production"), ("APP_LANG", "fr_FR.UTF-8")), "npm ci\n"))  # fmt: skip
    assert (p.name, p.hosts, p.setup) == ("Site vitrine", ("api.example.com",), "npm ci")
    assert p.variables == (("APP_LANG", "fr_FR.UTF-8"), ("NODE_ENV", "production")) and p.packages
    assert policy.from_record(policy.to_record(p)) == p
    assert policy.validate(policy.BUILTIN["calcul"]).level == "calcul"


@pytest.mark.parametrize("host,code", [
    ("*.example.com", "host_wildcard"), ("api.*.com", "host_wildcard"), ("10.0.0.1", "host_ip"),
    ("2130706433", "host_ip"), ("0x7f.1", "host_ip"), ("[::1]", "host_port_or_ip"), ("example.com:8443", "host_port_or_ip"),
    ("https://example.com", "host_not_a_name"), ("example.com/path", "host_not_a_name"), ("Example.com", "host_case"),
    ("localhost", "host_invalid"), ("db.internal", "host_private"), ("runner.railway.internal", "host_private"),
    ("printer.local", "host_private"), ("user@example.com", "host_not_a_name"), ("", "host_invalid"),
])  # fmt: skip
def test_only_exact_public_hostnames_are_allowed(host, code):
    with pytest.raises(EnvError) as e:
        atelier(network="hosts", hosts=(host,))
    assert e.value.code == code


def test_hosts_are_capped_and_kept_only_with_their_level():
    with pytest.raises(EnvError) as e:
        atelier(network="hosts", hosts=tuple(f"h{i}.example.com" for i in range(11)))
    assert e.value.code == "host_too_many"
    with pytest.raises(EnvError) as e:
        atelier(network="hosts", hosts=())
    assert e.value.code == "host_missing"
    assert atelier(network="packages", hosts=("api.example.com",)).hosts == ()  # nothing dormant


@pytest.mark.parametrize("name", ["API_KEY", "GITHUB_TOKEN", "DB_PASSWORD", "MY_SECRET", "AUTH_HEADER", "X_CREDENTIAL"])
def test_a_variable_named_like_a_key_is_refused(name):
    with pytest.raises(EnvError) as e:
        atelier(variables=((name, "x"),))
    assert e.value.code == "variable_secret"


@pytest.mark.parametrize("name", ["PATH", "RUNNER_TOKEN", "BIRD_DATA", "LD_PRELOAD", "HTTPS_PROXY", "NPM_CONFIG_REGISTRY",
                                  "PIP_INDEX_URL", "NODE_OPTIONS"])  # fmt: skip
def test_a_variable_that_steers_the_runner_or_the_toolchain_is_refused(name):
    with pytest.raises(EnvError) as e:
        atelier(variables=((name, "x"),))
    assert e.value.code == "variable_reserved"


@pytest.mark.parametrize("value", [
    "sk-abcdefghijklmnop1234", "ghp_abcdefghijklmnopqrstuvwxyz0123", "github_pat_11ABCDEFG0abcdefghijkl",
    "xoxb-123456789012-abcdefghij", "AKIAIOSFODNN7EXAMPLE", "postgres://bird:hunter2@db.example.com/app",
    "Bearer abcdefgh12345678", "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.sig",
    "-----BEGIN RSA PRIVATE KEY-----", "da39a3ee5e6b4b0d3255bfef95601890afd80709",
    "q8Zr-T1_xLp09aVbN3mK-eW7uYhD2sFg5JcX", "Zm9vYmFyYmF6cXV4MTIzNDU2Nzg5MGFiY2RlZmdoaWo=",
])  # fmt: skip
def test_a_value_that_looks_like_a_key_is_refused_and_never_repeated(value):
    with pytest.raises(EnvError) as e:
        atelier(variables=(("SETTING", value),))
    assert e.value.code == "variable_secret_value" and e.value.detail == "SETTING"
    assert value not in str(e.value)


@pytest.mark.parametrize("value", [
    "production", "fr_FR.UTF-8", "https://api.example.com/v1/things", "/usr/local/share/a/very/long/path/that/goes/on",
    "une phrase tout à fait ordinaire avec des mots assez longs", "my-very-long-kebab-case-project-name-v2-2026",
    "--max-old-space-size=4096 --enable-source-maps", "3.12", "", "MON_APPLICATION_AVEC_UN_NOM_TRES_LONG_2026",
])  # fmt: skip
def test_ordinary_values_pass(value):
    assert atelier(variables=(("SETTING", value),)).variables == (("SETTING", value),)


def test_sizes_are_capped():
    for bad, code in [
        (dict(variables=tuple((f"V{i}", "x") for i in range(21))), "variable_too_many"),
        (dict(variables=(("V", "x" * 501),)), "variable_value"),
        (dict(variables=(("V", "a\nb"),)), "variable_value"),
        (dict(setup="x" * 4001), "setup_invalid"),
        (dict(name="x" * 41), "name_invalid"),
        (dict(name="<b>x</b>"), "name_invalid"),
        (dict(id="env_xyz"), "id_invalid"),
        (dict(level="gpu"), "level_invalid"),
        (dict(network="internet"), "network_level"),
    ]:  # fmt: skip
        with pytest.raises(EnvError) as e:
            atelier(**bad)
        assert e.value.code == code, bad
    assert policy.MAX_RECORD >= 20 * (64 + 500) + 4000  # the largest valid policy fits in the record cap


def test_the_hard_gate_network_and_setup_only_on_atelier():
    for kw, code in [(dict(network="packages"), "network_needs_atelier"),
                     (dict(network="hosts", hosts=("api.example.com",)), "network_needs_atelier"),
                     (dict(setup="pip install flask"), "setup_needs_atelier")]:  # fmt: skip
        with pytest.raises(EnvError) as e:
            policy.validate(Policy(env_id(), "Calcul à moi", "calcul", **kw))
        assert e.value.code == code
    assert policy.validate(Policy(env_id(), "Calcul à moi", "calcul", variables=(("MODE", "test"),))).level == "calcul"
    with pytest.raises(EnvError) as e:
        atelier(setup="export X=1\ncurl -H 'Authorization: Bearer abcdefgh12345678' https://api.example.com")
    assert e.value.code == "setup_secret"


def test_scope_and_default():
    assert atelier(scope="project", project=WS).project == WS
    for kw, code in [(dict(scope="project"), "project_required"), (dict(scope="project", project="abc"), "project_required"),
                     (dict(scope="account", project=WS), "scope_invalid"), (dict(scope="team"), "scope_invalid"),
                     (dict(scope="project", project=WS, default=True), "default_invalid"),
                     (dict(default="yes"), "default_invalid")]:  # fmt: skip
        with pytest.raises(EnvError) as e:
            atelier(**kw)
        assert e.value.code == code, kw


def test_a_record_with_unknown_or_mistyped_fields_is_refused():
    rec = policy.to_record(atelier())
    for bad, code in [({**rec, "image": "ubuntu"}, "policy_unknown"), ({**rec, "secrets": ["X"]}, "policy_unknown"),
                      ({**rec, "hosts": "api.example.com"}, "network_invalid"), ({**rec, "variables": []}, "variables_invalid"),
                      ({**rec, "name": 3}, "policy_invalid"), ("x", "policy_invalid")]:  # fmt: skip
        with pytest.raises(EnvError) as e:
            policy.from_record(bad)
        assert e.value.code == code


def test_stored_rows_never_widen_what_the_code_allows():
    good = policy.to_record(atelier())
    tampered = {**policy.to_record(atelier(id=env_id(2))), "level": "calcul"}  # packages on the shared computer
    wild = {**policy.to_record(atelier(id=env_id(3), network="hosts", hosts=("api.example.com",))), "hosts": ["*"]}
    assert [p.id for p in policy.read_stored([good, tampered, wild, None])] == [env_id()]


def test_repr_carries_names_only():
    p = atelier(variables=(("GREETING", "bonjour-le-monde"),), setup="echo préparation")
    assert "bonjour-le-monde" not in repr(p) and "préparation" not in repr(p) and "GREETING" in repr(p)


def test_pick_project_then_default_then_builtin():
    mine = atelier(id=env_id(1), scope="project", project=WS)
    default = atelier(id=env_id(2), default=True)
    other = atelier(id=env_id(3))
    assert policy.pick([other, default, mine], WS) is mine
    assert policy.pick([other, default, mine], "b" * 64) is default
    assert policy.pick([other], WS, atelier=True).id == "atelier"
    assert policy.pick([other], WS).id == "calcul"
    assert policy.pick([], "", atelier=True).id == "calcul"  # no project: never the Atelier


def test_a_policy_is_an_environment_of_birds_envs():
    env = policy.to_environment(atelier(network="hosts", hosts=("api.example.com",)))
    assert (env.kind, env.network.level, env.network.hosts) == ("dedicated", "hosts", ("api.example.com",))
    assert policy.to_environment(policy.BUILTIN["calcul"]) == model.BUILTINS["calcul"]
    assert policy.fingerprint(atelier()) != policy.fingerprint(atelier(network="none"))
    assert policy.fingerprint(atelier()) == policy.fingerprint(atelier(name="Autre nom", default=True))


# ================================================================== the store (memory, and the real SQL when offered)


class PgStore:
    """``public.bird_environments`` on a throwaway Postgres, called as ``service_role`` through psql."""

    def __init__(self, conn: str):
        self.conn = shlex.split(conn)

    def sql(self, text: str, role: str | None = None) -> str:
        pre = f"set role {role};" if role else ""
        r = subprocess.run(["psql", *self.conn, "-X", "-q", "-t", "-A", "-v", "ON_ERROR_STOP=1", "-c", pre + text],
                           capture_output=True, text=True, timeout=30)  # fmt: skip
        if r.returncode != 0:
            raise RuntimeError(r.stderr.strip())
        return r.stdout.strip()

    def call(self, op: str, owner: str | None, args: dict) -> dict:
        def lit(v):
            return "null" if v is None else "'" + str(v).replace("'", "''") + "'"

        try:
            out = self.sql(f"select public.bird_environments({lit(op)}, {lit(owner)}::uuid, {lit(json.dumps(args))}::jsonb)",
                           role="service_role")  # fmt: skip
        except RuntimeError as e:
            raise store.StoreError(next((k for k in store.KNOWN_ERRORS if k in str(e)), "store_error")) from None
        return json.loads(out)

    def new_account(self) -> str:
        acct = store.new_account()
        self.sql(f"insert into auth.users (id) values ('{acct}')")
        return acct

    def shift(self, seconds: float) -> None:
        self.sql(f"update bird.environment_machines set updated_at = updated_at - interval '{seconds} seconds', "
                 f"last_used_at = last_used_at - interval '{seconds} seconds', "
                 f"kept_at = kept_at - interval '{seconds} seconds', "
                 f"retry_at = retry_at - interval '{seconds} seconds'")  # fmt: skip

    def forget(self, acct: str) -> None:
        self.sql(f"delete from auth.users where id = '{acct}'")

    def clean(self) -> None:
        self.sql("delete from auth.users; delete from bird.environment_pool")

    def shift_pool(self, seconds: float) -> None:
        self.sql(f"update bird.environment_pool set created_at = created_at - interval '{seconds} seconds', "
                 f"updated_at = updated_at - interval '{seconds} seconds'")  # fmt: skip


class Mem(store.MemoryStore):
    def __init__(self):
        self.now = Clock()
        super().__init__(clock=self.now)

    def new_account(self) -> str:
        return store.new_account()

    def shift(self, seconds: float) -> None:
        self.now.t += seconds

    def shift_pool(self, seconds: float) -> None:
        self.now.t += seconds

    def clean(self) -> None:
        pass


@pytest.fixture(params=["memory", pytest.param("postgres", marks=pytest.mark.skipif(not PG, reason="no BIRD_TEST_PG"))])
def db(request):
    s = Mem() if request.param == "memory" else PgStore(PG)
    s.clean()
    yield s
    s.clean()


def test_store_policies_save_list_delete_and_two_accounts_never_meet(db):
    a, b = db.new_account(), db.new_account()
    p = store.save_policy(db, f"user:{a}", {"name": "Site vitrine", "level": "atelier", "network": "packages",
                                             "variables": {"NODE_ENV": "production"}, "setup": "npm ci"})  # fmt: skip
    assert p.id.startswith("env_") and store.list_policies(db, f"user:{a}") == [p]
    assert store.list_policies(db, f"user:{b}") == [] and store.list_policies(db, "anon:1234") == []
    renamed = store.save_policy(db, a, {**policy.to_record(p), "name": "Vitrine"})
    assert [x.name for x in store.list_policies(db, a)] == ["Vitrine"] and renamed.id == p.id
    store.delete_policy(db, b, p.id)  # another account's delete touches nothing
    assert len(store.list_policies(db, a)) == 1
    store.delete_policy(db, a, p.id)
    assert store.list_policies(db, a) == []


def test_store_refuses_before_it_writes(db):
    a = db.new_account()
    for bad in [{"name": "x", "level": "calcul", "network": "packages"}, {"name": "x", "level": "atelier", "network": "hosts",
                "hosts": ["*.example.com"]}, {"name": "x", "level": "atelier", "variables": {"API_KEY": "x"}}]:  # fmt: skip
        with pytest.raises(EnvError):
            store.save_policy(db, a, bad)
    with pytest.raises(EnvError):
        store.save_policy(db, a, {**policy.to_record(policy.BUILTIN["atelier"])})  # a built-in is code, never a row
    with pytest.raises(store.StoreError) as e:
        store.save_policy(db, "anon:abcd", {"name": "x", "level": "calcul"})
    assert e.value.code == "not_found" and store.list_policies(db, a) == []
    with pytest.raises(store.StoreError) as e:  # an account the database does not know
        db.call("list", store.new_account() if isinstance(db, PgStore) else "not-a-uuid", {})
    assert e.value.code == "not_found"


def test_store_limit_one_default_one_per_project(db):
    a = db.new_account()
    for i in range(policy.MAX_POLICIES):
        store.save_policy(db, a, policy.to_record(atelier(id=env_id(i), name=f"E{i}", default=(i < 2))))
    with pytest.raises(store.StoreError) as e:
        store.save_policy(db, a, policy.to_record(atelier(id=env_id(99))))
    assert e.value.code == "limit_environments"
    assert [p.id for p in store.list_policies(db, a) if p.default] == [env_id(1)]  # the last one said wins, alone
    store.delete_policy(db, a, env_id(5))
    store.save_policy(db, a, policy.to_record(atelier(id=env_id(100), scope="project", project=WS)))
    store.delete_policy(db, a, env_id(6))
    with pytest.raises(store.StoreError) as e:
        store.save_policy(db, a, policy.to_record(atelier(id=env_id(101), scope="project", project=WS)))
    assert e.value.code == "bad_request"


def test_store_machines_claim_caps_compare_and_set(db):
    a, b = db.new_account(), db.new_account()
    n1, n2 = "1" * 32, "2" * 32
    got = db.call("machine_claim", a, {"ws": WS, "nonce": n1, "policy": "p1", "cap": 1, "fleet_cap": 2})
    assert got["claimed"] and got["machine"]["state"] == "preparing" and got["previous"] is None
    again = db.call("machine_claim", a, {"ws": WS, "nonce": n2, "policy": "p1", "cap": 1, "fleet_cap": 2})
    assert (again["claimed"], again["reason"], again["machine"]["nonce"]) == (False, "preparing", n1)
    # the loser's update changes nothing
    assert db.call("machine_update", a, {"ws": WS, "nonce": n2, "state": "ready", "url": "https://x.invalid"})["ok"] is False
    ok = db.call("machine_update", a, {"ws": WS, "nonce": n1, "state": "ready", "machine_id": "m1", "url": "https://m1.machines.invalid"})  # fmt: skip
    assert ok["ok"] and ok["machine"]["state"] == "ready"
    assert db.call("machine_claim", a, {"ws": WS, "nonce": n2})["reason"] == "ready"
    # the account's cap, then the fleet's
    assert db.call("machine_claim", a, {"ws": "b" * 64, "nonce": n2, "cap": 1, "fleet_cap": 9})["reason"] == "cap"
    assert db.call("machine_claim", b, {"ws": "c" * 64, "nonce": n2, "cap": 1, "fleet_cap": 2})["claimed"]
    assert db.call("machine_claim", b, {"ws": "d" * 64, "nonce": n2, "cap": 5, "fleet_cap": 2})["reason"] == "fleet"
    # another account sees nothing of the first
    assert db.call("machine_get", b, {"ws": WS})["machine"] is None
    assert [m["ws"] for m in db.call("machine_list", b, {})["machines"]] == ["c" * 64]
    # a forced claim replaces a ready machine and hands back the one to destroy
    forced = db.call("machine_claim", a, {"ws": WS, "nonce": n2, "cap": 1, "fleet_cap": 9, "force": True})
    assert forced["claimed"] and forced["previous"] == "m1" and forced["machine"]["url"] is None
    for bad in [{"ws": "short", "nonce": n1}, {"ws": WS, "nonce": "zz"}]:
        with pytest.raises(store.StoreError) as e:
            db.call("machine_claim", a, bad)
        assert e.value.code == "bad_request"


def test_store_machines_backoff_stale_idle_touch_and_cascade(db):
    a = db.new_account()
    n1, n2, n3 = "1" * 32, "2" * 32, "3" * 32
    db.call("machine_claim", a, {"ws": WS, "nonce": n1})
    db.call("machine_update", a, {"ws": WS, "nonce": n1, "state": "unavailable", "failures": 1, "retry_s": 30})
    assert db.call("machine_claim", a, {"ws": WS, "nonce": n2})["reason"] == "backoff"
    db.shift(31)
    got = db.call("machine_claim", a, {"ws": WS, "nonce": n2})
    assert got["claimed"] and got["machine"]["failures"] == 1
    assert db.call("machine_claim", a, {"ws": WS, "nonce": n3, "stale_s": 180})["reason"] == "preparing"
    db.shift(181)  # whoever was preparing it died: the claim is free again
    assert db.call("machine_claim", a, {"ws": WS, "nonce": n3, "stale_s": 180})["claimed"]
    assert db.call("machine_touch", a, {"ws": WS})["ok"] is False  # not ready: nothing to touch
    db.call("machine_update", a, {"ws": WS, "nonce": n3, "state": "ready", "machine_id": "m7", "url": "https://m7.machines.invalid"})  # fmt: skip
    assert db.call("machine_idle", None, {"idle_s": 1800})["machines"] == []
    db.shift(1700)
    assert db.call("machine_touch", a, {"ws": WS, "kept": True})["ok"] is True
    db.shift(200)
    assert db.call("machine_idle", None, {"idle_s": 1800})["machines"] == []  # the touch counted
    db.shift(1700)
    idle = db.call("machine_idle", None, {"idle_s": 1800})["machines"]
    assert [(m["owner"], m["machine_id"]) for m in idle] == [(a, "m7")]
    store.save_policy(db, a, {"name": "x", "level": "calcul"})
    db.forget(a)  # the account goes: its policies and its rows go with it
    assert db.call("machine_idle", None, {"idle_s": 0})["machines"] == []


@pytest.mark.skipif(not PG, reason="no BIRD_TEST_PG")
def test_real_database_locks_the_client_roles_out_and_repeats_the_gate():
    pg = PgStore(PG)
    pg.clean()
    a = pg.new_account()
    for role in ("anon", "authenticated"):
        for stmt in ("select count(*) from bird.environments", "select count(*) from bird.environment_machines",
                     f"select public.bird_environments('list', '{a}'::uuid, '{{}}'::jsonb)"):  # fmt: skip
            with pytest.raises(RuntimeError, match="permission denied"):
                pg.sql(stmt, role=role)
    with pytest.raises(RuntimeError, match="permission denied"):  # the service role goes through the function only
        pg.sql("select count(*) from bird.environments", role="service_role")
    assert pg.sql("select relrowsecurity from pg_class where oid = 'bird.environments'::regclass") == "t"
    assert pg.sql("select relrowsecurity from pg_class where oid = 'bird.environment_machines'::regclass") == "t"
    assert pg.sql("select count(*) from pg_policies where schemaname = 'bird' and tablename like 'environment%'") == "0"
    # a row the server's validation would never write is refused by the table itself
    for spec in [{"id": env_id(), "name": "x", "level": "calcul", "network": "packages"},
                 {"id": env_id(), "name": "x", "level": "calcul", "setup": "pip install x"},
                 {"id": env_id(), "name": "x", "level": "atelier", "network": "hosts", "hosts": []},
                 {"id": "env_1", "name": "x", "level": "calcul"}, {"id": env_id(), "name": "x", "level": "gpu"}]:  # fmt: skip
        with pytest.raises(store.StoreError) as e:
            pg.call("save", a, {"environment": spec})
        assert e.value.code == "bad_request", spec
    with pytest.raises(store.StoreError):
        pg.call("machine_update", a, {"ws": WS, "nonce": "1" * 32, "state": "exploded"})
    pg.clean()


def test_supabase_store_speaks_to_one_function_with_the_secret_key_only():
    seen = []
    mem = Mem()
    acct = mem.new_account()

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append((request.url.path, request.headers.get("apikey"), request.headers.get("authorization")))
        body = json.loads(request.content)
        try:
            return httpx.Response(200, json=mem.call(body["op"], body["owner"], body["args"]))
        except store.StoreError as e:
            return httpx.Response(400, json={"code": "P0001", "message": e.code})

    s = store.SupabaseStore("https://db.invalid", "sb-secret", client=httpx.Client(transport=httpx.MockTransport(handle)))
    p = store.save_policy(s, acct, {"name": "Données", "level": "calcul"})
    assert store.list_policies(s, acct) == [p]
    assert seen[0] == ("/rest/v1/rpc/bird_environments", "sb-secret", "Bearer sb-secret")
    with pytest.raises(store.StoreError) as e:
        s.call("machine_claim", acct, {"ws": "nope", "nonce": "x"})
    assert e.value.code == "bad_request"
    with pytest.raises(store.StoreError) as e:
        s.call("drop", acct, {})
    assert e.value.code == "bad_request" and "sb-secret" not in repr(s)

    def down(request):
        raise httpx.ConnectError("down", request=request)

    away = store.SupabaseStore("https://db.invalid", "sb-secret", client=httpx.Client(transport=httpx.MockTransport(down)))
    with pytest.raises(store.StoreError) as e:
        away.call("list", acct, {})
    assert e.value.code == "store_down"
    with pytest.raises(ValueError):
        store.SupabaseStore("http://db.invalid", "k")
    assert store.from_settings(SimpleNamespace(supabase_url=None, supabase_secret_key=None)) is None


def test_account_id():
    u = store.new_account()
    assert store.account_id(f"user:{u}") == u and store.account_id(u) == u
    assert store.account_id("anon:0123456789abcdef") is None and store.account_id("") is None


# ================================================================== the life of a machine (fake driver)


def rig(**kw):
    db = Mem()
    drv = kw.pop("driver", None) or FakeDriver(boot_polls=kw.pop("boot_polls", 0), quota=kw.pop("quota", None))
    opts = dict(health=drv.health, clock=db.now, sleep=db.now.sleep, wait_s=25, poll_s=1)
    m = Manager(db, drv, SECRET, **{**opts, **kw})
    return m, drv, db, f"user:{db.new_account()}"


def creates(drv) -> int:
    return sum(1 for c in drv.calls if c[0] == "create")


def test_a_runner_that_will_not_start_costs_a_bounded_number_of_provider_calls():
    class NoStart(FakeDriver):
        def start(self, machine_id, spec):
            self.calls.append(("start", machine_id))
            raise lifecycle.DriverError("refused", "start: runner-not-ready")

    m, drv, db, alice = rig(driver=NoStart())
    got = m.ensure(alice, "proj-1", atelier())
    assert not got.ready and got.state == "preparing"
    assert sum(1 for c in drv.calls if c[0] == "start") == lifecycle.START_TRIES  # not one per poll for 25 s


@pytest.mark.parametrize(("ready_at", "wait", "statuses"), [(0, 25, 1), (12, 25, 4), (None, 8, 3)])
def test_settle_polls_runner_every_second_but_bounds_provider_requests(db, ready_at, wait, statuses):
    drv, clock = FakeDriver(), Clock()
    start, probes = clock(), []

    def health(url, token):
        probes.append(clock() - start)
        return drv.health(url, token) if probes[-1] == ready_at else None

    m = Manager(db, drv, SECRET, health=health, clock=clock, sleep=clock.sleep, wait_s=wait)
    got = m.ensure("user:" + db.new_account(), "site")
    if ready_at is None:
        assert (got.state, got.reason) == ("preparing", "timeout")
    else:
        assert got.ready and drv.health(got.url, got.token)["ok"]
    assert probes == list(range((ready_at if ready_at is not None else wait) + 1))
    assert [op for op, _ in drv.calls] == ["create", "status", "start"] + ["status"] * (statuses - 1)


@pytest.mark.parametrize(("stale_reply_at", "wait", "detected_at"), [(2, 25, 2), (None, 25, 5), (None, 3, 3)])
def test_settle_detects_gone_before_ready_periodically_and_at_deadline(db, stale_reply_at, wait, detected_at):
    drv, clock = FakeDriver(), Clock()
    start = clock()

    def health(url, token):
        elapsed = clock() - start
        if elapsed == 1:
            drv.vanish("m0001")
        if elapsed == stale_reply_at:  # an old successful health response must not revive the machine
            return {"ok": True, "ready": True, "network": "isolated", "sessions": "separated"}
        return None

    m = Manager(db, drv, SECRET, health=health, clock=clock, sleep=clock.sleep, wait_s=wait)
    owner = "user:" + db.new_account()
    got = m.ensure(owner, "site")
    assert (got.state, got.reason, got.url, got.token) == ("unavailable", "provider", None, None)
    assert clock() - start == detected_at and m.peek(owner, "site").state == "unavailable"


def test_settle_rechecks_health_if_provider_changes_url_during_startup(db):
    drv, clock, probes = FakeDriver(), Clock(), []
    new_url = "https://new.machines.invalid"

    def health(url, token):
        probes.append(url)
        if len(probes) == 2:
            answer = drv.health(url, token)
            drv.machines["m0001"]["url"] = new_url
            return answer  # the previous address was serving, the current one is not
        return None

    m = Manager(db, drv, SECRET, health=health, clock=clock, sleep=clock.sleep, wait_s=2)
    got = m.ensure("user:" + db.new_account(), "site")
    assert probes[0] == probes[1] != new_url and probes[2:] == [new_url, new_url]
    assert (got.state, got.reason, got.url, got.token) == ("preparing", "timeout", None, None)


def test_ensure_creates_one_machine_with_its_own_token():
    m, drv, db, alice = rig(boot_polls=3)
    got = m.ensure(alice, "proj-1", atelier())
    assert got.ready and got.url.startswith("https://") and got.packages and got.state == "ready"
    spec = drv.machines["m0001"]["spec"]
    assert spec.env["RUNNER_TOKEN"] == got.token and spec.env["RUNNER_PACKAGES"] == "pypi,npm"
    assert spec.label.startswith("bird-") and alice.split(":")[1] not in spec.label and "proj-1" not in spec.label
    assert drv.health(got.url, got.token)["ok"] and drv.health(got.url, "another-token") is None
    again = m.ensure(alice, "proj-1", atelier())
    assert (again.url, again.token) == (got.url, got.token) and creates(drv) == 1
    # the row holds no token, and neither answer shows one
    row = db.call("machine_get", alice.split(":")[1], {"ws": lifecycle.workspace_key(SECRET, alice.split(":")[1], "proj-1")})
    assert got.token not in json.dumps(row) and got.token not in repr(got) and got.token not in repr(spec)
    assert got.idle_at == pytest.approx(db.now() + 30 * 60, abs=5)


def test_two_accounts_two_projects_never_share_a_machine_or_a_token():
    m, drv, db, alice = rig(cap=3)
    bob = f"user:{db.new_account()}"
    a1, a2, b1 = m.ensure(alice, "p1", atelier()), m.ensure(alice, "p2", atelier()), m.ensure(bob, "p1", atelier())
    assert len({a1.url, a2.url, b1.url}) == 3 and len({a1.token, a2.token, b1.token}) == 3
    assert drv.health(a1.url, b1.token) is None and drv.health(b1.url, a2.token) is None
    acct = alice.split(":")[1]
    assert lifecycle.workspace_key(SECRET, acct, "p1") != lifecycle.workspace_key(b"other" * 8, acct, "p1")
    assert lifecycle.workspace_key(SECRET, "ab", "c") != lifecycle.workspace_key(SECRET, "a", "bc")
    with pytest.raises(ValueError):
        lifecycle.workspace_key(SECRET, "", "p1")
    with pytest.raises(ValueError):
        lifecycle.machine_token(b"", WS, "1" * 32)


def test_a_slow_boot_does_not_hang_the_turn_and_is_found_by_the_next_call():
    m, drv, db, alice = rig(boot_polls=40, wait_s=5)
    first = m.ensure(alice, "p", atelier())
    assert (first.state, first.reason, first.ready) == ("preparing", "timeout", False)
    second = m.ensure(alice, "p", atelier())  # the double ensure: it follows the same machine, it does not make another
    assert second.state == "preparing" and creates(drv) == 1
    third = m.ensure(alice, "p", atelier(), wait_s=60)
    assert third.ready and creates(drv) == 1 and len(drv.machines) == 1


def test_two_requests_at_once_make_one_machine():
    db, drv = Mem(), FakeDriver()
    alice = f"user:{db.new_account()}"
    acct = alice.split(":")[1]
    ws = lifecycle.workspace_key(SECRET, acct, "p")
    # request A has claimed and is creating; request B arrives before A recorded its machine
    db.call("machine_claim", acct, {"ws": ws, "nonce": "1" * 32, "policy": policy.fingerprint(atelier())})
    b = Manager(db, drv, SECRET, health=drv.health, clock=db.now, sleep=db.now.sleep, wait_s=3)
    got = b.ensure(alice, "p", atelier())
    assert (got.state, creates(drv)) == ("preparing", 0)
    # A's claim is lost (its process died): after the stale delay B takes over, with a new token
    db.shift(181)
    got = b.ensure(alice, "p", atelier())
    assert got.ready and creates(drv) == 1 and got.token != lifecycle.machine_token(SECRET, ws, "1" * 32)


def test_creation_failures_back_off_then_recover():
    m, drv, db, alice = rig()
    drv.fail_create = 3
    waits = []
    for _ in range(3):
        got = m.ensure(alice, "p", atelier())
        assert (got.state, got.reason) == ("unavailable", "provider")
        assert m.ensure(alice, "p", atelier()).reason == "backoff"  # no hammering: the provider is not asked again
        row = db.call("machine_list", alice.split(":")[1], {})["machines"][0]
        waits.append(round(row["retry_at"] - db.now()))
        db.shift(waits[-1] + 1)
    assert waits == [30, 60, 120] and creates(drv) == 3
    got = m.ensure(alice, "p", atelier())
    assert got.ready and db.call("machine_list", alice.split(":")[1], {})["machines"][0]["failures"] == 0


def test_caps_per_account_fleet_and_provider():
    m, drv, db, alice = rig(cap=2, fleet_cap=3)
    assert m.ensure(alice, "p1", atelier()).ready and m.ensure(alice, "p2", atelier()).ready
    full = m.ensure(alice, "p3", atelier())
    assert (full.state, full.reason, creates(drv)) == ("queued", "cap", 2)
    assert m.sleep(alice, "p1") and m.ensure(alice, "p3", atelier()).ready  # putting one away frees the place
    bob, carol = f"user:{db.new_account()}", f"user:{db.new_account()}"
    assert m.ensure(bob, "p", atelier()).ready
    assert (m.ensure(carol, "p", atelier()).state, m.ensure(carol, "p", atelier()).reason) == ("queued", "fleet")
    m2, drv2, _, dave = rig(quota=0)  # the provider's own limit says no
    got = m2.ensure(dave, "p", atelier())
    assert (got.state, got.reason) == ("queued", "fleet")


def test_a_machine_the_provider_put_away_is_rebuilt_with_a_new_token():
    m, drv, db, alice = rig()
    first = m.ensure(alice, "p", atelier())
    drv.vanish("m0001")  # the provider's idle timeout
    db.shift(60)
    second = m.ensure(alice, "p", atelier())
    assert second.ready and second.url != first.url and second.token != first.token and creates(drv) == 2
    assert ("destroy", "m0001") in drv.calls  # the old one is asked gone, in case it was only deaf


def test_a_changed_policy_means_a_new_machine():
    m, drv, db, alice = rig()
    m.ensure(alice, "p", atelier(network="none"))
    assert drv.machines["m0001"]["spec"].env["RUNNER_PACKAGES"] == ""
    got = m.ensure(alice, "p", atelier(network="packages"))
    assert got.ready and got.packages and list(drv.machines) == ["m0002"]
    assert m.ensure(alice, "p", atelier(network="packages", name="Renommé")).url == got.url and creates(drv) == 2


def test_sleep_destroy_and_peek():
    m, drv, db, alice = rig()
    assert m.peek(alice, "p").state == "none" and creates(drv) == 0  # looking creates nothing
    m.ensure(alice, "p", atelier())
    assert m.peek(alice, "p").ready and m.registry().target(alice, "p") == (m.peek(alice, "p").url, m.peek(alice, "p").token)
    assert m.sleep(alice, "p") and drv.machines == {}
    assert m.peek(alice, "p").state == "stored" and m.registry().target(alice, "p") is None
    assert m.ensure(alice, "p", atelier()).ready and creates(drv) == 2  # reopens at the next command
    assert m.destroy(alice, "p") and drv.machines == {} and m.peek(alice, "p").state == "none"
    assert m.destroy(alice, "p") and m.sleep(alice, "never") is False
    m.ensure(alice, "p1", atelier()), m.ensure(alice, "p2", atelier())
    assert m.destroy_account(alice) == 2 and drv.machines == {} and db.machines == {}


def test_the_idle_timeout_puts_machines_away_and_use_keeps_them():
    m, drv, db, alice = rig(idle_min=30, keepalive_s=600)
    bob = f"user:{db.new_account()}"
    m.ensure(alice, "p", atelier()), m.ensure(bob, "p", atelier())
    for _ in range(4):  # alice works for 40 minutes, bob left
        db.shift(600)
        assert m.ensure(alice, "p", atelier()).ready
    assert [c for c in drv.calls if c[0] == "keepalive"] == [("keepalive", "m0001")] * 4
    assert m.reap() == 1 and list(drv.machines) == ["m0001"] and m.peek(bob, "p").state == "stored"
    db.shift(1801)
    assert m.reap() == 1 and drv.machines == {} and m.reap() == 0


def test_a_runner_that_answers_but_does_not_isolate_is_never_ready():
    # what the first machine on Railway did: /healthz 200, « REFUSING: no network isolation ». And a runner whose
    # network is open must not serve either: the turn falls back to « Calcul »
    for answer in ({"ok": True, "ready": False, "network": "open", "sessions": "shared"},
                   {"ok": True, "ready": True, "network": "open", "sessions": "separated"},
                   {"ok": True, "ready": True, "network": "isolated", "sessions": "shared"},
                   {"ok": True}):  # fmt: skip
        assert not lifecycle.serving(answer)
        m, drv, db, alice = rig(health=lambda url, token, a=answer: a, wait_s=3)
        got = m.ensure(alice, "p", atelier())
        assert (got.state, got.ready, got.url, got.token) == ("preparing", False, None, None)
        res = resolver.resolve(SimpleNamespace(runner_url="https://calcul.invalid", runner_token="t" * 32), owner=alice,
                               project_key="p", policy=atelier(), manager=m, wait_s=1)  # fmt: skip
        assert (res.level, res.url, res.packages) == ("calcul", "https://calcul.invalid", False)
    assert lifecycle.serving({"ok": True, "ready": True, "network": "isolated", "sessions": "separated"})


def test_a_machine_created_but_not_recorded_is_destroyed():
    m, drv, db, alice = rig()
    real = db.call

    def call(op, owner, args):
        if op == "machine_update":
            raise store.StoreError("store_down")
        return real(op, owner, args)

    db.call = call
    got = m.ensure(alice, "p", atelier())
    assert (got.state, got.reason) == ("unavailable", "store")
    assert creates(drv) == 1 and drv.machines == {} and ("destroy", "m0001") in drv.calls


def test_a_full_cap_first_puts_away_what_is_idle():
    # no scheduled reaper: the rows of machines the provider took long ago must not hold the cap for ever
    m, drv, db, alice = rig(cap=2, fleet_cap=3, idle_min=30)
    assert m.ensure(alice, "p1", atelier()).ready and m.ensure(alice, "p2", atelier()).ready
    assert m.ensure(alice, "p3", atelier()).reason == "cap"  # both in use: nothing to put away
    db.shift(1801)
    drv.vanish("m0001")  # the provider's own idle timeout took one; the other is still there
    assert m.ensure(alice, "p3", atelier()).ready
    assert list(drv.machines) == ["m0003"] and m.peek(alice, "p1").state == "stored" == m.peek(alice, "p2").state
    bob, carol = f"user:{db.new_account()}", f"user:{db.new_account()}"
    assert m.ensure(bob, "p", atelier()).ready and m.ensure(bob, "q", atelier()).ready
    assert m.ensure(carol, "p", atelier()).reason == "fleet"
    db.shift(1801)
    assert m.ensure(carol, "p", atelier()).ready and list(drv.machines) == ["m0006"]


def test_a_refused_destroy_of_a_machine_already_gone_still_puts_the_row_away():
    m, drv, db, alice = rig()
    m.ensure(alice, "p", atelier())
    drv.vanish("m0001")

    def refuse(machine_id):
        raise lifecycle.DriverError("refused", "unknown")

    drv.destroy = refuse
    assert m.sleep(alice, "p") and m.peek(alice, "p").state == "stored"


def test_a_provider_that_will_not_destroy_leaves_the_row_honest():
    m, drv, db, alice = rig()
    m.ensure(alice, "p", atelier())

    def refuse(machine_id):
        raise lifecycle.DriverError("down")

    drv.destroy = refuse
    assert m.sleep(alice, "p") is False and m.peek(alice, "p").ready  # still alive: the row keeps saying so
    assert m.destroy(alice, "p") is False and db.machines


def test_no_account_no_atelier_no_machine():
    m, drv, db, alice = rig()
    for owner, key in [("anon:0123456789abcdef", "p"), ("", "p"), (alice, "")]:
        assert m.ensure(owner, key, atelier()).state == "none" and m.peek(owner, key).state == "none"
    assert m.ensure(alice, "p", policy.BUILTIN["calcul"]).reason == "not_atelier" and creates(drv) == 0


def test_the_store_being_away_is_a_state_never_an_exception():
    m, drv, db, alice = rig()
    m.ensure(alice, "p", atelier())
    db.down = True
    assert (m.ensure(alice, "p", atelier()).state, m.peek(alice, "p").state) == ("unavailable", "unavailable")
    assert m.sleep(alice, "p") is False and m.destroy(alice, "p") is False and m.reap() == 0


def test_a_machine_that_fails_at_the_provider_is_cleaned_up():
    class Failing(FakeDriver):
        def status(self, machine_id, _count=True):
            info = super().status(machine_id, _count)
            return lifecycle.MachineInfo(info.id, lifecycle.FAILED) if _count else info

    drv = Failing()
    m, _, db, alice = rig(driver=drv)
    got = m.ensure(alice, "p", atelier())
    assert (got.state, got.reason) == ("unavailable", "provider") and drv.machines == {}


def test_nothing_logs_a_token(caplog):
    caplog.set_level(logging.DEBUG)
    m, drv, db, alice = rig()
    got = m.ensure(alice, "p", atelier())
    text = caplog.text + repr(m) + repr(got) + repr(drv.machines["m0001"]["spec"]) + json.dumps(db.machines[next(iter(db.machines))])
    assert got.token and got.token not in text and SECRET.decode() not in text


# ================================================================== the resolver


def test_calcul_is_todays_shared_runner():
    r = resolver.resolve(CFG)
    assert (r.level, r.asked, r.url, r.token, r.token_var, r.fallback) == (
        "calcul", "calcul", CFG.runner_url, CFG.runner_token, "BIRD_RUNNER_TOKEN", "")
    assert r.refusal is None and not r.packages and r.configured
    t = r.target()
    assert t == route.runner_for(CFG) and r.routed(CFG).runner_url == CFG.runner_url
    assert CFG.runner_token not in repr(r) and CFG.runner_token not in repr(r.routed(CFG))
    assert resolver.resolve(SimpleNamespace()).configured is False  # no runner at all: said, not raised


def test_atelier_serves_when_it_is_ready():
    m, drv, db, alice = rig()
    pol = atelier(variables=(("NODE_ENV", "production"),))
    r = resolver.resolve(CFG, owner=alice, project_key="p", policy=pol, manager=m)
    assert (r.level, r.asked, r.fallback, r.token_var, r.packages) == ("atelier", "atelier", "", "RUNNER_TOKEN", True)
    assert r.url != CFG.runner_url and r.token != CFG.runner_token and r.token not in repr(r)
    assert r.env == {"NODE_ENV": "production"}
    t = r.target()
    assert (t.env, t.asked, t.fallback, t.net, t.url) == ("atelier", "atelier", "", "packages", r.url)
    assert r.routed(CFG).runner_token == r.token


def test_every_way_the_atelier_can_be_missing_falls_back_to_calcul():
    m, drv, db, alice = rig(boot_polls=99, wait_s=2)
    pol = atelier()

    def check(want_fallback, **kw):
        r = resolver.resolve(CFG, **{"owner": alice, "project_key": "p", "policy": pol, **kw})
        assert (r.level, r.asked, r.url, r.token, r.token_var, r.packages) == (
            "calcul", "atelier", CFG.runner_url, CFG.runner_token, "BIRD_RUNNER_TOKEN", False), kw
        assert r.fallback == want_fallback and r.target().net == "none" and r.target().env == "calcul"
        return r

    check("atelier_off")  # the fleet is not configured
    check("atelier_off", manager=m, atelier_open=False)  # not open to this account
    check("not_account", manager=m, owner="anon:0123456789abcdef")
    check("not_account", manager=m, project_key="")
    assert check("atelier_preparing", manager=m).state == "preparing"
    drv.fail_create = 1
    assert check("atelier_unavailable", manager=m, project_key="p2").state == "unavailable"
    full, fdrv, fdb, bob = rig(cap=1)
    full.ensure(bob, "p1", atelier())
    assert check("atelier_queued", manager=full, owner=bob, project_key="p2").state == "queued"
    fdb.down = True
    check("atelier_unavailable", manager=full, owner=bob, project_key="p1")

    class Broken:
        def ensure(self, *a, **k):
            raise RuntimeError("boom")

    check("atelier_unavailable", manager=Broken())
    # a read-only call never prepares a machine
    idle, idrv, _, carol = rig()
    check("atelier_unavailable", manager=idle, owner=carol, create=False)
    assert creates(idrv) == 0


@pytest.mark.parametrize("command,kind,want", [
    ("pip install flask", "shell", ("pip",)), ("python3 -m pip install -U requests", "shell", ("pip",)),
    ("cd app && npm ci && npm run build", "shell", ("npm",)), ("npx create-vite@latest site", "shell", ("npm",)),
    ("pnpm add three; pip3 install numpy", "shell", ("npm", "pip")), ("uv pip install pandas", "shell", ("pip",)),
    ("sudo apt-get install -y ffmpeg", "shell", ("apt",)), ("timeout 60 /usr/bin/pip install x", "shell", ("pip",)),
    ("PIP_NO_CACHE=1 pip install x", "shell", ("pip",)), ("yarn add react | tee log", "shell", ("npm",)),
    ("npm run build", "shell", ()), ("npm test", "shell", ()), ("pip list", "shell", ()), ("pip --version", "shell", ()),
    ("echo 'pip install flask'", "shell", ()), ("python app.py", "shell", ()), ("grep -r 'npm install' README.md", "shell", ()),
    ("", "shell", ()), ("print('pip install x')", "python", ()), ("!pip install seaborn\nimport seaborn", "python", ("pip",)),
    ("%pip install polars", "python", ("pip",)), ("import pip", "python", ()),
])  # fmt: skip
def test_install_request_reads_the_command_not_the_words_around_it(command, kind, want):
    assert resolver.install_request(command, kind) == want


def test_an_install_on_calcul_is_refused_clearly_and_names_the_atelier():
    alice = f"user:{store.new_account()}"
    needs = resolver.Needs.of_command("pip install flask && npm install")
    r = resolver.resolve(CFG, owner=alice, project_key="p", needs=needs)
    assert r.level == "calcul" and r.refusal.code == "install_needs_atelier" and r.refusal.level == "atelier"
    fr, en = r.refusal.message("fr"), r.refusal.message("en")
    assert "« Atelier »" in fr and "« Calcul »" in fr and "pip, npm" in fr and "sans réseau" in fr
    assert "“Workshop”" in en and "“Compute”" in en and "pip, npm" in en
    out = r.refusal.tool_result("fr")
    assert out == {"ok": False, "error": "install_needs_atelier", "needs_level": "atelier", "managers": ["pip", "npm"],
                   "message": fr, "ran": False}  # fmt: skip
    assert resolver.resolve(CFG, needs=needs).refusal.code == "install_needs_project"  # a visitor, no project
    assert resolver.resolve(CFG, needs=resolver.Needs.of_command("python app.py")).refusal is None


def test_install_refusals_on_the_fallback_and_on_the_atelier_itself():
    m, drv, db, alice = rig()
    needs = resolver.Needs.of_command("npm ci")
    kw = dict(owner=alice, project_key="p", needs=needs)
    assert resolver.resolve(CFG, policy=atelier(), **kw).refusal.code == "install_atelier_unavailable"  # no fleet
    slow, _, _, bob = rig(boot_polls=99, wait_s=1)
    r = resolver.resolve(CFG, policy=atelier(), manager=slow, owner=bob, project_key="p", needs=needs)
    assert r.refusal.code == "install_atelier_preparing" and "en préparation" in r.refusal.message()
    assert resolver.resolve(CFG, policy=atelier(), manager=m, **kw).refusal is None  # ready, packages open: it runs
    closed = resolver.resolve(CFG, policy=atelier(network="none"), manager=m, **kw)
    assert closed.level == "atelier" and closed.refusal.code == "install_needs_consent"
    system = resolver.resolve(CFG, policy=atelier(), manager=m, owner=alice, project_key="p",
                              needs=resolver.Needs.of_command("apt-get install -y ffmpeg && pip install x"))  # fmt: skip
    assert system.refusal.code == "install_system" and system.refusal.what == ("apt",)
    for code in resolver.REFUSAL_CODES:  # every sentence exists in both languages and names the level
        ref = resolver.Refusal(code, ("pip",))
        assert "Atelier" in ref.message("fr") and "Workshop" in ref.message("en") and "{" not in ref.message("fr")


def test_refusals_never_say_where_or_on_what_it_runs():
    words = ("railway", "sandbox", "vm ", "gpu", "serveur", "server", "docker", "conteneur", "container", "région",
             "region", "mémoire", "memory", "vercel", "supabase")  # fmt: skip
    for code in resolver.REFUSAL_CODES:
        for lang in ("fr", "en"):
            text = resolver.Refusal(code, ("pip",)).message(lang).lower()
            assert not [w for w in words if w in text], (code, lang)
    for note in facts.NOTES.values():
        for text in note.values():
            assert not [w for w in words if w in text.lower()]


# ================================================================== what the Session panel is told


def test_session_facts_of_a_policy_and_of_a_turn():
    m, drv, db, alice = rig()
    pol = atelier(network="hosts", hosts=("api.example.com", "cdn.example.com"),
                  variables=(("NODE_ENV", "production"), ("APP_LANG", "fr")), setup="npm ci")  # fmt: skip
    saved = facts.session_facts(pol)
    assert (saved["name"], saved["level"], saved["level_name"], saved["kind"]) == ("Site vitrine", "atelier", "Atelier", "dedicated")
    assert saved["network"] == {"level": "hosts", "hosts": ["api.example.com", "cdn.example.com"],
                                "label": "Paquets + 2 sites autorisés",
                                "saved": {"level": "hosts", "hosts": ["api.example.com", "cdn.example.com"]}}  # fmt: skip
    assert saved["variables"] == ["APP_LANG", "NODE_ENV"] and saved["setup"] == {"present": True}
    assert saved["secrets"] == [] and saved["state"] == "none" and saved["packages"] is True
    live = resolver.resolve(CFG, owner=alice, project_key="p", policy=pol, manager=m)
    got = facts.session_facts(live, "en")
    assert (got["serving"], got["serving_name"], got["state"], got["fallback"], got["note"]) == (
        "atelier", "Workshop", "ready", "", "")
    assert got["place"] == "Isolated computer, dedicated to this project"
    assert got["network"]["label"] == "Packages + 2 allowed sites"
    text = json.dumps(got) + json.dumps(saved)
    for hidden in (live.url, live.token, "production", "npm ci", "m0001", "machines.invalid", alice.split(":")[1]):
        assert hidden not in text


def test_session_facts_say_the_fallback_honestly():
    pol = atelier(network="hosts", hosts=("api.example.com",))
    r = resolver.resolve(CFG, owner=f"user:{store.new_account()}", project_key="p", policy=pol)
    got = facts.session_facts(r)
    assert (got["level"], got["serving"], got["serving_name"], got["kind"], got["fallback"]) == (
        "atelier", "calcul", "Calcul", "shared", "atelier_off")
    # what applies to this turn: no network, whatever the saved policy says
    assert got["network"]["level"] == "none" and got["network"]["hosts"] == [] and got["network"]["label"] == "Sans réseau"
    assert got["network"]["saved"]["level"] == "hosts" and got["packages"] is False
    assert "Calcul" in got["note"] and "sans paquets" in got["note"]
    assert "Compute" in facts.session_facts(r, "en")["note"]
    base = facts.session_facts(resolver.resolve(CFG), "en")
    assert (base["name"], base["place"], base["note"]) == ("Compute", "Shared computer, no network", "")
    assert set(facts.NOTES) == set(resolver.FALLBACKS) - {""} | {"atelier_queued_cap", "atelier_queued_fleet"}
    assert facts.network_label("hosts", ["a.example.com"]) == "Paquets + 1 site autorisé"


# ================================================================== the Railway driver (mock transport only)

ENV_ID = "11111111-2222-4333-8444-555555555555"


def railway_rig(answers=None):
    seen = []

    def handle(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content or b"{}")
        seen.append((str(request.url), dict(request.headers), body))
        url = str(request.url)
        if answers and url in answers:
            return answers[url](body)
        if url == railway.GRAPHQL_URL:
            q = body["query"]
            if "sandboxCreate" in q:
                return httpx.Response(200, json={"data": {"sandboxCreate": {"id": "sbx_1", "status": "CREATING"}}})
            if q.startswith("query sandbox"):
                return httpx.Response(200, json={"data": {"sandbox": {"id": "sbx_1", "status": "RUNNING", "domains": [
                    {"port": 8080, "domain": "Bird-abc-8080.up.railway.app"}]}}})  # fmt: skip
            if "sandboxExec" in q:
                return httpx.Response(200, json={"data": {"sandboxExec": {"exitCode": 0, "stdout": "{}", "stderr": "",
                                                                          "timedOut": False, "truncated": False}}})  # fmt: skip
            if "sandboxHeartbeat" in q:
                return httpx.Response(200, json={"data": {"sandboxHeartbeat": {"id": "sbx_1", "status": "RUNNING"}}})
            return httpx.Response(200, json={"data": {"sandboxDestroy": {"id": "sbx_1", "status": "RUNNING"}}})
        if url == railway.SESSIONS_URL:
            return httpx.Response(200, json={"token": "session-token", "baseUrl": "https://gateway.invalid:2226"})
        return httpx.Response(200, json={"exitCode": 0})

    drv = railway.RailwayDriver("rw-project-token", ENV_ID, checkpoint="bird-toolchain-10",
                                client=httpx.Client(transport=httpx.MockTransport(handle)))  # fmt: skip
    return drv, seen


def spec_of(token="machine-token-0123456789"):
    return lifecycle.MachineSpec("bird-abcdef012345", {"PORT": "8080", "RUNNER_TOKEN": token}, idle_min=30, packages=True)


def test_railway_driver_calls_follow_the_confirmed_api():
    drv, seen = railway_rig()
    info = drv.create(spec_of())
    assert (info.id, info.status, info.url) == ("sbx_1", "creating", None)
    url, headers, body = seen[0]
    assert url == "https://backboard.railway.com/graphql/v2" and headers["project-access-token"] == "rw-project-token"
    assert "authorization" not in headers and "sandboxCreate($input: SandboxCreateInput!)" in body["query"]
    assert body["variables"]["input"] == {
        "environmentId": ENV_ID, "publicDomains": [{"port": 8080}], "networkIsolation": "PRIVATE",
        "idleTimeoutMinutes": 30, "resources": {"cpu": 2, "memoryGB": 4.0},
        "variables": {"PORT": "8080", "RUNNER_TOKEN": "machine-token-0123456789"},
        "template": {"name": "bird-toolchain-10"}}  # fmt: skip
    st = drv.status("sbx_1")
    assert (st.status, st.url) == ("running", "https://bird-abc-8080.up.railway.app")
    assert seen[1][2]["variables"] == {"environmentId": ENV_ID, "id": "sbx_1"}
    drv.start("sbx_1", spec_of())
    x_url, x_headers, x_body = seen[2]
    assert x_url == railway.GRAPHQL_URL and x_headers["project-access-token"] == "rw-project-token"
    assert "sandboxExec(" in x_body["query"] and x_body["variables"]["command"] == "/opt/bird-atelier/start.sh"
    assert "machine-token" not in json.dumps(x_body)  # the command carries no value
    drv.keepalive("sbx_1")
    assert "sandboxHeartbeat(" in seen[3][2]["query"] and seen[3][2]["variables"] == {"environmentId": ENV_ID, "id": "sbx_1"}
    drv.destroy("sbx_1")
    assert "sandboxDestroy" in seen[4][2]["query"] and seen[4][2]["variables"] == {"environmentId": ENV_ID, "id": "sbx_1"}
    assert "rw-project-token" not in repr(drv)


def test_railway_driver_refuses_birds_own_project_and_bad_configuration():
    prod = "0c2a498d-677a-498d-93d7-e459188f64b7"
    with pytest.raises(lifecycle.DriverError) as e:
        railway.RailwayDriver("t", prod)
    assert e.value.code == "protected"
    with pytest.raises(lifecycle.DriverError):
        railway.RailwayDriver("t", ENV_ID, project_id=prod)
    for token, env in [("", ENV_ID), ("t", "production"), ("t", "")]:
        with pytest.raises(ValueError):
            railway.RailwayDriver(token, env)
    assert railway.RailwayDriver.from_env({}) is None
    assert railway.RailwayDriver.from_env({railway.TOKEN_VAR: "t"}) is None
    # no golden checkpoint: a bare machine never serves, so the fleet is not configured
    assert railway.RailwayDriver.from_env({railway.TOKEN_VAR: "t", railway.ENVIRONMENT_VAR: ENV_ID}) is None
    got = railway.RailwayDriver.from_env({railway.TOKEN_VAR: "t", railway.ENVIRONMENT_VAR: ENV_ID.upper(),
                                          railway.CHECKPOINT_VAR: "bird-runner-v10-x"})  # fmt: skip
    assert got.environment_id == ENV_ID and got.checkpoint == "bird-runner-v10-x"
    with pytest.raises(lifecycle.DriverError):
        railway.RailwayDriver.from_env({railway.TOKEN_VAR: "t", railway.ENVIRONMENT_VAR: prod})


def test_railway_driver_errors_are_codes_and_never_carry_a_token():
    def gql(payload, status=200):
        return {railway.GRAPHQL_URL: lambda body: httpx.Response(status, json=payload)}

    token = "machine-token-0123456789"
    echo = {"errors": [{"message": f'Variable "$input" got invalid value {{"env": {{"RUNNER_TOKEN": "{token}"}}}}'}]}
    for answers, code in [(gql(echo), "refused"), (gql({"errors": [{"message": "Sandbox limit reached"}]}), "quota"),
                          (gql({}, 502), "down"), (gql({}, 401), "refused"), (gql({}, 429), "quota"),
                          (gql({"data": {"sandboxCreate": {}}}), "bad_answer")]:  # fmt: skip
        drv, _ = railway_rig(answers)
        with pytest.raises(lifecycle.DriverError) as e:
            drv.create(spec_of(token))
        assert e.value.code == code and token not in str(e.value) and "rw-project-token" not in str(e.value)

    def boom(request):
        raise httpx.ConnectError("https://backboard.railway.com rw-project-token", request=request)

    drv = railway.RailwayDriver("rw-project-token", ENV_ID, client=httpx.Client(transport=httpx.MockTransport(boom)))
    with pytest.raises(lifecycle.DriverError) as e:
        drv.status("sbx_1")
    assert e.value.code == "down" and "rw-project-token" not in str(e.value)
    gone, _ = railway_rig(gql({"errors": [{"message": "Sandbox not found"}]}))
    assert gone.status("sbx_9").status == "gone"
    gone.destroy("sbx_9")  # already gone: a success
    odd, _ = railway_rig(gql({"data": {"sandbox": {"id": "sbx_1", "status": "RUNNING", "domains": [{"domain": "evil.example.com/x?y"}]}}}))
    assert odd.status("sbx_1").url is None  # an answer never supplies a path
    bad_session, _ = railway_rig({railway.SESSIONS_URL: lambda body: httpx.Response(200, json={"token": "t", "baseUrl": "http://x"})})
    bad_session.exec_via = "http"
    with pytest.raises(lifecycle.DriverError):
        bad_session.exec("sbx_1", "true")
    failed, _ = railway_rig(gql({"data": {"sandboxExec": {"exitCode": 1, "stdout": "runner-not-ready", "stderr": ""}}}))
    with pytest.raises(lifecycle.DriverError) as e:
        failed.start("sbx_1", spec_of())
    assert e.value.code == "refused" and "runner-not-ready" in str(e.value)


def test_the_manager_drives_the_railway_driver_end_to_end_on_the_mock():
    drv, seen = railway_rig()
    db = Mem()
    alice = f"user:{db.new_account()}"
    m = Manager(db, drv, SECRET, clock=db.now, sleep=db.now.sleep,
                health=lambda url, token: ({"ok": True, "ready": True, "network": "isolated", "sessions": "separated"}
                                           if url == "https://bird-abc-8080.up.railway.app" else None))  # fmt: skip
    got = m.ensure(alice, "p", atelier())
    assert got.ready and got.url == "https://bird-abc-8080.up.railway.app"
    sent = seen[0][2]["variables"]["input"]["variables"]
    assert sent["RUNNER_TOKEN"] == got.token and sent["RUNNER_PACKAGES"] == "pypi,npm" and sent["PORT"] == "8080"
    assert not [k for k in sent if k.startswith("BIRD_") or "SUPABASE" in k or "RAILWAY" in k]  # no secret of Bird's


# ================================================================== assembling, the migration, the document


def test_build_returns_none_until_everything_is_there():
    s = SimpleNamespace(signing_secret=SECRET, supabase_url=None, supabase_secret_key=None)
    drv, db = FakeDriver(), Mem()
    assert workshop.build(s, env={}, driver=drv, db=db) is None  # the switch is at 0 by default
    assert workshop.build(s, env={"BIRD_ATELIER": "owner"}, driver=drv) is None  # no database
    assert workshop.build(s, env={"BIRD_ATELIER": "1"}, db=db) is None  # no fleet configured
    assert workshop.build(SimpleNamespace(signing_secret=None), env={"BIRD_ATELIER": "1"}, driver=drv, db=db) is None
    assert workshop.build(s, env={"BIRD_ATELIER": "1", railway.TOKEN_VAR: "t", railway.ENVIRONMENT_VAR:
                                  "0c2a498d-677a-498d-93d7-e459188f64b7"}, db=db) is None  # never Bird's own project
    m = workshop.build(s, env={"BIRD_ATELIER": "owner", "BIRD_ATELIER_CAP": "3", "BIRD_ATELIER_IDLE_MIN": "500",
                               "BIRD_ATELIER_FLEET_CAP": "x"}, driver=drv, db=db)  # fmt: skip
    assert (m.cap, m.idle_min, m.fleet_cap) == (3, 120, 40) and m.runner_env["RUNNER_NETWORK"] == "off"


def test_migration_is_private_and_for_the_service_role_only():
    sql = (ROOT / "deploy/supabase/migrations/0022_environments.sql").read_text(encoding="utf-8")
    for table in ("environments", "environment_machines"):
        assert f"alter table bird.{table} enable row level security" in sql
        assert f"revoke all on bird.{table} from public, anon, authenticated" in sql
        assert "references auth.users (id) on delete cascade" in sql
    assert "create policy" not in sql.lower()
    assert sql.count("security definer") == 1 and sql.count("set search_path = ''") == 2
    assert "revoke all on function public.bird_environments(text, uuid, jsonb) from public, anon, authenticated" in sql
    assert "grant execute on function public.bird_environments(text, uuid, jsonb) to service_role" in sql
    assert "to anon" not in sql and "to authenticated" not in sql
    assert "check (level = 'atelier' or (network = 'none' and setup = ''))" in sql  # the hard gate, in the table too
    assert ">= 20" in sql and policy.MAX_POLICIES == store.MAX_POLICIES == 20
    pool = (ROOT / "deploy/supabase/migrations/0023_environment_pool.sql").read_text(encoding="utf-8")
    for op in store.OPS:
        assert f"'{op}'" in pool, op  # 0023 re-creates the one function in full
        assert f"'{op}'" in sql or op in store.POOL_OPS, op
    assert pool.count("security definer") == 1 and "alter table bird.environment_pool enable row level security" in pool
    assert "revoke all on bird.environment_pool from public, anon, authenticated" in pool and "create policy" not in pool
    assert "grant execute on function public.bird_environments(text, uuid, jsonb) to service_role" in pool
    assert "to anon" not in pool and "to authenticated" not in pool
    code = "\n".join(ln.split("--")[0] for ln in (sql + pool).lower().splitlines())  # the statements, no comments
    for column in ("token", "secret", "password", "sealed"):  # no secret is stored
        assert column not in code, column


def test_the_document_lists_every_setting_code_and_level():
    text = (ROOT / "docs/ENVIRONMENTS-POLICY.md").read_text(encoding="utf-8")
    for name in workshop.SETTINGS:
        assert f"`{name}`" in text, name
    for code in resolver.REFUSAL_CODES + tuple(f for f in resolver.FALLBACKS if f):
        assert f"`{code}`" in text, code
    assert "« Calcul »" in text and "« Atelier »" in text and "0022_environments.sql" in text
