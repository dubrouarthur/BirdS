"""The engine's model relay on Bird's server (docs/ENGINE.md « Relais »; the core: ``birds/workshop/relay.py``).

    POST /api/atelier/relay/v1/chat/completions   OpenAI-compatible, streamed or whole, bearer = a machine token
    GET  /api/atelier/relay/v1/models             the one model alias
    GET  /api/atelier/relay/healthz               {"ok", "upstream", "model"}: no address, no key

The engine in an Atelier machine calls these with the token Bird's server minted for the turn (``relay.mint``): no
cookie, no access code, no same-origin rule (the caller is a machine, not a page); the token is the only key, and the
model's key is added here, never sent to the machine.

Switch: the engine's mode « atelier » (``birds.engine.modes``: ``BIRD_ENGINE_MODES`` or the older
``BIRD_ATELIER_ENGINE=upstream``). Off (production's default until the review): every route answers 404.
Counters: the quota store (``quota.store_from``), else this process's memory.
"""

from __future__ import annotations

import os
import threading

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from starlette.concurrency import run_in_threadpool

from birds.workshop import relay as relay_mod

BASE = "/api/atelier/relay"


def switched_on(env=None) -> bool:
    """Is the engine's Atelier mode on for anyone (the relay serves only then)?"""
    env = os.environ if env is None else env
    try:
        from birds.engine import modes

        return modes.modes(env).get("atelier") in ("1", "owner")
    except ImportError:  # pragma: no cover - the modes module ships with this one
        return str(env.get("BIRD_ATELIER_ENGINE") or "").strip().lower() == "upstream"


def build(settings, *, env=None, store=None, upstream=None, log=None) -> relay_mod.Relay:
    """The relay of this deployment (also used by the driver to mint and revoke tokens and read a turn's usage)."""
    env = os.environ if env is None else env
    if store is None:
        from . import quota as quota_mod

        store = quota_mod.store_from(settings)
    cfg = relay_mod.config_from(env, settings.signing_secret)
    return relay_mod.Relay(cfg, relay_mod.Counters(store), upstream=upstream, log=log)


def register(app: FastAPI, settings, *, env=None, relay: relay_mod.Relay | None = None) -> relay_mod.Relay | None:
    """Mount the routes. ``relay``: an already built relay (tests). Returns the relay (kept on ``app.state``)."""
    env = os.environ if env is None else env
    state = {"relay": relay}
    lock = threading.Lock()

    def get() -> relay_mod.Relay | None:
        if not switched_on(env):
            return None
        # Health checks and chat can race on first use. Share exactly one relay
        # and its model connection pool, including across simultaneous requests.
        with lock:
            if state["relay"] is None:
                state["relay"] = build(settings, env=env)
            return state["relay"]

    def shutdown() -> None:
        with lock:
            current, state["relay"] = state["relay"], None
        if current is not None:
            current.close()

    if relay is None:  # an injected relay belongs to its caller
        app.router.add_event_handler("shutdown", shutdown)

    def off() -> Response:
        return JSONResponse({"error": {"message": "not found", "type": "not_found_error"}}, status_code=404)

    def send(reply: relay_mod.Reply) -> Response:
        if reply.stream is not None:
            # no buffering anywhere on the way (Vercel, a proxy): each line as it comes, the keep-alive comments too
            return StreamingResponse(reply.stream, media_type="text/event-stream",
                                     headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})  # fmt: skip
        headers = {"Cache-Control": "no-store"}
        if reply.status == 429:
            seconds = (reply.body or {}).get("error", {}).get("retry_after")
            if type(seconds) is int and seconds >= 0:
                headers["Retry-After"] = str(seconds)
        return JSONResponse(reply.body or {}, status_code=reply.status, headers=headers)

    @app.get(BASE + "/healthz", include_in_schema=False)
    def relay_health():
        r = get()
        return off() if r is None else JSONResponse(r.health(), headers={"Cache-Control": "no-store"})

    @app.get(BASE + "/v1/models", include_in_schema=False)
    def relay_models(request: Request):
        r = get()
        return off() if r is None else send(r.models(request.headers.get("authorization")))

    @app.post(BASE + "/v1/chat/completions", include_in_schema=False)
    async def relay_chat(request: Request):
        r = get()
        if r is None:
            return off()
        length = request.headers.get("content-length")
        if length and length.isdigit() and int(length) > relay_mod.MAX_BODY:
            return send(relay_mod.Reply(413, relay_mod.Refused(413, "request_too_large").body()))
        raw = await request.body()
        # the admission asks the shared store and a whole answer waits for the model: never on the event loop
        return send(await run_in_threadpool(r.complete, request.headers.get("authorization"), raw))

    app.state.engine_profile = relay.cfg.profile if relay is not None else relay_mod.deployment(env)[0]
    app.state.engine_relay = get
    return relay
