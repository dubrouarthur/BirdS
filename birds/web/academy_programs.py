"""Private partner programs, gated by Bird's existing admin and chat sessions.

The only public lookup requires a valid attestation signature. Neither the name
on the attestation nor any learner's receipts or answers are stored by this API.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import io
import json
import os
import re
import secrets
import time
import unicodedata
from collections.abc import Callable

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from . import academy_cert as cert
from . import accounts
from .academy_content import QUIZ_SIZE, Content
from .academy_progress import account_tag, pass_receipt

ADMIN = "/api/admin/academy/programs"
PUBLIC = "/api/academy/program"
PAGE_SIZE = 20
MAX_UPLOAD = 1024 * 1024
MAX_CREATE = 4 * ((MAX_UPLOAD + 2) // 3) + 8192
MAX_PNG = 64 * 1024
PNG_PREFIX = "data:image/png;base64,"
FORMATS = {"png": "PNG", "jpeg": "JPEG", "webp": "WEBP"}
PROGRAM_FIELDS = ("id", "partner", "title", "logo", "courses", "active")
ADMIN_FIELDS = (*PROGRAM_FIELDS, "has_code", "enrolled", "created_at")
ACTIONS = {"pause", "resume", "rotate", "revoke"}
UUID = re.compile(r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}")
ERRORS = {
    "invalid_code": 400,
    "already_enrolled": 409,
    "program_not_found": 404,
    "program_inactive": 409,
    "not_enrolled": 403,
}


def _label(text: object, limit: int) -> str:
    if not isinstance(text, str) or any(unicodedata.category(c).startswith("C") or c in "<>" for c in text):
        raise ValueError
    label = " ".join(unicodedata.normalize("NFC", text).split())
    if not 2 <= len(label) <= limit or not any(c.isalnum() for c in label):
        raise ValueError
    return label


def _logo(data: object) -> str:
    """Decode only three raster formats and rebuild the pixels without metadata or animation."""
    from PIL import Image, ImageOps

    if not isinstance(data, str):
        raise ValueError
    prefix, _, body = data.partition(",")
    match = re.fullmatch("data:image/(png|jpeg|webp);base64", prefix)
    if not match or not body:
        raise ValueError
    raw = base64.b64decode(body, validate=True)
    if len(raw) > MAX_UPLOAD:
        raise OverflowError
    try:
        with Image.open(io.BytesIO(raw), formats=[FORMATS[match[1]]]) as source:
            if (
                max(source.size) > 4096
                or source.width * source.height > 8_000_000
                or getattr(source, "is_animated", False)
            ):
                raise ValueError
            source.thumbnail((288, 288), Image.Resampling.LANCZOS)
            pixels = ImageOps.exif_transpose(source).convert("RGBA")
            pixels.info.clear()
            if pixels.getchannel("A").getbbox() is None:
                raise ValueError
            # A noisy image may need fewer pixels to fit in a bounded page of twenty programs.
            for edge in (288, 224, 168, 120):
                pixels.thumbnail((edge, edge), Image.Resampling.LANCZOS)
                output = io.BytesIO()
                pixels.save(output, "PNG", compress_level=8)
                if output.tell() <= MAX_PNG:
                    return PNG_PREFIX + base64.b64encode(output.getvalue()).decode("ascii")
    except (OSError, SyntaxError, Image.DecompressionBombError, TypeError, IndexError, EOFError) as exc:
        raise ValueError from exc
    raise ValueError


def _code() -> str:
    return "-".join("".join(secrets.choice(cert.CROCKFORD) for _ in range(4)) for _ in range(4))


def _digest(secret: bytes, code: object) -> str:
    if not isinstance(code, str) or not code.isascii() or len(code) > 48:
        raise ValueError
    raw = code.replace("-", "").replace(" ", "").upper()
    if len(raw) != 16 or any(c not in cert.CROCKFORD for c in raw):
        raise ValueError
    return hmac.digest(secret, b"bird-academy-invite-v1:" + raw.encode(), "sha256").hex()


def _fingerprint(program: dict) -> str:
    fields = [program[name] for name in ("id", "partner", "title", "courses", "logo")]
    return hashlib.sha256(json.dumps(fields, separators=(",", ":")).encode()).hexdigest()[:32]


def _path(lang: str, token: str) -> str:
    return ("/en/academy/" if lang == "en" else "/academie/") + "attestation/" + token


def _choices(c: Content) -> list:
    return [{"id": item["id"], "title": item["title"]} for item in c.plan["courses"] if c.quiz_open(item["id"])]


def _view(program: dict, *, admin: bool = False) -> dict:
    # Never forward a raw storage response, especially not to the admin console.
    return {key: program[key] for key in (ADMIN_FIELDS if admin else PROGRAM_FIELDS)}


def register(
    app: FastAPI,
    s,
    *,
    same_origin: Callable,
    client_ip: Callable,
    api_error: type[Exception],
    store: Callable[[], Content],
    body_of: Callable,
    qr: Callable,
) -> None:
    key = hmac.digest(s.signing_secret, b"bird-academy-partner-v1", "sha256")
    joins, issue, reads, verify = (accounts.Window(n, 60) for n in (10, 12, 120, 60))

    def rpc(op: str, uid: str | None = None, **args) -> dict:
        db = app.state.accounts.auth
        try:
            if db is None or s.signing == "ephemeral":
                raise ValueError
            row = db.rpc("bird_academy_programs", {"p_op": op, "p_uid": uid, "p_args": args}, timeout=5.0)
            if not isinstance(row, dict):
                raise ValueError
            if (error := row.get("error")) in ERRORS:
                raise api_error(ERRORS[error], error, "program request refused")
            if op == "list":
                return {"programs": [_view(p, admin=True) for p in row["programs"]], "total": int(row["total"])}
            if row["program"] is None and op in {"mine", "leave"}:
                return {"program": None}
            return {"program": _view(row["program"], admin=op == "create" or op in ACTIONS)}
        except (accounts.AuthError, ValueError, TypeError, KeyError) as exc:
            raise api_error(503, "programs_unavailable", "programs are unavailable") from exc

    def valid_id(pid: object) -> str:
        if not isinstance(pid, str) or not UUID.fullmatch(pid):
            raise api_error(404, "program_not_found", "unknown program")
        return pid

    def check_fields(data: dict, *fields: str):
        if data.keys() != set(fields):
            raise api_error(400, "bad_program", "unexpected program fields")

    @app.get(ADMIN, include_in_schema=False)
    def admin_list(request: Request):
        app.state.admin.gate(request)
        try:
            page = min(20_000, max(1, int(request.query_params.get("page") or 1)))
        except ValueError:
            page = 1
        return {
            **rpc("list", offset=(page - 1) * PAGE_SIZE),
            "page": page,
            "size": PAGE_SIZE,
            "courses": _choices(store()),
        }

    def create_args(data: dict) -> dict:
        check_fields(data, "partner", "title", "courses", "logo")
        args = {}
        for field, limit in (("partner", 80), ("title", 120)):
            try:
                args[field] = _label(data[field], limit)
            except ValueError as exc:
                raise api_error(400, "bad_" + field, "invalid program label") from exc
        courses = data["courses"]
        choices = {row["id"] for row in _choices(store())}
        if not (
            isinstance(courses, list)
            and 1 <= len(courses) <= 8
            and all(isinstance(c, str) and c in choices for c in courses)
            and len(set(courses)) == len(courses)
        ):
            raise api_error(400, "bad_courses", "choose distinct published courses")
        try:
            return {**args, "courses": courses, "logo": _logo(data["logo"])}
        except OverflowError as exc:
            raise api_error(413, "too_large", "logo exceeds 1 MiB") from exc
        except ValueError as exc:
            raise api_error(400, "bad_logo", "upload a still PNG, JPEG or WebP logo") from exc

    def change(op: str, via: str, args: dict) -> JSONResponse:
        from .admin import audit

        code = None
        if op in ("create", "rotate"):
            code = _code()
            args["hash"] = _digest(s.signing_secret, code)
        try:
            result = rpc(op, **args)
        except api_error:
            audit("academy_" + op, via, False, args.get("id"))
            raise
        audit("academy_" + op, via, True, result["program"]["id"])
        if code:
            result["code"] = code
        return JSONResponse(result, headers={"Cache-Control": "no-store"})

    @app.post(ADMIN, include_in_schema=False)
    async def admin_create(request: Request):
        actor = await run_in_threadpool(app.state.admin.gate, request, write=True)
        args = await run_in_threadpool(create_args, await body_of(request, MAX_CREATE))
        return await run_in_threadpool(change, "create", actor["via"], args)

    @app.post(ADMIN + "/{pid}/{action}", include_in_schema=False)
    async def admin_action(request: Request, pid: str, action: str):
        actor = await run_in_threadpool(app.state.admin.gate, request, write=True)
        if action not in ACTIONS:
            raise api_error(404, "not_found", "unknown program action")
        check_fields(await body_of(request))
        return await run_in_threadpool(change, action, actor["via"], {"id": valid_id(pid)})

    def limit(window, bucket: str):
        if not window.allow(bucket):
            raise api_error(429, "rate_limited", "too many requests, wait a minute")

    def member(request: Request, budget) -> tuple[str, str]:
        same_origin(request)
        user = accounts.require_user(request)
        limit(budget, user.id)
        return user.id, account_tag(s.signing_secret, user.id)

    async def mutation(request: Request, budget) -> tuple[str, str, dict]:
        uid, tag = await run_in_threadpool(member, request, budget)
        data = await body_of(request)
        if data.pop("account", None) != tag:
            raise api_error(403, "account_changed", "the signed-in account changed")
        return uid, tag, data

    @app.get(PUBLIC, include_in_schema=False)
    def mine(request: Request):
        uid, tag = member(request, reads)
        return {"account": tag, **rpc("mine", uid)}

    @app.post(PUBLIC + "/join", include_in_schema=False)
    async def join(request: Request):
        uid, tag, data = await mutation(request, joins)
        check_fields(data, "code")
        try:
            digest = _digest(s.signing_secret, data["code"])
        except ValueError as exc:
            raise api_error(400, "invalid_code", "invalid invitation code") from exc
        return {"account": tag, **await run_in_threadpool(rpc, "join", uid, hash=digest)}

    @app.delete(PUBLIC, include_in_schema=False)
    async def leave(request: Request):
        uid, tag, data = await mutation(request, reads)
        check_fields(data, "id")
        return {"account": tag, **await run_in_threadpool(rpc, "leave", uid, id=valid_id(data["id"]))}

    @app.post(PUBLIC + "/certificate", include_in_schema=False)
    async def certificate(request: Request):
        uid, tag, data = await mutation(request, issue)
        check_fields(data, "program_id", "name", "lang", "receipts")
        pid = valid_id(data["program_id"])
        try:
            name = cert.normalize_name(data["name"])
        except ValueError as exc:
            raise api_error(400, str(exc), "invalid name") from exc
        lang = "en" if data["lang"] == "en" else "fr"
        receipts = data["receipts"]
        if not isinstance(receipts, list) or len(receipts) > 16:
            raise api_error(400, "bad_receipts", "one receipt per course")
        # No client-supplied course list, partner identity or required grade.
        receipt_key = cert.derive_key(s.signing_secret)
        courses = {
            p["c"]
            for token in receipts
            if (p := pass_receipt(token, receipt_key)) and p.get("u") == tag and p.get("n") == QUIZ_SIZE
        }
        program = (await run_in_threadpool(rpc, "issue", uid, id=pid))["program"]
        missing = [c for c in program["courses"] if c not in courses]
        if missing:
            raise api_error(400, "courses_missing", "pass every selected course while signed in", missing=missing)
        token = cert.sign(
            {"k": "partner", "p": pid, "d": _fingerprint(program), "n": name, "l": lang, "iat": int(time.time())}, key
        )
        return {"token": token, "id": cert.short_id(token, key), "url": _path(lang, token)}

    @app.get(PUBLIC + "/verify/{token}", include_in_schema=False)
    def verification(request: Request, token: str):
        same_origin(request)
        limit(verify, client_ip(request))
        if s.signing == "ephemeral":
            return JSONResponse({"valid": False, "reason": "unavailable"}, status_code=503)
        try:
            p = cert.verify(token, key, kind="partner")
        except cert.BadToken as exc:
            return {"valid": False, "reason": exc.reason}
        sid = cert.short_id(token, key)
        if sid in cert.revoked_ids(os.environ.get("BIRD_ACADEMY_REVOKED")):
            return {"valid": False, "reason": "revoked", "id": sid}
        program = rpc("verify", id=valid_id(p["p"]))["program"]
        if p.get("d") != _fingerprint(program):
            return {"valid": False, "reason": "program_changed"}
        lang = p["l"]
        url = str(request.base_url).rstrip("/") + _path(lang, token)
        titles = {item["id"]: item["title"] for item in store().plan["courses"]}
        return {
            "valid": True,
            "id": sid,
            "name": p["n"],
            "lang": lang,
            "url": url,
            "qr": qr(url),
            "date": time.strftime("%Y-%m-%d", time.gmtime(p["iat"])),
            "courses": [{"id": c, "title": titles.get(c, {"fr": c, "en": c})} for c in program["courses"]],
            "program_id": program["id"],
            "partner": program["partner"],
            "title": program["title"],
            "logo": program["logo"],
        }
