"""A closed browser must not be needed to save a completed answer.

Exercise the ASGI request, encrypted workspace, account quota and replay journal
with in-memory stores. No server, credentials or model provider are used.
"""
from __future__ import annotations

import asyncio
import threading

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from birds.engine.store import KEEP_S, EngineStore, MemoryCalls
from birds.web import history_replay
from birds.web.workspace.crypto import Keyring
from birds.web.workspace.store import MemoryWorkspace
from tests.test_account_plan_quota import Plans
from tests.test_accounts import Model, make, sign_in

CID = "cClosed123"
PATH = "/api/workspace/convs/" + CID
QUESTION = "Crée un mini-site sur la Loire et joins la fiche PDF."
ANSWER = "Voici les châteaux et leur fiche de visite."
META = {"title": "Sortie de classe", "n": 2, "att": "doc", "created": 900, "pin": 946, "project": "pLoire"}
AID = "a123456789abc"
PROJECT = {"id": "cp_" + "1" * 32, "head": "b" * 40, "name": "Loire", "branch": "main"}
PAGE = {"v": 1, "kind": "code", "title": "Val de Loire", "lang": "fr",
        "code": {"lang": "html", "text": "<!doctype html><title>Loire</title><h1>Chambord</h1>"}}
PDF = {"name": "fiche.pdf", "mime": "application/pdf", "data": "JVBERi0xLjQKJSVFT0YK", "size": 15}


async def close_tab(app, peer, started, finish, after_close, proxy):
    """Wait for the real turn id and checkpoint, disconnect, then let the model finish."""
    request = peer.build_request("POST", "/api/chat", json={
        "messages": [{"role": "user", "content": QUESTION}], "sync_history": True, "history_id": CID,
    })
    scope = {"type": "http", "asgi": {"version": "3.0", "spec_version": "2.3"},
             "http_version": "1.1", "method": "POST", "scheme": "http", "path": "/api/chat",
             "raw_path": b"/api/chat", "query_string": b"", "headers": [(k.lower(), v) for k, v in request.headers.raw],
             "client": ("127.0.0.1", 9876), "server": ("testserver", 80)}
    queue = asyncio.Queue()
    queue.put_nowait({"type": "http.request", "body": request.content})
    opened = asyncio.get_running_loop().create_future()

    async def send(message):
        if message["type"] == "http.response.start":
            opened.set_result(message)

    invocation = asyncio.create_task(app(scope, queue.get, send))
    try:
        header = await asyncio.wait_for(opened, 5)
        assert header["status"] == 200
        tid = dict(header["headers"])[b"x-bird-turn"].decode()
        assert await asyncio.to_thread(started.wait, 3)
        conv = {"id": CID, "turns": [
            {"id": "u1", "role": "user", "content": QUESTION},
            {"id": "a1", "role": "assistant", "mode": "server", "status": "error",
             "error": {"code": "dropped"}, "resume": {"id": tid, "n": 0}, "steps": [], "files": []},
        ]}
        checkpoint = {"base_rev": 0, "updated": 1000, "meta": META, "conv": conv}
        saved = await asyncio.to_thread(peer.put, PATH, json=checkpoint)
        assert saved.status_code == 200
        rev = saved.json()["rev"]
        # A reverse proxy can keep draining the connection after tab close.
        if not proxy:
            queue.put_nowait({"type": "http.disconnect"})
        live = app.state.live_turns.get(tid)
        async with asyncio.timeout(5):
            while not live.saved or (not proxy and live.detached_at is None):
                await asyncio.sleep(0.01)
        assert bool(live.readers) == proxy and not invocation.done()
        after_close(peer, rev, tid)
        return tid, rev
    finally:
        finish.set()
        await asyncio.wait_for(invocation, 5)


def run_closed(monkeypatch, *, race=None, handoff=None, quota=False, stop=False, proxy=False):
    db, history, journal = Plans(), MemoryWorkspace(), MemoryCalls()
    started, finish = threading.Event(), threading.Event()
    calls, changes = [], []

    def model(self, request, ctx):
        calls.append(request.messages[-1]["content"])
        started.set()
        assert finish.wait(12)
        if handoff:
            ctx.emit({"type": handoff, "token": "pending-action", "tool": "example"})
        else:
            ctx.emit({"type": "canvas", "phase": "final", "kind": "code", "aid": AID, "doc": PAGE,
                      "project": PROJECT, "open": True})
            ctx.emit({"type": "answer", "content": ANSWER, "sources": [], "files": [PDF],
                      "canvas": {"aid": AID, "kind": "code", "version": 1}, "stop_reason": "answer"})
        ctx.emit({"type": "final", "pending": []})

    monkeypatch.setattr(Model, "run", model)
    monkeypatch.setattr(history_replay, "POLL", 0.02)
    monkeypatch.setattr(history_replay, "FLUSH", 0)
    monkeypatch.setattr(history_replay, "CLIENT_SAVE_GRACE", 0.04)

    def instance():
        app, _ = make(db, sync_mode="1", heartbeat_seconds=0.01)
        ring = Keyring([("k1", b"s" * 32)])
        app.state.workspace.store, app.state.workspace.ring = history, ring
        app.state.engine["store"] = EngineStore(journal, ring)
        return app

    producer = instance()

    def after_close(peer, rev, tid):
        if stop:
            assert peer.post("/api/chat/cancel", json={"turn": tid}).json() == {"stopped": True}
        if quota:
            producer.state.workspace.quotas.update(free=(500, 1), pro=(500, 1))
        if not race:
            return
        if race == "checkpoint":
            # A newer browser PUT won during the grace period. Even a dropped
            # answer with the same turn id must not be overwritten on a new base.
            original = history_replay.Replay.finish_history

            def advance(replay, live, cid):
                assert live.done and replay.pending_rev == rev
                conv = peer.get(PATH).json()["conv"]
                conv["turns"][-1]["resume"]["n"] = 2
                changes.append(peer.put(PATH, json={
                    "base_rev": rev, "updated": 1050, "meta": META, "conv": conv,
                }).status_code)
                return original(replay, live, cid)

            monkeypatch.setattr(history_replay.Replay, "finish_history", advance)
            return
        write = history.call

        # Another session acts between the producer's last read and its CAS.
        def intervene(op, uid, args):
            if op == "put" and not changes:
                history.call = write
                if race == "final":
                    conv = peer.get(PATH).json()["conv"]
                    conv["turns"][-1] = {"role": "assistant", "id": "a1", "status": "done",
                                         "answer": {"content": "Autre version"}}
                    other = peer.put(PATH, json={"base_rev": rev, "updated": 1050, "meta": META, "conv": conv})
                elif race == "delete":
                    other = peer.delete(PATH)
                else:
                    other = peer.post("/api/workspace/consent", json={"history": False})
                changes.append(other.status_code)
            return write(op, uid, args)

        history.call = intervene

    with TestClient(instance()) as peer:
        assert sign_in(peer).status_code == 200
        tid, rev = asyncio.run(close_tab(producer, peer, started, finish, after_close, proxy))
        cookies = peer.cookies
    assert calls == [QUESTION]
    assert [m for _, m, *_ in db.operations if m] == [1]
    assert changes == ([200] if race else [])
    assert ANSWER not in str(history.calls) and PDF["data"] not in str(history.calls)
    # Move only the journal clock. An authenticated fresh worker now has
    # neither stream registry nor technical copy to fall back to.
    clock = journal.clock
    journal.clock = lambda: clock() + KEEP_S + 1
    journal.call("purge", {})
    assert not journal.sessions and not journal.calls
    with TestClient(instance()) as reader:
        reader.cookies.update(cookies)
        assert reader.get("/api/chat/resume?turn=" + tid).status_code == 404
        if race == "opt_out":
            assert reader.get(PATH).status_code == 403
            assert reader.post("/api/workspace/consent", json={"history": True}).status_code == 200
        result = reader.get(PATH)
    assert calls == [QUESTION]
    return result, rev


@pytest.mark.parametrize("proxy", [False, True])
def test_closed_chat_survives_replay_purge(monkeypatch, proxy):
    response, rev = run_closed(monkeypatch, proxy=proxy)
    assert response.status_code == 200
    row = response.json()
    assert row["rev"] > rev and META.items() <= row["meta"].items()
    question, reply = row["conv"]["turns"]
    assert question["content"] == QUESTION
    assert reply["id"] == "a1" and reply["status"] == "done"
    assert not reply.get("resume") and not reply.get("error")
    assert reply["answer"]["content"] == ANSWER and reply["answer"]["canvas"]["aid"] == AID
    assert reply["canvasMade"]["aid"] == AID and reply["canvasMade"]["n"] == 1
    assert [f["data"] for f in reply["files"]] == [PDF["data"]]
    canvas = row["conv"]["canvas"]
    assert canvas["active"] == AID
    art = canvas["list"][AID]
    assert art["project"] == PROJECT and art["cur"] == 0
    version, = art["versions"]
    assert version["n"] == 1 and version["doc"] == PAGE


@pytest.mark.parametrize("proxy", [False, True])
@pytest.mark.parametrize("race", ["final", "delete", "opt_out", "checkpoint"])
def test_closed_chat_loses_race_to_account_change(monkeypatch, race, proxy):
    response, rev = run_closed(monkeypatch, race=race, proxy=proxy)
    if race == "delete":
        assert response.status_code == 404
    elif race == "final":
        assert response.json()["conv"]["turns"][-1]["answer"]["content"] == "Autre version"
    elif race == "checkpoint":
        assert response.json()["conv"]["turns"][-1]["resume"]["n"] == 2
        assert ANSWER not in response.text
    else:
        assert response.json()["rev"] == rev


def test_closed_chat_keeps_checkpoint_at_quota(monkeypatch):
    response, rev = run_closed(monkeypatch, quota=True)
    assert response.json()["rev"] == rev
    assert response.json()["conv"]["turns"][-1]["error"]["code"] == "dropped"


def test_closed_chat_respects_stop_before_late_answer(monkeypatch):
    response, rev = run_closed(monkeypatch, stop=True)
    assert response.json()["rev"] == rev
    assert ANSWER not in response.text


@pytest.mark.parametrize("handoff", ["confirm", "work_continue"])
def test_closed_chat_never_finalizes_handoff(monkeypatch, handoff):
    response, rev = run_closed(monkeypatch, handoff=handoff)
    assert response.json()["rev"] == rev
    assert "pending-action" not in response.text
