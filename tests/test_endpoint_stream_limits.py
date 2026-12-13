"""A transport can keep the connection alive without ever sending a model token."""

import threading
from types import SimpleNamespace

import httpx
import pytest

from birds.harness import llm

PING = b": keepalive\n\n"
TOKEN = b'data: {"choices":[{"text":"message"}]}\n\n'
END = b"data: [DONE]\n\n"


@pytest.fixture
def stream(monkeypatch):
    state = SimpleNamespace(now=0, events=[], calls=[], reads=0, closed=False, stop=threading.Event())
    monkeypatch.setattr(llm, "time", SimpleNamespace(monotonic=lambda: state.now))

    class Events(httpx.SyncByteStream):
        def __iter__(self):
            for when, chunk in state.events:
                state.now = when
                state.reads += 1
                if when == "stop":
                    state.stop.set()
                    state.now = 1
                yield chunk

        def close(self):
            state.closed = True

    def serve(request):
        state.calls.append(request.url.path)
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, stream=Events())

    state.client = llm.CompletionsClient("https://endpoint.invalid/v1", "bird", timeout=2,
                                         transport=httpx.MockTransport(serve))
    try:
        yield state
    finally:
        state.client.http.close()


@pytest.mark.parametrize("event", [PING, b"\n", b"data: {}\n\n", TOKEN])
def test_stream_cannot_extend_the_callers_deadline(stream, event):
    stream.events = [(1, PING), (2, PING), (3, event), (4, TOKEN), (5, END)]
    received = []
    with pytest.raises(llm.EndpointError) as error:
        stream.client.generate("site", 500, llm.STOP, deadline=3, on_token=received.append)
    assert error.value.kind == "timeout"
    assert stream.closed and stream.reads == 3 and not received
    assert stream.calls == ["/v1/completions"]


def test_cancel_is_seen_before_the_first_model_event(stream):
    stream.events = [("stop", PING), (2, PING), (3, TOKEN), (4, END)]
    with pytest.raises(llm.Cancelled):
        stream.client.chat([{"role": "user", "content": "site"}], 500, cancel=stream.stop)
    assert stream.calls == ["/v1/chat/completions"]
    assert stream.closed and stream.reads == 1


@pytest.mark.parametrize("deadline", [6, None])
def test_active_stream_can_outlast_the_idle_timeout(stream, deadline):
    stream.events = [(1, PING), (2, TOKEN), (3, PING), (4, TOKEN), (5, END)]
    out = stream.client.generate("site", 500, llm.STOP, deadline=deadline)
    assert out["text"] == "messagemessage" and stream.closed and stream.reads == 5
