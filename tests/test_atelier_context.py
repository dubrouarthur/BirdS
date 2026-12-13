"""Atelier's Qwen CLI and relay share limits from the same model endpoint."""
import httpx
import pytest

from birds.workshop import engine, relay

ENV = {"BIRD_MODEL_35B_FAST_BASE_URL": "https://fast.invalid/v1/",
       "BIRD_MODEL_35B_FAST_CONTEXT": "160000"}
FAST = {**ENV, "BIRD_MODEL_35B_FAST": "fast-alias"}
FULL = {"BIRD_MODEL_35B_BASE_URL": "https://full.invalid/v1", "BIRD_MODEL_35B": "org/full-model",
        "BIRD_MODEL_35B_CONTEXT": "65536"}


def test_legacy_relay_config_defaults_to_fast_without_an_endpoint():
    assert relay.Config(key=b"a" * 32).profile == "bird-35b-fast"
    assert relay.config_from({}, b"a" * 32).upstream is None


@pytest.mark.parametrize(("env", "profile", "host", "alias", "limit"), [
    ({**FAST, **FULL}, "bird-35b-fast", "fast.invalid", "fast-alias", 160000),
    (FULL, "bird-35b", "full.invalid", "org/full-model", 65536),
    ({**FAST, **FULL, "BIRD_ENGINE_PROFILE": "bird-35b"}, "bird-35b", "full.invalid", "org/full-model", 65536),
    ({**FAST, **FULL, "BIRD_ENGINE_PROFILE": "bird-35b-fast"}, "bird-35b-fast", "fast.invalid", "fast-alias", 160000),
])
def test_relay_and_cli_probe_use_same_profile_even_with_server_alias(monkeypatch, env, profile, host, alias, limit):
    monkeypatch.setattr(engine, "_PROPS", {})
    calls = []

    def metadata(req):
        calls.append((req.url.host, req.url.path))
        if req.url.path == "/props":
            return httpx.Response(404)
        return httpx.Response(200, json={"data": [{"id": "other", "max_model_len": 8192},
                                                 {"id": alias, "owned_by": "vllm", "max_model_len": 32768}]})

    cfg = relay.config_from(env, b"a" * 32)
    assert cfg.profile == profile and cfg.upstream.context == limit
    assert relay.config_from(env, b"a" * 32, upstream=relay.endpoint(env)).profile == profile
    assert cfg.upstream.base_url.rstrip("/") == f"https://{host}/v1"
    gateway = relay.Relay(cfg, relay.Counters(None), upstream=lambda: None)
    sent, _ = relay.shape({"model": "chosen-by-client"}, cfg, gateway.served)
    assert sent["model"] == alias
    with httpx.Client(transport=httpx.MockTransport(metadata)) as client:
        assert engine.served_context(env, client=client) == 32768
    expected = ["/v1/models"] if profile == "bird-35b" else ["/props", "/v1/models"]
    assert calls == [(host, path) for path in expected]


@pytest.mark.parametrize("card", [
    {"max_model_len": 65536},
    {"owned_by": "llamacpp", "max_model_len": 65536},
    {"owned_by": "vllm", "max_model_len": False},
    {"owned_by": "vllm", "max_model_len": 0},
    None,
])
def test_full_profile_needs_positive_vllm_evidence_for_the_selected_model(monkeypatch, card):
    monkeypatch.setattr(engine, "_PROPS", {})
    calls = []

    def metadata(req):
        calls.append(req.url.path)
        if req.url.path == "/props":
            return httpx.Response(200, json={"n_ctx": 131072, "n_ctx_per_seq": 16384})
        if card is None:
            return httpx.Response(200, content=b"not JSON")
        return httpx.Response(200, json={"data": [{"id": "other", "owned_by": "vllm", "max_model_len": 8192},
                                                 {"id": FULL["BIRD_MODEL_35B"], **card}]})

    with httpx.Client(transport=httpx.MockTransport(metadata)) as client:
        assert engine.served_context(FULL, client=client) == 16384
    assert calls == ["/v1/models", "/props"]


def test_full_and_gguf_with_same_url_and_alias_keep_distinct_limits(monkeypatch):
    monkeypatch.setattr(engine, "_PROPS", {})
    calls = []

    def metadata(req):
        calls.append(req.url.path)
        if req.url.path == "/props":
            return httpx.Response(200, json={"n_ctx_per_seq": 16384})
        return httpx.Response(200, json={"data": [{"id": FULL["BIRD_MODEL_35B"], "owned_by": "vllm",
                                                 "max_model_len": 131072}]})

    fast = {"BIRD_MODEL_35B_FAST_BASE_URL": FULL["BIRD_MODEL_35B_BASE_URL"],
            "BIRD_MODEL_35B_FAST": FULL["BIRD_MODEL_35B"]}
    with httpx.Client(transport=httpx.MockTransport(metadata)) as client:
        assert engine.served_context(FULL, client=client) == 65536
        assert engine.served_context({**FULL, "BIRD_MODEL_35B_CONTEXT": "32768"}, client=client) == 32768
        assert engine.served_context(fast, client=client) == 16384
    assert calls == ["/v1/models", "/props"]


@pytest.mark.parametrize("env,path,limit", [(FULL, "/v1/models", 65536), (FAST, "/props", 160000)])
def test_context_probe_does_not_double_a_timeout(monkeypatch, env, path, limit):
    monkeypatch.setattr(engine, "_PROPS", {})
    calls = []

    def unavailable(req):
        calls.append(req.url.path)
        raise httpx.ReadTimeout("timeout")

    with httpx.Client(transport=httpx.MockTransport(unavailable)) as client:
        assert engine.served_context(env, client=client) == limit
    assert calls == [path]


@pytest.mark.parametrize(("available", "profile"), [
    (FAST, "bird-35b"), (FULL, "bird-35b-fast"), ({**FAST, **FULL}, "org/full-model"),
    ({**FAST, **FULL, "BIRD_BASE_URL": "https://small.invalid/v1"}, "bird-s-4b"),
])
def test_missing_or_unknown_forced_profile_never_falls_back(available, profile):
    env = {**available, "BIRD_ENGINE_PROFILE": profile}
    cfg = relay.config_from(env, b"a" * 32)
    assert cfg.upstream is None
    transport = httpx.MockTransport(lambda req: pytest.fail("unexpected model probe"))
    with httpx.Client(transport=transport) as client:
        assert engine.served_context(env, client=client) is None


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


@pytest.mark.parametrize("per_seq,expected", [(65536, 65536), (False, 160000), (True, 160000), (0, 160000)])
def test_gguf_prefers_explicit_per_request_limit_without_dividing_shared_pool(monkeypatch, per_seq, expected):
    monkeypatch.setattr(engine, "_PROPS", {})
    props = {"default_generation_settings": {"n_ctx": 160000}, "n_ctx_per_seq": per_seq, "total_slots": 2}
    transport = httpx.MockTransport(lambda r: httpx.Response(200, json=props))
    with httpx.Client(transport=transport) as client:
        assert engine.served_context(ENV, client=client) == expected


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
