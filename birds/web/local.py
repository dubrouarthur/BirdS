"""Bird local: the Bird harness on the user's own machine, in front of their vLLM server (docs/LOCAL.md).

``scripts/bird_local.py`` builds the same app as the deployment (``create_app``) with the user's model server as its
backend, then ``install`` puts this guard in front of it. The guard is the whole security of the local side:

- loopback only: the server binds 127.0.0.1 and every request must carry ``Host: 127.0.0.1:<port>`` or
  ``localhost:<port>`` exactly (DNS rebinding: a hostile name resolved to 127.0.0.1 arrives with its own Host);
- browser calls from another origin are accepted only from an exact allow-list (the hosted chat by default), with
  CORS headers for that origin alone, never ``*`` and never credentials; Chrome's Private / Local Network Access
  preflight (``Access-Control-Request-Private-Network``) is answered for those origins only;
- **trust never rests on a header**: any program of this machine, of any account, can send any ``Origin`` or
  ``Sec-Fetch-Site``. Every ``/api/*`` call needs the pairing secret (``X-Bird-Pair``, 132 bits, constant-time
  compare), whatever its origin: the hosted chat, the page served here and a script alike. The person never types
  it: ``scripts/bird_local.py`` opens ``https://www.askbird.io/#bird-local=PORT:SECRET`` (or the page served here
  with ``#pair=SECRET``); the fragment never reaches a server, and the page keeps the secret in this browser;
- the secret lives in ``~/.config/bird/local.json`` (mode 0600, a link or a file others can read is replaced by a new
  secret), never in a log, never on a command line;
- requests without the right secret are rate limited on their own (``fail_per_minute``): a flood of wrong secrets
  gets 429 and cannot slow down the person, whose requests have their own limit (``rate_per_minute``);
- only the signed image routes (``/api/img``, ``/api/map``, ``/api/icon``: HMAC-signed by this process) and the
  health check answer without the secret, so that the hosted page can find the local Bird and show its pictures.
"""

from __future__ import annotations

import hmac
import json
import os
import re
import secrets
import stat
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_PORT = 8765
DEFAULT_VLLM_URL = "http://127.0.0.1:8000/v1"
DEFAULT_MODEL = "adubrou/Bird-S-4B"
# the hosted chat: askbird.io (canonical www, the bare domain redirects to it); the former Vercel address still
# serves the same app during the move, so a bookmark keeps working
DEFAULT_ORIGINS = ("https://www.askbird.io", "https://askbird.io", "https://bird-s.vercel.app")
PAIR_HEADER = "x-bird-pair"
OPEN_PATHS = frozenset({"/api/health", "/api/local/pair"})
IMAGE_PATHS = frozenset({"/api/img", "/api/map", "/api/icon"})  # signed by this process: no header on <img>
ALLOW_HEADERS = "accept, content-type, x-bird-mode, x-bird-lang, x-bird-pair"
ALLOW_METHODS = "GET, POST, DELETE"  # DELETE: « Retirer » an allowed folder (Mon ordinateur)
FOLDERS_PATH = "/api/local/folders"
# Crockford base32 without the look-alikes (no I, L, O, U, 0, 1): 30 symbols; 27 of them = 132 bits (>= 128)
CODE_ALPHABET = "23456789ABCDEFGHJKMNPQRSTVWXYZ"
SECRET_LEN = 27
_ORIGIN = re.compile(r"^https?://[a-z0-9.-]+(:\d{1,5})?$")


def new_secret() -> str:
    """A fresh pairing secret: 27 symbols of the alphabet, 132 bits from the system's CSPRNG."""
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(SECRET_LEN))


def normalize_code(value: str | None) -> str:
    """A pasted secret, the way it is compared: upper case, no separator or space."""
    return re.sub(r"[\s\-_.]", "", (value or "")).upper()[:64]


def secret_shape_ok(value: str | None) -> bool:
    n = normalize_code(value)
    return len(n) == SECRET_LEN and all(c in CODE_ALPHABET for c in n)


def secret_ok(given: str | None, secret: str) -> bool:
    """Constant-time comparison of the sent pairing secret with the expected one (never a shorter code)."""
    a, b = normalize_code(given), normalize_code(secret)
    if len(b) != SECRET_LEN or not a:
        return False
    return hmac.compare_digest(a.encode("ascii", "replace"), b.encode("ascii", "replace"))


def self_origins(port: int) -> tuple[str, ...]:
    return (f"http://127.0.0.1:{port}", f"http://localhost:{port}")


def host_ok(host: str | None, port: int) -> bool:
    """The Host header names this server on the loopback, nothing else (DNS-rebinding protection)."""
    return (host or "").strip().lower() in (f"127.0.0.1:{port}", f"localhost:{port}")


def clean_origins(values: Iterable[str]) -> tuple[str, ...]:
    """Exact origins (scheme://host[:port], no path, no wildcard); http only for the loopback (tests, a local copy)."""
    out: list[str] = []
    for v in values:
        o = (v or "").strip().lower().rstrip("/")
        if not o:
            continue
        if not _ORIGIN.match(o):
            raise ValueError(f"not an exact origin: {v!r} (expected https://host or https://host:port)")
        host = o.split("://", 1)[1].split(":", 1)[0]
        if o.startswith("http://") and host not in ("127.0.0.1", "localhost"):
            raise ValueError(f"an allowed origin must use https (http only for 127.0.0.1 / localhost): {v!r}")
        if o not in out:
            out.append(o)
    return tuple(out)


def origin_kind(origin: str | None, port: int, allowed: tuple[str, ...]) -> str | None:
    """'self' (the app served by this server), 'allowed' (the hosted chat), None (refused); '' when absent."""
    if origin is None:
        return ""
    o = origin.strip().lower().rstrip("/")
    if o in self_origins(port):
        return "self"
    if o in allowed:
        return "allowed"
    return None


def preflight_headers(origin: str, request_headers) -> dict[str, str]:
    """CORS preflight answer for an allowed origin, Private / Local Network Access included."""
    out = {
        "Access-Control-Allow-Origin": origin,
        "Access-Control-Allow-Methods": ALLOW_METHODS,
        "Access-Control-Allow-Headers": ALLOW_HEADERS,
        "Access-Control-Max-Age": "600",
        "Vary": "Origin, Access-Control-Request-Headers, Access-Control-Request-Private-Network",
    }
    if (request_headers.get("access-control-request-private-network") or "").lower() == "true":
        out["Access-Control-Allow-Private-Network"] = "true"
    return out


def cors_headers(origin: str) -> dict[str, str]:
    return {"Access-Control-Allow-Origin": origin, "Vary": "Origin"}


@dataclass
class LocalConfig:
    secret: str  # the pairing secret (new_secret): required on every /api/* call
    port: int = DEFAULT_PORT
    origins: tuple[str, ...] = DEFAULT_ORIGINS
    rate_per_minute: int = 240  # the paired client's requests (chat, tools, images) per minute
    fail_per_minute: int = 8  # requests without the right secret per minute, beyond: 429 for them only
    page_per_minute: int = 2000  # the app's own files (pages, scripts, styles): public, a reload loads dozens
    vllm_url: str = DEFAULT_VLLM_URL
    model: str = DEFAULT_MODEL
    structured: str = ""  # the structured-output form the model server enforces ('' when none)
    measured: bool = False  # energy sampled with nvidia-smi on this machine
    # « Mon ordinateur »: the folders the person allows Bird to read (birds/web/local_folders.py); None = in memory
    folders_file: Path | None = None
    # what the model server can hold (birds.harness.capacity.LocalModel): the levels of Mode Réflexion it allows
    capacity: object | None = None
    extra: dict = field(default_factory=dict)

    def public(self, paired: bool) -> dict:
        """What /api/health says about the local Bird: never the secret, never the vLLM URL to another origin."""
        out = {"version": 1, "port": self.port, "paired": paired, "pair_header": "X-Bird-Pair"}
        if paired:
            out.update(model=self.model, structured=self.structured or None, measured=self.measured)
            if self.capacity is not None:
                out["local_model"] = self.capacity.public()
        return out


def install(app, cfg: LocalConfig) -> None:
    """Put the local guard in front of ``app`` (outermost middleware) and add ``POST /api/local/pair``."""
    from fastapi import Request
    from fastapi.responses import JSONResponse, PlainTextResponse, Response

    from .server import RateLimiter

    limiter = RateLimiter(cfg.rate_per_minute)  # per client: the paired one, the unpaired open routes, preflights
    pages = RateLimiter(cfg.page_per_minute)  # the app's public files
    unpaired = RateLimiter(cfg.fail_per_minute)  # /api/* calls without the right secret, whoever sends them
    if not secret_shape_ok(cfg.secret):
        raise ValueError("the pairing secret must be new_secret()'s shape (27 symbols, 132 bits)")
    app.state.bird_local = cfg

    def refuse(status: int, code: str, message: str, origin: str | None) -> Response:
        headers = cors_headers(origin) if origin else {}
        return JSONResponse({"detail": {"code": code, "message": message}}, status_code=status, headers=headers)

    @app.post("/api/local/pair", include_in_schema=False)
    def pair() -> dict:
        # reached only with the right secret (the guard below checks it first)
        return {"ok": True, **cfg.public(True)}

    install_folders(app, cfg)

    @app.middleware("http")
    async def bird_local_guard(request: Request, call_next):
        if not host_ok(request.headers.get("host"), cfg.port):
            return PlainTextResponse("Bird local answers on 127.0.0.1 only", status_code=421)
        origin = request.headers.get("origin")
        kind = origin_kind(origin, cfg.port, cfg.origins)
        if kind is None:
            return PlainTextResponse("origin refused", status_code=403)  # no CORS header: the page cannot read it
        cross = kind == "allowed"
        reply_to = origin if cross else None
        path = request.url.path
        site = request.headers.get("sec-fetch-site") or ""
        if request.method == "OPTIONS":
            if not cross or not request.headers.get("access-control-request-method"):
                return PlainTextResponse("preflight refused", status_code=403)
            if not limiter.allow("preflight"):
                return PlainTextResponse("too many requests", status_code=429)
            return Response(status_code=204, headers=preflight_headers(origin, request.headers))
        api = path.startswith("/api/")
        # a change of the allowed folders is a JSON call (a CORS preflight for any other site), never a plain form
        if path == FOLDERS_PATH and request.method in ("POST", "DELETE"):
            if not (request.headers.get("content-type") or "").lower().startswith("application/json"):
                return refuse(415, "json_required", "application/json expected", reply_to)
        # another site may link to the app (a navigation) or show its signed pictures, never call its API blind
        if api and not kind and site in ("cross-site", "same-site") and path not in IMAGE_PATHS:
            return PlainTextResponse("cross-site request refused", status_code=403)
        # the secret, and nothing else: no Origin, no Sec-Fetch-Site, no « own page » shortcut (a program of this
        # machine, of any account, can send them all)
        paired = secret_ok(request.headers.get(PAIR_HEADER), cfg.secret)
        guarded = api and path not in IMAGE_PATHS and path != "/api/health"
        if guarded and not paired:
            if not unpaired.allow("unpaired"):
                return refuse(429, "pair_locked", "too many requests without the pairing secret, wait a minute",
                              reply_to)  # fmt: skip
            given = bool(request.headers.get(PAIR_HEADER))
            return refuse(401, "pair_invalid" if given else "pair_required", "the pairing secret is required",
                          reply_to)  # fmt: skip
        allowed = limiter.allow("paired" if paired else "api") if api else pages.allow("page")
        if not allowed:
            return refuse(429, "rate_limited", "too many requests, wait a minute", reply_to)
        request.state.bird_local_cross = cross
        request.state.bird_local_paired = paired
        response = await call_next(request)
        if cross:
            for k, v in cors_headers(origin).items():
                response.headers[k] = v
        if path in IMAGE_PATHS:  # the hosted page shows them in <img>: readable by other origins, they are pictures
            response.headers["Cross-Origin-Resource-Policy"] = "cross-origin"
        return response


# ---------------------------------------------------------------- « Mon ordinateur »: the allowed folders


def install_folders(app, cfg: LocalConfig) -> None:
    """``/api/local/folders``: list (GET), add (POST: a shortcut or a typed path, confirmed in a native window),
    remove (DELETE, by id); ``POST /api/local/folders/pick``: the system's own folder chooser on this machine.

    Reached only through the guard: the pairing secret on every call, from the hosted chat or the page served here.
    A call alone never adds a folder: the person chooses it in the system's window, or answers « Autoriser » in one
    (lot 7 of the audit). Only Bird local calls this: the hosted deployment has no such route, says nothing of it to
    the model and shows no panel. ``cfg.extra["dialogs"]`` replaces the windows of this machine (tests)."""
    from fastapi.responses import JSONResponse
    from starlette.concurrency import run_in_threadpool

    from .local_dialogs import DialogBusy, Dialogs, DialogTimeout, DialogUnavailable
    from .local_folders import (
        ORACLE_CODES,
        FolderRefused,
        FolderStore,
        display,
        from_input,
        refusal,
        safe_label,
        shortcut_path,
        validate,
    )  # fmt: skip

    store = FolderStore(cfg.folders_file)
    dialogs = cfg.extra.get("dialogs") or Dialogs(store.system)
    app.state.bird_local_folders = store
    app.state.bird_local_dialogs = dialogs

    def listing(lang: str, **extra) -> JSONResponse:
        return JSONResponse({**store.public(lang), **dialogs.capabilities(), **extra})

    def refused(e: FolderRefused, lang: str, *, cross: bool, typed: bool) -> JSONResponse:
        code = e.code
        if cross and typed and code in ORACLE_CODES:
            code = "refused"  # a typed path from another origin: never say what exists on this disk
        msg = FolderRefused(code, **e.kw).message(lang, example=store.public(lang)["example"])
        status = {"not_found": 404, "busy": 409, "no_window": 503}.get(code, 400)
        return JSONResponse({"detail": {"code": code, "message": msg}}, status_code=status)

    def window_error(e: Exception) -> FolderRefused:
        if isinstance(e, DialogBusy):
            return FolderRefused("busy")
        if isinstance(e, DialogTimeout):
            return FolderRefused("timeout")
        return FolderRefused("no_window")

    def pick(lang: str, origin: str) -> JSONResponse:
        try:
            chosen = dialogs.choose(lang)
        except (DialogBusy, DialogTimeout, DialogUnavailable) as e:
            return refused(window_error(e), lang, cross=False, typed=False)
        if not chosen:
            return listing(lang, ok=False, outcome="cancelled")
        try:  # chosen by the person in the system's window: that is the consent
            item = store.add(chosen, via="picker")
        except FolderRefused as e:
            store.audit("add", "picker", e.code, origin=origin)
            return refused(e, lang, cross=False, typed=False)
        return listing(lang, ok=True, added=item.public(store.system))

    def confirm_add(body: dict, lang: str, cross: bool, origin: str) -> JSONResponse:
        key = body.get("shortcut")
        typed = not isinstance(key, str)
        via = "manual" if typed else "shortcut"
        try:
            if typed:
                real = validate(str(body.get("path") or ""), store.system)
            else:
                real = shortcut_path(key, store.system)
                if not real:
                    raise FolderRefused("refused")
            store.check(real)
        except FolderRefused as e:
            store.audit("add", via, e.code, origin=origin)
            if not (cross and typed) or e.code in (
                "already",
                "too_many",
            ):  # the list itself: no secret to a paired page
                return refused(e, lang, cross=cross, typed=typed)
            # a path typed from another origin that this disk refuses (not there, a file, a mount, a link to a closed
            # folder…): the same course as one that exists. The person is asked on this machine, and the page learns
            # nothing of the disk either way: « denied », or one plain refusal after their yes
            try:
                text = from_input(str(body.get("path") or ""), store.system)
                if refusal(os.path.abspath(text), store.system) is not None:
                    return refused(e, lang, cross=cross, typed=typed)  # refused by its text alone: nothing to learn
                ghost = os.path.realpath(text)
            except (FolderRefused, OSError, ValueError):
                return refused(e, lang, cross=cross, typed=typed)
            try:
                yes = dialogs.confirm(safe_label(display(ghost, store.system)), lang)
            except (DialogBusy, DialogTimeout, DialogUnavailable) as w:
                return refused(window_error(w), lang, cross=False, typed=False)
            if not yes:
                return listing(lang, ok=False, outcome="denied")
            return refused(FolderRefused("refused"), lang, cross=cross, typed=typed)
        try:  # the person answers on this machine, in a window of the system: never the page alone
            yes = dialogs.confirm(safe_label(display(real, store.system)), lang)
        except (DialogBusy, DialogTimeout, DialogUnavailable) as e:
            return refused(window_error(e), lang, cross=False, typed=False)
        if not yes:
            store.audit("add", via, "denied", real, origin=origin)
            return listing(lang, ok=False, outcome="denied")
        try:  # the folder the person read, as it was when they read it: swapped since, nothing is added
            item = store.add(real, via=via, exact=True)
        except FolderRefused as e:
            return refused(e, lang, cross=cross, typed=typed)
        return listing(lang, ok=True, added=item.public(store.system))

    def answer(method: str, sub: str, body, lang: str, cross: bool, origin: str) -> JSONResponse:
        body = body if isinstance(body, dict) else {}
        if method == "GET":
            return listing(lang)
        if sub == "pick":
            return pick(lang, origin)
        if method == "POST":
            return confirm_add(body, lang, cross, origin)
        try:
            if not store.remove(str(body.get("id") or "")):
                raise FolderRefused("not_found")
        except FolderRefused as e:
            return refused(e, lang, cross=cross, typed=False)
        return listing(lang, ok=True)

    async def folders(request) -> JSONResponse:
        sub = "pick" if request.url.path == FOLDERS_PATH + "/pick" else ""
        body = None
        if request.method != "GET":
            # a JSON call (a CORS preflight for any other origin), never a plain form post: the guard checks the
            # list's route, this the chooser's
            if not (request.headers.get("content-type") or "").lower().startswith("application/json"):
                return JSONResponse({"detail": {"code": "json_required", "message": "application/json expected"}},
                                    status_code=415)  # fmt: skip
            try:
                body = await request.json()
            except ValueError:
                body = None
        lang = "en" if (request.headers.get("x-bird-lang") or "").lower().startswith("en") else "fr"
        cross = bool(getattr(request.state, "bird_local_cross", True))
        origin = "hosted" if cross else "local"
        # a native window blocks until the person answers (two minutes at most): in a thread, never the server
        return await run_in_threadpool(answer, request.method, sub, body, lang, cross, origin)

    # plain routes (no FastAPI injection): the request is read here, the guard above already let it in
    app.router.add_route(FOLDERS_PATH, folders, methods=["GET", "POST", "DELETE"], include_in_schema=False)
    app.router.add_route(FOLDERS_PATH + "/pick", folders, methods=["POST"], include_in_schema=False)


# ---------------------------------------------------------------- the user's model server (vLLM)


@dataclass
class VllmStatus:
    ok: bool
    status: str  # "ok" | "down" | "no_models" | "unauthorized" | "error"
    base_url: str
    models: list[str] = field(default_factory=list)
    model: str | None = None
    structured: str = ""
    detail: str = ""


def pick_model(models: list[str], wanted: str | None = None) -> str | None:
    """The model to use: the one asked for, else a served Bird, else the only (first) one served."""
    if not models:
        return None
    if wanted:
        return wanted if wanted in models else None
    for m in models:
        if "bird" in m.lower():
            return m
    return models[0]


def is_llamacpp(models_answer) -> bool:
    """A ``/v1/models`` answer from llama.cpp's llama-server (``owned_by: llamacpp``)."""
    try:
        return any(isinstance(m, dict) and m.get("owned_by") == "llamacpp" for m in models_answer.get("data", []))
    except AttributeError:
        return False


def probe_vllm(
    base_url: str, *, model: str | None = None, api_key: str | None = None, transport=None, timeout: float = 5.0,
    check_structured: bool = True,
) -> VllmStatus:  # fmt: skip
    """Read ``/v1/models``, pick the served model, detect structured outputs (birds.harness.router). Never raises."""
    import httpx

    from birds.harness.llm import normalize_base_url

    base = normalize_base_url(base_url)
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    try:
        with httpx.Client(timeout=timeout, transport=transport, trust_env=False, follow_redirects=False) as http:
            r = http.get(base + "/models", headers=headers)
    except httpx.HTTPError as e:
        return VllmStatus(False, "down", base, detail=type(e).__name__)
    if r.status_code in (401, 403):
        return VllmStatus(False, "unauthorized", base, detail=f"HTTP {r.status_code}")
    if r.status_code >= 300:
        return VllmStatus(False, "error", base, detail=f"HTTP {r.status_code}")
    try:
        data = r.json()
        models = [str(m["id"]) for m in data.get("data", []) if isinstance(m, dict) and m.get("id")]
    except (ValueError, AttributeError, KeyError, TypeError):
        return VllmStatus(False, "error", base, detail="not an OpenAI-compatible /v1/models answer")
    chosen = pick_model(models, model)
    if chosen is None:
        detail = f"{model} is not served" if model and models else "no model served"
        return VllmStatus(False, "no_models", base, models=models, detail=detail)
    kind = ""
    if check_structured:
        from birds.harness import router
        from birds.harness.llm import CompletionsClient

        client = CompletionsClient(base, chosen, api_key, timeout=20.0, transport=transport)
        if is_llamacpp(data):
            # llama.cpp ignores the fields it does not know (each try would write freely up to the limit) and, on a
            # processor, writes a few words a second: its own form first, with the time a processor needs
            import time

            kinds = ("json_schema",) + tuple(k for k in router.STRUCTURED_KINDS if k != "json_schema")
            kind = router.structured_kind(client, deadline=time.monotonic() + 40, kinds=kinds, attempt_s=30.0)
        else:
            kind = router.structured_kind(client)
    return VllmStatus(True, "ok", base, models=models, model=chosen, structured=kind)


def vllm_command(model: str = DEFAULT_MODEL, port: int = 8000) -> str:
    """The exact command to start the model server on this machine (loopback only, no secret)."""
    return f"vllm serve {model} --host 127.0.0.1 --port {port}"


# ---------------------------------------------------------------- the pairing secret, kept between runs


def code_file() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "bird" / "local.json"


def _read_private(path: Path) -> str | None:
    """The stored secret, only from a regular file of this user that nobody else can read (no link followed)."""
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    except OSError:
        return None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_size > 4096:
            return None
        if os.name == "posix" and (st.st_mode & 0o077 or st.st_uid != os.getuid()):
            return None  # readable by others (or not ours): it may be known, make a new one
        with os.fdopen(fd, "r", encoding="utf-8") as f:
            fd = -1
            got = json.loads(f.read()).get("secret")
    except (OSError, ValueError, AttributeError):
        return None
    finally:
        if fd >= 0:
            os.close(fd)
    return got if isinstance(got, str) and secret_shape_ok(got) else None


def _write_private(path: Path, secret: str) -> None:
    """Written to a new 0600 file next to it, then renamed over: never through a link, never readable by others."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = path.with_name(f".{path.name}.{secrets.token_hex(6)}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"secret": secret}, f)
        os.replace(tmp, path)
    except OSError:
        tmp.unlink(missing_ok=True)
        raise


def load_secret(path: Path | None = None) -> str | None:
    """The stored secret, read only (never created, never replaced): what ``bird_local.py --link`` prints, so that
    it can never print a secret the running Bird local does not know. None when there is no usable one."""
    return _read_private(path or code_file())


def load_or_create_secret(path: Path | None = None, *, rotate: bool = False) -> str:
    """The pairing secret survives restarts (the browser stays paired); ``rotate`` makes a new one. Mode 0600; a
    file others can read, a link, an old 8-character code: a new secret, the old one stops working."""
    path = path or code_file()
    if not rotate:
        got = _read_private(path)
        if got:
            return got
    secret = new_secret()
    try:
        _write_private(path, secret)
    except OSError:
        pass  # not kept: a new secret next time (the link changes), nothing breaks
    return secret


# ---------------------------------------------------------------- the relay token (Bird local in closed beta)
# What the install traded its ticket for (birds/web/local_beta.py): sent with each search relayed by the hosted chat.
# Kept like the pairing secret: a 0600 file of this user, never a log or a command line.

RELAY_TOKEN_SHAPE = re.compile(r"^brl_[A-Za-z0-9_-]{40,60}$")


def relay_file() -> Path:
    return code_file().with_name("relay.json")


def load_relay_token(path: Path | None = None) -> str | None:
    """BIRD_RELAY_TOKEN, else the stored token (same checks as the pairing secret's file), else None."""
    env = (os.environ.get("BIRD_RELAY_TOKEN") or "").strip()
    if RELAY_TOKEN_SHAPE.match(env):
        return env
    path = path or relay_file()
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    except OSError:
        return None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_size > 4096:
            return None
        if os.name == "posix" and (st.st_mode & 0o077 or st.st_uid != os.getuid()):
            return None
        with os.fdopen(fd, "r", encoding="utf-8") as f:
            fd = -1
            got = json.loads(f.read()).get("relay")
    except (OSError, ValueError, AttributeError):
        return None
    finally:
        if fd >= 0:
            os.close(fd)
    return got if isinstance(got, str) and RELAY_TOKEN_SHAPE.match(got) else None


def save_relay_token(token: str, path: Path | None = None) -> None:
    if not RELAY_TOKEN_SHAPE.match(token or ""):
        raise ValueError("not a relay token")
    path = path or relay_file()
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = path.with_name(f".{path.name}.{secrets.token_hex(6)}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"relay": token}, f)
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()


def redeem(site: str, ticket: str, label: str, *, client=None) -> str:
    """Trade an install ticket for this installation's relay token (POST <site>/api/local/beta/redeem), keep it.
    Raises ValueError with a short reason."""
    import httpx

    if not re.match(r"^https?://[A-Za-z0-9.-]+(:\d+)?$", site or "") or not ticket:
        raise ValueError("bad site or ticket")
    http = client or httpx.Client(timeout=20.0, follow_redirects=False)
    r = http.post(site.rstrip("/") + "/api/local/beta/redeem", json={"ticket": ticket, "label": label[:80]})
    if r.status_code != 200:
        raise ValueError(f"refused ({r.status_code})")
    token = (r.json() or {}).get("relay_token")
    if token is None:
        return ""  # the beta is open on that site: nothing to keep
    save_relay_token(token)
    return token
