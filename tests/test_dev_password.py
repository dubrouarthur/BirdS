"""Local-only email/password development access uses the ordinary Supabase session."""
import json

import httpx
import pytest
from fastapi.testclient import TestClient
from test_accounts import make

from birds.web.accounts import COOKIE
from birds.web.settings import Settings

ORIGIN = "http://127.0.0.1:8941"
EMAIL = "bird-smoke-local@example.invalid"
PATH = "/api/auth/dev/password"
FORM = {"email": EMAIL, "password": "a synthetic password"}
ENV = {"BIRD_DEV_MODE": "1", "BIRD_DEV_PASSWORD_EMAIL": EMAIL}


def client(app, ip="127.0.0.1", origin=ORIGIN):
    return TestClient(app, base_url=origin, headers={"Origin": origin}, client=(ip, 35199))


def local_auth(*, status=200, confirmed=True, other=False):
    app, fake = make(dev_password_email=EMAIL, sso_providers=("google",), auth_email=False)
    uid = fake.add_user(EMAIL)
    requests = []

    def respond(r):
        if r.url.query != b"grant_type=password":
            return fake.handle(r)
        assert r.url.path == "/auth/v1/token" and r.method == "POST"
        requests.append(json.loads(r.content))
        if status != 200:
            return httpx.Response(status, json={"error": "private reason"})
        session = fake.session_for(uid)
        if confirmed:
            session["user"]["email_confirmed_at"] = "2026-01-03T10:00:00Z"
        if other:
            session["user"]["email"] = "someone@example.invalid"
        return httpx.Response(200, json=session)

    app.state.accounts.auth._client = httpx.Client(transport=httpx.MockTransport(respond))
    return app, requests


def test_flag_never_enables_a_hosted_or_unspecified_account():
    assert Settings.from_env(ENV).dev_password_email == EMAIL
    for extra in ({"BIRD_DEV_MODE": "true"}, {"BIRD_DEV_MODE": ""}, {"VERCEL": "1"}, {"VERCEL_ENV": "preview"},
                  {"VERCEL_DEPLOYMENT_ID": "x"}, {"RAILWAY_PROJECT_ID": "x"}, {"RAILWAY_ENVIRONMENT_ID": "x"}):
        assert not Settings.from_env(ENV | extra).dev_password_email
    for cfg in ({}, {"dev_password_email": "ordinary@example.org"}, {"accounts": False, "dev_password_email": EMAIL}):
        app, _ = make(**cfg)
        assert PATH not in {getattr(x, "path", "") for x in app.routes}
        with client(app) as c:
            assert c.post(PATH, json=FORM).status_code == 404
            assert "dev_password" not in c.get("/api/health").text


def test_dev_direct_loopback_and_origin_required():
    app, sent = local_auth()
    for ip, origin in [("192.0.2.1", ORIGIN), ("127.0.0.1", "https://www.askbird.io")]:
        with client(app, ip, origin) as c:
            assert "dev_password" not in c.get("/api/health").text
            assert c.post(PATH, json=FORM).status_code == 404
    with client(app) as c:
        assert c.post(PATH, json=FORM, headers={"X-Forwarded-Host": "127.0.0.1:8941"}).status_code == 404
        for origin in ("", "http://localhost:8941", "https://www.askbird.io"):
            assert c.post(PATH, json=FORM, headers={"Origin": origin}).status_code == 403
        assert c.post(PATH, json=FORM | {"email": "else@example.invalid"}).status_code == 401
        r = c.post(PATH, json=FORM | {"password": "private" * 100})
        assert r.status_code == 422 and "private" not in r.text
        assert COOKIE not in c.cookies and not sent


def test_dev_auth_uses_supabase_shared_account_and_logout_even_when_otp_is_disabled():
    app, sent = local_auth()
    with client(app) as c:
        h = c.get("/api/health")
        assert EMAIL not in h.text
        assert h.json()["auth"] == {"dev_password": True, "email": False, "sso": ["google"]}
        assert c.post("/api/auth/start", json={"email": EMAIL}).status_code == 404
        r = c.post(PATH, json=FORM)
        assert sent == [FORM] and r.status_code == 200 and r.json()["account"]["email"] == EMAIL
        assert "HttpOnly" in r.headers["set-cookie"] and COOKIE in c.cookies
        assert "access_token" not in r.text and FORM["password"] not in r.text
        assert c.get("/api/auth/me").json()["account"]["email"] == EMAIL
        assert c.post("/api/auth/logout", json={}).status_code == 200
        assert c.get("/api/auth/me").json()["account"] is None


@pytest.mark.parametrize("opts,expected", [
    ({"status": 400}, 401), ({"status": 429}, 429), ({"status": 500}, 503),
    ({"confirmed": False}, 401), ({"other": True}, 401),
])
def test_bad_password_unconfirmed_or_different_identity_does_not_open_session(opts, expected):
    app, sent = local_auth(**opts)
    with client(app) as c:
        r = c.post(PATH, json=FORM)
        assert r.status_code == expected
        assert "private" not in r.text and FORM["password"] not in r.text
        assert COOKIE not in c.cookies
        if expected == 401:
            for _ in range(7):
                assert c.post(PATH, json=FORM).status_code == 401
            assert c.post(PATH, json=FORM).status_code == 429
            assert len(sent) == 8
