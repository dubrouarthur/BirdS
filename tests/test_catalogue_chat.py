"""Public and private catalogues, entitlement changes and explicit provider selection over real ASGI requests."""
from copy import deepcopy

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from birds.harness.llm import EndpointError, FakeClient
from birds.web import endpoint, models_web, vault
from birds.web.backends import HarnessBackend
from birds.web.cloud_pricing import ModelRate
from birds.web.model_switch import ModelSwitch
from tests.test_accounts import MSG, events, make, sign_in
from tests.test_admin import CODE, WRITE, signed
from tests.test_birdcloud_metering import DB
from tests.test_catalogue_backend import KEYS
from tests.test_cloud_prices import ADMIN, INITIAL, PUBLIC
from tests.test_models import _backend, _Up

HF = dict(INITIAL["models"][0], id="ext-demo", label="Demo HF", provider="hf",
          remote_model="Team/Demo:deepinfra", context=32768, vision=False, plan_ids=["free", "max"])
OVH = HF | {"remote_model": "Modele-123", "provider": "ovh", "label": "Demo OVH", "vision": True}


@pytest.mark.parametrize("bad", [
    {"provider": "proxy"}, {"remote_model": "https://example.invalid"}, {"remote_model": "Team/Demo:cheapest"},
    {"label": "Bird35B"}, {"context": True}, {"plan_ids": []}, {"plan_ids": ["pro"]},
    {"plan_ids": ["free", "free"]}, {"plan_ids": ["free", "anon"]}, {"id": "bird35"}, {"id": "ext-"},
    {"api_key": "synthetic"}, {"vision": None}, {"base_url": "https://example.invalid"},
])
def test_route_configuration_is_explicit(bad):
    with pytest.raises(ValidationError):
        ModelRate.model_validate(HF | bad)


@pytest.mark.parametrize("rate", [HF, OVH], ids=["hf", "ovh"])
@pytest.mark.parametrize("managed", [False, True])
def test_switches_require_current_publication_membership_and_an_explicit_action(monkeypatch, rate, managed):
    db = DB()
    db.plan = "free"
    app, _ = make(db, monthly_tracking=True, model_choice=managed, cloud_metering=managed,
                  admin_code=CODE, accounts=True)
    keys = KEYS.copy()
    monkeypatch.setattr(vault, "setting", keys.get)
    arrivals = []

    def synthetic_run(self, request, ctx):
        arrivals.append((self.model, request.atelier_turn, self.images))
        ctx.emit({"type": "answer", "content": "Bien reçu", "sources": [], "files": []})
        ctx.emit({"type": "usage", **self.model_fields(), "tokens_kind": "counted",
                  "prompt_tokens": 35, "completion_tokens": 12})

    monkeypatch.setattr(HarnessBackend, "run", synthetic_run)
    with TestClient(app) as admin, TestClient(app) as c:
        signed(admin)
        book = deepcopy(db.price)
        book["models"].append(rate)
        saved = admin.post(ADMIN, headers=WRITE, json=book)
        assert saved.status_code == 200, saved.text
        version = saved.json()["pricing"]["version"]
        headers = {"X-Bird-Displayed-Model": rate["id"], "X-Bird-Price-Version": str(version)}
        body = MSG | {"model": rate["id"]}

        def send(h):
            return c.post("/api/chat", headers=h, json=body)

        def rows():
            return [r for r in c.get("/api/health").json()["models"] if r["id"] == rate["id"]]

        assert not rows() and send(headers).status_code == 409
        quote = c.get(PUBLIC)
        assert rate["remote_model"] not in quote.text and "cost_" not in quote.text
        assert quote.json()["pricing"]["models"][-1]["plan_ids"] == ["free", "max"]
        sign_in(c)
        health = c.get("/api/health").json()
        assert health["model_choice"] and health["catalog_version"] == version
        assert ("cloud_usage" in health) == managed
        assert rows()[0]["label"] == rate["label"]
        assert not rows()[0]["default"]
        assert send({}).status_code == 409
        assert send(headers | {"X-Bird-Price-Version": "1"}).status_code == 409
        assert send(headers | {"X-Bird-Displayed-Model": "bird-35b"}).status_code == 409
        for plan in ("essential", "plus", "pro"):
            db.plan = plan
            assert not rows() and send(headers).status_code == 409
        db.plan = "max"
        assert rows()
        keys.clear()
        assert not rows() and send(headers).status_code == 409
        keys.update(KEYS)
        db.plan = "free"
        assert not arrivals and not db.records
        response = send(headers)
        assert response.status_code == 200, response.text
        assert arrivals == [(rate["remote_model"], None, rate["vision"])]
        assert db.sent.wait(2) and len(db.records) == 1
        assert db.records[0]["model_id"] == rate["id"]
        assert rate["remote_model"] not in response.text and not any(k in response.text for k in keys.values())
        usage, = [e for e in events(response) if e["type"] == "usage"]
        assert usage["model_id"] == rate["id"] and usage["model_label"] == rate["label"]
        # A stale tab may not silently change provider while preserving the name or model ID.
        newer = deepcopy(db.price)
        newer["models"][-1] = OVH if rate == HF else HF
        assert admin.post(ADMIN, headers=WRITE, json=newer).status_code == 200
        assert send(headers).status_code == 409 and len(arrivals) == 1


@pytest.mark.parametrize("fail", [False, True])
def test_temporary_partner_request_has_its_own_meter_and_cannot_change_bird_status(monkeypatch, fail):
    db = DB()
    db.plan = "free"
    db.price["models"].append(HF)
    app, _ = make(db, monthly_tracking=True, model_choice=False, cloud_metering=False, accounts=True)
    monkeypatch.setattr(vault, "setting", KEYS.get)
    notes = []
    monkeypatch.setattr(endpoint, "note_model_state", notes.append)
    monkeypatch.setattr(endpoint, "model_state", lambda _: "ready" if fail else "down")

    def run(self, request, ctx):
        if fail:
            raise EndpointError("endpoint_down", "synthetic outage")
        ctx.emit({"type": "answer", "content": "Bien reçu", "sources": [], "files": []})
        ctx.emit({"type": "usage", **self.model_fields(), "tokens_kind": "counted",
                  "prompt_tokens": 23, "completion_tokens": 4})

    monkeypatch.setattr(HarnessBackend, "run", run)
    with TestClient(app) as c:
        sign_in(c)

        def default_row():
            return next(m for m in c.get("/api/health").json()["models"] if m["default"])

        bird = default_row()
        assert bird["id"] == models_web.DEFAULT and bird["available"] is fail
        headers = {"X-Bird-Displayed-Model": HF["id"], "X-Bird-Price-Version": str(db.price["version"])}
        body = {"messages": [{"role": "user", "content": "synthetic-private-marker"}],
                "model": HF["id"], "temp": True, "temporary": True}
        response = c.post("/api/chat", headers=headers, json=body)
        assert response.status_code == 200 and "x-bird-turn" not in response.headers
        assert any(e.get("code") == "endpoint_down" for e in events(response)) == fail
        if not fail:
            assert db.sent.wait(2)
            record, = db.records
            assert record["model_id"] == HF["id"] and record["prompt_tokens"] == 23
            assert "synthetic-private-marker" not in str(record)
        assert not notes and default_row() == bird


@pytest.mark.parametrize("primary", ["bird-35b", models_web.FACTORY])
def test_publishing_a_partner_preserves_the_automatic_bird_route(monkeypatch, primary):
    db = DB()
    db.plan = "free"
    db.price["models"][0]["min_plan"] = "free"  # both Bird35B routes are priced on this plan
    db.price["models"].append(HF)
    app, _ = make(db, monthly_tracking=True, model_choice=False, cloud_metering=False, accounts=True)
    selector = app.state.hosted
    selector.switch = ModelSwitch()
    selector.default.llm = FakeClient([])
    selector.status[models_web.DEFAULT] = _Up("down")
    for key in ("bird-35b", models_web.FACTORY):
        selector.extra[key] = _backend(FakeClient([]), key)
        selector.status[key] = _Up("ready" if key == primary or key == models_web.FACTORY else "down")
    keys, arrivals = {}, []
    monkeypatch.setattr(vault, "setting", keys.get)

    def run(self, request, ctx):
        arrivals.append(self.model_key)
        ctx.emit({"type": "answer", "content": "Bien reçu", "sources": [], "files": []})

    monkeypatch.setattr(HarnessBackend, "run", run)
    with TestClient(app) as c:
        sign_in(c)
        before = c.get("/api/health").json()
        original, = [r for r in before["models"] if r["default"]]
        assert original["id"] == primary and original["available"] and not before["model_choice"]
        keys.update(KEYS)
        after = c.get("/api/health").json()
        assert after["model_choice"] and after["model_state"] == before["model_state"] == "ready"
        assert after["model_label"] == before["model_label"] == "Bird35B"
        assert [r["id"] for r in after["models"]] == [primary, HF["id"]]
        assert [r for r in after["models"] if r["default"]] == [original]
        if primary == models_web.FACTORY:
            assert c.post("/api/chat", json=MSG).status_code == 409
        headers = {"X-Bird-Displayed-Model": primary} if primary == models_web.FACTORY else {}
        assert c.post("/api/chat", headers=headers, json=MSG).status_code == 200
        assert arrivals == [primary]


def test_real_shortlist_from_admin_plan_to_chat_and_receipt(monkeypatch):
    """The hosted defaults use monthly tracking without the legacy global picker."""
    from tests.test_catalogue_backend import apache_models

    db = DB()
    oss, qwen = apache_models()
    db.price["models"] = [dict(m, min_plan="free") for m in db.price["models"]
                          if m["id"] in {"bird35", "bird-factory"}] + [oss, qwen]
    app, _ = make(db, monthly_tracking=True, model_choice=False, cloud_metering=False,
                  admin_code=CODE, accounts=True)
    cloud = {"VERCEL": "1", "VERCEL_ENV": "production", "HF_TOKEN": "hf_fictitious000000"}
    monkeypatch.setattr(vault, "setting", cloud.get)
    arrivals = []

    def synthetic_run(self, request, ctx):
        arrivals.append((self.model, self.images))
        ctx.emit({"type": "answer", "content": "OK", "sources": [], "files": []})
        ctx.emit({"type": "usage", **self.model_fields(), "tokens_kind": "counted",
                  "prompt_tokens": 700, "completion_tokens": 50})

    monkeypatch.setattr(HarnessBackend, "run", synthetic_run)
    with TestClient(app) as admin, TestClient(app) as c:
        signed(admin)
        settings = admin.get(ADMIN).json()
        assert settings["configured_models"] == [oss["id"], qwen["id"]]

        def offered():
            health = c.get("/api/health").json()
            return [r["id"] for r in health["models"] if r["id"].startswith("ext-") and r["available"]]

        assert offered() == []
        sign_in(c)
        for plan, expected in (("free", []), ("essential", []), ("plus", [oss["id"]]),
                               ("pro", [oss["id"], qwen["id"]]), ("max", [oss["id"], qwen["id"]])):
            db.plan = plan
            assert offered() == expected
        version = settings["pricing"]["version"]
        db.plan = "pro"
        change = admin.post("/api/admin/birdcloud/plans/pro/models", headers=WRITE,
                            json={"version": version, "models": [qwen["id"]]})
        assert change.status_code == 200 and offered() == [qwen["id"]]
        public = c.get(PUBLIC).json()["pricing"]
        assert {m["id"]: m["plan_ids"] for m in public["models"] if m["id"].startswith("ext-")} == {
            oss["id"]: ["plus", "max"], qwen["id"]: ["pro", "max"]}

        def send(key, revision):
            return c.post("/api/chat", json=MSG | {"model": key}, headers={
                "X-Bird-Displayed-Model": key, "X-Bird-Price-Version": str(revision)})

        assert send(oss["id"], version).status_code == 409
        assert send(oss["id"], version + 1).status_code == 409
        assert send(qwen["id"], version).status_code == 409
        assert arrivals == [] and db.records == []
        assert send(qwen["id"], version + 1).status_code == 200
        assert arrivals == [(qwen["remote_model"], True)] and db.sent.wait(2)
        assert [row["model_id"] for row in db.records] == [qwen["id"]]
        assert db.records[0]["prompt_tokens"] == 700
        db.remaining = 0
        assert offered() == []
        exhausted = send(qwen["id"], version + 1)
        assert exhausted.status_code == 429 and exhausted.json()["detail"]["code"] == "monthly_limit_reached"
        assert len(arrivals) == 1


@pytest.mark.parametrize(("downgrade", "agent"), [("plus", "on"), ("free", "off")])
def test_partner_downgrade_at_admission_blocks_transfer_without_daily_charge(monkeypatch, downgrade, agent):
    changes, arrivals = [], []

    class DowngradeDB(DB):
        plan = "max"

        def rpc(self, name, args):
            if name != "bird_plan_usage":
                return super().rpc(name, args)
            dm, da = args["dm"], args["da"]
            if getattr(self, "downgrade_next", False):
                self.downgrade_next = False
                # The earlier monthly offer was still Max. This snapshot wins under the assignment lock.
                self.plan = downgrade
            if dm or da:
                changes.append((dm, da))
            cents = next(p["price_cents"] for p in self.price["plans"] if p["id"] == self.plan)
            plan = dict(id=self.plan, name=self.plan, tier="pro" if cents else "free",
                        price_cents=cents, messages=10, agent=5)
            result = super().rpc("bird_usage", dict(args, cap_m=10, cap_a=5))
            return httpx.Response(200, json=result.json() | {"plan": plan})

    db = DowngradeDB()
    db.price["models"].append(HF | {"min_plan": "max", "plan_ids": ["max"]})
    app, _ = make(db, monthly_tracking=True, model_choice=False, cloud_metering=False, accounts=True)
    monkeypatch.setattr(vault, "setting", KEYS.get)
    monkeypatch.setattr(HarnessBackend, "run", lambda *args: arrivals.append("partner"))
    monkeypatch.setattr(app.state.hosted.default, "run", lambda *args: arrivals.append("fallback"))
    with TestClient(app) as c:
        assert sign_in(c).status_code == 200
        health = c.get("/api/health").json()
        assert any(row["id"] == HF["id"] and row["available"] for row in health["models"])
        counters, = db.usage.values()
        counters[:] = [2, 1]
        db.downgrade_next = True
        headers = {"X-Bird-Displayed-Model": HF["id"], "X-Bird-Price-Version": str(health["catalog_version"])}
        for _ in range(2):  # an unchanged tab retries, now rejected before the reservation
            response = c.post("/api/chat", json=MSG | {"model": HF["id"], "agent": agent}, headers=headers)
            assert response.status_code == 409 and response.json()["detail"]["code"] == "cloud_price_changed"
            assert changes == []
            assert list(db.usage.values()) == [[2, 1]]
            assert not arrivals and not db.records
        assert all(row["id"] != HF["id"] for row in c.get("/api/health").json()["models"])
