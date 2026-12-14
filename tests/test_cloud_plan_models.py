"""Per-plan catalogue edits via ASGI, an in-memory RPC and synthetic provider settings only."""
import json
from copy import deepcopy

import httpx
import pytest
from fastapi.testclient import TestClient

from birds.web import vault
from tests.test_accounts import make
from tests.test_admin import CODE, WRITE, signed
from tests.test_catalogue_backend import KEYS
from tests.test_cloud_prices import ADMIN, INITIAL, PUBLIC, QuoteDB

PATH = "/api/admin/birdcloud/plans/{}/models"
BASE, LEGACY = INITIAL["models"]
FACTORY = dict(BASE, id="bird-factory", label="Factory", enabled=False)
HF = dict(LEGACY, id="ext-demo", label="Demo HF", enabled=False, provider="hf", context=32768,
          vision=False, remote_model="Team/Demo:deepinfra", plan_ids=["max", "plus"],
          cached_input_micros=100000, cost_cached_input_micros=10000)
OVH = dict(BASE, id="ext-test", label="Demo OVH", provider="ovh", remote_model="Modele-123",
           vision=True, context=8192, min_plan="pro", plan_ids=["pro"])


def operations(db):
    # FakeSupabase also logs the low-level HTTP request tuples.
    return [op for op in db.calls if isinstance(op, str)]


@pytest.fixture
def env(monkeypatch):
    db = QuoteDB()
    db.price.update(published=True, models=deepcopy([BASE, FACTORY, LEGACY, HF, OVH]))
    app, _ = make(db, admin_code=CODE, accounts=True)
    keys = {"BIRD_CATALOGUE_HF_TOKEN": KEYS["BIRD_CATALOGUE_HF_TOKEN"]}
    monkeypatch.setattr(vault, "setting", keys.get)
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", lambda *_: pytest.fail("unexpected network call"))
    with TestClient(app) as c:
        yield c, db, keys


def test_configured_routes_are_admin_only_even_when_disabled(env):
    c, db, keys = env
    assert c.get(ADMIN).status_code == 401
    signed(c)
    result = c.get(ADMIN)
    assert result.json()["configured_models"] == [HF["id"]]
    assert result.json()["pricing"] == db.price and db.price["models"][3] == HF
    assert not any(key in result.text for key in KEYS.values())
    keys.update(KEYS)
    assert c.get(ADMIN).json()["configured_models"] == [HF["id"], OVH["id"]]
    keys.clear()
    assert c.get(ADMIN).json()["configured_models"] == []
    assert "configured_models" not in c.get(PUBLIC).text
    db.price["models"] = [BASE, LEGACY]
    assert "configured_models" not in c.get(ADMIN).json()
    assert "save" not in db.calls


def test_access_change_preserves_prices_and_other_grants_and_never_resurrects_dormant_access(env, capsys):
    c, db, _ = env
    signed(c)
    expected = deepcopy(db.price)
    # Remove Premium from an inherited Plus-and-up assignment. Disable the last OVH
    # assignment. Re-enable HF for Premium only, despite its prior Plus and Max settings.
    expected["models"][2]["plan_ids"] = ["plus", "max"]
    expected["models"][3].update(enabled=True, plan_ids=["pro"], min_plan="pro")
    expected["models"][4]["enabled"] = False
    expected["version"] += 1
    url = PATH.format("pro")
    change = {"version": 2, "models": [HF["id"]]}
    response = c.post(url, json=change, headers=WRITE)
    assert response.json() == {"ok": True, "pricing": expected}
    assert db.price == expected and operations(db) == ["read", "save"]
    assert c.post(url, json=change, headers=WRITE).status_code == 409
    repeated = c.post(url, json={**change, "version": 3}, headers=WRITE)
    assert repeated.json() == response.json() and operations(db) == ["read", "save", "read", "read"]
    # Empty selection keeps both base routes intact, including a disabled fallback.
    expected["models"][3]["enabled"] = False
    expected["version"] += 1
    assert c.post(url, json={"version": 3, "models": []}, headers=WRITE).json()["pricing"] == expected
    public = c.get(PUBLIC).json()["pricing"]
    assert [m["id"] for m in public["models"]] == ["bird35", LEGACY["id"]]
    assert public["models"][-1]["plan_ids"] == ["plus", "max"]
    logs = [json.loads(s) for s in capsys.readouterr().out.splitlines() if "cloud_plan_models_save" in s]
    assert [item["ok"] for item in logs] == [True, False, True, True]
    assert all(item["public"] == {"plan": "pro"} for item in logs)
    assert HF["remote_model"] not in str(logs) and HF["id"] not in str(logs)


def test_no_plan_change_without_authority_valid_membership_and_exact_version(env):
    c, db, _ = env
    url, body = PATH.format("essential"), {"version": 2, "models": [OVH["id"]]}
    assert c.post(url, json=body, headers=WRITE).status_code == 401
    signed(c)
    assert c.post(url, json=body).status_code == 403
    assert c.post(url, json=body, headers={**WRITE, "Origin": "https://other.invalid"}).status_code == 403
    assert not db.calls
    assert c.post(PATH.format("anon"), json=body, headers=WRITE).status_code == 422
    for bad in ({"models": [BASE["id"]]}, {"models": [FACTORY["id"]]}, {"models": ["unknown"]},
                {"models": [OVH["id"]] * 2}, {"models": [None]}, {"models": "ext-test"},
                {"models": [1]}, {"version": True}, {"version": "2"}, {"version": 1.0},
                {"version": 0}, {"published": False}, {"price_cents": 10}):
        assert c.post(url, json=body | bad, headers=WRITE).status_code == 422, bad
    assert c.post(url, json=body | {"version": 1}, headers=WRITE).status_code == 409
    assert "save" not in db.calls


@pytest.mark.parametrize("published", [True, False])
def test_margin_is_advisory_on_activation_and_draft_never_published(env, published):
    c, db, _ = env
    signed(c)
    db.price["models"][3]["cost_output_micros"] = HF["output_micros"]
    url, body = PATH.format("essential"), {"version": 2, "models": [HF["id"], OVH["id"]]}
    db.price["published"] = published
    price = c.post(url, json=body, headers=WRITE).json()["pricing"]
    assert db.calls.count("save") == 1 and price["published"] is published
    assert bool(c.get(PUBLIC).json()["pricing"]) is published
    assert price["models"][3]["cost_output_micros"] == price["models"][3]["output_micros"]
    assert price["models"][2] == LEGACY
    assert price["models"][3]["plan_ids"] == ["essential"]
    assert price["models"][4] == dict(OVH, min_plan="essential", plan_ids=["essential", "pro"])


@pytest.mark.parametrize("conflict", [True, False])
def test_intervening_writer_or_inconsistent_price_receipt_never_report_success(env, monkeypatch, conflict):
    c, db, _ = env
    signed(c)
    original = db.rpc

    def intercept(name, args):
        if name == "bird_cloud_pricing" and args["op"] == "save":
            if conflict:
                db.price["version"] += 1
            else:
                args["p"]["models"][0]["input_micros"] += 1
        return original(name, args)

    monkeypatch.setattr(db, "rpc", intercept)
    response = c.post(PATH.format("pro"), json={"version": 2, "models": []}, headers=WRITE)
    assert response.status_code == (409 if conflict else 503)
    assert operations(db) == ["read", "save"]
