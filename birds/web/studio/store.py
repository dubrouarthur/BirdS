"""Where a signed-in person's agents, skills and MCP servers live: Bird's Supabase database (schema ``studio``,
private, row level security on and no policy), reached only by the server with the secret key through one
security-definer function, ``public.bird_studio(op, owner, args)`` (``deploy/supabase/migrations/0003_studio.sql``).

``MemoryStore`` keeps the same contract in memory (tests). Without an account, nothing is stored on the server: the
page keeps the visitor's agents in the browser (``static/studio-data.js``).
"""

from __future__ import annotations

import copy
import threading
import time
from typing import Protocol

from . import spec

OPS = (
    "library", "library_import", "agent_save", "agent_delete", "agent_versions", "agent_restore", "skill_save", "skill_delete",
    "server_save", "server_delete", "server_secrets",
)  # fmt: skip
MAX_VERSIONS = 30
AGENT_WRITES = {"agent_save", "agent_restore", "agent_delete"}


class StoreError(RuntimeError):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class Store(Protocol):
    def call(self, op: str, owner: str, args: dict) -> dict: ...


class SupabaseStore:
    def __init__(self, url: str, key: str, *, client=None, timeout: float = 6.0):
        if not url.lower().startswith("https://") or not key:
            raise ValueError("the studio store needs an https URL and a secret key")
        self.url, self._key, self.timeout, self._client = url.rstrip("/"), key, timeout, client

    def _http(self):
        if self._client is None:
            import httpx

            self._client = httpx.Client(timeout=self.timeout, follow_redirects=False, trust_env=False)
        return self._client

    def call(self, op: str, owner: str, args: dict) -> dict:
        # Older RPCs reject unknown operations. They would silently ignore a new
        # argument on an existing operation during a staggered deployment.
        if op in AGENT_WRITES and "expected_version" in args:
            op += "_checked"
        r = self._http().post(
            self.url + "/rest/v1/rpc/bird_studio",
            json={"op": op, "owner": owner, "args": args},
            headers={"apikey": self._key, "Authorization": f"Bearer {self._key}"},
            timeout=self.timeout,
        )
        if r.status_code != 200:
            code = "store_error"
            try:
                msg = str((r.json() or {}).get("message") or "")
            except ValueError:
                msg = ""
            for known in ("import_conflict", "limit_agents", "limit_skills", "limit_servers", "not_found", "bad_request"):
                if known in msg:
                    code = known
            raise StoreError(code)
        out = r.json()
        if not isinstance(out, dict):
            raise StoreError("store_error")
        return out


class MemoryStore:
    """The SQL function's behaviour, in memory: one dict per owner."""

    def __init__(self):
        self.data: dict[str, dict] = {}
        self._lock = threading.RLock()

    def _box(self, owner: str) -> dict:
        return self.data.setdefault(owner, {"agents": {}, "versions": {}, "skills": {}, "servers": {}})

    def _import_library(self, owner: str, args: dict) -> dict:
        # Stage the whole transaction under the caller's lock. A late conflict or limit
        # cannot leave newly created skills or an incomplete agent history behind.
        staged = MemoryStore()
        records = staged.data[owner] = copy.deepcopy(self._box(owner))
        for kind in ("skill", "agent"):
            for item in args[kind + "s"]:
                existing = records[kind + "s"].get(item["id"])
                if existing is None:
                    staged.call(kind + "_save", owner, {kind: item})
                elif kind == "agent":
                    if existing["spec"] != item:
                        raise StoreError("import_conflict")
                elif any(existing.get(k) != item.get(k) for k in ("name", "description", "body", "license")):
                    raise StoreError("import_conflict")
        self.data[owner] = records
        return {"ok": True, **{kind: [item["id"] for item in rows] for kind, rows in args.items()}}

    def call(self, op: str, owner: str, args: dict) -> dict:  # noqa: C901 - one branch per operation, like the SQL
        with self._lock:
            if op == "library_import":
                return self._import_library(owner, args)
            b = self._box(owner)
            if op in AGENT_WRITES and "expected_version" in args:
                key = args["agent"]["id"] if op == "agent_save" else args["id"]
                current = b["agents"].get(key, {}).get("version", 0)
                if current != args["expected_version"]:
                    return {"ok": False, "code": "version_conflict", "version": current}
            now = time.time()
            if op == "library":
                agents = [{**copy.deepcopy(a["spec"]), "version": a["version"], "updated_at": a["updated_at"]}
                          for a in b["agents"].values()]  # fmt: skip
                servers = [{**copy.deepcopy(s), "has_secret": bool(s.get("token_sealed"))} for s in b["servers"].values()]
                for s in servers:
                    s.pop("token_sealed", None)
                return {"agents": agents, "skills": copy.deepcopy(list(b["skills"].values())), "servers": servers}
            if op == "agent_save":
                a = args["agent"]
                if a["id"] not in b["agents"] and len(b["agents"]) >= spec.MAX_AGENTS:
                    raise StoreError("limit_agents")
                prev = b["agents"].get(a["id"])
                version = (prev["version"] if prev else 0) + 1
                b["agents"][a["id"]] = {"spec": copy.deepcopy(a), "version": version, "updated_at": now}
                vs = b["versions"].setdefault(a["id"], [])
                vs.append({"version": version, "spec": copy.deepcopy(a), "created_at": now})
                del vs[:-MAX_VERSIONS]
                return {"version": version, "updated_at": now}
            if op == "agent_delete":
                b["agents"].pop(args["id"], None)
                b["versions"].pop(args["id"], None)
                return {"ok": True}
            if op == "agent_versions":
                if args["id"] not in b["agents"]:
                    raise StoreError("not_found")
                return {"versions": [{"version": v["version"], "created_at": v["created_at"], "name": v["spec"]["name"]}
                                     for v in reversed(b["versions"].get(args["id"], []))]}  # fmt: skip
            if op == "agent_restore":
                old = next((v for v in b["versions"].get(args["id"], []) if v["version"] == args["version"]), None)
                if old is None:
                    raise StoreError("not_found")
                got = self.call("agent_save", owner, {"agent": old["spec"]})
                return {"agent": copy.deepcopy(old["spec"]), **got}
            if op == "skill_save":
                s = args["skill"]
                if s["id"] not in b["skills"] and len(b["skills"]) >= spec.MAX_SKILLS:
                    raise StoreError("limit_skills")
                b["skills"][s["id"]] = {**copy.deepcopy(s), "updated_at": now}
                return {"ok": True}
            if op == "skill_delete":
                b["skills"].pop(args["id"], None)
                return {"ok": True}
            if op == "server_save":
                s = args["server"]
                if s["id"] not in b["servers"] and len(b["servers"]) >= spec.MAX_SERVERS:
                    raise StoreError("limit_servers")
                old = b["servers"].get(s["id"]) or {}
                sealed = args.get("token_sealed") if not args.get("keep_secret") else old.get("token_sealed")
                b["servers"][s["id"]] = {**copy.deepcopy(s), "token_sealed": sealed, "updated_at": now}
                return {"ok": True, "has_secret": bool(sealed)}
            if op == "server_delete":
                b["servers"].pop(args["id"], None)
                return {"ok": True}
            if op == "server_secrets":
                return {"secrets": {i: b["servers"][i].get("token_sealed") for i in args["ids"] if i in b["servers"]}}
            raise StoreError("bad_request")


def from_settings(s) -> Store | None:
    if getattr(s, "supabase_url", None) and getattr(s, "supabase_secret_key", None):
        try:
            return SupabaseStore(s.supabase_url, s.supabase_secret_key)
        except ValueError:
            return None
    return None
