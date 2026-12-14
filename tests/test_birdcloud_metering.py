"""No inference or billing. Real web requests with a simulated account service and provider."""
import json
from threading import Event

import httpx
import pytest
from fastapi.testclient import TestClient

from birds.harness import imagegen as IG
from birds.harness.llm import FakeClient
from birds.web import cloud_usage, models_web
from birds.web.model_switch import ModelSwitch
from tests.test_accounts import EMAIL, MSG, events, make, sign_in
from tests.test_admin import CODE, signed
from tests.test_cloud_prices import ADMIN, QuoteDB
from tests.test_models import _backend, _Up

GPT = "gpt-oss-120b"
BIG = "deepseek-v4-pro"
FACTORY = models_web.FACTORY
FULL = "bird-35b"
USE = "/api/birdcloud/usage"
SELECT = {"X-Bird-Displayed-Model": GPT, "X-Bird-Price-Version": "2"}


class DB(QuoteDB):
    plan = "plus"
    remaining = 1_080_000
    reported = None
    outage = False

    def __init__(self):
        super().__init__()
        self.sent = Event()
        self.records = []
        self.price["published"] = True
        base = self.price["models"][0]
        base.update(min_plan="essential", label="Bird Full")
        self.price["models"] += [dict(base, id="bird-factory", label="Bird Factory", min_plan="free"),
                                 dict(base, id=BIG, label="DeepSeek V4 Pro", min_plan="max")]

    def rpc(self, name, args):
        if name != "bird_cloud_usage":
            return super().rpc(name, args)
        if self.outage:
            return httpx.Response(503, json={"private": "do not leak"})
        op, params = args["op"], args["p"]
        if op == "month":
            assert not params
            return httpx.Response(200, json={"ok": True, "usage": {"month": "2026-12", "amount_micros": 0,
                                                                     "models": []}})
        assert params["uid"] == self.user_id(EMAIL)
        if op == "record":
            self.records.append(params)
            self.sent.set()
            return httpx.Response(200, json={"ok": True})
        assert op == "offer"
        size = next(p["credit_cents"] * 10000 for p in self.price["plans"] if p["id"] == self.plan)
        offer = {"plan_id": self.plan, "month": "2026-12", "pricing": self.price, "included_micros": size,
                 "remaining_micros": min(size, self.remaining)}
        return httpx.Response(200, json={"ok": True, "offer": offer})


@pytest.fixture
def env():
    db = DB()
    app, _ = make(db, cloud_metering=True, model_choice=True, admin_code=CODE, accounts=True)
    selector = app.state.hosted
    selector.switch = ModelSwitch()
    for k in (FACTORY, FULL, GPT, BIG, "bird-35b-fast"):
        selector.extra[k] = _backend(FakeClient([]), k)
        selector.status[k] = _Up()

    def run(request, ctx):
        ctx.emit({"type": "answer", "content": "Bien reçu", "sources": [], "files": []})
        ctx.emit({"type": "usage", "model_id": GPT, "tokens_kind": "counted",
                  "prompt_tokens": 40, "completion_tokens": 12, "cached_tokens": 10})
        ctx.emit({"type": "final", "pending": ["suggestions"]})
        ctx.emit({"type": "usage", "model_id": GPT, "tokens_kind": "counted",
                  "prompt_tokens": 50, "completion_tokens": 14, "cached_tokens": 10, "reasoning_tokens": 8})
    selector.extra[GPT].run = run
    with TestClient(app) as c:
        yield c, db


def test_chat_summary_is_private_and_skips_image_history(env, monkeypatch):
    client, _ = env
    url = USE + "?summary=true"
    assert client.get(url).status_code == 401
    sign_in(client)
    usage = client.get(USE).json()
    monkeypatch.setattr(client.app.state, "image_generation", lambda _: pytest.fail("unnecessary image lookup"),
                        raising=False)
    res = client.get(url)
    assert res.status_code == 200 and res.headers["vary"] == "Cookie"
    assert "no-store" in res.headers["cache-control"].split(", ")
    assert res.json() == {"ok": True, "account": {"email": EMAIL}, "usage": usage["usage"]}


def test_only_eligible_models_are_listed_and_switching_cannot_override_the_tier(env):
    c, db = env
    assert c.get(USE).status_code == 401
    assert [m["id"] for m in c.get("/api/health").json()["models"]] == [FACTORY]
    assert c.post("/api/chat", json=MSG | {"model": GPT}, headers=SELECT).status_code == 409
    sign_in(c)
    for plan, keys in [("free", [FACTORY]), ("essential", [FULL]),
                       ("plus", [FULL, GPT]), ("pro", [FULL, GPT]), ("max", [FULL, GPT, BIG])]:
        db.plan = plan
        health = c.get("/api/health").json()
        assert {m["id"] for m in health["models"]} == set(keys)
        assert not any("rate" in m for m in health["models"])
        assert [r["label"] for r in health["models"]].count("Bird35B") == 1
        assert health["models"][0]["default"]
        if FULL in keys:
            headers = SELECT | {"X-Bird-Displayed-Model": FACTORY}
            assert c.post("/api/chat", json=MSG | {"model": FACTORY}, headers=headers).status_code == 409
        public = c.get(USE).json()["usage"]
        assert set(public) == {"percent", "month", "simulation", "version"}
        assert public == health["cloud_usage"]
        if plan == "plus":
            assert public["percent"] == 50
        if plan != "max":
            assert c.post("/api/chat", json=MSG | {"model": BIG},
                          headers=SELECT | {"X-Bird-Displayed-Model": BIG}).status_code == 409
    db.remaining = 0
    assert c.get(USE).json()["usage"]["percent"] == 100
    assert c.post("/api/chat", json=MSG | {"model": GPT}, headers=SELECT).status_code == 409
    assert not db.records


def test_cumulative_usage_once_per_signed_in_turn_and_no_rebilling_on_stream_resume(env):
    c, db = env
    sign_in(c)
    for version in ("", "1", "3"):
        assert c.post("/api/chat", json=MSG | {"model": GPT},
                      headers=SELECT | {"X-Bird-Price-Version": version}).status_code == 409
    response = c.post("/api/chat", json=MSG | {"model": GPT}, headers=SELECT)
    assert response.status_code == 200 and db.sent.wait(2)
    assert [e["prompt_tokens"] for e in events(response) if e["type"] == "usage"] == [40, 50]
    turn = response.headers["x-bird-turn"]
    assert c.get("/api/chat/resume", params={"turn": turn}).status_code == 200
    receipt, = db.records
    assert set(receipt) == {"model_id", "uid", "ref", "started_at", "prompt_tokens", "completion_tokens", "cached_tokens"}
    assert receipt["model_id"] == GPT and receipt["prompt_tokens"] == 50 and receipt["completion_tokens"] == 14
    assert turn not in json.dumps(receipt) and EMAIL not in json.dumps(receipt)
    assert db.usage[db.user_id(EMAIL), "2026-12-02"][0] == 1


def test_no_explicit_choice_without_a_confirmed_plan_and_current_prices(env):
    c, db = env
    sign_in(c)
    for field in ("published", "malformed", "outage"):
        db.price["published"] = field != "published"
        db.price["models"][1]["cost_input_micros"] = -1 if field == "malformed" else 37000
        db.outage = field == "outage"
        assert c.post("/api/chat", json=MSG | {"model": GPT}, headers=SELECT).status_code == 409
        assert c.get(USE).json()["usage"] is None
        health = c.get("/api/health").json()
        assert health["models"] == [] and health["cloud_usage"] == {"unavailable": True}
    assert not db.records


def test_usage_storage_is_disabled_by_default_and_the_admin_view_is_private(env, monkeypatch):
    c, db = env
    assert c.get(ADMIN).status_code == 401
    signed(c)
    assert c.get(ADMIN).json()["usage"]["models"] == []
    app, _ = make(db, model_choice=True)
    with TestClient(app) as other:
        assert other.get(USE).status_code == 404
        sign_in(other)
        assert other.post("/api/chat", json=MSG).status_code == 200
        assert "cloud_usage" not in other.get("/api/health").json()
        assert not db.records


def test_signed_resume_preserves_reference_but_official_provider_totals_only():
    first = cloud_usage.ChatMeter("opaque", FACTORY)
    saved = first.signed_fields()
    recorded = []
    def rpc(_name, args):
        recorded.append(args["p"])
        return {"ok": True}
    first.finish(rpc, True)
    assert not recorded
    resumed = cloud_usage.ChatMeter("opaque", FACTORY, saved)
    resumed.observe({"type": "usage", "tokens_kind": "counted", "prompt_tokens": 42, "completion_tokens": 5})
    resumed.finish(rpc, True)
    assert recorded[0]["ref"] == first.ref["ref"] and recorded[0]["model_id"] == "bird-factory"
    for patch in ({"tokens_kind": "estimated"}, {"prompt_tokens": False}, {"completion_tokens": -1},
                  {"model_switched": True}, {"cached_tokens": 43}):
        meter = cloud_usage.ChatMeter("opaque", FULL)
        meter.observe({"type": "usage", "tokens_kind": "counted", "prompt_tokens": 42, "completion_tokens": 5} | patch)
        meter.finish(rpc, True)
        assert "prompt_tokens" not in recorded[-1] and recorded[-1]["model_id"] == "bird35"


def test_image_meter_counts_only_generated_outputs_in_addition_to_multimodal_receipt():
    meter = cloud_usage.ChatMeter("opaque", FULL)
    for endpoint in [IG.BUILTIN, IG.edit_endpoint(IG.BUILTIN), IG.BUILTIN]:
        meter.observe_image(endpoint, provider="fal-ai" if meter.images < 2 else "unknown", width=1024, height=1024)
    meter.observe({"type": "usage", "tokens_kind": "counted", "prompt_tokens": 900, "completion_tokens": 6})
    actual = []
    meter.finish(lambda _n, p: actual.append(p["p"]) or {"ok": True}, True)
    receipt, = actual
    assert receipt["images"] == 3 and receipt["image_unknown"] == 1
    assert receipt["image_cost_micros"] == 50000 and receipt["prompt_tokens"] == 900


def test_temporary_chat_has_no_replay_and_only_a_content_free_estimate(env):
    c, db = env
    sign_in(c)
    body = {"messages": [{"role": "user", "content": "synthetic-private-marker"}], "model": GPT,
            "temp": True, "temporary": True}
    response = c.post("/api/chat", json=body, headers=SELECT)
    assert response.status_code == 200 and db.sent.wait(2)
    assert "x-bird-turn" not in response.headers
    record, = db.records
    assert record["prompt_tokens"] == 50 and "private-marker" not in json.dumps(record)


def test_estimates_only_cannot_unlock_a_model_or_block_sending_or_meter_a_temporary_chat():
    from birds.web.settings import Settings

    hosted = {"VERCEL": "1", "VERCEL_ENV": "production"}
    assert Settings.from_env(hosted).monthly_tracking
    assert not Settings.from_env(hosted | {"VERCEL_ENV": "preview"}).monthly_tracking
    assert not Settings.from_env(hosted | {"BIRD_MONTHLY_TRACKING": "0"}).monthly_tracking
    db = DB()
    db.remaining = 0
    app, _ = make(db, monthly_tracking=True, accounts=True)
    selector = app.state.hosted
    selector.switch = ModelSwitch()
    selector.extra[GPT] = _backend(FakeClient([]), GPT)
    selector.status[GPT] = _Up()

    def run(request, ctx):
        ctx.emit({"type": "answer", "content": "Bien reçu", "sources": [], "files": []})
        ctx.emit({"type": "usage", "model_id": FACTORY, "tokens_kind": "counted",
                  "prompt_tokens": 40, "completion_tokens": 12, "cached_tokens": 10})

    selector.default.run = run
    with TestClient(app) as c:
        assert c.get(USE).status_code == 401
        assert c.post("/api/chat", json=MSG).status_code == 200
        sign_in(c)
        health = c.get("/api/health").json()
        assert health["monthly_tracking"] and "cloud_usage" not in health
        assert GPT not in {r["id"] for r in health["models"]}
        assert c.post("/api/chat", json=MSG | {"model": GPT}, headers=SELECT).status_code == 409
        response = c.get(USE)
        assert "no-store" in response.headers["cache-control"]
        assert response.json()["account"] == {"email": EMAIL}
        assert response.json()["usage"]["percent"] == 100
        assert c.post("/api/chat", json=MSG | {"temp": True, "temporary": True}).status_code == 200
        assert not db.records
        assert c.post("/api/chat", json=MSG).status_code == 200 and db.sent.wait(2)
        receipt, = db.records
        assert receipt["model_id"] == "bird-factory" and receipt["prompt_tokens"] == 40
