"""The connector library of Bird AI Studio: a reviewed catalogue of remote MCP servers a person connects in a click
(``connectors.json``, docs/STUDIO.md « Bibliothèque de connecteurs »).

An entry is a **suggestion of an address**, nothing more: connecting goes through the same route as a pasted URL
(``/api/studio/mcp/connect``: egress guard, sealed token, rate limit), the tools are listed live from the server and
its own annotations gate every call (``birds/harness/extras.py``). The catalogue adds no trust and holds no secret.

Every entry was checked against the real server with Bird's own client (``scripts/studio_connectors_check.py``):
``verified`` says when and what was observed. A server that only offers OAuth is listed as ``soon`` (not
connectable yet). The file is validated here on load; an invalid catalogue is an error at start-up of the tests, and
an empty library online (never a half-read one).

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

from . import mcp

PATH = Path(__file__).with_name("connectors.json")
ID = re.compile(r"^[a-z0-9][a-z0-9-]{1,39}$")
AUTH_KINDS = ("none", "bearer", "header", "oauth")
STATUSES = ("available", "soon")
RESULTS = ("open", "unauthorized")  # what the real handshake returned without credentials
MAX_ENTRIES = 60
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


def _entry(raw, i: int, categories: set[str]) -> dict:
    where = f"connectors[{i}]"
    _need(isinstance(raw, dict), where, "an object")
    known = {"id", "name", "publisher", "monogram", "category", "description", "url", "status", "auth", "sends",
             "registry", "docs_url", "verified", "example"}  # fmt: skip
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
    if asks:  # where the person gets the token: an official page, and one line saying what it is
        out_auth["token_url"] = _https(auth.get("token_url"), where + ".auth.token_url")
        out_auth["token_note"] = _both(auth.get("token_note"), where + ".auth.token_note", 260)
        out_auth["optional_token"] = bool(optional)
    else:
        _need("token_url" not in auth and "token_note" not in auth, where, "token_url only when a token can be given")
    # only OAuth waits: a server Bird can reach today is never « soon », an OAuth-only one never « available »
    _need((kind == "oauth") == (raw["status"] == "soon"), where, "oauth entries are soon, the others available")
    v = raw.get("verified")
    _need(isinstance(v, dict) and set(v) == {"date", "result", "server", "tools", "read_only", "what"}, where, "verified block")
    _need(v["result"] in RESULTS, where, "verified.result is open or unauthorized")
    # the result must match how the entry connects: an open server needs no token, a refusal needs one (or OAuth)
    _need((v["result"] == "open") == (kind == "none"), where, "verified.result does not match auth.kind")
    tools, ro = _count(v["tools"], where + ".verified.tools"), _count(v["read_only"], where + ".verified.read_only")
    _need((v["result"] == "open") == (tools is not None and ro is not None), where, "tool counts only when the listing was observed")
    _need(tools is None or ro <= tools, where, "more read-only tools than tools")
    _need(isinstance(v["server"], str) and len(v["server"]) <= 80, where, "verified.server")
    registry = raw.get("registry")
    _need(registry is None or (isinstance(registry, str) and bool(re.fullmatch(r"[A-Za-z0-9._-]+/[A-Za-z0-9._-]+", registry))), where, "registry name or null")
    out = {
        "id": cid,
        "name": _line(raw.get("name"), where + ".name", 40),
        "publisher": _line(raw.get("publisher"), where + ".publisher", 40),
        "monogram": mono,
        "category": raw["category"],
        "description": _both(raw.get("description"), where + ".description", 120),
        "url": _https(raw.get("url"), where + ".url"),
        "status": raw["status"],
        "auth": out_auth,
        "registry": registry,
        "verified": {"date": _day(v["date"], where + ".verified.date"), "result": v["result"], "server": v["server"].strip(),
                     "tools": tools, "read_only": ro, "what": _both(v["what"], where + ".verified.what", 260)},
    }  # fmt: skip
    if raw.get("example") is not None:
        out["example"] = _both(raw["example"], where + ".example", 150)
    if raw.get("sends") is not None:
        out["sends"] = _both(raw["sends"], where + ".sends", 160)
    _need(raw["status"] == "soon" or "sends" in out, where, "a connectable entry says what leaves Bird (sends)")
    if raw.get("docs_url") is not None:
        out["docs_url"] = _https(raw["docs_url"], where + ".docs_url")
    return out


def validate(raw) -> dict:
    """The catalogue, checked field by field: {version, reviewed, categories, connectors}. Raises CatalogueError."""
    _need(isinstance(raw, dict) and set(raw) == {"version", "reviewed", "categories", "connectors"}, "catalogue", "version, reviewed, categories, connectors")
    _need(raw["version"] == 1, "catalogue", "version 1")
    cats = raw["categories"]
    _need(isinstance(cats, list) and 1 <= len(cats) <= 12, "categories", "1 to 12")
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
    return {"version": 1, "reviewed": _day(raw["reviewed"], "reviewed"), "categories": categories, "connectors": entries}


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
        return {"enabled": False, "reviewed": None, "categories": [], "connectors": []}
    cat = catalogue()
    entries = [e for e in cat["connectors"] if only is None or e["id"] in only]
    used = {e["category"] for e in entries}
    return {"enabled": bool(entries), "reviewed": cat["reviewed"],
            "categories": [c for c in cat["categories"] if c["id"] in used], "connectors": entries}  # fmt: skip
