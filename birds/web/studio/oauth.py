"""OAuth for remote MCP servers (MCP authorization spec, 2025-06-18): discovery, dynamic client registration, the
authorization code with PKCE (S256), the exchange and the refresh. Used by the chat's connectors
(``chat_connectors.py``, docs/MCP.md); the design is docs/STUDIO.md § 10.

Every request leaves from Bird's server, through the egress rules of ``mcp.py`` (https, port 443, public addresses
checked before each request, DNS pinning, no redirect followed, 64 kB per answer, 12 s). The page never contacts a
third party: the person **navigates** to the authorization screen in a new tab (a navigation, not a request of the
page: the CSP is unchanged).

What is checked, in order (a failure is a refusal with a stable code, never a half-connection):

1. the protected resource metadata (RFC 9728) named by ``WWW-Authenticate`` must sit on the MCP server's own origin,
   and its ``resource`` must be that server;
2. the authorization server metadata (RFC 8414, then OpenID discovery) must state the same ``issuer``, https
   endpoints and ``S256`` (no « plain » PKCE, no implicit flow);
3. the client: dynamic registration (RFC 7591) as a public client (``token_endpoint_auth_method: none``);
4. the ``state`` is signed by Bird (10 min) and tied to a cookie (HttpOnly, SameSite=Lax) that holds the sealed
   code verifier: the verifier never travels in a URL;
5. on the way back, ``iss`` (RFC 9207) must be the expected issuer when the server sends it;
6. the tokens are sealed at once (``seal.py``: AES-GCM bound to the owner and the server's exact URL) and opened only
   in memory for the calls of one turn; a refresh writes the new pair back (the refresh token may rotate).
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
import secrets
import threading
import time
from urllib.parse import urlencode, urlsplit

import httpx

from birds.harness import guard

from . import mcp, seal

MAX_BYTES = 64_000
TIMEOUT_S = 12.0
REFRESH_MARGIN_S = 60.0
_AUTH_PARAM = re.compile(r'([A-Za-z_]+)\s*=\s*(?:"([^"]*)"|([^\s,]+))')
HTTP_FACTORY = None  # tests: a callable returning the httpx.Client every request uses (a mock transport)


class OAuthError(mcp.McpError):
    """A refusal of the OAuth flow, with a stable code (``MESSAGES``)."""


MESSAGES = {
    "oauth_none": ("Ce serveur ne propose pas de connexion OAuth : il faut un jeton.",
                   "This server offers no OAuth sign-in: a token is needed."),
    "oauth_metadata": ("Le serveur décrit mal son autorisation (métadonnées OAuth invalides) : Bird refuse de "
                       "continuer.", "The server describes its authorization badly (invalid OAuth metadata): Bird "
                       "refuses to go on."),
    "oauth_origin": ("Les métadonnées OAuth viennent d'une autre adresse que le serveur : Bird refuse.",
                     "The OAuth metadata comes from another address than the server: Bird refuses."),
    "oauth_pkce": ("Le serveur n'accepte pas la protection PKCE (S256) : Bird refuse de s'y connecter ainsi.",
                   "The server does not accept PKCE protection (S256): Bird refuses to connect this way."),
    "oauth_register": ("Le serveur n'accepte pas l'enregistrement de Bird comme application.",
                       "The server does not accept Bird's registration as an application."),
    "oauth_state": ("Ce retour d'autorisation n'est plus valable (expiré, déjà utilisé ou d'un autre navigateur). "
                    "Recommencez depuis la carte.", "This authorization return is no longer valid (expired, already "
                    "used or from another browser). Start again from the card."),
    "oauth_issuer": ("Le retour d'autorisation ne vient pas du serveur attendu : Bird refuse.",
                     "The authorization return does not come from the expected server: Bird refuses."),
    "oauth_denied": ("L'autorisation a été refusée ou annulée : rien n'a été connecté.",
                     "The authorization was refused or cancelled: nothing was connected."),
    "oauth_exchange": ("Le serveur n'a pas remis de jeton d'accès : rien n'a été connecté.",
                       "The server gave no access token: nothing was connected."),
    "oauth_expired": ("L'accès à ce connecteur a expiré : reconnectez-le depuis Réglages › Connecteurs.",
                      "Access to this connector has expired: connect it again from Settings › Connectors."),
}  # fmt: skip


def message(code: str, lang: str = "fr") -> str:
    if code in MESSAGES:
        fr, en = MESSAGES[code]
        return en if lang == "en" else fr
    return mcp.message(code, lang)


# ---------------------------------------------------------------- one guarded request


def _client() -> httpx.Client:
    return HTTP_FACTORY() if HTTP_FACTORY is not None else httpx.Client(trust_env=False, follow_redirects=False)


def request(method: str, url: str, policy: mcp.Policy, *, headers: dict | None = None, data: dict | None = None,
            json_body: dict | None = None, http: httpx.Client | None = None) -> tuple[int, dict, bytes]:  # fmt: skip
    """(status, headers lowercased, body ≤ 64 kB) of one request through the egress rules of MCP servers: the URL
    is checked before the request (https, 443, public addresses or the operator's dev origin), the connection goes
    to the checked address, no redirect is followed."""
    probe = mcp.McpClient.__new__(mcp.McpClient)  # the client's own address check, without opening a session
    probe.policy = policy
    try:
        u = httpx.URL(url)
    except Exception:
        raise OAuthError("oauth_metadata", "bad url") from None
    if not u.host or u.userinfo:
        raise OAuthError("oauth_metadata", "bad url")
    ips = probe._check(url)
    own = http is None
    http = http or _client()
    deadline = guard._Deadline(TIMEOUT_S + 2.0)
    hdrs = {"Accept": "application/json", "User-Agent": "Bird/1.0 (+https://www.askbird.io)", **(headers or {})}
    kw: dict = {}
    if data is not None:
        kw["data"] = data
    if json_body is not None:
        kw["content"] = json.dumps(json_body).encode("utf-8")
        hdrs["Content-Type"] = "application/json"
    try:
        with guard.pinned_stream(http, method, u, ips, pin=bool(ips) and policy.pin_dns, headers=hdrs,
                                 extensions={"trace": deadline.trace}, timeout=TIMEOUT_S, deadline=deadline,
                                 **kw) as r:  # fmt: skip
            body = b""
            for chunk in r.iter_bytes():
                body += chunk
                if len(body) > MAX_BYTES:
                    raise OAuthError("too_large")
            return r.status_code, {k.lower(): v for k, v in r.headers.items()}, body
    except httpx.TimeoutException:
        raise OAuthError("timeout") from None
    except httpx.HTTPError:
        raise OAuthError("unreachable") from None
    finally:
        deadline.cancel()
        if own:
            http.close()


def _json(body: bytes) -> dict:
    try:
        got = json.loads(body)
    except ValueError:
        raise OAuthError("oauth_metadata", "invalid JSON") from None
    if not isinstance(got, dict):
        raise OAuthError("oauth_metadata", "not an object")
    return got


def _origin(url: str) -> str:
    u = httpx.URL(url)
    port = u.port or (443 if u.scheme == "https" else 80)
    return f"{u.scheme}://{(u.host or '').lower()}:{port}"


def _https_or_dev(url, policy: mcp.Policy) -> str:
    if not isinstance(url, str) or len(url) > 500:
        raise OAuthError("oauth_metadata", "endpoint")
    try:
        u = httpx.URL(url)
    except Exception:
        raise OAuthError("oauth_metadata", "endpoint") from None
    if not u.host or u.userinfo or u.fragment:
        raise OAuthError("oauth_metadata", "endpoint")
    if u.scheme != "https" and not (policy.dev_origin and _origin(url) == policy.dev_origin):
        raise OAuthError("oauth_metadata", "endpoint not https")
    return str(u)


def challenge_params(header: str) -> dict[str, str]:
    """The parameters of a ``WWW-Authenticate: Bearer …`` challenge (resource_metadata, scope, error)."""
    head = (header or "").strip()
    if not head.lower().startswith("bearer"):
        return {}
    return {k.lower(): (a if a is not None and a != "" else b) for k, a, b in _AUTH_PARAM.findall(head[6:])}


# ---------------------------------------------------------------- discovery


def _same_resource(a: str, b: str) -> bool:
    def norm(x: str) -> str:
        u = httpx.URL(x)
        return f"{_origin(x)}{u.path.rstrip('/')}"

    try:
        return norm(a) == norm(b) or norm(a) == _origin(b) or norm(a).rstrip("/") == _origin(b)
    except Exception:
        return False


def discover(server_url: str, policy: mcp.Policy, *, http: httpx.Client | None = None) -> dict:
    """What the OAuth flow needs for one MCP server: {issuer, authorization_endpoint, token_endpoint,
    registration_endpoint, revocation_endpoint, scope, resource}. Raises OAuthError (``oauth_none`` when the server
    asks for no OAuth: it is open, or wants a token)."""
    status, hdrs, _ = request("POST", server_url, policy, http=http,
                              headers={"Accept": "application/json, text/event-stream"},
                              json_body={"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                         "params": {"protocolVersion": mcp.PROTOCOL, "capabilities": {},
                                                    "clientInfo": mcp.CLIENT}})  # fmt: skip
    if status not in (401, 403):
        raise OAuthError("oauth_none", f"HTTP {status}")
    params = challenge_params(hdrs.get("www-authenticate", ""))
    candidates = []
    if params.get("resource_metadata"):
        rm = params["resource_metadata"]
        if _origin(_https_or_dev(rm, policy)) != _origin(server_url):  # metadata of another origin: never followed
            raise OAuthError("oauth_origin")
        candidates.append(rm)
    path = httpx.URL(server_url).path.rstrip("/")
    base = _origin(server_url).replace(":443", "") if server_url.startswith("https://") else _origin(server_url)
    candidates += [f"{base}/.well-known/oauth-protected-resource{path}", f"{base}/.well-known/oauth-protected-resource"]
    prm = None
    for cand in dict.fromkeys(candidates):
        st, _, body = request("GET", cand, policy, http=http)
        if st == 200:
            prm = _json(body)
            break
    if prm is None:
        raise OAuthError("oauth_none", "no protected resource metadata")
    resource = prm.get("resource")
    if not isinstance(resource, str) or not _same_resource(resource, server_url):
        raise OAuthError("oauth_metadata", "resource does not name this server")
    servers = prm.get("authorization_servers")
    if not isinstance(servers, list) or not servers or not isinstance(servers[0], str):
        raise OAuthError("oauth_metadata", "no authorization server")
    issuer = _https_or_dev(servers[0], policy).rstrip("/")
    asm = None
    iu = httpx.URL(issuer)
    ipath = iu.path.rstrip("/")
    ibase = issuer[: len(issuer) - len(iu.path)] if iu.path and iu.path != "/" else issuer
    for cand in (f"{ibase}/.well-known/oauth-authorization-server{ipath}",
                 f"{ibase}/.well-known/openid-configuration{ipath}",
                 f"{issuer}/.well-known/openid-configuration"):  # fmt: skip
        st, _, body = request("GET", cand, policy, http=http)
        if st == 200:
            asm = _json(body)
            break
    if asm is None:
        raise OAuthError("oauth_metadata", "no authorization server metadata")
    if str(asm.get("issuer") or "").rstrip("/") != issuer:
        raise OAuthError("oauth_issuer")
    methods = asm.get("code_challenge_methods_supported")
    if not isinstance(methods, list) or "S256" not in methods:
        raise OAuthError("oauth_pkce")
    types = asm.get("response_types_supported")
    if isinstance(types, list) and "code" not in types:
        raise OAuthError("oauth_metadata", "no code flow")
    scope = params.get("scope") or ""
    if not scope and isinstance(prm.get("scopes_supported"), list):
        scope = " ".join(s for s in prm["scopes_supported"] if isinstance(s, str))[:300]
    out = {
        "issuer": issuer,
        "authorization_endpoint": _https_or_dev(asm.get("authorization_endpoint"), policy),
        "token_endpoint": _https_or_dev(asm.get("token_endpoint"), policy),
        "registration_endpoint": (_https_or_dev(asm["registration_endpoint"], policy)
                                  if asm.get("registration_endpoint") else ""),  # fmt: skip
        "revocation_endpoint": (_https_or_dev(asm["revocation_endpoint"], policy)
                                if asm.get("revocation_endpoint") else ""),  # fmt: skip
        "scope": re.sub(r"[^\x21-\x7e ]", "", scope)[:300],
        "resource": server_url,
    }
    return out


_CLIENTS: dict[tuple[str, str], tuple[float, str]] = {}  # (issuer, redirect) -> (when, client_id): per process
_clients_lock = threading.Lock()


def register(meta: dict, redirect_uri: str, policy: mcp.Policy, *, http: httpx.Client | None = None) -> str:
    """Bird's client_id at this issuer: dynamic registration (RFC 7591) as a public client, kept a day per process."""
    key = (meta["issuer"], redirect_uri)
    with _clients_lock:
        got = _CLIENTS.get(key)
        if got and time.time() - got[0] < 86400:
            return got[1]
    if not meta.get("registration_endpoint"):
        raise OAuthError("oauth_register", "no registration endpoint")
    st, _, body = request("POST", meta["registration_endpoint"], policy, http=http, json_body={
        "client_name": "Bird", "redirect_uris": [redirect_uri], "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"], "token_endpoint_auth_method": "none", "client_uri": "https://www.askbird.io"})  # fmt: skip
    if st not in (200, 201):
        raise OAuthError("oauth_register", f"HTTP {st}")
    cid = _json(body).get("client_id")
    if not isinstance(cid, str) or not re.fullmatch(r"[\x21-\x7e]{1,200}", cid):
        raise OAuthError("oauth_register", "no client_id")
    with _clients_lock:
        _CLIENTS[key] = (time.time(), cid)
        if len(_CLIENTS) > 512:
            _CLIENTS.pop(next(iter(_CLIENTS)))
    return cid


# ---------------------------------------------------------------- authorization


def pkce() -> tuple[str, str]:
    """(code_verifier, code_challenge S256)."""
    verifier = secrets.token_urlsafe(48)[:64]
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return verifier, base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")


def authorize_url(meta: dict, client_id: str, redirect_uri: str, state: str, challenge: str) -> str:
    params = {"response_type": "code", "client_id": client_id, "redirect_uri": redirect_uri, "state": state,
              "code_challenge": challenge, "code_challenge_method": "S256", "resource": meta["resource"]}  # fmt: skip
    if meta.get("scope"):
        params["scope"] = meta["scope"]
    sep = "&" if "?" in meta["authorization_endpoint"] else "?"
    return meta["authorization_endpoint"] + sep + urlencode(params)


def _bundle(got: dict, prev: dict | None, token_endpoint: str, client_id: str, resource: str) -> dict:
    access = got.get("access_token")
    if not isinstance(access, str) or not 8 <= len(access) <= 6000 or any(c in access for c in "\r\n\x00 "):
        raise OAuthError("oauth_exchange", "no access token")
    refresh = got.get("refresh_token") if isinstance(got.get("refresh_token"), str) else (prev or {}).get("r")
    try:
        life = float(got.get("expires_in")) if got.get("expires_in") is not None else None
    except (TypeError, ValueError):
        life = None
    return {"a": access, "r": refresh if refresh and len(refresh) <= 6000 else None,
            "e": round(time.time() + life) if life and life > 0 else None, "t": token_endpoint, "c": client_id,
            "res": resource}  # fmt: skip


def exchange(code: str, verifier: str, *, token_endpoint: str, client_id: str, redirect_uri: str, resource: str,
             policy: mcp.Policy, http: httpx.Client | None = None) -> dict:  # fmt: skip
    """The authorization code for the token bundle {a, r, e, t, c, res} (sealed by the caller at once)."""
    st, _, body = request("POST", token_endpoint, policy, http=http, data={
        "grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri, "client_id": client_id,
        "code_verifier": verifier, "resource": resource})  # fmt: skip
    if st != 200:
        raise OAuthError("oauth_exchange", f"HTTP {st}")
    return _bundle(_json(body), None, token_endpoint, client_id, resource)


def refresh(bundle: dict, policy: mcp.Policy, *, http: httpx.Client | None = None) -> dict:
    """A new bundle from the refresh token (the server may rotate it: the new one replaces the old)."""
    if not bundle.get("r"):
        raise OAuthError("oauth_expired", "no refresh token")
    st, _, body = request("POST", bundle["t"], policy, http=http, data={
        "grant_type": "refresh_token", "refresh_token": bundle["r"], "client_id": bundle["c"],
        "resource": bundle.get("res") or ""})  # fmt: skip
    if st != 200:
        raise OAuthError("oauth_expired", f"HTTP {st}")
    return _bundle(_json(body), bundle, bundle["t"], bundle["c"], bundle.get("res") or "")


def due(bundle: dict, now: float | None = None) -> bool:
    e = bundle.get("e")
    return bool(e) and (now if now is not None else time.time()) >= float(e) - REFRESH_MARGIN_S


# ---------------------------------------------------------------- sealing a bundle


def seal_bundle(key: bytes, bundle: dict, *, owner: str, url: str) -> str:
    return seal.seal(key, json.dumps(bundle, separators=(",", ":")), owner=owner, url=url)


def open_bundle(key: bytes, sealed: str, *, owner: str, url: str) -> dict:
    raw = seal.open_sealed(key, sealed, owner=owner, url=url)
    try:
        got = json.loads(raw)
    except ValueError:
        raise seal.SealError("not a token bundle") from None
    if not isinstance(got, dict) or not isinstance(got.get("a"), str):
        raise seal.SealError("not a token bundle")
    return got


def host_of(url: str) -> str:
    try:
        return (urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""
