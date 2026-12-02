"""« Bird API » in the app (the Réglages block and the console view, docs/API.md « Console »): the signed-in
person's API beta, keys, credits, usage, call log and the « Tester » playground.

Browser routes under ``/api/account/api``: the session cookie through the accounts adapter (birds/web/api_accounts.py)
and the app's same-origin guard, never a Bearer key. 404 when accounts or the API are not on this deployment. There
is no payment route and no credit route: credits are granted by the owner in the database. The call log and the
usage are metadata only (api_calls.py) and always the signed-in person's own: the owner id comes from the session,
never from the query.
"""

from __future__ import annotations

import asyncio
import json
import time
from typing import Literal

from fastapi import Request, Response
from pydantic import BaseModel, ConfigDict, Field

from . import api_accounts, api_calls, api_console, api_keys, api_pricing
from .wallet import BillingUnavailable


class AccessBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    use_case: str | None = Field(default=None, max_length=500)
    consent: bool = False
    lang: Literal["fr", "en"] = "fr"


class TryBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sample: Literal["chat", "extract", "ask"]
    confirm: bool = False
    lang: Literal["fr", "en"] = "fr"


class KeyBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: str | None = Field(default=None, max_length=60)
    mode: Literal["live", "test"] = "live"
    expires_in_days: Literal[30, 90, 365] | None = None


def _clean(text: str | None, limit: int) -> str | None:
    import re

    if not text:
        return None
    out = re.sub(r"\s+", " ", re.sub(r"[\x00-\x1f\x7f]+", " ", text)).strip()
    return out[:limit] or None


def mount(app, s, *, guard_request, api_error, limiter) -> None:
    from .server import RateLimiter

    reads = RateLimiter(120)  # the console's reads (usage, calls, ledger): per person and minute
    def who(request: Request) -> str:
        """The signed-in person's id, after the same-origin guard; 404 without accounts or API, 401 signed out."""
        if (request.headers.get("authorization") or "").lower().startswith("bearer "):
            raise api_error(400, "bearer_not_accepted", "API keys are for /api/v1/ only")
        guard_request(request)
        api = getattr(app.state, "api", None)
        if not s.api_enabled or api is None or api.key_store is None or not api_accounts.enabled(app):
            raise api_error(404, "not_found", "not found")
        uid = api_accounts.member_id(api_accounts.member(request))
        if not uid:
            raise api_error(401, "signed_out", "sign in to use this")
        return uid

    def unavailable():
        return api_error(503, "unavailable", "the API accounts are unavailable right now, try again shortly")

    @app.get("/api/account/api", include_in_schema=False)
    async def account_api(request: Request) -> dict:
        uid = who(request)
        api = app.state.api
        try:
            st = await asyncio.to_thread(api.key_store.status, uid)
        except BillingUnavailable:
            raise unavailable() from None
        beta = "enabled" if st.get("beta") else "requested" if st.get("requested") else "none"
        out: dict = {"beta": beta, "pricing": api_pricing.public(), "docs_url": "/a-propos/documents",
                     "openapi_url": "/a-propos/assets/bird-api-openapi.json",
                     "base_url": str(request.base_url).rstrip("/") + "/api/v1",
                     "examples": api_console.examples(),
                     "samples": {n: api.sample_estimate(n, "fr") for n in api_console.SAMPLES}
                     if hasattr(api, "sample_estimate") else {}}  # fmt: skip
        if beta == "enabled":
            try:
                w = await asyncio.to_thread(api.wallet.get, uid, 20) if api.wallet is not None else {"balance": 0,
                                                                                                    "ledger": []}  # fmt: skip
            except BillingUnavailable:
                raise unavailable() from None
            keys = list(st.get("keys") or [])
            spent = getattr(api.wallet, "_spent_today", None)  # the memory wallet (tests, a local server)
            for k in keys:
                if "spent_today" not in k and spent is not None:
                    k["spent_today"] = spent(uid, k.get("id"))
            out.update(balance=w["balance"], keys=keys,
                       ledger=[{k: x.get(k) for k in ("at", "delta", "reason", "key_prefix")} for x in w["ledger"]])  # fmt: skip
        return out

    async def member_with_api(request: Request) -> str:
        """The signed-in person, with the API beta open (403 beta_required otherwise)."""
        uid = who(request)
        try:
            st = await asyncio.to_thread(app.state.api.key_store.status, uid)
        except BillingUnavailable:
            raise unavailable() from None
        if not st.get("beta"):
            raise api_error(403, "beta_required", "the API beta is not open for this account yet")
        return uid

    def _uuid_or_none(value: str | None, name: str) -> str | None:
        import uuid

        if value in (None, ""):
            return None
        try:
            return str(uuid.UUID(value))
        except ValueError:
            raise api_error(422, "invalid_value", f"{name}: not a key id") from None

    def _route_or_none(value: str | None) -> str | None:
        if value in (None, ""):
            return None
        if value not in api_calls.ROUTES:
            raise api_error(422, "invalid_value", "route: unknown")
        return value

    def calls_log():
        log = getattr(app.state.api, "calls", None)
        if log is None:
            raise unavailable()
        return log

    @app.get("/api/account/api/usage", include_in_schema=False)
    async def account_api_usage(request: Request, days: int = 30, key: str | None = None,
                                route: str | None = None) -> dict:  # fmt: skip
        uid = await member_with_api(request)
        if not reads.allow(uid):
            raise api_error(429, "rate_limited", "too many requests, wait a minute")
        k, r = _uuid_or_none(key, "key"), _route_or_none(route)
        try:
            got = await asyncio.to_thread(calls_log().usage, uid, max(1, min(int(days), 90)), k, r)
        except BillingUnavailable:
            raise unavailable() from None
        return {"days": list(got.get("days") or []), "windows": dict(got.get("windows") or {}),
                "p50_ms": got.get("p50_ms"), "routes": list(got.get("routes") or []),
                "retention_days": api_calls.RETENTION_DAYS}  # fmt: skip

    @app.get("/api/account/api/calls", include_in_schema=False)
    async def account_api_calls(request: Request, limit: int = 25, before: int | None = None, key: str | None = None,
                                route: str | None = None) -> dict:  # fmt: skip
        uid = await member_with_api(request)
        if not reads.allow(uid):
            raise api_error(429, "rate_limited", "too many requests, wait a minute")
        k, r = _uuid_or_none(key, "key"), _route_or_none(route)
        if before is not None and before < 1:
            raise api_error(422, "invalid_value", "before: a positive id")
        try:
            got = await asyncio.to_thread(calls_log().page, uid, max(1, min(int(limit), api_calls.PAGE_MAX)), before,
                                          k, r)  # fmt: skip
        except BillingUnavailable:
            raise unavailable() from None
        # the same fields whatever the store returns: metadata only, never more
        rows = [{f: x.get(f) for f in api_calls.FIELDS} for x in got.get("rows") or []]
        return {"rows": rows, "next": got.get("next")}

    @app.get("/api/account/api/ledger", include_in_schema=False)
    async def account_api_ledger(request: Request, n: int = 100) -> dict:
        uid = await member_with_api(request)
        if not reads.allow(uid):
            raise api_error(429, "rate_limited", "too many requests, wait a minute")
        api = app.state.api
        if api.wallet is None:
            raise unavailable()
        try:
            w = await asyncio.to_thread(api.wallet.get, uid, max(1, min(int(n), 200)))
        except BillingUnavailable:
            raise unavailable() from None
        return {"balance": w["balance"],
                "ledger": [{k: x.get(k) for k in ("at", "delta", "reason", "ref", "key_prefix", "note")}
                           for x in w["ledger"]]}  # fmt: skip

    @app.post("/api/account/api/try", include_in_schema=False)
    async def account_api_try(body: TryBody, request: Request) -> Response:
        uid = await member_with_api(request)
        if not body.confirm:
            raise api_error(422, "no_confirm", "this sample uses credits: confirm first")
        if not limiter.allow(uid):
            raise api_error(429, "rate_limited", "too many requests, wait a minute")
        run = getattr(app.state.api, "console_run", None)
        if run is None:
            raise unavailable()
        return await run(uid, body.sample, body.lang)

    @app.post("/api/account/api/request-access", include_in_schema=False)
    async def account_api_request(body: AccessBody, request: Request) -> Response:
        uid = who(request)
        if not limiter.allow(uid):
            raise api_error(429, "rate_limited", "too many requests, wait a minute")
        if not body.consent:
            raise api_error(422, "no_consent", "consent is required")
        try:
            await asyncio.to_thread(app.state.api.key_store.request_access, uid, _clean(body.use_case, 500), body.lang)
        except BillingUnavailable:
            raise unavailable() from None
        return Response(json.dumps({"beta": "requested"}), status_code=202, media_type="application/json")

    @app.post("/api/account/api/keys", include_in_schema=False)
    async def account_api_new_key(body: KeyBody, request: Request) -> Response:
        uid = who(request)
        if not limiter.allow(uid):
            raise api_error(429, "rate_limited", "too many requests, wait a minute")
        api = app.state.api
        key = api_keys.new_key(body.mode)
        expires = (time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + body.expires_in_days * 86400))
                   if body.expires_in_days else None)  # fmt: skip
        try:
            got = await asyncio.to_thread(api.key_store.issue, uid, api_keys.key_hash(s.api_key_pepper, key),
                                          api_keys.prefix_of(key), _clean(body.label, 60), body.mode, expires)  # fmt: skip
        except BillingUnavailable:
            raise unavailable() from None
        if not got.get("ok"):
            code = got.get("code") or "refused"
            if code == "beta_required":
                raise api_error(403, "beta_required", "the API beta is not open for this account yet")
            raise api_error(409, code, f"at most {api_keys.MAX_ACTIVE_KEYS} active keys: revoke one first")
        out = {"id": got.get("id"), "prefix": got.get("prefix"), "key": key, "label": got.get("label"),
               "mode": got.get("mode"), "created_at": got.get("created_at"), "expires_at": got.get("expires_at")}  # fmt: skip
        return Response(json.dumps(out), status_code=201, media_type="application/json")  # shown once, never again

    @app.delete("/api/account/api/keys/{key_id}", include_in_schema=False)
    async def account_api_revoke(key_id: str, request: Request) -> Response:
        uid = who(request)
        import uuid

        try:
            uuid.UUID(key_id)
        except ValueError:
            raise api_error(404, "not_found", "not found") from None
        api = app.state.api
        try:
            ok = await asyncio.to_thread(api.key_store.revoke, uid, key_id)
        except BillingUnavailable:
            raise unavailable() from None
        if not ok:
            raise api_error(404, "not_found", "not found")
        api.checker.forget_owner(uid)
        return Response(status_code=204)
