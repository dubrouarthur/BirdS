"""Bird local's Mode Réflexion fitted to the model server (birds/harness/capacity.py): the table computed from the
harness's budgets, the thresholds it gives, the clamp, « Auto » restricted to the levels allowed, the Mode Agent kept
for a server that holds it, the history bounded to the context, the context read from vLLM and llama.cpp, the speed
measured, /api/health. Nothing changes without Bird local. docs/measures/local-reflexion-2026-11-29.md."""

from __future__ import annotations

import json
import threading

import httpx
import pytest
from fastapi.testclient import TestClient

from birds.harness import FakeClient, crew
from birds.harness import capacity as C
from birds.harness import reflexion as R
from birds.harness.config import Config
from birds.harness.template import TemplateTokenizer
from birds.web import local
from birds.web.backends import ChatRequest, RunContext
from birds.web.server import create_app
from birds.web.settings import Settings

TOK = TemplateTokenizer()
MAX = 1536  # Settings.max_tokens
SECS = 240.0  # Settings.max_seconds
PORT = 8765
LOCAL_URL = f"http://127.0.0.1:{PORT}"
HOSTED = "https://www.askbird.io"


# ---------------------------------------------------------------- the table


def test_the_table_comes_from_the_harness_budgets():
    rows = {r.key: r for r in C.needs(MAX)}
    assert list(rows) == list(R.KEYS)
    tool = -(-Config.max_result_chars // 3.5)
    base = C.PROMPT_TOKENS + tool + MAX  # prompt, one tool result, the previous answer
    assert rows["colibri"].context == base + MAX and rows["colibri"].output == MAX
    hiro = R.LEVELS["hirondelle"]
    assert rows["hirondelle"].context == base + MAX + hiro.think_tokens  # lean where Faucon does not fit: no redo
    for key in ("faucon", "chouette", "albatros"):  # a self-check or a review sends the draft back once
        assert rows[key].context == base + MAX + R.LEVELS[key].think_tokens + MAX
    ctx = [r.context for r in rows.values()]
    assert ctx == sorted(ctx) and [r.output for r in rows.values()] == sorted(r.output for r in rows.values())
    # the figures of the note (docs/measures/local-reflexion-2026-11-29.md)
    assert [r.context for r in rows.values()] == [6387, 7451, 10071, 11987, 13821]
    team_ctx, team_speed = C.team_need()
    assert team_ctx == C.PROMPT_TOKENS + -(-crew.LONG_TOTAL_CAP // 3.5) + -(-crew.Crew.HISTORY_CAP // 3.5) + 2300
    assert team_speed == (crew.DRAFT_TOKENS + crew.DRAFT_THINK_TOKENS) / (crew.DRAFTS_END_S - crew.BRIEF_S) == 23.0


@pytest.mark.parametrize(
    "context,speed,levels,agent",
    [
        (4096, 50, ("colibri",), False),  # the installer's minimal mode: Colibri, and Auto picks it
        (8192, 50, ("colibri", "hirondelle"), False),  # FP8 on an 8 GB card, llama.cpp -c 8192
        (12288, 50, ("colibri", "hirondelle", "faucon", "chouette"), False),
        (16384, 50, R.KEYS, True),  # llama.cpp -c 16384, vLLM --max-model-len 16384, a fast card
        (16384, 30, ("colibri", "hirondelle", "faucon", "chouette"), False),  # Albatros: 8 970 tokens in 240 s
        (32768, 22, ("colibri", "hirondelle", "faucon"), False),  # a slow machine: Chouette would pass 240 s
        (32768, 12, ("colibri", "hirondelle"), False),  # CPU only: Faucon (5 220 tokens) would pass 240 s
        (32768, None, R.KEYS, False),  # speed not measured yet: no time rule, the team waits for a measure
        (None, None, R.KEYS, False),
    ],
)
def test_thresholds(context, speed, levels, agent):
    f = C.fit(context, speed, max_tokens=MAX, max_seconds=SECS)
    assert f.levels == levels and f.agent is agent
    assert all(k in f.off for k in R.KEYS if k not in levels)
    assert list(f.levels) == list(R.KEYS[: len(f.levels)])  # always a prefix


def test_reasons_say_context_or_speed():
    f = C.fit(8192, 50, max_tokens=MAX, max_seconds=SECS)
    assert f.off["faucon"] == {"why": "context", "need": 10071, "seconds": 104} and f.agent_why == "level"
    f = C.fit(32768, 20, max_tokens=MAX, max_seconds=SECS)
    assert f.off["chouette"]["why"] == "speed" and f.off["chouette"]["seconds"] > SECS
    assert C.fit(16384, None, max_tokens=MAX, max_seconds=SECS).agent_why == "unmeasured"


def test_within_brings_a_level_down_to_the_nearest_allowed():
    levels = ("colibri", "hirondelle")
    assert C.within("chouette", levels) == "hirondelle" and C.within("albatros", levels) == "hirondelle"
    assert C.within("colibri", levels) == "colibri" and C.within("auto", levels) == "auto"
    assert C.within("faucon", None) == "faucon"


def test_history_is_bounded_to_the_context():
    f = C.fit(8192, 50, max_tokens=MAX, max_seconds=SECS)
    hist, cap = C.history_budget(f, "auto", max_tokens=MAX, history_tokens=6000, msg_cap_tokens=3168)
    assert hist == 8192 - (7451 - MAX) and cap == hist  # Auto: room for the biggest level allowed (Hirondelle)
    f = C.fit(4096, 50, max_tokens=MAX, max_seconds=SECS)
    assert C.history_budget(f, "colibri", max_tokens=MAX, history_tokens=6000, msg_cap_tokens=3168) == (512, 512)
    f = C.fit(262144, 50, max_tokens=MAX, max_seconds=SECS)
    assert C.history_budget(f, "chouette", max_tokens=MAX, history_tokens=6000, msg_cap_tokens=3168) == (6000, 3168)
    assert C.history_budget(C.fit(None, None, max_tokens=MAX, max_seconds=SECS), "auto", max_tokens=MAX,
                            history_tokens=6000, msg_cap_tokens=3168) is None  # fmt: skip


# ---------------------------------------------------------------- « Auto » restricted


class Routed(FakeClient):
    router_structured = "structured_outputs"
    url = "https://m.test/v1/completions"

    def __init__(self, level):
        super().__init__([])
        self.level, self.extras = level, []

    def generate(self, prompt, max_tokens, stop, **kw):
        if "combien Bird réfléchit" in prompt or "how long Bird thinks" in prompt:
            self.extras.append(kw.get("extra"))
            return {"text": R.decision_json(self.level), "prompt_tokens": 300, "completion_tokens": 6, "seconds": 0.1}
        return super().generate(prompt, max_tokens, stop, **kw)


def test_auto_offers_only_the_levels_allowed_and_keeps_within_them():
    llm = Routed("hirondelle")
    c = R.decide(llm, TOK, "rédige un mail", levels=("colibri", "hirondelle"))
    assert (c.level, c.source) == ("hirondelle", "model")
    assert llm.extras[-1]["structured_outputs"]["json"]["properties"]["level"]["enum"] == ["colibri", "hirondelle"]
    # a server with no schema answered a level it cannot hold: the nearest one below
    c = R.decide(Routed("chouette"), TOK, "analyse le marché", levels=("colibri", "hirondelle"))
    assert (c.level, c.source, c.why) == ("hirondelle", "model", "local_limit")
    # one level left: nothing to ask
    llm = Routed("faucon")
    c = R.decide(llm, TOK, "combien font 3 x 4 ?", levels=("colibri",))
    assert (c.level, c.source) == ("colibri", "local") and llm.extras == []
    # the fallback cue too
    c = R.decide(FakeClient([]), TOK, "combien font 3 x 4 ?", levels=("colibri", "hirondelle"))
    assert (c.level, c.source) == ("hirondelle", "hint")
    # without Bird local: unchanged
    assert R.schema()["properties"]["level"]["enum"] == list(R.AUTO_LEVELS)
    assert R.decide(Routed("chouette"), TOK, "analyse").level == "chouette"


# ---------------------------------------------------------------- measuring the server


def test_context_from_vllm_and_llama_cpp():
    vllm = {"data": [{"id": "other", "max_model_len": 2048}, {"id": "adubrou/Bird-S-4B", "max_model_len": 8192}]}
    assert C.read_context(vllm, None, "adubrou/Bird-S-4B") == (8192, "vllm")
    llama = {"default_generation_settings": {"n_ctx": 16384}, "total_slots": 1}
    assert C.read_context({"data": [{"id": "bird.gguf", "meta": {"n_ctx_train": 262144}}]}, llama, "bird.gguf") == (
        16384, "llama.cpp")  # fmt: skip  # never n_ctx_train, the training context
    assert C.read_context({"data": [{"id": "x"}]}, None, "x") == (None, "")


def server(models: dict, props: dict | None = None, seen=None):
    def handler(request):
        if seen is not None:
            seen.append(request.url.path)
        if request.url.path == "/v1/models":
            return httpx.Response(200, json=models)
        if request.url.path == "/props" and props is not None:
            return httpx.Response(200, json=props)
        return httpx.Response(404, json={"error": "not found"})

    return httpx.MockTransport(handler)


def test_local_model_probes_vllm_then_llama_cpp():
    seen = []
    m = C.LocalModel("http://127.0.0.1:8000/v1", "bird", transport=server(
        {"data": [{"id": "bird", "max_model_len": 4096}]}, seen=seen))  # fmt: skip
    assert m.probe_context() == 4096 and m.source == "vllm" and "/props" not in seen
    m = C.LocalModel("http://127.0.0.1:8080/v1", "bird.gguf", transport=server(
        {"data": [{"id": "bird.gguf"}]}, {"default_generation_settings": {"n_ctx": 8192}}))  # fmt: skip
    assert m.probe_context() == 8192 and m.source == "llama.cpp"
    assert m.public()["levels"] == ["colibri", "hirondelle"] and m.public()["agent"] is False


def test_unreachable_keeps_the_last_context_and_a_reconnection_measures_again():
    state = {"up": True, "ctx": 16384}

    def handler(request):
        if not state["up"]:
            raise httpx.ConnectError("down")
        return httpx.Response(200, json={"data": [{"id": "bird", "max_model_len": state["ctx"]}]})

    m = C.LocalModel("http://127.0.0.1:8000/v1", "bird", transport=httpx.MockTransport(handler))
    m.probe_context()
    m.speeds = [50.0]
    state["up"] = False
    assert m.probe_context() is None and m.context == 16384 and not m.reachable
    state.update(up=True, ctx=8192)  # restarted with a smaller context (the installer's FP8 mode)
    assert m.probe_context() == 8192 and m.speeds == []  # another start: the speed is measured again


def test_speed_is_measured_on_real_generations_and_a_refusal_is_learnt():
    m = C.LocalModel("http://127.0.0.1:8000/v1", "bird")
    m.context = 16384

    class Llm:
        context_limit = None

        def generate(self, prompt, max_tokens, stop, **kw):
            return {"text": "x", "completion_tokens": 101, "busy_seconds": 2.5, "first_token_seconds": 0.5}

    llm = Llm()
    m.attach(llm)
    assert llm.context_limit == 16384
    llm.generate("p", 10, [])
    assert m.speed == 50.0
    assert C.decode_speed({"completion_tokens": 6, "busy_seconds": 0.2, "first_token_seconds": 0.1}) is None
    llm.context_limit = 8192  # llm.py read « maximum context length is 8192 » from a refusal
    assert m.current_context() == 8192 and m.fit().levels == ("colibri", "hirondelle")


# ---------------------------------------------------------------- the server applies the policy


class Recorder:
    kind, model, tools = "completions", "bird", []

    def __init__(self):
        self.requests: list[ChatRequest] = []

    def run(self, request: ChatRequest, ctx: RunContext) -> None:
        self.requests.append(request)
        ctx.emit({"type": "answer", "content": "ok", "sources": [], "files": [], "draft_email": None})


SECRET = "K7QMW4XD23456789ABCDEFGHJKM"  # the shape of local.new_secret()


def local_app(context, speed=50.0):
    backend = Recorder()
    a = create_app(Settings(rate_limit=1000, demo_delay=0.0, local_bird_port=PORT), server_backend=backend)
    cap = C.LocalModel("http://127.0.0.1:8000/v1", "bird")
    cap.context, cap.speeds, cap.checked_at = context, ([speed] if speed else []), 1e18
    local.install(a, local.LocalConfig(SECRET, port=PORT, origins=(HOSTED,), capacity=cap))
    return a, backend


def chat(client, **body):
    r = client.post("/api/chat", json={"messages": [{"role": "user", "content": "bonjour"}], **body},
                    headers={"Origin": HOSTED, "X-Bird-Pair": SECRET, "X-Bird-Mode": "server"})  # fmt: skip
    assert r.status_code == 200, r.text
    return r


def test_server_clamps_the_level_restricts_auto_and_keeps_the_team_off():
    a, rec = local_app(8192)
    with TestClient(a, base_url=LOCAL_URL) as client:
        chat(client, reflexion="chouette", agent="on")
        chat(client, reflexion="auto")
        chat(client, reflexion="colibri")
    got = [(r.reflexion, r.reflexion_levels, r.agent) for r in rec.requests]
    assert got == [("hirondelle", ("colibri", "hirondelle"), "off"), ("auto", ("colibri", "hirondelle"), "off"),
                   ("colibri", ("colibri", "hirondelle"), "off")]  # fmt: skip
    assert rec.requests[1].history_cap == (8192 - (7451 - MAX),) * 2
    assert rec.requests[0].thinking is True and rec.requests[2].thinking is False


def test_a_big_fast_server_keeps_everything():
    a, rec = local_app(65536)
    with TestClient(a, base_url=LOCAL_URL) as client:
        chat(client, reflexion="albatros", agent="auto")
    r = rec.requests[0]
    assert (r.reflexion, r.agent, r.reflexion_levels) == ("albatros", "auto", R.KEYS)
    assert r.history_cap == (6000, 3168)  # Settings' own budgets: the context leaves room for them


def test_health_says_what_the_local_model_holds_only_once_paired():
    a, _ = local_app(8192)
    with TestClient(a, base_url=LOCAL_URL) as client:
        # the hosted chat's origin alone is not « paired » (a header any program can send): nothing about the model
        bare = client.get("/api/health", headers={"Origin": HOSTED}).json()
        assert "local_model" not in bare and "local_model" not in bare["bird_local"] and not bare["bird_local"]["paired"]
        h = client.get("/api/health", headers={"Origin": HOSTED, "X-Bird-Pair": SECRET}).json()
        assert h["local_model"] == h["bird_local"]["local_model"]
        lm = h["local_model"]
        assert lm["context"] == 8192 and lm["levels"] == ["colibri", "hirondelle"] and lm["agent"] is False
        assert lm["off"]["faucon"]["why"] == "context" and lm["tokens_per_s"] == 50.0
        assert "url" not in json.dumps(lm) and "127.0.0.1" not in json.dumps(lm)
        other = client.get("/api/health", headers={"Origin": "http://localhost:3000"})
        assert other.status_code == 403  # not an allowed origin: no answer to read


def test_without_bird_local_nothing_changes():
    rec = Recorder()
    a = create_app(Settings(rate_limit=1000, demo_delay=0.0), server_backend=rec)
    with TestClient(a) as client:
        assert "local_model" not in client.get("/api/health").json()
        r = client.post("/api/chat", json={"messages": [{"role": "user", "content": "x"}], "reflexion": "chouette",
                                           "agent": "on"}, headers={"X-Bird-Mode": "server"})  # fmt: skip
        assert r.status_code == 200
    req = rec.requests[0]
    assert (req.reflexion, req.agent, req.reflexion_levels, req.history_cap) == ("chouette", "on", None, None)


def test_the_agent_run_never_goes_above_the_levels_allowed():
    """End to end in the harness: « auto » on a 4 k server is Colibri without a call; the answer says « auto »."""
    from pathlib import Path

    from birds.harness import Agent

    llm = Routed("chouette")
    llm.outputs = ["Bonjour !"]
    cfg = Config(workspace=Path("/tmp"), audit_file=None, reflexion_levels=("colibri",))
    run = Agent(llm, TOK, cfg).run("analyse le marché du vélo en France", reflexion="auto")
    assert run.reflexion["level"] == "colibri" and run.reflexion["auto"] is True and llm.extras == []


def test_local_evaluation_cases_stay_within_what_the_server_holds():
    """router_data.REFLEXION_LOCAL (reflexion_eval.py --levels --local-levels): whatever the model would pick on the
    hosted endpoint, on an 8 k Bird local the answer is one of the levels it holds, the nearest one."""
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    import router_data as D

    assert len(D.REFLEXION_LOCAL) == len(D.REFLEXION_LEVELS)
    for (text, levels, ok), (_, hosted_ok) in zip(D.REFLEXION_LOCAL, D.REFLEXION_LEVELS, strict=True):
        for picked in sorted(hosted_ok):
            c = R.decide(Routed(picked), TOK, text, levels=levels)
            assert c.level in ok and c.level in levels, (text, picked, c)


# ---------------------------------------------------------------- red team (29/11/2026)


def test_an_older_client_or_auto_never_reasons_where_no_level_does():
    """« thinking » alone (no « reflexion »: an older client, a direct call) and « Auto » with Colibri the only level
    left: the switch the canvas and the team read is off, as the level is."""
    a, rec = local_app(4096)
    with TestClient(a, base_url=LOCAL_URL) as client:
        chat(client, thinking=True)
        chat(client, reflexion="auto")
    assert [(r.reflexion, r.thinking) for r in rec.requests] == [(None, False), ("auto", False)]
    a, rec = local_app(8192)
    with TestClient(a, base_url=LOCAL_URL) as client:
        chat(client, thinking=True)
        chat(client, reflexion="auto")
    assert [(r.reflexion, r.thinking) for r in rec.requests] == [(None, True), ("auto", True)]


def test_a_plan_signed_before_the_server_shrank_is_answered_without_the_team():
    """« Lancer » on a plan card shown while the server held the team (then restarted smaller): the single agent
    answers the request; the team never starts on a server that cannot hold it."""
    from birds.web import tokens
    from birds.web.server import Message

    a, rec = local_app(8192)
    msgs = [Message(role="user", content="bonjour").model_dump(exclude_none=True)]
    conv = tokens.digest({"m": [{k: m.get(k) for k in ("role", "content", "memo", "interrupted")} for m in msgs],
                          "a": [], "cid": None, "lang": "fr"})  # fmt: skip  # « bonjour »: the language decided
    bind = "server:" + tokens.digest(["completions", "bird"])[:16]
    tok = tokens.sign({"k": "crew_plan", "conv": conv, "bind": bind}, a.state.settings.signing_secret, 600)
    with TestClient(a, base_url=LOCAL_URL) as client:
        chat(client, reflexion="auto", agent="on", agent_plan={"token": tok, "edits": {}})
    r = rec.requests[0]
    assert r.agent == "off" and r.agent_plan is None


def test_a_refusal_learnt_is_not_undone_by_the_next_probe():
    m = C.LocalModel("http://127.0.0.1:8000/v1", "bird", transport=server(
        {"data": [{"id": "bird", "max_model_len": 8192}]}))  # fmt: skip
    m.probe_context()

    class Llm:
        context_limit = None

        def generate(self, *a, **kw):
            return {}

    llm = Llm()
    m.attach(llm)
    llm.context_limit = 6000  # llm.py read a smaller context from a refusal (llama.cpp slots, say)
    m.probe_context()  # the background refresh, before anything read the refusal
    assert llm.context_limit == 6000 and m.current_context() == 6000


def test_a_restart_seen_only_by_its_new_context_measures_the_speed_again():
    """The model server restarted between two probes (never seen down) with another --max-model-len: another start,
    the speed is measured again in the background refresh."""
    state = {"ctx": 16384}

    def handler(request):
        return httpx.Response(200, json={"data": [{"id": "bird", "max_model_len": state["ctx"]}]})

    m = C.LocalModel("http://127.0.0.1:8000/v1", "bird", transport=httpx.MockTransport(handler))
    m.probe_context()
    m.speeds = [50.0]
    state["ctx"] = 8192
    probed = []
    m.probe_speed = lambda generate=None: probed.append(1)
    m.checked_at = -1e9
    m.refresh()
    for t in threading.enumerate():
        if t.name == "bird-local-capacity":
            t.join(5)
    assert m.context == 8192 and m.speeds == [] and probed == [1]


def test_unknown_context_is_read_from_ollama():
    """Ollama (an OpenAI server Bird local plugs into) says no max_model_len and has no /props: its /api/ps gives the
    context the model was loaded with."""
    seen = []

    def handler(request):
        seen.append(request.url.path)
        if request.url.path == "/v1/models":
            return httpx.Response(200, json={"data": [{"id": "bird:4b", "object": "model"}]})
        if request.url.path == "/api/ps":
            return httpx.Response(200, json={"models": [{"name": "other:1b", "model": "other:1b", "context_length": 2048},
                                                        {"name": "bird:4b", "model": "bird:4b", "context_length": 4096}]})
        return httpx.Response(404)

    m = C.LocalModel("http://127.0.0.1:11434/v1", "bird:4b", transport=httpx.MockTransport(handler))
    assert m.probe_context() == 4096 and m.source == "ollama"
    assert m.public()["levels"] == ["colibri"]
    # a server that says nothing: no rule on the context, a refusal teaches it (llm.context_limit)
    m = C.LocalModel("http://127.0.0.1:1234/v1", "x", transport=server({"data": [{"id": "x"}]}))
    assert m.probe_context() is None and m.public()["levels"] == list(R.KEYS)


def test_each_turn_also_re_reads_the_server_in_the_background():
    a, rec = local_app(8192)
    cap = a.state.bird_local.capacity
    calls = []
    cap.refresh = lambda: calls.append(1)
    with TestClient(a, base_url=LOCAL_URL) as client:
        chat(client, reflexion="auto")
    assert calls
