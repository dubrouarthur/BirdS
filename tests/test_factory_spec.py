"""The final hosted choice uses one fixed external provider. No requests leave these tests."""
import json

import httpx
import pytest

from birds.harness import agentsystem, models
from birds.harness.template import TemplateTokenizer
from birds.web import models_web
from birds.web.server import harness_config
from birds.web.settings import Settings

FACTORY = models.BIRD_35B_FACTORY
KEY = "BIRD_MODEL_35B_FACTORY_API_KEY"


def test_factory_is_last_online_only_and_keeps_its_own_capabilities():
    assert models.PRIORITY == ("bird-35b-fast", "bird-35b", "bird-s-4b", "bird-35b-factory")
    assert models.spec("bird-35b-factory") is FACTORY
    assert FACTORY.label == models.BIRD_35B.label == "Bird35B" and not FACTORY.local and not FACTORY.local_files
    assert agentsystem.default_of(FACTORY) == "agent_loop"
    assert not agentsystem.refusal(FACTORY, "agent_loop")
    assert FACTORY.env_system == "BIRD_MODEL_35B_FACTORY_AGENT_SYSTEM"
    caps = models.capabilities(FACTORY)
    assert caps["tools"] and caps["images"] == "read"
    assert not caps["effort"] and not caps["effort_levels"] and not caps["thinking"]
    assert (caps["context_tokens"], caps["max_output_tokens"]) == (32_768, 8192)
    assert models.energy_public(FACTORY)["status"] == "pending"
    assert models.energy_config(FACTORY)["wh_per_1k_out"] is None


def test_same_product_name_never_selects_a_route_or_confuses_the_two_profiles():
    full = models.spec("bird-35b")
    assert full.description == FACTORY.description
    assert full.key != FACTORY.key and not models.known(full.label)
    assert full.local and full.local_files and not FACTORY.local
    assert full.vision and not FACTORY.vision and full.tool_loop and FACTORY.tool_loop
    assert full.served != FACTORY.served and full.env_key != FACTORY.env_key
    for spec in (full, FACTORY):
        profile = models.public(spec, available=True, reason=None, default=False)
        assert profile["id"] == spec.key and profile["label"] == "Bird35B"
        assert all("Bird35B" in s and "Factory" not in s and "Full" not in s for s in spec.identity.values())


@pytest.mark.parametrize(("keys", "expected"), [
    ({KEY: " dedicated-test ", "HF_TOKEN": "provider-test", "HF": "short-test"}, "dedicated-test"),
    ({KEY: " ", "HF_TOKEN": " provider-test ", "HF": "short-test"}, "provider-test"),
    ({"HF_TOKEN": " ", "HF": " short-test "}, "short-test"),
])
def test_only_the_factory_token_is_configurable_and_stays_private(keys, expected):
    env = {
        **keys,
        "BIRD_BASE_URL": "https://default.invalid/v1",
        "BIRD_MODEL_35B_FACTORY_BASE_URL": "https://other.invalid/v1",
        "BIRD_MODEL_35B_FACTORY": "another-model",
        "BIRD_MODEL_35B_FACTORY_CONTEXT": "999999",
        "BIRD_MODEL_35B_FACTORY_ROUTE": "raw",
    }
    settings = Settings.from_env(env)
    ep = settings.model_endpoints[FACTORY.key]
    assert ep == models.Endpoint("https://router.huggingface.co/v1", "Qwen/Qwen4-35B-A3B", expected, "chat", 32_768)
    assert expected not in repr(ep) and expected not in repr(settings)
    public = json.dumps(models.public(FACTORY, available=True, reason=None, default=False))
    for hidden in (expected, KEY, "HF_TOKEN", "huggingface", "Qwen", "https://"):
        assert hidden not in public
    assert not models.endpoint(models.BIRD_S_4B, env).api_key


def test_no_factory_from_a_hosted_model_key_even_if_it_looks_like_a_provider_token():
    env = {KEY: " ", "HF_TOKEN": "", "HF": " ", "BIRD_API_KEY": "hf_fixture",
           "BIRD_MODEL_35B_API_KEY": "another-test", "BIRD_MODEL_35B_FACTORY_BASE_URL": "https://other.invalid/v1"}
    assert models.endpoint(FACTORY, env) is None
    assert FACTORY.key not in Settings.from_env(env).model_endpoints


@pytest.mark.parametrize("thinking", [True, False])
def test_factory_template_keeps_chat_tools_without_vllm_switches_or_images(thinking):
    tok = models.tokenizer_for(TemplateTokenizer(), FACTORY, own=models.template_of(FACTORY))
    tools = [{"type": "function", "function": {"name": "lookup", "parameters": {"type": "object"}}}]
    messages = [{"role": "system", "content": "You are Bird."},
                {"role": "user", "content": "Look up the report.", "images": ["private"]}]
    prompt = tok.with_images(["private"]).with_level("albatros").apply_chat_template(
        messages, tools=tools, enable_thinking=thinking, add_generation_prompt=True)
    assert prompt.chat["tools"] == tools
    assert FACTORY.label in prompt.chat["messages"][0]["content"]
    assert prompt.chat["images"] == [] and "private" not in json.dumps(prompt.chat)
    assert prompt.chat["kwargs"] == {} and (prompt + "done</think>").chat["kwargs"] == {}
    assert FACTORY.sampling_for(thinking, "code") == {}
    assert messages[-1]["images"] == ["private"]


def test_factory_builds_a_chat_client_without_network(monkeypatch):
    monkeypatch.setattr(httpx.Client, "send", lambda *a, **kw: pytest.fail("unexpected network request"))
    settings = Settings.from_env({"BIRD_BASE_URL": "https://default.invalid/v1", KEY: "factory-test"})
    backend = models_web.build_extra(settings, harness_config, lambda _: None)[FACTORY.key]
    assert backend.model_key == FACTORY.key and backend.llm.model_spec is FACTORY
    assert backend.llm.route == "chat" and backend.llm.model == FACTORY.served
    assert backend.llm.context_limit == backend.config["context_tokens"] == FACTORY.context_tokens
    assert backend.config["energy_model"] == FACTORY.key and backend.config["gpu_watts"] is None
