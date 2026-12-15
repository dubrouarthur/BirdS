"""Private, read-only morning brief sources. No tools, prompts, widgets or shared history."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import os
import re
import secrets
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, StrictBool

from birds.web import assets

from . import identity, personal_data, personal_google, seal
from .chat_store import PERSONAL_IDS, StoreError

Source = Literal["gmail", "calendar"]
CALLBACK = personal_google.CALLBACK
COOKIE = "__Secure-bird-personal-"
COOKIE_PATH = "/api/personal"
MAX_FLOWS = 4
PRIVATE = {"Cache-Control": "private, no-store", "Referrer-Policy": "no-referrer"}
TTL = 600


class Grant(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: Source
    lang: Literal["fr", "en"] = "fr"


class Preference(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: Source
    enabled: StrictBool


@dataclass(frozen=True, repr=False)
class _Provider:
    client: str
    secret: str
    redirect: str
    sources: tuple[str, ...]

    def matches(self, request: Request):
        return urlsplit(self.redirect).netloc.lower() == request.headers.get("host", "").lower()


def _provider():
    from birds.web import vault

    # Staging OAuth credentials must never publish a connector. Unknown values fail closed.
    choice = vault.setting("BIRD_GOOGLE_BRIEF")
    if choice != "both" and choice not in PERSONAL_IDS:
        return None
    redirect = personal_google.callback_url(os.getenv("BIRD_PUBLIC_URL", ""))
    # Environment overrides must meet the same requirements as entries in the admin vault.
    client = vault.clean(vault.SPECS["BIRD_GOOGLE_CLIENT_ID"], vault.setting("BIRD_GOOGLE_CLIENT_ID"))
    secret = vault.clean(vault.SPECS["BIRD_GOOGLE_CLIENT_SECRET"], vault.setting("BIRD_GOOGLE_CLIENT_SECRET"))
    if not client or not secret or not redirect:
        return None
    return _Provider(client, secret, redirect, tuple(PERSONAL_IDS) if choice == "both" else (choice,))


def _error(status, code="unavailable"):
    return HTTPException(status, {"code": code}, headers=PRIVATE)


def _member(request, guard, access):
    guard(request)
    access(request)
    me = identity.current(request)
    if not me.signed_in or not me.email:
        raise _error(401, "signed_out")
    # The session cookie identifies the account. Also refuse stale tabs after a cookie switch.
    expected = hashlib.sha256(me.email.strip().lower().encode()).hexdigest()
    if not hmac.compare_digest(request.headers.get("x-bird-personal", "").encode(), expected.encode()):
        raise _error(409, "account_changed")
    return me


def _call(cfg, me, op, **args):
    try:
        result = cfg.store.call(op, me.user_id, args)
        if not isinstance(result, dict) or (op in {"save", "delete"} and result.get("ok") is not True):
            raise ValueError
        return result
    except StoreError as exc:
        if exc.code == "limit_connectors":
            raise _error(409, "limit_connectors") from None
        if exc.code == "not_found":
            raise _error(409, "conflict") from None
    except Exception:  # noqa: BLE001 - never include the store response in a public error
        pass
    raise _error(503)


def _read(cfg, me, sources):
    values = _call(cfg, me, "secrets", ids=[PERSONAL_IDS[s] for s in sources]).get("secrets")
    if not isinstance(values, dict):
        raise _error(503)
    return {s: values.get(PERSONAL_IDS[s]) for s in sources}


def _pack(cfg, me, source, value):
    return seal.seal(cfg.key, json.dumps(value, separators=(",", ":")), owner=me.owner, url="brief:" + source)


def _unpack(cfg, me, source, sealed):
    if not sealed:
        return {}
    try:
        item = json.loads(seal.open_sealed(cfg.key, sealed, owner=me.owner, url="brief:" + source))
        if item == {"pending": True}:
            return {}
        if isinstance(item, dict) and type(item.get("enabled")) is bool:
            return item
    except (ValueError, TypeError):
        pass
    return {"expired": True, "enabled": False}


def _swap(cfg, me, source, old, updated):
    value = _pack(cfg, me, source, updated)
    result = _call(cfg, me, "swap_secret", id=PERSONAL_IDS[source], old=old, new=value)
    if result.get("ok") is not True:
        raise _error(409, "conflict")
    return value


def _section(cfg, me, source, saved, day, tz, client, secret):
    """Refresh at most once. A disable/delete or reconnect wins over a late read."""
    value = _unpack(cfg, me, source, saved)
    if value.get("enabled") is not True:
        return None
    if value.get("expired"):
        return {"status": "expired"}
    try:
        refresh = value["expires_at"] <= time.time() + 60
        for attempt in range(2):
            if refresh:
                pair = personal_google.refresh(source, client, secret, value["refresh_token"])
                value = {**pair, "enabled": True}
                saved = _swap(cfg, me, source, saved, value)
            try:
                result = personal_data.fetch(source, value["access_token"], day, tz)
            except personal_data.PersonalError as exc:
                if exc.code != "expired" or refresh or attempt:
                    raise
                refresh = True
                continue
            return {"status": "ok", **result}, saved
    except (personal_data.PersonalError, personal_google.GoogleError) as exc:
        if exc.code in ("denied", "expired"):
            _swap(cfg, me, source, saved, {"enabled": True, "expired": True})
            return {"status": "expired"}
    return {"status": "unavailable"}


def _flow_id(state):
    # Only an opaque correlation ID accompanies the popup result, never the state or code.
    return hashlib.sha256(state.encode()).hexdigest()[:32]


def _retire(page, cookie):
    page.delete_cookie(cookie, path=COOKIE_PATH, secure=True, httponly=True, samesite="lax")


def _done(source, status, lang, attempt):
    # Internal enums and a hex digest only, never raw provider input.
    if lang == "en":
        title = "Connected to Bird" if status == "connected" else "Connection not completed"
        detail = "Return to Bird to manage your morning brief."
    else:
        title = "Connexion à Bird établie" if status == "connected" else "Connexion non finalisée"
        detail = "Revenez dans Bird pour gérer votre brief du matin."
    static = f"/static/v/{assets.version()}"
    page = HTMLResponse(
        f'<!doctype html><html lang="{lang}"><head><meta charset="utf-8"><title>{title}</title>'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<link rel="stylesheet" href="{static}/connectors.css">'
        f'<script type="module" src="{static}/personal-done.js"></script></head>'
        f'<body class="cn-done-page" data-source="{source}" data-status="{status}" data-flow="{attempt}">'
        f'<main><h1>{title}</h1><p>{detail}</p></main></body></html>', headers=PRIVATE)
    if attempt:
        _retire(page, COOKIE + attempt)
    return page


def _reserve(cfg, me, source):
    """Reserve once before leaving Bird. Every resulting write, including the first grant, uses CAS."""
    marker = _pack(cfg, me, source, {"pending": True})
    result = _call(cfg, me, "reserve", id=PERSONAL_IDS[source], marker=marker)
    if result.get("ok") is True:
        return marker
    prior = _read(cfg, me, [source])[source]
    if not prior:
        raise _error(409, "conflict")
    return prior


def _fingerprint(value):
    return hashlib.sha256((value or "").encode()).hexdigest()


def register(app: FastAPI, settings, cfg, guard, access):
    """Scoped routes for the signed-in chat only."""
    def provider():
        return _provider() if cfg.store is not None and settings.signing != "ephemeral" else None

    @app.get("/api/personal")
    def sources(request: Request):
        me = _member(request, guard, access)
        config = provider()
        if not config or not config.matches(request):
            return JSONResponse({"available": False, "sources": {}}, headers=PRIVATE)
        saved = _read(cfg, me, config.sources)
        result = {}
        for source in config.sources:
            item = _unpack(cfg, me, source, saved.get(source))
            result[source] = {"connected": bool(item), "enabled": bool(item.get("enabled")),
                              "expired": bool(item.get("expired"))}
        return JSONResponse({"available": True, "sources": result}, headers=PRIVATE)

    @app.post("/api/personal/authorize")
    def authorize(request: Request, body: Grant):
        me = _member(request, guard, access)
        config = provider()
        if not config or body.source not in config.sources:
            raise _error(503)
        if not config.matches(request):
            raise _error(403, "denied")
        redirect = config.redirect
        prior = _reserve(cfg, me, body.source)
        state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(48)
        flow = {"source": body.source, "lang": body.lang, "exp": time.time() + TTL, "state": state,
                "prior": _fingerprint(prior), "verifier": verifier}
        cookie = seal.seal(cfg.key, json.dumps(flow), owner=me.owner, url=redirect)
        url = personal_google.authorize_url(body.source, config.client, redirect, state, verifier)
        attempt = _flow_id(state)
        response = JSONResponse({"url": url, "flow": attempt}, headers=PRIVATE)
        # Tabs share cookies. Keep attempts independent, and bound abandoned popups' header size.
        previous = [key for key in request.cookies if re.fullmatch(COOKIE + "[0-9a-f]{32}", key)]
        for key in previous[:max(0, len(previous) - MAX_FLOWS + 1)]:
            _retire(response, key)
        response.set_cookie(COOKIE + attempt, cookie, max_age=TTL, secure=True, httponly=True,
                            path=COOKIE_PATH, samesite="lax")
        return response

    @app.get(CALLBACK)
    def callback(request: Request):
        # A top-level cross-site navigation. Authenticate with the Bird session and the sealed PKCE flow.
        query = request.query_params
        lang = "en" if request.headers.get("accept-language", "").lower().startswith("en") else "fr"
        if len(query.getlist("state")) != 1 or not query["state"]:
            return _done("", "denied", lang, "")
        attempt = _flow_id(query["state"])
        me = identity.current(request)
        config = provider()
        if not me.signed_in or not config:
            return _done("", "expired" if not me.signed_in else "unavailable", lang, attempt)
        redirect = config.redirect
        try:
            cookie = request.cookies.get(COOKIE + attempt)
            flow = json.loads(seal.open_sealed(cfg.key, cookie, owner=me.owner, url=redirect))
            if (not config.matches(request)
                    or not hmac.compare_digest(query["state"].encode(), flow["state"].encode())):
                return _done("", "denied", lang, attempt)
        except (ValueError, KeyError, TypeError):
            return _done("", "expired", lang, attempt)
        source, lang = flow["source"], flow["lang"]
        if source not in config.sources:
            return _done(source, "unavailable", lang, attempt)
        if flow["exp"] <= time.time():
            return _done(source, "expired", lang, attempt)
        if ("error" in query or len(query.getlist("code")) != 1
                or query.get("iss", "https://accounts.google.com") != "https://accounts.google.com"):
            return _done(source, "denied", lang, attempt)
        try:
            prior = _read(cfg, me, [source])[source]
            if flow["prior"] != _fingerprint(prior):
                return _done(source, "expired", lang, attempt)
            pair = personal_google.exchange(source, config.client, config.secret, redirect, query["code"], flow["verifier"])
            if provider() != config:
                return _done(source, "unavailable", lang, attempt)
            _swap(cfg, me, source, prior, {**pair, "enabled": True})
        except personal_google.GoogleError as exc:
            return _done(source, exc.code, lang, attempt)
        except (HTTPException, seal.SealError):
            return _done(source, "unavailable", lang, attempt)
        return _done(source, "connected", lang, attempt)

    @app.post("/api/personal/preferences")
    def preferences(request: Request, body: Preference):
        me = _member(request, guard, access)
        source = body.source
        if body.enabled:
            config = provider()
            if not config or not config.matches(request) or source not in config.sources:
                raise _error(503)
        saved = _read(cfg, me, [source])[source]
        value = _unpack(cfg, me, source, saved)
        if not value or (body.enabled and value.get("expired")):
            raise _error(409, "expired")
        _swap(cfg, me, source, saved, {**value, "enabled": body.enabled})
        return JSONResponse({"ok": True}, headers=PRIVATE)

    @app.delete("/api/personal/{source}")
    def disconnect(request: Request, source: Source):
        me = _member(request, guard, access)
        # Google revocation can remove grants for both services. Disconnect only this source from Bird.
        _call(cfg, me, "delete", id=PERSONAL_IDS[source])
        return JSONResponse({"ok": True}, headers=PRIVATE)

    @app.get("/api/personal/brief")
    async def brief(request: Request, date: str, tz: str):
        me = await asyncio.to_thread(_member, request, guard, access)
        config = await asyncio.to_thread(provider)
        if not config or not config.matches(request):
            return JSONResponse({"available": False, "sources": {}}, headers=PRIVATE)
        try:
            if len(tz) > 80:
                raise ValueError
            zone = ZoneInfo(tz)
            day = datetime.strptime(date, "%Y-%m-%d").date()
            today = datetime.now(zone).date()
            if day.isoformat() != date or day not in (today, today + timedelta(days=1)):
                raise ValueError
        except (ValueError, ZoneInfoNotFoundError):
            raise _error(422, "date") from None
        keys = [s for s in config.sources if day == today or s == "calendar"]
        if not keys:
            return JSONResponse({"available": False, "sources": {}}, headers=PRIVATE)
        saved = await asyncio.to_thread(_read, cfg, me, keys)
        selected = [s for s in keys if _unpack(cfg, me, s, saved[s]).get("enabled")]

        async def section(source):
            try:
                return await asyncio.wait_for(asyncio.to_thread(
                    _section, cfg, me, source, saved[source], day, zone, config.client, config.secret), timeout=16)
            except Exception:  # noqa: BLE001 - a slow or unreachable provider cannot break the rest of the brief
                return {"status": "unavailable"}

        parts = await asyncio.gather(*(section(s) for s in selected))
        latest = await asyncio.to_thread(_read, cfg, me, selected) if selected else {}
        if selected and await asyncio.to_thread(provider) != config:
            return JSONResponse({"available": False, "sources": {}}, headers=PRIVATE)
        result = {}
        for name, part in zip(selected, parts, strict=True):
            # Do not publish a late result if another tab disconnected or hid the source.
            if not _unpack(cfg, me, name, latest[name]).get("enabled"):
                continue
            if isinstance(part, tuple):
                data, expected = part
                if latest[name] == expected:
                    result[name] = data
            elif part:
                result[name] = part
        return JSONResponse({"available": True, "date": date, "tz": tz, "sources": result}, headers=PRIVATE)
