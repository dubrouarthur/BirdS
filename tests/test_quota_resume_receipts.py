"""Signed agent continuations remain free, but require a coherent current policy."""

from unittest.mock import Mock
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from birds.web.accounts import PAUSE_S
from birds.web.subscriptions import Limits
from tests.test_account_plan_quota import DAY, Plans
from tests.test_accounts import EMAIL, FakeSupabase, Model, make, sign_in
from tests.test_quota_api import chat, events


@pytest.mark.parametrize("tier", ["anon", "free", "pro"])
def test_agent_continuation_checks_access_again_without_a_second_debit(monkeypatch, tier):
    app, db = make(Plans())
    db.plan.update(id=tier, tier=tier, messages=1, agent=1)
    calls, tokens = [], []
    clock = [1000.0]
    monkeypatch.setattr(app.state.accounts, "_monotonic", lambda: clock[0])

    def run(self, request, ctx):
        calls.append(bool(request.agent_slice))
        ctx.emit({"type": "agent_start"})
        tokens.append(ctx.sign({"k": "crew_slice", "run": uuid4().hex, "slice": 2}))
        ctx.emit({"type": "answer", "content": "ok"})

    monkeypatch.setattr(Model, "run", run)
    with TestClient(app) as c:
        if tier == "anon":
            catalogue = app.state.subscriptions
            monkeypatch.setattr(catalogue, "call", lambda op: (Limits.model_validate(db.plan), None))
        else:
            sign_in(c)
        first = chat(c, "Équipe", agent="on")
        assert first.status_code == 200 and calls == [False]

        def resume():
            return chat(c, "Équipe", agent="auto", agent_slice=tokens[0])

        if tier != "anon":
            original = db.rpc

            def contradictory(name, args):
                reply = original(name, args)
                if name == "bird_plan_usage":
                    return httpx.Response(200, json={**reply.json(), "scope": "agent"})
                return reply

            monkeypatch.setattr(db, "rpc", contradictory)
            for _ in range(2):
                assert resume().status_code == 503
            assert calls == [False]
            monkeypatch.setattr(db, "rpc", original)
            clock[0] += PAUSE_S + 1
        db.plan["access"] = {"agent": False}
        if tier == "anon":
            catalogue._next_read = 0
        blocked = resume()
        assert blocked.status_code == 403 and blocked.json()["detail"]["feature"] == "agent"
        if tier == "anon":
            # Catalogue outage: the last verified restriction still applies.
            with monkeypatch.context() as outage:
                outage.setattr(catalogue, "call", Mock(side_effect=TimeoutError))
                catalogue._next_read = 0
                assert resume().status_code == 403
            catalogue._next_read = 0
        db.plan["access"] = {"agent": True}
        if tier == "anon":
            db.plan["messages"] = 3  # 0.03 credit a day: the next segment holds its own credits
            catalogue._next_read = 0
        resumed = resume()
        assert resumed.status_code == 200 and calls == [False, True]
        assert not any(e.get("ticket") for e in events(resumed))
        assert resume().status_code == 409
        if tier != "anon":
            assert db.usage[db.user_id(EMAIL), DAY] == [1, 1]
            assert [(m, a) for _, m, a, *_ in db.operations if m or a] == [(1, 1)]
        else:
            quota = c.get("/api/health").json()["quota"]
            # No count of missions. Each segment that reached the model held its credits once; the
            # refused replays held nothing.
            assert quota["agent"] is None
            assert quota["credits"]["limit"] - quota["credits"]["remaining"] == 20_000


@pytest.mark.parametrize("override", [{"scope": "agent"}, {"m": 0}, {"a": 0}])
def test_inconsistent_agent_receipt_is_never_an_admission_or_a_second_write(monkeypatch, override):
    app, db = make(Plans())
    started = []
    monkeypatch.setattr(Model, "run", lambda *args: started.append(True))
    with TestClient(app) as c:
        sign_in(c)
        original = db.rpc

        def rpc(name, args):
            reply = original(name, args)
            if name == "bird_plan_usage":
                return httpx.Response(200, json={**reply.json(), **override})
            return reply

        monkeypatch.setattr(db, "rpc", rpc)
        for _ in range(2):
            assert chat(c, "Équipe", agent="on").status_code == 503
        assert not started
        assert [(m, a) for _, m, a, *_ in db.operations if m or a] == [(1, 1)]


def test_malformed_fallback_read_does_not_switch_a_cold_worker_to_legacy_access(monkeypatch):
    app, db = make(FakeSupabase(fixed_code="123456"))
    original = db.rpc

    def rpc(name, args):
        if name == "bird_usage":
            return httpx.Response(200, json={"ok": True})
        return original(name, args)

    monkeypatch.setattr(db, "rpc", rpc)
    with TestClient(app) as c:
        sign_in(c)
        assert app.state.accounts.requires_plan
        assert chat(c, agent="on").status_code == 503


@pytest.mark.parametrize("field", ["tier", "id"])
def test_guest_plan_cannot_grant_member_access_and_confirmed_charge_is_reversed_once(monkeypatch, field):
    app, db = make(Plans())
    with TestClient(app) as c:
        sign_in(c)
        original = db.rpc

        def rpc(name, args):
            reply = original(name, args)
            if name == "bird_plan_usage":
                return httpx.Response(200, json={**reply.json(), "plan": {**db.plan, field: "anon"}})
            return reply

        monkeypatch.setattr(db, "rpc", rpc)
        assert chat(c, agent="on").status_code == 503
        assert db.usage[db.user_id(EMAIL), DAY] == [0, 0]
        assert [(m, a) for _, m, a, *_ in db.operations if m or a] == [(1, 1), (-1, -1)]
