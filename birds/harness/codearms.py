"""The measured arms of Bird 35B's code turns (lessons of the Unsloth study, 10/12/2026), each one switchable alone.

Every arm changes ONE thing on a code turn of a model that writes its pages freely (``models.ModelSpec.free_code``:
Bird 35B and Bird 35B Fast), so it can be measured before / after on a fixed set (CLAUDE.md, « mesuré avant /
après »). The default is today's behaviour: no arm is on until the figures say so. Bird S 4B never gets any of them
(its spec has ``free_code=False``; ``scripts/canvas_4b_fingerprint.py --check`` stays the same).

Read in ONE place, here: the environment variable ``BIRD_CODE_ARMS``, a list of arm names separated by commas or
spaces (« all » for every arm), e.g. ``BIRD_CODE_ARMS=nocut,sampling``.

    nocut      no reasoning BUDGET cut on a code turn: the reasoning is bounded by the context window (the room left
               once the prompt and the page's answer budget are counted) and by the run's time budget only. The
               repetition guard stays (a real loop is still cut). Past the time budget: the run's honest stop
               (``giveup``), never a page invented from a cut reasoning.
    sampling   the code is written with the model's own sampling for its mode: the reasoning's sampling also after
               the harness closed the reasoning (budget forcing, a continuation), no ``presence_penalty`` 1.5 on
               code, and explicit ``min_p`` 0 / ``repetition_penalty`` 1.0 (llama.cpp's own ``min_p`` default is
               0.05), on both routes (completions and chat).
    caps       the output cap raised where code is written: the chat answer, a new page and a page rewritten get
               up to ``CAPS_TOKENS``; the client keeps every request inside the served context (llm.context_limit).
    keepthink  the reasoning of the last turns that wrote the page is sent back with them (``reasoning_content``,
               rendered by the 35B's template with ``preserve_thinking``), within ``KEEP_TOKENS`` of the history
               budget; over it, the oldest reasoning goes first, before any turn.
    lean       a lean system prompt for a code turn: a stable prefix (no clock line in the system message: the date
               moves to the turn's own message), the code environment and the safety rules, short tool descriptions.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping

ENV = "BIRD_CODE_ARMS"
ARMS = ("nocut", "sampling", "caps", "keepthink", "lean")

# caps: what a code generation may ask for; the 35B Fast serves 32 768 tokens of context and the client clamps every
# request to the room the prompt leaves (llm.CompletionsClient.context_limit, read from the server at start)
CAPS_TOKENS = 32768
# nocut: the reasoning gets at most this many tokens on top of the answer (the window decides below that)
NOCUT_THINK_TOKENS = 32768
NOCUT_MIN_THINK_TOKENS = 2000  # less room than this in the window: the level's own budget stands
# the window cut the reasoning anyway (an unknown context): the answer is asked with its last characters only
NOCUT_TAIL_CHARS = 12000
# the room kept for the page itself when the window bounds the reasoning: a 1 000-line page at ~12 tokens a line
NOCUT_PAGE_TOKENS = 12000
# sampling: the maker's values the engines do not all default to
CODE_SAMPLING = {"min_p": 0.0, "repetition_penalty": 1.0}
# keepthink: reasoning sent back with the history (estimated tokens), of at most this many turns, each capped
KEEP_TOKENS = 12000
KEEP_TURNS = 2
KEEP_MSG_CHARS = 24000


def active(environ: Mapping[str, str] | None = None) -> frozenset[str]:
    """The arms switched on (``BIRD_CODE_ARMS``); unknown words are ignored."""
    raw = str((os.environ if environ is None else environ).get(ENV) or "")
    words = {w for w in re.split(r"[\s,;]+", raw.strip().lower()) if w}
    if "all" in words:
        return frozenset(ARMS)
    return frozenset(w for w in ARMS if w in words)


def on(arm: str, environ: Mapping[str, str] | None = None) -> bool:
    return arm in active(environ)


def free_model(llm) -> bool:
    """The model ``llm`` reaches NOW writes its pages freely (Bird 35B, 35B Fast); after a fallback to the 4B: no."""
    from birds.harness import models

    m = models.spec_of(llm) if llm is not None else None
    return m is not None and bool(m.free_code)


def spec_free(spec) -> bool:
    return spec is not None and bool(getattr(spec, "free_code", False))


def code_turn(cfg, llm) -> bool:
    """A code turn of the 35B: a canvas turn whose deliverable is code (turn.derive_agent sets ``canvas_kind``)."""
    return getattr(cfg, "canvas_kind", "") == "code" and free_model(llm)


def applies(arm: str, cfg, llm, environ: Mapping[str, str] | None = None) -> bool:
    """``arm`` is on and this generation belongs to a code turn of the 35B."""
    return on(arm, environ) and code_turn(cfg, llm)


def sampling(base: Mapping | None) -> dict:
    """The body fields of a code generation under « sampling »: the mode's own values, no presence penalty, min_p 0
    and repetition_penalty 1.0 said explicitly."""
    out = dict(base or {})
    if "presence_penalty" in out:
        out["presence_penalty"] = 0.0
    return {**out, **CODE_SAMPLING}


def think_room(llm, prompt: str, answer_tokens: int) -> int | None:
    """« nocut »: the reasoning characters the context window leaves once the prompt and the answer are counted;
    None when the window is unknown (only the time budget bounds the reasoning then)."""
    ctx = None
    for c in (llm, getattr(llm, "current", None)):  # a TurnClient: also the client really reached
        for name in ("context_limit", "served_context"):  # learnt from the engine, or said by the deployment
            v = getattr(c, name, None) if c is not None else None
            if isinstance(v, int) and not isinstance(v, bool) and v > 0:
                ctx = v if ctx is None else min(ctx, v)
    if not isinstance(ctx, int) or ctx <= 0:
        return None
    cpt = getattr(llm, "chars_per_token", None) or 3.0
    tokens = ctx - int(len(prompt) / cpt) - min(int(answer_tokens), NOCUT_PAGE_TOKENS) - 64
    if tokens < NOCUT_MIN_THINK_TOKENS:
        return 0
    return int(min(tokens, NOCUT_THINK_TOKENS) * cpt)


def window_tail(text: str) -> str:
    """« nocut »: the last ``NOCUT_TAIL_CHARS`` of a reasoning the window cut, from the start of a line or sentence
    (the end of a reasoning holds its plan; the whole of it no longer fits next to the page)."""
    s = (text or "").replace("<think>", "")
    if len(s) <= NOCUT_TAIL_CHARS:
        return text or ""
    tail = s[-NOCUT_TAIL_CHARS:]
    marks = [i for i in (tail.find("\n"), tail.find(". ")) if i >= 0]
    cut = min(marks) if marks else -1
    return tail[cut + 1 :].lstrip() if 0 <= cut < len(tail) // 4 else tail


def _first_sentence(text: str) -> str:
    s = " ".join(str(text or "").split())
    m = re.search(r"(?<=[.!?])\s", s)
    return s[: m.start()] if m else s


def short_tools(tools: list) -> list:
    """« lean »: the tool block with one sentence per tool and no per-parameter prose (types, enums, bounds and the
    required list stay: the harness validates every call against its own full schema, unchanged)."""
    out = []
    for t in tools or []:
        fn = dict((t or {}).get("function") or {})
        if not fn:
            out.append(t)
            continue
        params = dict(fn.get("parameters") or {})
        props = {k: {a: b for a, b in dict(v or {}).items() if a != "description"}
                 for k, v in dict(params.get("properties") or {}).items()}  # fmt: skip
        if props:
            params["properties"] = props
        fn["description"] = _first_sentence(fn.get("description", ""))
        if params:
            fn["parameters"] = params
        out.append({**t, "function": fn})
    return out
