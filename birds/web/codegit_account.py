"""Use the GitHub chat connector for projects. No credential cache, no browser copy for account OAuth."""

from __future__ import annotations

from birds.harness.mcp_github import GITHUB_MCP
from birds.harness.tools.connectors import connector_id

from .studio import chat_store, identity

GITHUB_ID = connector_id(GITHUB_MCP)


def current(request):
    me = identity.current(request)
    cfg = getattr(request.app.state, "connectors", None)
    return me, cfg if me.signed_in and getattr(cfg, "store", None) is not None else None


def connected(me, cfg) -> bool:
    """Only the exact full endpoint and a GitHub bearer, never the readonly URL or a resource-bound MCP bundle."""
    records = cfg.store.call("list", me.user_id, {})["connectors"]
    return any(r.get("id") == GITHUB_ID and r.get("url") == GITHUB_MCP
               and r.get("auth") == {"kind": "bearer"} and r.get("has_secret") is True for r in records)


def credential(me, cfg) -> str | None:
    """Re-read the current record and just this secret, so deletion or replacement takes effect on the next call."""
    if not connected(me, cfg):
        return None
    return cfg.store.call("secrets", me.user_id, {"ids": [GITHUB_ID]})["secrets"].get(GITHUB_ID)


def save(me, cfg, sealed: str) -> int | None:
    # Tools are discovered by the chat on first use, just as for browser records. Never store guessed rights.
    rec = {"id": GITHUB_ID, "url": GITHUB_MCP, "label": "GitHub", "auth": {"kind": "bearer"}, "tools": [],
           "about": {"publisher": "GitHub", "source": "bird", "registry": "io.github.github/github-mcp-server"}}
    if cfg.store.call("save", me.user_id, {"connector": rec, "token_sealed": sealed}).get("ok") is not True:
        raise RuntimeError("save failed")
    try:
        return len(chat_store.mcp_records(cfg.store.call("list", me.user_id, {})))
    except Exception:  # noqa: BLE001 - a count is optional and cannot undo a successful save
        return None
