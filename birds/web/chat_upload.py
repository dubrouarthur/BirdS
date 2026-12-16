"""Small POSTs for chat documents larger than the host's HTTP body limit.

The owner and the immutable size and hash live in a sealed engine session. Its numbered
parts use insert-only engine records like history_replay. No endpoint reads them back to
a browser. Only a chat by the same owner can use them, including its retries and slices.
Access ends after 30 minutes. The sealed copy leaves storage at least two minutes later, at
the store's next activity (a new session: migration 20261216120000; the scheduled purge:
20261216150000). The 24-hour rule of migration 0026 stays as the backstop.

One owner sending the same file again (same name, size and SHA-256) within that time joins
the copy already stored: the first part answers ``complete`` and nothing is stored twice.
The response also says how long the reference stays usable (``expires_in``, seconds).
The first part of a new message is refused with ``quota_reached`` when the day's messages
are already used, before the document travels; the chat request remains the real check.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import hashlib
import hmac
import re
import secrets
import time

from fastapi import Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from starlette.requests import ClientDisconnect

from birds.attachment_limits import MAX_ATTACHMENT_BYTES as MAX_UPLOAD_BYTES
from birds.engine.session import new_tid, owner_key
from birds.engine.store import TID, StoreError
from birds.harness.runner import COMPUTER_FILES

from . import quota

PART_BYTES = 1_800_000  # divisible by three, so the base64 strings can be concatenated directly
PART_CHARS = 4 * (PART_BYTES // 3)
MAX_REQUEST = PART_CHARS + 4096
KIND = "chat_upload"
TTL = 30 * 60
COOKIE = "bird_upload"
STARTS_PER_MINUTE = 8
PARTS_PER_MINUTE = 36  # per account, per anonymous network address, and per upload
ADDRESS_PER_MINUTE = 120  # the ceiling of one address behind its accounts (an office behind one address)
MIN_LEFT = 5 * 60  # a stored copy is joined only while its reference still lasts this long
VAULT = "up-"  # owner prefix of upload sessions: the store purges these rows at their expiry
CONTINUES = "x-bird-continuation"  # the next part of a turn already counted: no quota look ahead


class Part(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    name: str = Field(min_length=1, max_length=160, pattern=r"^[^/\\\x00-\x1f]+$")
    size: int = Field(ge=1)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    part: int = Field(ge=0)
    content: str = Field(min_length=1, max_length=PART_CHARS)
    upload_id: str | None = Field(default=None, pattern=r"^[a-z2-7]{26}$")


def _bad(error):
    return error(422, "attachment_invalid", "invalid document part or checksum")


def _large(error):
    return error(413, "attachment_too_long", "the attached documents exceed the upload limit")


def _rate(error, wait=None):
    # The shared windows (new files, parts of one upload) do not know when a place frees: no wait is promised.
    if wait is None:
        return error(429, "rate_limited", "too many upload requests")
    return error(429, "rate_limited", "too many upload requests", headers={"Retry-After": str(wait)}, retry_after=wait)


def _missing(error):
    return error(410, "attachment_invalid", "the document upload is unavailable")


def _unavailable(error):
    return error(503, "server", "document transfer is unavailable")


def _store(request, error):
    store = (getattr(request.app.state, "engine", None) or {}).get("store")
    if store is None:
        raise _unavailable(error)
    return store


def _identity(request, create, error):
    state = request.app.state
    key = state.settings.signing_secret
    member = state.account_of(request)
    if member is not None:
        return owner_key(key, member.id), None
    # The upload id alone grants nothing. Anonymous visitors also need their own
    # server-generated cookie. Never infer ownership from a shared IP address.
    value = request.cookies.get(COOKIE, "")
    nonce, _, mac = value.partition(".")
    valid = re.fullmatch(r"[a-f0-9]{48}", nonce) and re.fullmatch(r"[a-f0-9]{64}", mac)
    if not valid or not hmac.compare_digest(mac, _signature(key, nonce)):
        if not create:
            raise _missing(error)
        nonce = secrets.token_hex(24)
        value = nonce + "." + _signature(key, nonce)
    return owner_key(key, nonce, visitor=True), value


def _vault(key, owner):
    # A key of its own for stored uploads, computable from the owner only by this server.
    return VAULT + hmac.new(key, b"chat-upload-owner\x00" + owner.encode(), hashlib.sha256).hexdigest()[:32]


def _address(key, vault, info, slot):
    # The same file of the same owner in the same half hour has one place in the store.
    text = f"chat-upload:{vault}:{info['sha256']}:{info['size']}:{slot}:{info['name']}"
    return base64.b32encode(hmac.new(key, text.encode(), hashlib.sha256).digest()[:16]).decode().lower().rstrip("=")


def _usable(store, vault, tid, info, now):
    try:
        row, _, revoked = store.load_session(tid)
    except StoreError as exc:
        if exc.code == "not_found":
            return None
        raise
    if (revoked or row.get("damaged") or row.get("owner") != vault or row.get("kind") != KIND
            or any(row.get(k) != v for k, v in info.items()) or row.get("exp", 0) - now < MIN_LEFT):
        return None
    return row


def _signature(key, nonce):
    return hmac.new(key, ("bird-upload-cookie:" + nonce).encode(), hashlib.sha256).hexdigest()


def _allow_start(store, owner, key, ip, error):
    # A shared sliding-minute window across workers. An anonymous visitor cannot
    # reset it by clearing cookies. No network address goes into the engine store.
    day = int(time.time()) // 86400
    if owner.startswith("v-"):
        owner = owner_key(key, "upload-rate:" + quota.fingerprint(key, str(day), ip), visitor=True)
    digest = hmac.new(key, f"chat-upload-rate:{day}:{owner}".encode(), hashlib.sha256).digest()[:16]
    tid = base64.b32encode(digest).decode().lower().rstrip("=")
    try:
        store.create_session(dict(tid=tid, owner=owner, kind="upload_rate", exp=(day + 1) * 86400))
    except StoreError as exc:
        if exc.code != "exists":
            raise
    if not store.hit(tid, STARTS_PER_MINUTE):
        raise _rate(error)


def _record(store, owner, tid, name, error):
    if not isinstance(tid, str) or not TID.fullmatch(tid):
        raise _bad(error)
    row, _, revoked = store.load_session(tid)
    if (revoked or row.get("owner") != owner or row.get("kind") != KIND
            or row.get("name") != name or row.get("exp", 0) <= time.time()):
        raise _missing(error)
    return row


def _decode(content, expected, error):
    if not 0 < expected <= PART_BYTES or len(content) != 4 * ((expected + 2) // 3):
        raise _bad(error)
    try:
        data = base64.b64decode(content, validate=True)
    except (ValueError, binascii.Error):
        raise _bad(error) from None
    if len(data) != expected or base64.b64encode(data).decode("ascii") != content:
        raise _bad(error)
    return data


def _complete(store, tid, size):
    have = {row.get("call_id") for row in store.list_calls(tid)}
    return all(f"part-{n}" in have for n in range((size + PART_BYTES - 1) // PART_BYTES))


def _save(request, body, ip, error):
    store = _store(request, error)
    owner, cookie = _identity(request, body.upload_id is None, error)
    key = request.app.state.settings.signing_secret
    vault = _vault(key, owner)
    expected = min(PART_BYTES, body.size - body.part * PART_BYTES)
    data = _decode(body.content, expected, error)
    if body.size <= PART_BYTES and hashlib.sha256(data).hexdigest() != body.sha256:
        raise _bad(error)
    info = {"name": body.name, "size": body.size, "sha256": body.sha256}
    now = int(time.time())
    joined = False
    if body.upload_id is None:
        if body.part != 0:
            raise _bad(error)
        admit = getattr(request.app.state, "upload_admission", None)
        if admit is not None and request.headers.get(CONTINUES) != "1":
            admit(request)  # read-only: nothing is charged here
        slot = now // TTL
        tid = existing = None
        for candidate in (_address(key, vault, info, slot), _address(key, vault, info, slot - 1)):
            existing = _usable(store, vault, candidate, info, now)
            if existing is not None:
                tid, joined = candidate, True
                break
        if tid is None:
            _allow_start(store, owner, key, ip, error)
            tid = _address(key, vault, info, slot)
            existing = dict(tid=tid, owner=vault, kind=KIND, exp=now + TTL, **info)
            try:
                store.create_session(existing)
            except StoreError as exc:
                if exc.code != "exists":
                    raise
                # Another request of this owner just opened it, or an older copy there is ending.
                existing = _usable(store, vault, tid, info, now)
                if existing is None:
                    tid = new_tid()
                    existing = dict(tid=tid, owner=vault, kind=KIND, exp=now + TTL, **info)
                    store.create_session(existing)
    else:
        tid = body.upload_id
        existing = _record(store, vault, tid, body.name, error)
        if any(existing.get(k) != v for k, v in info.items()):
            raise _bad(error)
    if not store.hit(tid, PARTS_PER_MINUTE):
        raise _rate(error)
    # A limited set of immutable slots (up to 12) bounds the aggregate even when
    # two instances receive the same request concurrently. Identical retries succeed.
    slot = f"part-{body.part}"
    item = {"content": body.content}
    if not store.put_call(vault, tid, slot, item) and store.get_call(vault, tid, slot) != item:
        raise _bad(error)
    result = {"upload_id": tid, "expires_in": max(0, int(existing["exp"]) - now)}
    if joined and _complete(store, tid, body.size):
        result["complete"] = True
    return result, cookie


def _restore(request, attached, remaining, error):
    store = _store(request, error)
    owner, _ = _identity(request, False, error)
    owner = _vault(request.app.state.settings.signing_secret, owner)
    tid, name = attached.upload_id, attached.name
    row = _record(store, owner, tid, name, error)
    size = row["size"]
    if size > remaining:
        raise _large(error)
    chunks = []
    digest = hashlib.sha256()
    for part, offset in enumerate(range(0, size, PART_BYTES)):
        item = store.get_call(owner, tid, f"part-{part}")
        if not item or not isinstance(item.get("content"), str):
            _record(store, owner, tid, name, error)  # purged at its expiry while being read: gone, not damaged
            raise _bad(error)
        text = item["content"]
        digest.update(_decode(text, min(PART_BYTES, size - offset), error))
        chunks.append(text)
    if digest.hexdigest() != row["sha256"]:
        # Never joined again by a later upload of the same file. Its own reference keeps answering 422.
        store.update_session(tid, lambda rec: dict(rec, damaged=True))
        raise _bad(error)
    # Check again after a potentially slow fetch across multiple workers.
    _record(store, owner, tid, name, error)
    return "".join(chunks), size


async def _run(error, fn, *args):
    try:
        return await asyncio.to_thread(fn, *args, error)
    except StoreError as exc:
        if exc.code in ("not_found", "revoked"):
            raise _missing(error) from None
        raise _unavailable(error) from None
    except (ValueError, OSError):
        raise _unavailable(error) from None


async def resolve(request, attachments, api_error):
    """Expand pointers before binding the conversation or charging a chat turn."""
    refs = []
    remaining = MAX_UPLOAD_BYTES
    for a in attachments:
        if getattr(a, "upload_id", None) is not None:
            if a.encoding != "base64" or a.content or not a.upload_id:
                raise _bad(api_error)
            refs.append(a)
        elif a.encoding == "base64":
            # HTTP transport already bounds inline content. Count decoded bytes
            # exactly, including padding, when small and segmented files coexist.
            try:
                remaining -= len(base64.b64decode(a.content, validate=True))
            except (ValueError, binascii.Error):
                raise _bad(api_error) from None
    if remaining < 0:
        raise _large(api_error)
    ready = []
    def refused(status, code, message, **extra):
        # Says that the refusal is about a stored reference, not about a file sent inline.
        return api_error(status, code, message, upload=True, **extra)

    for a in refs:
        content, size = await _run(refused, _restore, request, a, remaining)
        ready.append((a, content))
        remaining -= size
    for a, content in ready:
        a.content, a.upload_id = content, None


def register(app, s, *, same_origin, check_access, client_ip, api_error):
    from .server import BINARY_ATTACHMENTS, RateLimiter

    accepted = BINARY_ATTACHMENTS + (COMPUTER_FILES if s.runner_url and s.runner_token else ())
    ceiling, limits = RateLimiter(max(ADDRESS_PER_MINUTE, PARTS_PER_MINUTE)), RateLimiter(PARTS_PER_MINUTE)

    @app.post("/api/chat/upload")
    async def upload(request: Request):
        same_origin(request)
        check_access(request)
        ip = client_ip(request)
        # The window is chosen before the body is read: a refused request costs nothing to parse.
        # An account has its own wherever it connects from; without one, the address's, as before.
        wait = ceiling.admit(ip)
        if not wait:
            member = await asyncio.to_thread(request.app.state.account_of, request)
            wait = limits.admit(ip if member is None else "u:" + str(member.id))
        if wait:
            raise _rate(api_error, wait)
        if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
            raise _bad(api_error)
        length = request.headers.get("content-length")
        if length and (not length.isdecimal() or len(length) > 10 or int(length) > MAX_REQUEST):
            raise _large(api_error)
        raw = bytearray()
        try:
            async for chunk in request.stream():
                if len(raw) + len(chunk) > MAX_REQUEST:
                    raise _large(api_error)
                raw.extend(chunk)
            body = Part.model_validate_json(raw)
        except (ValidationError, ClientDisconnect):
            raise _bad(api_error) from None
        if body.size > MAX_UPLOAD_BYTES:
            raise _large(api_error)
        if not body.name.lower().endswith(accepted):
            raise api_error(415, "attachment_type", "unsupported document type")
        result, cookie = await _run(api_error, _save, request, body, ip)
        response = JSONResponse(result, headers={"Cache-Control": "no-store"})
        if cookie:
            secure = request.url.scheme == "https" or request.headers.get("x-forwarded-proto", "").startswith("https")
            response.set_cookie(COOKIE, cookie, path="/api/chat", max_age=TTL, httponly=True, secure=secure, samesite="strict")
        return response
