"""A named environment policy of an account: what it is, and everything that is refused.

An environment is a saved policy, never a machine (docs/audit/2026-12-11/env-DECISION.md § 0.1). ``birds/envs/model``
holds the built-ins and the choice of ONE project (``meta["env"]``); this module holds the policies a person names
and keeps for the account (« Site vitrine », « Analyse de données »), stored in Bird's database
(``store.py``, ``deploy/supabase/migrations/0022_environments.sql``) and reused from project to project.

    Policy { id        "env_<16 hex>"
             name      1–40 characters of plain text
             level     calcul | atelier          the shared computer without network | one isolated computer per
                                                  account + project (the only level where packages install)
             network   none | packages | hosts    packages: npm and PyPI through the package gate; hosts: packages
                                                  plus the exact hosts listed
             hosts     ≤ 10 exact lowercase public DNS names (no wildcard, no address, no port)
             variables ≤ 20 non-secret NAME=value (a name or a value that looks like a key is refused)
             setup     script ≤ 4 000 characters, « atelier » only
             scope     account | project (+ the project's server-side key)
             default   the account's policy when a project has none of its own }

The host, variable-name, script and name rules are the ones of ``birds/envs/model`` (one definition); this module
adds what a stored, reusable record needs: secret-looking *values*, the level gate, the scope, the size of the whole
record. Nothing here reads a model's words: a policy is written by a person's request, validated on every write AND
every read (a stored row never widens what the code allows today).
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import secrets
from dataclasses import dataclass, replace

from birds.envs import model
from birds.envs.model import EnvError

LEVELS = ("calcul", "atelier")
NETWORKS = model.LEVELS  # none | packages | hosts
SCOPES = ("account", "project")
MAX_POLICIES = 20  # per account (the SQL function holds the same number)
MAX_RECORD = 16_000  # bytes of one stored policy, as JSON
MAX_HOSTS, MAX_VARIABLES, MAX_VALUE, MAX_SCRIPT, MAX_NAME = (model.MAX_HOSTS, model.MAX_VARIABLES, model.MAX_VALUE,
                                                             model.MAX_SCRIPT, model.MAX_NAME)  # fmt: skip

_ID = re.compile(r"^env_[0-9a-f]{16}$")
_WS = re.compile(r"^[0-9a-f]{64}$")  # a project's server-side key (lifecycle.workspace_key), never its capability

# Values that are a key whatever the variable is called. A variable of an environment is readable by every program
# the environment runs: a key there is a key given to the code (env-DECISION § 3.6).
_SECRET_VALUE = (
    ("private_key", re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY")),
    ("bearer", re.compile(r"(?i)^\s*(bearer|basic|token)\s+\S{8,}")),
    ("url_password", re.compile(r"(?i)\b[a-z][a-z0-9+.-]*://[^/\s:@]*:[^/\s@]+@")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.")),
    ("vendor_key", re.compile(
        r"(?:^|[^A-Za-z0-9])(?:sk-[A-Za-z0-9_-]{16,}|sk_(?:live|test)_[A-Za-z0-9]{10,}|rk_(?:live|test)_[A-Za-z0-9]{10,}"
        r"|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|glpat-[A-Za-z0-9_-]{16,}|xox[abeprs]-[A-Za-z0-9-]{10,}"
        r"|AKIA[0-9A-Z]{16}|ASIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{30,}|hf_[A-Za-z0-9]{20,}|npm_[A-Za-z0-9]{30,}"
        r"|pypi-[A-Za-z0-9_-]{30,}|sbp_[a-f0-9]{30,}|sb_secret_[A-Za-z0-9_-]{10,}|SG\.[A-Za-z0-9_-]{16,}\."
        r"|bsk1\.[A-Za-z0-9_-]{10,})")),  # fmt: skip
)
_AUTH_HEADER = re.compile(r"(?i)\b(authorization|x-api-key|api[-_]?key)\s*[:=]\s*\S")
_TOKENISH = re.compile(r"[A-Za-z0-9+_=-]{32,}")
_BASE64 = re.compile(r"[A-Za-z0-9+/=]{40,}")
_HEX = re.compile(r"(?i)^[0-9a-f]+$")


def _entropy(s: str) -> float:
    n = len(s)
    return -sum(c / n * math.log2(c / n) for c in (s.count(ch) for ch in set(s)))


def secret_looking(value: str) -> str:
    """Why ``value`` looks like a key ("" when it does not): a known key format, a signed token, a password in an
    address, or one long unbroken run of random-looking characters (32 and more: a digest, an API key). A sentence,
    a path, an address without password, a version or a locale pass. Refusing a harmless digest is accepted: the
    person can shorten it; a key stored in clear cannot be taken back."""
    for why, rx in _SECRET_VALUE:
        if rx.search(value):
            return why
    for run in _TOKENISH.findall(value):  # no « / »: a path is cut into its segments
        if _HEX.match(run):
            return "random"
        if re.search(r"[A-Z]", run) and re.search(r"[a-z]", run) and re.search(r"\d", run) and _entropy(run) >= 4.0:
            return "random"
        for part in re.split(r"[-_=+]", run):  # « my-long-project-name-v2 » is words; one long mixed word is not
            if len(part) >= 24 and re.search(r"[A-Za-z]", part) and re.search(r"\d", part) and _entropy(part) >= 3.6:
                return "random"
    for run in _BASE64.findall(value):  # base64 with « / »: needs « + » or « = » to be told from a path
        if re.search(r"[+=]", run) and _entropy(run) >= 4.0:
            return "random"
    return ""


@dataclass(frozen=True)
class Policy:
    id: str
    name: str
    level: str = "calcul"
    network: str = "none"
    hosts: tuple[str, ...] = ()
    variables: tuple[tuple[str, str], ...] = ()  # sorted (name, value); values never leave the server
    setup: str = ""
    scope: str = "account"
    project: str = ""  # the project's server-side key when scope == "project"
    default: bool = False

    @property
    def packages(self) -> bool:
        return self.level == "atelier" and self.network in ("packages", "hosts")

    def __repr__(self) -> str:  # names only: a log line never carries a value or a script
        return (f"Policy({self.id!r}, {self.name!r}, level={self.level}, network={self.network}, "
                f"hosts={len(self.hosts)}, variables={[n for n, _ in self.variables]}, setup={bool(self.setup)})")  # fmt: skip


BUILTIN = {
    "calcul": Policy("calcul", "calcul", "calcul"),
    # the owner (11/12/2026): inside an Atelier machine anything goes, its only way out is the package registries
    "atelier": Policy("atelier", "atelier", "atelier", "packages"),
}

PROJECT_PACKAGES = "atelier_packages"


def project_policy(meta) -> Policy:
    """Only private, owner-written project metadata may select the terminal's registry gate.

    Existing projects retain the Atelier default. Invalid records cannot open the gate.
    """
    default = BUILTIN["atelier"]
    if isinstance(meta, dict) and meta.get(PROJECT_PACKAGES, True) is True:
        return default
    return replace(default, network="none")


def packages_match(policy: Policy | None, health) -> bool:
    """An explicit refusal requires positive evidence that no registry is reachable."""
    return policy is None or policy.packages or (isinstance(health, dict) and health.get("packages") == [])


def new_id() -> str:
    return "env_" + secrets.token_hex(8)


def validate(p: Policy) -> Policy:
    """The same policy, every field checked again. Raises ``EnvError(code, detail)`` (stable codes, the page words
    them): the codes of ``birds/envs/model`` for hosts, variable names, script and name, plus ``level_invalid``,
    ``network_needs_atelier``, ``setup_needs_atelier``, ``variable_secret_value``, ``scope_invalid``,
    ``project_required``, ``record_too_large``."""
    builtin = p.id in BUILTIN
    if not builtin and not _ID.match(p.id or ""):
        raise EnvError("id_invalid")
    if p.level not in LEVELS:
        raise EnvError("level_invalid", str(p.level)[:40])
    name = p.name if builtin else model.clean_name(p.name)
    net = model.clean_network({"level": p.network, "hosts": list(p.hosts)})
    if p.level != "atelier" and net.level != "none":
        # the hard gate (§ 0.3): packages and hosts open only where one tenant has its own machine
        raise EnvError("network_needs_atelier", net.level)
    variables = model.clean_variables(p.variables)
    for var, value in variables:
        why = secret_looking(value)
        if why:
            raise EnvError("variable_secret_value", var)  # the name only: the value is never repeated
    setup = model.clean_setup(p.setup)
    if setup and p.level != "atelier":
        raise EnvError("setup_needs_atelier")
    # a script is readable by what it runs and is shown to the person: a key has no place in it. Known key formats
    # only (a checksum of a download is legitimate there, so no « random-looking » rule)
    for why, rx in (*_SECRET_VALUE, ("authorization", _AUTH_HEADER)):
        if why != "bearer" and rx.search(setup):
            raise EnvError("setup_secret", why)
    if p.scope not in SCOPES:
        raise EnvError("scope_invalid", str(p.scope)[:40])
    project = p.project or ""
    if p.scope == "project":
        if not _WS.match(project):
            raise EnvError("project_required")
    elif project:
        raise EnvError("scope_invalid", "project")
    if p.default is not True and p.default is not False:
        raise EnvError("default_invalid")
    if p.default and p.scope != "account":
        raise EnvError("default_invalid", "scope")
    out = replace(p, name=name, network=net.level, hosts=net.hosts, variables=variables, setup=setup, project=project)
    if len(json.dumps(to_record(out), ensure_ascii=False).encode()) > MAX_RECORD:
        raise EnvError("record_too_large")
    return out


def to_record(p: Policy) -> dict:
    """What the database holds (the ``spec`` of ``bird_environments('save')``)."""
    return {"v": 1, "id": p.id, "name": p.name, "level": p.level, "network": p.network, "hosts": list(p.hosts),
            "variables": dict(p.variables), "setup": p.setup, "scope": p.scope, "project": p.project,
            "default": p.default}  # fmt: skip


RECORD_KEYS = {"v", "id", "name", "level", "network", "hosts", "variables", "setup", "scope", "project", "default"}


def from_record(raw) -> Policy:
    """A policy from a request body or a stored row, validated with today's rules. Unknown keys are refused: a
    field this code does not know is never kept « for later »."""
    if not isinstance(raw, dict):
        raise EnvError("policy_invalid")
    extra = set(raw) - RECORD_KEYS - {"created_at", "updated_at"}
    if extra:
        raise EnvError("policy_unknown", ",".join(sorted(map(str, extra)))[:80])
    hosts = [] if raw.get("hosts") is None else raw["hosts"]
    if not isinstance(hosts, (list, tuple)):
        raise EnvError("network_invalid")
    variables = {} if raw.get("variables") is None else raw["variables"]
    if not isinstance(variables, dict):
        raise EnvError("variables_invalid")
    for k in ("id", "name", "level", "network", "scope", "project"):
        if raw.get(k) is not None and not isinstance(raw.get(k), str):
            raise EnvError("policy_invalid", k)
    return validate(Policy(
        id=raw.get("id") or "", name=raw.get("name") or "", level=raw.get("level") or "calcul",
        network=raw.get("network") or "none", hosts=tuple(hosts),
        variables=tuple(variables.items()), setup=raw.get("setup") or "", scope=raw.get("scope") or "account",
        project=raw.get("project") or "", default=raw.get("default") if raw.get("default") is not None else False,
    ))  # fmt: skip


def read_stored(rows) -> list[Policy]:
    """The policies of stored rows; a row that is no longer valid is left out (never widened, never a crash)."""
    out = []
    for row in rows or []:
        try:
            out.append(from_record(row))
        except EnvError:
            continue
    return out


def fingerprint(p: Policy) -> str:
    """What a machine was prepared with: a change of level, network, variables or script means a new machine."""
    body = {"level": p.level, "network": p.network, "hosts": list(p.hosts), "variables": dict(p.variables),
            "setup": p.setup}  # fmt: skip
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:24]


def pick(policies, project: str = "", *, atelier: bool = False) -> Policy:
    """The policy of a piece of work: the one saved for this project, else the account's default, else the
    built-in (« Atelier » when it is open to this account and there is a project, « Calcul » otherwise)."""
    policies = list(policies or [])
    if project:
        for p in policies:
            if p.scope == "project" and p.project == project:
                return p
    for p in policies:
        if p.scope == "account" and p.default:
            return p
    return BUILTIN["atelier" if atelier and project else "calcul"]


def to_environment(p: Policy) -> model.Environment:
    """The same policy as the object ``birds/envs`` (route, snapshot) works with."""
    kind = "dedicated" if p.level == "atelier" else "shared"
    return model.validate(model.Environment(p.id, p.name, kind, model.Network(p.network, p.hosts), p.variables,
                                            p.setup))  # fmt: skip
