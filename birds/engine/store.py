"""The store of one engine turn (DESIGN § 3.2): its session, Bird's tool calls with their cards, and their files.

Why a store: the engine's MCP calls and the chat's stream do not run on the same instance (serverless), and the chat
draws a card from a tool's RESULT, never from the model's text. Every call Bird's MCP server runs leaves a **call
record** under (turn id, call id): the tool, its arguments as a log may show them, its status, the step's ``info``
(the card, its sources), the charts, widgets, drafts, pages and pictures it produced, the text the model got. The
chat reads it by the call id the engine's stream names (``tool_use.id``, M2) and builds the card with the same code
as today (``execute.cards``).

- **Sealed**: every body is AES-256-GCM (``workspace.crypto``, ``BIRD_DATA_KEY``), the associated data binding the
  owner's key, the kind and the record's id: a row copied under another turn or another account does not open.
  The database holds ciphertext, sizes, statuses and dates.
- **24 hours**, then purged (``purge``); a session's token lasts 2 h at most (``session.MAX_TTL``).
- **25 MB of files per turn** (``modes.Budget.file_bytes``): past it a tool answers a calm refusal.
- **One effect at a time**: the tools that act (a file made, a draft, a memory forgotten) of one turn hold a lease
  (``effect_lock``); reads run side by side, and the session's state is merged with a version check (``update``).

``MemoryCalls`` is the contract in memory (tests, one process, a local install); ``SupabaseCalls`` calls the single
entry ``public.bird_engine_calls(op, args)`` of migration 0026 (``service_role`` only). The raw stores move opaque
base64 bodies; ``EngineStore`` seals and opens them.
"""

from __future__ import annotations

import base64
import json
import re
import threading
import time
from collections import OrderedDict
from contextlib import contextmanager
from typing import Protocol

from birds.web.workspace import crypto

OPS = ("session_put", "session_get", "session_cas", "revoke", "call_put", "call_get", "call_list", "file_put",
       "file_get", "lock", "unlock", "hit", "wipe_owner", "purge")  # fmt: skip
TID = re.compile(r"^[a-z2-7]{26}$")
CALL_ID = re.compile(r"^[A-Za-z0-9_.:\-]{1,96}$")
FKEY = re.compile(r"^[a-f0-9]{16,64}$")
OWNER = re.compile(r"^[a-z]{1,4}-[a-f0-9]{16,64}$")
KEEP_S = 24 * 3600  # rows of a turn are kept this long, then purged
UPLOAD_GRACE_S = 120  # an expired chat upload stays this long, for a read that started in time
MAX_BODY = 6_000_000  # characters of one sealed body (base64): a call record, a session
MAX_FILE = 25_000_000  # bytes of one file before sealing
STATUSES = ("done", "error", "pending", "denied")


class StoreError(RuntimeError):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class Calls(Protocol):
    def call(self, op: str, args: dict) -> dict: ...


def _need(args: dict, key: str, rx: re.Pattern) -> str:
    v = args.get(key)
    if not isinstance(v, str) or not rx.match(v):
        raise StoreError("bad_request")
    return v


class MemoryCalls:
    """The SQL function's contract in memory: versions, insert-only call records (a pending one may be replaced),
    the per-turn file budget, a lease per turn, a one-minute window of calls."""

    def __init__(self, clock=time.time):
        self._lock = threading.Lock()
        self.clock = clock
        self.sessions: dict[str, dict] = {}
        self.calls: dict[tuple[str, str], dict] = {}
        self.files: dict[tuple[str, str], dict] = {}
        self.leases: dict[str, tuple[str, float]] = {}
        self.hits: dict[str, list[float]] = {}

    def call(self, op: str, args: dict) -> dict:  # noqa: C901 - one branch per operation, like the SQL
        if op not in OPS:
            raise StoreError("bad_request")
        args = args if isinstance(args, dict) else {}
        now = self.clock()
        with self._lock:
            if op == "purge":
                return {"ok": True, "removed": self._purge(now)}
            if op == "wipe_owner":
                owner = _need(args, "owner", OWNER)
                gone = [t for t, s in self.sessions.items() if s["owner"] == owner]
                for t in gone:
                    self._drop(t)
                return {"ok": True}
            tid = _need(args, "tid", TID)
            s = self.sessions.get(tid)
            if op == "session_put":
                self._purge(now)  # a turn's rows go 24 hours after it started (the SQL does the same)
                s = self.sessions.get(tid)
                if s is not None:
                    raise StoreError("exists")
                body = str(args.get("body") or "")
                if len(body) > MAX_BODY:
                    raise StoreError("bad_request")
                self.sessions[tid] = {"tid": tid, "owner": _need(args, "owner", OWNER), "key_id": args.get("key_id"),
                                      "body": body, "version": 1, "exp": int(args.get("exp") or 0),
                                      "revoked": False, "created": now}  # fmt: skip
                return {"ok": True, "version": 1}
            if s is None:
                raise StoreError("not_found")
            if op == "session_get":
                return {k: s[k] for k in ("tid", "owner", "key_id", "body", "version", "exp", "revoked")}
            if op == "session_cas":
                if int(args.get("version") or -1) != s["version"]:
                    raise StoreError("version_conflict")
                body = str(args.get("body") or "")
                if len(body) > MAX_BODY:
                    raise StoreError("bad_request")
                s.update(key_id=args.get("key_id"), body=body, version=s["version"] + 1)
                return {"ok": True, "version": s["version"]}
            if op == "revoke":
                s["revoked"] = True
                self.leases.pop(tid, None)
                return {"ok": True}
            if op == "call_put":
                cid = _need(args, "call_id", CALL_ID)
                cur = self.calls.get((tid, cid))
                status = args.get("status") if args.get("status") in STATUSES else "done"
                if cur is not None and not (args.get("replace") and cur["status"] == "pending"):
                    raise StoreError("exists")
                body = str(args.get("body") or "")
                if len(body) > MAX_BODY:
                    raise StoreError("bad_request")
                self.calls[(tid, cid)] = {"call_id": cid, "owner": s["owner"], "key_id": args.get("key_id"),
                                          "body": body, "status": status,
                                          "created": cur["created"] if cur else now}  # fmt: skip
                return {"ok": True}
            if op == "call_get":
                cid = _need(args, "call_id", CALL_ID)
                r = self.calls.get((tid, cid))
                if r is None:
                    raise StoreError("not_found")
                return dict(r)
            if op == "call_list":
                rows = sorted((r for (t, _), r in self.calls.items() if t == tid), key=lambda r: r["created"])
                return {"items": [{"call_id": r["call_id"], "status": r["status"], "created": r["created"]}
                                  for r in rows]}  # fmt: skip
            if op == "file_put":
                fkey = _need(args, "fkey", FKEY)
                size = int(args.get("size") or 0)
                limit = int(args.get("limit") or 0)
                used = sum(f["size"] for (t, k), f in self.files.items() if t == tid and k != fkey)
                if size < 0 or (limit and used + size > limit):
                    raise StoreError("limit_bytes")
                self.files[(tid, fkey)] = {"key_id": args.get("key_id"), "body": str(args.get("body") or ""),
                                           "size": size}  # fmt: skip
                return {"ok": True, "total": used + size}
            if op == "file_get":
                f = self.files.get((tid, _need(args, "fkey", FKEY)))
                if f is None:
                    raise StoreError("not_found")
                return dict(f)
            if op == "lock":
                holder = _need(args, "holder", CALL_ID)
                cur = self.leases.get(tid)
                if cur is not None and cur[0] != holder and cur[1] > now:
                    raise StoreError("busy")
                self.leases[tid] = (holder, now + max(1, min(600, int(args.get("ttl") or 180))))
                return {"ok": True}
            if op == "unlock":
                holder = _need(args, "holder", CALL_ID)
                if self.leases.get(tid, ("",))[0] == holder:
                    self.leases.pop(tid, None)
                return {"ok": True}
            if op == "hit":
                limit = int(args.get("limit") or 0)
                window = [t for t in self.hits.get(tid, []) if now - t < 60]
                if limit and len(window) >= limit:
                    self.hits[tid] = window
                    raise StoreError("rate_limited")
                window.append(now)
                self.hits[tid] = window
                return {"ok": True, "count": len(window)}
        raise StoreError("bad_request")

    def _drop(self, tid: str) -> None:
        self.sessions.pop(tid, None)
        self.leases.pop(tid, None)
        self.hits.pop(tid, None)
        for k in [k for k in self.calls if k[0] == tid]:
            self.calls.pop(k, None)
        for k in [k for k in self.files if k[0] == tid]:
            self.files.pop(k, None)

    def _purge(self, now: float) -> int:
        # A chat document's sealed copy (owner ``up-``) goes at its expiry, not a day later (migration 20261216120000).
        old = [t for t, s in self.sessions.items() if now - s["created"] > KEEP_S
               or (s["owner"].startswith("up-") and s["exp"] < now - UPLOAD_GRACE_S)]  # fmt: skip
        for t in old:
            self._drop(t)
        return len(old)


class SupabaseCalls:
    """``public.bird_engine_calls(op, args)`` (migration 0026), with the server's secret key only."""

    def __init__(self, url: str, key: str, *, client=None, timeout: float = 6.0):
        if not url.lower().startswith("https://") or not key:
            raise ValueError("the engine store needs an https URL and a secret key")
        self.url, self._key, self.timeout, self._client = url.rstrip("/"), key, timeout, client

    def _http(self):
        if self._client is None:
            import httpx

            self._client = httpx.Client(timeout=self.timeout, follow_redirects=False, trust_env=False)
        return self._client

    def call(self, op: str, args: dict) -> dict:
        if op not in OPS:
            raise StoreError("bad_request")
        try:
            r = self._http().post(self.url + "/rest/v1/rpc/bird_engine_calls", json={"op": op, "args": args},
                                  headers={"apikey": self._key, "Authorization": f"Bearer {self._key}"},
                                  timeout=self.timeout)  # fmt: skip
        except Exception:  # noqa: BLE001 - never the details (an address, a key) to a caller
            raise StoreError("store_unreachable") from None
        if r.status_code != 200:
            code = "store_error"
            try:
                msg = str((r.json() or {}).get("message") or "")
            except ValueError:
                msg = ""
            for known in ("not_found", "exists", "version_conflict", "limit_bytes", "busy", "rate_limited",
                          "bad_request"):  # fmt: skip
                if known in msg:
                    code = known
                    break
            raise StoreError(code)
        out = r.json()
        if not isinstance(out, dict):
            raise StoreError("store_error")
        return out


# ---------------------------------------------------------------- sealing over a raw store

PLAIN = "plain"  # key id of a body kept in clear: in memory only, never with SupabaseCalls (``EngineStore``)


class EngineStore:
    """Seals and opens what the raw store keeps. ``ring`` None is allowed with ``MemoryCalls`` only (one process,
    nothing written to disk): every database row is ciphertext."""

    def __init__(self, raw: Calls, ring: crypto.Keyring | None = None, *, cache_bytes: int = 64_000_000):
        if ring is None and not isinstance(raw, MemoryCalls):
            raise ValueError("a shared engine store needs BIRD_DATA_KEY: its rows are sealed")
        self.raw, self.ring = raw, ring
        self._cache: OrderedDict[tuple[str, str], bytes] = OrderedDict()
        self._cache_bytes, self._cache_used = cache_bytes, 0
        self._cache_lock = threading.Lock()

    # -- sealing
    def _seal(self, obj, owner: str, kind: str, rid: str) -> tuple[str, str]:
        if self.ring is None:
            return PLAIN, base64.b64encode(json.dumps(obj, ensure_ascii=False).encode("utf-8")).decode("ascii")
        kid, blob = crypto.seal(self.ring, obj, uid=owner, kind=kind, rid=rid)
        return kid, crypto.b64(blob)

    def _open(self, kid: str, body: str, owner: str, kind: str, rid: str):
        if kid == PLAIN:
            if self.ring is not None:
                raise StoreError("unreadable")  # a clear row in a sealed store: never trusted
            return json.loads(base64.b64decode(body or "").decode("utf-8"))
        if self.ring is None:
            raise StoreError("unreadable")
        try:
            return crypto.open_(self.ring, kid, crypto.unb64(body), uid=owner, kind=kind, rid=rid)
        except crypto.SealError:
            raise StoreError("unreadable") from None

    # -- sessions
    def create_session(self, rec: dict) -> None:
        kid, body = self._seal(rec, rec["owner"], "engine_session", rec["tid"])
        self.raw.call("session_put", {"tid": rec["tid"], "owner": rec["owner"], "key_id": kid, "body": body,
                                      "exp": int(rec["exp"])})  # fmt: skip

    def load_session(self, tid: str) -> tuple[dict, int, bool]:
        """(record, version, revoked). ``StoreError("not_found")`` when the turn is unknown or purged."""
        row = self.raw.call("session_get", {"tid": tid})
        rec = self._open(row.get("key_id") or "", row.get("body") or "", str(row.get("owner") or ""),
                         "engine_session", tid)  # fmt: skip
        if not isinstance(rec, dict) or rec.get("tid") != tid or rec.get("owner") != row.get("owner"):
            raise StoreError("unreadable")
        return rec, int(row.get("version") or 1), bool(row.get("revoked"))

    def update_session(self, tid: str, change, retries: int = 8) -> dict:
        """Read, ``change(record)`` (returns the new record), write if nobody wrote in between; else again. The
        change must be a merge (a counter added, a flag or-ed, a list appended): it may run more than once."""
        for _ in range(max(1, retries)):
            rec, version, revoked = self.load_session(tid)
            if revoked:
                raise StoreError("revoked")
            new = change(json.loads(json.dumps(rec)))
            kid, body = self._seal(new, rec["owner"], "engine_session", tid)
            try:
                self.raw.call("session_cas", {"tid": tid, "version": version, "key_id": kid, "body": body})
                return new
            except StoreError as e:
                if e.code != "version_conflict":
                    raise
                time.sleep(0.02)
        raise StoreError("version_conflict")

    def revoke(self, tid: str) -> None:
        try:
            self.raw.call("revoke", {"tid": tid})
        except StoreError as e:
            if e.code != "not_found":
                raise

    # -- call records
    def put_call(self, owner: str, tid: str, call_id: str, rec: dict, *, replace: bool = False) -> bool:
        """False when a record already exists for this call (a retried call: the first result stands)."""
        kid, body = self._seal(rec, owner, "engine_call", f"{tid}/{call_id}")
        try:
            self.raw.call("call_put", {"tid": tid, "call_id": call_id, "key_id": kid, "body": body,
                                       "status": rec.get("status") if rec.get("status") in STATUSES else "done",
                                       "replace": bool(replace)})  # fmt: skip
        except StoreError as e:
            if e.code == "exists":
                return False
            raise
        return True

    def get_call(self, owner: str, tid: str, call_id: str) -> dict | None:
        try:
            row = self.raw.call("call_get", {"tid": tid, "call_id": call_id})
        except StoreError as e:
            if e.code == "not_found":
                return None
            raise
        if row.get("owner") not in (None, owner):
            return None  # another account's turn: never opened
        return self._open(row.get("key_id") or "", row.get("body") or "", owner, "engine_call", f"{tid}/{call_id}")

    def list_calls(self, tid: str) -> list[dict]:
        return list(self.raw.call("call_list", {"tid": tid}).get("items") or [])

    # -- files
    def put_file(self, owner: str, tid: str, fkey: str, data: bytes, limit: int) -> None:
        if len(data) > MAX_FILE:
            raise StoreError("limit_bytes")
        if self.ring is None:
            kid, body = PLAIN, base64.b64encode(bytes(data)).decode("ascii")
        else:
            kid, blob = crypto.seal_bytes(self.ring, bytes(data), uid=owner, kind="engine_file", rid=f"{tid}/{fkey}")
            body = crypto.b64(blob)
        self.raw.call("file_put", {"tid": tid, "fkey": fkey, "key_id": kid, "body": body, "size": len(data),
                                   "limit": int(limit)})  # fmt: skip
        self._remember((tid, fkey), bytes(data))

    def get_file(self, owner: str, tid: str, fkey: str) -> bytes:
        with self._cache_lock:
            hit = self._cache.get((tid, fkey))
            if hit is not None:
                self._cache.move_to_end((tid, fkey))
                return hit
        row = self.raw.call("file_get", {"tid": tid, "fkey": fkey})
        kid, body = row.get("key_id") or "", row.get("body") or ""
        if kid == PLAIN:
            if self.ring is not None:
                raise StoreError("unreadable")
            data = base64.b64decode(body)
        else:
            if self.ring is None:
                raise StoreError("unreadable")
            try:
                data = crypto.open_bytes(self.ring, kid, crypto.unb64(body), uid=owner, kind="engine_file",
                                         rid=f"{tid}/{fkey}", limit=MAX_FILE)  # fmt: skip
            except crypto.SealError:
                raise StoreError("unreadable") from None
        self._remember((tid, fkey), data)
        return data

    def _remember(self, key: tuple[str, str], data: bytes) -> None:
        if len(data) > self._cache_bytes // 4:
            return
        with self._cache_lock:
            if key in self._cache:
                self._cache_used -= len(self._cache.pop(key))
            self._cache[key] = data
            self._cache_used += len(data)
            while self._cache_used > self._cache_bytes and self._cache:
                _, old = self._cache.popitem(last=False)
                self._cache_used -= len(old)

    # -- limits
    def hit(self, tid: str, per_minute: int) -> bool:
        try:
            self.raw.call("hit", {"tid": tid, "limit": int(per_minute)})
        except StoreError as e:
            if e.code == "rate_limited":
                return False
            raise
        return True

    @contextmanager
    def effect_lock(self, tid: str, holder: str, *, ttl: int = 180, wait: float = 30.0, clock=time.monotonic):
        """One acting tool of a turn at a time: a lease in the store (it expires on its own if an instance dies)."""
        end = clock() + wait
        while True:
            try:
                self.raw.call("lock", {"tid": tid, "holder": holder, "ttl": ttl})
                break
            except StoreError as e:
                if e.code != "busy" or clock() >= end:
                    raise
                time.sleep(0.1)
        try:
            yield
        finally:
            try:
                self.raw.call("unlock", {"tid": tid, "holder": holder})
            except StoreError:
                pass  # the lease ends by itself

    def wipe_owner(self, owner: str) -> None:
        """An account or its conversations deleted: every turn of that owner goes at once (not in 24 h)."""
        self.raw.call("wipe_owner", {"owner": owner})

    def purge(self) -> int:
        return int(self.raw.call("purge", {}).get("removed") or 0)


def from_settings(s, ring: crypto.Keyring | None = None) -> EngineStore | None:
    """The shared store when Supabase and ``BIRD_DATA_KEY`` are configured; None otherwise (the caller decides
    whether a process-local ``MemoryCalls`` is acceptable: never on a serverless host)."""
    ring = ring if ring is not None else crypto.Keyring.from_env()
    if ring is None or not getattr(s, "supabase_url", None) or not getattr(s, "supabase_secret_key", None):
        return None
    try:
        return EngineStore(SupabaseCalls(s.supabase_url, s.supabase_secret_key), ring)
    except ValueError:
        return None
