"""The shared trial versions' links (docs/STUDIO_WORKFLOWS.md § 12-13): ``bird.poc_links`` of migration 0025, or the
same contract in memory.

A row holds ciphertext only (the snapshot, the ticked documents' passages, the title: sealed by the server with the
owner and the link's id in the associated data), the counters and the dates. Revoking **wipes** the sealed content
and keeps the id with ``revoked_at`` (the page then says « révoqué », 410); an expired link answers 410 too, and is
swept with its content. ``count_run`` is atomic: the link's daily cap (the owner's budget, 20 by default, 200 at
most) and the visitor's (5 a day, a daily HMAC of the address, never the address) are checked and counted in one
step. Visitors' opinions: a thumb and a comment of 300 characters at most, the comment sealed.
"""

from __future__ import annotations

import re
import threading
import time
from typing import Protocol

OPS = ("create", "list", "get", "count_run", "revoke", "revoke_case", "kill", "feedback", "feedback_list", "wipe")
ID = re.compile(r"^[A-Za-z0-9_-]{22}$")
MAX_LIVE = 10  # active links per person
MAX_PER_HOUR = 5  # links made per person and hour
DEFAULT_PER_DAY, MAX_PER_DAY = 20, 200  # runs per link and day (the owner's budget)
PER_VISITOR = 5  # runs per visitor, link and day
EXPIRY_DAYS = (7, 30, 90)
MAX_FEEDBACK = 200  # opinions kept per link (the oldest goes)
KNOWN = ("limit_live", "limit_hour", "limit_day", "limit_visitor", "not_found", "gone", "expired", "bad_request")


class PocError(RuntimeError):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class PocLinks(Protocol):
    def call(self, op: str, owner: str | None, args: dict) -> dict: ...


def day_of(t: float) -> str:
    return time.strftime("%Y-%m-%d", time.gmtime(t))


class MemoryPocLinks:
    def __init__(self, clock=time.time):
        self._lock = threading.Lock()
        self.clock = clock
        self.links: dict[str, dict] = {}
        self.daily: dict[tuple[str, str], int] = {}
        self.visitors: dict[tuple[str, str, str], int] = {}
        self.made: dict[str, list[float]] = {}
        self.feedbacks: dict[str, list[dict]] = {}

    def _state(self, row: dict, now: float) -> str:
        if row.get("revoked_at"):
            return "gone"
        if row["expires"] <= now:
            return "expired"
        return ""

    def _sweep(self, now: float) -> None:
        for row in self.links.values():  # an expired link's content goes; its id stays (410, not 404)
            if row["expires"] <= now and row.get("snapshot"):
                row.update({"snapshot": None, "docs": None, "meta": None})

    def call(self, op: str, owner: str | None, args: dict) -> dict:  # noqa: C901 - one branch per operation, like the SQL
        if op not in OPS:
            raise PocError("bad_request")
        now = self.clock()
        with self._lock:
            self._sweep(now)
            if op == "create":
                if not owner or not ID.match(str(args.get("id"))):
                    raise PocError("bad_request")
                live = [r for r in self.links.values() if r["owner"] == owner and not self._state(r, now)]
                if len(live) >= MAX_LIVE:
                    return {"ok": False, "code": "limit_live"}
                made = [t for t in self.made.get(owner, []) if t > now - 3600]
                if len(made) >= MAX_PER_HOUR:
                    return {"ok": False, "code": "limit_hour"}
                self.made[owner] = [*made, now]
                days = int(args.get("days") or 30)
                row = {"id": args["id"], "owner": owner, "case_id": args.get("case_id"), "key_id": args["key_id"],
                       "agent_version": int(args.get("agent_version") or 0), "snapshot": args["snapshot"],
                       "docs": args.get("docs"), "meta": args["meta"], "created": now,
                       "expires": now + 86400 * (days if days in EXPIRY_DAYS else 30),
                       "max_day": max(1, min(MAX_PER_DAY, int(args.get("max_day") or DEFAULT_PER_DAY))),
                       "views": 0, "runs_total": 0, "revoked_at": None, "up": 0, "down": 0}  # fmt: skip
                self.links[row["id"]] = row
                return {"ok": True, "created": row["created"], "expires": row["expires"]}
            if op == "list":
                items = []
                for r in sorted(self.links.values(), key=lambda r: -r["created"]):
                    if r["owner"] != owner or (args.get("case_id") and r["case_id"] != args["case_id"]):
                        continue
                    items.append({k: r[k] for k in ("id", "case_id", "key_id", "meta", "created", "expires", "max_day",
                                                    "views", "runs_total", "revoked_at", "up", "down")}
                                 | {"runs_today": self.daily.get((r["id"], day_of(now)), 0), "state": self._state(r, now) or "live"})  # fmt: skip
                return {"items": items}
            if op in ("get", "count_run", "feedback"):
                row = self.links.get(str(args.get("id")))
                if row is None:
                    return {"ok": False, "code": "not_found"}
                why = self._state(row, now)
                if why:
                    return {"ok": False, "code": why}
                if op == "get":
                    if args.get("count"):
                        row["views"] += 1
                    return {"ok": True, **{k: row[k] for k in ("owner", "key_id", "snapshot", "docs", "meta", "created",
                                                                 "expires", "max_day", "agent_version", "case_id")}}  # fmt: skip
                if op == "count_run":
                    day = day_of(now)
                    visitor = str(args.get("visitor") or "")[:64]
                    used = self.daily.get((row["id"], day), 0)
                    mine = self.visitors.get((row["id"], day, visitor), 0)
                    if used >= row["max_day"]:
                        return {"ok": False, "code": "limit_day"}
                    if mine >= PER_VISITOR:
                        return {"ok": False, "code": "limit_visitor"}
                    self.daily[(row["id"], day)] = used + 1
                    self.visitors[(row["id"], day, visitor)] = mine + 1
                    row["runs_total"] += 1
                    return {"ok": True, "left": min(row["max_day"] - used - 1, PER_VISITOR - mine - 1)}
                thumb = args.get("thumb")
                if thumb not in ("up", "down"):
                    raise PocError("bad_request")
                row[thumb] += 1
                lst = self.feedbacks.setdefault(row["id"], [])
                lst.append({"thumb": thumb, "key_id": args.get("key_id"), "comment": args.get("comment"), "at": now})
                del lst[:-MAX_FEEDBACK]
                return {"ok": True}
            if op == "feedback_list":
                row = self.links.get(str(args.get("id")))
                if row is None or row["owner"] != owner:
                    raise PocError("not_found")
                return {"items": [dict(f) for f in self.feedbacks.get(row["id"], [])][::-1]}
            if op in ("revoke", "kill"):
                row = self.links.get(str(args.get("id")))
                if row is None or (op == "revoke" and row["owner"] != owner):
                    raise PocError("not_found")
                row.update({"snapshot": None, "docs": None, "meta": None, "revoked_at": now})
                self.feedbacks.pop(row["id"], None)
                return {"ok": True}
            if op == "revoke_case":
                n = 0
                for row in self.links.values():
                    if row["owner"] == owner and row["case_id"] == args.get("case_id") and not row.get("revoked_at"):
                        row.update({"snapshot": None, "docs": None, "meta": None, "revoked_at": now})
                        self.feedbacks.pop(row["id"], None)
                        n += 1
                return {"ok": True, "n": n}
            if op == "wipe":
                for sid in [k for k, r in self.links.items() if r["owner"] == owner]:
                    self.links.pop(sid)
                    self.feedbacks.pop(sid, None)
                return {"ok": True}
        raise PocError("bad_request")


class SupabasePocLinks:
    def __init__(self, url: str, key: str, *, client=None, timeout: float = 6.0):
        if not url.lower().startswith("https://") or not key:
            raise ValueError("the POC links store needs an https URL and a secret key")
        self.url, self._key, self.timeout, self._client = url.rstrip("/"), key, timeout, client

    def _http(self):
        if self._client is None:
            import httpx

            self._client = httpx.Client(timeout=self.timeout, follow_redirects=False, trust_env=False)
        return self._client

    def call(self, op: str, owner: str | None, args: dict) -> dict:
        if op not in OPS:
            raise PocError("bad_request")
        r = self._http().post(self.url + "/rest/v1/rpc/bird_poc_links", json={"op": op, "owner": owner, "args": args},
                              headers={"apikey": self._key, "Authorization": f"Bearer {self._key}"}, timeout=self.timeout)  # fmt: skip
        if r.status_code != 200:
            code = "store_error"
            try:
                msg = str((r.json() or {}).get("message") or "")
            except ValueError:
                msg = ""
            for known in KNOWN:
                if known in msg:
                    code = known
            raise PocError(code)
        out = r.json()
        if not isinstance(out, dict):
            raise PocError("store_error")
        return out


def from_settings(s) -> PocLinks | None:
    if getattr(s, "supabase_url", None) and getattr(s, "supabase_secret_key", None):
        try:
            return SupabasePocLinks(s.supabase_url, s.supabase_secret_key)
        except ValueError:
            return None
    return None
