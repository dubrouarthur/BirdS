"""The environment object, its built-ins, its validation and the signed confirmation that changes it.

Decision of 11/12/2026 (docs/audit/2026-12-11/env-DECISION.md § 3.1): an environment is a saved policy, not a
machine. The built-ins live here, in code; a project's own choices live under ``meta["env"]`` of the project's sealed
metadata (``codegit_store`` ``meta`` / ``write_meta``), never in a file of the tree, which the agent can write.

Who changes one: the person, through a signed card (``prepare`` then ``accept``, the publish-card pattern of
``codegit_web``). Nothing here reads a model's words, and no tool of the model reaches ``accept``: a README, a web
page or a tool result that asks for more network cannot widen an environment.

Deliberately absent: « full Internet », a free image name, secrets (``secrets`` is always empty: keys stay with Bird
and go through its relay), anything that names a provider, a size or a place.
"""

from __future__ import annotations

import hashlib
import ipaddress
import re
from dataclasses import dataclass, field, replace

BUILTIN_IDS = ("calcul", "atelier", "secure")
KINDS = ("shared", "dedicated", "secure")  # who executes; never a provider, a size or a place
LEVELS = ("none", "packages", "hosts")

MAX_HOSTS = 10
MAX_VARIABLES = 20
MAX_VALUE = 500
MAX_SCRIPT = 4000
MAX_NAME = 40
CARD_TTL = 600  # seconds a confirmation card stays valid (the publish card's own: codegit_web.CONFIRM_TTL)

_CUSTOM_ID = re.compile(r"^env_[0-9a-f]{16}$")
_LABEL = re.compile(r"^(?!-)[a-z0-9-]{1,63}(?<!-)$")
_VAR = re.compile(r"^[A-Z_][A-Z0-9_]{0,63}$")
# a name that says it holds a key: refused, the value would be readable by every program the environment runs
_SECRET_NAME = re.compile(r"KEY|TOKEN|SECRET|PASSWORD|PASS|AUTH|CREDENTIAL")
# names that steer the runner, Bird itself, proxies, TLS trust or the toolchain: never a person's variable
_RESERVED = re.compile(r"^(RUNNER_|BIRD_|LD_|DYLD_|NODE_OPTIONS$|PATH$|HOME$|USER$|SHELL$|PYTHONPATH$|PYTHONSTARTUP$"
                       r"|HTTPS?_PROXY$|ALL_PROXY$|NO_PROXY$|SSL_CERT_|REQUESTS_CA_BUNDLE$|CURL_CA_BUNDLE$|NPM_CONFIG_"
                       r"|PIP_)")  # fmt: skip
# names that never leave a private network, whatever they resolve to
_PRIVATE_SUFFIX = (".local", ".localhost", ".internal", ".lan", ".home", ".corp", ".intranet", ".home.arpa", ".test",
                   ".invalid", ".example", ".onion", ".railway.internal")  # fmt: skip
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


class EnvError(ValueError):
    """A refused environment or change. ``code`` is stable (the page words it), ``detail`` names the entry."""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code, self.detail = code, detail


@dataclass(frozen=True)
class Network:
    level: str = "none"  # none | packages (npm and PyPI through the package gate) | hosts (packages + exact hosts)
    hosts: tuple[str, ...] = ()


@dataclass(frozen=True)
class Limits:
    """From the tier, never editable by a change."""

    command_s: int = 180
    task_s: int = 7200
    run_min: int = 60
    idle_min: int = 30


@dataclass(frozen=True)
class Environment:
    id: str
    name: str  # a built-in's label key (« calcul »), or the person's 1–40 characters
    kind: str
    network: Network = Network()
    variables: tuple[tuple[str, str], ...] = ()  # sorted (name, value) pairs; never shown with their values
    setup: str = ""
    limits: Limits = Limits()
    secrets: tuple = field(default=(), init=False)  # always empty in this decision (§ 3.6)

    @property
    def builtin(self) -> bool:
        return self.id in BUILTIN_IDS


# name FR / EN, and the one sentence of place the panel shows (never a provider, a region or a size)
LABELS = {
    "calcul": {"fr": "Calcul", "en": "Compute"},
    "atelier": {"fr": "Atelier", "en": "Workshop"},
    "secure": {"fr": "Hors ligne", "en": "Offline"},
}
PLACES = {
    "shared": {"fr": "Ordinateur partagé, sans réseau", "en": "Shared computer, no network"},
    "dedicated": {"fr": "Ordinateur isolé, dédié à ce projet", "en": "Isolated computer, dedicated to this project"},
    "secure": {"fr": "Hors ligne · rien ne sort de cet ordinateur", "en": "Offline · nothing leaves this computer"},
}

BUILTINS: dict[str, Environment] = {
    "calcul": Environment("calcul", "calcul", "shared"),
    "atelier": Environment("atelier", "atelier", "dedicated"),
    "secure": Environment("secure", "secure", "secure", limits=Limits(command_s=0, task_s=0, run_min=0, idle_min=0)),
}


# ------------------------------------------------------------------ validation


def clean_host(raw) -> str:
    """One allowed host: an exact, lowercase, public DNS name (port 443 only, said nowhere). Refused: a scheme, a
    path, a port, a wildcard, an IP address (v4, v6, decimal or hexadecimal forms), upper case, a single label, a
    name of a private network."""
    if not isinstance(raw, str) or not raw or len(raw) > 253:
        raise EnvError("host_invalid", str(raw)[:80])
    h = raw
    if h != h.lower() or h != h.strip():
        raise EnvError("host_case", h[:80])
    if "*" in h or "?" in h:
        raise EnvError("host_wildcard", h[:80])
    if "://" in h or "/" in h or "@" in h or "#" in h:
        raise EnvError("host_not_a_name", h[:80])
    if ":" in h or h.startswith("["):
        raise EnvError("host_port_or_ip", h[:80])
    try:
        ipaddress.ip_address(h)
    except ValueError:
        pass
    else:
        raise EnvError("host_ip", h[:80])
    labels = h.split(".")
    # every label a number, or a 0x form: an address written another way (« 2130706433 », « 0x7f.1 », « 127.1 »)
    if all(re.fullmatch(r"\d+|0x[0-9a-f]+", lab) for lab in labels):
        raise EnvError("host_ip", h[:80])
    if len(labels) < 2 or not all(_LABEL.match(lab) for lab in labels) or labels[-1].isdigit():
        raise EnvError("host_invalid", h[:80])
    if h == "localhost" or any(h == s[1:] or h.endswith(s) for s in _PRIVATE_SUFFIX):
        raise EnvError("host_private", h[:80])
    return h


def clean_network(raw) -> Network:
    if isinstance(raw, Network):
        raw = {"level": raw.level, "hosts": list(raw.hosts)}
    if not isinstance(raw, dict):
        raise EnvError("network_invalid")
    level = raw.get("level", "none")
    if level not in LEVELS:
        raise EnvError("network_level", str(level)[:40])
    hosts = raw.get("hosts") or []
    if not isinstance(hosts, (list, tuple)):
        raise EnvError("network_invalid")
    if len(hosts) > MAX_HOSTS:
        raise EnvError("host_too_many", str(len(hosts)))
    out = []
    for h in hosts:
        c = clean_host(h)
        if c not in out:
            out.append(c)
    if level != "hosts":
        out = []  # a list is kept only with the level that uses it: nothing dormant widens a later change
    elif not out:
        raise EnvError("host_missing")
    return Network(level, tuple(out))


def clean_variables(raw) -> tuple[tuple[str, str], ...]:
    if isinstance(raw, (list, tuple)):
        raw = dict(raw)
    if not isinstance(raw, dict):
        raise EnvError("variables_invalid")
    if len(raw) > MAX_VARIABLES:
        raise EnvError("variable_too_many", str(len(raw)))
    out = {}
    for name, value in raw.items():
        if not isinstance(name, str) or not _VAR.match(name):
            raise EnvError("variable_name", str(name)[:80])
        if _RESERVED.match(name):
            raise EnvError("variable_reserved", name)
        if _SECRET_NAME.search(name):
            raise EnvError("variable_secret", name)
        if not isinstance(value, str) or len(value) > MAX_VALUE or _CONTROL.search(value) or "\n" in value:
            raise EnvError("variable_value", name)
        out[name] = value
    return tuple(sorted(out.items()))


def clean_setup(raw) -> str:
    if raw is None:
        return ""
    if not isinstance(raw, str) or len(raw) > MAX_SCRIPT or "\x00" in raw or "\r" in raw:
        raise EnvError("setup_invalid")
    return raw.strip("\n")


def clean_name(raw) -> str:
    if not isinstance(raw, str):
        raise EnvError("name_invalid")
    name = " ".join(raw.split())
    if not 1 <= len(name) <= MAX_NAME or _CONTROL.search(name) or "<" in name or ">" in name:
        raise EnvError("name_invalid")
    return name


def validate(env: Environment) -> Environment:
    """The same environment, every field checked again (called on every write and every read of stored data)."""
    if env.id not in BUILTIN_IDS and not _CUSTOM_ID.match(env.id or ""):
        raise EnvError("id_invalid")
    if env.kind not in KINDS:
        raise EnvError("kind_invalid")
    net = clean_network(env.network)
    if env.kind != "dedicated" and net.level != "none":
        # the hard gate of the decision (§ 0.3): packages and hosts open only where one tenant has its own machine
        raise EnvError("network_needs_dedicated", env.kind)
    name = env.name if env.builtin else clean_name(env.name)
    return replace(env, name=name, network=net, variables=clean_variables(env.variables),
                   setup=clean_setup(env.setup))  # fmt: skip


# ------------------------------------------------------------------ storage (meta["env"]) and changes


def to_meta(env: Environment) -> dict:
    """What ``meta["env"]`` holds: the choice and its own settings, never the limits (they come from the tier)."""
    return {"v": 1, "id": env.id, "network": {"level": env.network.level, "hosts": list(env.network.hosts)},
            "variables": dict(env.variables), "setup": env.setup}  # fmt: skip


def from_meta(raw, default: str = "calcul") -> Environment:
    """The project's environment from its sealed metadata. Anything missing or no longer valid reads as the
    built-in ``default`` (a stored record never widens what the code allows today)."""
    base = BUILTINS[default if default in BUILTINS else "calcul"]
    if not isinstance(raw, dict) or raw.get("id") not in BUILTINS:
        return base
    try:
        return validate(replace(BUILTINS[raw["id"]], network=clean_network(raw.get("network") or {}),
                                variables=clean_variables(raw.get("variables") or {}),
                                setup=clean_setup(raw.get("setup"))))  # fmt: skip
    except EnvError:
        return BUILTINS[raw["id"]]


CHANGE_KEYS = {"id", "network", "set_variables", "unset_variables", "setup"}


def apply(env: Environment, change) -> Environment:
    """``env`` with ``change`` applied and validated. ``change``: {"id"?: a built-in, "network"?: {level, hosts},
    "set_variables"?: {NAME: value}, "unset_variables"?: [NAME], "setup"?: script}. Unknown keys are refused."""
    if not isinstance(change, dict) or not change:
        raise EnvError("change_empty")
    extra = set(change) - CHANGE_KEYS
    if extra:
        raise EnvError("change_unknown", ",".join(sorted(map(str, extra)))[:80])
    out = env
    if "id" in change:
        if change["id"] not in ("calcul", "atelier"):  # « secure » is the mode's own, never a choice
            raise EnvError("id_invalid", str(change["id"])[:40])
        b = BUILTINS[change["id"]]
        out = replace(out, id=b.id, name=b.name, kind=b.kind, limits=b.limits)
    if "network" in change:
        out = replace(out, network=clean_network(change["network"]))
    if "set_variables" in change or "unset_variables" in change:
        now = dict(out.variables)
        gone = change.get("unset_variables") or []
        if not isinstance(gone, (list, tuple)):
            raise EnvError("variables_invalid")
        for name in gone:
            now.pop(str(name), None)
        more = change.get("set_variables") or {}
        if not isinstance(more, dict):
            raise EnvError("variables_invalid")
        out = replace(out, variables=clean_variables({**now, **more}))
    if "setup" in change:
        out = replace(out, setup=clean_setup(change["setup"]))
    return validate(out)


def _digest(value) -> str:
    from birds.web import tokens

    return tokens.digest(value)[:32]


def describe(old: Environment, new: Environment) -> dict:
    """What the card shows before the person confirms: only names and counts, never a variable's value."""
    a, b = dict(old.variables), dict(new.variables)
    return {
        "environment": {"from": old.id, "to": new.id},
        "network": {"from": {"level": old.network.level, "hosts": list(old.network.hosts)},
                    "to": {"level": new.network.level, "hosts": list(new.network.hosts)},
                    "widens": LEVELS.index(new.network.level) > LEVELS.index(old.network.level)
                    or bool(set(new.network.hosts) - set(old.network.hosts))},
        "variables": {"added": sorted(set(b) - set(a)), "removed": sorted(set(a) - set(b)),
                      "changed": sorted(k for k in set(a) & set(b) if a[k] != b[k])},
        "setup": {"changed": old.setup != new.setup, "present": bool(new.setup),
                  "hash": hashlib.sha256(new.setup.encode()).hexdigest()[:12] if new.setup else None},
    }  # fmt: skip


def prepare(project_key: str, env: Environment, change, secret: bytes, *, now: float | None = None) -> dict:
    """The confirmation card of a change: validated now, signed for CARD_TTL seconds, bound to this project and to
    the environment as it is (a card prepared before another change no longer applies)."""
    from birds.web import tokens

    if not project_key:
        raise EnvError("project_required")
    new = apply(env, change)
    if to_meta(new) == to_meta(env):
        raise EnvError("change_empty")
    card = tokens.sign({"k": "env_change", "p": project_key, "base": _digest(to_meta(env)), "c": change,
                        "d": _digest(to_meta(new))}, secret, CARD_TTL, now)  # fmt: skip
    return {"card": card, "expires_in": CARD_TTL, "summary": describe(env, new)}


def accept(card: str, project_key: str, env: Environment, secret: bytes, *, now: float | None = None) -> Environment:
    """The environment after the change the person confirmed. Refused: a card that is forged or expired
    (``card_invalid``), made for another project or another kind of action (``card_other``), or prepared before
    the environment changed (``card_stale``). The change is validated again with today's rules."""
    from birds.web import tokens

    try:
        got = tokens.verify(card, secret, now)
    except tokens.TokenError:
        raise EnvError("card_invalid") from None
    if got.get("k") != "env_change" or not project_key or got.get("p") != project_key:
        raise EnvError("card_other")
    if got.get("base") != _digest(to_meta(env)):
        raise EnvError("card_stale")
    new = apply(env, got.get("c"))
    if got.get("d") != _digest(to_meta(new)):
        raise EnvError("card_stale")
    return new


def save(store, token: str, card: str, project_key: str, secret: bytes, *, default: str = "calcul") -> Environment:
    """``accept`` then the write under ``meta["env"]`` of the project (the caller holds the project's lock and has
    checked that the request may open it). The only function of Bird that writes an environment."""
    meta = store.meta(token)
    new = accept(card, project_key, from_meta(meta.get("env"), default), secret)
    meta["env"] = to_meta(new)
    store.write_meta(token, meta)
    return new


# ------------------------------------------------------------------ selection and projection


def select(*, mode: str = "online", project: bool = False, signed_in: bool = False, atelier: bool = False) -> str:
    """Which built-in serves a piece of work: a harness fact, never a keyword of the request. Secure mode: « Hors
    ligne ». A project of a signed-in person where Atelier is open: « Atelier ». Everything else: « Calcul »."""
    if mode == "secure":
        return "secure"
    return "atelier" if project and signed_in and atelier else "calcul"


def public(env: Environment, lang: str = "fr") -> dict:
    """What the page receives: names of variables only, never a value; nothing about where or on what it runs."""
    lang = "en" if lang == "en" else "fr"
    return {
        "id": env.id,
        "name": LABELS[env.id][lang] if env.builtin else env.name,
        "kind": env.kind,
        "place": PLACES[env.kind][lang],
        "network": {"level": env.network.level, "hosts": list(env.network.hosts)},
        "variables": [name for name, _ in env.variables],
        "secrets": [],
        "setup": {"present": bool(env.setup)},
        "limits": {"command_s": env.limits.command_s, "task_s": env.limits.task_s, "run_min": env.limits.run_min,
                   "idle_min": env.limits.idle_min},
    }  # fmt: skip
