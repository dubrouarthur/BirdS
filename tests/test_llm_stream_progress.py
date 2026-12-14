"""Model progress timeouts against a synthetic clock and HTTP stream, with no sleeping."""

import json
from types import SimpleNamespace

import httpx
import pytest

from birds.harness import chatroute, llm

PING = b": keepalive\n\n"
DONE = b"data: [DONE]\n\n"


def event(**obj):
    return b"data: " + json.dumps(obj).encode() + b"\n\n"


def delta(**fields):
    return event(choices=[{"delta": fields}])


@pytest.fixture
def stream(monkeypatch):
    s = SimpleNamespace(now=0, events=[], calls=0, closed=False, reads=0)
    monkeypatch.setattr(llm, "time", SimpleNamespace(monotonic=lambda: s.now))

    class Events(httpx.SyncByteStream):
        def __iter__(self):
            for wait, chunk in s.events:
                s.now += wait
                s.reads += 1
                yield chunk

        def close(self):
            s.closed = True

    def serve(request):
        s.calls += 1
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, stream=Events())

    s.client = llm.CompletionsClient("https://test.invalid/v1", "test", timeout=180,
                                     transport=httpx.MockTransport(serve), sleep=lambda _: pytest.fail("retry"))
    s.client.STREAM_PROGRESS_TIMEOUT = 60
    with s.client.http:
        yield s


@pytest.mark.parametrize("heartbeat", [PING, b"\n", b"data: invalid\n\n", delta(content=""),
                                       event(usage={"completion_tokens": 1})])
def test_empty_frames_after_output_time_out_without_replaying(stream, heartbeat):
    first = event(choices=[{"text": "Bonjour"}], usage={"completion_tokens": 1})
    stream.events = [(1, first), (30, heartbeat), (31, heartbeat), (1, DONE)]
    with pytest.raises(llm.EndpointError) as err:
        stream.client.generate("site", 500, llm.STOP)
    assert err.value.kind == "timeout"
    assert stream.closed and stream.calls == 1 and stream.reads == 3


def test_first_token_has_full_prefill_window_but_pings_cannot_extend_it_forever(stream):
    stream.events = [(90, delta(role="assistant")), (80, PING), (11, PING), (1, DONE)]
    with pytest.raises(llm.EndpointError) as err:
        stream.client.generate("site", 500, llm.STOP)
    assert err.value.kind == "timeout"
    assert stream.closed and stream.reads == 3


@pytest.mark.parametrize("field", ["reasoning", "reasoning_content", "content"])
def test_slow_prefill_and_steady_trickle_including_held_content(stream, field):
    stream.events = [(80, PING), (80, delta(role="assistant")), (10, delta(**{field: "a"})),
                     (45, PING), (10, delta(**{field: "b"})), (40, PING), (1, DONE)]
    out = stream.client.generate("site", 500, llm.STOP, _convert=lambda: chatroute.ChatDeltas(True))
    assert "ab" in out["text"] and stream.calls == 1


def test_buffered_tool_arguments_count_before_any_text_reaches_the_chat(stream):
    stream.events = [(1, delta(tool_calls=[{"function": {"name": "project_write"}}])),
                     (50, delta(tool_calls=[{"function": {"arguments": '{"path":'}}])),
                     (35, PING), (15, delta(tool_calls=[{"function": {"arguments": '"index.html"}'}}])),
                     (45, PING), (1, DONE)]
    out = stream.client.generate("site", 500, llm.STOP, _convert=lambda: chatroute.ChatDeltas(True))
    assert "index.html" in out["text"] and out["text"].count("project_write") == 1


def test_open_tool_stall_never_flushes_or_replays_the_call(stream):
    stream.events = [(1, delta(tool_calls=[{"function": {"name": "write", "arguments": '{"a":'}}])),
                     (31, PING), (30, PING), (1, DONE)]
    tokens = []
    with pytest.raises(llm.EndpointError) as err:
        stream.client.generate("site", 500, llm.STOP, on_token=tokens.append,
                               _convert=lambda: chatroute.ChatDeltas(False))
    assert err.value.kind == "timeout" and not tokens
    assert stream.closed and stream.calls == 1 and stream.reads == 3


def test_slow_consumer_and_stalled_closure_preserve_completed_answer(stream):
    def slow_consumer(_):
        stream.now += 120

    stream.events = [(1, delta(content="Bonjour")), (15, PING),
                     (10, event(choices=[{"finish_reason": "stop"}])), (70, PING), (1, DONE)]
    out = stream.client.generate("site", 500, [], on_token=slow_consumer)
    assert out["text"] == "Bonjour" and out["finish_reason"] == "stop"
    assert stream.closed and stream.reads == 4 and stream.calls == 1
