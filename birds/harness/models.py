"""Bird's models, in ONE table: what the harness and the web app need to know to run each of them.

Every per-model difference lives here as data (docs/MODELS.md): the served name and the endpoint's environment
variables, the context window and the token budgets, the thinking switch (the shape of ``chat_template_kwargs`` and
the effort per Mode Réflexion level), the sampling per mode, the selector's words (FR/EN), the energy figures shown in
the Consommation panel, and the AUTONOMY switches: how much the hand-written rules weigh against the model's own
decisions. Nothing else in the code tests a model's name.

« Bird S 4B » keeps exactly the values the harness used before this table existed (tests/test_models.py checks each
one against the old constants). « Bird 35B » gets looser ones, each behind its own switch so it can be measured
before it is kept (docs/MODELS.md, « Mesurer avant de garder »).

What is NEVER a switch, for either model: schema validation of every structured output and tool argument, the
security rules (untrusted text, egress guard, CSP, the runner's sandbox and token), confidentiality, the brand guard,
and « widgets come from tool results or the user's data, never from the model's text ».

Keys (API keys of the endpoints) are read from the environment only, never written in a file.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Mapping
from dataclasses import dataclass, field, fields, replace

DEFAULT = "bird-s-4b"


@dataclass(frozen=True)
class Autonomy:
    """How much room the model gets. One field per behaviour; each maps to one ``Config`` field (``config()``)."""

    # routing (router.py): "auto" = today's (hybrid on a remote endpoint: the model decides, a confident parser call
    # the model left out is added back); "model" = the model's decision wins, the regexes stay only as hints in its
    # prompt and as the documented veto against known false triggers (router.veto_reason, never relaxed)
    router: str = "auto"
    router_budget_s: float = 3.0  # latency budget of the router call before the parsers decide (router.BUDGET_S)
    # the router's parser nets « until the model is fine-tuned »: the parsers' file job over the model's, the
    # parsers' list of places over the model's single pin, a parser call substituted for a module the model named
    # with unusable arguments (router._keep_file_job, _keep_list, decide)
    parser_nets: bool = True
    # agent.route: web tools hidden for a plain « make me a file » request (fewer detours for a small model); off:
    # the whole catalogue is offered and the model chooses
    route_tools: bool = True
    # the harness draws the chart itself from figures the user typed, instead of letting the model call make_chart
    # (agent.run, « hoping the small model calls make_chart »)
    prefill_chart: bool = True
    # Faucon and above: the reasoning opens on a fixed method the model continues (reflexion.SCAFFOLD): a template
    # forced on the free-text reasoning
    scaffold: bool = True
    # agent loop
    max_steps: int = 10  # model generations per run
    max_calls_per_step: int = 3  # tool calls run from one generation (independent calls in parallel steps)
    max_result_chars: int = 6000  # one tool result passed to the model
    max_context_chars: int = 24000  # all tool results of a run together
    max_side_effects: int = 5  # draft_email / make_* / run_python calls per run
    # the runner console (tools/actions.py): free console commands per run, output passed back, files exchanged
    max_console_commands: int = 12
    runner_out_chars: int = 4000  # stdout passed to the model (the end of it)
    runner_err_chars: int = 1500  # stderr passed to the model after a failure
    runner_files: int = 8  # files of the conversation sent to a run, and files of a run brought back
    # Mode Réflexion: the reasoning budget per level is the level's think_chars x this (reflexion.LEVELS)
    think_scale: float = 1.0


# What the 35B gets. Every value is a starting point to measure (docs/MODELS.md), not a measured optimum.
LOOSE = Autonomy(
    router="model",
    router_budget_s=6.0,
    parser_nets=False,
    route_tools=False,
    prefill_chart=False,
    scaffold=False,
    max_steps=16,
    max_calls_per_step=6,
    max_result_chars=24000,
    max_context_chars=160000,
    max_side_effects=10,
    max_console_commands=30,
    runner_out_chars=16000,
    runner_err_chars=6000,
    runner_files=16,
    think_scale=2.0,
)


@dataclass(frozen=True)
class ModelSpec:
    key: str  # the id the page sends and stores (« bird-s-4b »)
    label: str  # the product name shown (« Bird S 4B »)
    served: str  # default served model name (vLLM --served-model-name)
    env_base: str  # environment variable of the endpoint URL
    env_model: str  # environment variable of the served name
    env_key: str  # environment variable of the API key (read from the environment only)
    context_tokens: int  # the context window the model is trained for (the engine's own may be smaller)
    max_tokens: int  # per generation
    history_tokens: int  # earlier turns sent with each request (history.window)
    history_msg_tokens: int  # cap of one earlier message
    # thinking: the chat_template_kwargs for « off » and « on »; ``effort`` maps a Mode Réflexion level to the
    # value of ``effort_key`` (None: the model has no effort control, only enable_thinking)
    thinking_off: Mapping = field(default_factory=lambda: {"enable_thinking": False})
    thinking_on: Mapping = field(default_factory=lambda: {"enable_thinking": True})
    effort_key: str | None = None
    effort: Mapping = field(default_factory=dict)
    # sampling: None keeps the client's own (temperature 0, as Bird S 4B always ran); else body fields per mode
    sampling: Mapping | None = None
    description: Mapping = field(default_factory=dict)  # {"fr", "en"}: the selector's line
    local: bool = True  # also runs in Bird local (the person's own computer)
    # Consommation panel: {"wh_per_1k_out", "wh_per_1k_in", ranges, "sources"} or None (« estimation à venir »)
    energy: Mapping | None = None
    active_params_b: float | None = None  # parameters active per token, for the panel's compute comparison
    autonomy: Autonomy = field(default_factory=Autonomy)

    def template_kwargs(self, thinking: bool, level: str | None = None) -> dict:
        """The chat template's keyword arguments for this generation (thinking on or off, effort of the level)."""
        out = dict(self.thinking_on if thinking else self.thinking_off)
        if self.effort_key and thinking and level in self.effort:
            out[self.effort_key] = self.effort[level]
        return out

    def sampling_for(self, thinking: bool) -> dict:
        """Body fields of a main-answer generation ({} = the client's own, unchanged)."""
        if not self.sampling:
            return {}
        return dict(self.sampling.get("thinking" if thinking else "plain") or {})

    def config(self) -> dict:
        """The harness ``Config`` fields this model sets."""
        a = self.autonomy
        out = {f.name: getattr(a, f.name) for f in fields(a)}
        out["max_tokens"] = self.max_tokens
        return out


def _energy_4b() -> dict:
    from birds.web import settings as st

    return {"wh_per_1k_out": st.WH_PER_1K_OUT, "wh_per_1k_in": st.WH_PER_1K_IN,
            "wh_per_1k_out_range": st.WH_PER_1K_OUT_RANGE, "wh_per_1k_in_range": st.WH_PER_1K_IN_RANGE,
            "sources": [dict(x) for x in st.ENERGY_SOURCES]}  # fmt: skip


BIRD_S_4B = ModelSpec(
    key="bird-s-4b",
    label="Bird S 4B",
    served="adubrou/Bird-S-4B",
    env_base="BIRD_BASE_URL",
    env_model="BIRD_MODEL",
    env_key="BIRD_API_KEY",
    context_tokens=8192,  # what the deployments serve it with (--max-model-len 8192); a refusal still corrects it
    max_tokens=1536,
    history_tokens=6000,
    history_msg_tokens=3168,
    description={"fr": "Rapide et léger, disponible aussi en local", "en": "Fast and light, also available locally"},
    local=True,
    energy=None,  # filled from birds.web.settings by spec() (one source of truth for the figures)
    active_params_b=4.0,
)

BIRD_35B = ModelSpec(
    key="bird-35b",
    label="Bird 35B",
    served="bird-35b",
    env_base="BIRD_MODEL_35B_BASE_URL",
    env_model="BIRD_MODEL_35B",
    env_key="BIRD_MODEL_35B_API_KEY",
    context_tokens=1_000_000,
    max_tokens=8192,
    history_tokens=48000,
    history_msg_tokens=16000,
    thinking_off={"enable_thinking": False, "reasoning_effort": "off"},
    thinking_on={"enable_thinking": True, "reasoning_effort": "high", "preserve_thinking": True},
    effort_key="reasoning_effort",
    effort={"hirondelle": "low", "faucon": "high", "chouette": "high", "albatros": "xhigh"},
    # the maker's recommendation for this model
    sampling={"plain": {"temperature": 0.7, "top_p": 0.8, "top_k": 20, "presence_penalty": 1.5},
              "thinking": {"temperature": 1.0, "top_p": 0.95, "top_k": 20}},  # fmt: skip
    description={"fr": "Notre modèle le plus puissant, pour les tâches de bureau exigeantes",
                 "en": "Our most powerful model, for demanding office work"},  # fmt: skip
    local=False,
    energy=None,  # no sourced figure yet: the panel says « estimation à venir »
    active_params_b=None,
    autonomy=LOOSE,
)

REGISTRY: dict[str, ModelSpec] = {m.key: m for m in (BIRD_S_4B, BIRD_35B)}


def spec(key: str | None) -> ModelSpec:
    """The model of ``key`` (the default for anything unknown), energy figures filled for the 4B."""
    m = REGISTRY.get(str(key or "")) or REGISTRY[DEFAULT]
    if m.key == "bird-s-4b" and m.energy is None:
        m = replace(m, energy=_energy_4b())
    return m


def known(key) -> bool:
    return isinstance(key, str) and key in REGISTRY


@dataclass(frozen=True)
class Endpoint:
    base_url: str
    model: str
    api_key: str | None = field(default=None, repr=False)


def endpoint(m: ModelSpec, env: Mapping[str, str]) -> Endpoint | None:
    """The endpoint configured for ``m`` in ``env``, or None (not configured)."""
    get = lambda k: (env.get(k) or "").strip() or None  # noqa: E731
    base = get(m.env_base)
    if not base:
        return None
    return Endpoint(base, get(m.env_model) or m.served, get(m.env_key))


# ---------------------------------------------------------------- the prompt renderer, per model


class ModelTemplate:
    """The tokenizer the agent renders prompts with, sending this model's thinking kwargs (and the effort of the
    run's Mode Réflexion level) to the chat template. ``with_level`` returns a copy for one run: nothing is shared
    between two turns."""

    is_template_only = True

    def __init__(self, inner, model: ModelSpec, level: str | None = None):
        self.inner, self.model, self.level = inner, model, level

    def with_level(self, level: str | None) -> ModelTemplate:
        return ModelTemplate(self.inner, self.model, level)

    def __getattr__(self, name):
        return getattr(self.inner, name)

    def apply_chat_template(self, messages, tools=None, enable_thinking=False, **kw):
        extra = self.model.template_kwargs(bool(enable_thinking), self.level)
        extra.pop("enable_thinking", None)
        return self.inner.apply_chat_template(messages, tools=tools, enable_thinking=bool(enable_thinking),
                                              **{**kw, **extra})


def tokenizer_for(tok, m: ModelSpec):
    """``tok`` unchanged for a model whose template takes only enable_thinking (the 4B: byte-identical prompts)."""
    plain = dict(m.thinking_on) == {"enable_thinking": True} and dict(m.thinking_off) == {"enable_thinking": False}
    return tok if plain and not m.effort_key else ModelTemplate(tok, m)


# ---------------------------------------------------------------- one turn, one model


FALLBACK_KINDS = frozenset({"unreachable", "endpoint_down", "unknown_model", "wrong_route", "unauthorized",
                            "waking", "timeout", "server"})  # fmt: skip


class TurnClient:
    """The chosen model's client for ONE turn, with the default model kept as its fallback.

    Every call of the turn (router, structured calls, the answer, tools that call the model) goes through the same
    object, so they all reach the same model. When the chosen model fails BEFORE anything of a call was shown
    (an endpoint down, asleep past its wait, unknown name), that call is made again on the fallback and every later
    call of the turn stays there (« sticky »): a turn never mixes two models after the switch. ``answered_by`` is
    the key of the model the last call reached; ``switched`` holds the reason when the turn moved.
    """

    def __init__(self, primary, fallback, primary_key: str, fallback_key: str, on_switch=None):
        self._p, self._f, self._on_switch = primary, fallback, on_switch
        self._keys = (primary_key, fallback_key)
        self._lock = threading.Lock()
        self.switched: str | None = None

    @property
    def current(self):
        return self._f if self.switched else self._p

    @property
    def answered_by(self) -> str:
        return self._keys[1] if self.switched else self._keys[0]

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        return getattr(self.current, name)

    def _switch(self, why: str) -> None:
        with self._lock:
            if self.switched or self._f is None:
                return
            self.switched = why
        if self._on_switch:
            try:
                self._on_switch(why)
            except Exception:  # noqa: BLE001 - a notice must never break the turn
                pass

    def _call(self, method: str, *a, **kw):
        from birds.harness.llm import EndpointError

        client = self.current
        shown = {"n": 0}
        user_token = kw.get("on_token")
        if user_token is not None:

            def on_token(piece, _f=user_token):
                shown["n"] += len(piece or "")
                return _f(piece)

            kw["on_token"] = on_token
        try:
            return getattr(client, method)(*a, **kw)
        except EndpointError as e:
            if client is self._f or self._f is None or shown["n"] or e.kind not in FALLBACK_KINDS:
                raise
            self._switch(e.kind)
            kw["on_token"] = user_token
            if kw.get("extra"):  # the chosen model's sampling is not the fallback's
                kw["extra"] = {k: v for k, v in kw["extra"].items() if k not in _SAMPLING_KEYS}
            return getattr(self._f, method)(*a, **kw)

    def generate(self, *a, **kw):
        return self._call("generate", *a, **kw)

    def chat(self, *a, **kw):
        return self._call("chat", *a, **kw)


_SAMPLING_KEYS = frozenset({"temperature", "top_p", "top_k", "presence_penalty", "min_p", "repetition_penalty"})


def spec_of(llm) -> ModelSpec | None:
    """The registry entry of the model ``llm`` reaches now (None for a client built without one: the 4B's)."""
    m = getattr(llm, "model_spec", None)
    if m is None:
        cur = getattr(llm, "current", None)
        m = getattr(cur, "model_spec", None) if cur is not None else None
    return m if isinstance(m, ModelSpec) else None


def sampling_of(llm, thinking: bool) -> dict:
    """The body fields of a main-answer generation for the model ``llm`` reaches now ({} for the 4B)."""
    m = spec_of(llm)
    return m.sampling_for(thinking) if m is not None else {}


def label_of(llm) -> str:
    """The product name of the model ``llm`` reaches now (the brand guard's identity line names it)."""
    m = spec_of(llm)
    return m.label if m is not None else BIRD_S_4B.label


# ---------------------------------------------------------------- availability


class Status:
    """« ready » | « waking » | « down » of one endpoint, from its GET /v1/models, cached ``ttl`` seconds and read
    in the background (the page's health call never waits more than ``wait`` seconds)."""

    def __init__(self, llm, ttl: float = 60.0, wait: float = 1.5, clock=time.monotonic):
        self.llm, self.ttl, self.wait, self.clock = llm, ttl, wait, clock
        self.value: str | None = None
        self.at = -1e18
        self._running = False
        self._lock = threading.Lock()

    def get(self) -> str:
        with self._lock:
            start = self.clock() - self.at >= self.ttl and not self._running
            if start:
                self._running = True
        if start:
            done = threading.Event()

            def run():
                try:
                    v = self.llm.status()
                except Exception:  # noqa: BLE001
                    v = "down"
                with self._lock:
                    self.value, self.at, self._running = v if v in ("ready", "waking", "down") else "down", \
                        self.clock(), False  # fmt: skip
                done.set()

            threading.Thread(target=run, name="bird-model-status", daemon=True).start()
            done.wait(self.wait)
        return self.value or "waking"

    def note(self, value: str) -> None:
        """A live turn's own evidence (an endpoint that just failed is down until the next read)."""
        with self._lock:
            self.value, self.at = value, self.clock()


REASONS = {
    "not_configured": {"fr": "Bientôt disponible", "en": "Coming soon"},
    "down": {"fr": "Momentanément indisponible", "en": "Temporarily unavailable"},
    "online_only": {"fr": "En ligne uniquement", "en": "Online only"},
}


def public(m: ModelSpec, *, available: bool, reason: str | None, default: bool) -> dict:
    """What the page's selector gets for one model: never an endpoint, a served name or a key."""
    return {"id": m.key, "label": m.label, "description": dict(m.description), "available": bool(available),
            "reason": reason, "reason_text": dict(REASONS[reason]) if reason in REASONS else None,
            "local": m.local, "default": default,
            "energy": energy_public(m)}  # fmt: skip


def energy_public(m: ModelSpec) -> dict:
    m = spec(m.key) if m.key in REGISTRY else m
    if not m.energy:
        return {"status": "pending", "active_params_b": m.active_params_b}
    return {"status": "estimated", "active_params_b": m.active_params_b,
            **{k: (list(v) if isinstance(v, tuple) else v) for k, v in m.energy.items()}}  # fmt: skip
