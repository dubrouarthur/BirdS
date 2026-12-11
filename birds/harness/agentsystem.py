"""The agent systems of Bird, by name, and the ONE place that maps a system to the switches it sets
(docs/MODELS.md § 3 bis, docs/ADMIN.md « Système d'agent par modèle »).

Three systems exist in the code today; a model runs exactly one of them:

- ``guided`` (« Guidé »): the classic harness (birds/harness/agent.py ``Agent.run``). The harness decides the turn
  before the model answers: the module router (router.py), the written rules as hints and nets, the prefilled
  modules, the canvas planner (canvas_web.plan_for), structured calls validated by schema. A canvas page is written
  or edited in ONE generation. Bird S 4B's only system: its prompts stay byte for byte the trained ones.
- ``agent`` (« Agent »): one agent loop per chat turn (birds/harness/agentfirst.py): the model gets the tool
  catalogue, chooses its tools with native tool calls, keeps its own to-do list and opens a deliverable in the canvas
  itself (``create_in_canvas``). The canvas still writes a page in one generation.
- ``agent_loop`` (« Agent + boucle de travail »): the same, and a canvas turn on a code project runs in the
  multi-step work loop (birds/canvas/work.py, birds/web/canvas_work.py): read, edit, run, fix, run again, with the
  harness's own end check.

A system sets ONLY the switches that define it (``System.switches``: fields of ``models.Autonomy``, hence of
``Config``). The model's budgets, router mode, sampling and route stay its profile's: choosing « Guidé » for Bird 35B
gives the harness of before 10/12/2026 with the 35B's own budgets, not the 4B's profile.

Which system a model runs (``resolve``): the owner's choice in the console (birds/web/agent_choice.py, read through
``install``) > the model's environment variable (``ModelSpec.env_system``) > the model's code default (what its
``Autonomy`` says). A choice the model cannot run (``refusal``) is never applied: it is skipped and the next source
decides. Nothing chosen: ``autonomy`` returns the model's own ``Autonomy`` object, untouched.

Two A/B switches read where the loops start still pass after this: ``BIRD_AGENT_FIRST=0`` (agentfirst.enabled) and
``BIRD_WORK_LOOP=0|1`` (canvas_work.enabled). ``in_force`` reports them, so the console shows what really runs.

What is NEVER part of a system: schema validation, the security rules, confidentiality, the brand guard
(birds/harness/models.py, module docstring).
"""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, fields, replace

from birds.harness import models

# the context window a model must be trained for to drive a loop of tool calls: the whole tool catalogue
# (agentfirst.DEFER_CHARS, 24 000 characters of schemas) with its method, the to-do list and several tool results
# (models.LOOSE.max_result_chars) do not hold in less
LOOP_CONTEXT = 32_768


@dataclass(frozen=True)
class System:
    key: str
    label: Mapping
    description: Mapping  # one sentence, FR/EN
    needs: Mapping  # what it asks of a model, FR/EN
    tool_loop: bool  # asks for a model that drives a loop of native tool calls (ModelSpec.tool_loop)
    min_context: int  # … and for this trained context window, in tokens (0: any)
    switches: Mapping = field(default_factory=dict)  # the ``models.Autonomy`` fields it sets, nothing else


GUIDED, AGENT, AGENT_LOOP = "guided", "agent", "agent_loop"

SYSTEMS: dict[str, System] = {
    s.key: s
    for s in (
        System(
            GUIDED,
            {"fr": "Guidé", "en": "Guided"},
            {"fr": "Le harnais décide du tour avant le modèle : routeur de modules, règles en indices, appels "
                   "structurés validés ; une page du canevas s'écrit en une génération.",
             "en": "The harness decides the turn before the model: module router, rules as hints, validated "
                   "structured calls; a canvas page is written in one generation."},
            {"fr": "Tout modèle.", "en": "Any model."},
            tool_loop=False,
            min_context=0,
            switches={"agent_first": False, "work_loop": False},
        ),
        System(
            AGENT,
            {"fr": "Agent", "en": "Agent"},
            {"fr": "Le modèle choisit lui-même ses outils, en boucle, avec sa liste de tâches ; il ouvre un livrable "
                   "dans le canevas, écrit en une génération.",
             "en": "The model chooses its own tools, in a loop, with its to-do list; it opens a deliverable in the "
                   "canvas, written in one generation."},
            {"fr": "Appels d'outils natifs en boucle, contexte de 32 768 jetons ou plus.",
             "en": "Native tool calls in a loop, a context of 32,768 tokens or more."},
            tool_loop=True,
            min_context=LOOP_CONTEXT,
            switches={"agent_first": True, "work_loop": False},
        ),
        System(
            AGENT_LOOP,
            {"fr": "Agent + boucle de travail", "en": "Agent + work loop"},
            {"fr": "Comme « Agent », et le travail sur un projet de code se fait en plusieurs étapes vérifiées : "
                   "lire, modifier, exécuter, corriger, contrôle final par le harnais.",
             "en": "Like “Agent”, and work on a code project runs in several checked steps: read, edit, run, fix, "
                   "final check by the harness."},
            {"fr": "Appels d'outils natifs en boucle, contexte de 32 768 jetons ou plus.",
             "en": "Native tool calls in a loop, a context of 32,768 tokens or more."},
            tool_loop=True,
            min_context=LOOP_CONTEXT,
            switches={"agent_first": True, "work_loop": True},
        ),
    )
}  # fmt: skip

ORDER: tuple[str, ...] = tuple(SYSTEMS)

# why a model cannot run a system (``refusal``), in the console's words
REFUSALS = {
    "tool_loop": {"fr": "Ce modèle n'est pas entraîné à enchaîner seul des appels d'outils : il garde ses prompts "
                        "d'entraînement, à l'identique.",
                  "en": "This model is not trained to chain tool calls on its own: it keeps its training prompts, "
                        "unchanged."},
    "context": {"fr": "Contexte du modèle trop court pour une boucle d'outils (32 768 jetons au moins).",
                "en": "The model's context is too short for a tool loop (32,768 tokens at least)."},
}  # fmt: skip


def known(system) -> bool:
    return isinstance(system, str) and system in SYSTEMS


def of(a: models.Autonomy) -> str:
    """The system an ``Autonomy`` describes (the model's code default when it is the registry's own)."""
    if a.agent_first:
        return AGENT_LOOP if a.work_loop else AGENT
    return GUIDED


def default_of(m: models.ModelSpec) -> str:
    return of(m.autonomy)


def refusal(m: models.ModelSpec, system: str) -> str | None:
    """None when ``m`` can run ``system``, else the reason code (``REFUSALS``; « unknown » for no such system)."""
    s = SYSTEMS.get(system)
    if s is None:
        return "unknown"
    if s.tool_loop and not m.tool_loop:
        return "tool_loop"
    if s.min_context and m.context_tokens < s.min_context:
        return "context"
    return None


# ---------------------------------------------------------------- the owner's stored choice

# () -> {model key: system}: what the console stored (birds/web/agent_choice.py). None: no admin store here (Bird
# local, a script, the tests): the environment variable and the code default decide.
_stored: list[Callable[[], Mapping] | None] = [None]


def install(provider: Callable[[], Mapping] | None) -> None:
    _stored[0] = provider


def stored() -> dict:
    provider = _stored[0]
    if provider is None:
        return {}
    try:
        got = provider()
    except Exception:  # noqa: BLE001 - never an error on the chat's path: the next source decides
        return {}
    return dict(got) if isinstance(got, Mapping) else {}


# ---------------------------------------------------------------- the resolver


@dataclass(frozen=True)
class Resolved:
    system: str
    source: str  # "admin" | "env" | "default"
    # choices skipped because the model cannot run them: ((source, value, reason code), …), for the console
    skipped: tuple = ()


def env_choice(m: models.ModelSpec, env: Mapping[str, str] | None = None) -> str:
    """The model's environment variable, lower-cased ('' when unset or the model has none)."""
    if not m.env_system:
        return ""
    return ((os.environ if env is None else env).get(m.env_system) or "").strip().lower().replace("-", "_")


def resolve(m: models.ModelSpec, env: Mapping[str, str] | None = None, *, live: bool = True) -> Resolved:
    """The system ``m`` runs: stored admin choice > environment variable > the model's code default. ``live`` False
    leaves the console's choice out (what a backend is BUILT with: the console's choice is applied per turn by
    ``apply``, so a change needs no restart and a choice taken back leaves nothing behind)."""
    skipped = []
    sources = [("admin", stored().get(m.key))] if live else []
    sources.append(("env", env_choice(m, env)))
    for source, value in sources:
        if not value or not isinstance(value, str):
            continue
        why = refusal(m, value)
        if why is None:
            return Resolved(value, source, tuple(skipped))
        skipped.append((source, value if known(value) else "", why))
    return Resolved(default_of(m), "default", tuple(skipped))


def autonomy(m: models.ModelSpec, env: Mapping[str, str] | None = None, *, live: bool = True) -> models.Autonomy:
    """``m``'s ``Autonomy`` with the switches of its resolved system. Nothing chosen (or the chosen system is the
    profile's own): the very same object, so a model nobody touched is built exactly as before."""
    r = resolve(m, env, live=live)
    sw = SYSTEMS[r.system].switches
    a = m.autonomy
    if all(getattr(a, k) == v for k, v in sw.items()):
        return a
    return replace(a, **sw)


def apply(cfg, key: str | None, env: Mapping[str, str] | None = None):
    """One turn's ``Config``, with the switches of the system chosen for the model ``key`` in the console or by its
    environment variable. No choice (the code default): ``cfg`` is left exactly as the backend was built."""
    m = models.REGISTRY.get(str(key or ""))
    if m is None:
        return cfg
    r = resolve(m, env)
    if r.source == "default":
        return cfg
    for k, v in SYSTEMS[r.system].switches.items():
        setattr(cfg, k, v)
    return cfg


# ---------------------------------------------------------------- what the console shows

_SWITCH_FIELDS = frozenset(f.name for f in fields(models.Autonomy))
assert all(set(s.switches) <= _SWITCH_FIELDS for s in SYSTEMS.values())


def in_force(m: models.ModelSpec, env: Mapping[str, str] | None = None, *, built: Mapping | None = None) -> dict:
    """What really runs for ``m`` now. ``built``: the config its backend was built with (None: the profile's).
    ``agent_loop`` / ``work_loop``: after the A/B switches read where the loops start; ``forced`` names the ones
    that changed the outcome."""
    e = os.environ if env is None else env
    r = resolve(m, env)
    base = m.autonomy if built is None else None
    val = lambda k: getattr(base, k) if base is not None else built.get(k, getattr(models.Autonomy(), k))  # noqa: E731
    sw = SYSTEMS[r.system].switches if r.source != "default" else {}
    agent, work = bool(sw.get("agent_first", val("agent_first"))), bool(sw.get("work_loop", val("work_loop")))
    forced = []
    if agent and (e.get("BIRD_AGENT_FIRST") or "").strip() == "0":
        agent = False
        forced.append("BIRD_AGENT_FIRST")
    w = (e.get("BIRD_WORK_LOOP") or "").strip()
    if w in ("0", "1") and (w == "1") != work:
        work = w == "1"
        forced.append("BIRD_WORK_LOOP")
    return {"system": r.system, "source": r.source, "agent_loop": agent, "work_loop": work, "forced": forced,
            "router": str(val("router") or "auto"),
            "skipped": [{"source": s, "system": v, "reason": why} for s, v, why in r.skipped]}  # fmt: skip


def public(m: models.ModelSpec) -> list[dict]:
    """The console's choices for ``m``: every system, the model's code default marked, the ones it cannot run with
    the reason."""
    out = []
    for key in ORDER:
        s, why = SYSTEMS[key], refusal(m, key)
        out.append({"id": key, "label": dict(s.label), "description": dict(s.description), "needs": dict(s.needs),
                    "default": key == default_of(m), "allowed": why is None, "reason": why,
                    "reason_text": dict(REFUSALS[why]) if why in REFUSALS else None,
                    "switches": dict(s.switches)})  # fmt: skip
    return out
