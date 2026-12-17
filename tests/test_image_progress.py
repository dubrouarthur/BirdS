"""Private, per-member image progress is part of the monthly usage, never an extra charge."""
import httpx
import pytest
from fastapi.testclient import TestClient

from tests.test_accounts import EMAIL, make, sign_in
from tests.test_birdcloud_metering import DB, USE


class ImageReceipts(DB):
    def __init__(self):
        super().__init__()
        self.reads = 0
        self.row = dict(month="2026-12", plan_id="plus", included_micros=2160000, remaining_micros=1080000,
                        amount_micros=1080000, models=[], images=2, image_unknown=0,
                        image_amount_micros=270000, incomplete=False)

    def rpc(self, name, args):
        if name != "bird_cloud_usage" or args["op"] != "members":
            return super().rpc(name, args)
        uid = self.user_id(EMAIL)
        assert args["p"] == {"uids": [uid]}
        self.reads += 1
        return httpx.Response(200, json={"ok": True, "members": {uid: self.row}})


@pytest.mark.parametrize(("patch", "count", "percent"), [
    ({}, 2, 12.5),
    (dict(images=0, image_amount_micros=0), 0, 0),
    (dict(image_unknown=1, incomplete=True), 2, None),
    (dict(image_unknown=2, image_amount_micros=0, incomplete=True), 2, None),
    (dict(image_unknown=2, image_amount_micros=120000), None, None),
    (dict(images=1, image_amount_micros=0), None, None),
    (dict(month="2027-01"), None, None),
    (dict(images=1, image_unknown=2), None, None),
    (dict(image_amount_micros=1080001), None, None),
    (dict(plan_id="max"), None, None),
])
def test_my_own_image_usage_excludes_private_rates_and_detects_changes(patch, count, percent):
    db = ImageReceipts()
    db.row.update(patch)
    app, _ = make(db, monthly_tracking=True, accounts=True)
    enabled = {"enabled": True, "eligible": True, "model_label": "internal-upstream"}
    app.state.image_generation = lambda _request: enabled
    with TestClient(app) as c:
        assert c.get(USE).status_code == 401
        sign_in(c)
        res = c.get(USE)
        assert res.status_code == 200 and db.reads == 1
        assert "no-store" in res.headers["cache-control"]
        assert res.json()["usage"]["percent"] == 50
        assert res.json()["images"] == {"count": count, "percent": percent, "incomplete": percent is None,
                                       "enabled": True, "label": "BirdImage v1"}
        assert not any(word in res.text for word in ("micros", "internal-upstream", "credit", "cost_"))
        db.plan = "free"
        assert "images" not in c.get(USE).json()
        assert db.reads == 1
