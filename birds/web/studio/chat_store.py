"""Where a signed-in person's chat connectors live (docs/MCP.md): Bird's database, table ``studio.chat_connectors``
(private schema, row level security on and no policy), reached only by the server with the secret key through one
security-definer function, ``public.bird_connectors(op, owner, args)`` (``deploy/supabase/migrations/
0019_chat_connectors.sql``). The same mechanism as Bird AI Studio's MCP servers (``store.py``).

Without an account nothing is stored on the server: the page keeps the connectors in the browser, with the
**sealed** secret only (``static/connectors-store.js``), and sends them with each chat turn.

Operations: ``list`` (records without secrets), ``secrets`` (sealed values of some ids, for a turn), ``save``,
``delete``, ``swap_secret`` (compare and replace: an OAuth refresh that rotated the refresh token; the turn that
loses the race reads the winner's value). ``MemoryStore`` keeps the same contract in memory (tests, demo).
"""

from __future__ import annotations

import copy
import threading
import time

from .store import StoreError

OPS = ("list", "secrets", "save", "delete", "swap_secret", "reserve")
MAX_CONNECTORS = 20

# These are sealed, account-only brief sources. They are never remote MCP servers.
PERSONAL_IDS = {"gmail": "brief-google-gmail", "calendar": "brief-google-calendar"}


# The sealed connections of « Publier » (birds/web/publish_web.py): a hosting or database account, never an MCP
# server. They share the table and its sealing, and never reach a chat turn or the connectors list.
PUBLISH_IDS = frozenset({"publish-vercel", "publish-supabase"})
_NOT_MCP = frozenset(PERSONAL_IDS.values()) | PUBLISH_IDS


def mcp_records(result: dict) -> list[dict]:
    return [r for r in result.get("connectors") or [] if isinstance(r, dict) and r.get("id") not in _NOT_MCP]


class SupabaseStore:
    def __init__(self, url: str, key: str, *, client=None, timeout: float = 6.0):
        if not url.lower().startswith("https://") or not key:
            raise ValueError("the connector store needs an https URL and a secret key")
        self.url, self._key, self.timeout, self._client = url.rstrip("/"), key, timeout, client

    def _http(self):
        if self._client is None:
            import httpx

            self._client = httpx.Client(timeout=self.timeout, follow_redirects=False, trust_env=False)
        return self._client

    def call(self, op: str, owner: str, args: dict) -> dict:
        if op not in OPS:
            raise StoreError("bad_request")
        r = self._http().post(
            self.url + "/rest/v1/rpc/bird_connectors",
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
            for known in ("limit_connectors", "not_found", "bad_request", "stale_secret"):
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
        self.data: dict[str, dict[str, dict]] = {}
        self._lock = threading.RLock()

    def call(self, op: str, owner: str, args: dict) -> dict:
        with self._lock:
            box = self.data.setdefault(owner, {})
            if op == "list":
                out = []
                for rec in box.values():
                    pub = copy.deepcopy(rec)
                    pub["has_secret"] = bool(pub.pop("token_sealed", None))
                    out.append(pub)
                return {"connectors": sorted(out, key=lambda r: r.get("created_at", 0))}
            if op == "secrets":
                return {"secrets": {i: box[i].get("token_sealed") for i in args.get("ids") or [] if i in box}}
            if op == "reserve":
                key = args.get("id")
                if key not in PERSONAL_IDS.values() or not args.get("marker"):
                    raise StoreError("bad_request")
                if key in box:
                    return {"ok": False}
                box[key] = {"id": key, "label": "Gmail" if key == PERSONAL_IDS["gmail"] else "Google Calendar",
                            "url": "https://accounts.google.com", "auth": {"kind": "oauth"},
                            "about": {"source": "personal"}, "tools": [], "token_sealed": args["marker"],
                            "created_at": time.time()}
                return {"ok": True}
            if op == "save":
                c = args["connector"]
                if c["id"] in PERSONAL_IDS.values():
                    raise StoreError("bad_request")
                free = {*PERSONAL_IDS.values(), *PUBLISH_IDS}  # not MCP connectors: outside the 20, both ways
                if c["id"] not in box and c["id"] not in free and len(box.keys() - free) >= MAX_CONNECTORS:
                    raise StoreError("limit_connectors")
                old = box.get(c["id"]) or {}
                box[c["id"]] = {**copy.deepcopy(c), "token_sealed": args.get("token_sealed"),
                                "created_at": old.get("created_at") or time.time(), "updated_at": time.time()}  # fmt: skip
                return {"ok": True}
            if op == "delete":
                box.pop(args.get("id"), None)
                return {"ok": True}
            if op == "swap_secret":
                rec = box.get(args.get("id"))
                if rec is None:
                    raise StoreError("not_found")
                if rec.get("token_sealed") != args.get("old"):
                    return {"ok": False, "current": rec.get("token_sealed")}
                rec["token_sealed"], rec["updated_at"] = args.get("new"), time.time()
                return {"ok": True}
            raise StoreError("bad_request")


def from_settings(s):
    if getattr(s, "supabase_url", None) and getattr(s, "supabase_secret_key", None):
        try:
            return SupabaseStore(s.supabase_url, s.supabase_secret_key)
        except ValueError:
            return None
    return None
