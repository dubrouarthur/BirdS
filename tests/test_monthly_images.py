"""BirdCloud image admission, using fake account, price-book and image services only."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Barrier
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from birds.harness import guard
from birds.harness import imagegen as ig
from birds.harness.tools.image import generate_image
from birds.web import images_web
from birds.web.accounts import Member
from birds.web.admin_images import active_rates
from birds.web.cloud_usage import ChatMeter
from birds.web.subscriptions import Limits
from tests.test_account_plan_quota import PLAN, Plans
from tests.test_accounts import Model, make, sign_in
from tests.test_cloud_prices import INITIAL
from tests.test_imagegen import KEY, Provider, ctx, fal_answer


class ImagePlans(Plans):
    def __init__(self):
        super().__init__()
        self.plan = dict(PLAN, id="plus", tier="free", price_cents=500, access={"images": 1})
        self.receipts = []
        self.remaining = 1_000_000

    def rpc(self, name, args):
        if name != "bird_cloud_usage":
            return super().rpc(name, args)
        if args["op"] == "record":
            self.receipts.append(args["p"])
            return httpx.Response(200, json={"ok": True})
        assert args["op"] == "offer"
        price = dict(INITIAL, published=True)
        offer = {"plan_id": "plus", "month": "2026-12", "pricing": price,
                 "included_micros": 2160000, "remaining_micros": self.remaining}
        return httpx.Response(200, json={"ok": True, "offer": offer})


@pytest.fixture
def provider(monkeypatch):
    monkeypatch.setattr(guard, "resolve", lambda h: ["93.184.216.34"])
    monkeypatch.setattr(ig, "key_of", lambda ep: KEY)
    monkeypatch.setattr(ig, "active", lambda *_: ig.BUILTIN)
    monkeypatch.setattr(ig, "QUOTA", ig.Quota(total=3))
    return Provider(fal_answer())


def test_replaying_a_signed_pause_cannot_debit_the_same_image_twice():
    """A lost acknowledgement can leave a valid signed continuation in another worker."""
    ledger, attempts = {}, []

    def record(name, body):
        assert name == "bird_cloud_usage" and body["op"] == "record"
        receipt = body["p"]
        attempts.append(receipt)
        ledger.setdefault(receipt["ref"], receipt)
        if len(attempts) == 1:
            raise TimeoutError("acknowledgement lost after commit")
        return {"ok": True}

    signed = ChatMeter("member", "bird-35b").signed_fields()
    for _ in range(2):
        resumed = ChatMeter("member", "bird-35b", signed)
        resumed.observe_image(ig.BUILTIN, provider="fal-ai", width=1024, height=1024)
        next_step = resumed.signed_fields()
        resumed.finish(record, finished=False)
    assert len(attempts) == 2 and attempts[0] == attempts[1] and len(ledger) == 1
    # A later step can produce a different image at the same price.
    second = ChatMeter("member", "bird-35b", next_step)
    second.observe_image(ig.BUILTIN, provider="fal-ai", width=1024, height=1024)
    last_step = second.signed_fields()
    second.finish(record, finished=True)
    final = ChatMeter("member", "bird-35b", last_step)
    final.observe(dict(type="usage", tokens_kind="counted", prompt_tokens=2500, completion_tokens=20))
    final.finish(record, finished=True)
    assert len(ledger) == 3
    assert sum(row.get("image_amount_micros", 0) for row in ledger.values()) == 66_668
    assert ledger[signed["cloud_ref"]["ref"]]["prompt_tokens"] == 2500


def test_admin_image_price_and_chat_use_the_same_last_credits(monkeypatch, provider, tmp_path):
    endpoint = replace(ig.BUILTIN, cost_micros=20_000, price_micros=48_000)
    monkeypatch.setattr(ig, "active", lambda *_: endpoint)
    rate = active_rates(SimpleNamespace(get=lambda fresh: [], reachable=True))[0]
    assert rate == {"cost_micros": 20_000, "price_micros": 48_000}

    class LastCredits(ImagePlans):
        def rpc(self, name, args):
            result = super().rpc(name, args)
            if name == "bird_cloud_usage" and args["op"] == "record":
                receipt = args["p"]
                price = INITIAL["models"][0]
                tokens = (receipt["prompt_tokens"] * price["input_micros"]
                          + receipt["completion_tokens"] * price["output_micros"])
                self.remaining -= receipt["image_amount_micros"] + tokens // 1_000_000
            return result

    def run(self, request, run_ctx):
        generate_image({"prompt": "Un paysage de campagne"}, ctx(tmp_path, provider))
        run_ctx.emit({"type": "answer", "content": "OK"})
        run_ctx.emit(dict(type="usage", tokens_kind="counted", prompt_tokens=1000, completion_tokens=100))

    monkeypatch.setattr(Model, "tools", ["generate_image"])
    monkeypatch.setattr(Model, "model_key", "bird-35b", raising=False)
    monkeypatch.setattr(Model, "run", run)
    db = LastCredits()
    db.remaining = 48_000 + 360 + 216
    app, _ = make(db, monthly_tracking=True, accounts=True, total_daily_images=3)
    monkeypatch.setattr(ig, "QUOTA", ig.Quota(total=3))
    posted = {"messages": [{"role": "user", "content": "Une vue de la campagne"}]}
    with TestClient(app) as c:
        sign_in(c)
        assert c.get("/api/health").json()["image_generation"]["enabled"]
        assert c.post("/api/chat", json=posted).status_code == 200
        receipt, = db.receipts
        assert receipt["image_amount_micros"] == rate["price_micros"] and db.remaining == 0
        assert not c.get("/api/health").json()["image_generation"]["enabled"]
        assert c.get("/api/birdcloud/usage?summary=true").json()["usage"]["percent"] == 100
        refusal = c.post("/api/chat", json=posted)
        assert refusal.status_code == 429 and refusal.json()["detail"]["code"] == "monthly_limit_reached"
        assert len(provider.seen) == len(db.receipts) == 1


def test_monthly_chat_uses_receipts_and_global_guard_instead_of_two_daily_caps(monkeypatch, provider, tmp_path):
    cards = []

    def run(self, request, run_ctx):
        tool = ctx(tmp_path, provider)
        for _ in range(2):
            generate_image({"prompt": "Un paysage de campagne"}, tool)
            cards.append(tool.step_info["widget"])
        run_ctx.emit({"type": "answer", "content": "OK"})
        run_ctx.emit({"type": "usage", "tokens_kind": "counted", "prompt_tokens": 23, "completion_tokens": 15})

    monkeypatch.setattr(Model, "tools", ["generate_image"])
    monkeypatch.setattr(Model, "model_key", "bird-35b", raising=False)
    monkeypatch.setattr(Model, "run", run)
    db = ImagePlans()
    app, _ = make(db, monthly_tracking=True, accounts=True, pro_daily_images=1, total_daily_images=3)
    # A local global guard, independent of the mock account store.
    monkeypatch.setattr(ig, "QUOTA", ig.Quota(total=3))
    posted = {"messages": [{"role": "user", "content": "Deux vues de la campagne"}]}
    with TestClient(app) as c:
        assert sign_in(c).status_code == 200
        assert c.get("/api/health").json()["image_generation"]["enabled"]
        for _ in range(2):
            assert c.post("/api/chat", json=posted).status_code == 200
        assert [x["state"] for x in cards] == ["ok", "ok", "ok", "quota"]
        assert cards[-1]["cap"] == "deployment" and len(provider.seen) == 3
        assert not any("limit" in card or "left" in card for card in cards[:3])
        assert [(x["images"], x["image_cost_micros"]) for x in db.receipts] == [(2, 40000), (1, 20000)]
        db.remaining = 33_333
        assert not c.get("/api/health").json()["image_generation"]["enabled"]
        db.remaining = 1000000
        monkeypatch.setattr(ig, "active", lambda *_: replace(ig.BUILTIN, model="other/model"))
        assert not c.get("/api/health").json()["image_generation"]["enabled"]
        assert c.post("/api/chat", json=posted).status_code == 200
        assert cards[-1]["cap"] == "closed" and len(provider.seen) == 3


def caller(*, amount=33_334, access=None, uid="member", plan=None):
    member = Member("member", "member@example.invalid", "pro")
    offer = dict(uid=uid, plan_id="plus", remaining_micros=amount, rates={"bird35": {}})
    plan = Limits.model_validate(dict(PLAN, id="plus", access=access or {}) | (plan or {}))
    meter = ChatMeter(member.id, "bird-35b")
    who = images_web.monthly_caller(ig.Caller("private", 1), member, plan, offer, meter)
    return who, meter


@pytest.mark.parametrize("change", [
    {"uid": "other"}, {"access": {"images": 0}}, {"access": {"chat": False}},
    {"plan": {"id": "free"}}, {"plan": {"price_cents": 0}}, {"plan": {"id": "essential"}},
    {"amount": 33_333}, {"amount": 0},
])
def test_closed_without_matching_paid_access_and_enough_remaining(change, provider):
    who, meter = caller(**change)
    assert who.closed and not who.reserve_image and not meter.images
    assert images_web.monthly_access(None, None, {}) == (None, 0)


def test_same_turn_budget_reserves_in_flight_requests_and_uses_actual_receipt(provider, tmp_path):
    who, meter = caller(amount=66_668)
    assert who.limit == 0 and not who.closed
    quoted = ig.ImageRoute.of(ig.BUILTIN)
    release_one = who.reserve_image(quoted, 1024, 1024)
    release_two = who.reserve_image(quoted, 1024, 1024)
    with pytest.raises(ig.ImageError, match="monthly"):
        who.reserve_image(quoted, 1024, 1024)
    release_one()
    release_two()
    provider.plan = [httpx.Response(200, json=fal_answer(), headers={"X-Fal-Billable-Units": "2"})]
    token = ig.begin(who)
    try:
        tool = ctx(tmp_path, provider)
        generate_image({"prompt": "Un lac"}, tool)
        with pytest.raises(ig.ImageError, match="monthly"):
            generate_image({"prompt": "Un autre lac"}, tool)
    finally:
        ig.end(token)
    assert meter.image_amount == 66_668 and len(provider.seen) == 1
    assert ig.QUOTA.take(who)[0] and ig.QUOTA.take(who)[0]  # refused request wasn't charged to global guard


def test_parallel_tools_cannot_each_reserve_the_last_image(provider):
    who, _ = caller()
    start = Barrier(2, timeout=5)

    def reserve():
        start.wait()
        try:
            return who.reserve_image(ig.ImageRoute.of(ig.BUILTIN), 1024, 1024)
        except ig.ImageError as exc:
            return exc.code

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = [job.result(timeout=6) for job in [pool.submit(reserve), pool.submit(reserve)]]
    assert results.count("monthly_limit_reached") == 1
    next(release for release in results if callable(release))()


def test_failed_edit_releases_its_estimate_and_next_edit_uses_its_own_price(provider, tmp_path):
    who, meter = caller(amount=50_000)
    provider.plan = [httpx.Response(503), fal_answer()]
    token = ig.begin(replace(who, edit_requested=True, references=(fal_answer()["images"][0]["url"],)))
    tool = ctx(tmp_path, provider)
    try:
        with pytest.raises(ig.ImageError):
            generate_image({"prompt": "Retouche le ciel"}, tool)
        assert not meter.images
        generate_image({"prompt": "Retouche le ciel"}, tool)
    finally:
        ig.end(token)
    assert meter.image_amount == 50_000 and meter.images == 1 and len(provider.seen) == 2


def test_final_route_is_checked_again_and_edit_cannot_borrow_the_generation_rate(monkeypatch, provider, tmp_path):
    who, meter = caller()
    missing = replace(ig.BUILTIN, kind="openai_images", model="new", key_env="ALT_IMAGE",
                      base_url="https://example.org/v1")
    monkeypatch.setattr(ig, "active", lambda *_: missing)
    tool = ctx(tmp_path, provider)
    token = ig.begin(who)
    try:
        with pytest.raises(ig.ImageError, match="verified price"):
            generate_image({"prompt": "Une forêt"}, tool)
    finally:
        ig.end(token)
    generation = replace(missing, cost_micros=10000, price_micros=50_000)
    monkeypatch.setattr(ig, "active", lambda *_: generation)
    who, meter = caller(amount=50_000)
    assert not who.closed
    token = ig.begin(replace(who, edit_requested=True, references=(fal_answer()["images"][0]["url"],)))
    try:
        with pytest.raises(ig.ImageError, match="verified price"):
            generate_image({"prompt": "Retouche le ciel"}, tool)
    finally:
        ig.end(token)
    assert not provider.seen and not meter.images
