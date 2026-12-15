"""Google OAuth for the personal sections of a brief. Each grant belongs to one source.

The caller binds state and the PKCE verifier to the signed-in account and seals each returned
bundle separately. Only the authorization URL is intended for the browser.
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
import time
from urllib.parse import urlencode, urlsplit

import httpx

SCOPES = {
    "gmail": "https://www.googleapis.com/auth/gmail.metadata",
    "calendar": "https://www.googleapis.com/auth/calendar.events.readonly",
}
CALLBACK = "/api/personal/google/callback"
_AUTHORIZE = "https://accounts.google.com/o/oauth2/v2/auth"
_TOKEN = "https://oauth2.googleapis.com/token"
_VERIFIER = re.compile(r"[A-Za-z0-9._~-]{43,128}")
_CREDENTIAL = re.compile(r"[A-Za-z0-9._~+/=-]{1,4096}")
_TIMEOUT = 6.0
_LIMIT = 32_000
HTTP_FACTORY = None  # Test client factory with a MockTransport.


class GoogleError(Exception):
    """Only stable local codes, never an upstream description or request."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def callback_url(base: str) -> str | None:
    """Only the configured public HTTPS origin, independent of the request's Host header."""
    origin = base.rstrip("/")
    if not re.fullmatch(r"https://[A-Za-z0-9][A-Za-z0-9.-]*(?::[0-9]{1,5})?", origin):
        return None
    try:
        if urlsplit(origin).port == 0:
            return None
    except ValueError:
        return None
    return origin + CALLBACK


def _scope(source: str) -> str:
    if source not in SCOPES:
        raise GoogleError("denied")
    return SCOPES[source]


def _check_verifier(verifier: str) -> None:
    if not isinstance(verifier, str) or not _VERIFIER.fullmatch(verifier):
        raise GoogleError("denied")


def authorize_url(source: str, client_id: str, redirect_uri: str, state: str, verifier: str) -> str:
    _check_verifier(verifier)
    if not state or not client_id or not redirect_uri:
        raise GoogleError("denied")
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return _AUTHORIZE + "?" + urlencode({
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": _scope(source),
        "state": state,
        "code_challenge": base64.urlsafe_b64encode(digest).decode("ascii").rstrip("="),
        "code_challenge_method": "S256",
        "access_type": "offline",
        "prompt": "consent",
        "include_granted_scopes": "false",
    })


def _post(form: dict) -> dict:
    try:
        client = HTTP_FACTORY() if HTTP_FACTORY else httpx.Client(trust_env=False)
        deadline = time.monotonic() + _TIMEOUT
        with client, client.stream("POST", _TOKEN, data=form, headers={"Accept": "application/json"},
                                   timeout=_TIMEOUT, follow_redirects=False) as response:
            body = bytearray()
            for chunk in response.iter_bytes():
                if len(body) + len(chunk) > _LIMIT or time.monotonic() > deadline:
                    raise GoogleError("unavailable")
                body.extend(chunk)
            data = json.loads(body)
    except (httpx.HTTPError, OSError, ValueError, RecursionError):
        raise GoogleError("unavailable") from None
    if not isinstance(data, dict):
        raise GoogleError("unavailable")
    if response.status_code != 200 or "error" in data:
        if response.status_code in (400, 401, 403):
            if data.get("error") == "invalid_grant":
                raise GoogleError("expired" if "refresh_token" in form else "denied")
            if data.get("error") in ("access_denied", "invalid_scope"):
                raise GoogleError("denied")
        raise GoogleError("unavailable")
    return data


def _bundle(source: str, form: dict) -> dict:
    scope = _scope(source)
    if not form["client_id"] or not form["client_secret"]:
        raise GoogleError("unavailable")
    now = int(time.time())
    data = _post(form)
    # A refresh may omit an unchanged scope (RFC 6749). Never infer consent on first use.
    granted = data.get("scope", scope if "refresh_token" in form else None)
    if not isinstance(granted, str) or granted.split() != [scope]:
        raise GoogleError("denied")
    access = data.get("access_token")
    renewal = data.get("refresh_token", form.get("refresh_token"))
    lifetime = data.get("expires_in")
    if (str(data.get("token_type")).lower() != "bearer"
            or not isinstance(access, str) or not _CREDENTIAL.fullmatch(access)
            or type(lifetime) is not int or not 0 < lifetime <= 86400):
        raise GoogleError("unavailable")
    if not isinstance(renewal, str) or not _CREDENTIAL.fullmatch(renewal):
        raise GoogleError("denied")
    return {"access_token": access, "refresh_token": renewal, "expires_at": now + lifetime}


def exchange(source: str, client_id: str, client_secret: str, redirect_uri: str, code: str, verifier: str) -> dict:
    _check_verifier(verifier)
    if not redirect_uri or not isinstance(code, str) or not re.fullmatch(r"[!-~]{1,4096}", code):
        raise GoogleError("denied")
    return _bundle(source, {
        "grant_type": "authorization_code",
        "client_id": client_id,
        "client_secret": client_secret,
        "redirect_uri": redirect_uri,
        "code": code,
        "code_verifier": verifier,
    })


def refresh(source: str, client_id: str, client_secret: str, refresh_token: str) -> dict:
    if not isinstance(refresh_token, str) or not _CREDENTIAL.fullmatch(refresh_token):
        raise GoogleError("expired")
    return _bundle(source, {
        "grant_type": "refresh_token",
        "client_id": client_id,
        "client_secret": client_secret,
        "refresh_token": refresh_token,
    })
