"""« Système d'agent par modèle » (docs/ADMIN.md, docs/MODELS.md § 3 bis): the owner chooses, in the console, which
agent system each model runs (birds/harness/agentsystem.py: guided | agent | agent_loop), and sees what is really in
force (route, context window, agent loop and work loop on or off).

Where the choice lives, so that every serverless instance follows it (the same way as birds/web/model_switch.py):

- **Bird's database** (``bird.app_settings``, key ``agent_systems``, through ``public.bird_agent_systems``:
  deploy/supabase/migrations/0020_agent_systems.sql, the server's secret key): written by the console, read by each
  instance at most every ``TTL_S`` seconds. A read that fails keeps the last value seen;
- no database on the deployment: the console's choice is kept in this process only (one instance: a local run, the
  tests) and the model's environment variable (``ModelSpec.env_system``) is the lasting setting.

Applied per turn by ``agentsystem.apply`` (birds/web/backends.py ``HarnessBackend._config``): stored choice >
environment variable > the model's code default. A choice the model cannot run is refused here (422) and, were it
ever in the store, skipped by the resolver.

Registry keys and system names only: never a person, an address or a key.
"""

from __future__ import annotations

import os
import threading
import time
from collections.abc import Callable, Mapping

from fastapi import Request
from pydantic import BaseModel, ConfigDict, Field

from birds.harness import agentsystem, models

TTL_S = 30.0  # how long an instance trusts what it read (the console says « dans les 30 secondes »)
READ_TIMEOUT_S = 2.0


class ChoiceUnavailable(Exception):
    """The database did not take the choice: nothing changed (the console says so and the owner retries)."""


def clean(got) -> dict[str, str]:
    """{registry key: system name} only (an unknown model or system is left out)."""
    out = {}
    for k, v in (got.items() if isinstance(got, Mapping) else ()):
        if isinstance(k, str) and k in models.REGISTRY and agentsystem.known(v):
            out[k] = v
    return out


class Choices:
    """The stored choice per model. ``rpc(name, args)`` reaches Bird's database with the secret key; without it the
    choice stays in this process."""

    def __init__(self, *, ttl: float = TTL_S, monotonic=time.monotonic):
        self.ttl, self.monotonic = ttl, monotonic
        self.rpc: Callable[[str, dict], object] | None = None
        self._value: dict[str, str] = {}
        self._at = -1e18
        self._gen = 0  # one more at each write: a read started before a write never puts the older value back
        self.reachable = True  # False after a read or a write the database did not answer (the console says so)
        self._lock = threading.Lock()

    def attach(self, rpc) -> None:
        self.rpc = rpc
        self._at = -1e18

    @property
    def shared(self) -> bool:
        """The choice reaches every instance (it is in Bird's database)."""
        return self.rpc is not None

    @staticmethod
    def _read(out) -> dict[str, str]:
        if not isinstance(out, dict) or "systems" not in out:
            raise ChoiceUnavailable("unexpected answer")
        got = out.get("systems")
        if got is not None and not isinstance(got, dict):
            raise ChoiceUnavailable("unexpected answer")
        return clean(got or {})

    def get(self, *, fresh: bool = False) -> dict[str, str]:
        """The stored choices. ``fresh``: read the database now, whatever the TTL (the console: a choice saved
        through another instance a second ago must show, never this instance's older copy)."""
        rpc = self.rpc
        if rpc is None:
            return dict(self._value)
        with self._lock:
            if not fresh and self.monotonic() - self._at < self.ttl:
                return dict(self._value)
            self._at = self.monotonic()  # one read per TTL, even when it fails (never a storm on a slow database)
            gen = self._gen
        try:
            value = self._read(rpc("bird_agent_systems", {"op": "get", "model_key": None, "choice": None}))
        except Exception:  # noqa: BLE001 - the last value seen stays; never an error on the chat's path
            self.reachable = False
            return dict(self._value)
        with self._lock:
            self.reachable = True
            if gen != self._gen:  # a write of this instance landed meanwhile: its answer is the newer one
                return dict(self._value)
            self._value = value
        return dict(value)

    def set(self, model: str, system: str | None) -> dict[str, str]:
        """Store ``system`` for ``model`` (None: take the choice back, the environment or the code default decides)."""
        if model not in models.REGISTRY or (system is not None and not agentsystem.known(system)):
            raise ValueError("unknown model or system")
        if self.rpc is not None:
            try:
                out = self.rpc("bird_agent_systems", {"op": "set", "model_key": model, "choice": system})
                value = self._read(out)
            except Exception:  # noqa: BLE001 - the store's words never go upward
                self.reachable = False
                raise ChoiceUnavailable("store unreachable") from None
            self.reachable = True
        else:
            value = {k: v for k, v in self._value.items() if k != model}
            if system is not None:
                value[model] = system
        with self._lock:
            self._value, self._at, self._gen = value, self.monotonic(), self._gen + 1
        return dict(value)


class ChoiceBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model: str = Field(max_length=40)  # a registry key (birds/harness/models.py)
    system: str | None = Field(default=None, max_length=24)  # guided | agent | agent_loop; null: the default again


def state_of(m: models.ModelSpec, backend) -> dict:
    """The « état actuel » line of one model: what is really in force on this deployment."""
    built = getattr(backend, "config", None) if backend is not None else None
    out = agentsystem.in_force(m, built=built if isinstance(built, dict) else None)
    llm = getattr(backend, "llm", None)
    route = getattr(llm, "route", None) if llm is not None else None
    if route not in models.ROUTES:
        ep = models.endpoint(m, os.environ)
        route = ep.route if ep is not None else m.route
    declared = getattr(backend, "served_context", None)
    declared = declared if type(declared) is int and declared > 0 else None
    # Match the harness: the client can learn a smaller window after a refused request.
    learned = getattr(llm, "context_limit", None)
    served = learned if type(learned) is int and learned > 0 else declared
    profile = (built or {}).get("context_tokens") if isinstance(built, dict) else None
    out.update(route=route, context_tokens=int(served or profile or m.context_tokens),
               context_source="served" if served else "profile")  # fmt: skip
    if m.key == models.BIRD_35B.key:
        out["endpoint_context_tokens"] = declared  # None means the model profile is no guarantee.
    elif m.key == models.BIRD_35B_FACTORY.key:
        # The HF router is not pinned. Its /v1/models catalogue (14 Dec 2026) advertises
        # 262,144 to 1,048,576 across providers. This is display metadata only.
        out["context_source"] = "service"
        if m.served == "Qwen/Qwen4-35B-A3B":
            out["provider_context_max"] = 1_048_576
    return out


def view(hosted, store: Choices) -> dict:
    """The console's section: each model of the registry (priority order), its choices, the stored one, its
    environment variable, and what is in force."""
    chosen = store.get(fresh=True)  # the console never shows an instance's older copy; ``state`` below reads it
    rows = []
    for key, m in models.REGISTRY.items():
        backend = hosted.backend(key) if hosted is not None else None
        if key in models.EXPLICIT_KEYS and backend is None:
            continue
        env = agentsystem.env_choice(m)
        rows.append({
            "id": key, "label": m.label, "configured": backend is not None,
            "default": agentsystem.default_of(m), "chosen": chosen.get(key),
            "env": {"name": m.env_system, "value": env if agentsystem.known(env) else None},
            "systems": agentsystem.public(m), "state": state_of(m, backend),
            "priority": models.PRIORITY.index(key) if key in models.PRIORITY else len(models.PRIORITY),
        })  # fmt: skip
    rows.sort(key=lambda r: r["priority"])
    # ``reachable`` False: the database did not answer (the migration is not applied, an outage): what is shown is
    # this instance's last copy and a choice cannot be saved
    return {"models": rows, "shared": store.shared, "reachable": store.reachable, "check_s": int(TTL_S)}


def register_admin(app, adm, *, api_error, audit, rpc=None) -> Choices:
    """The store (installed as the resolver's source) and the console's two routes, behind the admin session."""
    store = app.state.agent_choice = Choices()
    if rpc is not None:
        store.attach(rpc)
    agentsystem.install(store.get)

    @app.get("/api/admin/agent-systems", include_in_schema=False)
    def admin_agent_systems(request: Request) -> dict:
        adm.gate(request)
        return view(getattr(app.state, "hosted", None), store)

    @app.post("/api/admin/agent-systems", include_in_schema=False)
    def admin_agent_system_set(body: ChoiceBody, request: Request) -> dict:
        p = adm.gate(request, write=True)
        key = body.model.strip().lower()
        m = models.REGISTRY.get(key)
        if m is None or (key in models.EXPLICIT_KEYS and app.state.hosted.backend(key) is None):
            raise api_error(404, "not_found", "no such model")
        system = (body.system or "").strip().lower() or None
        if system is not None:
            why = agentsystem.refusal(m, system)
            if why == "unknown":
                raise api_error(422, "bad_system", "system is guided, agent or agent_loop")
            if why is not None:  # never stored: the model cannot run it
                audit("agent_system", p["via"], False, model=key, system=system)
                raise api_error(422, "incompatible", agentsystem.REFUSALS[why]["en"])
        try:
            store.set(key, system)
        except ChoiceUnavailable:
            audit("agent_system", p["via"], False, model=key, system=system or "default")  # nothing changed
            raise api_error(503, "unavailable", "the database did not answer, try again shortly") from None
        audit("agent_system", p["via"], True, model=key, system=system or "default")
        return {"ok": True, **view(getattr(app.state, "hosted", None), store)}

    return store
