"""Bird35 Factory. A single chat-only provider destination, never a vLLM raw or wake request."""

from __future__ import annotations

from birds.harness import chatroute, models
from birds.harness.llm import CompletionsClient, EndpointError

_CHAT = models.FACTORY_BASE_URL + "/chat/completions"
_FIELDS = frozenset({"messages", "tools", "tool_choice", "max_tokens", "temperature", "top_p",
                     "presence_penalty", "frequency_penalty", "response_format", "stream", "stream_options"})


class _ProviderDeltas(chatroute.ChatDeltas):
    """Keep content and tool calls, even if a provider adds private reasoning fields."""

    def __init__(self):
        super().__init__(False)

    def _reasoning(self, text: str) -> str:
        return ""


class FactoryClient(CompletionsClient):
    """Use the same streaming, tool decoding, cancellation and accounting as the other Bird profiles."""

    RETRIES = 0  # an ambiguous paid call must not be sent a second time
    allow_model_alias = False

    def __init__(self, api_key, *, timeout=300, transport=None, stream=True):
        if not api_key or not api_key.strip():
            raise ValueError("An inference provider key is required")
        self.model_spec = models.BIRD_35B_FACTORY
        super().__init__(models.FACTORY_BASE_URL, self.model_spec.served, api_key, timeout=timeout,
                         transport=transport, stream=stream)
        self.route = "chat"

    def health_status(self, timeout=6.0, tries=2):
        # Eligibility only. The router's global model list does not prove service for this account.
        return "ready"

    def probe(self):
        raise EndpointError("blocked", "No billable probe on the backup model")

    def generate(self, prompt, max_tokens, stop, *, _body=None, _url=None, _convert=None, _chars=None, **kw):
        if _url and _url != _CHAT:
            raise EndpointError("blocked", "Unexpected inference provider destination")
        if _body is None:
            chat = getattr(prompt, "chat", None) or {"messages": [{"role": "user", "content": str(prompt)}]}
            _body = chatroute.body(self.model, chat, max_tokens, self.temperature, self.stream, self.extra)
            _chars = chatroute.chars(chat)
        # Pass the chat body directly. A rejected request must never be retried on /completions.
        return super().generate("", max_tokens, stop, _body=_body, _url=_CHAT, _chars=_chars,
                                _convert=_ProviderDeltas, **kw)

    def _post(self, body, read_timeout, on_piece, url=None, *args, **kw):
        if url != _CHAT or not body.get("messages"):
            raise EndpointError("blocked", "Factory only accepts chat requests")
        # Strip local cache identifiers and vLLM-only fields after all per-call options have been merged.
        clean = {k: v for k, v in body.items() if k in _FIELDS}
        clean["model"] = self.model_spec.served
        clean["max_tokens"] = min(clean["max_tokens"], self.model_spec.max_tokens)
        try:
            return super()._post(clean, read_timeout, on_piece, _CHAT, *args, **kw)
        except EndpointError as exc:
            if exc.kind in {"context_too_long", "context_full", "timeout", "blocked"}:
                raise
            # Providers may echo the prompt in an error. Never relay that text or start a GPU wake loop.
            kind = "endpoint_down" if exc.kind == "waking" or exc.status == 402 else exc.kind
            raise EndpointError(kind, "The backup provider could not complete this request", exc.status) from None
