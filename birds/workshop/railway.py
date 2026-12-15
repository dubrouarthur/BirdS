"""The Railway driver of the Atelier: one Railway Sandbox (a virtual machine) per account + project, in which the
same Bird Runner runs and is reached over its own HTTPS domain (env-DECISION § 3.2, § 3.3).

CONFIRMED AGAINST RAILWAY ON 11/12/2026 (project « bird-atelier », environment « sandboxes », project token; GraphQL
introspection + real calls; the recorded answers are in tests/test_workshop_railway_live.py, docs/ATELIER.md):

  sandboxCreate(input: SandboxCreateInput!) -> Sandbox!                       answers CREATING, RUNNING ≈ 2 s later
      SandboxCreateInput { environmentId!, networkIsolation: ISOLATED | PRIVATE, publicDomains: [{port!, prefix}],
                           idleTimeoutMinutes, resources: {cpu, memoryGB}, variables (scalar EnvironmentVariables),
                           region, template: {name, instructions, region, variables}, image, registryCredentials,
                           sourceSandboxId }
      a checkpoint is restored with ``template: {name: <checkpoint name>}`` (no ``checkpoint`` field exists); the
      restored machine boots in the checkpoint's region; the published domain is answered by ``sandbox`` once RUNNING
  sandbox(environmentId, id) -> Sandbox | null       { id status region failureReason domains {domain port prefix} }
      status: CREATING | RUNNING | FAILED | DESTROYING | DESTROYED; an unknown id answers null (no error)
  sandboxDestroy(environmentId, id) -> Sandbox       { id status }: null for an unknown id; DESTROYED ≈ 0.2 s later
  sandboxHeartbeat(environmentId, id) -> Sandbox     resets the idle timer (traffic on the published domain does NOT)
  sandboxCheckpointCreate(environmentId, name, sandboxId) -> { id key createdAt }      the golden machine (scripts/)
  sandboxExec(environmentId, id, command, timeoutSec) -> { exitCode stdout stderr timedOut truncated }
      DEPRECATED but answering, on port 443; ≈ 0.75 s a round trip; a command of 16 000 characters passes, 34 000 is
      refused; a call held more than ~100 s comes back without JSON: keep commands short
  POST https://backboard.railway.com/api/v1/shell-sessions  with ``Project-Access-Token``
      -> { token, baseUrl, expiresInSec }; baseUrl was ``https://ssh.railway.com:2226`` (a non-443 port: the
      development session's proxy cannot reach it, so the HTTP exec path is written but NOT run end to end)
  rate limit: ``RateLimit-Policy: "default";q=1000;w=3600``

Exec transport: ``graphql`` (default: the one proven end to end) or ``http`` (the documented replacement, through the
gateway's port 2226: to switch to once a deployment proves it reaches that port).

Safety: the driver works in ONE environment, given by id, that must contain nothing but these machines. It refuses
to be built for Bird's own production project (``PROTECTED``), and its token is read from a variable by NAME: the
value is never in a file, a log, a ``repr`` or an error message. A project token opens only its own environment
(asked about another environment, Railway answered « Not Authorized »). A machine receives no Bird secret: only the
runner's settings and its own token.
"""

from __future__ import annotations

import os
import re

from . import browser_boot, relay_gate
from .lifecycle import CREATING, FAILED, GONE, RUNNING, DriverError, MachineInfo, MachineSpec

GRAPHQL_URL = "https://backboard.railway.com/graphql/v2"
SESSIONS_URL = "https://backboard.railway.com/api/v1/shell-sessions"
TOKEN_VAR = "BIRD_ATELIER_RAILWAY_TOKEN"  # the server variable that holds the project token of the fleet's environment
ENVIRONMENT_VAR = "BIRD_ATELIER_RAILWAY_ENVIRONMENT"  # the id of the environment that holds the machines, and only them
CHECKPOINT_VAR = "BIRD_ATELIER_CHECKPOINT"  # the golden checkpoint the machines boot from (scripts/atelier_golden.py)
REGION_VAR = "BIRD_ATELIER_REGION"  # region of a machine made WITHOUT a checkpoint (a checkpoint boots where captured)
DEFAULT_REGION = "europe-west4-drams3a"  # confirmed: sandboxes run there (Netherlands)
# Memory (measured 11/12/2026, scripts/atelier_memory.py): a Sandbox boots with about HALF its size visible
# (MemTotal 467 / 979 / 2003 / 3795 MiB for 1 / 2 / 4 / 8 GB asked) and memory is added as it is used, up to the size
# asked (cgroup memory.max = the size; a program held 950 MiB of 1 GB, 1 800-1 950 of 2 GB, 4 050 of 4 GB before the
# kernel stopped it). The plan's maximum is 8 GB and 8 vCPU (« at most 8 GB », « at most 8 vCPU »: Railway's refusal).
# Railway bills the memory IN USE, not the size: 4 GB costs what the runner and its runs really hold, and leaves room
# for npm, a Vite build and the page check's browser. The runner's own per-process ceiling (RUNNER_MEM_MB in
# workshop.RUNNER_ENV) stays well under it, so that its runs, not the runner, meet the limit first.
DEFAULT_MEMORY_GB = 4.0
MEMORY_VAR = "BIRD_ATELIER_MEMORY_GB"

# Bird's own production project (« prolific-happiness »: bird-runner, SearXNG, Redis). Never a fleet target.
PROTECTED = frozenset({"0c2a498d-677a-498d-93d7-e459188f64b7"})

# every name below was confirmed by introspection AND a real call on 11/12/2026, except where marked
FIELDS = {
    "network": ("networkIsolation", "PRIVATE"),  # a published domain was served in PRIVATE mode
    "idle": "idleTimeoutMinutes",  # 2 min set -> destroyed ≈ 2 min after the last command or heartbeat
    "env": "variables",  # present in every command's environment (and so in the runner's)
    "checkpoint": ("template", "name"),  # restore = template {name: <checkpoint>}
    "region": "region",
    "destroy": "sandboxDestroy",
    "heartbeat": "sandboxHeartbeat",
    "exec": "sandboxExec",  # deprecated, still answering
    "session_token": ("token",),  # shell-sessions answer: {token, baseUrl, expiresInSec}
    "session_url": ("baseUrl",),
}

SANDBOX = "id status region failureReason domains { port domain }"
CREATE = f"mutation sandboxCreate($input: SandboxCreateInput!) {{ sandboxCreate(input: $input) {{ {SANDBOX} }} }}"
STATUS = f"query sandbox($environmentId: String!, $id: String!) {{ sandbox(environmentId: $environmentId, id: $id) {{ {SANDBOX} }} }}"  # fmt: skip
DESTROY = ("mutation sandboxDestroy($environmentId: String!, $id: String!) "
           "{ sandboxDestroy(environmentId: $environmentId, id: $id) { id status } }")  # fmt: skip
HEARTBEAT = ("mutation sandboxHeartbeat($environmentId: String!, $id: String!) "
             "{ sandboxHeartbeat(environmentId: $environmentId, id: $id) { id status } }")  # fmt: skip
EXEC = ("mutation sandboxExec($environmentId: String!, $id: String!, $command: String!, $timeoutSec: Int) "
        "{ sandboxExec(environmentId: $environmentId, id: $id, command: $command, timeoutSec: $timeoutSec) "
        "{ exitCode stdout stderr timedOut truncated } }")  # fmt: skip
# The golden checkpoint holds /opt/bird-atelier/start.sh (deploy/atelier/start.sh): it puts back the kernel rule that
# lets only root (the runner and its package gate) send out of eth0, then starts the runner detached, output
# redirected, and waits for its /healthz. Neither the rule nor the process survives a checkpoint: one exec per boot.
START = "/opt/bird-atelier/start.sh"
START_TIMEOUT_S = 30
_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
_DOMAIN = re.compile(r"^(?!-)[a-z0-9-]{1,63}(\.[a-z0-9-]{1,63})+$")
_REGION = re.compile(r"^[a-z0-9-]{3,40}$")
_STATUS = {"CREATING": CREATING, "RUNNING": RUNNING, "FAILED": FAILED, "DESTROYED": GONE}


class RailwayDriver:
    name = "railway"

    def __init__(self, token: str, environment_id: str, *, project_id: str = "", checkpoint: str = "",
                 region: str = DEFAULT_REGION, cpu: float = 2, memory_gb: float = DEFAULT_MEMORY_GB, token_kind: str = "project",
                 exec_via: str = "graphql", client=None, timeout: float = 20.0):  # fmt: skip
        if not token:
            raise ValueError(f"the Railway driver needs the token of {TOKEN_VAR}")
        if not _UUID.match(environment_id or ""):
            raise ValueError(f"the Railway driver needs the environment id of {ENVIRONMENT_VAR}")
        if {environment_id, project_id} & PROTECTED:
            raise DriverError("protected", "Bird's own project is never a fleet target")
        if token_kind not in ("project", "bearer"):
            raise ValueError("token_kind: project | bearer")
        if exec_via not in ("graphql", "http"):
            raise ValueError("exec_via: graphql | http")
        if region and not _REGION.match(region):
            raise ValueError("region: a Railway region identifier")
        self._token, self.environment_id, self.checkpoint, self.region = token, environment_id, checkpoint, region
        self.cpu, self.memory_gb, self.token_kind, self.exec_via = cpu, memory_gb, token_kind, exec_via
        self._client, self.timeout = client, timeout

    def __repr__(self) -> str:  # never the token
        return f"<railway driver environment={self.environment_id[:8]}…>"

    @classmethod
    def from_env(cls, env=None, **kw):
        """The driver of this deployment, or None when the fleet is not configured (the resolver then falls back
        to « Calcul »). Reads the token by variable name; nothing is printed."""
        env = os.environ if env is None else env
        token, environment = env.get(TOKEN_VAR) or "", (env.get(ENVIRONMENT_VAR) or "").strip().lower()
        if not token or not environment:
            return None
        kw.setdefault("region", (env.get(REGION_VAR) or DEFAULT_REGION).strip().lower())
        try:
            kw.setdefault("memory_gb", max(1.0, min(8.0, float(env.get(MEMORY_VAR) or DEFAULT_MEMORY_GB))))
        except ValueError:
            kw.setdefault("memory_gb", DEFAULT_MEMORY_GB)
        drv = cls(token, environment, checkpoint=(env.get(CHECKPOINT_VAR) or "").strip(), **kw)
        # without the golden checkpoint a machine boots the bare image: no runner, no start.sh, never « ready ».
        # Every turn would then create a machine that bills until its idle timeout and serves nothing: not configured.
        return drv if drv.checkpoint else None

    # --- transport
    def _http(self):
        if self._client is None:
            import httpx

            self._client = httpx.Client(timeout=self.timeout, follow_redirects=False, trust_env=False)
        return self._client

    def _auth(self) -> dict:
        if self.token_kind == "project":
            return {"Project-Access-Token": self._token}
        return {"Authorization": f"Bearer {self._token}"}

    def _post(self, url: str, body: dict, headers: dict, timeout: float | None = None) -> dict:
        try:
            r = self._http().post(url, json=body, headers=headers, timeout=timeout or self.timeout)
        except Exception as e:
            if type(e).__module__.split(".")[0] in ("httpx", "httpcore"):
                raise DriverError("down", type(e).__name__) from None  # never the request: it carries the token
            raise
        if r.status_code == 429:
            raise DriverError("quota", "rate")
        if r.status_code in (401, 403):
            raise DriverError("refused", str(r.status_code))
        if r.status_code >= 500:
            raise DriverError("down", str(r.status_code))
        try:
            out = r.json()
        except ValueError:
            raise DriverError("bad_answer", str(r.status_code)) from None
        if not 200 <= r.status_code < 300 or not isinstance(out, dict):
            raise DriverError("refused", _message(out) or str(r.status_code))
        return out

    def _gql(self, query: str, variables: dict, timeout: float | None = None) -> dict:
        out = self._post(GRAPHQL_URL, {"query": query, "variables": variables}, self._auth(), timeout)
        if "errors" in out and out["errors"] != []:
            msg = _message(out)
            low = msg.lower()
            # A missing environment, a permission error or a mixed/partial response is not a missing machine.
            errors = out["errors"]
            if (isinstance(errors, list) and len(errors) == 1 and not out.get("data")
                    and ((query in (STATUS, DESTROY) and low == "sandbox not found")
                         or (query == EXEC and low == "sandbox is destroyed, cannot exec"))):
                raise DriverError("gone", msg)
            raise DriverError("quota" if ("limit" in low or "maximum" in low or "quota" in low) else "refused", msg)
        data = out.get("data")
        if not isinstance(data, dict):
            raise DriverError("bad_answer")
        return data

    def _ids(self, machine_id: str) -> dict:
        return {"environmentId": self.environment_id, "id": machine_id}

    # --- the interface
    def create_input(self, spec: MachineSpec) -> dict:
        """The ``SandboxCreateInput`` of a machine (public: the tests and the golden script read it)."""
        net_name, net_value = FIELDS["network"]
        body = {
            "environmentId": self.environment_id,
            "publicDomains": [{"port": int(spec.port)}],
            net_name: net_value,  # a published domain needs the private-network mode
            FIELDS["idle"]: max(1, min(120, int(spec.idle_min))),
            "resources": {"cpu": self.cpu, "memoryGB": self.memory_gb},
            FIELDS["env"]: {str(k): str(v) for k, v in spec.env.items()},
        }
        if self.checkpoint:  # boots where the checkpoint was captured: asking for another region is an error
            key, name = FIELDS["checkpoint"]
            body[key] = {name: self.checkpoint}
        elif self.region:
            body[FIELDS["region"]] = self.region
        return body

    def _info(self, got) -> MachineInfo:
        url = None
        domains = got.get("domains")
        for d in domains if isinstance(domains, list) else []:
            name = str(d.get("domain") or "").lower() if isinstance(d, dict) else ""
            if _DOMAIN.match(name):  # a name only: never a scheme, a path or a port from an answer
                url = "https://" + name
                break
        return MachineInfo(str(got["id"]), _STATUS.get(str(got.get("status") or "").upper(), CREATING), url)

    def create(self, spec: MachineSpec) -> MachineInfo:
        try:
            got = self._gql(CREATE, {"input": self.create_input(spec)}).get("sandboxCreate")
        except DriverError as e:
            # a GraphQL validation error repeats the value it refused: the input holds the machine's token
            raise DriverError(e.code, _scrub(e.detail, spec.env.values())) from None
        if not isinstance(got, dict) or not got.get("id"):
            raise DriverError("bad_answer", "sandboxCreate")
        return self._info(got)

    def status(self, machine_id: str) -> MachineInfo:
        try:
            data = self._gql(STATUS, self._ids(machine_id))
        except DriverError as e:
            if e.code == "gone":
                return MachineInfo(machine_id, GONE)
            raise
        # A successful query for an unknown id returns an explicit null. Never infer absence from a
        # missing field, a different sandbox, an unknown state or an unfinished DESTROYING transition.
        got = _sandbox_result(data, "sandbox", machine_id)
        if got is None:
            return MachineInfo(machine_id, GONE)
        return self._info(got)

    def exec(self, machine_id: str, command: str, timeout_s: int = 20) -> dict:
        """Run one shell command as root in the machine, OUTSIDE the runner's jail: for Bird's own start and
        maintenance commands only, never for a person's or the model's code (that goes to the runner's /v1/exec).
        -> {"exit_code", "stdout", "stderr", "timed_out"}."""
        if self.exec_via == "http":
            return self._exec_http(machine_id, command, timeout_s)
        got = self._gql(EXEC, {**self._ids(machine_id), "command": command, "timeoutSec": int(timeout_s)},
                        timeout=timeout_s + 15).get("sandboxExec")  # fmt: skip
        if not isinstance(got, dict) or not isinstance(got.get("exitCode"), int):
            raise DriverError("bad_answer", "sandboxExec")
        return {"exit_code": got["exitCode"], "stdout": got.get("stdout") or "", "stderr": got.get("stderr") or "",
                "timed_out": bool(got.get("timedOut"))}  # fmt: skip

    def _exec_http(self, machine_id: str, command: str, timeout_s: int) -> dict:
        sess = self._post(SESSIONS_URL, {"environmentId": self.environment_id, "instanceId": machine_id,
                                         "kind": "sandbox", "scope": "shell"}, self._auth())  # fmt: skip
        token = next((sess[k] for k in FIELDS["session_token"] if sess.get(k)), None)
        base = next((sess[k] for k in FIELDS["session_url"] if sess.get(k)), None)
        if not token or not isinstance(base, str) or not base.lower().startswith("https://"):
            raise DriverError("bad_answer", "shell-sessions")
        got = self._post(base.rstrip("/") + "/http/exec", {"command": command, "wait": True},
                         {"Authorization": f"Bearer {token}"}, timeout=timeout_s + 15)  # fmt: skip
        code = got.get("exitCode", got.get("exit_code"))
        if not isinstance(code, int):
            raise DriverError("bad_answer", "http/exec")
        return {"exit_code": code, "stdout": got.get("stdout") or "", "stderr": got.get("stderr") or "",
                "timed_out": bool(got.get("timedOut"))}  # fmt: skip

    def start(self, machine_id: str, spec: MachineSpec) -> None:
        # the runner reads its settings (its token among them) from the machine's own variables, given at create:
        # the command carries no value. Measured: ≈ 2 s on a machine restored from the golden checkpoint.
        command = relay_gate.prepare(START) if spec.env.get("RUNNER_BIRD_RELAY") == "1" else START
        if spec.env.get("RUNNER_STRICT") == "1":
            command = browser_boot.prepare(command)
        got = self.exec(machine_id, command, START_TIMEOUT_S)
        if got["exit_code"] != 0:
            raise DriverError("refused", "start: " + _last_line(got["stdout"] + "\n" + got["stderr"]))

    def keepalive(self, machine_id: str) -> None:
        # proven: heartbeats every 40 s kept a 2-minute machine alive 5 minutes; HTTPS traffic to its domain did not
        got = _sandbox_result(self._gql(HEARTBEAT, self._ids(machine_id)), "sandboxHeartbeat", machine_id)
        if got is None or got["status"].upper() == "DESTROYED":
            raise DriverError("gone", "heartbeat")
        if got["status"].upper() != "RUNNING":
            raise DriverError("refused", "heartbeat")

    def destroy(self, machine_id: str) -> None:
        try:
            data = self._gql(DESTROY, self._ids(machine_id))
            _sandbox_result(data, "sandboxDestroy", machine_id)  # null for an unknown id: already gone
        except DriverError as e:
            if e.code != "gone":
                raise


def _sandbox_result(data: dict, field: str, machine_id: str) -> dict | None:
    if field not in data:
        raise DriverError("bad_answer", field)
    got = data[field]
    if got is None:
        return None
    if (not isinstance(got, dict) or got.get("id") != machine_id or not isinstance(got.get("status"), str)
            or (got["status"].upper() not in _STATUS
                and not (field == "sandboxDestroy" and got["status"].upper() == "DESTROYING"))):
        raise DriverError("bad_answer", field)
    return got


def _last_line(text: str) -> str:
    lines = [ln.strip() for ln in str(text or "").splitlines() if ln.strip()]
    return (lines[-1] if lines else "")[:120]


def _scrub(text: str, values) -> str:
    text = re.sub(r"(?is)got invalid value.*", "got invalid value …", str(text or ""))
    for v in values:
        if len(str(v)) >= 8:
            text = text.replace(str(v), "…")
    return text[:160]


def _message(out) -> str:
    """A provider's error, shortened; nothing of the request (which carries tokens) is ever repeated."""
    try:
        if isinstance(out, dict) and out.get("errors"):
            return str(out["errors"][0].get("message") or "")[:160]
        if isinstance(out, dict):
            return str(out.get("message") or out.get("error") or "")[:160]
    except (AttributeError, IndexError, TypeError):
        pass
    return ""
