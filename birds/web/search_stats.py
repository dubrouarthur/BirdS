"""Daily counters of the web search, kept in the quota store (Bird's Supabase, or Upstash): what Vercel's one hour of
logs cannot tell after the fact. Per day, per backend and per code (ok, empty, low_quality, timeout, search_quota,
circuit_open…), plus events (fallbacks, cache hits, recency hints). Counters only: no query, no URL, no person.

The process counts in memory (tools/search_budget.STATS); ``flush`` adds what was counted since the last flush to
``search:<day>:<backend>:<code>`` keys (INCRBY, expire after 8 days), at most once a minute, after a search, in a
thread; ``summary`` reads the last days back for /api/health/full. docs/SEARCH.md, « Diagnostiquer ».
"""

from __future__ import annotations

import logging
import threading
import time

from birds.harness.tools.search_budget import STATS

KEEP_DAYS = 8
FLUSH_EVERY_S = 60.0
BACKENDS = ("searxng", "brave", "tavily", "relay", "wikipedia", "kiwix")
CODES = ("ok", "empty", "timeout", "search_failed", "search_unavailable", "search_quota", "search_budget",
         "search_rate_limited",
         "search_unauthorized", "circuit_open", "wikipedia_rate_limited", "wikipedia_unavailable", "wikipedia_failed")  # fmt: skip
EVENTS = ("fallback", "cache_hit", "cache_miss", "recency_hint", "alt_skipped", "inflight_shared")
log = logging.getLogger("bird.search")
_LOCK = threading.Lock()
_STATE = {"sent": {}, "at": 0.0, "running": False}


def _counts() -> dict[str, int]:
    snap = STATS.snapshot()
    out = {}
    for backend, row in snap["backends"].items():
        for code, n in row["codes"].items():
            out[f"{backend}:{code}"] = n
    for event, n in snap["events"].items():
        out[f"event:{event}"] = n
    return out


def flush(store, day: str, now: float | None = None, force: bool = False) -> int:
    """Send the counts since the last flush (one pipeline). Returns the number of keys written; never raises."""
    if store is None:
        return 0
    now = time.time() if now is None else now
    with _LOCK:
        if _STATE["running"] or (not force and now - _STATE["at"] < FLUSH_EVERY_S):
            return 0
        _STATE["running"] = True
        counts, sent = _counts(), dict(_STATE["sent"])
    delta = {k: n - sent.get(k, 0) for k, n in counts.items() if n - sent.get(k, 0) > 0}
    expire = int(now + KEEP_DAYS * 86400)
    cmds = []
    for k, n in sorted(delta.items()):
        if len(k) <= 120:
            cmds += [["INCRBY", f"search:{day}:{k}", n], ["EXPIREAT", f"search:{day}:{k}", expire]]
    written = 0
    try:
        for i in range(0, len(cmds), 32):
            store.pipeline(cmds[i : i + 32])
        written = len(cmds) // 2
        with _LOCK:
            _STATE["sent"] = counts
    except Exception as e:  # noqa: BLE001 - counters are a convenience, never a failure of the chat
        log.warning('{"event": "search_stats_flush_failed", "error": "%s"}', type(e).__name__)
    finally:
        with _LOCK:
            _STATE.update(at=now, running=False)
    return written


def flush_soon(store, day: str) -> None:
    """``flush`` in a daemon thread (after a search; never makes a turn wait)."""
    if store is None or time.time() - _STATE["at"] < FLUSH_EVERY_S:
        return
    threading.Thread(target=flush, args=(store, day), name="bird-search-stats", daemon=True).start()


def summary(store, days: list[str]) -> dict:
    """{day: {"backend:code": n, "event:…": n}} for the given days, zeros left out. {} without a store."""
    if store is None:
        return {}
    keys = [f"{b}:{c}" for b in BACKENDS for c in CODES] + [f"event:{e}" for e in EVENTS]
    out: dict = {}
    try:
        for day in days:
            names = [f"search:{day}:{k}" for k in keys]
            got: list = []
            for i in range(0, len(names), 32):
                got += store.pipeline([["GET", n] for n in names[i : i + 32]])
            row = {k: int(v) for k, v in zip(keys, got, strict=True) if v not in (None, "0", 0)}
            if row:
                out[day] = row
    except Exception:  # noqa: BLE001 - a health detail
        return {"error": "store_unavailable"}
    return out


def reset() -> None:
    with _LOCK:
        _STATE.update(sent={}, at=0.0, running=False)
