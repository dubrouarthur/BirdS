"""The route of Bird's tools for the engine: ``/api/engine/mcp`` (DESIGN § 3.2; logic in ``birds/engine``).

- ``POST``: one MCP JSON-RPC message (``birds/engine/mcp_server.Server.handle``), the turn's ``bm1`` token in the
  ``Authorization`` header; ``GET``: 405 (no server stream); ``DELETE``: 204 (the MCP session ends; the turn's
  token is revoked by its driver at the end of the turn, never by the engine).
- ``/api/engine/mcp`` serves Bird's tools (always loaded by the engine), ``/api/engine/mcp/more`` the person's
  connectors (deferred behind the engine's own tool search): same token, same rules (``catalog.PARTS``).
- Same host as the relay: the machine's gate opens no extra host.
- Closed unless a mode of ``BIRD_ENGINE_MODES`` is on (404): nothing to reach in production until a mode passes its
  bench and its review (D11).
- The store is shared (Supabase, sealed with ``BIRD_DATA_KEY``) on a serverless host, where the MCP call and the
  chat's stream do not run on the same instance; a process-local store is used only off serverless (a local
  install, the tests). Without either the route answers 503.
- A client address that sends bad tokens is slowed down (30 refusals a minute, then 429), on top of the turn's own
  limit of calls per minute (``modes.Budget.per_minute``).
"""

from __future__ import annotations

import asyncio
import os
import threading
import time
from collections import deque

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response

from birds.engine import modes
from birds.engine import session as session_mod
from birds.engine import store as store_mod
from birds.engine.execute import Executor
from birds.engine.mcp_server import Server

PATH = "/api/engine/mcp"
REFUSALS_PER_MINUTE = 30


class _Refusals:
    """Bad tokens per client address in a one-minute window (this process)."""

    def __init__(self, per_minute: int = REFUSALS_PER_MINUTE, max_clients: int = 5000):
        self.per_minute, self.max_clients = per_minute, max_clients
        self._hits: dict[str, deque] = {}
        self._lock = threading.Lock()

    def blocked(self, ip: str, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        with self._lock:
            w = self._hits.get(ip)
            while w and now - w[0] > 60:
                w.popleft()
            return bool(w) and len(w) >= self.per_minute

    def add(self, ip: str, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        with self._lock:
            if ip not in self._hits and len(self._hits) >= self.max_clients:
                self._hits.clear()
            self._hits.setdefault(ip, deque()).append(now)


def serverless() -> bool:
    return bool(os.environ.get("VERCEL") or os.environ.get("AWS_LAMBDA_FUNCTION_NAME"))


def build_store(settings, store=None):
    """The shared store when configured; else, off serverless only, one in this process."""
    if store is not None:
        return store
    shared = store_mod.from_settings(settings)
    if shared is not None:
        return shared
    if serverless():
        return None
    from birds.web.workspace import crypto

    return store_mod.EngineStore(store_mod.MemoryCalls(), crypto.Keyring.from_env())


def register(app: FastAPI, settings, *, backend_of, store=None, client_ip=None, extras_of=None, log=None,
             env=None) -> dict:  # fmt: skip
    """Add the routes. ``backend_of(model_key)``: the HarnessBackend of a turn's model (the model selector);
    ``extras_of(session)``: a turn's Studio or connector tools. Returns the state the driver uses
    (``store``, ``key``, ``executor``), also kept on ``app.state.engine``."""
    st = build_store(settings, store)
    key = session_mod.token_key(settings.signing_secret)

    def project_api(record, ctx, url):
        from . import atelier_sources

        projects = getattr(app.state, "code_projects", None)
        return atelier_sources.engine_api(settings.signing_secret, projects, record, ctx, url)

    executor = Executor(st, backend_of, extras_of=extras_of, project_api=project_api) if st is not None else None
    server = Server(st, key, executor, log=log) if st is not None else None
    refusals = _Refusals()
    state = {"store": st, "key": key, "executor": executor, "server": server, "extras": extras_of}
    app.state.engine = state

    def ip_of(request: Request) -> str:
        if client_ip is not None:
            return str(client_ip(request) or "")
        return request.client.host if request.client else ""

    def closed() -> Response | None:
        if not modes.any_on(env):
            return JSONResponse({"code": "not_found", "message": "not found"}, status_code=404)
        if server is None:
            return JSONResponse({"code": "store_missing", "message": "unavailable"}, status_code=503)
        return None

    async def mcp_post(request: Request, part: str):
        shut = closed()
        if shut is not None:
            return shut
        ip = ip_of(request)
        if refusals.blocked(ip):
            return JSONResponse({"jsonrpc": "2.0", "id": None, "error": {"code": -32002, "message": "slow down"}},
                                status_code=429, headers={"Retry-After": "60"})  # fmt: skip
        size = request.headers.get("content-length")
        if size and size.isdigit() and int(size) > 1_000_000:
            return JSONResponse({"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "too large"}},
                                status_code=413)  # fmt: skip
        raw = await request.body()
        reply = await asyncio.to_thread(server.handle, raw, dict(request.headers), part)
        if reply.status == 401:
            refusals.add(ip)
        if reply.body is None:
            return Response(status_code=reply.status, headers=reply.headers)
        return JSONResponse(reply.body, status_code=reply.status, headers=reply.headers)

    async def mcp_stream():
        shut = closed()
        if shut is not None:
            return shut
        return Response(status_code=405, headers={"Allow": "POST, DELETE"})

    async def mcp_end(request: Request):
        shut = closed()
        if shut is not None:
            return shut
        if request.headers.get("origin"):
            return Response(status_code=403)
        try:
            await asyncio.to_thread(server.authenticate, dict(request.headers))
        except session_mod.TokenError:
            refusals.add(ip_of(request))
            return Response(status_code=401, headers={"WWW-Authenticate": 'Bearer realm="bird"'})
        return Response(status_code=204)

    # « core » (Bird's tools, always loaded) and « more » (the person's connectors, deferred behind the engine's
    # tool search): two MCP servers of the engine's settings for one turn (``session.mcp_settings``)
    def poster(part: str):
        async def post(request: Request):
            return await mcp_post(request, part)

        return post

    for path, part in ((PATH, "core"), (PATH + "/more", "more")):
        app.add_api_route(path, poster(part), methods=["POST"], include_in_schema=False)
        app.add_api_route(path, mcp_stream, methods=["GET"], include_in_schema=False)
        app.add_api_route(path, mcp_end, methods=["DELETE"], include_in_schema=False)

    return state
