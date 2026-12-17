"""Deployment configuration and the per-run context handed to every tool."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from birds.tools import PRODUCT_TOOL_NAMES


def python_on(cfg) -> bool:
    """run_python can run: on the remote runner (Bird Runner), or locally when the operator allowed it."""
    return bool(getattr(cfg, "allow_python", False) or getattr(cfg, "runner_lease", None)
                or (getattr(cfg, "runner_url", None) and getattr(cfg, "runner_token", None)))  # fmt: skip


@dataclass(frozen=True)
class RunnerLease:
    """Request-scoped capability. Merely offering tools must not wake a machine."""

    session: str = field(repr=False)
    acquire: Callable[[], Any] = field(repr=False)
    runner_kind: str | None = None
    # Told when a call to the leased machine got no answer: the next ``acquire`` checks it again (once) instead of
    # handing the same dead address for the rest of the request. Never replays the failed call.
    doubt: Callable[[], None] | None = field(default=None, repr=False, compare=False)


@dataclass
class Config:
    workspace: Path
    allowed_tools: tuple[str, ...] = tuple(PRODUCT_TOOL_NAMES)  # per-deployment allowlist
    allow_python: bool = False  # run_python is NOT a sandbox: enable only inside a disposable container
    # Bird Runner (deploy/runner): a separate, disposable machine that runs run_python's code. With both set the
    # tool is offered and nothing runs on the application's own machine (birds/harness/runner.py).
    runner_url: str | None = None
    runner_token: str | None = field(default=None, repr=False)
    # bytes of one file a run wrote that the front end can hand to the person (the web's inline limit); a larger
    # one is not brought back and the model is told so. 0: the harness's own ceiling only (actions.RUNNER_BACK_BYTES)
    runner_file_bytes: int = 0
    # « ask before each execution »: True shows the confirmation card before a run in Bird Runner (the person's
    # preference in the chat, else the deployment's BIRD_RUNNER_ASK); None: not decided for this turn (no card)
    runner_ask: bool | None = None
    # Bird Browser (deploy/browser): a guarded Chromium that read_page asks for a page plain fetching cannot read
    # (JavaScript, a cookie banner, a 403/429). Both unset: read_page as before (birds/harness/browser.py)
    browser_url: str | None = None
    browser_token: str | None = field(default=None, repr=False)
    browser_arg: bool = False  # read_page's « render » offered to the model (models.Autonomy.browser_arg)
    cache_salt: str | None = None  # vLLM prefix-cache isolation, one value per conversation (backends.cache_salt)
    route_tools: bool = True  # hide web tools for a plain "make me a file" request (agent.route)
    task_plan: bool = True  # checklist of the deliverables asked, checked before the final answer (plan.py)
    redo_web: bool = False  # « Refaire autrement · Avec recherche web » (redo.py): this run's checklist holds a search
    # loop limits
    max_steps: int = 10  # model generations per run (6 until 06/12/2026: checks and searches ran out of steps)
    max_calls_per_step: int = 3
    max_result_chars: int = 6000  # per tool result
    max_context_chars: int = 24000  # all tool results of a run together
    # Bird Documents API: {file name: "3-5,9"}, the page window read_file returns for that file (None: whole files)
    read_pages: dict | None = None
    max_tokens: int = 1024  # per generation
    # the model's context in tokens when the engine has not said it (models.ModelSpec.context_tokens; 0: unknown).
    # The older steps' reasoning gives way before a generation near it (agent.trim_reasoning)
    context_tokens: int = 0
    think_chars: int = 12000  # reasoning longer than this with no answer yet is cut; the step is redone without it
    timeout_s: float = 180.0  # wall clock for the whole run
    # Bird local (capacity.py): the Mode Réflexion levels the model server can hold; None: all of them
    reflexion_levels: tuple[str, ...] | None = None
    # a canvas edit that needs several steps: « Auto » reasons at least at this level (canvas_web.reasoning_floor)
    reflexion_floor: str | None = None
    # the model's sampling profile for every generation of this run (models.ModelSpec.sampling_for): « code » on a
    # canvas code turn (turn.derive_agent); '' the mode's own (plain / thinking)
    sampling_task: str = ""
    # Per-model autonomy (birds/harness/models.py, docs/MODELS.md): the defaults are Bird S 4B's, the values the
    # harness always used; Bird 35B's profile loosens them, one switch per behaviour
    router: str | None = None  # None: BIRD_ROUTER, else « auto »; « model »: the model's decision wins (router.py)
    router_budget_s: float | None = None  # None: router.BUDGET_S
    parser_nets: bool = True  # the router's parser nets (file job, list of places, substituted arguments)
    prefill_chart: bool = True  # the harness draws the chart from the figures the user typed (agent.run)
    scaffold: bool = True  # Faucon and above open the reasoning on a fixed method (reflexion.SCAFFOLD)
    think_scale: float = 1.0  # Mode Réflexion's reasoning budget x this
    code_tokens: int = 3200  # the code canvas: answer budget of a new page (models.Autonomy)
    code_patch_tokens: int = 6000  # … and of a page rewritten
    free_code: bool = False  # the model may write a page entirely its own (codekit « none »: no kit, no template)
    # Bird works in a loop on a code project (birds/canvas/work.py): read, change, run, fix, run again (models.Autonomy)
    work_loop: bool = False
    # « l'agent a la main » (agentfirst.py): one agent loop per chat turn, the model decides; no rule routing before it
    agent_first: bool = False
    compact_office: bool = False  # restrict agent-first's auxiliary tools to local native edits
    work: Any = None  # the running work loop's policy (work.WorkPolicy), set on its own agent only; None everywhere else
    runner_out_chars: int = 4000  # the runner's stdout passed back to the model (its end)
    runner_err_chars: int = 1500  # its stderr after a failure
    runner_files: int = 8  # files sent to one run, and files of one run brought back
    runner_wall_s: float = 0.0  # seconds a run may take on Bird Runner (0: python_wall_s); the model's profile
    py_state: bool = False  # run_python keeps Python state between calls, birds/harness/pystate.py
    py_prompt: bool = False  # the 35B's run_python description, birds/harness/pytool.py
    repeat_ladder: bool = False  # run_python / run_command repeats escalate 3/5/8/12, birds/harness/repeats.py
    max_side_effects: int = 5  # draft_email / make_* / run_python calls per run
    # commands of the console (run_command) that do not count against max_side_effects: working there is a chain of
    # small steps (look, act, check); past this number each command counts like any other action
    max_console_commands: int = 12
    # after a page that looked like it gave orders: False asks only for a draft addressed to someone the user never
    # named (guard.needs_approval); True asks before every deck, document, sheet and draft (the stricter old rule)
    confirm_deliverables: bool = False
    # network
    # web_search backend, first configured wins: SearXNG, Brave, Tavily, then the no-key default (tools/search.py)
    searxng_url: str | None = None  # operator-configured, so not subject to the egress policy
    searxng_urls: tuple[str, ...] = ()  # more instances (BIRD_SEARXNG_URL_2, _3): a hedged pool (tools/search.py)
    searxng_key: str | None = field(default=None, repr=False)  # the gate's key (deploy/searxng-gate), never logged
    brave_api_key: str | None = field(default=None, repr=False)
    tavily_api_key: str | None = field(default=None, repr=False)
    # Bird local with no engine of its own: the web search of Bird's hosted chat, through its search-only relay
    search_relay_url: str | None = None
    search_relay_token: str | None = field(default=None, repr=False)  # the installation's token (closed beta)
    search_default: str = "wikipedia"  # "wikipedia" (no key, always available) or "none" (web_search hidden)
    search_contact: str | None = None  # contact put in the User-Agent sent to Wikipedia (URL or e-mail)
    http_timeout: float = 15.0
    max_bytes: int = 2_000_000
    max_redirects: int = 4
    allowed_ports: tuple[int, ...] = (80, 443)
    allow_domains: tuple[str, ...] = ()  # when set, only these domains (and their subdomains)
    deny_domains: tuple[str, ...] = ()
    pin_dns: bool = True  # connect to the IP we validated (set False only behind an egress proxy that filters itself)
    # files and code
    max_file_bytes: int = 10_000_000
    # Paths of original uploads checked by the transport. Keep generated and local files under max_file_bytes.
    upload_paths: frozenset[Path] = field(default_factory=frozenset, repr=False)
    python_wall_s: float = 10.0
    python_cpu_s: int = 5
    # energy
    measure_gpu: bool = (
        False  # sample nvidia-smi around generation (only meaningful when the model runs on this machine)
    )
    wh_per_1k_tokens: float | None = None  # explicit calibration; reported as "estimated"
    calibration_source: str | None = None
    # estimate when nothing is measured or calibrated: "tokens" (Wh per 1 000 input / output tokens, off while both
    # values are None), "power_time" (rated power x generation time, an upper bound, opt-in) or "off"
    energy_method: str = "tokens"
    wh_per_1k_out: float | None = None  # birds.web.settings.WH_PER_1K_OUT for Bird S 4B on an L4
    wh_per_1k_in: float | None = None
    wh_per_1k_out_range: tuple | None = None  # (low, high), shown with the estimate
    wh_per_1k_in_range: tuple | None = None
    cached_input_share: float = 0.0  # prefix-cached prompt tokens skip prefill
    serving_overhead: float | None = None  # already inside wh_per_1k_*: whole service / GPU alone
    energy_model: str | None = None  # whose figures wh_per_1k_* are (birds/harness/models.py key), in the basis
    # GPU-busy seconds per 1 000 output / input tokens measured on the model's server (network excluded), or None:
    # the turn's share of the card's time, shown instead of the HTTP stream's time (which counts the network)
    gpu_s_per_1k_out: float | None = None
    gpu_s_per_1k_in: float | None = None
    # power x time estimate for a remote GPU we cannot read (None: off). Reported as "estimated", upper bound.
    gpu_watts: float | None = None
    gpu_label: str | None = None  # e.g. "NVIDIA L4, 72 W TDP"
    pue: float = 1.0  # 1.0 = GPU only
    audit_file: str | None = "bird_audit.jsonl"  # None: audit lines go to stdout (serverless logs)
    # rich results (places, company register, ECB rates): BIRD_GEO=off withdraws the three tools
    widgets: bool = True
    geo_user_agent: str = "BirdHarness/0.1 (+geo)"  # generic: never a person's name or e-mail
    nominatim_url: str = "https://nominatim.openstreetmap.org/search"
    photon_url: str = "https://photon.komoot.io/api"
    ban_url: str = "https://data.geopf.fr/geocodage/search"
    company_url: str = "https://recherche-entreprises.api.gouv.fr/search"
    fx_url: str = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml"
    met_url: str = "https://api.met.no/weatherapi/locationforecast/2.0/compact"
    # places of a kind around a town (« pizzerias à Boulogne »): OSM tags (cuisine=pizza, shop=bakery…) through the
    # Overpass API, which Nominatim's name search cannot read; "" switches it off (Nominatim only, as before)
    overpass_url: str = "https://overpass-api.de/api/interpreter"
    # MET Norway's terms: identify the application and a contact site (never a person's name or e-mail)
    met_user_agent: str = "BirdHarness/0.1 (+https://www.askbird.io)"
    geo_cache_dir: str | None = None  # optional disk cache (file names are hashes, never the query)
    # markets (birds/harness/tools/opendata/finance.py): shares and indices need a licensed feed with display rights
    twelvedata_api_key: str | None = field(default=None, repr=False)  # BIRD_TWELVEDATA_API_KEY
    coingecko_api_key: str | None = field(default=None, repr=False)  # BIRD_COINGECKO_API_KEY (optional Demo key)
    runner_lease: RunnerLease | None = field(default=None, repr=False, compare=False)
    # A hosted plan may provide an isolated preview without changing the other tools' execution policy.
    preview_lease: RunnerLease | None = field(default=None, repr=False, compare=False)
    # Set by the server alongside the endpoint. A bare URL carries no proof of the route.
    runner_kind: str | None = None


# The Bird Documents API's profile (birds/web/api_docs.py): read_file only (plus the vision reading and the data hook
# the web backend runs before the model), and more room per result and per run so a page window of a long document
# fits whole. Measured offline with scripts/doc_bench.py (docs/measures/api-documents.md); to be confirmed live.
DOCUMENTS_PROFILE = {"allowed_tools": ("read_file",), "max_result_chars": 12000, "max_context_chars": 32000}


@dataclass
class Context:
    """What a tool may touch: the workspace, the config, an HTTP client, and the run's collected outputs."""

    config: Config
    http: Any  # httpx.Client
    search: Any = None  # search backend with .search(query, n) -> [{"title", "url", "snippet"}]
    sources: list[str] = field(default_factory=list)  # URLs actually read
    want_sources: bool = False  # the « card » module chose source cards: the pages read are shown as cards
    found: list[str] = field(default_factory=list)  # URLs the search backend returned (trusted for read_page)
    drafts: list[dict] = field(default_factory=list)  # email drafts for the UI (never sent)
    # the email draft still shown from an earlier turn ({to, subject, body, version}: history.active_draft), and
    # whether this message changes it (the router's « edit » of that draft, or the parsers' guess when it is off)
    active_draft: dict | None = None
    draft_edit: bool = False
    # what decided it: "router" (the router's own edit | new | none) or "hint" (the parsers' guess, router off), and
    # whether the reminder to make the next version was sent (a draft_email after it is that next version)
    draft_said_by: str = ""
    draft_edit_nudged: bool = False
    # agent-first (agentfirst.py): the model's own ``revise`` on its draft_email call (True: the draft shown's next
    # version, False: a new mail); None when it did not say (the rules above then decide)
    draft_revise: bool | None = None
    user_name: str = ""  # the first name the person gave in « Votre ton » (personal.clean_name): a mail's signature
    files: list[str] = field(default_factory=list)  # generated files
    generated_pictures: list[str] = field(default_factory=list)  # successfully delivered Bird Image filenames
    bytes_fetched: int = 0
    step_info: dict | None = None  # set by a tool for the UI (e.g. which search backend answered); moved to the step
    # set by the agent around one tool call, or None: ``progress({"stream": "stdout", "text": "…"})`` tells the UI what
    # a long-running tool does before it returns (a program printing on Bird Runner); never part of the result
    progress: Any = None
    lang: str = "fr"  # language of the conversation (search backends that care, e.g. Wikipedia)
    request: str = ""  # the user's own words for this run (make_slides checks that their figures made it in)
    message: str = ""  # the whole user message (own words + attachment notes + image transcriptions)
    said: str = ""  # every user message of the conversation (draft_email: an address is kept only if written here)
    prior: str = ""  # the previous answer's text and chart memo (make_chart credits figures found there to it)
    used: list[str] = field(default_factory=list)  # tools that succeeded in this run, in order (make_chart's source)
    # what web_search / read_page / read_file returned, as [kind, text] with kind "web" or "file": a chart's numbers
    # are credited to the web or a file only if they appear there (make_chart's source)
    fetched: list[list[str]] = field(default_factory=list)
    charts: list[dict] = field(default_factory=list)  # chart specs shown in the chat (make_chart)
    prev_chart: dict | None = None  # the chart of the previous answer, that edit_chart changes (chartedit.py)
    # Bird's drawings (birds/harness/tools/draw.py): the drawing of the previous answer (its scene, version and earlier
    # versions, as the app sends them back) and the composer's model ({llm, tok, structured}; None: the rules)
    prev_drawing: dict | None = None
    prev_diagram: dict | None = None  # Bird's diagrams (tools/diagram.py): the previous answer's diagram, read again
    drawer: Any = None
    drawer_of: Any = None  # find_demarche called natively: a callable that resolves the same model when the tool runs
    edit_of: dict | None = None  # the chart a retype or a row edit redraws (followup.py): its next version
    images: list[dict] = field(default_factory=list)  # web image candidates {src, page, title, alt, origin}
    attached: bool = False  # the request comes with a document or an image (find_places: the user's words only)
    geo_calls: int = 0  # upstream geocoder requests of this run (cap: geo.MAX_LOOKUPS_PER_RUN)
    empty_searches: int = 0  # web_search calls of this run that found nothing or failed (2: stop searching)
    ladder: bool = False  # the harness is running its retry ladder (persist.py): its searches have their own cap
    ladder_searches: int = 0  # web searches of the ladder this run (persist.LADDER_SEARCHES)
    place_calls: int = 0  # successful find_places calls of this run
    widgets: list[dict] = field(default_factory=list)  # cards the harness computed itself, no tool (world clock)
    places: list[dict] = field(default_factory=list)  # places find_places showed in this run (maps in office files)
    # the subject sheet of a deck or a document about something real (birds/harness/grounding.py): make_slides and
    # make_document check their claims against it and list its sources
    grounding: Any = None
    last_query: str = ""  # the latest web_search query: read_page keeps the passages that match it (never logged)
    # canonical URL of a search result -> the query that found it: read_page ranks that page's passages with it,
    # not with a later, unrelated search of the same run (never logged)
    query_of: dict[str, str] = field(default_factory=dict)
    pages: list[dict] = field(default_factory=list)  # pages read_page read: {url, title, date, site} (source cards)
    # pictures a tool adds to what the model reads (data URLs: look_at_site's screenshot), taken into the model's next
    # generations by the agent when the model reads pictures (``vision``: models.ModelSpec.vision)
    seen: list[str] = field(default_factory=list)
    vision: bool = False
    # web_search is allowed for this agent and configured (None: unknown, a tool called outside the agent): an empty
    # entity lookup then words its result for the harness's own web search, else for a calm « no web » sentence
    web_ok: bool | None = None
    # the person Bird searched the web for itself after an empty lookup (birds/harness/person.py): the answer's final
    # check takes out a phone number, a street address or an email the user did not write
    person_web: str = ""
    # a misspelt famous name the entity card resolved (birds/harness/spelling.py): {"from": "george brassen", "to":
    # "Georges Brassens"}; a web search the model runs later this turn tries the corrected form too
    spelling: dict | None = None
    # how the last entity lookup's spelling fix was found: « variant » (a final « s » added or taken away, no word from
    # Wikipedia), else '' (entity._spelled)
    respelt_by: str = ""

    @property
    def workspace(self) -> Path:
        return Path(self.config.workspace)
