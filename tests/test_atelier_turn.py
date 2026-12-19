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
    monkeypatch.setattr(turn.runner, "health", lambda *_: dict(ok=True, ready=True, network="isolated",
                                                               sessions="separated", bird_relay=2, background={"max_s": 7200}))
    monkeypatch.setattr(turn.runner, "put_file", lambda t, sid, name, data, **kw: record.update(json.loads(data)))
    projects = Obj(owner=lambda _: OWNER, meta=lambda _: {"name": "Sample"})
    args = dict(settings=Obj(signing_secret=SECRET), owner=OWNER, projects=projects,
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
    monkeypatch.setattr(turn.runner, "health", lambda *_: dict(ok=True, ready=True, network="open", sessions="separated"))
    assert turn.drive(**args) is None
    assert not record


def test_unverified_cached_engine_is_not_launched(scenario, monkeypatch, capsys):
    args, record, *_ = scenario
    monkeypatch.setattr(engine, "available", lambda *_: {"verified": False})
    assert turn.drive(**args) is None and not record
    assert _last_event(capsys)["reason"] == "unverified"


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
        return dict(ok=True, ready=True, network="open", sessions="separated")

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


@pytest.mark.parametrize(("detail", "cap", "public"), [
    ("cap", 2, {"atelier_fallback": "cap", "atelier_limit": 2}),
    ("cap", 4, {"atelier_fallback": "cap", "atelier_limit": 4}),
    ("fleet", 2, {"atelier_fallback": "fleet"}),
    ("provider", 2, {"atelier_fallback": "unavailable"}),
    ("private token", 2, {"atelier_fallback": "unavailable"}),
])
def test_capacity_survives_the_classic_handoff_only_for_this_attempt(scenario, monkeypatch, detail, cap, public):
    from birds.web import codegit_web

    args, record, _, ws = scenario
    monkeypatch.setattr(codegit_web, "STORE", args["projects"])
    turn.workshop.build(args["settings"]).cap = cap
    req, ctx = args["request"], args["ctx"]
    req.runner_ask = False
    req.atelier_turn = lambda **kw: turn.drive(**{**args, **kw})

    def fail():
        raise WorkspaceError("unavailable", detail)

    ws.target = fail
    extra = {"token": args["token"]}
    call = (Obj(cfg=Obj()), req, ctx, extra, args["prompt"], [], "fr", False)
    assert turn.attempt(*call) is None and not record
    assert extra == {"token": args["token"], **public}
    ctx.seconds_left = lambda: 10
    extra.clear()
    extra["token"] = args["token"]
    assert turn.attempt(*call) is None and not record
    assert extra == {"token": args["token"], "atelier_fallback": "unavailable"}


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


@pytest.mark.parametrize("code,cancel", [("sync", False), ("runner", False), ("down", True), ("down", False)])
def test_only_transport_loss_can_trigger_collection_of_the_finished_job(scenario, code, cancel):
    args, _, _, ws = scenario
    recovered = []

    def failed_harvest(*args_):
        if cancel:
            args["ctx"].cancel.set()
        raise WorkspaceError(code, "private diagnostic")

    def collect(*_):
        recovered.append("a" * 40)
        return recovered[0], False

    args["ctx"].atelier_receipt = Obj(started=True, begin=lambda *_: None, track=lambda *_: None,
                                      saving=lambda: True, recover_lost=collect)
    _stream(ws, [("run_shell_command", {"command": "private-cmd"}, True)], "All tests passed.")
    ws.harvest = failed_harvest
    run, changes = turn.drive(**{**args, "lang": "en"})
    assert "private" not in str([run.answer, run.report]) and "All tests passed" not in run.answer
    assert run.report["engine_failure"] == "save"
    if code == "down" and not cancel:
        assert changes == recovered == ["a" * 40]
        assert "Please check the result" in run.answer and "exit code 9" in run.answer
        assert run.report["atelier_incomplete"]
    else:
        assert not recovered and not changes and "recovered" not in run.answer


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


def _stream(ws, actions, answer, denied=False, *, outputs=None):
    """Feed the private runner stream through the engine and web adapter."""
    events = []
    for i, (name, args, failed) in enumerate(actions):
        use = {"type": "tool_use", "name": name, "input": args, "id": str(i)}
        events.append({"type": "assistant", "message": {"content": [use]}})
        if failed is None:
            continue
        result = {"type": "tool_result", "tool_use_id": str(i), "is_error": failed,
                  "content": "private-output\nExit Code: 9" if failed else "private-output"}
        if outputs and i in outputs:
            result["content"] = outputs[i]
        events.append({"type": "user", "message": {"content": [result]}})
    events.append({"type": "result", "subtype": "success", "result": answer,
                   "permission_denials": [{"reason": "private-detail"}] if denied else []})
    ws.read = lambda *a, **kw: {"text": "\n".join(map(json.dumps, events)), "status": "done", "exit_code": 0}


@pytest.mark.parametrize("lang,verdict,warning", [
    ("en", "All tests passed.", "confirm"),
    ("fr", "Tous les tests passent.", "confirmer"),
])
@pytest.mark.parametrize("following,verified", [
    ([], False), ([("read_file", {"file_path": "private-path"}, False)], False),
    ([("run_shell_command", {"command": "pytest", "is_background": True}, False)], False),
    ([("run_shell_command", {"command": "echo OK"}, False)], False),
    ([("run_shell_command", {"command": "python3 -m pytest"}, False)], True),
])
def test_verdict_requires_a_result_after_last_edit(scenario, monkeypatch, lang, verdict, warning, following, verified):
    args, _, _, ws = scenario

    def workspace(*a, on_commit, **kw):
        ws.harvest = lambda _: on_commit("a" * 40)
        return ws

    monkeypatch.setattr(turn, "Workspace", workspace)
    actions = [("run_shell_command", {"command": "python3 -m pytest"}, False),
               ("edit", {"file_path": "private-path"}, False), *following]
    _stream(ws, actions, f"**Done.** {verdict} Notes.\n```\n{verdict}\n```")
    run, commits = turn.drive(**{**args, "lang": lang})
    assert commits == ["a" * 40]
    assert len(run.steps) == len(actions)
    assert run.answer.endswith(f"Notes.\n```\n{verdict}\n```")
    assert (verdict in run.answer.split("Notes.")[0]) is verified
    assert (warning in run.answer) is not verified
    assert bool(run.report.get("atelier_incomplete")) is not verified
    assert "private-path" not in str(run.report)


@pytest.mark.parametrize("lang,claim", [("fr", "Tous les tests passent."), ("en", "All tests passed.")])
@pytest.mark.parametrize("moved", [False, True])
def test_shell_evidence_only_covers_the_machine_version(scenario, monkeypatch, lang, claim, moved):
    from birds.envs.sync import Accepted

    args, _, _, ws = scenario
    sha = "a" * 40

    def workspace(*a, on_commit, **kw):
        def harvest(_):
            on_commit(sha)
            return Accepted(sha, changed=["program.py"], resend=["private-path"] if moved else [])
        ws.harvest = harvest
        return ws

    monkeypatch.setattr(turn, "Workspace", workspace)
    _stream(ws, [("run_shell_command", {"command": "pytest"}, False)], f"{claim} Notes.\n~~~\n{claim}\n~~~")
    run, commits = turn.drive(**{**args, "lang": lang})
    assert commits == [sha] and not run.report.get("engine_failure")
    assert bool(run.report.get("atelier_incomplete")) is moved
    assert (claim in run.answer.split("Notes.")[0]) is not moved
    assert run.answer.endswith(f"Notes.\n~~~\n{claim}\n~~~")
    if moved:
        assert ("version enregistrée" if lang == "fr" else "saved version") in run.report["atelier_notice"]
    assert "private-path" not in str([run.answer, run.report, run.steps])


@pytest.mark.parametrize("command", [
    "git log -3 --oneline", "python3 --version", "npm install", "python3 -m pip list", "npm ls",
    "pwd && ls -la", "echo 'x; pytest'", "pytest || true", "pytest | tail -1", "git branch --show-current",
    "printf x 2>&1", "cat > main.py <<'PY'\nraise SystemExit(4)\nPY", "echo>note.txt",
])
def test_administrative_or_masked_command_is_not_a_test(scenario, command):
    args, _, _, ws = scenario
    _stream(ws, [("run_shell_command", {"command": command}, False)], "All tests passed.")
    run, _ = turn.drive(**{**args, "lang": "en"})
    assert "All tests passed." not in run.answer and run.report["atelier_incomplete"]


@pytest.mark.parametrize("command,verified", [
    ("printf '%s' x > main.py", False), ("sed -i 's/1/2/' value.txt", False),
    ("cp old new", False), ("echo x >> main.py", False), ("cd app && mv main.js index.js", False),
    ("ls -l", True), ("git status", True), ("echo 'a > b'", True), ("echo x 2>&1", True),
    ("printf x > value.txt && python3 check.py", True), ("python3 check.py && echo>value.txt", False),
])
def test_file_mutation_from_shell_invalidates_previous_tests(scenario, command, verified):
    args, _, _, ws = scenario
    _stream(ws, [("run_shell_command", {"command": "cd app && ./my-custom-check"}, False),
                 ("run_shell_command", {"command": command}, False)], "All tests passed.")
    run, _ = turn.drive(**{**args, "lang": "en"})
    assert ("All tests passed." in run.answer) is verified
    assert bool(run.report.get("atelier_incomplete")) is not verified


def test_install_alone_does_not_claim_a_project_write(scenario):
    args, _, _, ws = scenario
    _stream(ws, [("run_shell_command", {"command": "npm install"}, False)], "Terminé.")
    run, _ = turn.drive(**args)
    assert run.answer == "Terminé." and not run.report.get("atelier_incomplete")


def test_command_in_flight_cannot_validate_an_intervening_edit():
    checks = turn._Checks()
    shell = {"tool": "run_shell_command", "arguments": {"command": "./private-local-check"}}
    checks.observe(dict(shell, index=0, status="running"))
    checks.observe(dict(index=1, tool="write_file", status="running"))
    checks.observe(dict(index=1, tool="write_file", status="done"))
    checks.observe(dict(shell, index=0, status="done", info={"work": {"exit": 0}}))
    assert not checks.ran_command
    for i, exit_code in enumerate([1, None, 0], 2):
        checks.observe(dict(shell, index=i, status="running"))
        checks.observe(dict(shell, index=i, status="done", info={"work": {"exit": exit_code}}))
        assert checks.ran_command is (exit_code == 0)
    assert not checks.pending and not checks._foreground and "private-local-check" not in str(vars(checks))


@pytest.mark.parametrize("answer", [
    "All tests passed before the change. Rerun them.", "No tests passed.", "All tests passed?",
    "The message is 'All tests passed.'", "Example\n~~~\nAll tests passed.\n~~~", "Done. Next steps.",
])
def test_a_description_or_example_is_not_a_test_verdict(scenario, answer):
    args, _, _, ws = scenario
    _stream(ws, [], answer)
    run, _ = turn.drive(**{**args, "lang": "en"})
    assert run.answer == answer and not run.report.get("atelier_incomplete")


@pytest.mark.parametrize("lang,text,expected", [
    ("en", "The page is ready. All tests passed. Check the content.", "The page is ready. Check the content."),
    ("fr", "Script produit. **Tous les tests passent.**", "Script produit."),
    ("en", "All tests passed.", ""), ("fr", "Tests réussis.", ""),
])
def test_an_unsubstantiated_test_claim_does_not_hide_the_useful_answer(scenario, lang, text, expected):
    args, _, _, ws = scenario
    _stream(ws, [], text)
    run, _ = turn.drive(**{**args, "lang": lang})
    assert run.report["atelier_incomplete"]
    assert run.answer == (run.report["atelier_notice"] + "\n\n" + expected).strip()


def test_unresolved_failure_preserves_diagnostic_without_exposing_arguments(scenario, capsys):
    args, _, _, ws = scenario
    events = []
    args["ctx"].emit = events.append
    same = {"command": "private-cmd"}
    _stream(ws, [("run_shell_command", {**same, "directory": "one"}, True),
                 ("run_shell_command", {**same, "directory": "two"}, False)],
            "**Done!** All tests passed.\nThe dependency is missing.\n```\nDone!\n```")
    run, changes = turn.drive(**{**args, "lang": "en"})
    assert not changes and "exit code 9" in run.answer and "All tests passed" not in run.answer
    assert "The dependency is missing.\n```\nDone!\n```" in run.answer
    log = _last_event(capsys)
    assert log["outcome"] == "partial" and log["reason"] == "tool_error"
    assert "private-" not in str([log, run.answer, run.report, events, run.steps])


@pytest.mark.parametrize("lang,verdict,explanation", [
    ("fr", "Tous les tests sont passés.", "Vérifie la configuration."),
    ("en", "Everything passed.", "Check your environment."),
    ("en", "All checks passed.", "Check your environment."),
])
@pytest.mark.parametrize("failed", [True, None])
def test_failed_or_missing_receipt_drops_only_the_contradictory_verdict(scenario, lang, verdict, explanation, failed):
    args, _, _, ws = scenario
    _stream(ws, [("run_shell_command", {"command": "pytest"}, failed)], f"{verdict} {explanation}")
    run, _ = turn.drive(**{**args, "lang": lang})
    assert run.report["atelier_incomplete"] and verdict not in run.answer
    assert run.answer == run.report["atelier_notice"] + "\n\n" + explanation


def test_a_malformed_progress_event_does_not_lose_a_save_or_a_failed_command(scenario):
    args, _, _, ws = scenario
    saves = []
    ws.harvest = saves.append
    tool = {"type": "tool_use", "name": "run_shell_command", "id": "t", "input": {"command": "private-cmd"}}
    progress = {"type": "tool_progress", "tool_use_id": "t", "content": {"type": "shell_progress", "elapsedMs": "?"}}
    failure = {"type": "tool_result", "tool_use_id": "t", "is_error": True, "content": "private-log\nExit Code: 7"}
    events = [{"type": "assistant", "message": {"content": [tool]}}, {"type": "stream_event", "event": progress},
              {"type": "user", "message": {"content": [failure]}},
              {"type": "result", "subtype": "success", "result": "Everything passed."}]
    ws.read = lambda *a, **kw: {"text": "\n".join(map(json.dumps, events)), "status": "done", "exit_code": 0}
    run, _ = turn.drive(**{**args, "lang": "en"})
    assert saves == ["Bird Atelier"] and run.report["atelier_incomplete"]
    assert "exit code 7" in run.answer and "passed" not in run.answer and "private" not in run.answer


@pytest.mark.parametrize("actions,denied,expected", [
    ([("edit", {"file_path": "one.py"}, True)], False, "file change failed"),
    ([("mcp__bird__calculate", {"question": "x"}, True)], False, "workspace action failed"),
    ([("read_file", {"file_path": "one.py"}, None)], False, "returned no result"),
    ([], True, "not authorized"),
])
def test_unconfirmed_project_change(scenario, actions, denied, expected):
    args, _, _, ws = scenario
    _stream(ws, actions, "I updated the page. Check your environment.", denied)
    run, changes = turn.drive(**{**args, "lang": "en"})
    assert not changes and expected in run.answer and "updated" not in run.answer
    assert run.report["atelier_incomplete"] and "Check your environment." in run.answer
    assert "private-" not in str(run.report)


def test_overlapping_success_cannot_clear_a_failure():
    checks = turn._Checks()
    call = {"tool": "run_shell_command", "arguments": {"command": "pytest"}}
    for i, status in [(0, "running"), (1, "running"), (0, "error"), (1, "done")]:
        checks.observe({**call, "index": i, "status": status})
    assert "failed" in checks.notice("en") and "retry" not in checks.notice("en")
    for status in ("running", "done"):
        checks.observe({**call, "index": 2, "status": status})
    assert "on retry" in checks.notice("en")


def test_partial_save_preserves_the_reason_but_not_in_reports(scenario, capsys):
    from birds.envs.sync import Accepted

    args, _, _, ws = scenario
    ws.harvest = lambda *_: Accepted(None, skipped=[{"path": "private-file", "why": "large"}])
    _stream(ws, [("write_file", {"file_path": "private-file", "content": "private-data"}, False)],
            "C’est fait. J’ai enregistré le fichier.")
    run, changes = turn.drive(**args)
    assert not changes and "non enregistrés" in run.answer and "C’est fait" not in run.answer
    assert "J’ai enregistré" not in run.answer and run.report["atelier_incomplete"]
    log = _last_event(capsys)
    assert log["reason"] == "partial_save" and "private-" not in str([log, run.report])


def test_stop_after_launch_takes_precedence_over_a_missing_result(scenario):
    args, _, _, ws = scenario
    stops = []

    def start(*a, **kw):
        args["ctx"].cancel.set()
        return {"id": "test1"}

    ws.start = start
    ws.stop = lambda tid, **kw: stops.append(tid)
    run, changes = turn.drive(**args)
    assert stops == ["test1"] and not changes and run.report["engine_failure"] == "stopped"
    assert run.answer == "Arrêté à votre demande."


@pytest.mark.parametrize("when,lang", [("read", "fr"), ("harvest", "en"), ("review", "fr")])
@pytest.mark.parametrize("elsewhere", [True, False])
def test_stop_during_final_read_or_harvest_keeps_the_commit_without_claiming_success(
    scenario, monkeypatch, capsys, when, lang, elsewhere,
):
    from birds.web.atelier_page import Snapshot
    from birds.web.atelier_resume import Receipt

    args, _, db, ws = scenario
    original_read = ws.read
    if elsewhere:
        args["ctx"].atelier_receipt = Receipt(db, SECRET, OWNER[5:], "turn123")
        ws.st = {"sync": {"commit": "", "branch": "main", "mark": "abc", "machine": "https://test.invalid"}}

    def stop():
        if elsewhere:
            assert Receipt(db, SECRET, OWNER[5:], "turn123").stop()
        else:
            args["ctx"].cancel.set()

    def workspace(*a, on_commit, **kw):
        def read(*a, **kw):
            if when == "read":
                stop()
            return original_read(*a, **kw)

        def harvest(label):
            if when == "harvest":
                stop()
            on_commit("a" * 40)

        ws.read, ws.harvest = read, harvest
        return ws

    monkeypatch.setattr(turn, "Workspace", workspace)
    if when == "review":
        monkeypatch.setattr(Snapshot, "verify", lambda *_a, **_kw: stop())
    run, changes = turn.drive(**{**args, "lang": lang})
    assert changes == ["a" * 40]
    assert args["ctx"].cancel.is_set()
    assert run.report.get("engine_failure") == "stopped"
    assert run.answer == engine.failure("stopped", lang)
    assert _last_event(capsys)["reason"] == "stopped"


def test_new_project_failure_keeps_explanation_and_honours_consent():
    from birds.harness.agent import Run

    def execute(**kw):
        return Run(answer="Terminé. J’ai créé le projet. Le paquet n’est pas disponible."), []

    req = Obj(atelier_turn=execute, runner_ask=True)
    call = (Obj(cfg=Obj()), req, Obj(), {"token": "p", "words": "crée", "new": True}, "crée", [], "fr", False)
    assert turn.attempt(*call) is None
    req.runner_ask = False
    run = turn.attempt(*call)
    assert run.answer == "Le paquet n’est pas disponible.\n\nAucun fichier n’a été enregistré dans le projet."


def test_steps_follow_previous_chat_actions(scenario, tmp_path):
    from birds.web.backends import ChatRequest, HarnessBackend, RunContext
    from tests.test_web import FakeClient, _Tok, _tool_call

    args, _, _, ws = scenario
    events = []
    ctx = args["ctx"] = RunContext(events.append, threading.Event(), str, time.monotonic() + 240)
    (tmp_path / "notes.txt").write_text("Bonjour")
    model = FakeClient([_tool_call("read_file", path="notes.txt"), "Bonjour"])
    backend = HarnessBackend(model, _Tok(), model="m", workspace=tmp_path)
    backend.run(ChatRequest(messages=[{"role": "user", "content": "Lis notes.txt"}]), ctx)
    assert ctx.next_step == 1
    _stream(ws, [("run_shell_command", {"command": "private-cmd"}, False),
                 ("write_file", {"file_path": "private-path", "content": "body"}, False)], "OK")
    run, _ = turn.drive(**args)
    steps = [e for e in events if e.get("type") == "step"]
    assert [s["index"] for s in steps] == [0, 0, 1, 1, 2, 2]
    assert all(s["info"]["engine"] and s["arguments"] == {} for s in steps[2:])
    assert len(run.steps) == 2 and all(s.info["engine"] for s in run.steps)


@pytest.mark.parametrize("stopped_elsewhere", [True, False])
def test_failed_upload_can_fall_back_before_any_launch(scenario, monkeypatch, capsys, stopped_elsewhere):
    from birds.web import atelier_resume

    args, record, db, ws = scenario
    receipt = args["ctx"].atelier_receipt = atelier_resume.Receipt(db, SECRET, OWNER[5:], "turn12")
    def fail(*a, **kw):
        if stopped_elsewhere:
            assert receipt.stop()
        raise WorkspaceError("down", "private token")

    monkeypatch.setattr(turn.runner, "put_file", fail)
    ws.start = lambda *a, **kw: pytest.fail("nothing uploaded")
    assert turn.drive(**args) is None and not record
    event = _last_event(capsys)
    assert event["stage"] == "upload" and event["outcome"] == ("cancelled" if stopped_elsewhere else "fallback")
    assert not receipt.started and not receipt.read()
    assert args["ctx"].cancel.is_set() is stopped_elsewhere
    assert "private token" not in str(event)


@pytest.mark.parametrize("reason", ["confirmation", "studio", "untrusted"])
def test_policy_fallback_noted_without_private_data(reason, capsys):
    request = Obj(atelier_turn=lambda **kw: pytest.fail("forbidden"), runner_ask=reason == "confirmation",
                  studio="private-studio" if reason == "studio" else None)
    extra = {}
    out = turn.attempt(Obj(cfg=Obj()), request, Obj(), extra, "private-prompt", [], "fr", reason == "untrusted")
    assert out is None and extra == {"atelier_fallback": reason}
    event = _last_event(capsys)
    assert event["reason"] == reason and event["stage"] == "policy" and "private" not in str(event)


def test_stop_during_preparation_cannot_restart_a_classic_run():
    from birds.harness.llm import Cancelled

    ctx = Obj(cancel=threading.Event())
    request = Obj(atelier_turn=lambda **kw: ctx.cancel.set(), runner_ask=False)
    with pytest.raises(Cancelled):
        turn.attempt(Obj(cfg=Obj()), request, ctx, {"token": "p"}, "x", [], "fr", False)


def test_gap_in_the_log_cannot_confirm_success_or_join_unrelated_lines(scenario, capsys):
    args, _, _, ws = scenario
    events, saves = [], []
    args["ctx"].emit = events.append
    # Splicing the two fragments would fabricate a complete command event before the success message.
    opening = '{"type":"assistant","message":{"content":[{"type":"tool_use","id":"t","name":"run_shell_command"'
    closing = ',"input":{"command":"private"}}]}}\n'
    end = json.dumps({"type": "result", "subtype": "success", "result": "Terminé. Tout fonctionne."})
    start = len(opening) + 99
    size = start + len(closing + end)
    pages = iter([dict(text=opening, status="running", next=len(opening), size=len(opening), dropped=0),
                  dict(text=closing + end, status="done", next=size, size=size, dropped=start, exit_code=0)])
    ws.read = lambda *a, **kw: next(pages)
    ws.harvest = saves.append
    run, _ = turn.drive(**args)
    assert run.report["engine_failure"] == "incomplete"
    assert not run.steps and saves == ["Bird Atelier"]
    assert events == [{"type": "workspace", "kind": "private", "state": "preparing"},
                      {"type": "workspace", "kind": "private", "state": "ready", "packages": False, "web_mode": "ask"}]
    assert "journal" in run.answer and "Tout fonctionne" not in run.answer
    event = _last_event(capsys)
    assert event["outcome"] == "failed" and event["reason"] == "incomplete"
    assert "private" not in str([event, run.answer])


def test_eviction_of_already_read_bytes_has_no_effect(scenario):
    args, _, _, ws = scenario
    first = '{"type":"result","subtype":"success",'
    last = '"result":"OK"}'
    size = len(first + last)
    pages = iter([dict(text=first, status="running", next=len(first), size=len(first)),
                  dict(text=last, status="done", next=size, size=size, dropped=len(first), exit_code=0)])
    ws.read = lambda *a, **kw: next(pages)
    run, _ = turn.drive(**args)
    assert run.answer == "OK" and not run.report.get("engine_failure")


@pytest.mark.parametrize("single_page", [True, False])
def test_oversized_stream_event_cannot_hide_a_failure(scenario, monkeypatch, single_page):
    args, _, _, ws = scenario
    monkeypatch.setattr(engine, "STREAM_LINE_MAX", 128)
    oversized = json.dumps({"type": "user", "message": {"content": [
        {"type": "tool_result", "is_error": True, "content": "private log " * 50}]}})
    end = json.dumps({"type": "result", "subtype": "success", "result": "Everything passed"})
    log = oversized + "\n" + end

    def read(*a, offset, **kwargs):
        stop = len(log) if single_page else min(offset + 49, len(log))
        return dict(text=log[offset:stop], status="done", next=stop, size=len(log), exit_code=0)

    ws.read = read
    run, _ = turn.drive(**{**args, "lang": "en"})
    assert run.report["engine_failure"] == "incomplete"
    assert "log is incomplete" in run.answer and "private" not in run.answer and "Everything passed" not in run.answer


@pytest.mark.parametrize("broken_save", [False, True])
def test_final_success_after_lost_steps_is_not_a_verdict(scenario, broken_save):
    args, _, _, ws = scenario
    text = json.dumps({"type": "result", "subtype": "success", "result": "Terminé."})
    ws.read = lambda *a, **kw: dict(text=text, status="done", next=99 + len(text), size=99 + len(text),
                                  dropped=99, exit_code=0)
    if broken_save:
        def fail(*_):
            raise WorkspaceError("sync")
        ws.harvest = fail
    run, _ = turn.drive(**args)
    assert run.report["engine_failure"] == ("save" if broken_save else "incomplete")
    assert "Terminé." not in run.answer


@pytest.mark.parametrize("command", ["npm run build", "node --check app.js", "python3 -m py_compile main.py",
                                     "python3 -m pytest --collect-only", "pytest --version", "pytest -q || node -v"])
def test_a_build_or_test_collection_cannot_attest_to_passing_tests(scenario, command):
    args, _, _, ws = scenario
    _stream(ws, [("run_shell_command", {"command": command}, False)], "All tests passed.")
    run, _ = turn.drive(**{**args, "lang": "en"})
    assert "All tests passed." not in run.answer and run.report["atelier_incomplete"]


@pytest.mark.parametrize("command,verified", [
    ("node --test", True), ("python3 -m unittest discover", True), ("cd app && npm run test:unit", True),
    ("python -m pytest tests/test_calc.py", True), ("pnpm exec vitest run", True), ("./run_tests.sh", True),
    ("python main.py", False), ("node --check test.js", False), ("npm run build", False),
    ("echo pytest", False), ("npm test | tee result", False), ("pytest && echo OK", False),
    ("npm test -- --listTests", False), ("python -m unittest --help", False), ("pytest --collect-only", False),
])
@pytest.mark.parametrize("lang,claim", [("fr", "Les tests unitaires passent."), ("en", "All unit tests passed.")])
def test_unit_verdict_requires_a_test_invocation(scenario, command, verified, lang, claim):
    args, _, _, ws = scenario
    _stream(ws, [("run_shell_command", {"command": command}, False)], claim + " Notes.")
    run, _ = turn.drive(**{**args, "lang": lang})
    assert (claim in run.answer) is verified
    assert bool(run.report.get("atelier_incomplete")) is not verified
    assert run.answer.endswith("Notes.")


@pytest.mark.parametrize("output", ["Ran 0 tests in 0.000s OK", "# tests 0", "ℹ tests 0", "No tests found"])
def test_empty_suite_cannot_attest_to_a_fix_but_a_real_rerun_can(output):
    checks = turn._Checks()
    shell = {"tool": "run_shell_command", "arguments": {"command": "node --test"}}
    for i, preview in enumerate((output, "ℹ tests 5")):
        checks.observe(dict(shell, index=i, status="running"))
        checks.observe(dict(shell, index=i, status="done", info={"work": {"exit": 0}}, preview=preview))
        assert checks.ran_tests is checks.ran_command is bool(i)
        assert checks.empty_suite is not bool(i)
    checks.observe(dict(index=2, tool="edit", status="done"))
    assert not checks.ran_tests


@pytest.mark.parametrize("lang,claim", [("fr", "Tous les tests unitaires passent."), ("en", "All unit tests passed.")])
@pytest.mark.parametrize("failure", [False, True])
@pytest.mark.parametrize("rerun", [False, True])
def test_an_empty_suite_needs_its_own_rerun_even_after_another_suite_succeeds(
        scenario, lang, claim, failure, rerun):
    args, _, _, ws = scenario
    shell = "run_shell_command"
    first = {"command": "node --test", "directory": "private-a"}
    actions = [(shell, first, failure), (shell, first, False),
               (shell, {**first, "directory": "private-b"}, False),
               (shell, {"command": "pytest -q", "directory": "private-a"}, False)]
    if rerun:
        actions.append((shell, {**first, "timeout": 30000, "description": "Recheck"}, False))
    _stream(ws, actions, claim + " Notes.", outputs={1: "# tests 0", 2: "# tests 2", 3: "1 passed", 4: "# tests 3"})
    run, _ = turn.drive(**{**args, "lang": lang})
    assert bool(run.report.get("atelier_incomplete")) is not rerun
    assert (claim in run.answer) is rerun and run.answer.endswith("Notes.")
    assert (("nouvel essai" if lang == "fr" else "on retry") in run.answer) is (rerun and failure)
    if not rerun:
        assert ("aucun test" if lang == "fr" else "no tests") in run.answer
    assert "private-" not in str([run.answer, run.report, run.steps])


@pytest.mark.parametrize("ending", ["stale", "empty", "no_exit", "wrong_type", "timeout"])
def test_a_stale_or_incomplete_test_retry_never_erases_a_failure(ending):
    checks = turn._Checks()
    shell = {"tool": "run_shell_command", "arguments": {"command": "pytest", "directory": "private-dir"}}
    checks.observe(dict(shell, index=0, status="running"))
    checks.observe(dict(shell, index=0, status="error", info={"work": {"exit": 1}}))
    checks.observe(dict(shell, index=1, status="running"))
    if ending == "stale":
        checks.observe(dict(index=2, tool="edit", status="running"))
        checks.observe(dict(index=2, tool="edit", status="done"))
    exit_code = {"no_exit": None, "wrong_type": False}.get(ending, 0)
    checks.observe(dict(shell, index=1, status="done", info={"work": {"exit": exit_code}},
                        code="timeout" if ending == "timeout" else None,
                        preview="no tests ran" if ending == "empty" else "1 passed"))
    assert not checks.recovered and len(checks.failures) == 1 and not checks.ran_tests
    assert "private-dir" not in repr(vars(checks))
    checks.observe(dict(shell, index=3, status="running"))
    checks.observe(dict(shell, index=3, status="done", info={"work": {"exit": 0}}, preview="1 passed"))
    assert checks.ran_tests and checks.recovered and not checks.failures and not checks.empty_suite


def test_a_parallel_success_started_before_empty_discovery_is_not_a_rerun():
    checks = turn._Checks()
    shell = {"tool": "run_shell_command", "arguments": {"command": "npm test"}}
    for i in range(2):
        checks.observe(dict(shell, index=i, status="running"))
    for i, text in enumerate(("No test files found, exiting with code 0", "1 passed")):
        checks.observe(dict(shell, index=i, status="done", info={"work": {"exit": 0}}, preview=text))
    assert checks.empty_suite and not checks.pending
    checks.observe(dict(shell, index=2, status="running"))
    checks.observe(dict(shell, index=2, status="done", info={"work": {"exit": 0}}, preview="1 passed"))
    assert checks.ran_tests and not checks.empty_suite


@pytest.mark.parametrize("command", ["pytest || node --test", "true || pytest", "python3 -m unittest; pytest",
                                     "pytest | npm test", "node --test & pytest", "pytest --setup-plan",
                                     "pytest --collectonly", "vitest list", "python3 -B -m py_compile src.py",
                                     "npx tsc --noEmit", "npm run test -- --showConfig", "pytest --fixtures"])
def test_masked_tests_or_compilation_do_not_attest_to_test_success(scenario, command):
    args, _, _, ws = scenario
    _stream(ws, [("run_shell_command", {"command": command}, False)], "Tous les tests passent.")
    run, _ = turn.drive(**args)
    assert run.report.get("atelier_incomplete") and "Tous les tests passent." not in run.answer


@pytest.mark.parametrize("command", ["npm run build && npm test", "npm ci && npm test", "cd app && pytest -q",
                                     "node --test 2>&1", "pytest -k 'test_alpha or test_beta'"])
def test_foreground_test_after_a_successful_prerequisite_still_counts(scenario, command):
    args, _, _, ws = scenario
    _stream(ws, [("run_shell_command", {"command": command}, False)], "Les tests unitaires passent.")
    run, _ = turn.drive(**args)
    assert "Les tests unitaires passent." in run.answer and not run.report.get("atelier_incomplete")


@pytest.mark.parametrize("command", ["pytest || true", "python3 -m pytest | tail -1", "pytest; npm run build"])
def test_a_masked_retry_cannot_borrow_a_previous_suites_result(scenario, command):
    args, _, _, ws = scenario
    _stream(ws, [("run_shell_command", {"command": "node --test"}, False),
                 ("run_shell_command", {"command": command}, False)], "All unit tests passed.")
    run, _ = turn.drive(**{**args, "lang": "en"})
    assert run.report.get("atelier_incomplete") and "All unit tests passed." not in run.answer


@pytest.mark.parametrize("lang,claim", [
    ("en", "All unit tests passed."), ("fr", "Tous les tests unitaires passent."),
    ("en", "All 12 unit tests passed."), ("fr", "Les 12 tests unitaires passent."),
    ("en", "12/12 tests passed."), ("fr", "12 tests ont réussi."),
])
def test_failure_cannot_be_hidden_by_a_filename_or_test_count(scenario, lang, claim):
    args, _, _, ws = scenario
    before = "See `example.py`." if lang == "en" else "Voir `example.py`."
    _stream(ws, [("run_shell_command", {"command": "pytest"}, True),
                 ("run_shell_command", {"command": "npm test"}, False)], f"{before} {claim} Notes.")
    run, _ = turn.drive(**{**args, "lang": lang})
    assert run.report["atelier_incomplete"] and claim not in run.answer
    assert run.answer.endswith(f"{before} Notes.")


@pytest.mark.parametrize("answer", ["Example `Text. All tests passed. More.`", "Before. 1/5 tests passed.",
                                    "Example ``Text. 12 tests passed. Another `example`.``"])
def test_an_inline_example_or_a_partial_result_is_not_a_blanket_claim(answer):
    assert turn._without_verdict(answer, unsaved=False, only_unverified=True) == answer


@pytest.mark.parametrize("lang,claim", [("fr", "Les tests unitaires passent."), ("en", "All unit tests passed.")])
@pytest.mark.parametrize("summary,empty", [("Ran 0 tests in 0.000s", True), ("Ran 10 tests in 0.001s", False)])
def test_empty_suite_after_a_long_header_is_retained_without_forwarding_the_output(scenario, lang, claim, summary, empty):
    args, _, _, ws = scenario
    events = []
    args["ctx"].emit = events.append
    long_text = ("word " * engine.PREVIEW) + "private-output " + summary
    _stream(ws, [("run_shell_command", {"command": "python3 -m unittest"}, False)], claim,
            outputs={0: long_text})
    run, _ = turn.drive(**{**args, "lang": lang})
    assert bool(run.report.get("atelier_incomplete")) is empty and (claim in run.answer) is not empty
    exposed = str([events, run.steps, run.answer, run.report])
    assert "private-output" not in exposed and "empty_suite" not in exposed and summary not in exposed


@pytest.mark.parametrize("lang,claim", [("fr", "Tous les tests unitaires passent."), ("en", "All unit tests passed.")])
@pytest.mark.parametrize("command,unresolved,passing", [
    ("pytest -q", "1 skipped in 0.02s", "1 passed in 0.02s"),
    ("python3 -m unittest", "Ran 2 tests in 0.03s\n\nOK (skipped=2)", "Ran 2 tests in 0.03s\n\nOK"),
    ("node --test", "# tests 3\n# pass 2\n# fail 1\n# skipped 0", "# tests 3\n# pass 3\n# fail 0\n# skipped 0"),
])
@pytest.mark.parametrize("long_header", [False, True])
@pytest.mark.parametrize("ending", ["alone", "unrelated", "retry"])
def test_atelier_zero_exit_needs_a_healthy_same_scope_retry(
        scenario, capsys, lang, claim, command, unresolved, passing, long_header, ending):
    args, _, _, ws = scenario
    events = []
    args["ctx"].emit = events.append
    shell = "run_shell_command"
    target = {"command": command, "directory": "private-suite-scope"}
    header = ("row " * engine.PREVIEW if long_header else "") + "private-suite-output\n"
    assert (len(header) > engine.PREVIEW) is long_header
    # Successful shell steps intentionally carry no explicit status line in the private CLI.
    actions = [(shell, target, False)]
    outputs = {0: header + unresolved}
    if ending != "alone":
        actions.extend([(shell, {**target, "directory": "private-other-scope"}, False),
                        (shell, {"command": "npm test", "directory": target["directory"]}, False)])
        outputs.update({1: header + passing, 2: "1 passed"})
    if ending == "retry":
        actions.append((shell, {**target, "timeout": 30000}, False))
        outputs[3] = header + passing
    _stream(ws, actions, claim + " Notes.", outputs=outputs)
    run, _ = turn.drive(**{**args, "lang": lang})
    captured = capsys.readouterr()
    exposed = str([events, run.steps, run.answer, run.report, captured.out, captured.err])
    for needle in ("private-suite-", "private-other-scope", "suite_issue", "empty_suite", unresolved, passing):
        assert needle not in exposed
    assert len(run.steps) == len(actions)
    assert (claim in run.answer) is (ending == "retry")
    assert bool(run.report.get("atelier_incomplete")) is (ending != "retry")
    assert run.answer.endswith("Notes.")


@pytest.mark.parametrize("reason", ["skipped", "conflict"])
@pytest.mark.parametrize("stale", [False, True])
def test_inflight_or_stale_pass_does_not_clear_new_suite_issue(reason, stale):
    checks = turn._Checks()
    shell = {"tool": "run_shell_command", "arguments": {"command": "node --test"}}
    checks.observe(dict(shell, index=0, status="running"))
    if not stale:
        checks.observe(dict(shell, index=1, status="running"))
    checks.observe(dict(shell, index=0, status="done", info={"work": {"exit": 0, "suite_issue": reason}}))
    if stale:
        checks.observe(dict(shell, index=1, status="running"))
        checks.observe(dict(index=2, tool="edit", status="done"))
    checks.observe(dict(shell, index=1, status="done", info={"work": {"exit": 0}}))
    assert checks.unresolved_suite and not checks.empty_suite
    assert "Tests to verify" in checks.notice("en")
    assert "Tests à vérifier" in checks.notice("fr")
    checks.observe(dict(shell, index=3, status="running"))
    checks.observe(dict(shell, index=3, status="done", info={"work": {"exit": 0}}))
    assert checks.ran_tests and not checks.unresolved_suite
