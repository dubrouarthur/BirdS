"""Bird local in closed beta (docs/LOCAL.md § « Bêta fermée »): only signed-in people on the allowlist may install
Bird local from this site and use the hosted service it relies on (the search relay).

- ``BIRD_LOCAL_BETA=closed`` (the hosted deployment's default) or ``open`` (anyone, as before).
- The allowlist is by email, in ``bird.beta_access`` (dashboard SQL: ``select public.bird_beta_grant('x@y.fr')``),
  plus ``BIRD_LOCAL_BETA_EMAILS`` to bootstrap. Waitlist: ``bird.beta_requests``.
- An allowed person's page asks for an **install ticket** (signed here, 30 minutes, purpose « install », bound to the
  person): the command it shows is ``curl -fsSL https://<site>/install.sh?t=<ticket> | sh``. Without a valid ticket
  the scripts answer 403. The served script carries the ticket; at the end of the install, ``bird_local.py
  --redeem`` trades it, once, for a **relay token** (random, 256 bits; only its SHA-256 is stored, in
  ``bird.local_installs``, revocable), kept 0600 on the machine and sent with each relayed search.
- ``/api/search/relay`` then wants a live relay token whose owner is still allowed.
- Nothing here touches Bird local itself (``/api/local/pair`` runs on the person's own machine and grants nothing
  here), nor the secure mode: an installed Bird local keeps working offline; only the relayed web search stops for a
  revoked installation (Bird local then falls back to Wikipedia, as on any search error).
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import threading
import time

from fastapi import Request
from fastapi.responses import PlainTextResponse, Response
from pydantic import BaseModel, Field

from . import quota as quota_mod
from . import tokens
from .accounts import AuthError, User, Window, current_user, require_user

TICKET_TTL = 1800.0  # an install command is used within minutes; 30 at most
STATUS_S = 60.0  # a person's beta status is asked again at most this often (per instance)
RELAY_S = 300.0  # a relay token is checked again at most this often (a revocation takes effect within 5 minutes)
RELAY_HEADER = "x-bird-relay"
_TOKEN = re.compile(r"^brl_[A-Za-z0-9_-]{40,60}$")
_HOST = re.compile(r"^[A-Za-z0-9.-]{1,253}(:\d{1,5})?$")
CLOSED_FR = "Bird local est en bêta fermée : demandez l'accès sur {site} (Réglages → Modèle → Bird local)."
CLOSED_EN = "Bird local is in closed beta: ask for access on {site} (Settings → Model → Bird local)."
INVITE_FR = "Bird local est en bêta fermée, sur invitation uniquement. Ce lien d'installation n'est pas valide."
INVITE_EN = "Bird local is in closed beta, by invitation only. This install link is not valid."


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class LocalBeta:
    """The gate. ``closed`` False: everything is offered as before and nothing here is asked."""

    def __init__(self, s, accounts, *, monotonic=time.monotonic):
        mode = str(getattr(s, "local_beta", "open")).lower()
        self.closed = mode in ("closed", "invite")
        # « invite » (the hosted default since 07/12/2026): by invitation only. Nothing is offered to someone not
        # invited — no line on the home screen, no card, no waitlist — and the install scripts answer 403
        self.invite = mode == "invite"
        self.accounts = accounts
        self.emails = frozenset(e.strip().lower() for e in getattr(s, "local_beta_emails", ()) if e and e.strip())
        self.key = hmac.new(s.signing_secret, b"bird-local-beta-v1", hashlib.sha256).digest()
        self._monotonic = monotonic
        self._status: dict[str, tuple[float, dict]] = {}
        self._relay: dict[str, tuple[float, bool]] = {}
        self._lock = threading.Lock()
        self.windows = {"redeem": Window(10, 60), "request": Window(5, 60), "ticket": Window(20, 60)}

    @property
    def db(self):
        return self.accounts.auth if self.accounts.enabled else None

    def _cached(self, table: dict, key: str):
        with self._lock:
            hit = table.get(key)
        return hit[1] if hit is not None and hit[0] > self._monotonic() else None

    def _keep(self, table: dict, key: str, value, ttl: float) -> None:
        with self._lock:
            if len(table) > 5000:
                table.clear()
            table[key] = (self._monotonic() + ttl, value)

    def forget(self, uid: str | None = None) -> None:
        with self._lock:
            if uid is None:
                self._status.clear()
                self._relay.clear()
            else:
                self._status.pop(uid, None)

    # --- who may
    def status(self, user: User | None) -> dict:
        """{"allowed", "requested"} for this person. A database that cannot answer: not allowed (the gate fails
        closed), never cached."""
        if not self.closed:
            return {"allowed": True, "requested": False}
        if user is None:
            return {"allowed": False, "requested": False}
        hit = self._cached(self._status, user.id)
        if hit is not None:
            return hit
        if user.email.lower() in self.emails:
            got = {"allowed": True, "requested": False}
        elif self.db is None:
            return {"allowed": False, "requested": False}
        else:
            try:
                row = self.db.rpc("bird_beta_status", {"uid": user.id})
            except AuthError:
                return {"allowed": False, "requested": False}
            row = row if isinstance(row, dict) else {}
            got = {"allowed": bool(row.get("allowed")), "requested": bool(row.get("requested"))}
        self._keep(self._status, user.id, got, STATUS_S)
        return got

    def public(self, request: Request) -> dict:
        """The ``local_bird`` field of /api/health on the hosted chat: offered as before when the beta is open or the
        person is allowed; else an object that offers nothing (an already paired browser keeps its Bird local)."""
        if not self.closed:
            return {"offered": True}
        user = current_user(request)
        st = self.status(user)
        if st["allowed"]:
            return {"offered": True, "beta": "allowed"}
        if self.invite:
            return {"offered": False, "beta": "invite"}  # nothing to show, nothing to ask
        return {"offered": False, "beta": "closed", "signed_in": user is not None, "requested": st["requested"]}

    # --- install tickets
    def ticket(self, user: User, now: float) -> str:
        payload = {"k": "install", "uid": user.id, "n": secrets.token_urlsafe(9)}
        return tokens.sign(payload, self.key, TICKET_TTL, now)

    def check_ticket(self, value: str | None, now: float) -> dict | None:
        """The ticket's payload if it is one of ours, for installing, unexpired and its person still allowed."""
        if not value or len(value) > 400:
            return None
        try:
            p = tokens.verify(value, self.key, now)
        except tokens.TokenError:
            return None
        if p.get("k") != "install" or not isinstance(p.get("uid"), str) or not isinstance(p.get("n"), str):
            return None
        email = self._email_of(p["uid"])
        if email is None or not self.status(User(p["uid"], email)).get("allowed"):
            return None
        return p

    def _email_of(self, uid: str) -> str | None:
        if self.db is None:
            return None
        try:
            row = self.db.rpc("bird_beta_status", {"uid": uid})
        except AuthError:
            return None
        return row.get("email") if isinstance(row, dict) and isinstance(row.get("email"), str) else None

    def redeem(self, value: str | None, label: str | None, now: float) -> str | None:
        """A relay token for a valid ticket, once per ticket; None otherwise."""
        p = self.check_ticket(value, now)
        if p is None or self.db is None:
            return None
        token = "brl_" + secrets.token_urlsafe(32)
        try:
            got = self.db.rpc("bird_relay_issue", {"uid": p["uid"], "hash": token_hash(token), "tkt": p["n"],
                                                   "lbl": (label or "")[:80] or None})  # fmt: skip
        except AuthError:
            return None
        return token if isinstance(got, dict) and got.get("ok") else None

    # --- the relay
    def relay_ok(self, value: str | None) -> bool:
        if not self.closed:
            return True
        if not value or not _TOKEN.match(value) or self.db is None:
            return False
        h = token_hash(value)
        hit = self._cached(self._relay, h)
        if hit is not None:
            return hit
        try:
            row = self.db.rpc("bird_relay_check", {"hash": h})
        except AuthError:
            return False  # not cached: the next search asks again
        row = row if isinstance(row, dict) else {}
        ok = bool(row.get("known")) and not row.get("revoked")
        ok = ok and (bool(row.get("allowed")) or str(row.get("email") or "").lower() in self.emails)
        self._keep(self._relay, h, ok, RELAY_S)
        return ok


def from_settings(s, accounts) -> LocalBeta:
    return LocalBeta(s, accounts)


# ---------------------------------------------------------------- the served scripts and the routes


def site_of(request: Request) -> str:
    """The site the person installs from, for the script to come back to (a validated host only)."""
    host = (request.headers.get("x-forwarded-host") or request.headers.get("host") or "").split(",")[0].strip()
    if not _HOST.match(host):
        return "https://www.askbird.io"
    loopback = host.split(":")[0] in ("127.0.0.1", "localhost")
    secure = request.url.scheme == "https" or request.headers.get("x-forwarded-proto", "").startswith("https")
    return ("https://" if secure or not loopback else "http://") + host


def script(text: str, ticket: str, site: str, kind: str) -> str:
    """The install script with its ticket and its site (both checked: a signed token, a validated host)."""
    if kind == "sh":
        text = text.replace(
            'BIRD_BETA_TICKET="${BIRD_BETA_TICKET:-}"', f'BIRD_BETA_TICKET="${{BIRD_BETA_TICKET:-{ticket}}}"', 1
        )
        return text.replace(
            'BIRD_SITE="${BIRD_SITE:-https://www.askbird.io}"', f'BIRD_SITE="${{BIRD_SITE:-{site}}}"', 1
        )
    text = text.replace("$BetaTicket = if ($env:BIRD_BETA_TICKET) { $env:BIRD_BETA_TICKET } else { '' }",
                        f"$BetaTicket = if ($env:BIRD_BETA_TICKET) {{ $env:BIRD_BETA_TICKET }} else {{ '{ticket}' }}", 1)  # fmt: skip
    return text.replace("$Site = 'https://www.askbird.io'", f"$Site = '{site}'", 1)


class RedeemBody(BaseModel):
    ticket: str = Field(max_length=400)
    label: str | None = Field(default=None, max_length=80)


class RequestBody(BaseModel):
    message: str | None = Field(default=None, max_length=500)


def register(app, beta: LocalBeta, *, same_origin, client_ip, api_error, script_path) -> None:
    """GET /install.sh, /install.ps1 (gated), POST /api/local/beta/ticket, /redeem, /request."""
    app.state.local_beta = beta

    def serve(request: Request, kind: str) -> Response:
        text = script_path(kind).read_text(encoding="utf-8")
        media = "text/plain; charset=utf-8"
        if not beta.closed:
            return PlainTextResponse(text, media_type=media)
        p = beta.check_ticket(request.query_params.get("t"), time.time())
        site = site_of(request)
        if p is None:
            lang_en = "en" in (request.headers.get("accept-language") or "")[:2]
            msg = ((INVITE_EN if lang_en else INVITE_FR) if beta.invite
                   else (CLOSED_EN if lang_en else CLOSED_FR).format(site=site))  # fmt: skip
            body = f"cat >&2 <<'BIRD'\n{msg}\nBIRD\nexit 1\n" if kind == "sh" else f'Write-Host "{msg}"; return\n'
            return PlainTextResponse(body, status_code=403, media_type=media, headers={"Cache-Control": "no-store"})
        return PlainTextResponse(script(text, request.query_params["t"], site, kind), media_type=media,
                                 headers={"Cache-Control": "no-store"})  # fmt: skip

    @app.get("/install.sh", include_in_schema=False)
    def install_sh(request: Request) -> Response:
        # « curl -fsSL https://<site>/install.sh | sh »: Bird and its model on the user's own machine (docs/LOCAL.md)
        return serve(request, "sh")

    @app.get("/install.ps1", include_in_schema=False)
    def install_ps1(request: Request) -> Response:
        # « irm https://<site>/install.ps1 | iex »: the same, from Windows PowerShell (WSL, or a local server)
        return serve(request, "ps1")

    @app.post("/api/local/beta/ticket")
    def beta_ticket(request: Request) -> dict:
        same_origin(request)
        if not beta.windows["ticket"].allow(quota_mod.network(client_ip(request))):
            raise api_error(429, "rate_limited", "too many requests, wait a minute")
        if not beta.closed:
            return {"ticket": None, "expires_in": None}
        user = require_user(request)
        if not beta.status(user)["allowed"]:
            raise api_error(403, "beta_closed", "Bird local is in closed beta")
        return {"ticket": beta.ticket(user, time.time()), "expires_in": int(TICKET_TTL)}

    @app.post("/api/local/beta/redeem")
    def beta_redeem(body: RedeemBody, request: Request) -> dict:
        # called by bird_local.py --redeem at the end of an install (no browser, no cookie): the ticket is the proof
        if not beta.windows["redeem"].allow(quota_mod.network(client_ip(request))):
            raise api_error(429, "rate_limited", "too many requests, wait a minute")
        if not beta.closed:
            return {"relay_token": None}
        token = beta.redeem(body.ticket, body.label, time.time())
        if token is None:
            raise api_error(403, "beta_closed", "this install link is not valid any more: ask for a new one")
        print(json.dumps({"event": "local_beta", "step": "redeem", "ok": True}), flush=True)  # no id, no token
        return {"relay_token": token}

    @app.post("/api/local/beta/request")
    def beta_request(body: RequestBody, request: Request) -> dict:
        same_origin(request)
        if not beta.windows["request"].allow(quota_mod.network(client_ip(request))):
            raise api_error(429, "rate_limited", "too many requests, wait a minute")
        if beta.invite:
            raise api_error(403, "beta_closed", "Bird local is by invitation only")
        user = require_user(request)
        if beta.db is None:
            raise api_error(503, "unavailable", "the waitlist is unavailable for a moment")
        try:
            beta.db.rpc("bird_beta_request", {"uid": user.id, "msg": (body.message or "").strip() or None})
        except AuthError:
            raise api_error(503, "unavailable", "the waitlist is unavailable for a moment") from None
        beta.forget(user.id)
        return {"requested": True}
