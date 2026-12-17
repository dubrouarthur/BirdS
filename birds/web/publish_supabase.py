"""The person's own Supabase account, for the data of an app they publish (docs/PUBLISH.md § Garder les données).

Bird holds no database for anyone's app: the person authorises Bird's Supabase « OAuth app » (OAuth 2.0 with PKCE, in
a tab they open), Supabase returns a code, this server exchanges it and keeps one **sealed** record
(``studio/seal.py``, bound to the account and to ``https://api.supabase.com``) holding the access token, the refresh
token and the time the first one ends. Nothing of it reaches the browser, the model or a log.

``BIRD_SUPABASE_OAUTH_CLIENT_ID`` / ``BIRD_SUPABASE_OAUTH_CLIENT_SECRET`` are this OAuth app. They have nothing to do
with ``BIRD_SUPABASE_URL`` / ``BIRD_SUPABASE_SECRET_KEY`` (Bird's own database), which this module never reads.

Every call goes through the egress guard to one exact host, ``api.supabase.com`` (the Management API). Bird never
contacts the person's project itself (``<ref>.supabase.co``): only their published app does, from its own domain.

The request and response shapes come from Supabase's published OpenAPI document (https://api.supabase.com/api/v1-json)
and its guide « Build a Supabase OAuth integration »; each function names what it relies on. None of them was
exercised against the real service from this repository (docs/PUBLISH.md § Supabase : confirmé / à vérifier).
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import re
import secrets as pysecrets
import time
from urllib.parse import quote, urlencode

from . import publish_data as pdata
from . import publish_vercel as pv

API_HOST = "api.supabase.com"
API = "https://" + API_HOST
RECORD_ID = "publish-supabase"  # the account's sealed record (chat_store.PUBLISH_IDS); never an MCP connector
RECORD_URL = API
POLL_S = 3.0
READY_WAIT_S = 300.0  # a new project is « COMING_UP » for a while (Supabase gives no bound)
EARLY_S = 90  # an access token is renewed this long before it ends
_TOKEN = re.compile(r"^[A-Za-z0-9_.~+/=-]{16,4096}$")
_SLUG = re.compile(r"^[A-Za-z0-9_-]{1,80}$")  # an organization slug (OpenAPI: ^[\w-]+$)
_REGION = re.compile(r"^[a-z0-9-]{2,24}$")
_REF = re.compile(r"^[a-z]{20}$")
_LOG = logging.getLogger("birds.publish")


def _pause(seconds: float) -> None:
    time.sleep(seconds)


class SupabaseError(Exception):
    """A failure with a code for the page; never Supabase's raw text."""

    def __init__(self, code: str, status: int = 0):
        super().__init__(code)
        self.code, self.status = code, status


def settings() -> dict | None:
    """The OAuth app's client id and secret, or None: the data step then does not exist anywhere."""
    from . import vault

    cid, sec = vault.setting("BIRD_SUPABASE_OAUTH_CLIENT_ID"), vault.setting("BIRD_SUPABASE_OAUTH_CLIENT_SECRET")
    if not cid or not sec:
        return None
    return {"id": cid.strip(), "secret": sec.strip()}


def enabled() -> bool:
    return settings() is not None


def pkce() -> tuple[str, str]:
    """(verifier, challenge): a random verifier and its SHA-256, base64url without padding (RFC 7636, ``S256``)."""
    verifier = pysecrets.token_urlsafe(48)
    return verifier, challenge_of(verifier)


def challenge_of(verifier: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()


def authorize_url(cfg: dict, redirect: str, state: str, challenge: str) -> str:
    """Where « Connecter Supabase » sends the new tab (a top-level navigation, never a fetch from the page).
    Doc: GET /v1/oauth/authorize (``client_id``, ``redirect_uri``, ``response_type=code``, ``state``,
    ``code_challenge``, ``code_challenge_method=S256``). The scopes are set on the OAuth app, not here."""
    return API + "/v1/oauth/authorize?" + urlencode({
        "client_id": cfg["id"], "redirect_uri": redirect, "response_type": "code", "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256"})  # fmt: skip


def _request(http, egress, method: str, path: str, **kw) -> tuple[int, bytes]:
    try:
        status, body, _ = pv._request(http, egress, method, API + path, {API_HOST}, **kw)
    except pv.VercelError as e:  # the shared guarded request: egress refused, or the network
        raise SupabaseError("egress" if e.code == "egress" else "unreachable") from None
    return status, body


def _tokens(cfg: dict, form: dict, http, egress) -> dict:
    """POST /v1/oauth/token (form-encoded; the client id and secret as HTTP Basic, as the guide asks):
    {"access_token", "refresh_token", "expires_in"}."""
    basic = base64.b64encode(f"{cfg['id']}:{cfg['secret']}".encode()).decode()
    status, body = _request(http, egress, "POST", "/v1/oauth/token", data=form,
                            headers={"Content-Type": "application/x-www-form-urlencoded",
                                     "Authorization": "Basic " + basic})  # fmt: skip
    if status == 429:
        raise SupabaseError("rate", status)
    if status >= 500:
        raise SupabaseError("unreachable", status)
    got = pv._json(body)
    access, refresh, ttl = got.get("access_token"), got.get("refresh_token"), got.get("expires_in")
    if status not in (200, 201) or got.get("error"):
        # for the operator: which grant was refused and the status; never a code, a verifier, a secret or a token
        _LOG.warning("publish: Supabase token endpoint refused grant=%s: %s", form.get("grant_type"), status)
        raise SupabaseError("exchange", status)
    if not isinstance(access, str) or not _TOKEN.match(access) or not isinstance(refresh, str) or not _TOKEN.match(refresh):
        raise SupabaseError("exchange", status)
    ttl = ttl if isinstance(ttl, int) and not isinstance(ttl, bool) and 0 < ttl <= 86_400 * 30 else 600
    return {"access_token": access, "refresh_token": refresh, "expires_in": ttl}


def exchange(cfg: dict, code: str, verifier: str, redirect: str, http, egress) -> dict:
    """The authorisation code for the tokens (``grant_type=authorization_code`` with ``code_verifier``)."""
    return _tokens(cfg, {"grant_type": "authorization_code", "code": code, "redirect_uri": redirect,
                         "code_verifier": verifier}, http, egress)  # fmt: skip


def refresh(cfg: dict, refresh_token: str, http, egress) -> dict:
    """A new access token (``grant_type=refresh_token``). A refusal means the person removed Bird's access (or the
    refresh token was already used): « lost », the person connects again."""
    try:
        return _tokens(cfg, {"grant_type": "refresh_token", "refresh_token": refresh_token}, http, egress)
    except SupabaseError as e:
        if e.code == "exchange":
            raise SupabaseError("lost", 401) from None
        raise


def revoke(cfg: dict, refresh_token: str, http, egress) -> bool:
    """« Déconnecter »: Bird's access is removed at Supabase too (best effort). Doc: POST /v1/oauth/revoke, a JSON
    body ``{client_id, client_secret, refresh_token}``, 204."""
    try:
        status, _ = _request(http, egress, "POST", "/v1/oauth/revoke", headers={"Content-Type": "application/json"},
                             content=json.dumps({"client_id": cfg["id"], "client_secret": cfg["secret"],
                                                 "refresh_token": refresh_token}).encode())  # fmt: skip
    except SupabaseError:
        return False
    return status in (200, 204)


def pack(got: dict, now: float | None = None) -> str:
    """What is sealed: the access token, the refresh token, when the first one ends."""
    end = int((time.time() if now is None else now) + got["expires_in"])
    return json.dumps({"a": got["access_token"], "r": got["refresh_token"], "e": end}, separators=(",", ":"))


def unpack(raw: str) -> dict:
    try:
        rec = json.loads(raw)
    except ValueError:
        raise SupabaseError("lost", 401) from None
    if not isinstance(rec, dict) or not all(isinstance(rec.get(k), str) and _TOKEN.match(rec[k]) for k in ("a", "r")) \
            or not isinstance(rec.get("e"), int):  # fmt: skip
        raise SupabaseError("lost", 401)
    return rec


def stale(rec: dict, now: float | None = None) -> bool:
    return rec["e"] - EARLY_S <= (time.time() if now is None else now)


def db_password() -> str:
    """The database password of a project Bird creates: random, made here, sent once to Supabase and kept nowhere
    (Bird runs its SQL through the Management API; the person sets their own in Supabase if they want one)."""
    return pysecrets.token_urlsafe(32)


class Supabase:
    """The Management API calls of one operation, with one access token."""

    def __init__(self, token: str, http, egress):
        self._auth = {"Authorization": "Bearer " + token}
        self.http, self.egress = http, egress

    def close(self) -> None:
        try:
            self.http.close()
        except Exception:  # noqa: BLE001
            pass

    def _call(self, method: str, path: str, *, body=None, ok=(200,), query=None, timeout=30.0, sql: bool = False):
        headers = dict(self._auth)
        content = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            content = json.dumps(body, separators=(",", ":")).encode()
        url = path + ("?" + urlencode(query) if query else "")
        status, raw = _request(self.http, self.egress, method, url, headers=headers, content=content, timeout=timeout,
                               max_bytes=2_000_000)  # fmt: skip
        if status in ok:
            try:
                return json.loads(raw or b"null")
            except ValueError:
                return None
        # for the operator: the status and the route (the project's ref is not written); never a body, never a key
        _LOG.warning("publish: Supabase refused %s %s: %s", method, re.sub(r"/[a-z]{20}(?=/|$)", "/…", path)[:60], status)
        if status == 401:
            raise SupabaseError("lost", status)
        if status == 403:
            raise SupabaseError("forbidden", status)
        if status == 402:
            raise SupabaseError("plan", status)
        if status == 404:
            raise SupabaseError("gone", status)
        if status == 429:
            raise SupabaseError("rate", status)
        if sql:
            raise SupabaseError("sql", status)  # the database refused the statement (4xx or the documented 500)
        raise SupabaseError("refused" if status < 500 else "unreachable", status)

    # -- what the person has

    def organizations(self) -> list[dict]:
        """Doc: GET /v1/organizations → [{slug, name}] (scope ``organizations:read``)."""
        got = self._call("GET", "/v1/organizations")
        return [{"slug": o["slug"], "name": _name(o.get("name")) or o["slug"]} for o in got if isinstance(o, dict)
                and isinstance(o.get("slug"), str) and _SLUG.match(o["slug"])][:50] if isinstance(got, list) else []  # fmt: skip

    def projects(self) -> list[dict]:
        """Doc: GET /v1/projects → [{ref, organization_slug, name, region, status}] (scope ``projects:read``)."""
        got = self._call("GET", "/v1/projects")
        return [p for p in (_project(x) for x in got) if p][:200] if isinstance(got, list) else []

    def project(self, ref: str) -> dict:
        """Doc: GET /v1/projects/{ref}. ``gone`` when it is not the person's (or no longer exists)."""
        got = _project(self._call("GET", f"/v1/projects/{quote(ref, safe='')}"))
        if got is None or got["ref"] != ref:
            raise SupabaseError("gone", 404)
        return got

    def regions(self, org: str) -> dict:
        """Where a new project may live: {"regions": [{code, name}], "suggested": code}. Doc: GET
        /v1/projects/available-regions?organization_slug= (beta) → ``all.smartGroup`` and
        ``recommendations.smartGroup``; the codes are « not a stable API », so they are read, never hard-coded."""
        got = self._call("GET", "/v1/projects/available-regions", query={"organization_slug": org})
        got = got if isinstance(got, dict) else {}
        groups = (got.get("all") or {}).get("smartGroup") if isinstance(got.get("all"), dict) else None
        regions = [{"code": g["code"], "name": _name(g.get("name")) or g["code"]} for g in groups or []
                   if isinstance(g, dict) and isinstance(g.get("code"), str) and _REGION.match(g["code"])][:12]  # fmt: skip
        rec = got.get("recommendations") if isinstance(got.get("recommendations"), dict) else {}
        hint = (rec.get("smartGroup") or {}).get("code") if isinstance(rec.get("smartGroup"), dict) else None
        return {"regions": regions, "suggested": hint if any(r["code"] == hint for r in regions) else ""}

    def create_project(self, name: str, org: str, region: str, db_pass: str) -> dict:
        """Doc: POST /v1/projects (scope ``projects:write``): ``name``, ``organization_slug``, ``db_pass``,
        ``region_selection: {type: "smartGroup", code}``; 201 with the project (``ref``, ``status``). The smallest
        instance (no ``desired_instance_size``). 402: the organization's plan does not allow one more."""
        got = _project(self._call("POST", "/v1/projects", ok=(200, 201), timeout=60.0, body={
            "name": name, "organization_slug": org, "db_pass": db_pass,
            "region_selection": {"type": "smartGroup", "code": region}}))  # fmt: skip
        if got is None:
            raise SupabaseError("refused")
        return got

    def wait_ready(self, ref: str, *, limit: float = READY_WAIT_S) -> dict:
        """Until the project answers ``ACTIVE_HEALTHY`` (doc: the ``status`` enum of GET /v1/projects/{ref})."""
        end = time.monotonic() + limit
        while True:
            p = self.project(ref)
            if p["status"] == "ACTIVE_HEALTHY":
                return p
            if p["status"] in ("INIT_FAILED", "REMOVED", "INACTIVE", "GOING_DOWN", "PAUSING", "PAUSE_FAILED", "RESTORE_FAILED"):
                raise SupabaseError("paused")
            if time.monotonic() >= end:
                raise SupabaseError("slow")
            _pause(POLL_S)

    # -- the project's keys and its database

    def keys(self, ref: str, *, reveal: bool = False) -> list:
        """Doc: GET /v1/projects/{ref}/api-keys (scope ``secrets:read``) → [{type, name, api_key}]. Asked first
        without ``reveal``: the documentation says ``reveal=true`` is what shows the secret keys' values, so a
        publishable key read that way means Bird never even receives a secret one. Whether the publishable value
        comes without ``reveal`` is not stated: only then is ``reveal=true`` asked (``public_key``). The caller keeps
        the publishable one only (``publish_data.public_key``)."""
        got = self._call("GET", f"/v1/projects/{quote(ref, safe='')}/api-keys", query={"reveal": "true"} if reveal else None)
        return got if isinstance(got, list) else []

    def public_key(self, ref: str) -> str | None:
        """The key the published app may hold: read without ``reveal`` when Supabase gives it so, else with it."""
        return pdata.public_key(self.keys(ref)) or pdata.public_key(self.keys(ref, reveal=True))

    def query(self, ref: str, sql: str, *, read_only: bool = False) -> list:
        """Doc: POST /v1/projects/{ref}/database/query (beta, scope ``database:write``), body ``{query,
        read_only}``; 201 with the rows. ``sql`` is always text this server generated (``publish_data``)."""
        got = self._call("POST", f"/v1/projects/{quote(ref, safe='')}/database/query", ok=(200, 201), timeout=60.0,
                         body={"query": sql, "read_only": bool(read_only)}, sql=True)  # fmt: skip
        return got if isinstance(got, list) else []


def _name(raw) -> str:
    return re.sub(r"[^\w .@'-]", "", str(raw or ""))[:60].strip()


def _project(got) -> dict | None:
    if not isinstance(got, dict) or not isinstance(got.get("ref"), str) or not _REF.match(got["ref"]):
        return None
    org = got.get("organization_slug")
    return {"ref": got["ref"], "name": _name(got.get("name")) or got["ref"], "org": org if isinstance(org, str) and _SLUG.match(org) else "",
            "region": _name(got.get("region"))[:24], "status": str(got.get("status") or "UNKNOWN").upper()[:24]}  # fmt: skip


def valid_org(slug) -> bool:
    return isinstance(slug, str) and bool(_SLUG.match(slug))


def valid_region(code) -> bool:
    return isinstance(code, str) and bool(_REGION.match(code))
