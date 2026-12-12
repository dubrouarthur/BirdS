"""One engine turn's MCP token and session record (DESIGN § 3.2, § 3.7).

**Token** ``bm1.<tid>.<exp>.<sig>``:
- ``tid``: 16 random bytes (base32), the turn's id in the store; ``exp``: Unix seconds, the turn's budget plus
  10 minutes, **2 hours at most**;
- ``sig``: HMAC-SHA256 under a key derived from the server's signing secret (``token_key``: its own label, so this
  token opens nothing else and no other token opens it), over the prefix, the turn id and the expiry;
- issued by the turn's driver together with the machine's relay token, put in the ``Authorization`` header of the
  engine's ``bird`` MCP server for that turn only.

**Scope** lives in the sealed session record the token names: the account (a key, never an address), the
conversation, the machine, the mode, the tools this person may use for this request, the person's words (the guards
read them), the turn's limits. A token read by code inside the machine gives nothing the model does not already
have: the same tools, the consents held by Bird's server, the same quotas, a count of calls.

**Revocation**: at the end of the turn, on Stop, when the machine is destroyed, when the account or the
conversation is deleted (``revoke``; the row stays revoked until it is purged): a background process left by an
earlier turn can no longer call a tool.

**State** (``state`` in the record) is held by the server, never by the engine: what the turn read (taint), whether
an injection was seen, the effects made, the pages found and read (read_page's rule after untrusted content), the
pending consent. ``EngineStore.update_session`` merges it after each call.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import secrets
import time

from . import modes
from .store import OWNER, TID, EngineStore, StoreError

PREFIX = "bm1"
MAX_TTL = 2 * 3600  # seconds a token may live, whatever the budget says
GRACE = 600  # added to the turn's wall-clock budget
SKEW = 30  # seconds of clock difference tolerated
LANGS = ("fr", "en")
WEB = ("engine", "bird", "off")  # who reads the web for this turn: the engine from the sandbox | Bird's tools | none
_TOKEN = re.compile(r"^bm1\.([a-z2-7]{26})\.(\d{10})\.([A-Za-z0-9_-]{43})$")
_ID = re.compile(r"^[A-Za-z0-9_.:\-]{1,96}$")
_TOOL = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
_TZ = re.compile(r"^[A-Za-z0-9_+\-/]{1,64}$")
MAX_WORDS = 20_000  # characters of the person's words kept for the guards


class TokenError(Exception):
    """A token that opens nothing. ``code``: malformed | signature | expired | too_long | revoked | unknown."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def token_key(secret: bytes) -> bytes:
    """The MCP tokens' own key, derived from the server's signing secret (HKDF-style, its own label)."""
    if not secret:
        raise ValueError("the engine's tokens need the server's signing secret")
    prk = hmac.new(b"bird-engine:v1", bytes(secret), hashlib.sha256).digest()
    return hmac.new(prk, b"mcp-token\x00\x01", hashlib.sha256).digest()


def owner_key(secret: bytes, account: str, *, visitor: bool = False) -> str:
    """The owner's key in the store: never the address nor the raw id (``u-`` an account, ``v-`` a visitor)."""
    if not secret or not account:
        raise ValueError("an owner key needs the server's secret and an account")
    digest = hmac.new(bytes(secret), b"engine-owner\x00" + str(account).encode(), hashlib.sha256).hexdigest()[:32]
    return ("v-" if visitor else "u-") + digest


def new_tid() -> str:
    return base64.b32encode(secrets.token_bytes(16)).decode("ascii").rstrip("=").lower()


def _sig(key: bytes, tid: str, exp: int) -> str:
    mac = hmac.new(key, f"{PREFIX}.{tid}.{exp}".encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(mac).decode("ascii").rstrip("=")


def mint(key: bytes, tid: str, exp: int) -> str:
    if not TID.match(tid):
        raise ValueError("bad turn id")
    return f"{PREFIX}.{tid}.{int(exp):010d}.{_sig(key, tid, int(exp))}"


def verify(key: bytes, token: str, *, now: float | None = None) -> tuple[str, int]:
    """(turn id, expiry) of a valid, unexpired token; ``TokenError`` otherwise. No store access: a forged token
    costs nothing but this HMAC."""
    m = _TOKEN.match(str(token or "").strip())
    if not m:
        raise TokenError("malformed")
    tid, exp, sig = m.group(1), int(m.group(2)), m.group(3)
    if not hmac.compare_digest(sig, _sig(key, tid, exp)):
        raise TokenError("signature")
    now = time.time() if now is None else now
    if exp <= now:
        raise TokenError("expired")
    if exp - now > MAX_TTL + SKEW:
        raise TokenError("too_long")
    return tid, exp


def bearer(header: str | None) -> str:
    """The token of an ``Authorization: Bearer …`` header, or ''."""
    scheme, _, value = str(header or "").strip().partition(" ")
    return value.strip() if scheme.lower() == "bearer" else ""


def _text(v, limit: int) -> str:
    return str(v or "")[:limit] if isinstance(v, str) else ""


def clean_tools(tools) -> list[str]:
    return sorted({t for t in tools or () if isinstance(t, str) and _TOOL.match(t)})[:200]


def new_state() -> dict:
    return {"calls": 0, "side_effects": 0, "tainted": False, "flagged": False, "found": [], "sources": [],
            "fetched": [], "used": [], "charts": [], "query_of": {}, "last_query": "", "empty_searches": 0,
            "geo_calls": 0, "place_calls": 0, "own_reads": 0, "files": {}, "file_bytes": 0, "carry": {},
            "pending": {}, "bytes_fetched": 0}  # fmt: skip


def open_session(store: EngineStore, secret: bytes, *, owner: str, cid: str, turn: str, mode: str, machine: str,
                 lang: str, request: str, tools, model: str | None = None, tz: str | None = None,
                 message: str | None = None, said: str = "", web: str = "engine", runner_ask: bool | None = None,
                 context: dict | None = None, engine_tools=(), budget: modes.Budget | None = None,
                 extras: dict | None = None, now: float | None = None) -> tuple[str, dict]:  # fmt: skip
    """Write the turn's session record and mint its token: (token, record). Called by the turn's driver when it
    starts the engine. ``tools``: the Bird tools this person may use for this request (the chat's allowlist for
    this account, or a Studio agent's); ``engine_tools``: the names the engine itself registers for this turn
    (a Bird tool of the same name is renamed, ``catalog.RENAMES``); ``context``: what the conversation shows now
    (the previous chart, drawing, diagram, the email draft), checked again by each tool's own reader; ``extras``:
    the references of the person's connectors and of a Studio agent's MCP servers (``birds.engine.extras.refs``:
    never a secret in clear; the session itself is sealed)."""
    if mode not in modes.MODES:
        raise ValueError("unknown engine mode")
    if not OWNER.match(str(owner or "")):
        raise ValueError("bad owner key")
    for name, v in (("cid", cid), ("turn", turn), ("machine", machine)):
        if not isinstance(v, str) or not _ID.match(v):
            raise ValueError(f"bad {name}")
    now = time.time() if now is None else now
    b = budget or modes.budget(mode)
    exp = int(now + min(MAX_TTL, b.seconds + GRACE))
    tid = new_tid()
    rec = {
        "v": 1, "tid": tid, "owner": owner, "cid": cid, "turn": turn, "mode": mode, "machine": machine,
        "lang": lang if lang in LANGS else "fr", "tz": tz if isinstance(tz, str) and _TZ.match(tz) else None,
        "model": model if isinstance(model, str) and _ID.match(model) else None,
        "tools": clean_tools(tools), "engine_tools": clean_tools(engine_tools),
        "web": web if web in WEB else "engine",
        "request": _text(request, MAX_WORDS), "message": _text(message if message is not None else request, MAX_WORDS),
        "said": _text(said or (message if message is not None else request), MAX_WORDS),
        "runner_ask": runner_ask if isinstance(runner_ask, bool) else None,
        "context": context if isinstance(context, dict) else {},
        "extras": _extras(extras),
        "limits": {"calls": b.calls, "per_minute": b.per_minute, "file_bytes": b.file_bytes},
        "exp": exp, "created": int(now), "state": new_state(),
    }  # fmt: skip
    store.create_session(rec)
    return mint(token_key(secret), tid, exp), rec


def _extras(raw) -> dict:
    """The session's extras references: only the known kinds, JSON only (a connector's sealed value stays sealed)."""
    if not isinstance(raw, dict):
        return {}
    out = {k: v for k, v in raw.items() if k in ("connectors", "studio") and isinstance(v, dict)}
    try:
        if len(json.dumps(out, ensure_ascii=False)) > 400_000:
            return {}
    except (TypeError, ValueError):
        return {}
    return out


MORE = "connectors"  # the deferred server's name in the engine's settings (``catalog.PARTS`` « more »)


def mcp_settings(url: str, token: str, *, more: bool = False, timeout_ms: int = 120_000) -> dict:
    """The engine's settings for Bird's MCP gateway of one turn: « bird » (Bird's tools, always loaded) and, when the
    turn has connectors, « connectors » on ``<url>/more``, deferred behind the engine's own tool search (the server
    entry without ``alwaysLoadTools``; the search is switched on only then). Nothing else may connect (``mcp.allowed``)."""
    if not str(url or "").startswith(("https://", "http://")) or not token:
        raise ValueError("the gateway needs an address and the turn's token")
    head = {"Authorization": "Bearer " + str(token)}
    base = {"trust": False, "timeout": int(timeout_ms), "headers": head}
    servers = {"bird": {"httpUrl": str(url), **base, "alwaysLoadTools": True}}
    if more:
        servers[MORE] = {"httpUrl": str(url).rstrip("/") + "/more", **base, "headers": dict(head),
                         "alwaysLoadTools": False}  # fmt: skip
    return {"mcpServers": servers, "mcp": {"allowed": list(servers)}, "tools": {"toolSearch": {"enabled": bool(more)}}}


def authenticate(store: EngineStore, key: bytes, token: str, *, now: float | None = None) -> dict:
    """The session record a token opens, or ``TokenError``: signature and expiry first (no store access), then
    revocation and the record's own turn id and expiry (a token minted for another expiry opens nothing)."""
    tid, exp = verify(key, token, now=now)
    try:
        rec, _version, revoked = store.load_session(tid)
    except StoreError as e:
        raise TokenError("unknown" if e.code in ("not_found", "unreadable") else "store") from None
    if revoked:
        raise TokenError("revoked")
    if int(rec.get("exp") or 0) != exp:
        raise TokenError("unknown")
    return rec


def revoke(store: EngineStore, tid: str) -> None:
    """End of turn, Stop, machine destroyed, conversation or account deleted: the token opens nothing more."""
    if TID.match(str(tid or "")):
        store.revoke(tid)


def tid_of(token: str) -> str:
    """The turn id a token names (no check): to revoke a token the driver holds."""
    m = _TOKEN.match(str(token or "").strip())
    return m.group(1) if m else ""
