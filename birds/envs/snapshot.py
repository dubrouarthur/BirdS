"""What the Session panel shows of the server's side: one stateless snapshot (env-DECISION.md § 5.3).

Every value comes from the harness, the project's git store or the runner's own statement (``/healthz``); nothing
from a model's text. Never in a block: a provider, a region, a machine size, a host name, a token, a sandbox id, an
image name (``tests/test_envs_snapshot.py`` scans the payload). The route returns only the blocks it can know: the
tasks, the outputs and the connectors of a conversation are held by the page today (session-panel-data.js) and
arrive here with the run store and runner v11 (WP-E4, WP-E6).
"""

from __future__ import annotations

import hashlib
import re
import threading
import time
from datetime import UTC, datetime

from . import model, route

FACTS_TTL = 60.0  # the runner's statement is read at most once a minute per machine
DOWN_TTL = 15.0  # a runner that did not answer is asked again sooner (it may be waking)
LOG_WINDOW = 60  # versions read for the totals
_FACTS: dict[tuple[str, bool], tuple[float, dict, bytes]] = {}
_LOCK = threading.Lock()


def _iso(ts: float | int | None) -> str | None:
    if not ts:
        return None
    return datetime.fromtimestamp(float(ts), UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def etag(block: dict) -> str:
    from birds.web import tokens

    return tokens.digest({k: v for k, v in block.items() if k != "etag"})[:16]


def facts_of(health: dict | None) -> dict:
    """The runner's own statement, reduced to what a person can be told: its state and what it can do."""
    if not isinstance(health, dict) or not health.get("ok"):
        return {"state": "unavailable", "tools": [], "network": None}
    try:
        v = int(health.get("version") or 0)
    except (TypeError, ValueError, OverflowError):
        v = 0
    tools = ["python"]
    if v >= 5:
        tools.append("commands")
    if v >= 8 and isinstance(health.get("background"), dict):
        tools.append("background")
    if health.get("browser"):
        tools.append("browser")
    # « isolated »: no interface at all; « open »: the runner itself says its programs can reach the network, and
    # the panel must then not claim « sans réseau »
    net = {"isolated": "none", "open": "open"}.get(str(health.get("network") or ""))
    return {"state": "ready" if health.get("ready", True) else "unavailable", "tools": tools, "network": net}


def runner_facts(target: route.Target, *, client=None, now: float | None = None, health=None, atelier_check=None) -> dict:
    """Capability discovery of the runner of ``target``: ``not_configured`` (said honestly, nothing is asked), else
    its ``/healthz`` read with a short cache. ``health``: the reader (tests), default ``birds.harness.runner.health``."""
    if target.env == "secure":
        return {"state": "none", "tools": [], "network": "none"}
    if not target.configured:
        return {"state": "not_configured", "tools": [], "network": None}
    now = time.monotonic() if now is None else now
    key = (str(target.url), atelier_check is not None)
    # Providers may recycle a private URL. Never certify its replacement using the
    # old machine's isolation and package checks, or retain its bearer credential.
    binding = hashlib.sha256(str(target.token).encode()).digest()
    with _LOCK:
        got = _FACTS.get(key)
    if got is not None and got[2] == binding and now - got[0] < (FACTS_TTL if got[1]["state"] == "ready" else DOWN_TTL):
        return got[1]
    if health is None:
        from birds.harness import runner

        health = runner.health

    class _Cfg:
        runner_url, runner_token = target.url, target.token

    response = health(_Cfg, client)
    facts = facts_of(response)
    if not atelier_check:
        # Match project_runner's shared execution gate. "ok" alone describes a
        # responding service, not a runner able to execute this user's code.
        from birds.workshop.lifecycle import serving

        if not serving(response):
            facts.update(state="unavailable", tools=[])
    elif reason := atelier_check(response):
        facts.update(state="unavailable", tools=[], issue=reason)
    elif facts["state"] == "ready" and "commands" in facts["tools"]:
        # The isolated terminal may have a separate, restricted package gate. Only keep known
        # registry IDs from this runner's own statement, never a URL, a token or a configured wish.
        packages = response.get("packages")
        if packages == []:
            facts["packages_closed"] = True
        if isinstance(packages, list):
            facts["registries"] = [key for key in ("npm", "pypi") if key in packages]
    with _LOCK:
        _FACTS[key] = (now, facts, binding)
    return facts


def environment_block(env: model.Environment, target: route.Target, facts: dict, *, lang: str = "fr",
                      mode: str = "online", project: dict | None = None, editable: bool = False,
                      private_chat: bool = False) -> dict:  # fmt: skip
    """Block 1. ``env``: the policy the work is meant for; ``target``: the runner that serves it (a fallback is
    said); ``facts``: what that runner states. The network shown is what really applies to the call."""
    served = model.BUILTINS.get(target.env, env)
    pub = model.public(env if not target.fallback else served, lang)
    if private_chat and not project and pub["kind"] == "dedicated":
        pub["place"] = ("Isolated computer reserved for your account" if lang == "en"
                        else "Ordinateur isolé réservé à votre compte")
    state = facts.get("state") or "unavailable"
    net = dict(pub["network"])
    if target.fallback:
        net = {"level": "none", "hosts": []}
    elif (mode == "online" and (project or private_chat) and env.kind == "dedicated" and target.env == env.id
          and state == "ready" and facts.get("registries")):
        # A later relay/store check can mark a previously healthy machine unavailable.
        # Leave policy, direct network access and Bird's own web tools independent.
        net["registries"] = list(facts["registries"])
    out = {
        **pub,
        "mode": mode if mode in ("online", "local", "secure") else "online",
        "editable": bool(editable and not env.kind == "secure"),
        "state": state,  # none | not_configured | ready | unavailable (preparing… arrive with Atelier)
        "asked": env.id,
        "fallback": target.fallback or None,
        "network": {**net, "declared": facts.get("network")},
        "tools": list(facts.get("tools") or []),
        "project": project,
    }
    if facts.get("issue"):
        out["issue"] = facts["issue"]
    out["etag"] = etag(out)
    return out


def project_of(meta: dict, repo, head: str | None, unpublished: int | None) -> dict:
    gh = meta.get("github") if isinstance(meta.get("github"), dict) else None
    return {"name": str(meta.get("name") or "Projet")[:120],
            "github": str(gh.get("full_name") or "")[:140] or None if gh else None,
            "branch": repo.head_branch(), "unpublished_versions": unpublished if gh else None}  # fmt: skip


def _totals(changes: list[dict]) -> dict:
    return {"add": sum(int(c.get("plus") or 0) for c in changes), "del": sum(int(c.get("minus") or 0) for c in changes),
            "files": len(changes)}  # fmt: skip


def changes_block(meta: dict, repo) -> tuple[dict | None, int | None]:
    """Block 5 from the project's git store: the last version, the whole project, and — when the project is linked
    to GitHub (``meta["github"]``, written by the publish route) — what is not published yet. Returns (block or
    None before the first version, versions not published or None when unknown)."""
    head = repo.ref()
    if not head:
        return None, None
    log = repo.log(limit=LOG_WINDOW + 1)
    more = len(log) > LOG_WINDOW
    log = log[:LOG_WINDOW]
    shas = [c.sha for c in log]
    units: list[dict] = []
    gh = meta.get("github") if isinstance(meta.get("github"), dict) else None
    ahead: int | None = None
    published = None
    if gh:
        at = str(gh.get("head") or "")
        published = {"repo": str(gh.get("full_name") or "")[:140], "branch": str(gh.get("branch") or "")[:100],
                     "url": str(gh.get("url") or "")[:300] if str(gh.get("url") or "").startswith("https://github.com/")
                     else None, "at": _iso(gh.get("at")), "in_sync": at == head}  # fmt: skip
        if at == head:
            ahead = 0
        elif at in shas:
            ahead = shas.index(at)
            units.append({"kind": "unpublished", "versions": ahead, **_totals(repo.changes(at, head))})
        else:
            units.append({"kind": "unpublished", "versions": None, "add": None, "del": None, "files": None})
    last = log[0]
    parent = last.parents[0] if last.parents and repo.has(last.parents[0]) else None
    units.append({"kind": "last", "short": last.sha[:7], "subject": last.subject[:160], "at": _iso(last.time),
                  **_totals(repo.changes(parent, head))})  # fmt: skip
    if len(log) > 1:
        units.append({"kind": "project", "versions": len(log), "more": more,
                      **_totals(repo.changes(log[-1].sha, head))})  # fmt: skip
    block = {"units": units, "published": published, "head": head[:7], "versions": len(log), "more": more}
    pub = meta.get("publish") if isinstance(meta.get("publish"), dict) else None
    host = str((pub or {}).get("host") or "")
    # an app put online from the canvas (« Publier », docs/PUBLISH.md): its address, and whether Bird is ahead of it
    if pub and pub.get("state") in ("live", "unverified") and re.fullmatch(r"[a-z0-9-]{1,63}\.vercel\.app", host):
        block["online"] = {"host": host, "url": "https://" + host, "in_sync": str(pub.get("head") or "") == head,
                           "at": _iso(pub.get("at"))}  # fmt: skip
    block["etag"] = etag(block)
    return block, ahead


def build(blocks: dict, *, have: dict | None = None, now: float | None = None) -> dict:
    """The snapshot: the blocks the route could know; one the page already holds (``have[block] == etag``) comes
    back as ``{"etag", "same": true}``."""
    out: dict = {"v": 1, "generated_at": _iso(time.time() if now is None else now)}
    have = have if isinstance(have, dict) else {}
    for name, block in blocks.items():
        if block is None:
            continue
        out[name] = {"etag": block["etag"], "same": True} if have.get(name) == block.get("etag") else block
    return out
