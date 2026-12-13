"""The engine's model relay (birds/workshop/relay.py, birds/web/engine_relay_web.py; docs/ENGINE.md « Relais »).

Tokens (format, signature, expiry, lifetime, revocation by turn and by machine), the limits (requests per minute,
tokens per hour and per day, one generation per machine, the engine's slots with a wait), the request's reshaping
(alias, output bound, reasoning off, sampling), the stream passed through with its keep-alive comments, the usage of a
turn, a log without content, and the web routes (404 while the switch is off, 401, a stream end to end).
"""

from __future__ import annotations

import json
import threading
import time
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from birds.harness.models import Endpoint
from birds.web import engine_relay_web
from birds.workshop import relay as R

SECRET = b"s" * 32
KEY = R.relay_key(SECRET)
M = R.machine_key("https://machine-1.example")
A = R.account_key(SECRET, "00000000-0000-4000-8000-000000000001")


class Clock:
    def __init__(self, t: float = 1_800_000_000.0):
        self.t = t

    def __call__(self) -> float:
        return self.t

    def sleep(self, s: float) -> None:
        self.t += s


def tok(turn="turn-0001", ttl=3600, now=None, machine=M, account=A):
    return R.mint(KEY, machine=machine, account=account, turn=turn, mode="atelier", ttl_s=ttl, now=now)


def answer(text="ok", usage=None, tool_calls=None):
    msg = {"role": "assistant", "content": text}
    if tool_calls:
        msg["tool_calls"] = tool_calls
    return {"id": "x", "object": "chat.completion", "model": "bird-35b-fast",
            "choices": [{"index": 0, "message": msg, "finish_reason": "tool_calls" if tool_calls else "stop"}],
            "usage": usage or {"prompt_tokens": 100, "completion_tokens": 5, "total_tokens": 105},
            "timings": {"cache_n": 60, "prompt_ms": 12.5, "predicted_ms": 40.0}}  # fmt: skip


class FakeUpstream:
    """The model server: records what it was sent, answers whole or as SSE lines (optionally slowly)."""

    def __init__(self, status=200, body=None, lines=None, delay=0.0):
        self.sent, self.status, self.body, self.lines, self.delay = [], status, body, lines, delay

    def __call__(self, out: dict) -> R.Upstream:
        self.sent.append(out)
        if out.get("stream") and self.status == 200:
            def gen():
                for ln in self.lines or []:
                    if self.delay:
                        time.sleep(self.delay)
                    yield ln
                yield b""

            return R.Upstream(200, lines=gen())
        return R.Upstream(self.status, body=json.dumps(self.body if self.body is not None else answer()).encode())


def make(upstream=None, clock=None, logs=None, **cfg):
    clock = clock or Clock()
    c = R.Config(key=KEY, upstream=Endpoint("https://model.invalid/v1", "bird-35b-fast", "sk-hidden"), **cfg)
    r = R.Relay(c, R.Counters(None, clock=clock), upstream=upstream or FakeUpstream(), clock=clock,
                monotonic=clock, sleep=clock.sleep, log=(logs.append if logs is not None else lambda _l: None))  # fmt: skip
    return r, clock


BODY = json.dumps({"model": "bird-code", "messages": [{"role": "user", "content": "secret words"}],
                   "max_tokens": 32000}).encode()  # fmt: skip


# ------------------------------------------------------------------ tokens


def test_token_round_trip_and_claims():
    now = 1_800_000_000
    c = R.verify(KEY, tok(now=now), now=now + 5)
    assert (c.machine, c.account, c.turn, c.mode) == (M, A, "turn-0001", "atelier")
    assert c.exp == now + 3600 and c.issued == now
    assert len(M) == len(A) == 16 and "00000000" not in A  # never the account id


@pytest.mark.parametrize("mutate,code", [
    (lambda t: t[:-1] + ("0" if t[-1] != "0" else "1"), "bad_signature"),
    (lambda t: "bt1.x.y", "bad_token"),
    (lambda t: "", "bad_token"),
    (lambda t: t.replace("bt1.", "bt2."), "bad_token"),
])  # fmt: skip
def test_bad_tokens(mutate, code):
    with pytest.raises(R.Refused) as e:
        R.verify(KEY, mutate(tok(now=1_800_000_000)), now=1_800_000_010)
    assert (e.value.status, e.value.code) == (401, code)


def test_expired_and_other_key():
    t = tok(now=1_800_000_000, ttl=120)
    with pytest.raises(R.Refused, match="expired"):
        R.verify(KEY, t, now=1_800_000_121)
    with pytest.raises(R.Refused, match="bad_signature"):
        R.verify(R.relay_key(b"o" * 32), t, now=1_800_000_010)


def test_lifetime_is_bounded():
    now = 1_800_000_000
    c = R.verify(KEY, tok(now=now, ttl=10 * 86400), now=now)
    assert c.exp - c.issued == R.MAX_TTL  # mint caps it
    # a token signed with a longer life (forged payload, right key) is still refused
    payload = R._b64(json.dumps({"m": M, "a": A, "t": "turn-0001", "k": "atelier", "e": now + 86400, "i": now}).encode())
    forged = f"bt1.{payload}.{R._sig(KEY, payload)}"
    with pytest.raises(R.Refused, match="too_long"):
        R.verify(KEY, forged, now=now)


def test_mint_refuses_bad_ids():
    with pytest.raises(ValueError):
        R.mint(KEY, machine="not-hex", account=A, turn="turn-0001")
    with pytest.raises(ValueError):
        R.mint(KEY, machine=M, account=A, turn="bad turn id!")


# ------------------------------------------------------------------ admission and limits


def test_whole_answer_reshaped_and_counted():
    up = FakeUpstream()
    logs: list[str] = []
    r, clock = make(up, logs=logs)
    t = tok(now=clock())
    rep = r.complete("Bearer " + t, BODY)
    assert rep.status == 200 and rep.body["model"] == "bird-code" and "timings" not in rep.body
    sent = up.sent[0]
    assert sent["model"] == "bird-35b-fast" and sent["max_tokens"] == 8192  # 32 000 asked, bounded
    assert sent["chat_template_kwargs"] == {"enable_thinking": False, "reasoning_effort": "off"}
    assert sent["temperature"] == 0.6 and sent["top_k"] == 20  # the « code » sampling when the client gives none
    u = r.counters.usage("turn-0001")
    assert u["prompt"] == 100 and u["completion"] == 5 and u["cached"] == 60 and u["requests"] == 1
    line = logs[-1]
    assert "secret words" not in line and t not in line and "sk-hidden" not in line and "model.invalid" not in line
    rec = json.loads(line)
    assert rec["status"] == 200 and rec["prompt_tokens"] == 100 and rec["n_msgs"] == 1 and rec["m"] == M


def test_client_sampling_and_thinking_kept_when_asked():
    up = FakeUpstream()
    r, clock = make(up, thinking="client")
    body = json.dumps({"messages": [{"role": "user", "content": "x"}], "temperature": 0.2,
                       "chat_template_kwargs": {"enable_thinking": True}}).encode()  # fmt: skip
    assert r.complete("Bearer " + tok(now=clock()), body).status == 200
    assert up.sent[0]["temperature"] == 0.2 and "top_k" not in up.sent[0]
    assert up.sent[0]["chat_template_kwargs"] == {"enable_thinking": True}


def _read_history(sequence):
    messages = [{"role": "system", "content": "policy"}, {"role": "user", "content": "user words"}]
    for i, key in enumerate(sequence):
        cid = f"unique-id-{i}"
        args = {"path": "private-" + key, "offset": 1}
        fn = {"name": "read_file", "arguments": json.dumps(args, sort_keys=i % 3 == 0)}
        messages.extend([
            {"role": "assistant", "tool_calls": [{"type": "function", "id": cid, "function": fn}]},
            {"role": "tool", "tool_call_id": cid, "content": "private-result-" + key},
        ])
    return messages


def test_read_cycle_advises_once_and_qwen_keeps_the_next_action():
    next_call = {"id": "next", "type": "function", "function": {"name": "edit", "arguments": "{}"}}
    up = FakeUpstream(body=answer(tool_calls=[next_call]))
    logs = []
    relay, clock = make(up, logs=logs)
    auth = "Bearer " + tok(now=clock())
    tools = [{"type": "function", "function": {"name": "edit"}}]
    for n in range(1, 21):
        messages = _read_history(("AB" * 10)[:n])
        rep = relay.complete(auth, json.dumps({"messages": messages, "tools": tools}).encode())
        assert rep.status == 200 and rep.body["choices"][0]["message"]["tool_calls"] == [next_call]
        assert up.sent[-1]["tools"] == tools
        sent = up.sent[-1]["messages"]
        assert sent[1:] == messages[1:]  # no forged tool result or user message
        if n == 6:
            assert sent[0]["content"].startswith("policy\n\nThe latest sequence")
            assert json.loads(logs[-1])["read_cycle"] == 2
        else:
            assert sent == messages and "read_cycle" not in logs[-1]
    assert not any(word in str(logs) for word in ("private-", "unique-id-", "user words", "policy"))


@pytest.mark.parametrize("sequence,period", [("A" * 5, 1), ("ABC" * 3, 3), ("ABCD" * 3, 4), ("ABCDE" * 3, 5)])
def test_advisory_for_small_exact_cycles_only(sequence, period):
    from birds.workshop.readcycles import advise

    messages = _read_history(sequence)
    assert advise(messages[:-2])[1] == 0
    hinted, found = advise(messages)
    assert found == period and messages[0]["content"] == "policy"
    assert advise(hinted)[1] == 0
    assert advise(messages[1:])[0][1:] == messages[1:]
    assert advise(_read_history("ABCDEF" * 3))[1] == 0


def test_qwen_text_parts_count_but_media_never_do():
    from birds.workshop.readcycles import advise

    messages = _read_history("ABABAB")
    for msg in messages[3::2]:
        msg["content"] = [{"type": "text", "text": msg["content"]}]
    assert advise(messages)[1] == 2
    for msg in messages[3::2]:
        msg["content"].append({"type": "image_url", "image_url": {"url": "private-media"}})
    assert advise(messages)[1] == 0


@pytest.mark.parametrize("change", ["write_file", "edit", "run_shell_command", "todo_write", "unknown", "user",
                                    "args", "offset", "status", "result", "parallel", "pair", "alternating"])
def test_progress_or_an_ambiguous_pair_prevents_the_read_hint(change):
    from birds.workshop.readcycles import advise

    messages = _read_history("ABABAB")
    calls = messages[-6]["tool_calls"]
    fn = calls[0]["function"]
    if change == "user":
        messages.insert(-4, {"role": "user", "content": "Try again"})
    elif change == "args":
        fn["arguments"] = "["
    elif change == "offset":
        fn["arguments"] = json.dumps({"path": "private-A", "offset": 2})
    elif change == "status":
        messages[-5]["is_error"] = True
    elif change == "result":
        messages[-5]["content"] += "changed"
    elif change == "parallel":
        calls.append(calls[0])
    elif change == "pair":
        messages[-5]["tool_call_id"] = "another"
    elif change == "alternating":
        for msg in messages[2::2]:  # same query, different results
            msg["tool_calls"][0]["function"]["arguments"] = "{}"
    else:
        for msg in messages[2::4]:
            msg["tool_calls"][0]["function"]["name"] = change
    assert advise(messages) == (messages, 0)


def test_refusals():
    r, clock = make()
    assert r.complete(None, BODY).status == 401
    assert r.complete("Bearer nope", BODY).status == 401
    t = "Bearer " + tok(now=clock())
    assert r.complete(t, b"").status == 413
    assert r.complete(t, b"{not json").status == 400
    assert r.complete(t, json.dumps({"messages": []}).encode()).status == 400
    assert r.complete(t, b"x" * (R.MAX_BODY + 1)).status == 413


def test_revocation_by_turn_and_by_machine():
    r, clock = make()
    t1, t2 = tok("turn-0001", now=clock()), tok("turn-0002", now=clock())
    assert r.complete("Bearer " + t1, BODY).status == 200
    r.counters.revoke(turn="turn-0001")
    rep = r.complete("Bearer " + t1, BODY)
    assert rep.status == 401 and rep.body["error"]["code"] == "revoked"
    assert r.complete("Bearer " + t2, BODY).status == 200  # another turn of the machine still works
    r.counters.revoke(machine=M)
    assert r.complete("Bearer " + t2, BODY).status == 401


def test_requests_per_minute():
    r, clock = make(rpm=3)
    t = "Bearer " + tok(now=clock())
    assert [r.complete(t, BODY).status for _ in range(4)] == [200, 200, 200, 429]
    clock.t += 61
    assert r.complete(t, BODY).status == 200  # the next minute


def test_tokens_per_hour_and_per_day():
    r, clock = make(tokens_hour=200, tokens_day=10_000_000)
    t = "Bearer " + tok(now=clock())
    assert r.complete(t, BODY).status == 200  # 105
    assert r.complete(t, BODY).status == 200  # 210 ≥ 200 after it
    rep = r.complete(t, BODY)
    assert rep.status == 429 and rep.body["error"]["code"] == "tokens_per_hour"
    r2, clock2 = make(tokens_hour=10_000_000, tokens_day=100)
    t2 = "Bearer " + tok(now=clock2())
    assert r2.complete(t2, BODY).status == 200
    assert r2.complete(t2, BODY).body["error"]["code"] == "tokens_per_day"


def test_one_generation_per_machine_waits_then_refuses():
    logs = []
    r, clock = make(slot_wait_s=3, logs=logs)
    held = r._try_hold(R.verify(KEY, tok(now=clock()), now=clock()))
    assert held is not None
    rep = r.complete("Bearer " + tok(now=clock()), BODY)
    assert rep.status == 429 and rep.body["error"]["code"] == "busy"
    assert json.loads(logs[-1])["slot_retries"] == 3
    r._release(held)
    assert r.complete("Bearer " + tok(now=clock()), BODY).status == 200


@pytest.mark.parametrize("stream", [False, True])
def test_saturated_relay_polls_read_only_and_respects_wait_budget(stream, monkeypatch):
    logs, batches = [], []
    monkeypatch.setattr(R.random, "uniform", lambda lo, hi: (lo + hi) / 2)
    r, clock = make(slot_wait_s=90, slots=1, logs=logs)
    remote = R.MemoryCounters(clock)

    def pipeline(commands):
        batches.append(commands)
        return remote.pipeline(commands)

    r.counters.store = SimpleNamespace(pipeline=pipeline)
    held = r._try_hold(r.claims("Bearer " + tok(machine="b" * 16, now=clock())))
    assert held
    batches.clear()
    start = clock()
    rep = r.complete("Bearer " + tok(now=start), json.dumps({**json.loads(BODY), "stream": stream}).encode())
    if stream:
        output = b"".join(rep.stream)
        assert output.count(b": keep-alive") >= 7 and b"relay: busy" in output
    else:
        assert rep.status == 429 and rep.body["error"]["code"] == "busy"
    assert clock() - start == 90 and not r.upstream.sent
    retries = json.loads(logs[-1])["slot_retries"]
    # Admission and one failed reservation with its undo, followed by read-only probes.
    assert len(batches) == 3 + retries and 30 <= retries <= 46
    assert all(cmd[0] == "GET" for batch in batches[3:] for cmd in batch)
    r._release(held)
    assert r.complete("Bearer " + tok(now=clock()), BODY).status == 200


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("stop", ["revoked", "expired", "released"])
def test_waiter_checks_its_authorisation_before_using_a_new_slot(stream, stop):
    up = FakeUpstream(lines=STREAM)
    r, clock = make(up, slot_wait_s=90, slots=1, rpm=1)
    held = r._try_hold(r.claims("Bearer " + tok(machine="b" * 16, now=clock())))
    assert held

    def free_slot(delay):
        clock.sleep(60 if stop == "expired" else delay)
        if stop == "revoked":
            r.counters.revoke(turn="turn-0001")
        r._release(held)

    r.sleep = free_slot
    rep = r.complete("Bearer " + tok(now=clock(), ttl=60), json.dumps({**json.loads(BODY), "stream": stream}).encode())
    if stream:
        output = b"".join(rep.stream)
        assert (b"[DONE]" in output) if stop == "released" else (b"relay: " + stop.encode() in output)
    elif stop == "released":
        assert rep.status == 200
    else:
        assert rep.status == 401 and rep.body["error"]["code"] == stop
    assert len(up.sent) == int(stop == "released")


@pytest.mark.parametrize("stream", [False, True])
def test_store_round_trips_before_model_and_after_release(stream):
    batches, logs, arrivals = [], [], []
    clock = Clock(t=0)

    def upstream(out):
        arrivals.append((len(batches), clock()))
        return FakeUpstream(lines=STREAM)(out)

    r, _ = make(upstream, clock=clock, logs=logs, slots=2)
    remote = R.MemoryCounters(clock)

    def pipeline(commands):
        batches.append([cmd[0] for cmd in commands])
        clock.sleep(0.1)
        return remote.pipeline(commands)

    r.counters.store = SimpleNamespace(pipeline=pipeline)
    body = json.dumps({**json.loads(BODY), "stream": stream}).encode()
    reply = r.complete("Bearer " + tok(now=clock()), body)
    assert reply.status == 200
    if stream:
        assert b"[DONE]" in b"".join(reply.stream)
    assert arrivals == [(3, pytest.approx(0.3))]
    assert batches[1:4] == [["INCRBY"] * 2, ["EXPIREAT"] * 2, ["INCRBY"] * 2]
    assert len(batches) == 5  # admission, reserve, confirm, release, usage
    rec = json.loads(logs[-1])
    assert (rec["admit_ms"], rec["waited_ms"], rec["slot_retries"]) == (100, 300, 0)


@pytest.mark.parametrize("same_machine", [False, True])
def test_refusal_does_not_renew_a_live_hold_or_leak_a_zero_key(same_machine):
    clock = Clock()
    counters = R.Counters(None, clock=clock)
    slots = 2 if same_machine else 1
    held = counters.acquire([("first", 1), ("global", slots)])
    assert held is not None
    clock.sleep(R.BUSY_TTL - 1)
    other = "first" if same_machine else "second"
    assert counters.acquire([(other, 1), ("global", slots)]) is None
    assert counters.run([["GET", "first"], ["GET", "global"]]) == ["1", "1"]
    clock.sleep(2)
    assert counters.run([["GET", "first"], ["GET", "global"]]) == [None, None]
    clock.sleep(R.BUSY_TTL)
    assert counters.run([["GET", other]]) == [None]


def test_local_hold_does_not_release_a_recovered_remote_store():
    clock = Clock()
    remote = R.MemoryCounters(clock)
    counters = R.Counters(remote, clock=clock)
    remote_hold = counters.acquire([("slot", 1)])
    assert remote_hold is not None

    def offline(commands):
        raise OSError("down")

    counters.store = SimpleNamespace(pipeline=offline)
    local_hold = counters.acquire([("slot", 1)])
    assert local_hold is not None
    clock.sleep(10)
    counters.store = remote
    counters.refresh(local_hold)
    counters.release(local_hold)
    assert counters.run([["GET", "slot"]]) == ["1"]
    assert counters.local.pipeline([["GET", "slot"]]) == ["0"]
    clock.sleep(R.BUSY_TTL - 9)
    assert counters.run([["GET", "slot"]]) == [None]


def test_missing_hold_between_increment_and_expiry_releases_only_live_keys():
    clock = Clock()
    remote = R.MemoryCounters(clock)

    def pipeline(commands):
        if commands[0][0] == "EXPIREAT":
            remote.store.data.pop("machine", None)
        return remote.pipeline(commands)

    counters = R.Counters(SimpleNamespace(pipeline=pipeline), clock=clock)
    assert counters.acquire([("machine", 1), ("global", 2)]) is None
    assert counters.run([["GET", "machine"], ["GET", "global"]]) == [None, "0"]


def test_global_slots_and_stale_hold_expires():
    r, clock = make(slots=1, slot_wait_s=0)
    other = R.verify(KEY, tok(machine=R.machine_key("https://other.example"), now=clock()), now=clock())
    held = r._try_hold(other)
    assert held is not None
    assert r.complete("Bearer " + tok(now=clock()), BODY).status == 429  # the engine's one slot is taken
    clock.t += R.BUSY_TTL + 1  # the holder died without releasing: its hold ends on its own
    assert r.complete("Bearer " + tok(now=clock()), BODY).status == 200
    r2, c2 = make(slots=0)
    assert r2._holds(R.verify(KEY, tok(now=c2()), now=c2())) == [(R.Counters.k("busy", M), 1)]  # 0: no global cap


def test_upstream_error_passed_as_openai_error():
    up = FakeUpstream(status=400, body={"error": {"type": "exceed_context_size_error", "n_ctx": 262144,
                                                  "message": "the request exceeds the available context size"}})  # fmt: skip
    r, clock = make(up)
    rep = r.complete("Bearer " + tok(now=clock()), BODY)
    assert rep.status == 400 and "context size" in rep.body["error"]["message"]  # the engine's own overflow handling


def test_store_failure_lets_requests_through_on_local_counters():
    class Broken:
        def pipeline(self, cmds):
            raise OSError("down")

    clock = Clock()
    c = R.Config(key=KEY, upstream=Endpoint("https://m.invalid/v1", "bird-35b-fast"))
    logs: list[str] = []
    r = R.Relay(c, R.Counters(Broken(), clock=clock), upstream=FakeUpstream(), clock=clock, monotonic=clock,
                sleep=clock.sleep, log=logs.append)  # fmt: skip
    assert r.complete("Bearer " + tok(now=clock()), BODY).status == 200
    assert json.loads(logs[-1])["store"] is False


# ------------------------------------------------------------------ streams


def sse(obj) -> bytes:
    return b"data: " + json.dumps(obj).encode()


STREAM = [
    sse({"id": "c", "model": "bird-35b-fast", "choices": [{"index": 0, "delta": {"role": "assistant"}}]}),
    sse({"id": "c", "model": "bird-35b-fast", "choices": [{"index": 0, "delta": {"tool_calls": [
        {"index": 0, "id": "call_1", "type": "function", "function": {"name": "write_file", "arguments": "{}"}}]}}]}),
    sse({"id": "c", "model": "bird-35b-fast", "choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}]}),
    sse({"id": "c", "model": "bird-35b-fast", "choices": [], "usage": {"prompt_tokens": 7838, "completion_tokens": 75,
                                                                      "prompt_tokens_details": {"cached_tokens": 7000}},
         "timings": {"prompt_ms": 2300.0, "predicted_ms": 660.0}}),
    b"data: [DONE]",
]  # fmt: skip


@pytest.mark.parametrize("cut", ["heartbeat", "tool", "admission", "silent"])
def test_stream_deadline_releases_slot_without_replaying_or_publishing_tools(cut):
    from birds.workshop.engine import classify

    clock = Clock()
    logs, calls, closed = [], [], threading.Event()
    body = json.dumps({**json.loads(BODY), "stream": True}).encode()

    def frames():
        yield STREAM[1]
        if cut == "silent":
            closed.wait(timeout=1)
        else:
            clock.sleep(3)
        if cut == "heartbeat":
            yield b": ping"
        yield from STREAM[2:]

    def produce(out):
        calls.append(out)
        return R.Upstream(200, lines=frames(), close=closed.set)

    r, _ = make(produce, clock, logs, read_timeout_s=0.15 if cut == "silent" else 2, slots=1)
    if cut == "silent":
        # A silent connection must respect the same deadline, even with no incoming bytes.
        r.monotonic = time.monotonic
    auth = "Bearer " + tok(now=clock())
    response = r.complete(auth, body)
    if cut == "admission":
        clock.sleep(3)
    result = b"".join(response.stream)
    assert b"relay: timeout" in result and b"[DONE]" not in result and b"write_file" not in result
    assert classify(1, None, result.decode()) == "timeout"
    assert len(calls) == int(cut != "admission") and (not calls or closed.is_set())
    assert json.loads(logs[-1])["status"] == 504
    hold = r._try_hold(r.claims(auth))
    assert hold
    r._release(hold)


def test_stream_latency_separates_reasoning_text_and_tool_without_recording_them():
    logs = []
    up = FakeUpstream(lines=[
        sse({"choices": [{"delta": {"reasoning": "private reasoning"}}]}),
        sse({"choices": [{"delta": {"content": "private answer"}}]}),
        *STREAM[1:],
    ])
    r, clock = make(up, logs=logs)
    auth = "Bearer " + tok(now=clock())
    response = r.complete(auth, json.dumps({**json.loads(BODY), "stream": True}).encode())
    clock.sleep(0.125)
    assert b"private reasoning" in next(response.stream)
    clock.sleep(0.25)
    assert b"private answer" in next(response.stream)
    clock.sleep(0.5)
    assert b"write_file" in b"".join(response.stream)
    rec = json.loads(logs[-1])
    assert (rec["ttft_ms"], rec["first_content_ms"], rec["first_tool_ms"]) == (125, 375, 875)
    assert rec["tool_ready_ms"] >= rec["first_tool_ms"]
    assert "private" not in logs[-1] and "write_file" not in logs[-1]


def test_stream_passed_through_with_alias_and_usage(monkeypatch):
    monkeypatch.setattr(R, "KEEPALIVE_S", 0.05)
    up = FakeUpstream(lines=STREAM, delay=0.12)  # silent longer than the keep-alive period: comments in between
    logs: list[str] = []
    r, clock = make(up, logs=logs)
    body = json.dumps({"model": "bird-code", "stream": True, "messages": [{"role": "user", "content": "x"}]}).encode()
    rep = r.complete("Bearer " + tok(now=clock()), body)
    assert rep.status == 200 and rep.stream is not None
    out = b"".join(rep.stream)
    assert b": keep-alive" in out
    datas = [json.loads(x[5:]) for x in out.split(b"\n\n") if x.startswith(b"data: {")]
    assert all(d["model"] == "bird-code" for d in datas) and not any("timings" in d for d in datas)
    assert out.rstrip().endswith(b"data: [DONE]")
    assert up.sent[0]["stream_options"] == {"include_usage": True}
    u = r.counters.usage("turn-0001")
    assert (u["prompt"], u["completion"], u["cached"], u["prompt_ms"]) == (7838, 75, 7000, 2300)
    rec = json.loads(logs[-1])
    assert rec["n_tool_calls"] == 1 and rec["finish"] == "tool_calls" and rec["keepalives"] >= 1
    # the hold was released at the end: the next request goes straight through
    assert r._try_hold(R.verify(KEY, tok(now=clock()), now=clock())) is not None


def test_stream_busy_ends_with_an_error_event():
    r, clock = make(slot_wait_s=0)
    held = r._try_hold(R.verify(KEY, tok(now=clock()), now=clock()))
    assert held
    body = json.dumps({"stream": True, "messages": [{"role": "user", "content": "x"}]}).encode()
    out = b"".join(r.complete("Bearer " + tok(now=clock()), body).stream)
    assert json.loads(out.split(b"data: ", 1)[1])["error"]["code"] == "busy"


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("body", [{"error": {"message": "provider details"}}, "provider details"])
def test_upstream_throttle_is_busy_and_does_not_expose_provider_details(stream, body):
    logs = []
    r, clock = make(FakeUpstream(status=429, body=body), logs=logs)
    rep = r.complete("Bearer " + tok(now=clock()), json.dumps({**json.loads(BODY), "stream": stream}).encode())
    if stream:
        error = json.loads(b"".join(rep.stream).split(b"data: ", 1)[1])
    else:
        assert rep.status == 429
        error = rep.body
    assert error == R.Refused(429, "busy").body()
    rec = json.loads(logs[-1])
    assert (rec["status"], rec["upstream_status"], rec["refused"]) == (429, 429, "busy")
    assert "provider details" not in logs[-1]


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("hint", ["1", "date"])
def test_short_provider_retry_after_once_for_inference(stream, hint):
    from email.utils import formatdate

    import httpx

    clock, logs, calls = Clock(), [], []
    start = clock()
    header = formatdate(start + 1, usegmt=True) if hint == "date" else hint

    def serve(request):
        calls.append(request.content)
        if len(calls) == 1:
            return httpx.Response(429, headers={"Retry-After": header}, json={"error": {"message": "provider details"}})
        if stream:
            return httpx.Response(200, content=b"\n\n".join(STREAM))
        return httpx.Response(200, json=answer())

    with httpx.Client(transport=httpx.MockTransport(serve)) as client:
        up = R.http_upstream(Endpoint("https://m.invalid/v1", "bird"), client=client)
        r, _ = make(up, clock=clock, logs=logs, rpm=1)
        body = json.dumps({**json.loads(BODY), "stream": stream, "tools": [{"type": "function"}]}).encode()
        response = r.complete("Bearer " + tok(now=start), body)
        if stream:
            assert b"".join(response.stream).count(b"write_file") == 1
        else:
            assert response.status == 200 and response.body["choices"][0]["message"]["content"] == "ok"
    assert 1 < clock() - start <= 1.201
    assert len(calls) == 2 and calls[0] == calls[1]
    rec = json.loads(logs[-1])
    assert rec["upstream_retries"] == 1 and rec["status"] == 200 and "provider details" not in logs[-1]
    assert r.counters.usage("turn-0001")["requests"] == 1
    assert r.complete("Bearer " + tok(now=start), BODY).body["error"]["code"] == "requests_per_minute"
    assert len(calls) == 2


@pytest.mark.parametrize("stream", [False, True])
def test_second_throttle_stops_and_propagates_only_latest_safe_hint(stream):
    calls = []

    def provider(out):
        calls.append(out)
        return R.Upstream(429, b"secret response", retry_after="0" if len(calls) == 1 else "60")

    r, clock = make(provider)
    with app_with({"BIRD_ENGINE_MODES": "atelier"}, relay=r) as client:
        response = client.post("/api/atelier/relay/v1/chat/completions",
                               json={**json.loads(BODY), "stream": stream},
                               headers={"Authorization": "Bearer " + tok(now=clock())})
        if stream:
            body = json.loads(response.content.split(b"data: ", 1)[1])
        else:
            assert response.status_code == 429 and response.headers["Retry-After"] == "60"
            body = response.json()
    assert body == R.Refused(429, "busy", retry_after=60).body()
    assert len(calls) == 2


@pytest.mark.parametrize("hint,reason", [
    (None, "missing"), ("1.5", "malformed"), ("-1", "negative"), ("1\r\nX-Secret: 1", "bad_header"),
    ("999999999999999", "overflow"), ("30", "long"), ("1", "short_budget"), ("1", "late"),
    ("1", "tool"), ("1", "function"), ("1", "assistant"), ("1", "part"), ("1", "previous"),
    ("1", "quota"), ("1", "billing"),
])
def test_no_retry_of_unsafe_or_unbudgeted_provider_throttle(hint, reason):
    calls = []
    clock = Clock()
    start = clock()

    def provider(out):
        calls.append(out)
        if reason == "late":
            clock.sleep(2)
        return R.Upstream(429, body=reason.encode(), retry_after=hint)

    r, _ = make(provider, clock=clock, slot_wait_s=0.5 if reason == "short_budget" else 2.5)
    body = json.loads(BODY)
    auth = "Bearer " + tok(now=start)
    if reason in ("tool", "function"):
        body["messages"].append({"role": reason, "content": "ok"})
    if reason == "assistant":
        body["messages"].append({"role": "assistant", "content": "", "tool_calls": [{"id": "1"}]})
    if reason == "part":
        body["messages"].append({"role": "user", "content": [{"type": "tool_result"}]})
    if reason == "previous":
        r.counters.record(r.claims(auth), {"requests": 1})
    response = r.complete(auth, json.dumps(body).encode())
    assert len(calls) == 1 and clock() == start + (2 if reason == "late" else 0)
    expected = int(hint) if hint in {"1", "30"} else None
    assert response.status == 429 and response.body == R.Refused(429, "busy", retry_after=expected).body()


@pytest.mark.parametrize("reason", ["expired", "revoked", "quota", "budget", "store"])
def test_provider_retry_rechecks_live_admission_and_budget(reason):
    calls = []

    def provider(out):
        calls.append(out)
        return R.Upstream(429, retry_after="1")

    r, clock = make(provider, tokens_day=1)
    auth = "Bearer " + tok(now=clock(), ttl=60)
    c = r.claims(auth)

    def pause(seconds):
        clock.sleep({"expired": 65, "budget": 3}.get(reason, seconds))
        if reason == "revoked":
            r.counters.revoke(turn=c.turn)
        if reason == "quota":
            r.counters.record(c, {"prompt": 1})
        if reason == "store":
            r.counters.store = SimpleNamespace()  # failed shared store must not authorize a retry

    r.sleep = pause
    response = r.complete(auth, BODY)
    assert response.status == (401 if reason in ("expired", "revoked") else 429)
    assert len(calls) == 1 and r._try_hold(c) is not None


def test_provider_throttle_after_queue_heartbeat_is_not_replayed(monkeypatch):
    calls = []

    def provider(out):
        calls.append(out)
        return R.Upstream(429, retry_after="1")

    monkeypatch.setattr(R, "KEEPALIVE_S", 0.1)
    r, clock = make(provider)
    auth = "Bearer " + tok(now=clock())
    held = r._try_hold(r.claims(auth))
    r.sleep = lambda seconds: (clock.sleep(seconds), r._release(held))
    result = r.complete(auth, json.dumps({**json.loads(BODY), "stream": True}).encode())
    output = b"".join(result.stream)
    assert output.startswith(b": keep-alive") and b"relay: busy" in output and len(calls) == 1


def test_in_band_throttle_does_not_expose_or_replay_tool_output():
    up = FakeUpstream(lines=[*STREAM[:2], sse({"error": {"code": 429, "retry_after": 1}})])
    r, clock = make(up)
    result = r.complete("Bearer " + tok(now=clock()), json.dumps({**json.loads(BODY), "stream": True}).encode())
    output = b"".join(result.stream)
    assert b"write_file" not in output and b"relay: busy" in output and len(up.sent) == 1


def test_in_band_stream_throttle_preserves_busy_reason():
    r, clock = make(FakeUpstream(lines=[sse({"error": {"type": "rate_limit_error", "message": "details"}})]))
    rep = r.complete("Bearer " + tok(now=clock()), json.dumps({**json.loads(BODY), "stream": True}).encode())
    assert json.loads(b"".join(rep.stream).split(b"data: ", 1)[1]) == R.Refused(429, "busy").body()


def test_stream_upstream_refusal_is_an_error_event():
    up = FakeUpstream(status=503, body={"error": {"type": "unavailable_error", "message": "Loading model"}})
    r, clock = make(up)
    body = json.dumps({"stream": True, "messages": [{"role": "user", "content": "x"}]}).encode()
    out = b"".join(r.complete("Bearer " + tok(now=clock()), body).stream)
    assert b"Loading model" in out
    assert r._try_hold(R.verify(KEY, tok(now=clock()), now=clock())) is not None  # released


def test_cancel_mid_stream_releases_the_hold(monkeypatch):
    monkeypatch.setattr(R, "KEEPALIVE_S", 0.05)
    up = FakeUpstream(lines=STREAM, delay=0.05)
    r, clock = make(up)
    body = json.dumps({"stream": True, "messages": [{"role": "user", "content": "x"}]}).encode()
    gen = r.complete("Bearer " + tok(now=clock()), body).stream
    next(gen)  # the client reads one line, then goes away (the chat's stop: the engine is killed)
    gen.close()
    assert r._try_hold(R.verify(KEY, tok(now=clock()), now=clock())) is not None


# ------------------------------------------------------------------ the web routes


def app_with(env, relay=None):
    app = FastAPI()
    settings = SimpleNamespace(signing_secret=SECRET, supabase_url=None, supabase_secret_key=None,
                               quota_store_url=None, quota_store_token=None)  # fmt: skip
    engine_relay_web.register(app, settings, env=env, relay=relay)
    return TestClient(app)


def test_routes_are_404_while_the_switch_is_off():
    c = app_with({})
    assert c.get("/api/atelier/relay/healthz").status_code == 404
    assert c.post("/api/atelier/relay/v1/chat/completions", content=BODY).status_code == 404
    assert c.get("/api/atelier/relay/v1/models").status_code == 404


def test_routes_when_on():
    r, clock = make(FakeUpstream(lines=STREAM))
    env = {"BIRD_ENGINE_MODES": "atelier"}
    c = app_with(env, relay=r)
    h = c.get("/api/atelier/relay/healthz").json()
    assert h == {"ok": True, "upstream": True, "model": "bird-code"}
    assert c.post("/api/atelier/relay/v1/chat/completions", content=BODY).status_code == 401
    t = tok(now=clock())
    got = c.get("/api/atelier/relay/v1/models", headers={"Authorization": "Bearer " + t}).json()
    assert got["data"][0]["id"] == "bird-code"
    body = json.dumps({"model": "bird-code", "stream": True, "messages": [{"role": "user", "content": "x"}]})
    with c.stream("POST", "/api/atelier/relay/v1/chat/completions", content=body,
                  headers={"Authorization": "Bearer " + t, "Content-Type": "application/json"}) as resp:  # fmt: skip
        assert resp.status_code == 200 and resp.headers["content-type"].startswith("text/event-stream")
        text = "".join(resp.iter_text())
    assert '"name":"write_file"' in text and text.rstrip().endswith("data: [DONE]")
    assert app_with({"BIRD_ATELIER_ENGINE": "upstream"}, relay=r).get("/api/atelier/relay/healthz").status_code == 200


def test_build_from_settings_derives_the_key_and_the_endpoint():
    settings = SimpleNamespace(signing_secret=SECRET, supabase_url=None, supabase_secret_key=None,
                               quota_store_url=None, quota_store_token=None)  # fmt: skip
    env = {"BIRD_MODEL_35B_FAST_BASE_URL": "https://m.invalid/v1", "BIRD_MODEL_35B_FAST_API_KEY": "k",
           "BIRD_ENGINE_SLOTS": "2", "BIRD_ENGINE_MAX_OUTPUT": "4096", "BIRD_ENGINE_THINKING": "bogus"}  # fmt: skip
    r = engine_relay_web.build(settings, env=env)
    assert r.cfg.key == KEY and r.cfg.slots == 2 and r.cfg.max_tokens == 4096 and r.cfg.thinking == "off"
    assert r.served == "bird-35b-fast" and "k" not in repr(r) and "m.invalid" not in repr(r)


def test_concurrent_requests_one_machine_serialised():
    """Two requests of one machine at once: the second waits for the first (never two generations together)."""
    import itertools

    active, peak = [0], [0]
    lock = threading.Lock()
    clock = itertools.count()

    def slow(out):
        with lock:
            active[0] += 1
            peak[0] = max(peak[0], active[0])
        time.sleep(0.2)
        with lock:
            active[0] -= 1
        return R.Upstream(200, body=json.dumps(answer()).encode())

    c = R.Config(key=KEY, upstream=Endpoint("https://m.invalid/v1", "bird-35b-fast"), slot_wait_s=5)
    r = R.Relay(c, R.Counters(None), upstream=slow, sleep=lambda s: time.sleep(0.05))
    t = "Bearer " + tok(now=time.time())
    got = []
    threads = [threading.Thread(target=lambda: got.append(r.complete(t, BODY).status)) for _ in range(2)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    assert sorted(got) == [200, 200] and peak[0] == 1
    assert next(clock) == 0


def test_http_upstream_stream_keeps_every_event_past_the_blank_separators():
    """The real model server separates SSE events with a blank line: the relay passes them ALL through (found live,
    12/12/2026: a blank line was read as the stream's end, so the engine got only the first event and retried)."""
    import httpx

    raw = b"".join(x + b"\n\n" for x in STREAM)
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        return httpx.Response(200, content=raw, headers={"content-type": "text/event-stream"})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    ep = Endpoint("https://m.invalid/v1", "bird-35b-fast", "k")
    r, clock = make(R.http_upstream(ep, client=client))
    body = json.dumps({"model": "bird-code", "stream": True, "messages": [{"role": "user", "content": "x"}]}).encode()
    out = b"".join(r.complete("Bearer " + tok(now=clock()), body).stream)
    events = [x for x in out.split(b"\n\n") if x.startswith(b"data: ")]
    assert len(events) == len(STREAM) and events[-1] == b"data: [DONE]"
    assert seen[0]["stream"] is True
    u = r.counters.usage("turn-0001")
    assert (u["prompt"], u["completion"]) == (7838, 75)


def test_relay_uses_chat_inference_credentials_and_keeps_them_on_provider():
    import httpx

    from birds.web.settings import Settings

    env = {"BIRD_BASE_URL": "https://a.endpoints.huggingface.cloud/v1", "BIRD_API_KEY": "shared",
           "BIRD_MODEL_35B_FAST_BASE_URL": "https://b.endpoints.huggingface.cloud/v1"}
    seen = []

    def serve(request):
        seen.append(request.headers.get("authorization"))
        return httpx.Response(200, json=answer())

    def send():
        cfg = R.config_from(env, KEY)
        assert cfg.upstream == Settings.from_env(env).model_endpoints["bird-35b-fast"]
        with httpx.Client(transport=httpx.MockTransport(serve)) as client:
            R.http_upstream(cfg.upstream, client=client)({"messages": []})

    send()
    env["BIRD_MODEL_35B_FAST_API_KEY"] = "dedicated"
    send()
    del env["BIRD_MODEL_35B_FAST_API_KEY"]
    for url in ("http://b.endpoints.huggingface.cloud", "https://b.endpoints.huggingface.cloud.example.org",
                "https://model.example.org", "https://b.endpoints.huggingface.cloud:8888"):
        env["BIRD_MODEL_35B_FAST_BASE_URL"] = url
        send()
    assert seen == ["Bearer shared", "Bearer dedicated", None, None, None, None]


@pytest.mark.parametrize(("lines", "code"), [
    (STREAM[:2], "upstream_incomplete"),  # interrupted after a tool call
    ([*STREAM[:2], sse({"choices": [{"delta": {"tool_calls": [
        {"index": 1, "function": {"name": "write_file", "arguments": '{"path":'}}]}}]}), STREAM[-1]], "upstream_incomplete"),
    ([sse({"choices": [{"delta": {"content": "La modification est"}}]}), *STREAM[-2:]], "upstream_incomplete"),
    ([sse({"choices": [{"delta": {"reasoning_content": "..."}}]}), STREAM[-1]], "upstream_incomplete"),
    ([STREAM[0], b"data: [DONE]"], "upstream_incomplete"),  # no answer
    ([STREAM[0], b'data: {"choices":['], "upstream_incomplete"),
    ([sse({"error": "private provider failure"}), b"data: [DONE]"], "upstream_error"),
    ([sse({"choices": [{"delta": {"tool_calls": 42}}]})], "upstream_incomplete"),
])
def test_broken_stream_is_not_acknowledged_and_never_replayed(lines, code):
    from birds.workshop.engine import classify

    logs = []
    up = FakeUpstream(lines=lines)
    r, clock = make(up, logs=logs)
    body = json.dumps({**json.loads(BODY), "stream": True}).encode()
    t = tok(now=clock())
    out = b"".join(r.complete("Bearer " + t, body).stream)
    err = json.loads(out.rsplit(b"data: ", 1)[1])["error"]
    assert err["code"] == code and classify(1, None, err["message"]) == "relay_down"
    assert b"[DONE]" not in out and "private provider" not in str((out, logs))
    rec = json.loads(logs[-1])
    assert rec["status"] == 502 and rec["refused"] == code and len(up.sent) == 1
    assert r.counters.usage("turn-0001")["requests"] == 1
    assert r._try_hold(R.verify(KEY, t, now=clock())) is not None


def test_finish_without_done_is_completed_once():
    logs = []
    r, clock = make(FakeUpstream(lines=STREAM[:-1]), logs=logs)
    body = json.dumps({**json.loads(BODY), "stream": True}).encode()
    out = b"".join(r.complete("Bearer " + tok(now=clock()), body).stream)
    assert out.count(b"[DONE]") == 1 and out.endswith(b"data: [DONE]\n\n")
    assert json.loads(logs[-1])["finish"] == "tool_calls"


def tool_delta(index, args, name=None, *, choice=0, finish=None):
    call = {"index": index, "function": {"arguments": args}}
    if name:
        call.update(id=f"call_{choice}_{index}", type="function")
        call["function"]["name"] = name
    return sse({"choices": [{"index": choice, "delta": {"tool_calls": [call]}, "finish_reason": finish}]})


@pytest.mark.parametrize(("argument", "finish"), [
    ('{"file_path":"private', "length"),
    ('{"file_path":"private', "tool_calls"),
    ('{"file_path":"private', "stop"),
    ('{"file_path":"private"}', "length"),
    ('{"file_path":"private"}', "content_filter"),
    ('{"value":NaN}', "tool_calls"),
    ("", "tool_calls"),
    ("[]", "tool_calls"),
    (None, "tool_calls"),
    ({"invalid": True}, "tool_calls"),
])
def test_incomplete_parallel_call_never_reaches_cli(argument, finish):
    logs = []
    lines = [*STREAM[:2], tool_delta(1, argument, "edit", finish=finish), *STREAM[-2:]]
    up = FakeUpstream(lines=lines)
    r, clock = make(up, logs=logs)
    body = json.dumps({**json.loads(BODY), "stream": True}).encode()
    result = r.complete("Bearer " + tok(now=clock()), body)
    data = b"".join(result.stream)
    assert b"upstream_incomplete" in data and b"[DONE]" not in data
    assert b"tool_calls" not in data and b"write_file" not in data
    assert "private" not in str((logs, data)) and len(up.sent) == 1
    assert json.loads(logs[-1])["status"] == 502
    assert r.counters.usage("turn-0001")["requests"] == 1


@pytest.mark.parametrize("reason", ["tool_calls", "stop"])
def test_interleaved_parallel_calls_preserve_fragments_and_usage(reason):
    logs = []
    lines = [
        tool_delta(0, '{"path":"', "read_file"), tool_delta(1, "", "write_file"),
        tool_delta(1, '{"content":"a'), tool_delta(0, 'été"}'), tool_delta(1, 'b"}', finish=reason),
        *STREAM[-2:],
    ]
    r, clock = make(FakeUpstream(lines=lines), logs=logs)
    body = json.dumps({**json.loads(BODY), "stream": True}).encode()
    output = list(r.complete("Bearer " + tok(now=clock()), body).stream)
    assert output[:5] == [line + b"\n\n" for line in lines[:5]]
    assert output[-1] == b"data: [DONE]\n\n"
    assert json.loads(logs[-1])["n_tool_calls"] == 2
    assert r.counters.usage("turn-0001")["completion"] == 75


@pytest.mark.parametrize("lines", [
    [STREAM[2]],
    [tool_delta(0, "{}", finish="tool_calls")],
    [tool_delta(0, "{}", "edit"), tool_delta(0, "{}", "edit", choice=1, finish="tool_calls")],
    [*STREAM[:3], tool_delta(1, "{}", "edit")],
    [tool_delta(0, "{}", "edit", finish="length"), STREAM[2]],
    [tool_delta(0, '{"x":', "edit"), tool_delta(0, "1}", choice=1, finish="tool_calls"), STREAM[2]],
])
def test_missing_or_unpaired_call_fails_closed(lines):
    r, clock = make(FakeUpstream(lines=[*lines, STREAM[-1]]))
    body = json.dumps({**json.loads(BODY), "stream": True}).encode()
    out = b"".join(r.complete("Bearer " + tok(now=clock()), body).stream)
    assert b"upstream_incomplete" in out and b"[DONE]" not in out and b"tool_calls" not in out


def test_tool_staging_is_bounded_and_does_not_limit_text(monkeypatch):
    monkeypatch.setattr(R, "MAX_TOOL_STREAM", 10)
    body = json.dumps({**json.loads(BODY), "stream": True}).encode()
    text = sse({"choices": [{"index": 0, "delta": {"content": "A" * 100}, "finish_reason": "stop"}]})
    for lines in (STREAM, [text, STREAM[-1]]):
        r, clock = make(FakeUpstream(lines=lines))
        out = b"".join(r.complete("Bearer " + tok(now=clock()), body).stream)
        if lines is STREAM:
            assert b"upstream_incomplete" in out and b"write_file" not in out
        else:
            assert text in out and b"[DONE]" in out


def test_text_before_tool_is_immediate_and_tool_wait_keeps_stream_alive(monkeypatch):
    monkeypatch.setattr(R, "KEEPALIVE_S", 0.02)
    text = sse({"choices": [{"delta": {"content": "Calcul…"}}]})
    held = threading.Event()

    def lines():
        yield text
        yield STREAM[1]
        held.wait(timeout=2)
        yield from STREAM[2:]

    r, clock = make(lambda _: R.Upstream(200, lines=lines()))
    body = json.dumps({**json.loads(BODY), "stream": True}).encode()
    stream = r.complete("Bearer " + tok(now=clock()), body).stream
    try:
        assert next(stream) == text + b"\n\n"
        assert next(stream) == b": keep-alive\n\n"
    finally:
        held.set()
    tail = b"".join(stream)
    assert tail.count(b"write_file") == 1 and tail.endswith(b"data: [DONE]\n\n")


@pytest.mark.parametrize("reason", ["stop", "length"])
def test_stream_preserves_text_finish_reason_before_usage_and_done(reason):
    logs = []
    lines = [STREAM[0], sse({"choices": [{"delta": {"content": "OK"}, "finish_reason": reason}]}), *STREAM[-2:]]
    r, clock = make(FakeUpstream(lines=lines), logs=logs)
    body = json.dumps({**json.loads(BODY), "stream": True}).encode()
    out = b"".join(r.complete("Bearer " + tok(now=clock()), body).stream)
    assert lines[1] in out and out.count(b"[DONE]") == 1
    assert json.loads(logs[-1])["finish"] == reason
    assert r.counters.usage("turn-0001")["completion"] == 75


@pytest.mark.parametrize("stream", [True, False])
@pytest.mark.parametrize("failure", ["private provider token", {"message": "private provider token"}])
def test_model_credentials_are_not_mistaken_for_a_machine_token(stream, failure):
    logs = []
    r, clock = make(FakeUpstream(status=401, body={"error": failure}), logs=logs)
    body = json.dumps({**json.loads(BODY), "stream": stream}).encode()
    rep = r.complete("Bearer " + tok(now=clock()), body)
    ans = json.loads(b"".join(rep.stream).split(b"data: ", 1)[1]) if stream else rep.body
    assert ans["error"]["code"] == "upstream_auth"
    assert "private provider" not in str((logs, ans))
    rec = json.loads(logs[-1])
    assert rec["status"] == 502 and rec["upstream_status"] == 401


@pytest.mark.parametrize("body", [b"{}", b'{"choices":[null]}', b'{"choices":['])
def test_whole_incomplete_answer_is_rejected(body):
    r, clock = make(lambda _: R.Upstream(200, body=body))
    rep = r.complete("Bearer " + tok(now=clock()), BODY)
    assert rep.status == 502 and rep.body["error"]["code"] == "upstream_incomplete"


@pytest.mark.parametrize(("args", "finish"), [('{"path":"private', "tool_calls"), ("{}", "length"),
                                             ("[]", "tool_calls"), ("{}", "content_filter")])
def test_whole_tool_batch_is_checked_before_any_call_is_returned(args, finish):
    body = answer(tool_calls=[{"function": {"name": "read_file", "arguments": "{}"}},
                              {"function": {"name": "write_file", "arguments": args}}])
    body["choices"][0]["finish_reason"] = finish
    up = FakeUpstream(body=body)
    r, clock = make(up)
    rep = r.complete("Bearer " + tok(now=clock()), BODY)
    assert rep.status == 502 and rep.body["error"]["code"] == "upstream_incomplete"
    assert len(up.sent) == 1 and "choices" not in rep.body and "private" not in str(rep.body)


def test_whole_read_failure_closes_the_connection():
    import httpx

    closed = []

    class Broken(httpx.SyncByteStream):
        def __iter__(self):
            yield b'{"choices":'
            raise httpx.ReadError("broken")

        def close(self):
            closed.append(True)

    ep = Endpoint("https://m.invalid/v1", "bird-35b-fast", "k")
    with httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200, stream=Broken()))) as client:
        r, clock = make(R.http_upstream(ep, client=client))
        rep = r.complete("Bearer " + tok(now=clock()), BODY)
    assert closed and rep.status == 502 and rep.body["error"]["code"] == "upstream_unreachable"


@pytest.fixture
def local_model():
    """An HTTP/1.1 provider. Each accepted TCP socket serves as many completions as the relay allows."""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    records = SimpleNamespace(connections=0, cookies=[], modes=[])

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        disable_nagle_algorithm = True

        def setup(self):
            super().setup()
            records.connections += 1

        def log_message(self, *_):
            pass

        def do_POST(self):  # noqa: N802
            assert self.path == "/v1/chat/completions"
            assert self.headers["authorization"] == "Bearer model-test-key"
            data = json.loads(self.rfile.read(int(self.headers["content-length"])))
            records.cookies.append(self.headers.get("cookie"))
            mode = records.modes.pop(0) if records.modes else "normal"
            if data.get("stream"):
                body = b"".join(line + b"\n\n" for line in (STREAM[:2] if mode == "broken" else STREAM))
            else:
                body = json.dumps(answer()).encode()
            self.send_response(307 if mode == "redirect" else 200)
            if mode == "redirect":
                self.send_header("Location", "/elsewhere")
            self.send_header("Set-Cookie", "provider=do-not-retain; Path=/")
            self.send_header("Content-Length", str(len(body) + int(mode == "broken")))
            self.end_headers()
            self.wfile.write(body)
            self.close_connection = mode == "broken"

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        records.endpoint = Endpoint(f"http://127.0.0.1:{server.server_port}/v1", "bird-35b-fast", "model-test-key")
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        thread.start()
        try:
            yield records
        finally:
            server.shutdown()
            thread.join(timeout=2)


def test_web_relay_reuses_one_connection_without_cookies_and_releases_it_at_shutdown(local_model, monkeypatch):
    cfg = R.Config(key=KEY, upstream=local_model.endpoint, read_timeout_s=6.5)
    gateway = R.Relay(cfg, R.Counters(None))
    monkeypatch.setattr(engine_relay_web, "build", lambda *a, **k: gateway)
    with app_with({"BIRD_ENGINE_MODES": "atelier"}) as c:
        assert c.get("/api/atelier/relay/healthz").json()["upstream"] and gateway.upstream._client is None
        for index in range(3):
            auth = "Bearer " + tok(turn=f"turn-000{index}", machine=R.machine_key(str(index)))
            response = c.post("/api/atelier/relay/v1/chat/completions", content=BODY, headers={"Authorization": auth})
            assert response.status_code == 200 and "set-cookie" not in response.headers
        client = gateway.upstream._client
        assert (client.timeout.read, client.timeout.connect, client.timeout.pool) == (6.5, 10.0, 10.0)
        assert not list(client.cookies.jar) and not client.is_closed
        assert local_model.connections == 1 and local_model.cookies == [None] * 3
    assert client.is_closed
    gateway.close()  # shutdown is idempotent


def test_relay_pool_survives_cut_stream_and_refuses_redirects_without_replay(local_model):
    local_model.modes.extend(["broken", "normal", "redirect", "normal"])
    gateway = R.Relay(R.Config(key=KEY, upstream=local_model.endpoint), R.Counters(None))
    try:
        auth = "Bearer " + tok()
        body = json.dumps({**json.loads(BODY), "stream": True}).encode()
        failed = b"".join(gateway.complete(auth, body).stream)
        assert b"upstream_incomplete" in failed and b"[DONE]" not in failed
        assert gateway.complete(auth, BODY).status == 200
        assert gateway.upstream({"stream": False}).status == 307
        stream = gateway.upstream({"stream": True})
        assert list(stream.lines)[-2:] == [b"data: [DONE]", b""]
        stream.close()
        assert local_model.connections == 2 and local_model.cookies == [None] * 4
    finally:
        gateway.close()


def test_http_upstream_never_sends_borrowed_client_cookies_or_closes_that_client():
    import httpx

    def serve(request):
        assert "cookie" not in request.headers
        return httpx.Response(200, json=answer())

    with httpx.Client(transport=httpx.MockTransport(serve), cookies={"test": "private"}) as client:
        send = R.http_upstream(Endpoint("https://m.invalid/v1", "bird-35b-fast"), client=client)
        assert send({}).status == 200
        send.close()
        assert not client.is_closed and client.cookies.get("test") == "private"
