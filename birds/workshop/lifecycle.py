"""The life of an Atelier machine: one isolated machine per account + project, behind an interface.

    ensure(owner, project_key, policy)  -> Ensured(state, url, token…)   create it or find it, bounded wait
    sleep(owner, project_key)           -> put away: the machine goes, the row says « stored »; the project is
                                           rebuilt from its history at the next command (a machine is a cache)
    destroy(owner, project_key)         -> the machine and its row go (« Repartir à neuf », account deletion)
    reap()                              -> put away every machine idle for ``idle_min`` (every account)
    peek(owner, project_key)            -> what exists now, creating nothing (the Session panel)

The web server keeps nothing between two requests: the only memory is the store's row (``store.py``), and every
decision that two requests could take at once (cap per account, fleet cap, who prepares) is one atomic ``claim``.

A machine speaks the Bird Runner's HTTP contract (``deploy/runner/runner.py``: ``/v1/exec``, ``/v1/files``,
``/v1/file``, ``/v1/bg``, ``/v1/check-page``, ``/healthz``) with ITS OWN bearer token. That token is derived from the
server's key, the workspace key and the claim's nonce (``machine_token``): it is given to the machine once, as its
``RUNNER_TOKEN`` variable, and stored nowhere. Nothing here logs it, and ``Ensured`` hides it from ``repr``.

The provider sits behind ``Driver`` (``railway.RailwayDriver`` for real, ``FakeDriver`` in tests). Never in a
result meant for a person: a provider, a machine id, an address.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from dataclasses import dataclass, field
from typing import Protocol

from . import policy as policy_mod
from . import store as store_mod

RUNNER_PORT = 8080
TOKEN_VAR = "RUNNER_TOKEN"  # the machine's own variable; the shared runner's is BIRD_RUNNER_TOKEN on the server
CREATING, RUNNING, FAILED, GONE = "creating", "running", "failed", "gone"
START_TRIES = 3  # starts of the runner tried by one ``_settle``

# what a person is told (env-DECISION § 3.1 Workspace.state)
STATES = ("none", "preparing", "ready", "stored", "queued", "unavailable")


class DriverError(RuntimeError):
    """The provider refused or did not answer. ``code``: quota | refused | down | bad_answer | protected."""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code, self.detail = code, detail


@dataclass(frozen=True)
class MachineSpec:
    """What a machine is created with. ``env`` carries the runner's own settings and its token: never logged."""

    label: str  # opaque: « bird-<12 hex of the workspace key> », no account, no project name
    env: dict = field(default_factory=dict, repr=False)
    port: int = RUNNER_PORT
    idle_min: int = 30
    packages: bool = False


@dataclass(frozen=True)
class MachineInfo:
    id: str
    status: str  # creating | running | failed | gone
    url: str | None = None  # https address of the runner's port, when the provider has published it


class Driver(Protocol):
    name: str

    def create(self, spec: MachineSpec) -> MachineInfo: ...

    def status(self, machine_id: str) -> MachineInfo: ...

    def start(self, machine_id: str, spec: MachineSpec) -> None:
        """Start the runner in a running machine (idempotent; a provider that starts it by itself does nothing)."""

    def keepalive(self, machine_id: str) -> None: ...

    def destroy(self, machine_id: str) -> None:
        """Idempotent: a machine that is already gone is a success."""


class FakeDriver:
    """A provider in memory, for tests and demos: machines appear after ``boot_polls`` status reads, calls are
    recorded, failures are scripted (``fail_create``: how many next creations fail, ``quota``: the provider's own
    cap). It runs nothing."""

    name = "fake"

    def __init__(self, *, boot_polls: int = 0, quota: int | None = None):
        self.machines: dict[str, dict] = {}
        self.calls: list[tuple] = []
        self.boot_polls, self.quota, self.fail_create, self.n = boot_polls, quota, 0, 0
        self.dead_urls: set[str] = set()

    def create(self, spec: MachineSpec) -> MachineInfo:
        self.calls.append(("create", spec.label))
        if self.fail_create:
            self.fail_create -= 1
            raise DriverError("down", "scripted")
        if self.quota is not None and len(self.machines) >= self.quota:
            raise DriverError("quota")
        self.n += 1
        mid = f"m{self.n:04d}"
        self.machines[mid] = {"spec": spec, "polls": 0, "started": False, "kept": 0,
                              "url": f"https://{mid}.machines.invalid"}  # fmt: skip
        return self.status(mid, _count=False)

    def status(self, machine_id: str, _count: bool = True) -> MachineInfo:
        m = self.machines.get(machine_id)
        if m is None:
            return MachineInfo(machine_id, GONE)
        if _count:
            self.calls.append(("status", machine_id))
            m["polls"] += 1
        if m["polls"] < self.boot_polls:
            return MachineInfo(machine_id, CREATING)
        return MachineInfo(machine_id, RUNNING, m["url"])

    def start(self, machine_id: str, spec: MachineSpec) -> None:
        self.calls.append(("start", machine_id))
        if machine_id not in self.machines:
            raise DriverError("down", "gone")
        self.machines[machine_id]["started"] = True

    def keepalive(self, machine_id: str) -> None:
        self.calls.append(("keepalive", machine_id))
        if machine_id not in self.machines:
            raise DriverError("down", "gone")
        self.machines[machine_id]["kept"] += 1

    def destroy(self, machine_id: str) -> None:
        self.calls.append(("destroy", machine_id))
        self.machines.pop(machine_id, None)

    # tests: the runner of a machine answers /healthz once started, with its own token only
    def health(self, url: str, token: str) -> dict | None:
        for m in self.machines.values():
            if m["url"] == url and m["started"] and url not in self.dead_urls:
                if hmac.compare_digest(str(m["spec"].env.get(TOKEN_VAR, "")), str(token)):
                    return {"ok": True, "version": 10, "network": "isolated", "sessions": "separated", "ready": True,
                            "packages": ["pypi", "npm"] if m["spec"].packages else []}  # fmt: skip
        return None

    def vanish(self, machine_id: str) -> None:
        """The provider's own idle timeout destroyed it."""
        self.machines.pop(machine_id, None)


# ------------------------------------------------------------------ keys


def _hkdf(secret: bytes, info: bytes) -> bytes:
    prk = hmac.new(b"bird-workshop:v1", secret, hashlib.sha256).digest()
    return hmac.new(prk, info + b"\x01", hashlib.sha256).digest()


def workspace_key(secret: bytes, owner: str, project_key: str) -> str:
    """The name of (account, project) in the store: server-keyed, so the database never holds a project's
    capability and an id the browser knows derives nothing by itself."""
    if not secret or not owner or not project_key:
        raise ValueError("a workspace needs the server's key, an owner and a project")
    o, p = owner.encode(), project_key.encode()
    return _hkdf(bytes(secret), b"workspace\x00" + len(o).to_bytes(4, "big") + o + p).hex()


def machine_token(secret: bytes, ws: str, nonce: str) -> str:
    """The bearer token of ONE machine: a new claim (new nonce) is a new token; another machine's token opens
    nothing here. Derived, never stored: the row holds the nonce, which is worthless without the server's key."""
    if not secret or not ws or not nonce:
        raise ValueError("a machine token needs the server's key, a workspace and a nonce")
    return _hkdf(bytes(secret), b"runner-token\x00" + ws.encode() + b"\x00" + nonce.encode()).hex()


# ------------------------------------------------------------------ the manager


@dataclass(frozen=True)
class Ensured:
    """The answer of ``ensure`` / ``peek``. ``ready`` only with an address and a token; ``reason`` says why not:
    cap (this account's machines are all in use) | fleet | backoff | provider | timeout | store | not_account."""

    state: str
    url: str | None = None
    token: str | None = field(default=None, repr=False)
    reason: str = ""
    packages: bool = False
    since: float | None = None
    idle_at: float | None = None

    @property
    def ready(self) -> bool:
        return self.state == "ready" and bool(self.url and self.token)


def serving(health) -> bool:
    """Does this ``/healthz`` answer say the runner will run code, AND without network, AND with each session in its
    own namespaces? A runner that answers but refuses every run (``ready`` false: the platform gave it no sandbox),
    that runs with the network open, or that shares one sandbox between sessions must never be « ready »: the turn
    then falls back to « Calcul » instead of going to it. A Railway Sandbox answered, 11/12/2026:
    ``{"ok": true, "version": 10, "network": "isolated", "user": "per_session", "sessions": "separated",
    "ready": true, "packages": ["pypi", "npm"], …}``."""
    return (isinstance(health, dict) and health.get("ok") is True and health.get("ready") is True
            and health.get("network") == "isolated" and health.get("sessions") == "separated")


def _default_health(url: str, token: str) -> dict | None:
    from types import SimpleNamespace

    from birds.harness import runner

    return runner.health(SimpleNamespace(runner_url=url, runner_token=token))


class Manager:
    def __init__(self, store, driver: Driver, secret: bytes, *, cap: int = 2, fleet_cap: int = 40,
                 idle_min: int = 30, wait_s: float = 25.0, poll_s: float = 1.0, stale_s: float = 180.0,
                 keepalive_s: float = 600.0, check_s: float = 20.0, runner_env: dict | None = None, health=None,
                 clock=time.time, sleep=time.sleep):  # fmt: skip
        if not secret:
            raise ValueError("the Atelier needs the server's key")
        self.store, self.driver, self._secret = store, driver, bytes(secret)
        self.cap, self.fleet_cap, self.idle_min = max(1, int(cap)), max(1, int(fleet_cap)), max(1, int(idle_min))
        self.wait_s, self.poll_s, self.stale_s = float(wait_s), float(poll_s), float(stale_s)
        # Railway resets a machine's idle timer on a command or a heartbeat, NOT on traffic to its domain (measured
        # 11/12/2026): a machine in use must be kept alive well inside its idle limit, whatever was configured
        self.keepalive_s = min(float(keepalive_s), self.idle_min * 60 / 3)
        self.check_s = float(check_s)
        self.runner_env = dict(runner_env or {})
        self.health = health or _default_health
        self.clock, self._sleep = clock, sleep

    def __repr__(self) -> str:
        return f"<atelier manager driver={getattr(self.driver, 'name', '?')} cap={self.cap} idle={self.idle_min}min>"

    # --- helpers
    def _ws(self, owner: str, project_key: str) -> tuple[str | None, str]:
        acct = store_mod.account_id(owner)
        if acct is None or not project_key:
            return None, ""
        return acct, workspace_key(self._secret, acct, project_key)

    def _call(self, op: str, acct: str | None, args: dict) -> dict:
        return self.store.call(op, acct, args)

    def _spec(self, ws: str, nonce: str, pol: policy_mod.Policy) -> MachineSpec:
        env = {"PORT": str(RUNNER_PORT), "RUNNER_PACKAGES": "pypi,npm" if pol.packages else "", **self.runner_env,
               TOKEN_VAR: machine_token(self._secret, ws, nonce)}  # fmt: skip
        return MachineSpec(label="bird-" + ws[:12], env=env, idle_min=self.idle_min, packages=pol.packages)

    def _answer(self, row: dict, state: str | None = None, reason: str = "") -> Ensured:
        state = state or row.get("state") or "none"
        ok = state == "ready" and row.get("url")
        return Ensured(
            state, row.get("url") if ok else None,
            machine_token(self._secret, row["ws"], row["nonce"]) if ok else None, reason,
            packages=bool(ok and row.get("packages_open")), since=row.get("updated_at"),
            idle_at=(row.get("last_used_at") or 0) + self.idle_min * 60 if ok else None,
        )  # fmt: skip

    def _destroy_quietly(self, machine_id: str | None) -> bool:
        if not machine_id:
            return True
        try:
            self.driver.destroy(machine_id)
            return True
        except DriverError:
            pass
        try:  # refused, but perhaps already gone (the provider's own idle timeout): then there is nothing to keep
            return self.driver.status(machine_id).status == GONE
        except DriverError:
            return False  # the provider's own idle timeout takes it; the reaper tries again

    # --- the five verbs
    def peek(self, owner: str, project_key: str) -> Ensured:
        """What exists now. Creates nothing, asks the provider nothing, never raises."""
        acct, ws = self._ws(owner, project_key)
        if acct is None:
            return Ensured("none", reason="not_account")
        try:
            row = self._call("machine_get", acct, {"ws": ws}).get("machine")
        except store_mod.StoreError:
            return Ensured("unavailable", reason="store")
        if not row:
            return Ensured("none")
        return self._answer(row)

    def ensure(self, owner: str, project_key: str, pol: policy_mod.Policy | None = None, *,
               wait_s: float | None = None) -> Ensured:  # fmt: skip
        """The machine of (account, project), ready to take runner calls, or why there is none right now. Waits
        at most ``wait_s`` (a turn must not hang on a boot): a machine still preparing is found again by the next
        call. Never raises: every failure is a state the resolver turns into the fallback."""
        pol = pol or policy_mod.BUILTIN["atelier"]
        acct, ws = self._ws(owner, project_key)
        if acct is None:
            return Ensured("none", reason="not_account")
        if pol.level != "atelier":
            return Ensured("none", reason="not_atelier")
        deadline = self.clock() + (self.wait_s if wait_s is None else float(wait_s))
        want = policy_mod.fingerprint(pol)
        try:
            row = self._call("machine_get", acct, {"ws": ws}).get("machine")
            force = False
            if row and row["state"] == "ready":
                if row.get("policy") != want:
                    force = True  # the policy changed: a machine is prepared with one policy, a new one replaces it
                else:
                    got = self._use(acct, row, pol)
                    if got is not None:
                        return got
                    force = True  # it no longer answers (put away by the provider): prepare a new one
            if row and row["state"] == "preparing" and not force:
                if row.get("policy") != want:
                    force = True
                elif self.clock() - (row.get("updated_at") or 0) < self.stale_s:
                    return self._settle(acct, row, pol, deadline)
            args = {"ws": ws, "policy": want, "cap": self.cap, "fleet_cap": self.fleet_cap,
                    "stale_s": self.stale_s, "force": force}  # fmt: skip
            claim = self._call("machine_claim", acct, {**args, "nonce": secrets.token_hex(16)})
            if not claim.get("claimed") and claim.get("reason") in ("cap", "fleet"):
                # no scheduled reaper is guaranteed: a full cap first puts away what is idle (rows whose machine
                # the provider already took count for ever otherwise), then asks once more
                if self._tidy(acct if claim["reason"] == "cap" else None):
                    claim = self._call("machine_claim", acct, {**args, "nonce": secrets.token_hex(16)})
            if not claim.get("claimed"):
                reason, other = claim.get("reason"), claim.get("machine")
                if reason in ("cap", "fleet"):
                    return Ensured("queued", reason=reason)
                if reason == "backoff":
                    return Ensured("unavailable", reason="backoff")
                if other and reason in ("preparing", "ready"):  # another request won the race: follow its machine
                    if other.get("policy") != want:
                        return Ensured("preparing", reason="timeout")
                    return self._settle(acct, other, pol, deadline)
                return Ensured("unavailable", reason="store")
            row = claim["machine"]
            self._destroy_quietly(claim.get("previous"))
            return self._create(acct, row, pol, deadline)
        except store_mod.StoreError:
            return Ensured("unavailable", reason="store")

    def _create(self, acct: str, row: dict, pol, deadline: float) -> Ensured:
        spec = self._spec(row["ws"], row["nonce"], pol)
        try:
            info = self.driver.create(spec)
        except DriverError as e:
            return self._failed(acct, row, "queued" if e.code == "quota" else "unavailable",
                                "fleet" if e.code == "quota" else "provider")  # fmt: skip
        try:
            got = self._call("machine_update", acct, {"ws": row["ws"], "nonce": row["nonce"], "state": "preparing",
                                                      "machine_id": info.id, "url": info.url})  # fmt: skip
        except store_mod.StoreError:
            self._destroy_quietly(info.id)  # created but not recorded: nobody would ever put it away
            raise
        if not got.get("ok"):  # the row was taken or removed meanwhile: this machine is nobody's
            self._destroy_quietly(info.id)
            return Ensured("preparing", reason="timeout")
        return self._settle(acct, got["machine"], pol, deadline)

    def _failed(self, acct: str, row: dict, state: str, reason: str) -> Ensured:
        n = int(row.get("failures") or 0) + 1
        self._call("machine_update", acct, {"ws": row["ws"], "nonce": row["nonce"], "state": "unavailable",
                                            "machine_id": None, "url": None, "failures": n,
                                            "retry_s": min(900, 30 * 2 ** (n - 1))})  # fmt: skip
        return Ensured(state, reason=reason)

    def _settle(self, acct: str, row: dict, pol, deadline: float) -> Ensured:
        """Bring a preparing machine to « ready »: wait for the provider, start the runner, wait for its
        ``/healthz`` with the machine's own token. Out of time: it stays « preparing » for the next call."""
        spec = self._spec(row["ws"], row["nonce"], pol)
        token = spec.env[TOKEN_VAR]
        mid, url, started, tries = row.get("machine_id"), row.get("url"), False, 0
        while True:
            if not mid:  # claimed by another request that has not created it yet
                fresh = self._call("machine_get", acct, {"ws": row["ws"]}).get("machine")
                if not fresh or fresh["nonce"] != row["nonce"]:
                    return self._answer(fresh, reason="timeout") if fresh else Ensured("none")
                if fresh["state"] == "ready":
                    return self._answer({**fresh, "packages_open": pol.packages})
                if fresh["state"] != "preparing":
                    return self._answer(fresh, reason="provider")
                mid, url = fresh.get("machine_id"), fresh.get("url")
            else:
                try:
                    info = self.driver.status(mid)
                except DriverError:
                    info = MachineInfo(mid, CREATING, url)
                if info.status in (FAILED, GONE):
                    self._destroy_quietly(mid)
                    return self._failed(acct, row, "unavailable", "provider")
                url = info.url or url
                if info.status == RUNNING and url:
                    if not started and tries < START_TRIES:
                        # bounded: each try is a provider call (1 000 an hour) and start.sh already waits ≈ 10 s for
                        # the runner; a machine that will not start is left to its idle timeout and the next call
                        tries += 1
                        try:
                            self.driver.start(mid, spec)
                            started = True
                        except DriverError:
                            pass
                    if started and serving(self.health(url, token)):
                        got = self._call("machine_update", acct, {"ws": row["ws"], "nonce": row["nonce"],
                                                                  "state": "ready", "machine_id": mid, "url": url,
                                                                  "failures": 0})  # fmt: skip
                        if not got.get("ok"):
                            return Ensured("preparing", reason="timeout")
                        return self._answer({**got["machine"], "packages_open": pol.packages})
            if self.clock() >= deadline:
                if mid and url and url != row.get("url"):
                    self._call("machine_update", acct, {"ws": row["ws"], "nonce": row["nonce"], "state": "preparing",
                                                        "machine_id": mid, "url": url})  # fmt: skip
                return Ensured("preparing", reason="timeout")
            self._sleep(self.poll_s)

    def _use(self, acct: str, row: dict, pol) -> Ensured | None:
        """A ready machine about to serve: checked when it has not served for ``check_s``, kept alive at the
        provider every ``keepalive_s``. None: it is gone."""
        now = self.clock()
        token = machine_token(self._secret, row["ws"], row["nonce"])
        if now - (row.get("last_used_at") or 0) >= self.check_s:
            # asked twice: one lost answer must not cost a machine and the tasks running in it
            if not any(serving(self.health(row["url"], token)) for _ in range(2)):
                return None
        kept = False
        if now - (row.get("kept_at") or 0) >= self.keepalive_s:
            try:
                self.driver.keepalive(row["machine_id"])
                kept = True
            except DriverError:
                pass  # the runner answered: the machine serves this call; the next one tries again
        self._call("machine_touch", acct, {"ws": row["ws"], "kept": kept})
        return self._answer({**row, "last_used_at": now, "packages_open": pol.packages})

    def sleep(self, owner: str, project_key: str) -> bool:
        """Put the machine away. The row stays, « stored »: the panel says « Rangé · se rouvre à la prochaine
        commande »."""
        acct, ws = self._ws(owner, project_key)
        if acct is None:
            return False
        try:
            row = self._call("machine_get", acct, {"ws": ws}).get("machine")
            return bool(row) and self._put_away(acct, row)
        except store_mod.StoreError:
            return False

    def _put_away(self, acct: str, row: dict) -> bool:
        if row["state"] not in store_mod.LIVE:
            return True
        if not self._destroy_quietly(row.get("machine_id")):
            return False  # still alive at the provider: the row keeps saying so, the reaper comes back
        return bool(self._call("machine_update", acct, {"ws": row["ws"], "nonce": row["nonce"], "state": "stored",
                                                        "machine_id": None, "url": None}).get("ok"))  # fmt: skip

    def destroy(self, owner: str, project_key: str) -> bool:
        acct, ws = self._ws(owner, project_key)
        if acct is None:
            return False
        try:
            row = self._call("machine_get", acct, {"ws": ws}).get("machine")
            if row and not self._destroy_quietly(row.get("machine_id")):
                return False
            self._call("machine_delete", acct, {"ws": ws})
            return True
        except store_mod.StoreError:
            return False

    def destroy_account(self, owner: str) -> int:
        """Every machine of an account (called BEFORE the account's rows are erased: after, nobody knows them)."""
        acct = store_mod.account_id(owner)
        if acct is None:
            return 0
        n = 0
        try:
            for row in self._call("machine_list", acct, {}).get("machines") or []:
                if self._destroy_quietly(row.get("machine_id")):
                    self._call("machine_delete", acct, {"ws": row["ws"]})
                    n += 1
        except store_mod.StoreError:
            pass
        return n

    def _tidy(self, acct: str | None) -> int:
        """Put away the idle machines of one account (None: of every account). How many went."""
        if acct is None:
            return self.reap()
        now, n = self.clock(), 0
        for row in self._call("machine_list", acct, {}).get("machines") or []:
            idle = row["state"] == "ready" and (row.get("last_used_at") or 0) < now - self.idle_min * 60
            stale = row["state"] == "preparing" and (row.get("updated_at") or 0) < now - max(600.0, self.stale_s)
            if (idle or stale) and self._put_away(acct, row):
                n += 1
        return n

    def reap(self, limit: int = 50) -> int:
        """Put away what has been idle for ``idle_min``, and what stayed « preparing » too long. Meant for a
        scheduled call; the provider's own idle timeout is the second net, this one keeps the rows honest."""
        try:
            rows = self._call("machine_idle", None, {"idle_s": self.idle_min * 60, "stale_s": max(600.0, self.stale_s),
                                                     "limit": limit}).get("machines") or []  # fmt: skip
        except store_mod.StoreError:
            return 0
        n = 0
        for row in rows:
            try:
                n += 1 if self._put_away(row["owner"], row) else 0
            except store_mod.StoreError:
                break
        return n

    def registry(self) -> Registry:
        return Registry(self)


class Registry:
    """``birds.envs.route.Workspaces`` over the manager, for readers (the Session panel's snapshot): the address
    and token of a machine that is ready NOW, else None. It never creates one: looking at a panel costs nothing."""

    def __init__(self, manager: Manager):
        self._m = manager

    def target(self, owner: str, project_key: str) -> tuple[str, str] | None:
        got = self._m.peek(owner, project_key)
        return (got.url, got.token) if got.ready else None
