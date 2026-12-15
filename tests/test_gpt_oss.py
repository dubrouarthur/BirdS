"""Opt-in external model routing. All credentials, prompts, model traffic and confirmations are synthetic."""

import base64
import io
import json
from dataclasses import replace

import httpx
import pytest
from fastapi.testclient import TestClient

from birds.harness import agentsystem, answer_cache, brandguard, models, router
from birds.harness.factory import ExplicitClient, FactoryClient
from birds.harness.llm import EndpointError, FakeClient
from birds.harness.template import TemplateTokenizer
from birds.parse import parse_output
from birds.web import models_web, tokens
from birds.web.admin import models_view
from birds.web.model_switch import ModelSwitch, SwitchConflict
from birds.web.server import harness_config
from birds.web.settings import Settings
from tests.test_models import _app, _backend, _of, _sse, _Up

SPEC = models.GPT_OSS_120B
KEY = SPEC.key
URL = "https://router.huggingface.co/v1/chat/completions"
ENV = {"BIRD_MODEL_CHOICE": "1", "BIRD_MODEL_GPT_OSS_120B_API_KEY": "synthetic"}


def _client(calls, status=200, key=KEY):
    def handle(request):
        assert request.method == "POST" and str(request.url) == URL
        assert request.headers["authorization"] == "Bearer synthetic"
        calls.append(json.loads(request.content))
        if status != 200:
            return httpx.Response(status, text="private data. Valid aliases: another/model.")
        return httpx.Response(200, json={
            "choices": [{"message": {"role": "assistant", "reasoning_content": "private", "content": "Bonjour."},
                         "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 23, "completion_tokens": 8},
        })

    return ExplicitClient(key, "synthetic", transport=httpx.MockTransport(handle))


def _tok(spec=SPEC):
    return models.tokenizer_for(TemplateTokenizer(), spec, own=models.template_of(spec))


def test_gpt_requires_choice_and_its_own_secret_and_skips_shared_cache(monkeypatch):
    monkeypatch.setattr(httpx.Client, "send", lambda *a, **kw: pytest.fail("unexpected network request"))
    monkeypatch.setattr(answer_cache, "wrap", lambda *_: pytest.fail("shared answer cache"))
    fallback = {"HF": "h", "HF_TOKEN": "hf", "BIRD_API_KEY": "api", "BIRD_MODEL_35B_FACTORY_API_KEY": "factory"}
    assert models.endpoint(SPEC, {**fallback, SPEC.env_key: "  "}) is None
    assert KEY not in Settings.from_env({**fallback, "BIRD_MODEL_CHOICE": "1"}).model_endpoints
    assert KEY not in Settings.from_env({SPEC.env_key: "synthetic"}).model_endpoints
    settings = Settings.from_env({**ENV, "BIRD_SERVED_MODEL": KEY, "BIRD_MODEL_GPT_OSS_120B_ROUTE": "raw",
                                  "BIRD_MODEL_GPT_OSS_120B_BASE_URL": "https://other.invalid"})
    assert settings.served_model == models.DEFAULT and KEY not in models.PRIORITY
    ep = settings.model_endpoints[KEY]
    assert ep == models.Endpoint(models.FACTORY_BASE_URL, "openai/gpt-oss-120b:deepinfra", "synthetic", "chat", 131072)
    assert "synthetic" not in repr(ep) + repr(settings)
    backend = models_web.build_extra(settings, harness_config, lambda _: None)[KEY]
    assert isinstance(backend.llm, ExplicitClient) and backend.llm.context_limit == 131072
    assert agentsystem.default_of(SPEC) == "agent_loop"
    assert not models_web.build_extra(replace(settings, model_choice=False), harness_config, lambda _: None)
    for bad in [{"model": "other"}, {"context": 8192}, {"base_url": "https://other.invalid"}, {"route": "raw"}]:
        invalid = replace(settings, model_endpoints={KEY: replace(ep, **bad)})
        assert not models_web.build_extra(invalid, harness_config, lambda _: None)


@pytest.mark.parametrize(("level", "expected"), [
    ("colibri", "low"), ("hirondelle", "low"), ("faucon", "medium"), ("chouette", "high"), ("albatros", "high"),
])
def test_tools_effort_and_text_only_without_paid_probes(level, expected):
    calls = []
    llm = _client(calls)
    with pytest.raises(EndpointError):
        llm.probe()
    assert llm.status() == "ready" and router.structured_kind(llm) == "response_format"
    factory = FactoryClient("synthetic", transport=httpx.MockTransport(lambda _: pytest.fail("billable probe")))
    assert router.structured_kind(factory) == "" and not calls
    assert models.capabilities(SPEC)["effort_levels"][level] == expected
    tools = [{"type": "function", "function": {"name": "lookup", "parameters": {"type": "object"}}}]
    prompt = _tok().with_images(["private"]).with_level(level).apply_chat_template(
        [{"role": "user", "content": "Bonjour"}], tools=tools, enable_thinking=level != "colibri",
        add_generation_prompt=True)
    answer = llm.generate(prompt, 32_000, [], extra={"cache_salt": "private", "model": "other"})
    # The internal template opens reasoning for every level but Colibri.
    # Check its exact boundary as well as what reaches the reader.
    assert answer["text"] == ("" if level == "colibri" else "</think>") + "Bonjour."
    assert answer["completion_tokens"] == 8
    assert parse_output(answer["text"]) == {"reasoning": "", "content": "Bonjour.", "tool_calls": []}
    data, = calls
    assert data["reasoning_effort"] == expected and data["model"] == SPEC.served
    assert data["max_tokens"] == 16384 and data["tools"] == tools
    assert "chat_template_kwargs" not in data and "private" not in json.dumps(data)
    with pytest.raises(EndpointError):
        llm.chat([{"role": "user", "content": [{"type": "image_url", "image_url": {"url": "private"}}]}], 16)
    assert len(calls) == 1
    structured = router.structured_extra("response_format", {"type": "object"})
    llm.generate(prompt + "done</think>", 128, [], extra=structured)
    assert calls[-1]["reasoning_effort"] == "low" and calls[-1]["response_format"] == structured["response_format"]


@pytest.mark.parametrize("options", [{"choice": False}, {"local": True}, {"demo": True}, {"configured": False}])
def test_hidden_or_missing_is_never_replaced(options):
    default = None if options.get("demo") else _backend(FakeClient([]), models.DEFAULT)
    extra = {KEY: _backend(_client([]), KEY)} if options.get("configured", True) else {}
    hosted = models_web.Hosted(default, extra, local=options.get("local", False), choice=options.get("choice", True))
    assert hosted.choose(KEY) == (KEY, "model_unavailable") and hosted.for_turn(KEY) is None
    assert not any(row["id"] == KEY for row in hosted.public() + models_view(hosted)["models"])


@pytest.mark.parametrize("status", [302, 401, 402, 404, 429, 503])
def test_no_automatic_selection_redirect_or_fallback(status):
    calls = []
    default = _backend(FakeClient(["other"]), models.DEFAULT)
    hosted = models_web.Hosted(default, {KEY: _backend(_client(calls, status), KEY)}, choice=True,
                               preferred=KEY, served=KEY)
    hosted.status[models.DEFAULT] = _Up("ready")
    assert hosted.served == models.DEFAULT and hosted.current() is default
    assert hosted.choose(None) == (models.DEFAULT, None) and hosted.choose(KEY) == (KEY, None)
    assert hosted.alternative(KEY) is None and hosted.next_after(KEY) is None
    token = tokens.sign({"bind": KEY}, b"synthetic", 60)
    assert hosted.bound(token, b"synthetic", models.DEFAULT, lambda b: b.model_key) == models.DEFAULT
    assert hosted.bound(token, b"synthetic", KEY, lambda b: b.model_key) == KEY
    assert hosted.ranked() == [] and not calls
    with pytest.raises(EndpointError) as err:
        hosted.for_turn(KEY).llm.generate("Bonjour", 64, [])
    assert len(calls) == 1 and not default.llm.prompts and "private" not in str(err.value)
    hosted.status[KEY].note("down")
    assert hosted.for_turn(KEY) is None and hosted.choose(KEY) == (KEY, "model_unavailable")


def test_admin_stale_read_cannot_enable_external_providers_or_erase_hidden_preferences():
    switch = ModelSwitch()
    switch.attach(lambda *_: None)
    assert not any(switch.on(k) for k in models.EXTERNAL_KEYS)
    switch = ModelSwitch(frozenset({KEY, models.DEFAULT}))
    hidden = frozenset({KEY})
    assert switch.set([], previous=[models.DEFAULT], hidden=hidden) == {KEY}
    with pytest.raises(SwitchConflict):
        switch.set([], previous=[models.DEFAULT], hidden=hidden)


def test_manual_only_configuration_does_not_probe_disabled_primary():
    calls = []
    primary = _backend(FakeClient([]), models.DEFAULT)
    hosted = models_web.Hosted(primary, {KEY: _backend(_client(calls), KEY)}, choice=True,
                               switch=ModelSwitch(frozenset({KEY})))
    hosted.status[models.DEFAULT].get = lambda: pytest.fail("disabled primary was probed")
    assert hosted.lead_state() == "ready" and not hosted.all_off()
    assert hosted.current() is None and hosted.preselected() != KEY
    assert not calls


def test_pinned_paid_turn_never_discovers_or_uses_another_profile(monkeypatch):
    primary = _backend(FakeClient(["other"]), models.DEFAULT)
    chosen = _backend(FakeClient([]), models.BIRD_35B.key)
    hosted = models_web.Hosted(primary, {chosen.model_key: chosen})
    monkeypatch.setattr(hosted, "current", lambda: pytest.fail("unexpected background probe"))
    monkeypatch.setattr(hosted, "next_after", lambda _: pytest.fail("unexpected fallback lookup"))

    def offline(*args, **kwargs):
        raise EndpointError("endpoint_down", "offline")

    monkeypatch.setattr(chosen.llm, "generate", offline)
    with pytest.raises(EndpointError):
        hosted.for_turn(chosen.model_key, allow_fallback=False).llm.generate("Hello", 10, [])
    assert not primary.llm.prompts
    assert hosted.for_turn(models.BIRD_35B_FAST.key, allow_fallback=False) is None
    hosted.switch.set([])
    for key in (models.DEFAULT, chosen.model_key, models_web.FACTORY):
        assert hosted.for_turn(key, allow_fallback=False) is None


@pytest.mark.parametrize(("spec", "served", "context", "effort", "vision"), [
    (SPEC, "openai/gpt-oss-120b:deepinfra", 131072, "high", False),
    (models.DEEPSEEK_FLASH, "deepseek-ai/DeepSeek-V4.1-Flash-1214:cloudflare", 1048576, "max", True),
    (models.DEEPSEEK_PRO, "deepseek-ai/DeepSeek-V4-Pro-0813:deepinfra", 1048576, "max", False),
    (models.QWEN_CODER, "Qwen/Qwen3-Coder-480B-A35B-Instruct:deepinfra", 262144, None, False),
    (models.QWEN_VL, "Qwen/Qwen3-VL-235B-A22B-Instruct:deepinfra", 262144, None, True),
    (models.MIMO_PRO, "XiaomiMiMo/MiMo-V2.6-Pro-RL:deepinfra", 1048576, None, False),
], ids=["gpt", "flash", "pro", "coder", "vl", "mimo"])
def test_each_profile_pins_its_own_secret_modalities_identity_and_effort(spec, served, context, effort, vision):
    settings = Settings.from_env({"BIRD_MODEL_CHOICE": "1", spec.env_key: "synthetic"})
    assert set(settings.model_endpoints) == {spec.key} and spec.key not in models.PRIORITY
    backend = models_web.build_extra(settings, harness_config, lambda _: None)[spec.key]
    assert backend.llm.context_limit == context and backend.images == vision
    assert models.capabilities(spec)["images"] == ("native" if vision else None)
    for question, lang in (("Quel est ton nom ?", "fr"), ("What is your underlying model?", "en")):
        identity = brandguard.direct_identity(question, spec.label)
        assert spec.label in identity and brandguard.check(identity, lang, question, spec.label) == (identity, [])
    assert not brandguard.direct_identity("Qui es-tu ? Corrige mon rapport.", spec.label)
    calls = []
    llm = _client(calls, key=spec.key)
    prompt = _tok(spec).with_level("albatros").apply_chat_template(
        [{"role": "user", "content": "Bonjour"}], enable_thinking=True, add_generation_prompt=True)
    llm.generate(prompt, 32, [], extra={"model": "other", "reasoning_effort": "xhigh"})
    data, = calls
    assert data["model"] == served and data.get("reasoning_effort") == effort
    if not effort:
        assert "reasoning_effort" not in data and not models.capabilities(spec)["thinking"]


@pytest.mark.parametrize("key", sorted(models.EXPLICIT_KEYS))
def test_media_never_uses_an_external_url_or_transmits_image_metadata(key):
    from PIL import Image, PngImagePlugin

    def message(url):
        return [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": url}}]}]

    calls = []
    llm = _client(calls, key=key)
    with pytest.raises(EndpointError):
        llm.chat(message("https://example.invalid/private.png"), 64)
    buf = io.BytesIO()
    tags = PngImagePlugin.PngInfo()
    tags.add_text("comment", "private text")
    Image.new("RGB", (2400, 320), "white").save(buf, format="PNG", pnginfo=tags)
    url = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
    if not llm.model_spec.vision:
        with pytest.raises(EndpointError):
            llm.chat(message(url), 64)
        assert not calls
        return
    llm.chat(message(url), 64)
    data, = calls
    image = data["messages"][0]["content"][0]["image_url"]["url"]
    raw = base64.b64decode(image.split(",", 1)[1])
    assert b"private text" not in raw and Image.open(io.BytesIO(raw)).width == 1568


@pytest.mark.parametrize("key", sorted(models.EXPLICIT_KEYS))
def test_chat_uses_explicit_displayed_choice_only_and_skips_automatic_suggestions(monkeypatch, key):
    spec = models.spec(key)
    monkeypatch.setenv("BIRD_NEXTSTEPS", "on")
    app, four, big = _app(True)
    app.state.cloud_offer = lambda request: {
        "remaining_micros": 2_000_000,
        "rates": {k: {"input_micros": 540000, "output_micros": 3240000} for k in models.EXPLICIT_KEYS},
    }
    calls = []
    hosted = app.state.hosted
    hosted.extra[key] = _backend(_client(calls, key=key), key, _tok(spec))
    hosted.extra[key].config.update({**spec.config(), **models.energy_config(spec)})
    hosted.status[key] = _Up()
    headers = {"X-Bird-Displayed-Model": key}
    body = {"model": key, "messages": [{"role": "user", "content": "Écris le mot bonjour."}]}
    with TestClient(app) as c:
        health = c.get("/api/health").json()
        row, = [r for r in health["models"] if r["id"] == key]
        assert not row["default"] and row["available"] and spec.served not in json.dumps(row)
        assert c.post("/api/chat", json=body).status_code == 409
        assert c.post("/api/chat", json=body, headers={"X-Bird-Displayed-Model": models.DEFAULT}).status_code == 409
        assert c.post("/api/chat", json={"messages": body["messages"]}, headers=headers).status_code == 409
        assert c.post("/api/chat", json={**body, "model": models.DEFAULT}, headers=headers).status_code == 409
        wrong = next(k for k in models.EXPLICIT_KEYS if k != key)
        assert c.post("/api/chat", json=body, headers={"X-Bird-Displayed-Model": wrong}).status_code == 409
        hosted.switch.set([models.DEFAULT])
        assert c.post("/api/chat", json=body, headers=headers).status_code == 409
        hosted.switch.set([key])
        assert c.post("/api/chat", json={"messages": body["messages"]}).status_code == 503
        assert not calls and not four.prompts and not big.prompts
        answer = c.post("/api/chat", json=body, headers=headers)
        assert answer.status_code == 200 and len(calls) == 1 and not four.prompts and not big.prompts
        assert _of(_sse(answer), "usage")[0]["model_id"] == key
        assert calls[0]["model"] == spec.served
