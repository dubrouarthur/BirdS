"""Bird Academy lesson marks and pass receipts, scoped to the chat session.

The browser's account tag guards against a session change in another tab. Only
the authenticated server-side user ID determines the owner of the SQL row.
"""

from __future__ import annotations

import hmac
from collections.abc import Awaitable, Callable
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from . import academy_cert as cert
from . import accounts
from .academy_content import EXAM_PASS, EXAM_SIZE, QUIZ_PASS, QUIZ_SIZE, Content

MAX_SAFE_INT = (1 << 53) - 1
_FIELDS = {"v", "seen", "done", "receipts", "exam"}


def account_tag(secret: bytes, uid: str) -> str:
    """Same opaque tag for progress, authenticated quiz tickets and program enrollment."""
    return hmac.digest(secret, b"bird-academy-account-v1:" + uid.encode(), "sha256").hex()[:32]


def _counter(value: Any) -> bool:
    return type(value) is int and 0 <= value <= MAX_SAFE_INT


def pass_receipt(token: str, key: bytes, *, exam: bool = False) -> dict | None:
    try:
        p = cert.verify(token, key, kind="exam" if exam else "course", ttl=cert.RECEIPT_TTL)
    except cert.BadToken:
        return None
    if exam:
        # Older devices may still sync a signed exam receipt. It grants no new certificate.
        return p if cert.valid_quiz_score(p, EXAM_SIZE, EXAM_PASS) else None
    return p if cert.valid_quiz_score(p, QUIZ_SIZE, QUIZ_PASS) else None


def _clean(data: Any, store: Callable[[], Content], key: bytes) -> dict:
    """Whitelist the wire format on write and recheck receipts and published lessons on read."""
    if not isinstance(data, dict) or data.keys() | {"exam"} != _FIELDS or type(data["v"]) is not int or data["v"] != 1:
        raise ValueError
    seen, done, receipts, exam = data["seen"], data["done"], data["receipts"], data.get("exam", "")
    if not (
        isinstance(seen, dict)
        and all(_counter(t) and t > 0 for t in seen.values())
        and isinstance(done, list)
        and all(isinstance(k, str) for k in done)
        and isinstance(receipts, dict)
        and all(isinstance(t, str) for t in receipts.values())
        and isinstance(exam, str)
    ):
        raise ValueError
    courses = store().courses
    lessons = {f"{cid}.{item['id']}" for cid, course in courses.items() for item in course["lessons"]}
    return {
        "v": 1,
        "seen": {k: t for k, t in seen.items() if k in lessons},
        "done": sorted(lessons.intersection(done)),
        "receipts": {c: t for c, t in receipts.items() if c in courses and (pass_receipt(t, key) or {}).get("c") == c},
        "exam": exam if exam and pass_receipt(exam, key, exam=True) else "",
    }


def register(
    app: FastAPI,
    s: Any,
    *,
    same_origin: Callable[[Request], None],
    api_error: type[Exception],
    store: Callable[[], Content],
    body_of: Callable[[Request], Awaitable[dict]],
) -> None:
    # A classroom may share one IP address. Sync has its own budget per user,
    # separate from quizzes and the chat.
    budget = accounts.Window(120, 60)

    def exchange(user: accounts.User, op: str, data: dict) -> JSONResponse:
        tag = account_tag(s.signing_secret, user.id)
        key = cert.derive_key(s.signing_secret)
        rev, epoch, progress = 0, 0, None
        if op != "get":
            account = data.get("account")
            if not isinstance(account, str) or not account.isascii() or not hmac.compare_digest(account, tag):
                raise api_error(403, "account_changed", "the signed-in account changed")
            fields = {"account", "rev", "epoch"}
            if op == "put":
                fields.add("progress")
            rev, epoch = data.get("rev"), data.get("epoch")
            if data.keys() != fields or not _counter(rev) or not _counter(epoch):
                raise api_error(400, "bad_progress", "invalid progress revision")
            if op == "put":
                try:
                    progress = _clean(data["progress"], store, key)
                except ValueError as exc:
                    raise api_error(400, "bad_progress", "invalid progress") from exc

        args = {"p_uid": user.id, "p_op": op, "p_rev": rev, "p_epoch": epoch, "p_progress": progress}
        try:
            row = app.state.accounts.auth.rpc("bird_academy_progress", args, timeout=4.0)
            if not (
                isinstance(row, dict)
                and _counter(row.get("rev"))
                and _counter(row.get("epoch"))
                and row["epoch"] <= row["rev"]
                and type(row.get("conflict")) is bool
                and "progress" in row
            ):
                raise ValueError
            # A stale snapshot is not a write receipt. Only the exact row returned by
            # this update may clear pending work or acknowledge an erasure.
            if op != "get" and not row["conflict"] and (
                row["rev"] != rev + 1
                or row["epoch"] != epoch + int(op == "delete")
                or row["progress"] != progress
            ):
                raise ValueError
            # Only an explicit SQL null means "no progress". Missing RPCs, bad
            # responses and timeouts must never reset a device's local copy.
            current = row["progress"]
            clean = (
                _clean(current, store, key)
                if current is not None
                else {
                    "v": 1,
                    "seen": {},
                    "done": [],
                    "receipts": {},
                    "exam": "",
                }
            )
        except (accounts.AuthError, ValueError) as exc:
            raise api_error(503, "progress_unavailable", "progress sync is unavailable") from exc
        return JSONResponse(
            {"signed_in": True, "account": tag, "rev": row["rev"], "epoch": row["epoch"], "progress": clean},
            status_code=409 if row["conflict"] else 200,
            headers={"Cache-Control": "private, no-store"},
        )

    @app.api_route("/api/academy/progress", methods=["GET", "PUT", "DELETE"], include_in_schema=False)
    async def progress(request: Request):
        same_origin(request)
        op = request.method.lower()
        resolve = accounts.current_user if op == "get" else accounts.require_user
        user = await run_in_threadpool(resolve, request)
        if user is None:
            auth = app.state.sso.public()
            return JSONResponse(
                {
                    "signed_in": False,
                    "enabled": app.state.accounts.enabled,
                    "providers": auth["sso"],
                    "email_code": auth["email"],
                },
                headers={"Cache-Control": "private, no-store"},
            )
        if not budget.allow(user.id):
            raise api_error(429, "rate_limited", "too many requests, wait a minute")
        data = await body_of(request) if op != "get" else {}
        return await run_in_threadpool(exchange, user, op, data)
