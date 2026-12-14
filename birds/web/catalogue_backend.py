"""One admin-published BirdCloud route per turn. No discovery or registry mutation."""
from __future__ import annotations

import re
from contextlib import contextmanager
from dataclasses import replace
from typing import TYPE_CHECKING

import httpx

from birds.harness import models
from birds.harness.factory import PartnerClient
from birds.harness.llm import EndpointError
from birds.harness.template import TemplateTokenizer
from birds.web import models_web, vault

if TYPE_CHECKING:
    from birds.web.backends import HarnessBackend

# OVHcloud's AI Endpoints catalogue links to /doc/<model>/openapi.json on this origin.
_PROVIDERS = {
    "hf": ("Hugging Face Inference Providers", "BIRD_CATALOGUE_HF_TOKEN", models.FACTORY_BASE_URL,
           re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,95}/[A-Za-z0-9][A-Za-z0-9_.-]{0,95}:[a-z0-9][a-z0-9-]{0,47}")),
    "ovh": ("OVHcloud AI Endpoints", "BIRD_CATALOGUE_OVH_TOKEN", "https://oai.endpoints.kepler.ai.cloud.ovh.net/v1",
            re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}")),
}
_BASE_BY_SECRET = {name: origin for _, name, origin, _ in _PROVIDERS.values()}
_INKLING = "thinkingmachines/Inkling-2-Small:cloudflare"
_INKLING_ID = "ext-inkling-2-small"
# Exact, reviewed bindings for the shared BirdCloud HF credential. A custom catalogue
# entry (including a changed provider suffix) always needs its own provider setting.
_SHARED_HF = {
    _INKLING_ID: _INKLING,
    "ext-qwen35-9b": "Qwen/Qwen3.5-9B:deepinfra",
    "ext-oss-20b": "openai/gpt-oss-20b:deepinfra",
    "ext-oss-120b": "openai/gpt-oss-120b:deepinfra",
    "ext-qwen-coder-next": "Qwen/Qwen3-Coder-Next:parasail",
    "ext-qwen38-27b": "Qwen/Qwen3.8-27B:deepinfra",
    "ext-qwen-vl-235b": "Qwen/Qwen3-VL-235B-A22B-Instruct:deepinfra",
    "ext-qwen-coder-480b": "Qwen/Qwen3-Coder-480B-A35B-Instruct:deepinfra",
    "ext-qwen35-397b": "Qwen/Qwen3.5-397B-A17B:deepinfra",
}
_PROVIDER_ID = {v: v.partition(":")[0].lower() for v in _SHARED_HF.values()}
_PROVIDER_ID[_SHARED_HF["ext-qwen-coder-480b"]] = "qwen/qwen3-coder"
_EFFORTS = {
    _INKLING: ("minimal", "low", "medium", "high", "max"),
    _SHARED_HF["ext-oss-20b"]: ("low", "low", "medium", "high", "high"),
    _SHARED_HF["ext-oss-120b"]: ("low", "low", "medium", "high", "high"),
    _SHARED_HF["ext-qwen38-27b"]: ("none", "low", "medium", "medium", "xhigh"),
}


def valid_remote(provider, remote_model) -> bool:
    """Require one named provider. HF's routing policies can select a different provider per request."""
    if not isinstance(provider, str) or provider not in _PROVIDERS or not isinstance(remote_model, str):
        return False
    if provider == "hf" and remote_model.partition(":")[2] in {"auto", "fastest", "cheapest", "preferred", "balanced"}:
        return False
    return ".." not in remote_model and bool(_PROVIDERS[provider][3].fullmatch(remote_model))


def _profile(rate: dict) -> models.ModelSpec:
    """Validate route fields again at the transport boundary, independently of prices and UI state."""
    if not isinstance(rate, dict):
        raise ValueError("Invalid catalogue entry")
    key, label, provider = rate.get("id"), rate.get("label"), rate.get("provider")
    remote, context, vision = rate.get("remote_model"), rate.get("context"), rate.get("vision")
    if (not isinstance(key, str) or not re.fullmatch(r"ext-[a-z0-9-]{1,36}", key)
            or not isinstance(label, str) or not re.fullmatch(r"[\w .()+-]{1,48}", label)
            or label != label.strip() or "  " in label
            or re.fullmatch(r"bird\s*(?:35b?|4b?|full|factory).*", label, re.I)
            or not valid_remote(provider, remote)
            or type(context) is not int or not 8192 <= context <= 1_048_576 or type(vision) is not bool):
        raise ValueError("Invalid catalogue model")
    _, token, _, _ = _PROVIDERS[provider]
    efforts = _EFFORTS.get(remote)
    if vision:
        description = (("Documents longs et images", "Long documents and images") if context >= 131_072
                       else ("Textes et images", "Text and images"))
    elif remote in (_SHARED_HF["ext-qwen-coder-next"], _SHARED_HF["ext-qwen-coder-480b"]):
        description = ("Code et outils", "Coding and tools")
    elif efforts:
        description = ("Raisonnement et outils", "Reasoning and tools")
    else:
        description = ("Textes et outils", "Text and tools")
    profile = models._explicit(key, label, "CATALOGUE", remote, context, description, vision=vision, efforts=efforts)
    return replace(profile, env_key=token, env_system=None, max_tokens=min(profile.max_tokens, context // 2))


def _key(rate, spec):
    if rate.get("enabled", True) is not True:
        return None
    value = vault.setting(spec.env_key)
    # Never borrow a key dedicated to Bird35B, switch after rejection or follow a changed route.
    if value is None and rate["provider"] == "hf" and _SHARED_HF.get(spec.key) == spec.served:
        shared = vault.setting("BIRD_CATALOGUE_SHARED_HF")
        if spec.key == _INKLING_ID and shared != "0":
            shared = vault.setting("BIRD_INKLING_SHARED_HF") or shared
        cloud = vault.setting("VERCEL") == "1" and vault.setting("VERCEL_ENV") == "production"
        if shared == "1" or (shared is None and cloud):
            value = vault.setting("HF_TOKEN") or vault.setting("HF")
    return vault.clean(vault.SPECS[spec.env_key], value)


def ready(rate: dict) -> bool:
    """Local eligibility only. Do not query or wake a model while displaying the catalogue."""
    try:
        return bool(_key(rate, _profile(rate)))
    except ValueError:
        return False


def public(rate: dict) -> dict:
    spec = _profile(rate)
    available = bool(_key(rate, spec))
    result = models.public(spec, available=available, reason=None if available else "not_configured", default=False)
    if not spec.vision:
        result["capabilities"]["images"] = None  # never hand off to another OCR model
    return result


class _OneRequest:
    """The dynamic backend owns no persistent connection, cookies or environment proxy."""

    @staticmethod
    @contextmanager
    def stream(*args, **kwargs):
        with httpx.Client(trust_env=False, follow_redirects=False) as client:
            with client.stream(*args, **kwargs) as response:
                yield response


class _Client(PartnerClient):
    HTTP = _OneRequest

    def __init__(self, spec, api_key, timeout):
        self.BASE_URL = _BASE_BY_SECRET[spec.env_key]
        self.SPEC = spec
        super().__init__(api_key, timeout=timeout)

    def _post(self, body, read_timeout, on_piece, url=None, meta=None, piece=None, **kw):
        # HF can omit the routing suffix in its response. Reject unrelated names before emitting
        # text or decoding tools. Usage-only frames and subsequent deltas can omit the model.
        served = self.SPEC.served
        accepted = {served, served.partition(":")[0]}
        if served in _PROVIDER_ID:
            accepted.add(_PROVIDER_ID[served])
        verified = False

        def checked(obj):
            nonlocal verified
            if "model" in obj:
                if not isinstance(obj["model"], str) or obj["model"] not in accepted:
                    raise EndpointError("blocked", "Unrecognized response model")
                verified = True
            if obj.get("choices") and not verified:
                raise EndpointError("blocked", "Missing response model")
            return piece(obj)

        try:
            result = super()._post(body, read_timeout, on_piece, url, meta, checked, **kw)
        except EndpointError as exc:
            # Do not let the generic vLLM client retry a provider refusal with modified options.
            if exc.kind in {"bad_request", "context_too_long", "context_full"}:
                kind = "blocked" if exc.kind == "bad_request" else "context_full"
                raise EndpointError(kind, "The catalogue provider rejected this request", exc.status) from None
            raise
        if not verified:
            raise EndpointError("blocked", "Missing response model")
        return result


def build(rate: dict, settings, harness_config, fetch_client) -> HarnessBackend:
    from birds.web.backends import HarnessBackend

    spec = _profile(rate)
    key = _key(rate, spec)
    if not key:
        raise ValueError("Catalogue model unavailable")
    llm = _Client(spec, key, settings.max_seconds)
    llm.served_context = llm.context_limit = spec.context_tokens
    cfg = {**harness_config(settings), **spec.config(), **models.energy_config(spec), "measure_gpu": False}
    backend = HarnessBackend(llm, models.tokenizer_for(TemplateTokenizer(), spec), model=spec.served,
                             config=cfg, http=fetch_client(settings), cache_isolation=settings.cache_isolation)
    backend.model_key, backend.images, backend.served_context = spec.key, spec.vision, spec.context_tokens
    backend.canvas, backend.history_facts = settings.canvas, settings.history_facts
    backend.system_tokens = models_web.system_tokens(backend)
    backend.history_tokens, backend.msg_cap_tokens = models.fit_history(spec, spec.context_tokens, backend.system_tokens)
    return backend
