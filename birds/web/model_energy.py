"""Versioned inference estimates, deliberately independent of billing."""
from __future__ import annotations

import threading
import time
from typing import Annotated

from fastapi import Request
from pydantic import BaseModel, ConfigDict, Field, model_validator

from birds.harness.meter import estimate_tokens

from .cloud_usage import rate_id


# A scenario for routes without a calibration, NOT a claim about the provider's hardware.
# Single active A100 SXM, 300 W assumed (75% of 400 W), PUE 1.15. Assume
# 4,000 uncached input tokens/s and 100 generated tokens/s (aggregate throughput).
def _rate(tokens_per_second: int) -> float:
    return round(300 * 1.15 * 1000 / (3600 * tokens_per_second), 3)


A100 = {"wh_per_1k_in": _rate(4000), "wh_per_1k_out": _rate(100), "profile": "a100"}
BIRD35 = {"bird-35b", "bird-35b-fast", "bird-35b-factory"}
FRANCE = 29.0  # RTE, Bilan électrique 2025, life cycle. Same as static/footprint-data.js.
Unit = Annotated[float, Field(strict=True, ge=0.000001, le=10000, allow_inf_nan=False)]


class Profile(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    model_id: str = Field(pattern=r"^[a-z][a-z0-9-]{0,47}$")
    revision: int = Field(ge=0, le=2_147_483_646)
    wh_per_1k_in: Unit | None
    wh_per_1k_out: Unit | None

    @model_validator(mode="after")
    def paired(self):
        if (self.wh_per_1k_in is None) != (self.wh_per_1k_out is None):
            raise ValueError("both coefficients are required")
        return self


class Profiles:
    """One short-lived snapshot per app. A database outage must not interrupt a turn."""

    def __init__(self, rpc=None):
        self.rpc = rpc
        self.lock = threading.Lock()
        self.expiry = 0.0
        self.rows = {}

    def snapshot(self, *, fresh=False):
        if not self.rpc:
            if fresh:
                raise RuntimeError("unavailable")
            return {}
        if not fresh and self.expiry > time.monotonic():
            return self.rows
        with self.lock:
            if not fresh and self.expiry > time.monotonic():
                return self.rows
            try:
                result = self.rpc("bird_model_energy", {"op": "read", "p": {}})
                if result["ok"] is not True:
                    raise ValueError("unavailable")
                parsed = [Profile.model_validate(row) for row in result["profiles"]]
            except Exception:
                if fresh:
                    raise
                self.expiry = time.monotonic() + 5
            else:
                self.rows = {r.model_id: r for r in parsed}
                self.expiry = time.monotonic() + 30
        return self.rows

    def invalidate(self):
        with self.lock:
            self.expiry = 0.0


def coefficients(key, rows, calibrated):
    row = rows.get(rate_id(key))
    if row and row.wh_per_1k_in is not None:
        return {"wh_per_1k_in": row.wh_per_1k_in, "wh_per_1k_out": row.wh_per_1k_out, "profile": "operator"}
    if key in BIRD35 and not calibrated:
        return A100
    return None


def describe(models, rows):
    for model in models:
        energy = model.get("energy") or {}
        rates = coefficients(model["id"], rows, energy.get("status") in ("measured", "estimated"))
        if rates and energy.get("status") != "measured":
            model["energy"] = {**rates, "status": "estimated", "sources": []}


def enrich(event, key, rows):
    if (event.get("type") != "usage" or event.get("energy_kind") == "measured"
            or event.get("tokens_kind") == "scripted" or event.get("energy_source") == "memo"):
        return event
    rates = coefficients(key, rows, event.get("energy_wh") is not None)
    if not rates:
        return event
    tin, tout = event.get("prompt_tokens"), event.get("completion_tokens")
    if any(type(n) is not int or not 0 <= n <= 10**12 for n in (tin, tout)) or not (tin or tout):
        return event
    cached = event.get("cached_tokens")
    estimate = estimate_tokens(
        tin, tout, cached=cached if type(cached) is int else 0, model=key,
        wh_per_1k_in=rates["wh_per_1k_in"], wh_per_1k_out=rates["wh_per_1k_out"],
        exact=event.get("tokens_kind") == "counted",
    )
    estimate["energy_basis"]["profile"] = rates["profile"]
    estimate["energy_source"] = "A100 scenario" if rates["profile"] == "a100" else "Operator token estimate"
    return {**event, **estimate, "co2_g": None}


def carbon(event, intensity):
    """Keep sub-milligram answers visible. Retain the assumption in the signed receipt."""
    if event.get("energy_wh") is None or event.get("energy_kind") not in ("estimated", "measured"):
        return {**event, "energy_wh": None, "energy_kind": None, "co2_g": None}
    grid = FRANCE if intensity is None else intensity
    basis = {**(event.get("energy_basis") or {}), "grid_g_per_kwh": grid,
             "grid_reference": "fr-rte-2025" if intensity is None else "operator"}
    return {**event, "energy_basis": basis, "co2_g": event["energy_wh"] * grid / 1000}


def register(app, *, gate, rpc, api_error, audit, pricing):
    endpoint = "/api/admin/birdcloud/energy"

    @app.get(endpoint, include_in_schema=False)
    def read_energy(request: Request):
        gate(request)
        try:
            saved = app.state.energy_profiles.snapshot(fresh=True)
        except Exception:
            raise api_error(503, "unavailable", "energy profiles unavailable") from None
        return {"ok": True, "profiles": [r.model_dump() for r in saved.values()], "scenario": A100}

    @app.post(endpoint, include_in_schema=False)
    def save_energy(request: Request, body: Profile):
        session = gate(request, write=True)
        ok = False
        try:
            if body.model_id not in {m["id"] for m in pricing("read")["pricing"]["models"]}:
                raise api_error(422, "invalid", "unknown model")
            result = rpc("bird_model_energy", {"op": "save", "p": body.model_dump()})
            if isinstance(result, dict) and result.get("code") == "conflict":
                raise api_error(409, "conflict", "energy profile changed")
            expected = {**body.model_dump(), "revision": body.revision + 1}
            if not isinstance(result, dict) or result.get("ok") is not True or result.get("profile") != expected:
                raise api_error(503, "unavailable", "energy profile not confirmed")
            app.state.energy_profiles.invalidate()
            ok = True
            return {"ok": True, "profile": expected}
        finally:
            audit("model_energy_save", session["via"], ok, version=body.revision)
