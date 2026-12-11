"""Which runner serves a turn, under which policy: the resolver of the environments.

    resolve(cfg, owner=…, project_key=…, policy=…, needs=…, manager=…) -> Resolution

« Calcul » is today's shared Bird Runner (``BIRD_RUNNER_URL`` / ``BIRD_RUNNER_TOKEN``, no network). « Atelier » is
the account's own machine for this project (``lifecycle.Manager``), same HTTP contract, its own token. The rule
that never bends: **whenever the Atelier is not configured, not open to this account, still preparing, full or
down, the turn runs on « Calcul », without packages**, and the resolution says why (``fallback``). A turn never
fails because a machine could not be had.

An install (pip, npm…) cannot work on « Calcul »: instead of letting the command die on a network error the
model cannot read, the resolver answers with a ``Refusal`` that names the level « Atelier » — a sentence for the
person (FR / EN) and a result for the model. ``install_request`` reads the COMMAND the harness is about to run (a
fact of the harness, like a file's extension); it never reads the person's message and routes nothing: the model
chose the tool, this only refuses clearly what cannot succeed.

Nothing here is given to the page: a resolution holds an address and a bearer token. The page gets
``facts.session_facts``.
"""

from __future__ import annotations

import re
import shlex
from dataclasses import dataclass, field

from birds.envs import route

from . import lifecycle
from . import policy as policy_mod
from . import store as store_mod

SHARED_URL_VAR, SHARED_TOKEN_VAR = "BIRD_RUNNER_URL", "BIRD_RUNNER_TOKEN"
MACHINE_TOKEN_VAR = lifecycle.TOKEN_VAR

FALLBACKS = ("", "atelier_off", "atelier_unavailable", "atelier_preparing", "atelier_queued", "not_account")

# manager -> the sub-commands that fetch packages from a registry
_INSTALLERS = {
    "pip": {"install", "download", "wheel"}, "pip3": {"install", "download", "wheel"},
    "pipx": {"install", "run"}, "uv": {"add", "sync", "tool"}, "poetry": {"add", "install", "update"},
    "pipenv": {"install"}, "conda": {"install", "create"}, "mamba": {"install", "create"},
    "npm": {"install", "i", "ci", "add", "update", "create", "init", "exec"}, "npx": None, "pnpm": {"install", "i", "add", "dlx", "create"},
    "yarn": {"add", "install", "dlx", "create"}, "bun": {"add", "install", "create", "x"}, "bunx": None,
    "gem": {"install"}, "cargo": {"install", "add"}, "go": {"get", "install"},
    "apt": {"install"}, "apt-get": {"install"}, "apk": {"add"}, "brew": {"install"},
}  # fmt: skip
_FAMILY = {"pip3": "pip", "pipx": "pip", "uv": "pip", "poetry": "pip", "pipenv": "pip", "conda": "pip",
           "mamba": "pip", "npx": "npm", "pnpm": "npm", "yarn": "npm", "bun": "npm", "bunx": "npm",
           "apt-get": "apt", "apk": "apt", "brew": "apt"}  # fmt: skip
_SPLIT = re.compile(r"&&|\|\||[;\n|&]")
_WRAPPERS = {"sudo", "env", "time", "nice", "nohup", "exec", "command", "timeout"}


def install_request(command: str, kind: str = "shell") -> tuple[str, ...]:
    """The package managers a command asks to fetch with, as families (« pip », « npm », « apt »…); empty when it
    installs nothing. ``kind`` « python »: only notebook-style lines (``!pip install x``, ``%pip install x``)."""
    if not isinstance(command, str) or not command.strip():
        return ()
    if kind == "python":
        lines = [ln.strip()[1:] for ln in command.splitlines() if ln.strip()[:1] in ("!", "%")]
        command = "\n".join(lines)
        if not command:
            return ()
    found: list[str] = []
    for part in _SPLIT.split(command[:20000]):
        try:
            words = shlex.split(part, comments=True)
        except ValueError:
            words = part.split()
        while words and (words[0] in _WRAPPERS or re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", words[0])):
            wrapper = words[0] in _WRAPPERS
            words = words[1:]
            # the wrapper's own options and its duration (« timeout 60 pip install x », « sudo -E npm i »)
            while wrapper and words and (words[0].startswith("-") or re.fullmatch(r"\d+[smh]?", words[0])):
                words = words[1:]
        if not words:
            continue
        tool = words[0].rsplit("/", 1)[-1]
        rest = [w for w in words[1:] if not w.startswith("-")]
        if re.fullmatch(r"python[0-9.]*", tool) and "-m" in words:  # python -m pip install x
            after = words[words.index("-m") + 1:]
            if not after:
                continue
            tool, rest = after[0], [w for w in after[1:] if not w.startswith("-")]
        if tool == "uv" and rest[:1] == ["pip"]:
            rest = rest[1:]
            verbs = {"install", "sync"}
        elif tool in _INSTALLERS:
            verbs = _INSTALLERS[tool]
        else:
            continue
        if verbs is None or (rest and rest[0] in verbs):
            fam = _FAMILY.get(tool, tool)
            if fam not in found:
                found.append(fam)
    return tuple(found)


@dataclass(frozen=True)
class Needs:
    """What the call about to run needs beyond computing. ``install``: package-manager families."""

    install: tuple[str, ...] = ()

    @classmethod
    def of_command(cls, command: str, kind: str = "shell") -> Needs:
        return cls(install=install_request(command, kind))


_REFUSALS = {
    # the policy's level is « Calcul »: name the level that can
    "install_needs_atelier": {
        "fr": "L'installation de paquets ({what}) n'est pas possible dans l'environnement « Calcul », qui travaille "
              "sans réseau. Elle demande un environnement de niveau « Atelier ». Passez ce projet au niveau "
              "« Atelier », puis relancez.",
        "en": "Installing packages ({what}) is not possible in the “Compute” environment, which works without "
              "network. It needs an environment at the “Workshop” level. Switch this project to the “Workshop” "
              "level, then run it again.",
    },
    # « Atelier » needs an account and a project
    "install_needs_project": {
        "fr": "L'installation de paquets ({what}) demande un environnement de niveau « Atelier », disponible pour "
              "un projet d'une personne connectée. Cet échange s'exécute en « Calcul », sans réseau.",
        "en": "Installing packages ({what}) needs an environment at the “Workshop” level, available for a project "
              "of a signed-in person. This exchange runs in “Compute”, without network.",
    },
    # every Atelier of this account is in use (BIRD_ATELIER_CAP): the person frees one
    "install_atelier_full_account": {
        "fr": "L'installation de paquets ({what}) demande le niveau « Atelier », mais vos {cap} environnements "
              "« Atelier » sont déjà en service sur d'autres projets. Rangez-en un depuis le panneau Session, ou "
              "attendez qu'il se range seul après une période sans activité, puis relancez. Cet échange s'exécute en "
              "« Calcul », sans réseau.",
        "en": "Installing packages ({what}) needs the “Workshop” level, but your {cap} “Workshop” environments are "
              "already in use on other projects. Put one away from the Session panel, or wait until it is put away "
              "after a while without activity, then run it again. This exchange runs in “Compute”, without network.",
    },
    # every Atelier of the service is in use (BIRD_ATELIER_FLEET_CAP)
    "install_atelier_full_fleet": {
        "fr": "L'installation de paquets ({what}) demande le niveau « Atelier », mais tous les environnements "
              "« Atelier » de Bird sont occupés pour le moment. Réessayez dans quelques minutes. Cet échange "
              "s'exécute en « Calcul », sans réseau.",
        "en": "Installing packages ({what}) needs the “Workshop” level, but all of Bird's “Workshop” environments are "
              "busy for the moment. Try again in a few minutes. This exchange runs in “Compute”, without network.",
    },
    # the policy asks for « Atelier » but the turn fell back
    "install_atelier_unavailable": {
        "fr": "L'installation de paquets ({what}) demande le niveau « Atelier », momentanément indisponible : "
              "cet échange s'exécute en « Calcul », sans réseau. Réessayez dans un instant.",
        "en": "Installing packages ({what}) needs the “Workshop” level, which is unavailable for the moment: this "
              "exchange runs in “Compute”, without network. Try again in a moment.",
    },
    "install_atelier_preparing": {
        "fr": "L'environnement « Atelier » de ce projet est en préparation. L'installation de paquets ({what}) "
              "sera possible dès qu'il est prêt : relancez dans un instant.",
        "en": "This project's “Workshop” environment is being prepared. Installing packages ({what}) will be "
              "possible as soon as it is ready: run it again in a moment.",
    },
    # on the Atelier, but this policy has not opened the packages: the person decides
    "install_needs_consent": {
        "fr": "Cet environnement « Atelier » n'autorise pas encore les paquets. Autorisez « Paquets npm et PyPI » "
              "pour ce projet pour installer ({what}).",
        "en": "This “Workshop” environment does not allow packages yet. Allow “npm and PyPI packages” for this "
              "project to install ({what}).",
    },
    # a system package manager: never, on any level
    "install_system": {
        "fr": "L'installation de paquets système ({what}) n'est pas proposée. Les paquets npm et PyPI s'installent "
              "dans un environnement de niveau « Atelier ».",
        "en": "Installing system packages ({what}) is not offered. npm and PyPI packages install in an environment "
              "at the “Workshop” level.",
    },
}
REFUSAL_CODES = tuple(_REFUSALS)
_GATED = ("pip", "npm")  # what the package gate serves


@dataclass(frozen=True)
class Refusal:
    code: str
    what: tuple[str, ...]
    level: str = "atelier"  # the level that would allow it
    cap: int = 2  # the per-account cap, for « install_atelier_full_account »

    def message(self, lang: str = "fr") -> str:
        return _REFUSALS[self.code]["en" if lang == "en" else "fr"].format(what=", ".join(self.what), cap=self.cap)

    def tool_result(self, lang: str = "fr") -> dict:
        """What the model reads instead of an obscure network error: a fact of the harness, with the way out."""
        return {"ok": False, "error": self.code, "needs_level": self.level, "managers": list(self.what),
                "message": self.message(lang), "ran": False}  # fmt: skip


@dataclass(frozen=True)
class Resolution:
    """Where a call runs. ``level``: the one that serves; ``asked``: the one the policy wanted; ``fallback``: why
    they differ. ``token_var``: the NAME of the variable the token comes from (for a log line; never the value)."""

    level: str  # calcul | atelier
    asked: str
    policy: policy_mod.Policy
    url: str | None
    token: str | None = field(default=None, repr=False)
    token_var: str = SHARED_TOKEN_VAR
    fallback: str = ""
    state: str = "ready"  # the Atelier machine's state when one was asked: preparing | ready | stored | queued | …
    packages: bool = False  # may this call reach the package registries (through the gate)
    refusal: Refusal | None = None
    reason: str = ""  # with « atelier_queued »: cap (this account's machines are all in use) | fleet (the service's)

    @property
    def configured(self) -> bool:
        return bool(self.url and self.token)

    @property
    def env(self) -> dict:
        """The policy's non-secret variables, for the runner's per-call environment. Never sent to the page."""
        return dict(self.policy.variables)

    def target(self) -> route.Target:
        net = self.policy.network if self.level == "atelier" else "none"
        return route.Target(self.level, self.url, self.token, asked=self.asked,
                            fallback={"": "", "atelier_off": "atelier_off"}.get(self.fallback, "atelier_unavailable"),
                            net=net)  # fmt: skip

    def routed(self, cfg):
        """``cfg`` as ``birds/harness/runner.py`` reads it, pointed at this resolution's runner."""
        return route._Routed(cfg, self.target())


def _refusal(needs: Needs | None, pol: policy_mod.Policy, level: str, fallback: str, state: str,
             has_project: bool, reason: str = "", cap: int = 2) -> Refusal | None:  # fmt: skip
    what = tuple(needs.install) if needs else ()
    if not what:
        return None
    system = tuple(w for w in what if w not in _GATED)
    if system:
        return Refusal("install_system", system)
    if level == "atelier":
        return None if pol.packages else Refusal("install_needs_consent", what)
    if pol.level == "atelier":
        if fallback == "not_account":
            return Refusal("install_needs_project", what)
        if fallback == "atelier_queued" and reason in ("cap", "fleet"):
            return Refusal("install_atelier_full_account" if reason == "cap" else "install_atelier_full_fleet", what,
                           cap=cap)  # fmt: skip
        return Refusal("install_atelier_preparing" if state == "preparing" else "install_atelier_unavailable", what)
    return Refusal("install_needs_atelier" if has_project else "install_needs_project", what)


def resolve(cfg, *, owner: str = "", project_key: str = "", policy: policy_mod.Policy | None = None,
            needs: Needs | None = None, manager: lifecycle.Manager | None = None, atelier_open: bool = True,
            wait_s: float | None = None, create: bool = True) -> Resolution:  # fmt: skip
    """The runner of this call. ``cfg``: anything with ``runner_url`` / ``runner_token`` (the settings, a harness
    Config). ``policy``: ``policy.pick(…)`` of the account (default: « Calcul »). ``manager``: the Atelier's, or
    None when the fleet is not configured. ``atelier_open``: the ``BIRD_ATELIER`` switch for this account.
    ``create`` False: use a machine that is ready, never prepare one (a read-only call). Never raises."""
    pol = policy or policy_mod.BUILTIN["calcul"]
    shared = (getattr(cfg, "runner_url", None) or None, getattr(cfg, "runner_token", None) or None)
    # the Atelier is for signed-in accounts only: a visitor (no account behind the owner key) never gets a machine
    signed_in = store_mod.account_id(owner) is not None
    has_project = bool(signed_in and project_key)
    cap = getattr(manager, "cap", 2)

    def calcul(fallback: str = "", state: str = "ready", reason: str = "") -> Resolution:
        return Resolution("calcul", pol.level, pol, shared[0], shared[1], SHARED_TOKEN_VAR, fallback, state, False,
                          _refusal(needs, pol, "calcul", fallback, state, has_project, reason, cap),
                          reason)  # fmt: skip

    if pol.level != "atelier":
        return calcul()
    if not has_project:  # before the switch: a visitor is told what would open it (an account), not « off »
        return calcul("not_account", "none")
    if manager is None or not atelier_open:
        return calcul("atelier_off", "none")
    try:
        got = manager.ensure(owner, project_key, pol, wait_s=wait_s) if create else manager.peek(owner, project_key)
    except Exception:  # noqa: BLE001 — a turn never fails because a machine could not be had
        got = lifecycle.Ensured("unavailable", reason="error")
    if got.ready:
        return Resolution("atelier", "atelier", pol, got.url, got.token, MACHINE_TOKEN_VAR, "", "ready", pol.packages,
                          _refusal(needs, pol, "atelier", "", "ready", True))  # fmt: skip
    if got.reason == "not_account":
        return calcul("not_account", "none")
    fallback = {"preparing": "atelier_preparing", "queued": "atelier_queued"}.get(got.state, "atelier_unavailable")
    return calcul(fallback, got.state if got.state != "ready" else "unavailable",
                  got.reason if got.state == "queued" else "")  # fmt: skip


def atelier_open(owner: str, *, is_owner: bool = False, env=None) -> bool:
    """Is the Atelier open to this caller? ``BIRD_ATELIER``: ``0`` nobody, ``owner`` the operator only, ``1`` every
    SIGNED-IN account. Never a visitor without an account (tier anon), whatever the switch: they work in « Calcul »."""
    if store_mod.account_id(owner) is None:
        return False
    return route.allowed("BIRD_ATELIER", owner=is_owner, env=env)
