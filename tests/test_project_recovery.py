"""Automatic project recovery after a technical interruption, including the side-effect boundary."""

import json
import threading

import pytest

from birds.canvas import work
from birds.canvas.gitrepo import GitError
from birds.harness import reflexion
from birds.harness.agent import Hooks
from birds.harness.llm import EndpointError
from birds.web import canvas_work
from tests.test_work_loop import SECRET, call, fake_runner, loop_for, project  # noqa: F401
from tests.test_work_new_project import Ctx, Req, agent_for, plan, store  # noqa: F401

APPEND = call("project_write", path="calc.py", content="# unique\n", append=True, message="Ajout")
COMMAND = call("project_run", command="python -c 'print(42)'")
STYLE = call("project_write", path="style.css", content="body { color: blue }", message="Style")


def disconnect(llm, *, cancel=None, at=2):
    generate = llm.generate
    calls = []

    def interrupted(*a, **kw):
        calls.append(True)
        if len(calls) == at:
            if cancel is not None:
                cancel.set()
            raise EndpointError("unreachable", "provider failure")
        return generate(*a, **kw)

    llm.generate = interrupted
    return calls


def through_pause(loop, messages):
    first = loop.run(messages)
    assert first.stop_reason == "continue" and first.state and not first.state["queue"]
    state = json.loads(json.dumps(first.state))
    loop.policy = work.WorkPolicy.load(state["policy"])
    return loop.run(resume=state)


def test_repeated_append_is_not_saved_twice_on_reconnect(project, tmp_path):  # noqa: F811
    projects, token, repo = project
    loop, messages, llm = loop_for(projects, token, [APPEND, APPEND.replace("Ajout", "Suite"), "Fini."], tmp_path)
    disconnect(llm)
    final = through_pause(loop, messages)
    assert final.answer == "Fini."
    assert repo.files_at()["calc.py"].count(b"# unique") == 1
    assert final.report["work"]["writes"] == 1
    assert len(final.usage) == 3


@pytest.mark.parametrize("changed", [False, True])
def test_command_is_preserved_and_can_check_a_new_revision(project, tmp_path, fake_runner, changed):  # noqa: F811
    projects, token, _ = project
    retry = STYLE + "\n" + COMMAND if changed else COMMAND
    loop, messages, llm = loop_for(projects, token, [COMMAND, retry, "Fini."], tmp_path)
    disconnect(llm)
    final = through_pause(loop, messages)
    assert final.answer == "Fini."
    assert len(fake_runner.calls) == (2 if changed else 1)
    assert final.report["work"]["runs"] == len(fake_runner.calls)


@pytest.mark.parametrize("twice", [False, True])
def test_silent_step_with_work_left_gets_one_next_step(project, tmp_path, twice):  # noqa: F811
    projects, token, repo = project
    policy = work.WorkPolicy(end_gates=0)
    loop, messages, llm = loop_for(projects, token, ["", "" if twice else STYLE, "Fini."], tmp_path, policy=policy)
    loop.project["todos"] = [{"text": "Créer le style", "status": "in_progress"}]
    final = loop.run(messages)
    if twice:
        assert final.stop_reason == "empty_output" and final.answer == reflexion.EMPTY_RESULT["fr"]
        assert len(llm.prompts) == 2
    else:
        assert final.answer == "Fini." and "style.css" in repo.files_at()
        assert len(llm.prompts) == 3


def test_explicit_cancel_takes_priority_over_recovery(project, tmp_path):  # noqa: F811
    projects, token, repo = project
    cancel = threading.Event()
    loop, messages, llm = loop_for(projects, token, [APPEND, STYLE], tmp_path, hooks=Hooks(cancel=cancel))
    calls = disconnect(llm, cancel=cancel)
    result = loop.run(messages)
    assert result.stop_reason == "stopped" and not result.state and len(calls) == 2
    assert repo.files_at()["calc.py"].count(b"# unique") == 1 and "style.css" not in repo.files_at()


def test_reopen_after_transient_store_failure_does_not_recreate_project(store, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setenv("BIRD_WORK_BG", "0")
    ctx, req = Ctx(), Req()
    ctx.secret, ctx.code_owner = SECRET, req.code_owner
    agent = agent_for(tmp_path, [STYLE, "Terminé."])
    agent.cfg.runner_url = agent.cfg.runner_token = None
    disconnect(agent.llm)
    first = canvas_work.run_new(agent, plan(), req, ctx, user_sent="Un style", words="Un style",
                                system=None, history=[], lang="fr")
    assert first.stop_reason == "continue"
    token = first.state["extra"]["token"]
    original = store.open
    old_head = original(token).ref()
    seen = []

    def transient(s):
        seen.append(s)
        if len(seen) == 1:
            raise GitError("store_error")
        return original(s)

    monkeypatch.setattr(store, "open", transient)
    monkeypatch.setattr(store, "new", lambda *a, **kw: pytest.fail("unexpected second reservation"))
    result = canvas_work.resume_work(agent, json.loads(json.dumps(first.state)), None, ctx)
    assert len(seen) >= 2 and set(seen) == {token}
    assert result.answer != canvas_work.LOST["fr"]
    assert original(token).ref() == old_head and result.report["work"]["writes"] == 1


def test_new_project_resumes_on_another_instance_before_first_commit(tmp_path, monkeypatch):
    from birds.web import codegit_web
    from tests.test_codegit_store import ALICE, BOB, FakeSupabase, instance

    monkeypatch.setenv("BIRD_WORK_BG", "0")
    fake = FakeSupabase()
    first_store = instance(fake, tmp_path, "first")
    cold_store = instance(fake, tmp_path, "cold")
    monkeypatch.setattr(codegit_web, "STORE", first_store)
    ctx, req = Ctx(), Req()
    ctx.secret = SECRET
    ctx.code_owner = req.code_owner = lambda: "user:" + ALICE
    todo = call("todo_write", todos=[{"text": "Écrire le style", "status": "in_progress"}])
    done = call("todo_write", todos=[{"text": "Écrire le style", "status": "done"}])
    agent = agent_for(tmp_path, [todo, STYLE, done, "Fait."])
    agent.cfg.runner_url = agent.cfg.runner_token = None
    attempts = disconnect(agent.llm)
    first = canvas_work.run_new(agent, plan(), req, ctx, user_sent="Un style", words="Un style",
                                system=None, history=[], lang="fr")
    assert first.stop_reason == "continue" and not fake.objects
    token = first.state["extra"]["token"]
    saved = json.dumps(first.state)
    assert "snap" not in first.state["extra"] and ALICE not in saved
    monkeypatch.setattr(codegit_web, "STORE", cold_store)
    ctx.code_owner = lambda: "user:" + BOB
    assert canvas_work.resume_work(agent, json.loads(saved), None, ctx).answer == canvas_work.LOST["fr"]
    assert len(attempts) == 2 and not fake.objects
    ctx.code_owner = req.code_owner
    result = canvas_work.resume_work(agent, json.loads(saved), None, ctx)
    assert result.answer != canvas_work.LOST["fr"] and result.report["work"]["writes"] == 1
    assert len(fake.rows) == 1 and len(fake.objects) == 1
    assert b"color: blue" in first_store.open(token).files_at()["style.css"]
    # A stale segment cannot restart a completed turn and overwrite its first file.
    used = len(attempts)
    result = canvas_work.resume_work(agent, json.loads(saved), None, ctx)
    assert result.answer == codegit_web.msg("conflict", "fr") and len(attempts) == used


def test_last_deletion_survives_a_signed_project_snapshot(store, tmp_path, monkeypatch):  # noqa: F811
    from types import SimpleNamespace

    from birds.web import codegit_web

    monkeypatch.setattr(canvas_work, "bound", lambda: False)
    ctx = Ctx()
    ctx.secret, ctx.code_owner = SECRET, Req().code_owner
    token, repo = store.new("test", {"kind": "canvas"}, owner=ctx.code_owner())
    base, _ = repo.commit({"old.txt": b"supprime"}, "Initial")
    repo.commit({}, "Supprime")
    extra = {"token": token, "base": base}
    run = SimpleNamespace(state={"extra": extra})
    canvas_work._snapshot(run, extra, ctx)
    other = codegit_web.Store(tmp_path / "cold", SECRET)
    monkeypatch.setattr(codegit_web, "STORE", other)
    restored = canvas_work._restore(run.state, extra, ctx)
    assert other.open(restored).files_at() == {}
    assert other.open(restored).files_at(extra["base"]) == {"old.txt": b"supprime"}


def test_uncertain_paid_call_is_not_resent_across_segments(project, tmp_path):  # noqa: F811
    projects, token, repo = project
    loop, messages, llm = loop_for(projects, token, [APPEND, STYLE], tmp_path)
    llm.RETRIES = 0  # FactoryClient: a paid request may already have reached the provider
    attempts = disconnect(llm)
    result = loop.run(messages)
    assert result.stop_reason == "timeout" and not result.state and len(attempts) == 2
    assert result.answer and "provider failure" not in result.answer
    assert result.report["work"]["model_disconnects"] == 1
    assert repo.files_at()["calc.py"].count(b"# unique") == 1


def test_other_file_does_not_make_an_interrupted_append_safe_to_repeat(project, tmp_path):  # noqa: F811
    projects, token, repo = project
    loop, messages, llm = loop_for(projects, token, [APPEND, STYLE + "\n" + APPEND, "Fini."], tmp_path)
    disconnect(llm)
    final = through_pause(loop, messages)
    files = repo.files_at()
    assert b"blue" in files["style.css"] and files["calc.py"].count(b"# unique") == 1
    assert final.report["work"]["writes"] == 2


def test_repeated_append_is_blocked_after_a_following_test_in_a_separate_batch(
        project, tmp_path, fake_runner):  # noqa: F811
    projects, token, repo = project
    script = [APPEND, COMMAND, APPEND + "\n" + COMMAND, "Fini."]
    loop, messages, llm = loop_for(projects, token, script, tmp_path)
    disconnect(llm, at=3)
    final = through_pause(loop, messages)
    assert repo.files_at()["calc.py"].count(b"# unique") == 1
    assert final.report["work"]["writes"] == 1 and len(fake_runner.calls) == 1
