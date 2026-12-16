"""Which hosted models are switched on (docs/MODELS.md « Activer les modèles »): the owner chooses them in the console
(/admin, « Modèles »). A model switched off is never used, never woken, never a fallback; the page still lists it,
« En réserve ».

Where the choice lives, so that every serverless instance follows it:

- **Bird's database** (``public.bird_models_enabled``, deploy/supabase/migrations/0016_models_enabled.sql, the
  server's secret key): written by the console, cached by each instance for ``TTL_S`` seconds. A failed read
  keeps the last value seen and can be retried after ``READ_RETRY_S`` seconds. A first read must be confirmed
  before using an external provider or announcing a shutdown;
- else ``BIRD_MODELS_ENABLED`` (a comma list of registry keys, ``none`` for none), and the console's choice is kept in
  this process only (one instance: a local run, the tests);
- nothing set anywhere: every configured model is on (today's behaviour).

Never a person, an address or a key here: registry keys only (``bird-35b``…), checked against
birds/harness/models.py.
"""

from __future__ import annotations

import re
import threading
import time
from collections.abc import Callable, Iterable

from birds.harness import models

TTL_S = 30.0  # how long an instance trusts what it read (the console says « dans les 30 secondes »)
READ_TIMEOUT_S = 2.0
READ_RETRY_S = 2.0  # an unconfirmed read cannot hold a cold worker offline for an entire TTL
_KEY = re.compile(r"^[a-z0-9-]{1,40}$")


class SwitchUnavailable(Exception):
    """The database did not confirm the requested choice."""


class SwitchConflict(Exception):
    """A console still shows an older selection. Reload it before changing another model."""


def clean(keys: Iterable) -> frozenset[str]:
    """Registry keys only (an unknown or malformed entry is left out)."""
    out = set()
    for k in keys or ():
        k = str(k or "").strip().lower()
        if _KEY.match(k) and k in models.REGISTRY:
            out.add(k)
    return frozenset(out)


def from_env(raw: str | None) -> frozenset[str] | None:
    """``BIRD_MODELS_ENABLED``: unset or blank → None (every model on); ``none`` → none; else the listed keys."""
    raw = (raw or "").strip().lower()
    if not raw:
        return None
    if raw in ("none", "0", "off"):
        return frozenset()
    return clean(raw.split(","))


class ModelSwitch:
    """The set of models switched on, or None (no choice made: all on). ``rpc(name, args)`` reaches Bird's database
    with the secret key (attached once accounts are built); without it the choice stays in this process."""

    def __init__(self, env: frozenset[str] | None = None, *, ttl: float = TTL_S, monotonic=time.monotonic):
        self.env = env
        self.ttl, self.monotonic = ttl, monotonic
        self.rpc: Callable[[str, dict], object] | None = None
        self._value: frozenset[str] | None = env
        self._at = -1e18
        self._lookup = ""
        self._confirmed = True
        self._lock = threading.Lock()
        self._writers = threading.Lock()
        self._revision = 0

    def attach(self, rpc) -> None:
        with self._lock:
            self.rpc = rpc
            self._at = -1e18
            self._lookup = "" if rpc is None else "probing"
            self._confirmed = rpc is None
            self._revision += 1
            # A cold or failed read cannot authorise external inference on behalf of the owner.
            defaults = frozenset(models.REGISTRY) if self.env is None else self.env
            self._value = defaults - models.EXTERNAL_KEYS if rpc is not None else self.env

    @property
    def shared(self) -> bool:
        """The choice reaches every instance (it is in Bird's database)."""
        return self.rpc is not None

    @property
    def initial_lookup(self) -> str:
        """Only the first unconfirmed selection. A failed refresh leaves a known choice in place."""
        with self._lock:
            return "" if self._confirmed else self._lookup

    def _read(self, out) -> frozenset[str] | None:
        if not isinstance(out, dict) or "enabled" not in out:
            raise SwitchUnavailable("unexpected answer")
        got = out.get("enabled")
        if got is None:
            return self.env  # never chosen in the console: the deployment's own setting, else every model
        if not isinstance(got, list):
            raise SwitchUnavailable("unexpected answer")
        keys = clean(got)
        if got and not keys:
            raise SwitchUnavailable("unknown selection")
        return keys

    def enabled(self, *, fresh: bool = False) -> frozenset[str] | None:
        """Chat uses the cache. The console needs a confirmed read before editing the whole list."""
        rpc = self.rpc
        if rpc is None:
            return self._value
        with self._lock:
            ttl = min(self.ttl, READ_RETRY_S) if self._lookup == "down" else self.ttl
            if not fresh and self.monotonic() - self._at < ttl:
                return self._value
            self._at = self.monotonic()
            self._lookup = "probing"
            self._revision += 1
            revision = self._revision
        try:
            value = self._read(rpc("bird_models_enabled", {"op": "get", "keys": None}))
        except Exception:  # noqa: BLE001 - the last value seen stays; never an error on the chat's path
            with self._lock:
                if revision == self._revision:
                    self._at = self.monotonic()
                    self._lookup = "down"
            if fresh:
                raise SwitchUnavailable("read unavailable") from None
            return self._value
        with self._lock:
            # An in-flight chat read must never undo a newer selection.
            if revision == self._revision:
                self._value = value
                self._lookup = ""
                self._confirmed = True
            elif fresh:
                raise SwitchUnavailable("read superseded")
            return self._value

    def selection(self, configured: Iterable[str]) -> str:
        """One snapshot for the public status, distinct from the fail-closed routing value.

        A cold worker can only have deployment-local routes (see attach). A warm worker
        can keep serving its last selection on a failed refresh, but cannot claim a stale shutdown.
        """
        self.enabled()
        with self._lock:
            if self._value is None or not self._value.isdisjoint(configured):
                return "ready"
            return self._lookup or "off"

    def on(self, key: str) -> bool:
        got = self.enabled()
        return got is None or key in got

    def set(self, keys: Iterable[str], *, previous: Iterable[str] | None = None,
            hidden: frozenset[str] = frozenset()) -> frozenset[str]:
        """Switch on exactly ``keys``, including none. Guard stale tabs without blocking chat reads."""
        with self._writers:
            value = clean(keys) - hidden
            if previous is not None or hidden:
                current = self.enabled(fresh=True)
                visible = (set(models.REGISTRY) if current is None else current) - hidden
                if previous is not None and set(previous) != visible:
                    raise SwitchConflict
                if current is not None:
                    value |= current & hidden  # retain explicit choices of other deployments
            return self._save(value)

    def _save(self, value: frozenset[str]) -> frozenset[str]:
        if self.rpc is not None:
            try:
                out = self.rpc("bird_models_enabled", {"op": "set", "keys": sorted(value)})
            except Exception:  # noqa: BLE001 - the store's words never go upward
                raise SwitchUnavailable("store unreachable") from None
            ack = out.get("enabled") if isinstance(out, dict) else None
            if not isinstance(ack, list) or not all(isinstance(k, str) for k in ack) or set(ack) != value:
                raise SwitchUnavailable("unexpected answer")
        with self._lock:
            self._revision += 1
            self._value, self._at = value, self.monotonic()
            self._lookup = ""
            self._confirmed = True
        return value
