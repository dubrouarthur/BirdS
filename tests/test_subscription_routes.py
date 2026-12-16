"""Exercise the actual account/admin boundaries, optionally joined to disposable PostgreSQL."""
import json
import os
from datetime import date, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from tests.test_accounts import EMAIL, MSG, FakeSupabase, make, sign_in
from tests.test_admin import CODE, WRITE, signed

PATH = "/api/admin/subscriptions"
PRIVATE = "/api/account/usage"
OFFER = dict(id="atelier_plus", name="Atelier Plus", tier="pro", price_cents=1250, messages=10, agent=3,
             status="draft", version=0)


class Fixture(FakeSupabase):
    def __init__(self):
        super().__init__(fixed_code="123456")
        self.ops = []
        self.failure = None
        self.access = {}
        self.guest = None  # the visitor profile's stored allowance, None while it was never saved

    def rpc(self, name, args):
        if name != "bird_subscriptions":
            return super().rpc(name, args)
        op, p = args["op"], args["p"]
        self.ops.append((op, p))
        if self.failure:
            return httpx.Response(200, json=self.failure)
        plans = [dict(id=k, name=name, tier=k, price_cents=price, status="active", version=1, members=0,
                      access=self.access.get(k, {}),
                      **p["defaults"][k]) for k, name, price in (("anon", "Non connecté", 0), ("free", "Free", 0),
                                                              ("pro", "Premium", 1999))]
        if self.guest is not None:
            plans[0]["messages"] = self.guest
        daily = [dict(day=(date.fromisoformat(p["day"]) - timedelta(days=i)).isoformat(), messages=i,
                      agent=0, active=int(i > 0), secret="admin-only") for i in reversed(range(30))]
        data = {"ok": True, "secret": "admin-only"}
        if op == "anon":
            data.update(plan=plans[0], offer=p["defaults"]["free"])
        elif op == "list":
            data.update(plans=plans, daily=daily, today=daily[-1])
        elif op == "history":
            data.update(plan=plans[1], daily=daily)
        elif op == "save":
            # SQL replaces the whole access object if present, retaining it only if omitted.
            item = p["plan"]
            if "access" in item:
                self.access[item["id"]] = item["access"]
            if item["id"] == "anon":
                self.guest = item["messages"]
            data["plan"] = {**item, "access": self.access.get(item["id"], {}),
                            "version": item["version"] + 1, "members": 0}
        elif op == "assignments":
            data["assignments"] = {uid: "pro" for uid in p["uids"]}
        elif op == "assign":
            data["plan"] = next(plan for plan in plans if plan["id"] == p["plan_id"])
        return httpx.Response(200, json=data)


@pytest.fixture()
def env():
    db = Fixture()
    app, _ = make(db, admin_code=CODE, accounts=True)
    return TestClient(app), db, db.add_user(EMAIL)


def test_separate_admin_session_origin_and_read_permissions(env):
    c, db, uid = env
    account = f"/api/admin/users/{uid}"
    assert c.get(PRIVATE).status_code == 401
    assert sign_in(c).status_code == 200
    assert c.get(PATH).status_code == 401
    assert c.get(account + "/usage").status_code == 401
    assert c.post(PATH, json=OFFER, headers=WRITE).status_code == 401
    signed(c)
    assert c.post(PATH, json=OFFER).status_code == 403
    assert c.post(PATH, json=OFFER, headers={**WRITE, "Origin": "https://other.invalid"}).status_code == 403
    assert c.post(account + "/subscription", json=dict(plan_id="pro", previous="free")).status_code == 403
    assert c.get("/api/admin/users/not-an-id/usage").status_code == 404
    assert not db.ops


def test_initial_profiles_and_independent_admin_creation(env, capsys):
    c, db, uid = env
    signed(c)
    for asset in ("subscriptions.js", "subscriptions.css", "models.css", "account-access.js"):
        response = c.get("/admin/assets/" + asset)
        assert response.status_code == 200 and response.content
        expected = "text/javascript" if asset.endswith(".js") else "text/css"
        assert response.headers["content-type"].startswith(expected)
        assert "no-store" in response.headers["cache-control"]
    result = c.get(PATH).json()
    assert not result["suggestions"] and len(result["daily"]) == 30
    assert [(p["name"], p["price_cents"]) for p in result["plans"]] == [
        ("Non connecté", 0), ("Free", 0), ("Premium", 1999)]
    assert [op for op, _ in db.ops] == ["list"]
    r = c.post(PATH, json=OFFER, headers=WRITE)
    assert r.status_code == 200 and r.json()["plan"]["version"] == 1
    assert db.ops[-1][1]["plan"] == OFFER
    people = c.get("/api/admin/users").json()
    assert people["subscriptions"] and people["rows"][0]["plan_id"] == "pro"
    path = f"/api/admin/users/{uid}"
    assert c.get(path + "/usage").json()["daily"][-1]["day"] == "2026-12-02"
    result = c.post(path + "/subscription", headers=WRITE, json=dict(previous="free", plan_id="pro"))
    assert result.status_code == 200 and result.json()["plan"]["id"] == "pro"
    audit = [s for s in capsys.readouterr().out.splitlines() if '"action": "subscription_' in s]
    assert len(audit) == 2 and all(json.loads(line)["ok"] for line in audit)
    assert uid not in str(audit) and OFFER["name"] not in str(audit) and EMAIL not in str(audit)


def test_private_usage_ignores_other_account_id_and_strips_admin_fields(env):
    c, db, uid = env
    other = db.add_user("second@example.invalid")
    signed(c)
    assert c.get(PRIVATE).status_code == 401
    sign_in(c)
    data = c.get(PRIVATE, params={"uid": other})
    assert data.status_code == 200 and "no-store" in data.headers["cache-control"]
    assert db.ops[-1][1]["uid"] == uid
    assert data.json()["account"] == {"email": EMAIL}
    assert not any(key in data.text for key in ("admin-only", "members", "version", uid, other))
    assert data.json()["daily"][0]["day"] == "2026-11-03"
    c.post("/api/auth/logout")
    assert c.get(PRIVATE).status_code == 401


@pytest.mark.parametrize("tier", ["anon", "free", "pro"])
def test_partial_access_edit_never_opens_unmentioned_features(env, tier):
    c, db, _ = env
    signed(c)
    db.access[tier] = {"files": False, "office": False, "max_reflexion": "colibri",
                       "images": None if tier == "anon" else 0}
    plan = next(p for p in c.get(PATH).json()["plans"] if p["id"] == tier)
    plan.pop("members")
    changes = {"agent": False}
    if tier == "pro":
        changes["images"] = None  # an explicit reset differs from an omitted setting
    saved = c.post(PATH, headers=WRITE, json={**plan, "access": changes})
    assert saved.status_code == 200
    expected = {**plan["access"], **changes}
    assert saved.json()["plan"]["access"] == expected
    assert db.access[tier] == {k: v for k, v in expected.items() if k not in ("sandbox", "sandbox_limit")}


def test_sandbox_override_roundtrip_partial_edit_and_automatic_reset(env):
    c, db, _ = env
    signed(c)
    db.access["pro"] = {"files": False, "images": 0}
    plan = next(p for p in c.get(PATH).json()["plans"] if p["id"] == "pro")
    plan.pop("members")
    assert plan["access"]["sandbox"] is None
    for changed, expected in (({"sandbox": False}, False), ({"studio": False}, False),
                              ({"sandbox": True}, True), ({"sandbox": None}, None)):
        saved = c.post(PATH, headers=WRITE, json={**plan, "access": changed})
        assert saved.status_code == 200 and saved.json()["plan"]["access"]["sandbox"] is expected
        access = next(p["access"] for p in c.get(PATH).json()["plans"] if p["id"] == "pro")
        assert access["sandbox"] is expected and access["files"] is False and access["images"] == 0
    assert "sandbox" not in db.access["pro"] and db.access["pro"]["studio"] is False
    # A custom paid offer can inherit the free feature tier.
    paid = {**OFFER, "tier": "free", "access": {"sandbox": True}}
    assert c.post(PATH, headers=WRITE, json=paid).json()["plan"]["access"]["sandbox"] is True


def test_only_paid_accounts_can_request_dedicated_sandbox_and_stale_rpc_is_refused(env):
    c, db, _ = env
    signed(c)
    base = c.get(PATH).json()["plans"]
    db.ops.clear()
    for p in base[:2]:
        p.pop("members")
        if p["id"] == "free":
            p["price_cents"] = 1999
        assert c.post(PATH, headers=WRITE, json={**p, "access": {"sandbox": True}}).status_code == 422
    for price in (None, 0):
        body = {**OFFER, "price_cents": price, "access": {"sandbox": True}}
        assert c.post(PATH, headers=WRITE, json=body).status_code == 422
    for value in (0, 1, "true", "shared", {}):
        assert c.post(PATH, headers=WRITE, json={**OFFER, "access": {"sandbox": value}}).status_code == 422
    assert not db.ops
    db.access["pro"] = {"sandbox": True}
    pro = {k: v for k, v in base[2].items() if k != "members"}
    body = {**pro, "price_cents": 0, "access": {"agent": False}}
    assert c.post(PATH, headers=WRITE, json=body).status_code == 422
    assert [op for op, _ in db.ops] == ["list"]
    db.failure = {"ok": True, "plan": {**OFFER, "version": 1, "members": 0, "access": {}}}
    assert c.post(PATH, headers=WRITE, json={**OFFER, "access": {"sandbox": False}}).status_code == 503


def test_access_edits_keep_version_lock_and_normal_saves_need_no_extra_read(env):
    c, db, _ = env
    signed(c)
    db.access["free"] = {"chat": False}
    plan = c.get(PATH).json()["plans"][1]
    plan.pop("members")
    db.ops.clear()
    stale = {**plan, "version": 42, "access": {"files": False}}
    assert c.post(PATH, headers=WRITE, json=stale).status_code == 409
    assert [op for op, _ in db.ops] == ["list"]
    db.ops.clear()
    for edit in (plan, {**plan, "access": {}}, {k: v for k, v in plan.items() if k != "access"}):
        response = c.post(PATH, headers=WRITE, json=edit)
        assert response.status_code == 200 and not response.json()["plan"]["access"]["chat"]
    assert [op for op, _ in db.ops] == ["save"] * 3


def test_strict_admin_inputs_optimistic_version_and_no_false_success(env):
    c, db, uid = env
    signed(c)
    for updates in (dict(id="pro"), dict(name="\t "), dict(name="t\nz"), dict(version=-1), dict(agent=11),
                    dict(price_cents=True), dict(price_cents=1.5), dict(messages=-1), dict(tier="staff"),
                    dict(status="enabled"), dict(id="../offer"), dict(members=4),
                    dict(access={"chat": 1}), dict(access={"admin": True}), dict(access={"images": 1001}),
                    dict(access={"max_reflexion": "ultimate"}), dict(tier="anon")):
        assert c.post(PATH, json={**OFFER, **updates}, headers=WRITE).status_code == 422
    path = f"/api/admin/users/{uid}/subscription"
    assert c.post(path, headers=WRITE, json=dict(previous="free", plan_id="anon")).status_code == 422
    assert not db.ops
    for code, status in (("conflict", 409), ("in_use", 409), ("not_found", 404), ("invalid", 422)):
        db.failure = dict(ok=False, code=code)
        assert c.post(PATH, json=OFFER, headers=WRITE).status_code == status
    db.failure = dict(ok=True, plan={**OFFER, "version": 1, "members": 0, "messages": 1})
    assert c.post(PATH, json=OFFER, headers=WRITE).status_code == 503
    assert c.get(PATH).status_code == 503
    people = c.get("/api/admin/users").json()
    assert people["subscriptions"] is False and people["rows"][0]["id"] == uid


@pytest.mark.skipif(not os.getenv("BIRD_TEST_PG"), reason="requires disposable PostgreSQL")
def test_full_path_from_admin_to_chat_and_member_with_real_sql():
    from tests.test_plan_usage_sql import CHARGE
    from tests.test_subscriptions_sql import ADMIN, SERVICE, sql

    class Database(FakeSupabase):
        def rpc(self, name, args):
            if name == "bird_subscriptions":
                raw = sql(SERVICE + ADMIN, op=args["op"], body=json.dumps(args["p"]))
            elif name == "bird_plan_usage":
                raw = sql(SERVICE + CHARGE, day=args["d"], uid=args["uid"], dm=args["dm"], da=args["da"],
                          defaults=json.dumps(args["defaults"]))
            else:
                return super().rpc(name, args)
            return httpx.Response(200, json=json.loads(raw))

    db = Database(fixed_code="123456")
    app, _ = make(db, admin_code=CODE, accounts=True)
    uid = db.add_user(EMAIL)
    sql("insert into auth.users(id) values (:'uid');", uid=uid)
    c = TestClient(app)
    original = sql("select to_jsonb(p) from bird.subscription_plans p where id='anon';")
    try:
        signed(c)
        initial = c.get(PATH).json()["plans"]
        assert [(p["name"], p["price_cents"]) for p in initial[:3]] == [
            ("Non connecté", 0), ("Free", 0), ("Premium", 1999)]
        guest = {k: v for k, v in initial[0].items() if k != "members"}
        with TestClient(app) as visitor:
            assert visitor.post("/api/quota", json={}).json()["quota"]["messages"]["limit"] == 2
            assert c.post(PATH, headers=WRITE, json={**guest, "price_cents": 10}).status_code == 422
            guest.update(messages=1, agent=1, access={"max_reflexion": "faucon", "agent": False})
            assert c.post(PATH, headers=WRITE, json=guest).status_code == 200
            denied = visitor.post("/api/chat", json={**MSG, "reflexion": "albatros"})
            assert denied.status_code == 403 and denied.json()["detail"]["feature"] == "reflexion"
            assert denied.json()["detail"]["quota"]["messages"]["used"] == 0
            assert visitor.post("/api/chat", json={**MSG, "agent": "on"}).status_code == 403
            assert visitor.post("/api/chat", json=MSG).status_code == 200
            assert visitor.post("/api/chat", json=MSG).status_code == 429
            assert visitor.get(PRIVATE).status_code == 401
        assert sign_in(c).status_code == 200
        assert c.post("/api/chat", json=MSG).status_code == 200
        assign = f"/api/admin/users/{uid}/subscription"
        offer = {**OFFER, "id": "p" + uid.replace("-", "")[:18], "messages": 2, "agent": 1}
        assert c.post(PATH, headers=WRITE, json=offer).status_code == 200
        change = dict(plan_id=offer["id"], previous="free")
        assert c.post(assign, headers=WRITE, json=change).status_code == 422
        offer.update(status="active", version=1, access={"files": False, "agent": False, "images": 4})
        assert c.post(PATH, headers=WRITE, json=offer).status_code == 200
        assert c.post(assign, headers=WRITE, json=change).status_code == 200
        assert c.post(assign, headers=WRITE, json=change).status_code == 409
        blocked_file = c.post("/api/chat", json={**MSG, "attachments": [{"name": "a.txt", "content": "test"}]})
        assert blocked_file.status_code == 403 and blocked_file.json()["detail"]["feature"] == "files"
        assert c.get(PRIVATE).json()["daily"][-1]["messages"] == 1
        assert c.post("/api/chat", json=MSG).status_code == 200
        blocked = c.post("/api/chat", json=MSG)
        assert blocked.status_code == 429 and "quota_reached" in blocked.text
        private = c.get(PRIVATE).json()
        assert private["plan"]["price_cents"] == 1250 and private["daily"][-1]["messages"] == 2
        assert c.get(f"/api/admin/users/{uid}/usage").json()["daily"] == private["daily"]
        assert c.get(PATH).json()["today"]["messages"] >= 2
        offer.update(version=2, messages=4)
        assert c.post(PATH, headers=WRITE, json=offer).status_code == 200
        assert c.post("/api/chat", json=MSG).status_code == 200
        assert c.get(PRIVATE).json()["daily"][-1]["messages"] == 3
        assert c.post(assign, headers=WRITE, json=dict(plan_id="free", previous=offer["id"])).status_code == 200
        assert c.get(PRIVATE).json()["plan"]["id"] == "free"
    finally:
        # Keep the disposable database reusable. This test overrides the anonymous plan.
        sql("update bird.subscription_plans set messages=p.messages,agent=p.agent,access=p.access,version=p.version "
            "from jsonb_populate_record(null::bird.subscription_plans, :'original'::jsonb) p "
            "where bird.subscription_plans.id='anon';", original=original)
        sql("delete from auth.users where id=:'uid'; delete from bird.subscription_plans where id=:'key';",
            uid=uid, key="p" + uid.replace("-", "")[:18])


def test_sandbox_limit_survives_partial_update_and_is_cleared_on_shared(env):
    c, db, _ = env
    signed(c)
    plan = next(p for p in c.get(PATH).json()["plans"] if p["id"] == "pro")
    plan.pop("members")
    for bad in (0, 11, -1, True, "4", 2.5):
        assert c.post(PATH, headers=WRITE, json={**plan, "access": {"sandbox_limit": bad}}).status_code == 422
    for changes, expected in (({"sandbox_limit": 4}, 4), ({"studio": False}, 4), ({"sandbox": False}, None)):
        saved = c.post(PATH, headers=WRITE, json={**plan, "access": changes})
        assert saved.status_code == 200 and saved.json()["plan"]["access"]["sandbox_limit"] == expected
        assert db.access["pro"].get("sandbox_limit") == expected
    assert c.post(PATH, headers=WRITE, json={**plan, "access": {"sandbox_limit": 3}}).status_code == 422


def _guest_day(db, **kw):
    """The day's credits a visitor is told, in micro-credits, on a deployment with these settings."""
    app, _ = make(db, admin_code=CODE, accounts=True, **kw)
    with TestClient(app) as c:
        return c.get("/api/health").json()["quota"]["credits"]["limit"]


def test_visitor_credits_default_to_the_environment_until_the_profile_is_saved():
    # never saved: BIRD_ANON_DAILY_CREDITS, else the legacy message count at 0.01 credit each
    assert _guest_day(Fixture()) == 20_000
    assert _guest_day(Fixture(), anon_daily_messages=10) == 100_000
    assert _guest_day(Fixture(), anon_daily_credits=50_000, anon_daily_messages=10) == 50_000
    assert _guest_day(Fixture(), anon_daily_credits=25_000) == 25_000  # finer than a hundredth: kept exactly
    db = Fixture()
    _guest_day(db, anon_daily_credits=25_000)
    assert db.ops[-1][1]["defaults"]["anon"] == {"messages": 3, "agent": 0}  # rounded up, never « no cap »


def test_the_saved_visitor_profile_wins_over_both_environment_variables():
    db = Fixture()
    db.guest = 7  # hundredths of a credit
    assert _guest_day(db) == 70_000
    assert _guest_day(db, anon_daily_credits=50_000, anon_daily_messages=10) == 70_000
    db.guest = 0  # the administration lifted the cap
    app, _ = make(db, admin_code=CODE, accounts=True, anon_daily_credits=50_000)
    with TestClient(app) as c:
        assert c.get("/api/health").json()["quota"]["credits"] is None


def test_a_profile_saved_as_a_message_count_keeps_the_same_allowance():
    # before credits, the profile stored N messages a day; the guest already got N × 0.01 credit: unchanged
    db = Fixture()
    db.guest = 12
    assert _guest_day(db) == 12 * 10_000
    assert _guest_day(db, anon_daily_messages=2) == 120_000


def test_admin_saves_the_visitor_credits_and_refuses_invalid_values(env):
    c, db, _ = env
    signed(c)
    plan = next(p for p in c.get(PATH).json()["plans"] if p["id"] == "anon")
    plan.pop("members")
    assert plan["messages"] == 2 and plan["agent"] == 0  # 0.02 credit a day, no count of missions
    saved = c.post(PATH, headers=WRITE, json={**plan, "messages": 5})
    assert saved.status_code == 200 and saved.json()["plan"]["messages"] == 5 and db.guest == 5
    assert c.get("/api/health").json()["quota"]["credits"]["limit"] == 50_000  # applied at once
    writes = len([op for op, _ in db.ops if op == "save"])
    for bad in (dict(messages=-1), dict(messages=1_000_001), dict(messages=0.5), dict(messages="5"),
                dict(messages=1, agent=2), dict(price_cents=100), dict(name="Visiteurs"), dict(credit_cents=5)):
        assert c.post(PATH, headers=WRITE, json={**plan, **bad}).status_code == 422, bad
    assert len([op for op, _ in db.ops if op == "save"]) == writes
