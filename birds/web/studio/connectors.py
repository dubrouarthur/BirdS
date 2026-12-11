"""The connector library of Bird AI Studio: a reviewed catalogue of remote MCP servers a person connects in a click
(``connectors.json``, docs/STUDIO.md « Bibliothèque de connecteurs »).

An entry is a **suggestion of an address**, nothing more: connecting goes through the same route as a pasted URL
(``/api/studio/mcp/connect``: egress guard, sealed token, rate limit), the tools are listed live from the server and
its own annotations gate every call (``birds/harness/extras.py``). The catalogue adds no trust and holds no secret.

The entries come from the official MCP registry (a namespace proven by domain or GitHub organisation) or from the
vendor's own documentation, reviewed by hand (``scripts/connectors_harvest.py``, ``scripts/connectors_curation.json``).
``verified`` says when and what a real handshake observed (``scripts/studio_connectors_check.py``); an address not
checked yet is ``unverified`` and never connectable. Only a server Bird reached, over streamable HTTP, without OAuth, is
``available``; the others are ``soon``. The file is validated here on load; an invalid catalogue is an error at
start-up of the tests, and an empty library online (never a half-read one).

An ``icon`` is a logo Bird serves itself (``birds/web/static/connectors/icons/``, CSP: never fetched from a third
party): ``{file, kind, color?, source, license?, url?}``, the file sanitized and present, the brand's colour kept as
data for a glyph, where it comes from said (``connector_icons.py``). Without one, the page draws the monogram.
``featured`` lists the entries the library shows first (« À la une »), an editorial choice, never a measure.

Operator switch, ``BIRD_STUDIO_LIBRARY``: unset or ``1`` shows the whole catalogue, ``0`` hides the library, a
comma-separated list of ids shows only those (``context7,cloudflare-docs``). It restricts what is *suggested*; the
egress rules alone decide what can be reached.
"""

from __future__ import annotations

import json
import os
import re
from datetime import date
from functools import lru_cache
from pathlib import Path

import httpx

from . import connector_icons as icons
from . import mcp

PATH = Path(__file__).with_name("connectors.json")
ID = re.compile(r"^[a-z0-9][a-z0-9-]{1,39}$")
AUTH_KINDS = ("none", "bearer", "header", "oauth", "unknown")  # unknown: declared nowhere, not observed yet
STATUSES = ("available", "soon")
RESULTS = ("open", "unauthorized", "unverified")  # what the real handshake returned without credentials, or not run
TRANSPORTS = ("streamable-http", "sse")  # Bird's client speaks streamable HTTP; an SSE-only server waits
MAX_ENTRIES = 600
MAX_CATEGORIES = 24
MAX_FEATURED = 12
ICONS = icons.ICONS
_OFF = ("0", "off", "false", "no", "none")
_ON = ("", "1", "on", "true", "yes", "all")


class CatalogueError(ValueError):
    """The catalogue file breaks its own rules (a review mistake): where and why."""


def _need(ok: bool, where: str, why: str) -> None:
    if not ok:
        raise CatalogueError(f"{where}: {why}")


def _line(v, where: str, limit: int, *, least: int = 1) -> str:
    _need(isinstance(v, str) and least <= len(v.strip()) <= limit and "\n" not in v, where, f"a line of {least}-{limit} characters")
    return v.strip()


def _both(v, where: str, limit: int) -> dict:
    """A French and an English text (French first, English parity)."""
    _need(isinstance(v, dict) and set(v) == {"fr", "en"}, where, "needs exactly fr and en")
    return {"fr": _line(v["fr"], where + ".fr", limit), "en": _line(v["en"], where + ".en", limit)}


def _https(v, where: str) -> str:
    """An https URL on the standard port, no credentials, no fragment: what the egress rules accept."""
    _need(isinstance(v, str), where, "a URL")
    try:
        u = httpx.URL(v)
    except Exception:
        raise CatalogueError(f"{where}: not a URL") from None
    _need(u.scheme == "https" and bool(u.host) and not u.userinfo and not u.fragment, where, "https, a host, no credentials")
    _need(u.port in (None, 443), where, "port 443 only")
    _need("." in u.host and not re.fullmatch(r"[\d.:\[\]]+", u.host), where, "a domain name, never an address")
    return str(u)


def _day(v, where: str) -> str:
    try:
        return date.fromisoformat(v).isoformat()
    except (TypeError, ValueError):
        raise CatalogueError(f"{where}: a date as YYYY-MM-DD") from None


def _count(v, where: str) -> int | None:
    _need(v is None or (isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= mcp.MAX_TOOLS), where, "a count or null")
    return v


def _icon(v, where: str) -> dict:
    """A logo Bird serves: a local file of its own directory, what kind it is, where it comes from."""
    where += ".icon"
    _need(isinstance(v, dict) and not set(v) - {"file", "kind", "color", "source", "license", "url"}, where, "an object: file, kind, color, source, license, url")
    name = v.get("file")
    _need(isinstance(name, str) and bool(icons.FILE.match(name)), where, "file is a local file name (svg, png, webp)")
    _need((ICONS / name).is_file(), where, f"icon file missing: static/connectors/icons/{name}")
    _need(v.get("source") in icons.SOURCES.values() and icons.SOURCES[name.split("-", 1)[0]] == v["source"], where, "source and file prefix")
    _need(v.get("kind") in icons.KINDS and (v["kind"] == "image" or name.endswith(".svg")), where, "kind is glyph (an SVG) or image")
    out = {"file": name, "kind": v["kind"], "source": v["source"]}
    if v.get("color") is not None:  # the brand's colour, kept as data: the page tints the glyph and its tile with it
        _need(v["kind"] == "glyph" and isinstance(v["color"], str) and bool(icons.COLOR.match(v["color"])), where, "color is RRGGBB, for a glyph")
        out["color"] = v["color"]
    if v.get("license") is not None:
        _need(isinstance(v["license"], str) and bool(icons.LICENSE.match(v["license"])), where, "license")
        out["license"] = v["license"]
    _need((v["source"] == "site") == ("url" in v), where, "url (where it was fetched) for a vendor's own icon only")
    if v["source"] == "site":
        out["url"] = _https(v["url"], where + ".url")
    else:
        _need("license" in out, where, "the licence of a package's logo")
    return out


def _entry(raw, i: int, categories: set[str]) -> dict:
    where = f"connectors[{i}]"
    _need(isinstance(raw, dict), where, "an object")
    known = {"id", "name", "publisher", "monogram", "category", "description", "url", "status", "auth", "sends",
             "registry", "docs_url", "verified", "transport", "website", "icon"}  # fmt: skip
    _need(not set(raw) - known, where, f"unknown field {sorted(set(raw) - known)}")
    cid = raw.get("id")
    _need(isinstance(cid, str) and bool(ID.match(cid)), where, "id in lowercase, digits and dashes")
    where = f"connectors[{cid}]"
    _need(raw.get("category") in categories, where, "an unknown category")
    _need(raw.get("status") in STATUSES, where, "status is available or soon")
    # a neutral monogram, never a logo: two or three letters or digits drawn by the page (no asset, no trademark)
    mono = raw.get("monogram")
    _need(isinstance(mono, str) and bool(re.fullmatch(r"[A-Za-z0-9]{1,3}", mono)), where, "monogram of 1-3 letters or digits")
    auth = raw.get("auth")
    _need(isinstance(auth, dict) and auth.get("kind") in AUTH_KINDS, where, "auth.kind")
    _need(not set(auth) - {"kind", "header", "optional_token", "token_url", "token_note"}, where, "unknown auth field")
    kind = auth["kind"]
    out_auth: dict = {"kind": kind}
    if kind == "header":
        try:
            out_auth["header"] = mcp.check_header_name(auth.get("header"))
        except mcp.McpError:
            raise CatalogueError(f"{where}: auth.header is not an allowed header name") from None
    else:
        _need("header" not in auth, where, "auth.header only with kind header")
    optional = auth.get("optional_token", False)
    _need(isinstance(optional, bool) and (not optional or kind == "none"), where, "optional_token only with kind none")
    asks = kind in ("bearer", "header") or optional
    connectable = raw["status"] == "available"
    if asks and (connectable or "token_url" in auth):  # where the person gets the token: an official page and a line
        out_auth["token_url"] = _https(auth.get("token_url"), where + ".auth.token_url")
        out_auth["token_note"] = _both(auth.get("token_note"), where + ".auth.token_note", 260)
        out_auth["optional_token"] = bool(optional)
    else:
        _need("token_url" not in auth and "token_note" not in auth, where, "token_url only when a token can be given")
    transport = raw.get("transport", "streamable-http")
    _need(transport in TRANSPORTS, where, "transport is streamable-http or sse")
    v = raw.get("verified")
    _need(isinstance(v, dict) and set(v) == {"date", "result", "server", "tools", "read_only", "what"}, where, "verified block")
    _need(v["result"] in RESULTS, where, "verified.result is open, unauthorized or unverified")
    # only what Bird reached and can connect today is « available »: never OAuth, never unchecked, never SSE-only
    can = v["result"] != "unverified" and kind not in ("oauth", "unknown") and transport == "streamable-http"
    _need(not connectable or can, where, "oauth entries are soon, and so is an unverified or SSE-only one")
    # and what can be connected today is offered: an open server, or a token one whose token page is known
    ready = can and (kind == "none" or "token_url" in out_auth)
    _need(connectable or not ready, where, "oauth entries are soon, the others available once verified")
    # the result must match how the entry connects: an open server needs no token, a refusal needs one (or OAuth);
    # a listing open to anyone may still act on a private account (OAuth, or not known yet): then it waits
    if v["result"] == "open":
        _need(kind in ("none", "oauth", "unknown"), where, "verified.result does not match auth.kind")
    elif v["result"] == "unauthorized":
        _need(kind in ("bearer", "header", "oauth"), where, "verified.result does not match auth.kind")
    tools, ro = _count(v["tools"], where + ".verified.tools"), _count(v["read_only"], where + ".verified.read_only")
    _need((v["result"] == "open") == (tools is not None and ro is not None), where, "tool counts only when the listing was observed")
    _need(tools is None or ro <= tools, where, "more read-only tools than tools")
    _need(isinstance(v["server"], str) and len(v["server"]) <= 80, where, "verified.server")
    registry = raw.get("registry")
    _need(registry is None or (isinstance(registry, str) and bool(re.fullmatch(r"[A-Za-z0-9._-]+/[A-Za-z0-9._-]+", registry))), where, "registry name or null")
    # where the address comes from: the registry entry, or else the vendor's documentation page
    _need(registry is not None or raw.get("docs_url") is not None, where, "an entry outside the registry needs its docs_url")
    icon = _icon(raw.get("icon"), where) if raw.get("icon") is not None else None
    out = {
        "id": cid,
        "name": _line(raw.get("name"), where + ".name", 40),
        "publisher": _line(raw.get("publisher"), where + ".publisher", 40),
        "monogram": mono,
        "category": raw["category"],
        "description": _both(raw.get("description"), where + ".description", 120),
        "url": _https(raw.get("url"), where + ".url"),
        "transport": transport,
        "status": raw["status"],
        "auth": out_auth,
        "registry": registry,
        "verified": {"date": _day(v["date"], where + ".verified.date"), "result": v["result"], "server": v["server"].strip(),
                     "tools": tools, "read_only": ro, "what": _both(v["what"], where + ".verified.what", 260)},
    }  # fmt: skip
    if raw.get("sends") is not None:
        out["sends"] = _both(raw["sends"], where + ".sends", 160)
    _need(raw["status"] == "soon" or "sends" in out, where, "a connectable entry says what leaves Bird (sends)")
    if raw.get("docs_url") is not None:
        out["docs_url"] = _https(raw["docs_url"], where + ".docs_url")
    if raw.get("website") is not None:
        out["website"] = _https(raw["website"], where + ".website")
    if icon is not None:
        out["icon"] = icon
    return out


def validate(raw) -> dict:
    """The catalogue, checked field by field: {version, reviewed, categories, connectors}. Raises CatalogueError."""
    _need(isinstance(raw, dict) and {"version", "reviewed", "categories", "connectors"} <= set(raw) <= {"version", "reviewed", "categories", "connectors", "featured"}, "catalogue", "version, reviewed, categories, connectors (featured)")
    _need(raw["version"] == 1, "catalogue", "version 1")
    cats = raw["categories"]
    _need(isinstance(cats, list) and 1 <= len(cats) <= MAX_CATEGORIES, "categories", f"1 to {MAX_CATEGORIES}")
    categories = []
    for i, c in enumerate(cats):
        _need(isinstance(c, dict) and set(c) == {"id", "fr", "en"} and isinstance(c["id"], str) and bool(ID.match(c["id"])), f"categories[{i}]", "id, fr, en")
        categories.append({"id": c["id"], "fr": _line(c["fr"], "category.fr", 30), "en": _line(c["en"], "category.en", 30)})
    ids = {c["id"] for c in categories}
    _need(len(ids) == len(categories), "categories", "duplicate id")
    items = raw["connectors"]
    _need(isinstance(items, list) and len(items) <= MAX_ENTRIES, "connectors", f"a list of {MAX_ENTRIES} at most")
    entries = [_entry(e, i, ids) for i, e in enumerate(items)]
    _need(len({e["id"] for e in entries}) == len(entries), "connectors", "duplicate id")
    keys = [(httpx.URL(e["url"]).host.lower(), httpx.URL(e["url"]).path.rstrip("/")) for e in entries]
    _need(len(set(keys)) == len(keys), "connectors", "the same address twice")
    featured = raw.get("featured", [])
    known = {e["id"] for e in entries}
    _need(isinstance(featured, list) and len(featured) <= MAX_FEATURED and len(set(featured)) == len(featured), "featured", f"{MAX_FEATURED} distinct ids at most")
    _need(all(isinstance(x, str) and x in known for x in featured), "featured", "an id of the catalogue")
    return {"version": 1, "reviewed": _day(raw["reviewed"], "reviewed"), "categories": categories, "connectors": entries,
            "featured": list(featured)}  # fmt: skip


@lru_cache(maxsize=1)
def catalogue() -> dict:
    return validate(json.loads(PATH.read_text(encoding="utf-8")))


def load() -> list[dict]:
    """Every entry of the reviewed catalogue (scripts and tests)."""
    return list(catalogue()["connectors"])


def setting(raw: str | None = None) -> tuple[bool, frozenset[str] | None]:
    """``BIRD_STUDIO_LIBRARY`` as (shown, allowlist of ids or None for all)."""
    value = (os.environ.get("BIRD_STUDIO_LIBRARY", "") if raw is None else raw).strip().lower()
    if value in _OFF:
        return False, None
    if value in _ON:
        return True, None
    ids = frozenset(x for x in (p.strip() for p in value.split(",")) if ID.match(x))
    return bool(ids), ids


def enabled(raw: str | None = None) -> bool:
    try:
        return bool(public(raw)["connectors"])
    except (CatalogueError, OSError, ValueError):
        return False


def public(raw: str | None = None) -> dict:
    """What the page gets: the entries this deployment shows, and the categories they use (in catalogue order)."""
    shown, only = setting(raw)
    if not shown:
        return {"enabled": False, "reviewed": None, "categories": [], "connectors": [], "featured": []}
    cat = catalogue()
    entries = [e for e in cat["connectors"] if only is None or e["id"] in only]
    used = {e["category"] for e in entries}
    ids = {e["id"] for e in entries}
    return {"enabled": bool(entries), "reviewed": cat["reviewed"],
            "categories": [c for c in cat["categories"] if c["id"] in used], "connectors": entries,
            "featured": [x for x in cat["featured"] if x in ids]}  # fmt: skip
