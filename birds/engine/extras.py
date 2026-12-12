"""The person's connectors and a Studio agent's MCP servers as tools of an engine turn (orchestrator 12/12/2026,
decision 2: the MCP gateway proxies them).

The engine never sees a connector's address nor its token: Bird's server opens the sealed secret (``seal``, an
OAuth bundle refreshed when due), calls the server with Bird's own MCP client and its egress rules
(``birds/web/studio/mcp.py``), and runs each call through ``birds/harness/extras.call``, exactly as in the chat:
arguments checked against the server's schema, the result framed as external data (defanged, redacted, scanned), a
tool not declared read-only asks the person before **each** call (the confirmation card), and after a result that
looked like orders **every** tool asks. Names are Bird's (``<connector>_<tool>``, ``runner.model_name``).

**What the session keeps** (``session["extras"]``, the session itself sealed), from ``refs``:
- ``connectors``: with an account, references only (``{"storage": "account", "user", "owner", "ids", "off"}``):
  the records and their sealed secrets are read again from the account's store when the turn lists its tools (an
  OAuth refresh is written back there, compare-and-replace); for a visitor, the records and sealed values the browser
  sent for this turn (opened only with Bird's key). ``off``: the connectors the person switched off;
- ``studio``: the agent's validated payload and the sealed values of its servers.

**Many tools, no cut by rule**: every tool of every connector is offered; they are served on the deferred endpoint
(``catalog.PARTS`` « more »), behind the engine's own tool search: the model finds the one the request needs by its
name and description. A Studio agent's own tools (8 at most) stay with Bird's tools, always loaded.

**Cost**: listing a turn's servers takes up to 5 s; the listing is kept per turn in this process for ``TTL_S``
(each ``tools/call`` rebuilds the turn), its clients closed when it leaves. The pilot reads ``sealed_updates`` to
hand a visitor's browser the sealed values an OAuth refresh renewed (as the chat's ``connectors`` event does).
"""

from __future__ import annotations

import threading
import time
from collections import OrderedDict

STORAGES = ("account", "browser")
TTL_S = 300.0
MAX_TURNS = 64  # turns whose listing this process keeps
MAX_TOOLS = 200  # tools of one turn's connectors: the engine's tool search reads them all, none is chosen by a rule


def refs(connectors: dict | None = None, studio: dict | None = None, *, off=()) -> dict:
    """What an engine session keeps of a chat request's connectors (``chat_connectors.resolve_chat``) and Studio
    payload (``studio.api.resolve_chat``): references and sealed values, never a secret in clear nor a config."""
    out: dict = {}
    if isinstance(connectors, dict) and connectors.get("items"):
        dropped = sorted({str(x) for x in off or () if isinstance(x, str)})
        if connectors.get("storage") == "account" and connectors.get("user"):
            out["connectors"] = {"storage": "account", "user": str(connectors["user"]),
                                 "owner": str(connectors.get("owner") or ""),
                                 "ids": [str(r.get("id")) for r in connectors["items"] if isinstance(r, dict)],
                                 "off": dropped}  # fmt: skip
        else:
            out["connectors"] = {"storage": "browser", "owner": str(connectors.get("owner") or ""),
                                 "items": [r for r in connectors["items"] if isinstance(r, dict)], "off": dropped}  # fmt: skip
    if isinstance(studio, dict) and isinstance(studio.get("payload"), dict):
        out["studio"] = {"payload": studio["payload"], "owner": str(studio.get("owner") or ""),
                         "secrets": studio.get("secrets") if isinstance(studio.get("secrets"), dict) else None}  # fmt: skip
    return out


class Resolver:
    """``extras_of(session)`` of the gateway (``engine_web.register``): the turn's connector and Studio tools
    (``ExtraTool``). ``connectors_cfg``: the chat connectors' ``ChatConfig``; ``studio_cfg``: Studio's config."""

    def __init__(self, connectors_cfg=None, studio_cfg=None, *, http_factory=None, clock=time.monotonic,
                 ttl_s: float = TTL_S):  # fmt: skip
        self.connectors_cfg, self.studio_cfg = connectors_cfg, studio_cfg
        self.http_factory, self.clock, self.ttl_s = http_factory, clock, ttl_s
        self._lock = threading.Lock()
        self._turns: OrderedDict[str, tuple[float, list, list, dict]] = OrderedDict()

    def __call__(self, session: dict) -> list:
        refs_ = session.get("extras") or {}
        if not refs_:
            return []
        tid = str(session.get("tid") or "")
        with self._lock:
            hit = self._turns.get(tid)
            if hit is not None and self.clock() - hit[0] < self.ttl_s:
                self._turns.move_to_end(tid)
                return list(hit[1])
        tools, clients, sealed = self._list(session, refs_)
        with self._lock:
            old = self._turns.pop(tid, None)
            self._turns[tid] = (self.clock(), tools, clients, sealed)
            gone = [old] if old is not None else []
            while len(self._turns) > MAX_TURNS:
                gone.append(self._turns.popitem(last=False)[1])
        for g in gone:
            _close(g[2])
        return list(tools)

    def sealed_updates(self, tid: str) -> dict:
        """{connector id: new sealed value} an OAuth refresh made for a visitor's turn (the browser keeps them)."""
        with self._lock:
            hit = self._turns.get(tid)
            return dict(hit[3]) if hit else {}

    def forget(self, tid: str) -> None:
        """End of turn: the listing goes and its clients are closed."""
        with self._lock:
            hit = self._turns.pop(tid, None)
        if hit is not None:
            _close(hit[2])

    def _list(self, session: dict, refs_: dict) -> tuple[list, list, dict]:
        tools, clients, sealed = [], [], {}
        lang = "en" if session.get("lang") == "en" else "fr"
        st = refs_.get("studio")
        if isinstance(st, dict) and self.studio_cfg is not None:
            from birds.web.studio import runner

            cfg = self.studio_cfg
            try:
                run = runner.attach(st["payload"], owner=st.get("owner") or "", key=cfg.key, policy=cfg.policy,
                                    secrets=st.get("secrets"), http_factory=self.http_factory)  # fmt: skip
            except Exception:  # noqa: BLE001 - a Studio server away: the turn runs with Bird's tools
                run = None
            if run is not None:
                tools += run.extras
                clients += run.clients
        conn = refs_.get("connectors")
        if isinstance(conn, dict) and self.connectors_cfg is not None:
            from birds.web.studio import chat_connectors as cc

            cfg = self.connectors_cfg
            items = self._items(conn, cc)
            off = set(conn.get("off") or ())
            items = [r for r in items if r.get("id") not in off]
            if items:
                swap = None
                if conn.get("storage") == "account" and cfg.store is not None:
                    def swap(cid: str, old: str, new: str) -> str:
                        got = cfg.store.call("swap_secret", conn["user"], {"id": cid, "old": old, "new": new})
                        return new if got.get("ok") else (got.get("current") or new)
                try:
                    run = cc.attach(items, owner=conn.get("owner") or "", key=cfg.key, policy=cfg.policy,
                                    words=str(session.get("request") or ""), lang=lang, llm=None, tok=None,
                                    http_factory=self.http_factory, swap=swap, limit=MAX_TOOLS)  # fmt: skip
                except Exception:  # noqa: BLE001 - the connectors away: the turn runs with Bird's tools
                    run = None
                if run is not None:
                    taken = {t.name for t in tools}
                    tools += [t for t in run.extras if t.name not in taken]
                    clients += run.clients
                    if conn.get("storage") == "browser":
                        sealed = dict(run.sealed)
        return tools, clients, sealed

    def _items(self, conn: dict, cc) -> list[dict]:
        cfg = self.connectors_cfg
        if conn.get("storage") == "browser":
            out = []
            for r in (conn.get("items") or [])[: cc.MAX_CONNECTORS]:
                try:
                    out.append(cc.clean(r, cfg.policy))
                except Exception:  # noqa: BLE001 - spec.SpecError: that record is left out
                    continue
            return out
        if conn.get("storage") != "account" or cfg.store is None or not conn.get("user"):
            return []
        try:
            got = cfg.store.call("list", conn["user"], {})
            recs = [r for r in got.get("connectors") or [] if isinstance(r, dict) and r.get("id") in
                    set(conn.get("ids") or ())]  # fmt: skip
            secrets = (cfg.store.call("secrets", conn["user"], {"ids": [r["id"] for r in recs]}).get("secrets")
                       or {})  # fmt: skip
        except Exception:  # noqa: BLE001 - the store is away: no connector this time
            return []
        out = []
        for r in recs[: cc.MAX_CONNECTORS]:
            try:
                out.append({**cc.clean(r, cfg.policy), **({"sealed": secrets[r["id"]]} if secrets.get(r["id"]) else {})})
            except Exception:  # noqa: BLE001 - spec.SpecError
                continue
        return out


def _close(clients: list) -> None:
    for c in clients or ():
        try:
            c.close()
        except Exception:  # noqa: BLE001 - leaving anyway
            pass
