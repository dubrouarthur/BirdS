"""Synthetic external chat provider. No endpoint, credentials, personal conversation or billing."""
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from birds.harness import models
from birds.harness.factory import FactoryClient
from birds.harness.llm import EndpointError
from birds.harness.template import TemplateTokenizer
from birds.web import settings
from tests.test_models import _app, _backend, _of, _sse, _Up

FACTORY = models.BIRD_35B_FACTORY.key
URL = "https://router.huggingface.co/v1/chat/completions"
NOTICE = {"X-Bird-Factory-Notice": FACTORY}


def _provider():
    calls = []

    def respond(r):
        assert str(r.url) == URL and r.method == "POST"
        assert r.headers["authorization"] == "Bearer synthetic"
        calls.append(json.loads(r.content))
        return httpx.Response(200, json={
            "choices": [{"message": {"role": "assistant", "content": "Bonjour."}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 23, "completion_tokens": 2},
        })

    llm = FactoryClient("synthetic", transport=httpx.MockTransport(respond))
    return llm, calls


def test_factory_uses_only_chat_even_with_plain_text_and_ignores_routing_overrides():
    llm, calls = _provider()
    assert settings._served(FACTORY) == models.DEFAULT
    with pytest.raises(EndpointError):
        llm.probe()
    assert llm.health_status() == "ready" and not calls
    assert llm.generate("Bonjour", 20000, [], extra={"cache_salt": "hidden", "model": "other"})["text"] == "Bonjour."
    assert llm.chat([{"role": "user", "content": "Bonjour"}], 16, extra={"top_k": 10})["text"] == "Bonjour."
    assert calls[0]["max_tokens"] == 8192
    for data in calls:
        # the first measured provider (models.BIRD_35B_FACTORY.providers), never the caller's « other »
        assert data["model"] == "Qwen/Qwen4-35B-A3B:primeintellect" and data["messages"][-1]["content"] == "Bonjour"
        assert not {"top_k", "chat_template_kwargs", "skip_special_tokens", "cache_salt", "prompt"} & data.keys()
    with pytest.raises(EndpointError):
        llm.generate("test", 32, [], _url="https://other.invalid/")
    assert len(calls) == 2


def test_factory_stream_keeps_split_tool_arguments_and_usage_without_private_reasoning():
    def respond(r):
        chunks = [
            {"reasoning": "private"},
            {"reasoning_content": "private"},
            {"content": "Calcul."},
            {"tool_calls": [{"index": 0, "function": {"name": "calc", "arguments": '{"x":'}}]},
            {"tool_calls": [{"index": 0, "function": {"arguments": "42}"}}]},
        ]
        events = [{"choices": [{"delta": d}]} for d in chunks]
        events.append({"choices": [], "usage": {"prompt_tokens": 23, "completion_tokens": 11}})
        sse = "".join("data: " + json.dumps(event) + "\n\n" for event in events) + "data: [DONE]\n\n"
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, text=sse)

    llm = FactoryClient("synthetic", transport=httpx.MockTransport(respond))
    pieces = []
    out = llm.generate("test", 150, [], on_token=pieces.append)
    assert out["text"] == "".join(pieces) and out["text"].startswith("Calcul.")
    assert "private" not in out["text"] and "<think>" not in out["text"]
    assert "<function=calc>" in out["text"] and "<parameter=x>\n42\n" in out["text"]
    assert (out["prompt_tokens"], out["completion_tokens"]) == (23, 11)


@pytest.mark.parametrize("code", [302, 401, 402, 404, 429, 503])
def test_paid_requests_never_follow_redirects_names_or_gpu_wake_retries(code):
    calls = []

    def respond(r):
        calls.append(str(r.url))
        return httpx.Response(code, headers={"Location": "https://unrelated.invalid/"},
                              text="private data. Valid aliases: another/model.")

    llm = FactoryClient("synthetic", transport=httpx.MockTransport(respond))
    with pytest.raises(EndpointError) as err:
        llm.generate("Bonjour", 40, [])
    # a rate limit (429) or an unavailable provider (503) generated nothing: each measured provider is asked once,
    # then the router's own choice, always at the same address; anything else is never sent a second time
    routes = len(models.BIRD_35B_FACTORY.providers) + 1
    assert calls == [URL] * (routes if code in (429, 503) else 1) and llm.model == "Qwen/Qwen4-35B-A3B"
    assert "private data" not in str(err.value)


def test_live_switch_between_health_and_chat_never_silently_exports_a_conversation(monkeypatch):
    monkeypatch.setenv("BIRD_NEXTSTEPS", "on")
    app, four, big = _app(True, "down")
    hosted = app.state.hosted
    llm, calls = _provider()
    spec = models.BIRD_35B_FACTORY
    tok = models.tokenizer_for(TemplateTokenizer(), spec, own=models.template_of(spec))
    hosted.extra[FACTORY] = _backend(llm, FACTORY, tok)
    hosted.extra[FACTORY].config.update({**spec.config(), **models.energy_config(spec)})
    hosted.status[FACTORY] = _Up("ready")
    hosted.status[models.DEFAULT] = _Up("down")
    hosted.switch.set(["bird-35b", FACTORY])
    body = {"messages": [{"role": "user", "content": "Bonjour"}]}
    with TestClient(app) as c:
        health = c.get("/api/health").json()
        assert [m["id"] for m in health["models"] if m["label"] == "Bird35B"] == [FACTORY]
        assert health["model_label"] == "Bird35B" and health["model_state"] == "ready"
        assert not health["models_paused"] and not health["models_off"]
        assert c.post("/api/endpoint/test", json={}).json()["status"] == "configured"
        assert c.post("/api/title", json={"question": "Bonjour"}).json()["source"] == "none"
        refused = c.post("/api/chat", json=body)
        assert refused.status_code == 409 and refused.json()["detail"]["code"] == "factory_notice_required"
        stale = {"X-Bird-Displayed-Model": "bird-35b", **NOTICE}
        assert c.post("/api/chat", json=body, headers=stale).status_code == 409
        assert not calls and not four.prompts and not big.prompts
        ident = {"messages": [{"role": "user", "content": "Tu t’appelles Qwen ?"}]}
        named = c.post("/api/chat", json=ident, headers={"X-Bird-Displayed-Model": FACTORY})
        assert "Bird" in _of(_sse(named), "answer")[0]["content"] and not calls
        body["messages"][0]["content"] = "Écris le mot bonjour."
        r = c.post("/api/chat", json=body, headers=NOTICE)
        assert r.status_code == 200 and len(calls) == 1
        usage = _of(_sse(r), "usage")
        assert len(usage) == 1 and usage[0]["model_id"] == FACTORY
        assert usage[0]["energy_kind"] == "estimated" and usage[0]["energy_basis"]["profile"] == "a100"
        assert usage[0]["energy_wh"] == pytest.approx(0.002468)
        n = len(calls)
        hosted.switch.set([])
        assert c.post("/api/chat", json=body, headers=NOTICE).status_code == 503
        hosted.switch.set(["bird-35b", FACTORY])
        hosted.status["bird-35b"].note("ready")
        health = c.get("/api/health").json()
        assert health["model_label"] == "Bird35B"
        assert [m["id"] for m in health["models"] if m["label"] == "Bird35B"] == ["bird-35b"]
        assert c.post("/api/chat", json=body, headers=NOTICE).status_code == 200
        assert big.prompts and len(calls) == n and not four.prompts
