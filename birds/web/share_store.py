"""Where the share links live (« Lien de partage », docs/SHARE.md): Bird's Supabase database (schema ``bird``, row level
security on and no policy), reached only by this server with the secret key through one security-definer function,
``public.bird_share(op, uid, args)`` (``deploy/supabase/migrations/0012_share_links.sql``).

The database never sees a title or a message in clear: the snapshot arrives sealed (``workspace.crypto.seal``) as
base64. What stays in clear: the link's id, its owner, the conversation's id, dates, a view count, a message count.

``MemoryShares`` keeps the very same contract in memory (tests, and a server without Supabase in the e2e suite).
"""

from __future__ import annotations

import base64
import datetime as dt
import threading
import time
from typing import Protocol

OPS = ("create", "list", "get", "revoke", "revoke_all", "revoke_conv", "kill")
KNOWN = ("not_found", "bad_request")


class ShareError(RuntimeError):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class Shares(Protocol):
    def call(self, op: str, uid: str | None, args: dict) -> dict: ...


class SupabaseShares:
    def __init__(self, url: str, key: str, *, client=None, timeout: float = 8.0):
        if not url.lower().startswith("https://") or not key:
            raise ValueError("the share store needs an https URL and a secret key")
        self.url, self._key, self.timeout, self._client = url.rstrip("/"), key, timeout, client

    def _http(self):
        if self._client is None:
            import httpx

            self._client = httpx.Client(timeout=self.timeout, follow_redirects=False, trust_env=False)
        return self._client

    def call(self, op: str, uid: str | None, args: dict) -> dict:
        if op not in OPS:
            raise ShareError("bad_request")
        r = self._http().post(
            self.url + "/rest/v1/rpc/bird_share",
            json={"op": op, "uid": uid, "args": args},
            headers={"apikey": self._key, "Authorization": f"Bearer {self._key}"},
            timeout=self.timeout,
        )
        if r.status_code != 200:
            code = "store_error"
            try:
                msg = str((r.json() or {}).get("message") or "")
            except ValueError:
                msg = ""
            for known in KNOWN:
                if known in msg:
                    code = known
            raise ShareError(code)
        out = r.json()
        if not isinstance(out, dict):
            raise ShareError("store_error")
        return out


def _iso(t: float | None) -> str | None:
    return None if t is None else dt.datetime.fromtimestamp(t, dt.UTC).isoformat()


def _ts(text) -> float | None:
    if not text:
        return None
    return dt.datetime.fromisoformat(str(text).replace("Z", "+00:00")).timestamp()


class MemoryShares:
    """The SQL function's behaviour, in memory. ``clock`` lets tests age the links."""

    def __init__(self, clock=time.time):
        self.rows: dict[str, dict] = {}
        self.daily: dict[tuple[str, str], int] = {}
        self.clock = clock
        self._lock = threading.RLock()
        self.calls: list[tuple[str, dict]] = []  # what crossed to the « database » (tests read it: never a clear text)

    def _sweep(self, uid: str) -> None:
        now = self.clock()
        for sid, r in list(self.rows.items()):
            if r["user_id"] == uid and r["expires"] is not None and r["expires"] <= now:
                del self.rows[sid]

    def call(self, op: str, uid: str | None, args: dict) -> dict:  # noqa: C901 - one branch per operation, like the SQL
        if op not in OPS:
            raise ShareError("bad_request")
        with self._lock:
            self.calls.append((op, dict(args)))
            now = self.clock()
            if op == "get":
                r = self.rows.get(str(args.get("id")))
                if r is None:
                    return {"ok": False, "code": "not_found"}
                if r["expires"] is not None and r["expires"] <= now:
                    del self.rows[r["id"]]
                    return {"ok": False, "code": "expired"}
                if args.get("count", True):
                    r["views"] += 1
                    r["last_view"] = now
                return {"ok": True, "id": r["id"], "owner": r["user_id"], "created": _iso(r["created"]),
                        "expires": _iso(r["expires"]), "n": r["n"], "key_id": r["key_id"], "meta": r["meta"],
                        "body": r["body"]}  # fmt: skip
            if op == "kill":  # the owner of the service (a report): any link, by its id
                gone = self.rows.pop(str(args.get("id")), None)
                return {"ok": gone is not None, "code": None if gone else "not_found"}
            if not uid:
                raise ShareError("bad_request")
            self._sweep(uid)
            if op == "create":
                day = dt.datetime.fromtimestamp(now, dt.UTC).date().isoformat()
                made = self.daily.get((uid, day), 0)
                if made >= int(args.get("max_day", 30)):
                    return {"ok": False, "code": "limit_day"}
                if sum(1 for r in self.rows.values() if r["user_id"] == uid) >= int(args.get("max_live", 200)):
                    return {"ok": False, "code": "limit_live"}
                hour = sum(1 for r in self.rows.values() if r["user_id"] == uid and r["created"] > now - 3600)
                if hour >= int(args.get("max_hour", 10)):
                    return {"ok": False, "code": "limit_hour"}
                sid = str(args["id"])
                if sid in self.rows:
                    raise ShareError("store_error")  # the primary key
                body = str(args["body"])
                self.rows[sid] = {"id": sid, "user_id": uid, "conv_id": str(args["conv_id"]), "created": now,
                                  "expires": _ts(args.get("expires")), "n": int(args["n"]), "views": 0,
                                  "last_view": None, "key_id": str(args["key_id"]), "meta": str(args["meta"]),
                                  "body": body, "bytes": len(base64.b64decode(body))}  # fmt: skip
                self.daily[(uid, day)] = made + 1
                r = self.rows[sid]
                return {"ok": True, "id": sid, "created": _iso(r["created"]), "expires": _iso(r["expires"])}
            if op == "list":
                mine = sorted((r for r in self.rows.values() if r["user_id"] == uid), key=lambda r: -r["created"])
                return {"ok": True, "items": [{"id": r["id"], "conv_id": r["conv_id"], "created": _iso(r["created"]),
                                               "expires": _iso(r["expires"]), "n": r["n"], "views": r["views"],
                                               "last_view": _iso(r["last_view"]), "key_id": r["key_id"],
                                               "meta": r["meta"]} for r in mine[:200]]}  # fmt: skip
            if op == "revoke":
                r = self.rows.get(str(args.get("id")))
                if r is None or r["user_id"] != uid:
                    return {"ok": False, "code": "not_found"}
                del self.rows[r["id"]]
                return {"ok": True, "code": None}
            if op == "revoke_conv":
                convs = {str(c) for c in args.get("conv_ids") or []}
                gone = [sid for sid, r in self.rows.items() if r["user_id"] == uid and r["conv_id"] in convs]
                for sid in gone:
                    del self.rows[sid]
                return {"ok": True, "revoked": len(gone)}
            # revoke_all
            gone = [sid for sid, r in self.rows.items() if r["user_id"] == uid]
            for sid in gone:
                del self.rows[sid]
            return {"ok": True, "revoked": len(gone)}


def from_settings(s) -> Shares | None:
    url, key = getattr(s, "supabase_url", None), getattr(s, "supabase_secret_key", None)
    if not url or not key:
        return None
    try:
        return SupabaseShares(url, key)
    except ValueError:
        return None
