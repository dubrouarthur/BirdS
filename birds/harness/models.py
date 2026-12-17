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
    # seconds one run or command may take on the runner (0: Config.python_wall_s, 10 s): a build, an install or a
    # test suite takes longer than a calculation (docs/RUNNER.md « Limites mesurées »)
    runner_wall_s: float = 0.0
    # run_python keeps Python state between calls (birds/harness/pystate.py); BIRD_PY_STATE=0|1 overrides
    py_state: bool = False
    # the 35B's run_python description, « compute, don't guess » (birds/harness/pytool.py); BIRD_PY_PROMPT=0|1 overrides
    py_prompt: bool = False
    # identical run_python / run_command calls in a row escalate 3/5/8/12 instead of one strike (birds/harness/repeats.py);
    # BIRD_REPEAT_LADDER=0|1 overrides
    repeat_ladder: bool = False
    # Mode Réflexion: the reasoning budget per level is the level's think_chars x this (reflexion.LEVELS)
    think_scale: float = 1.0
    # the code canvas (docs/CANVAS.md § 20): the answer budget of a new page and of a page rewritten, and whether the
    # model may write a page entirely its own (codekit template « none »: no kit.css, no template, its own design)
    code_tokens: int = 3200
    code_patch_tokens: int = 6000
    free_code: bool = False
    # a canvas turn on a code project runs as a loop of tool calls (birds/canvas/work.py: read, edit, run the tests,
    # fix, run again, stop when checked) instead of one generation parsed afterwards; BIRD_WORK_LOOP=0|1 forces it
    work_loop: bool = False
    # a chat turn runs as one agent loop (birds/harness/agentfirst.py): the tool catalogue, the model's own to-do list,
    # no router, prefill or tool withdrawn by the words of the request; BIRD_AGENT_FIRST=0 turns it off (never on)
    agent_first: bool = False
    # read_page's « render » parameter is offered when Bird Browser is configured (birds/harness/browser.py): the
    # model asks for the page as a browser shows it, screenshot included; off keeps the trained schema byte for byte
    browser_arg: bool = False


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
    runner_wall_s=60.0,
    py_state=True,
    py_prompt=True,
    repeat_ladder=True,
    think_scale=2.0,
    # a whole interactive page (a three.js game, a WebGL simulation): 600-1200 lines, ~12 tokens a line
    code_tokens=16384,
    code_patch_tokens=16384,
    free_code=True,
    work_loop=True,  # owner 10/12/2026: « il doit travailler en boucle, comme un agent »
    agent_first=True,  # owner 10/12/2026: « il faut que l'agent ait plus la main, comme dans Kimi Code »
    browser_arg=True,  # owner 10/12/2026: « il faut que Bird puisse utiliser Chromium pour lire les pages »
)


@dataclass(frozen=True)
class ModelSpec:
    key: str  # the id the page sends and stores (« bird-s-4b »)
    label: str  # the product name shown (« Bird S 4B »)
    served: str  # default served model name (vLLM --served-model-name)
    env_base: str | None  # endpoint URL variable, None for a fixed destination
    env_model: str | None  # served name variable, None for a fixed model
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
    # body fields that really switch the reasoning off where the provider ignores the template's switch
    # (``thinking_off`` goes to chat_template_kwargs, which a hosted route drops): sent with the steps of a work loop
    # asked without reasoning (Agent._generate), never elsewhere. Empty: the template's switch is enough. A provider
    # client turns a WireSwitch into its own field (factory.FactoryClient: REASONING_OFF)
    reasoning_off: Mapping = field(default_factory=dict)
    # the steps of a work loop (code projects) reason; False where the provider's reasoning cannot be bounded and
    # fills the output budget before the file is written (every step then goes without it: ``reasoning_off``)
    work_reasoning: bool = True
    # Hugging Face Inference Providers asked in this order (« served:provider »), the router's own choice last: some
    # providers of a model answer tool calls with markers only (measured, see BIRD_35B_FACTORY). Empty: the router's
    providers: tuple = ()
    description: Mapping = field(default_factory=dict)  # {"fr", "en"}: the selector's line
    local: bool = True  # also runs in Bird local (the person's own computer)
    # Consommation panel: {"wh_per_1k_out", "wh_per_1k_in", ranges, "sources"} or None (« estimation à venir »)
    energy: Mapping | None = None
    active_params_b: float | None = None  # parameters active per token, for the panel's compute comparison
    autonomy: Autonomy = field(default_factory=Autonomy)
    # ---- capabilities (docs/MODELS.md § 2)
    params_b: float | None = None  # total parameters, in billions (what the model says of itself)
    # its own chat template, vendored next to this module (None: the ChatML template of birds/harness/template.py)
    template: str | None = None
    # what follows the kept reasoning when the harness closes it itself (budget forcing, a cut answer continued):
    # the shape the template gives a finished reasoning, so a prefilled prompt is one the model was trained on
    think_close: str = "\n</think>\n\n"
    # route of the agent's generations: "raw" = /v1/completions with the prompt rendered here (byte-identical to the
    # training format, Bird S 4B's only route); "chat" = /v1/chat/completions with the messages and the tools
    # (OpenAI tools API: the server's template and tool parser, images in the conversation); "auto" = "chat" only
    # for a generation that carries images, "raw" otherwise. A server that refuses the chat route falls back to raw.
    route: str = "raw"
    # the model writes its pages its own way: no code-kit template, kit.css or snippets imposed (canvas_web.pick_kit)
    free_code: bool = False
    env_route: str | None = None  # environment variable that overrides ``route`` (raw | chat | auto)
    env_context: str | None = None  # environment variable: the context the engine serves (--max-model-len / -c)
    # vision: the images of the turn go INTO the agent's own generations as image_url parts (chat route), in
    # addition to the transcription every model gets (the text the later turns keep). Limits per turn below.
    vision: bool = False
    image_limits: Mapping = field(default_factory=lambda: {"count": 0, "side": 0, "bytes": 0})
    # who the model is, said in the system prompt of every generation it answers (None: the trained persona alone)
    identity: Mapping | None = None
    # the code environment, said in the system prompt of its main answers only (the persona's, never a router or a
    # structured call's): where a page it writes runs and with what (None: the trained persona alone, Bird S 4B)
    code_env: Mapping | None = None
    # Bird local: what the installer downloads and the memory it needs (None: the installer's own default model)
    local_files: Mapping | None = None
    # ---- the agent system (birds/harness/agentsystem.py, docs/MODELS.md § 3 bis)
    # the model drives a loop of native tool calls over the whole catalogue (the « Agent » systems). False: it runs
    # the guided harness only, with the prompts it was trained on (Bird S 4B)
    tool_loop: bool = False
    # environment variable that names the model's agent system (guided | agent | agent_loop) where no console
    # stores the choice; the console's choice passes before it
    env_system: str | None = None

    def template_kwargs(self, thinking: bool, level: str | None = None) -> dict:
        """The chat template's keyword arguments for this generation (thinking on or off, effort of the level)."""
        out = dict(self.thinking_on if thinking else self.thinking_off)
        if self.effort_key and thinking and level in self.effort:
            out[self.effort_key] = self.effort[level]
        return out

    def sampling_for(self, thinking: bool, task: str = "") -> dict:
        """Body fields of a main-answer generation ({} = the client's own, unchanged). ``task`` « code »: the model's
        coding profile when it has one (reasoning and answer alike), else the mode's."""
        if not self.sampling:
            return {}
        if task and self.sampling.get(task):
            return dict(self.sampling[task])
        return dict(self.sampling.get("thinking" if thinking else "plain") or {})

    def config(self) -> dict:
        """The harness ``Config`` fields this model sets."""
        from birds.harness import agentsystem

        # the agent system set for this model by its environment variable (the console's choice is applied per turn:
        # agentsystem.apply). Nothing set: ``self.autonomy`` itself, every value as written in this file
        a = agentsystem.autonomy(self, live=False)
        out = {f.name: getattr(a, f.name) for f in fields(a)}
        out["max_tokens"] = self.max_tokens
        out["context_tokens"] = self.context_tokens  # the engine's own (probed, learnt from a refusal) still wins
        from birds.harness import codearms

        if codearms.spec_free(self) and codearms.on("caps"):
            # « caps » arm: where the 35B writes code (a page in the chat answer, a new page, a page rewritten), up
            # to what the served context allows: the client clamps each request to the room the prompt leaves
            for k in ("max_tokens", "code_tokens", "code_patch_tokens"):
                out[k] = max(int(out[k]), codearms.CAPS_TOKENS)
        return out


def _energy_4b() -> dict:
    from birds.web import settings as st

    return {"wh_per_1k_out": st.WH_PER_1K_OUT, "wh_per_1k_in": st.WH_PER_1K_IN,
            "wh_per_1k_out_range": st.WH_PER_1K_OUT_RANGE, "wh_per_1k_in_range": st.WH_PER_1K_IN_RANGE,
            "serving_overhead": st.SERVING_OVERHEAD, "sources": [dict(x) for x in st.ENERGY_SOURCES]}  # fmt: skip


def _energy_35b() -> dict:
    """Bird 35B's own figures, measured on its endpoint (docs/measures/energy-35b-2026-12-10.md): never the 4B's."""
    from birds.web import settings as st

    return {k: ([dict(x) for x in v] if k == "sources" else v) for k, v in st.ENERGY_35B.items()}


def _energy_35b_fast() -> dict:
    """Bird 35B Fast's own figures, measured on its endpoint (docs/measures/energy-35b-fast-2026-12-10.md)."""
    from birds.web import settings as st

    return {k: ([dict(x) for x in v] if k == "sources" else v) for k, v in st.ENERGY_35B_FAST.items()}


_ENERGY = {"bird-s-4b": _energy_4b, "bird-35b": _energy_35b, "bird-35b-fast": _energy_35b_fast}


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
    env_system="BIRD_AGENT_SYSTEM",  # « guided » is the only system it runs: any other value is skipped
)

# Bird 35B writes whole interactive pages (games, simulations, 3D scenes, apps) on its own: where they run, said once
# in its main answers (docs/CANVAS.md § 20). The canvas runs them as written; the kit's templates stay a help.
CODE_ENV = {
    "fr": "Environnement de code : une page web que tu écris (HTML, CSS, JavaScript, canvas 2D, WebGL, three.js) "
          "s'ouvre dans le canevas de Bird et s'exécute telle que tu l'as écrite dans un aperçu isolé, sans réseau. "
          "Pour un site ou une application, relie index.html, style.css et script.js par des chemins relatifs. "
          "Réserve le fichier unique aux exemples courts ou à une demande explicite. Prévois une scène animée "
          "dès l'ouverture, des commandes clavier, souris et tactiles, une mise en page qui tient de "
          "360 px au grand écran (jamais de largeur fixe plus grande que l'écran). Bibliothèques fournies hors ligne "
          "par Bird : three.js 0.187 (dans script.js : import * as THREE from \"three\", chargé par "
          "<script type=\"module\" src=\"script.js\"></script> ; tout le JavaScript dans script.js, sans import entre "
          "fichiers locaux ; extensions \"three/addons/…\" comme "
          "OrbitControls, EffectComposer, UnrealBloomPass) et lil-gui ; aucune autre bibliothèque, police ni image en "
          "ligne : dessine les images et les sons dont la page a besoin. Une API publique s'appelle dans try/catch, "
          "avec ses données d'exemple embarquées et signalées comme telles quand l'appel échoue ; jamais de donnée "
          "inventée présentée comme réelle.",
    "en": "Code environment: a web page you write (HTML, CSS, JavaScript, 2D canvas, WebGL, three.js) opens in Bird's "
          "canvas and runs exactly as you wrote it in an isolated preview with no network. For sites and apps, "
          "link index.html, style.css and script.js with relative paths. Use one file for short examples or on "
          "explicit request. Make it ready to use on opening: the scene drawn and animated at once, keyboard, "
          "mouse and touch controls, a layout that holds from 360 px to a wide screen (never a fixed width wider than "
          "the screen). Libraries Bird serves offline: three.js 0.187 (in script.js: import * as THREE from \"three\", "
          "loaded by <script type=\"module\" src=\"script.js\"></script>; all the JavaScript in script.js, no import "
          "between local files; addons "
          "\"three/addons/…\" such as OrbitControls, EffectComposer, UnrealBloomPass) and lil-gui; no other online "
          "library, font or picture: draw the pictures and sounds the page needs. A public API is called in "
          "try/catch, with its sample data embedded and labelled as such when the call fails; never invented data "
          "shown as real.",
}  # fmt: skip

BIRD_35B = ModelSpec(
    key="bird-35b",
    label="Bird35B",
    served="bird-35b",
    env_base="BIRD_MODEL_35B_BASE_URL",
    env_model="BIRD_MODEL_35B",
    env_key="BIRD_MODEL_35B_API_KEY",
    # config.json of the model repository: max_position_embeddings (text_config) = the tokenizer's model_max_length
    # = 1 048 576. The engine serves what its own --max-model-len / -c allows; a refusal still corrects it (llm.py).
    context_tokens=1_048_576,
    max_tokens=8192,
    history_tokens=48000,
    history_msg_tokens=16000,
    thinking_off={"enable_thinking": False, "reasoning_effort": "off"},
    thinking_on={"enable_thinking": True, "reasoning_effort": "high", "preserve_thinking": True},
    effort_key="reasoning_effort",
    effort={"hirondelle": "low", "faucon": "high", "chouette": "xhigh", "albatros": "xhigh"},
    # the maker's recommendation for this model; « code »: its profile for precise coding, every generation of a
    # canvas code turn (turn.derive_agent: Config.sampling_task). Code review 10/12/2026: a page written with « plain »
    # (presence_penalty 1.5 pushes away from every token already used: identifiers, braces, ctx.) came out at half the
    # length of the draft its reasoning held, and once as an empty fence
    sampling={"plain": {"temperature": 0.7, "top_p": 0.8, "top_k": 20, "presence_penalty": 1.5},
              "thinking": {"temperature": 1.0, "top_p": 0.95, "top_k": 20},
              "code": {"temperature": 0.6, "top_p": 0.95, "top_k": 20, "presence_penalty": 0.0}},  # fmt: skip
    description={"fr": "Pour vos documents, analyses et tâches de bureau",
                 "en": "For documents, analysis and office tasks"},  # fmt: skip
    local=True,  # Bird local offers it to the machines with enough memory (local_files)
    energy=None,  # filled by spec(): measured on its endpoint (birds.web.settings.ENERGY_35B), never the 4B's
    # 8 of 256 experts per token plus the shared expert and attention: about 3 billion parameters work per token
    # (config.json: num_experts_per_tok 8, moe_intermediate_size 512, hidden_size 2048, 40 layers)
    active_params_b=3.0,
    autonomy=LOOSE,
    params_b=35.0,
    template="chat_template_35b.jinja",
    think_close="</think>",  # the template writes « reasoning</think>answer », trimmed, nothing in between
    # the chat route by default, like its fast build (owner 11/12/2026: « le déployer partout »): the server returns
    # the reasoning and the answer apart, so a thinking answer is never read as reasoning only. Measured live on the
    # fast build (llama.cpp); this endpoint (vLLM) was paused that day: BIRD_MODEL_35B_ROUTE=raw puts it back
    route="chat",
    env_route="BIRD_MODEL_35B_ROUTE",
    free_code=True,  # owner 10/12/2026: « il faut laisser le modèle coder »
    env_context="BIRD_MODEL_35B_CONTEXT",
    tool_loop=True,
    env_system="BIRD_MODEL_35B_AGENT_SYSTEM",
    vision=True,
    code_env=CODE_ENV,
    # what one turn sends to the model: at most 8 images, longest side 1 568 px (re-encoded below it), 5 MB each
    image_limits={"count": 8, "side": 1568, "bytes": 5_000_000},
    identity={
        "fr": "Ton modèle est Bird35B : 35 milliards de paramètres, conçu en France par Bird Models par "
              "entraînement supplémentaire. Ton nom d’assistant est Bird. Distingue ce nom de l’origine technique "
              "du modèle si on te la demande.",
        "en": "Your model is Bird35B: 35 billion parameters, designed in France by Bird Models through fine-tuning. "
              "Your assistant name is Bird. Distinguish your name from the technical origin when asked about it.",
    },
    # the GGUF build (llama.cpp): files split in parts (llama.cpp opens the first and reads the rest), the vision
    # projector at the repository's root. Memory = weights + vision + context cache + the system
    local_files={
        "repo": "adubrou/bird-35b-v3-gguf",
        "mmproj": "mmproj-bird-35b-v3-f16.gguf",
        "quants": {"Q4_K_M": {"gb": 36, "min_memory_gb": 48, "disk_gb": 40},
                   "Q8_0": {"gb": 60, "min_memory_gb": 72, "disk_gb": 64}},
        "default": "Q4_K_M",
    },
)

# Bird 35B Fast: the same model, quantized (GGUF Q4_K_M, llama.cpp), on its own endpoint. Owner 10/12/2026: « si le
# 35B Quantize est en production il est prioritaire […] appelle le 35B fast »
BIRD_35B_FAST = replace(
    BIRD_35B,
    key="bird-35b-fast",
    label="Bird 35B Fast",
    served="bird-35b-fast",
    env_base="BIRD_MODEL_35B_FAST_BASE_URL",
    env_model="BIRD_MODEL_35B_FAST",
    env_key="BIRD_MODEL_35B_FAST_API_KEY",
    env_route="BIRD_MODEL_35B_FAST_ROUTE",
    # the chat route (inherited; 11/12/2026, measured live): on /v1/completions a llama.cpp server does not print
    # the special token « </think> », so every thinking generation read as reasoning only and its answer (a whole
    # page, a patch) was discarded for a weaker second generation. /v1/chat/completions returns the reasoning and
    # the answer apart, and the tool calls parsed by the server's own template
    env_context="BIRD_MODEL_35B_FAST_CONTEXT",
    env_system="BIRD_MODEL_35B_FAST_AGENT_SYSTEM",
    description={"fr": "Notre grand modèle, en version rapide", "en": "Our large model, in its fast build"},
    local=False,  # Bird local offers the 35B itself (its GGUF files): this entry is the hosted fast endpoint
    local_files=None,
)

# Same product name, distinct route. Never resolve a model key, credentials or capabilities from the label.
FACTORY_BASE_URL = "https://router.huggingface.co/v1"


class WireSwitch(str):
    """A server-side request switch for a provider client. Stable when an answer cache serializes it, but a decoded JSON
    string never matches it by identity: no request field can forge it (factory.FACTORY_VISUAL_REVIEW does the same)."""


# a work-loop step asked without reasoning (ModelSpec.reasoning_off): factory.FactoryClient sends reasoning_effort « none »
REASONING_OFF = WireSwitch("reasoning-off-v1")
BIRD_35B_FACTORY = ModelSpec(
    key="bird-35b-factory",
    label=BIRD_35B.label,
    served="Qwen/Qwen4-35B-A3B",
    env_base=None,
    env_model=None,
    env_key="BIRD_MODEL_35B_FACTORY_API_KEY",
    env_system="BIRD_MODEL_35B_FACTORY_AGENT_SYSTEM",
    route="chat",
    local=False,
    context_tokens=32_768,  # conservative Bird budget, regardless of the inference provider
    max_tokens=8192,
    history_tokens=8192,
    history_msg_tokens=4096,
    params_b=35.0,
    active_params_b=3.0,
    # The remote provider owns its template. No vLLM switches, effort levels or native image claims.
    template="chat_template_35b.jinja",
    think_close="</think>",
    thinking_off={},
    thinking_on={},
    # Measured live 17/12/2026 (docs/measures/work-reasoning-2026-12-17.md), the production prompt « jeu 3D de
    # tondeuse » replayed: the template's switch, reasoning_effort low/medium and a reasoning budget are ignored
    # (5 695 to 8 192 reasoning tokens, then nothing or a « ... » marker); reasoning_effort « none » gives 0 reasoning
    # token on the four providers below (8 calls of 8), the page written whole in 2 to 20 s
    reasoning_off={"_reasoning_off": REASONING_OFF},
    # Same doc, four new projects (the lawnmower game, a 3D race, a kanban, a budget app): with reasoning, two of four
    # stopped « stuck » after the reasoning filled the output budget twice; every step goes without it
    work_reasoning=False,
    # Same doc: the router's own choice moved between providers, and one of them (« makora », the fastest) answered
    # the step after the plan with a marker, 6 calls of 6 (« ```html\n``` », « index.html »), then repeated it until
    # « stuck », four projects of four; these four wrote the real page 24 calls of 24 on the same contexts
    providers=("primeintellect", "deepinfra", "featherless-ai", "nextbit"),
    tool_loop=True,
    autonomy=replace(LOOSE, max_context_chars=60_000, code_tokens=8192, code_patch_tokens=8192),
    code_env=CODE_ENV,
    description=BIRD_35B.description,
    identity={"fr": "Tu es Bird. Pour ce tour, ton modèle est Bird35B. Si on te demande sa base technique, "
                    "il utilise Qwen4-35B-A3B via Hugging Face Inference Providers, sans l’adaptation de Bird Models.",
              "en": "You are Bird. For this turn, your model is Bird35B. If asked about its technical origin, "
                    "it uses Qwen4-35B-A3B via Hugging Face Inference Providers without the Bird Models fine-tuning."},
)

# Explicit hosted choices only. Never in PRIORITY, never enabled with an implicit HF credential.
def _explicit(key, label, env, served, context, description, *, efforts=None, vision=False) -> ModelSpec:
    """The provider renders the chat. The local template is only a length estimate."""
    levels = ("colibri", "hirondelle", "faucon", "chouette", "albatros")
    effort = dict(zip(levels, efforts, strict=True)) if efforts else {}
    return ModelSpec(
        key=key, label=label, served=served, env_base=None, env_model=None,
        env_key=f"BIRD_MODEL_{env}_API_KEY", env_system=f"BIRD_MODEL_{env}_AGENT_SYSTEM",
        route="chat", local=False, context_tokens=context,
        # Shared Bird budget, at most the smallest provider's completion limit.
        max_tokens=16_384, history_tokens=48_000, history_msg_tokens=16_000,
        thinking_off={"reasoning_effort": effort["colibri"]} if effort else {},
        thinking_on={"reasoning_effort": effort["faucon"]} if effort else {},
        effort_key="reasoning_effort" if effort else None, effort=effort,
        vision=vision, image_limits=dict(BIRD_35B.image_limits) if vision else {},
        tool_loop=True, autonomy=LOOSE, code_env=CODE_ENV,
        description={"fr": description[0], "en": description[1]},
        identity={"fr": f"Tu es Bird. Pour ce tour, tu utilises {label}, un modèle externe.",
                  "en": f"You are Bird. This turn uses {label}, an external model."},
    )


GPT_OSS_120B = _explicit(
    "gpt-oss-120b", "GPT-OSS 120B", "GPT_OSS_120B", "openai/gpt-oss-120b:deepinfra", 131_072,
    ("Modèle externe pour le raisonnement et les outils", "External model for reasoning and tools"),
    efforts=("low", "low", "medium", "high", "high"),
)
DEEPSEEK_FLASH = _explicit(
    "deepseek-v41-flash", "DeepSeek V4.1 Flash", "DEEPSEEK_FLASH",
    "deepseek-ai/DeepSeek-V4.1-Flash-1214:cloudflare", 1_048_576,
    ("Modèle externe pour les textes longs et les images", "External model for long documents and images"),
    efforts=("none", "low", "high", "high", "max"), vision=True,
)
DEEPSEEK_PRO = _explicit(
    "deepseek-v4-pro", "DeepSeek V4 Pro", "DEEPSEEK_PRO",
    "deepseek-ai/DeepSeek-V4-Pro-0813:deepinfra", 1_048_576,
    ("Modèle externe pour les analyses approfondies de textes longs",
     "External model for in-depth analysis of long documents"),
    efforts=("none", "low", "high", "high", "max"),
)
QWEN_CODER = _explicit(
    "qwen3-coder", "Qwen3 Coder", "QWEN_CODER", "Qwen/Qwen3-Coder-480B-A35B-Instruct:deepinfra", 262_144,
    ("Modèle externe pour le code et les outils", "External model for coding and tools"),
)
QWEN_VL = _explicit(
    "qwen3-vl", "Qwen3 VL", "QWEN_VL", "Qwen/Qwen3-VL-235B-A22B-Instruct:deepinfra", 262_144,
    ("Modèle externe pour les images et les documents", "External model for images and documents"), vision=True,
)
MIMO_PRO = _explicit(
    "mimo-v26-pro", "MiMo V2.6 Pro", "MIMO_PRO", "XiaomiMiMo/MiMo-V2.6-Pro-RL:deepinfra", 1_048_576,
    ("Modèle externe pour les textes longs et les outils", "External model for long documents and tools"),
)

_EXPLICIT = (GPT_OSS_120B, DEEPSEEK_FLASH, DEEPSEEK_PRO, QWEN_CODER, QWEN_VL, MIMO_PRO)
EXPLICIT_KEYS = frozenset(m.key for m in _EXPLICIT)
EXTERNAL_KEYS = EXPLICIT_KEYS | {BIRD_35B_FACTORY.key}
REGISTRY: dict[str, ModelSpec] = {m.key: m for m in (BIRD_S_4B, BIRD_35B, BIRD_35B_FAST, BIRD_35B_FACTORY, *_EXPLICIT)}

# the order the hosted models are tried in: the first that answers takes the conversation (owner 10/12/2026: the
# priority system chooses the model, people do not)
PRIORITY: tuple[str, ...] = ("bird-35b-fast", "bird-35b", "bird-s-4b", BIRD_35B_FACTORY.key)


def spec(key: str | None) -> ModelSpec:
    """The model of ``key`` (the default for anything unknown), its own energy figures filled."""
    m = REGISTRY.get(str(key or "")) or REGISTRY[DEFAULT]
    if m.energy is None and m.key in _ENERGY:
        m = replace(m, energy=_ENERGY[m.key]())
    return m


def energy_config(m: ModelSpec) -> dict:
    """The harness ``Config`` energy fields from ``m``'s own figures (none: no estimate, « estimation à venir »).
    A turn of one model is never priced with another's figures; the power x time and the calibration of the default
    deployment (BIRD_GPU_WATTS, BIRD_WH_PER_1K_TOKENS) describe the default model's card only."""
    e = (spec(m.key).energy if m.key in REGISTRY else m.energy) or {}
    return {"wh_per_1k_out": e.get("wh_per_1k_out"), "wh_per_1k_in": e.get("wh_per_1k_in"),
            "wh_per_1k_out_range": e.get("wh_per_1k_out_range"), "wh_per_1k_in_range": e.get("wh_per_1k_in_range"),
            "serving_overhead": e.get("serving_overhead"), "energy_model": m.key,
            "gpu_s_per_1k_out": e.get("gpu_s_per_1k_out"), "gpu_s_per_1k_in": e.get("gpu_s_per_1k_in"),
            "gpu_watts": None, "gpu_label": None, "wh_per_1k_tokens": None, "calibration_source": None}  # fmt: skip


def known(key) -> bool:
    return isinstance(key, str) and key in REGISTRY


@dataclass(frozen=True)
class Endpoint:
    base_url: str
    model: str
    api_key: str | None = field(default=None, repr=False)
    route: str = "raw"
    context: int | None = None  # what the engine serves, when the deployment says it


ROUTES = ("raw", "chat", "auto")


def _inference_endpoint(url: str | None) -> bool:
    from urllib.parse import urlsplit

    try:
        parts = urlsplit(url or "")
        return (parts.scheme == "https" and parts.username is None and parts.port in (None, 443)
                and (parts.hostname or "").endswith(".endpoints.huggingface.cloud"))
    except ValueError:
        return False


def endpoint(m: ModelSpec, env: Mapping[str, str]) -> Endpoint | None:
    """The endpoint configured for ``m`` in ``env``, or None (not configured)."""
    def get(k):
        if not k:
            return None
        return (env.get(k) or "").strip() or None

    if m.key in EXTERNAL_KEYS:
        # A provider token must never follow an endpoint, route or served-name override.
        provider = REGISTRY[m.key]
        token = get(provider.env_key)
        if m.key == BIRD_35B_FACTORY.key:
            token = token or get("HF_TOKEN") or get("HF")
        return Endpoint(FACTORY_BASE_URL, provider.served, token, "chat", provider.context_tokens) if token else None
    base = get(m.env_base)
    if not base:
        return None
    route = (get(m.env_route) or "").lower() if m.env_route else ""
    ctx = get(m.env_context) if m.env_context else None
    context = int(ctx) if ctx and ctx.isdigit() and int(ctx) >= 1024 else None
    # Chat, Atelier's relay and its context probe must authenticate identically.
    # A model's own key always wins. Only two HF inference endpoints share the default key.
    key = get(m.env_key)
    if not key and _inference_endpoint(base) and _inference_endpoint(get("BIRD_BASE_URL")):
        key = get("BIRD_API_KEY")
    return Endpoint(base, get(m.env_model) or m.served, key, route if route in ROUTES else m.route, context)


# what one request needs besides the system message, the history and the answer: this turn's own message, the note
# and the facts of the dropped turns (history.SUMMARY_CAP + FACTS_CAP ≈ 3 200 characters), the date line
FIT_MARGIN = 2048
FIT_FLOOR = 1024  # a context too small for the rest: still the newest exchange (the client shortens the answer)


def fit_history(m: ModelSpec, served: int | None, system_tokens: int, margin: int = FIT_MARGIN) -> tuple[int, int]:
    """(history tokens, one message's cap) that hold in the context the engine really serves: ``min(m.history_tokens,
    served − system − m.max_tokens − margin)``. ``system_tokens``: the system message with its tool catalogue,
    measured on the rendered prompt (``models_web.system_tokens``). No served context said: the profile's own."""
    if not served:
        return m.history_tokens, m.history_msg_tokens
    room = int(served) - int(system_tokens) - m.max_tokens - int(margin)
    hist = max(FIT_FLOOR, min(m.history_tokens, room))
    return hist, max(FIT_FLOOR // 2, min(m.history_msg_tokens, hist // 2))


def template_of(m: ModelSpec):
    """The prompt renderer of ``m``'s own chat template (a TemplateTokenizer), or None (the default ChatML one)."""
    if not m.template:
        return None
    from pathlib import Path

    from birds.harness.template import TemplateTokenizer

    return TemplateTokenizer(Path(__file__).with_name(m.template).read_text(encoding="utf-8"))


def close_reasoning(tok, think: str) -> str:
    """What follows a rendered thinking prompt to close the reasoning ``think`` (kept, possibly empty) in the shape
    the model's template gives a finished one: Bird S 4B « think\\n</think>\\n\\n », Bird 35B « think</think> »."""
    close = getattr(tok, "think_close", None) or BIRD_S_4B.think_close
    think = think or ""
    if close == BIRD_S_4B.think_close:
        return (think + "\n" if think else "") + "</think>\n\n"  # byte for byte what the harness always wrote
    return think.strip() + close


# ---------------------------------------------------------------- the prompt renderer, per model


class Rendered(str):
    """A rendered prompt (the text the raw route sends) that also carries what the chat route sends instead: the
    messages, the tools, the turn's images and the template's keyword arguments.

    Extending it keeps that payload in the two cases where the chat route can say the same thing (11/12/2026: every
    step went ``prompt + opener``, a plain ``str``, so a model set to the chat route still answered on the raw one,
    where a llama.cpp server does not print « </think> » and the whole answer was filed as reasoning):

    - ``prompt + ""``: the same prompt;
    - ``prompt + "<thought></think>"`` (the harness closed the reasoning, budget forcing): the same messages with
      the reasoning switched off, so the server answers from its first character.

    Any other extension (a reasoning opener, an answer to continue from its last word) is a plain ``str`` again: it
    can only go the raw route."""

    chat: dict | None = None
    # Local framing only. A template ending in <think> expects the answer boundary even
    # when the provider never exposes reasoning. A forced close below starts a fresh,
    # already-closed Rendered, with no extra field on the wire.
    expects_think_close = False

    def __add__(self, other):
        text = str.__add__(self, other)
        if self.chat is None or not isinstance(other, str):
            return text
        if other == "":
            return self
        if not other.rstrip().endswith("</think>"):
            return text
        kwargs = dict(self.chat.get("kwargs") or {})
        if "enable_thinking" in kwargs:
            kwargs["enable_thinking"] = False
        if "reasoning_effort" in kwargs:
            kwargs["reasoning_effort"] = "off"
        kwargs.pop("preserve_thinking", None)
        out = Rendered(text)
        out.chat = {**self.chat, "kwargs": kwargs}
        return out


class ModelTemplate:
    """The tokenizer the agent renders prompts with, for one model: its own chat template (``own``; the default
    ChatML one otherwise), its thinking kwargs and the effort of the run's Mode Réflexion level, its identity in the
    system message, the turn's images for the chat route. ``with_level`` / ``with_images`` / ``bound`` return a copy
    for one run: nothing is shared between two turns.

    ``bound(llm)``: when the turn moved to the fallback model (``TurnClient``), prompts are rendered for the model
    really reached, with ``inner`` (the default template) and no kwarg, identity or image of the chosen one."""

    is_template_only = True

    def __init__(self, inner, model: ModelSpec, level: str | None = None, *, own=None, images=None, llm=None,
                 lean: bool = False):  # fmt: skip
        self.inner, self.model, self.level = inner, model, level
        self.own = own if own is not None else inner
        self.images, self.llm, self.lean = list(images or []), llm, lean

    def _copy(self, **kw) -> ModelTemplate:
        d = {"level": self.level, "own": self.own, "images": self.images, "llm": self.llm, "lean": self.lean, **kw}
        return ModelTemplate(self.inner, self.model, d.pop("level"), **d)

    def with_lean(self) -> ModelTemplate:
        """The « lean » arm of a code turn (birds/harness/codearms.py): short tool descriptions, the identity and the
        code environment before the date line (a prefix that does not move from one day to the next)."""
        return self._copy(lean=True)

    def with_level(self, level: str | None) -> ModelTemplate:
        return self._copy(level=level)

    def without_code_env(self) -> ModelTemplate:
        """A tool-free greeting still has the model's normal identity and reasoning configuration."""
        view = self._copy()
        view.model = replace(self.model, code_env=None)
        return view

    def with_images(self, images) -> ModelTemplate:
        """The turn's images (data URLs, already sized by ``vision.prepare``), for a model that reads them."""
        return self._copy(images=list(images or []) if self.model.vision else [])

    def bound(self, llm) -> ModelTemplate:
        return self._copy(llm=llm)

    @property
    def fallen_back(self) -> bool:
        m = spec_of(self.llm) if self.llm is not None else None
        switched = getattr(self.llm, "switched", None)
        return bool(switched) or (m is not None and m.key != self.model.key)

    @property
    def think_close(self) -> str:
        return BIRD_S_4B.think_close if self.fallen_back else self.model.think_close

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return getattr(self.inner, name)

    def apply_chat_template(self, messages, tools=None, enable_thinking=False, **kw):
        if self.fallen_back or not self.model.vision:  # the pictures of tool results: only for a model that sees
            from birds.harness.toolresult import without_images

            messages = without_images(messages)
        if self.fallen_back:
            return self.inner.apply_chat_template(messages, tools=tools, enable_thinking=bool(enable_thinking), **kw)
        extra = self.model.template_kwargs(bool(enable_thinking), self.level)
        extra.pop("enable_thinking", None)
        messages = with_identity(messages, self.model, lean=self.lean)
        if self.lean and tools:
            from birds.harness import codearms

            tools = codearms.short_tools(tools)
        text = self.own.apply_chat_template(messages, tools=tools, enable_thinking=bool(enable_thinking),
                                            **{**kw, **extra})
        if not isinstance(text, str) or not kw.get("add_generation_prompt"):
            return text
        out = Rendered(text)
        out.expects_think_close = bool(enable_thinking)
        out.chat = {"messages": messages, "tools": list(tools or []), "images": list(self.images),
                    "kwargs": self.model.template_kwargs(bool(enable_thinking), self.level)}
        return out


PERSONA_OPENING = ("Tu es Bird, l'assistant de travail conçu", "You are Bird, the work assistant built")


def with_identity(messages, m: ModelSpec, lean: bool = False) -> list:
    """``messages`` with ``m``'s identity sentence at the end of the first system message (one added when there is
    none). French unless the system message is English (« You are Bird »). Never twice. ``lean``: before the date
    line that ends it (backends.date_line), so everything above the date stays the same from one day to the next."""
    if not m.identity:
        return messages
    msgs = list(messages)
    first = next((i for i, x in enumerate(msgs) if x.get("role") == "system"), None)
    text = str(msgs[first].get("content") or "") if first is not None else ""
    lang = "en" if text.lstrip().startswith("You ") else "fr"
    line = m.identity[lang]
    if m.code_env and text.lstrip().startswith(PERSONA_OPENING):
        line += "\n\n" + m.code_env[lang]  # the main answer: the persona's own system message
    if line in text:
        return msgs
    if first is None:
        return [{"role": "system", "content": line}, *msgs]
    head, sep, date = text.rstrip().rpartition("\n\n")
    if lean and sep and date.startswith(("Date du jour :", "Today:")):
        msgs[first] = {**msgs[first], "content": head.rstrip() + "\n\n" + line + "\n\n" + date}
        return msgs
    msgs[first] = {**msgs[first], "content": (text.rstrip() + "\n\n" + line) if text.strip() else line}
    return msgs


def tokenizer_for(tok, m: ModelSpec, own=None):
    """``tok`` unchanged for a model whose template takes only enable_thinking and that has no template, identity
    or vision of its own (the 4B: byte-identical prompts). ``own``: the model's own renderer (``template_of``)."""
    plain = dict(m.thinking_on) == {"enable_thinking": True} and dict(m.thinking_off) == {"enable_thinking": False}
    if plain and not m.effort_key and own is None and not m.identity and not m.vision:
        return tok
    return ModelTemplate(tok, m, own=own)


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

    def __init__(self, primary, fallback, primary_key: str, fallback_key: str, on_switch=None, *, recover=None):
        self._p, self._f, self._on_switch = primary, fallback, on_switch
        self._keys = (primary_key, fallback_key)
        self._recover = recover
        self._lock = threading.Lock()
        self.switched: str | None = None
        self.switched_paused = False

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

    def _switch(self, error, deadline) -> bool:
        with self._lock:
            if self.switched:
                return self._recover is None  # a concurrent failure has not passed the paid retry guard
            if self._recover:
                # The hosted policy rechecks live authorisation only on an actual outage.
                selected = self._recover(error, deadline)
                if selected is None:
                    return False
                other, self._f = selected
                self._keys = (self._keys[0], other)
            if self._f is None:
                return False
            self.switched_paused = error.paused
            self.switched = error.kind
        if self._on_switch:
            try:
                self._on_switch(error.kind)
            except Exception:  # noqa: BLE001 - a notice must never break the turn
                pass
        return True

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
            # a picture refused on the chat route (« The qwen4 tokenizer mode requires native chat encoding », live
            # 10/12/2026) is the endpoint's limit, not the request's: the model that reads pictures takes over
            moved = e.kind in FALLBACK_KINDS or (method == "chat" and e.kind == "bad_request")
            if client is self._f or shown["n"] or not moved:
                raise
            deadline, cancel = kw.get("deadline"), kw.get("cancel")
            if cancel is not None and cancel.is_set() or deadline is not None and deadline <= time.monotonic():
                raise
            if not self._switch(e, deadline):
                raise
            if cancel is not None and cancel.is_set() or deadline is not None and deadline <= time.monotonic():
                raise
            kw["on_token"] = user_token
            if client is not self._f and kw.get("extra"):  # a different model needs its own sampling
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


def sampling_of(llm, thinking: bool, task: str = "") -> dict:
    """The body fields of a main-answer generation for the model ``llm`` reaches now ({} for the 4B); ``task``:
    ModelSpec.sampling_for."""
    m = spec_of(llm)
    return m.sampling_for(thinking, task) if m is not None else {}


def work_reasoning(llm) -> bool:
    """The steps of a work loop reason with the model ``llm`` reaches now (ModelSpec.work_reasoning)."""
    m = spec_of(llm)
    return m.work_reasoning if m is not None else True


def reasoning_off_of(llm) -> dict:
    """The body fields that switch the reasoning off on the route ``llm`` reaches now (ModelSpec.reasoning_off),
    only on the chat route: the raw route renders the template itself, its own switch is enough there."""
    m = spec_of(llm)
    route = getattr(llm, "route", None) or getattr(getattr(llm, "current", None), "route", None) or "chat"
    if m is None or not m.reasoning_off or route == "raw":
        return {}
    return dict(m.reasoning_off)  # never a deep copy: a WireSwitch is recognised by identity


def label_of(llm) -> str:
    """The product name of the model ``llm`` reaches now (the brand guard's identity line names it)."""
    m = spec_of(llm)
    return m.label if m is not None else BIRD_S_4B.label


# ---------------------------------------------------------------- availability


class Status:
    """« ready » | « waking » | « down » of one endpoint, from its GET /v1/models, cached ``ttl`` seconds and read
    in the background (the page's health call never waits more than ``wait`` seconds)."""

    WAKING_TTL_S = 8.0  # keep the startup indicator in sync with the single-model health check

    def __init__(self, llm, ttl: float = 60.0, wait: float = 1.5, clock=time.monotonic):
        self.llm, self.ttl, self.wait, self.clock = llm, ttl, wait, clock
        self.value: str | None = None
        self.at = -1e18
        self.since: float | None = None  # when the current start was first seen (Unix s), for the page's waiting bar
        self._running = False
        self._observations = 0
        self._paused = False
        self._lock = threading.Lock()

    @property
    def paused(self) -> bool:
        """Only fresh, explicit evidence. Reading this flag never starts a probe."""
        with self._lock:
            return self._paused and self.value == "down" and self.clock() - self.at < self.ttl

    def get(self) -> str:
        with self._lock:
            ttl = min(self.ttl, self.WAKING_TTL_S) if self.value == "waking" else self.ttl
            start = self.clock() - self.at >= ttl and not self._running
            if start:
                self._running = True
                observations = self._observations
        if start:
            done = threading.Event()

            def run():
                asked = time.time()
                try:
                    v = getattr(self.llm, "health_status", self.llm.status)()
                except Exception:  # noqa: BLE001
                    v = "down"
                with self._lock:
                    if observations == self._observations:  # no more recent evidence from a live turn
                        self._keep(v if v in ("ready", "waking", "down", "paused") else "down", asked)
                    self._running = False
                done.set()

            threading.Thread(target=run, name="bird-model-status", daemon=True).start()
            done.wait(self.wait)
        return self.value or "waking"

    def note(self, value: str) -> None:
        """A live turn's own evidence (an endpoint that just failed is down until the next read)."""
        with self._lock:
            self._observations += 1
            self._keep(value)

    def _keep(self, value: str, seen_at: float | None = None) -> None:
        if value == "waking" and self.value != "waking":
            self.since = time.time() if seen_at is None else seen_at
        elif value != "waking":
            self.since = None
        self._paused = value == "paused"
        self.value, self.at = "down" if self._paused else value, self.clock()


REASONS = {
    # switched off by the owner in the console (birds/web/model_switch.py): a calm word, never « en panne »
    "disabled": {"fr": "En réserve", "en": "On standby"},
    "not_configured": {"fr": "Bientôt disponible", "en": "Coming soon"},
    "down": {"fr": "Momentanément indisponible", "en": "Temporarily unavailable"},
    "online_only": {"fr": "En ligne uniquement", "en": "Online only"},
    "not_installed": {"fr": "Non installé sur cet ordinateur", "en": "Not installed on this computer"},
}


def public(m: ModelSpec, *, available: bool, reason: str | None, default: bool,
           context: int | None = None) -> dict:  # fmt: skip
    """What the page's selector gets for one model: never an endpoint, a served name or a key. ``context``: what the
    deployment's engine serves, when it is said (``BIRD_MODEL_35B_CONTEXT``); else the model's own window."""
    return {"id": m.key, "label": m.label, "description": dict(m.description), "available": bool(available),
            "reason": reason, "reason_text": reason_text(m, reason),
            "local": m.local, "default": default, "capabilities": capabilities(m, context),
            "energy": energy_public(m)}  # fmt: skip


def reason_text(m: ModelSpec, reason: str | None) -> dict | None:
    """The selector's reason, FR/EN. A model Bird local can install says the memory it needs, honestly."""
    if reason == "not_installed":
        gb = capabilities(m)["local_memory_gb"]
        if gb:
            return {"fr": f"À installer : {gb} Go de mémoire ou plus", "en": f"To install: {gb} GB of memory or more"}
    return dict(REASONS[reason]) if reason in REASONS else None


def capabilities(m: ModelSpec, context: int | None = None) -> dict:
    """The selector's hints and the composer's switches (model-picker-data.js): how the model reads images
    (« native »: it sees them; « read »: they are transcribed for it, the only way Bird S 4B reads them), whether it
    reasons (Mode Réflexion) and with an effort per level, tools, the context it is served with, and for Bird local
    the memory its file needs."""
    q = (m.local_files or {}).get("quants", {}).get((m.local_files or {}).get("default", ""), {})
    # the model's own effort per Mode Réflexion level (Bird 35B: off · low · high · xhigh), shown in the bird menu
    levels = {"colibri": "off", **dict(m.effort)} if m.effort_key else None
    # the context said is the one the engine serves: a model whose deployment says it (env_context) and did not
    # shows none, never its trained window (« Contexte 1 M » while the engine runs -c 32768)
    ctx = min(context, m.context_tokens) if context else (None if m.env_context else m.context_tokens)
    # A text-only external profile has no OCR route. Never send its images to a different provider.
    images = "native" if m.vision else None if m.key in EXPLICIT_KEYS else "read"
    return {"images": images, "thinking": bool(m.thinking_on), "effort": bool(m.effort_key),
            "effort_levels": levels, "tools": True, "context_tokens": int(ctx) if ctx else None,
            "max_output_tokens": m.max_tokens, "local_memory_gb": q.get("min_memory_gb")}  # fmt: skip


def energy_public(m: ModelSpec) -> dict:
    m = spec(m.key) if m.key in REGISTRY else m
    if not m.energy:
        return {"status": "pending", "active_params_b": m.active_params_b}
    return {"status": "estimated", "active_params_b": m.active_params_b,
            **{k: (list(v) if isinstance(v, tuple) else v) for k, v in m.energy.items()}}  # fmt: skip
