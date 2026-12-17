"""Model clients behind one small interface.

    generate(prompt, max_tokens, stop) -> {"text", "prompt_tokens", "completion_tokens", "seconds"}

The prompt is the RAW text rendered with the model's own chat template (birds.render.prompt). We deliberately do
not use the server's chat template or tool-call parser: the model is trained on one exact format and we parse it
ourselves (birds.parse).
"""

from __future__ import annotations

import json
import random
import re
import time

STOP = ["<|im_end|>"]


def _cut(text: str, stop: list[str]) -> str:
    for s in stop or []:
        text = text.split(s, 1)[0]
    return text


class Cancelled(Exception):
    """The user pressed stop or went away (``cancel`` was set): the stream is closed and no retry is made."""


def accepts(fn, name: str) -> bool:
    """``fn`` takes the keyword ``name`` (or **kwargs): test doubles and older clients may not."""
    import inspect

    try:
        params = inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return False
    return name in params or any(p.kind is p.VAR_KEYWORD for p in params.values())


class EndpointError(Exception):
    """The model endpoint could not serve the request. ``kind`` is stable; the message never contains credentials.

    kinds: unauthorized, waking (scaled to zero / still loading), endpoint_down (in error / paused), unknown_model, wrong_route, bad_request, server, unreachable,
    timeout, blocked (egress policy), context_too_long (the answer asked for does not fit in the model's context;
    ``context`` and ``input_tokens`` say how much there is), context_full (the conversation alone fills it).
    """

    paused = False  # only set for an explicit pause reported by the provider
    unsent = False  # only a connect/pool failure proves that the provider never got the request
    retry_after = None

    def __init__(self, kind: str, message: str, status: int | None = None, context: int | None = None,
                 input_tokens: int | None = None):  # fmt: skip
        super().__init__(message)
        self.kind, self.status = kind, status
        self.context, self.input_tokens = context, input_tokens


# vLLM / OpenAI-style refusals of an answer longer than the context: « This model's maximum context length is 4096
# tokens. However, you requested 16384 tokens (1200 in the messages, …) », « … your request has 1200 input tokens »;
# llama.cpp (llama-server): « request (9001 tokens) exceeds the available context size (8192 tokens) », with
# "n_prompt_tokens" and "n_ctx" in its JSON body
_CTX = re.compile(r"maximum context length is (\d+)|available context size \((\d+) tokens\)|\"n_ctx\": ?(\d+)", re.I)
_INPUT = re.compile(
    r"(\d+) input tokens|(\d+) in the messages|prompt contains at least (\d+)|request \((\d+) tokens\) exceeds"
    r"|\"n_prompt_tokens\": ?(\d+)",
    re.I,
)


def context_numbers(detail: str) -> tuple[int | None, int | None]:
    """(the model's context, the request's input tokens) read from an engine's refusal; None when absent."""
    c, i = _CTX.search(detail or ""), _INPUT.search(detail or "")
    ctx = next((int(g) for g in c.groups() if g), None) if c else None
    inp = next((int(g) for g in i.groups() if g), None) if i else None
    return ctx, inp


def normalize_base_url(url: str) -> str:
    """Accept the endpoint URL with or without ``/v1`` (or a full ``/v1/completions``) and return ``…/v1``."""
    u = (url or "").strip().rstrip("/")
    for suffix in ("/chat/completions", "/completions"):
        if u.endswith(suffix):
            u = u[: -len(suffix)]
    return u if u.endswith("/v1") else u + "/v1"


def _piece(obj: dict) -> str:
    """Text carried by one stream chunk, across engines (OpenAI completions, chat-style delta, llama.cpp, TGI)."""
    choices = obj.get("choices") or []
    if choices:
        c = choices[0] or {}
        if isinstance(c.get("text"), str):
            return c["text"]
        delta = c.get("delta") or {}
        if isinstance(delta.get("content"), str):
            return delta["content"]
        return ""
    if isinstance(obj.get("content"), str):  # llama.cpp native /completion
        return obj["content"]
    token = obj.get("token")
    if isinstance(token, dict) and isinstance(token.get("text"), str) and not token.get("special"):
        return token["text"]  # TGI native /generate_stream
    return ""


def _pending_delta(obj: dict) -> bool:
    """ChatDeltas may hold content and arguments until the call or reasoning is complete."""
    choices = obj.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        return False
    choice = choices[0]
    delta = choice.get("delta") or choice.get("message") or {}
    if not isinstance(delta, dict):
        return False
    if any(delta.get(k) for k in ("content", "reasoning", "reasoning_content")):
        return True
    calls = delta.get("tool_calls")
    if not isinstance(calls, list):
        return False
    for call in calls:
        fn = call.get("function") if isinstance(call, dict) else None
        if isinstance(fn, dict) and (fn.get("name") or fn.get("arguments")):
            return True
    return False


def _usage(obj: dict) -> tuple[int | None, int | None]:
    """(prompt_tokens, completion_tokens) when the engine reports them, in any of the shapes we know."""
    u = obj.get("usage")
    if isinstance(u, dict) and (u.get("prompt_tokens") is not None or u.get("completion_tokens") is not None):
        return u.get("prompt_tokens"), u.get("completion_tokens")
    t = obj.get("timings")
    if isinstance(t, dict) and (t.get("prompt_n") is not None or t.get("predicted_n") is not None):
        return t.get("prompt_n"), t.get("predicted_n")  # llama.cpp
    if obj.get("tokens_evaluated") is not None or obj.get("tokens_predicted") is not None:
        return obj.get("tokens_evaluated"), obj.get("tokens_predicted")  # llama.cpp native
    d = obj.get("details")
    if isinstance(d, dict) and d.get("generated_tokens") is not None:
        return d.get("prefill_tokens") or d.get("prompt_tokens"), d.get("generated_tokens")  # TGI native
    return None, None


def _meta(obj: dict, meta: dict | None) -> None:
    """Keep usage and bounded scalar timings only. The endpoint can be user-supplied."""
    if meta is None:
        return
    choices = obj.get("choices") or []
    if choices and isinstance(choices[0], dict) and choices[0].get("finish_reason"):
        meta["finish_reason"] = choices[0]["finish_reason"]
    u = obj.get("usage")
    details = u.get("prompt_tokens_details") if isinstance(u, dict) else None
    if isinstance(details, dict) and details.get("cached_tokens") is not None:
        meta["cached_tokens"] = details["cached_tokens"]
    timings = obj.get("timings")
    if isinstance(timings, dict):
        for key in ("prompt_ms", "predicted_ms", "predicted_n"):
            value = timings.get(key)
            if type(value) in (float, int) and 0 <= value <= 3_600_000:
                meta[key] = round(value, 3)


_ESCAPES = re.compile(r"\\[nrt\"\\/]|\\u[0-9a-fA-F]{4}")  # JSON escapes are not letters


def find_loop(
    text: str, *, min_span: int = 400, min_copies: int = 3, probe: int = 40, window: int = 12000
) -> int | None:
    """Where to cut ``text`` if it ends in a degenerate loop, else ``None``.

    A loop is the end of the text repeating one exact unit (a word, a line, a paragraph) back to back, at least
    ``min_copies`` times and over at least ``min_span`` characters. The unit's length is found from the previous
    occurrences of the last ``probe`` characters. The returned index keeps the first copy and drops the repeats.
    Real prose, tables and code almost never repeat 400 identical characters in a row; a small model stuck in
    greedy decoding does, until ``max_tokens``. A unit without any letter or digit (spaces, dashes, empty table
    rows) must run eight times longer. Measured on 264k training answers: only degenerate samples are flagged.
    """
    if len(text) < min_span:
        return None
    tail = text[-window:]
    n, key = len(tail), tail[-probe:]
    end = n - 1
    for _ in range(4):  # the nearest few occurrences of the closing characters: candidate periods
        i = tail.rfind(key, 0, end)
        if i < 0:
            return None
        period = n - probe - i
        end = i + probe - 1
        if period * min_copies > n:
            return None
        unit, copies = tail[-period:], 1
        while (copies + 1) * period <= n and tail[n - (copies + 1) * period : n - copies * period] == unit:
            copies += 1
        # blank or ruled lines (table padding, separators) repeat legitimately: they need a far longer run
        need = min_span if any(c.isalnum() for c in _ESCAPES.sub("", unit)) else min_span * 8
        if copies >= min_copies and copies * period >= need:
            # the repeated run may start before a whole number of copies: walk back to where it really begins,
            # then keep exactly one unit from there (the text can end mid-copy while streaming)
            start = n - copies * period
            while start > 0 and tail[start - 1] == tail[start - 1 + period]:
                start -= 1
            return len(text) - n + start + period
    return None


_FENCE_LINE = re.compile(r"^\s{0,3}(```|~~~)")
_DATA_LINE = re.compile(r"\||\t|;.*;|,.*,.*,")  # table rows, CSV/TSV lines: structured data repeats legitimately
_WORD = re.compile(r"[^\W\d_]{2,}", re.UNICODE)


def _prose_lines(text: str) -> list[str]:
    """Lines of running text: code blocks, table rows and CSV-like lines left out."""
    out, in_code = [], False
    for line in text.split("\n"):
        if _FENCE_LINE.match(line):
            in_code = not in_code
            continue
        if in_code or not line.strip() or _DATA_LINE.search(line):
            continue
        out.append(line)
    return out


def find_soft_loop(text: str, *, window: int = 8000, min_hits: int = 6, min_words: int = 240) -> int | None:
    """Where to cut ``text`` if it ends in a loop that is not an exact repeat, else ``None``.

    Two shapes a small model falls into, that ``find_loop`` misses because the copies differ slightly:
    - the same line again and again with only a number changing (« Étape 7 : vérifier le dossier », « Étape 8 : … »),
      or reworded copies of one sentence: the last lines are dominated by one normalised line;
    - prose that goes round in circles: in the last ``min_words`` words, fewer than a third of the 3-word sequences
      are new.
    Code blocks, tables and CSV-like lines are ignored (structured data repeats legitimately). The cut keeps the text
    up to the second copy of the repeated line, or before the circling stretch.
    """
    tail = text[-window:]
    lines = _prose_lines(tail)
    if len(lines) >= min_hits:
        norm = [re.sub(r"[\W\d_]+", "", ln.lower()) for ln in lines]
        recent = [n for n in norm[-12:] if len(n) >= 12]
        if recent:
            top = max(set(recent), key=recent.count)
            hits = [i for i, n in enumerate(norm) if n == top]
            # a list of facts changes several numbers per line (« 2 ans : 35 900 € », « 3 ans : 49 450 € »); a loop
            # bumps one counter and copies the rest (« Étape 7 : vérifier… », « Étape 8 : vérifier… »)
            nums = [re.findall(r"\d+", lines[i]) for i in hits]
            varying = sum(len({tuple(n[k : k + 1]) for n in nums}) > 1 for k in range(max(map(len, nums), default=0)))
            if len(hits) >= min_hits and varying <= 1 and recent.count(top) * 2 >= len(norm[-12:]):
                third = lines[hits[2]]
                at = tail.rfind(third, 0, len(tail) - sum(len(ln) + 1 for ln in lines[hits[2] + 1 :]) + 1)
                if at > 0:
                    return len(text) - len(tail) + at
    words = _WORD.findall(" ".join(lines))[-min_words * 2 :]
    if len(words) >= min_words:
        last = [w.lower() for w in words[-min_words:]]
        grams = [tuple(last[i : i + 3]) for i in range(len(last) - 2)]
        if len(set(grams)) * 3 < len(grams):
            anchor = " ".join(words[-min_words : -min_words + 3])
            at = tail.find(anchor)
            if at > 0:
                return len(text) - len(tail) + at
    return None


class _LoopGuard:
    """Checks the growing text for a loop every ``every`` new characters (the check is cheap but not free), and,
    with ``think_limit``, stops reasoning that runs past that many characters without reaching an answer."""

    def __init__(self, every: int = 48, think_limit: int | None = None):
        self.every, self.next, self.cut, self.reason = every, every, None, None
        self.think_limit, self.soft_next = think_limit, 480

    def check(self, text: str) -> int | None:
        if self.cut is None and len(text) >= self.next:
            self.next = len(text) + self.every
            self.cut = find_loop(text)
            if self.cut is None and len(text) >= self.soft_next:  # the softer check is costlier: less often
                self.soft_next = len(text) + 240
                self.cut = find_soft_loop(text)
            if self.cut is not None:
                self.reason = "repetition"
            elif self.think_limit and len(text) > self.think_limit and "</think>" not in text:
                self.cut, self.reason = len(text), "think_budget"
        return self.cut


class _StopCutter:
    """Forwards text but never a stop string, even when the server streams it split across chunks."""

    def __init__(self, stop: list[str], emit):
        self.stop, self.emit, self.text, self.sent, self.done = [s for s in stop or [] if s], emit, "", 0, False
        self.hold = max((len(s) for s in self.stop), default=1) - 1

    def feed(self, piece: str) -> None:
        if self.done or not piece:
            return
        self.text += piece
        cut = min((i for i in (self.text.find(s) for s in self.stop) if i >= 0), default=-1)
        if cut >= 0:
            self.text, self.done = self.text[:cut], True
        end = len(self.text) if self.done else max(self.sent, len(self.text) - self.hold)
        if end > self.sent and self.emit:
            self.emit(self.text[self.sent : end])
        self.sent = max(self.sent, end)

    def finish(self) -> str:
        if not self.done and len(self.text) > self.sent and self.emit:
            self.emit(self.text[self.sent :])
        self.sent = len(self.text)
        return self.text


class CompletionsClient:
    """OpenAI-compatible ``/v1/completions`` with a raw prompt (vLLM, llama.cpp server, TGI, Ollama).

    Tolerant of engine differences: streamed or plain JSON answers, ``usage`` present or not, servers that refuse
    ``stream_options`` or more than four stop sequences. A 503 (or a gateway's 502/504) while a scaled-to-zero
    endpoint wakes up is retried with backoff until ``deadline``. With ``egress`` (an object with ``allowed_ports``, ``allow_domains``,
    ``deny_domains``) the URL is checked by the harness egress guard before every request, the connection goes
    to the validated address (DNS pinning) and redirects are refused: use it for URLs typed by a user.
    """

    # 503 while a scaled-to-zero endpoint starts, and a gateway with no replica behind it yet (502, 504): the same
    # calm wait as ``status()`` reads them (« waking »), never an error card for a machine that is merely starting
    WAKE_STATUS = (502, 503, 504)
    WAKE_BACKOFF = (3.0, 5.0, 8.0, 12.0, 15.0)
    # Waiting for a sleeping endpoint stops once this share of the call's time budget is gone: a model woken at
    # 200 s of 240 left the turn 40 s for routing, tools and the answer, and it ended out of time. Past this share
    # the « waking » error goes to the page (calm card, « Me prévenir »), which sends the message again on its own
    # once the model is up, with a whole new budget.
    WAKE_SHARE = 0.6
    # a dropped connection or a 5xx before any text: asked again this many times, RETRY_BASE_S x 2^n with jitter
    RETRIES = 2
    allow_model_alias = True
    RETRY_BASE_S = 1.0
    # After the first token only. Even one character of reasoning or tool arguments resets the wait.
    STREAM_PROGRESS_TIMEOUT = 60.0

    def __init__(
        self,
        base_url: str,
        model: str,
        api_key: str | None = None,
        *,
        temperature: float = 0.0,
        timeout: float = 300.0,
        extra: dict | None = None,
        transport=None,
        stream: bool = True,
        egress=None,
        sleep=time.sleep,
        http=None,
    ):
        import httpx

        self.url = normalize_base_url(base_url) + "/completions"
        self.model, self.temperature, self.extra = model, temperature, extra or {}
        self.stream, self.egress, self.sleep, self.timeout = stream, egress, sleep, timeout
        self._auth = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        # route of the agent's generations (birds/harness/models.py ``route``): "raw" (default), "chat", "auto"
        self.route, self.chat_ok = "raw", True
        # trust_env=False with an egress policy: a proxy variable must not reroute a pinned connection
        if http is not None and (egress is not None or transport is not None):
            raise ValueError("A custom HTTP client cannot replace a pinned transport")
        self.http = http if http is not None else httpx.Client(
            timeout=timeout, transport=transport, follow_redirects=False, trust_env=egress is None)

    # -- one HTTP attempt
    def _target(self, url: str | None = None):
        import httpx

        url = url or self.url
        headers = {"Accept": "text/event-stream, application/json", **self._auth}
        if self.egress is None:
            return url, headers, {}
        from birds.harness import guard

        try:
            ips = guard.check_url(url, self.egress)
        except guard.Blocked as e:
            raise EndpointError("blocked", f"endpoint URL refused by the egress policy: {e}") from None
        u = httpx.URL(url)
        headers["Host"] = u.netloc.decode("ascii")
        ip = ips[0]
        return u.copy_with(host=f"[{ip}]" if ":" in ip else ip), headers, {"sni_hostname": u.host}

    def _post(
        self, body: dict, read_timeout: float, on_piece, url: str | None = None, meta: dict | None = None,
        piece=None, *, deadline=None, cancel=None,
    ) -> tuple[int | None, int | None]:
        import httpx

        def check_wait():
            if cancel is not None and cancel.is_set():
                raise Cancelled
            if deadline is not None and time.monotonic() >= deadline:
                raise EndpointError("timeout", "the model endpoint did not answer in time")

        target, headers, ext = self._target(url)
        piece = piece or _piece  # the chat route reads reasoning and tool calls too (chatroute.ChatDeltas)
        timeout = httpx.Timeout(read_timeout, connect=min(15.0, read_timeout))
        connected = False
        try:
            with self.http.stream("POST", target, json=body, headers=headers, extensions=ext, timeout=timeout) as r:
                connected = True
                check_wait()
                if meta is not None:
                    meta["headers_at"] = time.monotonic()
                    meta["sse"] = "text/event-stream" in r.headers.get("content-type", "")
                if r.status_code >= 300:
                    detail = r.read()[:400].decode("utf-8", "replace")
                    err = _http_error(r.status_code, detail)
                    if "retry-after" in r.headers:
                        value = r.headers["retry-after"].strip()
                        # A long wait or an HTTP date is not a reason to retry immediately.
                        err.retry_after = int(value) if re.fullmatch(r"[0-9]{1,3}", value) else float("inf")
                    alias = _sole_alias(detail) if self.allow_model_alias and err.kind == "unknown_model" else None
                    if not alias or body.get("model") == alias:
                        raise err
                    # the endpoint was restarted under another served name (vLLM names the model after its
                    # repository when --served-model-name is dropped) and says which one: adopt it, retry once
                    self.model = alias
                    raise _Renamed(alias)
                if "text/event-stream" not in r.headers.get("content-type", ""):
                    raw = r.read() or b"{}"  # the server answered in one piece
                    check_wait()
                    try:
                        data = json.loads(raw)
                    except ValueError:
                        data = None
                    if not isinstance(data, dict):
                        # HTTP 200 with a gateway page (an app still starting behind its ingress) or anything that
                        # is not a completion: « waking » for a page, a server error otherwise; never a raw crash
                        page = raw.lstrip()[:1] == b"<" or "html" in r.headers.get("content-type", "")
                        raise EndpointError("waking" if page else "server",
                                            "the endpoint answered a page, not a completion" if page
                                            else "the endpoint answered something that is not a completion", 200)  # fmt: skip
                    on_piece(piece(data))
                    _meta(data, meta)
                    return _usage(data)
                tin = tout = None
                idle, limit = 0.0, read_timeout  # allow the full prefill wait, including cold starts
                waiting = time.monotonic()
                for line in r.iter_lines():
                    # HTTPX limits idle socket reads only. Even blank lines and keepalives can
                    # keep a generation open past the caller's deadline without reaching on_piece.
                    check_wait()
                    idle += time.monotonic() - waiting
                    payload = line[5:].strip() if line.startswith("data:") else ""
                    if payload == "[DONE]":
                        break
                    try:
                        obj = json.loads(payload) if payload else None
                    except ValueError:
                        obj = None
                    if isinstance(obj, dict):
                        if obj.get("error"):
                            err = obj["error"]
                            raise EndpointError("server", _safe(err.get("message") if isinstance(err, dict) else err))
                        if meta is not None and "event_at" not in meta:
                            meta["event_at"] = time.monotonic()
                        _meta(obj, meta)
                        a, b = _usage(obj)
                        fragment = piece(obj)
                        if fragment or _pending_delta(obj) or (type(b) is int and b > (tout if type(tout) is int else 0)):
                            idle, limit = 0.0, min(read_timeout, self.STREAM_PROGRESS_TIMEOUT)
                        tin, tout = (a if a is not None else tin), (b if b is not None else tout)
                        if on_piece(fragment) or obj.get("stop") is True:
                            break
                    if idle > limit:
                        if meta and meta.get("finish_reason"):
                            break  # only usage or [DONE] is missing
                        raise EndpointError("timeout", "the model stream stopped making progress")
                    waiting = time.monotonic()  # exclude local processing and a slow consumer
                return tin, tout
        except _Renamed as e:
            check_wait()
            remaining = read_timeout if deadline is None else min(read_timeout, deadline - time.monotonic())
            return self._post({**body, "model": e.alias}, remaining, on_piece, url, meta, piece,
                              deadline=deadline, cancel=cancel)
        except (httpx.ConnectTimeout, httpx.ConnectError, httpx.PoolTimeout) as exc:
            kind = "timeout" if isinstance(exc, httpx.TimeoutException) else "unreachable"
            err = EndpointError(kind, "could not connect to the model endpoint")
            err.unsent = not connected
            raise err from None
        except httpx.TimeoutException:
            raise EndpointError("timeout", "the model endpoint did not answer in time") from None
        except httpx.HTTPError as e:
            raise EndpointError("unreachable", f"cannot reach the model endpoint ({type(e).__name__})") from None

    def chat(
        self,
        messages: list[dict],
        max_tokens: int,
        *,
        on_token=None,
        on_status=None,
        deadline=None,
        thinking=False,
        extra=None,
        cancel=None,
    ) -> dict:
        """``/v1/chat/completions`` with the server's chat template: the only route that carries images (OpenAI
        content lists with ``image_url`` data URLs). No tools are sent: vLLM refuses them without a tool parser."""
        body = {
            "model": self.model,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": self.temperature,
            "stream": self.stream,
            # the model's own thinking switch (birds/harness/models.py); Bird S 4B: enable_thinking alone
            "chat_template_kwargs": spec.template_kwargs(bool(thinking))
            if (spec := getattr(self, "model_spec", None)) is not None else {"enable_thinking": bool(thinking)},
        }
        return self.generate(
            "",
            max_tokens,
            STOP,
            on_token=on_token,
            on_status=on_status,
            deadline=deadline,
            _body=body,
            _url=self.url[: -len("/completions")] + "/chat/completions",
            _chars=sum(len(json.dumps(m.get("content"), ensure_ascii=False)) for m in messages),
            extra=extra,
            cancel=cancel,
        )

    def generate(
        self,
        prompt: str,
        max_tokens: int,
        stop: list[str],
        *,
        on_token=None,
        on_status=None,
        deadline=None,
        _body=None,
        _url=None,
        _chars=None,
        _calibrate_chars=True,
        extra=None,
        cancel=None,
        think_limit=None,
        _convert=None,
        **_,
    ) -> dict:
        """``deadline`` is a ``time.monotonic()`` value: waiting for a waking endpoint and reading stop before it.
        ``cancel`` (a ``threading.Event``) set by the caller closes the stream at the next piece (the server then
        aborts the request: the GPU stops) and ends any wait for a waking endpoint: ``Cancelled`` is raised."""
        chat = getattr(prompt, "chat", None)
        if _body is None and chat and self._chat_route(chat):
            shown = {"n": 0}

            def counted(piece, _f=on_token):
                shown["n"] += len(piece or "")
                return _f(piece) if _f else None

            from birds.harness import chatroute

            thinking = bool((chat.get("kwargs") or {}).get("enable_thinking"))
            try:
                return self.generate(
                    "", max_tokens, stop, on_token=counted, on_status=on_status, deadline=deadline,
                    _body=chatroute.body(self.model, chat, max_tokens, self.temperature, self.stream, self.extra),
                    _url=self.url[: -len("/completions")] + "/chat/completions", _chars=chatroute.chars(chat),
                    extra=extra, cancel=cancel, think_limit=think_limit,
                    _convert=lambda: chatroute.ChatDeltas(thinking),
                )
            except EndpointError as e:
                # a server without a tool parser, a chat template or vision refuses the request before a word: the
                # raw route answers (the images' transcription is in the text), and this client remembers it
                if shown["n"] or e.kind not in ("bad_request", "wrong_route", "server"):
                    raise
                if e.kind != "server":
                    self.chat_ok = False
                self.chat_fallback = e.kind
        prompt = str(prompt)
        t0 = time.monotonic()
        body = _body or {
            "model": self.model,
            "prompt": prompt,
            "max_tokens": max_tokens,
            "stop": stop,
            "temperature": self.temperature,
            "stream": self.stream,
            **self.extra,
        }
        if extra:  # per-call fields, e.g. cache_salt (one per conversation: never on the shared client)
            body = {**body, **extra}
        if getattr(self, "context_limit", None):
            # learnt from an earlier refusal: never ask again for more than the context can hold (input estimated
            # from the characters, ~3 per token; a refusal still corrects it)
            # (characters per token measured on this endpoint's own answers, 3 until one came back)
            est = int((_chars if _chars is not None else len(prompt)) / (getattr(self, "chars_per_token", None) or 3))
            room = self.context_limit - est - 32
            # Keep short, structured calls short. The estimate's 64-token floor is
            # not a reason to expand a caller's smaller explicit budget.
            body = {**body, "max_tokens": min(int(body.get("max_tokens") or max_tokens), max(64, room))}
        if self.stream:
            body.setdefault("stream_options", {"include_usage": True})
        attempt, conservative, waited, again = 0, False, 0.0, 0
        while True:
            cutter = _StopCutter(stop, on_token)
            mark = {"start": time.monotonic(), "first": None}
            meta: dict = {}
            loop = _LoopGuard(think_limit=think_limit)
            conv = _convert() if _convert is not None else None

            def on_piece(piece, cutter=cutter, mark=mark, loop=loop, *, native=False):
                if cancel is not None and cancel.is_set():
                    return True  # nobody is reading any more: close the stream now
                if piece and mark["first"] is None:
                    mark["first"] = time.monotonic()
                cutter.feed(piece)
                if not native and not cutter.done and loop.check(cutter.text) is not None:
                    cutter.done = True  # closing the stream makes the server abort the request: the GPU stops
                return cutter.done

            if cancel is not None and cancel.is_set():
                raise Cancelled
            left = self.timeout if deadline is None else deadline - time.monotonic()
            if left <= 1:
                raise EndpointError("timeout", "no time left to call the model endpoint")
            try:
                tin, tout = self._post(body, min(self.timeout, left), on_piece, _url, meta,
                                       conv.feed if conv is not None else None, deadline=deadline, cancel=cancel)
                if conv is not None and not cutter.done:
                    conv.finish = conv.finish or meta.get("finish_reason")
                    cap = body.get("max_tokens")
                    conv.at_limit = type(tout) is int and type(cap) is int and 0 < cap <= tout
                    # The prose detector mistakes data rows or repeated HTML elements for a loop.
                    # Only a complete native batch, decoded separately from prose, gets this exemption.
                    tail, calls = conv.flush_parts()
                    if conv.finish == "length":
                        meta["finish_reason"] = "length"  # a call the limit cut, whatever the provider said
                    if tail:
                        on_piece(tail)
                    if calls and not cutter.done:
                        on_piece(calls, native=True)
                if cancel is not None and cancel.is_set():
                    raise Cancelled
                break
            except EndpointError as e:
                if e.kind == "context_too_long" and not cutter.sent and e.context:
                    # the model's real context (a small card may run 4 096): ask for what fits, remember it
                    self.context_limit = min(getattr(self, "context_limit", None) or e.context, e.context)
                    if _calibrate_chars and e.input_tokens and e.input_tokens > 200:
                        self.chars_per_token = min(6.0, max(2.0, (_chars or len(prompt)) / e.input_tokens))
                    used = e.input_tokens if e.input_tokens is not None else (_chars or len(prompt)) // 3
                    fit = self.context_limit - used - 32
                    if fit < 64 or body.get("max_tokens", 0) <= fit:
                        raise EndpointError("context_full", "the conversation alone fills the model's context",
                                            e.status, context=self.context_limit, input_tokens=e.input_tokens) from None
                    body["max_tokens"] = fit
                    continue
                if e.kind == "bad_request" and not conservative and not cutter.sent:
                    conservative = True  # some engines refuse stream_options, or more than 4 stop sequences
                    body.pop("stream_options", None)
                    if "stop" in body:
                        body["stop"] = list(stop or [])[:4]
                    continue
                pause = self.RETRY_BASE_S * 2**again * random.uniform(1.0, 1.5)  # exponential, with jitter
                if (e.kind in ("unreachable", "server") and e.status != 429 and not cutter.sent
                        and again < self.RETRIES
                        and (deadline is None or deadline - time.monotonic() > 10 + pause)):  # fmt: skip
                    # a connection that dropped, a 5xx of one request: asked again before anything was shown, twice at
                    # most (1-1.5 s, then 2-3 s: two clients cut at once do not come back together). Never a 429:
                    # the endpoint is busy (one request at a time on a shared card) or rate limiting, and asking again
                    # at once only adds to its queue; the turn says it calmly instead (deliberate, kept 10/12/2026)
                    again += 1
                    if cancel is None:
                        self.sleep(pause)
                    elif cancel.wait(pause):
                        raise Cancelled from None
                    continue
                if e.kind != "waking" or cutter.sent:
                    raise
                wait = self.WAKE_BACKOFF[min(attempt, len(self.WAKE_BACKOFF) - 1)]
                attempt += 1
                if deadline is not None and time.monotonic() + wait + 5 > deadline:
                    raise
                # the wait so far (the real clock, or the waits themselves when ``sleep`` is not a real one)
                spent = max(time.monotonic() - t0, waited)
                if deadline is not None and spent + wait > self.WAKE_SHARE * (deadline - t0):
                    raise
                waited += wait
                if deadline is None and attempt > 40:
                    raise
                if on_status:
                    on_status("waking", {"attempt": attempt, "retry_in": wait})
                if cancel is None:
                    self.sleep(wait)
                elif cancel.wait(wait):
                    raise Cancelled from None  # stopped while waiting for the endpoint to wake up: no more attempts
        text = cutter.finish()
        if meta.get("finish_reason") == "tool_calls":
            meta["finish_reason"] = "stop"  # the chat route's « ended on calls » is a generation that ended by itself
        if _calibrate_chars and tin and tin > 200:  # mixed image usage cannot calibrate a text tokenizer
            self.chars_per_token = min(6.0, max(2.0, (_chars if _chars is not None else len(prompt)) / tin))
        if loop.cut is not None:
            text, meta["finish_reason"] = text[: loop.cut].rstrip(), loop.reason
        end = time.monotonic()
        # A first SSE event can be a role or an incomplete tool call. Keep it
        # separate from the first parsed piece, and from server-side prefill.
        timing = {k: meta[k] for k in ("sse", "prompt_ms", "predicted_ms", "predicted_n") if k in meta}
        for at, key in (("headers_at", "headers_ms"), ("event_at", "event_ms")):
            if at in meta:
                timing[key] = round((meta[at] - mark["start"]) * 1000)
        return {
            "text": text,
            **({"incomplete_tool_batch": True} if conv is not None and conv.incomplete_calls else {}),
            **({"cut_call": dict(conv.cut)} if conv is not None and getattr(conv, "cut", None) else {}),
            "inference": timing,
            "transient_retries": again,
            "prompt_tokens": tin,
            "completion_tokens": tout,
            "prompt_chars": _chars if _chars is not None else len(prompt),
            "completion_chars": len(text),
            "seconds": round(end - t0, 3),
            # the successful attempt only (waiting for a waking endpoint excluded): time the GPU worked for us,
            # plus network latency, so an upper bound of the busy time
            "busy_seconds": round(end - mark["start"], 3),
            "first_token_seconds": round(mark["first"] - mark["start"], 3) if mark["first"] else None,
            "wake_attempts": attempt,
            "finish_reason": meta.get("finish_reason"),
            "cached_tokens": meta.get("cached_tokens"),
        }

    def _chat_route(self, chat: dict) -> bool:
        """This generation goes the chat route: « chat » always, « auto » when it carries images (the turn's, or a
        tool result's); never once the server refused it."""
        if not self.chat_ok:
            return False
        from birds.harness import chatroute

        return self.route == "chat" or (self.route == "auto" and chatroute.carries_images(chat))

    def probe(self) -> dict:
        """One-token completion, to check that the endpoint is reachable and speaks /v1/completions."""
        t0 = time.monotonic()
        body = {"model": self.model, "prompt": "Bonjour", "max_tokens": 1, "temperature": 0.0, "stream": False}
        tin, tout = self._post(body, min(self.timeout, 20.0), lambda piece: False)
        return {"seconds": round(time.monotonic() - t0, 3), "usage_reported": tin is not None or tout is not None}

    def status(self, timeout: float = 6.0, tries: int = 2) -> str:
        """Keep the three routing states, including « down » for a deliberate pause."""
        state = self.health_status(timeout, tries)
        return "down" if state == "paused" else state

    def health_status(self, timeout: float = 6.0, tries: int = 2) -> str:
        """« ready », « waking », « paused » or « down », from GET /v1/models: no token is generated, nothing is billed per
        token. Never raises.

        Only an explicit refusal is « down » (in error or paused, a refused token, no such route, a server error)
        or an endpoint still unreachable after ``tries`` attempts. A machine that is starting is never « down »:
        503, a gateway that has no replica yet (502, 504) and a status call whose answer does not come in time
        (``ReadTimeout``: connected, the proxy holds the request while the replica boots) read « waking »; a rate
        limit (429) means it runs. A timeout before the request is even sent (connect, pool, write) says nothing
        about a replica: it is a failed connection like ``ConnectError``, tried again, then « down »."""
        import httpx

        for attempt in range(max(1, tries)):
            try:
                target, headers, ext = self._target(self.url.rsplit("/completions", 1)[0] + "/models")
                r = self.http.get(target, headers=headers, extensions=ext, timeout=httpx.Timeout(timeout))
            except EndpointError:
                return "down"  # refused by the egress policy: nothing to wait for
            except httpx.ReadTimeout:
                return "waking"
            except httpx.HTTPError:  # ConnectError, ConnectTimeout, PoolTimeout, WriteTimeout...
                if attempt + 1 < max(1, tries):
                    self.sleep(0.5)
                continue
            if r.status_code < 300 and (r.text.lstrip()[:1] == "<" or "html" in r.headers.get("content-type", "")):
                return "waking"  # a gateway page with HTTP 200: the model itself is not answering yet
            if r.status_code < 300 or r.status_code == 429:
                return "ready"
            error = _http_error(r.status_code, r.text[:400])
            if error.paused:
                return "paused"
            return "waking" if error.kind == "waking" else "down"
        return "down"  # unreachable after every attempt


def _safe(text) -> str:
    from birds.harness import guard

    return guard.redact(str(text or ""))[:300]


# A gateway in front of an app that is scaled to zero or still starting (OVHcloud AI Deploy in STANDBY or SCALING,
# an Envoy/Kubernetes ingress with no ready replica) can answer 404/409/425 with one of these pages instead of a 503:
# the same calm « waking » as a 503, never « wrong route »
_GATEWAY_WAKE = re.compile(
    r"no healthy upstream|upstream connect error|no available server|"
    r"\b(?:app|application|deployment)\b.{0,40}\b(?:standby|scal(?:ing|ed to zero)|starting|not (?:yet )?(?:running|ready))",
    re.I,
)


class _Renamed(Exception):
    """The endpoint serves the model under another name, which it gave: retry with it."""

    def __init__(self, alias: str):
        super().__init__(alias)
        self.alias = alias


_ALIASES = re.compile(r"valid aliases:\s*([^\s\"',]+?)\.?(?=[\s\"']|$)", re.I)


def _sole_alias(detail: str) -> str | None:
    """The one served name a vLLM 404 lists (« Valid aliases: org/name. »), None when there are several or none."""
    m = _ALIASES.search(detail or "")
    if not m or "," in detail[m.start():].split(".", 1)[0]:
        return None
    name = m.group(1).rstrip(".")
    return name if re.fullmatch(r"[\w./:-]{1,120}", name) else None


def _http_error(status: int, detail: str) -> EndpointError:
    detail = _safe(" ".join(detail.split()))
    if status in (401, 403):
        return EndpointError("unauthorized", f"the endpoint refused the access token (HTTP {status})", status)
    if status in CompletionsClient.WAKE_STATUS or (status in (404, 409, 425) and _GATEWAY_WAKE.search(detail)):
        return EndpointError("waking", f"the endpoint is starting or scaled to zero (HTTP {status})", status)
    if status == 404 and re.search(r"model .{0,80}(does not exist|not found)|valid aliases", detail, re.I):
        # vLLM answers 404 "The model `x` does not exist. Valid aliases: y." for a wrong `model` name
        return EndpointError("unknown_model", f"the endpoint does not serve this model name: {detail}", status)
    if status in (404, 405) or 300 <= status < 400:
        return EndpointError("wrong_route", f"no /v1/completions route at this address (HTTP {status})", status)
    if re.search(r"endpoint (?:is|has) (?:in )?(?:error|failed)|endpoint is paused", detail, re.I):
        # Hugging Face Inference Endpoints: « Your endpoint is in error » (HTTP 400) while the replica cannot
        # start; nothing on our side can fix it, and it is not a wrong model name
        error = EndpointError("endpoint_down", f"the endpoint is in error or paused (HTTP {status}): {detail}", status)
        # Match the provider's explicit 400, not advice to check *if* the endpoint is paused.
        error.paused = status == 400 and bool(re.search(
            r'(?:^|")\s*(?:Bad Request:\s*)?(?:(?:the|your) )?endpoint is paused(?:[.,"!]|$)', detail, re.I
        ))
        return error
    ctx, inp = context_numbers(detail)
    if status in (400, 422) and ctx:
        # an answer longer than the context (a small card started with a short one): never « wrong model name »
        return EndpointError("context_too_long", f"the request does not fit in the model's context ({ctx} tokens)",
                             status, context=ctx, input_tokens=inp)  # fmt: skip
    if status in (400, 422):
        return EndpointError("bad_request", f"the endpoint rejected the request (HTTP {status}): {detail}", status)
    if status == 429:
        return EndpointError("server", "the endpoint is rate limiting requests (HTTP 429)", status)
    return EndpointError("server", f"the endpoint failed (HTTP {status}): {detail}", status)


class LocalClient:
    """transformers in-process, greedy decoding. For a GPU box; imports are lazy so the harness stays light."""

    local = True  # the model runs on this machine: GPU power sampling is meaningful

    def __init__(self, model_id_or_path: str, adapter: str | None = None):
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer

        self.torch = torch
        self.tok = AutoTokenizer.from_pretrained(adapter or model_id_or_path)
        dtype = torch.bfloat16 if torch.cuda.is_available() else torch.float32
        self.model = AutoModelForCausalLM.from_pretrained(model_id_or_path, torch_dtype=dtype, device_map="auto")
        if adapter:
            from peft import PeftModel

            self.model = PeftModel.from_pretrained(self.model, adapter)
        self.model.eval()

    def generate(self, prompt: str, max_tokens: int, stop: list[str], **_) -> dict:
        t0 = time.monotonic()
        enc = self.tok(prompt, add_special_tokens=False, return_tensors="pt").to(self.model.device)
        eos = [i for i in (self.tok.convert_tokens_to_ids(s) for s in stop or STOP) if isinstance(i, int) and i >= 0]
        with self.torch.no_grad():
            out = self.model.generate(
                **enc,
                do_sample=False,
                max_new_tokens=max_tokens,
                eos_token_id=eos or None,
                pad_token_id=self.tok.pad_token_id,
            )
        new = out[0, enc["input_ids"].shape[1] :]
        return {
            "text": _cut(self.tok.decode(new, skip_special_tokens=False), stop),
            "prompt_tokens": int(enc["input_ids"].shape[1]),
            "completion_tokens": int(new.shape[0]),
            "seconds": round(time.monotonic() - t0, 3),
        }


class FakeClient:
    """Scripted outputs for tests and demos. Records the prompts it was given; streams in small chunks."""

    def __init__(self, outputs: list[str], seconds: float = 0.01, chunk: int = 7):
        self.outputs, self.prompts, self.seconds, self.chunk = list(outputs), [], seconds, chunk

    def chat(self, messages: list[dict], max_tokens: int, *, on_token=None, **_) -> dict:
        self.chats = getattr(self, "chats", []) + [messages]
        return self.generate("<chat>", max_tokens, STOP, on_token=on_token)

    def generate(self, prompt: str, max_tokens: int, stop: list[str], *, on_token=None, think_limit=None, **_) -> dict:
        self.prompts.append(prompt)
        raw = self.outputs.pop(0) if self.outputs else ""
        text, reason, loop = _cut(raw, stop), None, _LoopGuard(think_limit=think_limit)
        for i in range(0, len(text), self.chunk):
            if on_token:
                on_token(text[i : i + self.chunk])
            cut = loop.check(text[: i + self.chunk])
            if cut is not None:
                text, reason = text[:cut].rstrip(), loop.reason
                break
        if reason is None and find_loop(text) is not None:
            text, reason = text[: find_loop(text)].rstrip(), "repetition"
        if reason is None and find_soft_loop(text) is not None:
            text, reason = text[: find_soft_loop(text)].rstrip(), "repetition"
        return {
            "text": text,
            "prompt_tokens": len(prompt) // 4,
            "completion_tokens": len(raw) // 4,
            "seconds": self.seconds,
            **({"finish_reason": reason} if reason else {}),
        }
