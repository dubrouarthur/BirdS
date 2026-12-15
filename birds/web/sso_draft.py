"""One unsent question, scoped to a tab during a top-level sign-in redirect."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
import zlib

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from .accounts import Window
from .quota import network

_PATH = "/api/auth/sso/draft"
_TTL = 600


class Tab(BaseModel):
    tab: str = Field(pattern=r"^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$")

    def cookie(self):
        return "bird_pending_" + hashlib.sha256(self.tab.encode()).hexdigest()[:24]


class Draft(Tab):
    text: str = Field(min_length=1, max_length=32000, repr=False)


def register(app, sso, *, client_ip, api_error, same_origin):
    if not sso.enabled:
        return
    cipher = AESGCM(hmac.digest(sso.key, b"single-draft-v1", "sha256"))
    attempts = Window(30, 60)

    def guard(request):
        same_origin(request)
        if not request.headers.get("origin") or not request.headers.get("content-type", "").startswith("application/json"):
            raise api_error(403, "cross_origin", "same origin required")
        if not attempts.allow(network(client_ip(request))):
            raise api_error(429, "busy", "too many attempts")

    def response(request, body, result, value=""):
        r = JSONResponse(result, headers={"Cache-Control": "no-store"})
        secure = request.url.scheme == "https" or request.headers.get("x-forwarded-proto", "").startswith("https")
        r.set_cookie(body.cookie(), value, path=_PATH, max_age=_TTL if value else 0,
                     secure=secure, httponly=True, samesite="strict")
        return r

    @app.post(_PATH, include_in_schema=False)
    def keep_draft(body: Draft, request: Request):
        guard(request)
        nonce = secrets.token_bytes(12)
        plain = json.dumps([int(time.time()) + _TTL, body.text], ensure_ascii=False).encode()
        raw = nonce + cipher.encrypt(nonce, zlib.compress(plain), body.tab.encode())
        value = base64.urlsafe_b64encode(raw).decode()
        if len(value) > 3500:
            raise api_error(413, "draft_too_long", "keep this tab open")
        return response(request, body, {"ok": True}, value)

    @app.post(_PATH + "/take", include_in_schema=False)
    def take_draft(body: Tab, request: Request):
        guard(request)
        value = request.cookies.get(body.cookie(), "")
        text = ""
        if 32 < len(value) <= 3500:
            try:
                raw = base64.b64decode(value, altchars=b"-_", validate=True)
                payload = cipher.decrypt(raw[:12], raw[12:], body.tab.encode())
                deadline, draft = json.loads(zlib.decompress(payload))
                if time.time() < deadline:
                    text = draft
            except (ValueError, InvalidTag, zlib.error):
                pass
        return response(request, body, {"text": text})
