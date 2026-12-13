"""One-time browser handoff for Office hosts that cannot share Bird cookies.

The pane keeps a random verifier. The browser sees only its digest and must
explicitly consent as the account shown. Only a sealed, Office-scoped delegation
crosses instances. No browser session, document or model call is involved.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
from typing import Annotated, Literal

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import Request
from pydantic import BaseModel, ConfigDict, Field

from . import tokens

_Hex = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]


class _Attempt(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    host: Literal["excel", "powerpoint", "word"]
    started: int = Field(ge=0, le=9999999999)


class Identify(_Attempt):
    challenge: _Hex


class Approval(Identify):
    confirmation: _Hex


class Claim(_Attempt):
    verifier: _Hex


def register(app, settings, accounts, check_request, authenticate, issue, access, error):
    state = app.state
    key = hmac.digest(settings.signing_secret, b"bird/office-handoff/v1", "sha256")
    box = AESGCM(key)

    def binding(body, challenge):
        now = state.quota_clock()
        if not -60 <= now - body.started < 180:
            raise error(410, "expired", "restart from Office")
        return hashlib.sha256(f"{body.host}/{body.started}/{challenge}".encode()).hexdigest()

    def confirmation(ref, member):
        return hmac.digest(key, f"approve/{ref}/{member.id}".encode(), "sha256").hex()

    def rpc(op, ref, sealed=None):
        try:
            result = accounts.auth.rpc("bird_office_pair", {"op": op, "challenge": ref, "sealed": sealed},
                                       timeout=3.0)
        except Exception:
            # Never include transport errors, RPC bodies or credentials in a public response.
            raise error(503, "unavailable", "pairing unavailable") from None
        if not isinstance(result, dict):
            raise error(503, "unavailable", "pairing unavailable")
        if result.get("status") == "used":
            raise error(410, "expired", "restart from Office")
        return result

    @app.post("/api/microsoft365/pair/identify")
    def identify(request: Request, body: Identify):
        check_request(request, pairing=True)
        ref = binding(body, body.challenge)
        member = state.account_of(request)
        if member is None:
            return {"providers": state.sso.public()["sso"]}
        return {"email": member.email, "confirmation": confirmation(ref, member)}

    @app.post("/api/microsoft365/pair/approve")
    def approve(request: Request, body: Approval):
        member, admin = authenticate(request, pairing=True)
        ref = binding(body, body.challenge)
        if not hmac.compare_digest(body.confirmation, confirmation(ref, member)):
            raise error(409, "changed", "check the signed-in account")
        nonce = secrets.token_bytes(12)
        sealed = nonce + box.encrypt(nonce, issue(member, admin, body.host).encode(), ref.encode())
        if rpc("approve", ref, sealed.hex()).get("status") != "approved":
            raise error(503, "unavailable", "pairing unavailable")
        return {"status": "approved"}

    @app.post("/api/microsoft365/pair/claim")
    def claim(request: Request, body: Claim):
        check_request(request, pairing=True)
        ref = binding(body, hashlib.sha256(body.verifier.encode()).hexdigest())
        result = rpc("take", ref)
        if result.get("status") == "pending":
            return {"status": "pending"}
        try:
            if result.get("status") != "ready":
                raise ValueError
            raw = bytes.fromhex(result["sealed"])
            code = box.decrypt(raw[:12], raw[12:], ref.encode()).decode("ascii")
        except (KeyError, ValueError, TypeError, InvalidTag):
            raise error(503, "unavailable", "pairing unavailable") from None
        now = state.quota_clock()
        access(settings, state.account_of(request), code, now, error, body.host)
        ttl = int((tokens.expiry(code[4:]) or 0) - now)
        if ttl <= 0:
            raise error(410, "expired", "restart from Office")
        return {"status": "ready", "code": code, "expires_in": ttl}
