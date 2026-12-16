"""Where an account's environment policies and its Atelier machines are recorded: Bird's database, tables
``bird.environments`` and ``bird.environment_machines`` (private schema, row level security on and no policy),
reached only by the server with the secret key through one security-definer function,
``public.bird_environments(op, owner, args)`` (``deploy/supabase/migrations/0022_environments.sql``). The same
mechanism as the chat connectors (``birds/web/studio/chat_store.py``).

Policies: ``list``, ``save``, ``delete``. Machines (one row per account + project; the web server keeps no state
between two requests, so the row is the only memory of a machine): ``machine_get``, ``machine_claim`` (atomic: the
per-account cap, the fleet cap and « somebody else is already preparing it » are decided in one statement),
``machine_update`` (compare-and-set on the claim's nonce: the loser of a race never overwrites the winner; a row
that is no longer live is never brought back to « preparing » or « ready »), ``machine_touch``, ``machine_delete``
(with ``nonce``: only the observed row; migration 20261216120000), ``machine_list``, ``machine_idle`` (every account: the reaper).

The warm pool (``bird.environment_pool``, migration 0023): machines started from the golden checkpoint, runner ready,
assigned to NOBODY. ``pool_list``, ``pool_add`` (atomic: the pool's size and the fleet cap, which counts pool
machines too), ``pool_update`` (compare-and-set on the pool row's nonce), ``pool_delete`` (says whether THIS call
took the row out: a drop that finds nothing leaves the machine to the account that took it). A pool machine is taken
by ``machine_claim`` with ``pool: true``, in the same statement that checks the caps: the pool row goes, the account's
row receives the machine and the pool nonce (``pool``), from which its token is derived. A machine taken from the
pool is never given back: it is destroyed when its account's row puts it away.

No row holds a secret: a machine's token is derived from the server's key and the row's nonce
(``lifecycle.machine_token``) or, for a machine that came from the pool, the pool nonce (``lifecycle.pool_token``);
a dump of these tables opens nothing.

``MemoryStore`` keeps the same contract in memory (tests, a deployment without database: one process only).
"""

from __future__ import annotations

import copy
import re
import threading
import time
import uuid

OPS = ("list", "save", "delete", "machine_get", "machine_claim", "machine_update", "machine_touch",
       "machine_delete", "machine_list", "machine_idle", "pool_list", "pool_add", "pool_update", "pool_delete")  # fmt: skip
POOL_OPS = ("pool_list", "pool_add", "pool_update", "pool_delete")  # no account: owner is null
STATES = ("preparing", "ready", "stored", "unavailable")
POOL_STATES = ("preparing", "ready")
LIVE = ("preparing", "ready")  # what counts in a cap
MAX_POLICIES = 20
KNOWN_ERRORS = ("limit_environments", "not_found", "bad_request")
_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
_WS = re.compile(r"^[0-9a-f]{64}$")
_NONCE = re.compile(r"^[0-9a-f]{32}$")


class StoreError(RuntimeError):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def account_id(owner: str) -> str | None:
    """The account behind an owner key of the web server (``user:<uuid>``), or None: a visitor has no stored
    environment and no Atelier."""
    raw = str(owner or "")
    raw = raw[5:] if raw.startswith("user:") else raw
    return raw if _UUID.match(raw) else None


class SupabaseStore:
    def __init__(self, url: str, key: str, *, client=None, timeout: float = 6.0):
        if not url.lower().startswith("https://") or not key:
            raise ValueError("the environment store needs an https URL and a secret key")
        self.url, self._key, self.timeout, self._client = url.rstrip("/"), key, timeout, client

    def __repr__(self) -> str:  # never the key
        return f"<environments store {self.url}>"

    def _http(self):
        if self._client is None:
            import httpx

            self._client = httpx.Client(timeout=self.timeout, follow_redirects=False, trust_env=False)
        return self._client

    def call(self, op: str, owner: str | None, args: dict) -> dict:
        if op not in OPS:
            raise StoreError("bad_request")
        try:
            r = self._http().post(
                self.url + "/rest/v1/rpc/bird_environments",
                json={"op": op, "owner": owner, "args": args},
                headers={"apikey": self._key, "Authorization": f"Bearer {self._key}"},
                timeout=self.timeout,
            )
        except Exception as e:  # the database is away: the caller falls back, it never fails a turn
            if type(e).__module__.split(".")[0] in ("httpx", "httpcore"):
                raise StoreError("store_down") from None
            raise
        if r.status_code != 200:
            code = "store_error"
            try:
                msg = str((r.json() or {}).get("message") or "")
            except ValueError:
                msg = ""
            for known in KNOWN_ERRORS:
                if known in msg:
                    code = known
            raise StoreError(code)
        out = r.json()
        if not isinstance(out, dict):
            raise StoreError("store_error")
        return out


class MemoryStore:
    """The SQL function's behaviour, in memory. ``clock``: the database's ``now()``."""

    def __init__(self, clock=time.time):
        self.policies: dict[str, dict[str, dict]] = {}
        self.machines: dict[tuple[str, str], dict] = {}
        self.pool: dict[str, dict] = {}  # nonce -> pool row
        self.clock = clock
        self._lock = threading.RLock()
        self.down = False  # tests: the database is away

    def call(self, op: str, owner: str | None, args: dict) -> dict:
        if self.down:
            raise StoreError("store_down")
        if op not in OPS:
            raise StoreError("bad_request")
        args = args or {}
        with self._lock:
            now = self.clock()
            if op == "machine_idle":  # every account
                idle_s, stale_s = float(args.get("idle_s", 1800)), float(args.get("stale_s", 600))
                rows = [m for m in self.machines.values()
                        if (m["state"] == "ready" and m["last_used_at"] < now - idle_s)
                        or (m["state"] == "preparing" and m["updated_at"] < now - stale_s)]  # fmt: skip
                rows.sort(key=lambda m: m["last_used_at"])
                return {"machines": copy.deepcopy(rows[: int(args.get("limit", 50))])}
            if op in POOL_OPS:
                return self._pool(op, args, now)
            if not owner or not _UUID.match(str(owner)):
                raise StoreError("not_found")
            if op == "list":
                rows = sorted(self.policies.get(owner, {}).values(), key=lambda r: r["created_at"])
                return {"environments": copy.deepcopy(rows)}
            if op == "save":
                spec = args.get("environment")
                if not isinstance(spec, dict) or not isinstance(spec.get("id"), str):
                    raise StoreError("bad_request")
                box = self.policies.setdefault(owner, {})
                if spec["id"] not in box and len(box) >= MAX_POLICIES:
                    raise StoreError("limit_environments")
                if spec.get("scope") == "project" and any(
                        r["id"] != spec["id"] and r.get("scope") == "project" and r.get("project") == spec.get("project")
                        for r in box.values()):  # fmt: skip
                    raise StoreError("bad_request")  # one policy per project (the table's unique index)
                if spec.get("default"):
                    for r in box.values():
                        r["default"] = False
                old = box.get(spec["id"]) or {}
                box[spec["id"]] = {**copy.deepcopy(spec), "created_at": old.get("created_at") or now, "updated_at": now}
                return {"ok": True}
            if op == "delete":
                self.policies.get(owner, {}).pop(args.get("id"), None)
                return {"ok": True}
            if op == "machine_list":
                rows = sorted((m for (o, _), m in self.machines.items() if o == owner), key=lambda m: m["created_at"])
                return {"machines": copy.deepcopy(rows)}
            ws = args.get("ws")
            if not isinstance(ws, str) or not _WS.match(ws):
                raise StoreError("bad_request")
            row = self.machines.get((owner, ws))
            if op == "machine_get":
                return {"machine": copy.deepcopy(row)}
            if op == "machine_claim":
                nonce = args.get("nonce")
                if not isinstance(nonce, str) or not _NONCE.match(nonce):
                    raise StoreError("bad_request")
                stale_s = float(args.get("stale_s", 180))
                if row and not args.get("force"):
                    if row["state"] == "ready":
                        return {"claimed": False, "reason": "ready", "machine": copy.deepcopy(row)}
                    if row["state"] == "preparing" and row["updated_at"] >= now - stale_s:
                        return {"claimed": False, "reason": "preparing", "machine": copy.deepcopy(row)}
                    if row["state"] == "unavailable" and (row.get("retry_at") or 0) > now:
                        return {"claimed": False, "reason": "backoff", "machine": copy.deepcopy(row)}
                live = [m for (o, w), m in self.machines.items() if m["state"] in LIVE and (o, w) != (owner, ws)]
                if sum(1 for m in live if m["owner"] == owner) >= int(args.get("cap", 2)):
                    return {"claimed": False, "reason": "cap", "machine": copy.deepcopy(row)}
                policy = str(args.get("policy") or "")
                taken = None
                if args.get("pool"):  # the oldest ready pool machine of this policy, still young enough
                    young = now - float(args.get("pool_max_age_s", 1500))
                    fit = sorted((p for p in self.pool.values() if p["state"] == "ready" and p["policy"] == policy
                                  and p["machine_id"] and p["created_at"] >= young), key=lambda p: p["created_at"])  # fmt: skip
                    taken = fit[0] if fit else None
                # the pool counts in the fleet; a pool machine handed over changes nothing to the count
                if taken is None and len(live) + len(self.pool) >= int(args.get("fleet_cap", 40)):
                    return {"claimed": False, "reason": "fleet", "machine": copy.deepcopy(row)}
                if taken is not None:
                    del self.pool[taken["nonce"]]
                new = {"owner": owner, "ws": ws, "state": "preparing", "machine_id": (taken or {}).get("machine_id"),
                       "url": (taken or {}).get("url"), "pool": (taken or {}).get("nonce"),
                       "nonce": nonce, "policy": policy,
                       "failures": (row or {}).get("failures", 0), "retry_at": None,
                       "created_at": (row or {}).get("created_at") or now, "updated_at": now, "last_used_at": now,
                       "kept_at": now}  # fmt: skip
                self.machines[(owner, ws)] = new
                return {"claimed": True, "machine": copy.deepcopy(new), "previous": (row or {}).get("machine_id"),
                        "pooled": taken is not None}  # fmt: skip
            if op == "machine_update":
                if row is None or row["nonce"] != args.get("nonce"):
                    return {"ok": False, "machine": copy.deepcopy(row)}
                state = args.get("state", row["state"])
                if state not in STATES:
                    raise StoreError("bad_request")
                if row["state"] not in LIVE and state in LIVE:
                    # A row put away (or failed) while its machine was being created is never revived by the
                    # creator: only a claim, which checks the caps, makes a row live.
                    return {"ok": False, "machine": copy.deepcopy(row)}
                row["state"] = state
                for k in ("machine_id", "url", "pool"):
                    if k in args:
                        row[k] = args[k]
                if "failures" in args:
                    row["failures"] = int(args["failures"])
                row["retry_at"] = now + float(args["retry_s"]) if args.get("retry_s") else None
                row["updated_at"] = now
                if state == "ready":
                    row["last_used_at"] = now
                return {"ok": True, "machine": copy.deepcopy(row)}
            if op == "machine_touch":
                if row is None or row["state"] != "ready":
                    return {"ok": False}
                row["last_used_at"] = now
                if args.get("kept"):
                    row["kept_at"] = now
                return {"ok": True}
            if op == "machine_delete":
                # with ``nonce``: only the row that was observed (a replacement claimed meanwhile keeps its row)
                if "nonce" in args and row is not None and row["nonce"] != args.get("nonce"):
                    return {"ok": False}
                self.machines.pop((owner, ws), None)
                return {"ok": True}
            raise StoreError("bad_request")

    def _pool(self, op: str, args: dict, now: float) -> dict:
        if op == "pool_list":
            return {"pool": copy.deepcopy(sorted(self.pool.values(), key=lambda p: p["created_at"]))}
        nonce = args.get("nonce")
        if not isinstance(nonce, str) or not _NONCE.match(nonce):
            raise StoreError("bad_request")
        row = self.pool.get(nonce)
        if op == "pool_add":
            if row is not None:
                raise StoreError("bad_request")
            if len(self.pool) >= int(args.get("size", 2)):
                return {"added": False, "reason": "full"}
            live = sum(1 for m in self.machines.values() if m["state"] in LIVE)
            if live + len(self.pool) >= int(args.get("fleet_cap", 40)):
                return {"added": False, "reason": "fleet"}
            new = {"nonce": nonce, "state": "preparing", "machine_id": None, "url": None,
                   "policy": str(args.get("policy") or ""), "created_at": now, "updated_at": now}  # fmt: skip
            self.pool[nonce] = new
            return {"added": True, "row": copy.deepcopy(new)}
        if op == "pool_update":
            if row is None:
                return {"ok": False}
            state = args.get("state", row["state"])
            if state not in POOL_STATES:
                raise StoreError("bad_request")
            row["state"] = state
            for k in ("machine_id", "url"):
                if k in args:
                    row[k] = args[k]
            row["updated_at"] = now
            return {"ok": True, "row": copy.deepcopy(row)}
        if op == "pool_delete":  # ok: this call took the row out (False: already gone, e.g. taken by a claim)
            return {"ok": self.pool.pop(nonce, None) is not None}
        raise StoreError("bad_request")

    # tests: what `on delete cascade` does when the account goes
    def forget(self, owner: str) -> None:
        with self._lock:
            self.policies.pop(owner, None)
            for k in [k for k in self.machines if k[0] == owner]:
                del self.machines[k]


def new_account() -> str:  # tests and demos
    return str(uuid.uuid4())


def from_settings(s):
    """The database store of this deployment, or None (no Supabase: nothing is stored, the built-ins serve)."""
    if getattr(s, "supabase_url", None) and getattr(s, "supabase_secret_key", None):
        try:
            return SupabaseStore(s.supabase_url, s.supabase_secret_key)
        except ValueError:
            return None
    return None


# ------------------------------------------------------------------ the policies of an account


def list_policies(store, owner: str):
    """The account's policies, each validated with today's rules (an invalid row is left out)."""
    from . import policy

    acct = account_id(owner)
    if store is None or acct is None:
        return []
    return policy.read_stored(store.call("list", acct, {}).get("environments"))


def save_policy(store, owner: str, raw) -> object:
    """Validate then store. ``raw``: a ``Policy`` or a record; a record without id gets a new one. The caller has
    checked that a person asked for it (a signed confirmation, never a model's words). Raises ``EnvError`` (refused)
    or ``StoreError`` (``limit_environments``, ``store_down``…)."""
    from . import policy

    acct = account_id(owner)
    if store is None or acct is None:
        raise StoreError("not_found")
    if isinstance(raw, policy.Policy):
        p = policy.validate(raw)
    else:
        raw = dict(raw) if isinstance(raw, dict) else raw
        if isinstance(raw, dict) and not raw.get("id"):
            raw["id"] = policy.new_id()
        p = policy.from_record(raw)
    if p.id in policy.BUILTIN:
        raise policy.EnvError("id_invalid")
    store.call("save", acct, {"environment": policy.to_record(p)})
    return p


def delete_policy(store, owner: str, policy_id: str) -> None:
    acct = account_id(owner)
    if store is None or acct is None:
        raise StoreError("not_found")
    store.call("delete", acct, {"id": str(policy_id)})
