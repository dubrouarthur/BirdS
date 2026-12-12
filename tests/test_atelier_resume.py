"""A second instance sees only an authenticated owner's saved Git result."""
import json
import time

import pytest
from fastapi.testclient import TestClient

from birds.engine.store import EngineStore, MemoryCalls
from birds.web import accounts, atelier_resume, codegit_web
from birds.web.server import create_app
from birds.web.settings import Settings
from birds.web.workspace.crypto import Keyring

SECRET = b"r" * 32
USER = accounts.Member("4f10bc79-047c-405c-a333-f6a407132213", "test@example.com")
TURN = "aB" * 11
URL = "/api/chat/resume?turn=" + TURN


@pytest.fixture
def scenario(tmp_path, monkeypatch):
    raw = MemoryCalls()
    ring = Keyring([("k1", SECRET)])
    app = create_app(Settings(signing_secret=SECRET, signing="configured", rate_limit=0))
    app.state.engine["store"] = EngineStore(raw, ring)
    app.state.account_of = lambda request: USER
    repo_store = codegit_web.Store(tmp_path / "projects", SECRET)
    monkeypatch.setattr(codegit_web, "STORE", repo_store)
    ticket = atelier_resume.Receipt(EngineStore(raw, ring), SECRET, USER.id, TURN)
    token, repo = repo_store.new("Demo", {}, owner=ticket.user)
    ticket.begin(token, "fr")
    sha, _ = repo.commit({"index.html": b"<h1>Temps</h1>"}, "Test")
    with TestClient(app) as client:
        yield client, ticket, repo, token, sha


def test_recover_saved_project_from_another_process_without_chat_or_new_commit(scenario):
    client, ticket, repo, token, sha = scenario
    ticket.end(sha, "a0123456789ab", 2, False)
    assert token not in str(ticket.store.raw.sessions)
    assert "Temps" not in json.dumps(ticket.read())
    res = client.get(URL + "&after=15")
    assert res.status_code == 200 and "no-store" in res.headers["cache-control"]
    events = [json.loads(s[6:]) for s in res.text.splitlines() if s.startswith("data: ")]
    assert [e["type"] for e in events] == ["project", "canvas", "answer", "final", "done"]
    assert events[1]["base"] == 2 and events[1]["project"]["id"] == token
    assert "Temps" in str(events[1]["doc"]) and repo.ref() == sha
    assert not ticket.stop()
    repo.commit({"index.html": b"<h1>Autre version</h1>"}, "Other")
    assert "turn_gone" in client.get(URL).text


def test_resume_is_bound_to_owner_and_expires(scenario):
    client, ticket, _, _, sha = scenario
    ticket.end(sha, "a0123456789ab", 0, False)
    for member in [None, accounts.Member("12345678-1234-1234-1234-123456789abc", "a@example.com")]:
        client.app.state.account_of = lambda request, m=member: m
        assert client.get(URL).status_code == 404
    client.app.state.account_of = lambda request: USER
    ticket.store.update_session(ticket.id, lambda row: {**row, "exp": int(time.time()) - 1})
    assert client.get(URL).status_code == 404


def test_stop_on_other_process_is_seen_by_the_worker(scenario):
    client, ticket, *_ = scenario
    assert not ticket.stopped()
    assert client.post("/api/chat/cancel", json={"turn": TURN}).json() == {"stopped": True}
    assert ticket.stopped() and client.get(URL).status_code == 404
