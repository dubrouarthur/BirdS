"""Which runner serves a call: the routing seam of the environments.

Decision of 11/12/2026 (docs/audit/2026-12-11/env-DECISION.md § 0.2): the harness changes one thing, the base URL
and the token of the runner come from here instead of two settings. Today every call resolves to the shared runner
of ``BIRD_RUNNER_URL`` / ``BIRD_RUNNER_TOKEN`` (« Calcul »), exactly as before: ``routed(cfg)`` returns an object the
functions of ``birds/harness/runner.py`` take unchanged. « Atelier » (one private runner per account + project,
same HTTP contract) plugs in through ``workspaces``: a registry that is not built yet; without it, project work
falls back to « Calcul » without packages and the target says so (``fallback``).

Nothing here is given to the model or to the page: a target holds an address and a bearer token.
"""

from __future__ import annotations

import hashlib
import hmac
import os
from dataclasses import dataclass, field
from typing import Protocol

from . import model

SWITCHES = {
    # name -> default. "0": off; "owner": the owner's accounts only; "1": everyone.
    "BIRD_SESSION_PANEL": "1",  # the panel only reads what the page and the project already hold
    "BIRD_ENVIRONMENTS": "0",  # the environment record and its settings sheet
    "BIRD_ATELIER": "0",  # a private runner per account + project (needs the fleet: not built)
}


def switch(name: str, env=None) -> str:
    """A ``0 / owner / 1`` switch of the decision (§ 7), read from the process environment."""
    env = os.environ if env is None else env
    raw = str(env.get(name) or "").strip().lower()
    if raw in ("1", "on", "true", "yes", "all"):
        return "1"
    if raw == "owner":
        return "owner"
    if raw in ("0", "off", "false", "no"):
        return "0"
    return SWITCHES.get(name, "0")


def allowed(name: str, *, owner: bool = False, env=None) -> bool:
    v = switch(name, env)
    return v == "1" or (v == "owner" and owner)


@dataclass(frozen=True)
class Target:
    """One runner to call. ``env``: the built-in that serves (« calcul » even for a project when Atelier could not);
    ``asked``: the one the work was meant for; ``fallback``: why they differ, or ""."""

    env: str
    url: str | None
    token: str | None = field(default=None, repr=False)  # never in a log
    asked: str = ""
    fallback: str = ""  # "" | "atelier_off" | "atelier_unavailable"
    net: str = "none"  # the network level this call may use on that runner

    @property
    def configured(self) -> bool:
        return bool(self.url and self.token)


class Workspaces(Protocol):
    """The registry of Atelier workspaces (WP-E5, not built): where the private runner of (owner, project) answers,
    or None when there is none right now (cap reached, incident, still preparing)."""

    def target(self, owner: str, project_key: str) -> tuple[str, str] | None: ...


def runner_for(cfg, env: model.Environment | None = None, *, owner: str = "", project_key: str = "",
               workspaces: Workspaces | None = None) -> Target:  # fmt: skip
    """The runner of this call. ``cfg``: anything with ``runner_url`` / ``runner_token`` (the settings, a harness
    Config). No environment, or « Calcul »: today's shared runner. « Atelier »: the workspace's own runner when the
    registry has one, else the shared runner **without network** (the gate of § 0.3). « Hors ligne »: nothing."""
    env = env or model.BUILTINS["calcul"]
    shared = (getattr(cfg, "runner_url", None) or None, getattr(cfg, "runner_token", None) or None)
    if env.kind == "secure":
        return Target("secure", None, None, asked=env.id)
    if env.kind == "dedicated":
        got = None
        if workspaces is not None and owner and project_key:
            got = workspaces.target(owner, project_key)
        if got and got[0] and got[1]:
            return Target(env.id, str(got[0]), str(got[1]), asked=env.id, net=env.network.level)
        return Target("calcul", *shared, asked=env.id,
                      fallback="atelier_off" if workspaces is None else "atelier_unavailable")  # fmt: skip
    return Target("calcul", *shared, asked=env.id)


class _Routed:
    """``cfg`` with the runner of ``target``: what ``birds/harness/runner.py`` reads (``runner_url``,
    ``runner_token``) comes from the target, every other attribute from the original."""

    __slots__ = ("_cfg", "_target")

    def __init__(self, cfg, target: Target):
        object.__setattr__(self, "_cfg", cfg)
        object.__setattr__(self, "_target", target)

    @property
    def runner_url(self):
        return self._target.url

    @property
    def runner_token(self):
        return self._target.token

    @property
    def runner_kind(self) -> str | None:
        # A fallback is served by Calcul, even when the underlying config requested Atelier.
        return {"atelier": "private", "calcul": "shared"}.get(self._target.env)

    @property
    def runner_target(self) -> Target:
        return self._target

    def __getattr__(self, name):
        return getattr(self._cfg, name)

    def __setattr__(self, name, value):
        setattr(self._cfg, name, value)

    def __repr__(self) -> str:  # never the token
        return f"<routed {self._target.env} for {self._target.asked or self._target.env}>"


def routed(cfg, env: model.Environment | None = None, **kw):
    """``cfg`` as the runner client wants it, for the runner of this call: ``runner.execute(route.routed(cfg), …)``
    is today's call, byte for byte (same address, same token, same session). The callers are switched one by one."""
    return _Routed(cfg, runner_for(cfg, env, **kw))


def legacy_session(cfg, ctx=None) -> str:
    """Today's working folder (one per conversation, named by a hash): ``runner.session_of``, unchanged."""
    from birds.harness import runner

    return runner.session_of(cfg, ctx)


def _hkdf(secret: bytes, info: bytes, n: int = 32) -> bytes:
    """HKDF-SHA256 (RFC 5869), one block: no new key, the derivations come from the data key (§ 7)."""
    prk = hmac.new(b"bird-envs:v1", secret, hashlib.sha256).digest()
    return hmac.new(prk, info + b"\x01", hashlib.sha256).digest()[:n]


def session_for(secret: bytes, owner: str, project_key: str) -> str:
    """The working folder of a project for one account: server-keyed, so two accounts never derive the same one
    and an id the browser knows (the project's capability, a conversation id) derives nothing by itself."""
    if not secret or not owner or not project_key:
        raise ValueError("a session needs the server's key, an owner and a project")
    o, p = owner.encode(), project_key.encode()
    info = b"session\x00" + len(o).to_bytes(4, "big") + o + p  # length-prefixed: no two pairs share an encoding
    return _hkdf(bytes(secret), info).hex()[:40]
