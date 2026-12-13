"""« Nous écrire » and one-time reminders when Bird returns (beta-pause.js, docs/ADMIN.md « Messages »).

``POST /api/contact`` takes a message (10 to 4,000 characters), an optional reply address and name, the language,
an optional newsletter opt-in and a hidden « website » field that catches bots. Same origin only, 3 sends a minute
per address (per instance), plain text only: control characters, invisible and bidi characters are removed, nothing is ever rendered as HTML.

Where a message goes, never lost:

1. **Bird's database** (Supabase, ``bird.contact_messages``, deploy/supabase/migrations/0017_contact_messages.sql)
   through the service-only functions ``public.bird_contact`` and ``public.bird_contact_inbox``. The owner reads
   them in the console (/admin, tab « Contacts et prospects »), kept one year then purged.
2. **An e-mail to the owner** when a provider is configured: Resend's HTTPS API (``api.resend.com``) with
   ``BIRD_RESEND_API_KEY``, to ``BIRD_CONTACT_TO`` (default: the first ``BIRD_ADMIN_EMAILS``), from
   ``BIRD_CONTACT_FROM``; the visitor's address goes in ``reply_to``. The request goes through Bird's egress guard
   (one fixed host, port 443, public addresses only, no redirect, no proxy variables).

For ordinary messages either channel is enough. An explicit newsletter opt-in requires a confirmed database
receipt on the same message. A reminder also requires a receipt and sends no email. The owner's address is never
in a page or an answer. ``GET /api/contact`` says only whether the form is open. Nothing personal is logged.
"""

from __future__ import annotations

import re
import threading
import time
from collections import deque
from typing import Literal
from uuid import UUID

from fastapi import Request
from pydantic import BaseModel, ConfigDict, Field

from .accounts import clean_email
from .webinar import EMAIL, clean

MESSAGE_MIN, MESSAGE_MAX = 10, 4000
NAME_MAX, EMAIL_MAX = 120, 254
TIMEOUT_S = 6.0
RESEND_URL = "https://api.resend.com/emails"
RESEND_HOST = "api.resend.com"
DEFAULT_FROM = "Bird <onboarding@resend.dev>"  # Resend's test sender: it delivers to the account's own address only
MAILS_PER_HOUR = 60  # e-mails sent by one instance in an hour; past it the message is stored only

# C0/C1 controls except the line break and the tab, then the invisible and direction-changing characters a message
# could use to hide or reorder text in the owner's mailbox or console
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")
_INVISIBLE = re.compile(r"[​-‏‪-‮⁠-⁤⁦-⁩﻿­]")


def clean_message(text: str | None) -> str:
    """Plain text over several lines: CR/LF folded to LF, controls and invisible characters removed, spaces at the
    ends of lines trimmed, at most two blank lines in a row."""
    out = (text or "").replace("\r\n", "\n").replace("\r", "\n").replace("\t", " ")
    out = _INVISIBLE.sub("", _CONTROL.sub("", out))
    out = "\n".join(line.rstrip() for line in out.split("\n"))
    out = re.sub(r"\n{3,}", "\n\n", out)
    return out.strip()


def clean_line(text: str | None, limit: int) -> str | None:
    return clean(_INVISIBLE.sub("", text or ""), limit)


def reminder_email(value: str) -> str | None:
    """A single reply address. Reject pasted address lists, controls and invisible characters."""
    email = clean_email(value)
    if not email or not EMAIL.fullmatch(email) or not value.isprintable():
        return None
    local = email.split("@", 1)[0]
    if local.startswith(".") or local.endswith(".") or ".." in local or re.search(r'[(),:;<>@"\[\]\\]', local):
        return None
    return email


class ContactBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: str = Field(max_length=MESSAGE_MAX * 2)  # checked again once cleaned (10 to 4,000 characters)
    email: str | None = Field(default=None, max_length=EMAIL_MAX + 10)
    name: str | None = Field(default=None, max_length=NAME_MAX * 2)
    lang: Literal["fr", "en"] = "fr"
    newsletter: bool = Field(default=False, strict=True)
    website: str | None = Field(default=None, max_length=200)  # honeypot: people never see it, bots fill it


class ReminderBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    kind: Literal["reminder"]
    email: str = Field(max_length=EMAIL_MAX + 10)
    lang: Literal["fr", "en"]
    newsletter: bool
    website: str = Field(default="", max_length=200)


class SupabaseContact:
    """``public.bird_contact(op text, args jsonb)`` over PostgREST with the secret key (service role)."""

    def __init__(self, url: str, key: str, *, client=None, timeout: float = TIMEOUT_S):
        if not url.lower().startswith("https://") or not key:
            raise ValueError("the contact store needs an https URL and a secret key")
        self.url, self._key, self.timeout = url.rstrip("/"), key, timeout
        self._client = client

    def __repr__(self) -> str:  # never the key
        return "SupabaseContact()"

    def _http(self):
        if self._client is None:
            import httpx

            self._client = httpx.Client(timeout=self.timeout, follow_redirects=False, trust_env=False)
        return self._client

    def call(self, op: str, args: dict):
        function = "bird_contact_inbox" if op in ("reminder", "message_newsletter") else "bird_contact"
        r = self._http().post(
            self.url + "/rest/v1/rpc/" + function,
            json={"op": op, "args": args},
            headers={"apikey": self._key, "Authorization": f"Bearer {self._key}"},
            timeout=self.timeout,
        )
        if r.status_code != 200:
            raise RuntimeError(f"store answered {r.status_code}")
        return r.json()

    def add(self, row: dict) -> str | None:
        out = self.call("add", row)
        if not isinstance(out, dict) or out.get("ok") is not True:
            raise RuntimeError("unexpected store answer")
        return out.get("id") if isinstance(out.get("id"), str) else None

    def add_with_newsletter(self, row: dict) -> str:
        # A distinct operation makes older stores fail closed instead of ignoring the opt-in.
        out = self.call("message_newsletter", {**row, "newsletter": True})
        mid = out.get("id") if isinstance(out, dict) and out.get("ok") is True else None
        if not isinstance(mid, str) or str(UUID(mid)) != mid.lower() or out.get("newsletter") is not True:
            raise RuntimeError("unconfirmed message or consent")
        return mid

    def reminder(self, email: str, lang: str, newsletter: bool) -> None:
        out = self.call("reminder", {"email": email, "lang": lang, "newsletter": newsletter})
        mid = out.get("id") if isinstance(out, dict) and out.get("ok") is True else None
        if not isinstance(mid, str) or str(UUID(mid)) != mid.lower():
            raise RuntimeError("unconfirmed reminder")

    def mailed(self, mid: str) -> None:
        self.call("mailed", {"id": mid})


class ResendMailer:
    """One e-mail to the owner per message, through Resend's HTTPS API. The key stays on the server, the owner's
    address is never sent to a browser; the egress guard checks the one host it may reach on every send."""

    def __init__(self, key: str, to: str, sender: str = DEFAULT_FROM, *, client=None, timeout: float = TIMEOUT_S,
                 per_hour: int = MAILS_PER_HOUR, clock=time.monotonic):  # fmt: skip
        if not key or not EMAIL.match(to or ""):
            raise ValueError("the mailer needs a key and an address to write to")
        self._key, self._to, self.sender = key, to, sender or DEFAULT_FROM
        self._client, self.timeout, self.per_hour, self.clock = client, timeout, per_hour, clock
        self._sent: deque = deque()
        self._lock = threading.Lock()

    def __repr__(self) -> str:  # never the key nor the owner's address
        return "ResendMailer()"

    def _http(self):
        if self._client is None:
            import httpx

            self._client = httpx.Client(timeout=self.timeout, follow_redirects=False, trust_env=False)
        return self._client

    def _room(self) -> bool:
        now = self.clock()
        with self._lock:
            while self._sent and now - self._sent[0] > 3600:
                self._sent.popleft()
            if len(self._sent) >= self.per_hour:
                return False
            self._sent.append(now)
            return True

    @staticmethod
    def _check() -> None:
        from types import SimpleNamespace

        from birds.harness import guard

        guard.check_url(
            RESEND_URL, SimpleNamespace(allowed_ports=(443,), deny_domains=(), allow_domains=(RESEND_HOST,))
        )

    def send(self, msg: dict, mid: str | None = None) -> bool:
        """True when Resend accepted the e-mail. Never raises: the message is already stored, or the caller says so."""
        if not self._room():
            return False
        lang = msg.get("lang") or "fr"
        who = msg.get("name") or (msg.get("email") or ("un visiteur" if lang == "fr" else "a visitor"))
        subject = f"Bird · message de {who}" if lang == "fr" else f"Bird · message from {who}"
        lines = [msg["message"], "", "—"]
        lines.append(f"{'Nom' if lang == 'fr' else 'Name'} : {msg.get('name') or '—'}")
        lines.append(f"{'Répondre à' if lang == 'fr' else 'Reply to'} : {msg.get('email') or '—'}")
        lines.append(f"{'Langue' if lang == 'fr' else 'Language'} : {lang.upper()}")
        lines.append("Formulaire « Nous écrire » de Bird (bêta). Aussi dans /admin, onglet Contact.")
        body = {"from": self.sender, "to": [self._to], "subject": subject[:150], "text": "\n".join(lines)}
        if msg.get("email"):
            body["reply_to"] = msg["email"]
        headers = {"Authorization": f"Bearer {self._key}", "User-Agent": "Bird-contact/1"}
        if mid:
            headers["Idempotency-Key"] = f"bird-contact-{mid}"
        try:
            self._check()
            r = self._http().post(RESEND_URL, json=body, headers=headers, timeout=self.timeout)
        except Exception:  # noqa: BLE001 - blocked, unreachable or slow: the message stays in the console
            return False
        return 200 <= r.status_code < 300


def store_from(s):
    try:
        if getattr(s, "supabase_url", None) and getattr(s, "supabase_secret_key", None):
            return SupabaseContact(s.supabase_url, s.supabase_secret_key)
    except ValueError:
        return None
    return None


def mailer_from(s):
    """Resend when ``BIRD_RESEND_API_KEY`` is set, to ``BIRD_CONTACT_TO`` or the first of ``BIRD_ADMIN_EMAILS``."""
    key = getattr(s, "resend_api_key", None)
    to = getattr(s, "contact_to", None) or next(iter(getattr(s, "admin_emails", ()) or ()), None)
    if not key or not to:
        return None
    try:
        return ResendMailer(key, to.strip().lower(), getattr(s, "contact_from", None) or DEFAULT_FROM)
    except ValueError:
        return None


def mount(app, s, *, same_origin, client_ip, api_error, limiter) -> None:
    """``POST /api/contact`` and ``GET /api/contact`` (whether the form is open here)."""
    app.state.contact_store = store_from(s)
    app.state.contact_mailer = mailer_from(s)
    app.state.contact_limiter = limiter  # 3 a minute per address; a demo may loosen it

    def is_open() -> bool:
        return app.state.contact_store is not None or app.state.contact_mailer is not None

    @app.get("/api/contact")
    def contact_open() -> dict:
        return {"open": is_open()}  # never where the messages go

    @app.post("/api/contact")
    def contact_send(body: ContactBody | ReminderBody, request: Request) -> dict:
        same_origin(request)
        if not app.state.contact_limiter.allow(client_ip(request)):
            raise api_error(429, "rate_limited", "too many messages, wait a minute")
        if isinstance(body, ReminderBody):
            if body.website:
                raise api_error(422, "invalid_form", "invalid form")
            email = reminder_email(body.email)
            if not email:
                raise api_error(422, "bad_email", "this email address does not look valid")
            store = app.state.contact_store
            if store is None:
                raise api_error(503, "closed", "reminders are not open on this server")
            try:
                store.reminder(email, body.lang, body.newsletter)
            except Exception:  # noqa: BLE001 - never disclose a receipt or fall back to the owner's mailbox
                raise api_error(503, "unavailable", "the reminder could not be saved, try again shortly") from None
            return {"ok": True}
        if body.website:  # a bot filled the hidden field: the same answer as a success, nothing kept
            return {"ok": True}
        message = clean_message(body.message)
        if len(message) < MESSAGE_MIN:
            raise api_error(422, "message_short", f"write {MESSAGE_MIN} characters at least")
        if len(message) > MESSAGE_MAX:
            raise api_error(422, "message_long", f"{MESSAGE_MAX} characters at most")
        email = (body.email or "").strip().lower() or None
        if body.newsletter:
            email = reminder_email(body.email or "")
            if not email:
                raise api_error(422, "bad_email", "this email address does not look valid")
        elif email is not None and (len(email) > EMAIL_MAX or not EMAIL.match(email)):
            raise api_error(422, "bad_email", "this email address does not look valid")
        if not is_open():
            raise api_error(503, "closed", "messages are not open on this server")
        msg = {"message": message, "email": email, "name": clean_line(body.name, NAME_MAX), "lang": body.lang}
        store, mailer = app.state.contact_store, app.state.contact_mailer
        mid, stored = None, False
        if body.newsletter:
            if store is None:
                raise api_error(503, "closed", "newsletter signup is not available on this server")
            try:
                mid, stored = store.add_with_newsletter(msg), True
            except Exception:  # noqa: BLE001 - never split a submission into a mail and a silent consent failure
                raise api_error(503, "unavailable", "the message and signup could not be confirmed") from None
        elif store is not None:
            try:
                mid, stored = store.add(msg), True
            except Exception:  # noqa: BLE001 - never the store's words or the key in an answer
                stored = False
        mailed = mailer.send(msg, mid) if mailer is not None else False
        if mailed and stored and mid:
            try:
                store.mailed(mid)
            except Exception:  # noqa: BLE001 - only the console's « sent by e-mail » mark
                pass
        if not (stored or mailed):
            raise api_error(503, "unavailable", "the message could not be sent right now, try again shortly")
        return {"ok": True}
