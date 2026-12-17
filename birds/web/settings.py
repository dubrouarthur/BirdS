"""Deployment settings, read once from environment variables (Vercel) or built by scripts/serve.py."""

from __future__ import annotations

import hashlib
import os
import re
import secrets
from collections.abc import Mapping
from dataclasses import dataclass, field

DEFAULT_ENDPOINT_HOSTS = ("endpoints.huggingface.cloud",)  # i.e. *.endpoints.huggingface.cloud

# Energy per answer, default method "tokens": Wh = input/1000 x WH_PER_1K_IN + output/1000 x WH_PER_1K_OUT.
# Bird S 4B (dense, bf16) served by vLLM on one NVIDIA L4 (72 W TDP, 300 GB/s). The values are central estimates at
# the FULL serving boundary (GPU x SERVING_OVERHEAD), the boundary of the 0.24 Wh reference below.
# Derivation (GPU only first, then x 1.64):
# - output tokens (decode, memory-bound): each step reads the ~8 GB of weights once for the whole batch. Alone on the
#   card ~25 tok/s at 60-72 W = 2.4-2.9 J/token (the upper bound); at concurrency 8-16 ~250-400 tok/s at ~70 W =
#   0.18-0.28 J/token; at concurrency 64 ~0.076 J/token. Central: 0.2 J/token. Cross-checks: Llama 3.1 8B under
#   vLLM, measured 0.057 J per output token on H100 (ML.ENERGY Benchmark, https://arxiv.org/html/2505.06371v2,
#   App. B.3 Table 4), about half for 4B; batching cuts J/token 3-5x (https://arxiv.org/html/2601.22076v2);
#   L4/A10 throughput under vLLM: https://www.truefoundry.com/blog/vllm-benchmark
# - input tokens (prefill, compute-bound): 8 GFLOP/token at ~50 TFLOPS effective = ~6 000 tok/s at 72 W =
#   0.012 J/token (ML.ENERGY measured 0.017 J per input token for 8B, so ~0.0085 J for 4B).
# - serving boundary, the same as Bird 35B's (ENERGY_35B below): x HOST_FACTOR 1.43 for the host CPU/DRAM (Google:
#   (0.14 + 0.06) / 0.14 Wh, https://arxiv.org/html/2508.15734v1) x PUE 1.15 = 1.64. Until 10/12/2026 it was 1.72,
#   Google's whole 0.24 / 0.14, which also charged the idle machines of Google's fleet (0.02 Wh) and its PUE 1.09:
#   the idle share is not this turn's compute ("on surestime tout", owner 10/12/2026), so it went (-4.5 %).
# - central: 0.2 J x 1.64 / 3.6 = 0.091 Wh per 1 000 output tokens; 0.012 J x 1.64 / 3.6 = 0.0055 per 1 000 input.
#   Independent top-down check, full boundary: Llama 3.1 8B ~0.17 Wh per 1k output and ~0.018 per 1k input
#   (https://arxiv.org/html/2505.09598v5, Table 4), halved for 4B: 0.09 and 0.009.
#   The central value ASSUMES 8-16 concurrent requests on the card; it is not measured on the 4B (its endpoint sleeps
#   and was not woken for this). Bird 35B's endpoint, measured 10/12/2026, ran ~2 requests per step on average: if
#   the 4B sees the same, its true value is ABOVE this central one (inside the range), not below.
# - range, same x 1.64 boundary as the central value: low = a well-batched L4 (0.076 J x 1.64 / 3.6 = 0.035 Wh per
#   1 000 output tokens); high = one request alone on the card at TDP (72 W x 40 s per 1 000 tokens = 0.8 Wh GPU,
#   x 1.64 = 1.31). Input: 0.0085 J x 1.64 / 3.6 = 0.0039 (low), 0.03 J x 1.64 / 3.6 = 0.0137 (high, long context).
# Prompt tokens served from vLLM's prefix cache (cached_tokens) skip prefill, so they count CACHED_INPUT_SHARE of an
# input token: 0, their KV is reused, and attending to them during decode is already in the per-output-token figure
# (measured with long contexts).
# The former default, rated power x HTTP stream time, counted network, queueing and the whole card for one request:
# up to 5-15 x high under batching; about 1.5 x when the card serves one request (it draws less than its TDP and
# time to first token is ~0.6 s of ~10 s). It stays available only on request: BIRD_ENERGY_METHOD=power_time.
WH_PER_1K_OUT = 0.091
WH_PER_1K_IN = 0.0055
WH_PER_1K_OUT_RANGE = (0.035, 1.31)
WH_PER_1K_IN_RANGE = (0.0039, 0.0137)
SERVING_OVERHEAD = 1.64  # already inside WH_PER_1K_*: HOST_FACTOR 1.43 x PUE 1.15; GPU only = values / 1.64
CACHED_INPUT_SHARE = 0.0
ENERGY_SOURCES = (
    {"label": "ML.ENERGY Benchmark (2025)", "url": "https://arxiv.org/html/2505.06371v2"},
    {"label": "Where Do the Joules Go? (2026)", "url": "https://arxiv.org/html/2601.22076v2"},
    {"label": "Google, AI inference at scale (2025)", "url": "https://arxiv.org/html/2508.15734v1"},
    {"label": "How Hungry is AI? (2025)", "url": "https://arxiv.org/html/2505.09598v5"},
)
# Bird 35B, MEASURED server-side on its vLLM endpoint (one NVIDIA H200 SXM 141 GB, 700 W TDP), 10/12/2026:
# docs/measures/energy-35b-2026-12-10.md (method, raw /metrics deltas, sources). Wh = GPU power x GPU-busy time per
# token x host factor x PUE, network, queue, tool time, idle time and wake-ups excluded.
# - GPU time per output token (decode): step time / requests in the step. Measured alone 4.37 ms (b = 1); at the
#   endpoint's observed mean concurrency (b ~ 2: generation_tokens / engine steps) 2.8 ms; well batched (b ~ 20) 0.64.
# - GPU time per uncached input token (prefill): 24 us measured (20 us at 16k tokens, 90 us for a 1k prompt alone).
# - GPU power: decode draws far below TDP on an H200 (137-300 W measured, Gated DeltaNet / GQA / MLA, batch <= 32:
#   https://arxiv.org/abs/2605.11999): 220 W central, 300 W for the bounds. Prefill draws 75-100 % of TDP
#   (https://arxiv.org/abs/2604.10852): 525 W central (75 %: at 20-24 us per token, ~6 GFLOP each, the card runs
#   at ~30 % of its bf16 peak), 700 W for the high bound.
# - host CPU/DRAM: x 1.43 = (0.14 + 0.06) / 0.14 Wh, Google's active accelerator + host share of its 0.24 Wh
#   (https://arxiv.org/abs/2508.15734); idle machines are NOT attributed. PUE separate: 1.15 (AWS 2024 global),
#   range 1.09 (Google fleet) - 1.25 (public-cloud average, IDC, as quoted by AWS).
# - result: out 2.8 ms x 220 W x 1.43 x 1.15 / 3.6 = 0.28 Wh per 1 000; in 24 us x 525 W x 1.64 / 3.6 = 0.0058.
#   Bounds: out 0.64 ms x 300 W x 1.43 x 1.09 (0.083) to 4.37 ms x 300 W x 1.43 x 1.25 (0.65); in 20 us x 525 W x
#   1.56 (0.0045) to 90 us x 700 W x 1.79 (0.031).
HOST_FACTOR = 1.43  # (active accelerators + active host CPU/DRAM) / active accelerators, Google 2025
PUE_CENTRAL, PUE_RANGE = 1.15, (1.09, 1.25)
ENERGY_35B = {
    "wh_per_1k_out": 0.28,
    "wh_per_1k_in": 0.0058,
    "wh_per_1k_out_range": (0.083, 0.65),
    "wh_per_1k_in_range": (0.0045, 0.031),
    "gpu_s_per_1k_out": 2.8,  # GPU-busy seconds per 1 000 output tokens at the observed concurrency (measured)
    "gpu_s_per_1k_in": 0.024,  # per 1 000 uncached input tokens (measured prefill time)
    "serving_overhead": round(HOST_FACTOR * PUE_CENTRAL, 2),  # 1.64, already inside the values above
    "host_factor": HOST_FACTOR,
    "pue": PUE_CENTRAL,
    "gpu": "NVIDIA H200, 700 W max",
    "measured": "2026-12-10",  # the GPU time per token: vLLM's own clocks, network excluded
    "sources": (
        {"label": "NVIDIA H200 (TDP 700 W)", "url": "https://www.nvidia.com/en-us/data-center/h200/"},
        {"label": "Power capping in LLM decode, H200 (2026)", "url": "https://arxiv.org/abs/2605.11999"},
        {"label": "Google, AI inference at scale (2025)", "url": "https://arxiv.org/abs/2508.15734"},
        {"label": "AWS, data-centre PUE (2024)", "url": "https://aws.amazon.com/sustainability/data-centers/"},
        {"label": "The xPU-athalon, prefill power (2026)", "url": "https://arxiv.org/abs/2604.10852"},
    ),
}
# Bird 35B Fast: the same model quantized (GGUF Q4_K_M, llama.cpp, one request at a time: --parallel 1) on its own
# endpoint, an NVIDIA RTX PRO 6000 Blackwell Server Edition (600 W max). Measured 10/12/2026 with llama.cpp's own
# clocks, network excluded (docs/measures/energy-35b-fast-2026-12-10.md, raw: the .json beside it):
# - GPU time per output token: 5.37 ms median (5.34 - 5.63 over 6 requests); one request at a time, so the card's
#   whole decode time belongs to the turn (no sharing).
# - GPU time per uncached input token: 0.113 ms on a 5 900-token prompt (a chat turn reads 4-6k tokens); 1.9 - 2.2 ms
#   on a prompt of 34-42 tokens (fixed cost), the high bound.
# - GPU power: no published decode measurement on this card; the H200's measured decode share of its TDP (137-300 W of
#   700 W, 31 % central: https://arxiv.org/abs/2605.11999) applied to 600 W: 189 W central, 117 W low, the full 600 W
#   for the high bound. Prefill 75 % of TDP central (https://arxiv.org/abs/2604.10852): 450 W, 600 W high.
# - serving boundary and PUE: the same as Bird 35B's (x 1.43 host, PUE 1.15, range 1.09 - 1.25).
# - result: out 5.37 ms x 189 W x 1.43 x 1.15 / 3.6 = 0.46 Wh per 1 000 (0.27 - 1.7); in 0.113 ms x 450 W x 1.64 / 3.6 =
#   0.023 (0.022 - 0.66). Higher per token than Bird 35B's (0.28): one request at a time, no batching to share the card.
ENERGY_35B_FAST = {
    "wh_per_1k_out": 0.46,
    "wh_per_1k_in": 0.023,
    "wh_per_1k_out_range": (0.27, 1.7),
    "wh_per_1k_in_range": (0.022, 0.66),
    "gpu_s_per_1k_out": 5.37,
    "gpu_s_per_1k_in": 0.113,
    "serving_overhead": round(HOST_FACTOR * PUE_CENTRAL, 2),
    "host_factor": HOST_FACTOR,
    "pue": PUE_CENTRAL,
    "gpu": "NVIDIA RTX PRO 6000 Blackwell Server Edition, 600 W max",
    "measured": "2026-12-10",  # llama.cpp's own clocks (timings of each response), network excluded
    "sources": (
        {"label": "NVIDIA RTX PRO 6000 Blackwell Server Edition (600 W max)",
         "url": "https://www.nvidia.com/en-us/data-center/rtx-pro-6000-blackwell-server-edition/"},
        {"label": "Power capping in LLM decode, H200 (2026)", "url": "https://arxiv.org/abs/2605.11999"},
        {"label": "Google, AI inference at scale (2025)", "url": "https://arxiv.org/abs/2508.15734"},
        {"label": "AWS, data-centre PUE (2024)", "url": "https://aws.amazon.com/sustainability/data-centers/"},
        {"label": "The xPU-athalon, prefill power (2026)", "url": "https://arxiv.org/abs/2604.10852"},
    ),
}
ENERGY_METHODS = ("tokens", "power_time", "off")
# Power x time, opt-in only (BIRD_ENERGY_METHOD=power_time): rated board power of the NVIDIA L4 of the Inference
# Endpoint, 72 W TDP: https://www.nvidia.com/en-us/data-center/l4/ (specifications table).
DEFAULT_GPU_WATTS = 72.0
DEFAULT_GPU_LABEL = "NVIDIA L4 (72 W TDP)"
GPU_SOURCE = "https://www.nvidia.com/en-us/data-center/l4/"
# Energy comparison: a published, sourced per-query figure. Default: Google's median Gemini Apps text prompt,
# 0.24 Wh, full serving boundary (active chips, idle capacity, host CPU/RAM, data-centre PUE), 21 Aug 2025.
DEFAULT_REFERENCE = {
    "wh": 0.24,
    "label_fr": "une requête texte médiane d'un grand assistant généraliste (chiffre publié par son fournisseur, août 2025)",
    "label_en": "a median text prompt to a large general-purpose assistant (figure published by its provider, Aug 2025)",
    "source": "https://cloud.google.com/blog/products/infrastructure/measuring-the-environmental-impact-of-ai-inference",
}
# Theoretical compute per generated token (~2 x active parameters FLOPs): classes of large models, no brand names.
DEFAULT_COMPARE = (
    ("grand modèle dense", "large dense model", 400.0),
    ("grand modèle à experts", "large mixture-of-experts model", 40.0),
)


def searxng_list(get) -> tuple[str, ...]:
    """The SearXNG instances after the first: BIRD_SEARXNG_URL_2 and _3, and BIRD_SEARXNG_URLS (comma-separated)."""
    out: list[str] = []
    for raw in (get("BIRD_SEARXNG_URL_2"), get("BIRD_SEARXNG_URL_3"), *(get("BIRD_SEARXNG_URLS") or "").split(",")):
        url = (raw or "").strip().rstrip("/")
        if url.startswith(("http://", "https://")) and url not in out:
            out.append(url)
    return tuple(out)


def _flag(value: str | None, default: bool) -> bool:
    if value is None or not value.strip():
        return default
    return value.strip().lower() in ("1", "true", "yes", "on", "oui")


def runner_ask_default(get=None) -> bool:
    """BIRD_RUNNER_ASK: whether this deployment asks before each execution in Bird Runner when the person chose
    nothing (default: no). Read by ``Settings.from_env`` and, for a turn, by birds/web/canvas_work.py."""
    return _flag((get or os.environ.get)("BIRD_RUNNER_ASK"), default=False)


def _rollout(value: str | None) -> str:
    """BIRD_SYNC / BIRD_MEMORY: "1" everyone, "owner" the BIRD_ADMIN_EMAILS accounts, anything else off."""
    v = (value or "").strip().lower()
    return "1" if v in ("1", "on", "true", "yes", "all") else "owner" if v == "owner" else "0"


def _https_origin(value: str | None) -> str | None:
    """BIRD_SHARE_ORIGIN: an https origin (scheme and host, no path), or None."""
    v = (value or "").strip().rstrip("/")
    return v if re.fullmatch(r"https://[A-Za-z0-9.-]{1,253}(?::\d{1,5})?", v) else None


def _pair(value: str | None, default: tuple[int, int]) -> tuple[int, int]:
    try:
        a, b = (int(x) for x in (value or "").split(","))
        return (a, b) if a > 0 and b > 0 else default
    except ValueError:
        return default


def _num(value: str | None, default, cast=float, minimum=None):
    try:
        n = cast(value) if value is not None and value.strip() else default
    except (TypeError, ValueError):
        return default
    return default if n is not None and minimum is not None and n < minimum else n


def _microcredits(value: str | None) -> int | None:
    """BIRD_ANON_DAILY_CREDITS, written in credits (« 0.02 », « 0,05 ») -> micro-credits. None when absent or unusable
    (the allowance is then derived from the legacy message count); 0 = no cap."""
    try:
        n = float(value.strip().replace(",", ".")) if value is not None and value.strip() else None
    except (TypeError, ValueError):
        return None
    if n is None or not 0 <= n <= 1000:  # also refuses NaN
        return None
    return round(n * 1_000_000)


def _runner_url(raw: str | None) -> str | None:
    """The runner's address: https only (the token travels in a header), or http on this very machine."""
    u = (raw or "").strip().rstrip("/")
    if u.startswith("https://") or u.startswith(("http://127.0.0.1", "http://localhost", "http://[::1]")):
        return u
    return None


@dataclass
class Settings:
    # the model endpoint configured by the operator (None: demo only, unless a user endpoint is allowed)
    base_url: str | None = None
    model: str = "adubrou/Bird-S-4B"  # vLLM serves a repo under its own name unless --served-model-name is set
    model_label: str = "Bird S 4B"  # the product name shown in the interface
    api_key: str | None = None
    # the other models of birds/harness/models.py, by key: their endpoint (BIRD_MODEL_35B_BASE_URL, BIRD_MODEL_35B,
    # BIRD_MODEL_35B_API_KEY), only when configured; the default model keeps base_url / model / api_key above
    model_endpoints: dict = field(default_factory=dict, repr=False)
    # evaluations only (docs/MODELS.md « Mesurer »): the model a request that names none is answered by (a registry
    # key, e.g. bird-35b), so the existing evals run a model with its own profile; unset = the default model
    model_eval: str = ""
    monthly_tracking: bool = False  # record hosted usage and check the monthly balance, without enabling paid routes
    cloud_metering: bool = False  # also allow managed model routing when the picker is enabled
    model_choice: bool = False  # BIRD_MODEL_CHOICE: people pick their model; off: the priority system does
    # BIRD_MODELS_ENABLED: the hosted models switched on when the console's choice is not in Bird's database (a comma
    # list of registry keys, « none » for none); unset: every model on (birds/web/model_switch.py)
    models_enabled: str = ""
    # the registry key of the model behind BIRD_BASE_URL (birds/harness/models.py): Bird S 4B everywhere, except a
    # Bird local installed with Bird 35B (BIRD_SERVED_MODEL=bird-35b, set by install.sh): its profile, template,
    # identity and vision then apply to this deployment's own model
    served_model: str = "bird-s-4b"
    searxng_url: str | None = None
    searxng_urls: tuple[str, ...] = ()  # BIRD_SEARXNG_URL_2, _3 or BIRD_SEARXNG_URLS: more instances (a hedged pool)
    searxng_key: str | None = field(default=None, repr=False)  # BIRD_SEARXNG_KEY: the gate's key, never logged
    # Bird Runner (deploy/runner): the remote computer run_python's code runs on; both set = the tool is offered
    runner_url: str | None = None  # BIRD_RUNNER_URL (https://…)
    runner_token: str | None = field(default=None, repr=False)  # BIRD_RUNNER_TOKEN, never logged
    # BIRD_RUNNER_ASK=1: this deployment asks before each execution in Bird Runner unless the person's own
    # preference says otherwise (the chat sends ``runner_ask``; birds/web/canvas_work.py ``asks_runs``). Default
    # off since 11/12/2026: the runner has no network and none of the person's data, so a run there does not ask
    runner_ask: bool = False
    # Bird Browser (deploy/browser): the guarded Chromium read_page asks for a page plain fetching cannot read;
    # both set = on (docs/BROWSER.md), unset = read_page as before
    browser_url: str | None = None  # BIRD_BROWSER_URL (https://…, or http on this very machine)
    browser_token: str | None = field(default=None, repr=False)  # BIRD_BROWSER_TOKEN, never logged
    # air_quality (Open-Meteo): its free API is for non-commercial use, so a hosted deployment offers the tool only
    # once the operator says the terms are met (paid plan or own instance): BIRD_AIR_QUALITY=1. On for a Settings
    # built in code (tests, a private install).
    air_quality: bool = True
    search_relay_url: str | None = None  # Bird local: the hosted chat's search relay (scripts/bird_local.py)
    brave_api_key: str | None = field(default=None, repr=False)
    tavily_api_key: str | None = field(default=None, repr=False)
    twelvedata_api_key: str | None = field(default=None, repr=False)  # share and index prices (finance.py)
    coingecko_api_key: str | None = field(default=None, repr=False)  # optional: raises the crypto quota
    search_default: str = "wikipedia"  # "wikipedia" (no key) or "none"
    search_contact: str | None = None  # contact in the User-Agent sent to Wikipedia
    # the canvas (birds.canvas): a creation ask is written in the content format beside the chat. Off
    # (BIRD_CANVAS_OFF=1): every turn is an ordinary one, the trained make_* tools make the files, and the canvas
    # only adopts them. A gate measured by scripts/canvas_eval.py (docs/CANVAS.md)
    canvas: bool = True
    # long conversations: the model keeps the facts of the turns the history window drops (birds/harness/compaction.py);
    # BIRD_HISTORY_FACTS_OFF=1: the extractive note alone, no extra call
    history_facts: bool = True
    pin_dns: bool = True  # read_page connects to the validated IP; set False only behind a filtering egress proxy
    # user-supplied endpoints ("Mon endpoint" in the settings of the app)
    allow_user_endpoint: bool = False
    endpoint_allowed_hosts: tuple[str, ...] = DEFAULT_ENDPOINT_HOSTS
    # resources
    grid_intensity: float | None = None  # g CO2e / kWh, shown only when set
    wh_per_1k_tokens: float | None = None  # operator calibration -> "estimated" energy
    calibration_source: str | None = None
    measure_gpu: bool = False
    equivalent: dict | None = None  # {"label", "wh", "source"}: an everyday comparison, only if configured and cited
    energy_method: str = "tokens"  # "tokens" (default) | "power_time" (opt-in, the old upper bound) | "off"
    wh_per_1k_out: float = WH_PER_1K_OUT  # "tokens": Wh per 1 000 output tokens, full serving boundary
    wh_per_1k_in: float = WH_PER_1K_IN  # "tokens": Wh per 1 000 uncached input tokens
    gpu_watts: float | None = DEFAULT_GPU_WATTS  # "power_time" only; None/0: no power x time estimate
    gpu_label: str = DEFAULT_GPU_LABEL
    gpu_source: str | None = GPU_SOURCE
    pue: float = 1.0
    reference: dict | None = field(default_factory=lambda: dict(DEFAULT_REFERENCE))  # None: comparison hidden
    active_params_b: float = 4.0  # Bird S 4B, dense
    compare_classes: tuple = DEFAULT_COMPARE  # ((label_fr, label_en, active params in billions), ...)
    # protection of a public URL
    access_code: str | None = None
    admin_code: str | None = None  # BIRD_ADMIN_CODE: opens GET /api/health/full (the operator's diagnostics)
    # the owner's console /admin (birds/web/admin.py, docs/ADMIN.md): signed-in accounts with one of these addresses
    # (BIRD_ADMIN_EMAILS, comma-separated) may open it, besides BIRD_ADMIN_CODE (16 characters at least)
    admin_emails: tuple[str, ...] = ()
    # « Nous écrire » (birds/web/contact.py): each message is stored in Supabase and, with a Resend key, e-mailed to
    # BIRD_CONTACT_TO (default: the first BIRD_ADMIN_EMAILS) from BIRD_CONTACT_FROM; never shown to a browser
    resend_api_key: str | None = field(default=None, repr=False)
    contact_to: str | None = field(default=None, repr=False)
    contact_from: str | None = None
    # the usage-policy guard (birds/web/incidents.py, docs/ADMIN.md « Incidents »): a severe incident is e-mailed at once
    # to BIRD_INCIDENT_TO (default: BIRD_CONTACT_TO, then the first BIRD_ADMIN_EMAILS), with the same Resend key and
    # its own hourly budget; never the request's words
    incident_to: str | None = field(default=None, repr=False)
    rate_limit: int = 20  # requests per minute and per IP, per instance (best effort)
    img_rate_limit: int = 60  # /api/img requests per minute and per IP (a separate window: an answer shows 3)
    # daily quota of visitors without an account (birds/web/quota.py, docs/QUOTAS.md): an allowance in credits, counted
    # like a member's (tokens at the published rate). 0 = no cap. A Settings built in code has none, like one's own
    # server; the hosted deployment (Vercel) gets 0.02 credit a day, then the soft sign-up wall offers a free account
    # (birds/web/accounts.py). ``anon_daily_credits``: micro-credits (BIRD_ANON_DAILY_CREDITS, in credits); None =
    # derived from the legacy unit below, 0.01 credit each (quota.LEGACY_MESSAGE_MICROS)
    anon_daily_credits: int | None = None
    anon_daily_messages: int = 0  # legacy unit (BIRD_ANON_DAILY_MESSAGES, the admin's visitor profile): 0.01 credit
    anon_daily_agent: int = 0
    anon_ip_factor: int = 10  # with the shared store: cap per address = this many times the cap per browser
    quota_tz: str = "Europe/Paris"  # the reset is midnight there
    relay_daily: int = 300  # /api/search/relay: searches per day and per address (Bird local); 0 = no cap
    quota_store_url: str | None = None  # optional shared counter (Upstash Redis REST): KV_REST_API_URL
    quota_store_token: str | None = field(default=None, repr=False)
    supabase_url: str | None = None  # Bird's own database (Supabase, Paris): BIRD_SUPABASE_URL
    supabase_secret_key: str | None = field(default=None, repr=False)  # server only: BIRD_SUPABASE_SECRET_KEY
    # free accounts (birds/web/accounts.py): on when Supabase is configured, unless BIRD_ACCOUNTS=0. The person's own
    # Auth calls go with the publishable key (BIRD_SUPABASE_PUBLISHABLE_KEY), else with the secret one, from the server
    supabase_publishable_key: str | None = None
    accounts: bool = True
    # sign-in with Google / Microsoft / Apple (birds/web/sso.py, docs/SSO.md): the providers enabled in Supabase, from
    # BIRD_SSO_PROVIDERS ("google,azure"); the emailed code (it needs a custom SMTP) stays offered unless
    # BIRD_AUTH_EMAIL=0, and is off by default once a provider is set (BIRD_AUTH_EMAIL=1 keeps both)
    sso_providers: tuple[str, ...] = ()
    qa_email_window: str = field(default="", repr=False)  # temporary test mailbox, see docs/SSO.md
    auth_email: bool | None = None  # None: on without a provider, off with one
    dev_password_email: str = ""  # local test account only, never provided by a client
    # Bird local in closed beta (birds/web/local_beta.py): "invite" on the hosted deployment by default (by
    # invitation only: nothing offered, no waitlist, install scripts 403 without an invited person's ticket);
    # "closed" shows the waitlist; BIRD_LOCAL_BETA=open lifts it; "open" for a Settings built in code;
    # BIRD_LOCAL_BETA_EMAILS bootstraps the list of invited people
    local_beta: str = "open"
    local_beta_emails: tuple[str, ...] = ()
    search_relay_token: str | None = field(default=None, repr=False)  # Bird local: its relay token (bird_local.py)
    user_daily_messages: int = 100  # a free account, per day (BIRD_USER_DAILY_MESSAGES); 0 = no cap
    user_daily_agent: int = 10  # Mode Agent missions of a free account, per day (BIRD_USER_DAILY_AGENT)
    pro_daily_messages: int = 1000  # the « pro » tier, set per person in bird.profiles (BIRD_PRO_DAILY_MESSAGES)
    pro_daily_agent: int = 100  # BIRD_PRO_DAILY_AGENT
    # generated pictures per day (birds/harness/imagegen.py, docs/IMAGES.md): a visitor without an account (per
    # browser network), a free account, the « pro » tier, and every person together (the owner's spend guard);
    # 0 = no cap of that kind
    anon_daily_images: int = 0  # BIRD_ANON_DAILY_IMAGES (owner 11/12/2026: no picture without an account)
    user_daily_images: int = 1  # BIRD_USER_DAILY_IMAGES
    pro_daily_images: int = 1  # BIRD_PRO_DAILY_IMAGES
    total_daily_images: int = 2000  # BIRD_TOTAL_DAILY_IMAGES
    # the synced workspace and the memory (birds/web/workspace, docs/SYNC.md): "0" off, "owner" for BIRD_ADMIN_EMAILS
    # only, "1" for every signed-in person who chose it. Both need accounts, Supabase and BIRD_DATA_KEY (read by
    # birds/web/workspace/crypto.py from the environment, never kept here)
    sync_mode: str = "0"  # BIRD_SYNC
    memory_mode: str = "0"  # BIRD_MEMORY
    # BIRD_PERSONALIZE (docs/PERSONALIZATION.md): « Votre ton », the « Pourquoi ? » badge, the habit proposals and
    # the personal recall tools; "owner" (default) the BIRD_ADMIN_EMAILS accounts, "1" everyone, "0" off (kill switch)
    personalize_mode: str = "owner"
    # « Lien de partage » (birds/web/share.py, docs/SHARE.md): "0" off (default until migration 0012 is applied),
    # "owner" the BIRD_ADMIN_EMAILS accounts, "1" every signed-in person. Needs accounts, Supabase and BIRD_DATA_KEY
    share_mode: str = "0"  # BIRD_SHARE
    share_origin: str | None = None  # BIRD_SHARE_ORIGIN (https://www.askbird.io): the links' public address
    sync_quota_free: tuple[int, int] = (500, 50_000_000)  # conversations, encrypted bytes (BIRD_SYNC_QUOTA_FREE)
    sync_quota_pro: tuple[int, int] = (5000, 500_000_000)  # BIRD_SYNC_QUOTA_PRO "5000,500000000"
    memory_runs_per_day: int = 2000  # all people together (BIRD_MEMORY_RUNS_PER_DAY)
    # the Bird API (birds/web/api_v1.py, docs/API.md): paid beta on invitation, off unless BIRD_API_ENABLED=1, and
    # only with a pepper for the key hashes, a stable signing key and the database (keys, wallet)
    api_enabled: bool = False
    api_key_pepper: str | None = field(default=None, repr=False)  # BIRD_API_KEY_PEPPER
    api_rate_per_min: int = 20  # per key, per instance (+ the shared minute counter when a store is configured)
    api_concurrency: int = 2  # calls running at once per account
    api_test_key_hashes: tuple[str, ...] = ()  # BIRD_API_TEST_KEY_HASHES: test keys without a database (CI, staging)
    # Bird Ads (birds/web/ads.py, docs/ADS.md): contextual sponsored cards under an answer, off unless BIRD_ADS=1;
    # BIRD_ADS_DEMO=1 adds sample campaigns in memory and shows them in the scripted demo too (screenshots, tests)
    ads: bool = False
    ads_demo: bool = False
    ads_contact: str | None = None  # BIRD_ADS_CONTACT: an address or an https link shown on /ads (« Écrire à l'équipe »)
    image_ttl: float = 7 * 86400.0  # how long a signed web image URL stays valid (conversations reloaded later)
    max_messages: int = 60
    max_message_chars: int = 24_000
    max_request_chars: int = 400_000
    max_attachments: int = 4
    max_attachment_chars: int = 60_000
    max_binary_chars: int = 3_400_000  # base64 of PDF/Office files + images per request (Vercel caps bodies at 4.5 MB)
    max_steps: int = 10
    max_calls_per_step: int = 3
    cache_isolation: bool = True  # cache_salt per conversation (privacy) vs a prefix shared by all (energy)
    # caches for repeated questions (docs/CACHES.md): the shared L2 of public API answers (birds/harness/toolcache.py),
    # its store (auto: Upstash, else Supabase with migration 0008; off), the memo of the model's calls
    # (birds/harness/answer_cache.py: off | shadow | on), its k distinct people, the repeat counters
    # (birds/web/repeat_stats.py) and an epoch raised to purge every shared entry at once
    tool_cache: bool = False
    tool_cache_store: str = "auto"
    tool_cache_search: bool = False
    answer_cache: str = "off"
    cache_k: int = 2
    repeat_stats: bool = False
    cache_epoch: str = "0"
    history_msg_tokens: int = 3168  # cap of one history message (head 2/3 + tail 1/3)
    history_tokens: int = 6000  # estimated tokens of earlier turns sent with each request (history.window)
    max_tokens: int = 1536  # per generation: a full make_slides call needs room
    max_inline_file_bytes: int = 3_000_000
    # time
    max_seconds: float = 260.0  # 300 s hosting limit less 15 s overrun and 25 s for admission and stream close
    on_vercel: bool = False
    heartbeat_seconds: float = 10.0
    # a stream whose worker is still busy this long past max_seconds ends with « timeout » (a third-party call that
    # ignores the budget must not hold the connection until the platform cuts it)
    chat_overrun_seconds: float = 15.0
    chat_streams_per_client: int = 3  # /api/chat streams one network may hold at once (429 concurrency_limit)
    confirm_ttl: float = 900.0
    # stateless confirm
    signing_secret: bytes = field(default_factory=lambda: secrets.token_bytes(32), repr=False)
    signing: str = "ephemeral"  # "configured" | "derived" | "ephemeral"
    # workspace: None = a fresh temporary folder per request, deleted afterwards (serverless)
    workspace: str | None = None
    demo_delay: float = 1.0
    demo_energy: bool = False  # demo answers carry a token estimate of energy (labelled démo); off by default
    local_llm: object | None = None  # scripts/serve.py --local
    local_tok: object | None = None
    tokenizer: str | None = None  # scripts/serve.py --tokenizer: real tokenizer instead of the vendored template
    # rich results (places, maps, company register, ECB rates, holidays): BIRD_GEO=off switches all of it off
    geo: bool = True
    geo_user_agent: str = "BirdHarness/0.1 (+geo)"  # generic: never a person's name or e-mail
    nominatim_url: str | None = None
    photon_url: str | None = None
    ban_url: str | None = None
    company_url: str | None = None
    fx_url: str | None = None
    met_url: str | None = None
    overpass_url: str | None = None
    holiday_url: str = "https://calendrier.api.gouv.fr/jours-feries/{zone}/{year}.json"
    holiday_zone: str = "metropole"
    tile_url: str | None = None  # default https://tile.openstreetmap.org/{z}/{x}/{y}.png
    tile_layer: str = "osm"  # "ign": IGN Plan v2 tiles from the Géoplateforme
    tile_cache_dir: str | None = None
    geo_cache_dir: str | None = None
    map_rate_limit: int = 30
    tile_fetch_per_min: int = 120  # uncached tile downloads per minute for the whole process
    trusted_proxies: int = 0  # proxies of the operator in front (X-Forwarded-For is ignored when 0)
    # « Se connecter au Bird local »: the loopback port where the page may reach the user's own Bird (CSP exception,
    # docs/LOCAL.md). BIRD_LOCAL_BIRD_PORT=off removes the choice and the exception
    local_bird_port: int | None = 8765

    def chat_deadline(self, admitted: float, now: float) -> float:
        """Bound a hosted turn including admission, leaving 15s to close and deliver the stream."""
        requested = now + self.max_seconds
        if self.on_vercel:
            return min(requested, admitted + 285.0 - self.chat_overrun_seconds)
        return requested

    @property
    def energy_config(self) -> dict:
        """The token estimate's parameters for the harness; the range follows a configured central value."""
        out_k = self.wh_per_1k_out / WH_PER_1K_OUT
        in_k = self.wh_per_1k_in / WH_PER_1K_IN
        return {
            "energy_method": self.energy_method,
            "wh_per_1k_out": self.wh_per_1k_out,
            "wh_per_1k_in": self.wh_per_1k_in,
            "wh_per_1k_out_range": tuple(round(v * out_k, 6) for v in WH_PER_1K_OUT_RANGE),
            "wh_per_1k_in_range": tuple(round(v * in_k, 6) for v in WH_PER_1K_IN_RANGE),
            "cached_input_share": CACHED_INPUT_SHARE,
            "serving_overhead": SERVING_OVERHEAD,
            "energy_model": "bird-s-4b",  # the default model's figures (birds/harness/models.py)
        }

    @property
    def server_configured(self) -> bool:
        return bool(self.base_url) or self.local_llm is not None

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Settings:
        e = os.environ if env is None else env
        get = lambda k: (e.get(k) or "").strip() or None  # noqa: E731
        base_url, api_key, access = get("BIRD_BASE_URL"), get("BIRD_API_KEY"), get("BIRD_ACCESS_CODE")
        # Safe default: visitors may type their own endpoint only when the operator configured none. A shared
        # deployment with a server endpoint should not also invite people to paste tokens in a browser.
        allow_user = _flag(get("BIRD_ALLOW_USER_ENDPOINT"), default=not base_url)
        hosts = tuple(
            h.strip().lower().lstrip("*.") for h in (get("BIRD_ENDPOINT_ALLOWED_HOSTS") or "").split(",") if h.strip()
        )
        secret, signing = get("BIRD_SIGNING_SECRET"), "configured"
        if secret:
            key = secret.encode("utf-8")
        else:
            # No secret configured. A random per-process key would break the confirm flow as soon as two requests
            # land on two instances, so derive a stable one from what only this deployment knows, when possible.
            # VERCEL_URL is public (it is the deployment's address): never a seed for a signing key
            seed = api_key or access or get("VERCEL_DEPLOYMENT_ID")
            signing = "derived" if seed else "ephemeral"
            key = hashlib.sha256(("bird-signing:" + seed).encode("utf-8")).digest() if seed else secrets.token_bytes(32)
        equivalent = None
        eq_wh = _num(get("BIRD_EQUIVALENT_WH"), None, float, 0.0)
        if get("BIRD_EQUIVALENT_LABEL") and get("BIRD_EQUIVALENT_SOURCE") and eq_wh:
            equivalent = {"label": get("BIRD_EQUIVALENT_LABEL"), "wh": eq_wh, "source": get("BIRD_EQUIVALENT_SOURCE")}
        method = (get("BIRD_ENERGY_METHOD") or "tokens").lower()
        gpu_watts = _num(get("BIRD_GPU_WATTS"), DEFAULT_GPU_WATTS, float, 0.0) or None
        gpu_label = get("BIRD_GPU_LABEL") or (
            DEFAULT_GPU_LABEL if gpu_watts == DEFAULT_GPU_WATTS else f"GPU {gpu_watts:g} W" if gpu_watts else ""
        )
        reference = dict(DEFAULT_REFERENCE)
        ref_wh = get("BIRD_REFERENCE_WH_PER_QUERY")
        if ref_wh is not None:
            if ref_wh.lower() in ("0", "off", "none", "non"):
                reference = None
            else:
                wh = _num(ref_wh, None, float, 0.0)
                label, source = get("BIRD_REFERENCE_LABEL"), get("BIRD_REFERENCE_SOURCE")
                # a custom figure is shown only with its label and its source
                reference = (
                    {"wh": wh, "label_fr": label, "label_en": label, "source": source}
                    if wh and label and source
                    else None
                )
        classes = DEFAULT_COMPARE
        if get("BIRD_COMPARE_CLASSES"):  # "grand modèle dense:400, grand modèle à experts:40"
            parsed = []
            for part in get("BIRD_COMPARE_CLASSES").split(","):
                name, _, num = part.rpartition(":")
                n = _num(num, None, float, 0.1)
                if name.strip() and n:
                    parsed.append((name.strip(), name.strip(), n))
            classes = tuple(parsed) or DEFAULT_COMPARE
        # the optional shared quota counter: the Vercel Marketplace's « Upstash for Redis » sets KV_REST_API_*
        store_url = (get("KV_REST_API_URL") or get("UPSTASH_REDIS_REST_URL") or "").rstrip("/") or None
        store_token = get("KV_REST_API_TOKEN") or get("UPSTASH_REDIS_REST_TOKEN")
        if not (store_url and store_token and store_url.lower().startswith("https://")):
            store_url = store_token = None
        contact = get("BIRD_CONTACT") or (
            "https://" + get("VERCEL_PROJECT_PRODUCTION_URL") if get("VERCEL_PROJECT_PRODUCTION_URL") else None
        )
        return cls(
            brave_api_key=get("BIRD_BRAVE_API_KEY"),
            tavily_api_key=get("BIRD_TAVILY_API_KEY"),
            twelvedata_api_key=get("BIRD_TWELVEDATA_API_KEY"),
            coingecko_api_key=get("BIRD_COINGECKO_API_KEY"),
            search_default="none"
            if (get("BIRD_SEARCH_DEFAULT") or "").lower() in ("none", "off", "0")
            else "wikipedia",
            search_contact=contact,
            pin_dns=_flag(get("BIRD_PIN_DNS"), default=True),
            canvas=not _flag(get("BIRD_CANVAS_OFF"), default=False),
            history_facts=not _flag(get("BIRD_HISTORY_FACTS_OFF"), default=False),
            energy_method=method if method in ENERGY_METHODS else "tokens",
            wh_per_1k_out=_num(get("BIRD_WH_PER_1K_OUT"), WH_PER_1K_OUT, float, 0.0),
            wh_per_1k_in=_num(get("BIRD_WH_PER_1K_IN"), WH_PER_1K_IN, float, 0.0),
            gpu_watts=gpu_watts,
            gpu_label=gpu_label,
            pue=max(1.0, _num(get("BIRD_PUE"), 1.0, float, 1.0)),
            reference=reference,
            active_params_b=_num(get("BIRD_ACTIVE_PARAMS_B"), 4.0, float, 0.1),
            compare_classes=classes,
            max_tokens=_num(get("BIRD_MAX_TOKENS"), 1536, int, 256),
            history_tokens=_num(get("BIRD_HISTORY_TOKENS"), 6000, int, 1056),
            cache_isolation=(get("BIRD_CACHE_SALT") or "conversation").lower() not in ("off", "0", "none"),
            history_msg_tokens=_num(get("BIRD_HISTORY_MSG_TOKENS"), 3168, int, 528),
            tool_cache=_flag(get("BIRD_TOOL_CACHE"), default=True),
            tool_cache_store=(get("BIRD_TOOL_CACHE_STORE") or "auto").strip().lower()
            if (get("BIRD_TOOL_CACHE_STORE") or "auto").strip().lower() in ("auto", "upstash", "supabase", "off")
            else "auto",
            tool_cache_search=_flag(get("BIRD_TOOL_CACHE_SEARCH"), default=False),
            answer_cache={"0": "off", "1": "on", "on": "on", "shadow": "shadow"}.get(
                (get("BIRD_ANSWER_CACHE") or "off").strip().lower(), "off"),
            cache_k=_num(get("BIRD_CACHE_K"), 2, int, 1),
            repeat_stats=_flag(get("BIRD_REPEAT_STATS"), default=True),
            cache_epoch=(get("BIRD_CACHE_EPOCH") or "0").strip()[:16] or "0",
            base_url=base_url,
            model=get("BIRD_MODEL") or "adubrou/Bird-S-4B",
            model_label=get("BIRD_MODEL_LABEL") or "Bird S 4B",
            api_key=api_key,
            model_endpoints=_model_endpoints(e),
            model_eval=(get("BIRD_MODEL_EVAL") or "").strip().lower(),
            monthly_tracking=_flag(get("BIRD_MONTHLY_TRACKING"),
                                   default=bool(get("VERCEL")) and get("VERCEL_ENV") == "production"),
            cloud_metering=_flag(get("BIRD_CLOUD_METERING"), default=False),
            model_choice=_flag(get("BIRD_MODEL_CHOICE"), default=False),
            models_enabled=(get("BIRD_MODELS_ENABLED") or "").strip().lower()[:200],
            served_model=_served(get("BIRD_SERVED_MODEL")),
            searxng_url=get("BIRD_SEARXNG_URL"),
            searxng_urls=searxng_list(get),
            searxng_key=get("BIRD_SEARXNG_KEY") or None,
            runner_url=_runner_url(get("BIRD_RUNNER_URL")),
            runner_token=get("BIRD_RUNNER_TOKEN") or None,
            runner_ask=runner_ask_default(get),
            browser_url=_runner_url(get("BIRD_BROWSER_URL")),
            browser_token=get("BIRD_BROWSER_TOKEN") or None,
            air_quality=_flag(get("BIRD_AIR_QUALITY"), default=False),
            allow_user_endpoint=allow_user,
            endpoint_allowed_hosts=DEFAULT_ENDPOINT_HOSTS + tuple(h for h in hosts if h not in DEFAULT_ENDPOINT_HOSTS),
            grid_intensity=_num(get("BIRD_GRID_INTENSITY"), None, float, 0.0),
            wh_per_1k_tokens=_num(get("BIRD_WH_PER_1K_TOKENS"), None, float, 0.0),
            calibration_source=get("BIRD_CALIBRATION_SOURCE"),
            equivalent=equivalent,
            access_code=access,
            admin_code=get("BIRD_ADMIN_CODE") or None,
            admin_emails=tuple(e.strip().lower() for e in (get("BIRD_ADMIN_EMAILS") or "").split(",") if "@" in e),
            resend_api_key=get("BIRD_RESEND_API_KEY"),
            contact_to=(get("BIRD_CONTACT_TO") or "").strip().lower() or None,
            contact_from=get("BIRD_CONTACT_FROM"),
            incident_to=(get("BIRD_INCIDENT_TO") or "").strip().lower() or None,
            rate_limit=_num(get("BIRD_RATE_LIMIT"), 20, int, 0),
            img_rate_limit=_num(get("BIRD_IMG_RATE_LIMIT"), 60, int, 0),
            # the caps apply by default on the hosted deployment only (Vercel): one's own server has none
            # unless it asks for them
            anon_daily_credits=_microcredits(get("BIRD_ANON_DAILY_CREDITS")),
            anon_daily_messages=_num(get("BIRD_ANON_DAILY_MESSAGES"), 2 if get("VERCEL") else 0, int, 0),
            anon_daily_agent=_num(get("BIRD_ANON_DAILY_AGENT"), 2 if get("VERCEL") else 0, int, 0),
            anon_ip_factor=_num(get("BIRD_ANON_IP_FACTOR"), 10, int, 0),
            quota_tz=_zone(get("BIRD_QUOTA_TZ")),
            relay_daily=_num(get("BIRD_RELAY_DAILY"), 300, int, 0),
            quota_store_url=store_url,
            quota_store_token=store_token,
            supabase_url=(get("BIRD_SUPABASE_URL") or "").rstrip("/") or None,
            supabase_secret_key=get("BIRD_SUPABASE_SECRET_KEY"),
            supabase_publishable_key=get("BIRD_SUPABASE_PUBLISHABLE_KEY") or None,
            accounts=_flag(get("BIRD_ACCOUNTS"), default=True),
            sso_providers=tuple(dict.fromkeys(p.strip().lower() for p in (get("BIRD_SSO_PROVIDERS") or "").split(",")
                                              if p.strip().lower() in ("google", "azure", "apple"))),  # fmt: skip
            qa_email_window=(get("BIRD_QA_EMAIL_WINDOW") or "").strip(),
            auth_email=_flag(get("BIRD_AUTH_EMAIL"), True) if (get("BIRD_AUTH_EMAIL") or "").strip() else None,
            dev_password_email=(get("BIRD_DEV_PASSWORD_EMAIL") or "").strip().lower()
            if get("BIRD_DEV_MODE") == "1" and not any(get(k) for k in (
                "VERCEL", "VERCEL_ENV", "VERCEL_DEPLOYMENT_ID", "RAILWAY_ENVIRONMENT_ID", "RAILWAY_PROJECT_ID"
            )) else "",
            local_beta=(get("BIRD_LOCAL_BETA") or ("invite" if get("VERCEL") else "open")).strip().lower(),
            local_beta_emails=tuple(
                e.strip().lower() for e in (get("BIRD_LOCAL_BETA_EMAILS") or "").split(",") if "@" in e
            ),
            user_daily_messages=_num(get("BIRD_USER_DAILY_MESSAGES"), 100, int, 0),
            user_daily_agent=_num(get("BIRD_USER_DAILY_AGENT"), 10, int, 0),
            pro_daily_messages=_num(get("BIRD_PRO_DAILY_MESSAGES"), 1000, int, 0),
            pro_daily_agent=_num(get("BIRD_PRO_DAILY_AGENT"), 100, int, 0),
            # Temporary product cap. An older deployment setting must not reopen 15/100 daily images.
            anon_daily_images=0,
            user_daily_images=min(1, _num(get("BIRD_USER_DAILY_IMAGES"), 1, int, 0)),
            pro_daily_images=min(1, _num(get("BIRD_PRO_DAILY_IMAGES"), 1, int, 0)),
            total_daily_images=_num(get("BIRD_TOTAL_DAILY_IMAGES"), 2000, int, 0),
            sync_mode=_rollout(get("BIRD_SYNC")),
            memory_mode=_rollout(get("BIRD_MEMORY")),
            personalize_mode=_rollout(get("BIRD_PERSONALIZE") or "owner"),
            share_mode=_rollout(get("BIRD_SHARE")),
            share_origin=_https_origin(get("BIRD_SHARE_ORIGIN")),
            sync_quota_free=_pair(get("BIRD_SYNC_QUOTA_FREE"), (500, 50_000_000)),
            sync_quota_pro=_pair(get("BIRD_SYNC_QUOTA_PRO"), (5000, 500_000_000)),
            memory_runs_per_day=_num(get("BIRD_MEMORY_RUNS_PER_DAY"), 2000, int, 0),
            api_enabled=_flag(get("BIRD_API_ENABLED"), False),
            ads=_flag(get("BIRD_ADS"), False),
            ads_demo=_flag(get("BIRD_ADS_DEMO"), False),
            ads_contact=(get("BIRD_ADS_CONTACT") or "").strip() or None,
            api_key_pepper=get("BIRD_API_KEY_PEPPER"),
            api_rate_per_min=_num(get("BIRD_API_RATE_PER_MIN"), 20, int, 1),
            api_concurrency=_num(get("BIRD_API_CONCURRENCY"), 2, int, 1),
            api_test_key_hashes=tuple(h.strip().lower() for h in (get("BIRD_API_TEST_KEY_HASHES") or "").split(",")
                                      if h.strip()),  # fmt: skip
            image_ttl=_num(get("BIRD_IMAGE_TTL"), 7 * 86400.0, float, 60.0),
            max_seconds=_num(get("BIRD_MAX_SECONDS"), 260.0, float, 5.0),
            on_vercel=bool(get("VERCEL")),
            chat_streams_per_client=_num(get("BIRD_CHAT_STREAMS"), 3, int, 1),
            signing_secret=key,
            signing=signing,
            demo_delay=_num(get("BIRD_DEMO_DELAY"), 1.0, float, 0.0),
            demo_energy=_flag(get("BIRD_DEMO_ENERGY"), False),
            geo=_flag(get("BIRD_GEO"), default=True),
            geo_user_agent=get("BIRD_GEO_USER_AGENT") or "BirdHarness/0.1 (+geo)",
            nominatim_url=get("BIRD_NOMINATIM_URL"),
            photon_url=get("BIRD_PHOTON_URL"),
            ban_url=get("BIRD_BAN_URL"),
            company_url=get("BIRD_COMPANY_URL"),
            fx_url=get("BIRD_FX_URL"),
            met_url=get("BIRD_MET_URL"),
            overpass_url=get("BIRD_OVERPASS_URL"),
            holiday_zone=(get("BIRD_HOLIDAY_ZONE") or "metropole").lower(),
            tile_url=get("BIRD_TILE_URL"),
            tile_layer="ign" if (get("BIRD_TILE_LAYER") or "").lower() == "ign" else "osm",
            tile_cache_dir=get("BIRD_TILE_CACHE_DIR"),
            geo_cache_dir=get("BIRD_GEO_CACHE_DIR"),
            trusted_proxies=_proxies(get("BIRD_TRUSTED_PROXIES"), bool(get("VERCEL"))),
            local_bird_port=_local_port(get("BIRD_LOCAL_BIRD_PORT")),
        )


def _served(value: str | None) -> str:
    """BIRD_SERVED_MODEL: a registry key; anything else keeps Bird S 4B."""
    from birds.harness import models

    v = (value or "").strip().lower()
    return v if models.known(v) and v not in models.EXTERNAL_KEYS else models.DEFAULT


def _model_endpoints(env: Mapping[str, str]) -> dict:
    """The endpoints of the models other than the default one (birds/harness/models.py), configured in ``env``."""
    from birds.harness import models

    choice = _flag(env.get("BIRD_MODEL_CHOICE"), default=False)
    return {key: ep for key, m in models.REGISTRY.items()
            if key != models.DEFAULT and (key not in models.EXPLICIT_KEYS or choice)
            and (ep := models.endpoint(m, env)) is not None}


def _zone(value: str | None) -> str:
    """BIRD_QUOTA_TZ: an IANA zone; anything unknown keeps Europe/Paris."""
    from zoneinfo import ZoneInfo

    try:
        ZoneInfo(value or "Europe/Paris")
    except (KeyError, ValueError, OSError):
        return "Europe/Paris"
    return value or "Europe/Paris"


def _proxies(value: str | None, vercel: bool) -> int:
    """BIRD_TRUSTED_PROXIES (0-5); on Vercel the edge rewrites X-Forwarded-For, so one hop is trusted by default."""
    try:
        return max(0, min(5, int(value))) if value is not None else (1 if vercel else 0)
    except ValueError:
        return 1 if vercel else 0


def _local_port(value: str | None) -> int | None:
    """BIRD_LOCAL_BIRD_PORT: 8765 by default, « off » removes Bird local from the page; an unusable value keeps 8765."""
    if value is None:
        return 8765
    if value.lower() in ("off", "0", "none", "non", "false"):
        return None
    n = _num(value, 8765, int, 1024)
    return n if n <= 65535 else 8765
