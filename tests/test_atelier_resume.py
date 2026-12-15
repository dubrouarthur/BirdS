"""A second instance sees only an authenticated owner's saved Git result."""
import json
import time

import pytest
from fastapi.testclient import TestClient

from birds.engine.store import EngineStore, MemoryCalls
from birds.web import accounts, atelier_plan, atelier_resume, codegit_web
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


def test_two_projects_with_the_same_name_never_exchange_files_or_revocation_on_resume(scenario):
    client, first, repo, token, _ = scenario
    head, _ = repo.commit({"index.html": b"<h1>MARKER-ALPHA</h1>"}, "Alpha")
    first.end(head, "a0123456789ab", 2, False)
    other_turn = "cD" * 11
    second = atelier_resume.Receipt(first.store, SECRET, USER.id, other_turn)
    other_token, other_repo = codegit_web.STORE.new("Demo", {}, owner=first.user)
    second.begin(other_token, "fr")
    other_head, _ = other_repo.commit({"index.html": b"<h1>MARKER-BETA</h1>"}, "Beta")
    second.end(other_head, "a0123456789ab", 2, False)
    # Same owner, project name, file path, canvas and base version. Distinct private Git projects.
    other_url = "/api/chat/resume?turn=" + other_turn
    assert token != other_token and first.id != second.id
    for record in (first, second):
        assert "MARKER-" not in str(record.read())
    for url, own, other, own_mark, other_mark in (
        (URL, token, other_token, "MARKER-ALPHA", "MARKER-BETA"),
        (other_url, other_token, token, "MARKER-BETA", "MARKER-ALPHA"),
    ):
        response = client.get(url)
        assert response.status_code == 200 and own in response.text and own_mark in response.text
        assert other not in response.text and other_mark not in response.text
    client.app.state.account_of = lambda _: accounts.Member("12345678-1234-1234-1234-123456789abc", "b@example.com")
    for url in (URL, other_url):
        denied = client.get(url)
        assert denied.status_code == 404 and "MARKER-" not in denied.text
    client.app.state.account_of = lambda _: USER
    first.store.revoke(first.id)
    assert client.get(URL).status_code == 404
    remaining = client.get(other_url)
    assert remaining.status_code == 200 and "MARKER-BETA" in remaining.text and "MARKER-ALPHA" not in remaining.text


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


@pytest.mark.parametrize(("lang", "failed", "incomplete"), [("fr", True, False), ("en", False, True)])
def test_interrupted_before_first_write_offers_a_manual_plan_without_replaying_files(
        scenario, monkeypatch, lang, failed, incomplete):
    from birds.web import atelier_turn, canvas_work
    from tests.test_live_turns import frames

    client, ticket, repo, token, sha = scenario
    _track(ticket, sha)
    ticket.store.update_session(ticket.id, lambda row: {**row, "lang": lang})
    ticket.progress = atelier_plan.Progress(0, 3)
    assert ticket.saving()
    # A final progress event arrived after the last checkpoint. Only counts may survive.
    ticket.progress = atelier_plan.Progress.from_step({
        "status": "done", "tool": "todo_write", "arguments": {
            "todos": [{"content": "private text", "status": status}
                      for status in ("completed", "in_progress", "pending")]}})
    ticket.end(None, *ticket.canvas, failed, incomplete=incomplete)
    snapshot = ticket.read()
    assert snapshot["head"] is None and snapshot["plan"] == {"done": 1, "total": 3}
    assert "private text" not in str(snapshot) and token not in str(ticket.store.raw.sessions)
    monkeypatch.setattr(atelier_turn, "manager_for", lambda *_: pytest.fail("no VM"))
    monkeypatch.setattr(canvas_work, "_tree_text", lambda *_: pytest.fail("no file replay"))
    for query in ("&after=3", "&project=1"):
        response = client.get(URL + query)
        assert response.status_code == 200 and "no-store" in response.headers["cache-control"]
        events = frames(response.text)
        assert [e["type"] for e in events] == ["answer", "final", "suggestions", "done"]
        answer, final, suggestions, _ = events
        assert answer["stop_reason"] == "interrupted"
        assert ("inchangée" if lang == "fr" else "unchanged") in answer["content"]
        assert ("1 étape sur 3" if lang == "fr" else "1 of 3") in answer["content"]
        assert final["pending"] == ["suggestions"]
        assert suggestions["items"] == [atelier_plan.resume_chip(lang)]
        assert not any(s in response.text for s in ("Temps", "private text", token, sha, "vm.invalid"))
    assert ticket.read() == snapshot and repo.ref() == sha and len(repo.log()) == 1


@pytest.mark.parametrize("reason", [
    "different_user", "owner", "branch", "head", "no_base", "no_plan", "complete", "success", "candidate",
    "expired", "revoked",
])
def test_no_commit_plan_rejects_unknown_stale_closed_or_unrelated_work(scenario, reason):
    client, ticket, repo, token, sha = scenario
    ws = _track(ticket, "" if reason == "no_base" else sha)
    if reason != "no_plan":
        ticket.progress = atelier_plan.Progress(1 if reason == "complete" else 0, 1)
    if reason == "candidate":
        ws.before_publish("c" * 40)
    ticket.end(None, *ticket.canvas, reason != "success")
    row = ticket.read()
    if reason == "different_user":
        client.app.state.account_of = lambda _: accounts.Member("12345678-1234-1234-1234-123456789abc", "a@example.com")
    elif reason == "owner":
        codegit_web.STORE.write_meta(token, {"owner": "user:someone-else"})
    elif reason == "branch":
        repo.create_branch("elsewhere")
        repo.set_head("elsewhere")
        assert repo.ref() == sha
    elif reason == "head":
        repo.commit({"index.html": b"<h1>Autre version</h1>"}, "Later")
    elif reason == "expired":
        ticket.store.update_session(ticket.id, lambda state: {**state, "exp": int(time.time()) - 1})
    elif reason == "revoked":
        ticket.store.revoke(ticket.id)
    if reason != "different_user":
        assert not ticket.events(row, codegit_web.STORE)
    response = client.get(URL + "&project=1")
    assert "turn_gone" in response.text and "suggestions" not in response.text


def test_saved_project_also_announces_late_resume_suggestion(scenario):
    from tests.test_live_turns import frames

    client, ticket, _, _, sha = scenario
    _track(ticket)
    ticket.progress = atelier_plan.Progress(0, 2)
    ticket.end(sha, *ticket.canvas, False, incomplete=True)
    events = frames(client.get(URL).text)
    assert [e["type"] for e in events] == ["project", "canvas", "answer", "final", "suggestions", "done"]
    assert events[3]["pending"] == ["suggestions"]
    assert events[4]["items"] == [atelier_plan.resume_chip("fr")]


def test_explicit_project_check_bypasses_the_live_stream_once(scenario, monkeypatch):
    from types import SimpleNamespace

    from birds.web import atelier_turn
    from tests.test_account_plan_quota import Plans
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
    # Account admission requires a verified plan even when the model is scripted.
    plans = Plans()
    plans.users[USER.id] = {"id": USER.id, "email": USER.email}
    auth = SimpleNamespace(rpc=lambda name, args: plans.rpc(name, args).json())
    monkeypatch.setattr(app.state.accounts, "auth", auth)
    app.state.account_of = lambda _: USER
    app.state.engine["store"] = ticket.store
    with TestClient(app) as browser:
        response = browser.post("/api/chat", json={"messages": [{"role": "user", "content": "Crée mon site"}]})
        assert response.status_code == 200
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
        answer = browser.get(url + "&project=1&wait=1")
        assert "no-store" in answer.headers["cache-control"]
        assert "Temps" in answer.text and "atelier_pending" not in answer.text
        assert "Première réponse" not in answer.text and len(launches) == len(repo.log()) == 1
        assert [m for _, m, *_ in plans.operations if m] == [1]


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


def test_closed_receipt_can_verify_a_lost_git_reply_without_writing(scenario, monkeypatch):
    from birds.web import atelier_turn
    from tests.test_live_turns import frames

    client, ticket, repo, _, sha = scenario
    _track(ticket).before_publish(sha)
    ticket.end(None, *ticket.canvas, True)
    original = ticket.read()
    monkeypatch.setattr(atelier_turn, "manager_for", lambda *_: pytest.fail("no VM"))
    monkeypatch.setattr(codegit_web.STORE, "lock", lambda *_: pytest.fail("no Git write"))
    for suffix in ("", "&project=1"):
        response = client.get(URL + suffix)
        events = frames(response.text)
        assert [event["type"] for event in events] == ["project", "canvas", "answer", "final", "done"]
        assert events[0]["head"] == sha and events[2]["stop_reason"] == "interrupted"
        assert "Temps" in response.text and "confirmée" in response.text
    assert ticket.read() == original and len(repo.log()) == 1


@pytest.mark.parametrize("change", ["owner", "branch", "head", "revoked", "expired", "same_base"])
def test_lost_git_reply_cannot_authorize_an_unrelated_recovery(scenario, monkeypatch, change):
    from birds.web import atelier_turn

    _, ticket, repo, token, sha = scenario
    _track(ticket, sha if change == "same_base" else "").before_publish(sha)
    ticket.end(None, *ticket.canvas, True)
    if change == "owner":
        codegit_web.STORE.write_meta(token, {"owner": "user:someone-else"})
    elif change == "branch":
        repo.create_branch("other")
        repo.set_head("other")
    elif change == "head":
        repo.commit({"index.html": b"Something else"}, "unrelated")
    elif change in ("revoked", "expired"):
        original = codegit_web.STORE.open

        def delayed(token):
            if change == "expired":
                ticket.store.update_session(ticket.id, lambda row: {**row, "exp": int(time.time()) - 1})
            else:
                ticket.store.revoke(ticket.id)
            return original(token)

        monkeypatch.setattr(codegit_web.STORE, "open", delayed)
    monkeypatch.setattr(atelier_turn, "manager_for", lambda *_: pytest.fail("no VM"))
    monkeypatch.setattr(codegit_web.STORE, "lock", lambda *_: pytest.fail("no Git write"))
    row = ticket.resume(None, codegit_web.STORE)
    assert not row or not ticket.events(row, codegit_web.STORE)


def test_acknowledgement_arriving_during_the_git_read_supersedes_the_pending_receipt(scenario, monkeypatch):
    _, ticket, _, _, sha = scenario
    _track(ticket).before_publish(sha)
    original = codegit_web.STORE.open

    def completing(token):
        ticket.end(sha, *ticket.canvas, False)
        return original(token)

    monkeypatch.setattr(codegit_web.STORE, "open", completing)
    assert ticket.resume(None, codegit_web.STORE) == ticket.read()


def test_a_deferred_git_commit_stays_pending_until_visible_without_writing(scenario, monkeypatch):
    from birds.web import atelier_turn
    from tests.test_live_turns import frames

    client, ticket, _, _, sha = scenario
    _track(ticket).before_publish(sha)
    seen = ""
    monkeypatch.setattr(codegit_web.STORE, "published_ref", lambda _: (ticket.user, "main", seen), raising=False)
    monkeypatch.setattr(atelier_turn, "manager_for", lambda *_: pytest.fail("no VM"))
    monkeypatch.setattr(codegit_web.STORE, "lock", lambda *_: pytest.fail("no Git write"))
    assert ticket.recover_publication(codegit_web.STORE) == (None, True)
    ticket.end(None, *ticket.canvas, True)
    pending = frames(client.get(URL + "&project=1").text)
    assert len(pending) == 3 and pending[1]["atelier_pending"] and "Reprendre" in pending[0]["content"]
    # A browser following the already acknowledged job should receive the
    # published revision on the original GET, even if it wasn't visible yet.
    reads = []
    def published(_):
        reads.append(True)
        return ticket.user, "main", sha if len(reads) >= 2 else ""

    monkeypatch.setattr(codegit_web.STORE, "published_ref", published)
    response = client.get(URL + "&project=1&wait=1")
    assert ": keep-alive" in response.text and len(reads) >= 2
    recovered = frames(response.text)
    assert recovered[0]["head"] == sha and recovered[2]["stop_reason"] == "interrupted"


def test_recovery_is_revoked_even_during_the_last_file_read(scenario, monkeypatch):
    from birds.web import canvas_work

    _, ticket, _, _, sha = scenario
    _track(ticket).before_publish(sha)
    row = ticket.resume(None, codegit_web.STORE)
    assert row["head"] == sha
    original = canvas_work._tree_text

    def revoke(repo):
        files = original(repo)
        ticket.store.revoke(ticket.id)
        return files

    monkeypatch.setattr(canvas_work, "_tree_text", revoke)
    assert not ticket.events(row, codegit_web.STORE)


def test_an_incomplete_job_pointer_cannot_confirm_a_git_reply(scenario):
    _, ticket, _, _, sha = scenario
    _track(ticket).before_publish(sha)
    ticket.store.update_session(ticket.id, lambda row: {**row, "job": {"task": "b01234567"}})
    assert not ticket.resume(None, codegit_web.STORE)


def test_local_cache_under_the_publication_lock_does_not_prove_a_remote_save(tmp_path):
    from tests.test_codegit_store import ALICE, FakeSupabase, instance

    remote = FakeSupabase()
    projects = instance(remote, tmp_path)
    store = EngineStore(MemoryCalls(), Keyring([("k1", SECRET)]))
    worker = atelier_resume.Receipt(store, SECRET, ALICE, TURN)
    reader = atelier_resume.Receipt(store, SECRET, ALICE, TURN)
    token, repo = projects.new("Test", {}, owner=worker.user)
    worker.begin(token, "fr")
    ws = _track(worker)
    with projects.lock(token):
        sha, _ = repo.commit({"main.py": b"print(1)"}, "Initial")
        ws.before_publish(sha)
        row = reader.resume(None, projects)
        assert remote.calls.count("commit") == 0 and not row.get("end")
    assert reader.resume(None, projects)["head"] == sha
    assert remote.calls.count("commit") == 1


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
