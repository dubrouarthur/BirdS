"""Published partner models, with synthetic vault keys and no network."""
import json

import httpx
import pytest

from birds.harness import models
from birds.harness.llm import CompletionsClient, EndpointError
from birds.web import catalogue_backend as catalogue
from birds.web import vault
from birds.web.settings import Settings

HF = {"id": "ext-bureau", "label": "Bureau 2", "provider": "hf", "remote_model": "Org/Model-2:provider",
      "context": 8192, "vision": False}
OVH = {**HF, "remote_model": "Modele-123", "provider": "ovh", "context": 1_048_576, "vision": True}
KEYS = {"BIRD_CATALOGUE_HF_TOKEN": "hf_fictitious000000", "BIRD_CATALOGUE_OVH_TOKEN": "fictitious.ovh.token"}


@pytest.fixture(autouse=True)
def isolate(monkeypatch):
    monkeypatch.setattr(vault, "setting", KEYS.get)
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", lambda *_: pytest.fail("unexpected network call"))


def build(rate):
    return catalogue.build(rate, Settings(), lambda _: {}, lambda _: None)


def mock(monkeypatch, reply):
    real = httpx.Client
    clients, requests = [], []

    def handle(request):
        requests.append(request)
        return reply

    def client(**kw):
        assert kw["trust_env"] is False and kw["follow_redirects"] is False
        clients.append(real(transport=httpx.MockTransport(handle), **kw))
        return clients[-1]

    monkeypatch.setattr(httpx, "Client", client)
    return clients, requests


@pytest.mark.parametrize(("rate", "provider", "url"), [
    (HF, "Hugging Face", "https://router.huggingface.co/v1/chat/completions"),
    (OVH, "OVHcloud", "https://oai.endpoints.kepler.ai.cloud.ovh.net/v1/chat/completions"),
])
def test_catalogue_route_is_per_turn_and_never_uses_a_custom_origin(monkeypatch, rate, provider, url):
    assert catalogue.ready(rate)
    row = catalogue.public(rate)
    assert row["available"] and not row["default"] and not row["local"]
    assert row["label"] == rate["label"] and row["id"] == rate["id"]
    assert all(row["description"][lang] and provider not in row["description"][lang] for lang in ("fr", "en"))
    assert row["capabilities"]["images"] == ("native" if rate["vision"] else None)
    assert row["capabilities"]["context_tokens"] == rate["context"] and row["capabilities"]["tools"]
    assert not any(v in json.dumps(row) for v in (*KEYS.values(), *KEYS, rate["remote_model"], "https:"))
    registry = dict(models.REGISTRY)
    backend = build({**rate, "base_url": "https://other.invalid", "api_key": "do-not-use"})
    assert models.REGISTRY == registry and not models.known(rate["id"])
    assert backend.model_key == rate["id"] and backend.images == rate["vision"]
    assert backend.config["context_tokens"] == backend.served_context == rate["context"]
    assert backend.config["measure_gpu"] is False and backend.config["gpu_watts"] is None
    llm = backend.llm
    assert llm.status() == "ready" and models.spec_of(llm).served == rate["remote_model"]
    with pytest.raises(EndpointError):
        llm.probe()
    with pytest.raises(EndpointError):
        llm.generate("Hello", 10, [], _url="https://other.invalid")
    clients, calls = mock(monkeypatch, httpx.Response(200, json={
        "model": rate["remote_model"].split(":")[0],
        "choices": [{"message": {"content": "Bonjour.", "reasoning_content": "private"}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 23, "completion_tokens": 4},
    }))
    answer = llm.chat([{"role": "user", "content": "Bonjour"}], 65_536,
                      extra={"model": "other", "cache_salt": "private", "base_url": "https://other.invalid"})
    assert answer["text"] == "Bonjour." and answer["completion_tokens"] == 4
    request, = calls
    assert clients[0].is_closed and str(request.url) == url and request.method == "POST"
    assert request.headers["authorization"] == "Bearer " + KEYS[f"BIRD_CATALOGUE_{rate['provider'].upper()}_TOKEN"]
    body = json.loads(request.content)
    assert body["model"] == rate["remote_model"] and body["max_tokens"] <= min(16_384, rate["context"] // 2)
    assert all(v not in request.content.decode() for v in (*KEYS.values(), "other.invalid", "private", "chat_template_kwargs"))


@pytest.mark.parametrize("rate", [HF, OVH])
def test_provider_keys_are_not_interchangeable_or_client_supplied(monkeypatch, rate):
    expected = f"BIRD_CATALOGUE_{rate['provider'].upper()}_TOKEN"
    monkeypatch.setattr(vault, "setting", lambda key: None if key == expected else "other-provider-token")
    assert vault.SPECS[expected].secret
    assert vault.clean(vault.SPECS[expected], KEYS[expected]) == KEYS[expected]
    assert vault.clean(vault.SPECS[expected], KEYS[expected] + "\rbad") is None
    assert not catalogue.ready({**rate, "api_key": "another-secret-value"})
    assert not catalogue.public(rate)["available"]
    with pytest.raises(ValueError):
        build(rate)


@pytest.mark.parametrize("fields", [
    {"provider": "http"}, {"provider": []}, {"id": "bird-35b"}, {"id": "ext-my/model"},
    {"label": "Bad\nname"}, {"context": 8191}, {"context": 1_048_577}, {"context": "8192"},
    {"vision": 1}, {"remote_model": "Org/Model"}, {"remote_model": "Org/Model:foo\n"},
    {"remote_model": "Org/a..b:provider"}, {"remote_model": "https://example.org"},
    {"remote_model": "Org/Model:fastest"}, {"remote_model": "Org/Model:cheapest"}, {"label": "Bird35B"},
    {"provider": "ovh"}, {"provider": "ovh", "remote_model": "other/path"}, {"enabled": False},
])
def test_invalid_or_disabled_rate_fails_closed(fields):
    assert not catalogue.ready({**HF, **fields})
    with pytest.raises(ValueError):
        build({**HF, **fields})


def stream(*items):
    data = "".join(f"data: {json.dumps(item)}\n\n" for item in items)
    return httpx.Response(200, headers={"content-type": "text/event-stream"}, text=data + "data: [DONE]\n\n")


def test_native_tool_calls_and_stream_usage(monkeypatch):
    backend = build(HF)
    tools = [{"type": "function", "function": {"name": "lookup", "parameters": {"type": "object"}}}]
    prompt = backend.tok.apply_chat_template([{"role": "user", "content": "Find it."}], tools=tools,
                                             add_generation_prompt=True, enable_thinking=False)

    def delta(**function):
        return {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": function}]}}]}

    clients, calls = mock(monkeypatch, stream(
        {"model": HF["remote_model"], **delta(name="lookup", arguments='{"id":')}, delta(arguments="42}"),
        {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]},
        {"usage": {"prompt_tokens": 25, "completion_tokens": 8}},
    ))
    result = backend.llm.generate(prompt, 512, [])
    assert json.loads(calls[0].content)["tools"] == tools
    assert "<function=lookup>" in result["text"] and "42" in result["text"]
    assert result["completion_tokens"] == 8 and clients[0].is_closed


@pytest.mark.parametrize("response", [
    httpx.Response(307, headers={"location": "https://other.invalid/collect"}),
    httpx.Response(400, text="private data"), httpx.Response(503, text="private data"),
    httpx.Response(200, json={"model": "Org/Model-2:other", "choices": [{"message": {"content": "private data"}}]}),
    httpx.Response(200, json={"choices": [{"message": {"content": "private data"}}]}),
    stream({"model": "Org/Model-2", "choices": []},
           {"model": "other", "choices": [{"delta": {"content": "private data"}}]}),
    stream(),
])
def test_no_redirect_retry_alias_or_unverified_output(monkeypatch, response):
    llm = build(HF).llm
    clients, calls = mock(monkeypatch, response)
    pieces = []
    with pytest.raises(EndpointError) as err:
        llm.generate("Hi", 64, [], on_token=pieces.append)
    assert not pieces and "private data" not in str(err.value)
    assert len(calls) == 1 and clients[0].is_closed


@pytest.mark.parametrize("rate", [HF, OVH])
def test_no_untrusted_media_urls(rate):
    with pytest.raises(EndpointError):
        build(rate).llm.chat([{"role": "user", "content": [
            {"type": "image_url", "image_url": {"url": "https://example.org/photo.png"}}]}], 16)


def test_http_adapter_cannot_override_a_pinned_connection():
    with pytest.raises(ValueError):
        CompletionsClient("https://example.invalid", "test", http=object(), egress=object())


def inkling_rate():
    from pathlib import Path

    return json.loads((Path(__file__).parents[1] / "deploy/catalogue/inkling-2-small.json").read_text())


def test_inkling_price_and_capabilities_match_cloudflare():
    from birds.web.cloud_pricing import StoredPrice, meets_margin
    from tests.test_cloud_prices import INITIAL

    rate = inkling_rate()
    price = StoredPrice.model_validate(INITIAL | {"models": [*INITIAL["models"], rate]})
    assert meets_margin(price)
    row = price.public_quote()["models"][-1]
    assert row["plan_ids"] == ["plus", "pro", "max"] and "remote_model" not in row
    caps = catalogue.public(rate)["capabilities"]
    assert caps["tools"] and caps["images"] == "native" and caps["context_tokens"] == 1_048_576
    assert caps["effort_levels"] == dict(colibri="minimal", hirondelle="low", faucon="medium",
                                          chouette="high", albatros="max")


def test_only_the_pinned_inkling_route_can_use_the_shared_cloud_token(monkeypatch):
    cfg = {"HF": "hf_fictitious000000", "VERCEL_ENV": "production", "VERCEL": "1"}
    monkeypatch.setattr(vault, "setting", cfg.get)
    rate = inkling_rate()
    assert catalogue.ready(rate)
    assert not catalogue.ready(HF)
    assert not catalogue.ready(OVH)
    for wrong in ({"id": "ext-other"}, {"remote_model": "thinkingmachines/Inkling-2-Small:other"},
                  {"remote_model": "other/Inkling-2-Small:cloudflare"}, {"enabled": False}):
        assert not catalogue.ready(rate | wrong)
    cfg["BIRD_CATALOGUE_HF_TOKEN"] = "invalid"
    assert not catalogue.ready(rate)
    del cfg["BIRD_CATALOGUE_HF_TOKEN"]
    cfg["BIRD_INKLING_SHARED_HF"] = "0"
    assert not catalogue.ready(rate)
    del cfg["BIRD_INKLING_SHARED_HF"]
    cfg["VERCEL_ENV"] = "preview"
    assert not catalogue.ready(rate)
    cfg["BIRD_CATALOGUE_HF_TOKEN"] = KEYS["BIRD_CATALOGUE_HF_TOKEN"]
    assert catalogue.ready(rate)


@pytest.mark.parametrize("name", ["thinkingmachines/Inkling-2-Small", "thinkingmachines/inkling-2-small"])
def test_inkling_inference_pins_provider_and_accepts_only_its_declared_alias(monkeypatch, name):
    rate = inkling_rate()
    llm = build(rate).llm
    _, requests = mock(monkeypatch, httpx.Response(200, json={
        "model": name, "choices": [{"message": {"content": "OK"}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 23, "completion_tokens": 4},
    }))
    answer = llm.chat([{"role": "user", "content": "Bonjour"}], 256,
                      extra={"chat_template_kwargs": {"reasoning_effort": "high"}})
    assert answer["text"] == "OK"
    request, = requests
    assert str(request.url) == "https://router.huggingface.co/v1/chat/completions"
    body = json.loads(request.content)
    assert body["model"] == "thinkingmachines/Inkling-2-Small:cloudflare"
    assert body["reasoning_effort"] == "high" and "chat_template_kwargs" not in body


def apache_models():
    from pathlib import Path

    return json.loads((Path(__file__).parents[1] / "deploy/catalogue/hf-apache-2026-12-14.json").read_text())


@pytest.mark.parametrize("rate", apache_models(), ids=lambda r: r["id"])
def test_reviewed_model_bindings_only_accept_the_exact_hf_route(monkeypatch, rate):
    cfg = {"HF_TOKEN": "hf_fictitious000000", "VERCEL": "1", "VERCEL_ENV": "production"}
    monkeypatch.setattr(vault, "setting", cfg.get)
    assert catalogue.ready(rate)
    assert not catalogue.ready(rate | {"id": "ext-other"})
    assert not catalogue.ready(rate | {"remote_model": rate["remote_model"].split(":")[0] + ":other"})
    public = catalogue.public(rate)
    assert public["capabilities"]["tools"] and public["label"] == rate["label"]
    assert public["capabilities"]["images"] == ("native" if rate["vision"] else None)
    assert not any(word in json.dumps(public).lower() for word in
                   ("deepinfra", "hugging face", "parasail", "hf_fictitious", "https:", "remote_model"))
    alias = rate["remote_model"].partition(":")[0].lower()
    if rate["id"] == "ext-qwen-coder-480b":
        alias = "qwen/qwen3-coder"
    _, requests = mock(monkeypatch, httpx.Response(200, json={
        "model": alias, "choices": [{"message": {"content": "OK"}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 23, "completion_tokens": 4},
    }))
    result = build(rate).llm.chat([{"role": "user", "content": "Bonjour"}], 256)
    assert result["text"] == "OK"
    request, = requests
    assert str(request.url) == "https://router.huggingface.co/v1/chat/completions"
    assert json.loads(request.content)["model"] == rate["remote_model"]
    cfg["BIRD_CATALOGUE_SHARED_HF"] = "0"
    assert not catalogue.ready(rate)


def test_published_catalogue_matches_the_models_each_plan_can_run():
    from birds.web.cloud_pricing import StoredPrice, account_offer, meets_margin
    from tests.test_cloud_prices import INITIAL

    book = INITIAL | {"published": True, "models": [INITIAL["models"][0], inkling_rate(), *apache_models()]}
    price = StoredPrice.model_validate(book)
    assert meets_margin(price)
    for plan, expected in zip(price.plans, (1, 3, 6, 8, 10), strict=True):
        included = plan.credit_cents * 10000
        offer = {"plan_id": plan.id, "pricing": book, "month": "2026-12",
                 "included_micros": included, "remaining_micros": included}
        actual = account_offer(lambda *_, row=offer: {"ok": True, "offer": row}, "test")
        assert len(actual["rates"]) == expected
        assert set(actual["rates"]) == {m["id"] for m in book["models"]
                                        if plan.id in m.get("plan_ids", [plan.id])}
