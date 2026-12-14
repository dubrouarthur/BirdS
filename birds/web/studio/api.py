"""Bird AI Studio's API (``/api/studio/...``), mounted by ``birds.web.server.create_app``.

Two storages, said plainly in the page: **compte** (a signed-in person, Bird's database) and **navigateur** (a
visitor: everything stays in this browser, the server keeps nothing). In both, the server alone talks to MCP
servers, and a token typed by the person comes back to the browser sealed at most (local mode), never in clear.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import re
import time
from dataclasses import dataclass

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from . import connectors as connectors_mod
from . import draft as draft_mod
from . import identity, mcp, seal, spec
from . import store as store_mod

MAX_TOKEN = 4096
MAX_IMPORT_BYTES = 8 * 1024 * 1024  # enough for the complete browser library, including JSON escapes


def fail(status: int, code: str, message: str = "") -> HTTPException:
    return HTTPException(status, {"code": code, "message": message or code})


def _unique_keys(pairs: list) -> dict:
    values = dict(pairs)
    if len(values) != len(pairs):
        raise ValueError("duplicate key")
    return values


async def _import_body(request: Request, email: str | None) -> dict:
    # Parse here rather than echoing the rejected input (which could include browser credentials).
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > MAX_IMPORT_BYTES:
            raise fail(413, "too_large")
        data.extend(chunk)
    # A full library can contain several MB of multilingual text and a hundred SKILL.md files.
    return await asyncio.to_thread(_parse_import, data, email)


def _parse_import(data: bytearray, email: str | None) -> dict:
    try:
        raw = json.loads(data.decode("utf-8"), object_pairs_hook=_unique_keys)
        if not isinstance(raw, dict) or set(raw) != {"owner", "agents", "skills"}:
            raise ValueError
        stamp = raw["owner"]
        if not isinstance(stamp, str) or not re.fullmatch(r"[0-9a-f]{16}", stamp):
            raise ValueError
        # Same consent scope as sync-data.js ownerOf(). The authenticated session alone chooses the UUID.
        address = (email or "").strip().lower()
        current = hashlib.sha256(("bird-owner|" + address).encode()).hexdigest()[:16]
        if not address or not hmac.compare_digest(current, stamp):
            raise fail(409, "owner_changed")
        return spec.clean_import(raw)
    except (ValueError, RecursionError):
        raise fail(422, "invalid_import") from None


class SkillCheckBody(BaseModel):
    text: str = Field(max_length=40_000)
    lang: str = "fr"


class DraftBody(BaseModel):
    description: str = Field(min_length=1, max_length=4000)
    current: dict | None = None
    lang: str = "fr"


class SkillSaveBody(BaseModel):
    text: str = Field(max_length=40_000)


class AgentSaveBody(BaseModel):
    agent: dict
    expected_version: int | None = Field(default=None, ge=0)  # the version the draft started from (lost update)


class RestoreBody(BaseModel):
    version: int = Field(ge=1, le=1_000_000)
    expected_version: int | None = Field(default=None, ge=0)


class ConnectBody(BaseModel):
    server: dict
    token: str | None = Field(default=None, max_length=MAX_TOKEN)  # typed now: sealed at once, never stored clear
    sealed: str | None = Field(default=None, max_length=10_000)  # local mode: the value saved earlier
    lang: str = "fr"


class ServerSaveBody(BaseModel):
    server: dict
    token: str | None = Field(default=None, max_length=MAX_TOKEN)
    keep_token: bool = False  # « •••• enregistré » left as it is


@dataclass
class StudioConfig:
    key: bytes
    policy: mcp.Policy
    store: store_mod.Store | None
    tools: tuple[str, ...]  # Bird's built-in tools this deployment offers


def config_from(settings, backend_tools) -> StudioConfig:
    import os

    dev = mcp.dev_origin(os.environ.get("BIRD_STUDIO_DEV_MCP"))
    return StudioConfig(
        key=seal.key_from_env(settings.signing_secret),
        policy=mcp.Policy(dev_origin=dev),
        store=store_mod.from_settings(settings),
        tools=tuple(t for t in spec.BUILTIN if t in set(backend_tools or spec.BUILTIN)),
    )


def connects_per_minute() -> int:
    """MCP connections per minute and address (BIRD_STUDIO_CONNECTS_PER_MIN, 12 by default): each one is an
    outbound request made by the server on someone's behalf."""
    import os

    try:
        return max(1, min(600, int(os.environ.get("BIRD_STUDIO_CONNECTS_PER_MIN") or 12)))
    except ValueError:
        return 12


DRAFT_MESSAGES = {
    "draft_flagged": {"fr": "Cette demande ne décrit pas d'agent : dites ce qu'il doit faire, pour qui, avec quels outils.",
                      "en": "This request does not describe an agent: say what it should do, for whom, with which tools."},
    "draft_failed": {"fr": "Bird n'a pas pu modifier l'agent cette fois : il est resté tel quel. Réessayez.",
                     "en": "Bird could not change the agent this time: it is unchanged. Try again."},
    "draft_unchanged": {"fr": "Bird n'a rien changé : la demande ne dit pas assez quoi modifier. Précisez le ton, un "
                              "outil ou le format, par exemple :",
                        "en": "Bird changed nothing: the request does not say clearly enough what to change. Name a "
                              "tone, a tool or a format, for example:"},
}  # fmt: skip
# what « Améliorer » can do, offered when a request changed nothing (the page shows them as clickable chips)
UNCHANGED_IDEAS = {
    "fr": ["Vouvoie la personne et garde un ton formel", "Réponds en 5 puces au plus", "Ajoute la météo"],
    "en": ["Use a formal, courteous tone", "Answer in 5 bullets at most", "Add the weather"],
}


def lang_of(v: str | None) -> str:
    return "en" if v == "en" else "fr"


def register(app: FastAPI, settings, guard_request, limiter, client_ip, backend_tools, backend=None,
             quota_gate=None) -> StudioConfig:
    """Add the routes. ``guard_request``: same-origin + rate limit of the app; ``limiter``: a stricter limiter for
    the calls that reach an MCP server (they cost an outbound connection); ``quota_gate(request, backend)``: check access and usage
    for a draft using the hosted model, before any provider call."""
    cfg = config_from(settings, backend_tools)
    app.state.studio = cfg

    def who(request: Request) -> identity.Identity:
        return identity.current(request)

    def account(request: Request) -> tuple[identity.Identity, store_mod.Store]:
        me = who(request)
        if not me.signed_in or cfg.store is None:
            raise fail(409, "browser_storage", "this Studio keeps its agents in the browser")
        return me, cfg.store

    def access(request: Request) -> None:
        if settings.access_code:
            given = request.headers.get("x-bird-access") or ""
            if not hmac.compare_digest(given.encode("utf-8"), settings.access_code.encode("utf-8")):
                raise fail(401, "access_code", "a valid access code is required")

    async def store_call(st, op: str, owner: str, args: dict) -> dict:
        try:
            reply = await asyncio.to_thread(st.call, op, owner, args)
            if not isinstance(reply, dict):
                raise store_mod.StoreError("store_error")
            if op in ("skill_save", "skill_delete", "server_save", "server_delete") and reply.get("ok") is not True:
                raise store_mod.StoreError("store_error")
            return reply
        except store_mod.StoreError as e:
            status = 404 if e.code == "not_found" else 502
            if e.code.startswith("limit_") or e.code == "import_conflict":
                status = 409
            raise fail(status, e.code) from None
        except Exception:  # noqa: BLE001 - network or database: never the details to the browser
            raise fail(502, "store_unreachable") from None

    async def library_of(me, st) -> dict:
        got = await store_call(st, "library", me.user_id, {})
        return {
            "agents": got.get("agents") or [],
            "skills": got.get("skills") or [],
            "servers": [spec.public_server(s) for s in got.get("servers") or []],
        }

    @app.get("/api/studio")
    async def studio_state(request: Request, library: int = 0) -> dict:
        """Where things are kept. ``?library=1``: a signed-in person's library comes in the same answer (one round
        trip to open the Studio); a visitor's library is in the browser, nothing is added."""
        guard_request(request)
        me = who(request)
        storage = "account" if me.signed_in and cfg.store is not None else "browser"
        extra: dict = {}
        if library and storage == "account":
            try:
                extra = {"library": await library_of(me, cfg.store)}
            except HTTPException as e:  # the store is away: where things are kept is still said, the page retries
                extra = {"library_error": (e.detail or {}).get("code", "store_unreachable")}
        return {
            **extra,
            "storage": storage,
            "signed_in": me.signed_in,
            "email": me.email if storage == "account" else None,
            "accounts": identity.accounts_available(),
            "tools": list(cfg.tools),
            "default_tools": [t for t in spec.DEFAULT_TOOLS if t in cfg.tools],
            "limits": {"agents": spec.MAX_AGENTS, "skills": spec.MAX_SKILLS, "servers": spec.MAX_SERVERS,
                       "instructions": spec.MAX_INSTRUCTIONS, "skill_bytes": 20_000, "skills_per_agent": 6,
                       "mcp_tools": spec.MAX_ENABLED_TOOLS, "servers_per_agent": spec.MAX_SERVERS_PER_AGENT},
            "dev_mcp": cfg.policy.dev_origin,
            "connectors": connectors_mod.enabled(),  # the connector library is offered here (BIRD_STUDIO_LIBRARY)
        }  # fmt: skip

    @app.get("/api/studio/connectors")
    def studio_connectors(request: Request) -> dict:
        """The connector library: reviewed suggestions of MCP servers (connectors.py). No secret, no trust: an
        entry is connected through ``/api/studio/mcp/connect`` like a pasted address."""
        guard_request(request)
        try:
            return connectors_mod.public()
        except (connectors_mod.CatalogueError, OSError, ValueError):
            raise fail(503, "catalogue_unavailable") from None

    # ---------------------------------------------------------------- both storages

    @app.post("/api/studio/skills/check")
    def skill_check(body: SkillCheckBody, request: Request) -> dict:
        guard_request(request)
        from . import skills

        try:
            got = skills.parse(body.text)
        except skills.SkillError as e:
            return {"ok": False, "code": e.code, "message": skills.message(e.code, lang_of(body.lang))}
        return {"ok": True, "skill": {k: got[k] for k in ("name", "description", "size")},
                "body_chars": len(got["body"])}  # fmt: skip

    drafts = draft_mod.Limiter()

    @app.post("/api/studio/draft")
    async def studio_draft(body: DraftBody, request: Request) -> dict:
        """« Décrivez votre agent »: a draft agent from a sentence (the model, or the demo's script), validated by
        spec.clean_agent; never a server, a URL or a token (birds/web/studio/draft.py)."""
        guard_request(request)
        from ..models_web import Following

        # Pin the serving route through admission and generation, even if the preferred model changes.
        chosen = backend.snapshot() if isinstance(backend, Following) else backend
        model = getattr(chosen, "llm", None) is not None and getattr(chosen, "tok", None) is not None
        if model:  # a model call: the deployment's access code, like a chat message (server.py resolve_mode)
            access(request)
        if not drafts.allow(client_ip(request)):
            raise fail(429, "rate_limited", "too many drafts: wait a minute")
        lang = lang_of(body.lang)
        current = None
        if body.current is not None:
            try:
                current = spec.clean_agent({**body.current, "name": body.current.get("name") or "draft"})
            except (spec.SpecError, AttributeError):
                current = None
        text, _ = draft_mod.clean_input(body.description)
        if not text.strip():  # only orders to the assistant: nothing to draft, no model called, nothing counted
            raise fail(422, "draft_flagged", DRAFT_MESSAGES["draft_flagged"][lang])
        headers = dict((await asyncio.to_thread(quota_gate, request, chosen)) if model and quota_gate else {})
        undo = headers.pop("_undo", None)
        record = headers.pop("_record", None)
        try:
            got = await asyncio.to_thread(draft_mod.draft, chosen, body.description, current=current, lang=lang,
                                          available=list(cfg.tools), record=record)  # fmt: skip
        except draft_mod.DraftFlagged:
            raise fail(422, "draft_flagged", DRAFT_MESSAGES["draft_flagged"][lang]) from None
        except draft_mod.DraftFailed:
            if undo is not None:  # the model failed (down, invalid JSON): the draft costs nothing, as a chat turn
                await asyncio.to_thread(undo)
            raise fail(502, "draft_failed", DRAFT_MESSAGES["draft_failed"][lang]) from None
        except draft_mod.DraftUnchanged:
            if undo is not None:  # nothing changed: nothing counted
                await asyncio.to_thread(undo)
            raise HTTPException(422, {"code": "draft_unchanged", "message": DRAFT_MESSAGES["draft_unchanged"][lang],
                                      "suggestions": UNCHANGED_IDEAS[lang]}) from None
        return JSONResponse(got, headers=headers or None)

    @app.post("/api/studio/mcp/connect")
    async def mcp_connect(body: ConnectBody, request: Request) -> dict:
        """Connect to a server and list its tools. The token, if typed, is sealed and (local mode) handed back
        sealed; with an account and no new token, the saved one is used."""
        guard_request(request)
        access(request)
        if not limiter.allow(client_ip(request)):
            raise fail(429, "rate_limited", "too many connections, wait a minute")
        lang = lang_of(body.lang)
        me = who(request)
        try:
            raw = {**body.server, "id": body.server.get("id") or "probe-000"}
            srv = spec.clean_server(raw, cfg.policy)
        except spec.SpecError as e:
            code = e.code[4:] if e.code.startswith("mcp_") else e.code
            raise fail(422, code, mcp.message(code, lang)) from None
        token = (body.token or "").strip() or None
        sealed_out = None
        if token is None and srv["auth"]["kind"] != "none":
            sealed = body.sealed
            if me.signed_in and cfg.store is not None and not sealed:
                got = await store_call(cfg.store, "server_secrets", me.user_id, {"ids": [srv["id"]]})
                sealed = (got.get("secrets") or {}).get(srv["id"])
            if not sealed:
                raise fail(422, "token_required", "a token is needed for this server")
            try:
                token = seal.open_sealed(cfg.key, sealed, owner=me.owner, url=srv["url"])
            except seal.SealError:
                raise fail(422, "token_lost", mcp.message("token_lost", lang)) from None
        elif token is not None and srv["auth"]["kind"] != "none" and not me.signed_in:
            sealed_out = seal.seal(cfg.key, token, owner=me.owner, url=srv["url"])

        def listing():
            headers = mcp.auth_headers(srv["auth"]["kind"], token, srv["auth"].get("header"))
            client = mcp.McpClient(srv["url"], headers, policy=cfg.policy)
            try:
                info = client.initialize()
                tools = client.list_tools()
            finally:
                client.close()
            mcp.remember_listing(mcp.cache_key(srv["url"], headers), info, tools)
            return info, tools

        started = time.monotonic()
        try:
            info, tools = await asyncio.to_thread(listing)
        except mcp.McpError as e:
            # a code the page has words for (a bare HTTP status becomes « server_down » / « server_busy »), and
            # Bird's own sentence: never the server's text, never the address
            code = mcp.public_code(e.code)
            raise fail(502 if e.code not in ("bad_header",) else 422, code, mcp.message(code, lang)) from None
        ms = round((time.monotonic() - started) * 1000)
        print(json.dumps({"event": "studio_mcp_connect", "tools": len(tools), "ok": True}), flush=True)  # no URL
        # ``ms``: how long the handshake and the listing took (« Tester la connexion » says it)
        return {"server": info, "tools": tools, "url": srv["url"], "ms": ms,
                **({"sealed": sealed_out} if sealed_out else {})}  # fmt: skip

    # ---------------------------------------------------------------- account storage

    @app.get("/api/studio/library")
    async def library(request: Request) -> dict:
        guard_request(request)
        me, st = account(request)
        return await library_of(me, st)

    @app.post("/api/studio/import")
    async def import_library(request: Request) -> dict:
        guard_request(request)
        me, st = account(request)
        data = await _import_body(request, me.email)
        receipt = {"ok": True, **{kind: [item["id"] for item in rows] for kind, rows in data.items()}}
        got = await store_call(st, "library_import", me.user_id, data)
        if not isinstance(got, dict) or got.get("ok") is not True or got != receipt:
            raise fail(502, "store_error")
        return receipt

    async def write_agent(st, uid, op, args, expected):
        # The store compares the version and writes in the same critical section.
        # Existing clients that omit the precondition retain their original contract.
        if expected is not None:
            args["expected_version"] = expected
        got = await store_call(st, op, uid, args)
        version = got.get("version")
        if got.get("code") == "version_conflict":
            raise HTTPException(409, {"code": "version_conflict", "version": version})
        if op == "agent_delete":
            if got.get("ok") is not True:
                raise fail(502, "store_error")
        elif (type(version) is not int or version < 1 or got.get("ok") is False
              or (expected is not None and version != expected + 1)):
            raise fail(502, "store_error")
        elif op == "agent_restore":
            restored = got.get("agent")
            if not isinstance(restored, dict) or restored.get("id") != args["id"] or not restored.get("name"):
                raise fail(502, "store_error")
        return got

    @app.put("/api/studio/agents/{agent_id}")
    async def agent_save(agent_id: str, body: AgentSaveBody, request: Request) -> dict:
        guard_request(request)
        me, st = account(request)
        try:
            agent = spec.clean_agent({**body.agent, "id": agent_id})
        except spec.SpecError as e:
            raise fail(422, e.code, e.field) from None
        got = await write_agent(st, me.user_id, "agent_save", {"agent": agent}, body.expected_version)
        return {"agent": agent, "version": got.get("version"), "updated_at": got.get("updated_at")}

    @app.delete("/api/studio/agents/{agent_id}")
    async def agent_delete(agent_id: str, request: Request, expected_version: int | None = Query(None, ge=0)) -> dict:
        guard_request(request)
        me, st = account(request)
        await write_agent(st, me.user_id, "agent_delete", {"id": spec.check_id(agent_id)}, expected_version)
        return {"ok": True}

    @app.get("/api/studio/agents/{agent_id}/versions")
    async def agent_versions(agent_id: str, request: Request) -> dict:
        guard_request(request)
        me, st = account(request)
        return await store_call(st, "agent_versions", me.user_id, {"id": spec.check_id(agent_id)})

    @app.post("/api/studio/agents/{agent_id}/restore")
    async def agent_restore(agent_id: str, body: RestoreBody, request: Request) -> dict:
        guard_request(request)
        me, st = account(request)
        args = {"id": spec.check_id(agent_id), "version": body.version}
        return await write_agent(st, me.user_id, "agent_restore", args, body.expected_version)

    @app.put("/api/studio/skills/{skill_id}")
    async def skill_save(skill_id: str, body: SkillSaveBody, request: Request) -> dict:
        guard_request(request)
        me, st = account(request)
        try:
            skill = spec.clean_skill({"id": skill_id, "text": body.text})
        except spec.SpecError as e:
            raise fail(422, e.code, e.field) from None
        await store_call(st, "skill_save", me.user_id, {"skill": skill})
        return {"skill": skill}

    @app.delete("/api/studio/skills/{skill_id}")
    async def skill_delete(skill_id: str, request: Request) -> dict:
        guard_request(request)
        me, st = account(request)
        await store_call(st, "skill_delete", me.user_id, {"id": spec.check_id(skill_id)})
        return {"ok": True}

    @app.put("/api/studio/servers/{server_id}")
    async def server_save(server_id: str, body: ServerSaveBody, request: Request) -> dict:
        """Save a server (its tools as listed by « Connecter »). A new token is sealed here; the browser never gets
        it back, only ``auth.saved``."""
        guard_request(request)
        me, st = account(request)
        try:
            srv = spec.clean_server({**body.server, "id": server_id}, cfg.policy)
        except spec.SpecError as e:
            raise fail(422, e.code, e.field) from None
        token = (body.token or "").strip() or None
        sealed = seal.seal(cfg.key, token, owner=me.owner, url=srv["url"]) if token else None
        keep = body.keep_token and not token and srv["auth"]["kind"] != "none"
        got = await store_call(st, "server_save", me.user_id,
                               {"server": srv, "token_sealed": sealed, "keep_secret": keep})  # fmt: skip
        if got.get("has_secret") is not (keep or sealed is not None):
            raise fail(502, "store_error")
        return {"server": spec.public_server({**srv, "has_secret": got["has_secret"]})}

    @app.delete("/api/studio/servers/{server_id}")
    async def server_delete(server_id: str, request: Request) -> dict:
        guard_request(request)
        me, st = account(request)
        await store_call(st, "server_delete", me.user_id, {"id": spec.check_id(server_id)})
        return {"ok": True}

    return cfg


async def resolve_chat(request: Request, raw: dict, cfg: StudioConfig) -> dict:
    """The Studio payload of a chat request, validated, with where its secrets come from: {"payload", "owner",
    "secrets"}. Signed in: the tokens are the store's (the browser has none); a visitor: the sealed values it sent."""
    try:
        payload = spec.clean_payload(raw, cfg.policy)
    except spec.SpecError as e:
        raise fail(422, "studio_invalid", f"{e.code} {e.field}".strip()) from None
    payload["agent"]["tools"] = [t for t in payload["agent"]["tools"] if t in cfg.tools]
    me = identity.current(request)
    secrets = None
    if me.signed_in and cfg.store is not None and payload["servers"]:
        ids = [s["id"] for s in payload["servers"]]
        try:
            got = await asyncio.to_thread(cfg.store.call, "server_secrets", me.user_id, {"ids": ids})
            secrets = {k: v for k, v in (got.get("secrets") or {}).items() if isinstance(v, str)}
        except Exception:  # noqa: BLE001 - the store is down: the agent runs without its MCP tools
            secrets = {}
    return {"payload": payload, "owner": me.owner, "secrets": secrets, "cfg": cfg}
