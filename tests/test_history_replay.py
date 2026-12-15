"""Replay a signed-in chat on another web instance after the original request has gone away."""
from __future__ import annotations

import asyncio
import json
import threading
from types import SimpleNamespace

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from birds.engine.store import EngineStore, MemoryCalls
from birds.web import history_replay, live_turns
from birds.web.workspace.crypto import Keyring
from birds.web.workspace.store import MemoryWorkspace
from tests.test_account_plan_quota import Plans
from tests.test_accounts import Model, events, make, sign_in

CID = "cRestart123"
PATH = "/api/workspace/convs/" + CID
QUESTION = "Synthèse du comité de septembre"
ANSWER = "Prévision confidentielle 42617"


@pytest.mark.parametrize(("stop", "spec"), [(False, "2.3"), (False, "2.4"), (True, "2.3")])
def test_disconnect_during_generation_and_remote_stop(monkeypatch, stop, spec):
    """Deliver a real ASGI disconnect while the model is waiting, rather than
    dropping a buffered response after the producer has already terminated.
    """
    db, history, raw = Plans(), MemoryWorkspace(), MemoryCalls()
    started, finish, cancelled = threading.Event(), threading.Event(), threading.Event()
    calls = []

    def answer(self, request, ctx):
        calls.append(request.messages[-1]["content"])
        ctx.emit({"type": "delta", "text": "Prévision"})
        started.set()
        while not finish.wait(0.01):
            if ctx.cancel.is_set():
                cancelled.set()
                return
        ctx.emit({"type": "answer", "content": ANSWER, "files": [], "sources": []})
        ctx.emit({"type": "final", "pending": []})

    monkeypatch.setattr(Model, "run", answer)
    monkeypatch.setattr(history_replay, "POLL", 0.02)

    def instance():
        app, _ = make(db, sync_mode="1", heartbeat_seconds=0.01)
        ring = Keyring([("k1", b"s" * 32)])
        app.state.workspace.store, app.state.workspace.ring = history, ring
        app.state.engine["store"] = EngineStore(raw, ring)
        return app

    async def close(first, peer):
        request = peer.build_request("POST", "/api/chat", json={
            "messages": [{"role": "user", "content": QUESTION}], "sync_history": True, "history_id": CID,
        })
        scope = {"type": "http", "asgi": {"version": "3.0", "spec_version": spec},
                 "http_version": "1.1", "method": "POST", "scheme": "http", "path": "/api/chat",
                 "raw_path": b"/api/chat", "query_string": b"", "headers": [(k.lower(), v) for k, v in request.headers.raw],
                 "client": ("127.0.0.1", 9876), "server": ("testserver", 80)}
        messages = asyncio.Queue()
        messages.put_nowait({"type": "http.request", "body": request.content, "more_body": False})
        opened = asyncio.Event()
        headers = {}

        async def send(message):
            if message["type"] == "http.response.start":
                assert message["status"] == 200
                headers.update(message["headers"])
                opened.set()
            elif spec == "2.4" and not messages.empty():
                raise OSError("reader closed")

        invocation = asyncio.create_task(first(scope, messages.get, send))
        try:
            await asyncio.wait_for(opened.wait(), 4)
            turn = headers[b"x-bird-turn"].decode()
            assert await asyncio.to_thread(started.wait, 2)
            conv = {"turns": [{"role": "user", "content": QUESTION},
                              {"role": "assistant", "mode": "server", "resume": {"id": turn}}]}
            saved = await asyncio.to_thread(peer.put, PATH, json={
                "base_rev": 0, "updated": 1000, "meta": {"n": 2}, "conv": conv,
            })
            assert saved.status_code == 200
            messages.put_nowait({"type": "http.disconnect"})
            live = first.state.live_turns.get(turn)
            for _ in range(150):
                if live.detached_at is not None and live.saved and raw.calls:
                    break
                await asyncio.sleep(0.02)
            # Advance only this registry's clock after the first shared write.
            # A 50 ms grace would race normal scheduling under load.
            assert live.detached_at is not None and live.saved and raw.calls
            now = live.detached_at + live_turns.GRACE_S + 1
            live.clock = lambda: now
            assert live.abandoned()
            await asyncio.sleep(0.08)  # let the producer perform multiple heartbeat checks
            assert not invocation.done() and not cancelled.is_set()
            url = "/api/chat/resume?turn=" + turn
            if stop:
                reply = await asyncio.to_thread(peer.post, "/api/chat/cancel", json={"turn": turn})
                assert reply.json() == {"stopped": True}
                assert await asyncio.to_thread(cancelled.wait, 2)
                assert (await asyncio.to_thread(peer.get, url)).status_code == 404
            else:
                reader = asyncio.create_task(asyncio.to_thread(peer.get, url))
                await asyncio.sleep(0.09)
                assert not reader.done()
                finish.set()
                result = await asyncio.wait_for(reader, 4)
                assert result.status_code == 200
                assert [e["type"] for e in events(result)].count("delta") == 1
                assert json.dumps(events(result), ensure_ascii=False).count(ANSWER) == 1
                assert events(result)[-1]["type"] == "done"
        finally:
            finish.set()
            await asyncio.wait_for(invocation, 4)

    with TestClient(instance()) as second:
        assert sign_in(second).status_code == 200
        asyncio.run(close(instance(), second))
    assert calls == [QUESTION]


@pytest.fixture
def recorded(monkeypatch, request):
    db, history, raw = Plans(), MemoryWorkspace(), MemoryCalls()
    calls = []

    def answer(self, request, ctx):
        calls.append(request.messages[-1]["content"])
        ctx.emit({"type": "answer", "content": ANSWER, "files": [], "sources": []})
        ctx.emit({"type": "final", "pending": []})

    monkeypatch.setattr(Model, "run", answer)

    def instance():
        app, _ = make(db, sync_mode="1")
        # Share only the databases and keys. No live registry, cache or HTTP session object is shared.
        ring = Keyring([("k1", b"s" * 32)])
        app.state.workspace.store, app.state.workspace.ring = history, ring
        app.state.engine["store"] = EngineStore(raw, ring)
        return TestClient(app)

    with instance() as second:
        with instance() as first:
            assert sign_in(first).status_code == 200
            second.cookies.update(first.cookies)
            conv = {"id": CID, "turns": [], "attachments": []}
            live = first.app.state.live_turns
            original = live.open

            def open_and_save(cancel):
                turn = original(cancel)
                # TestClient buffers SSE. Simulate the app's first PUT as soon as X-Bird-Turn is known,
                # before this very short model response can finish. No assistant answer is in this PUT.
                conv["turns"].extend([
                    {"role": "user", "id": "u1", "content": QUESTION},
                    {"role": "assistant", "id": "a1", "mode": "server", "status": "running",
                     "resume": {"id": turn.id, "n": 0}},
                ])
                saved = second.put(PATH, json={"base_rev": 0, "updated": 1000, "meta": {"n": 2}, "conv": conv})
                assert saved.status_code == 200
                return turn

            monkeypatch.setattr(live, "open", open_and_save)
            replay_request = getattr(request, "param", {"history_id": CID, "sync_history": True})
            response = first.post("/api/chat", json={
                "messages": [{"role": "user", "content": QUESTION}], "temporary": False,
                **replay_request,
            })
            assert response.status_code == 200
            tid = response.headers["x-bird-turn"]
            original_events = events(response)
            assert any(e.get("content") == ANSWER for e in original_events)
            assert original_events[-1] == {"type": "done"}
        assert second.app.state.live_turns.get(tid) is None
        assert ANSWER not in second.get(PATH).text
        # Retain this registry solely to repeat the deletion/consent checks
        # against a memory hit once cross-worker denial has been verified.
        second.app.state.original_registry = first.app.state.live_turns
        yield second, "/api/chat/resume?turn=" + tid, original_events, raw
    assert calls == [QUESTION]
    assert [m for _, m, *_ in db.operations if m] == [1]


def test_replay_after_restart_uses_the_same_events_and_cursor(recorded):
    client, url, original, raw = recorded
    for after in (0, 1, len(original) - 1, len(original)):
        replay = client.get(f"{url}&after={after}")
        assert replay.status_code == 200
        assert replay.headers["content-type"].startswith("text/event-stream")
        assert replay.headers["x-bird-replay"] == "account"
        assert "no-store" in replay.headers["cache-control"]
        assert events(replay) == original[after:]
    assert client.get(f"{url}&after={len(original) + 1}").status_code == 404
    assert raw.sessions and raw.calls
    assert all(row["key_id"] == "k1" for row in (*raw.sessions.values(), *raw.calls.values()))
    assert ANSWER not in str((raw.sessions, raw.calls, raw.files))


@pytest.mark.parametrize("recorded", [{}, {"history_id": CID, "sync_history": False}], indirect=True)
def test_legacy_or_disabled_replay_never_stores_the_stream(recorded):
    client, url, _, raw = recorded
    assert not raw.sessions and not raw.calls
    assert client.get(url).status_code == 404


def test_expiry_is_checked_before_database_purge(recorded, monkeypatch):
    client, url, _, raw = recorded
    receipt, = raw.sessions.values()
    # Age only the replay clock, keeping the session cookie valid and the sealed rows in the store.
    monkeypatch.setattr(history_replay, "time", SimpleNamespace(time=lambda: receipt["exp"] + 1))
    assert client.get(PATH).status_code == 200
    assert client.get(url).status_code == 404
    assert raw.calls


@pytest.mark.parametrize("reason", ["other_account", "deleted", "history_off", "superseded"])
def test_replay_requires_the_same_user_and_a_saved_chat_with_history_still_on(recorded, reason):
    client, url, _, _ = recorded
    if reason == "other_account":
        client.cookies.clear()
        assert sign_in(client, "other@example.org").status_code == 200
    elif reason == "deleted":
        assert client.delete(PATH).status_code == 200
    elif reason == "superseded":
        saved = client.get(PATH).json()
        saved["conv"]["turns"].append({"role": "user", "id": "u2", "content": "Autre question"})
        update = {"base_rev": saved["rev"], "updated": 2000, "meta": {"n": 3}, "conv": saved["conv"]}
        assert client.put(PATH, json=update).status_code == 200
    else:
        assert client.post("/api/workspace/consent", json={"history": False}).status_code == 200
    replay = client.get(url)
    assert replay.status_code == 404 and replay.json()["detail"]["code"] == "turn_gone"
    assert ANSWER not in replay.text
    tid = url.split("=")[-1]
    original = client.app.state.original_registry.get(tid)
    assert original.history_id == CID
    client.app.state.live_turns.turns[tid] = original
    same = client.get(url)
    assert same.status_code == 404 and ANSWER not in same.text


@pytest.fixture
def late_history(monkeypatch):
    seen = []
    attached = history_replay.Replay.attached

    def delayed(self, cid):
        seen.append(cid)
        if len(seen) == 1:
            return None  # the previous assistant message is still the latest
        return attached(self, cid)

    monkeypatch.setattr(history_replay.Replay, "attached", delayed)
    return seen


def test_last_batch_waits_for_the_first_account_save(late_history, recorded):
    client, url, original, _ = recorded
    assert len(late_history) == 2
    assert events(client.get(url)) == original
