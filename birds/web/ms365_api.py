"""Bounded Office dialogue and proposals. Only the pane can apply approved changes."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import math
import re
import secrets
import threading
import time
import unicodedata
from typing import Literal

from fastapi import Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator

from . import accounts as account_types
from . import cloud_pricing, cloud_usage, tokens, workspace_access
from . import quota as quota_mod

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


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=2000)


class Cells(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    address: str = Field(min_length=1, max_length=160)
    values: list[list[str | int | float | bool | None]] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def bounded(self):
        width = len(self.values[0])
        if (not _line(self.address, limit=160) or not 1 <= width * len(self.values) <= 100
                or any(len(row) != width for row in self.values)):
            raise ValueError("invalid range")
        # Worksheet text is quoted data, including empty cells, line breaks and formula-like text.
        total = 0
        for row in self.values:
            for value in row:
                if type(value) in (int, float):
                    try:
                        if not math.isfinite(value):
                            raise ValueError("invalid number")
                    except OverflowError:
                        raise ValueError("invalid number") from None
                text = "" if value is None else str(value)
                total += len(text.encode("utf-16-le")) // 2
                if total > 6000 or any(unicodedata.category(c)[0] == "C" and c not in "\r\n\t" for c in text):
                    raise ValueError("invalid cells")
        return self


class Chat(Instruction):
    history: list[Message] = Field(default_factory=list, max_length=6)
    selection: Cells | str | None = None

    @model_validator(mode="after")
    def contextual(self):
        if "selection" in self.model_fields_set:
            if self.host == "excel":
                if not isinstance(self.selection, Cells):
                    raise ValueError("expected an Excel range")
            elif not _line(self.selection, self.host):
                raise ValueError("expected plain selected text")
        if any(not _line(item.content, multiline=True) for item in self.history):
            raise ValueError("invalid history")
        return self


def _line(text, host=None, limit=2000, *, multiline=False):
    # Only the dialogue can contain LF. Count each one against the same UTF-16 budget.
    if multiline and isinstance(text, str):
        text = text.replace("\n", " ")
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


def _access(settings, member, code, now, error, host=None):
    """The short-lived code never substitutes for a session on any other Bird route."""
    if code is not None:
        if len(code) > 512 or not _CODE.fullmatch(code):
            raise error(401, "access", "invalid Office code")
        try:
            claim = tokens.verify(code[4:], _key(settings), now)
        except tokens.TokenError:
            raise error(401, "access", "invalid Office code") from None
        if "host" in claim and claim["host"] != host:
            raise error(401, "access", "different Office application")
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


def register(app, settings, *, accounts, guard, ip, mode, selector, streams, error,
             usage_rpc=None, account_admission=None):
    state = app.state

    def check_request(request, *, pairing=False):
        guard(request, chat_message=not pairing)
        if request.headers.get("x-bird-office") != "1":
            raise error(403, "access", "Office request required")
        if not accounts.enabled:
            raise error(401, "access", "sign in to Bird")
        if mode(request) != "server" or settings.signing == "ephemeral":
            raise error(503, "unavailable", "Office service unavailable")

    def authenticate(request, *, pairing=False, host=None):
        check_request(request, pairing=pairing)
        member = state.account_of(request)
        return _access(settings, member, None if pairing else request.headers.get("x-bird-office-code"),
                       state.quota_clock(), error, host)

    def issue(member, admin, host=None):
        claim = {"uid": member.id, "tier": member.tier, "admin": admin, "nonce": secrets.token_hex(8)}
        if host is not None:
            claim["host"] = host
        return "bo1_" + tokens.sign(claim, _key(settings), _LINK_SECONDS, state.quota_clock())

    @app.post("/api/microsoft365/link")
    def link(request: Request):
        code = issue(*authenticate(request, pairing=True))
        return JSONResponse({"code": code, "expires_in": _LINK_SECONDS}, headers=_HEADERS)

    from . import ms365_pair

    ms365_pair.register(app, settings, accounts, check_request, authenticate, issue, _access, error)

    def _screen(body, member, cancel):
        from . import policy_turn

        prior = [m.content for m in getattr(body, "history", None) or [] if m.role == "user"]
        _, block = policy_turn.check(getattr(selector.current(), "llm", None), body.instruction, prior,
                                     surface="ms365", mode="server", local=bool(selector.local),
                                     who=policy_turn.Who(user_id=member.id),
                                     recorder=getattr(state, "policy_recorder", None), lang=body.lang,
                                     cancel=cancel)  # fmt: skip
        return block

    def invoke(body, member, admin, cancel):
        from . import ms365_turn

        # A linked pane may have no browser session. Use its verified owner.
        offer = cloud_pricing.account_offer(usage_rpc(), member.id) if usage_rpc else None
        cloud_usage.require_balance(offer, error)
        issue = _ready(state, selector, admin)
        if issue:
            raise error(403 if issue == "access" else 503, issue, "Office agent unavailable")
        if cancel.is_set():
            raise error(503, "unavailable", "request stopped")
        # Read current Office access and VM rights even when the monthly allowance
        # covers the deployed relay profile. Never use a tier saved in the pane.
        policy, now = accounts.policy(member), state.quota_clock()
        headers, usage = dict(_HEADERS), {}
        grant = None
        charged = 0
        if usage_rpc and (not policy or account_admission is None):
            raise error(503, "monthly_unavailable", "Office usage unavailable", headers=headers)
        if policy:
            if account_admission is not None:
                charge, charged, _ = account_admission(
                    member, policy, now, offer, getattr(state, "engine_profile", None), 1, 0
                )
            else:  # standalone installation without BirdCloud
                charged = 1
                charge = accounts.charge(member, policy, charged, 0, now)
            if charge is None:
                raise error(503, "unavailable", "quota service unavailable")
            counters, scope = charge
            if isinstance(counters, quota_mod.State):
                if counters.monthly and counters.plan and counters.plan.id != offer["plan_id"]:
                    raise error(409, "cloud_price_changed", "Office plan changed", headers=headers)
                # The linked pane may predate a plan change. Use the same snapshot as the debit.
                # This refusal happens before the agent's try/finally. A quota refusal debited nothing.
                if counters.plan and not counters.plan.access.office:
                    if charged and not scope:
                        accounts.adjust(member, -charged, 0, now)
                    raise error(403, "plan_restricted", "Office is not included in this plan", headers=headers)
                if not counters.monthly:
                    headers.update(quota_mod.headers(policy, counters, now, scope or "messages"))
                if scope or counters.plan:
                    usage["quota"] = quota_mod.public(policy, counters, now)
                if scope:
                    headers["Retry-After"] = str(usage["quota"]["reset_in"])
                    usage["quota"]["scope"] = scope
            if scope:
                raise error(429, "quota_reached", "daily quota reached", headers=headers, **usage)
            grant = workspace_access.from_quota(member, counters, addin=True)
        accepted = False
        try:
            meter = cloud_usage.ChatMeter(member.id, None) if usage_rpc else None
            # the usage policy before anything runs (birds/web/policy_turn.py): the person's instruction and their
            # earlier messages, never the selection (a document's text is data); refused like an invalid proposal,
            # the message given back by the finally below
            block = _screen(body, member, cancel)
            if block is not None:
                raise error(422, "usage_policy", block.sentence(body.lang), headers=headers, policy=block.payload())
            try:
                run = {Selection: ms365_turn.propose, Chat: ms365_turn.chat, Instruction: ms365_turn.plan}[type(body)]
                result = run(settings=settings, state=state, owner="user:" + member.id,
                             cancel=cancel, grant=grant, meter=meter, **body.model_dump(exclude_none=True))
                if isinstance(body, Chat):
                    valid = ms365_turn.valid_reply(result, body.host)
                    payload = result
                elif isinstance(body, Selection):
                    valid = _line(result, body.host)
                    payload = {"proposal": result}
                else:
                    from . import ms365_plan

                    valid = ms365_plan.validate(result, body.host)
                    payload = {"actions": result}
            except ms365_turn.Unavailable as exc:
                code = exc.code if exc.code in ("paused", "invalid", "limited") else "unavailable"
                raise error({"limited": 429, "invalid": 422}.get(code, 503), code, "no proposal") from None
            except Exception:
                raise error(503, "unavailable", "no proposal") from None
            if cancel.is_set() or not valid:
                raise error(422, "invalid", "no applicable proposal")
            engine = "qwen-code" if grant else "bird-shared"
            response = JSONResponse({**payload, **usage, "engine": engine}, headers=headers)
            # Only a validated proposal with a relay receipt. Local answers have no receipt.
            if meter and meter.has_receipt and meter.model:
                meter.finish(usage_rpc(), True)
            accepted = True
            return response
        finally:
            if charged and not accepted:
                accounts.adjust(member, -charged, 0, now)

    @app.post("/api/microsoft365/agent")
    async def agent(body: Selection, request: Request):
        if not _line(body.selection, body.host):
            raise error(422, "invalid", "select plain text")
        return await dispatch(body, request)

    @app.post("/api/microsoft365/plan")
    async def plan(body: Instruction, request: Request):
        return await dispatch(body, request)

    @app.post("/api/microsoft365/chat")
    async def chat(body: Chat, request: Request):
        return await dispatch(body, request)

    async def dispatch(body, request):
        if not _line(body.instruction, limit=500, multiline=isinstance(body, Chat)):
            raise error(422, "invalid", "invalid instruction")
        member, admin = await asyncio.to_thread(authenticate, request, host=body.host)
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
