"""Webinar sign-ups from the « À propos » site (docs/WEBINAR.md).

``POST /api/webinar`` takes an email, an optional name and organisation, the language and an explicit consent; the
server writes it to Bird's own database (Supabase, ``bird.webinar_registrations``) through the SQL function
``public.bird_webinar_register``, which only the server's secret key may call. The page never talks to Supabase (CSP:
the browser contacts no third party), the key never leaves the server, nothing is logged, and the answer is the same
whether the address was new or already registered (no enumeration). A hidden « website » field catches bots.
"""

from __future__ import annotations

import re
import time
from typing import Literal

from fastapi import Request
from pydantic import BaseModel, Field

EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$")
WEBINAR = "lancement"  # the launch webinar: one list for now, a slug per webinar later
TIMEOUT_S = 6.0


class WebinarBody(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    name: str | None = Field(default=None, max_length=120)
    organisation: str | None = Field(default=None, max_length=160)
    lang: Literal["fr", "en"] = "fr"
    consent: bool = False
    website: str | None = Field(default=None, max_length=200)  # honeypot: people never see it, bots fill it


def clean(text: str | None, limit: int) -> str | None:
    """One line of plain text: control characters and runs of spaces folded, trimmed, capped."""
    if not text:
        return None
    out = re.sub(r"[\x00-\x1f\x7f]+", " ", text)
    out = re.sub(r"\s+", " ", out).strip()
    return out[:limit] or None


class SupabaseWebinar:
    """``public.bird_webinar_register(reg jsonb)`` over PostgREST with the secret key (service role)."""

    def __init__(self, url: str, key: str, *, client=None, timeout: float = TIMEOUT_S):
        if not url.lower().startswith("https://") or not key:
            raise ValueError("the webinar store needs an https URL and a secret key")
        self.url, self._key, self.timeout = url.rstrip("/"), key, timeout
        self._client = client

    def _http(self):
        if self._client is None:
            import httpx

            # no proxy variables, no redirects: the request carries the database's secret key
            self._client = httpx.Client(timeout=self.timeout, follow_redirects=False, trust_env=False)
        return self._client

    def register(self, reg: dict) -> bool:
        """True when the address is new for this webinar. Raises on any failure (the caller answers 503)."""
        r = self._http().post(
            self.url + "/rest/v1/rpc/bird_webinar_register",
            json={"reg": reg},
            headers={"apikey": self._key, "Authorization": f"Bearer {self._key}"},
            timeout=self.timeout,
        )
        if r.status_code != 200:
            raise RuntimeError(f"store answered {r.status_code}")
        out = r.json()
        if not isinstance(out, dict) or out.get("ok") is not True:
            raise RuntimeError("unexpected store answer")
        return bool(out.get("new"))


def store_from(s):
    """Bird's Supabase database when configured (BIRD_SUPABASE_URL + BIRD_SUPABASE_SECRET_KEY), else None."""
    try:
        if getattr(s, "supabase_url", None) and getattr(s, "supabase_secret_key", None):
            return SupabaseWebinar(s.supabase_url, s.supabase_secret_key)
    except ValueError:
        return None
    return None


def mount(app, s, *, same_origin, client_ip, api_error, limiter) -> None:
    """``POST /api/webinar`` and ``GET /api/webinar`` (whether sign-ups are open here)."""
    app.state.webinar_store = store_from(s)

    @app.get("/api/webinar")
    def webinar_open() -> dict:
        return {"open": app.state.webinar_store is not None}

    @app.post("/api/webinar")
    def webinar_register(body: WebinarBody, request: Request) -> dict:
        same_origin(request)
        if not limiter.allow(client_ip(request)):
            raise api_error(429, "rate_limited", "too many requests, wait a minute")
        if body.website:  # a bot filled the hidden field: the same answer as a success, nothing stored
            return {"ok": True}
        email = (body.email or "").strip().lower()
        if not EMAIL.match(email):
            raise api_error(422, "bad_email", "this email address does not look valid")
        if not body.consent:
            raise api_error(422, "no_consent", "consent is required")
        store = app.state.webinar_store
        if store is None:
            raise api_error(503, "closed", "webinar sign-ups are not open on this server")
        reg = {
            "webinar": WEBINAR,
            "email": email,
            "name": clean(body.name, 120),
            "organisation": clean(body.organisation, 160),
            "lang": body.lang,
            "consent": True,
            "at": int(time.time()),
        }
        try:
            store.register(reg)
        except Exception:  # noqa: BLE001 - never the store's words or the key in an answer
            raise api_error(503, "unavailable", "sign-ups are unavailable right now, try again shortly") from None
        return {"ok": True}  # the same whether the address was new or known: no enumeration

