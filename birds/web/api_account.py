"""« Clés API » in the app's Settings: the signed-in person's API beta, keys and credits (docs/API.md).

Browser routes under ``/api/account/api``: the session cookie through the accounts adapter (birds/web/api_accounts.py)
and the app's same-origin guard, never a Bearer key. 404 when accounts or the API are not on this deployment. There
is no payment route and no credit route: credits are granted by the owner in the database.
"""

from __future__ import annotations

import asyncio
import json
import time
from typing import Literal

from fastapi import Request, Response
from pydantic import BaseModel, ConfigDict, Field

from . import api_accounts, api_keys, api_pricing
from .wallet import BillingUnavailable


class AccessBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    use_case: str | None = Field(default=None, max_length=500)
    consent: bool = False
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
        out: dict = {"beta": beta, "pricing": api_pricing.public(), "docs_url": "/a-propos/documents"}
        if beta == "enabled":
            try:
                w = await asyncio.to_thread(api.wallet.get, uid, 20) if api.wallet is not None else {"balance": 0,
                                                                                                    "ledger": []}  # fmt: skip
            except BillingUnavailable:
                raise unavailable() from None
            out.update(balance=w["balance"], keys=list(st.get("keys") or []),
                       ledger=[{k: x.get(k) for k in ("at", "delta", "reason", "key_prefix")} for x in w["ledger"]])  # fmt: skip
        return out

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
