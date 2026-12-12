"""Atelier's Qwen CLI and relay share limits from the same model endpoint."""
import httpx
import pytest

from birds.workshop import engine, relay

ENV = {"BIRD_MODEL_35B_FAST_BASE_URL": "https://fast.invalid/v1/",
       "BIRD_MODEL_35B_FAST_CONTEXT": "160000"}


def test_configured_cap_applies_to_cached_probe_and_never_raises_smaller_slot(monkeypatch):
    monkeypatch.setattr(engine, "_PROPS", {})
    calls = []

    def props(req):
        calls.append(req.url.path)
        return httpx.Response(200, json={"default_generation_settings": {"n_ctx": 262144 if len(calls) == 1 else 32768}})

    with httpx.Client(transport=httpx.MockTransport(props)) as client:
        assert engine.served_context(ENV, client=client, now=lambda: 0) == 160000
        smaller = {**ENV, "BIRD_MODEL_35B_FAST_CONTEXT": "65536"}
        assert engine.served_context(smaller, client=client, now=lambda: 1) == 65536
        assert engine.served_context(ENV, client=client, now=lambda: 301) == 32768
        assert calls == ["/props", "/props"]


def test_explicit_window_skips_probe_without_overriding_the_deployment(monkeypatch):
    monkeypatch.setattr(engine, "served_context", lambda *_: pytest.fail("no discovery needed"))
    for offered, expected in [(262144, 160000), (32768, 32768)]:
        turn = engine.EngineTurn(None, relay_url="", token="", turn_id="test", state={}, win=offered, env=ENV)
        assert turn.win == expected


def test_model_probe_cache_is_per_model_and_short_lived_on_failure(monkeypatch):
    monkeypatch.setattr(engine, "_PROPS", {})
    calls = []

    def models(req):
        calls.append(req.url.path)
        if req.url.path == "/props" or len(calls) <= 2:
            return httpx.Response(404)
        return httpx.Response(200, json={"data": [{"id": "a", "max_model_len": 32768},
                                                 {"id": "b", "max_model_len": 65536}]})

    with httpx.Client(transport=httpx.MockTransport(models)) as client:
        a = {**ENV, "BIRD_MODEL_35B_FAST": "a"}
        b = {**ENV, "BIRD_MODEL_35B_FAST": "b"}
        assert engine.served_context(a, client=client, now=lambda: 0) == 160000
        assert engine.served_context(a, client=client, now=lambda: 1) == 160000
        assert engine.served_context(a, client=client, now=lambda: 31) == 32768
        assert engine.served_context(b, client=client, now=lambda: 32) == 65536
    assert calls == ["/props", "/v1/models"] * 3


@pytest.mark.parametrize(("cap", "out", "expected"), [
    ("", "", (160000, 8192)), ("262144", "60000", (160000, 32000)),
    ("32768", "", (32768, 6553)), ("8192", "512", (8192, 512)), ("4096", "", (4096, 819)),
])
def test_relay_and_cli_reserve_the_reply_inside_the_window(cap, out, expected):
    env = {**ENV, "BIRD_ENGINE_CONTEXT": cap, "BIRD_ENGINE_MAX_OUTPUT": out}
    cfg = relay.config_from(env, b"a" * 32)
    win = engine.window(cfg.upstream.context, env)
    assert (win, engine.output_tokens(win, env)) == expected
    assert cfg.max_tokens == expected[1]
    sent, _ = relay.shape({"max_tokens": 100000}, cfg, cfg.upstream.model)
    assert sent["max_tokens"] == expected[1]
    settings = engine.settings(win)
    assert settings["model"]["generationConfig"]["contextWindowSize"] == win
    assert win * settings["context"]["autoCompactThreshold"] + cfg.max_tokens <= win
    assert settings["tools"]["toolOutputBatchBudget"] <= min(48000, win)
