"""Integration of the model editor, read-only price book and usage receipts."""
import httpx
import pytest
from fastapi.testclient import TestClient

from birds.web import model_energy as e
from tests.test_accounts import make
from tests.test_admin import CODE, WRITE, signed
from tests.test_cloud_prices import QuoteDB

URL = "/api/admin/birdcloud/energy"
F = "bird-35b-factory"
EVENT = dict(type="usage", tokens_kind="counted", prompt_tokens=2000, completion_tokens=1000, cached_tokens=1000)
BODY = dict(model_id="bird35", revision=0, wh_per_1k_in=0.01, wh_per_1k_out=0.2)


def test_unmetered_hf_and_cached_prefix():
    first = e.carbon(e.enrich(EVENT, F, {}), None)
    assert first["energy_kind"] == "estimated"
    assert first["energy_basis"]["profile"] == "a100"
    assert first["energy_wh"] == pytest.approx(0.982)
    assert first["co2_g"] == pytest.approx(0.028478)
    assert e.carbon(first, 0)["co2_g"] == 0
    small = e.enrich({**EVENT, "completion_tokens": 1, "prompt_tokens": 0}, F, {})
    assert 0 < e.carbon(small, None)["co2_g"] < 0.0001
    assert "energy_wh" not in EVENT
    assert e.enrich(EVENT, "other", {}) == EVENT


def test_scenario_never_overwrites_measurement_or_calibration():
    measured = {**EVENT, "energy_kind": "measured", "energy_wh": 0.03}
    edited = {"bird35": e.Profile(**BODY)}
    assert e.enrich(measured, "bird-35b", edited) == measured
    calibrated = {**measured, "energy_kind": "estimated"}
    assert e.enrich(calibrated, "bird-35b", {}) == calibrated
    assert e.enrich(calibrated, "bird-35b", edited)["energy_wh"] == 0.21
    assert e.enrich(EVENT, F, edited)["energy_wh"] == pytest.approx(0.982)
    models = [{"id": F}, {"id": "bird-35b"}, {"id": "other"}]
    e.describe(models, edited)
    assert models[0]["energy"]["profile"] == "a100"
    assert models[1]["energy"]["profile"] == "operator"
    assert "energy" not in models[2]


@pytest.mark.parametrize("change", [
    {"tokens_kind": "scripted"}, {"prompt_tokens": None}, {"completion_tokens": -1},
    {"completion_tokens": 0, "prompt_tokens": 0}, {"energy_source": "memo"}, {"type": "answer"},
])
def test_do_not_guess(change):
    event = {**EVENT, **change}
    assert e.enrich(event, F, {}) == event


class DB(QuoteDB):
    row = None

    def rpc(self, name, args):
        if name != "bird_model_energy":
            return super().rpc(name, args)
        if args["op"] == "read":
            return httpx.Response(200, json={"ok": True, "profiles": [self.row] if self.row else []})
        body = args["p"]
        if body["revision"] != (self.row or {}).get("revision", 0):
            return httpx.Response(200, json={"ok": False, "code": "conflict"})
        self.row = {**body, "revision": body["revision"] + 1}
        return httpx.Response(200, json={"ok": True, "profile": self.row})


def test_admin_pair_version_reset_and_pricing_isolation():
    db = DB()
    app, _ = make(db, admin_code=CODE, accounts=True)
    c = TestClient(app)
    assert c.get(URL).status_code == 401
    assert c.post(URL, headers=WRITE, json=BODY).status_code == 401
    signed(c)
    assert c.get(URL).json()["profiles"] == []
    for bad in [None, 0, -1, 1e6, True, "1.2"]:
        assert c.post(URL, headers=WRITE, json={**BODY, "wh_per_1k_in": bad}).status_code == 422
    assert c.post(URL, headers=WRITE, json={**BODY, "model_id": "missing"}).status_code == 422
    assert c.post(URL, headers=WRITE, json=BODY).json()["profile"]["revision"] == 1
    assert c.post(URL, headers=WRITE, json=BODY).status_code == 409
    profiles = app.state.energy_profiles
    assert e.enrich(EVENT, "bird-35b", profiles.snapshot())["energy_wh"] == 0.21
    assert c.get(URL).json()["profiles"] == [{**BODY, "revision": 1}]
    reset = dict(model_id="bird35", revision=1, wh_per_1k_in=None, wh_per_1k_out=None)
    assert c.post(URL, headers=WRITE, json=reset).json()["profile"]["revision"] == 2
    assert e.enrich(EVENT, "bird-35b", profiles.snapshot())["energy_basis"]["profile"] == "a100"
    assert "save" not in db.calls and db.price["version"] == 2
