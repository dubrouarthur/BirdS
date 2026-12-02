"""The call log of the Bird API console (deploy/supabase/migrations/0008_api_calls.sql, docs/API.md § 12).

One row per billed call, written when the call is settled (api_v1.py): when, the route, the key (id and readable
prefix), the HTTP status, the credits charged, the duration, the reasoning level and counts (pages read, scanned
pages, images). METADATA ONLY: never the content, the messages, the answers, file names, ``metadata``, the key or its
hash. Kept 90 days (``public.bird_api_gc``, hourly), deleted with the account (``public.bird_forget``).

Writing is best effort and never slows nor fails a call: the row is sent from a background thread and a store error
is dropped (the ledger, not this log, is the source of truth for credits). Reading is for the signed-in owner only:
every accessor takes the owner's id from the session, so a key id or a cursor of someone else's returns nothing.
"""

from __future__ import annotations

import datetime as dt
import itertools
import json
import threading
import time
from dataclasses import dataclass, field
from typing import Protocol

from .wallet import BillingUnavailable, SupabaseRpc

ROUTES = ("run", "chat.completions", "documents.extract", "documents.ask", "documents.summarize", "documents.ocr",
          "console.try")  # fmt: skip
LEVELS = ("auto", "colibri", "hirondelle", "faucon", "chouette", "albatros")
RETENTION_DAYS = 90
PAGE_MAX = 100
FIELDS = ("id", "at", "ref", "route", "status", "credits", "ms", "level", "key_id", "key_prefix", "mode", "pages",
          "ocr_pages", "images")  # fmt: skip


@dataclass
class Call:
    """One call as logged. Only numbers and short identifiers: nothing a caller sent."""

    owner: str
    ref: str
    route: str
    status: int
    credits: int = 0
    ms: int = 0
    level: str | None = None
    key_id: str | None = None
    key_prefix: str | None = None
    mode: str = "live"
    pages: int = 0
    ocr_pages: int = 0
    images: int = 0

    def args(self) -> dict:
        return {"uid": self.owner, "ref": self.ref[:80], "route": self.route, "status": int(self.status),
                "credits": max(0, int(self.credits or 0)), "ms": max(0, int(self.ms or 0)),
                "level": self.level if self.level in LEVELS else None, "key_id": self.key_id or None,
                "key_prefix": (self.key_prefix or None) and self.key_prefix[:40],
                "mode": "test" if self.mode == "test" else "live", "pages": max(0, int(self.pages or 0)),
                "ocr_pages": max(0, int(self.ocr_pages or 0)), "images": max(0, int(self.images or 0))}  # fmt: skip


class CallLog(Protocol):
    def log(self, call: Call) -> bool: ...
    def page(self, owner: str, limit: int = 50, before: int | None = None, key: str | None = None,
             route: str | None = None) -> dict: ...  # {rows, next}
    def usage(self, owner: str, days: int = 30, key: str | None = None, route: str | None = None) -> dict: ...


def _valid(call: Call) -> bool:
    return bool(call.owner) and call.route in ROUTES and bool(call.ref) and 100 <= int(call.status) <= 599


class SupabaseCallLog:
    def __init__(self, rpc: SupabaseRpc):
        self.rpc = rpc

    def log(self, call: Call) -> bool:
        if not _valid(call):
            return False
        return bool(self.rpc("bird_api_call_log", call.args()))

    def page(self, owner, limit=50, before=None, key=None, route=None) -> dict:
        out = self.rpc("bird_api_calls", {"uid": owner, "lim": int(limit), "before": before, "key": key,
                                          "route": route})  # fmt: skip
        if not isinstance(out, dict):
            raise BillingUnavailable("unexpected store answer")
        return {"rows": list(out.get("rows") or []), "next": out.get("next")}

    def usage(self, owner, days=30, key=None, route=None) -> dict:
        out = self.rpc("bird_api_usage", {"uid": owner, "days": int(days), "key": key, "route": route})
        if not isinstance(out, dict):
            raise BillingUnavailable("unexpected store answer")
        return out


@dataclass
class MemoryCallLog:
    """The same contract as the SQL functions, in this process (tests, a local server, tests/fake_supabase.py)."""

    rows: list[dict] = field(default_factory=list)
    down: bool = False
    clock: object = time.time
    _ids: itertools.count = field(default_factory=lambda: itertools.count(1), repr=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def _up(self) -> None:
        if self.down:
            raise BillingUnavailable("store unreachable")

    def log(self, call: Call) -> bool:
        if not _valid(call):
            return False
        with self._lock:
            self._up()
            a = call.args()
            if any(r["owner"] == a["uid"] and r["ref"] == a["ref"] for r in self.rows):
                return False  # unique (owner, ref): a settle replay never logs twice
            self.rows.append({"id": next(self._ids), "owner": a.pop("uid"), "at_s": self.clock(), **a})
            return True

    @staticmethod
    def _iso(epoch: float) -> str:
        return dt.datetime.fromtimestamp(epoch, dt.UTC).isoformat()

    def _mine(self, owner, key=None, route=None) -> list[dict]:
        return [r for r in self.rows if r["owner"] == owner and (key is None or r["key_id"] == key)
                and (route is None or r["route"] == route)]  # fmt: skip

    def page(self, owner, limit=50, before=None, key=None, route=None) -> dict:
        with self._lock:
            self._up()
            n = max(1, min(int(limit or 50), PAGE_MAX))
            got = sorted((r for r in self._mine(owner, key, route) if before is None or r["id"] < before),
                         key=lambda r: -r["id"])[: n + 1]  # fmt: skip
            shown = got[:n]
            rows = [{**{k: r.get(k) for k in FIELDS if k != "at"}, "at": self._iso(r["at_s"])} for r in shown]
            return {"rows": rows, "next": shown[-1]["id"] if len(got) > n else None}

    def usage(self, owner, days=30, key=None, route=None) -> dict:
        with self._lock:
            self._up()
            n = max(1, min(int(days or 30), RETENTION_DAYS))
            today = dt.datetime.fromtimestamp(self.clock(), dt.UTC).date()
            mine = [(dt.datetime.fromtimestamp(r["at_s"], dt.UTC).date(), r) for r in self._mine(owner, key, route)]

            def agg(rows):
                return {"calls": len(rows), "errors": sum(1 for r in rows if r["status"] >= 400),
                        "credits": sum(r["credits"] for r in rows)}  # fmt: skip

            series = []
            for i in range(n - 1, -1, -1):
                d = today - dt.timedelta(days=i)
                series.append({"day": d.isoformat(), **agg([r for day, r in mine if day == d])})
            windows = {name: agg([r for day, r in mine if today - dt.timedelta(days=back) <= day <= today])
                       for name, back in (("today", 0), ("d7", 6), ("d30", 29))}  # fmt: skip
            ok = sorted(r["ms"] for day, r in mine if day > today - dt.timedelta(days=n) and r["status"] < 400)
            p50 = ok[(len(ok) + 1) // 2 - 1] if ok else None  # percentile_disc(0.5)
            routes = sorted({r["route"] for r in self.rows if r["owner"] == owner})
            return {"days": series, "windows": windows, "p50_ms": p50, "routes": routes}

    def gc(self) -> int:
        """``public.bird_api_gc``'s share: rows older than 90 days."""
        with self._lock:
            cut = self.clock() - RETENTION_DAYS * 86400
            before = len(self.rows)
            self.rows[:] = [r for r in self.rows if r["at_s"] >= cut]
            return before - len(self.rows)

    def forget(self, owner: str) -> None:
        """``public.bird_forget``'s share."""
        with self._lock:
            self.rows[:] = [r for r in self.rows if r["owner"] != owner]


def record(log: CallLog | None, call: Call) -> None:
    """Best effort, off the caller's path: a background thread, every error dropped (never the content upward)."""
    if log is None or not _valid(call):
        return

    def go() -> None:
        try:
            log.log(call)
        except Exception:  # noqa: BLE001 - the log never fails a call
            print(json.dumps({"event": "api_call_log_failed", "ref": call.ref}), flush=True)

    if isinstance(log, MemoryCallLog):  # in this process: instant, and the tests read it at once
        return go()
    threading.Thread(target=go, name="bird-api-log", daemon=True).start()


def from_settings(s) -> CallLog | None:
    try:
        if getattr(s, "supabase_url", None) and getattr(s, "supabase_secret_key", None):
            return SupabaseCallLog(SupabaseRpc(s.supabase_url, s.supabase_secret_key))
    except ValueError:
        return None
    return None
