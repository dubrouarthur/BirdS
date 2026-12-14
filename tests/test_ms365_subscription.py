"""Office uses the current plan in the atomic charge, even with an older linked pane."""

import json
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest
from fastapi.testclient import TestClient

from birds.web import ms365_api, ms365_turn, workspace_access
from birds.workshop import relay
from tests.test_account_plan_quota import DAY, PLAN, Plans
from tests.test_accounts import EMAIL, make, sign_in
from tests.test_birdcloud_metering import DB
from tests.test_cloud_prices import INITIAL
from tests.test_ms365_api import CODE, DATA, LINK, PATH


class OfficeDB(DB):
    """Monthly offers and current access are separate reads, just as on a linked pane."""

    def __init__(self):
        super().__init__()
        self.assignment = {**PLAN, "id": "plus"}
        self.charges = []

    def rpc(self, name, args):
        if name != "bird_plan_usage":
            return super().rpc(name, args)
        self.charges.append((args["dm"], args["da"]))
        result = super().rpc("bird_usage", {**args, "cap_m": self.assignment["messages"],
                                           "cap_a": self.assignment["agent"]})
        return httpx.Response(200, json={**result.json(), "plan": self.assignment})


def test_linked_office_uses_only_monthly_allowance_with_current_access_and_rate(monkeypatch):
    app, db = make(OfficeDB(), monthly_tracking=True)
    app.state.engine_profile = "bird-35b-fast"
    monkeypatch.setattr(ms365_api, "_ready", lambda *_: None)

    def run(*, host, meter, grant, **kwargs):
        assert grant.plan_id == "plus" and grant.uid == db.user_id(EMAIL)
        meter.observe({"type": "usage", "model_id": app.state.engine_profile, "tokens_kind": "counted",
                       "prompt_tokens": 84, "completion_tokens": 13})
        return {"word": "Budget de 40 €", "excel": {"message": "Le total est de 45 €.", "actions": []},
                "powerpoint": [{"op": "add_slide", "title": "Bilan", "body": "Mai", "style": "cover"}]}[host]

    for action in ("plan", "chat", "propose"):
        monkeypatch.setattr(ms365_turn, action, run)
    with TestClient(app, headers={"X-Bird-Office": "1"}) as client:
        sign_in(client)
        code = client.post(LINK).json()["code"]
        client.cookies.clear()
        client.headers[CODE] = code
        key = db.user_id(EMAIL), DAY
        db.usage[key] = [7, 2]  # both legacy counters are full
        db.charges.clear()
        for path, body in (
            (PATH, DATA),
            ("/api/microsoft365/chat", {"host": "excel", "lang": "fr", "instruction": "Calcule la moyenne."}),
            ("/api/microsoft365/plan", {"host": "powerpoint", "lang": "en", "instruction": "Add a slide."}),
        ):
            reply = client.post(path, json=body)
            assert reply.status_code == 200 and reply.json()["engine"] == "qwen-code"
            quota = reply.json()["quota"]
            assert set(quota) == {"tier", "plan"} and quota["plan"]["id"] == "plus"
            assert not {"agent", "messages"} & quota["plan"].keys()
            assert not any(name.startswith("ratelimit-") for name in reply.headers)
        assert db.charges == [(0, 0)] * 3 and db.usage[key] == [7, 2]
        assert len(db.records) == len({row["ref"] for row in db.records}) == 3
        assert all(row["model_id"] == "bird35" and row["prompt_tokens"] == 84 for row in db.records)

        # A failed run, revoked access, or reassignment never refunds a previous daily debit.
        bad = Mock(return_value="")
        monkeypatch.setattr(ms365_turn, "propose", bad)
        assert client.post(PATH, json=DATA).status_code == 422
        db.assignment["access"] = {"office": False}
        assert client.post(PATH, json=DATA).status_code == 403
        db.assignment.update(id="pro", access={"office": True})
        changed = client.post(PATH, json=DATA)
        assert changed.status_code == 409 and changed.json()["detail"]["code"] == "cloud_price_changed"
        assert db.charges == [(0, 0)] * 6 and db.usage[key] == [7, 2] and len(db.records) == 3
        bad.assert_called_once()


def test_office_legacy_plan_read_with_a_real_offer_never_debits_or_grants_a_vm(monkeypatch):
    app, db = make(DB(), monthly_tracking=True)
    app.state.engine_profile = "bird-35b"
    monkeypatch.setattr(ms365_api, "_ready", lambda *_: None)
    runner = Mock(return_value="Budget de 40 €")
    monkeypatch.setattr(ms365_turn, "propose", runner)
    with TestClient(app, headers={"X-Bird-Office": "1"}) as client:
        sign_in(client)
        key = db.user_id(EMAIL), DAY
        db.usage[key] = [3, 1]
        reply = client.post(PATH, json=DATA)
        assert reply.status_code == 200 and reply.json()["engine"] == "bird-shared"
        assert "ratelimit-remaining" not in reply.headers and "quota" not in reply.json()
        assert runner.call_args.kwargs["grant"] is None
        assert not db.records  # no inference receipt from this stub
        runner.return_value = ""
        assert client.post(PATH, json=DATA).status_code == 422
        assert db.usage[key] == [3, 1]


@pytest.mark.parametrize("reason", ["unpriced", "outage", "unpublished", "atomic_read_failure", "unexpected_daily_cap"])
def test_office_never_uses_daily_counters_during_monthly_outages(monkeypatch, reason):
    app, db = make(OfficeDB(), monthly_tracking=True)
    app.state.engine_profile = "unpriced-profile" if reason == "unpriced" else "bird-35b"
    monkeypatch.setattr(ms365_api, "_ready", lambda *_: None)
    runner = Mock(return_value="Budget de 40 €")
    monkeypatch.setattr(ms365_turn, "propose", runner)
    with TestClient(app, headers={"X-Bird-Office": "1"}) as client:
        sign_in(client)
        db.charges.clear()
        db.outage = reason == "outage"
        db.price["published"] = reason != "unpublished"
        if reason == "atomic_read_failure":
            monkeypatch.setattr(app.state.accounts, "charge", Mock(return_value=None))
        if reason == "unexpected_daily_cap":
            monkeypatch.setattr(app.state.accounts, "charge", Mock(return_value=(None, "messages")))
        refused = client.post(PATH, json=DATA)
        assert refused.status_code == 503 and refused.json()["detail"]["code"] == "monthly_unavailable"
        assert "ratelimit-remaining" not in refused.headers and "quota" not in refused.json()["detail"]
        runner.assert_not_called()
        assert not db.records and not any(m or a for m, a in db.charges)


def test_linked_office_uses_its_owner_balance_before_waking_a_model_or_debiting_the_day(monkeypatch):
    app, db = make(DB(), monthly_tracking=True, accounts=True)
    db.remaining = 0
    ready = Mock()
    monkeypatch.setattr(ms365_api, "_ready", ready)
    with TestClient(app, headers={"X-Bird-Office": "1"}) as client:
        sign_in(client)
        code = client.post(LINK).json()["code"]
        client.cookies.clear()
        client.headers[CODE] = code
        for path, body in (
            (PATH, DATA),
            ("/api/microsoft365/chat", {"host": "excel", "lang": "fr", "instruction": "Calcule la moyenne."}),
            ("/api/microsoft365/plan", {"host": "powerpoint", "lang": "en", "instruction": "Add a slide."}),
        ):
            refused = client.post(path, json=body)
            assert refused.status_code == 429 and refused.json()["detail"]["code"] == "monthly_limit_reached"
            assert refused.json()["detail"]["cloud_usage"]["percent"] == 100
        assert not db.records and not any(sum(v) for v in db.usage.values())
        ready.assert_not_called()


@pytest.mark.parametrize(("office", "chat"), [(False, True), (True, False), (False, False), (True, True)])
def test_office_and_chat_cannot_grant_each_others_private_access(office, chat):
    member = SimpleNamespace(id="member")
    access = SimpleNamespace(office=office, chat=chat, sandbox=True, sandbox_limit=3)
    usage = SimpleNamespace(plan=SimpleNamespace(id="custom", price_cents=500, access=access))
    pane = workspace_access.from_quota(member, usage, addin=True)
    assert bool(pane) == office
    assert bool(workspace_access.from_quota(member, usage)) == chat
    if office:
        assert pane.required and pane.limit == 3
    access.sandbox = False
    assert workspace_access.from_quota(member, usage, addin=True) is None
    assert workspace_access.from_quota(member, usage) is None


@pytest.mark.parametrize("plan_id", ["free", "other"])
def test_office_shared_execution_uses_only_the_relay_and_the_current_plan(monkeypatch, plan_id):
    reached, receipts = [], []

    class TrackedPlans(Plans):
        def rpc(self, name, args):
            if name == "bird_cloud_usage" and args["op"] == "offer":
                offer = {"plan_id": "free", "month": "2026-12", "pricing": {**INITIAL, "published": True},
                         "included_micros": 70000, "remaining_micros": 70000}
                return httpx.Response(200, json={"ok": True, "offer": offer})
            if name == "bird_cloud_usage" and args["op"] == "record":
                receipts.append(args["p"])
                return httpx.Response(200, json={"ok": True})
            return super().rpc(name, args)

    tracking = plan_id == "free"
    app, db = make(TrackedPlans(), monthly_tracking=tracking)
    responses = [
        "Budget de 40 €",
        json.dumps({"actions": [{"op": "add_slide", "title": "Bilan", "body": "Mai", "style": "cover"}]}),
        json.dumps({"message": "Le total est de 45 €.", "actions": []}),
    ]

    def upstream(body):
        reached.append(body)
        choice = {"message": {"role": "assistant", "content": responses.pop(0)}, "finish_reason": "stop"}
        output = {"choices": [choice], "model": "not-a-price-key"}
        if len(reached) != 3:
            output["usage"] = {"prompt_tokens": 84, "completion_tokens": 13,
                               "prompt_tokens_details": {"cached_tokens": 40}}
        return relay.Upstream(200, json.dumps(output).encode())

    config = relay.Config(key=b"x" * 32, profile="bird-35b", alias="not-a-price-key")
    gateway = relay.Relay(config, relay.Counters(relay.MemoryCounters()), upstream=upstream)
    app.state.engine_profile = gateway.cfg.profile
    app.state.engine_relay = lambda: gateway
    app.state.engine = {"store": object()}
    monkeypatch.setattr(ms365_api, "_ready", lambda *_: None)
    private = Mock(side_effect=RuntimeError("VM or MCP requested"))
    monkeypatch.setattr(ms365_turn.atelier_turn, "manager_for", private)
    monkeypatch.setattr(ms365_turn.session, "open_session", private)
    with TestClient(app, headers={"X-Bird-Office": "1"}) as client:
        sign_in(client)
        code = client.post(LINK).json()["code"]
        client.cookies.clear()
        client.headers[CODE] = code
        # A previous link, even for an account whose tier is pro, does not authorize a private machine.
        db.plan.update(id=plan_id, tier="free" if plan_id == "free" else "pro")
        if plan_id == "other":
            db.plan["access"] = {**db.plan["access"], "sandbox": False}
        for path, body in (
            (PATH, DATA),
            ("/api/microsoft365/plan", {"host": "powerpoint", "lang": "fr", "instruction": "Ajoute une slide."}),
            ("/api/microsoft365/chat", {"host": "excel", "lang": "fr", "instruction": "Calcule la somme.",
                                        "selection": {"address": "A1:A2", "values": [["40 €"], ["5 €"]]}}),
        ):
            result = client.post(path, json=body)
            private.assert_not_called()
            assert result.status_code == 200 and result.json()["engine"] == "bird-shared"
            assert result.json()["quota"]["plan"]["id"] == plan_id
        expected = [0 if tracking else 3, 0]
        assert db.usage[db.user_id(EMAIL), DAY] == expected
        assert len(reached) == 3 and not responses
        for request in reached:
            assert request["stream"] is False and "tools" not in request
            assert [m["role"] for m in request["messages"]] == ["system", "user"]
            assert all(value not in str(request) for value in [EMAIL, db.user_id(EMAIL), code])
        assert DATA["selection"] in str(reached[0]) and DATA["selection"] not in str(reached[1:])
        assert "displayed_values_summary" in str(reached[2])
        responses.append("=SUM(A1:A5)")
        refused = client.post(PATH, json={**DATA, "host": "excel"})
        assert refused.status_code == 422 and refused.json()["detail"]["code"] == "invalid"
        assert db.usage[db.user_id(EMAIL), DAY] == expected
        private.assert_not_called()
        assert len(reached) == 4
        # A stale profile cannot silently delegate to another model.
        app.state.engine_profile = "different-profile"
        assert client.post(PATH, json=DATA).status_code == 503
        private.assert_not_called()
        assert db.usage[db.user_id(EMAIL), DAY] == expected and len(reached) == 4
        if not tracking:
            assert not receipts
            return
        assert len(receipts) == len({row["ref"] for row in receipts}) == 3
        for i, row in enumerate(receipts):
            assert row["model_id"] == "bird35" and row["uid"] == db.user_id(EMAIL)
            assert set(row) <= {"model_id", "uid", "ref", "started_at", "prompt_tokens", "completion_tokens",
                                "cached_tokens"}
            if i < 2:
                assert (row["prompt_tokens"], row["completion_tokens"], row["cached_tokens"]) == (84, 13, 40)
            else:
                assert "prompt_tokens" not in row


def test_office_access_precedes_qwen_and_refunds_only_an_actual_debit(monkeypatch):
    app, db = make(Plans())
    runner = Mock(return_value="Test")
    for action in ("plan", "chat", "propose"):
        monkeypatch.setattr(ms365_turn, action, runner)
    monkeypatch.setattr(ms365_api, "_ready", lambda *_: None)
    with TestClient(app, headers={"X-Bird-Office": "1"}) as client:
        sign_in(client)
        code = client.post(LINK).json()["code"]
        client.cookies.clear()
        client.headers[CODE] = code
        key = db.user_id(EMAIL), DAY
        # A previously linked pane must not retain rights removed from the current plan.
        db.plan["access"] = {"office": False}
        for path, body in (
            (PATH, DATA),
            ("/api/microsoft365/chat", {"host": "excel", "lang": "fr", "instruction": "Calcule la moyenne."}),
            ("/api/microsoft365/plan", {"host": "powerpoint", "lang": "en", "instruction": "Add a slide."}),
        ):
            db.operations.clear()
            reply = client.post(path, json=body)
            assert reply.status_code == 403 and reply.json()["detail"]["code"] == "plan_restricted"
            assert [(d, m, a) for d, m, a, *_ in db.operations] == [(DAY, 1, 0), (DAY, -1, 0)]
            assert db.usage[key] == [0, 0]
            assert "ratelimit-remaining" not in reply.headers and "quota" not in reply.json()["detail"]
        # No debit on a quota refusal, so a refund here would credit a previous turn.
        db.usage[key][0] = db.plan["messages"]
        db.operations.clear()
        refused = client.post(PATH, json=DATA)
        assert refused.status_code == 403 and refused.json()["detail"]["code"] == "plan_restricted"
        assert len(db.operations) == 1 and db.usage[key][0] == db.plan["messages"]
        runner.assert_not_called()
        # The pane has its own entitlement. Chat and file restrictions cannot disable it.
        db.plan["access"] = {"office": True, "chat": False, "agent": False, "files": False, "sandbox": False}
        assert client.post(PATH, json=DATA).status_code == 429
        db.usage[key][0] = 0
        assert client.post(PATH, json=DATA).status_code == 200 and db.usage[key] == [1, 0]
        runner.assert_called_once()
        assert runner.call_args.kwargs["grant"] is None
        db.plan.update(id="plus")
        db.plan["access"]["sandbox"] = True
        allowed = client.post(PATH, json=DATA)
        assert allowed.status_code == 200 and allowed.json()["engine"] == "qwen-code"
        grant = runner.call_args.kwargs["grant"]
        assert grant.plan_id == "plus" and grant.uid == db.user_id(EMAIL)
