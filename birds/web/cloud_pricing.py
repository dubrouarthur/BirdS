"""Versioned BirdCloud quotes. One credit is one euro including VAT.

Both rates and supplier costs use micro-euros per million tokens. A token priced
at one such unit costs one pico-euro. No rounding per request, no payment here.
"""
from __future__ import annotations

from fractions import Fraction
from typing import Annotated, Literal

from fastapi import Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

Micros = Annotated[int, Field(ge=1, le=100_000_000_000)]
Cents = Annotated[int, Field(ge=1, le=10_000_000)]
ModelID = Annotated[str, Field(pattern=r"^[a-z][a-z0-9-]{0,47}$")]
_LAYOUT = [("free", 1), ("essential", 12), ("plus", 1), ("pro", 1), ("max", 1)]
PlanID = Literal["free", "essential", "plus", "pro", "max"]
_VAT_FACTOR = Fraction(120, 100)
_CARD_RATE = Fraction(22, 1000)
_FIXED_CENTS = 25
_TARGET = Fraction(60, 100)
_OPERATIONS = Fraction(10, 100)


class StrictRecord(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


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

    @property
    def cost_ratio(self) -> Fraction:
        return max(Fraction(self.cost_input_micros, self.input_micros),
                   Fraction(self.cost_output_micros, self.output_micros),
                   Fraction(self.cost_cached_input_micros or 0, self.cached_input_micros or 1))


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
        return {"topup_cents": self.topup_cents, "plans": [p.model_dump(exclude={"credit_cents"}) for p in self.plans],
                "models": [m.model_dump(exclude_none=True, include={
                    "id", "label", "min_plan", "input_micros", "output_micros", "cached_input_micros"})
                           for m in self.models if m.enabled]}


def meets_margin(price: StoredPrice) -> bool:
    """Full use of every plan on the least profitable model and token direction.

    Use exact arithmetic even at the boundary, with no savings assumed from cache hits.
    The minimum top-up carries the largest share of the fixed transaction fee.
    """
    worst = max(m.cost_ratio for m in price.models if m.enabled)
    fee = _CARD_RATE + Fraction(_FIXED_CENTS, price.topup_cents)
    if _VAT_FACTOR * (fee + worst) + _OPERATIONS > 1 - _TARGET:
        return False
    revenue = costs = 0
    for plan, reserve, count in zip(price.plans, (2, 10, 50, 200, 1500), (900, 60, 30, 10, 1), strict=True):
        net = plan.price_cents / _VAT_FACTOR
        direct = reserve + plan.credit_cents * worst
        if net:
            direct += _CARD_RATE * plan.price_cents + Fraction(_FIXED_CENTS, plan.months)
            if direct > net * (1 - _TARGET):
                return False
        revenue += count * net
        costs += count * direct
    return costs <= revenue * (1 - _TARGET)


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


def register(app, *, gate, rpc, api_error, audit, configured, metering=False):
    def query(op, edit: StoredPrice | None = None):
        change = edit.model_dump(exclude_none=True) if edit is not None else {}
        if edit is not None and edit.published and not meets_margin(edit):
            raise api_error(422, "margin", "pricing falls below the 60% target")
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
            if not price.published or not meets_margin(price):
                return {"ok": True, "pricing": None}
            return {"ok": True, "pricing": price.public_quote()}
        saved = price.model_dump(exclude_none=True)
        if edit is not None and saved != {**change, "version": edit.version + 1}:
            raise api_error(503, "unavailable", "could not verify pricing update")
        return {"ok": True, "pricing": saved}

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
        def my_usage(request: Request):
            from .accounts import require_user
            require_user(request)
            return {"ok": True, "usage": public_usage(app.state.cloud_offer(request))}

    @app.get("/api/admin/birdcloud/pricing", include_in_schema=False)
    def admin_pricing(request: Request):
        gate(request)
        result = query("read")
        if metering and configured:
            try:
                result["usage"] = usage({})
            except api_error:
                result["usage"] = None
        return result

    @app.post("/api/admin/birdcloud/pricing", include_in_schema=False)
    def edit_pricing(request: Request, body: StoredPrice):
        session = gate(request, write=True)
        ok = False
        try:
            response = query("save", body)
            ok = True
            return response
        finally:
            audit("cloud_pricing_save", session["via"], ok, version=body.version, published=body.published)


def account_offer(rpc, uid):
    """Server-only entitlement, never trust plan id, prices or remaining funds from a client."""
    try:
        result = rpc("bird_cloud_usage", {"op": "offer", "p": {"uid": uid}})
        raw = result.get("offer") if isinstance(result, dict) and result.get("ok") is True else None
        if not isinstance(raw, dict):
            return None
        price = StoredPrice.model_validate(raw["pricing"])
        if not price.published or not meets_margin(price):
            return None
        rank = {plan.id: i for i, plan in enumerate(price.plans)}
        plan_id = raw["plan_id"]
        index = rank[plan_id]
        included = price.plans[index].credit_cents * 10000
        left = raw["remaining_micros"]
        if (type(left) is not int or not 0 <= left <= included or raw["included_micros"] != included
                or not isinstance(raw["month"], str) or len(raw["month"]) != 7):
            return None
        rates = {m.id: m.model_dump(exclude_none=True) for m in price.models
                 if m.enabled and rank[m.min_plan] <= index}
        return {"uid": uid, "plan_id": plan_id, "version": price.version, "month": raw["month"],
                "remaining_micros": left, "included_micros": included, "rates": rates}
    except Exception:  # noqa: BLE001 - malformed or unavailable entitlement never enables a paid route
        return None


def public_usage(offer):
    """Only the current month and progress leave the server. No balance or wholesale rates."""
    if not offer or not (total := offer.get("included_micros")):
        return None
    return {"month": offer["month"], "version": offer["version"], "simulation": True,
            "percent": (total - offer["remaining_micros"]) * 100 // total}
