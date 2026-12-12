"""Chat → private VM → real stream mapper → Bird. No cloud credentials."""
import json
import threading
import time
from contextlib import nullcontext
from types import SimpleNamespace as Obj

import pytest

from birds.engine import session
from birds.engine.store import EngineStore, MemoryCalls
from birds.web import atelier_sources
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
    manager = Obj(runner_env={}, heartbeat=lambda *_: nullcontext(), doubt=lambda *_: None)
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


def _last_event(capsys):
    return json.loads(capsys.readouterr().out.strip().splitlines()[-1])


def test_transient_health_failure_is_rechecked_before_launch(scenario, monkeypatch, capsys):
    args, record, *_ = scenario
    checks = iter([None, turn.runner.health(None)])
    monkeypatch.setattr(turn.runner, "health", lambda *_: next(checks))
    run, _ = turn.drive(**args)
    assert record and run.answer == "Terminé."
    event = _last_event(capsys)
    assert event["outcome"] == "completed" and event["stage"] == "finished"


def test_rejected_health_is_never_retried(scenario, monkeypatch, capsys):
    args, record, *_ = scenario
    calls = []

    def unsafe(*_):
        calls.append(True)
        return dict(ready=True, network="open", sessions="separated")

    monkeypatch.setattr(turn.runner, "health", unsafe)
    assert turn.drive(**args) is None
    assert not record and len(calls) == 1
    assert _last_event(capsys)["stage"] == "isolation"


@pytest.mark.parametrize(("detail", "reason"), [("fleet", "fleet"), ("private token", "unavailable")])
def test_machine_fallback_has_a_safe_reason(scenario, capsys, detail, reason):
    args, record, _, ws = scenario

    def fail():
        raise WorkspaceError("unavailable", detail)

    ws.target = fail
    assert turn.drive(**args) is None and not record
    event = _last_event(capsys)
    assert event["stage"] == "machine" and event["outcome"] == "fallback" and event["reason"] == reason
    assert all(value not in str(event) for value in (OWNER, args["prompt"], args["token"], "private token"))


def test_cancellation_during_preparation_prevents_launch(scenario, monkeypatch):
    args, record, *_ = scenario

    def slow(*_):
        args["ctx"].cancel.set()
        return 32768

    monkeypatch.setattr(engine, "served_context", slow)
    assert turn.drive(**args) is None and not record


def test_diagnostics_cannot_discard_the_unsaved_work(scenario, capsys):
    args, _, _, ws = scenario
    calls = []

    def broken_stderr(*_):
        calls.append("diagnostics")
        raise WorkspaceError("down", "private token")

    ws.read = lambda *a, **kw: dict(text="", status="done", exit_code=1)
    ws.harvest = lambda *_: calls.append("save")
    ws._exec = broken_stderr
    run, _ = turn.drive(**args)
    assert calls == ["save", "diagnostics"] and run.report["engine_failure"] == "crash"
    event = _last_event(capsys)
    assert event["outcome"] == "failed" and event["reason"] == "crash" and "private token" not in str(event)


@pytest.mark.parametrize(("words", "redo", "expected"), [
    ("Crée un site web", None, set()),
    ("Cherche sur le web la documentation JSON", None, {"web_search", "read_page"}),
    ("Please search the web for JSON", None, {"web_search", "read_page"}),
    ("Peux-tu faire une recherche sur internet pour Python ?", None, {"web_search", "read_page"}),
    ("Tu peux vérifier en ligne la doc Python ?", None, {"web_search", "read_page"}),
    ("Use the web to check Python documentation.", None, {"web_search", "read_page"}),
    ("Consulte https://docs.example/api", None, {"read_page"}),
    ("https://docs.example/api sans internet", None, set()),
    ("Ne cherche pas sur le web", None, set()),
    ("Vérifie la documentation JSON", "web", {"web_search", "read_page"}),
])
def test_web_opt_in_comes_only_from_the_latest_user_message(scenario, words, redo, expected):
    args, record, db, _ = scenario
    args["prompt"] = "Cherche sur le web https://repo.invalid/private"
    args["request"] = Obj(messages=[{"role": "user", "content": args["prompt"]},
                                    {"role": "user", "content": words}], redo=redo,
                          search={"sources": "academic", "depth": "deep"})
    args["agent"]._allowed = lambda: {"web_search", "read_page", "web_fetch", "run_command"}
    created = []
    original = db.create_session
    db.create_session = lambda rec: (created.append(rec), original(rec))[-1]
    run, _ = turn.drive(**args)
    assert run.answer == "Terminé."
    rec = created[0]
    assert set(rec["tools"]) == expected and rec["web"] == ("bird" if expected else "off")
    if expected:
        assert rec["request"] == words and rec["context"]["search_scope"] == args["request"].search
        assert all("mcp__bird__" + name in record["system_prompt"] for name in expected)
    assert {"web_fetch", "web_search"} <= set(record["settings"]["permissions"]["deny"])


def test_web_opt_in_cannot_override_the_deployment_allowlist():
    request = Obj(messages=[{"role": "user", "content": "Search the web for Python"}])
    assert not atelier_sources.web_access(request, {"calculator"})[1]
    request.messages.append({"role": "assistant", "content": "Search the web for Python"})
    assert not atelier_sources.web_access(request, {"web_search"})[1]


def test_sources_only_include_pages_read_by_bird_in_this_turn():
    record = dict(tid="one", turn="turn1", owner="alice", cid="project")
    docs = "https://docs.example/python"
    state = {"sources": [docs], "found": ["https://unread.example"]}
    row = {**record, "state": state}
    db = Obj(load_session=lambda _: (row, 2, False))
    assert atelier_sources.read_sources(db, record) == [docs]
    assert atelier_sources.read_sources(db, {**record, "owner": "bob"}) == []
    assert atelier_sources.read_sources(db, {**record, "turn": "turn2"}) == []
    for bad in ("file:///tmp/page", "https://a:b@docs.example/", "https://docs.example/?token=privatedata"):
        state["sources"] = [docs, bad, "https://other.example/"]
        assert atelier_sources.read_sources(db, record) == [docs]
    assert atelier_sources.read_sources(Obj(load_session=lambda _: (row, 2, True)), record) == []
    assert atelier_sources.read_sources(None, record) == []


def test_recently_lost_machine_is_replaced_before_start(scenario, monkeypatch):
    from birds.workshop import lifecycle, store

    args, record, _, ws = scenario
    driver = lifecycle.FakeDriver(boot_polls=0)
    manager = lifecycle.Manager(store.MemoryStore(), driver, SECRET, health=driver.health, poll_s=0.01)
    monkeypatch.setattr(turn.workshop, "build", lambda *_: manager)
    seen = []
    healthy = turn.runner.health(None)

    def bind_workspace(connect, **kw):
        target = connect()
        ws.target = lambda: target
        return ws

    def health(target):
        seen.append(target.machine)
        if len(seen) == 1:
            driver.vanish(next(iter(driver.machines)))
            return None
        return healthy

    monkeypatch.setattr(turn, "Workspace", bind_workspace)
    monkeypatch.setattr(turn.runner, "health", health)
    run, _ = turn.drive(**args)
    assert record and run.answer == "Terminé."
    assert len(seen) == 2 and seen[0] != seen[1]


@pytest.mark.parametrize("suffix", [
    "?sig=1", "?v=1&X-Amz-Signature=12345", "#Signature=s", "?X-Goog-Signature=s",
    "?%73ig%3D42", "?a=b;%2573ig=2", "#/oauth?access_token=9", "#id_token=2",
    "?next=https%3A%2F%2Ffiles.example%2Fdownload%3Fsig%3Dabc", "#refresh-token=1",
    "?code=a&state=123", "#X-Amz-Credential=42", "?api_key=123", "?Key-Pair-Id=1",
    "#/sig=42", "?hmac=2", "#oauth_signature=123", "?X-Api-Key=9",
])
def test_signed_sources_never_reach_the_chat_even_in_a_fragment(suffix):
    rec = dict(tid="one", turn="turn1", owner="alice", cid="project")
    first = "https://docs.example/api?version=3#signature"
    signed = "https://docs.example/private" + suffix
    row = {**rec, "state": {"sources": [first, signed, "https://docs.example/last"]}}
    db = Obj(load_session=lambda _: (row, 2, False))
    assert atelier_sources.read_sources(db, rec) == [first]


def test_documentation_links_keep_their_search_terms_and_anchors():
    assert atelier_sources.publishable_source("https://docs.example/page?query=signature%20v4#code-examples")
    assert atelier_sources.publishable_source("https://docs.example/#/python?version=3&lang=fr")


@pytest.mark.parametrize(("lang", "phrases"), [
    ("fr", ["hors ligne", "SVG intégré", "faits fournis ou vérifiés", "clavier", "focus visible",
            "cartes identiques", "360 et 1280 px", "N’invente jamais d’URL", "Ne simule pas"]),
    ("en", ["offline", "inline SVG", "supplied or verified facts", "keyboard", "visible focus",
            "identical cards", "360 and 1280 px", "Never invent URLs", "Never fake"]),
])
def test_web_design_instructions_in_system_prompt_and_machine_skill(scenario, lang, phrases):
    args, spec, *_ = scenario
    turn.drive(**{**args, "lang": lang})
    body = spec["skills"]["bird-code-project"].split("---\n", 2)[2].strip()
    assert body in spec["system_prompt"]
    for phrase in phrases:
        assert phrase in body
    assert "check_page" not in body  # this CLI has a shell, not the canvas loop's browser tool
