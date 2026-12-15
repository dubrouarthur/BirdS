"""Private morning brief routes. Fake accounts, disposable encrypted store and offline Google calls."""
from __future__ import annotations

import asyncio
import hashlib
from datetime import datetime, timedelta
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from birds.web.server import create_app
from birds.web.settings import Settings
from birds.web.studio import chat_connectors, chat_store, identity, personal, personal_data, personal_google

BASE = "https://bird.example.test"
A = identity.Identity("00000000-0000-0000-0000-000000000001", "a@example.test")
B = identity.Identity("00000000-0000-0000-0000-000000000002", "b@example.test")
STATUS = "/api/personal"
DAY = datetime.now(ZoneInfo("Europe/Paris")).date()


def headers(me=A):
    return {"X-Bird-Personal": hashlib.sha256(me.email.encode()).hexdigest()}


@pytest.fixture
def env(monkeypatch):
    cfg = Settings(demo_delay=0, signing="configured", signing_secret=b"test-signing", rate_limit=0)
    store = chat_store.MemoryStore()
    e = SimpleNamespace(me=A, store=store, requests=[], issued=[], renew=[])
    monkeypatch.setattr(identity, "current", lambda _: e.me)
    monkeypatch.setattr(chat_store, "from_settings", lambda _: store)
    monkeypatch.setenv("BIRD_PUBLIC_URL", BASE)
    monkeypatch.setenv("BIRD_GOOGLE_BRIEF", "both")
    monkeypatch.setenv("BIRD_GOOGLE_CLIENT_ID", "123456-test.apps.googleusercontent.com")
    monkeypatch.setenv("BIRD_GOOGLE_CLIENT_SECRET", "private-test-fixture")

    def exchange(source, client, secret, redirect, code, verifier):
        assert (client, secret, code) == ("123456-test.apps.googleusercontent.com", "private-test-fixture", "single-use")
        assert redirect == BASE + personal.CALLBACK
        assert len(verifier) >= 43
        e.issued.append(source)
        return {"access_token": "private-first", "refresh_token": "private-renew", "expires_at": 9999999999}

    def refresh(source, client, secret, token):
        assert token == "private-renew"
        e.renew.append(source)
        return {"access_token": "private-second", "refresh_token": "rotated", "expires_at": 9999999999}

    def fetch(source, token, day, tz):
        e.requests.append((source, token, day, tz.key))
        return {"items": [{"title": "Only here " + source}], "more": False}

    monkeypatch.setattr(personal_google, "exchange", exchange)
    monkeypatch.setattr(personal_google, "refresh", refresh)
    monkeypatch.setattr(personal_data, "fetch", fetch)
    with TestClient(create_app(cfg), base_url=BASE, headers=headers()) as client:
        e.client = client
        e.config = client.app.state.connectors
        yield e


def start(e, source="gmail"):
    r = e.client.post(STATUS + "/authorize", json={"source": source, "lang": "en"})
    assert r.status_code == 200 and "no-store" in r.headers["cache-control"]
    cookie = r.headers["set-cookie"]
    assert all(value in cookie for value in ("HttpOnly", "Secure", "SameSite=lax", "Max-Age=600"))
    url = urlsplit(r.json()["url"])
    assert url.netloc == "accounts.google.com" and "private-test" not in r.text and "code_verifier" not in r.text
    query = parse_qs(url.query)
    assert query["scope"] == [personal_google.SCOPES[source]]
    assert query["redirect_uri"] == [BASE + personal.CALLBACK]
    attempt = hashlib.sha256(query["state"][0].encode()).hexdigest()[:32]
    assert r.json()["flow"] == attempt and (personal.COOKIE + attempt + "=") in cookie
    return {"state": query["state"][0], "code": "single-use"}


def connect(e, source="gmail"):
    flow = start(e, source)
    r = e.client.get(personal.CALLBACK, params=flow, headers={"Sec-Fetch-Site": "cross-site"})
    assert 'data-status="connected"' in r.text and "no-store" in r.headers["cache-control"]
    assert not any(v in r.text for v in ("single-use", "private-", flow["state"], A.email, A.user_id))
    return flow


def brief(e, day=DAY, tz="Europe/Paris"):
    r = e.client.get(STATUS + "/brief", params={"date": day.isoformat(), "tz": tz})
    assert "no-store" in r.headers["cache-control"] and "private-" not in r.text
    return r


def toggle(e, source, value):
    return e.client.post(STATUS + "/preferences", json={"source": source, "enabled": value})


def check_popup(env, params, source, status):
    response = env.client.get(personal.CALLBACK, params=params,
                              headers={"Sec-Fetch-Site": "cross-site", "Accept-Language": "en-GB"})
    attempt = personal._flow_id(params["state"])
    assert f'data-flow="{attempt}"' in response.text
    assert f'data-source="{source}"' in response.text
    assert f'data-status="{status}"' in response.text
    assert f'/static/v/{personal.assets.version()}/personal-done.js' in response.text
    assert 'lang="en"' in response.text
    assert personal.COOKIE + attempt not in env.client.cookies
    assert not any(v in response.text for v in ("single-use", "private-", params["state"], A.email, A.user_id))


@pytest.mark.parametrize("first", ["gmail", "calendar"])
def test_two_tabs_share_browser_but_not_google_flows(env, first):
    flows = {source: start(env, source) for source in ("gmail", "calendar")}
    next_source = "calendar" if first == "gmail" else "gmail"
    check_popup(env, flows[first], first, "connected")
    check_popup(env, flows[next_source], next_source, "connected")
    assert env.issued == [first, next_source]
    assert set(brief(env).json()["sources"]) == {"gmail", "calendar"}


def test_denying_one_popup_does_not_cancel_another_for_the_same_source(env):
    first, second = start(env), start(env)
    assert first["state"] != second["state"]
    check_popup(env, {**second, "error": "access_denied"}, "gmail", "denied")
    check_popup(env, first, "gmail", "connected")
    assert env.issued == ["gmail"]


@pytest.mark.parametrize("other", [B, identity.ANONYMOUS])
def test_changed_session_ends_only_its_popup_without_leaving_a_replay(env, other):
    mail, calendar = start(env), start(env, "calendar")
    env.me = other
    check_popup(env, mail, "", "expired")
    env.me = A
    check_popup(env, mail, "", "expired")
    check_popup(env, calendar, "calendar", "connected")
    assert env.issued == ["calendar"]


def test_abandoned_popups_are_bounded_and_do_not_break_new_consent(env):
    flows = [start(env) for _ in range(personal.MAX_FLOWS + 3)]
    assert len(env.client.cookies) == personal.MAX_FLOWS
    check_popup(env, flows[0], "", "expired")
    check_popup(env, flows[-1], "gmail", "connected")
    assert env.issued == ["gmail"]


def test_independent_sources_and_private_projection(env):
    assert brief(env).json()["sources"] == {}
    for source in ("gmail", "calendar"):
        connect(env, source)
    assert "private-" not in repr(env.store.data)
    state = env.client.get(STATUS)
    assert "private-" not in state.text and "no-store" in state.headers["cache-control"]
    assert all(v["connected"] and v["enabled"] for v in state.json()["sources"].values())
    assert set(brief(env).json()["sources"]) == {"gmail", "calendar"}
    assert len(env.requests) == 2
    assert set(brief(env, DAY + timedelta(days=1)).json()["sources"]) == {"calendar"}
    assert toggle(env, "calendar", False).is_success
    assert set(brief(env).json()["sources"]) == {"gmail"}
    assert env.client.delete(STATUS + "/gmail").is_success
    assert brief(env).json()["sources"] == {}
    assert len(env.requests) == 4
    assert toggle(env, "calendar", True).is_success
    assert set(brief(env).json()["sources"]) == {"calendar"}
    assert env.issued == ["gmail", "calendar"]


def test_private_sources_are_never_mcp_tools(env):
    connect(env)
    assert env.client.get("/api/connectors").json()["connectors"] == []
    path = "/api/connectors/" + chat_store.PERSONAL_IDS["gmail"]
    assert env.client.delete(path).status_code == 422
    assert asyncio.run(chat_connectors.resolve_chat(None, {"account": True}, env.config)) is None
    assert brief(env).json()["sources"]["gmail"]["status"] == "ok"


def test_session_and_same_origin_required_even_for_read(env):
    connect(env)
    assert env.client.get(STATUS, headers={"Origin": "https://other.example.test"}).status_code == 403
    assert env.client.delete(STATUS + "/gmail", headers={"Sec-Fetch-Site": "same-site"}).status_code == 403
    env.me = B
    assert env.client.get(STATUS).status_code == 409
    env.client.headers.update(headers(B))
    assert brief(env).json()["sources"] == {}
    env.store.data[B.user_id] = env.store.data[A.user_id].copy()
    assert brief(env).json()["sources"] == {}
    env.me = identity.ANONYMOUS
    assert env.client.get(STATUS).status_code == 401
    assert env.client.post(STATUS + "/authorize", json={"source": "gmail"}).status_code == 401
    assert not env.requests


@pytest.mark.parametrize("reason", ["owner", "state", "expired", "iss", "consent", "cookie", "duplicate"])
def test_callback_rejects_bad_flow_before_exchange(env, monkeypatch, reason):
    flow = start(env)
    if reason == "owner":
        env.me = B
    if reason == "state":
        flow["state"] = "other"
    if reason == "expired":
        monkeypatch.setattr(personal, "time", SimpleNamespace(time=lambda: 9999999999))
    if reason == "iss":
        flow["iss"] = "https://other.example.test"
    if reason == "consent":
        flow["error"] = "access_denied"
    if reason == "cookie":
        env.client.cookies.clear()
    if reason == "duplicate":
        flow["state"] = [flow["state"], "bad"]
    r = env.client.get(personal.CALLBACK, params=flow)
    assert 'data-status="connected"' not in r.text and not env.issued


@pytest.mark.parametrize("disconnect", [True, False])
def test_first_grant_cannot_override_a_newer_decision_during_exchange(env, monkeypatch, disconnect):
    flow = start(env)
    assert not env.client.get(STATUS).json()["sources"]["gmail"]["connected"]
    original = personal_google.exchange

    def exchange(*args):
        pair = original(*args)
        # Another device completes its first grant and then disables or removes it.
        marker = personal._reserve(env.config, A, "gmail")
        enabled = personal._swap(env.config, A, "gmail", marker, {**pair, "enabled": True})
        if disconnect:
            env.store.call("delete", A.user_id, {"id": chat_store.PERSONAL_IDS["gmail"]})
        else:
            personal._swap(env.config, A, "gmail", enabled, {**pair, "enabled": False})
        return pair

    monkeypatch.setattr(personal_google, "exchange", exchange)
    response = env.client.get(personal.CALLBACK, params=flow)
    assert 'data-status="connected"' not in response.text
    state = env.client.get(STATUS).json()["sources"]["gmail"]
    assert state["connected"] is not disconnect and not state["enabled"]
    assert brief(env).json()["sources"] == {} and not env.requests


def test_replay_and_late_reconnect_cannot_restore_a_deleted_source(env):
    flow = connect(env)
    env.client.get(personal.CALLBACK, params=flow)
    pending = start(env)
    env.client.delete(STATUS + "/gmail")
    env.client.get(personal.CALLBACK, params=pending)
    assert env.issued == ["gmail"] and brief(env).json()["sources"] == {}


def test_one_unauthorized_refresh_and_rotation(env, monkeypatch):
    connect(env)
    original = personal_data.fetch

    def stale(source, token, *more):
        if token == "private-first":
            raise personal_data.PersonalError("expired")
        return original(source, token, *more)

    monkeypatch.setattr(personal_data, "fetch", stale)
    for _ in range(2):
        assert brief(env).json()["sources"]["gmail"]["status"] == "ok"
    assert env.renew == ["gmail"]
    assert [r[1] for r in env.requests] == ["private-second", "private-second"]


@pytest.mark.parametrize("reason", ["unavailable", "denied", "expired"])
def test_outage_and_revocation_are_isolated(env, monkeypatch, reason):
    connect(env)
    connect(env, "calendar")
    original = personal_data.fetch
    calls = []

    def lost(source, *rest):
        if source == "calendar":
            return original(source, *rest)
        calls.append(True)
        raise personal_data.PersonalError(reason)

    monkeypatch.setattr(personal_data, "fetch", lost)
    for _ in range(2):
        row = brief(env).json()["sources"]
        assert row["calendar"]["status"] == "ok"
        assert row["gmail"]["status"] == ("unavailable" if reason == "unavailable" else "expired")
    assert len(calls) == {"denied": 1, "expired": 2, "unavailable": 2}[reason]


def test_disconnect_in_flight_discards_late_mail(env, monkeypatch):
    connect(env)
    original = personal_data.fetch

    def late(*args):
        env.store.call("delete", A.user_id, {"id": chat_store.PERSONAL_IDS["gmail"]})
        return original(*args)

    monkeypatch.setattr(personal_data, "fetch", late)
    assert brief(env).json()["sources"] == {}
    assert len(env.requests) == 1


def test_dates_and_invalid_sources(env):
    connect(env)
    for day in (DAY - timedelta(days=1), DAY + timedelta(days=2)):
        assert brief(env, day).status_code == 422
    assert brief(env, tz="../outside").status_code == 422
    assert env.client.post(STATUS + "/authorize", json={"source": "drive"}).status_code == 422
    assert toggle(env, "gmail", "true").status_code == 422
    assert not env.requests


def test_missing_credentials_do_not_claim_success_and_allow_removal(env, monkeypatch):
    connect(env)
    monkeypatch.delenv("BIRD_GOOGLE_CLIENT_SECRET")
    assert env.client.get(STATUS).json() == {"available": False, "sources": {}}
    assert env.client.post(STATUS + "/authorize", json={"source": "calendar"}).status_code == 503
    assert brief(env).json() == {"available": False, "sources": {}}
    assert env.client.delete(STATUS + "/gmail").is_success and not env.requests


@pytest.mark.parametrize(("key", "value"), [
    ("BIRD_GOOGLE_BRIEF", "off"),
    ("BIRD_GOOGLE_BRIEF", "unknown"),
    ("BIRD_GOOGLE_CLIENT_ID", "pending"),
    ("BIRD_GOOGLE_CLIENT_SECRET", "not-ready"),
    ("BIRD_PUBLIC_URL", "https://other.example.test"),
])
def test_unconfigured_catalogue_and_brief_omit_sources_without_loading_secrets(env, monkeypatch, key, value):
    connect(env)
    monkeypatch.setenv(key, value)
    monkeypatch.setattr(personal, "_read", lambda *args: pytest.fail("Inactive source read"))
    for r in (env.client.get(STATUS), brief(env)):
        assert r.status_code == 200 and r.json() == {"available": False, "sources": {}}
    assert not env.requests


def test_staging_valid_credentials_does_not_publish_google(env, monkeypatch):
    monkeypatch.delenv("BIRD_GOOGLE_BRIEF")
    assert env.client.get(STATUS).json() == {"available": False, "sources": {}}
    for source in chat_store.PERSONAL_IDS:
        assert env.client.post(STATUS + "/authorize", json={"source": source}).status_code == 503
    assert not env.issued


@pytest.mark.parametrize(("active", "hidden"), [("calendar", "gmail"), ("gmail", "calendar")])
def test_only_published_source_can_be_connected_and_read(env, monkeypatch, active, hidden):
    connect(env, hidden)
    pending = start(env, hidden)
    monkeypatch.setenv("BIRD_GOOGLE_BRIEF", active)
    check_popup(env, pending, hidden, "unavailable")
    assert env.issued == [hidden]
    assert set(env.client.get(STATUS).json()["sources"]) == {active}
    assert env.client.post(STATUS + "/authorize", json={"source": hidden}).status_code == 503
    assert toggle(env, hidden, True).status_code == 503
    connect(env, active)
    assert set(brief(env).json()["sources"]) == {active}
    tomorrow = brief(env, DAY + timedelta(days=1)).json()
    assert tomorrow["available"] == (active == "calendar")
    assert {q[0] for q in env.requests} == {active}
    assert env.client.delete(STATUS + "/" + hidden).is_success
