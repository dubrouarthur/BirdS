"""External models. A fixed chat-only provider destination, never a vLLM raw or wake request."""

from __future__ import annotations

from birds.harness import chatroute, models
from birds.harness.llm import CompletionsClient, EndpointError

_RESUME_REQUEST = object()
_AGENT_REQUEST = object()  # server-only marker. An arbitrary extra body field cannot enable the larger allowance.
_FIELDS = frozenset({"messages", "tools", "tool_choice", "max_tokens", "temperature", "top_p",
                     "presence_penalty", "frequency_penalty", "response_format", "stream", "stream_options"})


class _ReviewMarker(str):
    """Stable in the answer cache, but a decoded JSON string can never match by identity."""


FACTORY_VISUAL_REVIEW = _ReviewMarker("factory-screenshot-v1")


def _review_request(body):
    """Only direct screenshot reviews. Agent histories, tool calls and text stay adaptive."""
    from birds.harness.toolresult import is_data_image

    if "tools" in body or "tool_choice" in body:
        return False
    seen = False
    for msg in body["messages"]:
        if msg.get("role") not in ("system", "user") or msg.get("tool_calls"):
            return False
        parts = msg.get("content")
        if not isinstance(parts, list):
            continue
        for part in parts:
            if not isinstance(part, dict) or part.get("type") != "image_url":
                continue
            image = part.get("image_url")
            if msg["role"] != "user" or not isinstance(image, dict) or not is_data_image(image.get("url")):
                return False
            seen = True
    return seen


class _ProviderDeltas(chatroute.ChatDeltas):
    """Keep content and tool calls, even if a provider adds private reasoning fields."""

    def __init__(self, expects_close=False):
        # content is public answer text from its first byte. Mark the boundary before
        # forwarding it, even on finish_reason=length. Never forward private fields.
        super().__init__(expects_close)
        self.reasoned = expects_close

    def _reasoning(self, text: str) -> str:
        return ""


class FactoryClient(CompletionsClient):
    """Use the same streaming, tool decoding, cancellation and accounting as the other Bird profiles."""

    RETRIES = 0  # an ambiguous paid call must not be sent a second time
    allow_model_alias = False
    router_structured = ""  # never discover provider capabilities with billable generations
    SPEC = models.BIRD_35B_FACTORY
    BASE_URL = models.FACTORY_BASE_URL
    HTTP = None
    # The agent adds the model's reasoning allowance to its ordinary output request. On
    # Factory both share a single limit. Never spend more than half the profile's context.
    AGENT_OUTPUT = models.BIRD_35B_FACTORY.context_tokens // 2

    def __init__(self, api_key, *, timeout=300, transport=None, stream=True):
        if not api_key or not api_key.strip():
            raise ValueError("An inference provider key is required")
        self.model_spec = self.SPEC
        self._chat_url = self.BASE_URL + "/chat/completions"
        super().__init__(self.BASE_URL, self.model_spec.served, api_key, timeout=timeout,
                         transport=transport, stream=stream, http=self.HTTP)
        self.route = "chat"

    def health_status(self, timeout=6.0, tries=2):
        # Eligibility only. The router's global model list does not prove service for this account.
        return "ready"

    def probe(self):
        raise EndpointError("blocked", "No billable probe on an external model")

    def _is_visual_review(self, body):
        return (body.get("_visual_review") is FACTORY_VISUAL_REVIEW and type(self) is FactoryClient
                and self.SPEC is models.BIRD_35B_FACTORY and _review_request(body))

    def generate(self, prompt, max_tokens, stop, *, _body=None, _url=None, _convert=None, _chars=None,
                 agent_output=False, resume_output=False, **kw):
        if _url and _url != self._chat_url:
            raise EndpointError("blocked", "Unexpected inference provider destination")
        if _body is None:
            # Only chat() supplies its own body. A main generation never opts in.
            if "_visual_review" in (kw.get("extra") or {}):
                kw["extra"] = {k: v for k, v in kw["extra"].items() if k != "_visual_review"}
            chat = getattr(prompt, "chat", None) or {"messages": [{"role": "user", "content": str(prompt)}]}
            _body = chatroute.body(self.model, chat, max_tokens, self.temperature, self.stream, self.extra)
            _chars = chatroute.chars(chat)
            if agent_output and getattr(prompt, "chat", None) and self.SPEC is models.BIRD_35B_FACTORY:
                _body["_agent_output"] = _AGENT_REQUEST  # local only, removed by the wire allowlist
            if resume_output and getattr(prompt, "chat", None) and self.SPEC is models.BIRD_35B_FACTORY:
                _body["_resume_output"] = _RESUME_REQUEST
        elif (kw.get("extra") or {}).get("_visual_review") is FACTORY_VISUAL_REVIEW:
            # Use the same merged request as the wire check. Base64 is transport
            # data. It can dwarf the whole context even for two small previews.
            request = {**_body, **kw["extra"]}
            if self._is_visual_review(request):
                _chars = chatroute.chars(request)
                kw["_calibrate_chars"] = False  # provider usage also includes image tokens
        expects_close = getattr(prompt, "expects_think_close", False)
        # Pass the chat body directly. A rejected request must never be retried on /completions.
        return super().generate("", max_tokens, stop, _body=_body, _url=self._chat_url, _chars=_chars,
                                _convert=lambda: _ProviderDeltas(expects_close), **kw)

    def _provider_body(self, body):
        # Strip local cache identifiers and vLLM-only fields after all per-call options have been merged.
        clean = {k: v for k, v in body.items() if k in _FIELDS}
        clean["model"] = self.SPEC.served
        # The default stays adaptive. A confirmed empty generation exhausted
        # the provider limit. Spend the recovery on writing the actual result: no reasoning at all.
        # « low » does not bound it (measured 17/12/2026 on « mini-site sur les châteaux de la Loire »: 2 runs of 3
        # reasoned through the whole limit a second time under « low », 25 000 to 28 000 characters of plan and no
        # call: « La génération s'est interrompue »; « none » gives 0 reasoning token on this route).
        if body.get("_resume_output") is _RESUME_REQUEST:
            clean["reasoning_effort"] = "none"
        elif self._is_visual_review(body):
            clean["reasoning_effort"] = "none"
        elif body.get("_reasoning_off") is models.REASONING_OFF and self.SPEC.reasoning_off:
            # a work-loop step asked without reasoning (models.ModelSpec.reasoning_off): « none » is the one value the
            # providers honour (docs/measures/work-reasoning-2026-12-17.md); never from a request field
            clean["reasoning_effort"] = "none"
        ceiling = self.AGENT_OUTPUT if body.get("_agent_output") is _AGENT_REQUEST else self.SPEC.max_tokens
        clean["max_tokens"] = min(clean["max_tokens"], ceiling)
        return clean

    def _routes(self):
        """The model names asked in turn: each measured provider of the profile (« served:provider »), then the
        router's own choice; only the served name when the profile pins none."""
        served = self.SPEC.served
        return [f"{served}:{p}" for p in self.SPEC.providers] + [served]

    @staticmethod
    def _next_route(exc) -> bool:
        """The provider certainly generated nothing and another one may answer: it does not serve the model (400
        « model_not_supported »), it is rate limiting (429) or unavailable (503). A 500, 502 or 504 may hide a generation
        already paid for, and a router that cannot be reached is the same for every provider: never asked again."""
        if exc.status in (429, 503):
            return True
        return exc.kind == "bad_request" and "not supported by provider" in str(exc)

    def _post(self, body, read_timeout, on_piece, url=None, *args, **kw):
        if url != self._chat_url or not body.get("messages"):
            raise EndpointError("blocked", "External providers only accept chat requests")
        clean = self._provider_body(body)
        routes = self._routes()
        try:
            for n, route in enumerate(routes):
                clean["model"] = route
                shown = []

                def seen(fragment, *a, _forward=on_piece, _shown=shown, **k):
                    if fragment:
                        _shown.append(True)
                    return _forward(fragment, *a, **k)

                try:
                    return super()._post(clean, read_timeout, seen, self._chat_url, *args, **kw)
                except EndpointError as exc:
                    # an HTTP refusal comes before any token: the next provider is not a second paid generation
                    if n + 1 < len(routes) and not shown and self._next_route(exc):
                        continue
                    raise
        except EndpointError as exc:
            if exc.kind == "bad_request":
                # CompletionsClient already makes one conservative attempt on an explicit
                # 400/422 rejection before output. Use the ordinary limit on that attempt.
                body.pop("_agent_output", None)
                body.pop("_resume_output", None)
                body.pop("_reasoning_off", None)  # a provider that refuses the switch answers with its own reasoning
                if body.pop("_visual_review", None) is FACTORY_VISUAL_REVIEW:
                    body.pop("response_format", None)
            if exc.kind in {"context_too_long", "context_full", "timeout", "blocked"}:
                raise
            # Providers may echo the prompt in an error. Never relay that text or start a GPU wake loop.
            kind = "endpoint_down" if exc.kind == "waking" or exc.status == 402 else exc.kind
            error = EndpointError(kind, "The external provider could not complete this request", exc.status)
            error.unsent, error.retry_after = exc.unsent, exc.retry_after
            raise error from None


class PartnerClient(FactoryClient):
    """Validate the selected provider's media and reasoning capabilities at the wire boundary."""

    def _provider_body(self, body):
        clean = super()._provider_body(body)
        clean["messages"] = self._messages(clean["messages"])
        if self.SPEC.effort_key:
            effort = (body.get("chat_template_kwargs") or {}).get("reasoning_effort")
            # A cut reasoning step can request "off". Use the profile's actual minimum.
            levels = self.SPEC.effort
            clean["reasoning_effort"] = effort if effort in levels.values() else levels["colibri"]
        return clean

    def _messages(self, messages):
        """Validate media on the final wire path, including direct chat() OCR and tool images."""
        from birds.harness import toolresult, vision

        limits = self.SPEC.image_limits
        remaining = limits.get("count", 0)
        out = []
        for msg in messages:
            item = {k: v for k, v in msg.items() if k in {"role", "content", "tool_calls", "tool_call_id", "name"}}
            content = item.get("content")
            if isinstance(content, list):
                parts = []
                for part in content:
                    if part.get("type") == "text":
                        parts.append({"type": "text", "text": part["text"]})
                        continue
                    image = part.get("image_url")
                    url = image.get("url") if isinstance(image, dict) else None
                    if part.get("type") != "image_url" or not remaining or not toolresult.is_data_image(url):
                        raise EndpointError("blocked", "Unsupported media for this model")
                    data = vision.prepare_one(url, limits["side"], limits["bytes"], strip_metadata=True)
                    if not data:
                        raise EndpointError("blocked", "Invalid image")
                    parts.append({"type": "image_url", "image_url": {"url": data}})
                    remaining -= 1
                item["content"] = parts
            out.append(item)
        return out


class ExplicitClient(PartnerClient):
    """One explicitly selected route. Never substitute another model, including for OCR or tools."""

    router_structured = "response_format"

    def __init__(self, key, api_key, **kwargs):
        if key not in models.EXPLICIT_KEYS:
            raise ValueError("An explicit inference provider profile is required")
        self.SPEC = models.REGISTRY[key]
        super().__init__(api_key, **kwargs)
