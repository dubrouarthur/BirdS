"""The measured arms of Bird 35B's code turns (birds/harness/codearms.py, lessons of the Unsloth study 10/12/2026):
each one alone, off by default (today's behaviour), never on the 4B."""

from __future__ import annotations

import json
import time

import httpx
import pytest

from birds.harness import codearms, history, models
from birds.harness.agent import Agent
from birds.harness.config import Config
from birds.harness.llm import CompletionsClient
from birds.harness.template import TemplateTokenizer
from birds.render import prompt as render_prompt
from birds.sources.identity import DEFAULT_SYSTEM
from tests.test_web import _Tok

TOOLS = [{"type": "function", "function": {
    "name": "web_search", "description": "Search the web for recent information. Returns a list of results.",
    "parameters": {"type": "object", "properties": {
        "query": {"type": "string", "description": "Search query, in the user's language."},
        "recency": {"type": "string", "enum": ["day", "week"], "description": "Only recent pages."}},
        "required": ["query"]}}}]  # fmt: skip


@pytest.fixture(autouse=True)
def _no_arms(monkeypatch):
    monkeypatch.delenv(codearms.ENV, raising=False)


class _Rec:
    """A model client that records what each generation asked for."""

    def __init__(self, spec=models.BIRD_35B_FAST, context=32768):
        self.model_spec, self.context_limit, self.calls = spec, context, []

    def generate(self, prompt, max_tokens, stop, **kw):
        self.calls.append({"max_tokens": max_tokens, **kw})
        return {"text": "ok", "finish_reason": "stop"}


def _agent(tmp_path, llm, kind="code", max_tokens=16384):
    cfg = Config(workspace=tmp_path, max_tokens=max_tokens)
    cfg.canvas_kind = kind
    a = Agent(llm, _Tok(), cfg)
    a._think_chars = 19200  # Chouette x the 35B's think_scale
    return a


def _gen(a, prompt="p" * 3000, thinking=True, lead=False):
    a._generate(prompt, thinking, time.monotonic() + 60, lead=lead)
    return {k: v for k, v in a.llm.calls[-1].items() if k != "deadline"}


# ---------------------------------------------------------------- the switch


def test_arms_are_read_from_one_variable():
    assert codearms.active({}) == frozenset()
    assert codearms.active({codearms.ENV: "nocut, sampling;caps  bogus"}) == {"nocut", "sampling", "caps"}
    assert codearms.active({codearms.ENV: "ALL"}) == frozenset(codearms.ARMS)
    assert codearms.on("lean", {codearms.ENV: "lean"}) and not codearms.on("lean", {codearms.ENV: "leaner"})


def test_only_a_code_turn_of_the_35b(tmp_path, monkeypatch):
    monkeypatch.setenv(codearms.ENV, "all")
    cfg = Config(workspace=tmp_path)
    cfg.canvas_kind = "code"
    assert codearms.code_turn(cfg, _Rec()) and codearms.code_turn(cfg, _Rec(models.BIRD_35B))
    assert not codearms.code_turn(cfg, _Rec(models.BIRD_S_4B)) and not codearms.code_turn(cfg, object())
    cfg.canvas_kind = "deck"
    assert not codearms.code_turn(cfg, _Rec())


def test_everything_is_today_s_without_the_variable(tmp_path):
    got = _gen(_agent(tmp_path, _Rec()))
    assert got["think_limit"] == 19200 and got["max_tokens"] == 16384
    assert got["extra"] == {"temperature": 1.0, "top_p": 0.95, "top_k": 20}
    lead = _gen(_agent(tmp_path, _Rec()), lead=True)  # after budget forcing: today, the plain mode's sampling
    assert lead["extra"]["presence_penalty"] == 1.5 and "think_limit" not in lead
    assert models.BIRD_35B.config()["max_tokens"] == 8192 and models.BIRD_35B.config()["code_tokens"] == 16384


@pytest.mark.parametrize("spec,kind", [(models.BIRD_S_4B, "code"), (models.BIRD_35B_FAST, "deck"),
                                       (models.BIRD_35B_FAST, "")])  # fmt: skip
def test_no_arm_outside_a_35b_code_turn(tmp_path, monkeypatch, spec, kind):
    before = _gen(_agent(tmp_path, _Rec(spec), kind=kind))
    monkeypatch.setenv(codearms.ENV, "all")
    assert _gen(_agent(tmp_path, _Rec(spec), kind=kind)) == before
    assert models.BIRD_S_4B.config() == {**models.BIRD_S_4B.config()}  # unchanged by caps
    assert models.BIRD_S_4B.config()["max_tokens"] == 1536


# ---------------------------------------------------------------- A « nocut »


def test_nocut_bounds_the_reasoning_by_the_window(tmp_path, monkeypatch):
    monkeypatch.setenv(codearms.ENV, "nocut")
    got = _gen(_agent(tmp_path, _Rec()), prompt="p" * 3000)
    room = 32768 - 3000 // 3 - codearms.NOCUT_PAGE_TOKENS - 64
    assert got["think_limit"] == room * 3 > 19200
    assert got["max_tokens"] == 16384 + codearms.NOCUT_THINK_TOKENS  # the client clamps it to the context
    assert got["extra"] == {"temperature": 1.0, "top_p": 0.95, "top_k": 20}  # the sampling is another arm


def test_nocut_without_a_known_window_has_no_budget_and_a_full_window_keeps_the_level_s(tmp_path, monkeypatch):
    monkeypatch.setenv(codearms.ENV, "nocut")
    assert "think_limit" not in _gen(_agent(tmp_path, _Rec(context=None)))  # the time budget alone bounds it
    llm = _Rec(context=None)
    llm.served_context = 32768  # the deployment says what it serves (BIRD_MODEL_35B_FAST_CONTEXT)
    assert _gen(_agent(tmp_path, llm))["think_limit"] > 19200
    assert _gen(_agent(tmp_path, _Rec(context=12000)))["think_limit"] == 19200  # no room: the level's budget


def test_window_tail_keeps_the_end_of_a_cut_reasoning():
    text = "<think>" + "début. " * 4000 + "\nLe plan : une scène, un vaisseau, des astéroïdes."
    tail = codearms.window_tail(text)
    assert len(tail) <= codearms.NOCUT_TAIL_CHARS and tail.endswith("des astéroïdes.") and "<think>" not in tail
    assert codearms.window_tail("court") == "court"


# ---------------------------------------------------------------- B « sampling »


def test_sampling_arm_keeps_the_mode_s_own_values_with_min_p(tmp_path, monkeypatch):
    monkeypatch.setenv(codearms.ENV, "sampling")
    want = {"temperature": 1.0, "top_p": 0.95, "top_k": 20, "min_p": 0.0, "repetition_penalty": 1.0}
    assert _gen(_agent(tmp_path, _Rec()))["extra"] == want
    assert _gen(_agent(tmp_path, _Rec()), lead=True)["extra"] == want  # after budget forcing: still the reasoning's
    plain = _gen(_agent(tmp_path, _Rec()), thinking=False)["extra"]  # Colibri: no presence penalty on code
    assert plain == {"temperature": 0.7, "top_p": 0.8, "top_k": 20, "presence_penalty": 0.0, "min_p": 0.0,
                     "repetition_penalty": 1.0}  # fmt: skip


class _Server:
    def __init__(self):
        self.bodies = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.bodies.append((request.url.path, body))
        if request.url.path.endswith("/chat/completions"):
            return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}]})
        return httpx.Response(200, json={"choices": [{"text": "ok", "finish_reason": "stop"}]})


@pytest.mark.parametrize("route", ["raw", "chat"])
def test_sampling_arm_request_body_on_both_routes(tmp_path, monkeypatch, route):
    server = _Server()
    client = CompletionsClient("https://model.example.org/v1", "bird-35b-fast", transport=httpx.MockTransport(server))
    client.model_spec, client.route = models.BIRD_35B_FAST, route
    tok = models.tokenizer_for(TemplateTokenizer(), models.BIRD_35B_FAST,
                               own=models.template_of(models.BIRD_35B_FAST)).with_level("chouette")  # fmt: skip
    msgs = [{"role": "system", "content": DEFAULT_SYSTEM["fr"]}, {"role": "user", "content": "Crée un jeu"}]
    for arms in ("", "sampling"):
        monkeypatch.setenv(codearms.ENV, arms)
        a = _agent(tmp_path, client)
        a.tok = tok
        for lead in (False, True):
            prompt = render_prompt(tok, msgs, TOOLS, True)
            a._generate(prompt if not lead else prompt + "Plan.</think>", True, time.monotonic() + 60, lead=lead)
    paths = [p for p, _ in server.bodies]
    assert paths[0] == ("/v1/chat/completions" if route == "chat" else "/v1/completions")
    off, off_lead, on, on_lead = (b for _, b in server.bodies)
    assert "min_p" not in off and off_lead["presence_penalty"] == 1.5  # today
    for b in (on, on_lead):
        assert b["min_p"] == 0.0 and b["repetition_penalty"] == 1.0 and "presence_penalty" not in b
        assert b["temperature"] == 1.0 and b["top_p"] == 0.95 and b["top_k"] == 20


def test_sampling_keys_are_dropped_for_a_fallback():
    assert {"min_p", "repetition_penalty"} <= models._SAMPLING_KEYS


# ---------------------------------------------------------------- C « caps »


def test_caps_raise_the_35b_s_code_budgets_only(monkeypatch, tmp_path):
    from birds.canvas import turn

    monkeypatch.setenv(codearms.ENV, "caps")
    for m in (models.BIRD_35B, models.BIRD_35B_FAST):
        c = m.config()
        assert c["max_tokens"] == c["code_tokens"] == c["code_patch_tokens"] == codearms.CAPS_TOKENS
    assert models.BIRD_S_4B.config()["max_tokens"] == 1536 and models.BIRD_S_4B.config()["code_tokens"] == 3200
    cfg = Config(workspace=tmp_path,
                 **{k: v for k, v in models.BIRD_35B_FAST.config().items() if k in Config.__dataclass_fields__})
    assert turn.answer_tokens(turn.Plan(mode="create", kind="code", aid="a1"), cfg) == codearms.CAPS_TOKENS


# ---------------------------------------------------------------- D « keepthink »


def _conv():
    return [{"role": "user", "content": "Crée un jeu de vaisseau"},
            {"role": "assistant", "content": "Voici le jeu.", "reasoning": "Plan du premier jeu. " * 50},
            {"role": "user", "content": "Ajoute des astéroïdes"},
            {"role": "assistant", "content": "C'est fait.", "reasoning": "Plan des astéroïdes. " * 50},
            {"role": "user", "content": "Ajoute un score"},
            {"role": "assistant", "content": "Score ajouté.", "reasoning": "Plan du score. " * 50}]  # fmt: skip


def test_window_never_sends_reasoning_by_default():
    kept, _, stats = history.window(_conv(), 48000)
    assert not any("reasoning_content" in m or "reasoning" in m for m in kept) and "reasoning_tokens_est" not in stats


def test_keepthink_sends_the_newest_reasonings_within_the_budget():
    kept, _, stats = history.window(_conv(), 48000, keep_reasoning=12000)
    got = [m.get("reasoning_content", "") for m in kept if m["role"] == "assistant"]
    assert got[0] == "" and got[1].startswith("Plan des astéroïdes") and got[2].startswith("Plan du score")
    assert stats["reasoning_tokens_est"] > 0
    # over the budget: the oldest goes first, a newer one keeps its end; never a turn dropped for it
    kept, _, stats = history.window(_conv(), 48000, keep_reasoning=260)
    got = [m.get("reasoning_content", "") for m in kept if m["role"] == "assistant"]
    assert got[:2] == ["", ""] and got[2].endswith("Plan du score.") and len(kept) == 6
    assert stats["reasoning_tokens_est"] <= 260
    # the history budget left by the turns bounds it too
    tight = sum(history.tokens(m["content"]) for m in _conv())
    assert history.window(_conv(), tight, keep_reasoning=12000)[2]["reasoning_tokens_est"] == 0


def test_kept_reasoning_reaches_the_35b_s_prompt_on_a_thinking_turn():
    kept, _, _ = history.window(_conv(), 48000, keep_reasoning=12000)
    tok = models.tokenizer_for(TemplateTokenizer(), models.BIRD_35B, own=models.template_of(models.BIRD_35B))
    msgs = [{"role": "system", "content": DEFAULT_SYSTEM["fr"]}, *kept, {"role": "user", "content": "Plus vite"}]
    assert "Plan du score." in render_prompt(tok, msgs, [], True)
    assert "Plan du score." not in render_prompt(tok, msgs, [], False)  # no reasoning asked: none replayed


def test_the_page_s_reasoning_is_accepted_and_capped():
    from birds.web.server import Message

    m = Message(role="assistant", content="ok", reasoning="x" * 30000 + "fin")
    assert len(m.reasoning) == codearms.KEEP_MSG_CHARS and m.reasoning.endswith("fin")
    assert Message(role="assistant", content="ok", reasoning="  ").reasoning is None


def test_prepare_turn_keeps_reasoning_only_when_asked():
    from birds.web.backends import prepare_turn

    msgs = [*_conv(), {"role": "user", "content": "Encore"}]
    _, kept, _, _ = prepare_turn(msgs, "fr", "fr", [], [], 48000, 16000)
    assert not any("reasoning_content" in m for m in kept)
    _, kept, _, _ = prepare_turn(msgs, "fr", "fr", [], [], 48000, 16000, keep_reasoning=12000)
    assert sum(1 for m in kept if m.get("reasoning_content")) == 2


# ---------------------------------------------------------------- E « lean »


def test_short_tools_keep_the_schema_and_drop_the_prose():
    short = codearms.short_tools(TOOLS)
    fn = short[0]["function"]
    assert fn["description"] == "Search the web for recent information."
    assert fn["parameters"]["required"] == ["query"] and fn["parameters"]["properties"]["recency"]["enum"] == ["day", "week"]
    assert not any("description" in p for p in fn["parameters"]["properties"].values())
    assert "description" in TOOLS[0]["function"]["parameters"]["properties"]["query"]  # the original is untouched


def test_lean_prompt_puts_the_date_last_and_shortens_tools():
    tok = models.tokenizer_for(TemplateTokenizer(), models.BIRD_35B, own=models.template_of(models.BIRD_35B))
    sys_ = DEFAULT_SYSTEM["fr"] + "\n\nDate du jour : jeudi 10 décembre 2026 (Europe/Paris)."
    msgs = [{"role": "system", "content": sys_}, {"role": "user", "content": "Crée un jeu"}]
    plain, lean = render_prompt(tok, msgs, TOOLS, True), render_prompt(tok.with_lean(), msgs, TOOLS, True)
    assert len(lean) < len(plain) and "Search query, in the user's language" not in lean
    head = lean.split("Date du jour")[0]
    assert "Environnement de code" in head and "Ton modèle est Bird 35B" in head  # stable above the date
    assert plain.index("Date du jour") < plain.index("Ton modèle est Bird 35B")  # today's order


def test_lean_kit_context_for_a_free_page():
    from birds.canvas import codekit

    kit = {"template": "none", "patterns": [], "apis": [], "free": True}
    full, lean = codekit.context(kit, "fr"), codekit.context({**kit, "lean": True}, "fr")
    assert "[Référence]" in full and "[Référence]" not in lean and len(lean) < len(full)
    assert "Règles" in lean and "réseau" in lean and "SimplexNoise" in lean  # the safety rules and the libraries
    assert "[Qualité attendue]" in lean and "[Aperçu de Bird]" in lean  # the design bar and the preview's facts stay
    assert "[Référence]" in codekit.context({**kit, "lean": True, "free": False, "template": "game"}, "fr")


def test_pick_kit_marks_lean_only_under_the_arm(monkeypatch):
    from types import SimpleNamespace

    from birds.canvas import codekit
    from birds.web import canvas_web

    monkeypatch.setattr(codekit, "resolve_mode", lambda *a, **k: ("rules", ""))
    agent = lambda spec: SimpleNamespace(llm=SimpleNamespace(model_spec=spec), tok=None,  # noqa: E731
                                         cfg=SimpleNamespace(cache_salt=None))  # fmt: skip
    assert "lean" not in canvas_web.pick_kit(agent(models.BIRD_35B), "crée un mini jeu", "fr")
    monkeypatch.setenv(codearms.ENV, "lean")
    assert canvas_web.pick_kit(agent(models.BIRD_35B), "crée un mini jeu", "fr")["lean"] is True
    assert "lean" not in canvas_web.pick_kit(agent(models.BIRD_S_4B), "crée un mini jeu", "fr")


class _Cut:
    """A first generation the window cuts inside its reasoning (« length »), then the answer."""

    model_spec = models.BIRD_35B_FAST
    context_limit = None

    def __init__(self, reasoning: str):
        self.outputs, self.prompts = [reasoning, "Voici la page."], []

    def generate(self, prompt, max_tokens, stop, **kw):
        self.prompts.append(str(prompt))
        text = self.outputs.pop(0) if self.outputs else "Voici la page."
        return {"text": text, **({"finish_reason": "length"} if "</think>" not in text and len(text) > 1000 else {})}


@pytest.mark.parametrize("arms", ["", "nocut"])
def test_a_reasoning_the_window_cut_is_answered_from_its_end_under_nocut(tmp_path, monkeypatch, arms):
    monkeypatch.setenv(codearms.ENV, arms)
    reasoning = "DÉBUT du raisonnement. " + "Je pèse les options. " * 2000 + "\nPLAN FINAL : une scène three.js. Puis"
    llm = _Cut(reasoning)
    cfg = Config(workspace=tmp_path, max_tokens=16384)
    cfg.canvas_kind = "code"
    run = Agent(llm, _Tok(), cfg).run("Crée un jeu", reflexion="chouette")
    assert run.answer and "Voici la page." in run.answer
    closed = next(p for p in llm.prompts if "PLAN FINAL" in p)  # the answer asked with the reasoning closed
    assert closed.rstrip().endswith("</think>")
    assert ("DÉBUT du raisonnement" in closed) is (arms == "")  # today: the whole reasoning; nocut: its end
