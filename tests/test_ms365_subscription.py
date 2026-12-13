"""Office uses the current plan in the atomic charge, even with an older linked pane."""

from unittest.mock import Mock

from fastapi.testclient import TestClient

from birds.web import ms365_api, ms365_turn
from tests.test_account_plan_quota import DAY, Plans
from tests.test_accounts import EMAIL, make, sign_in
from tests.test_ms365_api import CODE, DATA, LINK, PATH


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
