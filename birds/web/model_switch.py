"""Which hosted models are switched on (docs/MODELS.md « Activer les modèles »): the owner chooses them in the console
(/admin, « Modèles »). A model switched off is never used, never woken, never a fallback; the page still lists it,
« En réserve ».

Where the choice lives, so that every serverless instance follows it:

- **Bird's database** (``public.bird_models_enabled``, deploy/supabase/migrations/0015_models_enabled.sql, the
  server's secret key): written by the console, read by each instance at most every ``TTL_S`` seconds. A read that
  fails keeps the last value seen (never a sudden « all on » that would wake a paused machine);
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
_KEY = re.compile(r"^[a-z0-9-]{1,40}$")


class SwitchUnavailable(Exception):
    """The database did not take the choice: nothing changed (the console says so and the owner retries)."""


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
        self._lock = threading.Lock()

    def attach(self, rpc) -> None:
        self.rpc = rpc
        self._at = -1e18

    @property
    def shared(self) -> bool:
        """The choice reaches every instance (it is in Bird's database)."""
        return self.rpc is not None

    def _read(self, out) -> frozenset[str] | None:
        if not isinstance(out, dict) or "enabled" not in out:
            raise SwitchUnavailable("unexpected answer")
        got = out.get("enabled")
        if got is None:
            return self.env  # never chosen in the console: the deployment's own setting, else every model
        if not isinstance(got, list):
            raise SwitchUnavailable("unexpected answer")
        return clean(got)

    def enabled(self) -> frozenset[str] | None:
        rpc = self.rpc
        if rpc is None:
            return self._value
        with self._lock:
            if self.monotonic() - self._at < self.ttl:
                return self._value
            self._at = self.monotonic()  # one read per TTL, even when it fails (never a storm on a slow database)
        try:
            value = self._read(rpc("bird_models_enabled", {"op": "get", "keys": None}))
        except Exception:  # noqa: BLE001 - the last value seen stays; never an error on the chat's path
            return self._value
        with self._lock:
            self._value = value
        return value

    def on(self, key: str) -> bool:
        got = self.enabled()
        return got is None or key in got

    def set(self, keys: Iterable[str]) -> frozenset[str]:
        """Switch on exactly ``keys`` (an empty set is allowed: Bird then says it is in beta, back very soon)."""
        value = clean(keys)
        if self.rpc is not None:
            try:
                out = self.rpc("bird_models_enabled", {"op": "set", "keys": sorted(value)})
            except Exception:  # noqa: BLE001 - the store's words never go upward
                raise SwitchUnavailable("store unreachable") from None
            value = self._read(out)
            if value is None:
                raise SwitchUnavailable("unexpected answer")
        with self._lock:
            self._value, self._at = value, self.monotonic()
        return value
