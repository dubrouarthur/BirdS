"""Prepaid credits of the Bird API (deploy/supabase/migrations/0006_api_beta_keys_wallet.sql, docs/API.md).

A call holds its estimated cost (``hold``), runs, then is settled at its real cost (``settle``, once per ref): the
difference is refunded, or, when the real cost went above the estimate, the overrun is debited too, up to the
balance (never below zero). Each attempt has its own ref (the request id): a ref is never reused, and a hold on a
ref that was already settled is refused. A key's daily cap is checked in ``hold`` against what the key spent today.
Holds left open by a crash are settled at 0 by ``settle_stale`` (``public.bird_api_gc``). The owner grants credits
in the SQL editor (``public.bird_wallet_grant``). The idempotency rows of the API live in the same store.

Billing FAILS CLOSED: any store error raises ``BillingUnavailable`` (the API answers 503 ``billing_unavailable``).
Never ``quota.Shared``'s « when in doubt, let it through »: that would make every call free during an outage.
"""

from __future__ import annotations

import itertools
import threading
import time
from typing import Any, Protocol

TIMEOUT_S = 2.0


class BillingUnavailable(Exception):
    """The wallet (or the key store) cannot be reached or answered something unexpected."""


class Wallet(Protocol):
    def hold(self, owner: str, amount: int, ref: str, key_prefix: str = "", key_id: str | None = None,
             daily_cap: int | None = None) -> dict: ...  # {ok, balance, replay, code?}
    def settle(self, owner: str, ref: str, actual: int) -> dict: ...  # {balance, charged}
    def get(self, owner: str, n: int = 50) -> dict: ...  # {balance, ledger}
    def idem_claim(self, owner: str, key: str, body_hash: str) -> dict: ...  # {state, run_id?, charged?}
    def idem_finish(self, owner: str, key: str, outcome: str, run_id: str | None, charged: int | None) -> None: ...


class SupabaseRpc:
    """``POST {url}/rest/v1/rpc/<name>`` with the server's secret key (service role), no proxy, no redirect."""

    def __init__(self, url: str, key: str, *, client=None, timeout: float = TIMEOUT_S):
        if not url.lower().startswith("https://") or not key:
            raise ValueError("the store needs an https URL and a secret key")
        self.url, self._key, self.timeout = url.rstrip("/"), key, timeout
        self._client = client

    def _http(self):
        if self._client is None:
            import httpx

            self._client = httpx.Client(timeout=self.timeout, follow_redirects=False, trust_env=False)
        return self._client

    def __call__(self, name: str, args: dict) -> Any:
        try:
            r = self._http().post(
                f"{self.url}/rest/v1/rpc/{name}",
                json=args,
                headers={"apikey": self._key, "Authorization": f"Bearer {self._key}"},
                timeout=self.timeout,
            )
        except Exception:  # noqa: BLE001 - never the store's words, the URL or the key upward
            raise BillingUnavailable("store unreachable") from None
        if r.status_code != 200:
            raise BillingUnavailable(f"store answered {r.status_code}")
        try:
            return r.json()
        except ValueError:
            raise BillingUnavailable("store answered no JSON") from None


class SupabaseWallet:
    def __init__(self, rpc: SupabaseRpc):
        self.rpc = rpc

    def _obj(self, name: str, args: dict) -> dict:
        out = self.rpc(name, args)
        if not isinstance(out, dict):
            raise BillingUnavailable("unexpected store answer")
        return out

    def hold(self, owner: str, amount: int, ref: str, key_prefix: str = "", key_id: str | None = None,
             daily_cap: int | None = None) -> dict:  # fmt: skip
        out = self._obj("bird_wallet_hold", {"uid": owner, "amount": int(amount), "ref": ref, "key_prefix": key_prefix,
                                             "key_id": key_id or None, "daily_cap": daily_cap})  # fmt: skip
        if "ok" not in out or "balance" not in out:
            raise BillingUnavailable("unexpected store answer")
        got = {"ok": bool(out["ok"]), "balance": int(out["balance"] or 0), "replay": bool(out.get("replay"))}
        if out.get("code"):
            got["code"] = str(out["code"])
        return got

    def settle(self, owner: str, ref: str, actual: int) -> dict:
        out = self._obj("bird_wallet_settle", {"uid": owner, "ref": ref, "actual": int(max(0, actual))})
        return {"balance": int(out.get("balance") or 0), "charged": int(out.get("charged") or 0)}

    def settle_stale(self, older_than_s: int = 3600) -> int:
        return int(self.rpc("bird_wallet_settle_stale", {"older_than_s": int(older_than_s)}) or 0)

    def get(self, owner: str, n: int = 50) -> dict:
        out = self._obj("bird_wallet_get", {"uid": owner, "n": int(n)})
        return {"balance": int(out.get("balance") or 0), "ledger": list(out.get("ledger") or [])}

    def idem_claim(self, owner: str, key: str, body_hash: str) -> dict:
        return self._obj("bird_api_idem_claim", {"uid": owner, "k": key, "body_hash": body_hash})

    def idem_finish(self, owner: str, key: str, outcome: str, run_id: str | None, charged: int | None) -> None:
        self.rpc("bird_api_idem_finish", {"uid": owner, "k": key, "outcome": outcome, "run_id": run_id,
                                          "charged": charged})  # fmt: skip


class MemoryWallet:
    """The same contract as the SQL functions, in this process (tests, a local server). Thread-safe."""

    def __init__(self, balances: dict[str, int] | None = None, *, clock=time.time):
        self._lock = threading.Lock()
        self.balances: dict[str, int] = dict(balances or {})
        self.ledger: list[dict] = []
        self.idem: dict[tuple[str, str], dict] = {}
        self.down = False  # tests: the store is unreachable
        self._ids = itertools.count(1)
        self.clock = clock

    def _check(self) -> None:
        if self.down:
            raise BillingUnavailable("store unreachable")

    def _line(self, owner: str, delta: int, reason: str, ref: str, key_prefix: str = "", note: str = "",
              key_id: str | None = None) -> None:  # fmt: skip
        if any(x["owner"] == owner and x["reason"] == reason and x["ref"] == ref for x in self.ledger):
            raise ValueError("duplicate ledger line")  # unique (owner, reason, ref)
        self.ledger.append({"id": next(self._ids), "owner": owner, "delta": int(delta), "reason": reason, "ref": ref,
                            "key_prefix": key_prefix or None, "key_id": key_id or None, "note": note or None,
                            "at": self.clock()})  # fmt: skip

    def grant(self, owner: str, amount: int, note: str = "") -> int:
        with self._lock:
            bal = self.balances.get(owner, 0)
            d = amount if amount > 0 else -min(-amount, bal)
            self.balances[owner] = bal + d
            self._line(owner, d, "grant" if amount > 0 else "admin_debit", f"admin:{next(self._ids)}", note=note)
            return self.balances[owner]

    def _find(self, owner: str, reason: str, ref: str) -> dict | None:
        return next((x for x in self.ledger if x["owner"] == owner and x["reason"] == reason and x["ref"] == ref), None)

    def _spent_today(self, owner: str, key_id: str) -> int:
        day = int(self.clock() // 86400)  # UTC day, like current_date on the database
        return -sum(x["delta"] for x in self.ledger
                    if x["owner"] == owner and x["key_id"] == key_id and x["reason"] in ("hold", "settle_refund")
                    and int(x["at"] // 86400) == day)  # fmt: skip

    def hold(self, owner: str, amount: int, ref: str, key_prefix: str = "", key_id: str | None = None,
             daily_cap: int | None = None) -> dict:  # fmt: skip
        if amount < 0 or not ref or len(ref) > 160:
            raise ValueError("bad hold")
        with self._lock:
            self._check()
            bal = self.balances.setdefault(owner, 0)
            if self._find(owner, "hold", ref) is not None:
                if self._find(owner, "settle_refund", ref) is not None:  # a ref is never held twice
                    return {"ok": False, "balance": bal, "replay": True, "code": "ref_used"}
                return {"ok": True, "balance": bal, "replay": True}
            if key_id and daily_cap is not None and self._spent_today(owner, key_id) + amount > daily_cap:
                return {"ok": False, "balance": bal, "replay": False, "code": "daily_cap"}
            if bal < amount:
                return {"ok": False, "balance": bal, "replay": False}
            self.balances[owner] = bal - amount
            self._line(owner, -amount, "hold", ref, key_prefix, key_id=key_id)
            return {"ok": True, "balance": self.balances[owner], "replay": False}

    def settle(self, owner: str, ref: str, actual: int) -> dict:
        """The real cost: refund of hold - actual, or a debit of the overrun up to the balance (never below 0)."""
        with self._lock:
            self._check()
            bal = self.balances.get(owner, 0)
            h = self._find(owner, "hold", ref)
            if h is None:
                return {"balance": bal, "charged": 0}
            held = -h["delta"]
            done = self._find(owner, "settle_refund", ref)
            if done is not None:
                return {"balance": bal, "charged": held - done["delta"]}
            charged = min(max(0, int(actual)), held + bal)
            self.balances[owner] = bal + held - charged
            self._line(owner, held - charged, "settle_refund", ref, key_id=h.get("key_id"))
            return {"balance": self.balances[owner], "charged": charged}

    def settle_stale(self, older_than_s: int = 3600) -> int:
        """Holds still open after ``older_than_s`` (a crash between hold and settle) are refunded in full."""
        with self._lock:
            self._check()
            now, n = self.clock(), 0
            for h in [x for x in self.ledger if x["reason"] == "hold" and now - x["at"] > older_than_s]:
                if self._find(h["owner"], "settle_refund", h["ref"]) is None:
                    self.balances[h["owner"]] = self.balances.get(h["owner"], 0) - h["delta"]
                    self._line(h["owner"], -h["delta"], "settle_refund", h["ref"], key_id=h.get("key_id"),
                               note="stale")  # fmt: skip
                    n += 1
            for k in [k for k, v in self.idem.items() if v["state"] == "running" and now - v["at"] > older_than_s]:
                del self.idem[k]
            return n

    def get(self, owner: str, n: int = 50) -> dict:
        with self._lock:
            self._check()
            lines = [x for x in self.ledger if x["owner"] == owner][::-1][: max(1, min(n, 200))]
            return {"balance": self.balances.get(owner, 0),
                    "ledger": [{k: x[k] for k in ("at", "delta", "reason", "ref", "key_prefix", "note")} for x in lines]}  # fmt: skip

    def idem_claim(self, owner: str, key: str, body_hash: str) -> dict:
        with self._lock:
            self._check()
            now = self.clock()
            for k in [k for k, v in self.idem.items() if now - v["at"] > 86400]:
                del self.idem[k]
            row = self.idem.get((owner, key))
            if row is None:
                self.idem[(owner, key)] = {"hash": body_hash, "state": "running", "run_id": None, "charged": None,
                                           "at": now}  # fmt: skip
                return {"state": "new"}
            if row["hash"] != body_hash:
                return {"state": "conflict"}
            return {"state": row["state"], "run_id": row["run_id"], "charged": row["charged"]}

    def idem_finish(self, owner: str, key: str, outcome: str, run_id: str | None, charged: int | None) -> None:
        with self._lock:
            self._check()
            row = self.idem.get((owner, key))
            if row is None:
                return
            if outcome == "release":
                if row["state"] == "running":
                    del self.idem[(owner, key)]
            else:
                row.update(state="done", run_id=run_id, charged=charged)


def from_settings(s) -> Wallet | None:
    """Bird's Supabase database when configured, else None (the paid API is then off)."""
    try:
        if getattr(s, "supabase_url", None) and getattr(s, "supabase_secret_key", None):
            return SupabaseWallet(SupabaseRpc(s.supabase_url, s.supabase_secret_key))
    except ValueError:
        return None
    return None
