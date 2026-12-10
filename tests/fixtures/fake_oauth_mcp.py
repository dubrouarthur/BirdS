"""A fake remote MCP server behind OAuth (MCP authorization spec), for the chat connectors' tests and e2e spec
(docs/MCP.md). « Agenda » is the notebook of ``fake_mcp.py`` behind an access token that only its own OAuth flow
gives:

- ``POST /mcp`` without a valid bearer → 401 + ``WWW-Authenticate: Bearer resource_metadata="…", scope="read write"``;
- ``/.well-known/oauth-protected-resource/mcp`` (RFC 9728) and ``/.well-known/oauth-authorization-server`` (RFC 8414,
  S256 only, a registration endpoint);
- ``POST /register`` (RFC 7591) gives a client_id to a public client;
- ``GET /authorize`` grants at once (no real person here): 302 to the redirect URI with ``code``, ``state`` and
  ``iss`` (RFC 9207), the code bound to the PKCE challenge, the client and the redirect URI;
- ``POST /token``: ``authorization_code`` checks the verifier (S256), ``refresh_token`` **rotates** the pair.

Knobs for the refusals the tests need: ``foreign_metadata`` (resource metadata on another origin), ``issuer``
(a different issuer in the metadata), ``no_s256``, ``expires_in``.

    .venv/bin/python tests/fixtures/fake_oauth_mcp.py --port 9472 --origin http://127.0.0.1:9472
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import secrets
from urllib.parse import parse_qs, urlencode

from fake_mcp import FakeMcp


class FakeOAuthMcp:
    def __init__(self, origin: str = "https://agenda.example.com", *, sse: bool = False, expires_in: int = 3600,
                 foreign_metadata: bool = False, issuer: str | None = None, no_s256: bool = False):  # fmt: skip
        self.origin = origin.rstrip("/")
        self.mcp = FakeMcp(sse=sse)
        self.expires_in = expires_in
        self.foreign_metadata, self.issuer, self.no_s256 = foreign_metadata, issuer, no_s256
        self.clients: set[str] = set()
        self.codes: dict[str, dict] = {}
        self.access: set[str] = set()
        self.refresh: dict[str, str] = {}  # refresh token -> client_id
        self.log: list[str] = []

    def _json(self, status: int, obj) -> tuple[int, dict, bytes]:
        return status, {"content-type": "application/json", "cache-control": "no-store"}, json.dumps(obj).encode()

    def handle(self, method: str, path: str, query: str, headers: dict, body: bytes):
        h = {k.lower(): v for k, v in headers.items()}
        self.log.append(f"{method} {path}")
        if path == "/mcp":
            auth = h.get("authorization", "")
            if not auth.startswith("Bearer ") or auth[7:] not in self.access:
                meta = ("https://elsewhere.example.net" if self.foreign_metadata else self.origin) + \
                    "/.well-known/oauth-protected-resource/mcp"
                return 401, {"content-type": "application/json",
                             "www-authenticate": f'Bearer resource_metadata="{meta}", scope="read write"'}, b"{}"
            return self.mcp.handle(method, path, {k: v for k, v in h.items() if k != "authorization"}, body)
        if path == "/.well-known/oauth-protected-resource/mcp" and method == "GET":
            return self._json(200, {"resource": self.origin + "/mcp", "authorization_servers": [self.origin],
                                    "scopes_supported": ["read", "write"]})
        if path == "/.well-known/oauth-authorization-server" and method == "GET":
            return self._json(200, {
                "issuer": self.issuer or self.origin, "authorization_endpoint": self.origin + "/authorize",
                "token_endpoint": self.origin + "/token", "registration_endpoint": self.origin + "/register",
                "code_challenge_methods_supported": ["plain"] if self.no_s256 else ["S256"],
                "response_types_supported": ["code"], "grant_types_supported": ["authorization_code", "refresh_token"],
                "token_endpoint_auth_methods_supported": ["none"]})  # fmt: skip
        if path == "/register" and method == "POST":
            got = json.loads(body or b"{}")
            if got.get("token_endpoint_auth_method") != "none" or not got.get("redirect_uris"):
                return self._json(400, {"error": "invalid_client_metadata"})
            cid = "client-" + secrets.token_hex(6)
            self.clients.add(cid)
            return self._json(201, {"client_id": cid, "redirect_uris": got["redirect_uris"]})
        if path == "/authorize" and method == "GET":
            q = {k: v[0] for k, v in parse_qs(query).items()}
            if q.get("client_id") not in self.clients or q.get("code_challenge_method") != "S256" or \
                    q.get("response_type") != "code" or q.get("resource") != self.origin + "/mcp":
                return 400, {"content-type": "text/plain"}, b"bad authorization request"
            code = "code-" + secrets.token_hex(8)
            self.codes[code] = {"client": q["client_id"], "challenge": q["code_challenge"], "redirect": q["redirect_uri"]}
            to = q["redirect_uri"] + "?" + urlencode({"code": code, "state": q.get("state", ""), "iss": self.origin})
            return 302, {"location": to}, b""
        if path == "/token" and method == "POST":
            f = {k: v[0] for k, v in parse_qs(body.decode()).items()}
            if f.get("grant_type") == "authorization_code":
                c = self.codes.pop(f.get("code", ""), None)
                verifier = f.get("code_verifier", "")
                digest = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
                if c is None or c["client"] != f.get("client_id") or c["redirect"] != f.get("redirect_uri") or \
                        digest != c["challenge"]:
                    return self._json(400, {"error": "invalid_grant"})
                return self._pair(c["client"])
            if f.get("grant_type") == "refresh_token":
                cid = self.refresh.pop(f.get("refresh_token", ""), None)  # used once: the pair rotates
                if cid is None or cid != f.get("client_id"):
                    return self._json(400, {"error": "invalid_grant"})
                return self._pair(cid)
            return self._json(400, {"error": "unsupported_grant_type"})
        return 404, {"content-type": "text/plain"}, b"not found"

    def _pair(self, cid: str):
        at, rt = "at-" + secrets.token_hex(12), "rt-" + secrets.token_hex(12)
        self.access.add(at)
        self.refresh[rt] = cid
        return self._json(200, {"access_token": at, "token_type": "Bearer", "expires_in": self.expires_in,
                                "refresh_token": rt, "scope": "read write"})

    def handle_request(self, request):
        """For an httpx MockTransport (``request`` is an httpx.Request)."""
        import httpx

        status, headers, body = self.handle(request.method, request.url.path, request.url.query.decode(),
                                            dict(request.headers), request.content)  # fmt: skip
        return httpx.Response(status, headers=headers, content=body)

    def asgi(self):
        async def app(scope, receive, send):
            if scope["type"] != "http":
                return
            body = b""
            while True:
                event = await receive()
                body += event.get("body", b"")
                if not event.get("more_body"):
                    break
            headers = {k.decode(): v.decode() for k, v in scope["headers"]}
            path = scope["path"]
            root = scope.get("root_path") or ""
            if root and path.startswith(root):  # mounted under a prefix (tests/e2e/connectors_chat_server.py)
                path = path[len(root):] or "/"
            status, out_h, out = self.handle(scope["method"], path, scope.get("query_string", b"").decode(),
                                             headers, body)  # fmt: skip
            await send({"type": "http.response.start", "status": status,
                        "headers": [(k.encode(), v.encode()) for k, v in out_h.items()]})  # fmt: skip
            await send({"type": "http.response.body", "body": out})

        return app


if __name__ == "__main__":
    import uvicorn

    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=9472)
    p.add_argument("--origin", default=None)
    a = p.parse_args()
    fake = FakeOAuthMcp(a.origin or f"http://127.0.0.1:{a.port}")
    uvicorn.run(fake.asgi(), host="127.0.0.1", port=a.port, log_level="warning")
