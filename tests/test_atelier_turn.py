"""Chat → private VM → real stream mapper → Bird. No cloud credentials."""
import json
import threading
import time
from contextlib import nullcontext
from types import SimpleNamespace as Obj

import pytest

from birds.engine import session
from birds.engine.store import EngineStore, MemoryCalls
from birds.web import atelier_turn as turn
from birds.web.workspace.crypto import Keyring
from birds.workshop import engine, relay
from birds.workshop.workspace import WorkspaceError

SECRET = b"a" * 32
OWNER = "user:12345678-1234-1234-1234-123456789abc"


@pytest.fixture
def scenario(monkeypatch):
    record = {}
    db = EngineStore(MemoryCalls(), Keyring([("k1", SECRET)]))
    gw = relay.Relay(relay.Config(key=relay.relay_key(SECRET)), relay.Counters(None), upstream=lambda: None)
    manager = Obj(runner_env={}, heartbeat=lambda *_: nullcontext())
    machine = Obj(machine="https://test.invalid")
    output = [json.dumps({"type": "result", "subtype": "success", "result": "Terminé."})]
    def read(*a, **kw):
        return {"text": output.pop(), "status": "done", "exit_code": 0}
    ws = Obj(target=lambda: machine, start=lambda *a, **kw: {"id": "test1"}, read=read,
             harvest=lambda *_: None, _calling=nullcontext, _client=None, session="test", stop=lambda *_: None)
    monkeypatch.setattr(turn, "Workspace", lambda *a, **kw: ws)
    monkeypatch.setattr(turn.workshop, "build", lambda *_: manager)
    monkeypatch.setattr(engine, "available", lambda *_: {"verified": True})
    monkeypatch.setattr(engine, "served_context", lambda *_: 32768)
    monkeypatch.setattr(turn.runner, "health", lambda *_: dict(ready=True, network="isolated",
                                                               sessions="separated", bird_relay=2, background={"max_s": 7200}))
    monkeypatch.setattr(turn.runner, "put_file", lambda t, sid, name, data, **kw: record.update(json.loads(data)))
    args = dict(settings=Obj(signing_secret=SECRET), owner=OWNER, projects=Obj(owner=lambda _: OWNER),
                state=Obj(engine_relay=lambda: gw, engine={"store": db}), agent=Obj(_allowed=lambda: set()),
                token="project1", request=Obj(), lang="fr", prompt="Ajoute une page",
                history=[{"role": "user", "content": "Mon projet"}],
                ctx=Obj(seconds_left=lambda: 240, deadline=time.monotonic()+240, cancel=threading.Event(),
                        emit=lambda ev: None))
    return args, record, db, ws


def test_private_turn(scenario):
    args, record, db, _ = scenario
    run, _ = turn.drive(**args)
    assert run.answer == "Terminé."
    assert "bird-code-project" in record["skills"]
    assert "Mon projet" in record["prompt"] and record["max_wall"] == "200s"
    assert record["relay"] == "https://www.askbird.io/api/atelier/relay/v1"
    key = record["settings"]["mcpServers"]["bird"]["headers"]["Authorization"].split()[-1]
    with pytest.raises(session.TokenError, match="revoked"):
        session.authenticate(db, session.token_key(SECRET), key)


def test_wrong_owner_and_open_network_never_launch(scenario, monkeypatch):
    args, record, *_ = scenario
    assert turn.drive(**{**args, "owner": "anon:test"}) is None
    assert turn.drive(**{**args, "owner": OWNER[:-1]+"d"}) is None
    monkeypatch.setattr(turn.runner, "health", lambda *_: dict(ready=True, network="open", sessions="separated"))
    assert turn.drive(**args) is None
    assert not record


def test_no_replay_after_uncertain_start(scenario):
    args, record, db, ws = scenario
    def fail(*a, **kw):
        raise WorkspaceError("down")
    ws.start = fail
    run, changes = turn.drive(**args)
    assert not changes and record and run.answer == engine.failure("unavailable")


def test_terminal_output_spans_pages(scenario):
    args, _, _, ws = scenario
    line = json.dumps({"type": "result", "subtype": "success", "result": "OK"})
    def read(*a, offset, **kw):
        end = min(offset+13, len(line))
        return dict(text=line[offset:end], status="done", next=end, size=len(line), exit_code=0)
    ws.read = read
    run, _ = turn.drive(**args)
    assert run.answer == "OK"


def test_failed_harvest_overrides_success(scenario):
    args, _, _, ws = scenario
    def fail(*a):
        raise WorkspaceError("sync")
    ws.harvest = fail
    run, _ = turn.drive(**args)
    assert run.answer == engine.failure("save")
