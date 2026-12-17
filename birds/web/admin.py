"""The owner's console « Administration » (docs/ADMIN.md): people, tiers, Bird local's beta, API requests and keys,
webinar sign-ups, the « Nous écrire » messages, at ``/admin``.

Who gets in — the owner only, by one of two doors, each giving a short-lived admin session:

- **the admin code** (``BIRD_ADMIN_CODE``, 16 characters at least): typed in the page, compared in constant time,
  rate limited (5 tries per 15 minutes per address, 30 wrong codes an hour in all, per instance). It works while accounts are off
  (``BIRD_ACCOUNTS=0``), which is the case in production until the owner sets a custom SMTP in Supabase;
- **the owner's own account** (``BIRD_ADMIN_EMAILS``): a signed-in account whose address is on the list (only when
  accounts are on). The account is checked again on every admin request (a sign-out or a deletion closes the door).

The admin session is a cookie this server signs (``bird_adm``: HttpOnly, SameSite=Strict, Path=/api/admin, Secure in
HTTPS): 30 minutes from the last action, 8 hours at most, bound to the door it came through (changing the admin code
or removing an address from the list ends the sessions it opened). Every state-changing call wants the same origin
and the ``X-Bird-Admin: 1`` header (a cross-site page cannot send it without a preflight, which this server never
answers). Nothing is cached (``Cache-Control: no-store`` on every answer). One log line per action, without an
address, a code or an id in clear: ``{"event": "admin", "action", "via", "ok", "target": <12 hex of a keyed HMAC-SHA-256>}``.

Every read and write goes from this server to Supabase with the secret key, through SQL functions only
(``deploy/supabase/migrations/0007_admin.sql`` for the reads, the tier and the dropped requests; the existing grant /
revoke functions of 0004 and 0006; the self-deletion path of birds/web/accounts.py to delete an account).
"""

from __future__ import annotations

import base64
import csv
import hashlib
import hmac
import io
import json
import re
import time
from collections import deque
from pathlib import Path

from fastapi import Request
from fastapi.responses import FileResponse, HTMLResponse, Response
from pydantic import BaseModel, ConfigDict, Field

from . import quota as quota_mod
from . import tokens
from .accounts import EMAIL_MAX, AuthError, Member, Window, clean_email

COOKIE = "bird_adm"
VERSION = 1
IDLE_S = 1800.0  # 30 minutes from the last action
MAX_S = 8 * 3600.0  # never longer than a working day
FAILS_PER_HOUR = 30  # wrong codes from every address together, per instance: then the code door rests an hour
CODE_MIN = 16  # a shorter BIRD_ADMIN_CODE still opens /api/health/full, never this console
PAGE = 50
RPC_TIMEOUT_S = 6.0
EXPORT_MAX = 50_000
ASSETS_DIR = Path(__file__).with_name("admin")
ASSETS = {
    "admin.js": "text/javascript", "admin-i18n.js": "text/javascript", "admin.css": "text/css",
    "programs.js": "text/javascript", "programs.css": "text/css",
    "subscriptions.js": "text/javascript", "subscriptions.css": "text/css",
    "cloud-margin.js": "text/javascript", "models.css": "text/css",
    "account-access.js": "text/javascript",
    "quality.js": "text/javascript",
}
_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
PAGE_HEADERS = {
    "Cache-Control": "no-store",
    "X-Robots-Tag": "noindex, nofollow, noarchive",
}


def _fp(key: bytes, *parts: str) -> str:
    """The door a session came through, keyed: the cookie's payload is readable by its holder, so a bare SHA-256 of
    the admin code there would let a stolen cookie be brute-forced offline."""
    return hmac.new(key, "\x1f".join(parts).encode("utf-8"), hashlib.sha256).hexdigest()[:32]


_AUDIT_KEY: list[bytes] = [b"bird-admin-audit"]  # replaced by the deployment's own key in register()


def audit(action: str, via: str | None, ok: bool, target: str | None = None, *, public: dict | None = None,
          **extra) -> None:  # fmt: skip
    """One line per admin action: never an address, a code, a key or an id in clear. The target is a KEYED hash
    (HMAC with a key derived from BIRD_SIGNING_SECRET): a bare SHA-256 of an address can be reversed by hashing a
    list of known addresses. ``public``: values that are public by nature and worth an alert (an OAuth app's client
    id, old -> new, birds/web/vault.py), short strings only; never a secret."""
    line = {"event": "admin", "action": action, "via": via, "ok": ok}
    if public:
        line["public"] = {k: v for k, v in public.items()
                          if isinstance(k, str) and (v is None or (isinstance(v, str) and len(v) <= 64))}  # fmt: skip
    if target:
        line["target"] = hmac.new(_AUDIT_KEY[0], target.encode("utf-8"), hashlib.sha256).hexdigest()[:12]
    from birds.harness import agentsystem, cachepolicy, models

    from . import vault

    # tiers, cache kinds, model keys, agent systems, the sealed settings' names and groups: closed lists, never a
    # person and never a value
    named = ("free", "pro", "beta", "api", "all", *cachepolicy.KINDS, *models.REGISTRY, *vault.NAMES,
             *(g.id for g in vault.GROUPS), *agentsystem.SYSTEMS, "default", *INCIDENT_WORDS["status"],
             *INCIDENT_WORDS["category"])
    line.update({k: v for k, v in extra.items() if isinstance(v, (int, bool)) or v in named})
    print(json.dumps(line), flush=True)


def csv_cell(value) -> str:
    """A cell a spreadsheet will not run: a leading = + - @ (or a tab, a return) is quoted with an apostrophe."""
    text = "" if value is None else re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", " ", str(value))
    # the first character that is not a blank (« =1+1 » with a leading space or line break is still a formula
    # for some spreadsheets), and the full-width forms of the same signs
    head = text.lstrip(" \t\r\n\u00a0\u3000")[:1]
    return "'" + text if head in ("=", "+", "-", "@", "\uff1d", "\uff0b", "\uff0d", "\uff20") or text[:1] in ("\t", "\r") else text


class Admin:
    """The doors and the admin session. ``open`` False: /admin and /api/admin/* answer 404."""

    def __init__(self, s, accounts):
        self.accounts = accounts
        code = (getattr(s, "admin_code", None) or "").strip()
        self.code = code if len(code) >= CODE_MIN else None
        self.emails = frozenset(e for e in (clean_email(x) for x in getattr(s, "admin_emails", ()) or ()) if e)
        self.key = hmac.new(s.signing_secret, b"bird-admin-v1", hashlib.sha256).digest()
        self.windows = {"ip": Window(5, 900)}  # every try, per address
        self.fails: deque = deque()  # wrong codes from anywhere, last hour (the owner's own successes never count)
        self.fails_max = FAILS_PER_HOUR
        self.wrong_by_ip = Window(5, 900)  # wrong codes per address on /api/health/full (successes never count)

    def guess_blocked(self, ip: str, now: float) -> bool:
        """/api/health/full takes the same code in a header: without this it was an unlimited oracle for it."""
        return self.too_many_fails(now) or self.wrong_by_ip.full(quota_mod.network(ip))

    def guessed_wrong(self, ip: str, now: float) -> None:
        self.note_fail(now)
        self.wrong_by_ip.allow(quota_mod.network(ip))  # an IPv6 /64 is one network

    def too_many_fails(self, now: float) -> bool:
        while self.fails and now - self.fails[0] > 3600:
            self.fails.popleft()
        return len(self.fails) >= self.fails_max

    def note_fail(self, now: float) -> None:
        self.fails.append(now)

    # --- doors
    @property
    def by_code(self) -> bool:
        return self.code is not None

    @property
    def by_account(self) -> bool:
        return bool(self.emails) and self.accounts.enabled

    @property
    def open(self) -> bool:
        return self.by_code or self.by_account

    @property
    def db(self):
        return self.accounts.auth  # the secret key's client, even while accounts are off

    def code_ok(self, given: str | None) -> bool:
        if not self.code or not isinstance(given, str) or len(given) > 512:
            return False
        return hmac.compare_digest(given.strip().encode("utf-8"), self.code.encode("utf-8"))

    def admin_member(self, request: Request) -> Member | None:
        """The signed-in account, when it is one of the owner's addresses."""
        if not self.by_account:
            return None
        resolve = getattr(request.app.state, "account_of", None)
        member = resolve(request) if resolve is not None else None
        return member if member is not None and member.email.lower() in self.emails else None

    # --- the session
    def seal(self, via: str, fp: str, started: float, now: float) -> str:
        return tokens.sign({"k": "admin", "v": VERSION, "via": via, "fp": fp, "t0": int(started)}, self.key, IDLE_S, now)

    def session(self, request: Request, now: float) -> dict | None:
        """The live admin session of this request, or None (no cookie, forged, expired, door closed since)."""
        try:
            p = tokens.verify(request.cookies.get(COOKIE) or "", self.key, now)
        except tokens.TokenError:
            return None
        if p.get("k") != "admin" or p.get("v") != VERSION or not isinstance(p.get("t0"), int):
            return None
        if now - p["t0"] > MAX_S:
            return None
        if p.get("via") == "code":
            return p if self.code and hmac.compare_digest(str(p.get("fp")), _fp(self.key, "code", self.code)) else None
        if p.get("via") == "account":
            member = self.admin_member(request)
            if member is None or not hmac.compare_digest(str(p.get("fp")), _fp(self.key, "account", member.id, member.email)):
                return None
            return p
        return None

    def cookie(self, value: str, *, secure: bool, max_age: int) -> str:
        parts = [f"{COOKIE}={value}", "HttpOnly", "SameSite=Strict", "Path=/api/admin", f"Max-Age={max_age}"]
        return "; ".join(parts + (["Secure"] if secure else []))


# ---------------------------------------------------------------- bodies


class SessionBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str | None = Field(default=None, max_length=512)
    via: str | None = Field(default=None, max_length=16)


class TierBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tier: str = Field(max_length=16)


class DeleteBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(max_length=EMAIL_MAX + 10)  # the address typed again, as a confirmation


class GrantBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(max_length=EMAIL_MAX + 10)
    grant: bool = True
    note: str | None = Field(default=None, max_length=200)


class PurgeBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: str = Field(max_length=32)  # a kind of birds/harness/cachepolicy.py, or « all »
    confirm: str = Field(max_length=32)  # the same word again: the console's confirmation step


class ModelsBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # Registry keys switched on. Older callers only send the desired set.
    enabled: list[str] = Field(max_length=20)
    previous: list[str] | None = Field(default=None, max_length=20)


class ReadBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    read: bool = True


class ContactedBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    contacted: bool


class UnsubscribeBody(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DecisionBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: str = Field(max_length=16)


class IncidentReviewBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: str = Field(max_length=16)


# a usage-policy incident as the console shows it (birds/web/policy_turn.py): closed words only, never the request's
INCIDENT_WORDS = {
    "category": ("attack", "child_exploitation", "severe_weapons"), "severity": ("notice", "grave"),
    "surface": ("chat", "api", "ms365", "steer", "note"), "mode": ("server", "user", "demo"),
    "detector": ("model", "net"), "lang": ("fr", "en"), "status": ("open", "reviewed", "actioned", "dismissed"),
}  # fmt: skip


def incident_row(r) -> dict | None:
    """One row of ``bird_incident`` op ``list`` for the console, every field checked; None for a row out of shape."""
    if not isinstance(r, dict) or not _UUID.fullmatch(str(r.get("id") or "")):
        return None
    out = {"id": r["id"]}
    for key, allowed in INCIDENT_WORDS.items():
        if r.get(key) not in allowed:
            return None
        out[key] = r[key]
    for key in ("created_at", "reviewed_at", "mailed_at"):
        v = r.get(key)
        out[key] = v if isinstance(v, str) and len(v) <= 40 else None
    for key in ("user_id", "api_key_id"):
        v = str(r.get(key) or "").lower()
        out[key] = v if _UUID.fullmatch(v) else None
    hits = r.get("hits")
    out["hits"] = hits if type(hits) is int and hits >= 1 else 1
    out["has_visitor"] = r.get("has_visitor") is True
    out["has_excerpt"] = r.get("has_excerpt") is True and out["severity"] == "grave"
    return out


# ---------------------------------------------------------------- routes


def register(app, s, accounts, *, same_origin, client_ip, api_error, quota_tz: str) -> Admin:
    adm = app.state.admin = Admin(s, accounts)
    _AUDIT_KEY[0] = hmac.new(s.signing_secret, b"bird-admin-audit-v1", hashlib.sha256).digest()

    def secure(request: Request) -> bool:
        return request.url.scheme == "https" or request.headers.get("x-forwarded-proto", "").startswith("https")

    def closed():
        return api_error(404, "not_found", "not found")

    def gate(request: Request, *, write: bool = False) -> dict:
        """The admin session (renewed for another 30 minutes), or 401; a write also wants the same origin and
        the X-Bird-Admin header."""
        if not adm.open:
            raise closed()
        if write:
            same_origin(request)
            if request.headers.get("x-bird-admin") != "1":
                raise api_error(403, "admin_header", "this call needs the console's header")
        now = time.time()
        p = adm.session(request, now)
        if p is None:
            raise api_error(401, "admin_signed_out", "sign in to the console")
        cookies = getattr(request.state, "bird_cookies", None) or []
        cookies.append(adm.cookie(adm.seal(p["via"], p["fp"], p["t0"], now), secure=secure(request),
                                  max_age=int(IDLE_S)))  # fmt: skip
        request.state.bird_cookies = cookies  # written on the response by accounts' middleware
        return p

    adm.gate = gate  # the same door for the routes registered elsewhere (birds/web/ads_api.py)

    # « Réglages sécurisés » (birds/web/vault.py): the sealed settings, read by the server even with the console closed
    from . import vault as vault_mod
    from .workspace import crypto

    db = accounts.auth
    vault_mod.install(vault_mod.Vault((lambda n, a: db.rpc(n, a, timeout=RPC_TIMEOUT_S)) if db is not None else None,
                                      crypto.Keyring.from_env()))  # fmt: skip
    vault_mod.register_admin(app, adm, api_error=api_error, client_ip=client_ip, audit=audit)

    # « Système d'agent par modèle » (birds/web/agent_choice.py): the stored choice is the resolver's first source
    # (birds/harness/agentsystem.py), read by the server even with the console closed
    from . import agent_choice

    agent_choice.register_admin(
        app, adm, api_error=api_error, audit=audit,
        rpc=(lambda n, a: db.rpc(n, a, timeout=agent_choice.READ_TIMEOUT_S)) if db is not None else None)  # fmt: skip

    def rpc(name: str, args: dict, timeout: float = RPC_TIMEOUT_S):
        if adm.db is None:
            raise api_error(503, "no_database", "Bird's database is not configured on this deployment")
        try:
            return adm.db.rpc(name, args, timeout=timeout)
        except AuthError:
            raise api_error(503, "unavailable", "the database did not answer, try again shortly") from None

    def today() -> str:
        return quota_mod.day_of(time.time(), quota_tz)

    def page_of(request: Request) -> tuple[int, int]:
        try:
            page = max(1, min(int(request.query_params.get("page") or 1), 20_000))
        except ValueError:
            page = 1
        return page, (page - 1) * PAGE

    def query_of(request: Request) -> str | None:
        q = re.sub(r"[\x00-\x1f\x7f]+", " ", request.query_params.get("q") or "").strip()[:120]
        return q or None

    def listing(got, page: int) -> dict:
        got = got if isinstance(got, dict) else {}
        rows = got.get("rows") if isinstance(got.get("rows"), list) else []
        total = got.get("total") if isinstance(got.get("total"), int) else len(rows)
        out = {"rows": rows, "total": total, "page": page, "size": PAGE}
        if "available" in got:
            out["available"] = bool(got["available"])
        if "api" in got:
            out["api"] = bool(got["api"])
        return out

    def uid_of(raw: str) -> str:
        uid = (raw or "").lower()
        if not _UUID.fullmatch(uid):
            raise api_error(404, "not_found", "not found")
        return uid

    from . import cloud_pricing, subscriptions

    catalogue = subscriptions.register(app, accounts, settings=s, gate=gate, rpc=rpc, uid_of=uid_of,
                                       api_error=api_error, audit=audit)
    cloud_pricing.register(app, gate=gate, rpc=rpc, api_error=api_error, audit=audit, configured=db is not None,
                           metering=s.cloud_metering or s.monthly_tracking)

    # --- the page and its files
    @app.get("/admin", include_in_schema=False)
    def admin_page() -> HTMLResponse:
        if not adm.open:
            raise closed()
        html = (ASSETS_DIR / "index.html").read_text(encoding="utf-8")
        return HTMLResponse(html, headers=PAGE_HEADERS)

    @app.get("/admin/assets/{name}", include_in_schema=False)
    def admin_asset(name: str):
        if not adm.open or name not in ASSETS:
            raise closed()
        return FileResponse(ASSETS_DIR / name, media_type=ASSETS[name], headers=PAGE_HEADERS)

    # --- the session
    @app.get("/api/admin/session", include_in_schema=False)
    def admin_session(request: Request) -> dict:
        if not adm.open:
            raise closed()
        p = adm.session(request, time.time())
        member = adm.admin_member(request) if adm.by_account else None
        return {
            "signed_in": p is not None,
            "via": p["via"] if p else None,
            "doors": {"code": adm.by_code, "account": adm.by_account},
            "account": {"email": member.email} if member else None,
            "database": adm.db is not None,
            "ads": bool(getattr(getattr(app.state, "ads", None), "enabled", False)),  # the « Annonces » tab
        }

    @app.post("/api/admin/session", include_in_schema=False)
    def admin_sign_in(body: SessionBody, request: Request) -> dict:
        if not adm.open:
            raise closed()
        same_origin(request)
        now = time.time()
        if body.via == "account":
            member = adm.admin_member(request)
            if member is None:
                audit("sign_in", "account", False)
                raise api_error(403, "not_admin", "this account cannot open the console")
            fp, via = _fp(adm.key, "account", member.id, member.email), "account"
        else:
            if not adm.by_code:
                raise api_error(403, "no_code", "the admin code is not set on this deployment")
            if adm.too_many_fails(now) or not adm.windows["ip"].allow(quota_mod.network(client_ip(request))):
                audit("sign_in", "code", False, limited=True)
                raise api_error(429, "busy", "too many tries, wait a quarter of an hour",
                                headers={"Retry-After": "900"})  # fmt: skip
            if not adm.code_ok(body.code):
                adm.note_fail(now)
                audit("sign_in", "code", False)
                raise api_error(401, "bad_code", "this code is not the admin code")
            fp, via = _fp(adm.key, "code", adm.code), "code"
        cookies = getattr(request.state, "bird_cookies", None) or []
        cookies.append(adm.cookie(adm.seal(via, fp, now, now), secure=secure(request), max_age=int(IDLE_S)))
        request.state.bird_cookies = cookies
        audit("sign_in", via, True)
        return {"signed_in": True, "via": via}

    @app.post("/api/admin/logout", include_in_schema=False)
    def admin_logout(request: Request) -> dict:
        if not adm.open:
            raise closed()
        same_origin(request)
        cookies = getattr(request.state, "bird_cookies", None) or []
        cookies.append(adm.cookie("", secure=secure(request), max_age=0))
        request.state.bird_cookies = cookies
        audit("sign_out", None, True)
        return {"signed_in": False}

    # --- reads
    @app.get("/api/admin/overview", include_in_schema=False)
    def admin_overview(request: Request) -> dict:
        gate(request)
        got = rpc("bird_admin_overview", {"today": today()})
        got = got if isinstance(got, dict) else {}
        try:  # A database without the inbox migration has no reminder counts yet.
            unread = rpc("bird_contact_inbox", {"op": "count", "args": {}})
            got["messages_unread"] = int(unread.get("unread") or 0) if isinstance(unread, dict) else 0
        except Exception:  # noqa: BLE001
            got["messages_unread"] = 0
        try:  # nor the usage-policy incidents' (deploy/supabase/migrations/20261218090000_policy_incidents.sql)
            inc = rpc("bird_incident", {"op": "count", "args": {}})
            inc = inc if isinstance(inc, dict) else {}
            got["incidents_open"] = int(inc.get("open") or 0)
            got["incidents_open_grave"] = int(inc.get("open_grave") or 0)
        except Exception:  # noqa: BLE001
            got["incidents_open"] = got["incidents_open_grave"] = 0
        return {"counts": got, "day": today(), "accounts": accounts.enabled}

    @app.get("/api/admin/services", include_in_schema=False)
    def admin_services(request: Request) -> dict:
        """« Services appelés »: the outside services and the tools, last 7 or 30 days (birds/web/outbound_stats.py):
        calls, errors, p50 / p95, cost class. This instance's counts are sent first. Counters only, no URL."""
        gate(request)
        from . import outbound_stats

        try:
            days = 30 if int(request.query_params.get("days") or 7) >= 30 else 7
        except ValueError:
            days = 7
        if adm.db is not None:
            outbound_stats.flush(lambda n, a: adm.db.rpc(n, a, timeout=RPC_TIMEOUT_S), today(), force=True)
        try:
            got = rpc("bird_admin_outbound", {"today": today(), "days": days})
        except Exception:  # noqa: BLE001 - a function not deployed yet (0008) or a database away: said, not failed
            got = None
        from birds.harness.tools import search_spend

        search_spend.refresh()  # the month's licensed searches of every instance, against BIRD_*_MONTHLY_CAP
        return {"days": days, "day": today(), **outbound_stats.summary(got), "budgets": search_spend.snapshot()}

    @app.get("/api/admin/users", include_in_schema=False)
    def admin_users(request: Request) -> dict:
        gate(request)
        page, off = page_of(request)
        got = rpc("bird_admin_users", {"q": query_of(request), "lim": PAGE, "off": off, "today": today()})
        people = listing(got, page)
        people["subscriptions"] = catalogue.attach(people["rows"])
        if s.monthly_tracking or s.cloud_metering:
            members = {row["id"]: row["plan_id"] for row in people["rows"] if row.get("plan_id")}
            balances = cloud_pricing.admin_balances(rpc, members)
            for row in people["rows"]:
                row["credits"] = balances.get(row.get("id"))
        return people

    @app.get("/api/admin/requests", include_in_schema=False)
    def admin_requests(request: Request) -> dict:
        gate(request)
        kind = request.query_params.get("kind") or "beta"
        if kind not in ("beta", "api"):
            raise api_error(400, "bad_kind", "kind is beta or api")
        page, off = page_of(request)
        return listing(rpc("bird_admin_requests", {"kind": kind, "lim": PAGE, "off": off}), page)

    @app.get("/api/admin/keys", include_in_schema=False)
    def admin_keys(request: Request) -> dict:
        gate(request)
        page, off = page_of(request)
        return listing(rpc("bird_admin_keys", {"q": query_of(request), "lim": PAGE, "off": off}), page)

    @app.get("/api/admin/webinar", include_in_schema=False)
    def admin_webinar(request: Request) -> dict:
        gate(request)
        page, off = page_of(request)
        return listing(rpc("bird_admin_webinar", {"q": query_of(request), "lim": PAGE, "off": off}), page)

    @app.get("/api/admin/webinar.csv", include_in_schema=False)
    def admin_webinar_csv(request: Request) -> Response:
        p = gate(request)
        cols = ("webinar", "email", "name", "organisation", "lang", "consent_at", "created_at")
        buf = io.StringIO()
        w = csv.writer(buf, lineterminator="\r\n")
        w.writerow(cols)
        off, n = 0, 0
        while off < EXPORT_MAX:
            got = rpc("bird_admin_webinar", {"q": None, "lim": 5000, "off": off}, timeout=15.0)
            rows = got.get("rows") if isinstance(got, dict) and isinstance(got.get("rows"), list) else []
            for row in rows:
                w.writerow([csv_cell(row.get(c)) for c in cols])
            n += len(rows)
            if len(rows) < 5000:
                break
            off += 5000
        audit("webinar_export", p["via"], True, rows=n)
        name = f"bird-webinaire-{today()}.csv"
        return Response("﻿" + buf.getvalue(), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{name}"'})  # fmt: skip

    @app.get("/api/admin/messages", include_in_schema=False)
    def admin_messages(request: Request) -> dict:
        """Messages and reminders, newest first. Only explicit, current opt-ins belong in the newsletter view."""
        gate(request)
        page, off = page_of(request)
        unread = request.query_params.get("unread") == "1"
        kind = request.query_params.get("kind", "all")
        if kind not in ("all", "message", "reminder", "newsletter") or len(request.query_params.getlist("kind")) > 1:
            raise api_error(422, "bad_kind", "unknown message filter")
        args = {"lim": PAGE, "off": off, "unread": unread, "kind": kind}
        try:
            got = rpc("bird_contact_inbox", {"op": "list", "args": args})
        except Exception:  # noqa: BLE001 - inbox not deployed yet or the database away: said, not failed
            return {"available": False, "rows": [], "total": 0, "unread": 0, "page": page, "size": PAGE}
        out = listing(got, page)
        out["available"] = True
        out["unread"] = got.get("unread") if isinstance(got, dict) and isinstance(got.get("unread"), int) else 0
        keep = ("id", "created_at", "lang", "name", "email", "message", "read_at", "mailed_at")
        rows = []
        for r in out["rows"]:
            if not isinstance(r, dict):
                continue
            # Older versions of the RPC ignore the filter. Never infer consent from free text or an address.
            reminder = r.get("kind") == "reminder"
            row_kind = "reminder" if reminder else "message"
            consent = r.get("newsletter_at") if r.get("kind") == row_kind and r.get("email") else None
            if not isinstance(consent, str):
                consent = None
            if (kind == "newsletter" and not consent) or kind not in ("all", "newsletter", row_kind):
                # The unfiltered count is not a subscriber count either.
                return {"available": False, "rows": [], "total": 0, "unread": 0, "page": page, "size": PAGE}
            rows.append({**{k: r.get(k) for k in keep}, "kind": row_kind, "newsletter_at": consent,
                         "contacted_at": r.get("contacted_at") if reminder else None})
        out["rows"] = rows
        return out

    def message_update(request: Request, mid: str, op: str, action: str, **fields: bool) -> dict:
        p = gate(request, write=True)
        mid = uid_of(mid)
        function = "bird_contact" if op == "read" else "bird_contact_inbox"
        got = rpc(function, {"op": op, "args": {"id": mid, **fields}})
        ok = isinstance(got, dict) and got.get("ok") is True
        audit(action, p["via"], ok)
        if not ok:
            raise api_error(404, "not_found", "no such message")
        return {"ok": True}

    @app.post("/api/admin/messages/{mid}/read", include_in_schema=False)
    def admin_message_read(mid: str, body: ReadBody, request: Request) -> dict:
        action = "message_read" if body.read else "message_unread"
        return {**message_update(request, mid, "read", action, read=body.read), "read": body.read}

    @app.post("/api/admin/messages/{mid}/contacted", include_in_schema=False)
    def admin_message_contacted(mid: str, body: ContactedBody, request: Request) -> dict:
        action = "message_contacted" if body.contacted else "message_pending"
        return message_update(request, mid, "contacted", action, contacted=body.contacted)

    @app.post("/api/admin/messages/{mid}/unsubscribe", include_in_schema=False)
    def admin_message_unsubscribe(mid: str, body: UnsubscribeBody, request: Request) -> dict:
        return message_update(request, mid, "unsubscribe", "message_unsubscribe")

    # --- usage-policy incidents (birds/web/policy_turn.py, docs/ADMIN.md « Incidents »): what happened, where and
    # who in closed words, never the request; a severe incident's sealed excerpt opens on an explicit, audited click
    @app.get("/api/admin/incidents", include_in_schema=False)
    def admin_incidents(request: Request) -> dict:
        gate(request)
        page, off = page_of(request)
        status = request.query_params.get("status", "open")
        if status not in ("all", *INCIDENT_WORDS["status"]) or len(request.query_params.getlist("status")) > 1:
            raise api_error(422, "bad_status", "unknown incident filter")
        args = {"lim": PAGE, "off": off, **({} if status == "all" else {"status": status})}
        empty = {"available": False, "rows": [], "total": 0, "open": 0, "open_grave": 0, "page": page, "size": PAGE}
        try:
            got = rpc("bird_incident", {"op": "list", "args": args})
        except Exception:  # noqa: BLE001 - the migration not applied yet or the database away: said, not failed
            return empty
        if not isinstance(got, dict) or got.get("available") is not True:
            return empty
        out = listing(got, page)
        out["rows"] = [row for row in map(incident_row, out["rows"]) if row is not None]
        for key in ("open", "open_grave"):
            out[key] = got[key] if type(got.get(key)) is int and got[key] >= 0 else 0
        out["excerpts"] = getattr(app.state, "incident_ring", None) is not None  # this server can open them
        return out

    @app.post("/api/admin/incidents/{iid}/review", include_in_schema=False)
    def admin_incident_review(iid: str, body: IncidentReviewBody, request: Request) -> dict:
        p = gate(request, write=True)
        iid = uid_of(iid)
        if body.status not in INCIDENT_WORDS["status"]:
            raise api_error(422, "bad_status", "unknown incident status")
        got = rpc("bird_incident", {"op": "review", "args": {"id": iid, "status": body.status}})
        ok = isinstance(got, dict) and got.get("ok") is True
        audit("incident_review", p["via"], ok, iid, status=body.status)
        if not ok:
            raise api_error(404, "not_found", "no such incident")
        return {"ok": True, "status": body.status}

    @app.post("/api/admin/incidents/{iid}/excerpt", include_in_schema=False)
    def admin_incident_excerpt(iid: str, request: Request) -> dict:
        """The sealed excerpt of a severe incident, opened by this server for the console, once per click; every
        opening is in the audit log (who, never the text)."""
        p = gate(request, write=True)
        iid = uid_of(iid)
        ring = getattr(app.state, "incident_ring", None)
        if ring is None:
            raise api_error(503, "no_key", "this server has no key to open the excerpts (BIRD_DATA_KEY)")
        got = rpc("bird_incident", {"op": "excerpt", "args": {"id": iid}})
        text = None
        if isinstance(got, dict) and got.get("ok") is True:
            try:
                uid = str(got.get("user_id") or "").lower()
                blob = base64.b64decode(str(got.get("excerpt") or ""), validate=True)
                opened = crypto.open_(ring, str(got.get("key_id") or ""), blob,
                                      uid=uid if _UUID.fullmatch(uid) else "anon", kind="incident", rid=iid)
                text = opened.get("text") if isinstance(opened, dict) else None
            except Exception:  # noqa: BLE001 - another key, a damaged blob: said, never a stack
                text = None
        ok = isinstance(text, str)
        audit("incident_excerpt", p["via"], ok, iid)
        if not ok:
            raise api_error(404, "not_found", "no readable excerpt for this incident")
        return {"ok": True, "text": text[:400]}

    # --- writes
    def email_of(uid: str) -> str:
        got = rpc("bird_admin_email", {"uid": uid})
        email = clean_email(got if isinstance(got, str) else None)
        if email is None:
            raise api_error(404, "not_found", "no such account")
        return email

    @app.post("/api/admin/users/{uid}/tier", include_in_schema=False)
    def admin_tier(uid: str, body: TierBody, request: Request) -> dict:
        p = gate(request, write=True)
        uid = uid_of(uid)
        if body.tier not in ("free", "pro"):
            raise api_error(422, "bad_tier", "tier is free or pro")
        got = rpc("bird_admin_set_tier", {"uid": uid, "t": body.tier})
        ok = isinstance(got, dict) and got.get("ok") is True
        audit("tier", p["via"], ok, uid, tier=body.tier)
        if not ok:
            raise api_error(404, "not_found", "no such account")
        accounts.forget_member(uid)  # this instance at once; the others within their 2-minute check
        return {"ok": True, "tier": body.tier}

    @app.post("/api/admin/users/{uid}/delete", include_in_schema=False)
    def admin_delete(uid: str, body: DeleteBody, request: Request) -> dict:
        p = gate(request, write=True)
        uid = uid_of(uid)
        email = email_of(uid)
        if clean_email(body.email) != email:
            audit("delete", p["via"], False, uid)
            raise api_error(400, "confirm", "type the account's address to confirm")
        ok = accounts.delete(Member(uid, email))  # the self-deletion path: bird_forget, then the Auth admin API
        audit("delete", p["via"], ok, uid)
        if not ok:
            raise api_error(503, "unavailable", "Supabase did not delete the account, try again shortly")
        local = getattr(app.state, "local_beta", None)
        if local is not None:
            local.forget(uid)
        return {"ok": True}

    @app.post("/api/admin/beta", include_in_schema=False)
    def admin_beta(body: GrantBody, request: Request) -> dict:
        """Bird local's closed beta, by address (the person may not have an account yet)."""
        p = gate(request, write=True)
        email = clean_email(body.email)
        if email is None:
            raise api_error(422, "invalid_email", "this does not look like an email address")
        if body.grant:
            note = re.sub(r"[\x00-\x1f\x7f]+", " ", body.note or "").strip()[:200] or None
            rpc("bird_beta_grant", {"addr": email, "why": note})
        else:
            rpc("bird_beta_revoke", {"addr": email})
        audit("beta_grant" if body.grant else "beta_revoke", p["via"], True, email)
        local = getattr(app.state, "local_beta", None)
        if local is not None:
            local.forget()  # the status cache of this instance; the others within a minute
        return {"ok": True, "email": email, "beta": body.grant}

    @app.post("/api/admin/requests/{kind}/{uid}", include_in_schema=False)
    def admin_decide(kind: str, uid: str, body: DecisionBody, request: Request) -> dict:
        p = gate(request, write=True)
        uid = uid_of(uid)
        if kind not in ("beta", "api") or body.decision not in ("approve", "refuse"):
            raise api_error(400, "bad_request", "kind is beta or api, decision approve or refuse")
        if body.decision == "refuse":
            dropped = rpc("bird_admin_request_drop", {"kind": kind, "uid": uid})
            audit(f"{kind}_refuse", p["via"], dropped is True, uid)
            if dropped is not True:
                raise api_error(404, "not_found", "no such request")
            return {"ok": True, "decision": "refuse"}
        email = email_of(uid)
        if kind == "beta":
            rpc("bird_beta_grant", {"addr": email, "why": "console"})
            local = getattr(app.state, "local_beta", None)
            if local is not None:
                local.forget(uid)
        else:
            rpc("bird_api_beta_grant", {"addr": email, "why": "console"})
        audit(f"{kind}_approve", p["via"], True, uid)
        return {"ok": True, "decision": "approve"}

    @app.post("/api/admin/api-access", include_in_schema=False)
    def admin_api_access(body: GrantBody, request: Request) -> dict:
        """The API beta, by address: grant, or revoke (which revokes the person's keys too)."""
        p = gate(request, write=True)
        email = clean_email(body.email)
        if email is None:
            raise api_error(422, "invalid_email", "this does not look like an email address")
        if body.grant:
            rpc("bird_api_beta_grant", {"addr": email, "why": "console"})
        else:
            rpc("bird_api_beta_revoke", {"addr": email})
            api = getattr(app.state, "api", None)
            if api is not None:
                api.checker.forget_all()  # this instance at once; the others within the key check's minute
        audit("api_grant" if body.grant else "api_revoke", p["via"], True, email)
        return {"ok": True, "email": email, "api": body.grant}

    @app.post("/api/admin/keys/{key_id}/revoke", include_in_schema=False)
    def admin_key_revoke(key_id: str, request: Request) -> dict:
        p = gate(request, write=True)
        key_id = uid_of(key_id)
        got = rpc("bird_admin_key_revoke", {"key_id": key_id})
        ok = isinstance(got, dict) and got.get("ok") is True
        audit("key_revoke", p["via"], ok, key_id)
        if not ok:
            raise api_error(404, "not_found", "no such key")
        api = getattr(app.state, "api", None)
        owner = got.get("owner")
        if api is not None and isinstance(owner, str):
            api.checker.forget_owner(owner)
        return {"ok": True}

    # --- the caches (docs/CACHES.md): what each kind keeps and for how long, and « Vider le cache »
    @app.get("/api/admin/caches", include_in_schema=False)
    def admin_caches(request: Request) -> dict:
        gate(request)
        return caches_view(lang="en" if request.query_params.get("lang") == "en" else "fr")

    @app.post("/api/admin/caches/purge", include_in_schema=False)
    def admin_cache_purge(body: PurgeBody, request: Request) -> dict:
        from birds.harness import cachepolicy

        p = gate(request, write=True)
        kind = body.kind.strip().lower()
        if kind != "all" and kind not in cachepolicy.PURGEABLE:
            raise api_error(404, "not_found", "no such cache")
        if body.confirm.strip().lower() != kind:
            raise api_error(400, "confirm", "confirm with the same cache name")
        try:
            got = cachepolicy.EPOCHS.purge(list(cachepolicy.PURGEABLE) if kind == "all" else [kind])
        except cachepolicy.StoreUnavailable:
            # never « vidé » when the other instances and the shared store were not reached: the owner retries
            audit("cache_purge", p["via"], False, kind=kind)
            raise api_error(503, "cache_store", "the shared cache store did not answer, try again in a minute") from None
        local = sum(v["local"] for v in got.values())
        shared_vals = [v["shared"] for v in got.values() if v["shared"] is not None]
        shared = sum(shared_vals) if shared_vals else None
        audit("cache_purge", p["via"], True, kind=kind, local=local, **({"shared": shared} if shared is not None else {}))
        return {"ok": True, "kind": kind, "local": local, "shared": shared,
                "shared_store": cachepolicy.EPOCHS.runner is not None, "check_s": int(cachepolicy.EPOCHS.check_s),
                "kinds": got}  # fmt: skip

    # --- the hosted models switched on (docs/MODELS.md « Activer les modèles », birds/web/model_switch.py)
    def provider_prices():
        if db is None or app.state.monthly_policy() != "check":
            return {}
        return {"provider_pricing": cloud_pricing.provider_pricing(rpc)}

    @app.get("/api/admin/models", include_in_schema=False)
    def admin_models(request: Request) -> dict:
        from .model_switch import SwitchUnavailable

        gate(request)
        try:
            app.state.hosted.switch.enabled(fresh=True)
        except SwitchUnavailable:
            raise api_error(503, "unavailable", "model settings unavailable") from None
        return {**models_view(app.state.hosted), **provider_prices()}

    @app.post("/api/admin/models", include_in_schema=False)
    def admin_models_set(body: ModelsBody, request: Request) -> dict:
        from birds.harness import models

        from .model_switch import SwitchConflict, SwitchUnavailable

        p = gate(request, write=True)
        asked = {str(k).strip().lower() for k in body.enabled}
        hosted = app.state.hosted
        hidden = frozenset(k for k in models.EXPLICIT_KEYS if hosted.backend(k) is None)
        if any(k not in models.REGISTRY or k in hidden for k in asked):
            raise api_error(404, "not_found", "no such model")
        # Two technical keys, one Bird35B provider. Keep old snapshots readable and
        # require an explicit choice on save rather than inferring a route from uptime.
        if models.BIRD_35B.key in asked and models.BIRD_35B_FACTORY.key in asked:
            raise api_error(422, "model_provider", "Choose a single Bird35B provider.")
        price_info = provider_prices()
        if any(price_info.get("provider_pricing", {}).get(key) in ("missing", "disabled") for key in asked):
            audit("models", p["via"], False)
            raise api_error(422, "missing_provider_rate", "Publish a rate for the selected Bird35B provider first.")
        try:
            got = hosted.switch.set(asked, previous=body.previous, hidden=hidden)
        except SwitchConflict:
            audit("models", p["via"], False)
            raise api_error(409, "conflict", "model settings changed") from None
        except SwitchUnavailable:
            audit("models", p["via"], False)
            raise api_error(503, "unavailable", "the database did not answer, try again shortly") from None
        audit("models", p["via"], True, on=len(got), **{k: k in got for k in models.REGISTRY})
        return {"ok": True, **models_view(hosted), **price_info}

    return adm


def models_view(hosted) -> dict:
    """The console's « Modèles »: each model of the registry, whether this deployment has its endpoint, whether it is
    switched on, and its state as the page sees it (a model switched off is never probed)."""
    from birds.harness import models

    from . import model_switch

    rows = []
    enabled = hosted.switch.enabled()  # one snapshot, including preferences for unconfigured models
    for key, m in models.REGISTRY.items():
        configured = hosted.backend(key) is not None
        if key in models.EXPLICIT_KEYS and not configured:
            continue
        on = enabled is None or key in enabled
        # Never wake an endpoint to display settings or acknowledge a saved choice.
        reason = hosted.why_not(key, cached=True) if configured else "not_configured"
        rows.append({"id": key, "label": m.label, "description": dict(m.description), "configured": configured,
                     "fallback_only": False,  # retained for older consoles
                     "enabled": on, "available": reason is None, "reason": reason,
                     "priority": models.PRIORITY.index(key) if key in models.PRIORITY else len(models.PRIORITY)})  # fmt: skip
    rows.sort(key=lambda r: r["priority"])
    return {"models": rows, "all_off": hosted.all_off(), "shared": hosted.switch.shared,
            "env": hosted.switch.env is not None, "check_s": int(model_switch.TTL_S)}  # fmt: skip


def local_counts() -> dict[str, int]:
    """Live entries in this instance's memory, per kind: geo.POLICY, the search results, the deck pictures."""
    from birds.harness import geo, office_media
    from birds.harness.tools import search_budget

    out: dict[str, int] = {}
    for part in (geo.POLICY.count_kinds(), search_budget.CACHE.count_kinds()):
        for k, n in part.items():
            out[k] = out.get(k, 0) + n
    out["images"] = out.get("images", 0) + len(office_media._JSON._data) + len(office_media._IMAGES._data)
    return out


def caches_view(lang: str = "fr") -> dict:
    """Every kind of cache: its life (and whether ``BIRD_CACHE_TTL_<KIND>`` overrides it), its freshness rule, the
    provider terms that limit it, how many entries this instance holds and how many were written to the shared
    store since the last purge. Counters only: never a key, a query or a value."""
    from birds.harness import cachepolicy

    here = local_counts()
    shared = cachepolicy.EPOCHS.counts()
    rows = []
    for name, k in cachepolicy.KINDS.items():
        rows.append({
            "kind": name, "label": k.en if lang == "en" else k.fr,
            "sources": cachepolicy.EN[name][0] if lang == "en" else k.sources,
            "terms": cachepolicy.EN[name][1] if lang == "en" else k.terms,
            "life": cachepolicy.describe(name, lang), "env": "BIRD_CACHE_TTL_" + name.upper(),
            "override": cachepolicy.override(name) is not None,
            "fresh": "bypass" if k.fresh_age == 0 else ("capped" if k.fresh_age else "none"),
            "fresh_age": k.fresh_age, "purge": k.purge, "local": here.get(name, 0), "shared": shared.get(name),
        })  # fmt: skip
    return {"kinds": rows, "shared_store": cachepolicy.EPOCHS.runner is not None,
            "check_s": int(cachepolicy.EPOCHS.check_s)}  # fmt: skip
