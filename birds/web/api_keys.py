"""API keys of the Bird API (docs/API.md « Authentification et sécurité »).

* Format: ``bird_sk_live_`` or ``bird_sk_test_`` + ``secrets.token_urlsafe(32)`` (43 characters). Shown once.
* Stored: ``HMAC-SHA256(BIRD_API_KEY_PEPPER, key)`` in hex, never the key: a leaked table does not let anyone test
  keys without the pepper, which lives only on the server. A readable prefix (``bird_sk_live_Ab3x``) names the key
  in the interface, the ledger and the logs.
* Checked: by hash through ``public.bird_api_key_check`` (Supabase), cached in this process for 60 s, so a revoked
  key stops working within 60 s. Static test-key hashes (``BIRD_API_TEST_KEY_HASHES``) let CI and staging call the
  API without a database; a test key is never billed.
* Never logged: neither the key nor its hash.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import threading
import time
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Protocol

from .wallet import BillingUnavailable, SupabaseRpc

LIVE, TEST = "bird_sk_live_", "bird_sk_test_"
KEY_RE = re.compile(r"^bird_sk_(live|test)_[A-Za-z0-9_-]{43}$")
PREFIX_CHARS = len(LIVE) + 4  # « bird_sk_live_Ab3x »
MAX_ACTIVE_KEYS = 5
CACHE_TTL_S = 60.0
CACHE_MAX = 5000  # keys in use, least recently used evicted first
MISSES_MAX = 2000  # unknown keys (negative answers), in their own LRU


def new_key(mode: str = "live") -> str:
    return (TEST if mode == "test" else LIVE) + secrets.token_urlsafe(32)


def key_hash(pepper: bytes | str, key: str) -> str:
    pep = pepper.encode("utf-8") if isinstance(pepper, str) else pepper
    return hmac.new(pep, key.encode("utf-8"), hashlib.sha256).hexdigest()


def prefix_of(key: str) -> str:
    return key[:PREFIX_CHARS]


def mode_of(key: str) -> str | None:
    m = KEY_RE.match(key or "")
    return m.group(1) if m else None


@dataclass
class KeyInfo:
    known: bool
    revoked: bool = False
    expired: bool = False
    beta: bool = False
    owner: str = ""
    key_id: str = ""
    prefix: str = ""
    mode: str = "live"
    rate_per_min: int | None = None
    daily_cap: int | None = None
    label: str | None = None
    created_at: str | None = None

    @classmethod
    def of(cls, d: dict) -> KeyInfo:
        if not isinstance(d, dict) or not d.get("known"):
            return cls(known=False)
        return cls(
            known=True,
            revoked=bool(d.get("revoked")),
            expired=bool(d.get("expired")),
            beta=bool(d.get("beta")),
            owner=str(d.get("owner") or ""),
            key_id=str(d.get("key_id") or ""),
            prefix=str(d.get("prefix") or ""),
            mode="test" if d.get("mode") == "test" else "live",
            rate_per_min=d.get("rate_per_min") if isinstance(d.get("rate_per_min"), int) else None,
            daily_cap=d.get("daily_cap") if isinstance(d.get("daily_cap"), int) else None,
            label=d.get("label"),
            created_at=str(d["created_at"]) if d.get("created_at") else None,
        )


class KeyStore(Protocol):
    def check(self, hash_: str) -> dict: ...
    def issue(self, uid: str, hash_: str, prefix: str, label: str | None, mode: str, expires_at: str | None) -> dict: ...
    def revoke(self, uid: str, key_id: str) -> bool: ...
    def status(self, uid: str) -> dict: ...
    def request_access(self, uid: str, use_case: str | None, lang: str) -> str: ...


class SupabaseKeyStore:
    def __init__(self, rpc: SupabaseRpc):
        self.rpc = rpc

    def _obj(self, name: str, args: dict) -> dict:
        out = self.rpc(name, args)
        if not isinstance(out, dict):
            raise BillingUnavailable("unexpected store answer")
        return out

    def check(self, hash_: str) -> dict:
        return self._obj("bird_api_key_check", {"hash": hash_})

    def issue(self, uid, hash_, prefix, label, mode, expires_at) -> dict:
        return self._obj("bird_api_key_issue", {"uid": uid, "hash": hash_, "prefix": prefix, "label": label,
                                                "mode": mode, "expires_at": expires_at})  # fmt: skip

    def revoke(self, uid: str, key_id: str) -> bool:
        return bool(self.rpc("bird_api_key_revoke", {"uid": uid, "key_id": key_id}))

    def status(self, uid: str) -> dict:
        return self._obj("bird_api_status", {"uid": uid})

    def request_access(self, uid: str, use_case: str | None, lang: str) -> str:
        return str(self.rpc("bird_api_request_access", {"uid": uid, "use_case": use_case, "lang": lang}))


@dataclass
class MemoryKeyStore:
    """The same contract as the SQL functions (tests, a local server). ``beta``: the owners on the allowlist."""

    beta: set[str] = field(default_factory=set)
    keys: dict[str, dict] = field(default_factory=dict)  # id -> row
    waitlist: dict[str, dict] = field(default_factory=dict)
    down: bool = False
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def _up(self) -> None:
        if self.down:
            raise BillingUnavailable("store unreachable")

    def check(self, hash_: str) -> dict:
        with self._lock:
            self._up()
            row = next((r for r in self.keys.values() if hmac.compare_digest(r["key_hash"], hash_)), None)
            if row is None:
                return {"known": False}
            row["last_used_on"] = time.strftime("%Y-%m-%d")
            exp = row.get("expires_at")
            return {"known": True, "revoked": row.get("revoked_at") is not None,
                    "expired": exp is not None and exp <= time.time(), "beta": row["owner"] in self.beta,
                    "owner": row["owner"], "key_id": row["id"], "prefix": row["prefix"], "mode": row["mode"],
                    "rate_per_min": row.get("rate_per_min"), "daily_cap": row.get("daily_cap")}  # fmt: skip

    def issue(self, uid, hash_, prefix, label, mode, expires_at) -> dict:
        with self._lock:
            self._up()
            if uid not in self.beta:
                return {"ok": False, "code": "beta_required"}
            active = [r for r in self.keys.values() if r["owner"] == uid and r.get("revoked_at") is None]
            if len(active) >= MAX_ACTIVE_KEYS:
                return {"ok": False, "code": "too_many_keys"}
            kid = str(uuid.uuid4())
            row = {"id": kid, "owner": uid, "key_hash": hash_, "prefix": prefix, "label": label,
                   "mode": "test" if mode == "test" else "live", "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                   "expires_at": _epoch(expires_at),
                   "revoked_at": None, "last_used_on": None}  # fmt: skip
            self.keys[kid] = row
            return {"ok": True, **{k: row[k] for k in ("id", "prefix", "label", "mode", "created_at")},
                    "expires_at": expires_at}  # fmt: skip

    def revoke(self, uid: str, key_id: str) -> bool:
        with self._lock:
            self._up()
            row = self.keys.get(key_id)
            if row is None or row["owner"] != uid:
                return False
            row["revoked_at"] = row["revoked_at"] or time.time()
            return True

    def status(self, uid: str) -> dict:
        with self._lock:
            self._up()
            keys = [{k: r.get(k) for k in ("id", "prefix", "label", "mode", "created_at", "last_used_on",
                                            "expires_at", "revoked_at", "daily_cap", "rate_per_min")}
                    for r in self.keys.values() if r["owner"] == uid]  # fmt: skip
            return {"beta": uid in self.beta, "requested": uid in self.waitlist, "keys": keys[::-1]}

    def request_access(self, uid: str, use_case: str | None, lang: str) -> str:
        with self._lock:
            self._up()
            self.waitlist.setdefault(uid, {"use_case": use_case, "lang": lang, "at": time.time()})
            return "requested"


def _epoch(value) -> float | None:
    """An ISO 8601 UTC instant (or epoch seconds) as epoch seconds; None when absent."""
    import calendar

    if isinstance(value, int | float):
        return float(value)
    if isinstance(value, str) and value:
        return float(calendar.timegm(time.strptime(value[:19], "%Y-%m-%dT%H:%M:%S")))
    return None


class KeyChecker:
    """Hash, then look up (cache of 60 s, then the store). Static test-key hashes need no store."""

    def __init__(self, store: KeyStore | None, pepper: bytes | str | None, *, test_hashes=(), ttl: float = CACHE_TTL_S,
                 clock=time.monotonic):  # fmt: skip
        self.store, self.pepper, self.ttl, self.clock = store, pepper, ttl, clock
        self.test_hashes = tuple(h for h in test_hashes if re.fullmatch(r"[0-9a-f]{64}", h or ""))
        # two bounded LRUs: made-up keys (negative answers) can never evict the keys in use
        self._cache: OrderedDict[str, tuple[float, KeyInfo]] = OrderedDict()
        self._misses: OrderedDict[str, tuple[float, KeyInfo]] = OrderedDict()
        self._lock = threading.Lock()

    def check(self, key: str) -> KeyInfo:
        """KeyInfo(known=False) for an unknown or malformed key; raises BillingUnavailable when the store fails."""
        if not self.pepper or mode_of(key) is None:
            return KeyInfo(known=False)
        h = key_hash(self.pepper, key)
        if mode_of(key) == "test" and any(hmac.compare_digest(h, t) for t in self.test_hashes):
            return KeyInfo(known=True, beta=True, owner="test-static", key_id="test-" + h[:12], prefix=prefix_of(key),
                           mode="test")  # fmt: skip
        now = self.clock()
        with self._lock:
            for cache in (self._cache, self._misses):
                hit = cache.get(h)
                if hit is not None and now - hit[0] < self.ttl:
                    cache.move_to_end(h)
                    return hit[1]
        if self.store is None:
            return KeyInfo(known=False)
        info = KeyInfo.of(self.store.check(h))
        with self._lock:
            cache, cap = (self._cache, CACHE_MAX) if info.known else (self._misses, MISSES_MAX)
            cache[h] = (now, info)
            cache.move_to_end(h)
            while len(cache) > cap:
                cache.popitem(last=False)
        return info

    def forget_all(self) -> None:
        """The owner revoked an address's API beta (the console): every cached answer of this process is dropped."""
        with self._lock:
            self._cache.clear()
            self._misses.clear()

    def forget_owner(self, owner: str) -> None:
        """A revocation made in this process takes effect here at once (other instances: within the TTL)."""
        with self._lock:
            for h in [h for h, (_, i) in self._cache.items() if i.owner == owner]:
                del self._cache[h]


def store_from(s) -> KeyStore | None:
    try:
        if getattr(s, "supabase_url", None) and getattr(s, "supabase_secret_key", None):
            return SupabaseKeyStore(SupabaseRpc(s.supabase_url, s.supabase_secret_key))
    except ValueError:
        return None
    return None
