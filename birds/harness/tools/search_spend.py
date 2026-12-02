"""Monthly spend guard of the licensed search APIs (Brave, Tavily): a request cap per calendar month (UTC), counted
across every instance of the deployment in the shared store (Bird's Supabase or Upstash, birds/web/quota.py).

- ``BIRD_BRAVE_MONTHLY_CAP`` (``BIRD_TAVILY_MONTHLY_CAP``): billed requests per month; unset or 0 = no cap (the
  provider's own quota and the breaker still apply: a 429 « monthly quota » or a 402 opens the breaker at once).
- ``allow()`` reads the month's total last seen in the store plus what this process spent since; it waits on the
  store once only, on a cold instance whose first read (started in the background at install) has not landed yet
  (the store's own 0.8 s timeout), and asks for a fresh total in the background once it is ``SYNC_S`` old.
  ``spend()`` counts one billed request and sends it at once with ``INCRBY`` (one pipeline, in a thread, while the
  answer is being written): the app runs on short-lived serverless instances, which can be frozen or dropped after
  a handful of searches, so a count kept back for a batch would be lost and the cap would never be reached. The
  answer is the new total of the whole deployment. The overshoot is therefore bounded by the searches in flight at
  the moment the cap is crossed (about one per live instance).
- Beyond the cap the tier answers ``search_budget`` (never a breaker: the chain simply goes to the free tiers,
  SearXNG then Wikipedia); from 80 % (``ALERT_AT``) the owner's console « Services appelés » shows an alert, and
  one log line ``search_spend`` is written when 80 % and 100 % are crossed (no query, no person).
- A store that fails is left alone ``PAUSE_S`` seconds and the guard runs on this process's own count: a failed
  store never blocks a search (fail open, the provider's quota stays the hard limit).

Counters only: the key is ``spend:<provider>:<YYYY-MM>``, kept 40 days after the month ends.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from datetime import UTC, datetime

ALERT_AT = 0.8
SYNC_CALLS = 1  # every billed request is sent: a serverless instance may never live to send a batch
SYNC_S = 60.0
PAUSE_S = 30.0
KEEP_S = 40 * 86400
PROVIDERS = {"brave": "BIRD_BRAVE_MONTHLY_CAP", "tavily": "BIRD_TAVILY_MONTHLY_CAP"}
log = logging.getLogger("bird.search")


def month_of(wall: float) -> str:
    return datetime.fromtimestamp(wall, UTC).strftime("%Y-%m")


def month_end(wall: float) -> float:
    d = datetime.fromtimestamp(wall, UTC)
    nxt = datetime(d.year + (d.month == 12), d.month % 12 + 1, 1, tzinfo=UTC)
    return nxt.timestamp()


def cap_from_env(var: str) -> int:
    try:
        return max(0, int(float(os.environ.get(var) or 0)))
    except ValueError:
        return 0


class MonthlySpend:
    """The month's billed requests of one provider, shared through ``store`` (``pipeline([[cmd, …], …])``)."""

    def __init__(self, provider: str, env: str, *, store=None, wall=time.time, monotonic=time.monotonic):
        self.provider, self.env = provider, env
        self.store, self.wall, self.monotonic = store, wall, monotonic
        self.lock = threading.Lock()
        self.running, self.thread = False, None
        self._reset_month(month_of(wall()))

    def _reset_month(self, month: str) -> None:
        # ``running`` is left as it is: a sync in flight for the old month ends on its own (its total is dropped)
        self.month, self.seen, self.unsent = month, 0, 0
        self.synced_at, self.loaded, self.paused_until = -1e18, False, -1e18
        self.warned: set[str] = set()

    @property
    def cap(self) -> int:
        return cap_from_env(self.env)

    @property
    def key(self) -> str:
        return f"spend:{self.provider}:{self.month}"

    def _roll(self) -> None:
        m = month_of(self.wall())
        if m != self.month:
            self._reset_month(m)

    def used(self) -> int:
        with self.lock:
            self._roll()
            return self.seen + self.unsent

    def allow(self) -> bool:
        """True while the month's requests stay under the cap (always True without a cap)."""
        cap = self.cap
        if not cap:
            return True
        if self.store is not None:
            if not self.loaded:
                self.sync()  # a cold instance: the deployment's total before its first paid request (once)
            elif self.monotonic() - self.synced_at >= SYNC_S:
                self.sync_soon()  # other instances spend too: a fresh total for the next request
        return self.used() < cap

    def spend(self, n: int = 1) -> None:
        with self.lock:
            self._roll()
            self.unsent += max(0, int(n))
            due = self.unsent >= SYNC_CALLS or self.monotonic() - self.synced_at >= SYNC_S
        self._warn()
        if due:
            self.sync_soon()

    def _warn(self) -> None:
        cap = self.cap
        if not cap:
            return
        used = self.used()
        for level, at in (("alert", ALERT_AT * cap), ("cap", cap)):
            if used >= at and level not in self.warned:
                self.warned.add(level)
                log.warning(json.dumps({"event": "search_spend", "provider": self.provider, "level": level,
                                        "used": used, "cap": cap, "month": self.month}))  # fmt: skip

    def sync(self) -> bool:
        """Send this process's unsent count and read the deployment's total (one pipeline). Never raises."""
        if self.store is None:
            return False
        with self.lock:
            self._roll()
            if self.running or self.monotonic() < self.paused_until:
                return False
            self.running = True
            month, key, delta = self.month, self.key, self.unsent
            self.unsent = 0
        ok = False
        try:
            expire = int(month_end(self.wall()) + KEEP_S)
            got = self.store.pipeline([["INCRBY", key, delta], ["EXPIREAT", key, expire]])
            total = int(got[0] or 0)
            with self.lock:
                if self.month == month:
                    self.seen, self.loaded, self.synced_at = total, True, self.monotonic()
            ok = True
        except Exception as e:  # noqa: BLE001 - the store is a convenience: the guard goes on with its own count
            with self.lock:
                if self.month == month:
                    self.unsent += delta
                self.paused_until = self.monotonic() + PAUSE_S
            log.warning(json.dumps({"event": "search_spend_sync_failed", "error": type(e).__name__}))
        finally:
            with self.lock:
                self.running = False
        if ok:
            self._warn()
        return ok

    def sync_soon(self) -> None:
        if self.store is None or self.running or self.monotonic() < self.paused_until:
            return
        self.thread = threading.Thread(target=self._drain, name=f"bird-spend-{self.provider}", daemon=True)
        self.thread.start()

    def _drain(self) -> None:
        """Sync until nothing is left to send (requests billed while a sync was running are not left behind)."""
        for _ in range(5):
            if not self.sync() or not self.unsent:
                return

    def flush(self, timeout: float = 2.0) -> bool:
        """Wait for a background sync, then send what is left and read the total (the console, tests)."""
        t = self.thread
        if t is not None and t.is_alive():
            t.join(timeout)
        return self.sync()

    def snapshot(self) -> dict:
        cap, used = self.cap, self.used()
        share = round(used / cap, 4) if cap else None
        return {"provider": self.provider, "month": self.month, "cap": cap or None, "used": used, "share": share,
                "alert": bool(cap and used >= ALERT_AT * cap), "exhausted": bool(cap and used >= cap),
                "shared": self.store is not None and self.loaded}  # fmt: skip


SPEND: dict[str, MonthlySpend] = {p: MonthlySpend(p, env) for p, env in PROVIDERS.items()}


def install(store) -> None:
    """Share the counts through the deployment's store (the web app at start-up); the first read starts now, in the
    background, only for a provider that has a cap."""
    for s in SPEND.values():
        with s.lock:
            s.store = store
            s.loaded, s.paused_until = False, -1e18
        if store is not None and s.cap:
            s.sync_soon()


def snapshot() -> list[dict]:
    """Every provider with a cap or a spend this month (/admin « Services appelés », /api/health/full)."""
    return [s.snapshot() for s in SPEND.values() if s.cap or s.used()]


def refresh() -> None:
    """Read the shared totals now (the console's request; synchronous, the store's own short timeout)."""
    for s in SPEND.values():
        if s.store is not None and (s.cap or s.unsent):
            s.flush()


def reset() -> None:
    for s in SPEND.values():
        with s.lock:
            s._reset_month(month_of(s.wall()))
