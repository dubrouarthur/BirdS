"""The monthly balance and tariff book belong to the console, never to the public account payload."""

import httpx
import pytest
from fastapi.testclient import TestClient

from birds.web.cloud_usage import rate_id
from tests.test_accounts import EMAIL, make, sign_in
from tests.test_admin import CODE, signed
from tests.test_cloud_prices import INITIAL
from tests.test_subscription_routes import Fixture

USERS = "/api/admin/users"
SUMMARY = dict(month="2026-12", plan_id="free", included_micros=70000, amount_micros=825,
               remaining_micros=69175, incomplete=False)


class CreditDB(Fixture):
    def __init__(self):
        super().__init__()
        self.uid = self.add_user(EMAIL)
        self.other = self.add_user("second@example.invalid")
        self.reads = []
        self.row = SUMMARY.copy()

    def rpc(self, name, args):
        def answer(**values):
            return httpx.Response(200, json=dict(ok=True, **values))
        if name == "bird_admin_users":
            return answer(rows=[{"id": self.uid}, {"id": self.other}])
        if name == "bird_subscriptions" and args["op"] == "assignments":
            return answer(assignments={self.uid: "free", self.other: "pro"})
        if name == "bird_cloud_pricing":
            assert args["op"] == "public"
            return answer(pricing=INITIAL | {"published": True})
        if name == "bird_cloud_usage":
            assert args["op"] == "members"
            ids = args["p"]["uids"]
            self.reads.append(ids)
            if self.row is None:
                return httpx.Response(503, json={"error": "unavailable"})
            if len(ids) == 1:
                return answer(members={self.uid: dict(self.row, images=0, models=[dict(id="bird35", measured=2,
                              incomplete=0, prompt_tokens=50, completion_tokens=34, amount_micros=825)])})
            return answer(members={self.uid: self.row, self.other: SUMMARY | {"plan_id": "pro", "incomplete": True}})
        return super().rpc(name, args)


def test_one_query_per_admin_page_and_no_private_balances_for_ordinary_members():
    db = CreditDB()
    app, _ = make(db, admin_code=CODE, accounts=True, monthly_tracking=True)
    detail = f"{USERS}/{db.uid}/usage"
    with TestClient(app) as c:
        sign_in(c)
        assert c.get(USERS).status_code == c.get(detail).status_code == 401
        mine = c.get("/api/account/usage")
        assert mine.status_code == 200 and "credit" not in mine.text and "micros" not in mine.text
        assert not db.reads
        signed(c)
        plans = c.get("/api/admin/subscriptions").json()["plans"]
        assert [p.get("credit_cents") for p in plans] == [None, 7, 1080]
        rows = c.get(USERS).json()["rows"]
        assert rows[0]["credits"] == SUMMARY and rows[1]["credits"]["incomplete"]
        response = c.get(detail)
        assert "no-store" in response.headers["cache-control"]
        assert response.json()["credits"]["models"][0]["amount_micros"] == 825
        assert "credit_cents" not in response.text and "cost_input" not in response.text
        assert db.reads == [[db.uid, db.other], [db.uid]]
        assert rate_id("bird-35b-fast") == rate_id("bird-35b") == "bird35"


@pytest.mark.parametrize("patch", [None, {"plan_id": "max"}, {"amount_micros": -1},
                                   {"remaining_micros": 0}, {"other": "do not leak"}])
def test_unknown_stale_or_inconsistent_balances_never_appear_as_zero(patch):
    db = CreditDB()
    db.row = SUMMARY | patch if patch else None
    app, _ = make(db, admin_code=CODE, accounts=True, monthly_tracking=True)
    with TestClient(app) as c:
        signed(c)
        assert c.get(USERS).json()["rows"][0]["credits"] is None
        result = c.get(f"{USERS}/{db.uid}/usage").json()
        assert result["credits"] is None and result["daily"]


@pytest.mark.parametrize(("metering", "choice", "mode"), [
    (False, True, "estimate"), (True, False, "estimate"), (True, True, "check"),
])
def test_admin_policy_matches_runtime_chat_gate(metering, choice, mode):
    app, _ = make(CreditDB(), accounts=True, admin_code=CODE, monthly_tracking=True,
                  cloud_metering=metering, model_choice=choice)
    with TestClient(app) as c:
        signed(c)
        assert c.get("/api/admin/subscriptions").json()["monthly_policy"] == mode
        app.state.bird_local = object()
        assert c.get("/api/admin/subscriptions").json()["monthly_policy"] == "unavailable"
