"""No inference or billing. Real web requests with a simulated account service and provider."""
import json
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from uuid import uuid4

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
    incomplete = False
    offer_reads = 0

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
        if name == "bird_offer_snapshot":
            assert not args
            offers = [dict(id=p["id"], status="active", name=p["id"], tier="pro" if p["price_cents"] else "free",
                           price_cents=p["price_cents"], access={}) for p in self.price["plans"]]
            return httpx.Response(200, json={"ok": True, "pricing": self.price, "offers": offers})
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
        self.offer_reads += 1
        size = next(p["credit_cents"] * 10000 for p in self.price["plans"] if p["id"] == self.plan)
        offer = {"plan_id": self.plan, "month": "2026-12", "pricing": self.price, "included_micros": size,
                 "remaining_micros": min(size, self.remaining), "incomplete": self.incomplete}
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


@pytest.mark.parametrize("managed", [True, False])
@pytest.mark.parametrize("failure", [False, True])
def test_factory_only_cold_worker_never_reports_an_unconfirmed_shutdown(managed, failure):
    """A second tab can arrive during the first console read or just after a failed one."""
    app, _ = make(DB(), cloud_metering=managed, model_choice=managed, monthly_tracking=True, accounts=True)
    hosted = app.state.hosted
    hosted.extra[FACTORY] = _backend(FakeClient([]), FACTORY)
    hosted.status[FACTORY] = _Up()
    now, reads = [0.0], []
    started, release = Event(), Event()

    def read(name, args):
        assert name == "bird_models_enabled" and args["op"] == "get"
        reads.append(now[0])
        if len(reads) == 1:
            started.set()
            release.wait(10)
            if failure:
                raise RuntimeError("unavailable")
        return {"enabled": [FACTORY]}

    def pending(body, state):
        assert body["model_state"] == state and body["model_selection_pending"] is True
        assert not body["models_off"] and not body["models_paused"] and body["models"] == []

    hosted.switch = ModelSwitch(frozenset({FACTORY}), monotonic=lambda: now[0])
    hosted.switch.attach(read)
    with TestClient(app) as c, ThreadPoolExecutor(max_workers=1) as pool:
        first = pool.submit(c.get, "/api/health")
        try:
            assert started.wait(5)
            pending(c.get("/api/health").json(), "probing")
            pending(c.get("/api/auth/me", headers={"X-Bird-Boot": "chat"}).json()["health"], "probing")
            refused = c.post("/api/chat", json=MSG, headers={"X-Bird-Displayed-Model": FACTORY})
            assert refused.status_code == 503 and refused.json()["detail"]["code"] == "endpoint_down"
            assert c.post("/api/endpoint/test", json={}).json()["status"] == "endpoint_down"
        finally:
            release.set()
        initial = first.result().json()
        if failure:
            pending(initial, "down")
            now[0] = 1.99
            pending(c.get("/api/health").json(), "down")
            assert reads == [0] and not hosted.extra[FACTORY].llm.prompts
            now[0] = 2.0
        else:
            assert initial["model_state"] == "ready" and not initial["models_off"]
        healthy = c.get("/api/health").json()
        assert healthy["model_state"] == "ready" and "model_selection_pending" not in healthy
        assert [m["id"] for m in healthy["models"] if m["available"]] == [FACTORY]
        assert reads == ([0, 2] if failure else [0])
        assert not hosted.extra[FACTORY].llm.prompts


@pytest.mark.parametrize("managed", [True, False])
@pytest.mark.parametrize("local_ready", [False, True])
def test_cold_worker_does_not_mistake_a_paused_fallback_for_the_final_catalogue(managed, local_ready):
    db = DB()
    app, _ = make(db, cloud_metering=managed, model_choice=managed, monthly_tracking=True, accounts=True)
    hosted = app.state.hosted
    for key in (FULL, FACTORY):
        hosted.extra[key] = _backend(FakeClient([]), key)
        hosted.status[key] = _Up()
    if not local_ready:
        hosted.status[FULL].value = "down"
        hosted.status[FULL].paused = True
    now, reads = [0.0], []
    started, release = Event(), Event()

    def read(*_):
        reads.append(now[0])
        if len(reads) == 1:
            started.set()
            release.wait(10)
            raise RuntimeError("unavailable")
        return {"enabled": [FACTORY]}

    def fallback(body, phase):
        assert not body["models_off"] and not body["models_paused"]
        if local_ready:
            assert body["model_state"] == "ready" and "model_selection_pending" not in body
            assert [m["id"] for m in body["models"] if m["available"]] == [FULL]
        else:
            assert body["model_state"] == phase and body["model_selection_pending"]
            assert body["models"] == []

    with TestClient(app) as c, ThreadPoolExecutor(max_workers=1) as pool:
        assert sign_in(c).status_code == 200
        hosted.switch = ModelSwitch(frozenset({FULL, FACTORY}), monotonic=lambda: now[0])
        hosted.switch.attach(read)
        first = pool.submit(c.get, "/api/health")
        try:
            assert started.wait(5)
            fallback(c.get("/api/auth/me", headers={"X-Bird-Boot": "chat"}).json()["health"], "probing")
        finally:
            release.set()
        fallback(first.result().json(), "down")
        assert not hosted.on(FACTORY)
        now[0] = 2.0
        body = c.get("/api/health").json()
        assert body["model_state"] == "ready" and "model_selection_pending" not in body
        assert [m["id"] for m in body["models"] if m["available"]] == [FACTORY]
        assert reads == [0.0, 2.0] and not db.records
        assert all(not hosted.extra[k].llm.prompts for k in (FULL, FACTORY))


def test_confirmed_provider_pause_survives_failed_catalogue_refresh(env):
    c, _ = env
    assert sign_in(c).status_code == 200
    hosted = c.app.state.hosted
    hosted.status[FULL].value = "down"
    hosted.status[FULL].paused = True
    now, reply = [0.0], {"enabled": [FULL]}
    hosted.switch = ModelSwitch(monotonic=lambda: now[0])
    hosted.switch.attach(lambda *_: reply)
    for _ in range(2):
        body = c.get("/api/health").json()
        assert body["model_state"] == "down" and body["models_paused"]
        assert "model_selection_pending" not in body
        now[0] += hosted.switch.ttl
        reply.clear()


@pytest.mark.parametrize("route", [FACTORY, GPT])
def test_public_probe_neither_wakes_disabled_default_nor_calls_paid_provider(env, route):
    c, _ = env
    hosted = c.app.state.hosted
    hosted.switch.set([route])
    if route == FACTORY:
        hosted.status[route].value = "down"
    calls = []
    hosted.default.llm = hosted.extra[route].llm
    hosted.default.llm.probe = lambda *a, **kw: calls.append(1)
    assert c.post("/api/endpoint/test", json={}).json()["status"] == "endpoint_down"
    assert not calls


def test_empty_visitor_picker_is_not_a_global_shutdown(env):
    c, _ = env
    hosted = c.app.state.hosted
    hosted.switch.set([FULL])
    body = c.get("/api/health").json()
    assert not body["models"] and body["model_state"] == "down"
    assert not body["models_off"] and not body["models_paused"] and "model_selection_pending" not in body
    assert c.post("/api/chat", json=MSG).json()["detail"]["code"] != "models_disabled"
    hosted.switch.set([])
    body = c.get("/api/health").json()
    assert body["models_off"] and body["models_paused"] and body["model_state"] == "off"
    assert c.post("/api/chat", json=MSG).json()["detail"]["code"] == "models_disabled"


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
    for model in (None, FULL, GPT, BIG):
        response = c.post("/api/chat", json=MSG | ({"model": model} if model else {}),
                          headers=SELECT | {"X-Bird-Displayed-Model": model} if model else {})
        assert response.status_code == 429
        assert response.json()["detail"]["code"] == "monthly_limit_reached"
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
    db.remaining = 0
    before = db.offer_reads
    assert c.get("/api/chat/resume", params={"turn": turn}).status_code == 200
    assert db.offer_reads == before
    receipt, = db.records
    assert set(receipt) == {"model_id", "uid", "ref", "started_at", "prompt_tokens", "completion_tokens", "cached_tokens"}
    assert receipt["model_id"] == GPT and receipt["prompt_tokens"] == 50 and receipt["completion_tokens"] == 14
    assert turn not in json.dumps(receipt) and EMAIL not in json.dumps(receipt)
    assert db.usage[db.user_id(EMAIL), "2026-12-02"] == [0, 0]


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


def test_tracking_alone_cannot_unlock_a_model_and_checks_the_same_balance_for_private_chat():
    from birds.web.settings import Settings

    hosted = {"VERCEL": "1", "VERCEL_ENV": "production"}
    assert Settings.from_env(hosted).monthly_tracking
    assert not Settings.from_env(hosted | {"VERCEL_ENV": "preview"}).monthly_tracking
    assert not Settings.from_env(hosted | {"BIRD_MONTHLY_TRACKING": "0"}).monthly_tracking
    db = DB()
    db.remaining = 1
    app, _ = make(db, monthly_tracking=True, accounts=True)
    selector = app.state.hosted
    selector.switch = ModelSwitch()
    selector.extra[GPT] = _backend(FakeClient([]), GPT)
    selector.status[GPT] = _Up()

    def run(request, ctx):
        ctx.emit({"type": "answer", "content": "Bien reçu", "sources": [], "files": []})
        ctx.emit({"type": "usage", "model_id": FACTORY, "tokens_kind": "counted",
                  "prompt_tokens": 40, "completion_tokens": 12, "cached_tokens": 10})

    selector.default.model_key = FACTORY
    selector.default.run = run
    with TestClient(app) as c:
        assert c.get(USE).status_code == 401
        assert c.post("/api/chat", json=MSG).status_code == 200
        sign_in(c)
        health = c.get("/api/health").json()
        assert health["monthly_tracking"] and "cloud_usage" not in health
        assert GPT not in {r["id"] for r in health["models"]}
        assert c.post("/api/chat", json=MSG | {"model": GPT}, headers=SELECT).status_code == 409
        assert c.get(USE).json()["usage"]["percent"] == 99.99
        private = {"messages": [{"role": "user", "content": "synthetic-private-marker"}],
                   "temp": True, "temporary": True}
        sent = c.post("/api/chat", json=private)
        assert sent.status_code == 200 and "x-bird-turn" not in sent.headers
        receipt, = db.records
        assert receipt["model_id"] == "bird-factory" and receipt["prompt_tokens"] == 40
        assert "synthetic-private-marker" not in json.dumps(receipt)
        db.remaining = 0
        response = c.get(USE)
        assert "no-store" in response.headers["cache-control"]
        assert response.json()["account"] == {"email": EMAIL}
        assert response.json()["usage"]["percent"] == 100
        for body in (private, MSG, MSG | {"agent": "on"}, MSG | {"temp": True}, MSG | {"temporary": True}):
            refused = c.post("/api/chat", json=body)
            assert refused.status_code == 429 and "no-store" in refused.headers["cache-control"]
            detail = refused.json()["detail"]
            assert detail["code"] == "monthly_limit_reached" and detail["cloud_usage"] == response.json()["usage"]
            assert set(detail) == {"code", "message", "cloud_usage"}
        assert len(db.records) == 1
        assert db.usage[db.user_id(EMAIL), "2026-12-02"] == [0, 0]


@pytest.mark.parametrize("plan", ["free", "pro"])
@pytest.mark.parametrize("metering", [False, True])
def test_automatic_hosted_monthly_limit_is_independent_of_picker_and_daily_quota(plan, metering):
    db = DB()
    db.plan, db.remaining, db.incomplete = plan, 0, True
    app, _ = make(db, monthly_tracking=not metering, model_choice=False, cloud_metering=metering, accounts=True)
    app.state.hosted.default.run = lambda *_: pytest.fail("model reached")
    with TestClient(app) as c:
        sign_in(c)
        before = db.offer_reads
        response = c.post("/api/chat", json=MSG)
        assert response.status_code == 429 and response.json()["detail"]["code"] == "monthly_limit_reached"
        assert response.json()["detail"]["cloud_usage"]["incomplete"]
        assert db.offer_reads == before + 1 and not db.records
        assert not any(sum(v) for v in db.usage.values())


def test_signed_generation_blocked_without_spending_the_resume_token_or_recharging_the_day():
    app, db = make(DB(), monthly_tracking=True, accounts=True)
    tokens = []

    def run(request, ctx):
        if not request.agent_slice:
            ctx.emit({"type": "agent_start"})
            tokens.append(ctx.sign({"k": "crew_slice", "run": uuid4().hex, "slice": 2}))
        else:
            ctx.emit({"type": "usage", "model_id": FULL, "tokens_kind": "counted",
                      "prompt_tokens": 40, "completion_tokens": 12})
        ctx.emit({"type": "answer", "content": "ok"})

    app.state.hosted.default.model_key = FULL
    app.state.hosted.default.run = run
    with TestClient(app) as c:
        sign_in(c)
        assert c.post("/api/chat", json=MSG | {"agent": "on"}).status_code == 200
        resume = MSG | {"agent": "auto", "agent_slice": tokens[0]}
        db.remaining = 0
        assert c.post("/api/chat", json=resume).status_code == 429
        assert not db.records
        db.remaining = 1
        assert c.post("/api/chat", json=resume).status_code == 200
        assert c.post("/api/chat", json=resume).status_code == 409
        assert len(db.records) == 1 and db.usage[db.user_id(EMAIL), "2026-12-02"] == [0, 0]


def test_unavailable_balance_is_never_reported_as_exhausted_or_used_to_enable_a_paid_model():
    app, db = make(DB(), monthly_tracking=True, accounts=True)
    with TestClient(app) as c:
        sign_in(c)
        db.outage = True
        assert c.get(USE).json()["usage"] is None
        response = c.post("/api/chat", json=MSG)
        assert response.status_code == 503 and response.json()["detail"]["code"] == "monthly_unavailable"
        assert not db.records and not any(sum(v) for v in db.usage.values())
        assert c.post("/api/chat", json=MSG | {"model": GPT}, headers=SELECT).status_code == 409


def test_last_receipt_stops_the_next_message_title_and_studio_draft(monkeypatch):
    from birds.harness import titles

    class LastTurn(DB):
        def rpc(self, name, args):
            reply = super().rpc(name, args)
            if name == "bird_cloud_usage" and args["op"] == "record":
                self.remaining = 0
            return reply

    app, db = make(LastTurn(), monthly_tracking=True, accounts=True)
    model = app.state.hosted.default
    model.model_key = FULL
    model.llm, model.tok = object(), object()

    def run(request, ctx):
        ctx.emit({"type": "answer", "content": "ok"})
        ctx.emit({"type": "usage", "model_id": FULL, "tokens_kind": "counted",
                  "prompt_tokens": 40, "completion_tokens": 12})
        ctx.emit({"type": "final", "pending": []})

    model.run = run
    monkeypatch.setattr(titles, "propose", lambda *_a, **_kw: pytest.fail("title reached model"))
    with TestClient(app) as c:
        sign_in(c)
        first = c.post("/api/chat", json=MSG)
        ticket = next(e["title_ticket"] for e in events(first) if e["type"] == "final")
        assert c.post("/api/chat", json=MSG).status_code == 429
        assert c.post("/api/title", json={"question": "Bonjour", "ticket": ticket}).json()["source"] == "none"
        draft = c.post("/api/studio/draft", json={"description": "Un agent de veille"})
        assert draft.status_code == 429 and draft.json()["detail"]["code"] == "monthly_limit_reached"
        assert len(db.records) == 1 and db.usage[db.user_id(EMAIL), "2026-12-02"] == [0, 0]


class MonthlyPlans(DB):
    """The persisted plan still has old counters. Both of them are already exhausted."""

    def __init__(self):
        super().__init__()
        self.increments, self.feature_access = [], {}

    def rpc(self, name, args):
        if name != "bird_plan_usage":
            return super().rpc(name, args)
        self.increments.append((args["dm"], args["da"]))
        plan = dict(id=self.plan, name=self.plan, tier="free" if self.plan == "free" else "pro",
                    price_cents=0 if self.plan == "free" else 450, messages=1, agent=1, access=self.feature_access)
        self.usage.setdefault((args["uid"], args["d"]), [1, 1])
        result = super().rpc("bird_usage", dict(args, cap_m=1, cap_a=1))
        return httpx.Response(200, json=result.json() | {"plan": plan})


@pytest.mark.parametrize("plan", ["free", "essential", "plus", "pro", "max"])
def test_account_admission_only_uses_credits_even_after_both_old_caps(plan):
    app, db = make(MonthlyPlans(), monthly_tracking=True, accounts=True)
    db.plan = plan
    backend = app.state.hosted.default
    backend.model_key = FACTORY
    original = backend.run

    def run(request, ctx):
        original(request, ctx)
        ctx.emit({"type": "usage", "model_id": FACTORY, "tokens_kind": "counted",
                  "prompt_tokens": 40, "completion_tokens": 12})

    backend.run = run
    with TestClient(app) as c:
        sign_in(c)
        for endpoint in ("/api/auth/me", "/api/health"):
            quota = c.get(endpoint).json()["quota"]
            assert set(quota) == {"tier", "plan"} and quota["plan"]["id"] == plan
            assert not {"messages", "agent"} & quota["plan"].keys()
        for agent in ("auto", "on", "off"):
            payload = {"messages": [{"role": "user", "content": "équipe"}], "agent": agent}
            response = c.post("/api/chat", json=payload)
            assert response.status_code == 200 and "ratelimit-limit" not in response.headers
            feed = events(response)
            assert any(e["type"] == "agent_start" for e in feed) == (agent != "off")
            assert all("messages" not in e["quota"] for e in feed if e["type"] == "quota")
        db.feature_access = {"chat": False}
        assert c.post("/api/chat", json=MSG).status_code == 403
        db.remaining = 0
        assert c.post("/api/chat", json=MSG).status_code == 429
        assert set(db.increments) == {(0, 0)} and len(db.records) == 3
        assert all(r["model_id"] == "bird-factory" and r["prompt_tokens"] == 40 for r in db.records)


def test_studio_debits_a_monthly_receipt_only_for_a_successful_model_draft():
    from tests.test_auxiliary_prefix_cache import TOK, CachedModel

    app, db = make(MonthlyPlans(), monthly_tracking=True, accounts=True)
    backend = app.state.hosted.default
    backend.model_key, backend.tok = FULL, TOK
    backend.llm = CachedModel([json.dumps({"name": "Bilan", "instructions": "Rédige un bilan."}), "{}"])
    with TestClient(app) as c:
        sign_in(c)
        def draft():
            return c.post("/api/studio/draft", json={"description": "Un agent de bilan"})
        reply = draft()
        assert reply.status_code == 200 and reply.json()["source"] == "model"
        assert "usage" not in reply.json() and "ratelimit-limit" not in reply.headers
        assert draft().json()["source"] == "script"
        db.feature_access = {"studio": False}
        assert draft().status_code == 403
        receipt, = db.records
        assert receipt["model_id"] == "bird35" and receipt["cached_tokens"] == 2500
        assert receipt["prompt_tokens"] == 3000 and receipt["completion_tokens"] == 40
        assert set(db.increments) == {(0, 0)}
