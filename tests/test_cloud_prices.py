"""Price publication, advisory margins and the boundary with private account plans."""
import json
import os
from copy import deepcopy

import httpx
import pytest
from fastapi.testclient import TestClient

from birds.web.cloud_pricing import StoredPrice, account_offer, provider_pricing
from birds.web.server import create_app
from birds.web.settings import Settings
from tests.test_accounts import FakeSupabase, make
from tests.test_admin import CODE, WRITE, signed

PUBLIC = "/api/birdcloud/pricing"
ADMIN = "/api/admin/birdcloud/pricing"
INITIAL = {
    "version": 2, "published": False, "topup_cents": 500,
    "models": [
        {"id": "bird35", "label": "Bird 35", "min_plan": "free", "enabled": True, "input_micros": 360000,
         "output_micros": 2160000, "cost_input_micros": 60000, "cost_output_micros": 360000},
        {"id": "gpt-oss-120b", "label": "GPT-OSS 120B", "min_plan": "plus", "enabled": True, "input_micros": 540000,
         "output_micros": 3240000, "cost_input_micros": 37000, "cost_output_micros": 170000},
    ],
    "plans": [
        {"id": "free", "price_cents": 0, "credit_cents": 7, "months": 1},
        {"id": "essential", "price_cents": 100, "credit_cents": 43, "months": 12},
        {"id": "plus", "price_cents": 500, "credit_cents": 216, "months": 1},
        {"id": "pro", "price_cents": 1999, "credit_cents": 1080, "months": 1},
        {"id": "max", "price_cents": 10000, "credit_cents": 8000, "months": 1},
    ],
}


def with_rate(**kw):
    return {"models": [{**INITIAL["models"][0], **kw}, INITIAL["models"][1]]}


class QuoteDB(FakeSupabase):
    def __init__(self):
        super().__init__(fixed_code="123456")
        self.price = deepcopy(INITIAL)
        self.calls = []
        self.failure = None

    def rpc(self, name, args):
        if name != "bird_cloud_pricing":
            return super().rpc(name, args)
        op, change = args["op"], args["p"]
        self.calls.append(op)
        if self.failure:
            return httpx.Response(200, json=self.failure)
        if op == "save":
            if change["version"] != self.price["version"]:
                return httpx.Response(200, json={"ok": False, "code": "conflict"})
            self.price.update(change, version=change["version"]+1)
        # Even if the RPC returns a private draft, the public route must protect it.
        return httpx.Response(200, json={"ok": True, "pricing": self.price, "private": "do not leak"})


@pytest.fixture()
def env():
    db = QuoteDB()
    app, _ = make(db, admin_code=CODE, accounts=True)
    return TestClient(app), db


def test_access_and_public_contract(env, capsys):
    c, db = env
    assert c.get(ADMIN).status_code == 401
    assert c.post(ADMIN, headers=WRITE, json=INITIAL).status_code == 401
    assert c.get(PUBLIC).json() == {"ok": True, "pricing": None}
    signed(c)
    assert c.get("/admin/assets/cloud-margin.js").status_code == 200
    assert c.get(ADMIN).json()["pricing"] == INITIAL
    assert c.post(ADMIN, json=INITIAL).status_code == 403
    assert c.post(ADMIN, json=INITIAL, headers={**WRITE, "Origin": "https://other.invalid"}).status_code == 403
    first = c.post(ADMIN, json={**INITIAL, "published": True}, headers=WRITE)
    assert first.json()["pricing"]["version"] == 3
    assert c.post(ADMIN, json=INITIAL, headers=WRITE).status_code == 409
    updated = {**INITIAL, "published": True, "version": 3, **with_rate(output_micros=2350123)}
    assert c.post(ADMIN, json=updated, headers=WRITE).status_code == 200
    with TestClient(c.app) as visitor:
        result = visitor.get(PUBLIC)
        assert result.headers["cache-control"] == "no-store"
        assert result.json() == {"ok": True, "pricing": {
            "image_model": "BirdImage v1",  # the public name, never an internal route
            "models": [{"id": "bird35", "label": "Bird35B", "min_plan": "free"},
                       {"id": "gpt-oss-120b", "label": "GPT-OSS 120B", "min_plan": "plus"}],
            "plans": [{k:v for k,v in p.items() if k != "credit_cents"} for p in INITIAL["plans"]]}}
        assert all(field not in result.text for field in ("micros", "topup", "credit_cents", "usage_multiple"))
    assert c.post(ADMIN, json={**INITIAL, "version": 4}, headers=WRITE).status_code == 200
    assert c.get(PUBLIC).json()["pricing"] is None
    assert db.calls.count("save") == 4
    rows = [json.loads(s) for s in capsys.readouterr().out.splitlines() if "cloud_pricing_save" in s]
    assert [r["ok"] for r in rows] == [True, False, True, True]
    assert "2350123" not in str(rows)


def test_no_database_no_made_up_prices():
    with TestClient(create_app(Settings(demo_delay=0, rate_limit=0))) as c:
        assert c.get(PUBLIC).json() == {"ok": True, "pricing": None}
        assert c.get(ADMIN).status_code == 404


@pytest.mark.parametrize("changes", [
    with_rate(input_micros=0), with_rate(output_micros=-1), with_rate(output_micros=100_000_000_001),
    with_rate(cached_input_micros=0, cost_cached_input_micros=1), {"topup_cents": 0},
    with_rate(cached_input_micros=None), with_rate(cost_cached_input_micros=3),
    with_rate(cost_cached_input_micros=3, cached_input_micros=360001), with_rate(min_plan="owner"),
    with_rate(enabled=False), with_rate(label=""), with_rate(label="GPT-OSS 120B"), with_rate(label="<img>"),
    with_rate(cost_input_micros=False), with_rate(cost_output_micros=0), with_rate(input_micros=1.5),
    with_rate(id="gpt-oss-120b"), {"models": []}, {"models": INITIAL["models"] * 17}, {"topup_cents": True},
    {"input_micros": 0.1}, {"published": "true"}, {"plans": None}, {"plans": INITIAL["plans"][:3]},
    {"plans": INITIAL["plans"][::-1]}, {"version": 0}, {"private": True},
    *[{"plans": [{**INITIAL["plans"][0], **p}, *INITIAL["plans"][1:]]}
      for p in ({"months": True}, {"price_cents": 1}, {"credits": 0}, {"credit_cents": 0}, {"id": "pro"}, {"user_id": 1})],
])
def test_bad_admin_edits_cannot_reach_the_database(env, changes):
    c, db = env
    signed(c)
    assert c.post(ADMIN, json=INITIAL | changes, headers=WRITE).status_code == 422
    assert not db.calls


def test_incomplete_or_stale_response_is_never_success(env):
    c, db = env
    signed(c)
    db.failure = {"ok": True, "pricing": {**INITIAL, "version": 3, **with_rate(output_micros=800)}}
    assert c.post(ADMIN, json=INITIAL, headers=WRITE).status_code == 503
    for bad in [{"ok": "true"}, {"ok": True}, {"ok": True, "pricing": {**INITIAL, "input_micros": "1"}},
                {"ok": True, "pricing": {**INITIAL, "published": True, "secret": "not for sale"}}]:
        db.failure = bad
        assert c.get(ADMIN).status_code == 503
        resp = c.get(PUBLIC)
        assert resp.status_code == 503 and "not for sale" not in resp.text


def test_below_cost_rates_publish_and_apply_without_mutating_the_book(env):
    c, db = env
    signed(c)
    data = deepcopy(INITIAL)
    data.update(published=True, topup_cents=1)
    data["models"][0].update(input_micros=2, output_micros=1, cached_input_micros=1,
                              cost_cached_input_micros=3_000)
    data["plans"][0]["credit_cents"] = 1_000
    data["plans"][1].update(price_cents=1, credit_cents=10_000)
    saved = c.post(ADMIN, json=data, headers=WRITE)
    assert saved.status_code == 200 and db.calls.count("save") == 1
    expected = data | {"version": data["version"] + 1}
    assert saved.json()["pricing"] == db.price == expected
    assert c.get(ADMIN).json()["pricing"] == expected
    public = c.get(PUBLIC)
    assert public.json()["pricing"]["plans"][1]["price_cents"] == 1
    assert "micros" not in public.text and "credit_cents" not in public.text

    def rpc(name, args, **_):
        if name == "bird_cloud_pricing":
            return {"ok": True, "pricing": db.price}
        assert name == "bird_cloud_usage" and args["op"] == "offer"
        return {"ok": True, "offer": {"pricing": db.price, "plan_id": "essential", "month": "2026-12",
                                        "included_micros": 100_000_000, "remaining_micros": 1}}

    assert provider_pricing(rpc)["bird-35b"] == "ready"
    offer = account_offer(rpc, "test")
    assert offer["remaining_micros"] == 1 and offer["rates"]["bird35"] == data["models"][0]
    assert db.price == expected


@pytest.mark.parametrize("index", range(5))
def test_no_account_mix_or_bundle_margin_blocks_an_individual_plan(env, index):
    c, db = env
    signed(c)
    data = deepcopy(INITIAL)
    data["plans"][index]["credit_cents"] = 10_000_000
    data["published"] = True
    assert c.post(ADMIN, json=data, headers=WRITE).status_code == 200
    assert db.price["plans"] == data["plans"] and c.get(PUBLIC).json()["pricing"]
    data["plans"][index]["credit_cents"] = 0
    assert c.post(ADMIN, json=data | {"version": 3}, headers=WRITE).status_code == 422
    assert db.calls.count("save") == 1


@pytest.mark.skipif(not os.getenv("BIRD_TEST_PG"), reason="requires disposable PostgreSQL")
def test_real_storage_contract_in_rollback():
    from tests.test_subscriptions_sql import SERVICE, sql

    for role in ("anon", "authenticated", "service_role"):
        allowed = sql("select has_function_privilege(:'role','public.bird_cloud_pricing(text,jsonb)','execute');",
                      role=role)
        assert allowed == ("t" if role == "service_role" else "f")
        assert sql("select has_table_privilege(:'role','bird.cloud_prices','select,update,insert,delete');",
                   role=role) == "f"
    save = "select public.bird_cloud_pricing('save', :'body'::jsonb);"
    read = "select public.bird_cloud_pricing('public','{}');"
    version = int(sql("select max(version) from bird.cloud_prices;"))
    data = {**INITIAL, "version": version, "published": True}
    first, public, conflict, private, masked = map(json.loads, sql(
        "begin;" + SERVICE + save + read + save +
        "select public.bird_cloud_pricing('save', :'hide'::jsonb);" + read + "rollback;",
        body=json.dumps(data), hide=json.dumps({**data, "version": version+1, "published": False})).splitlines())
    assert first == public == {"ok": True, "pricing": {**data, "version": version+1}}
    assert conflict == {"ok": False, "code": "conflict"}
    assert private["pricing"]["version"] == version+2
    assert masked == {"ok": True, "pricing": None}
    for change in ({"published": "false"}, with_rate(input_micros=-1), with_rate(cost_output_micros=0),
                   with_rate(enabled=False), with_rate(id="gpt-oss-120b"), {"models": []}, {"plans": None}, {"plans": []},
                   {"plans": data["plans"][::-1]}, {"plans": [0]*4}, {"other": True}):
        assert json.loads(sql("begin;" + SERVICE + save + "rollback;", body=json.dumps(data | change))) == {
            "ok": False, "code": "invalid"}


def test_selling_below_margin_does_not_hide_enabled_models_or_expose_disabled_rates(env):
    c, db = env
    signed(c)
    data = deepcopy(INITIAL)
    data.update(published=True)
    data["models"].append({**data["models"][0], "id": "custom", "label": "Externe",
                           "cost_output_micros": 1_000_000})
    assert c.post(ADMIN, json=data, headers=WRITE).status_code == 200
    assert c.get(PUBLIC).json()["pricing"]["models"][-1]["label"] == "Externe"
    data["models"][-1]["enabled"] = False
    assert c.post(ADMIN, json={**data, "version": 3}, headers=WRITE).status_code == 200
    public = c.get(PUBLIC)
    assert "custom" not in public.text and "cost_" not in public.text and "enabled" not in public.text
    data["models"][-1].update(enabled=True, output_micros=6_000_000)
    assert c.post(ADMIN, json={**data, "version": 4}, headers=WRITE).status_code == 200
    assert db.calls.count("save") == 3
    assert c.get(PUBLIC).json()["pricing"]["models"][-1]["label"] == "Externe"


def test_one_bird35b_product_even_when_provider_costs_and_availability_differ():
    base = dict(INITIAL["models"][0], min_plan="essential", label="Bird Full")
    backup = dict(base, id="bird-factory", min_plan="free", input_micros=420000, output_micros=1900000,
                  label="Bird Factory", cached_input_micros=18000, cost_cached_input_micros=3000)
    for routes in ([base, backup], [backup, base]):
        book = StoredPrice.model_validate(dict(INITIAL, models=routes))
        assert book.public_quote()["models"] == [dict(id="bird35", label="Bird35B", min_plan="free")]
    backup["enabled"] = False
    row, = StoredPrice.model_validate(dict(INITIAL, models=[base, backup])).public_quote()["models"]
    assert row["min_plan"] == "essential" and "input_micros" not in row


def test_local_switch_does_not_require_a_hosted_rate():
    db = QuoteDB()
    db.price["published"] = True
    app, _ = make(db, admin_code=CODE, accounts=True, monthly_tracking=True)
    app.state.bird_local = object()
    c = TestClient(app)
    signed(c)
    path = "/api/admin/models"
    assert "provider_pricing" not in c.get(path).json()
    assert c.post(path, headers=WRITE, json={"enabled": ["bird-35b-factory"]}).status_code == 200
    assert "read" not in db.calls
    assert c.post(ADMIN, headers=WRITE, json=db.price).status_code == 200


def test_provider_switch_uses_its_own_published_rate_and_allows_recovery():
    db = QuoteDB()
    db.price["published"] = True
    app, _ = make(db, admin_code=CODE, accounts=True, monthly_tracking=True)
    c = TestClient(app)
    signed(c)
    path = "/api/admin/models"
    hf, dedicated = "bird-35b-factory", "bird-35b"
    db.models_enabled = [dedicated]
    assert c.get(path).json()["provider_pricing"] == {dedicated: "ready", hf: "missing"}
    for state in ("missing", "disabled"):
        if state == "disabled":
            db.price["models"].append(dict(INITIAL["models"][0], id="bird-factory", label="HF", enabled=False))
        assert c.get(path).json()["provider_pricing"][hf] == state
        denied = c.post(path, headers=WRITE, json={"enabled": [hf]})
        assert denied.status_code == 422 and denied.json()["detail"]["code"] == "missing_provider_rate"
        assert db.models_enabled == [dedicated]
    db.price["models"][-1]["enabled"] = True
    assert c.post(path, headers=WRITE, json={"enabled": [hf]}).json()["provider_pricing"][hf] == "ready"
    assert db.models_enabled == [hf]
    invalid = c.post(ADMIN, json={**INITIAL, "published": True}, headers=WRITE)
    assert invalid.status_code == 422 and invalid.json()["detail"]["code"] == "missing_provider_rate"
    assert db.price["models"][-1]["id"] == "bird-factory"
    db.failure = {"ok": False}
    out = c.post(path, headers=WRITE, json={"enabled": [dedicated]})
    assert out.json()["provider_pricing"][dedicated] == "unavailable"
    assert db.models_enabled == [dedicated]
    db.failure = None
    db.price.update(published=False)
    assert c.post(path, headers=WRITE, json={"enabled": []}).json()["provider_pricing"][hf] == "unpublished"
    assert db.models_enabled == []


@pytest.mark.parametrize("topup", [1, 499, 500])
def test_existing_published_prices_are_read_and_saved_verbatim(env, topup):
    c, db = env
    signed(c)
    data = dict(INITIAL, topup_cents=topup, published=True)
    db.price.update(deepcopy(data))
    assert c.get(PUBLIC).json()["pricing"]
    assert c.get(ADMIN).json()["pricing"] == db.price == data
    assert "save" not in db.calls
    assert c.post(ADMIN, json=data, headers=WRITE).status_code == 200
    assert db.price == data | {"version": 3}


def test_advisory_image_rates_are_admin_only_read_only_and_operation_specific(env, monkeypatch):
    from birds.harness import imagegen as ig

    c, db = env
    signed(c)
    monkeypatch.delenv("BIRD_IMAGE", raising=False)
    monkeypatch.setattr(ig, "key_of", lambda *_: "secret-image-test-key")
    rows = [ig.BUILTIN.public()]
    calls = []

    def store(name, args):
        calls.append((name, args))
        if not rows:
            raise TimeoutError("do not expose backend details")
        return {"endpoints": deepcopy(rows)}

    c.app.state.image_endpoints.attach(store)
    default = [dict(cost_micros=20_000, price_micros=33_334), dict(cost_micros=30_000, price_micros=50_000)]
    assert c.get(ADMIN).json()["image_rates"] == default
    assert rows == [ig.BUILTIN.public()]
    rows[0].update(cost_micros=40_000, price_micros=1)
    saved = c.post(ADMIN, json=dict(INITIAL, published=True), headers=WRITE)
    assert saved.json()["image_rates"] == [dict(cost_micros=40_000, price_micros=1), default[1]]
    assert "image_rates" not in db.price and "image_rates" not in c.get(PUBLIC).text
    assert "secret-image-test-key" not in saved.text and ig.HF_ROUTER not in saved.text
    rows[0].update(model="other/model")
    assert c.get(ADMIN).json()["image_rates"] == [dict(cost_micros=40_000, price_micros=1)]
    rows[0].update(kind="openai_images", key_env="BIRD_IMAGE_ALT", base_url="https://example.org/v1", provider="")
    assert c.get(ADMIN).json()["image_rates"] is None  # edit is available but unpriced
    rows[0].update(edit_cost_micros=45_000, edit_price_micros=13)
    assert c.get(ADMIN).json()["image_rates"] == [
        dict(cost_micros=40_000, price_micros=1), dict(cost_micros=45_000, price_micros=13)]
    rows[0]["enabled"] = False
    assert c.get(ADMIN).json()["image_rates"] == []
    rows.clear()
    response = c.get(ADMIN)
    assert response.status_code == 200 and response.json()["image_rates"] is None
    assert response.json()["pricing"] == db.price and "backend details" not in response.text
    assert all(call == ("bird_image_endpoints", {"op": "get", "value": None}) for call in calls)


def test_public_examples_follow_account_rights_and_share_one_monthly_allowance(monkeypatch):
    from birds.web import cloud_pricing

    offers = [dict(id=p["id"], status="active", name=p["id"], tier="pro" if p["price_cents"] else "free",
                   price_cents=p["price_cents"], access={}) for p in INITIAL["plans"]]
    offers[1]["access"] = dict(images=0, sandbox=False)
    offers[2]["access"] = dict(sandbox_limit=3)
    db = QuoteDB()
    db.price.update(published=True)
    db.price["models"][0]["output_micros"] = 900000
    original = db.rpc
    snapshots = []

    def read(name, args):
        if name == "bird_offer_snapshot":
            snapshots.append(args)
            if len(snapshots) == 1:
                return httpx.Response(200, json={"ok": False, "code": "conflict"})
            return httpx.Response(200, json={"ok": True, "pricing": db.price, "offers": offers})
        return original(name, args)

    db.rpc = read
    monkeypatch.setattr(cloud_pricing, "_image_examples", lambda: {"images": 50000, "edits": 75000})
    app, _ = make(db, admin_code=CODE, accounts=True, monthly_tracking=True)
    with TestClient(app) as client:
        result = client.get(PUBLIC)
        assert result.status_code == 200 and len(snapshots) == 2
        plans = result.json()["pricing"]["plans"]
        assert [p["workspaces"] for p in plans] == [0, 0, 3, 4, 6]
        assert plans[0]["examples"] == {"reports": 7}
        assert plans[1]["examples"] == {"reports": 47}
        assert plans[2]["examples"] == {"reports": 240, "images": 43, "edits": 28}
        assert all(word not in result.text for word in ("micros", "credit_cents", "tier", "access", "offers"))
        offers[2]["price_cents"] += 1
        assert client.get(PUBLIC).json()["pricing"] is None
        offers.pop()
        assert client.get(PUBLIC).json()["pricing"] is None
