"""The synced workspace and the memory (``/api/workspace/...``, docs/SYNC.md), mounted by ``server.create_app``.

Every route requires the same origin, a signed-in person (``accounts.require_user``), a data key and the feature
enabled for them (BIRD_SYNC / BIRD_MEMORY). Hosted account sync is on by default unless declined or deferred.
Memory and recall still require explicit choices. Bodies are sealed by ``crypto`` before reaching the database.
Nothing here logs a title, a message, a setting or a note.

Kill switch: BIRD_SYNC=0 makes every sync route answer ``404 {"code": "sync_off"}`` (the pages fall back to this
browser only); the data stays as it is, nothing is erased.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import hashlib
import json
import re
import time
from dataclasses import dataclass, field
from typing import Literal

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, StrictBool, ValidationError

from birds.canvas.tokens import Theme as CanvasTheme

from .. import accounts as accounts_mod
from . import crypto
from . import store as store_mod

MAX_REQUEST = 4_000_000  # Vercel's 4.5 MB request cap, with room
MAX_CONV_JSON = 3_000_000
MAX_TURNS = 2000
MAX_TITLE = 200
MAX_PREFS = 96_000  # « Mes demandes »: 30 requests of 2 000 characters at most
CONSENT_VERSION = 1
ASK_AGAIN_DAYS = 14
_ID = re.compile(r"^[\w-]{1,80}$", re.A)
_MEM_ID = re.compile(r"^m[A-Za-z0-9_-]{4,24}$")
_PROJECT_ID = re.compile(r"^p[A-Za-z0-9_-]{4,40}$")
# one project, measured in BYTES while its caps are in characters: 4 text files of 60 000 characters and 4 000
# characters of instructions, up to 3 bytes each in UTF-8 (a text in Greek, Arabic, Hindi, Chinese…) and JSON escapes
MAX_PROJECT_JSON = 4 * 60_000 * 3 + 4_000 * 3 + 60_000
CLOCK_SKEW_MS = 86_400_000  # a client's clock ahead by more than a day never locks a project (last write wins)


def fail(status: int, code: str, **extra) -> HTTPException:
    return HTTPException(status, {"code": code, "message": code, **extra})


# ---------------------------------------------------------------- the request bodies


class ConsentBody(BaseModel):
    history: StrictBool | None = None
    history_after: str | None = Field(default=None, min_length=1, max_length=80)
    sync: bool | Literal["later"] | None = None
    memory: bool | Literal["later"] | None = None
    footprint: bool | None = None
    v: int = 1


class Meta(BaseModel):
    model_config = ConfigDict(extra="ignore")
    title: str = Field(default="", max_length=MAX_TITLE)
    created: int | None = Field(default=None, ge=0)
    n: int | None = Field(default=None, ge=0, le=100_000)
    att: Literal["", "doc", "image"] = ""
    pin: int | None = Field(default=None, ge=0)
    arch: int | None = Field(default=None, ge=0)
    project: str = Field(default="", pattern=r"^(p[A-Za-z0-9_-]{4,40})?$")  # « Projets »: sealed with the title


class PutBody(BaseModel):
    base_rev: int = Field(ge=0)
    updated: int = Field(ge=0)
    meta: Meta
    conv: dict


class FlagsBody(BaseModel):
    pin: int | None = Field(default=None, ge=0)
    arch: int | None = Field(default=None, ge=0)
    title: str | None = Field(default=None, max_length=MAX_TITLE)
    project: str | None = Field(default=None, pattern=r"^(p[A-Za-z0-9_-]{4,40})?$")
    at: int = Field(ge=0)
    model_config = ConfigDict(extra="ignore")


class ProjectFile(BaseModel):
    """A project's file. A text file travels with its words (the same cap as an attachment); a PDF or an office file
    stays on the device that added it (IndexedDB, like a conversation's): only its name and size follow."""

    model_config = ConfigDict(extra="ignore")
    name: str = Field(min_length=1, max_length=160, pattern=r"^[^<>{}\[\]\\|\"\n\r\t/]+$")
    size: int = Field(default=0, ge=0, le=50_000_000)
    encoding: Literal["text", "base64"] = "text"
    content: str | None = Field(default=None, max_length=60_000)


class ProjectBody(BaseModel):
    """« Projets » (docs/PROJECTS.md): what follows the person, sealed (the database sees no name, no instruction,
    no file)."""

    model_config = ConfigDict(extra="ignore")
    name: str = Field(min_length=1, max_length=60)
    emoji: str = Field(default="", max_length=8)
    color: Literal["", "blue", "green", "amber", "rose", "violet", "slate"] = ""
    instructions: str = Field(default="", max_length=4000)
    files: list[ProjectFile] = Field(default_factory=list, max_length=8)
    created: int | None = Field(default=None, ge=0)


class ProjectPut(BaseModel):
    updated: int = Field(ge=0)
    project: ProjectBody


class ProjectDelete(BaseModel):
    updated: int = Field(ge=0)


class WipeBody(BaseModel):
    confirm: bool = False
    stop: bool = True


class CustomPrefs(BaseModel):
    model_config = ConfigDict(extra="ignore")
    on: bool = False
    about: str = Field(default="", max_length=1500)
    style: str = Field(default="", max_length=1500)


class VoicePrefs(BaseModel):
    """« Votre ton » (docs/PERSONALIZATION.md): typed fields, plus who set each one and when (``prov``)."""

    model_config = ConfigDict(extra="ignore")
    address: Literal["auto", "tu", "vous"] = "auto"
    length: Literal["balanced", "short", "detailed"] = "balanced"
    layout: Literal["auto", "bullets", "prose"] = "auto"
    emoji: Literal["auto", "none", "some"] = "auto"
    warmth: Literal["neutral", "warm", "direct", "formal"] = "neutral"
    name: str = Field(default="", max_length=40)
    audience: str = Field(default="", max_length=40)
    prov: dict[Literal["address", "length", "layout", "emoji", "warmth", "name", "audience"], dict] = Field(
        default_factory=dict)  # {field: {"src": "you" | "confirmed", "at": ms}}


class DefaultsPrefs(BaseModel):
    """Habits the person accepted as defaults (a proposal, then « Oui »): typed values only."""

    model_config = ConfigDict(extra="ignore")
    theme_deck: CanvasTheme | None = None
    reflexion: Literal["auto", "colibri", "hirondelle", "faucon", "chouette", "albatros"] | None = None
    prov: dict[Literal["theme_deck", "reflexion"], dict] = Field(default_factory=dict)


class SavedRequestPrefs(BaseModel):
    """« Mes demandes » (birds/web/static/answer-menu-data.js): a request the person kept, its « / » word, its text with
    {zones} to fill. Their own words, sealed like the custom instructions; never read by the server for anything."""

    model_config = ConfigDict(extra="ignore")
    id: str = Field(pattern=r"^r[a-z0-9]{6,20}$")
    name: str = Field(min_length=1, max_length=60)
    cmd: str = Field(min_length=1, max_length=24, pattern=r"^[a-z0-9-]+$")
    text: str = Field(min_length=1, max_length=2000)
    at: int = Field(default=0, ge=0)
    used: int = Field(default=0, ge=0)


class Prefs(BaseModel):
    """The settings that follow the person (an allowlist): never an endpoint, a token, an access code, a mode, a
    model or anything tied to this device (pairing, the open conversation, the sidebar)."""

    model_config = ConfigDict(extra="ignore")
    lang: Literal["fr", "en"] | None = None
    theme: Literal["system", "light", "dark"] | None = None
    thinking: bool | None = None
    reflexion: Literal["auto", "colibri", "hirondelle", "faucon", "chouette", "albatros"] | None = None
    custom: CustomPrefs | None = None
    agent: Literal["auto", "on", "off"] | None = None
    brief_city: str | None = Field(default=None, max_length=200)
    footprint: dict | None = None
    voice: VoicePrefs | None = None
    defaults: DefaultsPrefs | None = None
    requests: list[SavedRequestPrefs] | None = Field(default=None, max_length=30)  # « Mes demandes »


class PrefsBody(BaseModel):
    base_rev: int = Field(ge=0)
    updated: int = Field(ge=0)
    prefs: dict


class ExcerptItem(BaseModel):
    t: str = Field(max_length=6000)
    ts: int | None = None
    c: str | None = Field(default=None, pattern=r"^[\w-]{1,80}$")  # the conversation it was said in (provenance)


class RefreshBody(BaseModel):
    excerpt: list[ExcerptItem] = Field(default_factory=list, max_length=30)
    manual: bool = False
    lang: Literal["fr", "en"] = "fr"


class ItemBody(BaseModel):
    kind: Literal["role", "work", "tone", "format", "language", "avoid"]
    text: str = Field(min_length=1, max_length=400)
    status: Literal["on", "paused"] = "on"
    lang: Literal["fr", "en"] = "fr"


class PauseBody(BaseModel):
    paused: bool


# ---------------------------------------------------------------- configuration


@dataclass
class WorkspaceConfig:
    ring: crypto.Keyring | None
    store: store_mod.Workspace | None
    sync_mode: str = "0"
    memory_mode: str = "0"
    admin_emails: frozenset = frozenset()
    quotas: dict = field(default_factory=lambda: {"free": (500, 50_000_000), "pro": (5000, 500_000_000)})
    runs_cap: int = 2000
    backend: object = None  # the hosted model (memory), or None
    enabled: bool = False  # accounts on
    personalize_mode: str = "0"  # BIRD_PERSONALIZE: "1" everyone, "owner" the admin accounts, "0" off

    account_history: bool = False  # signed-in hosted accounts

    def perso(self, member) -> bool:
        """« Votre ton », « Pourquoi ? », the proposals and the recall tools, for this person (BIRD_PERSONALIZE)."""
        m = self.personalize_mode
        return m == "1" or (m == "owner" and member is not None and member.email.lower() in self.admin_emails)

    def deploy(self) -> dict:
        """What /api/health says: whether this deployment offers each feature at all."""
        ok = self.enabled and self.ring is not None and self.store is not None
        mem = ok and self.memory_mode != "0" and model_ready(self.backend)
        return {"sync": ok and self.sync_mode != "0", "memory": mem}

    def offered(self, member) -> tuple[bool, bool]:
        d = self.deploy()

        def on(mode: str) -> bool:
            return mode == "1" or (mode == "owner" and member.email.lower() in self.admin_emails)

        return d["sync"] and on(self.sync_mode), d["memory"] and on(self.memory_mode)


def model_ready(backend) -> bool:
    return getattr(backend, "llm", None) is not None and getattr(backend, "tok", None) is not None


def config_from(s, *, store=None, ring=None, backend=None, enabled=True) -> WorkspaceConfig:
    ring = ring if ring is not None else crypto.Keyring.from_env()
    if ring is None and (s.sync_mode != "0" or s.memory_mode != "0"):
        print(json.dumps({"event": "workspace", "error": "no_data_key"}), flush=True)  # once, at start
    return WorkspaceConfig(
        ring=ring,
        store=store if store is not None else store_mod.from_settings(s),
        sync_mode=s.sync_mode,
        memory_mode=s.memory_mode,
        admin_emails=frozenset(e.lower() for e in (s.admin_emails or ())),
        quotas={"free": tuple(s.sync_quota_free), "pro": tuple(s.sync_quota_pro)},
        runs_cap=int(s.memory_runs_per_day),
        backend=backend,
        enabled=enabled,
        account_history=enabled and bool(getattr(s, "supabase_url", "")),
        personalize_mode=getattr(s, "personalize_mode", "0"),
    )


def _iso_age_days(value, now: float) -> float | None:
    if not value:
        return None
    try:
        t = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None
    return (now - t) / 86400


def _account_default(cfg: WorkspaceConfig, st: dict) -> bool:
    return cfg.account_history and store_mod.account_default(st)


def _account_history(cfg: WorkspaceConfig, st: dict) -> bool:
    return cfg.account_history and st.get("sync_on", False) is None and st.get("history_on") is True


def public_state(cfg: WorkspaceConfig, member, st: dict, now: float | None = None) -> dict:
    """The ``workspace`` object of /api/auth/me and GET /api/workspace."""
    now = time.time() if now is None else now
    sync_ok, mem_ok = cfg.offered(member)
    explicit = st.get("sync_on") is True and sync_ok
    default = sync_ok and _account_default(cfg, st)
    sync_on = explicit or default
    mem_on = st.get("memory_on") is True and mem_ok
    history = sync_ok and _account_history(cfg, st)
    decided = st.get("sync_on") is not None or (cfg.account_history and st.get("history_on") is not None)
    # Hosted accounts manage optional settings and memory in Settings. Keep the
    # original consent and reminder flow on deployments without account history.
    undecided = not cfg.account_history and ((sync_ok and not decided) or (mem_ok and st.get("memory_on") is None))
    asked = int(st.get("ws_asked") or 0)
    later_age = _iso_age_days(st.get("ws_later_at"), now)
    ask = bool(undecided) and (asked == 0 or (asked == 1 and later_age is not None and later_age >= ASK_AGAIN_DAYS))
    max_convs, max_bytes = cfg.quotas.get(member.tier, cfg.quotas["free"])
    last = st.get("last_run")
    age = _iso_age_days(last, now)
    return {
        "sync": {"available": sync_ok, "on": sync_on, "decided": decided,
                 **({"default_on": True} if default else {}),
                 **({"history_available": True} if cfg.account_history and sync_ok else {}),
                 **({"history_after": st["sync_decided"]} if cfg.account_history and sync_ok
                    and st.get("sync_on") is not None and st.get("sync_decided") else {}),
                 **({"history": True} if history else {}), "footprint": sync_on and store_mod.footprint_enabled(st, cfg.account_history)},
        "memory": {"available": mem_ok, "on": mem_on, "paused": bool(st.get("memory_paused")),
                   "decided": st.get("memory_on") is not None, "last_run": last,
                   "manual_ok": st.get("manual_day") != dt.datetime.fromtimestamp(now, dt.UTC).date().isoformat(),
                   "count": int(st.get("mem_count") or 0), "rev": int(st.get("mem_rev") or 0),
                   "due": mem_on and not st.get("memory_paused") and (age is None or age >= 1)},
        "ask": ask,
        # BIRD_PERSONALIZE: the tone and « Pourquoi ? » for this person; the recall tools need the synced copy too
        "perso": {"on": cfg.perso(member), "recall": cfg.perso(member) and explicit},
        "epoch": int(st.get("ws_epoch") or 0),
        "cursor": int(st.get("cursor") or 0),
        "quota": {"bytes": int(st.get("bytes") or 0), "max_bytes": max_bytes, "convs": int(st.get("convs") or 0),
                  "max_convs": max_convs},
    }  # fmt: skip


# ---------------------------------------------------------------- the routes


def register(app, cfg: WorkspaceConfig, *, same_origin, api_error) -> WorkspaceConfig:
    app.state.workspace = cfg
    windows = {"read": accounts_mod.Window(120, 60), "write": accounts_mod.Window(60, 60),
               "export": accounts_mod.Window(3, 3600), "refresh": accounts_mod.Window(8, 3600)}  # fmt: skip
    mem_cache: dict[tuple[str, int], tuple[float, int, int, list]] = {}

    def forget_cached(uid: str) -> None:
        """This person's notes changed: no turn on this instance reads the cached ones again."""
        for key in [k for k in mem_cache if k[0] == uid]:
            mem_cache.pop(key, None)

    async def call(op: str, uid: str, args: dict) -> dict:
        if cfg.account_history and op in store_mod.SYNC_WRITES:
            args = {**args, "_sync_guard": True}
        try:
            return await asyncio.to_thread(cfg.store.call, op, uid, args)
        except store_mod.WorkspaceError as e:
            if e.code == "no_consent":
                raise fail(403, e.code) from None
            raise fail(404 if e.code == "not_found" else 502, e.code if e.code == "not_found" else "store_error") from None
        except Exception:  # noqa: BLE001 - network or database: never the details to the browser
            raise fail(502, "store_unreachable") from None

    def gate(request: Request, kind: str, what: str = "sync"):
        same_origin(request)
        member = accounts_mod.require_user(request)
        # An old tab can still have account A's drafts after another tab
        # changed the cookie to account B. Authentication still comes solely
        # from the cookie. This is a precondition, never a credential.
        expected = request.headers.get("x-bird-workspace")
        if expected is not None:
            tag = hashlib.sha256(("bird-owner|" + member.email.strip().lower()).encode()).hexdigest()[:16]
            if expected != tag:
                raise fail(412, "account_changed")
        sync_ok, mem_ok = cfg.offered(member)
        if what == "sync" and not sync_ok:
            raise fail(404, "sync_off")
        if what == "memory" and not mem_ok:
            raise fail(404, "memory_off")
        if what == "any" and not (sync_ok or mem_ok):
            raise fail(404, "sync_off")
        if not windows[kind].allow(member.id):
            raise fail(429, "rate_limited")
        return member

    async def consented(member, what: str) -> dict:
        st = await call("state", member.id, {})
        if what in ("sync", "history") and st.get("sync_on") is not True and not _account_default(cfg, st):
            if what != "history" or not _account_history(cfg, st):
                raise fail(403, "no_consent")
        if what == "memory" and st.get("memory_on") is not True:
            raise fail(403, "no_consent")
        return st

    def open_meta(uid: str, row: dict) -> dict:
        meta: dict = {"title": ""}
        if row.get("meta"):
            try:
                meta = crypto.open_(cfg.ring, row["key_id"], crypto.unb64(row["meta"]), uid=uid, kind="meta", rid=row["id"])
            except crypto.SealError:
                meta = {"title": "", "unreadable": True}
        project = str(meta.get("project") or "")
        return {"title": str(meta.get("title") or "")[:MAX_TITLE], "created": row.get("created"), "n": row.get("n"),
                "att": row.get("att") or "", "pin": row.get("pin"), "arch": row.get("arch"),
                "project": project if _PROJECT_ID.fullmatch(project) else "",
                **({"unreadable": True} if meta.get("unreadable") else {})}  # fmt: skip

    def open_body(uid: str, row: dict, kind: str, rid: str):
        try:
            return crypto.open_(cfg.ring, row["key_id"], crypto.unb64(row["body"]), uid=uid, kind=kind, rid=rid)
        except crypto.SealError:
            print(json.dumps({"event": "workspace", "error": "unreadable", "kind": kind}), flush=True)  # no id
            raise fail(500, "unreadable") from None

    def sealed(uid: str, obj, kind: str, rid: str) -> tuple[str, str]:
        kid, blob = crypto.seal(cfg.ring, obj, uid=uid, kind=kind, rid=rid)
        return kid, crypto.b64(blob)

    def workspace_me(request, member):
        offered = cfg.offered(member)
        if not any(offered):
            return {"perso": {"on": True, "recall": False}} if cfg.perso(member) else None
        try:
            st = cfg.store.call("state", member.id, {})
        except Exception:  # noqa: BLE001 - the database is away: the page works as before, nothing synced
            request.state.history_unavailable = offered[0]
            return None
        return public_state(cfg, member, st)

    app.state.workspace_me = workspace_me

    # ------------------------------------------------------------ state and consent

    @app.get("/api/workspace", include_in_schema=False)
    async def ws_state(request: Request) -> dict:
        member = gate(request, "read", "any")
        return public_state(cfg, member, await call("state", member.id, {}))

    @app.post("/api/workspace/consent", include_in_schema=False)
    async def ws_consent(body: ConsentBody, request: Request) -> dict:
        member = gate(request, "write", "any")
        sync_ok, mem_ok = cfg.offered(member)

        def value(v, ok):
            if v is None or not ok:
                return None
            return "later" if v == "later" else ("yes" if v else "no")

        args = {"sync": value(body.sync, sync_ok), "memory": value(body.memory, mem_ok), "version": CONSENT_VERSION,
                "later": "later" in (body.sync, body.memory)}  # fmt: skip
        if body.history_after is not None:
            if body.history is not True:
                raise fail(400, "bad_request")
            args["history_after"] = body.history_after
        if body.history is not None:
            if not (cfg.account_history and sync_ok) or body.sync is not None or body.footprint is not None:
                raise fail(400, "bad_request")
            args["history"] = value(body.history, sync_ok)
        # A reminder about memory must never disable existing conversation history.
        if cfg.account_history and args["memory"] == "later" and args["sync"] is None:
            args["later"] = False
        if body.footprint is not None:
            args["footprint"] = body.footprint
        st = await call("consent", member.id, args)
        if args["memory"] == "no":  # memory turned off: its notes go at once (nothing kept « just in case »)
            await call("mem_clear", member.id, {})
        forget_cached(member.id)
        print(json.dumps({"event": "workspace_consent", "sync": args["sync"], "memory": args["memory"]}), flush=True)
        return public_state(cfg, member, st)

    # ------------------------------------------------------------ conversations

    def changes_page(member, got, since):
        if got.get("reset"):
            return {"reset": True, "items": [], "cursor": 0, "more": False, "epoch": got.get("epoch", 0)}
        items = []
        for row in got.get("items") or []:
            item = {"id": row["id"], "rev": row["rev"], "deleted": bool(row.get("deleted")), "updated": row.get("updated")}
            if not item["deleted"]:
                item["meta"] = open_meta(member.id, row)
            items.append(item)
        return {"items": items, "cursor": got.get("cursor", since), "more": bool(got.get("more")),
                "epoch": got.get("epoch", 0)}  # fmt: skip

    def first_page(request, member, info):
        # The authenticated bootstrap already read this profile's current
        # consent. Never send message bodies or use a cached permission.
        sync = info.get("sync") or {}
        if (not sync.get("available") or not (sync.get("on") or sync.get("history"))
                or getattr(request.app.state, "bird_local", None) is not None):
            return None
        if gate(request, "read").id != member.id:
            raise fail(412, "account_changed")
        try:
            got = cfg.store.call("changes", member.id, {"since": 0, "limit": 200})
            if got.get("epoch") == info.get("epoch") and not got.get("reset"):
                return changes_page(member, got, 0)
        except Exception:  # noqa: BLE001 - optional fast path, fall back to the normal changes endpoint
            return None
        return None

    app.state.workspace_first_page = first_page

    @app.get("/api/workspace/changes", include_in_schema=False)
    async def ws_changes(request: Request, since: int = 0, limit: int = 100) -> dict:
        member = gate(request, "read")
        await consented(member, "history")
        got = await call("changes", member.id, {"since": max(0, since), "limit": max(1, min(200, limit))})
        return changes_page(member, got, since)

    @app.get("/api/workspace/convs/{cid}", include_in_schema=False)
    async def ws_get(cid: str, request: Request) -> dict:
        member = gate(request, "read")
        if not _ID.fullmatch(cid):
            raise fail(422, "bad_id")
        await consented(member, "history")
        row = await call("get", member.id, {"id": cid})
        conv = open_body(member.id, row, "conv", cid)
        return {"id": cid, "rev": row["rev"], "updated": row.get("updated"), "conv": conv,
                "meta": open_meta(member.id, row)}  # fmt: skip

    @app.put("/api/workspace/convs/{cid}", include_in_schema=False)
    async def ws_put(cid: str, request: Request):
        member = gate(request, "write")
        if not _ID.fullmatch(cid):
            raise fail(422, "bad_id")
        size = int(request.headers.get("content-length") or 0)
        if size > MAX_REQUEST:
            raise fail(413, "too_large")
        raw = await request.body()
        if len(raw) > MAX_REQUEST:
            raise fail(413, "too_large")
        try:
            body = PutBody.model_validate_json(raw)
        except ValidationError:
            raise fail(422, "invalid_request") from None
        turns = body.conv.get("turns")
        if not isinstance(turns, list) or not turns or len(turns) > MAX_TURNS:
            raise fail(422, "invalid_request")
        conv = {**body.conv, "id": cid}
        for k in ("temp", "device"):
            if conv.get(k):
                raise fail(422, "not_syncable")  # a temporary or « this device only » conversation never leaves it
        conv_json = json.dumps(conv, ensure_ascii=False, separators=(",", ":"))
        if len(conv_json.encode("utf-8")) > MAX_CONV_JSON:
            raise fail(413, "too_large")
        st = await consented(member, "history")
        del st
        kid, body_b64 = sealed(member.id, conv, "conv", cid)
        _, meta_b64 = sealed(member.id, {"title": body.meta.title, "project": body.meta.project}, "meta", cid)
        max_convs, max_bytes = cfg.quotas.get(member.tier, cfg.quotas["free"])
        got = await call("put", member.id, {
            "id": cid, "base_rev": body.base_rev, "updated": body.updated, "created": body.meta.created,
            "n": body.meta.n if body.meta.n is not None else len(turns), "att": body.meta.att, "pin": body.meta.pin,
            "arch": body.meta.arch, "key_id": kid, "meta": meta_b64, "body": body_b64, "max_convs": max_convs,
            "max_bytes": max_bytes,
        })  # fmt: skip
        if got.get("ok") is False:
            if got.get("code") == "quota":
                raise fail(413, "quota", convs=got.get("convs"), bytes=got.get("bytes"))
            raise fail(409, "conflict", rev=got.get("rev"), updated=got.get("updated"), deleted=bool(got.get("deleted")))
        return {"rev": got["rev"]}

    @app.patch("/api/workspace/convs/{cid}/flags", include_in_schema=False)
    async def ws_flags(cid: str, body: FlagsBody, request: Request) -> dict:
        member = gate(request, "write")
        if not _ID.fullmatch(cid):
            raise fail(422, "bad_id")
        await consented(member, "history")
        args: dict = {"id": cid, "at": body.at}
        sent = body.model_dump(exclude_unset=True)
        for k in ("pin", "arch"):
            if k in sent:
                args[k] = sent[k]
        if body.title is not None or body.project is not None:  # the page sends both, sealed together
            meta = {"title": body.title or "", "project": body.project or ""}
            args["key_id"], args["meta"] = sealed(member.id, meta, "meta", cid)
        got = await call("flags", member.id, args)
        return {"rev": got["rev"]}

    @app.delete("/api/workspace/convs/{cid}", include_in_schema=False)
    async def ws_delete(cid: str, request: Request) -> dict:
        member = gate(request, "write")
        if not _ID.fullmatch(cid):
            raise fail(422, "bad_id")
        await consented(member, "history")
        got = await call("delete", member.id, {"id": cid})
        return {"rev": got["rev"]}

    @app.delete("/api/workspace/convs", include_in_schema=False)
    async def ws_wipe(body: WipeBody, request: Request) -> dict:
        """Acknowledge the new conversation epoch and report any unconfirmed project erasure separately."""
        member = gate(request, "write")
        if not body.confirm:
            raise fail(400, "confirm")
        got = await call("wipe", member.id, {"stop": body.stop})
        epoch = got.get("epoch") if isinstance(got, dict) else None
        if type(epoch) is not int or epoch < 1 or got.get("ok") is not True:
            raise fail(502, "store_error")
        try:
            receipt = await call("proj_wipe", member.id, {})
            projects = isinstance(receipt, dict) and receipt.get("ok") is True
        except HTTPException:  # 0013 not applied yet, or the database is away: the conversations' wipe did happen
            projects = False
        print(json.dumps({"event": "workspace_wipe", "ok": projects, "projects": projects}), flush=True)
        return {"ok": True, "epoch": epoch, **({} if projects else {"incomplete": ["projects"]})}

    # ------------------------------------------------------------ « Projets » (docs/PROJECTS.md)

    def clean_project(raw: ProjectBody) -> dict:
        out = raw.model_dump()
        out["name"] = " ".join(out["name"].split())[:60]
        if not out["name"]:
            raise fail(422, "invalid_project")
        for f in out["files"]:
            if f["encoding"] == "base64":
                f["content"] = None  # a PDF or an office file stays on the device that added it
        return out

    def open_project(uid: str, row: dict) -> dict | None:
        try:
            got = crypto.open_(cfg.ring, row["key_id"], crypto.unb64(row["body"]), uid=uid, kind="project", rid=row["id"])
        except (crypto.SealError, KeyError, TypeError, ValueError):
            return None
        try:
            return clean_project(ProjectBody.model_validate(got))
        except (ValidationError, HTTPException):
            return None

    async def keep_words(uid: str, pid: str, project: dict) -> None:
        """A text file sent without its words (this device could not keep them): the server's copy keeps its own,
        never wiped by a device that lacks them; a file the server does not know either is dropped."""
        row = (await call("proj_get", uid, {"id": pid})).get("item")
        old = open_project(uid, row) if row and not row.get("deleted") else None
        words = {f["name"]: f["content"] for f in (old or {}).get("files") or [] if f.get("content")}
        project["files"] = [
            {**f, "content": words.get(f["name"])} if f["encoding"] == "text" and f["content"] is None else f
            for f in project["files"]
            if f["encoding"] != "text" or f["content"] is not None or f["name"] in words
        ]

    @app.get("/api/workspace/projects", include_in_schema=False)
    async def ws_projects(request: Request) -> dict:
        """Every project of the person, opened (a few dozens at most), and the tombstones of the deleted ones."""
        member = gate(request, "read")
        await consented(member, "sync")
        got = await call("proj_list", member.id, {})
        items = []
        for row in got.get("items") or []:
            item = {"id": row["id"], "rev": row["rev"], "updated": row.get("updated"), "deleted": bool(row.get("deleted"))}
            if not item["deleted"]:
                item["project"] = open_project(member.id, row)
                if item["project"] is None:
                    item["unreadable"] = True
            items.append(item)
        return {"items": items}

    @app.put("/api/workspace/projects/{pid}", include_in_schema=False)
    async def ws_project_put(pid: str, request: Request) -> dict:
        member = gate(request, "write")
        if not _PROJECT_ID.fullmatch(pid):
            raise fail(422, "bad_id")
        raw = await request.body()
        if len(raw) > MAX_PROJECT_JSON:
            raise fail(413, "too_large")
        try:
            body = ProjectPut.model_validate_json(raw)
        except ValidationError:
            raise fail(422, "invalid_request") from None
        project = clean_project(body.project)
        await consented(member, "sync")
        if any(f["encoding"] == "text" and f["content"] is None for f in project["files"]):
            await keep_words(member.id, pid, project)
        kid, b64 = sealed(member.id, project, "project", pid)
        updated = min(body.updated, int(time.time() * 1000) + CLOCK_SKEW_MS)
        got = await call("proj_put", member.id, {"id": pid, "updated": updated, "key_id": kid, "body": b64,
                                                "max_projects": store_mod.MAX_PROJECTS})  # fmt: skip
        if got.get("ok") is False:
            if got.get("code") == "quota":
                raise fail(413, "quota", projects=got.get("projects"))
            raise fail(409, "conflict", rev=got.get("rev"), updated=got.get("updated"), deleted=bool(got.get("deleted")))
        return {"rev": got["rev"]}

    @app.delete("/api/workspace/projects/{pid}", include_in_schema=False)
    async def ws_project_delete(pid: str, body: ProjectDelete, request: Request) -> dict:
        """A tombstone: the other devices take the project away too (its conversations stay, out of any project)."""
        member = gate(request, "write")
        if not _PROJECT_ID.fullmatch(pid):
            raise fail(422, "bad_id")
        await consented(member, "sync")
        updated = min(body.updated, int(time.time() * 1000) + CLOCK_SKEW_MS)
        got = await call("proj_delete", member.id, {"id": pid, "updated": updated})
        if got.get("ok") is False:
            raise fail(409, "conflict", rev=got.get("rev"), updated=got.get("updated"), deleted=bool(got.get("deleted")))
        return {"rev": got["rev"]}

    # ------------------------------------------------------------ settings

    def clean_prefs(raw: dict, footprint: bool) -> dict:
        try:
            p = Prefs.model_validate(raw)
        except ValidationError:
            raise fail(422, "invalid_prefs") from None
        out = p.model_dump(exclude_none=True)
        if "footprint" in out and (not footprint or len(json.dumps(out["footprint"])) > 12_000):
            out.pop("footprint")
        return out

    @app.get("/api/workspace/prefs", include_in_schema=False)
    async def ws_prefs_get(request: Request) -> dict:
        member = gate(request, "read")
        st = await consented(member, "sync")
        row = await call("prefs_get", member.id, {})
        if not row.get("body"):
            return {"rev": 0, "prefs": None}
        prefs = open_body(member.id, row, "prefs", "prefs")
        return {"rev": row["rev"], "updated": row.get("updated"),
                "prefs": clean_prefs(prefs, store_mod.footprint_enabled(st, cfg.account_history))}  # fmt: skip

    @app.put("/api/workspace/prefs", include_in_schema=False)
    async def ws_prefs_put(body: PrefsBody, request: Request) -> dict:
        member = gate(request, "write")
        # measured in characters as written (an « é » counts 1, not the 6 of its ASCII escape): 30 accented requests fit
        if len(json.dumps(body.prefs, ensure_ascii=False)) > MAX_PREFS:
            raise fail(413, "too_large")
        st = await consented(member, "sync")
        prefs = clean_prefs(body.prefs, store_mod.footprint_enabled(st, cfg.account_history))
        kid, b64 = sealed(member.id, prefs, "prefs", "prefs")
        got = await call("prefs_put", member.id, {"base_rev": body.base_rev, "updated": body.updated, "key_id": kid,
                                                 "body": b64, "_with_footprint": "footprint" in prefs})  # fmt: skip
        if got.get("ok") is False:
            raise fail(409, "conflict", rev=got.get("rev"))
        return {"rev": got["rev"], "prefs": prefs}

    # ------------------------------------------------------------ export

    @app.get("/api/workspace/export", include_in_schema=False)
    async def ws_export(request: Request):
        member = gate(request, "export", "any")
        st = await call("state", member.id, {})
        uid = member.id
        # the first page before the 200: a store that cannot be reached is a clean 502, never a broken file
        first_page = await call("export_page", uid, {"after": "", "limit": 50})

        def pages():
            yield '{"format":"bird.account-export","version":1,"exported":' + json.dumps(
                dt.datetime.now(dt.UTC).isoformat()) + ',"account":' + json.dumps(
                {"email": member.email, "tier": member.tier}) + ',"workspace":' + json.dumps(
                public_state(cfg, member, st))  # fmt: skip
            prefs = None
            try:
                row = cfg.store.call("prefs_get", uid, {})
                if row.get("body"):
                    prefs = crypto.open_(cfg.ring, row["key_id"], crypto.unb64(row["body"]), uid=uid, kind="prefs",
                                         rid="prefs")  # fmt: skip
            except Exception:  # noqa: BLE001
                prefs = None
            yield ',"prefs":' + json.dumps(prefs, ensure_ascii=False)
            index, after, consents, first, incomplete = [], "", [], True, False
            yield ',"conversations":{"format":"bird.conversations","version":1,"conversations":{'
            page = first_page
            while True:
                consents = page.get("consents") or consents
                for row in page.get("items") or []:
                    try:
                        conv = crypto.open_(cfg.ring, row["key_id"], crypto.unb64(row["body"]), uid=uid, kind="conv",
                                            rid=row["id"])  # fmt: skip
                    except crypto.SealError:
                        continue
                    meta = open_meta(uid, row)
                    index.append({"id": row["id"], "title": meta["title"], "created": row.get("created"),
                                  "updated": row.get("updated"), "n": row.get("n"), "att": row.get("att") or "",
                                  **({"pin": row["pin"]} if row.get("pin") else {}),
                                  **({"arch": row["arch"]} if row.get("arch") else {})})  # fmt: skip
                    yield ("" if first else ",") + json.dumps(row["id"]) + ":" + json.dumps(conv, ensure_ascii=False)
                    first = False
                after = page.get("next")
                if not after:
                    break
                try:
                    page = cfg.store.call("export_page", uid, {"after": after, "limit": 50})
                except Exception:  # noqa: BLE001 - the store went away mid-stream: the file stays valid JSON, flagged
                    incomplete = True
                    break
            yield '},"index":' + json.dumps(index, ensure_ascii=False) + "}"
            memory = []
            try:
                got = cfg.store.call("mem_get", uid, {})
                memory = [_open_item(uid, i) for i in got.get("items") or []]
            except Exception:  # noqa: BLE001
                memory = []
            yield ',"memory":' + json.dumps([m for m in memory if m], ensure_ascii=False)
            projects = []
            try:  # « Projets »: the same shape as the page's own export (backup.js), re-imported there
                for row in cfg.store.call("proj_list", uid, {}).get("items") or []:
                    got = None if row.get("deleted") else open_project(uid, row)
                    if got:
                        projects.append({"id": row["id"], "updated": row.get("updated"), **got})
            except Exception:  # noqa: BLE001
                projects = []
            yield ',"projects":' + json.dumps(projects, ensure_ascii=False)
            if incomplete:  # the page says « Export incomplet, réessayez » (workspace.js exportAll)
                yield ',"incomplete":true,"error":"store_unreachable"'
            yield ',"consents":' + json.dumps(consents, ensure_ascii=False, default=str) + "}"

        name = f"bird-export-{dt.date.today().isoformat()}.json"
        return StreamingResponse(pages(), media_type="application/json",
                                 headers={"Content-Disposition": f'attachment; filename="{name}"',
                                          "Cache-Control": "no-store"})  # fmt: skip

    # ------------------------------------------------------------ memory

    from birds.harness import memory as memory_mod

    def _open_item(uid: str, row: dict) -> dict | None:
        try:
            got = crypto.open_(cfg.ring, row["key_id"], crypto.unb64(row["body"]), uid=uid, kind="mem", rid=row["id"])
        except crypto.SealError:
            return None
        origin = str(got.get("origin") or "")
        return {"id": row["id"], "kind": row["kind"], "text": str(got.get("text") or ""), "source": row["source"],
                "status": row["status"], "updated": row.get("updated"),
                "origin": origin if _ID.fullmatch(origin) else "", "created": got.get("created") or row.get("updated"),
                "uses": int(row.get("uses") or 0), "last_used": row.get("last_used")}  # fmt: skip

    def _seal_item(uid: str, item: dict) -> dict:
        """The text and its provenance (where and when it was learned) sealed together: the database sees neither;
        the use count and the last use stay in clear (0010_personal.sql: a number and a date, never a word)."""
        body = {"text": item["text"], "origin": item.get("origin") or "", "created": item.get("created") or now_iso()}
        kid, b64 = sealed(uid, body, "mem", item["id"])
        return {"id": item["id"], "kind": item["kind"], "source": item.get("source", "bird"),
                "status": item.get("status", "on"), "key_id": kid, "body": b64, "uses": int(item.get("uses") or 0),
                "last_used": item.get("last_used")}  # fmt: skip

    def _snapshot(uid: str, items: list[dict], rev_hint: int) -> dict:
        """What a turn reads: the active notes' lines (older readers) and the notes with their id and kind (the turn's
        selection under its budget, « Pourquoi ? », the use count)."""
        lines = memory_mod.remember_lines(items)
        notes = [{"id": i["id"], "kind": i["kind"], "text": memory_mod.clean_text(i["text"]),
                  "source": i.get("source", "bird")} for i in items
                 if i.get("status", "on") == "on" and memory_mod.clean_text(i["text"]) in lines]  # fmt: skip
        kid, b64 = sealed(uid, {"remember": lines, "notes": notes}, "mem", "snapshot")
        return {"key_id": kid, "body": b64}

    async def items_of(uid: str) -> tuple[list[dict], dict]:
        got = await call("mem_get", uid, {})
        return [i for i in (_open_item(uid, r) for r in got.get("items") or []) if i], got

    def base_of(got: dict) -> int:
        """The revision of the notes a write was built from (mem_get): the store refuses the write when another one
        (a note typed in another tab, « memory off », the model's run) came in between (0011_memory_rev.sql)."""
        return int(got.get("rev") or 0)

    def conflict(got: dict) -> bool:
        return got.get("ok") is False and got.get("code") == "conflict"

    def mem_public(st: dict, items: list[dict], got: dict, member) -> dict:
        pub = public_state(cfg, member, st)["memory"]
        return {**pub, "items": items, "last_run": got.get("last_run") or pub["last_run"],
                "paused": bool(got.get("paused", pub["paused"]))}  # fmt: skip

    @app.get("/api/workspace/memory", include_in_schema=False)
    async def ws_memory(request: Request) -> dict:
        member = gate(request, "read", "memory")
        st = await call("state", member.id, {})
        if not st.get("memory_on"):
            return {**public_state(cfg, member, st)["memory"], "items": []}
        items, got = await items_of(member.id)
        return mem_public(st, items, got, member)

    @app.post("/api/workspace/memory/refresh", include_in_schema=False)
    async def ws_memory_refresh(body: RefreshBody, request: Request):
        member = gate(request, "refresh", "memory")
        st = await consented(member, "memory")
        if st.get("memory_paused"):
            return Response(status_code=204)
        quoted = memory_mod.excerpt([i.model_dump() for i in body.excerpt], body.lang)
        if not quoted.strip():
            return Response(status_code=204)
        day = dt.datetime.now(dt.UTC).date().isoformat()
        claim = await call("mem_claim", member.id, {"day": day, "manual": body.manual, "cap": cfg.runs_cap})
        if not claim.get("ok"):
            return Response(status_code=204, headers={"X-Bird-Memory": str(claim.get("reason") or "not_due")})
        items, got = await items_of(member.id)
        base = base_of(got)
        llm, tok = getattr(cfg.backend, "llm", None), getattr(cfg.backend, "tok", None)
        try:
            new, meta = await asyncio.to_thread(memory_mod.extract, llm, tok, body.lang, items, quoted)
        except Exception:  # noqa: BLE001 - endpoint down, invalid JSON, cut off: nothing changes
            print(json.dumps({"event": "memory_refresh", "ok": False}), flush=True)
            return JSONResponse({"items": items, "changed": False, "failed": True})
        before = {i["id"]: i for i in items}
        excerpt_rows = [i.model_dump() for i in body.excerpt]
        for i in new:
            old = before.get(i["id"])
            if old is not None:
                i.update({k: old.get(k) for k in ("origin", "created", "uses", "last_used")})
            else:
                i.update(origin=provenance(i["text"], excerpt_rows), created=now_iso(), uses=0, last_used=None)
        changed = [(i["id"], i["kind"], i["text"], i["status"]) for i in new] != [
            (i["id"], i["kind"], i["text"], i["status"]) for i in items]  # fmt: skip
        wrote = await call("mem_set", member.id, {"items": [_seal_item(member.id, i) for i in new], "ran": True,
                                                  "snapshot": _snapshot(member.id, new, 0), "base_rev": base})  # fmt: skip
        if conflict(wrote):
            # the notes changed while the model read (a note typed, « memory off », a pause): its run is dropped,
            # never written over them; the next run starts from what the person left
            print(json.dumps({"event": "memory_refresh", "ok": False, "conflict": True}), flush=True)
            return Response(status_code=204, headers={"X-Bird-Memory": "conflict"})
        forget_cached(member.id)
        print(json.dumps({"event": "memory_refresh", "ok": True, "n": len(new), "changed": changed,
                          "seconds": meta.get("seconds")}), flush=True)  # counts only, never a note
        st = await call("state", member.id, {})
        items, got = await items_of(member.id)
        return {**mem_public(st, items, got, member), "changed": changed}

    @app.put("/api/workspace/memory/items/{mid}", include_in_schema=False)
    async def ws_memory_item(mid: str, body: ItemBody, request: Request) -> dict:
        member = gate(request, "write", "memory")
        if not _MEM_ID.fullmatch(mid):
            raise fail(422, "bad_id")
        await consented(member, "memory")
        why = memory_mod.check(body.text)
        if why == "empty" or len(body.text.strip()) > memory_mod.MAX_TEXT:
            raise fail(422, "too_long" if why != "empty" else "empty")
        if why:
            raise fail(422, why)
        items, got = await items_of(member.id)
        old = next((i for i in items if i["id"] == mid), None)
        if old is None or old["text"] != memory_mod.clean_text(body.text):
            # a new or reworded note: the model reads it too, through the extraction's schema (an order or a claim
            # of rights is refused like an extracted one); a pause or a resume keeps the text, so no call
            llm, tok = getattr(cfg.backend, "llm", None), getattr(cfg.backend, "tok", None)
            why = await asyncio.to_thread(memory_mod.check_typed, llm, tok, body.lang, body.text)
            if why:
                raise fail(422, why)
        for attempt in range(2):  # built from a fresh read; once more when another write came in between
            item = {"id": mid, "kind": body.kind, "text": memory_mod.clean_text(body.text), "status": body.status,
                    "source": "you" if old is None or old["text"] != memory_mod.clean_text(body.text) or
                    old["kind"] != body.kind else old["source"],
                    "origin": (old or {}).get("origin") or "", "created": (old or {}).get("created") or now_iso(),
                    "uses": int((old or {}).get("uses") or 0), "last_used": (old or {}).get("last_used")}  # fmt: skip
            after = [i for i in items if i["id"] != mid] + [item]
            if sum(len(i["text"]) for i in after if i["status"] == "on") > memory_mod.MAX_ACTIVE_CHARS:
                raise fail(422, "too_long")
            wrote = await call("mem_item_put", member.id, {"item": _seal_item(member.id, item), "base_rev": base_of(got),
                                                           "snapshot": _snapshot(member.id, after, 0)})  # fmt: skip
            forget_cached(member.id)
            if not conflict(wrote):
                break
            if attempt:
                raise fail(409, "conflict")
            await consented(member, "memory")  # « memory off » meanwhile: refused here, nothing written
            items, got = await items_of(member.id)
            old = next((i for i in items if i["id"] == mid), old)
        if wrote.get("ok") is False:
            raise fail(409, "limit_memory")
        return {"item": item}

    @app.delete("/api/workspace/memory/items/{mid}", include_in_schema=False)
    async def ws_memory_item_delete(mid: str, request: Request) -> dict:
        member = gate(request, "write", "memory")
        if not _MEM_ID.fullmatch(mid):
            raise fail(422, "bad_id")
        for _attempt in range(2):  # the snapshot is built from a fresh read: once more if another write came in between
            items, got = await items_of(member.id)
            after = [i for i in items if i["id"] != mid]
            wrote = await call("mem_item_delete", member.id, {"id": mid, "base_rev": base_of(got),
                                                              "snapshot": _snapshot(member.id, after, 0)})  # fmt: skip
            forget_cached(member.id)
            if not conflict(wrote):
                return {"ok": True}
        raise fail(409, "conflict")

    @app.delete("/api/workspace/memory", include_in_schema=False)
    async def ws_memory_clear(request: Request) -> dict:
        member = gate(request, "write", "memory")
        await call("mem_clear", member.id, {})
        forget_cached(member.id)
        return {"ok": True}

    @app.post("/api/workspace/memory/pause", include_in_schema=False)
    async def ws_memory_pause(body: PauseBody, request: Request) -> dict:
        member = gate(request, "write", "memory")
        got = await call("mem_pause", member.id, {"paused": body.paused})
        forget_cached(member.id)
        return {"paused": got.get("paused")}

    # ------------------------------------------------------------ what a chat turn reads

    def remember_for(member, mem_rev: int | None) -> tuple[list, int]:
        """The notes for this person's turn (a cached snapshot, 60 s per instance), or ([], 0): memory off, paused,
        not chosen, or the database away. ``mem_rev``: the snapshot the conversation pinned at its first message."""
        if not cfg.offered(member)[1]:
            return [], 0
        try:
            # Cache decrypted snapshots, never permission to use them. A different
            # device or server may have disabled memory or pruned a pinned note.
            st = cfg.store.call("state", member.id, {})
            if st.get("memory_on") is not True or st.get("memory_paused") is not False:
                forget_cached(member.id)
                return [], 0
            current = int(st["mem_rev"])
            key = (member.id, int(mem_rev or current))
            hit = mem_cache.get(key)
            if hit and hit[0] > time.monotonic() and hit[1] == current:
                return hit[3], hit[2]
            snap = cfg.store.call("mem_snapshot", member.id, {"rev": key[1]})
            rev = int(snap.get("rev") or 0)
            lines = []
            if snap.get("body"):
                got = crypto.open_(cfg.ring, snap["key_id"], crypto.unb64(snap["body"]), uid=member.id, kind="mem",
                                   rid="snapshot")  # fmt: skip
                notes = got.get("notes") if isinstance(got.get("notes"), list) else None
                lines = ([n for n in notes if isinstance(n, dict)] if notes is not None else
                         [str(x) for x in got.get("remember") or []])[: memory_mod.MAX_ITEMS]  # fmt: skip
        except Exception:  # noqa: BLE001 - the turn goes without the notes
            return [], 0
        if len(mem_cache) > 5000:
            mem_cache.clear()
        mem_cache[key] = (time.monotonic() + 60.0, current, rev, lines)
        return lines, rev

    app.state.workspace_remember = remember_for

    def touch(member, ids: list[str]) -> None:
        """After a turn (never on its path): the notes it used count one more use. Without 0010 applied, nothing."""
        ids = [i for i in ids if _MEM_ID.fullmatch(str(i))][: memory_mod.MAX_ITEMS]
        if not ids or not cfg.offered(member)[1]:
            return
        try:
            cfg.store.call("mem_touch", member.id, {"ids": ids})
        except Exception:  # noqa: BLE001 - a count, never worth an error
            pass

    app.state.workspace_touch = touch

    # ------------------------------------------------------------ « Tout oublier » and the recall tools

    @app.delete("/api/workspace/personal", include_in_schema=False)
    async def ws_personal_forget(request: Request) -> dict:
        """« Tout oublier »: the notes and their snapshots, the tone, the accepted defaults and the habits kept on
        the account, in one go; the conversations stay. The page clears this browser's own copies itself."""
        member = gate(request, "write", "any")
        sync_ok, mem_ok = cfg.offered(member)
        if mem_ok:
            await call("mem_clear", member.id, {})
            forget_cached(member.id)
        if sync_ok:
            st = await call("state", member.id, {})
            if st.get("sync_on") or _account_default(cfg, st):
                row = await call("prefs_get", member.id, {})
                if row.get("body"):
                    prefs = open_body(member.id, row, "prefs", "prefs")
                    kept = {k: v for k, v in prefs.items() if k not in ("voice", "defaults", "habits")}
                    kid, b64 = sealed(member.id, kept, "prefs", "prefs")
                    await call("prefs_put", member.id, {"base_rev": row["rev"], "updated": int(time.time() * 1000),
                                                       "key_id": kid, "body": b64})  # fmt: skip
        print(json.dumps({"event": "personal_forget", "ok": True}), flush=True)
        return {"ok": True}

    from . import recall as recall_mod

    def recaller(member):
        """The person's own recall (birds/web/workspace/recall.py), or None: personalization off for them, or no
        synced copy to search (the sync off or not chosen)."""
        if member is None or not cfg.perso(member):
            return None
        sync_ok, mem_ok = cfg.offered(member)
        if not sync_ok and not mem_ok:
            return None
        return recall_mod.Recaller(cfg, member, open_meta=open_meta, open_item=_open_item, sync_ok=sync_ok,
                                   mem_ok=mem_ok)  # fmt: skip

    app.state.workspace_recall = recaller
    return cfg


def now_iso() -> str:
    return dt.datetime.now(dt.UTC).isoformat(timespec="seconds")


def provenance(text: str, excerpt: list[dict]) -> str:
    """The conversation a new note most likely comes from: the excerpt message sharing the most words with it (ties:
    the newest). Shown as « appris dans … »; '' when nothing matches. Provenance only: it decides nothing."""
    from .recall import words

    mine = set(words(text))
    best, score = "", 0.0
    for row in excerpt or []:
        cid = str(row.get("c") or "")
        if not cid or not _ID.fullmatch(cid):
            continue
        theirs = set(words(str(row.get("t") or "")))
        if not theirs:
            continue
        s = len(mine & theirs) / (len(mine) or 1)
        if s > score:
            best, score = cid, s
    return best if score >= 0.25 else ""
