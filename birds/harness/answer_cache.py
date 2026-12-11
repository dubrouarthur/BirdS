"""An exact memo of the model's calls, for the questions many people ask the same day (« météo Paris »).

Not a cache of answers to questions: a wrapper around the one ``CompletionsClient`` of the hosted model that keeps,
for a day, what the model generated for an exact input. The key covers everything the model reads (prompt or
messages, the day's date in the system prompt, the reasoning level, the language, max_tokens, stop, temperature,
and the **tool results** already in the prompt): the first call (the choice of tools) can be replayed, the tools
then really run (with the shared L2 of birds/harness/toolcache.py), and the final call only matches when the data
are identical. The model still decides; the data are exactly as fresh as without the memo. At temperature 0 a
replay is a valid greedy sample.

Modes (``BIRD_ANSWER_CACHE``): ``off`` (default), ``shadow`` (keys computed, potential hits and agreement counted,
nothing served: only an 8-byte HMAC of each output is stored) and ``on``.

Privacy, by construction:

- only eligible turns (decided by the server before the run, ``begin``): the hosted model's first turn, without an
  attachment, image, canvas, personal instructions, place, team, plan, confirmation, Studio, API, temporary chat or
  regeneration;
- written only after the turn, and only when every tool it used is public (``PUBLIC_TOOLS``), no step failed or was
  flagged, every call ended normally, and at least ``k`` distinct people asked it that day (``BIRD_CACHE_K``, 2:
  written at the 2nd, served from the 3rd);
- store keys are HMACs under the server's key; values are sealed with AES-GCM under a **convergent** key derived
  from the exact input: a dump of the store reveals nothing to whoever does not already know the exact question;
- they expire at the next midnight in Paris (the prompt's date changes) and with ``BIRD_CACHE_EPOCH``; two distinct
  people regenerating after a replay delete the entries.

docs/CACHES.md. Counters (``STATS``) feed birds/web/repeat_stats.py.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from birds.harness.toolcache import Breaker

VERSION = "v1"
MAX_VALUE = 64 * 1024
READ_TIMEOUT_S = 0.15
ZONE = "Europe/Paris"
MODES = ("off", "shadow", "on")

# tools whose results come from public sources only (a turn using anything else is never written)
PUBLIC_TOOLS = frozenset({
    "web_search", "read_page", "lookup_entity", "get_weather", "convert_currency", "work_calendar",
    "get_statistics", "find_papers", "find_commune", "get_quote", "plot_function", "route_travel",
    "water_quality", "about_bird", "make_chart", "find_demarche", "air_quality", "natural_risks",
    "energy_label",  # find_medicine is left out on purpose: a health lookup is never memoized
    "find_school",  # fuel_prices is left out on purpose: prices move every ten minutes and the place may be an address
})  # fmt: skip

STATS: Counter = Counter()  # "memo:<event>" -> n (flushed by birds/web/repeat_stats.py)
_STATS_LOCK = threading.Lock()
_TURN: ContextVar[Turn | None] = ContextVar("bird_answer_turn", default=None)


def count(event: str, n: int = 1) -> None:
    with _STATS_LOCK:
        STATS[f"memo:{event}"] += n


@dataclass
class Turn:
    """One chat turn as the server saw it before the run (set in the worker thread with ``begin``)."""

    eligible: bool
    why: str = ""  # why not, for the counters (a stable code, never the request)
    requester: str = ""  # the day's fingerprint of the person (quota.fingerprint, or a hashed account id)
    writable: bool = False  # the page said the chat is not temporary (older pages say nothing: never written)
    fresh: bool = False  # « Régénérer »: the memo is not read
    first: bool = True
    day: str = ""
    closed: bool = False  # the turn's answer is out: later calls (next steps) go straight to the model
    # what « the same question » is for k-anonymity: an HMAC of the normalized question set by the server (one-off
    # calls such as a first probe of the router must not make the same question look like another one)
    topic: str = ""
    calls: list = field(default_factory=list)  # [{"key", "skey", "seal", "out", "finish", "hit"}]
    hits: int = 0
    saved: dict = field(default_factory=lambda: {"prompt_tokens": 0, "completion_tokens": 0, "busy_seconds": 0.0})


def eligibility(*, hosted: bool, first: bool, attachments: int = 0, images: int = 0, canvas: bool = False,
                personal: bool = False, home: bool = False, agent: str = "auto", plan: bool = False,
                resume: bool = False, studio: bool = False, api: bool = False, temporary: bool | None = None,
                fresh: bool = False, confirm: bool = False) -> tuple[bool, str]:  # fmt: skip
    """(eligible, why not) for a turn, from what the request says before anything runs."""
    checks = (
        (hosted, "not_hosted"), (not api, "api"), (not studio, "studio"), (first, "history"),
        (not attachments, "attachment"), (not images, "image"), (not canvas, "canvas"), (not personal, "personal"),
        (not home, "home"), (agent != "on", "team"), (not plan, "plan"), (not resume, "resume"),
        (temporary is not True, "temporary"), (not fresh, "fresh"), (not confirm, "confirm"),
    )  # fmt: skip
    for ok, why in checks:
        if not ok:
            return False, why
    return True, ""


def begin(turn: Turn | None):
    """The turn of this thread (the chat worker), or None: every call then goes straight to the model."""
    return _TURN.set(turn)


def end(token) -> None:
    try:
        _TURN.reset(token)
    except ValueError:
        _TURN.set(None)


def current() -> Turn | None:
    return _TURN.get()


def day_of(now: float) -> str:
    return datetime.fromtimestamp(now, ZoneInfo(ZONE)).strftime("%Y-%m-%d")


def ttl_to_midnight(now: float) -> int:
    """Seconds to the next midnight in Paris (the date in the system prompt changes then), 24 h at most."""
    zone = ZoneInfo(ZONE)
    t = datetime.fromtimestamp(now, zone)
    nxt = datetime(t.year, t.month, t.day, tzinfo=zone) + timedelta(days=1)
    return max(60, min(86400, int(nxt.timestamp() - now)))


def canonical(route: str, model: str, host: str, revision: str, payload: dict) -> bytes:
    """The exact input of one call, as bytes: what the key and the sealing key are derived from."""
    extra = {k: v for k, v in (payload.get("extra") or {}).items() if k != "cache_salt"}  # per conversation
    doc = {"route": route, "model": model, "host": host, "rev": revision, **{k: v for k, v in payload.items()
           if k != "extra"}, "extra": extra}  # fmt: skip
    return json.dumps(doc, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")


class Memo:
    """The wrapper: ``generate`` and ``chat`` as the client's, every other attribute delegated to it."""

    _OWN = frozenset({"inner", "mode", "k", "breaker", "_k_key", "_k_enc", "_k_dig", "_k_req", "epoch", "host",
                      "revision", "wall", "sleep", "_pool", "pace"})  # fmt: skip

    def __init__(self, inner, store, secret: bytes, *, mode: str = "shadow", k: int = 2, epoch: str = "0",
                 revision: str = "", wall=time.time, sleep=time.sleep, monotonic=time.monotonic,
                 background: bool = True, pace: bool = True):  # fmt: skip
        object.__setattr__(self, "inner", inner)
        self.mode = mode if mode in MODES else "off"
        self.k, self.epoch, self.revision = max(1, int(k)), str(epoch or "0")[:16], revision or ""
        self.breaker = Breaker(store, monotonic=monotonic)
        self._k_key = hmac.new(secret, b"bird|memo|key", hashlib.sha256).digest()
        self._k_enc = hmac.new(secret, b"bird|memo|enc", hashlib.sha256).digest()
        self._k_dig = hmac.new(secret, b"bird|memo|digest", hashlib.sha256).digest()
        self._k_req = hmac.new(secret, b"bird|memo|requester", hashlib.sha256).digest()
        url = str(getattr(inner, "url", "") or "")
        self.host = url.split("/")[2] if url.count("/") >= 2 else ""
        self.wall, self.sleep, self.pace = wall, sleep, pace
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="bird-memo") if background else None

    # ---- delegation (the other pass's call merging, capacity, probes: all reach the real client)
    def __getattr__(self, name):
        return getattr(object.__getattribute__(self, "inner"), name)

    def __setattr__(self, name, value):
        if name in Memo._OWN:
            object.__setattr__(self, name, value)
        else:
            setattr(self.inner, name, value)

    # ---- keys and sealing
    def _keys(self, data: bytes) -> tuple[str, str, bytes]:
        h = hmac.new(self._k_key, data, hashlib.sha256).hexdigest()
        seal = hmac.new(self._k_enc, data, hashlib.sha256).digest()  # HKDF-extract-like: convergent, input-bound
        from birds.harness import cachepolicy

        # the « answers » kind's purge epoch in the key: « Vider le cache » in the console makes every memo unreadable
        return h, f"am:{VERSION}:{self.epoch}.{cachepolicy.EPOCHS.of('answers')}:{h[:40]}", seal

    def _digest(self, text: str) -> str:
        return hmac.new(self._k_dig, text.encode("utf-8"), hashlib.sha256).hexdigest()[:16]

    @staticmethod
    def seal(key: bytes, payload: dict) -> str:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        nonce = os.urandom(12)
        raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        import base64

        return base64.b64encode(nonce + AESGCM(key).encrypt(nonce, raw, b"bird-memo-v1")).decode("ascii")

    @staticmethod
    def unseal(key: bytes, blob) -> dict | None:
        import base64

        from cryptography.exceptions import InvalidTag
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        if not isinstance(blob, str):
            return None
        try:
            raw = base64.b64decode(blob)
            out = json.loads(AESGCM(key).decrypt(raw[:12], raw[12:], b"bird-memo-v1"))
            return out if isinstance(out, dict) else None
        except (InvalidTag, ValueError, TypeError):
            return None

    # ---- the two routes
    def generate(self, prompt: str, max_tokens: int, stop: list[str], *, on_token=None, on_status=None,
                 deadline=None, extra=None, cancel=None, think_limit=None, **kw) -> dict:  # fmt: skip
        call = dict(on_token=on_token, on_status=on_status, deadline=deadline, extra=extra, cancel=cancel, **kw)
        if think_limit is not None:
            call["think_limit"] = think_limit
        turn = _TURN.get()
        if (
            turn is None or turn.closed or self.mode == "off" or kw
            or (getattr(prompt, "chat", None) or {}).get("images")  # pixels are not in the key: never replayed
        ):  # internal routes (_body, _url) and turns outside the memo
            return self.inner.generate(prompt, max_tokens, stop, **call)
        payload = {"prompt": prompt, "max_tokens": max_tokens, "stop": list(stop or []),
                   "temperature": getattr(self.inner, "temperature", None), "think_limit": think_limit,
                   "extra": extra or {}}  # fmt: skip
        return self._call("completions", payload, turn, on_token, cancel,
                          lambda: self.inner.generate(prompt, max_tokens, stop, **call))  # fmt: skip

    def chat(self, messages: list[dict], max_tokens: int, *, on_token=None, thinking=False, extra=None, cancel=None,
             **kw) -> dict:  # fmt: skip
        turn = _TURN.get()
        fn = self.inner.chat

        def run():
            return fn(messages, max_tokens, on_token=on_token, thinking=thinking, extra=extra, cancel=cancel, **kw)

        if turn is None or turn.closed or self.mode == "off":
            return run()
        payload = {"messages": messages, "max_tokens": max_tokens, "enable_thinking": bool(thinking),
                   "temperature": getattr(self.inner, "temperature", None), "extra": extra or {}}  # fmt: skip
        return self._call("chat", payload, turn, on_token, cancel, run)

    def _call(self, route: str, payload: dict, turn: Turn, on_token, cancel, run) -> dict:
        from birds.harness import cachepolicy

        if turn.first:
            cachepolicy.EPOCHS.refresh()  # a purge from the console (at most one store read every 30 s)
        data = canonical(route, getattr(self.inner, "model", ""), self.host, f"{self.revision}|{self.epoch}", payload)
        h, skey, seal = self._keys(data)
        rec = {"key": h, "skey": skey, "seal": seal, "out": None, "finish": None, "hit": False}
        turn.calls.append(rec)
        found = None
        if turn.eligible and not turn.fresh and turn.first:
            rows = self.breaker.run([["GET", skey]])
            found = self.unseal(seal, rows[0]) if rows and rows[0] is not None else None
            count("lookup")
            if found is not None:
                count("hit_potential")
                count("busy_ms_avoidable", int(1000 * float(found.get("b") or 0.0)))
        if found is not None and self.mode == "on" and isinstance(found.get("text"), str):
            out = self._replay(found, on_token, cancel)
            rec.update(out=out, finish="stop", hit=True)
            turn.hits += 1
            turn.saved["prompt_tokens"] += int(found.get("pt") or 0)
            turn.saved["completion_tokens"] += int(found.get("ct") or 0)
            turn.saved["busy_seconds"] += float(found.get("b") or 0.0)
            count("hit")
            return out
        out = run()
        rec.update(out=out, finish=out.get("finish_reason"))
        if turn.first:
            count("busy_ms_first", int(1000 * float(out.get("busy_seconds") or 0.0)))
        if found is not None:  # shadow (or a record without text): would the replay have been the same answer?
            count("agree" if found.get("d") == self._digest(out.get("text") or "") else "disagree")
        return out

    # ---- a replay, at a natural pace
    def _replay(self, found: dict, on_token, cancel) -> dict:
        from birds.harness.llm import Cancelled

        text = found["text"]
        cut = text.find("</think>")
        think_end = cut + len("</think>") if cut >= 0 else 0
        total = min(2.0, max(0.4, 0.35 + 0.002 * (len(text) - think_end) + 0.0005 * think_end))
        t0 = time.monotonic()
        first = None
        if on_token is not None:
            pieces, i, n = [], 0, 0
            while i < len(text):
                size = 3 + (n % 4)  # 3 to 6 characters
                pieces.append(text[i : i + size])
                i, n = i + size, n + 1
            weights = [0.25 if j < think_end else 1.0 for j in range(0, len(text), 1)]
            budget = max(0.0, total - 0.12)
            whole = sum(weights) or 1.0
            if self.pace:
                self.sleep(0.12)
            pos = 0
            for piece in pieces:
                if cancel is not None and cancel.is_set():
                    raise Cancelled
                on_token(piece)
                if first is None:
                    first = time.monotonic() - t0
                w = sum(weights[pos : pos + len(piece)])
                pos += len(piece)
                if self.pace:
                    self.sleep(budget * w / whole)
        if cancel is not None and cancel.is_set():
            raise Cancelled
        return {
            "text": text,
            "prompt_tokens": 0,  # no GPU work: the meter counts 0 Wh for this call (what it saved: Turn.saved)
            "completion_tokens": 0,
            "cached_tokens": 0,
            "prompt_chars": int(found.get("pc") or 0),
            "completion_chars": len(text),
            "seconds": round(time.monotonic() - t0, 3),
            "busy_seconds": 0.0,
            "first_token_seconds": round(first, 3) if first is not None else None,
            "wake_attempts": 0,
            "finish_reason": "stop",
            "memo": True,
        }

    # ---- after the turn
    def finish(self, turn: Turn | None, run=None, *, plain: bool = False, cancelled: bool = False,
               now: float | None = None) -> str:  # fmt: skip
        """Decide (now) whether the turn's calls may be written, then write them in the background. Returns why not
        ("" when written or queued), for the counters and the tests."""
        if turn is None or self.mode == "off" or not turn.calls:
            return "none"
        turn.closed = True
        calls = list(turn.calls)
        now = self.wall() if now is None else now
        if turn.fresh:
            self._background(lambda: self._regenerated(turn, calls, now))
            return "fresh"
        why = self.writable(turn, run, plain=plain, cancelled=cancelled, calls=calls)
        if why:
            count(f"skip_{why}")
            return why
        self._background(lambda: self._write(turn, calls, now))
        return ""

    def writable(self, turn: Turn, run, *, plain: bool, cancelled: bool, calls: list | None = None) -> str:
        calls = turn.calls if calls is None else calls
        if not turn.eligible:
            return turn.why or "ineligible"
        if not turn.writable:
            return "no_temporary_field"
        if cancelled:
            return "cancelled"
        if not plain or run is None or getattr(run, "stop_reason", "") != "answer":
            return "not_plain"
        for step in getattr(run, "steps", []) or []:
            if step.tool not in PUBLIC_TOOLS:
                return "tool"
            if step.tool == "get_weather" and not str((step.arguments or {}).get("place") or "").strip():
                return "tool"  # the weather « here »: a position, not a named place
            if step.error or step.decision != "allow" or "possible_injection" in (step.flags or []):
                return "step"
        if all(c["hit"] for c in calls):
            return "replayed"  # nothing new to write
        for c in calls:
            if c["out"] is None or c["finish"] not in ("stop", None):
                return "finish"
            if len((c["out"].get("text") or "").encode("utf-8")) > MAX_VALUE:
                return "size"
        return ""

    def requester_key(self, turn: Turn, first_key: str) -> str:
        return hmac.new(self._k_req, f"{turn.requester}|{first_key}".encode(), hashlib.sha256).hexdigest()[:16]

    def _write(self, turn: Turn, calls: list, now: float) -> None:
        from birds.harness import cachepolicy

        first = turn.topic or calls[0]["key"]
        day, ttl = turn.day or day_of(now), ttl_to_midnight(now)
        expire = int(now + ttl)
        rk, kk = f"ar:{day}:{self.requester_key(turn, first)}", f"ak:{day}:{first[:16]}"
        got = self.breaker.run([["INCRBY", rk, 1], ["EXPIREAT", rk, expire]])
        if got is None:
            return
        if int(got[0]) == 1:  # a new person asking this today
            got = self.breaker.run([["INCRBY", kk, 1], ["EXPIREAT", kk, expire]])
        else:
            got = self.breaker.run([["GET", kk]])
        if not got or got[0] is None or int(got[0]) < self.k:
            count("skip_k")
            return
        cmds = []
        others = [c["skey"] for c in calls[1:]]
        for i, c in enumerate(calls):
            out = c["out"] or {}
            body = {"d": self._digest(out.get("text") or ""), "b": float(out.get("busy_seconds") or 0.0),
                    "pt": int(out.get("prompt_tokens") or 0), "ct": int(out.get("completion_tokens") or 0),
                    "pc": int(out.get("prompt_chars") or 0)}  # fmt: skip
            if c["hit"]:
                continue
            if self.mode == "on":
                body["text"] = out.get("text") or ""
            if i == 0:
                body["next"] = others  # store keys only: what to delete after regenerations
            cmds.append(["SET", c["skey"], self.seal(c["seal"], body), "EX", ttl])
            cmds.append(cachepolicy.note_write("answers"))
        for j in range(0, len(cmds), 32):
            if self.breaker.run(cmds[j : j + 32]) is not None:
                count("write", len(cmds[j : j + 32]))

    def _regenerated(self, turn: Turn, calls: list, now: float) -> None:
        """« Régénérer » after what may have been a replay: two distinct people doing so delete the entries."""
        calls = calls[:32]
        rows = self.breaker.run([["GET", c["skey"]] for c in calls])
        if not rows:
            return
        keys: list[str] = []
        for c, blob in zip(calls, rows, strict=False):
            found = self.unseal(c["seal"], blob) if blob is not None else None
            if found is not None:
                keys += [c["skey"], *[k for k in (found.get("next") or []) if isinstance(k, str) and k.startswith("am:")]]
        if not keys:
            return
        count("fresh_after_hit")
        topic = turn.topic or calls[0]["key"]
        day, expire = turn.day or day_of(now), int(now + ttl_to_midnight(now))
        rk, gk = f"gr:{day}:{self.requester_key(turn, topic)}", f"ag:{day}:{topic[:16]}"
        got = self.breaker.run([["INCRBY", rk, 1], ["EXPIREAT", rk, expire]])
        if not got or int(got[0]) != 1:
            return
        got = self.breaker.run([["INCRBY", gk, 1], ["EXPIREAT", gk, expire]])
        if got and int(got[0]) >= 2:
            self.breaker.run([["DEL", k] for k in list(dict.fromkeys(keys))[:32]])
            count("evicted")

    def _background(self, fn) -> None:
        if self._pool is None:
            fn()
        else:
            self._pool.submit(fn)

    def flush(self) -> None:
        if self._pool is not None:
            self._pool.shutdown(wait=True)
            object.__setattr__(self, "_pool", ThreadPoolExecutor(max_workers=1, thread_name_prefix="bird-memo"))


def wrap(llm, s, *, store=None):
    """The hosted model's client, wrapped when ``BIRD_ANSWER_CACHE`` is shadow or on and a cache store exists."""
    mode = (getattr(s, "answer_cache", "off") or "off").lower()
    if mode not in ("shadow", "on"):
        return llm
    if store is None:
        from birds.harness import toolcache

        store = toolcache.store_from(s, timeout=READ_TIMEOUT_S)
    if store is None:
        return llm
    memo = Memo(llm, store, s.signing_secret, mode=mode, k=getattr(s, "cache_k", 2),
                epoch=getattr(s, "cache_epoch", "0"), revision=os.environ.get("BIRD_MODEL_REVISION", ""))  # fmt: skip
    from birds.harness import cachepolicy

    if cachepolicy.EPOCHS.runner is None:  # the purge epochs (« Vider le cache ») live in the same store
        cachepolicy.EPOCHS.attach(memo.breaker.run)
    return memo


def saved_wh(turn: Turn | None, cfg) -> float | None:
    """The energy the replays of this turn avoided (the token estimate of the calls they stand for), or None."""
    if turn is None or not turn.hits:
        return None
    from birds.harness.meter import energy_options, estimate_tokens

    o = energy_options(cfg)
    if not (o.get("wh_per_1k_in") or o.get("wh_per_1k_out")):
        return None
    est = estimate_tokens(turn.saved["prompt_tokens"], turn.saved["completion_tokens"], cached=0,
                          wh_per_1k_in=o["wh_per_1k_in"] or 0.0, wh_per_1k_out=o["wh_per_1k_out"] or 0.0,
                          in_range=o["wh_per_1k_in_range"], out_range=o["wh_per_1k_out_range"],
                          cached_share=o["cached_input_share"], serving_overhead=o["serving_overhead"], exact=True)  # fmt: skip
    return est.get("energy_wh")
