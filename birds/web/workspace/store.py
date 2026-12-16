"""Where a signed-in person's synced workspace and memory live: Bird's Supabase database (schema ``bird``, private,
row level security on and no policy), reached only by this server through service-only RPCs.
``bird_workspace_sync`` returns choices and guards hosted account writes under the same profile lock.

The database never sees a title, a message, a setting or a memory note in clear: bodies arrive sealed
(``crypto.seal``) as base64 and leave the same way. What stays in clear: ids, revisions, dates, counts, flags, sizes.

``MemoryWorkspace`` keeps the very same contract in memory (tests, and a server without Supabase in the e2e suite).
"""

from __future__ import annotations

import copy
import datetime as dt
import threading
import time
from typing import Protocol

OPS = (
    "state", "consent", "changes", "get", "put", "flags", "delete", "wipe", "prefs_get", "prefs_put", "export_page",
    "mem_get", "mem_set", "mem_item_put", "mem_item_delete", "mem_clear", "mem_pause", "mem_claim", "mem_snapshot",
    "rekey_page", "rekey_put", "mem_touch",
    # « Projets » (docs/PROJECTS.md): their own entry point, public.bird_projects (0013_projects.sql)
    "proj_list", "proj_get", "proj_put", "proj_delete", "proj_wipe", "proj_rekey_page", "proj_rekey_put",
)  # fmt: skip
MAX_PROJECTS = 100  # live projects per person (the SQL function's own cap)
TOMB_DAYS = 90
SNAPSHOTS = 3
MAX_MEMORY = 20
KNOWN = ("conflict", "quota", "not_found", "bad_request", "limit_memory", "no_consent")
HISTORY_WRITES = ("put", "flags", "delete")
SYNC_WRITES = (*HISTORY_WRITES, "prefs_put", "proj_put", "proj_delete", "wipe")


def account_default(st: dict) -> bool:
    """Only confirmed, undecided profiles. A missing field is never a null decision."""
    return (
        st.get("sync_on", False) is None
        and st.get("sync_decided", False) is None
        and st.get("history_on", False) is None
        and type(st.get("ws_asked")) is int and st["ws_asked"] >= 0
        and st.get("sync_deferred") is False
    )


def footprint_enabled(st: dict, hosted: bool) -> bool:
    # Old profiles cannot distinguish an explicit "no" from the old false default.
    return st.get("footprint_sync") is True or (hosted and st.get("footprint_set") is False)



class WorkspaceError(RuntimeError):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class Workspace(Protocol):
    def call(self, op: str, uid: str, args: dict) -> dict: ...


class SupabaseWorkspace:
    def __init__(self, url: str, key: str, *, client=None, timeout: float = 8.0):
        if not url.lower().startswith("https://") or not key:
            raise ValueError("the workspace store needs an https URL and a secret key")
        self.url, self._key, self.timeout, self._client = url.rstrip("/"), key, timeout, client

    def _http(self):
        if self._client is None:
            import httpx

            self._client = httpx.Client(timeout=self.timeout, follow_redirects=False, trust_env=False)
        return self._client

    def call(self, op: str, uid: str, args: dict) -> dict:
        if op not in OPS:
            raise WorkspaceError("bad_request")
        fn = "bird_projects" if op.startswith("proj_") else "bird_workspace"
        if op in ("state", "consent") or (op in SYNC_WRITES and args.get("_sync_guard")):
            fn = "bird_workspace_sync"
        r = self._http().post(
            self.url + f"/rest/v1/rpc/{fn}",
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
            raise WorkspaceError(code)
        out = r.json()
        if not isinstance(out, dict):
            raise WorkspaceError("store_error")
        return out


def _today() -> str:
    return dt.datetime.now(dt.UTC).date().isoformat()


class MemoryWorkspace:
    """The SQL function's behaviour, in memory (one box per person). ``clock`` lets tests age the tombstones."""

    def __init__(self, clock=time.time):
        self.people: dict[str, dict] = {}
        self.rev = 0
        self.runs_daily: dict[str, int] = {}
        self.clock = clock
        self._lock = threading.RLock()
        self.calls: list[tuple[str, dict]] = []  # what crossed to the « database » (tests read it: never a clear text)

    def _box(self, uid: str) -> dict:
        return self.people.setdefault(uid, {
            "profile": {"sync_on": None, "sync_decided": None, "memory_on": None, "memory_paused": False,
                        "memory_decided": None, "ws_epoch": 0, "ws_floor": 0, "ws_asked": 0, "ws_later_at": None,
                        "footprint_sync": False, "footprint_set": False},
            "consents": [], "convs": {}, "projects": {}, "prefs": None, "mem": {}, "mem_state": {"rev": 0, "last_run": None,
            "runs_day": None, "runs": 0, "manual_day": None}, "snaps": {},
        })  # fmt: skip

    def _next(self) -> int:
        self.rev += 1
        return self.rev

    def _usage(self, b: dict) -> tuple[int, int]:
        live = [c for c in b["convs"].values() if not c["deleted"]]
        return len(live), sum(c["bytes"] for c in live)

    @staticmethod
    def _history(b: dict) -> bool | None:
        if b["profile"]["sync_on"] is None:
            for entry in reversed(b["consents"]):
                if entry["kind"] == "sync" and entry["version"] == 2 and entry["value"] in ("yes", "no"):
                    return entry["value"] == "yes"
        return None

    def _sweep(self, b: dict) -> None:
        old = self.clock() - TOMB_DAYS * 86400
        for cid, c in list(b["convs"].items()):
            if c["deleted"] and c["server_at"] < old:
                b["profile"]["ws_floor"] = max(b["profile"]["ws_floor"], c["rev"])
                del b["convs"][cid]

    def call(self, op: str, uid: str, args: dict) -> dict:  # noqa: C901 - one branch per operation, like the SQL
        if op not in OPS:
            raise WorkspaceError("bad_request")
        with self._lock:
            self.calls.append((op, copy.deepcopy(args)))
            if op in ("state", "consent") and "history" in args and (
                    op != "consent" or args["history"] not in ("yes", "no")
                    or args.get("sync") is not None or "footprint" in args):
                raise WorkspaceError("bad_request")
            b = self._box(uid)
            p = b["profile"]
            if op in SYNC_WRITES and op != "wipe" and args.get("_sync_guard"):
                st = self.call("state", uid, {})
                full = st["sync_on"] is True or account_default(st)
                if not full and not (op in HISTORY_WRITES and st["history_on"] is True):
                    raise WorkspaceError("no_consent")
                if op == "prefs_put" and args.get("_with_footprint") and not footprint_enabled(st, True):
                    raise WorkspaceError("no_consent")
            if op == "state":
                deferred = any(c["kind"] == "sync" and c["value"] == "later" for c in b["consents"])
                memory_only = sum(c["kind"] == "memory" and c["value"] == "later" for c in b["consents"])
                n, size = self._usage(b)
                cursor = max((c["rev"] for c in b["convs"].values()), default=0)
                ms = b["mem_state"]
                return {**copy.deepcopy(p), "history_on": self._history(b), "convs": n, "bytes": size, "cursor": cursor,
                        "sync_deferred": deferred or p["ws_asked"] > memory_only,
                        "prefs_rev": (b["prefs"] or {}).get("rev", 0), "mem_rev": ms["rev"],
                        "last_run": ms["last_run"], "runs_day": ms["runs_day"], "manual_day": ms["manual_day"],
                        "mem_count": len(b["mem"])}  # fmt: skip
            if op == "consent":
                now = dt.datetime.now(dt.UTC).isoformat()
                if p["sync_on"] is None and (args.get("sync") == "no" or args.get("history") == "no"):
                    st = self.call("state", uid, {})
                    if account_default(st) or st["history_on"] is True:
                        p["ws_epoch"] += 1
                for kind in ("sync", "memory"):
                    v = args.get(kind)
                    if v not in ("yes", "no", "later"):
                        continue
                    b["consents"].append({"kind": kind, "value": v, "version": int(args.get("version") or 1), "at": now})
                    if v == "later":
                        p["ws_later_at"] = now
                        continue
                    on = v == "yes"
                    if kind == "sync":
                        if p["sync_on"] and not on:
                            p["ws_epoch"] += 1
                        p["sync_on"], p["sync_decided"] = on, now
                    else:
                        p["memory_on"], p["memory_decided"] = on, now
                if args.get("later"):
                    p["ws_asked"] += 1
                if "footprint" in args:
                    p["footprint_sync"] = bool(args["footprint"])
                    p["footprint_set"] = True
                # Replace a full decision only from the settings showing that exact choice.
                renewed = (p["sync_on"] is not None and args.get("history") == "yes"
                           and bool(p["sync_decided"]) and p["sync_decided"] == args.get("history_after"))
                if renewed:
                    p["sync_on"] = None
                if ("history" in args and p["sync_on"] is None and (renewed or "history_after" not in args)
                        and (renewed or self._history(b) != (args["history"] == "yes"))):
                    b["consents"].append({"kind": "sync", "value": args["history"], "version": 2, "at": now})
                return self.call("state", uid, {})
            if op == "changes":
                self._sweep(b)
                since, limit = int(args.get("since") or 0), max(1, min(200, int(args.get("limit") or 100)))
                if since and since < p["ws_floor"]:
                    return {"reset": True, "items": [], "cursor": 0, "more": False, "epoch": p["ws_epoch"]}
                rows = sorted((c for c in b["convs"].values() if c["rev"] > since), key=lambda c: c["rev"])
                page = rows[:limit]
                items = [{k: c[k] for k in ("id", "rev", "deleted", "updated", "created", "n", "att", "pin", "arch",
                                             "key_id", "meta")} for c in page]  # fmt: skip
                cursor = page[-1]["rev"] if page else since
                return {"items": copy.deepcopy(items), "cursor": cursor, "more": len(rows) > limit,
                        "epoch": p["ws_epoch"]}  # fmt: skip
            if op == "get":
                c = b["convs"].get(args.get("id"))
                if c is None or c["deleted"]:
                    raise WorkspaceError("not_found")
                return {k: c[k] for k in ("id", "rev", "updated", "key_id", "body", "meta",
                                          "created", "n", "att", "pin", "arch")}
            if op == "put":
                cid, base = args["id"], int(args.get("base_rev") or 0)
                c = b["convs"].get(cid)
                live = c is not None and not c["deleted"]
                if (live and c["rev"] != base) or (not live and base != 0):
                    if c is None:
                        return {"ok": False, "code": "conflict", "rev": 0, "updated": 0, "deleted": True}
                    return {"ok": False, "code": "conflict", "rev": c["rev"], "updated": c["updated"],
                            "deleted": c["deleted"]}  # fmt: skip
                size = len(args.get("body") or "") * 3 // 4 + len(args.get("meta") or "") * 3 // 4
                n, used = self._usage(b)
                old = c["bytes"] if live else 0
                if (not live and n + 1 > int(args["max_convs"])) or used - old + size > int(args["max_bytes"]):
                    return {"ok": False, "code": "quota", "convs": n, "bytes": used}
                rev = self._next()
                b["convs"][cid] = {"id": cid, "rev": rev, "deleted": False, "updated": int(args["updated"]),
                                   "created": args.get("created"), "n": args.get("n"), "att": args.get("att") or "",
                                   "pin": args.get("pin"), "arch": args.get("arch"), "key_id": args["key_id"],
                                   "meta": args["meta"], "body": args["body"], "bytes": size,
                                   "server_at": self.clock(), "flags_at": int(args["updated"])}  # fmt: skip
                return {"ok": True, "rev": rev}
            if op == "flags":
                c = b["convs"].get(args.get("id"))
                if c is None or c["deleted"]:
                    raise WorkspaceError("not_found")
                at = int(args.get("at") or 0)
                if at >= c.get("flags_at", 0):
                    for k in ("pin", "arch"):
                        if k in args:
                            c[k] = args[k]
                    if args.get("meta"):
                        c["meta"], c["key_id"] = args["meta"], args["key_id"]
                    c["flags_at"] = at
                    c["rev"] = self._next()
                return {"rev": c["rev"]}
            if op == "delete":
                c = b["convs"].get(args.get("id"))
                rev = self._next()
                b["convs"][args["id"]] = {"id": args["id"], "rev": rev, "deleted": True, "updated": int(time.time() * 1000),
                                          "created": None, "n": None, "att": "", "pin": None, "arch": None,
                                          "key_id": None, "meta": None, "body": None, "bytes": 0,
                                          "server_at": self.clock(), "flags_at": 0}  # fmt: skip
                del c
                return {"rev": rev}
            if op.startswith("proj_"):
                return self._projects(b, op, args)
            if op == "wipe":
                b["convs"].clear()
                b["prefs"] = None
                p["ws_floor"] = self._next()
                p["ws_epoch"] += 1
                if args.get("stop", True):
                    p["sync_on"], p["sync_decided"] = False, dt.datetime.now(dt.UTC).isoformat()
                return {"ok": True, "epoch": p["ws_epoch"]}
            if op == "prefs_get":
                return copy.deepcopy(b["prefs"]) if b["prefs"] else {"rev": 0}
            if op == "prefs_put":
                cur = b["prefs"]
                if cur and int(args.get("base_rev") or 0) != cur["rev"]:
                    return {"ok": False, "code": "conflict", "rev": cur["rev"]}
                if not cur and int(args.get("base_rev") or 0) not in (0,):
                    return {"ok": False, "code": "conflict", "rev": 0}
                rev = self._next()
                b["prefs"] = {"rev": rev, "updated": int(args["updated"]), "key_id": args["key_id"], "body": args["body"]}
                return {"ok": True, "rev": rev}
            if op == "export_page":
                after, limit = str(args.get("after") or ""), max(1, min(100, int(args.get("limit") or 50)))
                rows = sorted((c for c in b["convs"].values() if not c["deleted"] and c["id"] > after), key=lambda c: c["id"])
                page = rows[:limit]
                return {"items": [{k: c[k] for k in ("id", "rev", "updated", "created", "n", "att", "pin", "arch",
                                                     "key_id", "meta", "body")} for c in copy.deepcopy(page)],
                        "next": page[-1]["id"] if len(rows) > limit else None,
                        "consents": copy.deepcopy(b["consents"])}  # fmt: skip
            if op == "mem_get":
                return {"items": copy.deepcopy(sorted(b["mem"].values(), key=lambda x: x["id"])),
                        **copy.deepcopy(b["mem_state"]), "paused": p["memory_paused"]}  # fmt: skip
            if op in ("mem_set", "mem_item_put", "mem_item_delete"):
                # 0011_memory_rev.sql: a write built from an older read (base_rev) is refused, and so is the model's
                # run or a new note once the person turned the memory off (or paused it, for the run)
                ms = b["mem_state"]
                if "base_rev" in args and int(args["base_rev"] if args["base_rev"] is not None else -1) != ms["rev"]:
                    return {"ok": False, "code": "conflict", "rev": ms["rev"]}
                if op != "mem_item_delete" and p["memory_on"] is not True:
                    return {"ok": False, "code": "conflict", "rev": ms["rev"]}
                if op == "mem_set" and p["memory_paused"]:
                    return {"ok": False, "code": "conflict", "rev": ms["rev"]}
            if op == "mem_set":
                now = dt.datetime.now(dt.UTC).isoformat()
                kept = b["mem"]
                b["mem"] = {}
                for i in args["items"]:
                    row = dict(i, updated=now)
                    was = kept.get(i["id"])
                    if was is not None:  # uses counted while the model ran (mem_touch) are never set back
                        row["uses"] = max(int(was.get("uses") or 0), int(i.get("uses") or 0))
                        row["last_used"] = max((x for x in (was.get("last_used"), i.get("last_used")) if x), default=None)
                    b["mem"][i["id"]] = row
                ms = b["mem_state"]
                ms["rev"] += 1
                if args.get("ran"):
                    ms["last_run"] = dt.datetime.now(dt.UTC).isoformat()
                if args.get("snapshot"):
                    b["snaps"][ms["rev"]] = dict(args["snapshot"])
                    for old in sorted(b["snaps"])[:-SNAPSHOTS]:
                        del b["snaps"][old]
                return {"ok": True, "rev": ms["rev"]}
            if op == "mem_item_put":
                it = args["item"]
                if it["id"] not in b["mem"] and len(b["mem"]) >= MAX_MEMORY:
                    return {"ok": False, "code": "limit_memory"}
                b["mem"][it["id"]] = dict(it, updated=dt.datetime.now(dt.UTC).isoformat())
                return self._bump(b, args)
            if op == "mem_item_delete":
                b["mem"].pop(args.get("id"), None)
                return self._bump(b, args)
            if op == "mem_clear":
                b["mem"].clear()
                b["snaps"].clear()
                b["mem_state"].update(rev=b["mem_state"]["rev"] + 1)
                return {"rev": b["mem_state"]["rev"]}
            if op == "mem_touch":  # 0010_personal.sql: the notes a turn used, one more use each (no revision)
                now = dt.datetime.now(dt.UTC).isoformat()
                for mid in list(args.get("ids") or [])[:MAX_MEMORY]:
                    if mid in b["mem"]:
                        b["mem"][mid]["uses"] = int(b["mem"][mid].get("uses") or 0) + 1
                        b["mem"][mid]["last_used"] = now
                return {"ok": True}
            if op == "mem_pause":
                p["memory_paused"] = bool(args.get("paused"))
                return {"paused": p["memory_paused"]}
            if op == "mem_claim":
                day, manual, cap = str(args.get("day") or _today()), bool(args.get("manual")), int(args.get("cap") or 0)
                ms = b["mem_state"]
                if cap and self.runs_daily.get(day, 0) >= cap:
                    return {"ok": False, "reason": "global"}
                if manual:
                    if ms["manual_day"] == day:
                        return {"ok": False, "reason": "manual"}
                    ms["manual_day"] = day
                else:
                    if ms["runs_day"] == day and ms["runs"] >= 1:
                        return {"ok": False, "reason": "daily"}
                    ms["runs_day"], ms["runs"] = day, 1
                self.runs_daily[day] = self.runs_daily.get(day, 0) + 1
                return {"ok": True}
            if op == "mem_snapshot":
                rev = int(args.get("rev") or 0)
                snap = b["snaps"].get(rev) or (b["snaps"][max(b["snaps"])] if b["snaps"] else None)
                if snap is None:
                    return {"rev": 0}
                got = rev if rev in b["snaps"] else max(b["snaps"])
                return {"rev": got, **copy.deepcopy(snap)}
            if op == "rekey_page":
                active, out = args["active"], []
                for who, bx in self.people.items():
                    for c in bx["convs"].values():
                        if c["key_id"] and c["key_id"] != active:
                            out.append({"table": "conv", "uid": who, "id": c["id"], "rev": c["rev"],
                                        "key_id": c["key_id"], "meta": c["meta"], "body": c["body"]})  # fmt: skip
                    if bx["prefs"] and bx["prefs"]["key_id"] != active:
                        out.append({"table": "prefs", "uid": who, "id": "prefs", "rev": bx["prefs"]["rev"],
                                    "key_id": bx["prefs"]["key_id"], "body": bx["prefs"]["body"]})  # fmt: skip
                    for m in bx["mem"].values():
                        if m["key_id"] != active:
                            out.append({"table": "mem", "uid": who, "id": m["id"], "rev": 0, "key_id": m["key_id"],
                                        "body": m["body"]})  # fmt: skip
                    for r, snap in bx["snaps"].items():
                        if snap["key_id"] != active:
                            out.append({"table": "snap", "uid": who, "id": str(r), "rev": r, "key_id": snap["key_id"],
                                        "body": snap["body"]})  # fmt: skip
                return {"items": out[: int(args.get("limit") or 200)], "left": len(out)}
            if op == "rekey_put":
                bx = self._box(args["uid"])
                tbl, rid, old = args["table"], args["id"], args["old_key"]
                row = {"conv": lambda: bx["convs"].get(rid), "prefs": lambda: bx["prefs"],
                       "mem": lambda: bx["mem"].get(rid), "snap": lambda: bx["snaps"].get(int(rid))}[tbl]()  # fmt: skip
                if row is None or row.get("key_id") != old or (tbl in ("conv", "prefs") and row["rev"] != args["rev"]):
                    return {"ok": False}
                row["key_id"], row["body"] = args["key_id"], args["body"]
                if tbl == "conv":
                    row["meta"] = args["meta"]
                return {"ok": True}
            raise WorkspaceError("bad_request")

    def _projects(self, b: dict, op: str, args: dict) -> dict:
        """0013_projects.sql in memory: one sealed row per project, last write wins on the client's clock
        (``updated``), a tombstone for a deleted one (purged after TOMB_DAYS), at most MAX_PROJECTS live ones."""
        if op == "proj_rekey_page":  # across people, like rekey_page (scripts/rekey_workspace.py)
            out = [{"table": "project", "uid": who, "id": r["id"], "rev": r["rev"], "key_id": r["key_id"],
                    "body": r["body"]}
                   for who, bx in self.people.items() for r in bx.get("projects", {}).values()
                   if not r["deleted"] and r["key_id"] != args["active"]]  # fmt: skip
            return {"items": out[: int(args.get("limit") or 200)], "left": len(out)}
        if op == "proj_rekey_put":
            row = self._box(args["uid"])["projects"].get(args["id"])
            if row is None or row["deleted"] or row["key_id"] != args["old_key"] or row["rev"] != args["rev"]:
                return {"ok": False}
            row["key_id"], row["body"] = args["key_id"], args["body"]
            return {"ok": True}
        rows = b["projects"]
        old = self.clock() - TOMB_DAYS * 86400
        for pid in [k for k, r in rows.items() if r["deleted"] and r["server_at"] < old]:
            del rows[pid]
        if op == "proj_list":
            keep = ("id", "rev", "deleted", "updated", "key_id", "body")
            return {"items": [{k: r[k] for k in keep} for r in sorted(copy.deepcopy(list(rows.values())),
                                                                       key=lambda r: r["rev"])]}  # fmt: skip
        if op == "proj_wipe":
            rows.clear()
            return {"ok": True}
        if op == "proj_get":
            row = rows.get(str(args.get("id") or ""))
            keep = ("id", "rev", "deleted", "updated", "key_id", "body")
            return {"item": {k: row[k] for k in keep} if row else None}
        pid, updated = str(args.get("id") or ""), int(args.get("updated") or 0)
        cur = rows.get(pid)
        if cur is not None and updated < cur["updated"]:
            return {"ok": False, "code": "conflict", "rev": cur["rev"], "updated": cur["updated"],
                    "deleted": cur["deleted"]}  # fmt: skip
        if op == "proj_put":
            live = sum(1 for r in rows.values() if not r["deleted"])
            if (cur is None or cur["deleted"]) and live >= int(args.get("max_projects") or MAX_PROJECTS):
                return {"ok": False, "code": "quota", "projects": live}
            rows[pid] = {"id": pid, "rev": self._next(), "deleted": False, "updated": updated,
                         "key_id": args["key_id"], "body": args["body"], "server_at": self.clock()}  # fmt: skip
            return {"ok": True, "rev": rows[pid]["rev"]}
        if op == "proj_delete":
            rows[pid] = {"id": pid, "rev": self._next(), "deleted": True, "updated": updated, "key_id": None,
                         "body": None, "server_at": self.clock()}  # fmt: skip
            return {"ok": True, "rev": rows[pid]["rev"]}
        raise WorkspaceError("bad_request")

    def _bump(self, b: dict, args: dict) -> dict:
        """The person edited, paused or deleted a note: the new snapshot is the only one left (0009)."""
        ms = b["mem_state"]
        ms["rev"] += 1
        if args.get("snapshot"):
            b["snaps"] = {ms["rev"]: dict(args["snapshot"])}
        return {"ok": True, "rev": ms["rev"]}

    def forget(self, uid: str) -> None:
        """bird_forget's share: everything of this person goes."""
        with self._lock:
            self.people.pop(uid, None)


def from_settings(s) -> Workspace | None:
    if getattr(s, "supabase_url", None) and getattr(s, "supabase_secret_key", None):
        try:
            return SupabaseWorkspace(s.supabase_url, s.supabase_secret_key)
        except ValueError:
            return None
    return None
