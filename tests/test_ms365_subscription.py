"""Office uses the current plan in the atomic charge, even with an older linked pane."""

import json
from unittest.mock import Mock

import httpx
import pytest
from fastapi.testclient import TestClient

from birds.web import ms365_api, ms365_turn
from birds.workshop import relay
from tests.test_account_plan_quota import DAY, Plans
from tests.test_accounts import EMAIL, make, sign_in
from tests.test_ms365_api import CODE, DATA, LINK, PATH


@pytest.mark.parametrize("plan_id", ["free", "other"])
def test_office_shared_execution_uses_only_the_relay_and_the_current_plan(monkeypatch, plan_id):
    reached, receipts = [], []

    class TrackedPlans(Plans):
        def rpc(self, name, args):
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
        assert db.usage[db.user_id(EMAIL), DAY] == [3, 0]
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
        assert db.usage[db.user_id(EMAIL), DAY] == [3, 0]
        private.assert_not_called()
        assert len(reached) == 4
        # A stale profile cannot silently delegate to another model.
        app.state.engine_profile = "different-profile"
        assert client.post(PATH, json=DATA).status_code == 503
        private.assert_not_called()
        assert db.usage[db.user_id(EMAIL), DAY] == [3, 0] and len(reached) == 4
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
        db.plan["access"] = {"office": True, "chat": False, "agent": False, "files": False}
        assert client.post(PATH, json=DATA).status_code == 429
        db.usage[key][0] = 0
        assert client.post(PATH, json=DATA).status_code == 200 and db.usage[key] == [1, 0]
        runner.assert_called_once()
        assert runner.call_args.kwargs["grant"] is None
        db.plan.update(id="plus")
        allowed = client.post(PATH, json=DATA)
        assert allowed.status_code == 200 and allowed.json()["engine"] == "qwen-code"
        grant = runner.call_args.kwargs["grant"]
        assert grant.plan_id == "plus" and grant.uid == db.user_id(EMAIL)
