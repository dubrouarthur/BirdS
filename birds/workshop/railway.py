"""The Railway driver of the Atelier: one Railway Sandbox (a virtual machine) per account + project, in which the
same Bird Runner runs and is reached over its own HTTPS domain (env-DECISION § 3.2, § 3.3).

WRITTEN FROM THE DOCUMENTATION, NEVER RUN AGAINST RAILWAY (11/12/2026). What each call rests on:

  [V] documented (docs.railway.com, read through the documentation search on 11/12/2026):
      - GraphQL ``mutation sandboxCreate($input: SandboxCreateInput!) { sandboxCreate(input: $input) { id status
        region image } }``                                                    sandboxes#create-from-the-api
      - ``SandboxCreateInput.publicDomains``; SDK shape ``domains: [{port}, {prefix, port}]`` answered as
        ``[{prefix, port, domain}]``; a published domain needs the PRIVATE network mode   sandboxes#public-domains
      - ``resources`` on the mutation: ``cpu`` and ``memoryGB``                          sandboxes#sandbox-size
      - ``sandboxCreate`` returns while CREATING; poll ``sandbox(environmentId, id)`` until RUNNING or FAILED
      - idle timeout 1–120 min on paid plans (CLI ``--idle-timeout-minutes``); the timer resets when a command
        runs; a sandbox that timed out is destroyed with its disk               sandboxes#idle-timeout
      - ``POST https://backboard.railway.com/api/v1/shell-sessions`` with ``{"environmentId", "instanceId",
        "kind": "sandbox", "scope": "shell"}`` and ``Authorization: Bearer <API token>`` returns a session token
        (5 minutes, one sandbox) and the gateway URL                   sandboxes/http-api#get-a-session-token
      - ``POST <gateway>/http/exec`` with ``{"command", "cwd"?, "wait": true}`` and the session token; a command
        left running must redirect its output (``… > file 2>&1 &``)   sandboxes/http-api#run-a-command
      - a project token is scoped to one environment                            sandboxes/quickstart
  [U] NOT confirmed (the full pages could not be read; each name is in ``FIELDS`` below, one place to correct
      after the spike of WP-E5): the input names for the network mode, the idle timeout, the variables and the
      checkpoint; the name of the destroy mutation; the names of the two fields of the shell-session answer; the
      header a project token travels in on the HTTP API.

Safety: the driver works in ONE environment, given by id, that must contain nothing but these machines. It refuses
to be built for Bird's own production project (``PROTECTED``), and its token is read from a variable by NAME: the
value is never in a file, a log, a ``repr`` or an error message. A machine receives no Bird secret: only the
runner's settings and its own token.
"""

from __future__ import annotations

import os
import re

from .lifecycle import CREATING, FAILED, GONE, RUNNING, DriverError, MachineInfo, MachineSpec

GRAPHQL_URL = "https://backboard.railway.com/graphql/v2"
SESSIONS_URL = "https://backboard.railway.com/api/v1/shell-sessions"
TOKEN_VAR = "BIRD_ATELIER_RAILWAY_TOKEN"  # the server variable that holds the project token of the fleet's environment
ENVIRONMENT_VAR = "BIRD_ATELIER_RAILWAY_ENVIRONMENT"  # the id of the environment that holds the machines, and only them
CHECKPOINT_VAR = "BIRD_ATELIER_CHECKPOINT"  # the toolchain checkpoint the machines boot from (bird-toolchain-<version>)

# Bird's own production project (« prolific-happiness »: bird-runner, SearXNG, Redis). Never a fleet target.
PROTECTED = frozenset({"0c2a498d-677a-498d-93d7-e459188f64b7"})

FIELDS = {
    "network": ("networkIsolation", "PRIVATE"),  # [U] name on the GraphQL input ([V] on the SDK)
    "idle": "idleTimeoutMinutes",  # [U] (CLI flag --idle-timeout-minutes)
    "env": "env",  # [U] ([V] on the SDK: « env at create, available to every command »)
    "checkpoint": "checkpoint",  # [U] (CLI --checkpoint <name>)
    "destroy": "sandboxDestroy",  # [U] mutation name
    "session_token": ("token", "sessionToken"),  # [U] first present wins
    "session_url": ("url", "gatewayUrl", "baseUrl"),  # [U]
}

CREATE = "mutation sandboxCreate($input: SandboxCreateInput!) { sandboxCreate(input: $input) { id status } }"
STATUS = ("query sandbox($environmentId: String!, $id: String!) { sandbox(environmentId: $environmentId, id: $id) "
          "{ id status domains { port domain } } }")  # fmt: skip
START = "nohup python3 /opt/bird-runner/runner.py > /var/log/bird-runner.log 2>&1 &"
_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
_DOMAIN = re.compile(r"^(?!-)[a-z0-9-]{1,63}(\.[a-z0-9-]{1,63})+$")
_STATUS = {"CREATING": CREATING, "STARTING": CREATING, "PENDING": CREATING, "RUNNING": RUNNING, "FAILED": FAILED,
           "DESTROYED": GONE, "DESTROYING": GONE, "STOPPED": GONE}  # fmt: skip


class RailwayDriver:
    name = "railway"

    def __init__(self, token: str, environment_id: str, *, project_id: str = "", checkpoint: str = "",
                 cpu: float = 2, memory_gb: float = 4, token_kind: str = "project", client=None,
                 timeout: float = 20.0):  # fmt: skip
        if not token:
            raise ValueError(f"the Railway driver needs the token of {TOKEN_VAR}")
        if not _UUID.match(environment_id or ""):
            raise ValueError(f"the Railway driver needs the environment id of {ENVIRONMENT_VAR}")
        if {environment_id, project_id} & PROTECTED:
            raise DriverError("protected", "Bird's own project is never a fleet target")
        if token_kind not in ("project", "bearer"):
            raise ValueError("token_kind: project | bearer")
        self._token, self.environment_id, self.checkpoint = token, environment_id, checkpoint
        self.cpu, self.memory_gb, self.token_kind = cpu, memory_gb, token_kind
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
        return cls(token, environment, checkpoint=(env.get(CHECKPOINT_VAR) or "").strip(), **kw)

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

    def _post(self, url: str, body: dict, headers: dict) -> dict:
        try:
            r = self._http().post(url, json=body, headers=headers, timeout=self.timeout)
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
        if r.status_code >= 400 or not isinstance(out, dict):
            raise DriverError("refused", _message(out) or str(r.status_code))
        return out

    def _gql(self, query: str, variables: dict) -> dict:
        out = self._post(GRAPHQL_URL, {"query": query, "variables": variables}, self._auth())
        if out.get("errors"):
            msg = _message(out)
            low = msg.lower()
            if "not found" in low:
                raise DriverError("gone", msg)
            raise DriverError("quota" if ("limit" in low or "maximum" in low or "quota" in low) else "refused", msg)
        data = out.get("data")
        if not isinstance(data, dict):
            raise DriverError("bad_answer")
        return data

    # --- the interface
    def create_input(self, spec: MachineSpec) -> dict:
        """The ``SandboxCreateInput`` of a machine (public: the tests and the spike read it)."""
        net_name, net_value = FIELDS["network"]
        body = {
            "environmentId": self.environment_id,
            "publicDomains": [{"port": int(spec.port)}],
            net_name: net_value,  # a published domain needs the private-network mode
            FIELDS["idle"]: max(1, min(120, int(spec.idle_min))),
            "resources": {"cpu": self.cpu, "memoryGB": self.memory_gb},
            FIELDS["env"]: {str(k): str(v) for k, v in spec.env.items()},
        }
        if self.checkpoint:
            body[FIELDS["checkpoint"]] = self.checkpoint
        return body

    def create(self, spec: MachineSpec) -> MachineInfo:
        try:
            got = self._gql(CREATE, {"input": self.create_input(spec)}).get("sandboxCreate")
        except DriverError as e:
            # a GraphQL validation error repeats the value it refused: the input holds the machine's token
            raise DriverError(e.code, _scrub(e.detail, spec.env.values())) from None
        if not isinstance(got, dict) or not got.get("id"):
            raise DriverError("bad_answer", "sandboxCreate")
        return MachineInfo(str(got["id"]), _STATUS.get(str(got.get("status") or "").upper(), CREATING))

    def status(self, machine_id: str) -> MachineInfo:
        try:
            got = self._gql(STATUS, {"environmentId": self.environment_id, "id": machine_id}).get("sandbox")
        except DriverError as e:
            if e.code == "gone":
                return MachineInfo(machine_id, GONE)
            raise
        if not isinstance(got, dict):
            return MachineInfo(machine_id, GONE)
        url = None
        for d in got.get("domains") or []:
            name = str((d or {}).get("domain") or "").lower()
            if _DOMAIN.match(name):  # a name only: never a scheme, a path or a port from an answer
                url = "https://" + name
                break
        return MachineInfo(machine_id, _STATUS.get(str(got.get("status") or "").upper(), CREATING), url)

    def _exec(self, machine_id: str, command: str) -> dict:
        sess = self._post(SESSIONS_URL, {"environmentId": self.environment_id, "instanceId": machine_id,
                                         "kind": "sandbox", "scope": "shell"},
                          {"Authorization": f"Bearer {self._token}"})  # fmt: skip
        token = next((sess[k] for k in FIELDS["session_token"] if sess.get(k)), None)
        base = next((sess[k] for k in FIELDS["session_url"] if sess.get(k)), None)
        if not token or not isinstance(base, str) or not base.lower().startswith("https://"):
            raise DriverError("bad_answer", "shell-sessions")
        return self._post(base.rstrip("/") + "/http/exec", {"command": command, "wait": True},
                          {"Authorization": f"Bearer {token}"})  # fmt: skip

    def start(self, machine_id: str, spec: MachineSpec) -> None:
        # the runner reads its settings (its token among them) from the machine's own variables, given at create:
        # the command carries no value. Output redirected: a daemon that holds the command's output would keep
        # the command « running » and the machine alive for ever (sandboxes/http-api#run-a-command-in-the-background)
        self._exec(machine_id, f"pgrep -f bird-runner/runner.py >/dev/null || {START}")

    def keepalive(self, machine_id: str) -> None:
        self._exec(machine_id, "true")  # « a sandbox's idle timer resets when you run commands »

    def destroy(self, machine_id: str) -> None:
        name = FIELDS["destroy"]
        try:
            self._gql(f"mutation {name}($environmentId: String!, $id: String!) "
                      f"{{ {name}(environmentId: $environmentId, id: $id) }}",
                      {"environmentId": self.environment_id, "id": machine_id})  # fmt: skip
        except DriverError as e:
            if e.code != "gone":
                raise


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
