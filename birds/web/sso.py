"""Sign-in with Google, Microsoft (or Apple) through Supabase Auth, OAuth with PKCE held by this server (docs/SSO.md).

No email to send: the person's identity provider confirms the address. The flow, all of it top-level navigations
(the strict CSP is untouched: the page never fetches Supabase or the provider):

1. ``GET /api/auth/sso/{provider}?next=/path``: this server draws a ``code_verifier`` and a ``state``, keeps them in
   a signed, short-lived cookie (``bird_sso``: HttpOnly, SameSite=Lax, Path=/api/auth/sso, 10 minutes) and answers
   302 to ``{SUPABASE_URL}/auth/v1/authorize?provider=…&redirect_to=…/api/auth/sso/callback?state=…&code_challenge=…
   &code_challenge_method=s256``.
2. Supabase sends the person to Google or Microsoft, then back to ``/api/auth/sso/callback?state=…&code=…``.
3. The callback checks the state against the cookie (constant time), exchanges the code here (``POST
   /auth/v1/token?grant_type=pkce`` with ``auth_code`` and ``code_verifier``, the publishable key), then opens the
   same ``bird_s`` session as the emailed code (``Accounts.sign_in``: profile, tier) and sends the person back to the
   page they came from: a same-origin path only, never another site.

Accounts are one per address: Supabase links a Google or Microsoft identity to an existing user with the same
verified email (docs/SSO.md § Comptes liés). An address no identity provider verified is refused
(``verified_address``). Failures come back as ``/?signin=cancelled|expired|unverified|down`` and the page says so calmly; nothing is logged but the step and a stable code (never an address, a code or a token).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import secrets
import time
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from fastapi import Request
from fastapi.responses import RedirectResponse

from . import quota as quota_mod
from . import tokens
from .accounts import AuthError, Window, clean_email

PROVIDERS = ("google", "azure", "apple")  # Supabase's names; « azure » is Microsoft (Entra ID, personal accounts)
COOKIE = "bird_sso"
COOKIE_PATH = "/api/auth/sso"
STATE_TTL = 600  # ten minutes to go through the provider's consent screen
NEXT_MAX = 512
# what each provider is asked for beyond Supabase's defaults: Microsoft gives the address only with « email »
SCOPES = {"azure": "email"}


def challenge(verifier: str) -> str:
    """The S256 code challenge of a PKCE verifier (RFC 7636 § 4.2)."""
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def safe_next(value: str | None) -> str:
    """A path on this site to come back to, or "/": never a scheme, a host, ``//`` or a backslash (no open
    redirect), never the API itself."""
    v = (value or "").strip()
    if not v or len(v) > NEXT_MAX or not v.startswith("/") or v.startswith("//") or "\\" in v:
        return "/"
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in v):
        return "/"
    parts = urlsplit(v)
    if parts.scheme or parts.netloc or not parts.path.startswith("/") or parts.path.startswith("/api/"):
        return "/"
    # « /./api/… » or « /%2e%2e/api/… »: the browser resolves dot segments, so none at all (the /api rule holds)
    if any(seg.lower().replace("%2e", ".") in (".", "..") for seg in parts.path.split("/")):
        return "/"
    return urlunsplit(("", "", parts.path, parts.query, ""))


def verified_address(user) -> bool:
    """True when one of the user's identities vouches for the address Bird will keep (``identity_data.email_verified``
    for that same address). Supabase auto-confirms an OAuth address when « Confirm email » is off, verified by the
    provider or not, and some places (Bird local's closed beta) trust the address: an Entra tenant can put any
    « mail » on its users (the « nOAuth » pattern), so an address no provider verified never opens a session here."""
    email = str((user or {}).get("email") or "").strip().casefold()
    if not email:
        return False
    for ident in (user or {}).get("identities") or ():
        data = ident.get("identity_data") if isinstance(ident, dict) else None
        if not isinstance(data, dict):
            continue
        ok = data.get("email_verified")
        if (ok is True or ok == "true") and str(data.get("email") or "").strip().casefold() == email:
            return True
    return False


def with_signin(path: str, outcome: str) -> str:
    """``path`` with ``signin=<outcome>`` in its query (the page reads it once, then removes it)."""
    parts = urlsplit(path)
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k != "signin"]
    return urlunsplit(("", "", parts.path, urlencode([*query, ("signin", outcome)]), ""))


def exchange(auth, code: str, verifier: str) -> dict:
    """The session Supabase gives for an authorization code and its verifier (``AuthError`` on any refusal)."""
    r = auth._call("POST", "/auth/v1/token?grant_type=pkce", body={"auth_code": code, "code_verifier": verifier})
    if r.status_code == 429:
        raise AuthError("busy")
    if 400 <= r.status_code < 500:
        raise AuthError("expired")  # a code already used, too old, or not issued for this verifier
    if r.status_code >= 300:
        raise AuthError("unavailable")
    return auth._session(r)


class SSO:
    """The providers this deployment offers. ``enabled`` False: the routes answer 404 and the page shows no button."""

    def __init__(self, s, accounts):
        self.accounts = accounts
        wanted = tuple(p for p in (getattr(s, "sso_providers", ()) or ()) if p in PROVIDERS)
        self.providers = wanted if accounts.enabled else ()
        email = getattr(s, "auth_email", None)
        self.email = accounts.enabled and (bool(email) if email is not None else not self.providers)
        # Optional, short-lived pilot of the same Supabase email flow. This
        # only selects a mailbox. It is not proof of possession or a grant.
        self.mail_trial = None
        if self.providers and email is None:
            match = re.fullmatch(r"([0-9]{10}):([a-f0-9]{64})", getattr(s, "qa_email_window", ""))
            if match and 0 < int(match[1]) - time.time() <= 86400:
                admins = frozenset(clean_email(a) for a in getattr(s, "admin_emails", ()))
                self.mail_trial = (int(match[1]), match[2], admins)
        self.key = hmac.new(s.signing_secret, b"bird-sso-v1", hashlib.sha256).digest()
        self.windows = {"start": Window(10, 60), "callback": Window(10, 60)}

    @property
    def enabled(self) -> bool:
        return bool(self.providers)

    def trial_mailbox(self, email: str | None) -> bool:
        if not self.mail_trial or not email or not re.fullmatch(r"[a-z0-9._-]+[+]bird-qa(-[a-z0-9]+)?@[a-z0-9.-]+", email):
            return False
        deadline, digest, admins = self.mail_trial
        return time.time() < deadline and email not in admins and hmac.compare_digest(
            hashlib.sha256(email.encode()).hexdigest(), digest
        )

    def public(self) -> dict:
        """For /api/health: how a person signs in here (the page draws only these)."""
        return {"email": bool(self.email), "sso": list(self.providers)}

    def seal(self, provider: str, state: str, verifier: str, next_path: str, now: float) -> str:
        payload = {"k": "sso", "p": provider, "st": state, "cv": verifier, "nx": next_path}
        return tokens.sign(payload, self.key, STATE_TTL, now)

    def unseal(self, value: str | None, now: float) -> dict | None:
        try:
            p = tokens.verify(value or "", self.key, now)
        except tokens.TokenError:
            return None
        if p.get("k") != "sso" or p.get("p") not in self.providers:
            return None
        if not all(isinstance(p.get(k), str) and p.get(k) for k in ("st", "cv", "nx")):
            return None
        return p

    def authorize_url(self, provider: str, redirect_to: str, verifier: str) -> str:
        query = {"provider": provider, "redirect_to": redirect_to, "code_challenge": challenge(verifier),
                 "code_challenge_method": "s256"}  # fmt: skip
        if provider in SCOPES:
            query["scopes"] = SCOPES[provider]
        return f"{self.accounts.auth.url}/auth/v1/authorize?{urlencode(query)}"


def from_settings(s, accounts) -> SSO:
    return SSO(s, accounts)


def register(app, sso: SSO, *, client_ip, api_error) -> None:
    """GET /api/auth/sso/{provider} and /api/auth/sso/callback; with the emailed code off, POST /api/auth/start and
    /verify answer 404 (registered before birds/web/accounts.py's own routes, which they then shadow)."""
    acc = sso.accounts

    def secure(request: Request) -> bool:
        return request.url.scheme == "https" or request.headers.get("x-forwarded-proto", "").startswith("https")

    def state_cookie(request: Request, value: str, max_age: int) -> str:
        parts = [f"{COOKIE}={value}", "HttpOnly", "SameSite=Lax", f"Path={COOKIE_PATH}", f"Max-Age={max_age}"]
        return "; ".join(parts + (["Secure"] if secure(request) else []))

    def back(request: Request, path: str, outcome: str, session: str | None = None) -> RedirectResponse:
        """303 to a page of this site, the state cookie cleared (and the session cookie set on success)."""
        r = RedirectResponse(with_signin(path, outcome), status_code=303)
        r.headers.append("set-cookie", state_cookie(request, "", 0))
        if session is not None:
            r.headers.append("set-cookie", session)
        r.headers["Cache-Control"] = "no-store"
        return r

    def log(step: str, outcome: str, provider: str | None = None) -> None:
        print(json.dumps({"event": "auth", "step": step, "provider": provider, "outcome": outcome}), flush=True)

    if acc.enabled and not sso.email and not sso.mail_trial:

        @app.post("/api/auth/start")
        @app.post("/api/auth/verify")
        def email_off() -> dict:
            raise api_error(404, "email_off", "sign-in by email code is not offered on this deployment")

    @app.get("/api/auth/sso/callback")
    def sso_callback(request: Request):
        if not sso.enabled:
            raise api_error(404, "sso_off", "single sign-on is not enabled on this deployment")
        now = time.time()
        p = sso.unseal(request.cookies.get(COOKIE), now)
        next_path = p["nx"] if p is not None else "/"
        provider = p["p"] if p is not None else None
        q = request.query_params
        if not sso.windows["callback"].allow(quota_mod.network(client_ip(request))):  # a /64 is one network
            log("callback", "busy", provider)
            return back(request, next_path, "busy")
        if q.get("error") or q.get("error_code"):
            # the person said no on the consent screen (access_denied), or the provider refused: nothing to keep
            outcome = "cancelled" if q.get("error") == "access_denied" else "failed"
            log("callback", outcome, provider)
            return back(request, next_path, outcome)
        given = q.get("state") or ""
        if p is None or not given or not hmac.compare_digest(given.encode("utf-8"), p["st"].encode("utf-8")):
            # no cookie (expired, another browser) or a state that is not ours: never exchange the code
            log("callback", "expired", provider)
            return back(request, next_path, "expired")
        code = q.get("code") or ""
        if not code or len(code) > 512:
            log("callback", "failed", provider)
            return back(request, next_path, "failed")
        try:
            session = exchange(acc.auth, code, p["cv"])
            if not verified_address(session.get("user")):
                acc.auth.logout(session["access_token"])  # the session Supabase opened dies here too
                log("callback", "unverified", provider)
                return back(request, next_path, "unverified")
            _, sealed = acc.sign_in(session, now, via=p["p"])
        except AuthError as e:
            outcome = {"expired": "expired", "busy": "busy"}.get(e.code, "down")
            log("callback", outcome, provider)
            return back(request, next_path, outcome)
        log("callback", "ok", provider)
        return back(request, next_path, "ok", acc.cookie(sealed, secure=secure(request)))

    @app.get("/api/auth/sso/{provider}")
    def sso_start(provider: str, request: Request):
        if provider not in sso.providers:
            raise api_error(404, "sso_off", "this sign-in provider is not enabled on this deployment")
        next_path = safe_next(request.query_params.get("next"))
        if not sso.windows["start"].allow(quota_mod.network(client_ip(request))):
            return back(request, next_path, "busy")
        state, verifier = secrets.token_urlsafe(24), secrets.token_urlsafe(48)
        host = request.headers.get("host") or request.url.netloc
        callback = f"{'https' if secure(request) else 'http'}://{host}{COOKIE_PATH}/callback?" + urlencode(
            {"state": state}
        )
        r = RedirectResponse(sso.authorize_url(provider, callback, verifier), status_code=302)
        r.headers.append("set-cookie", state_cookie(request, sso.seal(provider, state, verifier, next_path, time.time()),
                                                    STATE_TTL))  # fmt: skip
        r.headers["Cache-Control"] = "no-store"
        log("start", "redirect", provider)
        return r
