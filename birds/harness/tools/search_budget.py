"""Time budget, circuit breakers, result cache and counters of the web search chain (tools/search.py).

- ``Deadline``: one web_search has ``search_budget()`` seconds (9 s, ``BIRD_SEARCH_BUDGET_S``) for every engine it
  asks; each backend gets ``min(its own timeout, time left)`` and skips retries and polite waits when less than 3 s
  are left. Before: timeouts added up, 45 s with every engine timing out, ~60 s in the worst case measured.
- ``BREAKERS``: a backend (name + URL) that failed hard twice in a row (timeout, connection, 5xx, 403/429, quota)
  is skipped for 120 s, or for its ``Retry-After`` when longer: the next turn does not pay its timeout again.
- ``CACHE``: the final results of a query (never the conversation), keyed by a hash of (chain, normalised query,
  lang, recency, n), 20 min (3 min for ``recency=day``), 256 entries per process.
- ``STATS``: counters per backend and code, latencies, cache hits, fallbacks: compteurs only, never a query
  (/api/health/full, the daily summary of docs/SEARCH.md).

``CLOCK`` and ``REAL_PER_SECOND`` let the search bench run scaled real time (tests/support/search_sim.py).
"""

from __future__ import annotations

import hashlib
import os
import threading
import time
from collections import OrderedDict

CLOCK = time.monotonic
REAL_PER_SECOND = 1.0  # real seconds of one budget second (1 in production; the bench scales time down)
BUDGET_S = 9.0
RELAY_BUDGET_S = 10.0  # the hosted relay answers within this (Bird local's client waits 15 s)
SHORT_S = 3.0  # with less than this left, no retry and no polite wait
FAILS_TO_OPEN = 2
OPEN_S = 120.0
MAX_OPEN_S = 6 * 3600.0
HARD_CODES = frozenset({"timeout", "search_failed", "search_rate_limited", "search_quota", "search_unauthorized",
                        "search_unavailable", "wikipedia_rate_limited", "wikipedia_unavailable",
                        "wikipedia_forbidden", "wikipedia_failed", "beta_closed"})  # fmt: skip
OPEN_AT_ONCE = frozenset({"search_quota", "search_unauthorized", "beta_closed"})  # no point asking twice


def now() -> float:
    return CLOCK()


def real(seconds: float) -> float:
    """Budget seconds as real seconds (for waits on threads)."""
    return max(0.0, seconds) * REAL_PER_SECOND


def search_budget() -> float:
    try:
        v = float(os.environ.get("BIRD_SEARCH_BUDGET_S") or BUDGET_S)
    except ValueError:
        v = BUDGET_S
    return min(max(v, 2.0), 30.0)


class Deadline:
    """The time one search may still spend, shared by every backend it asks."""

    def __init__(self, total: float | None = None, clock=None):
        self.clock = clock or now
        self.total = search_budget() if total is None else float(total)
        self.end = self.clock() + self.total

    def left(self) -> float:
        return max(0.0, self.end - self.clock())

    def expired(self) -> bool:
        return self.left() <= 0.05

    def short(self, need: float = SHORT_S) -> bool:
        return self.left() < need

    def timeout(self, own: float):
        """An httpx timeout: the backend's own, cut to what is left; connecting never takes more than 2 s."""
        import httpx

        left = max(0.05, self.left())
        return httpx.Timeout(max(0.05, min(own, left)), connect=max(0.05, min(2.0, left)))


def timeout_for(deadline: Deadline | None, own: float):
    return deadline.timeout(own) if deadline is not None else own


# ---------------------------------------------------------------- circuit breakers


def key_of(backend) -> str:
    """A backend's breaker key: its name and its URL (an operator's instance), never shown as such."""
    return f"{getattr(backend, 'name', '?')}|{getattr(backend, 'url', '') or getattr(backend, 'base', '')}"


def public_id(key: str) -> str:
    """What health pages show for a backend: its name and a short hash of its URL, never the URL itself."""
    name, _, url = key.partition("|")
    return name + (f"#{hashlib.sha256(url.encode()).hexdigest()[:6]}" if url else "")


class Breakers:
    def __init__(self):
        self.lock = threading.Lock()
        self.state: dict[str, dict] = {}

    def is_open(self, key: str) -> bool:
        with self.lock:
            s = self.state.get(key)
            return bool(s and s.get("until", 0.0) > now())

    def left(self, key: str) -> float:
        with self.lock:
            s = self.state.get(key) or {}
            return max(0.0, s.get("until", 0.0) - now())

    def record(self, key: str, code: str, retry_after: float | None = None) -> None:
        """``code``: "ok" closes the breaker; a hard failure counts; anything else (empty, low quality) is neutral."""
        with self.lock:
            s = self.state.setdefault(key, {"fails": 0, "until": 0.0})
            if code == "ok":
                s.update(fails=0, until=0.0)
                return
            if code not in HARD_CODES:
                return
            s["fails"] += 1
            s["code"] = code
            if s["fails"] >= FAILS_TO_OPEN or code in OPEN_AT_ONCE:
                wait = max(OPEN_S, float(retry_after or 0.0))
                s["until"] = now() + min(wait, MAX_OPEN_S)

    def snapshot(self) -> list[dict]:
        with self.lock:
            t = now()
            return [{"backend": public_id(k), "open": v.get("until", 0.0) > t, "fails": v.get("fails", 0),
                     **({"code": v["code"]} if v.get("code") else {}),
                     **({"retry_in_s": round(v["until"] - t)} if v.get("until", 0.0) > t else {})}
                    for k, v in sorted(self.state.items())]  # fmt: skip

    def reset(self) -> None:
        with self.lock:
            self.state.clear()


BREAKERS = Breakers()


# ---------------------------------------------------------------- result cache


class ResultCache:
    """LRU of final search results: (results, info) under a hashed key, with a TTL. Results only."""

    def __init__(self, size: int = 256):
        self.size, self.lock, self.rows = size, threading.Lock(), OrderedDict()

    @staticmethod
    def key(*parts) -> str:
        return hashlib.sha256("\x1f".join(str(p) for p in parts).encode()).hexdigest()

    def get(self, key: str):
        with self.lock:
            hit = self.rows.get(key)
            if not hit:
                return None
            if hit[0] <= now():
                self.rows.pop(key, None)
                return None
            self.rows.move_to_end(key)
            return hit[1]

    def put(self, key: str, value, ttl: float) -> None:
        with self.lock:
            self.rows[key] = (now() + ttl, value)
            self.rows.move_to_end(key)
            while len(self.rows) > self.size:
                self.rows.popitem(last=False)

    def reset(self) -> None:
        with self.lock:
            self.rows.clear()


CACHE = ResultCache()
CACHE_TTL_S = 20 * 60.0
CACHE_TTL_DAY_S = 3 * 60.0


# ---------------------------------------------------------------- counters (no query, ever)


class Stats:
    def __init__(self):
        self.lock = threading.Lock()
        self.reset()

    def reset(self) -> None:
        self.since = time.time()
        self.codes: dict[str, dict[str, int]] = {}
        self.seconds: dict[str, list[float]] = {}
        self.events: dict[str, int] = {}

    def attempt(self, backend: str, code: str, seconds: float) -> None:
        with self.lock:
            row = self.codes.setdefault(backend, {})
            row[code] = row.get(code, 0) + 1
            lat = self.seconds.setdefault(backend, [])
            lat.append(round(seconds, 3))
            del lat[:-500]

    def count(self, event: str) -> None:
        with self.lock:
            self.events[event] = self.events.get(event, 0) + 1

    def snapshot(self) -> dict:
        def pct(xs, p):
            xs = sorted(xs)
            return xs[int(p * (len(xs) - 1))] if xs else None

        with self.lock:
            return {
                "since": int(self.since),
                "backends": {b: {"codes": dict(c), "p50_s": pct(self.seconds.get(b, []), 0.5),
                                 "p95_s": pct(self.seconds.get(b, []), 0.95)} for b, c in sorted(self.codes.items())},
                "events": dict(sorted(self.events.items())),
            }  # fmt: skip


STATS = Stats()


def reset() -> None:
    """Forget breakers, cached results and counters (tests, the bench)."""
    BREAKERS.reset()
    CACHE.reset()
    STATS.reset()
