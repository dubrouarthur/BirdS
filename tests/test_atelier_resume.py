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


def _track(ticket, head=""):
    from types import SimpleNamespace

    ticket.canvas = ("a0123456789ab", 2)
    ws = SimpleNamespace(st={"sync": {"commit": head, "machine": "https://vm.invalid",
                                      "branch": "main", "mark": "empty-01234567"}})
    ticket.track(ws, "a" * 32, "b01234567")
    return ws


def test_explicit_project_check_bypasses_the_live_stream_once(scenario, monkeypatch):
    from birds.web import atelier_turn
    from tests.test_live_turns import frames
    from tests.test_web import ScriptedBackend

    client, ticket, repo, token, sha = scenario
    launches = []

    class Interrupted(ScriptedBackend):
        def run(self, request, ctx):
            receipt = ctx.atelier_receipt
            receipt.begin(token, "fr")
            launches.append(_track(receipt))
            receipt.recover_lost(None, None, 2)
            # A different worker is still collecting. A click must not start a polling loop.
            receipt.store.update_session(receipt.id, lambda row: {**row, "recover_after": time.time() + 60})
            ctx.emit({"type": "answer", "content": "Première réponse"})
            ctx.emit({"type": "final", "pending": ["suggestions"]})

    monkeypatch.setattr(atelier_turn, "bind", lambda *_: True)
    projects = codegit_web.STORE
    app = create_app(client.app.state.settings, server_backend=Interrupted())
    monkeypatch.setattr(codegit_web, "STORE", projects)
    app.state.accounts.enabled = True
    app.state.account_of = lambda _: USER
    app.state.engine["store"] = ticket.store
    with TestClient(app) as browser:
        response = browser.post("/api/chat", json={"messages": [{"role": "user", "content": "Crée mon site"}]})
        url = "/api/chat/resume?turn=" + response.headers["x-bird-turn"]
        final = next(ev for ev in frames(response.text) if ev["type"] == "final")
        assert final["atelier_pending"] and final["pending"] == []
        assert "Première réponse" in browser.get(url).text
        pending = frames(browser.get(url + "&project=1").text)
        assert [ev["type"] for ev in pending] == ["answer", "final", "done"]
        assert pending[1]["atelier_pending"] and "Reprendre" in pending[0]["content"]
        launches[0].before_publish(sha)
        app.state.account_of = lambda _: None
        assert browser.get(url + "&project=1").status_code == 404
        app.state.account_of = lambda _: USER
        answer = browser.get(url + "&project=1")
        assert "no-store" in answer.headers["cache-control"]
        assert "Temps" in answer.text and "atelier_pending" not in answer.text
        assert "Première réponse" not in answer.text and len(launches) == len(repo.log()) == 1


def test_worker_lost_after_git_push_before_end_replays_only_the_exact_candidate(scenario):
    client, ticket, repo, _, sha = scenario
    ws = _track(ticket)
    ws.before_publish(sha)
    # The worker never writes ticket.end. The matching private Git head is enough, even without the VM.
    response = client.get(URL)
    assert "Temps" in response.text and "confirmée" in response.text
    assert "https://vm.invalid" not in response.text and "b01234567" not in response.text
    assert len(repo.log()) == 1
    repo.commit({"index.html": b"Elsewhere"}, "later change")
    assert ticket.resume(None, codegit_web.STORE) is None


def test_already_saved_project_does_not_follow_a_branch_switch_at_the_same_commit(scenario):
    client, ticket, repo, _, sha = scenario
    _track(ticket)
    ticket.end(sha, *ticket.canvas, False)
    assert "Temps" in client.get(URL + "&project=1").text
    repo.create_branch("other")
    repo.set_head("other")
    assert repo.ref() == sha
    for query in ("", "&project=1"):
        response = client.get(URL + query)
        assert "turn_gone" in response.text and "Temps" not in response.text


def test_live_lease_prevents_takeover_and_renewal_loses_to_another_collector(scenario):
    _, ticket, _, _, sha = scenario
    _track(ticket, sha)
    reader = atelier_resume.Receipt(ticket.store, SECRET, USER.id, TURN)
    assert reader.resume(None, None)["job"]["head"] == sha  # no project or VM lookup while live
    ticket.store.update_session(ticket.id, lambda row: {**row, "recover_after": 0})
    assert not ticket.stopped() and ticket.read()["recover_after"] > time.time()
    ticket.store.update_session(ticket.id, lambda row: {**row, "collecting": True})
    assert not ticket.saving()
    ticket.end(None, None, None, True)
    assert not ticket.read().get("end")


def test_lost_read_with_short_budget_releases_lease_without_collecting(scenario, monkeypatch):
    _, ticket, _, _, sha = scenario
    _track(ticket, sha)
    assert ticket.saving()
    monkeypatch.setattr(ticket, "resume", lambda *_: pytest.fail("no time for runner calls"))
    assert ticket.recover_lost(None, None, 5) == (None, True)
    ticket.end(None, None, None, True)
    row = ticket.read()
    assert row["recover_after"] <= time.time() and not row.get("end") and row["job"]["head"] == sha


@pytest.mark.parametrize("stopped", [True, False])
def test_recovery_after_a_lost_read_honours_stop_and_other_collectors(scenario, monkeypatch, stopped):
    _, ticket, _, _, sha = scenario
    _track(ticket, sha)
    monkeypatch.setattr(ticket, "_resume", lambda *_: pytest.fail("must not reach the machine"))
    if stopped:
        assert ticket.stop()
        assert ticket.recover_lost(None, None, 220) == (None, False)
        assert ticket.read() is None
    else:
        ticket.store.update_session(ticket.id, lambda row: {**row, "collecting": True})
        assert ticket.recover_lost(None, None, 220) == (None, True)
        ticket.end(None, None, None, True)
        assert not ticket.read().get("end")


def test_recovery_rejects_replaced_machine_or_switched_branch(scenario, monkeypatch):
    from types import SimpleNamespace

    from birds.web import atelier_turn

    _, ticket, repo, _, sha = scenario
    _track(ticket, sha)
    ticket.store.update_session(ticket.id, lambda row: {**row, "recover_after": 0})
    settings = SimpleNamespace(signing_secret=SECRET)
    replacement = SimpleNamespace(ready=True, url="https://another.invalid")
    calls = []

    def peek(*args):
        calls.append(args)
        return replacement

    monkeypatch.setattr(atelier_turn, "manager_for", lambda _: SimpleNamespace(peek=peek))
    monkeypatch.setattr(atelier_turn.runner, "health", lambda _: pytest.fail("must not contact the replacement"))
    assert ticket.resume(settings, codegit_web.STORE) is None and len(calls) == 1
    repo.create_branch("other")
    repo.set_head("other")
    assert ticket.resume(settings, codegit_web.STORE) is None and len(calls) == 1
