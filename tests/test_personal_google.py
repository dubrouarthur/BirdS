"""Google consent and renewal. Only synthetic requests through MockTransport."""
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from birds.web.studio import personal_google as google

CLIENT = "bird.apps.example"
SECRET = "synthetic-client-value"
CALLBACK = "https://bird.example/api/personal/callback"
CODE = "synthetic/code+value"
VERIFIER = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"  # RFC 7636, appendix B
CHALLENGE = "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"
TOKEN = "https://oauth2.googleapis.com/token"
BASE = {"token_type": "Bearer", "access_token": "first.access", "expires_in": 3600}
GRANT = {**BASE, "refresh_token": "first//renewal", "scope": google.SCOPES["gmail"]}


@pytest.fixture(autouse=True)
def backend(monkeypatch):
    sent, replies = [], []

    def handle(request):
        sent.append(request)
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(google, "HTTP_FACTORY", lambda: httpx.Client(transport=httpx.MockTransport(handle)))
    return sent, replies


def exchange(source="gmail"):
    return google.exchange(source, CLIENT, SECRET, CALLBACK, CODE, VERIFIER)


def renew():
    return google.refresh("gmail", CLIENT, SECRET, GRANT["refresh_token"])


@pytest.mark.parametrize(("source", "scope"), [
    ("gmail", "https://www.googleapis.com/auth/gmail.metadata"),
    ("calendar", "https://www.googleapis.com/auth/calendar.events.readonly"),
])
def test_consent_pkce_and_grants_are_separate(backend, monkeypatch, source, scope):
    sent, replies = backend
    state = "synthetic+opaque/state"
    url = urlsplit(google.authorize_url(source, CLIENT, CALLBACK, state, VERIFIER))
    assert (url.scheme, url.netloc, url.path) == ("https", "accounts.google.com", "/o/oauth2/v2/auth")
    assert not url.fragment
    assert parse_qs(url.query) == {
        "response_type": ["code"], "client_id": [CLIENT], "redirect_uri": [CALLBACK],
        "state": [state], "scope": [scope], "access_type": ["offline"], "prompt": ["consent"],
        "include_granted_scopes": ["false"], "code_challenge": [CHALLENGE], "code_challenge_method": ["S256"],
    }
    assert not sent
    replies.append(httpx.Response(200, json={**GRANT, "scope": scope, "ignored": "upstream-only"}))
    monkeypatch.setattr(google.time, "time", lambda: 1700000000)
    assert exchange(source) == {
        "access_token": "first.access", "refresh_token": "first//renewal", "expires_at": 1700003600,
    }
    request, = sent
    assert request.method == "POST" and str(request.url) == TOKEN
    assert max(request.extensions["timeout"].values()) <= 10
    assert parse_qs(request.content.decode()) == {
        "client_id": [CLIENT], "client_secret": [SECRET], "code": [CODE], "redirect_uri": [CALLBACK],
        "code_verifier": [VERIFIER], "grant_type": ["authorization_code"],
    }


@pytest.mark.parametrize("verifier", ["", "q" * 42, "q" * 129, "q" * 43 + "é", "q" * 43 + " "])
def test_reject_bad_verifier_before_contacting_google(backend, verifier):
    with pytest.raises(google.GoogleError, match="denied"):
        google.authorize_url("calendar", CLIENT, CALLBACK, "opaque", verifier)
    with pytest.raises(google.GoogleError, match="denied"):
        google.exchange("calendar", CLIENT, SECRET, CALLBACK, CODE, verifier)
    assert not backend[0]


def test_missing_state_unsupported_service_and_missing_renewal_are_local_errors(backend):
    with pytest.raises(google.GoogleError, match="denied"):
        google.authorize_url("gmail", CLIENT, CALLBACK, "", VERIFIER)
    with pytest.raises(google.GoogleError, match="denied"):
        exchange("drive")
    with pytest.raises(google.GoogleError, match="expired"):
        google.refresh("gmail", CLIENT, SECRET, "")
    assert not backend[0]


@pytest.mark.parametrize("rotated", [False, True])
def test_refresh_rotates_or_retains_verified_grant(backend, rotated):
    sent, replies = backend
    grant = {**GRANT, "refresh_token": "second.refresh"} if rotated else BASE
    replies.append(httpx.Response(200, json=grant))
    assert renew()["refresh_token"] == ("second.refresh" if rotated else "first//renewal")
    request, = sent
    assert request.method == "POST" and str(request.url) == TOKEN
    assert parse_qs(request.content.decode()) == {
        "client_id": [CLIENT], "client_secret": [SECRET], "grant_type": ["refresh_token"],
        "refresh_token": ["first//renewal"],
    }


@pytest.mark.parametrize("call", [exchange, renew])
@pytest.mark.parametrize("scope", [google.SCOPES["calendar"], " ".join(google.SCOPES.values()), "", None])
def test_wrong_or_combined_scope_is_refused(backend, call, scope):
    backend[1].append(httpx.Response(200, json={**GRANT, "scope": scope}))
    with pytest.raises(google.GoogleError, match="denied"):
        call()


def test_initial_grant_requires_positive_scope_and_offline_consent(backend):
    for missing in ("refresh_token", "scope"):
        backend[1].append(httpx.Response(200, json={k: v for k, v in GRANT.items() if k != missing}))
        with pytest.raises(google.GoogleError, match="denied"):
            exchange()


@pytest.mark.parametrize(("call", "status", "reason", "error"), [
    (exchange, 400, "invalid_grant", "denied"),
    (renew, 400, "invalid_grant", "expired"),
    (exchange, 400, "invalid_scope", "denied"),
    (renew, 403, "access_denied", "denied"),
    (renew, 401, "invalid_client", "unavailable"),
    (renew, 429, "rate_limit", "unavailable"),
    (exchange, 503, "server_error", "unavailable"),
])
def test_failure_codes_do_not_expose_google_or_request_details(backend, caplog, call, status, reason, error):
    backend[1].append(httpx.Response(status, json={"error": reason, "error_description": SECRET}))
    with pytest.raises(google.GoogleError) as caught:
        call()
    assert caught.value.code == str(caught.value) == error
    for value in (SECRET, VERIFIER, CODE, GRANT["refresh_token"]):
        assert value not in caplog.text + repr(caught.value)


@pytest.mark.parametrize("reply", [
    httpx.TimeoutException(SECRET),
    httpx.Response(307, headers={"location": "https://other.example/token"}),
    httpx.Response(200, content=b"not json"),
    httpx.Response(200, json=[]),
    httpx.Response(200, json={**GRANT, "extra": "x" * 33000}),
    httpx.Response(200, json={**GRANT, "access_token": "text\nmore"}),
    httpx.Response(200, json={**GRANT, "token_type": "other"}),
    httpx.Response(200, json={**GRANT, "expires_in": -1}),
    httpx.Response(200, json={**GRANT, "expires_in": True}),
])
def test_malformed_timeout_or_redirect_is_not_replayed(backend, reply):
    sent, replies = backend
    replies.append(reply)
    with pytest.raises(google.GoogleError, match="^unavailable$"):
        exchange()
    assert len(sent) == 1
