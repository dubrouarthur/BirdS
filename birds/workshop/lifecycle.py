"""The life of an Atelier machine: one isolated machine per account + project, behind an interface.

    ensure(owner, project_key, policy)  -> Ensured(state, url, token…)   create it or find it, bounded wait
    sleep(owner, project_key)           -> put away: the machine goes, the row says « stored »; the project is
                                           rebuilt from its history at the next command (a machine is a cache)
    destroy(owner, project_key)         -> the machine and its row go (« Repartir à neuf », account deletion)
    reap()                              -> put away every machine idle for ``idle_min`` (every account), then
                                           refill the warm pool
    peek(owner, project_key)            -> what exists now, creating nothing (the Session panel)
    keepalive(owner, project_key)       -> one heartbeat at the provider, at most every ``keepalive_s`` per machine
    doubt(owner, project_key)           -> a caller saw the machine stop answering: the next ``ensure`` asks it again
    heartbeat(owner, project_key)       -> a context manager that keeps the machine alive during a long command

THE WARM POOL (``pool`` machines, ``BIRD_ATELIER_POOL``, default 0: off; it is filled only by the scheduled
``reap``, scripts/atelier_reap.py): machines started from the golden
checkpoint with the runner ready and checked, assigned to NOBODY. ``ensure`` takes one in the same atomic claim that
checks the caps; the machine was made with a token derived from the pool row's nonce (``pool_token``), which only the
server can derive and which the account's row then carries: it reaches that account and no other. A machine taken
from the pool is never given back nor reused: it is destroyed when its account's machine is put away. ``reap`` (and
``refill``) replaces pool machines older than ``pool_max_age_s`` and fills the pool again. Pool machines count in the
fleet cap; when the fleet is full, a pool machine gives its place to an account.

Why no heartbeat for a waiting pool machine (measured 11/12/2026: checkpoint -> RUNNING ≈ 2 s, -> runner ready
4-6 s; a heartbeat 0.15 s; the API allows 1 000 calls an hour): a pool machine is made with the account's idle
timeout (30 min) and is replaced by ``refill`` after ``pool_max_age_s`` (25 min): ≈ 5 calls each 25 min, nothing in
between, and if Bird's reaper ever stops, Railway's own timeout destroys every pool machine within ``idle_min``: the
pool can never bill for longer than that on its own. Heartbeating it instead would keep machines alive for ever
(unbounded if the reaper stops) to save ≈ 3 calls an hour. Taken by an account, it gets one heartbeat at once, which
gives it the account's whole idle time again.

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
import threading
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Protocol

from . import policy as policy_mod
from . import relay_gate
from . import store as store_mod

RUNNER_PORT = 8080
TOKEN_VAR = "RUNNER_TOKEN"  # the machine's own variable; the shared runner's is BIRD_RUNNER_TOKEN on the server
CREATING, RUNNING, FAILED, GONE = "creating", "running", "failed", "gone"
START_TRIES = 3  # starts of the runner tried by one ``_settle``
DISCARD_TRIES = 3  # destroys asked for a machine that no row names before the provider's idle timeout is left to take it
STARTED_STATUS_S = 5.0  # provider recheck while a started runner's /healthz is not ready yet

# what a person is told (env-DECISION § 3.1 Workspace.state)
STATES = ("none", "preparing", "ready", "stored", "queued", "unavailable")


class Resources(Enum):
    """Fixed server-side VM classes. A client string cannot select one."""

    MAX = "max-8gb-4-v1"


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


def pool_token(secret: bytes, nonce: str) -> str:
    """The bearer token of a POOL machine: derived from the pool row's nonce, given to the machine at creation,
    stored nowhere; once the machine is taken, the account's row carries the nonce and only that account's calls
    are given the token. Another derivation label than ``machine_token``: a pool nonce opens no workspace."""
    if not secret or not nonce:
        raise ValueError("a pool token needs the server's key and a nonce")
    return _hkdf(bytes(secret), b"pool-token\x00" + nonce.encode()).hex()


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
    cap (this account's machines are all in use) | fleet (every machine of the service is in use) | backoff |
    provider | timeout | store | not_account. ``pooled``: this machine came ready from the warm pool."""

    state: str
    url: str | None = None
    token: str | None = field(default=None, repr=False)
    reason: str = ""
    packages: bool = False
    since: float | None = None
    idle_at: float | None = None
    pooled: bool = False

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
                 pool: int = 0, pool_policy: policy_mod.Policy | None = None, pool_max_age_s: float | None = None,
                 resources: Resources | None = None, clock=time.time, sleep=time.sleep):  # fmt: skip
        if not secret:
            raise ValueError("the Atelier needs the server's key")
        self.store, self.driver, self._secret = store, driver, bytes(secret)
        self.cap, self.fleet_cap, self.idle_min = max(1, int(cap)), max(1, int(fleet_cap)), max(1, int(idle_min))
        self.wait_s, self.poll_s, self.stale_s = float(wait_s), float(poll_s), float(stale_s)
        # Railway resets a machine's idle timer on a command or a heartbeat, NOT on traffic to its domain (measured
        # 11/12/2026): a machine in use must be kept alive well inside its idle limit, whatever was configured
        self.keepalive_s = min(float(keepalive_s), self.idle_min * 60 / 3)
        self.check_s = float(check_s)
        self._beats: dict[str, float] = {}  # ws -> last heartbeat sent or seen by THIS process (the row is the truth)
        self._beats_lock = threading.Lock()
        self._doubts: set[str] = set()  # ws whose machine a caller of THIS process saw stop answering (``doubt``)
        self.resources = resources
        self.pool = 0 if self.resources is Resources.MAX else max(0, min(10, int(pool)))
        self.pool_policy = pool_policy or policy_mod.BUILTIN["atelier"]
        # a pool machine lives idle_min at the provider from its start: replace it well before, so that a taken one
        # still has minutes left for its first heartbeat
        self.pool_max_age_s = float(pool_max_age_s if pool_max_age_s is not None
                                    else max(60.0, self.idle_min * 60 - max(120.0, self.idle_min * 60 / 6)))  # fmt: skip
        self.runner_env = dict(runner_env or {})
        self.health = health or _default_health
        self.clock, self._sleep = clock, sleep

    def __repr__(self) -> str:
        return (f"<atelier manager driver={getattr(self.driver, 'name', '?')} cap={self.cap} fleet={self.fleet_cap} "
                f"pool={self.pool} idle={self.idle_min}min>")

    # --- helpers
    def _ws(self, owner: str, project_key: str, *, max_result: bool = False) -> tuple[str | None, str]:
        acct = store_mod.account_id(owner)
        if acct is None or not project_key:
            return None, ""
        if self.runner_env.get("RUNNER_BIRD_RELAY") == "1":
            # A rolling upgrade must not terminate the previous deployment's
            # active turn. Leave that machine to its heartbeat and idle timeout.
            project_key = f"bird-relay:{relay_gate.VERSION}\0{project_key}"
        # A change in entitlement must neither reuse a larger VM nor evict a running turn.
        # A separate signing domain also prevents a project name from selecting this namespace.
        secret = self._secret
        if self.resources is Resources.MAX or max_result:
            secret = _hkdf(secret, Resources.MAX.value.encode())
        return acct, workspace_key(secret, acct, project_key)

    def _call(self, op: str, acct: str | None, args: dict) -> dict:
        return self.store.call(op, acct, args)

    def _spec(self, ws: str, nonce: str, pol: policy_mod.Policy) -> MachineSpec:
        return self._make_spec("bird-" + ws[:12], machine_token(self._secret, ws, nonce), pol)

    def _fingerprint(self, pol: policy_mod.Policy) -> str:
        # A VM's environment is fixed at creation. Never give an engine turn a
        # package-only VM (or the reverse), including machines in the warm pool.
        key = policy_mod.fingerprint(pol)
        if self.resources is Resources.MAX:
            key = hashlib.sha256(f"{key}:{Resources.MAX.value}".encode()).hexdigest()[:24]
        if self.runner_env.get("RUNNER_BIRD_RELAY") == "1":
            return hashlib.sha256(f"{key}:bird-relay:{relay_gate.VERSION}".encode()).hexdigest()[:24]
        return key

    def _make_spec(self, label: str, token: str, pol: policy_mod.Policy) -> MachineSpec:
        env = {"PORT": str(RUNNER_PORT), "RUNNER_PACKAGES": "pypi,npm" if pol.packages else "", **self.runner_env,
               TOKEN_VAR: token}  # fmt: skip
        if not pol.packages:
            env["RUNNER_PACKAGES"] = ""  # deployment defaults must never override a project's denial
        return MachineSpec(label=label, env=env, idle_min=self.idle_min, packages=pol.packages)

    def _token(self, row: dict) -> str:
        """The token of the machine a row holds: from the pool nonce when it came from the pool."""
        if row.get("pool"):
            return pool_token(self._secret, row["pool"])
        return machine_token(self._secret, row["ws"], row["nonce"])

    def _answer(self, row: dict, state: str | None = None, reason: str = "") -> Ensured:
        state = state or row.get("state") or "none"
        ok = state == "ready" and row.get("url")
        return Ensured(
            state, row.get("url") if ok else None, self._token(row) if ok else None, reason,
            packages=bool(ok and row.get("packages_open")), since=row.get("updated_at"),
            idle_at=(row.get("last_used_at") or 0) + self.idle_min * 60 if ok else None,
            pooled=bool(ok and row.get("pool")),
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

    def _discard(self, machine_id: str | None) -> bool:
        """Destroy a machine that no row names (a creation that lost its row): nobody would come back for it, so a
        refusal is asked again a few times before it is left to the provider's own idle timeout."""
        for attempt in range(DISCARD_TRIES):
            if self._destroy_quietly(machine_id):
                return True
            if attempt + 1 < DISCARD_TRIES:
                self._sleep(self.poll_s)
        return False

    # --- the five verbs
    def peek(self, owner: str, project_key: str, *, max_result: bool = False) -> Ensured:
        """What exists now. Creates nothing, asks the provider nothing, never raises."""
        acct, ws = self._ws(owner, project_key, max_result=max_result)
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
        want = self._fingerprint(pol)
        try:
            row = self._call("machine_get", acct, {"ws": ws}).get("machine")
            retire = False
            if row and row["state"] == "ready":
                if row.get("policy") != want:
                    retire = True  # a machine is prepared with one policy
                else:
                    got = self._use(acct, row, pol, deadline)
                    if got is not None:
                        return got
                    retire = True  # it no longer answers (put away by the provider): prepare a new one
            elif row and row["state"] == "preparing":
                if row.get("policy") != want:
                    retire = True
                elif self.clock() - (row.get("updated_at") or 0) < self.stale_s:
                    return self._settle(acct, row, pol, deadline)
            if retire:
                # Another request may already have replaced this machine during the probes. Retire only
                # the observed lease, then compete for a normal claim. A forced claim would kill the winner.
                if not self._unchanged(acct, row):
                    return Ensured("preparing", reason="timeout")
                if not self._put_away(acct, row):
                    return Ensured("unavailable", reason="provider")
            args = {"ws": ws, "policy": want, "cap": self.cap, "fleet_cap": self.fleet_cap,
                    "stale_s": self.stale_s,
                    "pool": bool(self.pool) and want == self._fingerprint(self.pool_policy),
                    "pool_max_age_s": self.pool_max_age_s}  # fmt: skip
            claim = self._call("machine_claim", acct, {**args, "nonce": secrets.token_hex(16)})
            if not claim.get("claimed") and claim.get("reason") in ("cap", "fleet"):
                # no scheduled reaper is guaranteed: a full cap first puts away what is idle (rows whose machine
                # the provider already took count for ever otherwise), then asks once more. A full fleet also
                # gives up a waiting pool machine: a person comes before a machine nobody has asked for yet
                now = self.clock()
                # Leave most of the turn's remaining boot allowance for the new VM. Provider
                # calls already in flight have their own timeouts.
                cleanup_until = now + (deadline - now) / 4
                freed = self._tidy(acct if claim["reason"] == "cap" else None, deadline=cleanup_until)
                if not freed and claim["reason"] == "fleet" and self.clock() < deadline:
                    freed += self._shrink_pool(1)
                if freed and self.clock() < deadline:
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
                    if reason == "ready":
                        return self._use(acct, other, pol, deadline) or Ensured("preparing", reason="timeout")
                    return self._settle(acct, other, pol, deadline)
                return Ensured("unavailable", reason="store")
            row = claim["machine"]
            self._discard(claim.get("previous"))  # the replaced row's machine: no row names it any more
            if claim.get("pooled") and row.get("machine_id"):
                return self._adopt(acct, row, pol, deadline)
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
            self._discard(info.id)  # created but not recorded: nobody would ever put it away
            raise
        if not got.get("ok"):  # the row was taken, put away or removed meanwhile: this machine is nobody's
            self._discard(info.id)
            return Ensured("preparing", reason="timeout")
        return self._settle(acct, got["machine"], pol, deadline)

    def _adopt(self, acct: str, row: dict, pol, deadline: float) -> Ensured:
        """A machine taken from the pool: one heartbeat (the provider's idle timer restarts with the account's whole
        idle time, and a heartbeat on a destroyed machine fails: it proves the machine is there), one ``/healthz``
        with its token, then « ready ». Anything wrong: it is destroyed and a machine is made as without a pool."""
        mid, url, token = row["machine_id"], row.get("url"), self._token(row)
        alive = False
        try:
            self.driver.keepalive(mid)
            alive = bool(url) and serving(self.health(url, token))
        except DriverError:
            pass
        if alive:
            got = self._call("machine_update", acct, {"ws": row["ws"], "nonce": row["nonce"], "state": "ready",
                                                      "machine_id": mid, "url": url, "failures": 0})  # fmt: skip
            if got.get("ok"):
                self._beat(row["ws"])
                if not self._call("machine_touch", acct, {"ws": row["ws"], "kept": True}).get("ok"):
                    return Ensured("preparing", reason="timeout")
                return self._answer({**got["machine"], "packages_open": pol.packages})
            self._discard(mid)  # the row was taken meanwhile: this machine is nobody's
            return Ensured("preparing", reason="timeout")
        self._discard(mid)
        got = self._call("machine_update", acct, {"ws": row["ws"], "nonce": row["nonce"], "state": "preparing",
                                                  "machine_id": None, "url": None, "pool": None})  # fmt: skip
        if not got.get("ok"):
            return Ensured("preparing", reason="timeout")
        return self._create(acct, got["machine"], pol, deadline)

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
        token = self._token(row)
        # a machine from the pool was started and checked before it was taken: only its /healthz is waited for
        mid, url, started, tries = row.get("machine_id"), row.get("url"), bool(row.get("pool")), 0
        recheck_at = None
        while True:
            # After start, keep probing the runner at the normal cadence. Check the provider
            # again before accepting a late success, periodically, and at the deadline.
            probe_first = recheck_at is not None and self.clock() < recheck_at
            healthy_url = url if probe_first and serving(self.health(url, token)) else None
            if not mid:  # claimed by another request that has not created it yet
                fresh = self._call("machine_get", acct, {"ws": row["ws"]}).get("machine")
                if not fresh:
                    return Ensured("none")
                if fresh["nonce"] != row["nonce"]:
                    # The new claim can have a different network policy. Never return its credentials.
                    return Ensured("preparing", reason="timeout")
                if fresh["state"] == "ready":
                    return self._answer({**fresh, "packages_open": pol.packages})
                if fresh["state"] != "preparing":
                    return self._answer(fresh, reason="provider")
                mid, url = fresh.get("machine_id"), fresh.get("url")
            elif not probe_first or healthy_url:
                recheck_at = None
                try:
                    info = self.driver.status(mid)
                except DriverError:
                    info = MachineInfo(mid, CREATING, url)
                if info.status in (FAILED, GONE):
                    self._discard(mid)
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
                    if started and not row.get("pool"):
                        recheck_at = min(deadline, self.clock() + STARTED_STATUS_S)
                    if started and (healthy_url == url or serving(self.health(url, token))):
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

    def _defer(self, ws: str, reason: str) -> Ensured:
        # A previous doubt must survive a failed probe, including inside the recent-use window.
        with self._beats_lock:
            self._doubts.add(ws)
        return Ensured("unavailable", reason=reason)

    def _use(self, acct: str, row: dict, pol, deadline: float) -> Ensured | None:
        """A ready machine about to serve: checked when it has not served for ``check_s``, kept alive at the
        provider every ``keepalive_s``. None: it is gone."""
        now = self.clock()
        token = self._token(row)
        with self._beats_lock:
            doubted = row["ws"] in self._doubts
            self._doubts.discard(row["ws"])
        # a use younger than check_s is trusted, unless a caller saw the machine stop answering since (measured live
        # 12/12/2026: destroyed under its project, the same dead machine came back to the next two commands)
        if doubted or now - (row.get("last_used_at") or 0) >= self.check_s:
            # asked twice: one lost answer must not cost a machine and the tasks running in it
            if not any(serving(self.health(row["url"], token)) for _ in range(2)):
                # The runner and the provider may both be temporarily unreachable. Do not destroy
                # an active task on an ambiguous transport failure. A running VM gets one last probe.
                if self.clock() >= deadline:
                    return self._defer(row["ws"], "timeout")
                try:
                    info = self.driver.status(row["machine_id"])
                except DriverError:
                    return self._defer(row["ws"], "provider")
                if info.id != row["machine_id"] or info.status not in (GONE, FAILED, RUNNING):
                    return self._defer(row["ws"], "provider")
                if info.status in (GONE, FAILED):
                    return None
                if self.clock() >= deadline:
                    return self._defer(row["ws"], "timeout")
                if not serving(self.health(row["url"], token)):
                    return None
        kept = False
        if now - max(row.get("kept_at") or 0, self._beats.get(row["ws"], 0)) >= self.keepalive_s:
            try:
                self.driver.keepalive(row["machine_id"])
                kept = True
                self._beat(row["ws"])
            except DriverError as exc:
                if exc.code == "gone":
                    return None  # provider confirmed the loss even if the last health response is recent
                # A transient heartbeat failure alone does not evict a serving machine.
        if not self._call("machine_touch", acct, {"ws": row["ws"], "kept": kept}).get("ok"):
            return Ensured("preparing", reason="timeout")
        return self._answer({**row, "last_used_at": now, "packages_open": pol.packages})

    def sleep(self, owner: str, project_key: str) -> bool:
        """Put the machine away. The row stays, « stored »: the panel says « Rangé · se rouvre à la prochaine
        commande »."""
        acct, ws = self._ws(owner, project_key)
        if acct is None:
            return False
        try:
            row = self._call("machine_get", acct, {"ws": ws}).get("machine")
            if row and row["state"] == "preparing" and self.clock() - (row.get("updated_at") or 0) < self.stale_s:
                # Somebody is creating it right now: its machine is not in the row yet, so nothing could be put
                # away and the creation would go on unseen. The caller asks again; a stale row is the reaper's.
                return False
            return bool(row) and self._put_away(acct, row)
        except store_mod.StoreError:
            return False

    def _unchanged(self, acct: str, row: dict) -> bool:
        """Do not act on a listing from before a heartbeat, resumed task or replacement."""
        return self._call("machine_get", acct, {"ws": row["ws"]}).get("machine") == row

    def _put_away(self, acct: str, row: dict, *, gone: bool = False) -> bool:
        if row["state"] not in store_mod.LIVE:
            return True
        if not gone and not self._destroy_quietly(row.get("machine_id")):
            return False  # still alive at the provider: the row keeps saying so, the reaper comes back
        return bool(self._call("machine_update", acct, {"ws": row["ws"], "nonce": row["nonce"], "state": "stored",
                                                        "machine_id": None, "url": None}).get("ok"))  # fmt: skip

    def destroy(self, owner: str, project_key: str) -> bool:
        acct, ws = self._ws(owner, project_key)
        if acct is None:
            return False
        try:
            row = self._call("machine_get", acct, {"ws": ws}).get("machine")
            if not row:
                return True
            if not self._destroy_quietly(row.get("machine_id")):
                return False
            # Only the row that was observed: a replacement claimed during the provider call keeps its own row
            # (deleting it would leave that machine without anybody to put it away).
            self._call("machine_delete", acct, {"ws": ws, "nonce": row["nonce"]})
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
            for _ in range(2):  # a second pass takes what a request in flight claimed during the first
                rows = self._call("machine_list", acct, {}).get("machines") or []
                for row in rows:
                    if self._destroy_quietly(row.get("machine_id")):
                        # a creation still in flight loses its row here and destroys its own machine (``_create``)
                        if self._call("machine_delete", acct, {"ws": row["ws"], "nonce": row["nonce"]}).get("ok"):
                            n += 1
                if not rows:
                    break
        except store_mod.StoreError:
            pass
        return n

    def _tidy(self, acct: str | None, *, deadline: float) -> int:
        """Put away the idle machines of one account (None: of every account). How many went."""
        if self.clock() >= deadline:
            return 0
        if acct is None:
            return self.reap(refill=False, deadline=deadline)
        now, n = self.clock(), 0
        rows = self._call("machine_list", acct, {}).get("machines") or []
        for row in rows:
            if self.clock() >= deadline:
                return n
            idle = row["state"] == "ready" and (row.get("last_used_at") or 0) < now - self.idle_min * 60
            stale = row["state"] == "preparing" and (row.get("updated_at") or 0) < now - max(600.0, self.stale_s)
            if (idle or stale) and self._unchanged(acct, row) and self._put_away(acct, row):
                n += 1
        if n:
            return n
        # A provider may reclaim a machine well before idle_min. Check only this account on a
        # capacity refusal. One unresponsive candidate, two explicit confirmations, no destroy.
        for row in sorted(rows, key=lambda r: r.get("last_used_at") or 0):
            mid = row.get("machine_id")
            if (row["state"] != "ready" or not mid or not row.get("url")
                    or now - (row.get("last_used_at") or 0) < self.check_s):
                continue
            if self.clock() >= deadline:
                break
            if self.health(row["url"], self._token(row)) is not None:
                continue
            for _ in range(2):
                if self.clock() >= deadline:
                    return 0
                try:
                    info = self.driver.status(mid)
                except DriverError:
                    return 0
                if info.id != mid or info.status != GONE:
                    return 0
            return int(self._unchanged(acct, row) and self._put_away(acct, row, gone=True))
        return 0

    def reap(self, limit: int = 50, *, refill: bool = True, deadline: float | None = None) -> int:
        """Put away what has been idle for ``idle_min``, and what stayed « preparing » too long; then refill the
        warm pool (``refill``). Meant for a scheduled call (every 5 minutes); the provider's own idle timeout is the
        second net, this one keeps the rows honest. How many account machines went."""
        try:
            rows = self._call("machine_idle", None, {"idle_s": self.idle_min * 60, "stale_s": max(600.0, self.stale_s),
                                                     "limit": limit}).get("machines") or []  # fmt: skip
        except store_mod.StoreError:
            rows = []
        n = 0
        for row in rows:
            if deadline is not None and self.clock() >= deadline:
                break
            try:
                acct = row["owner"]
                if self._unchanged(acct, row) and self._put_away(acct, row):
                    n += 1
            except store_mod.StoreError:
                break
        if refill:
            self.refill()
        return n

    # --- the warm pool
    def _pool_spec(self, nonce: str) -> MachineSpec:
        return self._make_spec("bird-pool-" + nonce[:8], pool_token(self._secret, nonce), self.pool_policy)

    def _pool_drop(self, row: dict) -> bool:
        """Take a pool row out, THEN destroy its machine. The row first: between the read of the pool and this
        drop, a claim may have handed the machine to an account (the claim deletes the row in its own statement):
        then the delete finds nothing and the machine, which is that account's now, is left alone. False: it was
        taken. If the provider refuses the destroy, the machine has no row any more, but a pool machine never gets
        a heartbeat: the provider's own idle timeout takes it within ``idle_min``."""
        if not self._call("pool_delete", None, {"nonce": row["nonce"]}).get("ok"):
            return False
        self._discard(row.get("machine_id"))
        return True

    def _shrink_pool(self, n: int) -> int:
        """Give up ``n`` waiting pool machines (the oldest first): their place in the fleet goes to an account."""
        try:
            rows = self._call("pool_list", None, {}).get("pool") or []
        except store_mod.StoreError:
            return 0
        done = 0
        for row in rows:
            if done >= n:
                break
            try:
                done += 1 if self._pool_drop(row) else 0
            except store_mod.StoreError:
                break
        return done

    def refill(self, *, wait_s: float = 40.0) -> dict:
        """Bring the pool to ``pool`` ready machines: drop the old (older than ``pool_max_age_s``), the stuck
        (« preparing » for ``stale_s``) and those of another policy or another runner setup; create what is
        missing, within the fleet cap; start their runner and check it, at most ``wait_s``. Never raises.
        -> {"dropped", "added", "ready", "pending", "refused"}."""
        out = {"dropped": 0, "added": 0, "ready": 0, "pending": 0, "refused": ""}
        if self.resources is Resources.MAX:
            return out  # on demand only, never drain or fill the deployment's standard warm pool
        want = self._fingerprint(self.pool_policy)
        try:
            rows = self._call("pool_list", None, {}).get("pool") or []
            now, keep = self.clock(), []
            for row in rows:
                old = row["state"] == "ready" and (row.get("created_at") or 0) < now - self.pool_max_age_s
                stuck = row["state"] == "preparing" and (row.get("updated_at") or 0) < now - max(self.stale_s, wait_s)
                if (old or stuck or row.get("policy") != want or self.pool == 0) and self._pool_drop(row):
                    out["dropped"] += 1
                else:
                    keep.append(row)
            todo = [r for r in keep if r["state"] == "preparing" and r.get("machine_id")]
            for _ in range(max(0, self.pool - len(keep))):
                nonce = secrets.token_hex(16)
                got = self._call("pool_add", None, {"nonce": nonce, "policy": want, "size": self.pool,
                                                    "fleet_cap": self.fleet_cap})  # fmt: skip
                if not got.get("added"):
                    out["refused"] = str(got.get("reason") or "")
                    break
                try:
                    info = self.driver.create(self._pool_spec(nonce))
                except DriverError as e:
                    self._call("pool_delete", None, {"nonce": nonce})
                    out["refused"] = "fleet" if e.code == "quota" else "provider"
                    break
                try:
                    upd = self._call("pool_update", None, {"nonce": nonce, "state": "preparing",
                                                           "machine_id": info.id, "url": info.url})  # fmt: skip
                except store_mod.StoreError:
                    self._destroy_quietly(info.id)  # created but not recorded: nobody would ever put it away
                    raise
                if not upd.get("ok"):  # removed meanwhile: the machine is nobody's
                    self._discard(info.id)
                    continue
                out["added"] += 1
                todo.append(upd["row"])
            out["ready"] = sum(1 for r in keep if r["state"] == "ready")
            ready, pending = self._pool_settle(todo, self.clock() + wait_s)
            out["ready"] += ready
            out["pending"] = pending
        except store_mod.StoreError:
            out["refused"] = "store"
        return out

    def _pool_settle(self, rows: list[dict], deadline: float) -> tuple[int, int]:
        """Start the runner of each new pool machine and wait for its ``/healthz`` (its own pool token). A machine
        that fails is dropped; one not ready in time stays « preparing » for the next refill."""
        left = {r["nonce"]: {"row": r, "started": False, "tries": 0, "url": r.get("url")} for r in rows}
        ready = 0
        while left:
            for nonce, st in list(left.items()):
                row, mid = st["row"], st["row"]["machine_id"]
                try:
                    info = self.driver.status(mid)
                except DriverError:
                    continue
                if info.status in (FAILED, GONE):
                    self._pool_drop(row)
                    del left[nonce]
                    continue
                st["url"] = info.url or st["url"]
                if info.status != RUNNING or not st["url"]:
                    continue
                if not st["started"] and st["tries"] < START_TRIES:
                    st["tries"] += 1
                    try:
                        self.driver.start(mid, self._pool_spec(nonce))
                        st["started"] = True
                    except DriverError:
                        pass
                if st["started"] and serving(self.health(st["url"], pool_token(self._secret, nonce))):
                    got = self._call("pool_update", None, {"nonce": nonce, "state": "ready", "machine_id": mid,
                                                           "url": st["url"]})  # fmt: skip
                    if got.get("ok"):
                        ready += 1
                    else:
                        self._discard(mid)
                    del left[nonce]
                elif st["tries"] >= START_TRIES and not st["started"]:
                    self._pool_drop(row)
                    del left[nonce]
            if not left or self.clock() >= deadline:
                break
            self._sleep(self.poll_s)
        for st in left.values():  # remember the address for the next refill
            if st["url"] and st["url"] != st["row"].get("url"):
                self._call("pool_update", None, {"nonce": st["row"]["nonce"], "url": st["url"]})
        return ready, len(left)

    def pool_status(self) -> dict:
        """For an operator's page: how many pool machines wait, ready or not. Never an address or an id."""
        try:
            rows = self._call("pool_list", None, {}).get("pool") or []
        except store_mod.StoreError:
            return {"size": self.pool, "ready": 0, "preparing": 0, "store": False}
        return {"size": self.pool, "ready": sum(r["state"] == "ready" for r in rows),
                "preparing": sum(r["state"] == "preparing" for r in rows), "store": True}  # fmt: skip

    # --- heartbeats (a long /v1/exec or /v1/bg: traffic to the machine's domain does NOT reset Railway's timer)
    def _beat(self, ws: str) -> None:
        with self._beats_lock:
            self._beats[ws] = self.clock()

    def keepalive(self, owner: str, project_key: str) -> bool:
        """One heartbeat for the machine of (account, project), if none was sent for ``keepalive_s`` (by this
        process or, per the row, by another): at most one provider call per machine per ``keepalive_s``, whatever
        the number of callers. True: the machine is (still) kept; False: there is no ready machine, or the provider
        says it is gone. Never raises: a long command must not fail because a heartbeat could not be sent."""
        acct, ws = self._ws(owner, project_key)
        if acct is None:
            return False
        now = self.clock()
        if now - self._beats.get(ws, 0) < self.keepalive_s:
            return True
        try:
            row = self._call("machine_get", acct, {"ws": ws}).get("machine")
            if not row or row["state"] != "ready" or not row.get("machine_id"):
                return False
            if now - (row.get("kept_at") or 0) < self.keepalive_s:  # another process sent it
                with self._beats_lock:
                    self._beats[ws] = row["kept_at"]
                return True
            self._beat(ws)  # before the call: two threads of this process never both send it
            try:
                self.driver.keepalive(row["machine_id"])
            except DriverError:  # gone (its idle timeout) or the provider did not answer: the next call decides
                with self._beats_lock:
                    self._beats.pop(ws, None)
                    self._doubts.add(ws)
                return False
            self._call("machine_touch", acct, {"ws": ws, "kept": True})
            return True
        except store_mod.StoreError:
            return False

    def doubt(self, owner: str, project_key: str) -> None:
        """A caller saw the machine of (account, project) stop answering (a refused connection, a dropped call): the
        next ``ensure`` of this process asks the machine again before handing it out, and prepares another if it
        does not answer. Asks nobody now, never raises."""
        acct, ws = self._ws(owner, project_key)
        if acct is not None:
            with self._beats_lock:
                self._doubts.add(ws)

    def heartbeat(self, owner: str, project_key: str, *, every_s: float | None = None) -> Heartbeat:
        """``with manager.heartbeat(owner, project): runner.execute(…)`` — a daemon thread asks ``keepalive`` every
        ``every_s`` (default: a sixth of ``keepalive_s``, at most 60 s; ``keepalive`` itself sends at most one
        provider call per ``keepalive_s``) until the block ends. Safe in a background task: it never raises, holds
        no lock while it waits, and stops within a second of the block's end."""
        return Heartbeat(self, owner, project_key, every_s=every_s)

    def registry(self) -> Registry:
        return Registry(self)


class Heartbeat:
    """See ``Manager.heartbeat``. ``beats``: how many times ``keepalive`` was asked (tests, logs)."""

    def __init__(self, manager: Manager, owner: str, project_key: str, *, every_s: float | None = None):
        self._m, self._owner, self._project = manager, owner, project_key
        self.every_s = float(every_s if every_s is not None else max(1.0, min(60.0, manager.keepalive_s / 6)))
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.beats, self.kept = 0, True

    def _tick(self) -> None:
        try:
            self.kept = bool(self._m.keepalive(self._owner, self._project))
        except Exception:  # noqa: BLE001 — a heartbeat never breaks the command it accompanies
            self.kept = False
        self.beats += 1

    def _loop(self) -> None:
        while not self._stop.wait(self.every_s):
            self._tick()

    def start(self) -> Heartbeat:
        if self._thread is None:
            self._tick()
            self._thread = threading.Thread(target=self._loop, name="atelier-heartbeat", daemon=True)
            self._thread.start()
        return self

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=1.0)

    def __enter__(self) -> Heartbeat:
        return self.start()

    def __exit__(self, *exc) -> None:
        self.stop()


class Registry:
    """``birds.envs.route.Workspaces`` over the manager, for readers (the Session panel's snapshot): the address
    and token of a machine that is ready NOW, else None. It never creates one: looking at a panel costs nothing."""

    def __init__(self, manager: Manager):
        self._m = manager

    def target(self, owner: str, project_key: str) -> tuple[str, str] | None:
        got = self._m.peek(owner, project_key)
        return (got.url, got.token) if got.ready else None
