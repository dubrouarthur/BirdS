"""Member exceptions through the actual admin API and optional private BIRD_TEST_PG."""
import json
import os
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from birds.web import accounts, cloud_pricing, workspace_access
from tests.test_accounts import EMAIL, MSG, FakeSupabase, make, sign_in
from tests.test_admin import CODE, WRITE, signed
from tests.test_cloud_usage_sql import published  # noqa: F401
from tests.test_subscriptions_sql import DEFAULTS, SERVICE, sql

pg = pytest.mark.skipif(not os.getenv("BIRD_TEST_PG"), reason="requires disposable PostgreSQL")
PLAN = dict(id="pro", name="Premium", price_cents=1790, tier="pro", messages=120, agent=10,
            access={"sandbox": True, "sandbox_limit": 6})
BASE = dict(plan_id="pro", version=0, overrides={"models": ["ext-demo"], "sandbox": False})


class Store(FakeSupabase):
    def account_access(self, body):
        if body["op"] not in ("read", "save"):
            return super().account_access(body)
        self.last = body
        entry = dict(ok=True, plan=PLAN, version=int(body["op"] == "save"),
                     models=[dict(id="ext-demo", label="Demo", min_plan="max", enabled=True,
                                  remote_model="hidden", token="hidden")],
                     overrides=body["p"].get("overrides", {}), hidden="hidden")
        return httpx.Response(200, json=getattr(self, "forced", entry))


def test_admin_only_strict_defaults_and_replacement():
    db = Store(fixed_code="123456")
    app, _ = make(db, admin_code=CODE, accounts=True)
    path = "/api/admin/users/" + db.add_user(EMAIL) + "/access"
    with TestClient(app) as c:
        assert sign_in(c).status_code == 200
        assert c.get(path).status_code == c.post(path, headers=WRITE, json=BASE).status_code == 401
        signed(c)
        assert c.post(path, json=BASE).status_code == 403
        assert c.post(path, json=BASE, headers={**WRITE, "Origin": "https://other.invalid"}).status_code == 403
        for bad in ({"sandbox": None}, {"sandbox_limit": 0}, {"sandbox_limit": 11},
                    {"daily_agent": -1}, {"models": ["bird35"]}, {"models": ["ext-a"]*2},
                    {"agent": "false"}, {"admin": True}, {"images": 1001}, {"max_reflexion": "unlimited"}):
            assert c.post(path, json={**BASE, "overrides": bad}, headers=WRITE).status_code == 422
        assert not hasattr(db, "last")
        initial = c.get(path).json()
        assert initial["overrides"] == {} and initial["effective"]["sandbox_limit"] == 6
        assert initial["models"] == [{"id": "ext-demo", "label": "Demo", "included": False}]
        saved = c.post(path, json=BASE, headers=WRITE)
        assert "hidden" not in saved.text and saved.status_code == 200
        assert db.last["p"]["overrides"] == BASE["overrides"]
        assert saved.json()["effective"]["models"] == ["ext-demo"]
        assert saved.json()["effective"]["sandbox_limit"] is None
        db.forced = {"ok": False, "code": "conflict"}
        assert c.post(path, json=BASE, headers=WRITE).status_code == 409
        db.forced = dict(ok=True, version=1, plan=PLAN, models=[], overrides={})
        assert c.post(path, json=BASE, headers=WRITE).status_code == 503


def query(op, **params):
    return json.loads(sql(SERVICE + "select public.bird_account_access(:'op', :'body'::jsonb);",
                          op=op, body=json.dumps(params)))


@pg
def test_sql_obeys_version_lock_daily_caps_and_revocation(published):  # noqa: F811
    one, two = str(uuid4()), str(uuid4())
    sql("insert into auth.users(id) values(:'one'),(:'two'); insert into bird.profiles(id,tier) values(:'one','pro');",
        one=one, two=two)
    try:
        for role in ("anon", "authenticated", "service_role"):
            flags = sql("select has_function_privilege(:'role','public.bird_account_access(text,jsonb)','execute'),"
                        "has_table_privilege(:'role','bird.account_access','select,update');", role=role)
            assert flags == ("t|f" if role == "service_role" else "f|f")
        assert query("read", uid=str(uuid4()), defaults=DEFAULTS)["code"] == "not_found"
        args = dict(uid=one, version=0, defaults=DEFAULTS, plan_id="pro")
        for bad in ({"sandbox_limit": 11}, {"models": ["ext-none"]}, {"files": "false"},
                    {"models": ["ext-demo", "ext-demo"]}, {"admin": True}):
            assert query("save", **args, overrides=bad)["code"] == "invalid"
        for bad in ({"sandbox": True}, {"images": 2}):
            assert query("save", **{**args, "uid": two, "plan_id": "free"}, overrides=bad)["code"] == "invalid"
        overrides = dict(sandbox=True, sandbox_limit=3, models=["ext-demo"], daily_messages=2, daily_agent=1)
        with ThreadPoolExecutor(4) as pool:
            writes = list(pool.map(lambda _: query("save", **args, overrides=overrides), range(4)))
            assert sum(r["ok"] for r in writes) == 1
            assert sum(r.get("code") == "conflict" for r in writes) == 3
            daily = dict(uid=one, defaults=DEFAULTS, d="2026-12-15")
            charges = list(pool.map(lambda _: query("usage", **daily, dm=1, da=0), range(4)))
            assert sum(r["ok"] for r in charges) == 2
        snapshot = query("usage", **daily, dm=-1, da=0)
        assert snapshot["m"] == 1
        grant = workspace_access.from_quota(SimpleNamespace(id=one), accounts._usage_state(daily["d"], snapshot))
        assert grant.required and grant.limit == 3
        assert query("usage", **daily, dm=1, da=1)["ok"]
        assert query("usage", **daily, dm=0, da=1)["scope"] == "agent"
        assert query("history", uid=one, defaults=DEFAULTS, day=daily["d"])["plan"]["messages"] == 2
        offer = cloud_pricing.account_offer(lambda _, a: query("offer", **a["p"]), one)
        assert set(offer["rates"]) == {"bird35", "ext-demo"}
        assert query("read", uid=two, defaults=DEFAULTS)["overrides"] == {}
        sql("update bird.profiles set tier='free' where id=:'one'; update bird.profiles set tier='pro' where id=:'one';", one=one)
        assert query("read", uid=one, defaults=DEFAULTS)["overrides"] == {}
        assert query("save", **{**args, "version": 1}, overrides=overrides)["code"] == "conflict"
    finally:
        sql("delete from auth.users where id in (:'one',:'two');", one=one, two=two)


@pg
def test_sql_admin_to_chat_and_member():
    class PG(FakeSupabase):
        def account_access(self, body):
            return httpx.Response(200, json=query(body["op"], **body["p"]))

    db = PG(fixed_code="123456")
    app, _ = make(db, admin_code=CODE, accounts=True)
    uid = db.add_user(EMAIL)
    path = f"/api/admin/users/{uid}/access"
    sql("insert into auth.users(id) values(:'uid');insert into bird.profiles(id,tier) values(:'uid','pro');", uid=uid)
    try:
        with TestClient(app) as c:
            signed(c)
            assert sign_in(c).status_code == 200
            assert c.get(path).json()["effective"]["sandbox_limit"] == 4
            save = {**BASE, "overrides": {"agent": False, "sandbox": False, "files": False}}
            assert c.post(path, headers=WRITE, json=save).status_code == 200
            assert c.post("/api/chat", json={**MSG, "agent": "on"}).status_code == 403
            assert not c.get("/api/account/usage").json()["plan"]["access"]["sandbox"]
            assert c.post(path, headers=WRITE, json={**BASE, "overrides": {}, "version": 1}).status_code == 200
            assert c.post("/api/chat", json={**MSG, "agent": "on"}).status_code == 200
    finally:
        sql("delete from auth.users where id=:'uid';", uid=uid)


def test_optional_route_overrides_keep_the_quoted_amounts_and_global_disables(monkeypatch):
    from copy import deepcopy

    from tests.test_cloud_prices import INITIAL

    price = deepcopy(INITIAL)
    price["published"] = True
    payload = dict(pricing=price, plan_id="essential", month="2026-12", remaining_micros=123,
                   included_micros=430000, allowed_models=["gpt-oss-120b"])
    db = accounts.SupabaseAuth("https://example.invalid", "synthetic")

    def read(method, path, *, body, **kwargs):
        assert path.endswith("/bird_account_access") and body == {"op": "offer", "p": {"uid": "member"}}
        return httpx.Response(200, json=dict(ok=True, offer=payload))

    monkeypatch.setattr(db, "_call", read)
    granted = cloud_pricing.account_offer(db.rpc, "member")
    assert set(granted["rates"]) == {"bird35", "gpt-oss-120b"}
    assert granted["remaining_micros"] == 123 and granted["included_micros"] == 430000
    price["models"][1]["enabled"] = False
    assert set(cloud_pricing.account_offer(db.rpc, "member")["rates"]) == {"bird35"}
    price["models"][1]["enabled"] = True
    payload.update(plan_id="pro", included_micros=10800000, allowed_models=[])
    assert set(cloud_pricing.account_offer(db.rpc, "member")["rates"]) == {"bird35"}
    del payload["allowed_models"]
    assert set(cloud_pricing.account_offer(db.rpc, "member")["rates"]) == {"bird35", "gpt-oss-120b"}
    payload.update(allowed_models=["bird35"])
    assert cloud_pricing.account_offer(db.rpc, "member") is None


def test_missing_rights_rpc_cannot_bypass_plan_with_legacy_debit(monkeypatch):
    db = accounts.SupabaseAuth("https://example.invalid", "synthetic")
    calls = []

    def respond(method, path, *, body, **kwargs):
        calls.append((path.rsplit("/", 1)[-1], body))
        return httpx.Response(404 if len(calls) == 1 else 200, json={})

    monkeypatch.setattr(db, "_call", respond)
    request = dict(uid="member", dm=1, da=1)
    with pytest.raises(accounts.AuthError) as err:
        db.rpc("bird_plan_usage", request)
    assert err.value.status != 404
    assert calls == [("bird_account_access", {"op": "usage", "p": request}),
                     ("bird_plan_usage", dict(uid="member", dm=0, da=0))]
