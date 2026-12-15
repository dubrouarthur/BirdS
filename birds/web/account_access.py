"""Per-member exceptions to the assigned offer, never identity or admin privileges."""
from __future__ import annotations

from fastapi import Request
from pydantic import BaseModel, ConfigDict, Field, model_validator

from . import cloud_pricing
from .subscriptions import Access, Limit, Limits, Slug


class Overrides(Access):
    daily_messages: Limit | None = None
    daily_agent: Limit | None = None
    models: list[cloud_pricing.ModelID] | None = Field(default=None, max_length=31)

    @model_validator(mode="after")
    def check_fields(self):
        if any(getattr(self, key) is None for key in self.model_fields_set):
            raise ValueError("omit a setting to inherit it")
        if self.models is not None:
            cloud_pricing.PlanModels(version=1, models=self.models)
        if self.sandbox is False and self.sandbox_limit is not None:
            raise ValueError("cannot allocate private machines when disabled")
        return self


class Edit(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    plan_id: Slug
    version: int = Field(ge=0, le=2_147_483_646)
    overrides: Overrides


class Choice(BaseModel):
    model_config = ConfigDict(strict=True)
    id: cloud_pricing.ModelID
    label: str = Field(min_length=1, max_length=48)
    min_plan: cloud_pricing.PlanID = "free"
    plan_ids: list[cloud_pricing.PlanID] | None = None
    enabled: bool

    def summary(self, plan_id):
        if not self.enabled or self.id in cloud_pricing._BASE_ROUTES:
            raise ValueError
        included = cloud_pricing.includes_plan(plan_id, self.min_plan, self.plan_ids)
        return {"id": self.id, "label": self.label, "included": included}


def _describe(row, monthly, edit):
    plan = Limits.model_validate(row["plan"])
    version = row["version"]
    if plan.tier == "anon" or plan.id == "anon" or type(version) is not int or version < 0:
        raise ValueError
    overrides = Overrides.model_validate(row["overrides"]).model_dump(exclude_unset=True)
    if edit and (plan.id != edit.plan_id or version != edit.version + 1
                 or overrides != edit.overrides.model_dump(exclude_unset=True)):
        raise ValueError
    choices = [Choice.model_validate(item).summary(plan.id) for item in row["models"]]
    included = [item["id"] for item in choices if item["included"]]
    base = plan.model_dump()
    effective = dict(base["access"], daily_messages=plan.messages, daily_agent=plan.agent, models=included)
    effective.update(overrides)
    for access in (base["access"], effective):
        if not plan.price_cents or plan.id == "free" or access["sandbox"] is False:
            access["sandbox_limit"] = None
        elif access["sandbox_limit"] is None:
            access["sandbox_limit"] = {"pro": 4, "max": 6}.get(plan.id, 2)
    effective["models"] = [item["id"] for item in choices if item["id"] in effective["models"]]
    return dict(ok=True, plan=base, version=version, overrides=overrides, models=choices,
                effective=effective, monthly=monthly)


def register(app, accounts, catalogue, *, gate, uid_of, audit):
    route = "/api/admin/users/{uid}/access"

    def query(uid, edit=None):
        monthly = app.state.monthly_policy() == "check"
        params = {"uid": uid, "defaults": {k: {"messages": m, "agent": a} for k, (m, a) in catalogue.defaults.items()}}
        if edit is not None:
            params.update(edit.model_dump(exclude_unset=True))
            if monthly and {"daily_agent", "daily_messages"}.intersection(params["overrides"]):
                raise catalogue.error(422, "invalid", "monthly billing uses the credit allowance")
        row = catalogue.rpc("bird_account_access", {"op": "save" if edit else "read", "p": params})
        if not isinstance(row, dict) or row.get("ok") is not True:
            code = row.get("code") if isinstance(row, dict) else None
            errors = {"conflict": 409, "invalid": 422, "not_found": 404}
            if not isinstance(code, str) or code not in errors:
                code = "unavailable"
            raise catalogue.error(errors.get(code, 503), code, "account permissions could not be verified")
        try:
            return _describe(row, monthly, edit)
        except (ValueError, KeyError, TypeError):
            raise catalogue.error(503, "unavailable", "invalid account permissions receipt") from None

    @app.get(route, include_in_schema=False)
    def read(request: Request, uid: str):
        gate(request)
        return query(uid_of(uid))

    @app.post(route, include_in_schema=False)
    def update(request: Request, uid: str, body: Edit):
        session = gate(request, write=True)
        uid, ok = uid_of(uid), False
        try:
            response = query(uid, body)
            ok = True
            return response
        finally:
            accounts.forget_member(uid)
            audit("account_access", session["via"], ok, uid, version=body.version)
