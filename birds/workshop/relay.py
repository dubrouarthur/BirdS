"""The model relay of Bird's engine: an OpenAI-compatible ``/v1/chat/completions`` for Atelier machines, served by
Bird's own server (``birds/web/engine_relay_web.py``: ``POST /api/atelier/relay/v1/chat/completions``). docs/ENGINE.md
« Relais ».

The engine inside a machine's jail never holds the model endpoint or its key. It is given this relay's address and a
TOKEN that is:

- SHORT-LIVED: minted by Bird's server for one turn, at most ``MAX_TTL`` (2 h);
- BOUND: to one machine (``m``), one account (``a``, an HMAC: no account id travels), one turn (``t``) and one mode
  (``k``); the turn's usage is counted under ``t`` (DESIGN C3: no header the jail could forge);
- REVOCABLE: a revoked turn or machine is refused within one request (a counter in the shared store), and the turn's
  end revokes its token;
- RATE-LIMITED: requests per minute and tokens per hour per machine, tokens per day per account, one generation at a
  time per machine and ``slots`` generations of the engine at a time in all (DESIGN C4: the chat keeps a slot of the
  model server). Above a concurrency cap the request WAITS (``slot_wait_s``, keep-alive comments on a stream) before
  it is refused.

Token: ``bt1.<payload>.<sig>``: payload = base64url of compact JSON {m, a, t, k, e (expiry), i (issued)}, sig =
HMAC-SHA256(relay key, "bt1." + payload), 32 hex. The relay key is derived from the server's signing secret
(``relay_key``): no new secret anywhere.

The request is reshaped before it leaves (``shape``): the model alias becomes the served model, ``max_tokens`` is
bounded, the usage is asked for on a stream, the reasoning mode is set by the relay (``thinking``), Bird 35B's « code »
sampling applies when the client gives none. The model's key is added here and only here.

The log is one JSON line per request WITHOUT content (``Relay.log``): counts, sizes, times, statuses; never a message,
an argument, a result, a token or an address.

Counters (``Counters``) live in the shared store of the quotas (``birds/web/quota.store_from``: Supabase's
``bird_quota`` or Upstash; INCRBY / EXPIREAT / GET), or in memory for one process (tests, a local server).

Pure standard library apart from the default upstream (httpx, lazily). The upstream is a callable, so that a test,
or the live harness that has no key on Railway (``scripts/engine_live.py``), can put its own.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import math
import queue
import random
import re
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from email.utils import parsedate_to_datetime
from typing import Protocol

PREFIX = "bt1"
MAX_TTL = 2 * 3600  # seconds a token may live, whatever the turn's budget says
SKEW = 30  # seconds of clock difference tolerated on « issued »
KEEPALIVE_S = 10.0  # a comment on the stream while the model server is silent (prefill, a slot to wait for)
THROTTLE_WAIT_S = 2.5  # maximum extra time holding an inference slot after an explicit HTTP 429
BUSY_TTL = 330  # seconds a concurrency hold lives without being refreshed (a request lasts 300 s at most on Vercel)
MAX_BODY = 4_000_000  # bytes of one request (Vercel takes 4.5 MB)
MAX_TOOL_STREAM = 32_000_000  # bounded staging, including one SSE envelope per generated token
ALIAS = "bird-code"  # the model name the engine uses; the relay sends the served one
KEY_PREFIX = "eng"
_TOKEN = re.compile(r"^bt1\.([A-Za-z0-9_-]{16,400})\.([0-9a-f]{32})$")
_HEX16 = re.compile(r"^[0-9a-f]{16}$")
_TURN = re.compile(r"^[A-Za-z0-9_-]{8,48}$")
_MODE = re.compile(r"^[a-z][a-z-]{0,15}$")
THINKING = ("off", "low", "high", "client")
# Bird 35B's « code » sampling (birds/harness/models.py BIRD_35B.sampling["code"]), when the client sends none
CODE_SAMPLING = {"temperature": 0.6, "top_p": 0.95, "top_k": 20, "presence_penalty": 0.0}
THINKING_KEYS = ("enable_thinking", "thinking_budget", "reasoning", "reasoning_effort", "thinking")


class Refused(Exception):
    """A request the relay turns down: ``status`` (401, 404, 413, 400, 429, 502, 503, 504) and a short ``code`` the
    engine prints (``relay: <code>``) and the driver maps to a calm sentence (``engine.failure``)."""

    def __init__(self, status: int, code: str, *, retry_after: int | None = None):
        super().__init__(f"{status} {code}")
        self.status, self.code = status, code
        self.retry_after = retry_after

    def body(self) -> dict:
        kind = {401: "authentication_error", 429: "rate_limit_error", 413: "invalid_request_error",
                400: "invalid_request_error", 404: "not_found_error"}.get(self.status, "api_error")  # fmt: skip
        error = {"message": f"relay: {self.code}", "type": kind, "code": self.code}
        if self.retry_after is not None:
            error["retry_after"] = self.retry_after
        return {"error": error}


# ------------------------------------------------------------------ tokens


def _hkdf(secret: bytes, info: bytes) -> bytes:
    prk = hmac.new(b"bird-engine-relay", bytes(secret), hashlib.sha256).digest()
    return hmac.new(prk, info + b"\x01", hashlib.sha256).digest()


def relay_key(secret: bytes) -> bytes:
    """The key of the machine tokens, derived from the server's signing secret (no secret of its own)."""
    if not secret:
        raise ValueError("the relay needs the server's key")
    return _hkdf(secret, b"relay-token-v1")


def account_key(secret: bytes, account: str) -> str:
    """The opaque account name the token and the counters carry (16 hex): never the account id."""
    return hmac.new(bytes(secret), b"engine-account:" + str(account).encode(), hashlib.sha256).hexdigest()[:16]


def machine_key(address: str) -> str:
    """The opaque machine name of a runner address (16 hex)."""
    return hashlib.sha256(b"engine-machine:" + str(address).encode()).hexdigest()[:16]


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _sig(key: bytes, payload: str) -> str:
    return hmac.new(key, f"{PREFIX}.{payload}".encode(), hashlib.sha256).hexdigest()[:32]


@dataclass(frozen=True)
class Claims:
    machine: str
    account: str
    turn: str
    mode: str
    exp: int
    issued: int


def mint(key: bytes, *, machine: str, account: str, turn: str, mode: str = "atelier", ttl_s: float = 3600,
         now: float | None = None) -> str:  # fmt: skip
    """A token for one turn of one machine; ``ttl_s`` is bounded by ``MAX_TTL``."""
    if not _HEX16.match(machine or "") or not _HEX16.match(account or ""):
        raise ValueError("machine and account are 16 hex characters (machine_key, account_key)")
    if not _TURN.match(turn or "") or not _MODE.match(mode or ""):
        raise ValueError("a turn id of 8 to 48 characters [A-Za-z0-9_-] and a mode word are required")
    now = time.time() if now is None else now
    ttl = max(60, min(int(ttl_s), MAX_TTL))
    payload = _b64(json.dumps({"m": machine, "a": account, "t": turn, "k": mode, "e": int(now) + ttl, "i": int(now)},
                              separators=(",", ":")).encode())  # fmt: skip
    return f"{PREFIX}.{payload}.{_sig(key, payload)}"


def verify(key: bytes, token: str, *, now: float | None = None) -> Claims:
    """The claims of a valid token, else Refused(401, bad_token | bad_signature | expired | too_long)."""
    m = _TOKEN.match(str(token or ""))
    if not m:
        raise Refused(401, "bad_token")
    payload, sig = m.group(1), m.group(2)
    if not hmac.compare_digest(_sig(key, payload), sig):
        raise Refused(401, "bad_signature")
    try:
        c = json.loads(_unb64(payload))
        claims = Claims(str(c["m"]), str(c["a"]), str(c["t"]), str(c["k"]), int(c["e"]), int(c["i"]))
    except (ValueError, KeyError, TypeError):
        raise Refused(401, "bad_token") from None
    now = time.time() if now is None else now
    if claims.exp <= now:
        raise Refused(401, "expired")
    if claims.exp - claims.issued > MAX_TTL or claims.issued > now + SKEW:
        raise Refused(401, "too_long")
    return claims


def bearer(header: str | None) -> str:
    h = str(header or "")
    return h[7:].strip() if h[:7].lower() == "bearer " else ""


# ------------------------------------------------------------------ counters (shared store)


class MemoryCounters:
    """The quota store's contract in one process (INCRBY, EXPIREAT, GET): tests and a local server."""

    def __init__(self, clock=time.time):
        from birds.web.quota import MemoryStore

        self.store = MemoryStore(now=clock)

    def pipeline(self, commands: list[list]) -> list:
        return self.store.pipeline(commands)


class CounterStore(Protocol):
    def pipeline(self, commands: list[list]) -> list: ...


@dataclass(frozen=True)
class Hold:
    """Keep the original store, including when a local fallback outlives an outage."""

    keys: tuple[str, ...]
    store: CounterStore = field(repr=False)


class Counters:
    """The relay's counters over a quota store (``pipeline([[cmd, key, …], …]) -> results``). A store that fails
    lets the request through on the in-process counters (never a refusal for a failed store), and says so in the
    log (``store: false``)."""

    def __init__(self, store, *, clock=time.time):
        self.store = store
        self.local = MemoryCounters(clock)
        self.clock = clock
        self.failed = 0

    def _pipeline(self, commands: list[list]) -> tuple[list, CounterStore]:
        try:
            got = self.store.pipeline(commands) if self.store is not None else None
            if got is not None:
                return got, self.store
        except Exception:  # noqa: BLE001 - network, timeout, odd answer: the local counters decide
            self.failed += 1
        return self.local.pipeline(commands), self.local

    def run(self, commands: list[list]) -> list:
        return self._pipeline(commands)[0]

    @staticmethod
    def k(*parts) -> str:
        return ":".join((KEY_PREFIX, *(str(p) for p in parts)))

    @staticmethod
    def _int(v) -> int:
        try:
            return int(v or 0)
        except (TypeError, ValueError):
            return 0

    # --- revocation
    def revoke(self, *, machine: str = "", turn: str = "", until: float | None = None) -> None:
        """Refuse every token of ``machine`` and/or ``turn`` until ``until`` (default: the longest a token lives)."""
        exp = int(until or self.clock() + MAX_TTL) + 60
        cmds = []
        for kind, name in (("m", machine), ("t", turn)):
            if name:
                key = self.k("rev", kind, name)
                cmds += [["INCRBY", key, 1], ["EXPIREAT", key, exp]]
        if cmds:
            self.run(cmds)

    # --- admission: revocation, requests per minute, tokens per hour (machine) and per day (account)
    def admit(self, c: Claims, *, rpm: int, tokens_hour: int, tokens_day: int) -> None:
        now = self.clock()
        minute, hour, day = int(now // 60), int(now // 3600), time.strftime("%Y%m%d", time.gmtime(now))
        rk = self.k("rpm", c.machine, minute)
        got = self.run([["GET", self.k("rev", "m", c.machine)], ["GET", self.k("rev", "t", c.turn)],
                        ["INCRBY", rk, 1], ["EXPIREAT", rk, minute * 60 + 120],
                        ["GET", self.k("tph", c.machine, hour)], ["GET", self.k("tpd", c.account, day)]])  # fmt: skip
        if self._int(got[0]) > 0 or self._int(got[1]) > 0:
            raise Refused(401, "revoked")
        if rpm and self._int(got[2]) > rpm:
            raise Refused(429, "requests_per_minute")
        if tokens_hour and self._int(got[4]) >= tokens_hour:
            raise Refused(429, "tokens_per_hour")
        if tokens_day and self._int(got[5]) >= tokens_day:
            raise Refused(429, "tokens_per_day")

    # --- concurrency: a hold that expires by itself (a request that died never blocks for long)
    def can_retry(self, c: Claims, holds: list[tuple[str, int]]) -> bool:
        """A read-only hint while queued. A free slot still requires a successful acquire."""
        if c.exp <= self.clock():
            raise Refused(401, "expired")
        revoked_machine, revoked_turn, *values = self.run([
            ["GET", self.k("rev", "m", c.machine)], ["GET", self.k("rev", "t", c.turn)],
            *[["GET", key] for key, _ in holds],
        ])
        if self._int(revoked_machine) or self._int(revoked_turn):
            raise Refused(401, "revoked")
        return all(not limit or self._int(v) < limit for (_, limit), v in zip(holds, values, strict=True))

    def _held(self, hold: Hold, commands: list[list]) -> list | None:
        try:
            return hold.store.pipeline(commands)
        except Exception:  # noqa: BLE001 - never undo someone else's hold on a different store
            self.failed += 1
            return None

    def acquire(self, holds: list[tuple[str, int]]) -> Hold | None:
        # Always reserve in machine / global order. Each INCRBY returns its own
        # position even on stores where the pipeline is not a transaction.
        active = [(key, limit) for key, limit in holds if limit > 0]
        keys = tuple(key for key, _ in active)
        if not keys:
            return Hold((), self.local)
        got, store = self._pipeline([["INCRBY", key, 1] for key in keys])
        hold = Hold(keys, store)
        values = [self._int(v) for v in got]
        if all(1 <= v <= limit for (_, limit), v in zip(active, values, strict=True)):
            confirmed = self.refresh(hold)
            if confirmed is None:  # safe to repeat an expiry, never repeat an increment
                confirmed = self.refresh(hold)
            if confirmed is not None and all(self._int(v) == 1 for v in confirmed):
                return hold
            # A hold can expire between the two calls. Only release live keys.
            live = keys if confirmed is None else tuple(
                k for k, v in zip(keys, confirmed, strict=True) if self._int(v) == 1
            )
            self.release(Hold(live, store))
            return None
        # Undo *all* reservations. A refusal must not keep an abandoned hold
        # alive. Only a key that started at zero needs a garbage-collection TTL.
        undo = [["INCRBY", key, -1] for key in keys]
        expires = int(self.clock()) + BUSY_TTL
        undo.extend(["EXPIREAT", key, expires] for key, v in zip(keys, values, strict=True) if v == 1)
        self._held(hold, undo)
        return None

    def refresh(self, hold: Hold) -> list | None:
        if not hold.keys:
            return []
        expires = int(self.clock()) + BUSY_TTL
        return self._held(hold, [["EXPIREAT", key, expires] for key in hold.keys])

    def release(self, hold: Hold) -> None:
        if not hold.keys:
            return
        got = self._held(hold, [["INCRBY", key, -1] for key in hold.keys])
        if got is None:
            return
        # Two expired requests can release concurrently. Undo just our own
        # decrement, never another request's correction.
        fix = []
        for key, v in zip(hold.keys, got, strict=True):
            if self._int(v) < 0:
                fix.extend([["INCRBY", key, 1], ["EXPIREAT", key, int(self.clock()) + BUSY_TTL]])
        if fix:
            self._held(hold, fix)

    # --- usage of a turn (read by the driver at the turn's end) and the quotas' totals
    def record(self, c: Claims, usage: dict) -> None:
        now = self.clock()
        hour, day = int(now // 3600), time.strftime("%Y%m%d", time.gmtime(now))
        total = int(usage.get("prompt", 0)) + int(usage.get("completion", 0))
        u = lambda f: self.k("u", c.turn, f)  # noqa: E731
        cmds = []
        for f in ("prompt", "cached", "completion", "requests", "ms", "prompt_ms", "predicted_ms"):
            if int(usage.get(f, 0) or 0):
                cmds += [["INCRBY", u(f), int(usage[f])], ["EXPIREAT", u(f), int(now) + 6 * 3600]]
        if total:
            th, td = self.k("tph", c.machine, hour), self.k("tpd", c.account, day)
            cmds += [["INCRBY", th, total], ["EXPIREAT", th, (hour + 2) * 3600],
                     ["INCRBY", td, total], ["EXPIREAT", td, int(now) + 2 * 86400]]  # fmt: skip
        for i in range(0, len(cmds), 30):
            self.run(cmds[i : i + 30])

    def usage(self, turn: str) -> dict:
        """{prompt, cached, completion, requests, ms, prompt_ms, predicted_ms} of one turn (tokens and ms)."""
        fields = ("prompt", "cached", "completion", "requests", "ms", "prompt_ms", "predicted_ms")
        got = self.run([["GET", self.k("u", turn, f)] for f in fields])
        return {f: self._int(v) for f, v in zip(fields, got, strict=False)}


# ------------------------------------------------------------------ the request


@dataclass
class Config:
    """The relay's settings (``from_env``). ``upstream``: the model endpoint (birds.harness.models.Endpoint); the
    key in it never leaves this process."""

    key: bytes = field(repr=False)
    upstream: object = field(default=None, repr=False)
    alias: str = ALIAS
    max_tokens: int = 8192
    rpm: int = 30
    tokens_hour: int = 1_500_000
    tokens_day: int = 10_000_000
    per_machine: int = 1
    slots: int = 1
    slot_wait_s: float = 90.0
    thinking: str = "off"
    read_timeout_s: float = 280.0
    sampling: dict = field(default_factory=lambda: dict(CODE_SAMPLING))
    profile: str = "bird-35b-fast"  # Bird registry id, independent of the model server's alias


def _env_int(env, name: str, default: int, lo: int, hi: int) -> int:
    try:
        return max(lo, min(hi, int(str(env.get(name) or default).strip())))
    except ValueError:
        return default


def deployment(env):
    """Resolve the same profile and endpoint for Qwen Code, health and the relay."""
    from birds.harness import models

    requested = str(env.get("BIRD_ENGINE_PROFILE") or "").strip().lower()
    for key in ("bird-35b-fast", "bird-35b"):
        if not requested or requested == key:
            ep = models.endpoint(models.spec(key), env)
            if ep is not None:
                return key, ep
    return "", None


def endpoint(env):
    return deployment(env)[1]


def context_limit(env, served: int | None) -> int | None:
    """The Atelier override can lower the model's limit, never raise it."""
    cap = str(env.get("BIRD_ENGINE_CONTEXT") or "").strip()
    if cap.isdecimal() and int(cap) >= 1024:
        return min(served, int(cap)) if served else int(cap)
    return served


def output_limit(env, window: int | None) -> int:
    """Share the same response reserve between launcher and relay, including small endpoints."""
    requested = _env_int(env, "BIRD_ENGINE_MAX_OUTPUT", 8192, 256, 65536)
    return max(1, min(requested, window // 5)) if window else requested


def config_from(env, secret: bytes, upstream=None) -> Config:
    """The relay's settings from the environment (names in docs/ENGINE.md « Variables »)."""
    profile, configured = deployment(env)
    if upstream is None:
        upstream = configured
    elif upstream != configured:
        profile = "bird-35b" if getattr(upstream, "model", "") == "bird-35b" else "bird-35b-fast"
    thinking = str(env.get("BIRD_ENGINE_THINKING") or "off").strip().lower()
    window = context_limit(env, getattr(upstream, "context", None))
    return Config(key=relay_key(secret), upstream=upstream, profile=profile, max_tokens=output_limit(env, window),
                  rpm=_env_int(env, "BIRD_ENGINE_RPM", 30, 1, 600),
                  tokens_hour=_env_int(env, "BIRD_ENGINE_TOKENS_HOUR", 1_500_000, 10_000, 100_000_000),
                  tokens_day=_env_int(env, "BIRD_ENGINE_TOKENS_DAY", 10_000_000, 10_000, 1_000_000_000),
                  per_machine=_env_int(env, "BIRD_ENGINE_PER_MACHINE", 1, 1, 8),
                  slots=_env_int(env, "BIRD_ENGINE_SLOTS", 1, 0, 64),
                  slot_wait_s=float(_env_int(env, "BIRD_ENGINE_SLOT_WAIT_S", 90, 0, 200)),
                  thinking=thinking if thinking in THINKING else "off")  # fmt: skip


def shape(req: dict, cfg: Config, served_model: str, *, mode: str = "") -> tuple[dict, dict]:
    """The request sent to the model server, and what the log may say of it (names and numbers only)."""
    from birds.workshop.readcycles import advise

    msgs, cycle = advise(req.get("messages") or [])
    tools = req.get("tools") or []
    if mode == "atelier" and not cycle and req.get("tool_choice") in (None, "auto"):
        from . import preview_hint

        msgs = preview_hint.advise(msgs, tools)
    asked = req.get("max_tokens") or req.get("max_completion_tokens")
    meta = {"stream": bool(req.get("stream")), "n_msgs": len(msgs), "n_tools": len(tools),
            "roles": "".join(str((m or {}).get("role") or "?")[:1] for m in msgs if isinstance(m, dict))[-40:],
            "msgs_chars": len(json.dumps(msgs)), "tools_chars": len(json.dumps(tools)),
            "asked_max_tokens": asked if isinstance(asked, int) else None}  # fmt: skip
    out = {k: v for k, v in req.items() if k not in ("max_completion_tokens", "user", "store", "metadata")}
    if msgs is not req.get("messages"):
        out["messages"] = msgs
    if cycle:
        meta["read_cycle"] = cycle
    out["model"] = served_model
    out["max_tokens"] = min(int(asked), cfg.max_tokens) if isinstance(asked, int) and asked > 0 else cfg.max_tokens
    if out.get("stream"):
        out["stream_options"] = {"include_usage": True}
    if cfg.thinking != "client":
        for k in THINKING_KEYS:
            out.pop(k, None)
        kw = dict(out.get("chat_template_kwargs") or {}) if isinstance(out.get("chat_template_kwargs"), dict) else {}
        kw.update({"enable_thinking": False, "reasoning_effort": "off"} if cfg.thinking == "off"
                  else {"enable_thinking": True, "reasoning_effort": cfg.thinking})  # fmt: skip
        out["chat_template_kwargs"] = kw
    if "temperature" not in req:
        out.update(cfg.sampling)
        meta["sampling"] = "relay"
    meta["max_tokens"] = out["max_tokens"]
    return out, meta


def usage_of(chunk: dict) -> dict:
    """Tokens and times from an answer or the last chunk of a stream (OpenAI usage, llama.cpp timings)."""
    u = chunk.get("usage") if isinstance(chunk.get("usage"), dict) else {}
    t = chunk.get("timings") if isinstance(chunk.get("timings"), dict) else {}
    ptd = u.get("prompt_tokens_details") if isinstance(u.get("prompt_tokens_details"), dict) else {}
    cached = ptd.get("cached_tokens") if ptd.get("cached_tokens") is not None else t.get("cache_n")
    out = {"prompt": u.get("prompt_tokens"), "completion": u.get("completion_tokens"), "cached": cached,
           "prompt_ms": t.get("prompt_ms"), "predicted_ms": t.get("predicted_ms")}  # fmt: skip
    return {k: int(round(v)) for k, v in out.items() if isinstance(v, int | float) and not isinstance(v, bool) and v >= 0}


# ------------------------------------------------------------------ the upstream


@dataclass
class Upstream:
    """One answer of the model server: ``status``, and either ``body`` (a whole JSON answer) or ``lines`` (the SSE
    lines of a stream, bytes, ``b""`` at the end). ``close`` frees the connection."""

    status: int
    body: bytes = b""
    lines: Iterator[bytes] | None = None
    close: Callable[[], None] = lambda: None
    retry_after: str | None = None


def _retry_after(value: str | None, now: float) -> int | None:
    """Turn Retry-After (seconds or HTTP date) into safe, non-negative whole seconds."""
    if not value or len(value) > 80:
        return None
    value = value.strip()
    if re.fullmatch(r"[0-9]{1,9}", value):
        return int(value)
    if not re.fullmatch(r"[A-Za-z]{3}, \d{2} [A-Za-z]{3} \d{4} \d\d:\d\d:\d\d GMT", value):
        return None
    try:
        return max(0, math.ceil(parsedate_to_datetime(value).timestamp() - now))
    except (ValueError, OverflowError, OSError):
        return None


def _before_tools(messages: list) -> bool:
    """Allow tool declarations, never a tool call, result or opaque continuation."""
    for msg in messages:
        if not isinstance(msg, dict) or msg.get("role") not in ("system", "developer", "user", "assistant"):
            return False
        if msg.get("tool_calls") or msg.get("function_call") or msg.get("tool_call_id"):
            return False
        content = msg.get("content")
        if isinstance(content, list):
            if not all(isinstance(part, dict) and part.get("type") in ("text", "image_url") for part in content):
                return False
        elif not isinstance(content, str):
            return False
    return True


class _HTTPUpstream:
    """One lazy, thread-safe connection pool for this relay's fixed endpoint only."""

    def __init__(self, endpoint, read_timeout_s: float, client):
        self._url = str(endpoint.base_url).rstrip("/") + "/chat/completions"
        self._headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
        if getattr(endpoint, "api_key", None):
            self._headers["Authorization"] = "Bearer " + endpoint.api_key
        self._timeout = read_timeout_s
        self._client = client
        self._owned = client is None
        self._lock = threading.Lock()

    def _http(self):
        with self._lock:
            if self._client is None:
                from http.cookiejar import CookieJar, DefaultCookiePolicy

                import httpx

                # Never store provider cookies across machines or accounts. Clearing a shared jar
                # after each request would leave a race between concurrent generations.
                jar = CookieJar(policy=DefaultCookiePolicy(allowed_domains=()))
                self._client = httpx.Client(
                    cookies=jar, follow_redirects=False,
                    timeout=httpx.Timeout(self._timeout, connect=10.0, pool=10.0),
                    limits=httpx.Limits(max_connections=100, max_keepalive_connections=8, keepalive_expiry=30.0),
                )
            return self._client

    def close(self) -> None:
        """Release only connections we own, after the application's requests have drained."""
        with self._lock:
            if self._owned and self._client is not None:
                self._client.close()
                self._client = None

    def __call__(self, body: dict) -> Upstream:
        import httpx

        http = self._http()
        try:
            req = http.build_request("POST", self._url, json=body, headers=self._headers)
            req.headers.pop("cookie", None)  # even if a caller supplied a client with its own cookies
            r = http.send(req, stream=True, follow_redirects=False)
        except httpx.HTTPError as e:
            raise Refused(502, "upstream_unreachable") from e

        if r.status_code != 200 or not body.get("stream"):
            try:
                return Upstream(r.status_code, body=r.read(), retry_after=r.headers.get("retry-after"))
            except httpx.HTTPError as e:
                raise Refused(502, "upstream_unreachable") from e
            finally:
                r.close()

        def lines():
            # SSE separates events with a blank line, and b"" is this iterator's END: a blank line is skipped here
            # (the relay writes the separator back after each line), else the stream stopped after its first event
            try:
                for ln in r.iter_lines():
                    if ln:
                        yield ln.encode() if isinstance(ln, str) else ln
            except httpx.HTTPError:
                pass  # the relay reports upstream_incomplete if no finish marker arrived
            finally:
                r.close()
            yield b""

        return Upstream(200, lines=lines(), close=r.close)


def http_upstream(endpoint, *, read_timeout_s: float = 280.0, client=None) -> _HTTPUpstream:
    """POST to one model endpoint. Close the returned callable on shutdown. Injected clients stay caller-owned."""
    return _HTTPUpstream(endpoint, read_timeout_s, client)


# ------------------------------------------------------------------ the relay


@dataclass
class Reply:
    """What the web route sends back: a JSON ``body`` with ``status``, or a ``stream`` of SSE bytes (status 200)."""

    status: int
    body: dict | None = None
    stream: Iterator[bytes] | None = None


def _upstream_error(status: int, ans: dict, rec: dict) -> Reply:
    """Keep useful OpenAI errors (notably context overflow), never a provider's authentication details."""
    rec["upstream_status"] = status
    err = ans.get("error") if isinstance(ans, dict) else None
    if status in (401, 403):
        raise Refused(502, "upstream_auth")
    if status == 429:
        # A provider throttle is not the account's own hourly or daily quota.
        raise Refused(429, "busy", retry_after=rec.get("retry_after"))
    if 400 <= status < 600 and isinstance(err, dict) and err.get("message"):
        rec.update(status=status, refused="upstream_error")
        return Reply(status, {"error": err})
    raise Refused(status if 400 <= status < 600 else 502, "upstream_error")


def _invalid_constant(_: str):
    # json.loads defaults to accepting NaN and Infinity, which the CLI's JSON.parse rejects.
    raise ValueError


@dataclass
class _ToolFragments:
    """Validate the assembled OpenAI function call, never individual JSON fragments."""

    named: bool = False
    arguments: list[str] = field(default_factory=list)

    def add(self, call: dict) -> None:
        fn = call.get("function")
        if call.get("type") not in (None, "function") or (fn is not None and not isinstance(fn, dict)):
            raise Refused(502, "upstream_incomplete")
        if not fn:
            return  # id-only start, or a provider's empty continuation
        name, args = fn.get("name"), fn.get("arguments")
        if name is not None:
            if not isinstance(name, str):
                raise Refused(502, "upstream_incomplete")
            self.named |= bool(name.strip())
        if args is not None:
            if not isinstance(args, str):
                raise Refused(502, "upstream_incomplete")
            self.arguments.append(args)

    def validate(self, reason) -> None:
        # Some compatible servers use stop even with tool calls. A token limit
        # cannot certify the entire batch, even when its first call looks valid.
        if not self.named or reason not in ("tool_calls", "stop"):
            raise Refused(502, "upstream_incomplete")
        try:
            args = json.loads("".join(self.arguments), parse_constant=_invalid_constant)
        except (ValueError, RecursionError):
            raise Refused(502, "upstream_incomplete") from None
        if not isinstance(args, dict):
            raise Refused(502, "upstream_incomplete")


class Relay:
    def __init__(self, cfg: Config, counters: Counters, *, upstream=None, log=None, clock=time.time,
                 monotonic=time.monotonic, sleep=time.sleep):  # fmt: skip
        self.cfg, self.counters = cfg, counters
        ep = cfg.upstream
        self.served = str(getattr(ep, "model", "") or "bird-35b-fast")
        self._owned_upstream = (
            http_upstream(ep, read_timeout_s=cfg.read_timeout_s) if ep is not None and upstream is None else None
        )
        self.upstream = upstream if upstream is not None else self._owned_upstream
        self._log = log or (lambda line: print(line, flush=True))
        self.clock, self.monotonic, self.sleep = clock, monotonic, sleep

    def close(self) -> None:
        if self._owned_upstream is not None:
            self._owned_upstream.close()

    def __repr__(self) -> str:  # never the endpoint, never a key
        return f"<engine relay alias={self.cfg.alias} slots={self.cfg.slots}>"

    def log(self, **kw) -> None:
        kw = {"event": "engine_relay", **kw}
        kw["store"] = self.counters.failed == 0
        self._log(json.dumps(kw, separators=(",", ":"), sort_keys=True, default=str))

    def health(self) -> dict:
        return {"ok": True, "upstream": self.upstream is not None, "model": self.cfg.alias}

    def claims(self, authorization: str | None) -> Claims:
        return verify(self.cfg.key, bearer(authorization), now=self.clock())

    def models(self, authorization: str | None) -> Reply:
        try:
            self.claims(authorization)
        except Refused as e:
            return Reply(e.status, e.body())
        return Reply(200, {"object": "list", "data": [{"id": self.cfg.alias, "object": "model", "owned_by": "bird"}]})

    def complete(self, authorization: str | None, raw: bytes) -> Reply:
        t0 = self.monotonic()
        rec: dict = {}
        try:
            c = self.claims(authorization)
            rec.update(m=c.machine, t=c.turn, k=c.mode)
            if self.upstream is None:
                raise Refused(503, "upstream_not_configured")
            if not 0 < len(raw or b"") <= MAX_BODY:
                raise Refused(413, "request_too_large")
            try:
                req = json.loads(raw)
            except ValueError:
                raise Refused(400, "bad_request") from None
            if not isinstance(req, dict) or not isinstance(req.get("messages"), list) or not req["messages"]:
                raise Refused(400, "bad_request")
            admission = self.monotonic()
            self.counters.admit(c, rpm=self.cfg.rpm, tokens_hour=self.cfg.tokens_hour, tokens_day=self.cfg.tokens_day)
            rec.update(admit_ms=round((self.monotonic() - admission) * 1000), slot_retries=0)
            out, meta = shape(req, self.cfg, self.served, mode=c.mode)
            rec.update(meta)
        except Refused as e:
            self.log(status=e.status, refused=e.code, ms=int((self.monotonic() - t0) * 1000), **rec)
            return Reply(e.status, e.body())
        if out.get("stream"):
            return Reply(200, stream=self._stream(c, out, rec, t0))
        return self._whole(c, out, rec, t0)

    # --- concurrency holds: one generation per machine, ``slots`` in all
    def _holds(self, c: Claims) -> list[tuple[str, int]]:
        holds = [(Counters.k("busy", c.machine), self.cfg.per_machine)]
        if self.cfg.slots:
            holds.append((Counters.k("slots"), self.cfg.slots))
        return holds

    def _try_hold(self, c: Claims, *, retry: bool = False) -> Hold | None:
        holds = self._holds(c)
        if retry and not self.counters.can_retry(c, holds):
            return None
        return self.counters.acquire(holds)

    def _pause_before_retry(self, deadline: float, rec: dict) -> bool:
        # Stagger contenders. Keep short waits responsive and bound the cost of a long queue.
        remaining = deadline - self.monotonic()
        if remaining <= 0:
            return False
        low, high = ((0.55, 0.95), (1.0, 1.35), (2.0, 3.0))[min(2, rec["slot_retries"])]
        self.sleep(min(remaining, random.uniform(low, high)))
        rec["slot_retries"] += 1
        return True

    def _release(self, hold: Hold) -> None:
        try:
            self.counters.release(hold)
        except Exception:  # noqa: BLE001 - a hold expires by itself
            pass

    def _infer(self, c: Claims, out: dict, rec: dict, deadline: float, *, sent: bool = False) -> Upstream:
        """One short retry of an explicitly throttled *first* inference, within the same admission and slot.

        A stream event, a transport error or a tool continuation is never replayed. A longer server delay
        is returned to the caller, never shortened to fit. Never pass through provider error text or headers.
        """
        up = self.upstream(out)
        if up.status != 429:
            return up
        delay = _retry_after(up.retry_after, self.clock())
        if delay is None:
            return up
        rec["retry_after"] = delay
        now = self.monotonic()
        deadline = min(deadline, now + THROTTLE_WAIT_S, now + c.exp - self.clock() - 1)
        if sent or up.lines is not None or delay >= deadline - now or not _before_tools(out["messages"]):
            return up
        if re.search(rb"quota|billing|credit|tokens_per_(?:hour|day)|requests_per_minute", up.body, re.I):
            return up

        def eligible():
            # A previous completion in this turn may already have triggered a tool even if context was pruned.
            stamp = self.clock()
            keys = [(Counters.k("u", c.turn, "requests"), 1),
                    (Counters.k("tph", c.machine, int(stamp // 3600)), self.cfg.tokens_hour),
                    (Counters.k("tpd", c.account, time.strftime("%Y%m%d", time.gmtime(stamp))), self.cfg.tokens_day)]
            # A local fallback cannot prove that a shared quota or turn is still unused.
            failed = self.counters.failed
            return self.counters.can_retry(c, keys) and self.counters.failed == failed

        if not eligible():
            return up
        budget = deadline - self.monotonic()
        if delay >= budget:
            return up
        pause = min(budget, max(0.1, delay) * random.uniform(1.01, 1.20))
        self.sleep(pause)
        if not eligible() or self.monotonic() > deadline:
            return up
        up.close()
        rec.pop("retry_after")
        rec.update(upstream_retries=1, retry_wait_ms=round(pause * 1000))
        up = self.upstream(out)
        if up.status == 429 and (hint := _retry_after(up.retry_after, self.clock())) is not None:
            rec["retry_after"] = hint
        return up

    def _whole(self, c: Claims, out: dict, rec: dict, t0: float) -> Reply:
        deadline = self.monotonic() + self.cfg.slot_wait_s
        held = self._try_hold(c)
        try:
            while held is None and self._pause_before_retry(deadline, rec):
                held = self._try_hold(c, retry=True)
        except Refused as e:
            rec["waited_ms"] = int((self.monotonic() - t0) * 1000)
            self.log(status=e.status, refused=e.code, **rec)
            return Reply(e.status, e.body())
        rec["waited_ms"] = int((self.monotonic() - t0) * 1000)
        if held is None:
            self.log(status=429, refused="busy", **rec)
            return Reply(429, Refused(429, "busy").body())
        usage: dict = {}
        try:
            up = self._infer(c, out, rec, min(deadline, t0 + self.cfg.read_timeout_s))
            try:
                ans = json.loads(up.body or b"{}")
            except ValueError:
                ans = {}
            if up.status != 200 or not isinstance(ans, dict) or ans.get("error"):
                return _upstream_error(up.status, ans, rec)
            choices = ans.get("choices")
            ch = choices[0] if isinstance(choices, list) and choices else None
            if not isinstance(ch, dict) or not isinstance(ch.get("message"), dict):
                raise Refused(502, "upstream_incomplete")
            usage = usage_of(ans)
            for choice in choices:
                if not isinstance(choice, dict) or not isinstance(choice.get("message"), dict):
                    raise Refused(502, "upstream_incomplete")
                calls = choice["message"].get("tool_calls")
                reason = choice.get("finish_reason")
                if calls is None and reason != "tool_calls":
                    continue
                if not isinstance(calls, list) or (not calls and reason == "tool_calls"):
                    raise Refused(502, "upstream_incomplete")
                for call in calls:
                    if not isinstance(call, dict):
                        raise Refused(502, "upstream_incomplete")
                    fragments = _ToolFragments()
                    fragments.add(call)
                    fragments.validate(reason)
            ans.pop("timings", None)
            ans["model"] = self.cfg.alias
            rec.update(finish=ch.get("finish_reason"), n_tool_calls=len(ch["message"].get("tool_calls") or []))
            return Reply(200, ans)
        except Refused as e:
            rec.update(status=e.status, refused=e.code)
            return Reply(e.status, e.body())
        finally:
            self._release(held)
            self._account(c, usage, t0, rec)

    def _account(self, c: Claims, usage: dict, t0: float, rec: dict) -> None:
        ms = int((self.monotonic() - t0) * 1000)
        try:
            self.counters.record(c, {**usage, "requests": 1, "ms": ms})
        except Exception:  # noqa: BLE001 - the answer is sent whatever the count did
            pass
        status = rec.pop("status", 200)
        self.log(status=status, ms=ms, **{f"{k}_tokens" if k in ("prompt", "completion", "cached") else k: v
                                          for k, v in usage.items()}, **rec)  # fmt: skip

    def _stream(self, c: Claims, out: dict, rec: dict, t0: float) -> Iterator[bytes]:
        """The SSE answer: keep-alive comments while waiting for a slot and during the prefill, the model server's
        text passed through as it comes, a complete tool batch or an error after headers were sent."""
        held: Hold | None = None
        usage: dict = {}
        up = None
        keepalives = 0
        stopped = threading.Event()
        # A proxy can keep the socket alive indefinitely with comments. Bound the
        # entire stream, including queueing, and never release an unfinished tool batch.
        end = t0 + self.cfg.read_timeout_s

        def remaining():
            ttl = c.exp - self.clock()
            if ttl <= 0:
                raise Refused(401, "expired")
            left = min(ttl, end - self.monotonic())
            if left <= 0:
                raise Refused(504, "timeout")
            return left

        try:
            remaining()
            deadline = min(end, self.monotonic() + self.cfg.slot_wait_s)
            held = self._try_hold(c)
            last = self.monotonic()
            while held is None and self._pause_before_retry(deadline, rec):
                if self.monotonic() - last >= KEEPALIVE_S:
                    keepalives += 1
                    last = self.monotonic()
                    yield b": keep-alive\n\n"
                remaining()
                held = self._try_hold(c, retry=True)
            rec["waited_ms"] = int((self.monotonic() - t0) * 1000)
            if held is None:
                rec["status"] = 429
                rec["refused"] = "busy"
                yield _sse_error(Refused(429, "busy"))
                return
            remaining()
            up = self._infer(c, out, rec, deadline, sent=bool(keepalives))
            remaining()
            if up.status != 200 or up.lines is None:
                try:
                    ans = json.loads(up.body or b"{}")
                except ValueError:
                    ans = {}
                error = _upstream_error(up.status, ans, rec)
                yield b"data: " + json.dumps(error.body).encode() + b"\n\n"
                return
            q: queue.Queue = queue.Queue(maxsize=8192)

            def enqueue(ln):
                while not stopped.is_set():
                    try:
                        q.put(ln, timeout=0.25)
                        return True
                    except queue.Full:
                        continue
                return False

            def pump(lines=up.lines):
                try:
                    for ln in lines:
                        if not enqueue(ln) or not ln:
                            return
                except Exception:  # noqa: BLE001 - a premature end becomes upstream_incomplete below
                    pass
                enqueue(b"")

            threading.Thread(target=pump, daemon=True).start()
            first = None
            finish, finishes = None, {}
            tools: dict[tuple[int, int], _ToolFragments] = {}
            buffered, size = [], 0
            last_sent = self.monotonic()
            while True:
                try:
                    ln = q.get(timeout=min(KEEPALIVE_S, remaining()))
                except queue.Empty:
                    remaining()
                    keepalives += 1
                    self.counters.refresh(held)
                    last_sent = self.monotonic()
                    yield b": keep-alive\n\n"
                    continue
                remaining()
                if not ln:
                    break
                s = ln.strip()
                if s.startswith(b"data:"):
                    if s[5:].strip() == b"[DONE]":
                        break
                    try:
                        j = json.loads(s[5:])
                    except ValueError:
                        raise Refused(502, "upstream_incomplete") from None
                    error = j.get("error") if isinstance(j, dict) else None
                    if isinstance(error, dict) and (str(error.get("code")) == "429" or error.get("type") == "rate_limit_error"):
                        rec["upstream_status"] = 429
                        raise Refused(429, "busy")
                    if not isinstance(j, dict) or error:
                        raise Refused(502, "upstream_error")
                    if j.get("usage") or j.get("timings"):
                        usage.update(usage_of(j))
                    if "model" in j or "timings" in j:
                        j["model"] = self.cfg.alias
                        j.pop("timings", None)
                        ln = b"data: " + json.dumps(j, separators=(",", ":")).encode()
                    if not isinstance(j.get("choices") or [], list):
                        raise Refused(502, "upstream_incomplete")
                    for ch in j.get("choices") or []:
                        if not isinstance(ch, dict) or not isinstance(ch.get("delta") or {}, dict):
                            raise Refused(502, "upstream_incomplete")
                        d = ch.get("delta") or {}
                        # vLLM may emit reasoning long before any text or tool. Only log timings.
                        if first is None and (d.get("content") or d.get("reasoning_content")
                                              or d.get("reasoning") or d.get("tool_calls")):
                            first = self.monotonic()
                        if "first_content_ms" not in rec and d.get("content"):
                            rec["first_content_ms"] = int((self.monotonic() - t0) * 1000)
                        if "first_tool_ms" not in rec and d.get("tool_calls"):
                            rec["first_tool_ms"] = int((self.monotonic() - t0) * 1000)
                        if not isinstance(d.get("tool_calls") or [], list):
                            raise Refused(502, "upstream_incomplete")
                        choice = ch.get("index", 0)
                        if type(choice) is not int or choice < 0:
                            raise Refused(502, "upstream_incomplete")
                        for tc in d.get("tool_calls") or []:
                            if (not isinstance(tc, dict) or type(tc.get("index", 0)) is not int
                                    or tc.get("index", 0) < 0 or choice in finishes):
                                raise Refused(502, "upstream_incomplete")
                            key = (choice, tc.get("index", 0))
                            if key not in tools:
                                tools[key] = _ToolFragments()
                            tools[key].add(tc)
                        if ch.get("finish_reason"):
                            finish = ch["finish_reason"]
                            if tools and choice in finishes and finish != finishes[choice]:
                                raise Refused(502, "upstream_incomplete")
                            if finish == "tool_calls" and not any(i == choice for i, _ in tools):
                                raise Refused(502, "upstream_incomplete")
                            finishes[choice] = finish
                if s and tools and s.startswith(b"data:"):
                    # Preserve ordering, usage and original deltas. A truncated parallel
                    # call must not leave the CLI free to run its complete siblings.
                    size += len(ln)
                    if size > MAX_TOOL_STREAM:
                        raise Refused(502, "upstream_incomplete")
                    buffered.append(ln)
                    if self.monotonic() - last_sent >= KEEPALIVE_S:
                        keepalives += 1
                        self.counters.refresh(held)
                        last_sent = self.monotonic()
                        yield b": keep-alive\n\n"
                elif s:
                    last_sent = self.monotonic()
                    yield ln + b"\n\n"
            # EOF and [DONE] both end the transport. Only finish_reason confirms
            # the model finished, even after text or partial tool arguments.
            if not finish:
                raise Refused(502, "upstream_incomplete")
            for (choice, _), fragments in tools.items():
                fragments.validate(finishes.get(choice))
            remaining()
            rec.update(status=200, finish=finish, n_tool_calls=len(tools),
                       ttft_ms=int((first - t0) * 1000) if first is not None else None)  # fmt: skip
            if tools and buffered:
                # The CLI can only start reading the call after every fragment has passed validation.
                rec["tool_ready_ms"] = int((self.monotonic() - t0) * 1000)
            for line in buffered:
                yield line + b"\n\n"
            yield b"data: [DONE]\n\n"
        except Refused as e:
            rec.update(status=e.status, refused=e.code)
            yield _sse_error(e)
        except GeneratorExit:
            rec.setdefault("status", 499)
            raise
        finally:
            stopped.set()
            if up is not None:
                try:
                    up.close()
                except Exception:  # noqa: BLE001
                    pass
            if held:
                self._release(held)
            rec["keepalives"] = keepalives
            ms = int((self.monotonic() - t0) * 1000)
            if held:
                try:
                    self.counters.record(c, {**usage, "requests": 1, "ms": ms})
                except Exception:  # noqa: BLE001
                    pass
            status = rec.pop("status", 200)
            self.log(status=status, ms=ms, prompt_tokens=usage.get("prompt"), completion_tokens=usage.get("completion"),
                     cached_tokens=usage.get("cached"), prompt_ms=usage.get("prompt_ms"),
                     predicted_ms=usage.get("predicted_ms"), **rec)  # fmt: skip


def _sse_error(e: Refused) -> bytes:
    return b"data: " + json.dumps(e.body()).encode() + b"\n\n"


def tokens_estimate(chars: int) -> int:
    """Rough tokens of ``chars`` characters (3.5 a token, conservative for French)."""
    return int(math.ceil(max(0, chars) / 3.5))
