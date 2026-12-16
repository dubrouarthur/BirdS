"""Daily usage quota for visitors without an account (docs/QUOTAS.md): an allowance in credits.

A visitor's allowance is a small number of credits a day (``Policy.credits``, micro-credits), counted as a member's
monthly credits are: the tokens of the turn at the published rate of the hosted model. A turn holds a fixed amount at
admission (the headers leave before the model answers) and is settled at its real cost once measured.

Two stages. The first is always there: the day's counter travels in a signed cookie (``bird_q``), so any serverless
instance can check and increment it without a database. The second is optional (a key-value store over HTTPS,
configured by environment variables): it counts by counter id and by a daily fingerprint of the address, so that
clearing cookies is bounded. Every doubt lets the turn through: an unreadable cookie is a new counter, a store that
fails or is slow is ignored, an unstable signing key switches the whole quota off.

Pure and testable without a server: the clock is always passed in. The same mechanics will serve the account tiers
(``Policy.tier``: "anon" here; "free" and "pro" for members, counted per person by birds/web/accounts.py).
"""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import math
import secrets
import threading
import time
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Protocol
from zoneinfo import ZoneInfo

from . import tokens

if TYPE_CHECKING:
    from .subscriptions import Limits

COOKIE = "bird_q"
VERSION = 1
TICKET_TTL = 900.0  # an adjustment ticket is posted back by the page within seconds; 15 minutes at most
ADJ_KEPT = 12  # nonces of applied tickets kept in the counter (replay guard)
DEFAULT_TZ = "Europe/Paris"
# units of one /api/chat request: (messages, agent missions). Weighting a Réflexion level or a long generation
# happens here, after its real cost is measured (a turn is already bounded by BIRD_MAX_TOKENS and BIRD_MAX_SECONDS)
COSTS = {"message": (1, 0), "agent": (1, 1), "continuation": (0, 0)}
# credits (1 credit = 1 000 000 micro-credits, as in birds/web/cloud_pricing.py)
MICRO = 1_000_000
HOLD_MICROS = 10_000  # held at admission, settled at the measured cost (kept as is when nothing was measured)
MIN_TURN_MICROS = 1_000  # the least an admitted turn that reached the model costs (0.001 credit)
LEGACY_MESSAGE_MICROS = 10_000  # one unit of the old « messages a day » setting, in credits (0.01)
MAX_TICKET_MICROS = 100 * MICRO  # a settlement beyond this is not a turn's
# the hosted model's public rates (micro-credits per million tokens: input, output, cached input) when no published
# price book can be read; the same figures as the book's first revision
DEFAULT_RATES = (360_000, 2_160_000, None)
STORE_TIMEOUT_S = 0.8
STORE_PAUSE_S = 30.0  # after a failure the store is left alone this long (no 0.8 s added to every turn)
KEY_PREFIX = "bq"


@dataclass(frozen=True)
class Policy:
    """The caps of one tier. 0 = no cap of that kind."""

    messages: int = 0
    agent: int = 0
    credits: int = 0  # micro-credits a day (a visitor without an account); the message cap is then unused
    ip_factor: int = 10  # stage 2: the cap per address is this many times the cap per browser; 0 = none
    tz: str = DEFAULT_TZ
    tier: str = "anon"
    plan: Limits | None = None  # anonymous profile read by the server, never from the browser

    @property
    def warn_at(self) -> int:
        """The page says « Encore N messages » from this many left: a fifth of the cap, 3 at least from 10 (the soft
        sign-up wall starts there), 5 at most."""
        if self.messages <= 0:
            return 0
        return min(5, max(min(3, self.messages // 3), math.ceil(self.messages * 0.2)))

    @property
    def ip_turns(self) -> int:
        """A server guard next to the credits of an address: the turns one address may start in a day, whatever
        they cost (many light turns from one network). The allowance in hundredths of a credit × ip_factor, as the
        message cap of an address was before credits; 0 = none. Never shown."""
        return self.ip_factor * -(-self.credits // LEGACY_MESSAGE_MICROS) if self.credits > 0 else 0

    @property
    def credits_warn_at(self) -> int:
        """The page says how much of the day's credits is left from here: a fifth of them, one turn's hold at least."""
        return max(HOLD_MICROS, math.ceil(self.credits * 0.2)) if self.credits > 0 else 0


def guest_credits(s) -> int:
    """The deployment's default for a visitor's daily allowance, in micro-credits: BIRD_ANON_DAILY_CREDITS when it
    is set, else the legacy BIRD_ANON_DAILY_MESSAGES at 0.01 credit each. 0 = no cap. The administration's visitor
    profile, once saved, wins over both (``plan_credits``)."""
    explicit = getattr(s, "anon_daily_credits", None)
    if explicit is not None:
        return max(0, int(explicit))
    return max(0, int(s.anon_daily_messages)) * LEGACY_MESSAGE_MICROS


def guest_cents(s) -> int:
    """The same default in hundredths of a credit, the unit the visitor profile is stored in (rounded up: a small
    allowance never becomes « no cap »)."""
    return -(-guest_credits(s) // LEGACY_MESSAGE_MICROS)


def plan_credits(s, cents: int) -> int:
    """A visitor's daily allowance from the visitor profile (hundredths of a credit; a profile saved when the unit
    was a message reads the same, 0.01 credit each). A profile still at the deployment's default keeps the
    environment's exact value."""
    cents = max(0, int(cents))
    return guest_credits(s) if cents == guest_cents(s) else cents * LEGACY_MESSAGE_MICROS


def settlement(held: int, spent: int | None) -> int:
    """What settles a visitor's hold, in micro-credits (to add to the day): the measured cost minus the hold, with a
    floor per admitted turn. A turn that measured nothing (no receipt, or no token counted: a clarification question,
    a fixed answer) keeps its hold as its cost: an admitted turn is never free."""
    if not spent:
        return 0
    return max(MIN_TURN_MICROS, spent) - held


def turn_micros(counts: dict, rates=DEFAULT_RATES) -> int | None:
    """The measured cost of a turn in micro-credits, as bird_cloud_usage charges a member: prompt, cached and
    completion tokens at their rate per million, rounded up. None when nothing was measured."""
    tin, tout = counts.get("prompt_tokens"), counts.get("completion_tokens")
    if type(tin) is not int or type(tout) is not int or tin < 0 or tout < 0:
        return None
    rate_in, rate_out, rate_cached = rates
    cached = counts.get("cached_tokens")
    cached = cached if type(cached) is int and 0 <= cached <= tin else 0
    pico = (tin - cached) * rate_in + cached * (rate_cached or rate_in) + tout * rate_out
    return min(MAX_TICKET_MICROS, -(-pico // MICRO))


def policy_from(s) -> Policy | None:
    """The policy for visitors without an account on this deployment, or None when no quota applies: both caps at
    0, or a signing key that is not stable (each instance would reject the others' counters at random)."""
    credits = guest_credits(s)
    if not credits or s.signing == "ephemeral":
        return None
    # credits are the only limit a visitor meets: no separate count of Mode Agent missions (BIRD_ANON_DAILY_AGENT
    # and the profile's « agent » field are kept for compatibility and no longer refuse anything)
    return Policy(credits=credits, agent=0, ip_factor=max(0, int(s.anon_ip_factor)), tz=valid_tz(s.quota_tz))


def valid_tz(name: str | None) -> str:
    try:
        ZoneInfo(name or DEFAULT_TZ)
    except (KeyError, ValueError, OSError):
        return DEFAULT_TZ
    return name or DEFAULT_TZ


def quota_key(signing_secret: bytes) -> bytes:
    """The key of counters, tickets and fingerprints: derived, never the signing secret itself."""
    return hmac.new(signing_secret, b"bird-quota-v1", hashlib.sha256).digest()


# ---------------------------------------------------------------- the day


def day_of(now: float, tz: str) -> str:
    return datetime.fromtimestamp(now, ZoneInfo(tz)).date().isoformat()


def reset_at(now: float, tz: str) -> int:
    """Epoch seconds of the next midnight in ``tz`` (a civil day: 23 or 25 hours at the clock changes)."""
    zone = ZoneInfo(tz)
    tomorrow = datetime.fromtimestamp(now, zone).date() + timedelta(days=1)
    return int(datetime(tomorrow.year, tomorrow.month, tomorrow.day, tzinfo=zone).timestamp())


def reset_in(now: float, tz: str) -> int:
    return max(1, reset_at(now, tz) - int(now))


# ---------------------------------------------------------------- the signed counter


@dataclass
class State:
    d: str  # the day, in the policy's zone
    id: str  # 80 random bits drawn with the day's counter: no link to the person, the address or another day
    m: int = 0  # messages used
    a: int = 0  # agent missions used
    c: int = 0  # micro-credits used (a visitor without an account)
    adj: list[str] = field(default_factory=list)  # nonces of the last tickets applied
    plan: Limits | None = None  # server only, never read from a cookie or an adjustment ticket
    monthly: bool = False  # verified on the server for this request, not persisted in the daily store

    def effective(self, policy: Policy) -> Policy:
        """Only the caps change. A plan does not confer any identity, role or access right."""
        if self.monthly:
            return replace(policy, messages=0, agent=0)
        if self.plan is None:
            return policy
        if policy.tier == "anon":  # a visitor's allowance is in credits (the server derived it from the profile)
            return replace(policy, messages=0, agent=0)
        return replace(policy, messages=self.plan.messages, agent=self.plan.agent)


def fresh(now: float, tz: str) -> State:
    return State(d=day_of(now, tz), id=secrets.token_urlsafe(10))


def _count(value) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) and 0 <= value < 10**9 else 0


def read(token: str | None, key: bytes, now: float, tz: str) -> State:
    """The counter a browser sent back. Absent, malformed, forged, expired or of another day: a new one, never an
    error (so a new deployment's key or a blocked cookie never refuses anyone)."""
    try:
        p = tokens.verify(token or "", key, now)
    except tokens.TokenError:
        return fresh(now, tz)
    ident = p.get("id")
    if p.get("k") != "quota" or p.get("v") != VERSION or p.get("d") != day_of(now, tz):
        return fresh(now, tz)
    if not isinstance(ident, str) or not 8 <= len(ident) <= 32:
        return fresh(now, tz)
    adj = p.get("adj") if isinstance(p.get("adj"), list) else []
    # a counter written before the credits (same day, an older deployment): its messages at their value in credits
    used = _count(p.get("c")) if "c" in p else _count(p.get("m")) * LEGACY_MESSAGE_MICROS
    return State(d=p["d"], id=ident, m=_count(p.get("m")), a=_count(p.get("a")), c=used,
                 adj=[t for t in adj if isinstance(t, str) and len(t) <= 16][-ADJ_KEPT:])  # fmt: skip


def write(state: State, key: bytes, now: float, tz: str) -> str:
    payload = {"k": "quota", "v": VERSION, "d": state.d, "id": state.id, "m": state.m, "a": state.a,
               "c": state.c, "adj": state.adj[-ADJ_KEPT:]}  # fmt: skip
    return tokens.sign(payload, key, reset_at(now, tz) - now, now)


def cookie_header(token: str, now: float, tz: str, *, secure: bool) -> str:
    """Strictly necessary, unreadable by the page, never sent with the static files or the site's pages."""
    parts = [f"{COOKIE}={token}", "HttpOnly", "SameSite=Strict", "Path=/api", f"Max-Age={reset_in(now, tz)}"]
    return "; ".join(parts + (["Secure"] if secure else []))


# ---------------------------------------------------------------- units, refusals, what the page sees


def cost(*, agent: str = "auto", plan: bool = False, continuation: bool = False) -> tuple[int, int]:
    """(messages, agent missions) of one /api/chat request. ``continuation``: the next part of a turn already
    counted (a slice of a long task, an approved or denied confirmation), whose signed state is bound to the
    conversation. A team decided in « auto » is charged when it starts (a ticket: see make_ticket)."""
    if continuation:
        return COSTS["continuation"]
    return COSTS["agent"] if agent == "on" or plan else COSTS["message"]


def hold(policy: Policy, state: State) -> int:
    """Micro-credits a visitor's request holds at admission, the next part of a Mode Agent mission like its first:
    each one calls the model and is settled at its measured cost."""
    return HOLD_MICROS if state.effective(policy).credits else 0


def refusal(policy: Policy, state: State, m: int, a: int, c: int = 0) -> str | None:
    """The scope of the cap this request would pass ("credits" | "messages" | "agent"), or None: it may run. Credits
    are refused once the day's allowance is used up: as for a member, a partial rest never refuses the last turn."""
    policy = state.effective(policy)
    if c and policy.credits and state.c >= policy.credits:
        return "credits"
    if m and policy.messages and state.m + m > policy.messages:
        return "messages"
    if a and policy.agent and state.a + a > policy.agent:
        return "agent"
    return None


def _left(limit: int, used: int, plan: Limits | None) -> dict | None:
    if not limit and plan is None:
        return None
    result = {"limit": limit, "remaining": max(0, limit - used) if limit else None}
    if plan is not None:
        result["used"] = used  # may exceed today's limit after a change of plan
    return result


def public(policy: Policy, state: State, now: float) -> dict:
    """One view of the atomic result for health, account, stream and refusals."""
    if state.monthly:
        plan = state.plan.model_dump(exclude={"messages", "agent"}) if state.plan else None
        return {"tier": policy.tier, **({"plan": plan} if plan else {})}
    policy = state.effective(policy)
    anon = policy.tier == "anon"
    credits = {"limit": policy.credits, "remaining": max(0, policy.credits - state.c),
               "warn_at": policy.credits_warn_at} if policy.credits else None  # fmt: skip
    return {
        **({"plan": state.plan.model_dump()} if state.plan else {}),
        **({"credits": credits} if anon else {}),  # a visitor's day, in micro-credits
        "messages": None if anon else _left(policy.messages, state.m, state.plan),
        "agent": None if anon else _left(policy.agent, state.a, state.plan),  # a visitor has no count of missions
        "warn_at": policy.warn_at,
        "reset_at": reset_at(now, policy.tz),
        "reset_in": reset_in(now, policy.tz),
        "tier": policy.tier,  # "anon" (no account), else the member's tier ("free", "pro")
    }


def headers(policy: Policy, state: State, now: float, scope: str = "messages") -> dict[str, str]:
    """RateLimit-Limit / -Remaining / -Reset (seconds left, like Retry-After) for the day's credits of a visitor
    (micro-credits) or the message cap of a member, or for the agent cap when it is the one that refused."""
    policy = state.effective(policy)
    limit, used = (policy.agent, state.a) if scope == "agent" else (policy.messages, state.m)
    if scope != "agent" and policy.credits:
        limit, used = policy.credits, state.c
    if not limit:
        return {}
    return {
        "RateLimit-Limit": str(limit),
        "RateLimit-Remaining": str(max(0, limit - used)),
        "RateLimit-Reset": str(reset_in(now, policy.tz)),
    }


# ---------------------------------------------------------------- adjustment tickets


def make_ticket(state: State, key: bytes, m: int, a: int, now: float, c: int = 0) -> str:
    """A signed adjustment of ``state``, issued inside the stream once its headers (and cookie) are gone: the
    refund of a turn that failed on the server (-1), the mission of a team decided in « auto » (+1), or the
    settlement of the credits held at admission (``c``, micro-credits: the measured cost minus the hold). The page
    posts it to POST /api/quota."""
    payload = {"k": "quota_adj", "id": state.id, "d": state.d, "t": secrets.token_urlsafe(4), "m": m, "a": a}
    if c:
        payload["c"] = c
    return tokens.sign(payload, key, TICKET_TTL, now)


def apply_ticket(state: State, ticket: str, key: bytes, now: float) -> bool:
    """Apply a ticket to the counter it was issued for, once. False (nothing changed) for anything else."""
    try:
        p = tokens.verify(ticket, key, now)
    except tokens.TokenError:
        return False
    m, a, nonce = p.get("m"), p.get("a"), p.get("t")
    if p.get("k") != "quota_adj" or p.get("id") != state.id or p.get("d") != state.d:
        return False
    if m not in (-1, 0, 1) or a not in (-1, 0, 1) or isinstance(m, bool) or isinstance(a, bool):
        return False
    c = p.get("c", 0)
    if type(c) is not int or abs(c) > MAX_TICKET_MICROS:
        return False
    if not isinstance(nonce, str) or not nonce or nonce in state.adj:
        return False
    state.m, state.a, state.c = max(0, state.m + m), max(0, state.a + a), max(0, state.c + c)
    state.adj = (state.adj + [nonce])[-ADJ_KEPT:]
    return True


# ---------------------------------------------------------------- the daily fingerprint of an address


def _network(ip: str) -> str:
    """What is counted for an address: an IPv4 address, or the /64 of an IPv6 one (a home router rotates the rest)."""
    try:
        addr = ipaddress.ip_address(ip.strip())
    except ValueError:
        return ip
    if addr.version == 6 and addr.ipv4_mapped is not None:
        addr = addr.ipv4_mapped
    if addr.version == 6:
        return str(ipaddress.ip_network(f"{addr}/64", strict=False).network_address)
    return str(addr)


network = _network  # the rate limiter counts the same client (birds/web/server.py RateLimiter)


def fingerprint(key: bytes, day: str, ip: str) -> str:
    """HMAC of the address under a salt that changes every day: the address is never written anywhere, cannot be
    recovered without the server's key, and two days cannot be linked."""
    salt = hmac.new(key, f"jour|{day}".encode(), hashlib.sha256).digest()
    return hmac.new(salt, _network(ip).encode("utf-8", "replace"), hashlib.sha256).hexdigest()[:16]


# ---------------------------------------------------------------- the optional shared store


class Store(Protocol):
    """A key-value store with atomic counters: a list of Redis commands in, their results out, in one call.
    Raises on any failure (the caller lets the turn through)."""

    def pipeline(self, commands: list[list]) -> list: ...


class MemoryStore:
    """The store in this process: the simulated implementation the tests run against, with the same commands and
    expiry as the real one (INCRBY, EXPIREAT, GET)."""

    def __init__(self, now=time.time):
        self.clock = now
        self.data: dict[str, tuple[int, float | None]] = {}
        self._lock = threading.Lock()

    def pipeline(self, commands: list[list]) -> list:
        out: list = []
        with self._lock:
            now = self.clock()
            for key in [k for k, (_, exp) in self.data.items() if exp is not None and exp <= now]:
                del self.data[key]
            for name, *args in commands:
                if name == "INCRBY":
                    value, exp = self.data.get(args[0], (0, None))
                    self.data[args[0]] = (value + int(args[1]), exp)
                    out.append(value + int(args[1]))
                elif name == "EXPIREAT":
                    if args[0] in self.data:
                        self.data[args[0]] = (self.data[args[0]][0], float(args[1]))
                    out.append(1 if args[0] in self.data else 0)
                elif name == "GET":
                    out.append(str(self.data[args[0]][0]) if args[0] in self.data else None)
                else:
                    raise ValueError(f"unsupported command: {name}")
        return out


class UpstashStore:
    """Upstash Redis over its REST API (the « Upstash for Redis » integration of the Vercel Marketplace):
    ``POST {url}/pipeline`` with a JSON array of commands, answered by an array of ``{"result": …}``."""

    def __init__(self, url: str, token: str, *, client=None, timeout: float = STORE_TIMEOUT_S):
        if not url.lower().startswith("https://") or not token:
            raise ValueError("the quota store needs an https URL and a token")
        self.url, self._token, self.timeout = url.rstrip("/"), token, timeout
        self._client = client

    def _http(self):
        if self._client is None:
            import httpx

            # no proxy variables, no redirects: the request carries the store's token
            self._client = httpx.Client(timeout=self.timeout, follow_redirects=False, trust_env=False)
        return self._client

    def pipeline(self, commands: list[list]) -> list:
        r = self._http().post(
            self.url + "/pipeline",
            json=commands,
            headers={"Authorization": f"Bearer {self._token}"},
            timeout=self.timeout,
        )
        if r.status_code != 200:
            raise RuntimeError(f"store answered {r.status_code}")
        rows = r.json()
        if not isinstance(rows, list) or len(rows) != len(commands):
            raise RuntimeError("unexpected store answer")
        if any(not isinstance(row, dict) or "result" not in row or "error" in row for row in rows):
            raise RuntimeError("store command failed")
        return [row["result"] for row in rows]


class SupabaseStore:
    """Bird's own Postgres (Supabase, Paris): the same commands, applied in one transaction by the SQL function
    ``public.bird_quota(cmds jsonb)`` (``POST {url}/rest/v1/rpc/bird_quota``), which only the server's secret key
    may call. The counters live in the private schema ``bird`` (row level security on, no policy): never readable
    with a publishable key."""

    def __init__(self, url: str, key: str, *, client=None, timeout: float = STORE_TIMEOUT_S):
        if not url.lower().startswith("https://") or not key:
            raise ValueError("the quota store needs an https URL and a secret key")
        self.url, self._key, self.timeout = url.rstrip("/"), key, timeout
        self._client = client

    def _http(self):
        if self._client is None:
            import httpx

            # no proxy variables, no redirects: the request carries the database's secret key
            self._client = httpx.Client(timeout=self.timeout, follow_redirects=False, trust_env=False)
        return self._client

    def pipeline(self, commands: list[list]) -> list:
        r = self._http().post(
            self.url + "/rest/v1/rpc/bird_quota",
            json={"cmds": commands},
            headers={"apikey": self._key, "Authorization": f"Bearer {self._key}"},
            timeout=self.timeout,
        )
        if r.status_code != 200:
            raise RuntimeError(f"store answered {r.status_code}")
        rows = r.json()
        if not isinstance(rows, list) or len(rows) != len(commands):
            raise RuntimeError("unexpected store answer")
        return rows


def store_from(s) -> Store | None:
    """The store the environment configures, or None (stage 1 alone): Bird's Supabase database first
    (BIRD_SUPABASE_URL + BIRD_SUPABASE_SECRET_KEY), else Upstash (KV_REST_API_* or UPSTASH_REDIS_REST_*)."""
    try:
        if getattr(s, "supabase_url", None) and getattr(s, "supabase_secret_key", None):
            return SupabaseStore(s.supabase_url, s.supabase_secret_key)
        if s.quota_store_url and s.quota_store_token:
            return UpstashStore(s.quota_store_url, s.quota_store_token)
    except ValueError:
        return None
    return None


class Shared:
    """Stage 2 over a Store: the keys, their 48-hour life, and a circuit breaker. Every method answers None when the
    store cannot be asked: the caller then decides with stage 1 alone (never a refusal for a failed store)."""

    def __init__(self, store: Store, key: bytes, *, monotonic=time.monotonic):
        self.store, self.key, self._monotonic = store, key, monotonic
        self._paused_until = -1e18

    def _run(self, commands: list[list]) -> list | None:
        if self._monotonic() < self._paused_until:
            return None
        try:
            return self.store.pipeline(commands)
        except Exception:  # noqa: BLE001 - network, timeout, odd answer: all the same to the caller
            self._paused_until = self._monotonic() + STORE_PAUSE_S
            print(json.dumps({"event": "quota_store", "ok": False}), flush=True)  # no address, id or token
            return None

    def _counters(self, state: State, ip: str, m: int, a: int, now: float, tz: str, c: int = 0) -> list[list]:
        fp, exp = fingerprint(self.key, state.d, ip), reset_at(now, tz) + 86400
        base = f"{KEY_PREFIX}:{state.d}"
        pairs = (
            (f"{base}:t:{state.id}", m),
            (f"{base}:ta:{state.id}", a),
            (f"{base}:i:{fp}", m),
            (f"{base}:ia:{fp}", a),
            # micro-credits of this counter and of the address: only when the request draws on them
            *(((f"{base}:c:{state.id}", c), (f"{base}:ic:{fp}", c)) if c else ()),
        )
        return [cmd for name, by in pairs for cmd in (["INCRBY", name, by], ["EXPIREAT", name, exp])]

    def charge(self, state: State, ip: str, m: int, a: int, now: float, tz: str, c: int = 0) -> dict[str, int] | None:
        """Count an admitted request; the totals after it: {"t", "ta"} for this counter, {"i", "ia"} for the address,
        and with credits held (``c``) {"c"} and {"ic"}, in micro-credits."""
        if not m and not a and not c:
            return None
        got = self._run(self._counters(state, ip, m, a, now, tz, c))
        if got is None:
            return None
        names = (("t", 0), ("ta", 2), ("i", 4), ("ia", 6), *((("c", 8), ("ic", 10)) if c else ()))
        try:
            counts = {name: int(got[i]) for name, i in names}
        except (TypeError, ValueError, IndexError):
            return None
        if ip.strip() in ("", "?"):  # no peer address: not one network, its cap never refuses anyone
            counts["i"] = counts["ia"] = 0
            if c:
                counts["ic"] = 0
        return counts

    def adjust(self, state: State, ip: str, m: int, a: int, now: float, tz: str, c: int = 0) -> None:
        """A refund, an agent supplement or the settlement of the credits held, applied when it happens (the page's
        ticket only updates the cookie)."""
        if m or a or c:
            self._run(self._counters(state, ip, m, a, now, tz, c))

    def relay(self, day: str, ip: str, now: float, tz: str) -> int | None:
        """One more relayed search for this address today (Bird local); the day's total."""
        name = f"{KEY_PREFIX}:{day}:r:{fingerprint(self.key, day, ip)}"
        got = self._run([["INCRBY", name, 1], ["EXPIREAT", name, reset_at(now, tz) + 86400]])
        try:
            return int(got[0]) if got is not None else None
        except (TypeError, ValueError):
            return None


def store_refusal(policy: Policy, counts: dict[str, int], m: int = 1, a: int = 1, c: int = 0) -> str | None:
    """The scope a store's totals refuse for a request of ``m`` messages, ``a`` missions and ``c`` micro-credits held
    ("credits" | "messages" | "agent" | "address"), or None. A cap the request does not draw on never refuses it (a
    refused request stays counted). Credits: refused when the allowance was used up before this request's hold."""
    held = c and policy.credits and "c" in counts
    if held and counts["c"] - c >= policy.credits:
        return "credits"
    if m and policy.messages and counts["t"] > policy.messages:
        return "messages"
    if a and policy.agent and counts["ta"] > policy.agent:
        return "agent"
    if policy.ip_factor and (
        (held and counts["ic"] - c >= policy.ip_factor * policy.credits)
        or (m and policy.messages and counts["i"] > policy.ip_factor * policy.messages)
        or (m and policy.ip_turns and counts["i"] > policy.ip_turns)
        or (a and policy.agent and counts["ia"] > policy.ip_factor * policy.agent)
    ):
        return "address"
    return None


def realign(state: State, counts: dict[str, int]) -> None:
    """The store's count for this counter wins when it is higher (two tabs at once, an older cookie played again)."""
    state.m, state.a = max(state.m, counts["t"]), max(state.a, counts["ta"])
    state.c = max(state.c, counts.get("c", 0))


class DailyCounter:
    """A per-day counter in this process (the relay's daily cap when no store is configured): best effort, bounded."""

    def __init__(self, max_keys: int = 20_000):
        self.max_keys, self.day, self.counts = max_keys, "", {}
        self._lock = threading.Lock()

    def add(self, day: str, key: str) -> int:
        with self._lock:
            if day != self.day or len(self.counts) >= self.max_keys:
                self.day, self.counts = day, {}
            self.counts[key] = self.counts.get(key, 0) + 1
            return self.counts[key]
