"""One chat, a real SQL ledger on disposable BIRD_TEST_PG and simulated auth/inference only."""

import json
import os
from dataclasses import replace
from threading import Event

import httpx
import pytest
from fastapi.testclient import TestClient

from birds.harness import imagegen as ig
from birds.web.backends import HarnessBackend
from tests.test_accounts import EMAIL, FakeSupabase, Model, events, make, sign_in
from tests.test_agent_first import Scripted, Tok, call
from tests.test_cloud_usage_sql import ACCEPTED, REPLAYED, event, month, offer, record
from tests.test_cloud_usage_sql import accounts as accounts
from tests.test_cloud_usage_sql import published as published
from tests.test_monthly_images import provider as provider
from tests.test_plan_usage_sql import CHARGE
from tests.test_subscriptions_sql import SERVICE, rpc, sql

pytestmark = pytest.mark.skipif(not os.getenv("BIRD_TEST_PG"), reason="requires disposable PostgreSQL")


class _Ledger(FakeSupabase):
    def __init__(self, uid):
        super().__init__(fixed_code="123456")
        self.users[uid] = {"id": uid, "email": EMAIL}
        self.created[uid] = "2026-12-01T09:00:00+00:00"
        self.receipts = []
        self.sent = Event()

    def rpc(self, name, args):
        if name == "bird_plan_usage":
            raw = sql(SERVICE + CHARGE, uid=args["uid"], day=args["d"], dm=args["dm"], da=args["da"],
                      defaults=json.dumps(args["defaults"]))
        elif name == "bird_cloud_usage":
            raw = sql(SERVICE + "select public.bird_cloud_usage(:'op', :'body'::jsonb);",
                      op=args["op"], body=json.dumps(args["p"]))
            if args["op"] == "record":
                self.receipts.append(args["p"])
                self.sent.set()
        else:
            return super().rpc(name, args)
        return httpx.Response(200, json=json.loads(raw))


class _Model(Scripted):
    def generate(self, *args, **kwargs):
        return super().generate(*args, **kwargs) | {"prompt_tokens": 10_000, "completion_tokens": 1_000}


@pytest.mark.parametrize(("last_turn", "image_price"), [(False, 33_334), (True, 33_334), (True, 120_000), (True, 1)])
def test_one_monthly_debit_for_an_image_and_its_chat_tokens(monkeypatch, provider, accounts, last_turn, image_price):
    uid, _ = accounts
    assert rpc("assign", uid=uid, plan_id="pro", previous="free")["ok"]
    # 20k input at .36/M, 2k output at 2.16/M, one 1-MP image at automatic or explicit rate.
    included, debit = 10_800_000, 11_520 + image_price
    if image_price != 33_334:
        configured = replace(ig.BUILTIN, cost_micros=20_000, price_micros=image_price)
        monkeypatch.setattr(ig, "active", lambda *_: configured)
    if last_turn:
        # A previous text-only generation leaves exactly one turn's spendable balance.
        prior = (included - debit) * 100 // 36
        assert record(event(uid, prompt_tokens=prior, completion_tokens=0)) == ACCEPTED
    db = _Ledger(uid)
    llm = _Model([call("generate_image", prompt="A spring garden with tulips"), "Voici votre jardin."])
    monkeypatch.setenv("BIRD_NEXTSTEPS", "off")
    body = {"messages": [{"role": "user", "content": "Génère une image de jardin au printemps."}]}
    with httpx.Client(transport=provider) as http:
        backend = HarnessBackend(llm, Tok(), model="bird-35b", http=http,
                                 config={"agent_first": True, "router": "regex", "pin_dns": False})
        backend.model_key = "bird-35b"
        monkeypatch.setattr(Model, "tools", backend.tools)
        monkeypatch.setattr(Model, "model_key", "bird-35b", raising=False)
        app, _ = make(db, monthly_tracking=True, accounts=True, total_daily_images=3)
        app.state.hosted.default.run = backend.run
        monkeypatch.setattr(ig, "QUOTA", ig.Quota(total=3))
        with TestClient(app) as client:
            assert sign_in(client).status_code == 200
            before = offer(uid)
            assert before["remaining_micros"] == (debit if last_turn else included)
            assert client.get("/api/birdcloud/usage").json()["images"]["enabled"]
            response = client.post("/api/chat", json=body)
            assert response.status_code == 200 and db.sent.wait(5)
            usage, = [e for e in events(response) if e["type"] == "usage"]
            assert usage["tokens_kind"] == "counted"
            receipt, = db.receipts
            assert receipt["prompt_tokens"] == usage["prompt_tokens"] == 20_000
            assert receipt["completion_tokens"] == usage["completion_tokens"] == 2_000
            assert receipt["images"] == 1 and receipt["image_cost_micros"] == 20_000
            assert receipt["image_amount_micros"] == image_price
            after = offer(uid)
            assert after["remaining_micros"] == before["remaining_micros"] - debit
            report = month(uid)
            assert report["images"] == 1 and report["image_amount_micros"] == image_price
            assert report["amount_micros"] == (included if last_turn else debit)
            assert report["models"][0]["measured"] == (2 if last_turn else 1)
            account = client.get("/api/birdcloud/usage").json()
            assert account["usage"]["percent"] == (100 if last_turn else debit * 10_000 // included / 100)
            assert account["images"]["count"] == 1
            assert account["images"]["percent"] == image_price * 10_000 // included / 100
            assert account["images"]["enabled"] is (not last_turn)
            if last_turn:
                refused = client.post("/api/chat", json=body)
                assert refused.status_code == 429
                assert refused.json()["detail"]["code"] == "monthly_limit_reached"
                assert refused.json()["detail"]["cloud_usage"] == account["usage"]
            # Replaying the stream and retrying an acknowledged write are both read-only.
            turn = response.headers["x-bird-turn"]
            assert client.get("/api/chat/resume", params={"turn": turn}).status_code == 200
            assert record(receipt) == REPLAYED
            assert month(uid) == report and offer(uid) == after
            assert len(llm.prompts) == 2 and len(provider.seen) == len(db.receipts) == 1
            assert sql("select count(*) from bird.usage_daily where user_id=:'uid' and (messages>0 or agent>0);",
                       uid=uid) == "0"
