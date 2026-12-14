"""BirdCloud quotes. An explicit, versioned publication, independent of entitlements and API credits.

The unit for a rate is one micro-euro per *million* tokens. Never round a request to
cents or pass a browser estimate to a payment provider. No payment is taken here.
"""
from __future__ import annotations

from fractions import Fraction
from typing import Annotated, Literal

from fastapi import Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

Micros = Annotated[int, Field(ge=1, le=100_000_000_000)]
Cents = Annotated[int, Field(ge=1, le=10_000_000)]
_LAYOUT = [("free", 1), ("essential", 12), ("plus", 1), ("pro", 1)]
# Price policy for this release. Cost in micro-EUR per million tokens, with USD at parity.
_INPUT, _OUTPUT = 60_000, 360_000
_VAT_FACTOR = Fraction(120, 100)
_CARD_RATE = Fraction(22, 1000)
_FIXED_CENTS = 25
_TARGET = Fraction(60, 100)
_OPERATIONS = Fraction(10, 100)
_CREDIT_CENTS = Fraction(4000 * _INPUT + 1000 * _OUTPUT, 10_000_000_000)


class Bundle(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    id: Literal["free", "essential", "plus", "pro"]
    price_cents: int = Field(ge=0, le=10_000_000)
    credits: int = Field(ge=1, le=1_000_000)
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


class PriceEdit(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    input_micros: Micros
    output_micros: Micros
    topup_cents: Cents
    published: bool
    version: int = Field(ge=1, le=2_147_483_647)
    plans: list[Bundle] | None = Field(default=None, min_length=4, max_length=4)

    @field_validator("plans")
    @classmethod
    def fixed_layout(cls, plans):
        if plans is None or [(p.id, p.months) for p in plans] != _LAYOUT:
            raise ValueError("invalid bundle order or billing period")
        return plans


class StoredPrice(PriceEdit):
    plans: list[Bundle] = Field(min_length=4, max_length=4)


def meets_margin(price: StoredPrice) -> bool:
    """Conservative product mix, no cache discount. Protect both extremes of pay-as-you-go.

    Compare exact rational amounts and use the minimum top-up, where the fee weighs most.
    Simulate every bundle at full use, both individually and including free accounts.
    """
    fee = _CARD_RATE + Fraction(_FIXED_CENTS, price.topup_cents)
    for cost, rate in ((_INPUT, price.input_micros), (_OUTPUT, price.output_micros)):
        if _VAT_FACTOR * (fee + Fraction(cost, rate)) + _OPERATIONS > 1 - _TARGET:
            return False
    revenue = costs = 0
    for plan, reserve, count in zip(price.plans, (2, 10, 50, 200), (900, 60, 30, 10), strict=True):
        net = plan.price_cents / _VAT_FACTOR
        direct = reserve + plan.credits * _CREDIT_CENTS
        if net:
            direct += _CARD_RATE * plan.price_cents + Fraction(_FIXED_CENTS, plan.months)
            if direct > net * (1 - _TARGET):
                return False
        revenue += count * net
        costs += count * direct
    return costs <= revenue * (1 - _TARGET)


def register(app, *, gate, rpc, api_error, audit, configured):
    def query(op, edit: PriceEdit | None = None):
        change = edit.model_dump(exclude_unset=True) if edit is not None else {}
        if edit is not None and edit.published:
            if edit.plans is None:
                # Check the precise bundle snapshot being published. SQL also compares the
                # version at insert time so a concurrent edit cannot change the assumptions.
                current = query("read")["pricing"]
                if current["version"] != edit.version:
                    raise api_error(409, "conflict", "pricing changed")
                change["plans"] = current["plans"]
            if not meets_margin(StoredPrice.model_validate(change)):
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
            return {"ok": True, "pricing": price.model_dump(
                include={"input_micros", "output_micros", "topup_cents", "plans"})}
        saved = price.model_dump()
        if edit is not None:
            if price.version != edit.version + 1 or any(saved[k] != v for k, v in change.items() if k != "version"):
                raise api_error(503, "unavailable", "could not verify pricing update")
        return {"ok": True, "pricing": saved}

    @app.get("/api/birdcloud/pricing", include_in_schema=False)
    def public_pricing():
        if not configured:
            return {"ok": True, "pricing": None}
        return query("public")

    @app.get("/api/admin/birdcloud/pricing", include_in_schema=False)
    def admin_pricing(request: Request):
        gate(request)
        return query("read")

    @app.post("/api/admin/birdcloud/pricing", include_in_schema=False)
    def edit_pricing(request: Request, body: PriceEdit):
        session = gate(request, write=True)
        ok = False
        try:
            response = query("save", body)
            ok = True
            return response
        finally:
            audit("cloud_pricing_save", session["via"], ok, version=body.version, published=body.published)
