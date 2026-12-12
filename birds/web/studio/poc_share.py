"""« Partager une version d'essai » (docs/STUDIO_WORKFLOWS.md § 12): a POC agent made usable by anyone with the link,
on the model of the « Lien de partage » (birds/web/share.py) and with its guarantees.

- **Built by an allowlist on the server** (``build``): the agent is the owner's **stored** agent (never an agent
  « déjà nettoyé » sent by the browser), re-validated; kept: its name, description, instructions (executed, never
  shown), starters, skills, Bird's tools minus ``poc.NEVER`` (memory, brief, remote computer, new connection), its
  workflow; an MCP server only when **ticked**, without authentication and with its **read-only** tools (a token or a
  writing tool never enters a snapshot); the documents only when **ticked one by one** (their indexed passages, 5
  documents and 3 MB at most). Never the author's name or e-mail (a display name only if they type one), never their
  connectors, memory, notes, history or other sources.
- **Sealed** (AES-256-GCM, ``workspace.crypto``; the associated data binds the owner, the kind and the link's id):
  the database holds ciphertext, counters and dates only.
- **Link**: 128 random bits, ``/p/{id}``, expiry 7, 30 or 90 days, revoked in one click (content wiped, 410 after).
- **Bounded**: the link's daily cap (the owner's budget: 20 a day by default, 200 at most), 5 runs per visitor and
  day (a daily HMAC of the address), a workflow counts once (its resumes are free), the chat path's own token and
  clock limits; the visitor's own quota is never touched.
- **The visitor's turn** goes through the very chat path (``app.state.studio_preset_turn``), as a temporary
  conversation: nothing kept, no memory, no connectors, the mode of the deployment (never an endpoint the visitor
  names). The author's instructions are another person's text: Bird's common frame first, documents as data.
- Switch: ``BIRD_STUDIO_POC_SHARE`` (off by default) → 404 ``poc_share_off``; existing links say « indisponible ».
"""

from __future__ import annotations

import asyncio
import datetime as dt
import hashlib
import hmac
import html
import json
import os
import re
import secrets
import time
from dataclasses import dataclass, field
from typing import Literal

from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from birds.web.workspace import crypto

from . import identity, poc, spec
from . import poc_store as store_mod
from . import workflow as wf_mod

_ID = r"^[A-Za-z0-9_-]{1,40}$"
_PID = r"^\d{1,5}\.\d{1,4}$"
MAX_DOCS = 5
MAX_DOCS_BYTES = 3_000_000  # the ticked documents' passages, as JSON
MAX_INTRO, MAX_AUTHOR, MAX_COMMENT = 300, 40, 300
MAX_MESSAGES, MAX_MESSAGE = 12, 4000  # a visitor's conversation, kept by their page only
MAX_FILES, MAX_FILE_CHARS = 2, 200_000  # a visitor's attached text files, read and never kept
TURN_PASSAGES = 24  # passages of the ticked documents sent with one visitor's turn (BM25 on their question)
CONV = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")  # the page's own uuid


def enabled(raw: str | None = None) -> bool:
    v = os.environ.get("BIRD_STUDIO_POC_SHARE") if raw is None else raw
    return (v or "0").strip().lower() in ("1", "true", "on", "yes")


def fail(status: int, code: str, **extra) -> HTTPException:
    return HTTPException(status, {"code": code, "message": code, **extra})


# ---------------------------------------------------------------- the request shapes


class PassageShare(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(pattern=_PID)
    part: int = Field(default=0, ge=0, le=100_000)
    label: str = Field(default="", max_length=120)
    head: str = Field(default="", max_length=240)
    at: int = Field(default=0, ge=0, le=10_000_000)
    text: str = Field(min_length=1, max_length=2_000)


class DocShare(BaseModel):
    model_config = ConfigDict(extra="ignore")
    doc: str = Field(pattern=_ID)
    name: str = Field(min_length=1, max_length=160)
    kind: Literal["pdf", "docx", "xlsx", "csv", "md", "txt"] = "txt"
    passages: list[PassageShare] = Field(default_factory=list, max_length=4000)


class ShareBody(BaseModel):
    model_config = ConfigDict(extra="ignore")
    case_id: str = Field(pattern=r"^uc-[a-z0-9]{8,24}$")
    agent_id: str = Field(pattern=r"^[A-Za-z0-9_-]{6,64}$")
    docs: list[DocShare] = Field(default_factory=list, max_length=MAX_DOCS)
    servers: list[str] = Field(default_factory=list, max_length=spec.MAX_SERVERS_PER_AGENT)  # ticked MCP servers
    days: Literal[7, 30, 90] = 30
    max_day: int = Field(default=store_mod.DEFAULT_PER_DAY, ge=1, le=store_mod.MAX_PER_DAY)
    intro: str = Field(default="", max_length=MAX_INTRO)
    author: str = Field(default="", max_length=MAX_AUTHOR)
    lang: str = "fr"


class VisitorMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["user", "assistant"]
    content: str = Field(max_length=MAX_MESSAGE * 4)


class VisitorFile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=160)
    content: str = Field(max_length=MAX_FILE_CHARS)


class VisitorBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    messages: list[VisitorMessage] = Field(min_length=1, max_length=MAX_MESSAGES * 2)
    conversation: str = Field(pattern=CONV.pattern)
    lang: str = "fr"
    workflow: dict | None = None
    files: list[VisitorFile] = Field(default_factory=list, max_length=MAX_FILES)


class FeedbackBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    thumb: Literal["up", "down"]
    comment: str = Field(default="", max_length=MAX_COMMENT)


# ---------------------------------------------------------------- the snapshot (allowlist)


def _read_only(server: dict) -> list[str]:
    return [t["name"] for t in server.get("tools") or [] if t.get("read_only") is True and t.get("destructive") is not True]


def build(agent: dict, library: dict, body: ShareBody, available) -> tuple[dict, list[dict], dict]:
    """(snapshot, docs, report) from the owner's **stored** agent and library: what the allowlist keeps, and what it
    left out (each line said in the preview)."""
    a = spec.clean_agent(agent)
    excluded: list[dict] = []
    tools = []
    for t in a["tools"]:
        if t in poc.NEVER:
            excluded.append({"what": "tool", "name": t, "why": "never"})
        elif available is not None and t not in available:
            excluded.append({"what": "tool", "name": t, "why": "unavailable"})
        else:
            tools.append(t)
    skills = [spec.clean_skill(s) for s in library.get("skills") or [] if isinstance(s, dict) and s.get("id") in a["skills"]]
    servers, links = [], []
    stored = {s.get("id"): s for s in library.get("servers") or [] if isinstance(s, dict)}
    for link in a["mcp"]:
        s = stored.get(link["server"])
        label = str((s or {}).get("label") or "MCP")[:40]
        if s is None:
            continue
        if link["server"] not in body.servers:
            excluded.append({"what": "server", "name": label, "why": "unticked"})
            continue
        if ((s.get("auth") or {}).get("kind") or "none") != "none":
            excluded.append({"what": "server", "name": label, "why": "auth"})  # a token never enters a snapshot
            continue
        ro = set(_read_only(s))
        kept = [n for n in link["tools"] if n in ro]
        for n in link["tools"]:
            if n not in ro:
                excluded.append({"what": "mcp_tool", "name": f"{label} · {n}"[:80], "why": "write"})
        if kept:
            servers.append({"id": s["id"], "label": label, "url": s.get("url"), "auth": {"kind": "none"},
                            "tools": [t for t in s.get("tools") or [] if t.get("name") in kept]})  # fmt: skip
            links.append({"server": s["id"], "tools": kept})
    for src in a["knowledge"]:  # the agent's own bases: only the documents ticked below travel
        excluded.append({"what": "source", "name": src["name"], "why": "unticked"})
    docs = []
    for d in body.docs[:MAX_DOCS]:
        docs.append({"doc": d.doc, "name": d.name, "kind": d.kind, "passages": [p.model_dump() for p in d.passages]})
    if len(json.dumps(docs, ensure_ascii=False)) > MAX_DOCS_BYTES:
        raise fail(413, "docs_too_large")
    title = a["name"]
    raw = {**a, "id": "poc-agent0", "tools": tools, "mcp": links,
           "knowledge": [{"id": "poc", "name": title[: spec.MAX_SOURCE_NAME]}] if docs else []}  # fmt: skip
    try:
        clean = spec.clean_agent(raw)
    except spec.SpecError:  # a workflow step used a tool left out: the agent goes without its workflow
        excluded.append({"what": "workflow", "name": a["name"], "why": "tools"})
        clean = spec.clean_agent({**raw, "workflow": None})
    # a workflow's output kind may bring its tool back (make_document…): never one of NEVER
    clean["tools"] = [t for t in clean["tools"] if t not in poc.NEVER]
    snap = {"v": 1, "lang": "en" if body.lang == "en" else "fr", "agent": clean, "skills": skills, "servers": servers,
            "intro": spec._text(body.intro, MAX_INTRO, "intro", multiline=True),
            "author": spec._text(body.author, MAX_AUTHOR, "author")}  # fmt: skip
    report = {
        "name": clean["name"], "description": clean["description"], "starters": clean["starters"],
        "instructions_chars": len(clean["instructions"]), "skills": [s["name"] for s in skills],
        "tools": clean["tools"], "workflow": wf_mod.summary(clean["workflow"]) if clean["workflow"] else None,
        "servers": [{"label": s["label"], "tools": [t["name"] for t in s["tools"]]} for s in servers],
        "docs": [{"name": d["name"], "passages": len(d["passages"])} for d in docs], "excluded": excluded,
    }  # fmt: skip
    return snap, docs, report


def public_view(row: dict, snap: dict, docs: list[dict] | None, lang: str) -> dict:
    """What the page and ``GET /api/p/{id}`` show: never the instructions, a skill's body, a server's address."""
    a = snap["agent"]
    flow = a.get("workflow")
    return {"name": a["name"], "description": a["description"], "intro": snap.get("intro") or "",
            "author": snap.get("author") or "", "starters": a["starters"], "color": a["color"], "lang": snap.get("lang"),
            "docs": [d["name"] for d in docs or []], "skills": [s["name"] for s in snap.get("skills") or []],
            "workflow": {"steps": [{"id": s["id"], "title": s["title"]} for s in flow["steps"]],
                         "inputs": [{k: i.get(k) for k in ("id", "label", "kind", "required", "multiple") if k in i}
                                    for i in flow.get("inputs") or []]} if flow else None,
            "created": row.get("created"), "expires": row.get("expires"), "ui": lang}  # fmt: skip


def visitor_knowledge(docs: list[dict], question: str) -> dict | None:
    """The ticked documents' passages for one question (BM25, the knowledge tool's own index), as a chat turn
    carries them (``KnowledgeIn``)."""
    if not docs:
        return None
    from birds.harness import knowledge as K

    items = [{**p, "base": "poc", "doc": d["doc"]} for d in docs for p in d["passages"]]
    hits = K.Index(items).search(question, k=TURN_PASSAGES) if question.strip() else items[:TURN_PASSAGES]
    if not hits:
        hits = items[:8]
    budget, passages = K.MAX_TURN_CHARS - 2000, []
    for p in hits:
        if budget - len(p["text"]) < 0:
            break
        budget -= len(p["text"])
        passages.append({k: p[k] for k in ("base", "doc", "id", "part", "label", "head", "at", "text") if k in p})
    return {"bases": [{"id": "poc", "name": "POC", "docs": [{"id": d["doc"], "name": d["name"][:160], "kind": d["kind"],
                                                             "parts": len(d["passages"])} for d in docs][: K.MAX_DOCS]}],
            "passages": passages, "explicit": True}  # fmt: skip


# ---------------------------------------------------------------- the page


PAGE_TEXT = {
    "fr": {"banner": "Version d'essai · conçue avec Bird", "can": "Ce que cette version sait faire",
           "docs": "Documents fournis", "steps": "Un déroulé en {n} étapes", "privacy": "Vos messages ne sont pas "
           "conservés. L'auteur voit seulement des compteurs et les avis que vous choisissez d'envoyer.",
           "expires": "Disponible jusqu'au {date}", "report": "Signaler", "by": "Proposée par {name}",
           "gone.title": "Cette version d'essai n'est plus disponible", "gone.text": "Son auteur l'a retirée ou elle a "
           "expiré.", "off.text": "Les versions d'essai ne sont pas disponibles sur ce site pour l'instant.",
           "missing.title": "Version d'essai introuvable", "missing.text": "Le lien est peut-être incomplet.",
           "busy.title": "Trop de visites en ce moment", "busy.text": "Réessayez dans une minute.",
           "try": "Découvrir Bird", "noscript": "Cette page a besoin de JavaScript pour l'essai.",
           "brand": "Rapprocher les besoins de l'énergie disponible · un modèle conçu en France"},
    "en": {"banner": "Trial version · made with Bird", "can": "What this version can do", "docs": "Documents provided",
           "steps": "A {n}-step workflow", "privacy": "Your messages are not kept. The author only sees counters and "
           "the opinions you choose to send.", "expires": "Available until {date}", "report": "Report",
           "by": "Offered by {name}", "gone.title": "This trial version is no longer available",
           "gone.text": "Its author withdrew it or it expired.", "off.text": "Trial versions are not available on this "
           "site for now.", "missing.title": "Trial version not found", "missing.text": "The link may be incomplete.",
           "busy.title": "Too many visits right now", "busy.text": "Try again in a minute.", "try": "Discover Bird",
           "noscript": "This page needs JavaScript for the trial.",
           "brand": "Bringing needs closer to available energy · a model designed in France"},
}  # fmt: skip


def _date(t, lang: str) -> str:
    try:
        d = dt.datetime.fromtimestamp(float(t), dt.UTC)
    except (TypeError, ValueError, OverflowError):
        return ""
    months = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
              "novembre", "décembre") if lang != "en" else ("January", "February", "March", "April", "May", "June",
              "July", "August", "September", "October", "November", "December")  # fmt: skip
    return f"{d.day} {months[d.month - 1]} {d.year}" if lang != "en" else f"{months[d.month - 1]} {d.day}, {d.year}"


def page_html(view: dict | None, lang: str, code: str = "", link_id: str = "") -> str:
    from birds.web import assets
    from birds.web.share import MARK

    tx = PAGE_TEXT[lang]
    ver = assets.version()
    b = f"/static/v/{ver}/"
    title = (view or {}).get("name") or tx["banner"]
    head = (f'<!doctype html><html lang="{lang}" class="poc-html"><head><meta charset="utf-8" />'
            '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover" />'
            '<meta name="color-scheme" content="light dark" /><meta name="robots" content="noindex, nofollow, noarchive" />'
            f'<meta name="referrer" content="no-referrer" /><title>{html.escape(title)} · Bird</title>'
            f'<link rel="icon" href="{b}brand/favicon.svg" type="image/svg+xml" />'
            f'<link rel="stylesheet" href="{b}{assets.BUNDLE}" /><link rel="stylesheet" href="{b}workflow-card.css" />'
            f'<link rel="stylesheet" href="{b}studio-cases/poc.css" /><script src="{b}theme.js"></script>')  # fmt: skip
    top = (f'<header class="poc-top"><a class="poc-brand" href="/" aria-label="Bird">{MARK}<span>Bird</span></a>'
           f'<span class="poc-banner">{html.escape(tx["banner"])}</span></header>')  # fmt: skip
    if view is None:
        heading = (tx["busy.title"] if code == "rate_limited" else tx["missing.title"] if code == "not_found"
                   else tx["gone.title"])  # fmt: skip
        text = (tx["busy.text"] if code == "rate_limited" else tx["off.text"] if code == "poc_share_off"
                else tx["missing.text"] if code == "not_found" else tx["gone.text"])  # fmt: skip
        return (head + '</head><body class="poc-page poc-gone">' + top +
                f'<main class="poc-main"><div class="poc-gone-card">{MARK}<h1>{html.escape(heading)}</h1>'
                f'<p>{html.escape(text)}</p><a class="btn btn-primary" href="/">{html.escape(tx["try"])}</a></div>'
                '</main></body></html>')  # fmt: skip
    data = json.dumps({**view, "id": link_id}, ensure_ascii=False, separators=(",", ":"))
    data = data.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    can = []
    if view.get("docs"):
        can.append(f'<li>{html.escape(tx["docs"])} : {html.escape(", ".join(view["docs"]))}</li>' if lang != "en"
                   else f'<li>{html.escape(tx["docs"])}: {html.escape(", ".join(view["docs"]))}</li>')  # fmt: skip
    if view.get("workflow"):
        steps = " → ".join(s["title"] for s in view["workflow"]["steps"])
        can.append(f'<li>{html.escape(tx["steps"].format(n=len(view["workflow"]["steps"])))} : {html.escape(steps)}</li>')
    v_lang = view.get("lang") if view.get("lang") in ("fr", "en") else lang
    by = f'<p class="poc-by">{html.escape(tx["by"].format(name=view["author"]))}</p>' if view.get("author") else ""
    intro = f'<p class="poc-intro">{html.escape(view["intro"])}</p>' if view.get("intro") else ""
    can_html = (f'<section class="poc-can" aria-labelledby="poc-can-h"><h2 id="poc-can-h">{html.escape(tx["can"])}</h2>'
                f'<ul>{"".join(can)}</ul></section>') if can else ""  # fmt: skip
    return (
        head + f'<script type="module" src="{b}studio-cases/poc-page.js"></script></head>'
        f'<body class="poc-page">{top}<main class="poc-main" id="poc-main">'
        f'<div class="poc-head" lang="{v_lang}"><h1 class="poc-title">{html.escape(view["name"])}</h1>'
        f'<p class="poc-desc">{html.escape(view.get("description") or "")}</p>{by}{intro}</div>{can_html}'
        f'<section id="poc-try" class="poc-try" lang="{v_lang}" aria-labelledby="poc-try-h"></section>'
        f'<noscript><p class="poc-noscript">{html.escape(tx["noscript"])}</p></noscript>'
        f'<footer class="poc-foot"><p class="poc-privacy">{html.escape(tx["privacy"])}</p>'
        f'<p class="poc-expires">{html.escape(tx["expires"].format(date=_date(view.get("expires"), lang)))}</p>'
        f'<p class="poc-made">{MARK}<span>{html.escape(tx["brand"])}</span></p>'
        f'<p><button id="poc-report" class="link poc-report" type="button">{html.escape(tx["report"])}</button></p>'
        f'</footer></main><script type="application/json" id="poc-data">{data}</script></body></html>'
    )  # fmt: skip


# ---------------------------------------------------------------- configuration and routes


@dataclass
class PocShareConfig:
    ring: crypto.Keyring | None
    store: store_mod.PocLinks | None
    on: bool = False
    origin: str | None = None
    windows: dict = field(default_factory=dict)

    def deploy(self, app=None) -> bool:
        if app is not None and getattr(app.state, "bird_local", None) is not None:
            return False  # Bird local's own page and the secure mode: nothing is shared from this computer
        return self.on and self.ring is not None and self.store is not None


def config_from(s, *, store=None, ring=None, on: bool | None = None) -> PocShareConfig:
    return PocShareConfig(ring=ring if ring is not None else crypto.Keyring.from_env(),
                          store=store if store is not None else store_mod.from_settings(s),
                          on=enabled() if on is None else on, origin=getattr(s, "share_origin", None))  # fmt: skip


def register(app, pcfg: PocShareConfig, *, guard_request, client_ip, studio_cfg, settings) -> PocShareConfig:
    from birds.web.accounts import Window

    from . import cases_store
    from .api import fail as studio_fail

    app.state.poc_share = pcfg
    windows = {"preview": Window(60, 3600), "own": Window(120, 60), "view": Window(120, 60), "chat": Window(30, 60),
               "feedback": Window(20, 3600), "report": Window(5, 3600)}  # fmt: skip
    vkey = hmac.new(studio_cfg.key, b"bird-poc-visitor", hashlib.sha256).digest()

    def owner_gate(request: Request, kind: str) -> identity.Identity:
        guard_request(request)
        if not pcfg.deploy(app):
            raise fail(404, "poc_share_off")
        me = identity.current(request)
        if not me.signed_in or studio_cfg.store is None:
            raise fail(401, "sign_in")  # sharing needs an account, like the share link
        if not windows[kind].allow(me.user_id):
            raise fail(429, "rate_limited")
        return me

    async def call(op: str, owner: str | None, args: dict) -> dict:
        try:
            return await asyncio.to_thread(pcfg.store.call, op, owner, args)
        except store_mod.PocError as e:
            raise fail(404 if e.code == "not_found" else 502, "not_found" if e.code == "not_found" else "store_error") from None
        except Exception:  # noqa: BLE001 - network or database: never the details to the browser
            raise fail(502, "store_unreachable") from None

    async def owned(me, body: ShareBody) -> tuple[dict, dict]:
        try:
            lib = await asyncio.to_thread(studio_cfg.store.call, "library", me.user_id, {})
        except Exception:  # noqa: BLE001
            raise fail(502, "store_unreachable") from None
        agent = next((a for a in lib.get("agents") or [] if isinstance(a, dict) and a.get("id") == body.agent_id), None)
        if agent is None:
            raise fail(404, "agent_not_found")
        return agent, lib

    def snapshot(agent: dict, lib: dict, body: ShareBody) -> tuple[dict, list[dict], dict]:
        try:
            return build(agent, lib, body, set(studio_cfg.tools))
        except spec.SpecError as e:
            raise fail(422, "agent_invalid", field=e.field) from None

    def link(request: Request, sid: str) -> str:
        from birds.web.share import public_origin

        return public_origin(request, pcfg.origin) + f"/p/{sid}"

    @app.post("/api/studio/poc/share/preview", include_in_schema=False)
    async def poc_preview(body: ShareBody, request: Request) -> dict:
        """Everything the visitor will be able to use, line by line, and what is left out (and why)."""
        me = owner_gate(request, "preview")
        agent, lib = await owned(me, body)
        _, docs, report = snapshot(agent, lib, body)
        return {"report": report, "bytes": len(json.dumps(docs, ensure_ascii=False)), "limits": {
            "docs": MAX_DOCS, "bytes": MAX_DOCS_BYTES, "days": list(store_mod.EXPIRY_DAYS),
            "max_day": store_mod.MAX_PER_DAY, "per_visitor": store_mod.PER_VISITOR}}  # fmt: skip

    @app.post("/api/studio/poc/share", include_in_schema=False)
    async def poc_create(body: ShareBody, request: Request) -> dict:
        me = owner_gate(request, "preview")
        agent, lib = await owned(me, body)
        snap, docs, report = snapshot(agent, lib, body)
        sid = secrets.token_urlsafe(16)
        kid, blob = crypto.seal(pcfg.ring, snap, uid=me.user_id, kind="poc", rid=sid)
        _, dblob = crypto.seal(pcfg.ring, docs, uid=me.user_id, kind="poc_docs", rid=sid)
        _, mblob = crypto.seal(pcfg.ring, {"title": snap["agent"]["name"]}, uid=me.user_id, kind="poc_meta", rid=sid)
        got = await call("create", me.user_id, {
            "id": sid, "case_id": body.case_id, "agent_version": int(agent.get("version") or 0), "key_id": kid,
            "snapshot": crypto.b64(blob), "docs": crypto.b64(dblob), "meta": crypto.b64(mblob), "days": body.days,
            "max_day": body.max_day})  # fmt: skip
        if not got.get("ok"):
            raise fail(429, got.get("code") or "limit_hour")
        # one line, never a word of the agent or of the documents
        print(json.dumps({"event": "poc_shared", "docs": len(docs), "days": body.days, "max_day": body.max_day}), flush=True)
        return {"id": sid, "url": link(request, sid), "created": got.get("created"), "expires": got.get("expires"),
                "report": report}  # fmt: skip

    @app.get("/api/studio/poc/shares", include_in_schema=False)
    async def poc_list(request: Request, case_id: str = "") -> dict:
        me = owner_gate(request, "own")
        if case_id and not cases_store.CASE_ID.match(case_id):
            raise fail(422, "invalid_request")
        got = await call("list", me.user_id, {"case_id": case_id or None})
        items = []
        for row in got.get("items") or []:
            title = ""
            if row.get("meta"):
                try:
                    title = crypto.open_(pcfg.ring, row["key_id"], crypto.unb64(row["meta"]), uid=me.user_id,
                                         kind="poc_meta", rid=row["id"]).get("title", "")  # fmt: skip
                except crypto.SealError:
                    title = ""
            items.append({"id": row["id"], "url": link(request, row["id"]), "case_id": row.get("case_id"),
                          "title": str(title)[:80], "created": row.get("created"), "expires": row.get("expires"),
                          "state": row.get("state") or ("gone" if row.get("revoked_at") else "live"),
                          "views": int(row.get("views") or 0), "runs_total": int(row.get("runs_total") or 0),
                          "runs_today": int(row.get("runs_today") or 0), "max_day": int(row.get("max_day") or 0),
                          "up": int(row.get("up") or 0), "down": int(row.get("down") or 0)})  # fmt: skip
        return {"items": items}

    @app.get("/api/studio/poc/share/{sid}/feedback", include_in_schema=False)
    async def poc_feedback_list(sid: str, request: Request) -> dict:
        me = owner_gate(request, "own")
        if not store_mod.ID.fullmatch(sid):
            raise fail(404, "not_found")
        got = await call("feedback_list", me.user_id, {"id": sid})
        out = []
        for f in got.get("items") or []:
            comment = ""
            if f.get("comment"):
                try:
                    comment = crypto.open_(pcfg.ring, f["key_id"], crypto.unb64(f["comment"]), uid=f"visitor:{sid}",
                                           kind="poc_meta", rid=sid)  # fmt: skip
                except crypto.SealError:
                    comment = ""
            out.append({"thumb": f.get("thumb"), "comment": str(comment)[:MAX_COMMENT], "at": f.get("at")})
        return {"items": out}

    @app.delete("/api/studio/poc/share/{sid}", include_in_schema=False)
    async def poc_revoke(sid: str, request: Request) -> dict:
        me = owner_gate(request, "own")
        if not store_mod.ID.fullmatch(sid):
            raise fail(404, "not_found")
        await call("revoke", me.user_id, {"id": sid})
        return {"ok": True}

    # ------------------------------------------------------------ the public side

    async def opened(request: Request, sid: str, count: bool) -> tuple[dict | None, dict | None, list | None, str]:
        if not windows["view"].allow(client_ip(request)):
            return None, None, None, "rate_limited"
        if not pcfg.deploy(app):
            return None, None, None, "poc_share_off"
        if not store_mod.ID.fullmatch(sid):
            return None, None, None, "not_found"
        got = await call("get", None, {"id": sid, "count": count})
        if not got.get("ok"):
            return None, None, None, got.get("code") or "not_found"
        try:
            owner = str(got["owner"])
            snap = crypto.open_(pcfg.ring, got["key_id"], crypto.unb64(got["snapshot"]), uid=owner, kind="poc", rid=sid)
            docs = crypto.open_(pcfg.ring, got["key_id"], crypto.unb64(got["docs"]), uid=owner, kind="poc_docs",
                                rid=sid) if got.get("docs") else []  # fmt: skip
        except (crypto.SealError, KeyError, TypeError):
            print(json.dumps({"event": "poc", "error": "unreadable"}), flush=True)
            return None, None, None, "not_found"
        return got, snap, docs, ""

    def status_of(code: str) -> int:
        return {"rate_limited": 429, "gone": 410, "expired": 410}.get(code, 404)

    @app.api_route("/p/{sid}", methods=["GET", "HEAD"], include_in_schema=False)
    async def poc_page(sid: str, request: Request) -> HTMLResponse:
        from birds.web import assets

        lang = assets.page_lang(request.headers.get("accept-language"))
        row, snap, docs, code = await opened(request, sid, count=request.method == "GET")
        headers = {"Cache-Control": "private, no-store", "X-Robots-Tag": "noindex, nofollow, noarchive",
                   "Vary": "Accept-Language"}  # fmt: skip
        if snap is None:
            status = status_of(code)
            if status == 429:
                headers["Retry-After"] = "60"
            return HTMLResponse(page_html(None, lang, code), status_code=status, headers=headers)
        return HTMLResponse(page_html(public_view(row, snap, docs, lang), lang, link_id=sid), headers=headers)

    @app.get("/api/p/{sid}", include_in_schema=False)
    async def poc_public(sid: str, request: Request) -> dict:
        guard_request(request)
        row, snap, docs, code = await opened(request, sid, count=False)
        if snap is None:
            raise fail(status_of(code), code)
        return public_view(row, snap, docs, "en" if request.headers.get("x-bird-lang") == "en" else "fr")

    @app.post("/api/p/{sid}/chat", include_in_schema=False)
    async def poc_chat(sid: str, request: Request):
        guard_request(request)
        if not windows["chat"].allow(client_ip(request)):
            raise fail(429, "rate_limited")
        raw = await request.body()
        if len(raw) > MAX_FILES * MAX_FILE_CHARS + MAX_MESSAGES * 2 * MAX_MESSAGE * 4 + 50_000:
            raise fail(413, "too_large")
        try:
            body = VisitorBody.model_validate_json(raw)
        except ValidationError:
            raise fail(422, "invalid_request") from None
        if body.messages[-1].role != "user" or len(body.messages[-1].content) > MAX_MESSAGE:
            raise fail(422, "invalid_request")
        row, snap, docs, code = await opened(request, sid, count=False)
        if snap is None:
            raise fail(status_of(code), code)
        lang = "en" if body.lang == "en" else "fr"
        resume = isinstance(body.workflow, dict) and "resume" in body.workflow
        if not resume:  # a message or a workflow's start: one run; its resumes are free (« un déroulé = 1 tour »)
            day = store_mod.day_of(time.time())
            visitor = hmac.new(vkey, f"{day}|{sid}|{client_ip(request)}".encode(), hashlib.sha256).hexdigest()[:32]
            got = await call("count_run", None, {"id": sid, "visitor": visitor})
            if not got.get("ok"):
                c = got.get("code") or "limit_day"
                raise fail(429 if c.startswith("limit_") else status_of(c), c)
        agent = snap["agent"]
        payload = {"agent": {**agent, "id": "poc-" + sid}, "skills": snap.get("skills") or [],
                   "servers": [{**s, "auth": {"kind": "none"}} for s in snap.get("servers") or []]}  # fmt: skip
        try:
            payload = spec.clean_payload(payload, studio_cfg.policy)
        except spec.SpecError:
            raise fail(410, "gone") from None
        payload["agent"]["tools"] = [t for t in payload["agent"]["tools"] if t in studio_cfg.tools and t not in poc.NEVER]
        question = body.messages[-1].content
        chat = {"messages": [m.model_dump() for m in body.messages[-MAX_MESSAGES * 2:]], "lang": lang, "conv_lang": lang,
                "conversation_id": body.conversation, "agent": "off", "temporary": True,
                "studio": {"agent": payload["agent"]}}  # fmt: skip
        k = visitor_knowledge(docs or [], question)
        if k is not None and payload["agent"].get("knowledge"):
            chat["knowledge"] = k
        if body.workflow is not None:
            chat["workflow"] = body.workflow
        if body.files:
            chat["attachments"] = [{"name": f.name, "content": f.content, "encoding": "text"} for f in body.files]
        preset = {"studio_in": {"payload": payload, "owner": f"poc:{sid}", "secrets": {}, "cfg": studio_cfg},
                  "paid": True, "mode": "default"}  # fmt: skip
        turn = getattr(app.state, "studio_preset_turn", None)
        if turn is None:
            raise studio_fail(503, "poc_unavailable")
        return await turn(request, chat, preset)

    @app.post("/api/p/{sid}/feedback", include_in_schema=False)
    async def poc_feedback(sid: str, body: FeedbackBody, request: Request) -> dict:
        guard_request(request)
        if not windows["feedback"].allow(client_ip(request)):
            raise fail(429, "rate_limited")
        if not pcfg.deploy(app) or not store_mod.ID.fullmatch(sid):
            raise fail(404, "not_found")
        comment = " ".join(body.comment.split())[:MAX_COMMENT]
        args: dict = {"id": sid, "thumb": body.thumb}
        if comment:  # sealed: the database never reads a visitor's words
            kid, blob = crypto.seal(pcfg.ring, comment, uid=f"visitor:{sid}", kind="poc_meta", rid=sid)
            args.update({"key_id": kid, "comment": crypto.b64(blob)})
        got = await call("feedback", None, args)
        if not got.get("ok"):
            raise fail(status_of(got.get("code") or "not_found"), got.get("code") or "not_found")
        return {"ok": True}

    @app.post("/api/p/{sid}/report", include_in_schema=False)
    async def poc_report(sid: str, request: Request) -> dict:
        """« Signaler »: one line in the server's log (the link's id, for the owner's kill), never the address."""
        guard_request(request)
        if not windows["report"].allow(client_ip(request)):
            raise fail(429, "rate_limited")
        if not pcfg.deploy(app) or not store_mod.ID.fullmatch(sid):
            raise fail(404, "not_found")
        print(json.dumps({"event": "poc_reported", "id": sid}), flush=True)
        return {"ok": True}

    return pcfg
