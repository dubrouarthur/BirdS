"""Administrative price book and private consumption history for signed-in accounts.

A tariff is an indication in EUR per month. There is deliberately no payment or invoice side effect.
Quotas are enforced by bird_usage under its SQL lock, independently of this presentation layer.
"""
from __future__ import annotations

import re
import threading
import time
from datetime import date, timedelta
from typing import Annotated, Literal

from fastapi import Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from . import accounts as auth
from . import quota

Slug = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,23}$")]
Limit = Annotated[int, Field(ge=0, le=1_000_000)]
Price = Annotated[int, Field(ge=0, le=10_000_000)]
Status = Literal["draft", "active", "archived"]


class Access(BaseModel):
    """Controls for hosted features only. Zero pictures means off, unlike message limits."""
    model_config = ConfigDict(strict=True, extra="forbid")
    max_reflexion: Literal["colibri", "hirondelle", "faucon", "chouette", "albatros"] = "albatros"
    chat: bool = True
    agent: bool = True
    files: bool = True
    studio: bool = True
    office: bool = True
    connectors: bool = True
    sandbox: bool | None = None  # Automatic for paid accounts, False forces the shared workspace.
    sandbox_limit: int | None = Field(default=None, ge=1, le=10)
    images: int | None = Field(default=None, ge=0, le=1000)

    def levels(self) -> tuple[str, ...] | None:
        from birds.harness.reflexion import KEYS

        return KEYS[:KEYS.index(self.max_reflexion) + 1] if self.max_reflexion != KEYS[-1] else None

    def denied(self, body) -> str | None:
        """Test the resolved Studio settings too. Auto remains available, within the ceiling."""
        if not self.chat:
            return "chat"
        if not self.agent and (body.agent == "on" or body.agent_plan or body.agent_slice):
            return "agent"
        if not self.files and (body.attachments or body.images):
            return "files"
        if not self.studio and body.studio is not None:
            return "studio"
        if not self.connectors and body.connectors:
            return "connectors"
        levels = self.levels()
        if levels and body.reflexion not in (None, "auto", *levels):
            return "reflexion"
        return None


class Limits(BaseModel):
    # Allowlist the fields a member can see, even if a future RPC returns admin metadata.
    model_config = ConfigDict(strict=True, str_strip_whitespace=True)
    id: Slug
    name: str = Field(min_length=1, max_length=50)
    tier: Literal["anon", "free", "pro"]
    access: Access = Field(default_factory=Access)
    price_cents: Price | None
    messages: Limit
    agent: Limit

    @field_validator("name")
    @classmethod
    def printable(cls, value):
        if not value.isprintable():
            raise ValueError("invalid name")
        return value


class PlanBody(Limits):
    model_config = ConfigDict(extra="forbid")
    status: Status
    version: int = Field(ge=0, le=2_147_483_646)

    @model_validator(mode="after")
    def consistent(self):
        if self.messages and self.agent > self.messages:
            # For the visitor profile « messages » is hundredths of a credit: a mission holds 0.01 credit at least.
            raise ValueError("missions are included in messages")
        if self.access.sandbox is True and not self.can_dedicate():
            raise ValueError("a dedicated workspace requires a paid account plan")
        if self.access.sandbox_limit is not None and (not self.can_dedicate() or self.access.sandbox is False):
            raise ValueError("a sandbox limit requires private workspace access")
        if self.id == "anon" or self.tier == "anon":
            if (self.id != "anon" or self.tier != "anon" or self.name != "Non connecté"
                    or self.price_cents != 0 or self.access.images is not None):
                raise ValueError("the visitor profile has no account or price")
        if self.id in ("anon", "free", "pro") and (self.tier != self.id or self.status != "active" or not self.version):
            raise ValueError("the base tiers must remain available")
        return self

    def can_dedicate(self) -> bool:
        return self.id not in {"anon", "free"} and self.tier != "anon" and (self.price_cents or 0) > 0


class StoredPlan(Limits):
    status: Status
    version: int = Field(ge=1)
    members: int = Field(ge=0)


class Assignment(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    plan_id: Slug
    previous: Slug

    @field_validator("plan_id", "previous")
    @classmethod
    def member_only(cls, value):
        if value == "anon":
            raise ValueError("a visitor profile cannot be assigned")
        return value


class Counts(BaseModel):
    model_config = ConfigDict(strict=True)
    messages: int = Field(ge=0)
    agent: int = Field(ge=0)
    active: int = Field(ge=0)


class UsageDay(Counts):
    day: str


def _days(raw, day):
    end = date.fromisoformat(day)
    if not isinstance(raw, list) or len(raw) != 30:
        raise ValueError
    days = [UsageDay.model_validate(row).model_dump() for row in raw]
    if any(row["day"] != (end - timedelta(days=29 - i)).isoformat() for i, row in enumerate(days)):
        raise ValueError
    return days


class Catalogue:
    def __init__(self, app, accounts, rpc, api_error, settings):
        self.app, self.accounts, self.rpc, self.error = app, accounts, rpc, api_error

        # The visitor profile's « messages » holds its daily credits in hundredths: the environment's default
        # (BIRD_ANON_DAILY_CREDITS, else BIRD_ANON_DAILY_MESSAGES × 0.01) applies until the profile is saved.
        self.defaults = {**accounts.caps, "anon": (quota.guest_cents(settings), 0)}  # no count of missions
        self._lock = threading.Lock()
        self._next_read = 0.0
        self._guest = None
        self._offer = None

    def visitor(self) -> Limits | None:
        """One short read per worker, never an id, cookie or address. Keep the last good policy on outages."""
        if self.accounts.auth is None:
            return None
        with self._lock:
            if time.monotonic() >= self._next_read:
                try:
                    self._guest, self._offer = self.call("anon")
                except Exception:  # noqa: BLE001 - includes an older deployment without the RPC
                    self._next_read = time.monotonic() + 10
                else:
                    self._next_read = time.monotonic() + 30
            return self._guest

    def free_offer(self):
        self.visitor()
        return self._offer or self.accounts.offer()

    def call(self, operation, **args):
        day = quota.day_of(self.app.state.quota_clock(), self.accounts.tz)
        defaults = {k: {"messages": m, "agent": a} for k, (m, a) in self.defaults.items()}
        query = {"op": operation, "p": {"day": day, "defaults": defaults, **args}}
        if operation == "save" and "access" in args["plan"]:
            # The RPC replaces this whole object. Omit auto to clear an override and keep
            # default saves compatible with databases predating the sandbox option.
            rights = args["plan"]["access"]
            query["p"]["plan"] = {**args["plan"], "access": {
                k: v for k, v in rights.items() if v is not None or k not in ("sandbox", "sandbox_limit")}}
        result = self.rpc("bird_subscriptions", query, **({"timeout": 0.8} if operation == "anon" else {}))
        if not isinstance(result, dict) or result.get("ok") is not True:
            code = result.get("code") if isinstance(result, dict) else None
            errors = {"conflict": 409, "in_use": 409, "invalid": 422, "not_found": 404}
            if not isinstance(code, str) or code not in errors:
                code = "unavailable"
            raise self.error(errors.get(code, 503), code, "subscription operation could not be completed")
        try:
            if operation == "anon":
                plan = StoredPlan.model_validate(result["plan"])
                if plan.id != "anon" or plan.tier != "anon" or plan.status != "active":
                    raise ValueError
                offer = result.get("offer")
                if isinstance(offer, dict) and all(type(offer.get(k)) is int and offer[k] >= 0 for k in ("messages", "agent")):
                    offer = {k: offer[k] or None for k in ("messages", "agent")}
                else:
                    offer = None
                return Limits.model_validate(plan.model_dump()), offer
            if operation == "list":
                plans = [StoredPlan.model_validate(item).model_dump() for item in result["plans"]]
                ids = {item["id"] for item in plans}
                if not {"anon", "free", "pro"} <= ids or len(ids) != len(plans):
                    raise ValueError
                days = _days(result["daily"], day)
                today = Counts.model_validate(result["today"]).model_dump()
                if any(today[k] != days[-1][k] for k in today):
                    raise ValueError
                return dict(ok=True, plans=plans, suggestions=[], today=today, daily=days)
            if operation == "history":
                plan = Limits.model_validate(result["plan"]).model_dump()
                if plan["tier"] == "anon":
                    raise ValueError
                return dict(ok=True, plan=plan, daily=_days(result["daily"], day))
            if operation == "assignments":
                found = result["assignments"]
                if not isinstance(found, dict) or not all(
                    isinstance(found.get(uid), str) and re.fullmatch(r"[a-z][a-z0-9_]{0,23}", found[uid])
                    for uid in args["uids"]
                ):
                    raise ValueError
                return found
            saved = StoredPlan.model_validate(result["plan"]).model_dump()
            if operation == "save":
                plan = args["plan"]
                if saved["version"] != plan["version"] + 1 or any(saved[k] != plan[k] for k in plan if k != "version"):
                    raise ValueError
                if plan["id"] in ("anon", "free"):
                    with self._lock:
                        self._next_read = 0.0
            elif saved["id"] != args["plan_id"] or saved["status"] != "active":
                raise ValueError
            return dict(ok=True, plan=saved)
        except (KeyError, TypeError, ValidationError, ValueError):
            raise self.error(503, "unavailable", "could not verify subscription data") from None

    def save(self, body: PlanBody):
        # SQL replaces the entire access object. Omitted rights are not grants.
        plan = body.model_dump(exclude={"access"})
        changes = body.access.model_dump(exclude_unset=True)
        if changes:
            access = body.access.model_dump()
            if body.version and changes.keys() != access.keys():
                # Only a partial update needs a read. Keep the submitted version
                # so the SQL write still detects a concurrent change after it.
                current = next((p for p in self.call("list")["plans"] if p["id"] == body.id), None)
                if current is None:
                    raise self.error(404, "not_found", "subscription not found")
                if current["version"] != body.version:
                    raise self.error(409, "conflict", "subscription has changed")
                access = current["access"] | changes
                if access["sandbox"] is True and not body.can_dedicate():
                    raise self.error(422, "invalid", "a dedicated workspace requires a paid account plan")
                if access["sandbox"] is False or not body.can_dedicate():
                    if changes.get("sandbox_limit") is not None:
                        raise self.error(422, "invalid", "a sandbox limit requires private workspace access")
                    access["sandbox_limit"] = None
            plan["access"] = access
        return self.call("save", plan=plan)

    def attach(self, rows):
        # One lookup per page. A failed catalogue read must leave the other admin actions available.
        if not rows:
            return True
        try:
            found = self.call("assignments", uids=[r["id"] for r in rows])
        except Exception:  # noqa: BLE001 - mark only the subscription controls unavailable
            return False
        for row in rows:
            row["plan_id"] = found[row["id"]]
        return True


def register(app, accounts, *, settings, gate, rpc, uid_of, api_error, audit):
    from . import account_access, cloud_pricing

    catalogue = app.state.subscriptions = Catalogue(app, accounts, rpc, api_error, settings)
    account_access.register(app, accounts, catalogue, gate=gate, uid_of=uid_of, audit=audit)
    tracking = settings.monthly_tracking or settings.cloud_metering

    @app.get("/api/admin/subscriptions", include_in_schema=False)
    def list_plans(request: Request):
        gate(request)
        data = catalogue.call("list")
        book = cloud_pricing.published_catalogue(rpc)
        bundles = {p.id: p for p in book.plans} if book else {}
        data["catalogue_version"] = book.version if book else None
        data["catalogue_prices"] = {key: p.price_cents for key, p in bundles.items()}
        if tracking:
            data["monthly_policy"] = app.state.monthly_policy()
            for plan in data["plans"]:
                if plan["id"] in bundles:
                    plan["credit_cents"] = bundles[plan["id"]].credit_cents
        return data

    @app.post("/api/admin/subscriptions", include_in_schema=False)
    def save_plan(request: Request, body: PlanBody):
        session = gate(request, write=True)
        ok = False
        try:
            # Give an actionable conflict before writing. The SQL trigger still
            # enforces the published book under concurrent edits or a read outage.
            if body.status == "active" and body.id in cloud_pricing._RANK:
                book = cloud_pricing.published_catalogue(rpc)
                if book and any(p.id == body.id and p.price_cents != body.price_cents for p in book.plans):
                    raise api_error(409, "catalogue_price", "Edit this price in the published BirdCloud catalogue.")
            response = catalogue.save(body)
            ok = True
            return response
        finally:
            audit("subscription_save", session["via"], ok, body.id, version=body.version)

    @app.post("/api/admin/users/{uid}/subscription", include_in_schema=False)
    def assign_plan(request: Request, uid: str, body: Assignment):
        session = gate(request, write=True)
        uid, ok = uid_of(uid), False
        try:
            response = catalogue.call("assign", uid=uid, **body.model_dump())
            ok = True
            return response
        finally:
            accounts.forget_member(uid)
            audit("subscription_assign", session["via"], ok, uid)

    @app.get("/api/admin/users/{uid}/usage", include_in_schema=False)
    def view_member(request: Request, uid: str):
        gate(request)
        uid = uid_of(uid)
        data = catalogue.call("history", uid=uid)
        if tracking:
            members = {uid: data["plan"]["id"]}
            data["credits"] = cloud_pricing.admin_balances(rpc, members, detail=True).get(uid)
        return data

    @app.get("/api/account/usage", include_in_schema=False)
    def my_usage(request: Request):
        member = auth.require_user(request)
        data = catalogue.call("history", uid=member.id)
        return JSONResponse({**data, "account": {"email": member.email}},
                            headers={"Cache-Control": "private, no-store", "Vary": "Cookie"})

    return catalogue
