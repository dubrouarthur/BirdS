"""Atomic plan snapshots in chat and Office. In-memory Auth, database and model only."""
from __future__ import annotations

from unittest.mock import Mock

import httpx
import pytest
from fastapi.testclient import TestClient

from birds.web import ms365_api, ms365_turn
from birds.web.subscriptions import Access
from tests.test_accounts import EMAIL, MSG, NOON, FakeSupabase, Model, events, make, sign_in
from tests.test_ms365_api import DATA, PATH
from tests.test_quota_api import chat, with_store

PLAN = {"id": "test_plus", "name": "Équipe", "tier": "pro", "price_cents": 1299, "messages": 7, "agent": 2}
PLAN["access"] = Access().model_dump()
DAY = "2026-12-02"


def test_auto_crew_does_not_claim_a_level_excluded_by_the_plan():
    from types import SimpleNamespace

    from birds.web.backends import reflexion_info

    team = SimpleNamespace(report={"agents": ["first", "second"]})
    request = SimpleNamespace(reflexion="auto", reflexion_levels=("colibri",))
    assert reflexion_info(request, team, "fr") is None
    request.reflexion_levels = None
    assert reflexion_info(request, team, "en")["level"] == "albatros"


class Plans(FakeSupabase):
    """Same RPC signature. The database, not the caller, chooses the caps for every operation."""

    def __init__(self):
        super().__init__(fixed_code="123456")
        self.plan, self.operations = dict(PLAN), []

    def rpc(self, name, a):
        if name != "bird_plan_usage":
            return super().rpc(name, a)
        caps = a["defaults"][self.plan["tier"]]
        self.operations.append((a["d"], a["dm"], a["da"], caps["messages"], caps["agent"]))
        result = super().rpc("bird_usage", {**a, "cap_m": self.plan["messages"], "cap_a": self.plan["agent"]})
        return httpx.Response(200, json={**result.json(), "plan": {**self.plan, "internal": "hidden"}})


@pytest.mark.parametrize("failure", ["down", "missing", "malformed"])
def test_plan_outage_does_not_grant_access_or_charge_twice(monkeypatch, failure):
    app, db = make(Plans())
    reached = []
    monkeypatch.setattr(Model, "run", lambda *a: reached.append(True))
    with TestClient(app) as c:
        db.plan["access"] = {"chat": False}
        sign_in(c)
        if failure == "down":
            db.down = True
        elif failure == "missing":
            monkeypatch.setattr(db, "rpc", lambda name, args: httpx.Response(404, json={}))
        else:
            db.plan["access"] = {"chat": "bad value"}
        for _ in range(2):
            res = c.post("/api/chat", json=MSG)
            assert res.status_code == 503 and res.json()["detail"]["code"] == "plan_unavailable"
        assert not reached and len([m for _, m, *_ in db.operations if m > 0]) <= 1
        assert db.usage[db.user_id(EMAIL), DAY] == [0, 0]


@pytest.mark.parametrize("receipt", ["no_plan", "refused", "bad_count", "inconsistent", "lost", "undo_lost"])
def test_missing_policy_reverses_only_a_confirmed_reservation_once(monkeypatch, receipt):
    app, db = make(Plans())
    reached = []
    monkeypatch.setattr(Model, "run", lambda *a: reached.append(True))
    with TestClient(app) as c:
        sign_in(c)
        key = db.user_id(EMAIL), DAY
        db.usage[key] = [7 if receipt == "refused" else 3, 1]
        original = db.rpc

        def rpc(name, args):
            res = original(name, args)
            if name != "bird_plan_usage":
                return res
            if receipt == "lost" or (receipt == "undo_lost" and args["dm"] < 0):
                raise httpx.ReadTimeout("Lost receipt")
            data = res.json()
            data.pop("plan")
            if receipt == "bad_count":
                data["m"] = True
            if receipt == "inconsistent":
                data["scope"] = "messages"
            return httpx.Response(200, json=data)

        monkeypatch.setattr(db, "rpc", rpc)
        for _ in range(2):
            res = chat(c, "Équipe", agent="on")
            assert res.status_code == 503 and res.json()["detail"]["code"] == "plan_unavailable"
        assert not reached
        undo = receipt in ("no_plan", "undo_lost")
        changes = [(m, a) for _, m, a, *_ in db.operations if m or a]
        assert changes == ([(1, 1), (-1, -1)] if undo else [(1, 1)])
        assert db.usage[key] == ([3, 1] if undo else [7, 1] if receipt == "refused" else [4, 2])


def test_malformed_plan_at_auto_start_refunds_mission_and_message_during_pause(monkeypatch):
    app, db = make(Plans())
    launched = []

    def run(self, request, ctx):
        db.plan["access"] = {"agent": "bad value"}
        ctx.emit({"type": "agent_start"})
        launched.append(True)

    monkeypatch.setattr(Model, "run", run)
    with TestClient(app) as c:
        sign_in(c)
        res = chat(c, "Lance mon équipe", agent="auto")
        assert not launched and any(e.get("code") == "plan_unavailable" for e in events(res))
        assert chat(c).status_code == 503
        assert db.usage[db.user_id(EMAIL), DAY] == [0, 0]
        assert [(m, a) for _, m, a, *_ in db.operations if m or a] == [(1, 0), (0, 1), (0, -1), (-1, 0)]


def test_downgrade_between_chat_and_auto_start_refunds_both(monkeypatch):
    app, db = make(Plans())
    launched = []

    def run(self, request, ctx):
        db.plan["access"] = {"agent": False}
        ctx.emit({"type": "agent_start"})
        launched.append(True)

    monkeypatch.setattr(Model, "run", run)
    with TestClient(app) as c:
        sign_in(c)
        res = chat(c, "Lance mon équipe", agent="auto")
        assert not launched and any(e.get("code") == "plan_restricted" for e in events(res))
        assert db.usage[db.user_id(EMAIL), DAY] == [0, 0]


def quotas(response):
    return [ev["quota"] for ev in events(response) if ev["type"] == "quota"]


def test_plan_overrides_both_unlimited_defaults_without_changing_account_identity():
    app, db = make(Plans(), user_daily_messages=0, user_daily_agent=0)
    with TestClient(app) as c:
        login = sign_in(c).json()
        assert login["account"]["tier"] == login["quota"]["tier"] == "free"
        assert login["quota"]["plan"] == PLAN and login["quota"]["warn_at"] == 2
        assert "hidden" not in str(login["quota"])
        for used in (1, 2):
            res = c.post("/api/chat", json=MSG)
            assert res.headers["ratelimit-limit"] == "7" and res.headers["ratelimit-remaining"] == str(7 - used)
            assert quotas(res)[0]["messages"] == {"limit": 7, "remaining": 7 - used, "used": used}
        # A change made on another worker. A deliberate refresh sees it inside the health cache's TTL.
        db.plan["messages"] = db.plan["agent"] = 1
        now = c.get("/api/auth/me").json()["quota"]
        assert now["messages"] == {"limit": 1, "remaining": 0, "used": 2}
        refused = c.post("/api/chat", json=MSG)
        assert refused.status_code == 429 and refused.headers["ratelimit-limit"] == "1"
        assert refused.json()["detail"]["quota"] == {"scope": "messages", **now}
        assert db.usage[db.user_id(EMAIL), DAY] == [2, 0]


def test_unlimited_plan_tracks_real_agent_starts_once_even_if_defaults_are_lower(monkeypatch):
    app, db = make(Plans(), user_daily_messages=1, user_daily_agent=1)
    db.plan.update(messages=0, agent=0, price_cents=None)

    def run(self, request, ctx):
        assert request.agent != "off"
        ctx.emit({"type": "agent_start"})
        ctx.emit({"type": "agent_start"})
        ctx.emit({"type": "answer", "content": "OK"})
        ctx.emit({"type": "final", "pending": []})

    monkeypatch.setattr(Model, "run", run)
    with TestClient(app) as c:
        sign_in(c)
        for used, mode in enumerate(("auto", "auto", "on"), 1):
            res = chat(c, "Please start a team", agent=mode)
            assert res.status_code == 200 and "ratelimit-limit" not in res.headers
            last = quotas(res)[-1]
            assert last["plan"] == db.plan
            assert last["agent"] == last["messages"] == {"limit": 0, "remaining": None, "used": used}
        assert db.usage[db.user_id(EMAIL), DAY] == [3, 3]
        assert db.operations.count((DAY, 0, 1, 1000, 100)) == 2


def test_agent_cap_is_effective_for_both_auto_fallback_and_forced_refusal():
    app, db = make(Plans(), user_daily_agent=0)
    db.plan.update(agent=1)
    with TestClient(app) as c:
        sign_in(c)
        assert quotas(chat(c, "équipe", agent="auto"))[-1]["agent"]["used"] == 1
        auto = chat(c, "équipe", agent="auto")
        assert [e["type"] for e in events(auto)] == ["quota", "answer", "done"]
        forced = chat(c, "équipe", agent="on")
        assert forced.status_code == 429 and forced.headers["ratelimit-limit"] == "1"
        assert forced.json()["detail"]["quota"]["scope"] == "agent"
        assert db.usage[db.user_id(EMAIL), DAY] == [2, 1]


def test_another_tab_takes_last_mission_before_auto_starts(monkeypatch):
    app, db = make(Plans())
    launched = []

    def run(self, request, ctx):
        db.usage[db.user_id(EMAIL), DAY][1] = PLAN["agent"]
        ctx.emit({"type": "agent_start"})
        launched.append(True)

    monkeypatch.setattr(Model, "run", run)
    with TestClient(app) as c:
        sign_in(c)
        res = chat(c, "Lance mon équipe", agent="auto")
        assert not launched and any(e.get("code") == "quota_reached" for e in events(res))
        assert db.usage[db.user_id(EMAIL), DAY] == [0, PLAN["agent"]]
        assert quotas(res)[-1]["agent"]["remaining"] == 0


def test_midnight_refund_uses_original_day_and_keeps_todays_usage(monkeypatch):
    app, db = make(Plans())
    clock = [NOON]
    app.state.quota_clock = lambda: clock[0]

    def run(self, request, ctx):
        ctx.emit({"type": "agent_start"})
        clock[0] += 86400
        ctx.emit({"type": "error", "code": "timeout"})

    monkeypatch.setattr(Model, "run", run)
    with TestClient(app) as c:
        sign_in(c)
        uid = db.user_id(EMAIL)
        db.usage[uid, "2026-12-03"] = [5, 1]
        res = chat(c, "équipe", agent="auto")
        assert db.usage[uid, DAY] == [0, 0] and db.usage[uid, "2026-12-03"] == [5, 1]
        assert db.operations.count((DAY, -1, -1, 1000, 100)) == 1
        assert quotas(res)[-1]["messages"]["used"] == 5


def test_office_and_chat_share_a_single_limit_and_reset(monkeypatch):
    app, db = make(Plans(), user_daily_messages=0, user_daily_agent=0)
    db.plan.update(messages=2)
    propose = Mock(return_value="Test")
    monkeypatch.setattr(ms365_turn, "propose", propose)
    monkeypatch.setattr(ms365_api, "_ready", lambda *_: None)
    with TestClient(app) as c:
        sign_in(c)
        assert c.post("/api/chat", json=MSG).status_code == 200
        headers = {"X-Bird-Office": "1"}
        granted = c.post(PATH, json=DATA, headers=headers)
        assert granted.status_code == 200 and granted.headers["ratelimit-remaining"] == "0"
        assert granted.json()["quota"] == c.get("/api/health").json()["quota"]
        for res in (c.post(PATH, json=DATA, headers=headers), c.post("/api/chat", json=MSG)):
            assert res.status_code == 429 and res.headers["retry-after"] == "43200"
            assert res.headers["ratelimit-limit"] == "2"
            assert res.json()["detail"]["quota"]["messages"] == {"limit": 2, "used": 2, "remaining": 0}
        propose.assert_called_once()


@pytest.mark.parametrize("old_cookie", [False, True])
def test_anonymous_auto_respects_the_shared_agent_counter(old_cookie):
    app, _, _ = with_store(messages=7, agent=1, anon_ip_factor=5 if old_cookie else 1)
    with TestClient(app) as c:
        chat(c)
        saved = c.cookies.get("bird_q")
        assert any(e["type"] == "agent_start" for e in events(chat(c, "équipe", agent="on")))
        c.cookies.clear()
        if old_cookie:
            c.cookies.set("bird_q", saved)
        res = chat(c, "équipe", agent="auto")
        assert [e["type"] for e in events(res)] == ["quota", "answer", "done"]


def test_access_guards_old_tabs_and_refunds_before_any_model_call(monkeypatch):
    app, db = make(Plans())
    reached = []

    def run(self, request, ctx):
        reached.append((request.thinking, request.reflexion_levels, request.agent))
        ctx.emit({"type": "answer", "content": "ok", "sources": [], "files": []})

    monkeypatch.setattr(Model, "run", run)
    with TestClient(app) as c:
        sign_in(c)
        db.plan["access"] = {"max_reflexion": "faucon", "agent": False, "files": False}
        for feature, extra in [
            ("reflexion", {"reflexion": "chouette"}), ("agent", {"agent": "on"}),
            ("files", {"attachments": [{"name": "a.txt", "content": "ok"}]}),
        ]:
            res = chat(c, **extra)
            assert res.status_code == 403
            detail = res.json()["detail"]
            assert detail["code"] == "plan_restricted" and detail["feature"] == feature
            assert detail["quota"]["messages"]["used"] == detail["quota"]["agent"]["used"] == 0
        assert not reached
        assert chat(c, reflexion="auto").status_code == 200
        assert reached == [(True, ("colibri", "hirondelle", "faucon"), "off")]
        db.plan["access"] = {"max_reflexion": "colibri"}
        assert chat(c, thinking=True).status_code == 200
        assert chat(c, reflexion="auto").status_code == 200
        assert reached[1:] == [(False, ("colibri",), "auto")] * 2
        db.plan["access"] = {"chat": False}
        assert chat(c).json()["detail"]["feature"] == "chat"
        assert len(reached) == 3 and db.usage[db.user_id(EMAIL), DAY] == [3, 0]


def test_member_image_setting_is_not_an_admin_or_guest_privilege():
    from birds.web.accounts import Member
    from birds.web.subscriptions import Limits

    app, _ = make(Plans())
    caller = app.state.image_caller
    member = Member("one", "one@example.invalid")
    plan = Limits.model_validate(PLAN)
    for value, effective in [(None, 1), (0, 0), (12, 12)]:
        plan.access.images = value
        who = caller(None, member, plan=plan)
        assert who.limit == effective and who.closed == (value == 0)
    assert Access(studio=False).denied(Mock(agent="auto", studio={"id": "test"})) == "studio"
    assert Access(connectors=False).denied(Mock(agent="auto", connectors={"account": True})) == "connectors"
