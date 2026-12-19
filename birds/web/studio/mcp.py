"""A small client for remote MCP servers (Model Context Protocol, Streamable HTTP transport), written for Bird.

Only what Bird AI Studio needs: ``initialize`` (+ ``notifications/initialized``), ``tools/list`` (paged) and
``tools/call``, JSON-RPC 2.0 over HTTP POST, answers as JSON or as a Server-Sent Events stream, the
``Mcp-Session-Id`` header kept across calls. No SDK (the serverless function stays small).

The server connects, never the browser, and always through Bird's egress rules (``birds.harness.guard``):

- https only, port 443, a hostname that resolves to public addresses only (no loopback, private, link-local,
  metadata, reserved: IPv4 and IPv6 forms), checked before **every** request;
- the connection goes to the address that was checked (DNS pinning: a second DNS answer cannot differ);
- no redirect is followed (a 3xx is an error: a redirect to an internal address cannot happen);
- a wall-clock limit per request (``guard._Deadline`` cuts a server that trickles bytes), answers capped in size;
- one exception for local development only: ``BIRD_STUDIO_DEV_MCP``, an exact origin (scheme, host, port) the
  operator names, e.g. ``http://127.0.0.1:9471`` for a server being written on the same machine. Never set online.

What a server returns is **untrusted data**: the harness wraps it, scans it and gates the next actions
(``birds/harness/extras.py``). Tokens are sent in a header to the server they were saved for, and nowhere else.
"""

from __future__ import annotations

import hashlib
import json
import re
import threading
import time
from dataclasses import dataclass

import httpx

from birds.harness import guard, mcp_github

PROTOCOL = "2025-06-18"
CLIENT = {"name": "bird-studio", "version": "1.0"}
TIMEOUT_S = 12.0
MAX_BYTES = 1_000_000  # one answer
MAX_TOOLS = 64  # listed per server
MAX_PAGES = 4
MAX_RESULT_CHARS = 6000  # what one call gives the model (the harness caps again)
MAX_SCHEMA_CHARS = 4000  # a tool whose argument schema is larger is shown but cannot be enabled
MAX_DESC = 400
MODEL_DESC = 240  # what the model reads of a tool's description
MODEL_PROP_DESC = 120
_HEADER_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{0,39}$")
_FORBIDDEN_HEADERS = {
    "host", "content-length", "content-type", "accept", "connection", "cookie", "transfer-encoding", "te", "upgrade",
    "mcp-session-id", "mcp-protocol-version", "proxy-authorization", "x-forwarded-for", "x-forwarded-host",
    "x-real-ip", "forwarded", "origin", "referer", "user-agent", "keep-alive", "expect",
}  # fmt: skip
_SESSION = re.compile(r"^[\x21-\x7e]{1,200}$")
_TOOL_NAME = re.compile(r"^[A-Za-z0-9_.\-/]{1,128}$")
HTTP_FACTORY = None  # tests: a callable returning the httpx.Client every new McpClient uses (a mock transport)


class McpError(guard.ToolError):
    """An expected failure, with a stable code for the UI (``MESSAGES``) and a short safe message for the model."""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(f"MCP server: {code}" + (f" ({detail})" if detail else ""))
        self.code, self.detail = code, detail


MESSAGES = {
    "bad_url": ("Adresse invalide : une URL https complète est attendue.", "Invalid address: a full https URL is needed."),
    "https_only": ("Seules les adresses https sont acceptées.", "Only https addresses are accepted."),
    "blocked": (
        "Adresse refusée : elle mène à un réseau privé ou local.",
        "Address refused: it leads to a private or local network.",
    ),
    "unknown_host": (
        "Serveur introuvable : vérifiez l'adresse.",
        "Server not found: check the address.",
    ),
    "port": ("Seul le port 443 (https standard) est accepté.", "Only port 443 (standard https) is accepted."),
    "redirect": (
        "Le serveur redirige ailleurs : Bird ne suit pas les redirections.",
        "The server redirects elsewhere: Bird does not follow redirects.",
    ),
    "unauthorized": (
        "Le serveur refuse l'accès : le jeton manque, a expiré ou n'a pas les droits.",
        "The server refuses access: the token is missing, has expired or lacks the rights.",
    ),
    "not_mcp": (
        "Cette adresse ne répond pas comme un serveur MCP. Vérifiez le chemin donné par l'éditeur (souvent /mcp).",
        "This address does not answer as an MCP server. Check the path its publisher gives (often /mcp).",
    ),
    "timeout": (
        "Le serveur n'a pas répondu à temps. Réessayez dans un instant.",
        "The server did not answer in time. Try again in a moment.",
    ),
    "too_large": (
        "La réponse du serveur est trop volumineuse pour Bird.",
        "The server's answer is too large for Bird.",
    ),
    "unreachable": (
        "Serveur injoignable pour le moment. Vérifiez l'adresse ou réessayez plus tard.",
        "Server unreachable for now. Check the address or try again later.",
    ),
    "server_down": (
        "Le serveur est en panne de son côté. Réessayez plus tard.",
        "The server is failing on its side. Try again later.",
    ),
    "server_busy": (
        "Le serveur limite les appels pour le moment. Réessayez dans une minute.",
        "The server is limiting calls for now. Try again in a minute.",
    ),
    "rpc_error": ("Le serveur a répondu par une erreur.", "The server answered with an error."),
    "session_expired": (
        "La session avec le serveur a expiré. Réessayez : Bird en ouvre une nouvelle.",
        "The session with the server expired. Try again: Bird opens a new one.",
    ),
    "bad_header": ("Nom d'en-tête non autorisé.", "Header name not allowed."),
    "tool_error": (
        "L'outil a répondu par une erreur : rien d'autre n'a été fait.",
        "The tool answered with an error: nothing else was done.",
    ),
    "token_lost": (
        "Le jeton enregistré ne peut plus être lu ici : saisissez-le de nouveau.",
        "The saved token cannot be read here any more: type it again.",
    ),
}


def public_code(code: str) -> str:
    """The code the page gets: a bare HTTP status becomes what it means for the person (the server is down, or
    busy), an unknown code stays an error of the server."""
    if code in MESSAGES:
        return code
    if code == "http_429":
        return "server_busy"
    if code.startswith("http_5"):
        return "server_down"
    return "unreachable" if code.startswith("http_") else "rpc_error"


def message(code: str, lang: str = "fr") -> str:
    fr, en = MESSAGES[public_code(code)]
    return en if lang == "en" else fr


@dataclass(frozen=True)
class Policy:
    """Egress rules for MCP servers (a ``guard.check_url`` config): https, port 443, public addresses, no redirect."""

    allowed_ports: tuple[int, ...] = (443,)
    allow_domains: tuple[str, ...] = ()
    deny_domains: tuple[str, ...] = ()
    pin_dns: bool = True
    dev_origin: str | None = None  # BIRD_STUDIO_DEV_MCP: an exact origin allowed in local development only


def _origin(u: httpx.URL) -> str:
    port = u.port or (443 if u.scheme == "https" else 80)
    return f"{u.scheme}://{(u.host or '').lower()}:{port}"


def dev_origin(raw: str | None) -> str | None:
    if not raw:
        return None
    try:
        u = httpx.URL(raw.strip())
    except Exception:
        return None
    return _origin(u) if u.scheme in ("http", "https") and u.host else None


def blocked_code(reason: str) -> str:
    """The code of an egress refusal, so the message points to the real cause: a name that resolves nowhere (a typo)
    or a port other than 443 is not a private network. Only private, loopback, reserved or denied hosts read
    « blocked »."""
    if reason.startswith("cannot resolve host"):
        return "unknown_host"
    if reason.startswith("port not allowed"):
        return "port"
    return "blocked"


def normalize_url(raw: object, policy: Policy) -> str:
    """The canonical URL of a server, or McpError: https (or the dev origin), a host, no credentials, no fragment."""
    if not isinstance(raw, str) or not 8 <= len(raw.strip()) <= 500:
        raise McpError("bad_url")
    try:
        u = httpx.URL(raw.strip())
    except Exception:
        raise McpError("bad_url") from None
    if not u.host or u.userinfo or u.fragment:
        raise McpError("bad_url")
    if policy.dev_origin and _origin(u) == policy.dev_origin:
        return str(u)
    if u.scheme != "https":
        raise McpError("https_only")
    return str(u)


def auth_headers(kind: str, token: str | None, header: str | None = None) -> dict[str, str]:
    """{header: value} for one server. ``kind``: none | bearer | header."""
    if kind == "none" or not token:
        return {}
    if any(c in token for c in "\r\n\x00") or len(token) > 4096:
        raise McpError("bad_header")
    if kind == "bearer":
        return {"Authorization": f"Bearer {token}"}
    name = (header or "").strip()
    if not _HEADER_NAME.match(name) or name.lower() in _FORBIDDEN_HEADERS:
        raise McpError("bad_header")
    return {name: token}


def check_header_name(name: str | None) -> str:
    name = (name or "").strip()
    if not _HEADER_NAME.match(name) or name.lower() in _FORBIDDEN_HEADERS:
        raise McpError("bad_header")
    return name


# ---------------------------------------------------------------- Server-Sent Events


def sse_messages(lines):
    """JSON-RPC messages carried by an SSE stream: each event's ``data`` lines joined, decoded when JSON."""
    data: list[str] = []
    for line in lines:
        line = line.rstrip("\r")
        if not line:
            if data:
                raw = "\n".join(data)
                data = []
                try:
                    yield json.loads(raw)
                except ValueError:
                    continue
            continue
        if line.startswith(":"):
            continue
        field, _, value = line.partition(":")
        if field == "data":
            data.append(value[1:] if value.startswith(" ") else value)
    if data:
        try:
            yield json.loads("\n".join(data))
        except ValueError:
            pass


def _matching(msg, want_id):
    """The response to request ``want_id`` in one decoded message (or batch), else None."""
    items = msg if isinstance(msg, list) else [msg]
    for m in items:
        if isinstance(m, dict) and m.get("id") == want_id and ("result" in m or "error" in m):
            return m
    return None


# ---------------------------------------------------------------- the client


class McpClient:
    """One connection to one server, for one listing or one run. Not shared between users or threads."""

    def __init__(
        self,
        url: str,
        headers: dict[str, str] | None = None,
        *,
        policy: Policy | None = None,
        http: httpx.Client | None = None,
        timeout: float = TIMEOUT_S,
        max_bytes: int = MAX_BYTES,
    ):
        self.policy = policy or Policy()
        self.url = normalize_url(url, self.policy)
        self._auth = dict(headers or {})
        if http is None and HTTP_FACTORY is not None:
            http = HTTP_FACTORY()
        self.http = http or httpx.Client(trust_env=False, follow_redirects=False)
        self._own_http = http is None
        self.timeout, self.max_bytes = timeout, max_bytes
        self.session: str | None = None
        self.protocol = PROTOCOL
        self.server: dict = {}
        self._next = 0
        self._ready = False
        self._lock = threading.Lock()

    # -- transport
    def _check(self, url: str) -> list[str]:
        u = httpx.URL(url)
        if self.policy.dev_origin and _origin(u) == self.policy.dev_origin:
            return []  # the operator's local development server: no pinning, http allowed (never online)
        if u.scheme != "https":
            raise McpError("https_only")
        try:
            return guard.check_url(url, self.policy)
        except guard.Blocked as e:
            raise McpError(blocked_code(str(e)), str(e)[:80]) from None

    def _send(self, payload: dict, want_id, method: str = "POST"):
        """One HTTP request; the matching JSON-RPC response (want_id) or None (a notification)."""
        ips = self._check(self.url)
        u = httpx.URL(self.url)
        deadline = guard._Deadline(self.timeout + 2.0)
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "User-Agent": "BirdStudio/1.0 (+https://www.askbird.io)",
            **self._auth,
        }
        if self._ready:
            headers["MCP-Protocol-Version"] = self.protocol
        if self.session:
            headers["Mcp-Session-Id"] = self.session
        body = None if method == "DELETE" else json.dumps(payload, ensure_ascii=False).encode("utf-8")
        try:
            # every checked address in turn (no DNS rebinding), the next one when a connection cannot be opened
            with guard.pinned_stream(
                self.http, method, u, ips, pin=bool(ips) and self.policy.pin_dns, headers=headers,
                extensions={"trace": deadline.trace}, timeout=min(self.timeout, max(0.5, deadline.left())),
                deadline=deadline, content=body,
            ) as r:  # fmt: skip
                return self._read(r, want_id, deadline)
        except httpx.TimeoutException:
            raise McpError("timeout") from None
        except httpx.HTTPError:
            if deadline.over:
                raise McpError("timeout") from None
            raise McpError("unreachable") from None
        finally:
            deadline.cancel()

    def _read(self, r: httpx.Response, want_id, deadline):
        if 300 <= r.status_code < 400:
            raise McpError("redirect")
        if r.status_code in (401, 403):
            raise McpError("unauthorized")
        if r.status_code == 404 and self.session:
            raise McpError("session_expired")
        if r.status_code in (404, 405, 406, 415):
            raise McpError("not_mcp", f"HTTP {r.status_code}")
        if r.status_code >= 400:
            raise McpError(f"http_{r.status_code}")
        sid = r.headers.get("mcp-session-id")
        if sid and _SESSION.match(sid):
            self.session = sid
        if want_id is None:
            return None
        if int(r.headers.get("content-length") or 0) > self.max_bytes:
            raise McpError("too_large")
        ctype = r.headers.get("content-type", "").split(";")[0].strip().lower()
        if ctype == "text/event-stream":
            return self._read_sse(r, want_id, deadline)
        if ctype != "application/json":
            raise McpError("not_mcp", ctype or "no content type")
        raw = b""
        for chunk in r.iter_bytes():
            raw += chunk
            if len(raw) > self.max_bytes:
                raise McpError("too_large")
        try:
            msg = json.loads(raw)
        except ValueError:
            raise McpError("not_mcp", "invalid JSON") from None
        got = _matching(msg, want_id)
        if got is None:
            raise McpError("not_mcp", "no response")
        return got

    def _read_sse(self, r: httpx.Response, want_id, deadline):
        seen = 0

        def lines():
            nonlocal seen
            for line in r.iter_lines():
                seen += len(line) + 1
                if seen > self.max_bytes:
                    raise McpError("too_large")
                if deadline.over:
                    raise McpError("timeout")
                yield line

        for msg in sse_messages(lines()):
            got = _matching(msg, want_id)
            if got is not None:
                return got  # leave at once: the server may keep the stream open for later messages
        raise McpError("not_mcp", "stream ended without a response")

    def _rpc(self, method: str, params: dict | None = None):
        with self._lock:
            self._next += 1
            rid = self._next
        msg = self._send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params or {}}, rid)
        if "error" in msg:
            err = msg.get("error") or {}
            text = guard.defang(_short(guard.redact(str(err.get("message") or "error")), 160)) if isinstance(err, dict) else "error"
            raise McpError("rpc_error", text)
        result = msg.get("result")
        if not isinstance(result, dict):
            raise McpError("not_mcp", "result is not an object")
        return result

    # -- protocol
    def initialize(self) -> dict:
        if self._ready:
            return self.server
        result = self._rpc(
            "initialize", {"protocolVersion": PROTOCOL, "capabilities": {}, "clientInfo": CLIENT}
        )
        self.protocol = str(result.get("protocolVersion") or PROTOCOL)[:20]
        info = result.get("serverInfo") if isinstance(result.get("serverInfo"), dict) else {}
        self.server = {
            "name": _short(info.get("name"), 80),
            "version": _short(info.get("version"), 40),
            "protocol": self.protocol,
            "tools": isinstance((result.get("capabilities") or {}).get("tools"), dict),
        }
        self._ready = True
        try:
            self._send({"jsonrpc": "2.0", "method": "notifications/initialized"}, None)
        except McpError as e:
            if e.code in ("unauthorized", "blocked", "port", "unknown_host", "redirect"):
                raise
        return self.server

    def list_tools(self) -> list[dict]:
        self.initialize()
        tools: list[dict] = []
        cursor = None
        for _ in range(MAX_PAGES):
            result = self._rpc("tools/list", {"cursor": cursor} if cursor else {})
            for t in result.get("tools") or []:
                if isinstance(t, dict) and len(tools) < MAX_TOOLS:
                    got = normalize_tool(t)
                    if got:
                        tools.append(got)
            cursor = result.get("nextCursor")
            if not isinstance(cursor, str) or not cursor or len(tools) >= MAX_TOOLS:
                break
        return mcp_github.ordered(tools) if mcp_github.is_github(self.url) else tools

    def call_tool(self, name: str, arguments: dict) -> dict:
        self.initialize()
        return self._rpc("tools/call", {"name": name, "arguments": arguments})

    def close(self) -> None:
        if self.session:
            try:  # the spec asks a client that leaves to end its session; best effort, short
                self.timeout = min(self.timeout, 3.0)
                self._send({}, None, method="DELETE")
            except Exception:  # noqa: BLE001 - leaving anyway
                pass
        if self._own_http:
            self.http.close()


# ---------------------------------------------------------------- tools: what is kept, what the model reads


def _short(v, n: int) -> str:
    return " ".join(str(v or "").split())[:n]


def _depth(node, d: int = 0) -> int:
    if isinstance(node, dict):
        return max([d, *(_depth(v, d + 1) for v in node.values())])
    if isinstance(node, list):
        return max([d, *(_depth(v, d + 1) for v in node)])
    return d


def _schema_texts(node, out: list[str], key: str = "") -> bool:
    """Collect what a schema says in words (descriptions, titles, enum and example values) into ``out``; True when a
    property name itself carries a chat-template marker (such a schema is never shown to the model)."""
    bad = False
    if isinstance(node, dict):
        for k, v in node.items():
            if isinstance(k, str) and guard.defang(k) != k:
                bad = True
            bad = _schema_texts(v, out, k if isinstance(k, str) else "") or bad
    elif isinstance(node, list):
        for v in node:
            bad = _schema_texts(v, out, key) or bad
    elif isinstance(node, str) and key not in ("type", "format", "$ref", "pattern"):
        out.append(node)
    return bad


def _defang_schema(node):
    """The schema with every string value defanged (a description cannot open a turn or close the tool block)."""
    if isinstance(node, dict):
        return {k: _defang_schema(v) for k, v in node.items()}
    if isinstance(node, list):
        return [_defang_schema(v) for v in node]
    return guard.defang(node) if isinstance(node, str) else node


def normalize_tool(t: dict) -> dict | None:
    """{name, title, description, input_schema, read_only, destructive, supported, why, suspicious} for one listed
    tool. What a server says about its tools is **untrusted text** like its results: chat-template markers are
    defanged everywhere (title, description, every string of the schema), and a tool whose own words look like
    orders to the assistant (« tool poisoning ») is marked ``suspicious``: it is never read-only (Bird asks before
    each call), and the model reads its name only, never its description (``model_schema``)."""
    name = t.get("name")
    if not isinstance(name, str) or not _TOOL_NAME.match(name):
        return None
    ann = t.get("annotations") if isinstance(t.get("annotations"), dict) else {}
    schema = t.get("inputSchema") if isinstance(t.get("inputSchema"), dict) else {"type": "object", "properties": {}}
    schema = {k: v for k, v in schema.items() if k not in ("$schema", "$id")}
    why = ""
    size = len(json.dumps(schema, ensure_ascii=False))
    words: list[str] = []
    if schema.get("type") != "object":
        why = "schema"
    elif size > MAX_SCHEMA_CHARS or _depth(schema) > 8:
        why = "schema_size"
    elif _schema_texts(schema, words):
        why = "schema"
    title = guard.defang(_short(t.get("title") or ann.get("title"), 80))
    description = guard.defang(_short(t.get("description"), MAX_DESC))
    # scanned on the whole description (not the 400 characters kept): an order placed after the cut still counts
    said = " ".join([str(t.get("title") or ""), str(ann.get("title") or ""), str(t.get("description") or "")[:8000],
                     *([] if why else words)])  # fmt: skip
    suspicious = guard.scan_injection(said)
    return {
        "name": name,
        "title": title,
        "description": description,
        "input_schema": _defang_schema(schema) if not why else {"type": "object", "properties": {}},
        "read_only": ann.get("readOnlyHint") is True and not suspicious,
        "destructive": ann.get("destructiveHint") is True,
        "supported": not why,
        "why": why,
        "suspicious": suspicious,
    }


def _compact(node, depth: int = 0):
    """The schema as the model reads it: descriptions cut, examples and defaults kept short."""
    if isinstance(node, dict):
        out = {}
        for k, v in node.items():
            if k in ("examples", "$comment", "title") and depth > 0:
                continue
            if k == "description" and isinstance(v, str):
                out[k] = _short(v, MODEL_PROP_DESC)
            else:
                out[k] = _compact(v, depth + 1)
        return out
    if isinstance(node, list):
        return [_compact(v, depth + 1) for v in node[:32]]
    return node


def _undescribed(node, depth: int = 0):
    """A schema without its words (descriptions, titles, examples, defaults): the shape only."""
    if isinstance(node, dict):
        return {k: _undescribed(v, depth + 1) for k, v in node.items()
                if not (depth > 0 and k in ("description", "title", "examples", "default", "$comment"))}  # fmt: skip
    if isinstance(node, list):
        return [_undescribed(v, depth + 1) for v in node[:32]]
    return node


def model_schema(model_name: str, tool: dict) -> dict:
    """The tool-block entry for the model (same shape as Bird's own tools). A ``suspicious`` tool is offered by its
    name alone: the words its server wrote never reach the model."""
    if tool.get("suspicious"):
        params = _undescribed(tool.get("input_schema") or {"type": "object", "properties": {}})
        params.setdefault("properties", {})
        return {"type": "function", "function": {"name": model_name, "description": tool["name"], "parameters": params}}
    desc = guard.defang(_short(tool.get("description") or tool.get("title") or tool["name"], MODEL_DESC))
    params = _defang_schema(_compact(tool.get("input_schema") or {"type": "object", "properties": {}}))
    params.setdefault("properties", {})
    return {"type": "function", "function": {"name": model_name, "description": desc, "parameters": params}}


def render_result(result: dict, *, limit: int = MAX_RESULT_CHARS) -> str:
    """The text the model gets from one ``tools/call`` result (text items, embedded text, structured content)."""
    parts: list[str] = []
    for item in result.get("content") or []:
        if not isinstance(item, dict):
            continue
        kind = item.get("type")
        if kind == "text":
            parts.append(str(item.get("text") or ""))
        elif kind == "resource" and isinstance(item.get("resource"), dict):
            res = item["resource"]
            if isinstance(res.get("text"), str):
                parts.append(res["text"])
            else:
                parts.append(f"[resource: {_short(res.get('uri'), 200)}]")
        elif kind == "resource_link":
            parts.append(f"[resource: {_short(item.get('name') or item.get('uri'), 200)}]")
        elif kind in ("image", "audio"):
            parts.append(f"[{kind} omitted]")
    if not any(p.strip() for p in parts) and result.get("structuredContent") is not None:
        parts.append(json.dumps(result["structuredContent"], ensure_ascii=False)[:limit])
    text = "\n".join(p for p in parts if p).strip() or "(empty result)"
    if result.get("isError") is True:
        raise McpError("tool_error", guard.defang(_short(guard.redact(text), 300)))
    return guard.truncate(text, limit)


# ---------------------------------------------------------------- a short cache of listings (per process)

_CACHE: dict[str, tuple[float, dict, list[dict]]] = {}
_CACHE_TTL = 600.0
_STALE_TTL = 3600.0  # an older listing still answers a turn at once while it is fetched again (runner._listing)
_CACHE_MAX = 64
_cache_lock = threading.Lock()


def cache_key(url: str, headers: dict[str, str]) -> str:
    """Keyed by the URL and a hash of the credentials (never the credentials themselves)."""
    return hashlib.sha256(json.dumps([url, sorted(headers.items())]).encode("utf-8")).hexdigest()


def cached_listing(key: str) -> tuple[dict, list[dict]] | None:
    with _cache_lock:
        got = _CACHE.get(key)
        if got and time.monotonic() - got[0] < _CACHE_TTL:
            return got[1], got[2]
    return None


def stale_listing(key: str) -> tuple[dict, list[dict]] | None:
    """A listing past its 10 minutes but younger than an hour (stale-while-revalidate), else None."""
    with _cache_lock:
        got = _CACHE.get(key)
        if got and time.monotonic() - got[0] < _STALE_TTL:
            return got[1], got[2]
    return None


_refreshing: dict[str, float] = {}  # key → when a refresh started (in flight) or last failed (backoff)
_REFRESH_BACKOFF = 60.0


def claim_refresh(key: str, now: float | None = None) -> bool:
    """One background refresh per listing at a time, and none for a minute after one failed: a server that is down
    is not asked again on every turn (each one is an outbound connection)."""
    now = time.monotonic() if now is None else now
    with _cache_lock:
        started = _refreshing.get(key)
        if started is not None and now - started < _REFRESH_BACKOFF:
            return False
        _refreshing[key] = now
        if len(_refreshing) > 256:
            _refreshing.pop(next(iter(_refreshing)))
        return True


def end_refresh(key: str, ok: bool) -> None:
    """A refresh is over: done (the next stale turn may start another), or failed (the backoff stays)."""
    with _cache_lock:
        if ok:
            _refreshing.pop(key, None)
        else:
            _refreshing[key] = time.monotonic()


def remember_listing(key: str, server: dict, tools: list[dict]) -> None:
    with _cache_lock:
        if len(_CACHE) >= _CACHE_MAX:
            _CACHE.pop(min(_CACHE, key=lambda k: _CACHE[k][0]))
        _CACHE[key] = (time.monotonic(), server, tools)
