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
from tests.test_work_new_project import Ctx, Req, agent_for, checked, plan, script_checks, store  # noqa: F401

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


def test_empty_steps_after_a_write_name_the_files_written(project, tmp_path):  # noqa: F811
    # production 17/12/2026 (the lawn mower game): files written, then the model's steps came back empty and the turn
    # ended on « La génération s'est interrompue sans réponse exploitable » alone over a project that had moved
    projects, token, repo = project
    policy = work.WorkPolicy(end_gates=0)
    loop, messages, llm = loop_for(projects, token, [STYLE, "", "", "Ne doit jamais sortir."], tmp_path, policy=policy)
    loop.project["todos"] = [{"text": "Créer le script", "status": "in_progress"}]
    final = loop.run(messages)
    assert "style.css" in repo.files_at()
    assert final.stop_reason == "empty_output" and final.answer == work.EMPTY_AFTER_WRITES["fr"].format(files="style.css")
    assert "interrompue" not in final.answer and "jamais" not in final.answer
    assert len(llm.prompts) == 3 and final.report["work"]["writes"] == 1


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


@pytest.mark.parametrize("failure", ["transport", "replaced", "unavailable"])
def test_cold_worker_reloads_the_published_revision_before_resuming(tmp_path, monkeypatch, failure, caplog, capsys):
    import httpx

    from birds.web import codegit_web
    from tests.test_codegit_store import ALICE, FakeSupabase, commit, instance

    monkeypatch.setenv("BIRD_WORK_BG", "0")
    fake = FakeSupabase()
    warm, cold = instance(fake, tmp_path, "first"), instance(fake, tmp_path, "next")
    monkeypatch.setattr(codegit_web, "STORE", warm)
    ctx, req = Ctx(), Req()
    ctx.secret = SECRET
    ctx.code_owner = req.code_owner = lambda: "user:" + ALICE
    agent = agent_for(tmp_path, [STYLE, "Terminé."])
    agent.cfg.runner_url = agent.cfg.runner_token = None
    attempts = disconnect(agent.llm)
    first = canvas_work.run_new(agent, plan(), req, ctx, user_sent="Un style", words="Un style",
                                system=None, history=[], lang="fr")
    assert first.stop_reason == "continue" and not first.state["extra"].get("snap")
    token = first.state["extra"]["token"]
    get = cold.remote.get
    reads = []

    def download(path):
        reads.append(path)
        if failure == "unavailable" or (failure == "transport" and len(reads) == 1):
            raise httpx.ReadTimeout("PRIVATE")
        if failure == "replaced" and len(reads) == 1:
            # The old object disappears between the row lookup and the bucket GET.
            commit(warm, token, {"note.txt": b"Personne"}, "Ajoute une note")
        return get(path)

    monkeypatch.setattr(cold.remote, "get", download)
    monkeypatch.setattr(codegit_web, "STORE", cold)
    result = canvas_work.resume_work(agent, json.loads(json.dumps(first.state)), True, ctx)
    assert len(reads) == 2 and fake.calls.count("create") == 1
    assert len(fake.rows) == len(fake.objects) == 1
    log = capsys.readouterr().out + caplog.text
    assert token not in log and "PRIVATE" not in log and ALICE not in log
    if failure == "unavailable":
        assert result.answer == canvas_work.LOST["fr"] and len(attempts) == 2
        assert '"path": "resume", "stage": "reopen", "reason": "store_error"' in log
        return
    assert len(attempts) == 3 and result.report["work"]["writes"] == 1
    assert (reads[0] != reads[1]) == (failure == "replaced")
    assert cold.open(token).ref() == warm.open(token).ref()
    if failure == "replaced":
        assert cold.open(token).files_at()["note.txt"] == b"Personne"


def test_published_project_survives_compaction_and_a_spent_segment(tmp_path, monkeypatch):
    import time

    from birds.web import backends, codegit_web, tokens
    from tests.test_codegit_store import ALICE, FakeSupabase, instance

    monkeypatch.setenv("BIRD_WORK_BG", "0")
    monkeypatch.setattr(work, "FULL_AT", 0.01)  # pressure the context before the segment runs out of time
    fake = FakeSupabase()
    warm, cold = instance(fake, tmp_path, "first"), instance(fake, tmp_path, "next")
    monkeypatch.setattr(codegit_web, "STORE", warm)
    owner = "user:" + ALICE
    token, repo = warm.new("Tableau", {"kind": "bird"}, owner=owner)
    now = [time.monotonic()]
    writes = [call("project_write", path=f"style{i}.css", content=f"body {{ padding: {i}px }}", message=f"Style {i}")
              for i in range(9)]
    loop, messages, llm = loop_for(warm, token, writes + ["Terminé."], tmp_path, clock=lambda: now[0],
                                    cfg_kw={"context_tokens": 32000})
    loop.extra.update(new=True, attached=False, base=None, words="Un style", aid="a0123456789ab")
    loop.agent.cfg.runner_url = loop.agent.cfg.runner_token = None
    loop.policy.segment_s = 230
    generate = llm.generate

    def slow(prompt, *args, **kw):
        if "Le contexte est presque plein" in prompt:
            return {"text": "Résumé de passation. Conserve les fichiers déjà écrits et termine les modules de style restants."}
        now[0] += 209 / 9
        return generate(prompt, *args, **kw)

    llm.generate = slow
    ctx = Ctx()
    ctx.secret, ctx.code_owner = SECRET, lambda: owner
    first = backends._canvas_with_plan(ctx, lambda: canvas_work._run_loop(loop, ctx, "fr", messages), "fr", offset=0)
    assert first.stop_reason == "continue"
    signed = tokens.sign({"k": "work", "state": first.state}, SECRET, 120)
    state = backends._resume_state(tokens.verify(signed, SECRET)["state"], tmp_path)
    assert state["mem"]["compact"]["n"] and state["extra"]["token"] == token
    assert len(state["project"]["made"]) == 9 and state["project"]["made"][-1] == repo.ref()
    assert state["policy"]["spent_s"] == pytest.approx(209)
    monkeypatch.setattr(codegit_web, "STORE", cold)
    progress = state.pop("canvas_progress")
    result = backends._canvas_with_plan(ctx, lambda: canvas_work.resume_work(loop.agent, state, True, ctx), "fr", **progress)
    assert result.report["work"]["writes"] == 9 and cold.open(token).ref() == repo.ref()
    assert fake.calls.count("create") == 1 and fake.calls.count("commit") == 9


@pytest.mark.parametrize("switch", [False, True])
def test_temporary_chat_rechecks_the_current_account_on_a_cold_worker(tmp_path, monkeypatch, switch):
    from fastapi.testclient import TestClient

    from birds.web import codegit_web
    from tests.test_account_plan_quota import DAY, Plans
    from tests.test_accounts import EMAIL, Model, make, sign_in
    from tests.test_codegit_store import FakeSupabase, instance
    from tests.test_quota_api import chat, events

    monkeypatch.setenv("BIRD_WORK_BG", "0")
    app, accounts = make(Plans())
    fake = FakeSupabase()
    warm, cold = instance(fake, tmp_path, "first"), instance(fake, tmp_path, "next")
    monkeypatch.setattr(codegit_web, "STORE", warm)
    agent = agent_for(tmp_path, [STYLE, "Terminé."])
    agent.cfg.runner_url = agent.cfg.runner_token = None
    attempts = disconnect(agent.llm)
    owners = []

    def run(self, request, ctx):
        owners.append((request.code_owner(), ctx.code_owner()))
        if request.resume:
            result = canvas_work.resume_work(agent, request.resume["state"], request.decision, ctx)
            ctx.emit({"type": "answer", "content": result.answer})
        else:
            first = canvas_work.run_new(agent, plan(), request, ctx, user_sent="Un style", words="Un style",
                                        system=None, history=[], lang="fr")
            token = ctx.sign({"k": "work", "tool": "", "arguments": {}, "state": first.state})
            ctx.emit({"type": "work_continue", "token": token})

    monkeypatch.setattr(Model, "run", run)
    with TestClient(app) as client:
        sign_in(client)
        uid = accounts.user_id(EMAIL)
        fake.users.add(uid)
        first = events(chat(client, "Un style", temporary=True))
        token = next(e["token"] for e in first if e["type"] == "work_continue")
        monkeypatch.setattr(codegit_web, "STORE", cold)
        email = "other@example.org" if switch else EMAIL
        if switch:
            sign_in(client, email)
        resumed = events(chat(client, "Un style", temporary=True, approved=[token]))
        answer = next(e["content"] for e in resumed if e["type"] == "answer")
        assert owners == [("user:" + user,) * 2 for user in (uid, accounts.user_id(email))]
        assert (answer == canvas_work.LOST["fr"]) is switch
        assert len(attempts) == (2 if switch else 3)
        assert len(fake.rows) == 1 and fake.calls.count("commit") == 1
        assert accounts.usage[uid, DAY] == [1, 0]
        assert chat(client, "Un style", temporary=True, approved=[token]).status_code == 409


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


PAGE = ('<!doctype html><html><head><link rel="stylesheet" href="style.css"></head>\n'
        '<body><main id="board"><h1>Tableau</h1><ol>\n'
        + "".join(f"<li>Opération {n}</li>\n" for n in range(1, 95))
        + '</ol></main><script src="app.js"></script></body></html>')
ENTRY = call("project_write", path="index.html", content=PAGE, message="Structure")
SCRIPT = call("project_write", path="app.js", content='document.querySelector("main").textContent = "Prêt";',
              message="Interaction")


def interrupted_site(tmp_path, monkeypatch, texts, failure, *, at=(2,), fragment=""):
    monkeypatch.setenv("BIRD_WORK_BG", "0")
    ctx, req = Ctx(), Req()
    ctx.secret, ctx.code_owner = SECRET, req.code_owner
    agent = agent_for(tmp_path, texts)
    agent.llm.RETRIES = 0
    if fragment:
        agent.hooks.on_token = lambda _: None
    generate = agent.llm.generate
    prompts = []

    def interrupted(prompt, *args, **kwargs):
        prompts.append(str(prompt))
        if len(prompts) in at:
            if fragment:
                kwargs["on_token"](fragment)
            raise failure
        return generate(prompt, *args, **kwargs)

    agent.llm.generate = interrupted
    run = canvas_work.run_new(agent, plan(), req, ctx, user_sent="Un tableau interactif", words="Un tableau interactif",
                              system=None, history=[], lang="fr")
    return run, agent, ctx, prompts


def test_paid_site_resumes_from_a_local_inventory_and_only_writes_missing_assets(store, tmp_path, monkeypatch):  # noqa: F811
    seen = script_checks(monkeypatch, [checked()])
    texts = [ENTRY, ENTRY.replace("Tableau", "Brouillon") + "\n" + STYLE, SCRIPT + "\n" + COMMAND,
             call("check_page"), "Page prête."]
    first, agent, ctx, prompts = interrupted_site(tmp_path, monkeypatch, texts, EndpointError("unreachable", "PRIVATE"))
    assert first.stop_reason == "continue" and len(prompts) == 2
    state = json.loads(json.dumps(first.state))
    repo = store.open(state["extra"]["token"])
    html = repo.files_at()["index.html"]
    assert len(html.splitlines()) == 97 and len(repo.log()) == 1
    assert state["project"]["web_missing"] == ["style.css", "app.js"]
    assert "PRIVATE" not in str(state) and len(state["usage"]) == 1
    final = canvas_work.resume_work(agent, state, True, ctx)
    assert final.stop_reason == "answer"
    assert [s.tool for s in final.steps] == ["project_write", "project_files", "project_write", "project_write", "check_page"]
    assert prompts[2] != prompts[1] and "style.css" in prompts[2] and "app.js" in prompts[2]
    assert repo.files_at()["index.html"] == html and set(repo.files_at()) == {"index.html", "style.css", "app.js"}
    assert len(repo.log()) == 3 and len(seen) == 1 and "Page vérifiée" in final.answer
    assert final.report["work"]["writes"] == 3 and final.report["work"]["model_disconnects"] == 1
    assert len(final.usage) == len(prompts) - 1 == 5


@pytest.mark.parametrize("reason", ["second_loss", "cancel", "changed"])
def test_paid_site_recovery_stops_without_a_new_handoff(store, tmp_path, monkeypatch, reason):  # noqa: F811
    initial, agent, ctx, prompts = interrupted_site(tmp_path, monkeypatch, [ENTRY, STYLE, SCRIPT],
                                                    EndpointError("timeout", "PRIVATE"), at=(2, 4))
    state = json.loads(json.dumps(initial.state))
    repo = store.open(state["extra"]["token"])
    if reason == "cancel":
        agent.hooks.cancel = threading.Event()
        agent.hooks.cancel.set()
    if reason == "changed":
        repo.commit({**repo.files_at(), "style.css": b"/* USER */"}, "Personne")
    result = canvas_work.resume_work(agent, state, True, ctx)
    assert not result.state and "PRIVATE" not in result.answer
    assert result.report["work"]["reason"] == ("stopped" if reason == "cancel" else "timeout")
    assert len(prompts) == (4 if reason == "second_loss" else 2)
    assert "app.js" not in repo.files_at()
    if reason == "changed":
        assert repo.files_at()["style.css"] == b"/* USER */"


@pytest.mark.parametrize("cap", [{"writes": 1}, {"tool_calls": 3}])
def test_paid_site_inventory_does_not_extend_budgets(store, tmp_path, monkeypatch, cap):  # noqa: F811
    original = work.WorkPolicy.for_cfg
    monkeypatch.setattr(work.WorkPolicy, "for_cfg", lambda *a, **kw: original(*a, **kw, **cap))
    result, _, _, prompts = interrupted_site(tmp_path, monkeypatch, [ENTRY, STYLE], EndpointError("timeout", "PRIVATE"))
    assert not result.state and len(prompts) == 2 and result.report["work"]["writes"] == 1


@pytest.mark.parametrize("kind,status", [("blocked", 403), ("server", 429)])
def test_paid_site_never_recovers_a_refusal(store, tmp_path, monkeypatch, kind, status):  # noqa: F811
    with pytest.raises(EndpointError) as error:
        interrupted_site(tmp_path, monkeypatch, [ENTRY, STYLE], EndpointError(kind, "PRIVATE", status))
    assert error.value.status == status


def test_paid_site_without_saved_page_cannot_start_a_new_step(store, tmp_path, monkeypatch):  # noqa: F811
    todo = call("todo_write", todos=[{"text": "Créer la page", "status": "in_progress"}])
    run, _, _, prompts = interrupted_site(tmp_path, monkeypatch, [todo, ENTRY], EndpointError("timeout", "PRIVATE"))
    assert run.report["work"]["reason"] == "timeout" and not run.state and len(prompts) == 2


def test_paid_site_first_connection_failure_cannot_create_a_file(store, tmp_path, monkeypatch):  # noqa: F811
    with pytest.raises(EndpointError, match="offline"):
        interrupted_site(tmp_path, monkeypatch, [ENTRY], EndpointError("unreachable", "offline"), at=(1,))


@pytest.mark.parametrize("fragment", ["</think>Voici la page ", "</think><tool_call>\n<function=project_write>"])
def test_paid_site_never_recovers_a_partial_stream(store, tmp_path, monkeypatch, fragment):  # noqa: F811
    run, _, _, prompts = interrupted_site(tmp_path, monkeypatch, [ENTRY, STYLE],
                                         EndpointError("unreachable", "PRIVATE"), fragment=fragment)
    assert run.report["work"]["reason"] == "timeout" and not run.state and len(prompts) == 2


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
