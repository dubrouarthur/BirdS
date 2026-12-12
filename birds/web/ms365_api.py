"""The Office pane can ask for one text proposal. It cannot run generic chat or write to Office."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import re
import secrets
import threading
import time
import unicodedata
from typing import Literal

from fastapi import Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from . import accounts as account_types
from . import tokens

_LINK_SECONDS = 900
_HEADERS = {"Cache-Control": "private, no-store"}
_CODE = re.compile(r"bo1_[A-Za-z0-9_-]+\.[A-Za-z0-9_-]{43}")


class Instruction(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    host: Literal["word", "excel", "powerpoint"]
    lang: Literal["fr", "en"]
    instruction: str = Field(min_length=1, max_length=500)


class Selection(Instruction):
    selection: str = Field(min_length=1, max_length=2000)


def _line(text, host=None, limit=2000):
    if (not isinstance(text, str) or not text.strip() or len(text) > limit
            or any(unicodedata.category(c)[0] == "C" or c in "\u2028\u2029\ufffc" for c in text)
            or len(text.encode("utf-16-le")) > limit * 2):
        return False
    if host == "excel":
        start = unicodedata.normalize("NFKC", text)
        start = re.sub(r"^[\s'\u034f\u115f\u1160\u3164\ufe00-\ufe0f]+", "", start)
        if not start or start[0] in "=+-@":
            return False
    return True


def _access(settings, member, code, now, error):
    """The short-lived code never substitutes for a session on any other Bird route."""
    if code is not None:
        if len(code) > 512 or not _CODE.fullmatch(code):
            raise error(401, "access", "invalid Office code")
        try:
            claim = tokens.verify(code[4:], _key(settings), now)
        except tokens.TokenError:
            raise error(401, "access", "invalid Office code") from None
        if member is not None and member.id != claim["uid"]:
            raise error(401, "access", "different Office account")
        if member is None:
            return account_types.Member(claim["uid"], "", claim["tier"]), claim["admin"]
    if member is None:
        raise error(401, "access", "sign in to Bird")
    return member, bool(member.email and member.email.lower() in settings.admin_emails)


def _key(settings):
    return hmac.digest(settings.signing_secret, b"bird/office-selection/v1", hashlib.sha256)


def _ready(state, selector, admin):
    from birds.engine import modes

    from . import atelier_turn

    if not atelier_turn.allowed(admin=admin) or not modes.on("work-docs", owner=admin):
        return "access"
    profile = getattr(state, "engine_profile", None)
    if not profile or selector.local or not selector.on(profile):
        return "paused"
    # This is the user's explicit request. Loading the pane or signing in never probes a model.
    if selector.why_not(profile):
        return "unavailable"
    if getattr(selector.status.get(profile), "value", None) == "waking":
        return "waking"
    return None


def register(app, settings, *, accounts, guard, ip, mode, selector, streams, error):
    state = app.state

    def authenticate(request, *, pairing=False):
        guard(request, chat_message=not pairing)
        if request.headers.get("x-bird-office") != "1":
            raise error(403, "access", "Office request required")
        if not accounts.enabled:
            raise error(401, "access", "sign in to Bird")
        if mode(request) != "server" or settings.signing == "ephemeral":
            raise error(503, "unavailable", "Office service unavailable")
        member = state.account_of(request)
        return _access(settings, member, None if pairing else request.headers.get("x-bird-office-code"),
                       state.quota_clock(), error)

    @app.post("/api/microsoft365/link")
    def link(request: Request):
        member, admin = authenticate(request, pairing=True)
        claim = {"uid": member.id, "tier": member.tier, "admin": admin, "nonce": secrets.token_hex(8)}
        code = "bo1_" + tokens.sign(claim, _key(settings), _LINK_SECONDS, state.quota_clock())
        return JSONResponse({"code": code, "expires_in": _LINK_SECONDS}, headers=_HEADERS)

    def invoke(body, member, admin, cancel):
        from . import ms365_turn

        issue = _ready(state, selector, admin)
        if issue:
            raise error(403 if issue == "access" else 503, issue, "Office agent unavailable")
        if cancel.is_set():
            raise error(503, "unavailable", "request stopped")
        # A bounded Office request uses one message. Use the same atomic
        # counter as Bird chat. Do not start a paid VM when metering is unavailable.
        policy, now = accounts.policy(member), state.quota_clock()
        if policy:
            charge = accounts.charge(member, policy, 1, 0, now)
            if charge is None:
                raise error(503, "unavailable", "quota service unavailable")
            if charge[1]:
                raise error(429, "quota_reached", "daily quota reached")
        accepted = False
        try:
            try:
                rewrite = isinstance(body, Selection)
                run = ms365_turn.propose if rewrite else ms365_turn.plan
                result = run(settings=settings, state=state, owner="user:" + member.id,
                             cancel=cancel, **body.model_dump())
                if rewrite:
                    valid = _line(result, body.host)
                else:
                    from . import ms365_plan

                    valid = ms365_plan.validate(result, body.host)
            except ms365_turn.Unavailable as exc:
                code = exc.code if exc.code in ("paused", "invalid", "limited") else "unavailable"
                raise error({"limited": 429, "invalid": 422}.get(code, 503), code, "no proposal") from None
            except Exception:
                raise error(503, "unavailable", "no proposal") from None
            if cancel.is_set() or not valid:
                raise error(422, "invalid", "no applicable proposal")
            response = JSONResponse({"proposal" if rewrite else "actions": result, "engine": "qwen-code"},
                                    headers=_HEADERS)
            accepted = True
            return response
        finally:
            if policy and not accepted:
                accounts.adjust(member, -1, 0, now)

    @app.post("/api/microsoft365/agent")
    async def agent(body: Selection, request: Request):
        if not _line(body.selection, body.host):
            raise error(422, "invalid", "select plain text")
        return await dispatch(body, request)

    @app.post("/api/microsoft365/plan")
    async def plan(body: Instruction, request: Request):
        return await dispatch(body, request)

    async def dispatch(body, request):
        if not _line(body.instruction, limit=500):
            raise error(422, "invalid", "invalid instruction")
        member, admin = await asyncio.to_thread(authenticate, request)
        client = ip(request)
        slot = streams.acquire(client)
        if slot is None:
            raise error(429, "limited", "too many requests", headers={"Retry-After": "5"})
        cancel = threading.Event()
        end = time.monotonic() + 105
        task = asyncio.create_task(asyncio.to_thread(invoke, body, member, admin, cancel))

        def release(future):
            # Keep the slot occupied through cooperative cancellation and cleanup.
            streams.release(client, slot)
            if not future.cancelled():
                future.exception()

        task.add_done_callback(release)
        try:
            while not task.done():
                await asyncio.wait([task], timeout=.35)
                if time.monotonic() >= end or await request.is_disconnected():
                    raise error(503, "unavailable", "request stopped")
            return task.result()
        finally:
            cancel.set()
