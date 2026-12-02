"""The outside services and the tools this process used (birds/harness/outbound.py), sent to Bird's database per day:
table ``bird.outbound_daily`` (``deploy/supabase/migrations/0008_outbound_daily.sql``), one row per day, kind
(« service » | « tool ») and name, with calls, errors and a latency histogram. Counters only: no URL, no host, no
query, no person.

``flush`` sends what was counted since the last flush (one RPC, ``bird_outbound_add``), at most once a minute, in a
thread after a turn (``flush_soon``); ``summary`` reads the last days back for the owner's console (« Services
appelés »): totals per service and per tool, p50 / p95 from the histogram, the cost class, the calls per day.
"""

from __future__ import annotations

import logging
import re
import threading
import time

from birds.harness import outbound

FLUSH_EVERY_S = 60.0
_NAME = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
log = logging.getLogger("bird.outbound")
_LOCK = threading.Lock()
_STATE: dict = {"sent": {}, "at": 0.0, "running": False}


def _flat(snap: dict) -> dict[tuple[str, str], list[int]]:
    """{(kind, name): [calls, errors, *buckets]} (a tool row has empty buckets)."""
    out: dict[tuple[str, str], list[int]] = {}
    for name, row in snap["services"].items():
        out[("service", name)] = [row["calls"], row["errors"], *row["buckets"]]
    for name, row in snap["tools"].items():
        out[("tool", name)] = [row["calls"], row["errors"], *([0] * outbound.N_BUCKETS)]
    return out


def _deltas(snap: dict, sent: dict) -> list[dict]:
    rows = []
    for (kind, name), cur in sorted(snap.items()):
        before = sent.get((kind, name), [0] * len(cur))
        delta = [a - b for a, b in zip(cur, before, strict=True)]
        if delta[0] > 0 and _NAME.match(name):
            rows.append({"kind": kind, "name": name, "calls": delta[0], "errors": max(0, delta[1]),
                         "ms": [max(0, x) for x in delta[2:]]})  # fmt: skip
    return rows[:200]


def pending() -> list[dict]:
    """The rows not sent yet: what was counted since the last successful flush (positive deltas only)."""
    with _LOCK:
        sent = dict(_STATE["sent"])
    return _deltas(_flat(outbound.snapshot()), sent)


def flush(rpc, day: str, now: float | None = None, force: bool = False) -> int:
    """Send the deltas since the last flush with ``rpc(name, args)`` (the server's secret key). Returns the number
    of rows sent; never raises (counters are a convenience, never a failure of the chat)."""
    if rpc is None:
        return 0
    now = time.time() if now is None else now
    with _LOCK:
        if _STATE["running"] or (not force and now - _STATE["at"] < FLUSH_EVERY_S):
            return 0
        _STATE["running"] = True
        sent_before = dict(_STATE["sent"])
    snap = _flat(outbound.snapshot())
    sent = 0
    try:
        rows = _deltas(snap, sent_before)
        if rows:
            rpc("bird_outbound_add", {"d": day, "rows": rows})
            sent = len(rows)
        with _LOCK:
            _STATE["sent"] = snap
    except Exception as e:  # noqa: BLE001 - kept for the next flush
        log.warning('{"event": "outbound_flush_failed", "error": "%s"}', type(e).__name__)
        sent = 0
    finally:
        with _LOCK:
            _STATE.update(at=now, running=False)
    return sent


def flush_soon(rpc, day: str) -> None:
    """``flush`` in a daemon thread (after a turn; never makes a turn wait)."""
    if rpc is None or time.time() - _STATE["at"] < FLUSH_EVERY_S:
        return
    threading.Thread(target=flush, args=(rpc, day), name="bird-outbound-stats", daemon=True).start()


def _row(r: dict) -> dict:
    buckets = [int(x or 0) for x in (r.get("ms") or [])][: outbound.N_BUCKETS]
    buckets += [0] * (outbound.N_BUCKETS - len(buckets))
    calls, errors = int(r.get("calls") or 0), int(r.get("errors") or 0)
    name = str(r.get("name") or "")
    out = {"name": name, "calls": calls, "errors": errors,
           "error_rate": round(errors / calls, 4) if calls else 0.0}  # fmt: skip
    if r.get("kind") == "service":
        out.update(cost=outbound.SERVICES.get(name, "web"), p50_ms=outbound.percentile(buckets, 0.5),
                   p95_ms=outbound.percentile(buckets, 0.95))  # fmt: skip
    return out


def summary(got) -> dict:
    """The console's view of ``bird_admin_outbound``'s answer: services and tools sorted by calls, days in order."""
    if not isinstance(got, dict) or got.get("available") is False:
        return {"available": False, "services": [], "tools": [], "daily": []}
    rows = [r for r in (got.get("rows") or []) if isinstance(r, dict)]
    services = sorted((_row(r) for r in rows if r.get("kind") == "service"), key=lambda x: -x["calls"])
    tools = sorted((_row(r) for r in rows if r.get("kind") == "tool"), key=lambda x: -x["calls"])
    total = sum(s["calls"] for s in services) or 0
    for s in services:
        s["share"] = round(s["calls"] / total, 4) if total else 0.0
    daily = [{"day": str(d.get("day") or ""), "calls": int(d.get("calls") or 0)}
             for d in (got.get("daily") or []) if isinstance(d, dict)]  # fmt: skip
    return {"available": True, "services": services, "tools": tools, "daily": daily, "total": total}


def reset() -> None:
    with _LOCK:
        _STATE.update(sent={}, at=0.0, running=False)
