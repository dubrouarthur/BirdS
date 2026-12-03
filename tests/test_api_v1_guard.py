"""The /api/v1 guard (docs/API.md « Authentification et sécurité »): key only, never a browser, never a cookie,
no x-bird-* header, off unless configured; /api/* keeps its own same-origin rule."""

from __future__ import annotations

import pytest

pytest.importorskip("fastapi")

from api_helpers import OWNER, Scripted, answer, auth, issue, make_app, settings, usage
from fastapi.testclient import TestClient

from birds.web.api_keys import new_key
from birds.web.server import create_app

RUN = {"messages": [{"role": "user", "content": "Bonjour"}]}


def _ok_backend():
    return Scripted(*[[answer("Bonjour !"), usage(100, 20)] for _ in range(20)])


def code(r) -> str:
    return r.json()["error"]["code"]


def test_keys_missing_invalid_revoked_expired_and_beta_revoked():
    app, key = make_app(_ok_backend())
    api = app.state.api
    with TestClient(app) as c:
        assert code(c.post("/api/v1/run", json=RUN)) == "missing_key"
        assert code(c.post("/api/v1/run", json=RUN, headers=auth("nope"))) == "invalid_key"
        assert code(c.post("/api/v1/run", json=RUN, headers=auth(new_key()))) == "invalid_key"
        revoked = issue(api, OWNER, revoked_at=1.0)
        r = c.post("/api/v1/run", json=RUN, headers=auth(revoked))
        assert r.status_code == 401 and code(r) == "revoked_key"
        expired = issue(api, OWNER, expires_at=1.0)
        assert code(c.post("/api/v1/run", json=RUN, headers=auth(expired))) == "expired_key"
        ok = c.post("/api/v1/run", json=RUN, headers=auth(key))
        assert ok.status_code == 200, ok.text
        api.key_store.beta.clear()
        api.checker._cache.clear()
        r = c.post("/api/v1/run", json=RUN, headers=auth(key))
        assert r.status_code == 403 and code(r) == "beta_revoked"


def test_error_envelope_and_request_id():
    app, _ = make_app(_ok_backend())
    with TestClient(app) as c:
        r = c.post("/api/v1/run", json=RUN, headers={"Accept-Language": "en"})
    err = r.json()["error"]
    assert set(err) >= {"type", "code", "message", "param", "request_id", "retryable"}
    assert err["type"] == "authentication" and err["message"].startswith("Missing API key")
    assert r.headers["x-request-id"] == err["request_id"] and err["request_id"].startswith("req_")
    assert len(err["request_id"]) == 4 + 26


def test_browser_requests_are_refused_and_nothing_cors_or_cookie():
    app, key = make_app(_ok_backend())
    with TestClient(app) as c:
        for h in ({"Origin": "https://evil.test"}, {"Sec-Fetch-Site": "same-origin"}, {"Origin": "http://testserver"}):
            r = c.post("/api/v1/run", json=RUN, headers=auth(key, **h))
            assert r.status_code == 403 and code(r) == "browser_not_allowed"
        c.cookies.set("bird_s", "session")
        c.cookies.set("bird_q", "quota")
        r = c.post("/api/v1/run", json=RUN, headers=auth(key))
        assert r.status_code == 200
        assert "set-cookie" not in r.headers and not any(h.startswith("access-control") for h in r.headers)
        assert r.headers["cache-control"] == "no-store" and r.headers["x-content-type-options"] == "nosniff"
        assert r.headers["referrer-policy"] == "no-referrer"
        # a session cookie alone is not a key
        assert code(c.post("/api/v1/run", json=RUN)) == "missing_key"


@pytest.mark.parametrize("header", ["x-bird-mode", "x-bird-endpoint", "x-bird-token", "x-bird-access", "x-bird-admin"])
def test_bird_headers_are_refused(header):
    app, key = make_app(_ok_backend())
    with TestClient(app) as c:
        r = c.post("/api/v1/run", json=RUN, headers=auth(key, **{header: "user"}))
    assert r.status_code == 400 and code(r) == "unsupported_header" and r.json()["error"]["param"] == header


@pytest.mark.parametrize(
    "kw", [{"api_enabled": False}, {"api_key_pepper": None}, {"signing": "ephemeral"}]
)
def test_api_disabled(kw):
    app, key = make_app(_ok_backend(), **kw)
    with TestClient(app) as c:
        r = c.post("/api/v1/run", json=RUN, headers=auth(key))
        health = c.get("/api/health").json()
    assert r.status_code == 503 and code(r) == "api_disabled" and r.json()["error"]["retryable"] is False
    if not kw.get("api_enabled", True) or "api_key_pepper" in kw:
        assert health["api"] == {"enabled": False}


def test_api_off_without_database_but_static_test_keys_work():
    from birds.web.api_keys import key_hash

    test_key = new_key("test")
    s = settings(api_test_key_hashes=(key_hash("pepper-for-tests", test_key),))
    app = create_app(s, server_backend=_ok_backend())  # no Supabase: no key store, no wallet
    with TestClient(app) as c:
        live = c.post("/api/v1/run", json=RUN, headers=auth(new_key()))
        test = c.post("/api/v1/run", json=RUN, headers=auth(test_key))
    assert live.status_code == 503 and code(live) == "api_disabled"
    assert test.status_code == 200 and test.headers["x-bird-test"] == "1"
    assert test.json()["credits"]["charged"] == 0


def test_chat_keeps_its_same_origin_rule_and_account_routes_refuse_bearer():
    app, key = make_app(_ok_backend())
    with TestClient(app) as c:
        r = c.post("/api/chat", json=RUN, headers={"Origin": "https://evil.test"})
        assert r.status_code == 403 and r.json()["detail"]["code"] == "cross_origin"
        r = c.get("/api/account/api", headers=auth(key))
        assert r.status_code == 400 and r.json()["detail"]["code"] == "bearer_not_accepted"


def test_unknown_route_and_bad_json():
    app, key = make_app(_ok_backend())
    with TestClient(app) as c:
        assert code(c.get("/api/v1/nothing", headers=auth(key))) == "not_found"
        r = c.post("/api/v1/run", content=b"{not json", headers=auth(key, **{"Content-Type": "application/json"}))
        assert r.status_code == 400 and code(r) == "bad_json"
        r = c.post("/api/v1/run", json={**RUN, "temperature": 0.2}, headers=auth(key))
        assert r.status_code == 400 and code(r) == "unsupported_parameter" and r.json()["error"]["param"] == "temperature"


def test_rate_limit_per_key_with_retry_after():
    app, key = make_app(_ok_backend(), api_rate_per_min=2)
    with TestClient(app) as c:
        a = c.get("/api/v1/models", headers=auth(key))
        b = c.get("/api/v1/models", headers=auth(key))
        r = c.get("/api/v1/models", headers=auth(key))
    assert a.headers["ratelimit-limit"] == "2" and a.headers["ratelimit-remaining"] == "1"
    assert b.status_code == 200 and r.status_code == 429 and code(r) == "rate_limited"
    assert int(r.headers["retry-after"]) >= 1 and r.headers["ratelimit-remaining"] == "0"


def test_logs_never_carry_the_key_its_hash_or_content(capsys):
    from birds.web.api_keys import key_hash

    app, key = make_app(_ok_backend())
    with TestClient(app) as c:
        c.post("/api/v1/run", json={"messages": [{"role": "user", "content": "SECRET-CONTENT-42"}],
                                    "metadata": {"client_ref": "META-99"}}, headers=auth(key))  # fmt: skip
        c.post("/api/v1/run", json=RUN, headers=auth(key + "x"))
    out = capsys.readouterr().out
    assert '"event": "api"' in out
    for secret in (key, key_hash("pepper-for-tests", key), "SECRET-CONTENT-42", "META-99"):
        assert secret not in out


def test_validation_errors_speak_the_caller_language():
    """A body validation error in French by default, in English on Accept-Language: en (audit 4); code and param
    unchanged."""
    app, key = make_app(_ok_backend())
    with TestClient(app) as c:
        fr = c.post("/api/v1/documents/ask", json={"question": "x"}, headers=auth(key))
        en = c.post("/api/v1/documents/ask", json={"question": "x"}, headers={**auth(key), "Accept-Language": "en"})
        extra = c.post("/api/v1/run", json={**RUN, "temperature": 1}, headers=auth(key))
    assert fr.status_code == en.status_code == 400
    a, b = fr.json()["error"], en.json()["error"]
    assert a["code"] == b["code"] == "invalid_value" and a["param"] == b["param"] == "files"
    assert a["message"] == "files est obligatoire" and b["message"] == "files is required"
    assert "Field required" not in fr.text
    assert code(extra) == "unsupported_parameter" and "n'est pas un paramètre" in extra.json()["error"]["message"]
