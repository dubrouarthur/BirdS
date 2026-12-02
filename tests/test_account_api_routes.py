"""« Clés API » routes of the Settings (/api/account/api*): 404 without accounts, 401 signed out, the waitlist, the
beta-required flow, a key shown once and usable at once, revocation of one's own keys only."""

from __future__ import annotations

import pytest

pytest.importorskip("fastapi")

from api_helpers import OTHER, OWNER, Scripted, answer, auth, make_app, usage
from fastapi.testclient import TestClient


class Who:
    id: str
    email: str = "x@example.org"

    def __init__(self, uid):
        self.id = uid


def with_accounts(app, uid):
    import types

    app.state.account_of = lambda request: Who(uid[0]) if uid[0] else None
    # the merged accounts module always registers account_of; its own « enabled » flag says accounts are on
    app.state.accounts = types.SimpleNamespace(enabled=True)
    return app


def test_404_without_accounts():
    app, _ = make_app(Scripted())
    with TestClient(app) as c:
        assert c.get("/api/account/api").status_code == 404
        assert c.post("/api/account/api/keys", json={}).status_code == 404


def test_404_when_the_api_is_off():
    app, _ = make_app(Scripted(), api_enabled=False)
    with_accounts(app, [OWNER])
    with TestClient(app) as c:
        assert c.get("/api/account/api").status_code == 404


def test_signed_out_is_401_and_cross_origin_refused():
    uid = [None]
    app, _ = make_app(Scripted())
    with_accounts(app, uid)
    with TestClient(app) as c:
        assert c.get("/api/account/api").status_code == 401
        uid[0] = OWNER
        r = c.post("/api/account/api/keys", json={}, headers={"Origin": "https://evil.test"})
        assert r.status_code == 403


def test_waitlist_then_beta_then_key_shown_once_and_revoked():
    uid = [OTHER]
    app, _ = make_app(Scripted([answer("ok"), usage()]))
    with_accounts(app, uid)
    api = app.state.api
    with TestClient(app) as c:
        assert c.get("/api/account/api").json()["beta"] == "none"
        r = c.post("/api/account/api/keys", json={"label": "prod"})
        assert r.status_code == 403 and r.json()["detail"]["code"] == "beta_required"
        assert c.post("/api/account/api/request-access", json={"use_case": "factures"}).status_code == 422
        r = c.post("/api/account/api/request-access", json={"use_case": "Lire nos factures", "consent": True})
        assert r.status_code == 202 and r.json() == {"beta": "requested"}
        assert c.post("/api/account/api/request-access", json={"consent": True}).status_code == 202  # idempotent
        assert c.get("/api/account/api").json()["beta"] == "requested"
        assert api.key_store.waitlist[OTHER]["use_case"] == "Lire nos factures"
        # the owner grants the beta in the database and some credits
        api.key_store.beta.add(OTHER)
        api.wallet.grant(OTHER, 500, "pilote")
        st = c.get("/api/account/api").json()
        assert st["beta"] == "enabled" and st["balance"] == 500 and st["keys"] == []
        assert st["ledger"][0]["reason"] == "grant" and st["pricing"]["note"] == "tarif bêta, susceptible d'évoluer"
        r = c.post("/api/account/api/keys", json={"label": "prod", "mode": "live", "expires_in_days": 90})
        assert r.status_code == 201
        made = r.json()
        key = made["key"]
        assert key.startswith("bird_sk_live_") and made["prefix"] == key[:17] and made["expires_at"]
        listed = c.get("/api/account/api").json()["keys"]
        assert "key" not in listed[0] and "key_hash" not in listed[0] and listed[0]["prefix"] == key[:17]
        assert key not in c.get("/api/account/api").text  # shown once
        # usable at once on /api/v1
        c.cookies.clear()
        assert c.post("/api/v1/run", json={"messages": [{"role": "user", "content": "x"}]}, headers=auth(key)).status_code == 200
        # someone else cannot revoke it
        uid[0] = OWNER
        assert c.delete(f"/api/account/api/keys/{made['id']}").status_code == 404
        assert c.delete("/api/account/api/keys/not-a-uuid").status_code == 404
        uid[0] = OTHER
        assert c.delete(f"/api/account/api/keys/{made['id']}").status_code == 204
        r = c.post("/api/v1/run", json={"messages": [{"role": "user", "content": "x"}]}, headers=auth(key))
        assert r.status_code == 401 and r.json()["error"]["code"] == "revoked_key"


def test_key_cap():
    uid = [OWNER]
    app, _ = make_app(Scripted())  # OWNER already has one key
    with_accounts(app, uid)
    app.state.api.key_store.keys.clear()
    with TestClient(app) as c:
        codes = [c.post("/api/account/api/keys", json={"label": f"k{i}"}).status_code for i in range(5)]
        assert codes == [201] * 5
        r = c.post("/api/account/api/keys", json={"label": "k6"})
    assert r.status_code == 429 or r.json()["detail"]["code"] == "too_many_keys"
