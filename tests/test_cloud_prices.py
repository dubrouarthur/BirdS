"""Price publication, cost floors and the boundary with private account plans."""
import json
import os
from copy import deepcopy

import httpx
import pytest
from fastapi.testclient import TestClient

from birds.web.cloud_pricing import StoredPrice, meets_margin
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
            "image_model": "birdimage",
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


@pytest.mark.parametrize("field,threshold", [("input_micros", 337079), ("output_micros", 2022472)])
def test_exact_floor_even_for_a_pure_input_or_output_workload(env, field, threshold):
    c, db = env
    signed(c)
    change = {**INITIAL, **with_rate(**{field: threshold-1}), "published": True}
    rejected = c.post(ADMIN, json=change, headers=WRITE)
    assert rejected.status_code == 422 and rejected.json()["detail"]["code"] == "margin"
    assert db.calls == []
    assert c.post(ADMIN, json={**change, "published": False}, headers=WRITE).status_code == 200
    assert c.get(PUBLIC).json()["pricing"] is None
    assert c.post(ADMIN, json={**change, "version": 3, **with_rate(**{field: threshold})}, headers=WRITE).status_code == 200
    assert c.get(ADMIN).json()["pricing"]["models"][0][field] == threshold
    assert field not in c.get(PUBLIC).text


def test_paid_image_allowance_cannot_be_subsidised_by_higher_text_markups(env):
    c, db = env
    signed(c)
    data = deepcopy(INITIAL)
    data["published"] = True
    data["models"][0].update(input_micros=720000, output_micros=4320000)
    # Text costs 1/12, both generation and editing may cost 0.178 euro per credit.
    for cents in (170, 108):
        data["plans"][1]["credit_cents"] = cents
        response = c.post(ADMIN, json=data, headers=WRITE)
        assert response.status_code == 422 and response.json()["detail"]["code"] == "margin"
    assert db.calls == []
    data["plans"][1]["credit_cents"] = 107
    assert c.post(ADMIN, json=data, headers=WRITE).status_code == 200
    data["plans"][1]["credit_cents"] = 43
    # Free accounts cannot generate images. Use the actual text ratio for them.
    data["plans"][0]["credit_cents"] = 31
    assert meets_margin(StoredPrice.model_validate(data))
    data["plans"][0]["credit_cents"] = 32
    assert not meets_margin(StoredPrice.model_validate(data))


def test_free_cost_and_small_recharges_are_not_funded_by_another_offer(env):
    c, db = env
    signed(c)
    for index in range(5):
        data = deepcopy(INITIAL)
        data["plans"][index]["credit_cents"] = [30, 116, 504, 2412, 9531][index]
        data["published"] = True
        assert not meets_margin(StoredPrice.model_validate(data))
        assert c.post(ADMIN, json=data, headers=WRITE).status_code == 422
    assert c.post(ADMIN, json={**INITIAL, "topup_cents": 100, "published": True}, headers=WRITE).status_code == 422
    db.price.update(data)
    assert c.get(PUBLIC).json()["pricing"] is None
    data.pop("plans")
    assert c.post(ADMIN, json=data, headers=WRITE).status_code == 422
    assert "save" not in db.calls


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


def test_any_model_can_block_publication_but_disabled_rates_are_private(env):
    c, db = env
    signed(c)
    data = deepcopy(INITIAL)
    data.update(published=True)
    data["models"].append({**data["models"][0], "id": "custom", "label": "Externe",
                           "cost_output_micros": 1_000_000})
    assert c.post(ADMIN, json=data, headers=WRITE).status_code == 422
    assert "save" not in db.calls
    data["models"][-1]["enabled"] = False
    assert c.post(ADMIN, json=data, headers=WRITE).status_code == 200
    public = c.get(PUBLIC)
    assert "custom" not in public.text and "cost_" not in public.text and "enabled" not in public.text
    data["models"][-1].update(enabled=True, output_micros=6_000_000)
    assert c.post(ADMIN, json={**data, "version": 3}, headers=WRITE).status_code == 200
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


def test_per_plan_exposure_and_exact_image_ceiling():
    from birds.web.cloud_pricing import image_margin

    data = deepcopy(INITIAL)
    data["models"][0].update(input_micros=720000, output_micros=4320000)
    # A model limited to Max must not inflate the cost of the other 1,000 accounts.
    data["models"][1].update(min_plan="max", plan_ids=["max"], input_micros=210000)
    data["plans"][0]["credit_cents"] = 31
    book = StoredPrice.model_validate(data)
    assert meets_margin(book)
    assert image_margin(book, 20_000, 112_360)
    assert not image_margin(book, 20_000, 112_359)
    assert image_margin(book, 89, 500)
    assert not image_margin(book, 89, 499)
    data["models"][1].update(min_plan="free", plan_ids=["free", "max"])
    assert not meets_margin(StoredPrice.model_validate(data))


def test_topup_includes_image_risk_and_old_books_remain_readable(env):
    c, db = env
    signed(c)
    data = deepcopy(INITIAL)
    data.update(topup_cents=499, published=True)
    # The previously valid price book stays readable but can't be re-published
    # until both the text and the independently configurable image rates are covered.
    db.price.update(data)
    assert c.get(PUBLIC).json()["pricing"]
    assert c.post(ADMIN, json=data, headers=WRITE).status_code == 422
    data["topup_cents"] = 500
    assert c.post(ADMIN, json=data, headers=WRITE).status_code == 200
