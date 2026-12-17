"""Versioned BirdCloud quotes. One nominal credit is one euro before VAT.

Supplier costs use micro-euros before VAT, model rates use microcredits, both per
million tokens. The monthly plan price includes VAT. No payment is taken here.
Margin estimates are advisory. Validate the rates without repricing or hiding a published book.
"""
from __future__ import annotations

import re
from typing import Annotated, Literal

from fastapi import Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

Micros = Annotated[int, Field(ge=1, le=100_000_000_000)]
Cents = Annotated[int, Field(ge=1, le=10_000_000)]
ModelID = Annotated[str, Field(pattern=r"^[a-z][a-z0-9-]{0,47}$")]
_LAYOUT = [("free", 1), ("essential", 12), ("plus", 1), ("pro", 1), ("max", 1)]
_BASE_ROUTES = frozenset({"bird35", "bird-factory"})
PlanID = Literal["free", "essential", "plus", "pro", "max"]
_RANK = {key: i for i, (key, _) in enumerate(_LAYOUT)}


class StrictRecord(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class PlanModels(StrictRecord):
    version: int = Field(ge=1, le=2_147_483_647)
    models: list[ModelID] = Field(max_length=31)  # the 32-row book always contains bird35

    @field_validator("models")
    @classmethod
    def unique_choices(cls, models):
        if len(set(models)) != len(models) or _BASE_ROUTES.intersection(models):
            raise ValueError("use distinct optional model ids")
        return models


def includes_plan(plan_id, min_plan, plan_ids):
    """Match both the exact plan lists and the earlier minimum-tier catalogue."""
    return plan_id in _RANK and (plan_id in plan_ids if plan_ids else _RANK[min_plan] <= _RANK[plan_id])


class ModelRate(StrictRecord):
    id: ModelID
    min_plan: PlanID = "free"
    label: str = Field(pattern=r"^[\p{L}0-9 .()+_-]{1,48}$")
    enabled: bool
    input_micros: Micros
    output_micros: Micros
    cost_input_micros: Micros
    cost_output_micros: Micros
    cached_input_micros: Micros | None = None
    cost_cached_input_micros: Micros | None = None
    plan_ids: list[PlanID] | None = Field(default=None, min_length=1, max_length=5)
    provider: Literal["hf", "ovh"] | None = None
    remote_model: str | None = Field(default=None, max_length=243)
    context: int | None = Field(default=None, ge=8192, le=1_048_576)
    vision: bool | None = None

    @model_validator(mode="after")
    def check_route(self):
        routes = {"provider", "remote_model", "context", "vision"}
        if self.id.startswith("ext-"):
            from .catalogue_backend import valid_remote

            if (not re.fullmatch(r"ext-[a-z0-9-]{1,36}", self.id) or not self.provider or not self.plan_ids
                    or self.context is None or self.vision is None or not self.remote_model
                    or not valid_remote(self.provider, self.remote_model)
                    or re.fullmatch(r"bird\s*(?:35b?|4b?|full|factory).*", self.label, re.I)):
                raise ValueError("invalid partner route")
        elif routes & self.model_fields_set:
            raise ValueError("a built-in model cannot change destination")
        if "plan_ids" in self.model_fields_set:
            if (self.id in _BASE_ROUTES or not self.plan_ids or "min_plan" not in self.model_fields_set
                    or len(set(self.plan_ids)) != len(self.plan_ids)
                    or self.min_plan != next(key for key, _ in _LAYOUT if key in self.plan_ids)):
                raise ValueError("invalid plan assignments")
        return self

    @model_validator(mode="after")
    def check_cache(self):
        if self.model_fields_set & {"cached_input_micros", "cost_cached_input_micros"}:
            if (self.cached_input_micros is None or self.cost_cached_input_micros is None
                    or self.cached_input_micros > self.input_micros
                    or self.cost_cached_input_micros > self.cost_input_micros):
                raise ValueError("specify both cache rates, at most the ordinary input rates")
        return self

    @field_validator("label")
    @classmethod
    def normal_label(cls, v):
        if not v.strip() or v != v.strip() or "  " in v:
            raise ValueError("invalid model label")
        return v

    def available_to(self, plan_id: PlanID) -> bool:
        return self.enabled and includes_plan(plan_id, self.min_plan, self.plan_ids)


class Bundle(StrictRecord):
    id: PlanID
    price_cents: int = Field(ge=0, le=10_000_000)
    credit_cents: Cents
    months: Literal[1, 12]

    @field_validator("months", mode="before")
    @classmethod
    def integer_period(cls, value):
        if type(value) is not int:
            raise ValueError("use whole months")
        return value

    @model_validator(mode="after")
    def check_price(self):
        if (self.id == "free") != (self.price_cents == 0):
            raise ValueError("only the discovery plan is free")
        return self


class StoredPrice(StrictRecord):
    models: list[ModelRate] = Field(min_length=1, max_length=32)
    topup_cents: Cents
    published: bool
    version: int = Field(ge=1, le=2_147_483_647)
    plans: list[Bundle] = Field(min_length=5, max_length=5)

    @field_validator("plans")
    @classmethod
    def fixed_layout(cls, plans):
        if [(p.id, p.months) for p in plans] != _LAYOUT:
            raise ValueError("invalid bundle order or billing period")
        return plans

    @field_validator("models")
    @classmethod
    def unique_rates(cls, models):
        if not any(m.id == "bird35" and m.enabled for m in models):
            raise ValueError("missing active base rate")
        if len({m.id for m in models}) != len(models) or len({m.label.casefold() for m in models}) != len(models):
            raise ValueError("duplicate model or name")
        return models

    def public_quote(self):
        # A product may have several internal routes. Expose one public row and keep the
        # exact per-provider price keys, cost and allowance amounts inside the ledger.
        from birds.harness.imagegen import IMAGE_PUBLIC_NAME

        rank = {plan.id: i for i, plan in enumerate(self.plans)}
        models = {}
        for rate in self.models:
            if not rate.enabled:
                continue
            row = rate.model_dump(exclude_none=True, include={"id", "label", "min_plan", "plan_ids"})
            if rate.id in _BASE_ROUTES:
                row.update(id="bird35", label="Bird35B")
                if other := models.get("bird35"):
                    row["min_plan"] = min(row["min_plan"], other["min_plan"], key=rank.get)
            models[row["id"]] = row
        plans = [p.model_dump(include={"id", "price_cents", "months"}) for p in self.plans]
        # the image model's public name, the only one the offers show (upgrade.js, site/assets/cloud.js)
        return {"plans": plans, "models": list(models.values()), "image_model": IMAGE_PUBLIC_NAME}


def _image_examples() -> dict[str, int]:
    """Same 1024 px square and same route as the image meter. No generation or provider request."""
    from birds.harness import imagegen
    from birds.web.image_costs import route_cost

    active = imagegen.active()
    amounts = {}
    for action, ep in (("images", active), ("edits", imagegen.edit_endpoint(active))):
        if ep:
            route = imagegen.ImageRoute.of(ep, is_edit=action == "edits")
            cost = route_cost(route, 1024, 1024)
            if cost and cost.amount_micros > 0:
                amounts[action] = cost.amount_micros
    return amounts


def _offer_quote(price: StoredPrice, offers: list) -> dict | None:
    """Public examples are alternative uses of one monthly balance, never daily limits."""
    from . import catalogue_backend
    from .subscriptions import Limits
    from .workspace_access import private_capacity

    if not isinstance(offers, list) or len(offers) != len(price.plans):
        return None
    accounts = {}
    for item in offers:
        if not isinstance(item, dict) or item.get("status") != "active" or not isinstance(item.get("access"), dict):
            return None
        account = Limits.model_validate({**item, "messages": 0, "agent": 0})
        accounts[account.id] = account
    quote = price.public_quote()
    inactive = {m.id for m in price.models if m.enabled and m.id.startswith("ext-")
                and not catalogue_backend.ready(m.model_dump(exclude_none=True))}
    quote["models"] = [row for row in quote["models"] if row["id"] not in inactive]
    images = _image_examples()
    for plan, row in zip(price.plans, quote["plans"], strict=True):
        account = accounts.get(plan.id)
        if (not account or not account.access.chat or account.tier == "anon"
                or account.price_cents != plan.price_cents):
            return None  # Never advertise a different price from the account.
        allowance = plan.credit_cents * 10_000
        # A fixed reference workload on Bird35B, without cache. Use the more expensive
        # eligible route when an admin has configured different provider prices.
        costs = [20_000 * rate.input_micros + 2_000 * rate.output_micros for rate in price.models
                 if rate.id in _BASE_ROUTES and rate.available_to(plan.id)]
        if not costs:
            return None
        examples = {"reports": allowance * 1_000_000 // max(costs)}
        if plan.price_cents and account.access.images != 0:
            examples.update({key: allowance // amount for key, amount in images.items() if amount <= allowance})
        row.update(workspaces=private_capacity(account), examples=examples)
    return quote


def _with_plan_models(price: dict, plan_id: PlanID, selected: set[str]) -> StoredPrice | None:
    """Apply one column of the access matrix to a validated, request-local admin snapshot."""
    ids = [key for key, _ in _LAYOUT]
    editable = {m["id"]: m for m in price["models"] if m["id"] not in _BASE_ROUTES}
    if not selected <= editable.keys():
        raise ValueError("unknown model")
    changed = False
    for key, row in editable.items():
        # A disabled row retains its last valid settings for the catalogue editor.
        # Its dormant assignments must never be revived by enabling just this plan.
        active = set(row.get("plan_ids") or ids[ids.index(row["min_plan"]):]) if row["enabled"] else set()
        if (key in selected) == (plan_id in active):
            continue
        changed = True
        if key in selected:
            active.add(plan_id)
        else:
            active.remove(plan_id)
        row["enabled"] = bool(active)
        if active:
            row["plan_ids"] = [pid for pid in ids if pid in active]
            row["min_plan"] = row["plan_ids"][0]
    return StoredPrice.model_validate(price) if changed else None


def provider_pricing(rpc) -> dict[str, str]:
    """Distinguish a missing rate from a temporary catalogue outage in admin."""
    from birds.harness import models
    from birds.web.cloud_usage import rate_id

    keys = (models.BIRD_35B.key, models.BIRD_35B_FACTORY.key)
    try:
        result = rpc("bird_cloud_pricing", {"op": "read", "p": {}}, timeout=1.5)
        if result.get("ok") is not True:
            return dict.fromkeys(keys, "unavailable")
        price = StoredPrice.model_validate(result["pricing"])
    except Exception:  # noqa: BLE001 - do not expose upstream responses or prevent restoring service
        return dict.fromkeys(keys, "unavailable")
    if not price.published:
        return dict.fromkeys(keys, "unpublished")
    rates = {m.id: "ready" if m.enabled else "disabled" for m in price.models}
    return {key: rates.get(rate_id(key), "missing") for key in keys}


def _drops_selected_provider(app, price: StoredPrice) -> bool:
    # bird35 is mandatory. The second tariff is optional only while the
    # corresponding provider is not explicitly selected for hosted traffic.
    from birds.harness import models
    from birds.web.model_switch import SwitchUnavailable

    if app.state.monthly_policy() != "check" or any(
            m.id == "bird-factory" and m.enabled for m in price.models):
        return False
    try:
        selected = app.state.hosted.switch.enabled(fresh=True)
    except SwitchUnavailable:
        return False  # keep the ability to publish a recovery configuration
    return bool(selected and models.BIRD_35B_FACTORY.key in selected and models.BIRD_35B.key not in selected)


class UsageRow(StrictRecord):
    id: ModelID
    measured: int = Field(ge=0)
    incomplete: int = Field(ge=0)
    prompt_tokens: int = Field(ge=0)
    completion_tokens: int = Field(ge=0)
    amount_micros: int = Field(ge=0)


class Month(StrictRecord):
    month: str = Field(pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$")
    models: list[UsageRow]
    images: int = Field(default=0, ge=0)
    image_unknown: int = Field(default=0, ge=0)
    image_amount_micros: int = Field(default=0, ge=0)
    amount_micros: int = Field(ge=0)


class Balance(StrictRecord):
    month: str = Field(pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$")
    plan_id: PlanID
    included_micros: int = Field(gt=0)
    remaining_micros: int = Field(ge=0)
    amount_micros: int = Field(ge=0)
    incomplete: bool

    @model_validator(mode="after")
    def consistent(self):
        if self.remaining_micros != max(0, self.included_micros - self.amount_micros):
            raise ValueError("inconsistent monthly balance")
        return self


class DetailedBalance(Balance, Month):
    pass


def admin_balances(rpc, members: dict[str, str], *, detail=False) -> dict:
    """Fetch only the authenticated admin page, never a request per user or an invented zero."""
    if not members or len(members) > 50:
        return {}
    try:
        result = rpc("bird_cloud_usage", {"op": "members", "p": {"uids": list(members)}}, timeout=2)
        if not isinstance(result, dict) or result.get("ok") is not True:
            return {}
        rows = result["members"]
        if not isinstance(rows, dict) or rows.keys() - members.keys():
            return {}
    except Exception:  # noqa: BLE001 - keep account management available during a reporting outage
        return {}
    balances = {}
    for uid, data in rows.items():
        try:
            # One-member pages can carry the breakdown. Only the detail route returns it.
            record = (DetailedBalance if len(members) == 1 else Balance).model_validate(data)
            if record.plan_id == members[uid]:
                balances[uid] = record.model_dump(include=None if detail else set(Balance.model_fields))
        except ValidationError:
            continue
    return balances


def published_catalogue(rpc) -> StoredPrice | None:
    try:
        result = rpc("bird_cloud_pricing", {"op": "public", "p": {}}, timeout=1.5)
        if result.get("ok") is True and result.get("pricing"):
            price = StoredPrice.model_validate(result["pricing"])
            if price.published:
                return price
    except Exception:  # noqa: BLE001 - the old quotas remain manageable without a published book
        pass
    return None


def image_progress(rpc, uid, offer, generation):
    """Image spending is a share of the same monthly allowance, already in the total.

    Validate the two snapshots against each other. A new receipt, a plan change or a
    UTC rollover between reads must never display figures from different months.
    """
    from birds.harness.imagegen import IMAGE_PUBLIC_NAME

    if not generation.get("eligible") or (offer and offer["plan_id"] == "free"):
        return {}
    summary = {"label": IMAGE_PUBLIC_NAME, "enabled": generation.get("enabled") is True,
               "count": None, "percent": None, "incomplete": True}
    out = {"images": summary}
    if not offer or offer.get("uid") != uid:
        return out
    row = admin_balances(rpc, {uid: offer["plan_id"]}, detail=True).get(uid)
    if not row or any(row[k] != offer[k] for k in ("month", "included_micros", "remaining_micros")):
        return out
    count, missing, amount = (row[k] for k in ("images", "image_unknown", "image_amount_micros"))
    if missing > count or amount > row["amount_micros"] or (count == missing) != (amount == 0):
        return out
    summary["count"] = count
    if not missing:
        summary.update(percent=min(100, amount * 10000 // row["included_micros"] / 100), incomplete=False)
    return out


def register(app, *, gate, rpc, api_error, audit, configured, metering=False):
    def query(op, edit: StoredPrice | None = None):
        change = edit.model_dump(exclude_none=True) if edit is not None else {}
        if edit is not None and edit.published and metering and configured and _drops_selected_provider(app, edit):
            raise api_error(422, "missing_provider_rate", "Keep a rate for the selected Bird35B provider.")
        if op == "public" and metering:
            result = rpc("bird_offer_snapshot", {}, timeout=1.5)
            if result == {"ok": False, "code": "conflict"}:
                result = rpc("bird_offer_snapshot", {}, timeout=1.5)
        else:
            result = rpc("bird_cloud_pricing", {"op": op, "p": change}, **({"timeout": 1.5} if op == "public" else {}))
        if not isinstance(result, dict) or result.get("ok") is not True:
            if edit is not None and isinstance(result, dict):
                if result.get("code") == "conflict":
                    raise api_error(409, "conflict", "pricing changed")
                if result.get("code") == "invalid":
                    raise api_error(422, "invalid", "invalid pricing")
            raise api_error(503, "unavailable", "pricing unavailable")
        if op == "public" and "pricing" in result and result["pricing"] is None:
            return {"ok": True, "pricing": None}
        try:
            price = StoredPrice.model_validate(result.get("pricing"))
        except ValidationError:
            raise api_error(503, "unavailable", "could not verify pricing") from None
        if op == "public":
            if not price.published:
                return {"ok": True, "pricing": None}
            try:
                quote = _offer_quote(price, result.get("offers")) if metering else price.public_quote()
            except ValidationError:
                raise api_error(503, "unavailable", "could not verify subscription terms") from None
            return {"ok": True, "pricing": quote}
        saved = price.model_dump(exclude_none=True)
        if edit is not None and saved != {**change, "version": edit.version + 1}:
            raise api_error(503, "unavailable", "could not verify pricing update")
        return {"ok": True, "pricing": saved}

    from . import model_energy

    model_energy.register(app, gate=gate, rpc=rpc, api_error=api_error, audit=audit, pricing=query)

    @app.get("/api/birdcloud/pricing", include_in_schema=False)
    def public_pricing():
        if not configured:
            return {"ok": True, "pricing": None}
        return query("public")

    def usage(params):
        result = rpc("bird_cloud_usage", {"op": "month", "p": params}, timeout=1.5)
        try:
            if isinstance(result, dict) and result.get("ok") is True:
                return Month.model_validate(result.get("usage")).model_dump()
        except ValidationError:
            pass
        raise api_error(503, "unavailable", "usage unavailable")

    if metering and configured:
        @app.get("/api/birdcloud/usage", include_in_schema=False)
        def my_usage(request: Request, summary: bool = False):
            from .accounts import require_user
            member = require_user(request)
            offer = app.state.monthly_offer(request)
            generation = getattr(app.state, "image_generation", None)
            images = image_progress(rpc, member.id, offer, generation(request)) if generation and not summary else {}
            return JSONResponse({"ok": True, "usage": public_usage(offer), **images,
                                 "account": {"email": member.email}},
                                headers={"Cache-Control": "private, no-store", "Vary": "Cookie"})

    @app.get("/api/admin/birdcloud/pricing", include_in_schema=False)
    def admin_pricing(request: Request):
        from .admin_images import active_rates

        gate(request)
        result = query("read")
        result["image_rates"] = active_rates(app.state.image_endpoints)
        partners = [m for m in result["pricing"]["models"] if m["id"].startswith("ext-")]
        if partners:
            from . import catalogue_backend

            # Inspect the configured route even when disabled. No network probe or stored change.
            result["configured_models"] = [
                m["id"] for m in partners if catalogue_backend.ready({**m, "enabled": True})
            ]
        if metering and configured:
            try:
                result["usage"] = usage({})
            except api_error:
                result["usage"] = None
        return result

    @app.post("/api/admin/birdcloud/pricing", include_in_schema=False)
    def edit_pricing(request: Request, body: StoredPrice):
        from .admin_images import active_rates

        session = gate(request, write=True)
        ok = False
        try:
            response = query("save", body)
            response["image_rates"] = active_rates(app.state.image_endpoints)
            ok = True
            return response
        finally:
            audit("cloud_pricing_save", session["via"], ok, version=body.version, published=body.published)

    @app.post("/api/admin/birdcloud/plans/{plan_id}/models", include_in_schema=False)
    def edit_plan_models(request: Request, plan_id: PlanID, body: PlanModels):
        session = gate(request, write=True)
        ok = False
        try:
            result = query("read")
            price = result["pricing"]
            if body.version != price["version"]:
                raise api_error(409, "conflict", "pricing changed")
            try:
                edit = _with_plan_models(price, plan_id, set(body.models))
            except ValueError:
                raise api_error(422, "invalid", "invalid plan model selection") from None
            # The save RPC compares the version again and query verifies the whole receipt.
            if edit is not None:
                result = query("save", edit)
            ok = True
            return result
        finally:
            audit("cloud_plan_models_save", session["via"], ok, version=body.version, public={"plan": plan_id})


def account_offer(rpc, uid):
    """Server-only entitlement, never trust plan id, prices or remaining funds from a client."""
    try:
        result = rpc("bird_cloud_usage", {"op": "offer", "p": {"uid": uid}})
        raw = result.get("offer") if isinstance(result, dict) and result.get("ok") is True else None
        if not isinstance(raw, dict):
            return None
        price = StoredPrice.model_validate(raw["pricing"])
        if not price.published:
            return None
        rank = {plan.id: i for i, plan in enumerate(price.plans)}
        plan_id = raw["plan_id"]
        index = rank[plan_id]
        included = price.plans[index].credit_cents * 10000
        left = raw["remaining_micros"]
        if (type(left) is not int or not 0 <= left <= included or raw["included_micros"] != included
                or not isinstance(raw["month"], str) or len(raw["month"]) != 7
                or type(raw.get("incomplete", False)) is not bool):
            return None
        # A member override replaces only optional routes. A disabled model or a missing
        # paid allowance stays unavailable, and every request still uses the published rates.
        selected = None
        if "allowed_models" in raw:
            selected = set(PlanModels(version=price.version, models=raw["allowed_models"]).models)
        rates = {m.id: m.model_dump(exclude_none=True) for m in price.models
                 if (m.available_to(plan_id) if selected is None or m.id in _BASE_ROUTES
                     else m.enabled and m.id in selected)}
        return {"uid": uid, "plan_id": plan_id, "version": price.version, "month": raw["month"],
                "remaining_micros": left, "included_micros": included, "rates": rates,
                "incomplete": raw.get("incomplete", False)}
    except Exception:  # noqa: BLE001 - malformed or unavailable entitlement never enables a paid route
        return None


def public_usage(offer):
    """Only the current month and progress leave the server. No balance or wholesale rates."""
    if not offer or not (total := offer.get("included_micros")):
        return None
    return {"month": offer["month"], "version": offer["version"], "simulation": True,
            **({"incomplete": True} if offer.get("incomplete") else {}),
            # Truncate rather than round. A partial allowance must never disable the last turn.
            "percent": ((total - offer["remaining_micros"]) * 10000 // total) / 100}
