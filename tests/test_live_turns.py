"""Answers that pick up after a dropped connection (birds/web/live_turns.py, docs/RESUME.md): the turn runs on the
server whatever happens to its response, its frames are kept a short time, a page reads on from the frame it had."""

from __future__ import annotations

import asyncio
import json
import threading

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient

from birds.web import live_turns as L
from birds.web.server import create_app
from birds.web.settings import Settings

SECRET = b"test-signing-secret"


def make_client(**kw) -> TestClient:
    base = {"demo_delay": 0.0, "signing_secret": SECRET, "signing": "configured", "rate_limit": 0}
    return TestClient(create_app(Settings(**{**base, **kw})))


def frames(text: str) -> list[dict]:
    return [json.loads(f[6:]) for f in text.split("\n\n") if f.startswith("data: ")]


def ask(client, text="Bonjour", **extra):
    body = {"messages": [{"role": "user", "content": text}], "lang": "fr", **extra}
    return client.post("/api/chat", json=body)


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def run(coro):
    return asyncio.run(coro)


async def take(turn: L.LiveTurn, after: int, n: int, heartbeat: float = 0.05) -> list[str]:
    out = []
    async for f in turn.follow(after, heartbeat):
        out.append(f)
        if len(out) >= n:
            break
    return out


# ---------------------------------------------------------------- the registry, alone


def test_a_turn_replays_from_any_frame_and_reads_on_as_frames_come():
    async def go():
        turn = L.LiveTurns().open(threading.Event())
        for i in range(3):
            turn.add(f"data: {i}\n\n")
        assert await take(turn, 1, 2) == ["data: 1\n\n", "data: 2\n\n"]

        async def later():
            await asyncio.sleep(0.01)
            turn.add("data: 3\n\n")
            turn.finish()

        task = asyncio.create_task(later())
        got = [f async for f in turn.follow(3, 5.0)]
        await task
        assert got == ["data: 3\n\n"]
        assert [f async for f in turn.follow(4, 5.0)] == []  # ended: nothing more, no wait
        with pytest.raises(L.Gone):
            await take(turn, 9, 1)

    run(go())


def test_a_silent_turn_sends_a_heartbeat_comment():
    async def go():
        turn = L.LiveTurns().open(threading.Event())
        assert await take(turn, 0, 1, heartbeat=0.01) == [": keep-alive\n\n"]

    run(go())


def test_nobody_reading_for_the_grace_time_is_an_abandoned_turn():
    clock = Clock()

    async def go():
        turn = L.LiveTurns(clock).open(threading.Event())
        assert not turn.abandoned()
        clock.now += L.GRACE_S + 1
        assert turn.abandoned(), "the page never came"
        gen = turn.follow(0, 5.0)
        turn.add("data: x\n\n")
        assert await gen.__anext__() == "data: x\n\n"
        clock.now += L.GRACE_S * 3
        assert not turn.abandoned(), "a reader is there"
        await gen.aclose()
        assert not turn.abandoned(), "just left: the grace time starts now"
        clock.now += L.GRACE_S + 1
        assert turn.abandoned()
        turn.finish()
        assert not turn.abandoned(), "an ended turn is not abandoned"

    run(go())


def test_ended_turns_go_after_keep_s_and_the_registry_is_bounded():
    clock = Clock()

    async def go():
        reg = L.LiveTurns(clock)
        first = reg.open(threading.Event())
        first.finish()
        assert reg.get(first.id) is first
        clock.now += L.KEEP_S + 1
        assert reg.get(first.id) is None, "dropped after KEEP_S"
        running = [reg.open(threading.Event()) for _ in range(L.MAX_TURNS)]
        assert reg.open(threading.Event()) is None, "full of running turns: no resume for this one"
        running[5].finish()
        assert reg.open(threading.Event()) is not None, "an ended one makes room"
        assert reg.get(running[5].id) is None
        assert reg.get("short") is None and reg.get(None) is None

    run(go())


def test_frames_every_reader_has_are_let_go_past_the_byte_cap(monkeypatch):
    monkeypatch.setattr(L, "MAX_TURN_BYTES", 100)

    async def go():
        turn = L.LiveTurns().open(threading.Event())
        gen = turn.follow(0, 5.0)
        turn.add("data: " + "a" * 60 + "\n\n")
        assert (await gen.__anext__()).startswith("data: a")
        turn.add("data: " + "b" * 60 + "\n\n")  # the reader is past the first frame: it can go
        assert turn.base == 1 and turn.total == 2
        with pytest.raises(L.Gone):
            await take(turn, 0, 1)
        assert (await gen.__anext__()).startswith("data: b")
        await gen.aclose()

    run(go())


def test_cancel_stops_a_running_turn_only():
    reg = L.LiveTurns()
    stop = threading.Event()
    turn = reg.open(stop)
    assert reg.cancel(turn.id) and stop.is_set()
    assert not reg.cancel("x" * L.TURN_ID_CHARS)
    turn.done = True
    assert not reg.cancel(turn.id)


# ---------------------------------------------------------------- the routes


def test_a_turn_says_its_id_and_is_read_again_whole_or_from_a_frame():
    with make_client() as client:
        r = ask(client)
        assert r.status_code == 200
        tid = r.headers["x-bird-turn"]
        assert len(tid) == L.TURN_ID_CHARS
        first = frames(r.text)
        assert first[-1] == {"type": "done"} and len(first) > 3
        again = client.get(f"/api/chat/resume?turn={tid}&after=0")
        assert again.status_code == 200 and again.headers["content-type"].startswith("text/event-stream")
        assert frames(again.text) == first, "the same frames, in the same order"
        tail = client.get(f"/api/chat/resume?turn={tid}&after={len(first) - 2}")
        assert frames(tail.text) == first[-2:]
        assert client.get(f"/api/chat/resume?turn={tid}&after={len(first)}").status_code == 200  # nothing more
        gone = client.get(f"/api/chat/resume?turn={tid}&after={len(first) + 1}")
        assert gone.status_code == 404 and gone.json()["detail"]["code"] == "turn_gone"
        unknown = client.get("/api/chat/resume?turn=AAAAAAAAAAAAAAAAAAAAAA&after=0")
        assert unknown.status_code == 404


def test_a_temporary_chat_is_never_kept():
    with make_client() as client:
        for extra in ({"temporary": True}, {"temp": True}):
            r = ask(client, **extra)
            assert r.status_code == 200 and "x-bird-turn" not in r.headers
            assert frames(r.text)[-1] == {"type": "done"}
        assert not client.app.state.live_turns.turns


def test_stop_on_the_server_and_the_routes_checks():
    with make_client(demo_delay=1.0) as client:
        app = client.app
        with client.stream("POST", "/api/chat", json={"messages": [{"role": "user", "content": "Bonjour"}]}) as r:
            tid = r.headers["x-bird-turn"]
            assert client.post("/api/chat/cancel", json={"turn": tid}).json() == {"stopped": True}
            body = "".join(r.iter_text())
        assert frames(body)[-1] == {"type": "done"}, "a stopped turn still ends its stream"
        assert app.state.live_turns.get(tid).done
        assert client.post("/api/chat/cancel", json={"turn": tid}).json() == {"stopped": False}
        assert client.post("/api/chat/cancel", json={"turn": "../etc"}).status_code == 422
        cross = client.get(f"/api/chat/resume?turn={tid}&after=0", headers={"Origin": "https://evil.example"})
        assert cross.status_code == 403, "same origin only, like every route of the page"


def test_signed_in_answer_is_bound_to_owner_without_project_or_receipt():
    from birds.web import accounts

    with make_client() as client:
        user = accounts.Member("4f10bc79-047c-405c-a333-f6a407132213", "test@example.org")
        other = accounts.Member("12345678-1234-1234-1234-123456789abc", "second@example.org")
        live = client.app.state.live_turns.open(threading.Event())
        live.account = "user:" + user.id
        live.add('data: {"type":"answer","content":"synthetic"}\n\n')
        url = "/api/chat/resume?turn=" + live.id
        for member in (None, other):
            client.app.state.account_of = lambda _, member=member: member
            assert client.get(url).status_code == 404
            assert not client.post("/api/chat/cancel", json={"turn": live.id}).json()["stopped"]
            assert not live.cancel.is_set()
        client.app.state.account_of = lambda _: user
        assert client.post("/api/chat/cancel", json={"turn": live.id}).json()["stopped"]
        live.finish()
        assert "synthetic" in client.get(url).text
