"""Bird local: which Mode Réflexion levels the person's model server can really hold. One table, no case by case.

A level asks for room in the model's context and for time. Both are computed here from the harness's own budgets,
never typed by hand:

    context needed = the prompt (system, routed tool block, date, the request: PROMPT_TOKENS, measured)
                   + one tool result at its cap (Config.max_result_chars)
                   + the previous answer (max_tokens: a follow-up keeps it)
                   + the generation (max_tokens + the level's reasoning budget, reflexion.Level.think_tokens)
                   + the draft sent back once (a self-check or a review: max_tokens)
    time needed    = the output tokens of the generations above / the measured decode speed ≤ the request budget

The Mode Agent team needs the context of its longest writer prompt (sources of a long task, the conversation digest,
one version with its reasoning: birds/harness/crew.py) and the speed to write that version between the end of the
brief and the end of the drafts. Colibri is always allowed: it is the floor (the client still bounds max_tokens to
the context, birds/harness/llm.py). « Auto » is always offered: the model then chooses among the allowed levels.

``LocalModel`` measures the server: its context at start and at each reconnection (vLLM ``/v1/models`` →
``max_model_len``; llama.cpp ``/props`` → ``n_ctx``), and its decode speed (one short generation at start, then every
real generation of at least MIN_SPEED_TOKENS). Nothing here runs without Bird local: the hosted deployment never
builds a ``LocalModel`` and nothing changes there. Measures and thresholds: docs/measures/local-reflexion-2026-11-29.md.
"""

from __future__ import annotations

import functools
import math
import statistics
import threading
import time
from dataclasses import dataclass, field

from birds.harness import reflexion as rx

# Measured (scripts/local_levels.py, 29/11/2026): first prompt of a turn for the 938 phrases of the trigger bench and
# the reflexion cases, rendered by the harness, counted with Bird's tokenizer: p50 1 282, p95 1 607, max 3 811 (a web
# page made in the canvas, its own long prompt). The 95th percentile, rounded up.
PROMPT_TOKENS = 1_600
CHARS_PER_TOKEN = 3.5  # birds.harness.history: conservative for French (3.64 measured on answers_fr.json)
HISTORY_FLOOR = 512  # tokens of history kept at the very least (the newest turn is always kept, capped to this)
MIN_SPEED_TOKENS = 32  # a generation this long or longer measures the decode speed
SPEED_SAMPLES = 5  # the median of the last ones
REFRESH_S = 30.0  # /api/health re-reads the context at most this often (a restarted server, another --max-model-len)


def _tokens(chars: int) -> int:
    return int(math.ceil(chars / CHARS_PER_TOKEN))


def tool_result_tokens() -> int:
    from birds.harness.config import Config

    return _tokens(Config.max_result_chars)


@dataclass(frozen=True)
class Need:
    key: str
    context: int  # tokens of context the level needs at its fattest
    output: int  # output tokens it may generate in the worst case (time = output / speed)


def needs(max_tokens: int) -> list[Need]:
    """The table: one row per level, in order, from the harness's own budgets."""
    rows = []
    base = PROMPT_TOKENS + tool_result_tokens() + max_tokens  # prompt, one tool result, the previous answer
    for key, lv in rx.LEVELS.items():
        gen = max_tokens + lv.think_tokens
        # the draft goes back once (a check, the model's own self-check). Hirondelle's row has no redo: where
        # Faucon does not fit, Hirondelle runs without its checks (reflexion.lean), so it still fits an 8 k context
        redo = max_tokens if (lv.checks or lv.review or lv.critic) and key != "hirondelle" else 0
        rows.append(Need(key, base + gen + redo, gen + redo))
    return rows


def team_need() -> tuple[int, float]:
    """(context, decode tokens/s) the Mode Agent team needs: its longest writer prompt, and one version with its
    reasoning written between the end of the brief and the end of the drafts (crew.BRIEF_S → crew.DRAFTS_END_S)."""
    from birds.harness import crew

    draft = crew.DRAFT_TOKENS + crew.DRAFT_THINK_TOKENS
    context = PROMPT_TOKENS + _tokens(crew.LONG_TOTAL_CAP) + _tokens(crew.Crew.HISTORY_CAP) + draft
    return context, draft / (crew.DRAFTS_END_S - crew.BRIEF_S)


@dataclass
class Fit:
    context: int | None
    speed: float | None  # decode tokens per second, measured; None until measured
    levels: tuple[str, ...]  # allowed, in order (a prefix of reflexion.KEYS)
    agent: bool
    off: dict = field(default_factory=dict)  # level -> {"why": "context" | "speed", ...}
    agent_why: str = ""  # "context" | "speed" | "unmeasured" | "level" when the team is not allowed

    @property
    def limited(self) -> bool:
        return len(self.levels) < len(rx.KEYS) or not self.agent


def fit(context: int | None, speed: float | None, *, max_tokens: int, max_seconds: float) -> Fit:
    """What this server can hold. Unknown context: no context rule; unknown speed: no time rule (the team excepted,
    which waits for a measure). Allowed levels are always a prefix: a level that needs more never fits where a
    smaller one does not."""
    allowed: list[str] = []
    off: dict = {}
    for row in needs(max_tokens):
        why = None
        if row.key == "colibri":
            pass  # the floor
        elif context is not None and row.context > context:
            why = "context"
        elif speed and row.output / speed > max_seconds:
            why = "speed"
        elif off:  # the needs grow with the level: never a bigger level where a smaller one is out
            why = next(iter(off.values()))["why"]
        if why is None:
            allowed.append(row.key)
        else:
            off[row.key] = {"why": why, "need": row.context, "seconds": round(row.output / speed) if speed else None}
    t_ctx, t_speed = team_need()
    agent_why = ""
    if "albatros" not in allowed:
        agent_why = "level"
    elif context is not None and context < t_ctx:
        agent_why = "context"
    elif not speed:
        agent_why = "unmeasured"
    elif speed < t_speed:
        agent_why = "speed"
    return Fit(context, speed, tuple(allowed), not agent_why, off, agent_why)


def within(key: str, levels) -> str:
    """A level the policy allows: the one asked, else the nearest allowed below it (Colibri at the very least).
    « auto » stays « auto »: the model then chooses among ``levels``."""
    if key == "auto" or not levels or key in levels:
        return key
    order = list(rx.KEYS)
    i = order.index(key) if key in order else 0
    below = [k for k in levels if k in order and order.index(k) <= i]
    return below[-1] if below else levels[0]


def history_budget(fitted: Fit, level: str, *, max_tokens: int, history_tokens: int, msg_cap_tokens: int):
    """(history tokens, one message's cap) for a turn at ``level`` (« auto »: the biggest level allowed): what the
    context leaves once the prompt, a tool result and the level's generations are counted. None: no change."""
    if fitted.context is None:
        return None
    key = fitted.levels[-1] if level == "auto" else level
    row = next((r for r in needs(max_tokens) if r.key == key), None)
    if row is None:
        return None
    room = fitted.context - (row.context - max_tokens)  # the previous answer's share is the history itself
    hist = max(HISTORY_FLOOR, min(history_tokens, room))
    return hist, max(HISTORY_FLOOR, min(msg_cap_tokens, hist))


# ---------------------------------------------------------------- measuring the person's model server


def read_context(models_body: dict | None, props_body: dict | None, model: str | None,
                 ps_body: dict | None = None) -> tuple[int | None, str]:  # fmt: skip
    """(context, where it was read): vLLM's ``max_model_len`` for the served model, else llama.cpp's ``n_ctx``
    (``/props``: per slot, the real one; never ``n_ctx_train``, the training context, larger than what was started),
    else Ollama's ``context_length`` of the loaded model (``/api/ps``: the one it runs with, not the model's maximum).
    Nothing said (LM Studio, an older server): None, no rule on the context until a refusal tells it (llm.py)."""
    if isinstance(ps_body, dict):
        for m in ps_body.get("models") or []:
            if isinstance(m, dict) and (model is None or model in (m.get("name"), m.get("model"))):
                v = m.get("context_length")
                if isinstance(v, int) and not isinstance(v, bool) and v > 0:
                    return v, "ollama"
    if isinstance(props_body, dict):
        for src in (props_body, props_body.get("default_generation_settings")):
            seq = src.get("n_ctx_per_seq") if isinstance(src, dict) else None
            if type(seq) is int and seq > 0:
                return seq, "llama.cpp"
    for m in (models_body or {}).get("data", []) if isinstance(models_body, dict) else []:
        if isinstance(m, dict) and (model is None or m.get("id") == model):
            v = m.get("max_model_len")
            if type(v) is int and v > 0:
                return v, "vllm"
    if isinstance(props_body, dict):
        dg = props_body.get("default_generation_settings")
        for v in ((dg or {}).get("n_ctx") if isinstance(dg, dict) else None, props_body.get("n_ctx")):
            if type(v) is int and v > 0:
                return v, "llama.cpp"
    return None, ""


def decode_speed(out: dict) -> float | None:
    """Decode tokens per second of one generation (first token excluded), or None when it is too short to say."""
    n = out.get("completion_tokens")
    busy, first = out.get("busy_seconds"), out.get("first_token_seconds")
    if not isinstance(n, int) or n < MIN_SPEED_TOKENS or not busy or first is None or busy - first <= 0.05:
        return None
    return round((n - 1) / (busy - first), 1)


class LocalModel:
    """The person's model server as Bird local sees it: context, speed, and the levels they allow."""

    def __init__(self, base_url: str, model: str | None, api_key: str | None = None, *, max_tokens: int = 1536,
                 max_seconds: float = 240.0, transport=None):  # fmt: skip
        self.base_url, self.model, self.api_key, self.transport = base_url.rstrip("/"), model, api_key, transport
        self.max_tokens, self.max_seconds = max_tokens, max_seconds
        self.context: int | None = None
        self.source = ""
        self.learnt: int | None = None  # a smaller context read from a refusal (llm.context_limit)
        self.speeds: list[float] = []
        self.checked_at = -1e9
        self.reachable = True
        self.restarted = False  # a new start seen by probe_context: the background refresh measures the speed again
        self._lock = threading.Lock()
        self._busy = False
        self.llm = None

    # ---- reading the server
    def _get(self, http, url: str):
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        try:
            r = http.get(url, headers=headers)
        except Exception:  # noqa: BLE001 - unreachable: the caller says so
            return None, False
        if r.status_code >= 300:
            return None, True
        try:
            return r.json(), True
        except ValueError:
            return None, True

    def probe_context(self, timeout: float = 4.0) -> int | None:
        """Read the context from the server (vLLM first, then llama.cpp). Keeps the last value when it does not
        answer; False reachability is remembered so the next answer counts as a reconnection."""
        import httpx

        root = self.base_url[: -len("/v1")] if self.base_url.endswith("/v1") else self.base_url
        with httpx.Client(timeout=timeout, transport=self.transport, trust_env=False, follow_redirects=False) as http:
            models, up = self._get(http, self.base_url + "/models")
            ctx, src = read_context(models, None, self.model)
            if ctx is None and up:
                props, _ = self._get(http, root + "/props")
                ctx, src = read_context(models, props, self.model)
            if ctx is None and up:
                ps, _ = self._get(http, root + "/api/ps")
                ctx, src = read_context(None, None, self.model, ps)
        self.current_context()  # a refusal llm.py learnt since the last read: kept unless the server restarted
        was_down = not self.reachable
        with self._lock:
            self.reachable, self.checked_at = up, time.monotonic()
            # another start of the server (seen down, or another context): what an old refusal said no longer holds,
            # and the speed is measured again (perhaps another card or other settings)
            restarted = (up and was_down) or (ctx is not None and self.context is not None and ctx != self.context)
            if ctx is not None:
                if ctx != self.context:
                    self.learnt = None
                self.context, self.source = ctx, src
            if restarted:
                self.speeds.clear()
            self.restarted = self.restarted or restarted
        if self.llm is not None and ctx is not None:
            self.llm.context_limit = ctx if self.learnt is None else min(ctx, self.learnt)
        return ctx

    def probe_speed(self, generate=None) -> float | None:
        """One short generation (48 tokens, temperature 0): the decode speed before the first message."""
        gen = generate or (self.llm.generate if self.llm is not None else None)
        if gen is None:
            return None
        try:
            out = gen("Bird local : compte de un à cinquante, en lettres.", 48, [], extra={"temperature": 0})
        except Exception:  # noqa: BLE001 - not measured: the first real exchange measures it
            return None
        return self.observe(out)

    def observe(self, out) -> float | None:
        if not isinstance(out, dict):
            return None
        v = decode_speed(out)
        if v is not None:
            with self._lock:
                self.speeds = (self.speeds + [v])[-SPEED_SAMPLES:]
        return v

    def attach(self, llm) -> None:
        """Watch ``llm``: each generation measures the speed, a refusal's context is learnt, the probed context bounds
        every request (llm.context_limit)."""
        self.llm = llm
        if self.context is not None:
            llm.context_limit = self.context
        original = llm.generate

        @functools.wraps(original)
        def generate(*a, **kw):
            out = original(*a, **kw)
            self.observe(out)
            return out

        llm.generate = generate

    def refresh(self) -> None:
        """At most every REFRESH_S, in the background: the context again (a restarted server), and the speed again
        after a reconnection. Never blocks /api/health."""
        with self._lock:
            if self._busy or time.monotonic() - self.checked_at < REFRESH_S:
                return
            self._busy = True

        def run():
            try:
                self.probe_context()
                if self.restarted and self.reachable:
                    self.restarted = False
                    self.probe_speed()
            finally:
                with self._lock:
                    self._busy = False

        threading.Thread(target=run, name="bird-local-capacity", daemon=True).start()

    # ---- the policy
    @property
    def speed(self) -> float | None:
        with self._lock:
            return statistics.median(self.speeds) if self.speeds else None

    def current_context(self) -> int | None:
        learnt = getattr(self.llm, "context_limit", None) if self.llm is not None else None
        if isinstance(learnt, int) and learnt > 0 and (self.context is None or learnt < self.context):
            self.learnt = learnt
        if self.context is None:
            return self.learnt
        return min(self.context, self.learnt) if self.learnt else self.context

    def fit(self) -> Fit:
        return fit(self.current_context(), self.speed, max_tokens=self.max_tokens, max_seconds=self.max_seconds)

    def public(self) -> dict:
        """What /api/health says (the page greys the levels out and says why): never a URL, never the model path."""
        f = self.fit()
        return {
            "context": f.context,
            "context_source": self.source or None,
            "tokens_per_s": f.speed,
            "levels": list(f.levels),
            "agent": f.agent,
            "agent_why": f.agent_why or None,
            "off": f.off,
        }
