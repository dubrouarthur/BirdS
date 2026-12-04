"""The exact memo of the model's calls (birds/harness/answer_cache.py, docs/CACHES.md): keys, eligibility, the
write filter, k-anonymity, sealing, replay, energy, eviction, and whole chat turns through the server."""

from __future__ import annotations

import json
import threading
from datetime import datetime
from types import SimpleNamespace

import pytest

from birds.harness import answer_cache, meter
from birds.harness.answer_cache import Memo, Turn
from birds.harness.llm import Cancelled
from birds.harness.toolcache import MemoryCacheStore

SECRET = b"s" * 32
NOW = datetime.fromisoformat("2026-12-02T10:00:00+01:00").timestamp()


class EchoLLM:
    """A model whose output depends on its input only (temperature 0), counting the calls that reached it."""

    url = "https://endpoint.example.invalid/v1/completions"
    model = "bird-test"
    temperature = 0.0

    def __init__(self, finish="stop"):
        self.calls, self.finish = [], finish

    def generate(self, prompt, max_tokens, stop, *, on_token=None, extra=None, cancel=None, think_limit=None, **_):
        self.calls.append({"prompt": prompt, "extra": extra, "think_limit": think_limit})
        text = f"<think>je réfléchis</think>Réponse à {prompt[-40:]} ({max_tokens})"
        if on_token:
            for i in range(0, len(text), 5):
                on_token(text[i : i + 5])
        return {"text": text, "prompt_tokens": 120, "completion_tokens": 30, "busy_seconds": 0.8, "seconds": 0.9,
                "finish_reason": self.finish}  # fmt: skip


def memo(mode="on", k=2, store=None, llm=None, **kw):
    sleeps = []
    m = Memo(llm or EchoLLM(), store if store is not None else MemoryCacheStore(now=lambda: NOW), SECRET, mode=mode,
             k=k, wall=lambda: NOW, sleep=sleeps.append, background=False, **kw)  # fmt: skip
    return m, sleeps


def turn(who="a", **kw):
    base = {"eligible": True, "requester": who, "writable": True, "day": "2026-12-02"}
    return Turn(**{**base, **kw})


def run_ok(*steps):
    return SimpleNamespace(stop_reason="answer", steps=list(steps))


def step(tool="get_weather", **kw):
    base = {"tool": tool, "arguments": {"place": "Lyon"}, "error": None, "decision": "allow", "flags": []}
    return SimpleNamespace(**{**base, **kw})


def ask(m, t, prompt="question: météo Paris", **kw):
    tok = answer_cache.begin(t)
    try:
        got = []
        out = m.generate(prompt, kw.pop("max_tokens", 256), ["</s>"], on_token=got.append, **kw)
        return out, "".join(got)
    finally:
        answer_cache.end(tok)


# ---------------------------------------------------------------- keys


def test_key_ignores_cache_salt_but_follows_thinking_max_tokens_and_date():
    m, _ = memo()
    keys = []
    for prompt, mt, extra, tl in [
        ("Nous sommes le 2 décembre 2026. météo Paris", 256, {"cache_salt": "conv-1"}, None),
        ("Nous sommes le 2 décembre 2026. météo Paris", 256, {"cache_salt": "conv-2"}, None),
        ("Nous sommes le 2 décembre 2026. météo Paris", 512, {"cache_salt": "conv-1"}, None),
        ("Nous sommes le 2 décembre 2026. météo Paris", 256, {"cache_salt": "conv-1"}, 4000),
        ("Nous sommes le 3 décembre 2026. météo Paris", 256, {"cache_salt": "conv-1"}, None),
    ]:
        t = turn()
        ask(m, t, prompt, max_tokens=mt, extra=extra, think_limit=tl)
        keys.append(t.calls[0]["key"])
    assert keys[0] == keys[1]
    assert len(set(keys)) == 4
    thinking = answer_cache.canonical("chat", "m", "h", "r", {"messages": [], "enable_thinking": True})
    assert thinking != answer_cache.canonical("chat", "m", "h", "r", {"messages": [], "enable_thinking": False})


# ---------------------------------------------------------------- eligibility


BASE = {"hosted": True, "first": True}


@pytest.mark.parametrize(
    "change,why",
    [
        ({}, ""),
        ({"attachments": 1}, "attachment"),
        ({"images": 1}, "image"),
        ({"personal": True}, "personal"),
        ({"home": True}, "home"),
        ({"canvas": True}, "canvas"),
        ({"studio": True}, "studio"),
        ({"temporary": True}, "temporary"),
        ({"fresh": True}, "fresh"),
        ({"hosted": False}, "not_hosted"),  # Bird local, the secure mode, the demo, a visitor's endpoint
        ({"first": False}, "history"),
        ({"agent": "on"}, "team"),
        ({"plan": True}, "plan"),
        ({"resume": True}, "resume"),
        ({"api": True}, "api"),
        ({"confirm": True}, "confirm"),  # a turn sent again with an approved or refused confirmation
        ({"temporary": None}, ""),  # an older page: read, never written (Turn.writable)
    ],
)
def test_eligibility_matrix(change, why):
    ok, got = answer_cache.eligibility(**{**BASE, **change})
    assert ok is (why == "") and got == why


# ---------------------------------------------------------------- the write filter


@pytest.mark.parametrize(
    "run,cancelled,plain,why",
    [
        (run_ok(step()), False, True, ""),
        (run_ok(step(), step("about_bird", arguments={"about": "x"})), False, True, ""),
        (run_ok(step("read_file")), False, True, "tool"),
        (run_ok(step("draft_email")), False, True, "tool"),
        (run_ok(step("find_company")), False, True, "tool"),
        (run_ok(step("check_identifier")), False, True, "tool"),
        (run_ok(step("get_brief")), False, True, "tool"),
        (run_ok(step("mcp__notion__search")), False, True, "tool"),
        (run_ok(step(arguments={"place": ""})), False, True, "tool"),  # the weather « here »
        (run_ok(step(error="HTTP 503")), False, True, "step"),
        (run_ok(step(decision="confirm")), False, True, "step"),
        (run_ok(step(flags=["possible_injection"])), False, True, "step"),
        (run_ok(step()), True, True, "cancelled"),
        (run_ok(step()), False, False, "not_plain"),  # a team, the canvas
        (SimpleNamespace(stop_reason="length", steps=[]), False, True, "not_plain"),
    ],
)
def test_write_filter(run, cancelled, plain, why):
    m, _ = memo()
    t = turn()
    ask(m, t)
    assert m.writable(t, run, plain=plain, cancelled=cancelled) == why


def test_write_filter_length_and_turns_outside():
    m, _ = memo(llm=EchoLLM(finish="length"))
    t = turn()
    ask(m, t)
    assert m.writable(t, run_ok(), plain=True, cancelled=False) == "finish"
    m, _ = memo()
    for t, why in ((turn(writable=False), "no_temporary_field"), (turn(eligible=False, why="personal"), "personal")):
        ask(m, t)
        assert m.writable(t, run_ok(), plain=True, cancelled=False) == why


# ---------------------------------------------------------------- k-anonymity, replay, sealing


def full_turn(m, who, prompt="question: météo Paris", **kw):
    t = turn(who, **kw)
    out, streamed = ask(m, t, prompt)
    m.finish(t, run_ok(step()), plain=True, now=NOW)
    return t, out, streamed


def test_k_anonymity_written_at_the_second_person_served_from_the_third():
    store = MemoryCacheStore(now=lambda: NOW)
    m, sleeps = memo(store=store)
    llm = m.inner
    full_turn(m, "alice")
    full_turn(m, "alice")  # the same person again: still one person
    assert not [k for k in store.data if k.startswith("am:")]
    _, fresh, _ = full_turn(m, "bob")
    assert len([k for k in store.data if k.startswith("am:")]) == 1
    n = len(llm.calls)
    t, out, streamed = full_turn(m, "carol")
    assert len(llm.calls) == n  # never reached the model
    assert out["text"] == fresh["text"] and streamed == fresh["text"]
    assert out["memo"] is True and out["busy_seconds"] == 0 and out["completion_tokens"] == 0
    assert t.hits == 1 and t.saved["completion_tokens"] == 30
    assert 0.39 <= sum(sleeps) <= 2.01  # a natural pace: 0.4 to 2 s


def test_blob_holds_neither_question_nor_answer_and_another_input_cannot_open_it():
    store = MemoryCacheStore(now=lambda: NOW)
    m, _ = memo(store=store)
    full_turn(m, "alice", "question: qui est Marie Curie")
    full_turn(m, "bob", "question: qui est Marie Curie")
    dump = json.dumps(store.commands, ensure_ascii=False)
    for secret_text in ("Marie", "Curie", "Réponse", "réfléchis", "alice", "bob"):
        assert secret_text not in dump
    (name, (blob, _)), = [(k, v) for k, v in store.data.items() if k.startswith("am:")]
    seal = Memo(EchoLLM(), store, SECRET)._keys(answer_cache.canonical("completions", "bird-test", "x", "y", {}))[2]
    assert Memo.unseal(seal, blob) is None
    other = memo(store=store)[0]
    t = turn("dave")
    ask(other, t, "question: qui est Marie Curie ")  # one character more: another key, nothing served
    assert t.hits == 0


def test_a_server_with_another_key_never_reads_the_memo():
    store = MemoryCacheStore(now=lambda: NOW)
    m, _ = memo(store=store)
    full_turn(m, "alice")
    full_turn(m, "bob")
    other = Memo(EchoLLM(), store, b"x" * 32, mode="on", wall=lambda: NOW, sleep=lambda s: None, background=False)
    t = turn("carol")
    ask(other, t)
    assert t.hits == 0


def test_replay_is_cancelled_between_pieces():
    store = MemoryCacheStore(now=lambda: NOW)
    m, _ = memo(store=store)
    full_turn(m, "alice")
    full_turn(m, "bob")
    cancel = threading.Event()
    got = []

    def on_token(piece):
        got.append(piece)
        if len(got) == 3:
            cancel.set()

    t = turn("carol")
    tok = answer_cache.begin(t)
    try:
        with pytest.raises(Cancelled):
            m.generate("question: météo Paris", 256, ["</s>"], on_token=on_token, cancel=cancel)
    finally:
        answer_cache.end(tok)
    assert len(got) == 3 and all(3 <= len(p) <= 6 for p in got)


def test_a_replayed_call_counts_no_energy_in_the_meter():
    fresh = {"prompt_tokens": 1200, "completion_tokens": 300, "busy_seconds": 1.0}
    hit = {"prompt_tokens": 0, "completion_tokens": 0, "busy_seconds": 0.0, "cached_tokens": 0}
    opts = {"wh_per_1k_in": 0.01, "wh_per_1k_out": 0.2}
    kw = {"wall_seconds": 1, "tool_calls": 0, "bytes_fetched": 0, "measured_wh": None, **opts}
    assert meter.report([fresh, hit], **kw)["energy_wh"] == meter.report([fresh], **kw)["energy_wh"]
    assert meter.report([hit], **kw)["energy_wh"] is None  # nothing computed: nothing to estimate


def test_shadow_serves_nothing_and_measures_agreement(monkeypatch):
    monkeypatch.setattr(answer_cache, "STATS", answer_cache.Counter())
    store = MemoryCacheStore(now=lambda: NOW)
    m, sleeps = memo(mode="shadow", store=store)
    full_turn(m, "alice")
    full_turn(m, "bob")
    blob = next(v for k, (v, _) in store.data.items() if k.startswith("am:"))
    t, _, _ = full_turn(m, "carol")
    assert t.hits == 0 and len(m.inner.calls) == 3 and sleeps == []
    assert answer_cache.STATS["memo:hit_potential"] == 1 and answer_cache.STATS["memo:agree"] == 1
    seal = t.calls[0]["seal"]
    assert "text" not in Memo.unseal(seal, blob)  # only an 8-byte HMAC of the output


def test_two_people_regenerating_after_a_replay_delete_it():
    store = MemoryCacheStore(now=lambda: NOW)
    m, _ = memo(store=store)
    full_turn(m, "alice")
    full_turn(m, "bob")
    full_turn(m, "carol")  # a replay
    t = turn("carol", fresh=True)
    ask(m, t)
    m.finish(t, run_ok(step()), plain=True, now=NOW)
    assert [k for k in store.data if k.startswith("am:")]  # one person: kept
    t = turn("dave", fresh=True)
    ask(m, t)
    m.finish(t, run_ok(step()), plain=True, now=NOW)
    assert not [k for k in store.data if k.startswith("am:")]


def test_fresh_never_reads():
    store = MemoryCacheStore(now=lambda: NOW)
    m, _ = memo(store=store)
    full_turn(m, "alice")
    full_turn(m, "bob")
    t = turn("carol", fresh=True)
    ask(m, t)
    assert t.hits == 0


def test_expires_at_midnight_in_paris():
    assert answer_cache.ttl_to_midnight(NOW) == 14 * 3600
    late = datetime.fromisoformat("2026-12-02T23:59:30+01:00").timestamp()
    assert answer_cache.ttl_to_midnight(late) == 60


def test_store_down_goes_to_the_model():
    store = MemoryCacheStore(now=lambda: NOW)
    store.fail = True
    m, _ = memo(store=store)
    t, out, _ = full_turn(m, "alice")
    assert out["text"].startswith("<think>") and len(m.inner.calls) == 1


def test_delegation_keeps_the_client_interface():
    llm = EchoLLM()
    m, _ = memo(llm=llm)
    assert m.model == "bird-test" and m.url == llm.url
    m.context_limit = 4096  # capacity learns the context on the real client
    assert llm.context_limit == 4096
    from birds.harness.llm import accepts

    assert accepts(m.generate, "think_limit") and accepts(m.generate, "cancel")


def test_wrap_only_with_a_mode_and_a_store():
    s = SimpleNamespace(answer_cache="off", signing="configured", signing_secret=SECRET, quota_store_url=None,
                        quota_store_token=None, tool_cache_store="auto", cache_k=2, cache_epoch="0")  # fmt: skip
    llm = EchoLLM()
    assert answer_cache.wrap(llm, s, store=MemoryCacheStore()) is llm
    s.answer_cache = "shadow"
    assert answer_cache.wrap(llm, s) is llm  # no store configured
    assert isinstance(answer_cache.wrap(llm, s, store=MemoryCacheStore()), Memo)


# ---------------------------------------------------------------- whole turns through the server


class PromptLLM:
    """The scripted model of the chat tests, deterministic on its input: a weather question calls get_weather,
    its result is summed up from the tool's text."""

    url = "https://endpoint.example.invalid/v1/completions"
    model = "bird-test"
    temperature = 0.0

    def __init__(self):
        self.calls = 0
        self.lock = threading.Lock()

    def generate(self, prompt, max_tokens, stop, *, on_token=None, **_):
        with self.lock:
            self.calls += 1
        try:
            messages = json.loads(prompt)["messages"]
        except (ValueError, KeyError, TypeError):
            messages = []
        last = messages[-1] if messages else {}
        user = next((m["content"] for m in reversed(messages) if m.get("role") == "user"), "")
        if last.get("role") == "tool":
            text = "D'après MET Norway, voici la météo prévue à Lyon."
        elif "météo" in str(user):
            text = "<tool_call>\n<function=get_weather>\n<parameter=place>\nLyon\n</parameter>\n</function>\n</tool_call>"
        else:
            text = "Bonjour, je suis Bird."
        if on_token:
            on_token(text)
        return {"text": text, "prompt_tokens": len(prompt) // 4, "completion_tokens": len(text) // 4,
                "busy_seconds": 0.5, "finish_reason": "stop"}  # fmt: skip


@pytest.fixture
def served(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient

    from birds.web import demo_widgets, quota
    from birds.web.backends import HarnessBackend
    from birds.web.server import create_app
    from tests.cache_fixtures import RecordedHttp, offline
    from tests.test_web import _Tok, settings

    offline(monkeypatch, datetime.fromisoformat(demo_widgets.MET_RECORDED))
    monkeypatch.setattr(quota, "fingerprint", lambda key, day, ip: who[0])  # the person, as the server sees them
    who = ["alice"]
    store = MemoryCacheStore()
    llm = PromptLLM()
    m = Memo(llm, store, SECRET, mode="on", k=2, sleep=lambda s: None, background=False)
    backend = HarnessBackend(m, _Tok(), kind="completions", model="bird-test", http=RecordedHttp())
    app = create_app(settings(), server_backend=backend)
    with TestClient(app) as client:
        yield SimpleNamespace(client=client, who=who, llm=llm, store=store)


def say(served, who, text="météo à Lyon ?", **extra):
    from tests.test_web import post_chat

    served.who[0] = who
    body = {"messages": [{"role": "user", "content": text}], "lang": "fr", "temporary": False, **extra}
    events = post_chat(served.client, body)
    answer = next(e for e in events if e["type"] == "answer")
    usage = next((e for e in events if e["type"] == "usage"), {})
    widgets = [w for e in events if e["type"] == "widget" for w in e["widgets"]]
    return answer, usage, widgets


def test_a_turn_is_replayed_for_a_third_person_with_live_tools(served):
    from birds.harness import geo

    geo.POLICY.reset()
    a, _, wa = say(served, "alice", conversation_id="11111111-1111-4111-8111-111111111111")
    say(served, "bob", conversation_id="22222222-2222-4222-8222-222222222222")  # another conversation, same prompt
    n = served.llm.calls
    c, usage, wc = say(served, "carol", conversation_id="33333333-3333-4333-8333-333333333333")
    # the turn's two calls were replayed; only the next steps, written after the answer, reach the model
    assert served.llm.calls - n <= 1
    assert c["content"] == a["content"] and "Lyon" in c["content"]
    assert wc == wa and wc  # the weather card: made again by the tool, the same
    assert usage.get("memo_reuse", {}).get("calls") == 2
    assert usage.get("completion_tokens") == 0


def test_personal_context_never_shares(served):
    """Two people with personal instructions: neither reads nor writes; a third without them gets nothing."""
    personal = {"personal": {"about": "Je vis à Lyon, j'ai deux enfants", "style": "court"}}
    for who in ("alice", "bob", "carol"):
        say(served, who, "météo à Lyon demain matin ?", **personal)
    assert not [k for k in served.store.data if k.startswith("am:")]
    n = served.llm.calls
    say(served, "dave", "météo à Lyon demain matin ?")
    assert served.llm.calls > n


def test_temporary_chats_and_older_pages_are_never_written(served):
    for who in ("alice", "bob", "carol"):
        say(served, who, "bonjour", temporary=True)
    from tests.test_web import post_chat

    for who in ("dave", "erin"):  # an older page: no « temporary » field
        served.who[0] = who
        post_chat(served.client, {"messages": [{"role": "user", "content": "bonjour"}], "lang": "fr"})
    assert not [k for k in served.store.data if k.startswith("am:")]


def test_regenerate_is_a_new_generation(served):
    for who in ("alice", "bob"):
        say(served, who, "bonjour")
    n = served.llm.calls
    say(served, "carol", "bonjour", fresh=True)
    assert served.llm.calls > n


def test_flags_from_the_environment():
    from birds.web.settings import Settings

    s = Settings.from_env({})
    assert (s.tool_cache, s.tool_cache_store, s.tool_cache_search, s.answer_cache, s.cache_k, s.repeat_stats,
            s.cache_epoch) == (True, "auto", False, "off", 2, True, "0")  # fmt: skip
    s = Settings.from_env({"BIRD_TOOL_CACHE": "0", "BIRD_TOOL_CACHE_STORE": "redis?", "BIRD_ANSWER_CACHE": "shadow",
                           "BIRD_CACHE_K": "0", "BIRD_REPEAT_STATS": "0", "BIRD_CACHE_EPOCH": "7"})  # fmt: skip
    assert (s.tool_cache, s.tool_cache_store, s.answer_cache, s.cache_k, s.repeat_stats, s.cache_epoch) == (
        False, "auto", "shadow", 2, False, "7")  # fmt: skip
    assert Settings.from_env({"BIRD_ANSWER_CACHE": "1"}).answer_cache == "on"
    assert Settings.from_env({"BIRD_ANSWER_CACHE": "yes please"}).answer_cache == "off"


def test_health_full_shows_the_cache_flags():
    from fastapi.testclient import TestClient

    from birds.web.backends import HarnessBackend
    from birds.web.server import create_app
    from tests.test_web import _Tok, settings

    m = Memo(PromptLLM(), MemoryCacheStore(), SECRET, mode="shadow", background=False)
    backend = HarnessBackend(m, _Tok(), kind="completions", model="bird-test")
    app = create_app(settings(admin_code="a-long-admin-code-for-tests", cache_k=3), server_backend=backend)
    with TestClient(app) as client:
        got = client.get("/api/health/full", headers={"x-bird-admin": "a-long-admin-code-for-tests"}).json()
    caches = got["caches"]
    assert caches["answer_cache"] == "shadow" and caches["cache_k"] == 3
    assert caches["tool_cache"] is False and caches["repeat_stats"] is False  # a Settings built in code: off


def test_a_temporary_chat_leaves_no_repeat_counter(served):
    """« Chat temporaire »: not even the day's HMAC of the question nor of its tool calls."""
    from birds.web import repeat_stats

    repeat_stats.reset()
    repeat_stats.configure(SECRET, "Europe/Paris", enabled=True)
    try:
        say(served, "alice", "météo à Lyon ?", temporary=True)
        assert not repeat_stats._STATE["pending"] and not repeat_stats._STATE["tools"]
        say(served, "bob", "météo à Lyon ?")
        assert len(repeat_stats._STATE["pending"]) == 1 and repeat_stats._STATE["tools"]
    finally:
        repeat_stats.reset()
        repeat_stats.configure(None)


def test_the_k_counters_of_one_day_cannot_be_linked_to_the_next(served, monkeypatch):
    from birds.web import quota

    # the day is switched between the two people (other counters read day_of too: never an iterator here)
    today = {"d": "2026-12-02"}
    monkeypatch.setattr(quota, "day_of", lambda now, tz=None: today["d"])
    say(served, "alice", "bonjour")
    today["d"] = "2026-12-03"
    say(served, "bob", "bonjour")
    seen = {k.split(":")[2] for k in served.store.data if k.startswith("ak:")}
    assert len(seen) == 2  # one topic HMAC per day for the same question


def test_a_project_turn_never_enters_the_answer_memo(served, monkeypatch):
    """« Projets » (docs/PROJECTS.md): a project's instructions are the person's own words, never in the memo."""
    seen = []
    real = answer_cache.eligibility
    monkeypatch.setattr(answer_cache, "eligibility", lambda **kw: seen.append(real(**kw)) or seen[-1])
    say(served, "alice", project={"name": "Lyon", "instructions": "Ton formel."})
    say(served, "bob")
    assert seen == [(False, "personal"), (True, "")]
