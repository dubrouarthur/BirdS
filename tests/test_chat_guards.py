"""Guards of /api/chat (audit of the chat systems, P2/P3): the rate limiter counts a network, never resets everyone;
a client holds at most a few streams at once; a stream whose worker is stuck past its deadline ends with an error;
an internal error never sends its text (paths, operator hosts) to the page."""

from __future__ import annotations

import json
import threading
import time

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from birds.web.server import RateLimiter, create_app
from birds.web.settings import Settings


def test_the_limiter_survives_many_clients_and_keeps_a_saturated_one_refused():
    lim = RateLimiter(3, max_clients=5000)
    t = 1000.0
    assert all(lim.allow("203.0.113.9", t) for _ in range(3))
    assert not lim.allow("203.0.113.9", t)
    for i in range(5001):  # 5001 other addresses in the same minute
        lim.allow(f"10.{i // 65536}.{i // 256 % 256}.{i % 256}", t + 1)
    assert not lim.allow("203.0.113.9", t + 2)  # no global reset: still refused
    assert len(lim._hits) <= 5000
    assert lim.allow("203.0.113.9", t + 61)  # its own window passes


def test_the_limiter_counts_an_ipv6_64_as_one_client():
    lim = RateLimiter(2)
    assert lim.allow("2001:db8:1:2::1", 0.0) and lim.allow("2001:db8:1:2::abcd", 0.0)
    assert not lim.allow("2001:db8:1:2:ffff::7", 0.0)  # same /64, another address
    assert lim.allow("2001:db8:1:3::1", 0.0)  # another /64


def test_retry_delay_rounds_up_and_refusals_do_not_extend_the_window():
    lim = RateLimiter(2)
    assert [lim.admit("ip", t) for t in (0, 7, 7.3, 59.9, 60, 61)] == [0, 0, 53, 1, 0, 6]
    assert RateLimiter(0).admit("ip") == 0


def test_title_and_chat_have_independent_windows_and_retry_headers():
    with TestClient(create_app(Settings(rate_limit=1, demo_delay=0.0))) as client:
        title = {"question": "Bonjour", "subject": "Courriel"}
        chat = {"messages": [{"role": "user", "content": "Bonjour"}]}
        assert client.post("/api/title", json=title).status_code == 200
        assert client.post("/api/title", json=title).status_code == 429
        assert client.post("/api/chat", json=chat).status_code == 200
        denied = client.post("/api/chat", json=chat)
        assert denied.status_code == 429
        detail = denied.json()["detail"]
        assert detail["code"] == "rate_limited"
        assert 0 < detail["retry_after"] == int(denied.headers["retry-after"]) <= 60


class Slow:
    """A hosted model that blocks until released (« bloque ») or answers at once."""

    kind, model, tools = "completions", "fake-4b", []

    def __init__(self):
        self.gate = threading.Event()

    def run(self, request, ctx) -> None:
        text = request.messages[-1]["content"]
        if "bloque" in text:
            self.gate.wait(10)
        if "secret" in text:
            raise RuntimeError("connect to https://searx.internal.example:8443 failed (/srv/bird/app/search.py)")
        ctx.emit({"type": "answer", "content": "ok", "sources": [], "files": [], "draft_email": None})


def app_with(model, **kw):
    s = Settings(demo_delay=0.0, rate_limit=0, **kw)
    return create_app(s, server_backend=model)


def events(text: str) -> list[dict]:
    return [json.loads(line[6:]) for line in text.splitlines() if line.startswith("data: ")]


def test_a_client_holds_at_most_a_few_streams_at_once():
    model = Slow()
    app = app_with(model, chat_streams_per_client=2)
    out: list = []
    with TestClient(app) as c:
        def one():
            out.append(c.post("/api/chat", json={"messages": [{"role": "user", "content": "bloque"}]}))

        threads = [threading.Thread(target=one) for _ in range(2)]
        for th in threads:
            th.start()
        for _ in range(100):  # both streams started
            if app.state.chat_streams.held() >= 2:
                break
            time.sleep(0.02)
        r = c.post("/api/chat", json={"messages": [{"role": "user", "content": "bonjour"}]})
        assert r.status_code == 429
        assert r.json()["detail"]["code"] == "concurrency_limit" and int(r.headers["retry-after"]) >= 1
        model.gate.set()
        for th in threads:
            th.join(10)
        assert [x.status_code for x in out] == [200, 200]
        assert app.state.chat_streams.held() == 0  # released when the streams end
        assert c.post("/api/chat", json={"messages": [{"role": "user", "content": "bonjour"}]}).status_code == 200


def test_a_stream_stuck_past_its_deadline_ends_with_a_timeout():
    model = Slow()
    app = app_with(model, max_seconds=1, heartbeat_seconds=0.2, chat_overrun_seconds=0.5)
    with TestClient(app) as c:
        t0 = time.monotonic()
        r = c.post("/api/chat", json={"messages": [{"role": "user", "content": "bloque"}]})
        took = time.monotonic() - t0
    model.gate.set()
    ev = events(r.text)
    assert took < 5, took
    assert [e["type"] for e in ev][-2:] == ["error", "done"]
    assert ev[-2]["code"] == "timeout"


def test_an_internal_error_never_sends_its_text_to_the_page(caplog):
    app = app_with(Slow())
    with TestClient(app) as c:
        r = c.post("/api/chat", json={"messages": [{"role": "user", "content": "secret"}]})
    err = next(e for e in events(r.text) if e["type"] == "error")
    assert err["code"] == "internal"
    assert "searx.internal" not in r.text and "/srv/bird" not in r.text
    assert err["detail"].startswith("RuntimeError") and err.get("ref")
