"""Cross-worker propagation, catalogue authority and the published public projection."""
import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from birds.web import accounts, vault
from tests.test_accounts import EMAIL, MSG, make, sign_in
from tests.test_admin import CODE, WRITE, signed
from tests.test_admin_credits import CreditDB
from tests.test_birdcloud_metering import MonthlyPlans
from tests.test_catalogue_backend import KEYS, apache_models
from tests.test_cloud_prices import ADMIN, INITIAL, PUBLIC
from tests.test_subscription_terms import UPGRADE, books, fresh, publish  # noqa: F401
from tests.test_subscriptions_sql import PG, sql

SUBSCRIPTIONS = "/api/admin/subscriptions"
QWEN = "ext-qwen35-397b"


@pytest.mark.parametrize("tracking", [False, True])
def test_standard_price_in_admin_points_to_the_public_book(tracking):
    db = CreditDB()
    app, _ = make(db, admin_code=CODE, accounts=True, monthly_tracking=tracking)
    with TestClient(app) as c:
        signed(c)
        settings = c.get(SUBSCRIPTIONS).json()
        assert settings["catalogue_version"] == INITIAL["version"]
        assert settings["catalogue_prices"] == {p["id"]: p["price_cents"] for p in INITIAL["plans"]}
        pro = next(p for p in settings["plans"] if p["id"] == "pro")
        plan = {key: value for key, value in pro.items() if key not in ("members", "credit_cents")}
        conflict = c.post(SUBSCRIPTIONS, json=plan | {"price_cents": 1300}, headers=WRITE)
        assert conflict.status_code == 409 and conflict.json()["detail"]["code"] == "catalogue_price"
        assert not any(op == "save" for op, _ in db.ops)
        plan["access"]["files"] = False
        assert c.post(SUBSCRIPTIONS, json=plan, headers=WRITE).status_code == 200


def test_admin_publication_and_plan_switch_reach_another_hosted_worker(monkeypatch):
    monkeypatch.setattr(vault, "setting", KEYS.get)
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", lambda *_: pytest.fail("unexpected network call"))
    db = MonthlyPlans()
    monkeypatch.setattr(accounts.SupabaseAuth, "_http", lambda self: self._client or db.client())
    db.price["models"].append(next(row for row in apache_models() if row["id"] == QWEN))
    qwen = next(m for m in db.price["models"] if m["id"] == QWEN)
    qwen.update(min_plan="plus", plan_ids=["plus", "pro", "max"])
    first, _ = make(db, accounts=True, admin_code=CODE, monthly_tracking=True)
    second, _ = make(db, accounts=True, admin_code=CODE, monthly_tracking=True)

    def state(client):
        reply = client.get("/api/health")
        assert "no-store" in reply.headers["cache-control"]
        doc = reply.json()
        return doc["quota"]["plan"], {m["id"] for m in doc["models"]}, doc.get("catalog_version")

    with TestClient(first) as admin, TestClient(second) as member:
        signed(admin)
        sign_in(member)
        plan, models, version = state(member)
        assert plan["id"] == "plus" and QWEN in models and version == 2
        qwen = dict(qwen, min_plan="pro", plan_ids=["pro", "max"])
        new_book = db.price | {"models": [qwen if m["id"] == QWEN else m for m in db.price["models"]]}
        result = admin.post(ADMIN, headers=WRITE, json=new_book)
        assert result.status_code == 200 and result.json()["pricing"]["version"] == 3
        public = member.get(PUBLIC).json()["pricing"]
        assert next(m for m in public["models"] if m["id"] == QWEN)["plan_ids"] == ["pro", "max"]
        plan, models, version = state(member)
        assert plan["id"] == "plus" and QWEN not in models and version is None
        for revision in ("2", "3"):
            headers = {"X-Bird-Displayed-Model": QWEN, "X-Bird-Price-Version": revision}
            assert member.post("/api/chat", json=MSG | {"model": QWEN}, headers=headers).status_code == 409
        assert not db.records
        # A second admin action changes the plan while this worker still has the old quota cached.
        db.plan = "pro"
        db.profiles[db.user_id(EMAIL)]["tier"] = "pro"
        plan, models, version = state(member)
        assert plan["id"] == "pro" and QWEN in models and version == 3
        # The cached identity still says free. Read the actual profile, never infer a tier from a plan name.
        identity_cache = second.state.accounts._checked
        before = next(iter(identity_cache.values()))
        assert before[1].tier == "free"
        assert member.get("/api/auth/me").json()["account"]["tier"] == "pro"
        after = next(iter(identity_cache.values()))
        assert after[1].tier == "pro" and after[0] == before[0]
        db.feature_access = {"sandbox": False, "files": False}
        plan, _, _ = state(member)
        assert not plan["access"]["sandbox"] and not plan["access"]["files"]


@pytest.mark.skipif(not PG, reason="requires disposable PostgreSQL")
def test_atomic_price_propagation_preserves_real_contracts_and_configuration(fresh):  # noqa: F811
    folder = Path(__file__).resolve().parents[1] / "deploy/supabase/migrations"
    snapshot = (folder / "20261215012000_public_offer_snapshot.sql").read_text()
    sync = (folder / "20261215100500_catalogue_plan_prices.sql").read_text()
    setup = """
    insert into bird.subscription_plans(id,name,tier,price_cents,messages,agent,status,access)
      values('essential','Essentiel','pro',100,100,10,'active','{"sandbox":false}'),
            ('plus','Plus','pro',500,200,30,'active','{"files":false}'),
            ('max','Max','pro',10000,500,40,'active','{"sandbox_limit":9}'),
            ('other','Custom','pro',4200,500,40,'active','{}');
    insert into auth.users(id) values (:'uid');
    insert into bird.profiles(id,tier) values (:'uid','pro');
    """
    plans = "select jsonb_object_agg(id,to_jsonb(p)) from bird.subscription_plans p;"
    query = "\n".join([fresh, setup, publish("first"), UPGRADE, snapshot, plans, sync, plans,
                       publish("draft"), plans, publish("live"), plans, publish("live"), plans, """
    set local role service_role;
    select public.bird_offer_snapshot();
    select public.bird_account_access('offer', jsonb_build_object('uid', :'uid'));
    reset role;
    do $check$
    begin
      begin
        update bird.subscription_plans set price_cents=42 where id='pro';
        raise exception 'unexpected permission to diverge';
      exception when check_violation then null; end;
      update bird.subscription_plans set price_cents=5100 where id='other';
    end;
    $check$;
    """, plans, publish("models_only"), plans, "rollback;"])
    first = books()["first"]
    second = json.loads(books()["second"])
    draft = json.dumps(second | {"published": False})
    live = json.dumps(second | {"version": 4})
    models_only = json.dumps(second | {"version": 5, "models": [second["models"][0], *apache_models()]})
    rows = sql(query, uid=str(uuid4()), first=first, draft=draft, live=live, models_only=models_only)
    (_, before, installed, hidden, draft_plans, saved, aligned, stale, after_conflict, public, old_account,
     custom, catalogue, after) = map(json.loads, rows.splitlines())
    assert before == installed == draft_plans and hidden["ok"]
    assert saved["ok"] and stale == {"ok": False, "code": "conflict"} and after_conflict == aligned
    assert {row["id"]: row["price_cents"] for row in public["offers"]} == {
        p["id"]: p["price_cents"] for p in second["plans"]}
    assert old_account["offer"]["included_micros"] == 10_800_000
    for p in second["plans"]:
        original = before[p["id"]]
        bumped = original["version"] + int(original["price_cents"] != p["price_cents"])
        assert aligned[p["id"]] == dict(original, price_cents=p["price_cents"], version=bumped)
    assert aligned["other"] == before["other"] and custom["other"]["price_cents"] == 5100
    assert catalogue["ok"] and after == custom

    # The preceding transaction rolled back. Publish in the same disposable database,
    # visible to independent sessions. Simultaneous editors both saw version 3.
    sql("\n".join([fresh, setup, publish("first"), UPGRADE, snapshot, sync, "commit;"]),
        first=first, uid=str(uuid4()))
    start = Barrier(4)

    def publish_price(change):
        edit = json.loads(books()["second"])
        for bundle in edit["plans"][1:]:
            bundle["price_cents"] += change
        start.wait(timeout=6)
        return json.loads(sql(fresh + publish("book") + "commit;", book=json.dumps(edit)))

    with ThreadPoolExecutor(max_workers=4) as pool:
        receipts = list(pool.map(publish_price, (1, 2, 3, 4)))
    winner, = [r["pricing"] for r in receipts if r["ok"]]
    assert receipts.count({"ok": False, "code": "conflict"}) == 3
    visible = json.loads(sql(fresh + "select public.bird_offer_snapshot(); rollback;"))
    assert visible["pricing"] == winner and winner["version"] == 4
    assert {row["id"]: row["price_cents"] for row in visible["offers"]} == {
        p["id"]: p["price_cents"] for p in winner["plans"]}


def test_trial_profile_refresh_is_concurrent_and_never_extends_the_session(monkeypatch):
    db = MonthlyPlans()
    monkeypatch.setattr(accounts.SupabaseAuth, "_http", lambda self: self._client or db.client())
    app, _ = make(db, accounts=True, monthly_tracking=True)
    service = app.state.accounts
    uid = db.add_user(EMAIL)
    session = db.session_for(uid)
    member = accounts.Member(uid, EMAIL, "pro")
    service.remember(session["access_token"], member)
    now = time.time()
    value = service.seal(member, session, now, trial_until=int(now)+60)
    monkeypatch.setattr(service, "trial_allowed", lambda address: address == EMAIL)
    db.profiles[uid] = {"tier": "free"}
    start = Barrier(4)

    def refresh(_):
        start.wait(timeout=6)
        return service.resolve(value, now, fresh_tier=True)

    with ThreadPoolExecutor(max_workers=4) as pool:
        assert list(pool.map(refresh, range(4))) == [(accounts.Member(uid, EMAIL, "free"), None)] * 4
    assert service.resolve(value, now+61, fresh_tier=True) == (None, "")
