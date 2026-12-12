"""HTTP contracts of the demo app, including the first SSE event while the worker is still running."""

import asyncio
import json
import threading

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi import Request, Response
from fastapi.testclient import TestClient

from birds.web import assets
from birds.web.server import create_app
from birds.web.settings import Settings


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("BIRD_CANONICAL_HOST", "bird.example")
    monkeypatch.setenv("BIRD_REDIRECT_HOSTS", "old.example")
    app = create_app(Settings(demo_delay=0, rate_limit=0))

    # Route headers, session refreshes and an API request id must survive the full middleware stack.
    @app.get("/api/header-probe")
    @app.options("/api/v1/header-probe")
    async def probe(request: Request):
        request.state.bird_cookies = ["session=new; Path=/; HttpOnly", "old=; Max-Age=0; Path=/"]
        request.state.api_rid = "probe-42"
        response = Response(b"probe", status_code=201, headers={
            "Access-Control-Allow-Origin": "https://other.example",
            "Access-Control-Expose-Headers": "X-Request-Id",
            "X-Bird-Version": "route-version",
        })
        response.set_cookie("one", "1")
        response.set_cookie("two", "2")
        response.headers.append("link", "</one>; rel=preload")
        response.headers.append("link", "</two>; rel=preload")
        return response

    with TestClient(app) as http:
        yield http


def test_response_cookies_and_repeated_headers_are_not_combined(client):
    response = client.get("/api/header-probe")
    assert response.status_code == 201 and response.content == b"probe"
    cookies = response.headers.get_list("set-cookie")
    assert [value.split(";", 1)[0] for value in cookies] == ["one=1", "two=2", "session=new", "old="]
    assert "HttpOnly" in cookies[2] and "Max-Age=0" in cookies[3]
    assert response.headers["x-bird-version"] == "route-version"
    assert response.headers["cache-control"] == "no-store"
    assert response.headers.get_list("link") == ["</one>; rel=preload", "</two>; rel=preload"]


def test_api_v1_removes_every_cookie_and_access_control_header(client):
    response = client.options("/api/v1/header-probe")
    assert response.status_code == 201 and response.content == b"probe"
    assert "set-cookie" not in response.headers
    assert not any(name.startswith("access-control-") for name in response.headers)
    assert response.headers["x-request-id"] == "probe-42"
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers.get_list("link") == ["</one>; rel=preload", "</two>; rel=preload"]


def test_static_headers_and_preview_frame_exceptions(client):
    version = assets.version()
    for path, cache in [("/", "no-cache"), ("/manifest.webmanifest", "no-cache"),
                        ("/static/green.js", assets.REVALIDATE),
                        (f"/static/v/{version}/green.js", assets.IMMUTABLE)]:
        response = client.get(path)
        assert response.status_code == 200
        assert response.headers["cache-control"] == cache
        assert response.headers["x-frame-options"] == "DENY"
        assert response.headers["x-content-type-options"] == "nosniff"
        assert "content-security-policy" in response.headers
    frame = {"Sec-Fetch-Dest": "iframe"}
    assert client.get("/api/health", headers=frame).status_code == 403
    allowed = client.get("/canvas/frame", headers=frame)
    assert allowed.status_code == 200 and allowed.headers["x-frame-options"] == "SAMEORIGIN"
    assert allowed.headers["x-dns-prefetch-control"] == "off"


def test_canonical_redirect_preserves_method_path_and_query(client):
    response = client.post("http://old.example:8080/api/chat?x=1&x=a%2Fb", follow_redirects=False)
    assert response.status_code == 308
    assert response.headers["location"] == "https://bird.example/api/chat?x=1&x=a%2Fb"


@pytest.mark.parametrize("disconnect", [False, True])
def test_chat_sends_a_real_event_before_worker_exit_and_handles_disconnect(disconnect):
    release, cancelled, finished = threading.Event(), threading.Event(), threading.Event()

    class PausedDemo:
        kind, model, tools = "demo", "paused", []

        def run(self, request, ctx):
            try:
                ctx.emit({"type": "answer", "content": "first", "sources": [], "files": [], "draft_email": None})
                if disconnect:
                    if ctx.cancel.wait(6):
                        cancelled.set()
                else:
                    release.wait(6)
            finally:
                finished.set()

    app = create_app(Settings(demo_delay=0, rate_limit=0), demo=PausedDemo())

    async def chat():
        # TestClient and httpx.ASGITransport buffer the body. Observe HTTP frames at the ASGI boundary instead.
        body = json.dumps({"mode": "demo", "temporary": True, "messages": [{"role": "user", "content": "x"}]}).encode()
        scope = {"type": "http", "asgi": {"version": "3.0", "spec_version": "2.3"}, "http_version": "1.1",
                 "method": "POST", "scheme": "http", "path": "/api/chat", "raw_path": b"/api/chat",
                 "query_string": b"", "root_path": "", "client": ("127.0.0.1", 1000), "server": ("testserver", 80),
                 "headers": [(b"host", b"testserver"), (b"content-type", b"application/json"),
                             (b"content-length", str(len(body)).encode()), (b"accept-encoding", b"gzip")]}
        sent = False
        gone, first = asyncio.Event(), asyncio.Event()
        frames = []
        data = bytearray()

        async def receive():
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": body, "more_body": False}
            await gone.wait()
            return {"type": "http.disconnect"}

        async def send(frame):
            frames.append(frame)
            if frame["type"] == "http.response.body":
                data.extend(frame.get("body", b""))
                if b"first" in data and data.endswith(b"\n\n"):
                    first.set()

        serving = asyncio.create_task(app(scope, receive, send))
        try:
            await asyncio.wait_for(first.wait(), 3)
            assert not finished.is_set() and not serving.done()
            start = frames[0]
            assert start["type"] == "http.response.start" and start["status"] == 200
            headers = dict(start["headers"])
            assert headers[b"content-type"].startswith(b"text/event-stream")
            assert headers[b"x-accel-buffering"] == b"no" and b"no-store" in headers[b"cache-control"]
            assert headers[b"x-bird-version"] and b"content-encoding" not in headers
            assert data.startswith(b": bird\n\n") and b"done" not in data
            if disconnect:
                gone.set()
            else:
                release.set()
            await asyncio.wait_for(serving, 3)
            assert await asyncio.to_thread(finished.wait, 1)
            if disconnect:
                assert cancelled.is_set()
            else:
                events = [json.loads(f[6:]) for f in data.split(b"\n\n") if f.startswith(b"data: ")]
                assert events[-1] == {"type": "done"}
                assert not frames[-1].get("more_body")
        finally:
            release.set()
            gone.set()
            if not serving.done():
                serving.cancel()
            await asyncio.gather(serving, return_exceptions=True)

    asyncio.run(chat())
