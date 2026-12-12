"""The models registry (birds/harness/models.py), the selector's server side (birds/web/models_web.py) and the per-turn
consistency of the chosen model. Bird S 4B must behave exactly as before the registry existed."""

from __future__ import annotations

import json
from dataclasses import fields

import pytest
from fastapi.testclient import TestClient

from birds.harness import models
from birds.harness.config import Config
from birds.harness.llm import EndpointError, FakeClient
from birds.web import models_web
from birds.web.backends import HarnessBackend
from birds.web.server import create_app, harness_config
from birds.web.settings import Settings


class _Tok:
    def apply_chat_template(self, messages, tools=None, **kw):
        return json.dumps({"messages": messages, "kw": {k: v for k, v in kw.items() if k != "tokenize"}})


def _sse(r):
    return [json.loads(line[5:]) for line in r.text.splitlines() if line.startswith("data:")]


def _of(events, kind):
    return [e for e in events if e.get("type") == kind]


# ---------------------------------------------------------------- the registry


def test_4b_autonomy_is_exactly_the_harness_defaults():
    """Every autonomy switch of Bird S 4B equals the value the harness used before (Config's defaults)."""
    a, cfg = models.BIRD_S_4B.autonomy, Config(workspace=".")
    for f in fields(a):
        if f.name in ("router", "router_budget_s"):
            continue  # Config keeps None (BIRD_ROUTER / router.BUDGET_S): checked below
        assert getattr(a, f.name) == getattr(cfg, f.name), f.name
    from birds.harness import router
    from birds.harness.tools import actions

    assert a.router == "auto" and cfg.router is None and a.router_budget_s == router.BUDGET_S
    assert a.runner_files == actions.RUNNER_SEND == actions.RUNNER_BACK
    assert actions._out_caps(cfg) == (4000, 1500)


def test_4b_budgets_and_endpoint_are_the_settings_defaults():
    m, s = models.BIRD_S_4B, Settings()
    assert (m.served, m.label) == (s.model, s.model_label)
    assert (m.max_tokens, m.history_tokens, m.history_msg_tokens) == (s.max_tokens, s.history_tokens,
                                                                     s.history_msg_tokens)  # fmt: skip
    assert (m.env_base, m.env_model, m.env_key) == ("BIRD_BASE_URL", "BIRD_MODEL", "BIRD_API_KEY")
    assert m.sampling_for(True) == m.sampling_for(False) == {}
    assert m.template_kwargs(True, "chouette") == {"enable_thinking": True}
    assert m.template_kwargs(False) == {"enable_thinking": False}
    tok = _Tok()
    assert models.tokenizer_for(tok, m) is tok  # byte-identical prompts for the 4B
    assert models.spec("bird-s-4b").energy["wh_per_1k_out"] == 0.091


def test_35b_profile():
    m = models.spec("bird-35b")
    # config.json of the model: max_position_embeddings 1 048 576; Bird local offers it (GGUF, enough memory)
    assert m.label == "Bird 35B" and m.context_tokens == 1_048_576 and m.local and m.params_b == 35.0
    assert m.vision and m.route == "chat" and m.template == "chat_template_35b.jinja"
    assert m.template_kwargs(False) == {"enable_thinking": False, "reasoning_effort": "off"}
    assert m.template_kwargs(True, "hirondelle")["reasoning_effort"] == "low"
    assert m.template_kwargs(True, "albatros")["reasoning_effort"] == "xhigh"
    assert m.template_kwargs(True, "faucon")["preserve_thinking"] is True
    assert m.sampling_for(False) == {"temperature": 0.7, "top_p": 0.8, "top_k": 20, "presence_penalty": 1.5}
    assert m.sampling_for(True) == {"temperature": 1.0, "top_p": 0.95, "top_k": 20}
    cfg = m.config()
    assert cfg["router"] == "model" and cfg["parser_nets"] is False and cfg["route_tools"] is False
    assert cfg["max_steps"] > 10 and cfg["max_result_chars"] > 6000 and cfg["runner_out_chars"] > 4000
    Config(workspace=".", **cfg)  # every switch is a real Config field
    e = models.energy_public(m)  # its own measured figures (birds/web/settings.py ENERGY_35B), never the 4B's
    assert e["status"] == "estimated" and e["wh_per_1k_out"] == 0.28 and e["measured"] == "2026-12-10"


def test_unknown_key_is_the_default():
    assert models.spec("gpt-x").key == "bird-s-4b" and models.spec(None).key == "bird-s-4b"
    assert not models.known("bird-x") and models.known("bird-35b")


def test_product_words_never_name_hardware_base_model_or_hosting():
    words = json.dumps([m.description for m in models.REGISTRY.values()] + [models.REASONS], ensure_ascii=False).lower()
    for bad in ("qwen", "gpu", "h100", "h200", "l4", "nvidia", "ovh", "hugging", "datacenter", "milliards"):
        assert bad not in words, bad


def test_model_template_sends_the_effort_of_the_level():
    tok = models.tokenizer_for(_Tok(), models.BIRD_35B)
    plain = json.loads(tok.apply_chat_template([{"role": "user", "content": "x"}], enable_thinking=False))["kw"]
    assert plain == {"enable_thinking": False, "reasoning_effort": "off"}
    deep = json.loads(tok.with_level("chouette").apply_chat_template([], enable_thinking=True))["kw"]
    assert deep["reasoning_effort"] == "xhigh" and deep["enable_thinking"] is True


# ---------------------------------------------------------------- settings


def test_no_35b_configured_by_default():
    s = Settings.from_env({"BIRD_BASE_URL": "https://a.example.org"})
    assert s.model_endpoints == {}


def test_35b_endpoint_from_env_key_never_in_repr():
    s = Settings.from_env({"BIRD_BASE_URL": "https://a.example.org", "BIRD_MODEL_35B_BASE_URL": "https://b.example.org",
                           "BIRD_MODEL_35B_API_KEY": "sk-secret-35"})  # fmt: skip
    ep = s.model_endpoints["bird-35b"]
    assert (ep.base_url, ep.model, ep.api_key) == ("https://b.example.org", "bird-35b", "sk-secret-35")
    assert "sk-secret-35" not in repr(s) and "sk-secret-35" not in repr(ep)


# ---------------------------------------------------------------- choice and per-turn consistency


def _backend(llm, key, tok=None):
    b = HarnessBackend(llm, tok or _Tok(), model=key, config=harness_config(Settings(rate_limit=0)))
    b.model_key = key
    return b


class _Up:
    def __init__(self, value="ready"):
        self.value = value

    def get(self):
        return self.value

    def note(self, v):
        self.value = v


def _app(with_35b: bool, state: str = "ready"):
    four, big = FakeClient(["Réponse du 4B."] * 6), FakeClient(["Réponse du 35B."] * 6)
    big.model_spec = models.BIRD_35B
    app = create_app(Settings(rate_limit=0, model_choice=True), server_backend=_backend(four, "bird-s-4b"))
    if with_35b:
        app.state.hosted.extra["bird-35b"] = _backend(big, "bird-35b", models.tokenizer_for(_Tok(), models.BIRD_35B))
        app.state.hosted.status["bird-35b"] = _Up(state)
    return app, four, big


def _chat(client, **body):
    r = client.post("/api/chat", json={"messages": [{"role": "user", "content": "Bonjour"}], **body})
    assert r.status_code == 200, r.text
    return _sse(r)


def test_health_lists_the_models_35b_coming_soon_when_not_configured():
    app, _, _ = _app(False)
    with TestClient(app) as c:
        listed = c.get("/api/health").json()["models"]
    assert [m["id"] for m in listed] == ["bird-s-4b", "bird-35b", "bird-35b-fast"]
    four, big, _fast = listed
    assert four["available"] and four["default"] and four["energy"]["status"] == "estimated"
    assert not big["available"] and big["reason"] == "not_configured"
    assert big["reason_text"] == {"fr": "Bientôt disponible", "en": "Coming soon"}
    assert "served" not in json.dumps(listed) and "http" not in json.dumps([m["description"] for m in listed])


def test_no_model_sent_goes_to_the_35b_when_it_is_ready():
    # owner 10/12/2026: both up, people start on the 35B, silently
    app, four, big = _app(True)
    with TestClient(app) as c:
        assert c.get("/api/health").json()["model_label"] == "Bird 35B"
        ev = _chat(c)
    assert not _of(ev, "notice") and big.prompts and four.prompts == []
    assert _of(ev, "usage")[0]["model_id"] == "bird-35b"
    app, four, big = _app(False)  # no 35B configured: as before
    with TestClient(app) as c:
        ev = _chat(c)
    assert not _of(ev, "notice") and four.prompts
    assert _of(ev, "usage")[0]["model_id"] == "bird-s-4b"


def test_35b_not_configured_answers_with_the_default_and_a_notice():
    app, four, _ = _app(False)
    with TestClient(app) as c:
        ev = _chat(c, model="bird-35b")
    note = _of(ev, "notice")[0]
    assert note["code"] == "model_unavailable" and "Bird S 4B" in note["message"]["fr"]
    assert not _of(ev, "error") and four.prompts and _of(ev, "usage")[0]["model_id"] == "bird-s-4b"


def test_unknown_model_answers_with_the_default_and_a_notice():
    app, four, _ = _app(True)
    with TestClient(app) as c:
        ev = _chat(c, model="bird-999b")
    assert _of(ev, "notice")[0]["code"] == "model_unknown" and four.prompts


def test_malformed_model_is_refused_by_the_schema():
    app, _, _ = _app(True)
    with TestClient(app) as c:
        r = c.post("/api/chat", json={"messages": [{"role": "user", "content": "x"}], "model": "../../etc"})
    assert r.status_code in (400, 422)


def test_35b_down_is_not_offered_and_falls_back_with_a_notice():
    app, four, big = _app(True, state="down")
    with TestClient(app) as c:
        listed = c.get("/api/health").json()["models"]
        ev = _chat(c, model="bird-35b")
    assert listed[1]["reason"] == "down" and not listed[1]["available"]
    assert _of(ev, "notice")[0]["code"] == "model_unavailable" and big.prompts == [] and four.prompts


def test_every_call_of_the_turn_goes_to_the_chosen_model():
    app, four, big = _app(True)
    with TestClient(app) as c:
        ev = _chat(c, model="bird-35b")
    assert four.prompts == [] and big.prompts, "the 4B must not be called in a 35B turn"
    usage = _of(ev, "usage")[0]
    assert usage["model_id"] == "bird-35b" and usage["model_label"] == "Bird 35B"
    assert "Réponse du 35B" in _of(ev, "answer")[0]["content"]
    # the 35B's template kwargs went into its prompts (thinking switch of its own)
    assert all("reasoning_effort" in json.loads(p)["kw"] for p in big.prompts if p.startswith("{"))


def test_bird_local_greys_the_35b_with_its_memory_needs():
    app, _, _ = _app(True)
    app.state.bird_local = object()
    hosted = app.state.hosted
    hosted.local = True
    assert hosted.why_not("bird-35b") == "not_installed"
    assert hosted.choose("bird-35b") == ("bird-s-4b", "model_unavailable")
    row = next(r for r in hosted.public() if r["id"] == "bird-35b")
    assert row["reason_text"] == {"fr": "À installer : 48 Go de mémoire ou plus",
                                  "en": "To install: 48 GB of memory or more"}  # fmt: skip
    assert next(r for r in hosted.public() if r["id"] == "bird-s-4b")["default"] is True


# ---------------------------------------------------------------- the turn client


class _Down(FakeClient):
    def generate(self, *a, **kw):
        raise EndpointError("unreachable", "cannot reach the model endpoint")


def test_turn_client_moves_to_the_fallback_and_stays_there():
    said = []
    primary, fallback = _Down([]), FakeClient(["a", "b", "c"])
    tc = models.TurnClient(primary, fallback, "bird-35b", "bird-s-4b", on_switch=said.append)
    assert tc.answered_by == "bird-35b"
    out = tc.generate("p", 10, [], extra={"temperature": 0.7, "top_p": 0.8, "cache_salt": "s"})
    assert out["text"] == "a" and tc.switched == "unreachable" and said == ["unreachable"]
    assert tc.answered_by == "bird-s-4b"
    tc.generate("q", 10, [])
    assert fallback.prompts == ["p", "q"]  # sticky: never back to the 35B within the turn


def test_turn_client_never_switches_once_text_was_shown():
    class Half(FakeClient):
        def generate(self, prompt, max_tokens, stop, *, on_token=None, **kw):
            on_token("Bonj")
            raise EndpointError("unreachable", "dropped")

    tc = models.TurnClient(Half([]), FakeClient(["x"]), "bird-35b", "bird-s-4b")
    with pytest.raises(EndpointError):
        tc.generate("p", 10, [], on_token=lambda s: None)
    assert tc.switched is None


def test_turn_client_keeps_errors_that_are_not_the_endpoint():
    class Bad(FakeClient):
        def generate(self, *a, **kw):
            raise EndpointError("context_full", "full")

    tc = models.TurnClient(Bad([]), FakeClient(["x"]), "bird-35b", "bird-s-4b")
    with pytest.raises(EndpointError):
        tc.generate("p", 10, [])


def test_mid_turn_fallback_in_the_app_says_so_and_names_the_4b():
    app, four, big = _app(True)
    down = _Down([])
    down.model_spec = models.BIRD_35B
    app.state.hosted.extra["bird-35b"].llm = down
    with TestClient(app) as c:
        ev = _chat(c, model="bird-35b")
    assert _of(ev, "notice")[0]["code"] == "model_fallback"
    usage = _of(ev, "usage")[0]
    assert usage["model_id"] == "bird-s-4b" and usage["model_switched"] is True and four.prompts


def test_sampling_of_follows_the_model_reached():
    big = FakeClient([])
    big.model_spec = models.BIRD_35B
    assert models.sampling_of(FakeClient([]), True) == {}
    assert models.sampling_of(big, False)["presence_penalty"] == 1.5
    tc = models.TurnClient(big, FakeClient([]), "bird-35b", "bird-s-4b")
    assert models.sampling_of(tc, True)["temperature"] == 1.0
    tc.switched = "unreachable"
    assert models.sampling_of(tc, True) == {}


def test_main_answer_carries_the_35b_sampling_and_the_4b_none():
    class Rec(FakeClient):
        def generate(self, prompt, max_tokens, stop, **kw):
            self.extras = getattr(self, "extras", []) + [kw.get("extra")]
            return super().generate(prompt, max_tokens, stop, **kw)

    from birds.harness import Agent
    from birds.harness.config import Config as C

    for spec, want in ((None, None), (models.BIRD_35B, 0.7)):
        llm = Rec(["Bonjour !"])
        if spec is not None:
            llm.model_spec = spec
        agent = Agent(llm, _Tok(), C(workspace=".", audit_file=None))
        agent.run("Bonjour", thinking=False)
        temps = [(e or {}).get("temperature") for e in llm.extras]
        assert (want in temps) if want is not None else all(t is None for t in temps), temps


# ---------------------------------------------------------------- the harness switches


def test_router_nets_switch():
    from birds.harness import router

    class One:
        def generate(self, prompt, max_tokens, stop, **kw):
            return {"text": '{"modules": [{"tool": "find_places", "args": {"query": "boulangerie"}}], '
                            '"agent": "off", "needs_web": false}'}  # fmt: skip

    base = router.Decision([router.Call("find_places", {"query": "boulangerie ; pharmacie ; poste"})])
    text = "boulangerie ; pharmacie ; poste à Lyon"
    on = router.decide(One(), _Tok(), text, mode="model", structured="x", base=base, budget=5)
    off = router.decide(One(), _Tok(), text, mode="model", structured="x", base=base, budget=5, nets=False)
    # the net replaces the model's single item with the parsers' list; off, the model's valid choice stands
    assert ";" in on.get("find_places").args["query"]
    assert off.get("find_places").args["query"] == "boulangerie"


def test_runner_caps_follow_the_profile():
    from birds.harness.tools import actions

    loose = Config(workspace=".", **models.BIRD_35B.config())
    assert actions._out_caps(loose) == (16000, 6000)
    assert actions._files_cap(loose, actions.RUNNER_SEND) == 16
    assert actions._files_cap(Config(workspace="."), actions.RUNNER_SEND) == 8


def test_build_extra_from_settings_uses_the_profile_and_no_4b_energy():
    s = Settings.from_env({"BIRD_BASE_URL": "https://a.example.org", "BIRD_MODEL_35B_BASE_URL": "https://b.example.org"})
    extra = models_web.build_extra(s, harness_config, lambda s: None)
    b = extra["bird-35b"]
    assert b.model_key == "bird-35b" and b.history_tokens == models.BIRD_35B.history_tokens
    assert b.config["max_steps"] == models.LOOSE.max_steps and b.config["router"] == "model"
    assert b.config["wh_per_1k_out"] == 0.28 and b.config["gpu_watts"] is None  # its own figures, never the 4B's
    assert b.config["energy_model"] == "bird-35b" and b.config["serving_overhead"] == 1.64
    assert getattr(b.llm, "model_spec", None) is models.BIRD_35B
    assert isinstance(b.tok, models.ModelTemplate)


# ---------------------------------------------------------------- the context the engine serves (Bird 35B Fast)


def test_fit_history_holds_in_the_served_context():
    m = models.BIRD_35B_FAST
    assert models.fit_history(m, None, 8000) == (m.history_tokens, m.history_msg_tokens)  # unsaid: the profile's
    hist, cap = models.fit_history(m, 32768, 8000)
    assert hist == 32768 - 8000 - m.max_tokens - models.FIT_MARGIN and cap == hist // 2
    assert models.fit_history(m, 1_048_576, 8000) == (m.history_tokens, m.history_msg_tokens)  # never more
    assert models.fit_history(m, 8192, 8000) == (models.FIT_FLOOR, models.FIT_FLOOR // 2)  # a tiny context


def test_build_extra_fits_the_fast_history_to_the_served_context_and_knows_it_from_the_start():
    env = {"BIRD_BASE_URL": "https://a.example.org", "BIRD_MODEL_35B_FAST_BASE_URL": "https://f.example.org"}
    plain = models_web.build_extra(Settings.from_env(env), harness_config, lambda s: None)["bird-35b-fast"]
    assert plain.history_tokens == models.BIRD_35B_FAST.history_tokens and plain.served_context is None
    assert getattr(plain.llm, "context_limit", None) is None
    s = Settings.from_env({**env, "BIRD_MODEL_35B_FAST_CONTEXT": "32768"})
    b = models_web.build_extra(s, harness_config, lambda s: None)["bird-35b-fast"]
    # the system message with its 35 tools, measured on the rendered prompt: about 8 000 tokens (7 666 counted by
    # the model's tokenizer, docs/measures/unsloth2-lotB-2026-12-10.md)
    assert 6000 < b.system_tokens < 11000
    assert b.history_tokens == 32768 - b.system_tokens - models.BIRD_35B_FAST.max_tokens - models.FIT_MARGIN
    assert b.history_tokens + b.system_tokens + models.BIRD_35B_FAST.max_tokens < 32768
    assert b.msg_cap_tokens <= b.history_tokens // 2
    assert b.llm.context_limit == 32768 and b.served_context == 32768  # no refused request to learn it


def test_selector_says_the_served_context_or_none():
    env = {"BIRD_BASE_URL": "https://a.example.org", "BIRD_MODEL_35B_FAST_BASE_URL": "https://f.example.org"}
    for ctx, want in ((None, None), ("32768", 32768)):
        s = Settings.from_env({**env, **({"BIRD_MODEL_35B_FAST_CONTEXT": ctx} if ctx else {})})
        b = models_web.build_extra(s, harness_config, lambda s: None)["bird-35b-fast"]
        caps = models.public(models.BIRD_35B_FAST, available=True, reason=None, default=True,
                             context=b.served_context)["capabilities"]  # fmt: skip
        assert caps["context_tokens"] == want  # never « Contexte 1 M » for an engine started with -c 32768


# ---------------------------------------------------------------- what the model reads names no model size


def test_model_read_text_names_no_model_size():
    """The tool catalogue and the facts note are the same text for every model (the 35B's training data is written
    the same way): no « Bird S 4B », « 4B » or « 4 milliards » the model would read as its own description."""
    import re

    from birds.opendata_schemas import OPENDATA_SCHEMAS, OPENDATA_TEXT

    about = next(s for s in OPENDATA_SCHEMAS if s["function"]["name"] == "about_bird")
    blob = json.dumps(about) + json.dumps(OPENDATA_TEXT["about_bird"])
    assert not re.search(r"\b4B\b|4 milliards|4 billion", blob)
    assert "the model, where to use it" in about["function"]["description"]
    from pathlib import Path

    src = Path(__file__).resolve().parents[1].joinpath("birds/harness/grounding.py").read_text(encoding="utf-8")
    assert "seuls faits sur Bird, Bird Models, ses modèles et Arthur Dubrou" in src
    assert "Bird S 4B et Arthur" not in src


def test_brand_identity_line_names_the_model_that_answers():
    from birds.harness import brandguard

    leak = "Je suis construit sur Qwen3.5-4B."
    four, _ = brandguard.check(leak, "fr", "")
    assert four == brandguard.IDENTITY_LINE["fr"]  # Bird S 4B: the line, word for word, as before
    assert brandguard.check(leak, "fr", "", "Bird S 4B")[0] == four
    big, hits = brandguard.check(leak, "fr", "", "Bird 35B")
    assert hits == ["identity"] and "Bird 35B" in big and "4B" not in big and "léger" not in big
    en, _ = brandguard.check("I'm built on Qwen3.5-4B.", "en", "", "Bird 35B")
    assert "Bird 35B" in en and "4B" not in en
    assert brandguard.check(big, "fr", "", "Bird 35B") == (big, [])  # the line itself passes the guard


def test_label_of_follows_the_client():
    from types import SimpleNamespace

    assert models.label_of(FakeClient([])) == "Bird S 4B"
    big = SimpleNamespace(model_spec=models.BIRD_35B)
    assert models.label_of(big) == "Bird 35B"
    assert models.label_of(SimpleNamespace(current=big)) == "Bird 35B"  # a TurnClient on the 35B


def test_eval_preference_only_for_a_configured_model():
    from types import SimpleNamespace

    four = SimpleNamespace(llm=FakeClient([]))
    big = SimpleNamespace(llm=FakeClient([]))
    h = models_web.Hosted(four, {"bird-35b": big}, preferred="bird-35b", choice=True)
    h.status["bird-35b"].get = lambda: "ready"
    h.status["bird-s-4b"].get = lambda: "ready"
    assert h.choose(None) == ("bird-35b", None)  # an eval run: the 35B with its own profile
    assert h.choose("bird-s-4b") == ("bird-s-4b", None)  # a request that names a model keeps it
    assert models_web.Hosted(four, {}, preferred="bird-35b").choose(None) == ("bird-s-4b", None)  # not configured
    assert models_web.Hosted(four, {"bird-35b": big}, preferred="nope").preferred is None
    assert Settings.from_env({"BIRD_MODEL_EVAL": "Bird-35B "}).model_eval == "bird-35b"
    assert Settings.from_env({}).model_eval == ""


def _pair(four_state: str, big_state: str):
    from types import SimpleNamespace

    four = SimpleNamespace(llm=FakeClient([]))
    big = SimpleNamespace(llm=FakeClient([]))
    h = models_web.Hosted(four, {"bird-35b": big}, choice=True)
    h.status["bird-s-4b"].get = lambda: four_state
    h.status["bird-35b"].get = lambda: big_state
    return h


def test_only_the_35b_answers_the_turn_goes_to_it():
    h = _pair("down", "ready")
    h.status["bird-s-4b"].value = "down"  # a live turn saw the 4B fail
    assert h.choose(None) == ("bird-35b", None)  # nothing asked: started on the 35B silently
    assert h.choose("bird-s-4b") == ("bird-35b", "model_unavailable")
    assert h.choose("bird-35b") == ("bird-35b", None)
    assert [m["id"] for m in h.public() if m["default"]] == ["bird-35b"]
    n = models_web.notice("model_unavailable", "bird-s-4b", "bird-35b")
    assert "35B" in json.dumps(n, ensure_ascii=False)


def test_only_the_4b_answers_the_turn_goes_to_it():
    h = _pair("ready", "down")
    assert h.choose("bird-35b") == ("bird-s-4b", "model_unavailable")
    assert h.choose(None) == ("bird-s-4b", None)
    assert _pair("ready", "waking").choose(None) == ("bird-s-4b", None)  # a 35B still waking is not first
    assert [m["id"] for m in h.public() if m["default"]] == ["bird-s-4b"]


def test_both_down_keeps_the_default_and_both_up_keeps_the_choice():
    assert _pair("down", "down").choose(None) == ("bird-s-4b", None)
    assert _pair("down", "down").choose("bird-35b") == ("bird-s-4b", "model_unavailable")
    assert _pair("ready", "ready").choose("bird-35b") == ("bird-35b", None)
    assert _pair("ready", "ready").choose(None) == ("bird-35b", None)  # both up: the 35B first
    assert _pair("ready", "ready").choose("bird-s-4b") == ("bird-s-4b", None)  # a model picked is kept
    assert [m["id"] for m in _pair("ready", "ready").public() if m["default"]] == ["bird-35b"]
    assert _pair("waking", "ready").choose(None) == ("bird-35b", None)  # the 35B first
    assert _pair("waking", "ready").choose("bird-s-4b") == ("bird-s-4b", None)  # waking up is not down


def test_the_default_turn_stays_plain_and_the_35b_turn_falls_back():
    h = _pair("ready", "ready")
    assert h.for_turn("bird-s-4b", None) is h.default
    assert isinstance(h.for_turn("bird-35b", None).llm, models.TurnClient)


def test_a_second_hf_endpoint_reuses_the_account_token():
    env = {"BIRD_BASE_URL": "https://a.endpoints.huggingface.cloud/v1", "BIRD_API_KEY": "k",
           "BIRD_MODEL_35B_BASE_URL": "https://b.endpoints.huggingface.cloud/v1"}
    assert Settings.from_env(env).model_endpoints["bird-35b"].api_key == "k"
    env["BIRD_MODEL_35B_BASE_URL"] = "https://elsewhere.example/v1"
    assert Settings.from_env(env).model_endpoints["bird-35b"].api_key is None
    env["BIRD_MODEL_35B_BASE_URL"] = "https://b.endpoints.huggingface.cloud/v1"
    env["BIRD_MODEL_35B_API_KEY"] = "own"
    assert Settings.from_env(env).model_endpoints["bird-35b"].api_key == "own"


def test_the_35b_ready_never_probes_the_4b():
    h = _pair("waking", "ready")

    def boom():
        raise AssertionError("the 4B was probed")

    h.status["bird-s-4b"].get = boom
    assert h.why_not("bird-s-4b") is None
    assert h.choose(None) == ("bird-35b", None)
    assert [m["id"] for m in h.public() if m["default"]] == ["bird-35b"]


# ---------------------------------------------------------------- the priority system (owner 10/12/2026)


def _three(states: dict):
    from types import SimpleNamespace

    four = SimpleNamespace(llm=FakeClient([]))
    big, fast = SimpleNamespace(llm=FakeClient([])), SimpleNamespace(llm=FakeClient([]))
    h = models_web.Hosted(four, {"bird-35b": big, "bird-35b-fast": fast})
    asked = []
    for key, st in states.items():
        h.status[key].value = st

        def get(k=key, v=st):
            asked.append(k)
            return v

        h.status[key].get = get
    return h, asked


def test_the_fast_35b_comes_first_and_the_others_are_not_woken():
    h, asked = _three({"bird-35b-fast": "ready", "bird-35b": "ready", "bird-s-4b": "ready"})
    assert h.choose(None) == ("bird-35b-fast", None)
    assert "bird-35b" not in asked  # the 35B behind it is never probed (a probe wakes a paused machine)


def test_priority_falls_to_the_35b_then_the_4b():
    h, _ = _three({"bird-35b-fast": "down", "bird-35b": "ready", "bird-s-4b": "ready"})
    assert h.choose(None)[0] == "bird-35b"
    h, _ = _three({"bird-35b-fast": "down", "bird-35b": "down", "bird-s-4b": "ready"})
    assert h.choose(None)[0] == "bird-s-4b"


def test_people_do_not_choose_the_model_the_priority_does():
    h, _ = _three({"bird-35b-fast": "ready", "bird-35b": "ready", "bird-s-4b": "ready"})
    assert h.choose("bird-s-4b") == ("bird-35b-fast", None)  # a page that still sends a model is not followed
    assert h.next_after("bird-35b-fast") == "bird-35b"  # the turn's fallback: the next one already seen ready
    h.status["bird-35b"].value = None
    assert h.next_after("bird-35b-fast") == "bird-s-4b"


def test_a_picture_the_chat_route_refuses_moves_the_turn_to_the_fallback():
    from birds.harness.llm import EndpointError

    class Refuses:
        def chat(self, *a, **k):
            raise EndpointError("bad_request", "The qwen4 tokenizer mode requires native chat encoding")

    class Reads:
        def chat(self, *a, **k):
            return {"text": "une affiche"}

    tc = models.TurnClient(Refuses(), Reads(), "bird-35b", "bird-s-4b")
    assert tc.chat([]) == {"text": "une affiche"} and tc.answered_by == "bird-s-4b"


def test_while_the_35b_restarts_the_4b_is_neither_probed_nor_woken():
    # owner 10/12/2026: « bird-s-4b continue à s'initialiser quand le 35B est actif »
    h, asked = _three({"bird-35b-fast": "down", "bird-35b": "waking", "bird-s-4b": None})
    assert h.why_not("bird-s-4b") is None or h.why_not("bird-s-4b") == "down"
    h.public()
    assert "bird-s-4b" not in asked


def test_side_features_follow_the_priority_model():
    h, asked = _three({"bird-35b-fast": "down", "bird-35b": "ready", "bird-s-4b": None})
    side = models_web.Following(h.current)
    assert side.llm is h.extra["bird-35b"].llm
    assert "bird-s-4b" not in asked
    h, _ = _three({"bird-35b-fast": "down", "bird-35b": "down", "bird-s-4b": "ready"})
    assert models_web.Following(h.current).llm is h.default.llm
