"""Regression cases for classic code turns. Script the model and runner, keep the real loop and Git store."""

import json

import pytest

from birds.canvas import work
from birds.canvas import work_evidence as evidence
from birds.web import canvas_work, codegit_web
from tests import test_code_loops as scenarios
from tests.test_code_loops import RUNNER, call, fake_runs, loop_for

project = scenarios.project
_no_background = scenarios._no_background


def _script(project, tmp_path, monkeypatch, *, edit=False, end_gates=2, first_ok=False):
    outcomes = iter([
        {"exit_code": 0, "stdout": "ok"} if first_ok else {"exit_code": 1, "stdout": "not ok 1 - cart"},
        {"exit_code": 0, "stdout": "/app"},
        {"exit_code": 0, "stdout": "# tests 1\n# pass 1"},
    ])
    ran = fake_runs(monkeypatch, lambda _: next(outcomes))
    store, token, _ = project
    texts = [call("project_run", command="node --test"), call("project_run", command="pwd")]
    if edit:
        texts.append(call("project_edit", path="js/app.js", edits=[{"old": "200", "new": "201"}], message="Edit"))
    texts.extend(["Tous les tests passent.", "Terminé." if edit else "Le contrôle reste à faire."])
    loop, msgs, llm = loop_for(store, token, texts, tmp_path, policy=work.WorkPolicy(end_gates=end_gates), cfg_kw=RUNNER)
    return loop, loop.run(msgs), ran, llm


def test_a_successful_pwd_does_not_settle_a_failed_test(project, tmp_path, monkeypatch):
    loop, run, ran, llm = _script(project, tmp_path, monkeypatch)
    assert len(ran) == 2 and len(llm.seen) == 4
    assert run.stop_reason == "answer" and run.answer == "Le contrôle reste à faire."
    assert run.report["work"]["open_checks"] == 1
    assert "node --test (échec)" in loop._state_lines({}, "fr")
    assert "node --test (échec)" in work.check_line(loop.project, "fr")
    assert "passes" not in work.check_line(loop.project, "en")
    report = canvas_work.verified_lines(loop.project, loop.head(), "en", page=False)
    assert any("node --test (failed)" in line for line in report)


@pytest.mark.parametrize("first_ok", [False, True])
def test_an_edit_rechecks_the_suite_instead_of_the_probe(project, tmp_path, monkeypatch, first_ok):
    loop, run, ran, _ = _script(project, tmp_path, monkeypatch, edit=True, first_ok=first_ok)
    assert len(ran) == 3 and loop.project["last_run"]["command"] == "node --test"
    assert [s.arguments for s in run.steps if s.info.get("gate")] == [{"command": "node --test"}]
    assert loop.project["last_run"]["head"] == loop.head()
    assert run.report["work"]["open_checks"] == 0
    assert evidence.summary(loop.project, loop.head(), "en") == ""


def test_execution_budget_still_wins_but_status_is_not_lost(project, tmp_path, monkeypatch):
    loop, run, ran, llm = _script(project, tmp_path, monkeypatch, edit=True, end_gates=0)
    assert len(ran) == 2 and len(llm.seen) == 4 and run.report["work"]["open_checks"] == 1
    assert "earlier revision" in evidence.summary(loop.project, loop.head(), "en")


@pytest.mark.parametrize(("lang", "claim", "label"), [
    ("fr", "Tous les tests passent.", "échec"), ("en", "All tests passed.", "failed"),
])
def test_web_answer_strips_false_verdicts_but_retains_code(project, tmp_path, monkeypatch, lang, claim, label):
    loop, run, _, _ = _script(project, tmp_path, monkeypatch, end_gates=0)
    monkeypatch.setattr(codegit_web, "STORE", project[0])
    loop.extra["reasked"] = True
    loop.project["base"] = loop.head()
    run.answer = f"{claim}\n\n```\n{claim}\n```"
    answer = canvas_work.finish(run, loop, None, lang).answer
    assert answer.count(claim) == 1 and f"```\n{claim}\n```" in answer
    assert f"node --test ({label})" in answer


def test_failed_suite_survives_real_context_reduction_without_a_model_summary(project, tmp_path, monkeypatch):
    store, token, repo = project
    data = "".join(f"const value_{i} = compute({i}, 'padding padding padding padding');\n" for i in range(230))
    repo.commit({"data.js": data.encode()}, "Import")
    reads = iter([call("project_read", path="data.js", from_line=i, to_line=i + 115) for i in range(1, 101, 5)])
    label = "node --test (échec)"

    def reply(prompt):
        if "résumé de passation" in prompt[-3000:]:
            return ""
        return "Contrôle à reprendre." if label in prompt else next(reads, "Fin.")

    outputs = iter([{"exit_code": 1, "stdout": "not ok 1 - cart"}, {"exit_code": 0, "stdout": "/app"}])
    ran = fake_runs(monkeypatch, lambda _: next(outputs))
    texts = [call("project_run", command="node --test"), call("project_run", command="pwd")] + [reply] * 40
    loop, messages, _ = loop_for(store, token, texts, tmp_path, window=8000, cfg_kw=RUNNER)
    loop.agent.cfg.max_tokens = 2000
    run = loop.run(messages)
    assert run.report["work"]["compactions"] >= 1 and run.report["work"]["open_checks"] == 1
    assert len(ran) == 2 and run.answer == "Contrôle à reprendre."
    assert any(label in m["content"] for m in run.messages if m["role"] == "user")


def _observe(st, command="pytest -q", directory="", *, ok=True, head="r1", output="", **extra):
    args = {"command": command, "directory": directory}
    receipt = {**args, "ok": ok, "complete": True, "exit": 0 if ok else 1, "head": head, **extra}
    evidence.observe(st, args, receipt, output)
    return receipt


def test_exact_scope_survives_json_handoff_and_rejects_non_results():
    st = {}
    _observe(st, directory="app", ok=False)
    st = json.loads(json.dumps(st))
    _observe(st, directory="other")
    _observe(st, command="pytest -q tests/test_other.py", directory="app")
    assert len(evidence.pending(st, "r1")) == 1
    assert evidence.retry(st, "r2", subdirectories=False) is None
    assert evidence.retry(st, "r2", subdirectories=True)["directory"] == "app"
    _observe(st, directory="app", output="collected 0 items")
    assert "no tests run" in evidence.summary(st, "r1", "en")
    for option in ({"unverified": True}, {"timed_out": True}, {"complete": False}, {"exit": False}):
        _observe(st, directory="app", **option)
        assert "unconfirmed" in evidence.summary(st, "r1", "en")
    _observe(st, directory="app")
    assert not evidence.pending(st, "r1")
    assert len(evidence.pending(st, "r2")) == 3


@pytest.mark.parametrize("command", [
    "pwd", "npm test", "python3 update.py", "node --test && echo x >> notes", "pytest | cat",
    "pytest --junitxml=out.xml", "pytest -p custom", "pytest; printf hi", "pytest > report.txt",
    "python -m pytest $(pwd)", "pytest\ncat app.py", "node --test --eval hello", "pytest ../../other.py",
])
def test_no_automatic_dispatch_of_arbitrary_commands(command):
    st = {}
    st["last_run"] = _observe(st, command)
    loop = work.Loop(None, {"project_run": object()}, work.WorkPolicy(), project=st, head=lambda: "r2")
    action = loop._gate({"gates": 0}, "")
    assert not action or action[0] != "rerun"


def test_overflow_is_bounded_and_never_looks_clean():
    st = {}
    for i in range(40):
        _observe(st, command=f"pytest t{i}.py", ok=i > 0, output="private output" * 100)
    assert len(st["check_evidence"]) == evidence.MAX_CHECKS
    assert "private output" not in json.dumps(st)
    assert "incomplete tracking" in evidence.summary(st, "r1", "en")
    assert "failed" in evidence.summary(st, "r1", "en")


def test_browser_gets_the_final_slot_and_ask_mode_never_queues_a_command():
    st = {}
    st["last_run"] = _observe(st, ok=False)
    tools = {"project_run": object(), "check_page": object()}
    loop = work.Loop(None, tools, work.WorkPolicy(end_gates=1), project=st, head=lambda: "r2", extra={"page": True})
    assert loop._gate({"gates": 0}, "") == ("check", "")
    loop.extra["page"] = False
    loop.policy.ask_runs = True
    assert loop._gate({"gates": 0}, "")[0] == "note"
    loop.policy.ask_runs = False
    loop.policy.tainted = True
    assert loop._gate({"gates": 0}, "")[0] == "note"
    loop.policy.tainted = False
    assert loop._gate({"gates": 0}, "") == ("rerun", "pytest -q")


@pytest.mark.parametrize("extra", [
    {"head": None}, {"directory": "/absolute"}, {"directory": "../other"}, {"exit": None},
    {"timed_out": True}, {"unverified": True}, {"complete": False}, {"background": True}, {"empty_suite": True},
])
def test_incomplete_or_unscoped_legacy_receipts_are_never_replayed(extra):
    st = {"last_run": _observe({}, **extra)}
    loop = work.Loop(None, {"project_run": object()}, work.WorkPolicy(), project=st, head=lambda: "r2")
    action = loop._gate({"gates": 0}, "")
    assert not action or action[0] != "rerun"

@pytest.mark.parametrize("command", [
    "env pytest -q",
    "env NODE_ENV=qa node --test",
    "env TZ= LANG=en_US.UTF-8 python3 -m pytest -q",
    "env\tRUN_MODE=alpha9\tPATH=/bin:/usr/bin pytest -q test_cart.py",
])
def test_plain_env_checks_are_recognized_but_never_replayed(command):
    st = {}
    receipt = _observe(st, command, ok=False)
    _observe(st, "pwd")
    assert evidence.pending(st, "r1")[0]["status"] == "failed"
    assert not evidence.replayable(receipt)
    assert evidence.retry(st, "r2", subdirectories=True) is None
    receipt = _observe(st, command)
    assert not evidence.pending(st, "r1")
    assert evidence.pending(st, "r2")[0]["status"] == "ok"
    assert not evidence.replayable(receipt)
    assert evidence.retry(st, "r2", subdirectories=True) is None
    st["last_run"] = receipt
    loop = work.Loop(None, {"project_run": object()}, work.WorkPolicy(), project=st, head=lambda: "r2")
    assert loop._gate({"gates": 0}, "")[0] == "note"


def test_env_assignment_is_part_of_identity_but_never_stored_in_the_ledger():
    st = {}
    cmd = "env FLAG=specimen77 node --test"
    _observe(st, cmd, directory="app", ok=False, output="specimen77")
    _observe(st, "env FLAG=specimen78 node --test", directory="app")
    _observe(st, "env node --test", directory="app")
    _observe(st, cmd, directory="other")
    _observe(st, "node --test", directory="app")
    assert len(st["check_evidence"]) == 5
    assert len(evidence.pending(st, "r1")) == 1
    assert "specimen" not in json.dumps(st)
    assert "FLAG" not in evidence.summary(st, "r1", "en")
    _observe(st, cmd, directory="app")
    assert not evidence.pending(st, "r1")


@pytest.mark.parametrize("suffix", [
    " | cat", " && true", "; echo ok", " || true", " $(printf ok)", " $ARGS", "\npwd", " > output",
])
def test_wrapped_shell_syntax_cannot_produce_a_pass_or_trigger_a_replay(suffix):
    st = {}
    receipt = _observe(st, "env MODE=sample22 pytest -q" + suffix)
    assert evidence.pending(st, "r1")[0]["status"] == "unknown"
    assert "sample22" not in json.dumps(st)
    assert not evidence.replayable(receipt)
    assert evidence.retry(st, "r2", subdirectories=True) is None


@pytest.mark.parametrize("command", [
    "env FLAG=${MODE:-other} pytest", "env FLAG=$(pwd) pytest", "env -i pytest", "env 'FLAG=abc' pytest",
    "env MODE=qa pytest --collect-only", "env MODE=qa pwd", "env MODE=qa", "envx node --test",
])
def test_other_env_invocations_are_excluded(command):
    st = {}
    receipt = _observe(st, command)
    assert not st.get("check_evidence")
    assert not evidence.replayable(receipt)


@pytest.mark.parametrize("command", ["pwd", "ls -la", "python --version", "", "true"])
def test_probe_after_writing_is_not_verification(command):
    st = {"made": ["r3"], "last_run": {"command": command, "head": "r3", "ok": True} if command else {}}
    loop = work.Loop(None, {"project_run": object()}, work.WorkPolicy(), project=st, head=lambda: "r3")
    mem = {"gates": 0}
    assert loop._gate(mem, "")[0] == "note"
    assert loop._gate(mem, "") is None
    assert loop._gate({"gates": 0}, "budget") is None
    st["last_run"] = {"command": "python verify.py", "head": "r3", "ok": True}
    assert loop._gate({"gates": 0}, "") is None


def test_reconnect_reminder_expires_on_the_next_edit():
    st = {"made": ["abc"], "head": "abc"}
    loop = work.Loop(None, {"project_run": object()}, work.WorkPolicy(), project=st, head=lambda: st["head"])
    mem = {"gates": 0, "artifact_reminder_head": "abc"}
    assert loop._gate(mem, "") is None
    st["head"] = "xyz"
    assert loop._gate(mem, "")[0] == "note"


@pytest.mark.parametrize(("lang", "early", "late"), [
    ("fr", "réfuter", "Aucune modification"),
    ("en", "falsify", "No saved change"),
])
@pytest.mark.parametrize("limit", [12, 40])
def test_review_exactly_two_opportunities_across_resume(lang, early, late, limit):
    mem = {}
    seen = []
    for step in range(limit + 1):
        note = evidence.review({}, mem, lang, step, limit)
        if note:
            seen.append((step, note))
            mem = json.loads(json.dumps(mem))
            assert not evidence.review({}, mem, lang, step, limit)
    assert [step for step, _ in seen] == [3, limit - 5]
    assert early in seen[0][1] and late in seen[1][1]
    assert not evidence.review({}, mem, lang, limit + 7, limit + 12)


def test_review_short_run_never_prompts_or_consumes_a_reminder():
    mem = {}
    assert not any(evidence.review({}, mem, "en", step, 11) for step in range(12))
    assert mem == {}


@pytest.mark.parametrize(("ok", "head", "expected"), [
    (False, "r2", "pytest (failed)"),
    (True, "r1", "pytest (earlier revision)"),
    (True, "r2", "boundary case"),
])
def test_review_saved_change_uses_current_test_evidence_after_pwd(ok, head, expected):
    project = {"made": ["r2"], "head": "r2"}
    _observe(project, "pytest -q private_case.py", ok=ok, head=head, output="private_output")
    project["last_run"] = _observe(project, "pwd", head="r2")
    before = json.dumps(project, sort_keys=True)
    mem = {}
    assert not evidence.review(project, mem, "en", 3, 12)
    note = evidence.review(project, mem, "en", 7, 12)
    assert expected in note
    assert "private_" not in note
    assert json.dumps(project, sort_keys=True) == before


def test_review_failed_unclassified_command_asks_for_diagnosis_without_replaying_it():
    project = {"made": ["r1"], "head": "r1", "last_run": {"ok": False, "command": "custom-check private_input"}}
    note = evidence.review(project, {}, "fr", 7, 12)
    assert "Diagnostique" in note and "private_input" not in note


_TRACE = 'Traceback (most recent call last):\n  File "data.py", line 7\nKeyError: SECRET_LITERAL\n'


@pytest.mark.parametrize("ok", [True, False])
@pytest.mark.parametrize("lang", ["fr", "en"])
def test_script_error_remains_visible_after_probe_without_replaying_script(ok, lang):
    cmd = "python3 -c 'print(SECRET_LITERAL)' ; pwd"
    st = {}
    _observe(st, cmd, ok=ok, output=_TRACE)
    st = json.loads(json.dumps(st))
    assert "SECRET_LITERAL" not in json.dumps(st)
    assert not evidence.pending(st, "r1") and not evidence.retry(st, "r2", subdirectories=True)
    st["last_run"] = _observe(st, "pwd")
    loop = work.Loop(None, {"project_run": object()}, work.WorkPolicy(), lang, project=st, head=lambda: "r1")
    mem = {"gates": 0}
    action, message = loop._gate(mem, "")
    assert action == "note" and "Python" in message and "SECRET_LITERAL" not in message
    assert (("zero" if lang == "en" else "nul") in message) == ok
    assert loop._gate(mem, "") is None
    _observe(st, cmd, directory="other")
    _observe(st, cmd, timed_out=True)
    _observe(st, "python3 different.py")
    assert evidence.diagnostic(st, lang)
    _observe(st, cmd, head="r2")
    assert not evidence.diagnostic(st, lang)


@pytest.mark.parametrize("cmd,output", [
    ("cat report.log", _TRACE), ("python tool.py", "KeyError: x"), ("python tool.py", "Traceback (most recent call last):"),
    ("python -m pytest", _TRACE), ("python3 x.py", "12 passed"), ("python_version", _TRACE),
])
def test_incidental_text_does_not_create_script_advisory(cmd, output):
    project = {}
    _observe(project, cmd, output=output)
    assert not evidence.diagnostic(project, "en")


def test_untrusted_or_unconfirmed_receipts_do_not_trigger_script_prompt():
    st = {}
    _observe(st, "python3 x.py", output=_TRACE, complete=False)
    assert not evidence.diagnostic(st, "en")
    _observe(st, "python3 x.py", output=_TRACE)
    st["last_run"] = _observe(st, "pwd")
    for policy in (work.WorkPolicy(tainted=True), work.WorkPolicy(ask_runs=True)):
        loop = work.Loop(None, {"project_run": object()}, policy, project=st, head=lambda: "r1")
        assert loop._gate({"gates": 0}, "") is None



@pytest.mark.parametrize("cmd,positive", [
    ("env FLAGS=$SPECIMEN pytest -q", "== 19 passed, 1 warning in 2.1s =="),
    ("FLAGS=${SPECIMEN} CI=1 python3 -m pytest", "2 passed"),
    ("env MODE=x FLAGS=$SPECIMEN node --test", "# tests 10\n# pass 10\n# fail 0"),
])
def test_dynamic_scope_requires_positive_test_summary_and_never_replays(cmd, positive):
    state = {}
    _observe(state, cmd, ok=False)
    _observe(state, "pwd")
    _observe(state, cmd.replace("SPECIMEN", "OTHER"), output=positive)
    assert [r["status"] for r in evidence.pending(state, "r1")] == ["failed"]
    for output in ("", "ok", "0 passed", positive + "\n1 failed", positive + "\n# fail 1"):
        _observe(state, cmd, output=output)
        assert evidence.pending(state, "r1")[0]["status"] == "unknown"
    receipt = _observe(state, cmd, output=positive)
    assert not evidence.pending(state, "r1")
    assert len(evidence.pending(state, "r2")) == 2
    assert "SPECIMEN" not in json.dumps(state)
    assert not evidence.replayable(receipt)
    assert not evidence.retry(state, "r2", subdirectories=True)


@pytest.mark.parametrize("command", ["CI=true pytest -q", "env MODE=$SPECIMEN pytest", "pytest"])
def test_background_receipt_cannot_clear_a_failed_check(command):
    state = {}
    _observe(state, command, ok=False)
    _observe(state, command, output="1 passed", background=True)
    assert evidence.pending(state, "r1")[0]["status"] == "failed"


@pytest.mark.parametrize("kind", ["SyntaxError", "IndentationError", "TabError"])
def test_python_compile_error_is_advisory_only(kind):
    state = {}
    cmd = "python3 -c 'if :' ; true"
    msg = f'  File "<string>", line 1\n    if :\n       ^\n{kind}: bad syntax PRIVATE'
    _observe(state, cmd, output=msg)
    _observe(state, "pwd")
    assert "exception" in evidence.diagnostic(state, "fr")
    assert "zero exit status" in evidence.diagnostic(state, "en")
    assert "PRIVATE" not in json.dumps(state)
    assert not evidence.pending(state, "r1") and not evidence.retry(state, "r2", subdirectories=True)
    _observe(state, cmd, output="SyntaxError: expected")
    assert not evidence.diagnostic(state, "en")


_NODE_CRASH = ("TypeError: PRIVATE_OUTPUT\n    at main (/app/index.js:2:3)\n"
               "    at runScriptInThisContext (node:internal/vm:219:10)\n\nNode.js v22.1.0\n")


@pytest.mark.parametrize("cmd", [
    "node app.js ; pwd", "env MODE=PRIVATE_ARG /usr/bin/node app.mjs || true",
    "node --check file.js; echo ready", "cd app && node check.cjs; pwd",
])
def test_node_diagnostic_is_private_bounded_and_never_replayed(cmd):
    state = {}
    receipt = _observe(state, cmd, output=_NODE_CRASH)
    state = json.loads(json.dumps(state))
    assert "PRIVATE" not in json.dumps(state) and "app/" not in json.dumps(state)
    assert "Node.js" in evidence.diagnostic(state, "fr")
    assert "zero exit status" in evidence.diagnostic(state, "en")
    assert not evidence.pending(state, "r1") and not evidence.summary(state, "r1", "fr")
    assert not evidence.replayable(receipt) and not evidence.retry(state, "r2", subdirectories=True)
    state["last_run"] = _observe(state, "pwd")
    for policy in (work.WorkPolicy(tainted=True), work.WorkPolicy(ask_runs=True)):
        loop = work.Loop(None, {"project_run": object()}, policy, project=state, head=lambda: "r2")
        assert loop._gate({"gates": 0}, "") is None
    loop = work.Loop(None, {"project_run": object()}, work.WorkPolicy(), "en", project=state, head=lambda: "r2")
    mem = {"gates": 0}
    action, note = loop._gate(mem, "")
    assert action == "note" and "Node.js" in note and "PRIVATE" not in note
    assert loop._gate(mem, "") is None
    _observe(state, "node different.js")
    _observe(state, cmd, directory="other")
    _observe(state, cmd, timed_out=True)
    assert evidence.diagnostic(state, "en")
    _observe(state, cmd, head="r2")
    assert not evidence.diagnostic(state, "en")


@pytest.mark.parametrize("cmd,output", [
    ("node app.js", "TypeError: expected"),
    ("node app.js", "SyntaxError: expected\nNode.js v22.1.0"),
    ("node app.js", _NODE_CRASH.split("Node.js")[0]),
    ("node app.js", _NODE_CRASH.split("\n", 1)[1]),
    ("node app.js", "1 passed\nNode.js v22.1.0"),
    ("node --test", _NODE_CRASH + "# tests 1\n# pass 1\n# fail 0"),
    ("node --no-warnings --test app.js", _NODE_CRASH),
    ("cat fixtures.log", _NODE_CRASH), ("echo node app.js", _NODE_CRASH),
    ("npm test", _NODE_CRASH), ("node_modules/tool.js", _NODE_CRASH),
])
def test_node_advisory_requires_runtime_evidence_outside_suites(cmd, output):
    state = {}
    _observe(state, cmd, output=output)
    assert not evidence.diagnostic(state, "en")
    assert not evidence.pending(state, "r1")


@pytest.mark.parametrize("invalid", [
    {"complete": False}, {"timed_out": True}, {"unverified": True},
    {"exit": None}, {"head": None}, {"background": True},
])
def test_unconfirmed_node_run_cannot_trigger_a_warning(invalid):
    state = {}
    _observe(state, "node app.js; pwd", output=_NODE_CRASH, **invalid)
    assert not evidence.diagnostic(state, "en")


def test_node_and_python_share_a_single_bounded_advisory():
    state = {}
    _observe(state, "python3 sample.py", output=_TRACE)
    for i in range(50):
        _observe(state, f"node private{i}.js", output=_NODE_CRASH, ok=False)
    assert len(json.dumps(state)) < 200 and "private" not in json.dumps(state)
    assert "Node.js" in evidence.diagnostic(state, "en")
    assert "zero" not in evidence.diagnostic(state, "en")
    _observe(state, "python3 sample.py")
    assert evidence.diagnostic(state, "en")
    _observe(state, "node private49.js")
    assert not evidence.diagnostic(state, "en")


@pytest.mark.parametrize("flags,script,expected", [
    ([], "throw new Error('PRIVATE_OUTPUT')", True),
    ([], "void missingVariable", True),
    (["--input-type=module"], "throw new TypeError('PRIVATE_OUTPUT')", True),
    (["--check"], "const broken = ;", True),
    ([], "console.error(new Error('logged, not thrown').stack)", False),
    ([], "console.log('SyntaxError: example')", False),
    ([], "console.log(42)", False),
])
def test_local_node_script_masked_by_successful_process(flags, script, expected):
    import os
    import shutil
    import subprocess

    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js unavailable")
    # Only fixed local fixtures, never commands or parameters supplied by the agent.
    cmd = "node " + " ".join([*flags, "-"]) + "; pwd"
    run = subprocess.run(["/bin/sh", "-c", cmd], input=script, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True, timeout=10,
                         env={"PATH": os.path.dirname(node), "NO_COLOR": "1"})
    assert run.returncode == 0
    state = {}
    _observe(state, cmd, output=run.stdout)
    assert bool(evidence.diagnostic(state, "en")) is expected
    assert "PRIVATE_OUTPUT" not in json.dumps(state)
