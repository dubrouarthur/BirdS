"""Free accounts (docs/QUOTAS.md § « Comptes gratuits »): sign-in by a one-time email code, a session cookie, the
day's use counted per person in Bird's database, a tier per person.

Strict CSP: the page never talks to Supabase. Every call goes from this server to Supabase Auth (``/auth/v1/otp``,
``/auth/v1/verify``, ``/auth/v1/token``, ``/auth/v1/user``, ``/auth/v1/logout``, ``/auth/v1/admin/users/{id}``)
and to three SQL functions only the secret key may call (``bird_member``, ``bird_usage``, ``bird_forget``:
``deploy/supabase/migrations/0003_accounts.sql``).

The session is a cookie this server signs (``bird_s``: HttpOnly, SameSite=Lax, Path=/api, Secure in HTTPS) that
wraps the person's id, email and Supabase tokens. The access token is refreshed here when it expires; the person is
checked again with Supabase at most every ``CHECK_S`` seconds (a signed-out or deleted account stops at once after
that). When Supabase cannot be reached, the signed cookie still names the person: every doubt lets them work.

What is stored: the email (in Supabase Auth), a profile row (tier, creation date) and one counter row per day of
use (35 days at most). No IP address, no conversation. Deleting the account deletes all three.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import re
import threading
import time
import unicodedata
from collections import deque
from dataclasses import dataclass, replace
from typing import Any

from fastapi import Request
from pydantic import BaseModel, Field, SecretStr

from . import quota as quota_mod
from . import tokens

COOKIE = "bird_s"
VERSION = 1
SESSION_TTL = 30 * 86400.0  # the cookie lives 30 days; Supabase's refresh token decides beyond that
CHECK_S = 120.0  # a person is checked again with Supabase at most this often (per instance)
TIER_S = 600.0  # a person's tier is read again at most this often (per instance; the owner's change shows at once here)
USAGE_S = 30.0  # the day's use shown on a page open is read again at most this often (a charge refreshes it at once)
REFRESH_MARGIN_S = 60  # the access token is refreshed this long before it expires
AUTH_TIMEOUT_S = 8.0
USAGE_TIMEOUT_S = 1.5
PAUSE_S = 30.0  # suspend new reservations and reads after a store failure, not refunds
CACHE_MAX = 5000
EMAIL_MAX = 254
_EMAIL = re.compile(r"^[^@\s\x00-\x1f]{1,64}@[A-Za-z0-9](?:[A-Za-z0-9-]{0,62}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,62}[A-Za-z0-9])?)+$")  # fmt: skip
_CODE = re.compile(r"^\d{6,10}$")
_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
TIERS = ("free", "pro")  # a tier this code does not know counts as « free »


def _usage_state(day: str, record: dict) -> quota_mod.State:
    """Keep the plan snapshot from bird_usage. A legacy RPC still returns usable counters."""
    state = quota_mod.State(d=day, id="member", m=record["m"], a=record["a"])
    if "plan" in record:
        from .subscriptions import Limits

        try:
            plan = Limits.model_validate(record["plan"])
            if plan.id != "anon" and plan.tier != "anon":
                state.plan = plan
        except ValueError:
            pass  # do not drop a valid refusal or retry a mutation because optional metadata was malformed
    return state


class AuthError(Exception):
    """A refusal or a failure of Supabase Auth, as a stable code: ``invalid_code`` | ``busy`` | ``unavailable``."""

    def __init__(self, code: str, status: int | None = None, reason: str | None = None):
        super().__init__(code)
        self.code = code
        # for the operator's log only: Supabase's HTTP status and its stable error code (« over_email_send_rate_limit »,
        # « otp_disabled »…), never an address or a token
        self.status, self.reason = status, reason


NAME_MAX = 60
PROVIDERS = ("email", "google", "azure", "apple")  # how a person signed in (Supabase app_metadata.provider)


@dataclass(frozen=True)
class Member:
    id: str
    email: str
    tier: str = "free"
    name: str = ""  # as the identity provider gives it (Google, Microsoft…), cleaned; "" with the emailed code
    provider: str = ""  # one of PROVIDERS, "" when Supabase did not say

    def public(self) -> dict:
        return {"email": self.email, "tier": self.tier, "name": self.name, "provider": self.provider}


def clean_name(value) -> str:
    """A display name from a provider: text only (no control or format character, one space between words), at most
    NAME_MAX characters; "" for anything else, an address included (never shown twice)."""
    if not isinstance(value, str):
        return ""
    text = "".join(" " if unicodedata.category(c)[0] in "CZ" else c for c in value)
    text = " ".join(text.split())[:NAME_MAX].strip()
    return "" if "@" in text else text


def identity(user) -> tuple[str, str]:
    """(name, provider) of a Supabase user: user_metadata's full_name / name, app_metadata's provider."""
    if not isinstance(user, dict):
        return "", ""
    meta = user.get("user_metadata") if isinstance(user.get("user_metadata"), dict) else {}
    app = user.get("app_metadata") if isinstance(user.get("app_metadata"), dict) else {}
    name = clean_name(meta.get("full_name")) or clean_name(meta.get("name"))
    provider = app.get("provider") if app.get("provider") in PROVIDERS else ""
    return name, provider


def clean_email(value: str | None) -> str | None:
    """The address as Supabase will see it (trimmed, lower case), or None when it cannot be one."""
    email = (value or "").strip().lower()
    return email if len(email) <= EMAIL_MAX and _EMAIL.fullmatch(email) else None


def clean_code(value: str | None) -> str | None:
    code = re.sub(r"[\s-]", "", value or "")
    return code if _CODE.fullmatch(code) else None


def jwt_claims(token: str) -> dict:
    """The claims of a JWT, read WITHOUT checking its signature: only its expiry, to know when to refresh it.
    Who the person is comes from Bird's own signed cookie and from Supabase (``/auth/v1/user``)."""
    try:
        part = token.split(".")[1]
        data = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
        return data if isinstance(data, dict) else {}
    except (IndexError, ValueError, TypeError):
        return {}


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()


# ---------------------------------------------------------------- Supabase over HTTPS


class SupabaseAuth:
    """The few calls Bird makes to its Supabase project, from the server only. ``key`` (the publishable key, else the
    secret one) goes with the person's own calls; ``secret`` with the admin API and the SQL functions."""

    def __init__(self, url: str, secret: str, key: str | None = None, *, client=None):
        if not url.lower().startswith("https://") or not secret:
            raise ValueError("accounts need an https Supabase URL and a secret key")
        self.url, self._secret, self._key = url.rstrip("/"), secret, key or secret
        self._client = client

    def _http(self):
        if self._client is None:
            import httpx

            # no proxy variables, no redirects: the requests carry keys and the person's tokens
            self._client = httpx.Client(timeout=AUTH_TIMEOUT_S, follow_redirects=False, trust_env=False)
        return self._client

    def _call(self, method: str, path: str, *, body=None, bearer: str | None = None, admin=False, timeout=None):
        key = self._secret if admin else self._key
        headers = {"apikey": key, "Authorization": f"Bearer {bearer or key}"}
        try:
            return self._http().request(
                method, self.url + path, json=body, headers=headers, timeout=timeout or AUTH_TIMEOUT_S
            )
        except Exception as exc:  # noqa: BLE001 - network, timeout: the same to the caller
            raise AuthError("unavailable") from exc

    @staticmethod
    def _json(r) -> Any:
        try:
            return r.json()
        except ValueError:
            return None

    @classmethod
    def _fail(cls, r, code: str) -> AuthError:
        data = cls._json(r)
        reason = None
        if isinstance(data, dict):
            reason = data.get("error_code") or data.get("code") or data.get("error")
        reason = reason if isinstance(reason, str) and re.fullmatch(r"[a-z_]{1,60}", reason) else None
        return AuthError(code, r.status_code, reason)

    def send_code(self, email: str) -> None:
        """Email a one-time code; the account is created at the first one (same answer either way)."""
        r = self._call("POST", "/auth/v1/otp", body={"email": email, "create_user": True})
        if r.status_code == 429:
            raise self._fail(r, "busy")
        if r.status_code in (400, 422):
            err = self._fail(r, "unavailable")
            if err.reason in ("email_address_invalid", "validation_failed", "email_address_not_authorized"):
                err.code = "invalid_email"  # Supabase refuses this address: the person can fix it
            raise err
        if r.status_code >= 300:
            raise self._fail(r, "unavailable")

    def _session(self, r) -> dict:
        data = self._json(r)
        user = data.get("user") if isinstance(data, dict) else None
        if not (isinstance(user, dict) and data.get("access_token") and data.get("refresh_token")):
            raise AuthError("unavailable")
        return data

    def verify(self, email: str, code: str, *, link=False) -> dict:
        proof = {"token_hash": code} if link else {"email": email, "token": code}
        r = self._call("POST", "/auth/v1/verify", body={"type": "email", **proof})
        if r.status_code == 429:
            raise self._fail(r, "busy")
        if 400 <= r.status_code < 500:
            raise self._fail(r, "invalid_code")
        if r.status_code >= 300:
            raise self._fail(r, "unavailable")
        return self._session(r)

    def dev_password(self, email: str, password: str) -> dict:
        """Only for the explicitly enabled local test account. Supabase still checks the password."""
        r = self._call("POST", "/auth/v1/token?grant_type=password", body={"email": email, "password": password})
        if r.status_code == 429:
            raise AuthError("busy")
        if 400 <= r.status_code < 500:
            raise AuthError("invalid_credentials")
        if r.status_code != 200:
            raise AuthError("unavailable")
        session = self._session(r)
        user = session["user"]
        if not user.get("email_confirmed_at") or clean_email(str(user.get("email") or "")) != email:
            raise AuthError("invalid_credentials")
        return session

    def refresh(self, refresh_token: str) -> dict | None:
        """A new session from the refresh token; None when Supabase refuses it (signed out, deleted, reused)."""
        r = self._call("POST", "/auth/v1/token?grant_type=refresh_token", body={"refresh_token": refresh_token})
        if 400 <= r.status_code < 500 and r.status_code != 429:
            return None
        if r.status_code >= 300:
            raise AuthError("unavailable")
        return self._session(r)

    def user(self, access_token: str) -> dict | None:
        """The person behind an access token ({"id", "email"}), or None when Supabase no longer knows it."""
        r = self._call("GET", "/auth/v1/user", bearer=access_token)
        if r.status_code in (401, 403, 404):
            return None
        if r.status_code >= 300:
            raise AuthError("unavailable")
        data = self._json(r)
        if not isinstance(data, dict) or not isinstance(data.get("id"), str):
            raise AuthError("unavailable")
        return data

    def logout(self, access_token: str) -> None:
        try:
            self._call("POST", "/auth/v1/logout?scope=local", bearer=access_token)
        except AuthError:
            pass  # the cookie is cleared all the same; the refresh token dies with its session

    def delete_user(self, uid: str) -> bool:
        r = self._call("DELETE", f"/auth/v1/admin/users/{uid}", admin=True)
        return r.status_code in (200, 204, 404)

    def rpc(self, name: str, args: dict, timeout: float = USAGE_TIMEOUT_S) -> Any:
        # Keep access rules, entitlement and the debit in a single transaction. Record,
        # aggregate and catalogue operations retain their original restricted SQL contracts.
        if name == "bird_plan_usage":
            name, args = "bird_account_access", {"op": "usage", "p": args}
        elif (name, args.get("op")) in (("bird_cloud_usage", "offer"), ("bird_subscriptions", "history")):
            name = "bird_account_access"
        r = self._call("POST", f"/rest/v1/rpc/{name}", body=args, admin=True, timeout=timeout)
        if r.status_code == 404 and name == "bird_account_access" and args["op"] == "usage":
            # Never mistake a missing rights RPC for an installation predating subscriptions.
            # Only a second 404 on a read-only legacy probe allows that compatibility path.
            probe = self._call("POST", "/rest/v1/rpc/bird_plan_usage", body={**args["p"], "dm": 0, "da": 0},
                               admin=True, timeout=timeout)
            if probe.status_code != 404:
                raise AuthError("unavailable")
        if r.status_code != 200:
            raise AuthError("unavailable", status=r.status_code)
        return self._json(r)


# ---------------------------------------------------------------- the service


class Window:
    """At most ``n`` events per ``seconds`` and per key, in this process (best effort on serverless, like
    server.RateLimiter; Supabase Auth keeps its own limits behind)."""

    def __init__(self, n: int, seconds: float, max_keys: int = 5000, clock=time.monotonic):
        self.n, self.seconds, self.max_keys, self.clock = n, seconds, max_keys, clock
        self._hits: dict[str, deque] = {}
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = self.clock()
        with self._lock:
            if key not in self._hits and len(self._hits) >= self.max_keys:
                self._evict(now)
            hits = self._hits.setdefault(key, deque())
            while hits and now - hits[0] > self.seconds:
                hits.popleft()
            if len(hits) >= self.n:
                return False
            hits.append(now)
            return True

    def _evict(self, now: float) -> None:
        """Room for a new key, as server.RateLimiter: the windows already over first, then the keys with the fewest
        events, seen longest ago (a key at its limit stays refused). Never a reset of everyone's window: 5,001
        throwaway keys used to clear the 8 tries that guard one address's 6-digit code (audit 4)."""
        for k in [k for k, w in self._hits.items() if not w or now - w[-1] > self.seconds]:
            del self._hits[k]
        if len(self._hits) >= self.max_keys:
            keep = self.max_keys * 9 // 10
            by_age = sorted(self._hits, key=lambda k: (len(self._hits[k]), self._hits[k][-1]))
            for k in by_age[: len(by_age) - keep]:
                del self._hits[k]

    def full(self, key: str) -> bool:
        """Whether ``allow(key)`` would refuse now, without counting an event."""
        now = self.clock()
        with self._lock:
            hits = self._hits.get(key)
            return bool(hits) and sum(1 for t in hits if now - t <= self.seconds) >= self.n


MACHINES_DELETE_S = 25.0  # the most an account deletion waits for its private machines to be destroyed


class Accounts:
    """Sessions, members and their day's use. ``enabled`` False: nothing here is ever called by the server."""

    def __init__(self, s, auth: SupabaseAuth | None, *, monotonic=time.monotonic):
        self.auth = auth
        self._settings = s
        # The Atelier manager of this deployment, or None (tests inject one): asked only when an account is deleted.
        self.machines = None
        self.enabled = auth is not None and bool(getattr(s, "accounts", True)) and s.signing != "ephemeral"
        dev_email = clean_email(getattr(s, "dev_password_email", ""))
        self.dev_email = dev_email if self.enabled and dev_email and dev_email.endswith("@example.invalid") else None
        self.key = hmac.new(s.signing_secret, b"bird-account-v1", hashlib.sha256).digest()
        self.tz = quota_mod.valid_tz(s.quota_tz)
        self.caps = {
            "free": (max(0, int(s.user_daily_messages)), max(0, int(s.user_daily_agent))),
            "pro": (max(0, int(s.pro_daily_messages)), max(0, int(s.pro_daily_agent))),
        }
        self._monotonic = monotonic
        self._checked: dict[str, tuple[float, Member]] = {}  # digest of the access token -> (until, member)
        self._tiers: dict[str, tuple[float, str]] = {}  # uid -> (until, tier): not a security check (CHECK_S is)
        self._usage: dict[tuple[str, str], tuple[float, dict]] = {}  # (uid, day) -> (until, the database's answer)
        self._flights: dict[str, threading.Lock] = {}  # one Supabase check per token at a time (health + me at once)
        self._lock = threading.Lock()
        self._paused_until = -1e18
        self._legacy_until = -1e18
        self._plans_seen = False
        # sign-in attempts, per address and per email, in this process (Supabase Auth keeps its own limits behind)
        self.windows = {
            "start_ip": Window(5, 60),
            "start_mail": Window(4, 3600),
            "verify_ip": Window(10, 60),
            "verify_mail": Window(8, 600),
        }

    @staticmethod
    def trial_allowed(email: str) -> bool:
        return False

    def dev_local(self, request: Request) -> bool:
        """Opt-in, direct loopback requests only. No reverse proxy, forwarded host or public domain."""
        local = ("127.0.0.1", "::1")
        return bool(self.dev_email and request.client and request.client.host in local
                    and request.url.hostname in (*local, "localhost")
                    and not any(h in request.headers for h in (
                        "forwarded", "x-forwarded-host", "x-forwarded-for", "x-forwarded-proto", "x-real-ip"
                    )))

    # --- tiers
    def policy(self, member: Member) -> quota_mod.Policy | None:
        """Deployment defaults passed to bird_usage. Even two zeros can have a per-account override."""
        messages, agent = self.caps.get(member.tier, self.caps["free"])
        if not messages and not agent and not self.enabled:
            return None
        return quota_mod.Policy(messages=messages, agent=agent, ip_factor=0, tz=self.tz, tier=member.tier)

    def offer(self) -> dict:
        """What a free account gives, for the page's sign-up card (true in the code: the caps of « free »)."""
        messages, agent = self.caps["free"]
        return {"messages": messages or None, "agent": agent or None}

    # --- the cookie
    def cookie(self, value: str, *, secure: bool, max_age: int | None = None) -> str:
        age = int(SESSION_TTL) if max_age is None else max_age
        parts = [f"{COOKIE}={value}", "HttpOnly", "SameSite=Lax", "Path=/api", f"Max-Age={age}"]
        return "; ".join(parts + (["Secure"] if secure else []))

    def seal(self, member: Member, session: dict, now: float, *, trial_until: int | None = None) -> str:
        payload = {"k": "session", "v": VERSION, "uid": member.id, "em": member.email, "tier": member.tier,
                   "nm": member.name, "pv": member.provider,
                   "at": session["access_token"], "rt": session["refresh_token"]}  # fmt: skip
        if trial_until is not None:
            payload.pop("rt")  # The pilot can never refresh, keep the credential off the device.
            payload["trial"] = True
            return tokens.sign(payload, self.key, trial_until - now, now)
        return tokens.sign(payload, self.key, SESSION_TTL, now)

    def unseal(self, value: str | None, now: float) -> dict | None:
        try:
            p = tokens.verify(value or "", self.key, now)
        except tokens.TokenError:
            return None
        if p.get("k") != "session" or p.get("v") != VERSION:
            return None
        required = ("uid", "em", "at") if p.get("trial") is True else ("uid", "em", "at", "rt")
        if not all(isinstance(p.get(k), str) and p.get(k) for k in required):
            return None
        return p if _UUID.fullmatch(p["uid"]) else None

    # --- members
    def _tier(self, uid: str, fresh: bool = False) -> str:
        """The person's tier (``bird_member``, which also creates the profile at the first sign-in), read again at
        most every TIER_S on this instance; ``fresh`` asks the database (a sign-in)."""
        now = self._monotonic()
        with self._lock:
            hit = self._tiers.get(uid)
        if hit is not None and hit[0] > now and not fresh:
            return hit[1]
        got = self.auth.rpc("bird_member", {"uid": uid})
        tier = got.get("tier") if isinstance(got, dict) else None
        tier = tier if tier in TIERS else "free"
        with self._lock:
            if len(self._tiers) > CACHE_MAX:
                self._tiers.clear()
            self._tiers[uid] = (now + TIER_S, tier)
        return tier

    def _flight(self, key: str) -> threading.Lock:
        with self._lock:
            if len(self._flights) > CACHE_MAX:
                self._flights.clear()
            return self._flights.setdefault(key, threading.Lock())

    def remember(self, access_token: str, member: Member) -> None:
        with self._lock:
            if len(self._checked) > CACHE_MAX:
                self._checked.clear()
            self._checked[_digest(access_token)] = (self._monotonic() + CHECK_S, member)

    def forget_token(self, access_token: str) -> None:
        with self._lock:
            self._checked.pop(_digest(access_token), None)

    def sign_in(self, session: dict, now: float, via: str = "") -> tuple[Member, str]:
        """A verified session from Supabase: the member (profile created at the first sign-in) and the sealed cookie.
        ``via`` is how this session was opened (« email » for the emailed code, else the SSO provider): Supabase's
        app_metadata.provider names the first way the account was made, so a Google account signed in with a code
        here must not read « Connecté avec Google »."""
        user = session["user"]
        uid, email = str(user.get("id") or ""), str(user.get("email") or "")
        if not _UUID.fullmatch(uid):
            raise AuthError("unavailable")
        try:
            tier = self._tier(uid, fresh=True)
        except AuthError:
            tier = "free"  # the profile is created at the next call; the person is signed in all the same
        name, provider = identity(user)
        member = Member(uid, email, tier, name, via if via in PROVIDERS else provider)
        self.remember(session["access_token"], member)
        return member, self.seal(member, session, now)

    def resolve(self, value: str | None, now: float, *, fresh_tier=False) -> tuple[Member | None, str | None]:
        """(member, cookie value to set) for a ``bird_s`` cookie. The cookie value is "" to clear a dead session,
        a new sealed value after a refresh, None to leave it as it is."""
        if not value:
            return None, None
        p = self.unseal(value, now)
        if p is None:
            return None, ""
        trusted = Member(p["uid"], p["em"], p["tier"] if p.get("tier") in TIERS else "free", clean_name(p.get("nm")),
                         p.get("pv") if p.get("pv") in PROVIDERS else "")  # fmt: skip
        at = p["at"]
        if p.get("trial"):
            # Never refresh or reseal this short session. Recheck the rollout
            # switch on each request, even on a different worker.
            if not self.trial_allowed(p["em"]) or now >= p["exp"]:
                return None, ""
            try:
                current = self._checked_member(at, trusted, fresh_tier=fresh_tier)
            except AuthError:
                return None, ""
            if not current or current.id != trusted.id or current.email != trusted.email:
                return None, ""
            return current, None
        rt, new = p["rt"], None
        try:
            if int(jwt_claims(at).get("exp") or 0) - REFRESH_MARGIN_S <= now:
                session = self.auth.refresh(rt)
                if session is None:
                    return None, ""  # signed out elsewhere, deleted, or the refresh token was replayed
                at, rt = session["access_token"], session["refresh_token"]
                new = {"access_token": at, "refresh_token": rt}
            member = self._checked_member(at, trusted, fresh_tier=fresh_tier)
            if member is None:
                return None, ""
        except AuthError:
            # Supabase unreachable: the cookie Bird signed still names the person (every doubt lets them work); a
            # refresh that went through is kept (the old refresh token is spent)
            return trusted, (self.seal(trusted, new, now) if new is not None else None)
        sealed = self.seal(member, new, now) if new is not None else None
        if sealed is None and member.tier != trusted.tier:
            sealed = self.seal(member, {"access_token": at, "refresh_token": rt}, now)
        return member, sealed

    def _checked_member(self, at: str, trusted: Member, *, fresh_tier=False) -> Member | None:
        """The person behind an access token, checked with Supabase at most every CHECK_S on this instance; two
        requests of the same page at once (/api/health and /api/auth/me) make one check, not two. None: signed out
        or deleted. Raises AuthError when Supabase cannot answer."""
        key = _digest(at)
        with self._flight(key):
            with self._lock:
                hit = self._checked.get(key)
            if hit is not None and hit[0] > self._monotonic():
                if not fresh_tier:
                    return hit[1]
                # Other workers may have reassigned the account. Refresh its profile
                # independently of plan entitlements without extending the identity check.
                profile = replace(hit[1], tier=self._tier(hit[1].id, fresh=True))
                with self._lock:
                    if self._checked.get(key) is hit:
                        self._checked[key] = (hit[0], profile)
                return profile
            user = self.auth.user(at)
            if user is None or user.get("id") != trusted.id:
                self.forget_token(at)
                with self._lock:
                    self._tiers.pop(trusted.id, None)
                return None
            name, provider = identity(user)
            member = Member(trusted.id, str(user.get("email") or trusted.email), self._tier(trusted.id, fresh=fresh_tier),
                            name or trusted.name, trusted.provider or provider)  # fmt: skip
            self.remember(at, member)
            return member

    # --- the day's use
    @property
    def requires_plan(self) -> bool:
        # A cold worker or a timeout is not evidence that an installation lacks plan restrictions.
        return self._plans_seen or self._monotonic() >= self._legacy_until

    def _meter(self, member, day, dm, da, caps):
        """Return the receipt and exact RPC used, so an unusable grant can be reversed once."""
        args = {"uid": member.id, "d": day, "dm": dm, "da": da}
        if self.requires_plan:
            defaults = {k: {"messages": m, "agent": a} for k, (m, a) in self.caps.items()}
            params = {**args, "defaults": defaults}
            try:
                # The tier in the session may be stale. Select the defaults under the assignment lock.
                result = self.auth.rpc("bird_plan_usage", params)
            except AuthError as exc:
                if exc.status != 404 or self._plans_seen:
                    raise  # a timed-out debit must never be attempted again
            else:
                self._plans_seen = True
                return result, "bird_plan_usage", params
        params = {**args, "cap_m": caps[0], "cap_a": caps[1]}
        result = self.auth.rpc("bird_usage", params)
        if isinstance(result, dict) and "plan" in result:
            self._plans_seen = True
        return result, "bird_usage", params

    def _run(self, member: Member, day: str, dm: int, da: int, caps: tuple[int, int]) -> dict | None:
        # A failed automatic mission check can still owe the earlier message back.
        refund = dm <= 0 and da <= 0 and (dm < 0 or da < 0)
        if self._monotonic() < self._paused_until and not refund:
            return None
        try:
            got, rpc, params = self._meter(member, day, dm, da, caps)
            # A grant and a refusal cannot coexist, even on a free continuation. A positive
            # debit must be present in the returned totals. Never replay or undo an ambiguous write.
            if (not isinstance(got, dict) or type(got.get("ok")) is not bool
                    or any(type(got.get(k)) is not int or got[k] < 0 for k in ("m", "a"))
                    or (got["ok"] and (got.get("scope") is not None or got["m"] < dm or got["a"] < da))
                    or (not got["ok"] and got.get("scope") not in ("messages", "agent"))):
                self._legacy_until = -1e18
                raise AuthError("unavailable")
            # Only a complete response from the previous RPC establishes legacy availability.
            if rpc == "bird_usage" and "plan" not in got:
                self._legacy_until = self._monotonic() + 300
            if self.requires_plan and _usage_state(day, got).plan is None:
                # The atomic debit succeeded, but access cannot be granted. Undo only a
                # confirmed reservation, never a refusal, a read, or another refund.
                # Use the same operation directly, without fallback or retry on a lost reply.
                if got["ok"] and dm >= 0 and da >= 0 and (dm or da):
                    self.auth.rpc(rpc, {**params, "dm": -dm, "da": -da})
                raise AuthError("unavailable")
            with self._lock:  # the totals after this call: what a page open shows for the next USAGE_S
                if len(self._usage) > CACHE_MAX:
                    self._usage.clear()
                self._usage[(member.id, day)] = (self._monotonic() + USAGE_S, dict(got))
            return got
        except Exception:  # noqa: BLE001 - fail closed on hosted features when the plan is unknown
            with self._lock:
                self._usage.pop((member.id, day), None)
            self._paused_until = self._monotonic() + PAUSE_S
            print(json.dumps({"event": "account_store", "ok": False}), flush=True)  # no id, no email
            return None

    def charge(self, member: Member, policy: quota_mod.Policy, m: int, a: int, now: float):
        """Count one request within the member's caps, atomically: (state after it, refused scope or None), or None
        when the database cannot count (hosted features require a verified plan on current installations)."""
        day = quota_mod.day_of(now, policy.tz)
        got = self._run(member, day, m, a, (policy.messages, policy.agent))
        if got is None:
            return None
        state = _usage_state(day, got)
        scope = (
            None if got.get("ok") else (got.get("scope") if got.get("scope") in ("messages", "agent") else "messages")
        )
        return state, scope

    def usage(self, member: Member, policy: quota_mod.Policy, now: float, *, fresh=False) -> quota_mod.State | None:
        """The day's use for display (a page open, /api/auth/me): the database's last answer on this instance when
        it is younger than USAGE_S (a charge made here refreshes it), else asked again. Never used to admit a
        request: ``charge`` counts atomically in the database, whatever this shows."""
        day = quota_mod.day_of(now, policy.tz)
        with self._lock:
            hit = self._usage.get((member.id, day))
        if not fresh and hit is not None and hit[0] > self._monotonic():
            return _usage_state(day, hit[1])
        got = self.charge(member, policy, 0, 0, now)
        return got[0] if got is not None else None

    def adjust(self, member: Member, m: int, a: int, now: float) -> quota_mod.State | None:
        """Keep the original day and deployment defaults for refunds too. Return confirmed totals only."""
        policy = self.policy(member)
        if not (m or a) or policy is None:
            return None
        got = self.charge(member, policy, m, a, now)
        return got[0] if got is not None and got[1] is None else None

    def forget_member(self, uid: str) -> None:
        """Drop this instance's check of a person (a tier changed by the owner shows at their next request)."""
        with self._lock:
            for k in [k for k, (_, mb) in self._checked.items() if mb.id == uid]:
                del self._checked[k]
            self._tiers.pop(uid, None)
            for k in [k for k in self._usage if k[0] == uid]:
                del self._usage[k]

    def delete(self, member: Member) -> bool:
        """The account and everything Bird keeps about it. False: Supabase did not delete it (nothing promised).

        ``bird_forget`` runs FIRST, while the person still exists in auth.users: it reads their address (the API
        allowlist row) and their wallet (the anonymous closure row of 0006) before the Auth cascade removes them.
        The cascade then removes whatever a failed ``bird_forget`` left."""
        # The account's private machines go BEFORE its rows: after the cascade nobody knows them any more, and a
        # machine would keep the person's files until the provider's own idle timeout.
        self._destroy_machines(member)
        try:
            self.auth.rpc("bird_forget", {"uid": member.id}, timeout=AUTH_TIMEOUT_S)
        except AuthError:
            pass  # the cascade below still removes every row that references the person
        if not self.auth.delete_user(member.id):
            return False
        self.forget_member(member.id)
        return True

    def _destroy_machines(self, member: Member) -> None:
        """Best effort and bounded: a provider that does not answer never blocks the deletion of the account (its
        own idle timeout then takes the machine). Nothing is built when no fleet is configured."""
        try:
            manager = self.machines
            if manager is None:
                from . import atelier_turn

                manager = atelier_turn.manager_for(self._settings)
            if manager is None:
                return
            done: list[int] = []
            worker = threading.Thread(target=lambda: done.append(manager.destroy_account("user:" + member.id)),
                                      name="bird-account-machines", daemon=True)
            worker.start()
            worker.join(MACHINES_DELETE_S)
            print(json.dumps({"event": "auth", "step": "delete_machines", "ok": bool(done),
                              "n": done[0] if done else None}), flush=True)
        except Exception:  # noqa: BLE001 - the account is deleted whatever the fleet answers
            pass


User = Member  # the name other modules use (Bird AI Studio, shared deliverables…)


def current_user(request) -> User | None:
    """The signed-in person of this request (``id`` = auth.users.id, ``email``, ``tier``), or None: nobody signed in,
    accounts off on this deployment, or a session Supabase no longer knows. Resolved once per request (cached on
    ``request.state``); a refreshed or dead session cookie is set on the response by this module's middleware.
    For any module that owns rows per person: key them by ``user.id`` (see deploy/supabase/README.md)."""
    resolve = getattr(request.app.state, "account_of", None)
    return resolve(request) if resolve is not None else None


def require_user(request) -> User:
    """``current_user`` or a 401 ``{"code": "signed_out"}`` (the page then offers the sign-in panel). The caller still
    guards a state-changing route with the server's same-origin check, like every other POST of the API."""
    from fastapi import HTTPException

    user = current_user(request)
    if user is None:
        raise HTTPException(401, {"code": "signed_out", "message": "sign in to use this"})
    return user


def from_settings(s, *, client=None) -> Accounts:
    auth = None
    if getattr(s, "supabase_url", None) and getattr(s, "supabase_secret_key", None):
        try:
            auth = SupabaseAuth(s.supabase_url, s.supabase_secret_key, s.supabase_publishable_key, client=client)
        except ValueError:
            auth = None
    return Accounts(s, auth)


# ---------------------------------------------------------------- the routes

GENERIC = {
    "invalid_credentials": "invalid credentials",
    "invalid_email": "this does not look like an email address",
    "invalid_code": "this code is not valid or has expired",
    "busy": "too many attempts, try again in a few minutes",
    "unavailable": "sign-in is unavailable for a moment, try again shortly",
}


class StartBody(BaseModel):
    email: str = Field(max_length=EMAIL_MAX + 10)


class VerifyBody(BaseModel):
    email: str = Field(max_length=EMAIL_MAX + 10)
    code: str = Field(max_length=64, repr=False)


class DevPasswordBody(StartBody):
    password: SecretStr = Field(min_length=1, max_length=512)


class DeleteBody(BaseModel):
    confirm: bool = False


def register(app, acc: Accounts, *, same_origin, client_ip, api_error, usage_of, health_of) -> None:
    """/api/auth/start, /verify, /me, /logout, /delete, and the middleware that sets a refreshed session cookie.
    ``usage_of(request, member)``: the member's quota object for the page (or None), from the server."""
    w = acc.windows
    acc.trial_allowed = app.state.sso.trial_mailbox

    def secure(request: Request) -> bool:
        return request.url.scheme == "https" or request.headers.get("x-forwarded-proto", "").startswith("https")

    def pending(request: Request, value: str, max_age: int | None = None) -> None:
        cookies = getattr(request.state, "bird_cookies", None) or []
        cookies.append(acc.cookie(value, secure=secure(request), max_age=max_age))
        request.state.bird_cookies = cookies

    def clear(request: Request) -> None:
        pending(request, "", 0)

    def member(request: Request) -> Member | None:
        """The signed-in person of this request (resolved once per request), or None."""
        if not acc.enabled:
            return None
        if hasattr(request.state, "bird_member"):
            return request.state.bird_member
        found, sealed = acc.resolve(request.cookies.get(COOKIE), time.time(),
                                    fresh_tier=request.url.path == "/api/auth/me")
        if sealed == "":
            clear(request)
        elif sealed:
            pending(request, sealed)
        request.state.bird_member = found
        return found

    app.state.account_of = member

    from .http_headers import HTTPHeaders

    def session_cookie(request: Request, status, headers):
        for value in getattr(request.state, "bird_cookies", None) or []:
            headers.append("set-cookie", value)

    app.add_middleware(HTTPHeaders, update=session_cookie)

    def refuse(status: int, code: str, headers: dict | None = None):
        return api_error(status, code, GENERIC.get(code, code), headers=headers)

    def guard(request: Request) -> None:
        if not acc.enabled:
            raise api_error(404, "accounts_off", "accounts are not enabled on this deployment")
        same_origin(request)

    def mail_trial(request, email):
        sso = app.state.sso
        if sso.email:
            return False
        if not (sso.trial_mailbox(email) and secure(request) and request.headers.get("origin", "").startswith("https://")):
            raise api_error(404, "email_off", "sign-in by email code is not offered on this deployment")
        return True

    @app.post("/api/auth/start")
    def auth_start(body: StartBody, request: Request) -> dict:
        guard(request)
        mail_trial(request, clean_email(body.email))
        if not w["start_ip"].allow(quota_mod.network(client_ip(request))):  # an IPv6 /64 is one network
            raise refuse(429, "busy", {"Retry-After": "60"})
        email = clean_email(body.email)
        if email is None:
            raise refuse(422, "invalid_email")
        if not w["start_mail"].allow(_digest("mail|" + email)):
            raise refuse(429, "busy", {"Retry-After": "600"})
        try:
            acc.auth.send_code(email)
        except AuthError as e:
            # never the address; Supabase's status and stable error code tell the operator what to fix (SMTP, limits)
            print(json.dumps({"event": "auth", "step": "start", "error": e.code, "status": e.status,
                              "reason": e.reason}), flush=True)  # fmt: skip
            raise refuse({"busy": 429, "invalid_email": 422}.get(e.code, 503), e.code) from None
        # the same answer for a new address and a known one: nothing tells whether an account exists
        return {"ok": True}

    @app.post("/api/auth/verify")
    def auth_verify(body: VerifyBody, request: Request) -> dict:
        guard(request)
        email, code = clean_email(body.email), clean_code(body.code)
        trial = mail_trial(request, email)
        link = trial and bool(re.fullmatch(r"[0-9a-f]{56}", body.code))
        if link:
            code = body.code
        if not w["verify_ip"].allow(quota_mod.network(client_ip(request))) or (
            email and not w["verify_mail"].allow(_digest("code|" + email))
        ):
            raise refuse(429, "busy", {"Retry-After": "60"})
        if email is None or code is None:
            raise refuse(400, "invalid_code")
        try:
            session = acc.auth.verify(email, code, link=True) if link else acc.auth.verify(email, code)
            if trial:
                # A token_hash is bound to the identity returned by Auth, not
                # the untrusted email in the request. Fail before any profile read.
                user = session["user"]
                try:
                    current = acc.auth.user(session["access_token"])
                    if not (current and current.get("id") == user.get("id") and
                            current.get("email") == user.get("email") == email and
                            current.get("email_confirmed_at") and user.get("email_confirmed_at") and
                            acc.trial_allowed(email)):
                        raise AuthError("invalid_code")
                except AuthError:
                    acc.auth.logout(session["access_token"])
                    raise
            found, sealed = acc.sign_in(session, time.time(), via="email")
            if trial:
                now = time.time()
                deadline = min(app.state.sso.mail_trial[0], int(now) + 1200,
                               int(jwt_claims(session["access_token"]).get("exp") or 0))
                if not acc.trial_allowed(found.email) or deadline <= now:
                    acc.forget_token(session["access_token"])
                    acc.auth.logout(session["access_token"])
                    raise AuthError("invalid_code")
                sealed = acc.seal(found, session, now, trial_until=deadline)
        except AuthError as e:
            print(json.dumps({"event": "auth", "step": "verify", "error": e.code, "status": e.status,
                              "reason": e.reason}), flush=True)  # fmt: skip
            status = {"invalid_code": 400, "busy": 429}.get(e.code, 503)
            raise refuse(status, e.code) from None
        pending(request, sealed, max_age=int(deadline - now) if trial else None)
        request.state.bird_member = found
        return {"account": found.public(), "quota": usage_of(request, found)}

    @app.post("/api/auth/qa/password")
    def qa_password(body: DevPasswordBody, request: Request) -> dict:
        """Password sign-in for the dedicated test mailbox, only inside the operator's timed window
        (BIRD_QA_EMAIL_WINDOW, docs/SSO.md). The auth service checks the password. Same bounded
        session as the mailed proof: 20 minutes at most, no refresh, never an administrator."""
        guard(request)
        email = clean_email(body.email)
        if not mail_trial(request, email):
            raise api_error(404, "not_found", "not found")
        if not w["verify_ip"].allow(quota_mod.network(client_ip(request))) or not w["verify_mail"].allow(
            _digest("code|" + email)
        ):
            raise refuse(429, "busy", {"Retry-After": "60"})
        try:
            session = acc.auth.dev_password(email, body.password.get_secret_value())
            try:
                current = acc.auth.user(session["access_token"])
                if not (current and current.get("id") == session["user"].get("id")
                        and current.get("email") == email and current.get("email_confirmed_at")
                        and acc.trial_allowed(email)):
                    raise AuthError("invalid_credentials")
            except AuthError:
                acc.auth.logout(session["access_token"])
                raise
            found, sealed = acc.sign_in(session, time.time(), via="email")
            now = time.time()
            deadline = min(app.state.sso.mail_trial[0], int(now) + 1200,
                           int(jwt_claims(session["access_token"]).get("exp") or 0))
            if not acc.trial_allowed(found.email) or deadline <= now:
                acc.forget_token(session["access_token"])
                acc.auth.logout(session["access_token"])
                raise AuthError("invalid_credentials")
            sealed = acc.seal(found, session, now, trial_until=deadline)
        except AuthError as e:
            print(json.dumps({"event": "auth", "step": "qa_password", "error": e.code, "status": e.status,
                              "reason": e.reason}), flush=True)  # fmt: skip
            status = {"invalid_credentials": 401, "invalid_code": 401, "busy": 429}.get(e.code, 503)
            raise refuse(status, "invalid_credentials" if status == 401 else e.code,
                         {"Retry-After": "60"} if status == 429 else None) from None
        pending(request, sealed, max_age=int(deadline - now))
        request.state.bird_member = found
        return {"account": found.public(), "quota": usage_of(request, found)}

    if acc.dev_email:
        @app.post("/api/auth/dev/password")
        def dev_password(body: DevPasswordBody, request: Request) -> dict:
            if not acc.dev_local(request):
                raise api_error(404, "not_found", "not found")
            guard(request)
            if request.headers.get("origin") != f"{request.url.scheme}://{request.url.netloc}":
                raise api_error(403, "cross_origin", "same origin required")
            if not w["verify_ip"].allow(quota_mod.network(client_ip(request))) or not w["verify_mail"].allow(
                _digest("code|" + acc.dev_email)
            ):
                raise refuse(429, "busy", {"Retry-After": "60"})
            if clean_email(body.email) != acc.dev_email:
                raise refuse(401, "invalid_credentials")
            try:
                session = acc.auth.dev_password(acc.dev_email, body.password.get_secret_value())
                found, sealed = acc.sign_in(session, time.time(), via="email")
            except AuthError as e:
                status = {"invalid_credentials": 401, "busy": 429}.get(e.code, 503)
                raise refuse(status, e.code, {"Retry-After": "60"} if status == 429 else None) from None
            pending(request, sealed)
            request.state.bird_member = found
            return {"account": found.public(), "quota": usage_of(request, found)}

    def profile(request, found, boot):
        if not acc.enabled:
            return {"enabled": False, "account": None, "offer": None}
        ws = getattr(request.app.state, "workspace_me", None)
        got = ws(request, found) if found and ws is not None else None
        payload = {
            "enabled": True,
            "account": found.public() if found else None,
            "quota": usage_of(request, found) if found and not boot else None,
            "offer": request.app.state.subscriptions.free_offer() if not found else acc.offer(),
        }
        monthly = getattr(request.app.state, "monthly_policy", None)
        if monthly is not None and monthly() == "check":
            # monthly credits: the page says « des crédits offerts chaque mois », never a number of messages
            payload["offer"] = {"messages": None, "agent": None, "credits": True}
        if getattr(request.state, "history_unavailable", False):
            payload["historyUnavailable"] = True
        if got is not None:
            payload["workspace"] = got
            if boot:
                page = request.app.state.workspace_first_page(request, found, got)
                if page is not None:
                    payload["history"] = page
        return payload

    @app.get("/api/auth/me")
    async def auth_me(request: Request) -> dict:
        boot = request.headers.get("x-bird-boot") == "chat"
        if boot:
            same_origin(request)
        # Resolve the cookie before parallel reads so a refresh happens once.
        found = await asyncio.to_thread(member, request)
        if not boot:
            return await asyncio.to_thread(profile, request, found, False)
        data, health = await asyncio.gather(
            asyncio.to_thread(profile, request, found, True),
            asyncio.to_thread(health_of, request),
        )
        data["health"] = health
        if found:
            data["quota"] = health["quota"]
        return data

    @app.post("/api/auth/logout")
    def auth_logout(request: Request) -> dict:
        guard(request)
        p = acc.unseal(request.cookies.get(COOKIE), time.time())
        if p is not None:
            acc.forget_token(p["at"])
            acc.auth.logout(p["at"])
        clear(request)
        return {"ok": True}

    @app.post("/api/auth/delete")
    def auth_delete(body: DeleteBody, request: Request) -> dict:
        guard(request)
        if not body.confirm:
            raise api_error(400, "confirm", "deleting an account must be confirmed")
        found = member(request)
        if found is None:
            raise api_error(401, "signed_out", "no account is signed in")
        if not acc.delete(found):
            raise refuse(503, "unavailable")
        print(json.dumps({"event": "auth", "step": "delete", "ok": True}), flush=True)
        clear(request)
        return {"ok": True}
