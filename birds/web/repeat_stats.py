"""How often the same question comes back, and from whom: measured without ever keeping a question.

« Les personnes qui posent beaucoup la même question » (the owner): before any answer is served from a memo, Bird
measures. Vercel keeps one hour of logs and the audit lines keep argument lengths only, so the counts live in the
quota store (Bird's Supabase or Upstash), as counters only (INCRBY / EXPIREAT / GET: no migration, no value stored):

- a question is normalized (NFKC, lower case, accents and punctuation out, spaces merged, 500 characters) and only
  its HMAC under a salt of the day, ``HMAC(signing key, "rep|" + day)``, leaves the process. The salt of a past day
  is never kept: two days cannot be linked, and nothing can be read back without the server's key;
- per question of the day: ``rq:<d>:<h>`` (how many times), ``rp:<d>:<HMAC(person|h)>`` (how many times by the same
  person: the day's quota fingerprint, or a hashed account), ``rk:<d>:<h>`` (how many distinct people). Individual
  keys expire at D+2;
- readable aggregates, kept 8 days: ``rs:<d>:{first,repeat,self_repeat,eligible,eligible_repeat}`` and the spread
  ``rs:<d>:n{2,3_5,6_20,21p}`` (incremented when a question crosses that count);
- tool arguments (a closed list of public tools, normalized): ``ta:<d>:<tool>:<h>`` and ``ts:<d>:<tool>:{first,
  repeat}``; check_identifier, read_file, draft_email, files and code are never observed;
- the cache layers' counters (birds/harness/toolcache.py, answer_cache.py): ``cs:<d>:<layer>:<host>:<event>``.

Counted in memory, sent at most once a minute in a thread (``flush_soon`` at the start of /api/chat, like
search_stats), 32 commands per call; a store down never stops anything. ``BIRD_REPEAT_STATS`` (on by default).
docs/CACHES.md.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import re
import threading
import time
import unicodedata
from collections import Counter
from contextvars import ContextVar
from datetime import datetime
from zoneinfo import ZoneInfo

KEEP_DAYS = 8
FLUSH_EVERY_S = 60.0
MAX_PENDING = 5000
AGGREGATES = ("first", "repeat", "self_repeat", "eligible", "eligible_repeat", "n2", "n3_5", "n6_20", "n21p")
THRESHOLDS = {2: "n2", 3: "n3_5", 6: "n6_20", 21: "n21p"}
# tool -> the arguments that make two calls « the same » (a closed list: anything else is never observed)
TOOL_ARGS = {
    "get_weather": ("place", "day"),
    "convert_currency": ("from", "to"),
    "lookup_entity": ("name",),
    "get_statistics": ("indicator", "places"),
    "work_calendar": ("period", "zone", "school"),
    "find_papers": ("query",),
    "find_commune": ("name",),
    "water_quality": ("commune",),
    "energy_now": ("when",),
    "air_quality": ("place",),
    "natural_risks": ("place",),
    "energy_label": ("place",),  # find_medicine: never observed (a health lookup)
    "find_school": ("place", "kind", "sector"),  # fuel_prices: never observed (its place may be an address)
    "route_travel": ("from", "to", "mode"),
    "get_quote": ("symbols", "range"),
    "about_bird": ("about",),
    "get_brief": ("place", "day"),
    "web_search": ("query", "recency"),
    "find_demarche": ("query", "situation"),
    "find_recipe": ("query", "servings"),
}
log = logging.getLogger("bird.repeat")
_LOCK = threading.Lock()
_STATE: dict = {"key": None, "tz": "Europe/Paris", "on": False, "pending": [], "tools": [], "at": 0.0,
                "running": False, "sent": {}}  # fmt: skip
_OBSERVE: ContextVar[bool] = ContextVar("bird_repeat_observe", default=False)


def configure(secret: bytes | None, tz: str = "Europe/Paris", enabled: bool = True) -> None:
    with _LOCK:
        _STATE.update(key=secret, tz=tz, on=bool(enabled and secret))


def enabled() -> bool:
    return bool(_STATE["on"])


def observe_turn(on: bool = True):
    """This thread's turn is a hosted one: its tool calls are observed (set in the chat worker)."""
    return _OBSERVE.set(on)


def day_of(now: float, tz: str | None = None) -> str:
    return datetime.fromtimestamp(now, ZoneInfo(tz or _STATE["tz"])).strftime("%Y-%m-%d")


def normalize(text: str) -> str:
    t = unicodedata.normalize("NFKC", str(text or "")).lower()
    t = "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn")
    t = re.sub(r"[^\w\s]", " ", t)
    return " ".join(t.split())[:500]


def _salt(day: str) -> bytes:
    return hmac.new(_STATE["key"], f"rep|{day}".encode(), hashlib.sha256).digest()


def _h(salt: bytes, text: str) -> str:
    return hmac.new(salt, text.encode("utf-8"), hashlib.sha256).hexdigest()[:16]


def observe_question(text: str, lang: str, requester: str, eligible: bool, now: float | None = None) -> None:
    """A first-turn question of the hosted model. Only HMACs are kept, until the next flush."""
    if not enabled():
        return
    q = normalize(text)
    if not q:
        return
    now = time.time() if now is None else now
    day = day_of(now)
    salt = _salt(day)
    h = _h(salt, f"{lang}|{q}")
    p = _h(salt, f"{requester}|{h}")
    with _LOCK:
        if len(_STATE["pending"]) < MAX_PENDING:
            _STATE["pending"].append((day, h, p, bool(eligible)))


def _norm_arg(v) -> str:
    if isinstance(v, (list, tuple)):
        return "|".join(sorted(_norm_arg(x) for x in v))
    if isinstance(v, dict):
        return json.dumps({k: _norm_arg(x) for k, x in sorted(v.items())}, ensure_ascii=False)
    return normalize(str(v)) if v is not None else ""


def observe_steps(steps, now: float | None = None) -> None:
    """The run's tool calls (closed list, normalized arguments), when this thread's turn is a hosted one."""
    if not enabled() or not _OBSERVE.get():
        return
    now = time.time() if now is None else now
    day = day_of(now)
    salt = _salt(day)
    rows = []
    for step in steps or []:
        tool, args = getattr(step, "tool", ""), getattr(step, "arguments", None) or {}
        keys = TOOL_ARGS.get(tool)
        if keys is None or getattr(step, "error", None):
            continue
        if tool == "get_brief" and not str(args.get("place") or "").strip():
            continue  # the brief « here »: a saved place or a position, never observed
        canon = json.dumps({k: _norm_arg(args.get(k)) for k in keys}, ensure_ascii=False, sort_keys=True)
        rows.append((day, tool, _h(salt, f"{tool}|{canon}")))
    with _LOCK:
        room = MAX_PENDING - len(_STATE["tools"])
        _STATE["tools"] += rows[: max(0, room)]


def _cache_counts() -> dict[str, int]:
    from birds.harness import answer_cache, toolcache

    out: dict[str, int] = {}
    for counter in (toolcache.STATS, answer_cache.STATS):
        for k, n in list(counter.items()):
            key = k if k.count(":") >= 2 else k.replace(":", ":-:", 1)  # memo:<event> -> memo:-:<event>
            out[key] = out.get(key, 0) + n
    return out


def _run(store, cmds: list[list]) -> list:
    got: list = []
    for i in range(0, len(cmds), 32):
        got += store.pipeline(cmds[i : i + 32])
    return got


def flush(store, now: float | None = None, force: bool = False) -> int:
    """Send what was observed since the last flush. Returns the number of counters written; never raises."""
    if store is None or not enabled():
        return 0
    now = time.time() if now is None else now
    with _LOCK:
        if _STATE["running"] or (not force and now - _STATE["at"] < FLUSH_EVERY_S):
            return 0
        _STATE["running"] = True
        pending, _STATE["pending"] = _STATE["pending"], []
        tools, _STATE["tools"] = _STATE["tools"], []
    counts, sent = _cache_counts(), dict(_STATE["sent"])
    short, long_ = int(now + 2 * 86400), int(now + KEEP_DAYS * 86400)
    today = day_of(now)
    written = 0
    try:
        agg: Counter = Counter()
        # 1. the questions: their counts come back from INCRBY
        cmds = []
        for day, h, p, _ in pending:
            cmds += [["INCRBY", f"rq:{day}:{h}", 1], ["EXPIREAT", f"rq:{day}:{h}", short],
                     ["INCRBY", f"rp:{day}:{p}", 1], ["EXPIREAT", f"rp:{day}:{p}", short]]  # fmt: skip
        got = _run(store, cmds) if cmds else []
        follow = []
        for i, (day, h, _, eligible) in enumerate(pending):
            n, m = int(got[4 * i]), int(got[4 * i + 2])
            agg[(day, "first" if n == 1 else "repeat")] += 1
            if m > 1:
                agg[(day, "self_repeat")] += 1
            if eligible:
                agg[(day, "eligible")] += 1
                if n > 1:
                    agg[(day, "eligible_repeat")] += 1
            if n in THRESHOLDS:
                agg[(day, THRESHOLDS[n])] += 1
            if m == 1:  # a new person asking it today
                follow += [["INCRBY", f"rk:{day}:{h}", 1], ["EXPIREAT", f"rk:{day}:{h}", short]]
        # 2. the tool arguments
        cmds = []
        for day, tool, h in tools:
            cmds += [["INCRBY", f"ta:{day}:{tool}:{h}", 1], ["EXPIREAT", f"ta:{day}:{tool}:{h}", short]]
        got = _run(store, cmds) if cmds else []
        for i, (day, tool, _) in enumerate(tools):
            agg[(day, f"{tool}:{'first' if int(got[2 * i]) == 1 else 'repeat'}", "ts")] += 1
        # 3. the aggregates and the cache layers' counters
        for key, n in sorted(agg.items()):
            name = f"ts:{key[0]}:{key[1]}" if len(key) == 3 else f"rs:{key[0]}:{key[1]}"
            follow += [["INCRBY", name, n], ["EXPIREAT", name, long_]]
        delta = {k: n - sent.get(k, 0) for k, n in counts.items() if n - sent.get(k, 0) > 0}
        for k, n in sorted(delta.items()):
            if len(k) <= 120:
                follow += [["INCRBY", f"cs:{today}:{k}", n], ["EXPIREAT", f"cs:{today}:{k}", long_]]
        if follow:
            _run(store, follow)
        written = len(pending) * 2 + len(tools) + len(follow) // 2
        with _LOCK:
            _STATE["sent"] = counts
    except Exception as e:  # noqa: BLE001 - counters are a convenience, never a failure of the chat
        log.warning('{"event": "repeat_stats_flush_failed", "error": "%s"}', type(e).__name__)
    finally:
        with _LOCK:
            _STATE.update(at=now, running=False)
    return written


def flush_soon(store) -> None:
    """``flush`` in a daemon thread (at the start of a chat request; never makes a turn wait)."""
    if store is None or not enabled() or time.time() - _STATE["at"] < FLUSH_EVERY_S:
        return
    threading.Thread(target=flush, args=(store,), name="bird-repeat-stats", daemon=True).start()


def summary(store, days: list[str]) -> dict:
    """{day: {aggregate: n, "rate": share of repeated first-turn questions, ...}} for /api/health/full."""
    if store is None or not enabled():
        return {}
    out: dict = {}
    try:
        for day in days:
            names = [f"rs:{day}:{a}" for a in AGGREGATES]
            tools = [f"ts:{day}:{t}:{e}" for t in TOOL_ARGS for e in ("first", "repeat")]
            memo = [f"cs:{day}:memo:-:{e}" for e in ("lookup", "hit_potential", "hit", "agree", "disagree", "write",
                                                    "busy_ms_first", "busy_ms_avoidable")]  # fmt: skip
            got = _run(store, [["GET", n] for n in names + tools + memo])
            row = {a: int(v) for a, v in zip(AGGREGATES, got[: len(names)], strict=True) if v not in (None, "0", 0)}
            trow = {n.split(":", 2)[2]: int(v) for n, v in zip(tools, got[len(names) : len(names) + len(tools)],
                                                                strict=True) if v not in (None, "0", 0)}  # fmt: skip
            mrow = {n.rsplit(":", 1)[1]: int(v) for n, v in zip(memo, got[len(names) + len(tools) :], strict=True)
                    if v not in (None, "0", 0)}  # fmt: skip
            total = row.get("first", 0) + row.get("repeat", 0)
            if total:
                row["repeat_rate"] = round(row.get("repeat", 0) / total, 3)
                row["self_repeat_rate"] = round(row.get("self_repeat", 0) / total, 3)
            if trow:
                row["tools"] = trow
            if mrow:
                row["memo"] = mrow
            if row:
                out[day] = row
    except Exception:  # noqa: BLE001 - a health detail
        return {"error": "store_unavailable"}
    return out


def reset() -> None:
    with _LOCK:
        _STATE.update(pending=[], tools=[], at=0.0, running=False, sent={})
