"""First save into the private project store, using the real encrypted archive and a mock transport."""

import dataclasses
import threading

import pytest

from birds.canvas import turn
from birds.web import canvas_work, codegit_web
from birds.web.codegit_store import RemoteError
from tests.test_codegit_store import ALICE, OWNER, FakeSupabase, app_for, instance, make, people  # noqa: F401
from tests.test_work_new_project import Ctx, Req, agent_for, call, plan


def scripted(tmp_path, replies):
    agent = agent_for(tmp_path, replies)
    agent.cfg = dataclasses.replace(agent.cfg, runner_url="", runner_token="")
    return agent


def patch_request():
    request = Req()
    request.code_owner = lambda: OWNER
    doc = {"kind": "code", "code": {"files": [{"name": "index.html", "text": "<h1>Carte</h1>"}]}}
    p = turn.Plan(mode="patch", kind="code", aid="a0123456789ab", base=doc, version=1)
    return request, p


def fallback():
    request, p = patch_request()
    assert canvas_work.run_work(None, p, request, Ctx(), user_sent="A", words="A", system=[], history=[], lang="fr") is None
    return p.storage_full


@pytest.mark.parametrize("reason", ["quota", "too_large"])
def test_failed_seed_releases_only_the_unpublished_slot(tmp_path, monkeypatch, reason):
    db = FakeSupabase()
    store = instance(db, tmp_path, max_projects=2)
    monkeypatch.setattr(codegit_web, "STORE", store)
    old = make(store)
    before = store.usage(OWNER)
    if reason == "quota":
        store.max_owner_bytes = before["bytes"] + 1
    else:
        store.max_project_bytes = 1
    assert fallback() == (reason == "quota")
    assert store.usage(OWNER)["projects"] == 1 and store.usage(OWNER)["bytes"] == before["bytes"]
    assert len(db.objects) == 1 and store.open(old).ref()
    store.max_owner_bytes = store.max_project_bytes = 30000
    assert make(store)  # a real second project fits without waiting for the sweep
    assert fallback() and store.usage(OWNER)["projects"] == 2  # a count rejection never releases another project


def test_manual_first_commit_can_retry_after_rejection(tmp_path, people):  # noqa: F811
    db = FakeSupabase()
    store = instance(db, tmp_path, max_projects=1, max_owner_bytes=1)
    client = app_for(store, people)
    people["id"] = ALICE
    req = {"files": [{"path": "index.html", "text": "Bonjour"}]}
    response = client.post("/api/code/project/new", json=req)
    assert response.status_code == 413 and response.json()["detail"]["code"] == "quota"
    assert not db.rows and not db.objects
    store.max_owner_bytes = 30000
    assert client.post("/api/code/project/new", json=req).status_code == 200
    assert store.usage("user:" + ALICE)["projects"] == 1


@pytest.mark.parametrize("case", ["timeout", "lost_ack", "changed"])
def test_unknown_commit_or_changed_version_never_triggers_cleanup(tmp_path, monkeypatch, case):
    db = FakeSupabase()
    store = instance(db, tmp_path, max_projects=1)
    monkeypatch.setattr(codegit_web, "STORE", store)
    call = store.remote.call

    def interrupt(op, args):
        if op != "commit":
            return call(op, args)
        if case == "changed":
            # The next get observes a separate publisher's archive, not the rejected upload.
            db.rows[args["id"]].update(version=1, path="already-published", head="b" * 40, size=1, key_id="k1")
            db.objects["already-published"] = b"x"
            return {"ok": False, "code": "quota"}
        if case == "lost_ack":
            assert call(op, args)["ok"]
        raise RemoteError("timeout")

    monkeypatch.setattr(store.remote, "call", interrupt)
    assert fallback() == (case == "changed")
    assert "delete" not in db.calls and len(db.rows) == 1
    assert next(iter(db.rows.values()))["version"] == int(case != "timeout")
    assert len(db.objects) == 1


def test_search_then_no_file_releases_the_reservation_without_repeating_the_search(tmp_path, monkeypatch):
    db = FakeSupabase()
    store = instance(db, tmp_path, max_projects=1)
    monkeypatch.setattr(codegit_web, "STORE", store)
    monkeypatch.setattr(canvas_work, "_page_prompt", lambda *a: "")
    req, _ = patch_request()
    ctx = Ctx()
    marker = object()
    brief = canvas_work.Brief(note="Chambord", steps=[marker])
    agent = scripted(tmp_path, ["</think>Voici la page."] * 6)
    run = canvas_work.run_new(agent, plan(), req, ctx, user_sent="Un site", words="Un site", system="Bird",
                              history=[], lang="fr", brief=brief)
    assert run and run.answer == canvas_work.NO_FILE["fr"]
    assert run.steps == [marker] and not any(e["type"] == "project" for e in ctx.events)
    assert store.usage(OWNER)["projects"] == 0 and not db.objects


def test_stopping_before_first_call_releases_only_this_new_slot(tmp_path, monkeypatch):
    db = FakeSupabase()
    store = instance(db, tmp_path, max_projects=2)
    monkeypatch.setattr(codegit_web, "STORE", store)
    monkeypatch.setattr(canvas_work, "_page_prompt", lambda *a: "")
    old = make(store)
    req, _ = patch_request()
    ctx = Ctx()
    agent = scripted(tmp_path, [])
    ctx.cancel = agent.hooks.cancel = threading.Event()
    ctx.cancel.set()
    run = canvas_work.run_new(agent, plan(), req, ctx, user_sent="Un site", words="Un site", system="Bird",
                              history=[], lang="fr")
    assert run and not agent.llm.prompts and not any(e["type"] == "project" for e in ctx.events)
    assert store.usage(OWNER)["projects"] == 1 and len(db.objects) == 1 and store.open(old).ref()


@pytest.mark.parametrize("case", ["quota", "attached", "lost_ack"])
def test_agent_write_releases_only_a_new_reservation_after_explicit_refusal(tmp_path, monkeypatch, case):
    db = FakeSupabase()
    store = instance(db, tmp_path, max_projects=1, max_owner_bytes=1)
    monkeypatch.setattr(codegit_web, "STORE", store)
    req, _ = patch_request()
    if case == "attached":
        token, _ = store.new("Existant", {"kind": "zip"}, owner=OWNER)
        req.repo = {"id": token}
    elif case == "lost_ack":
        store.max_owner_bytes = 30000
        rpc = store.remote.call

        def disconnected(op, args):
            result = rpc(op, args)
            if op == "commit":
                raise RemoteError("timeout")
            return result

        monkeypatch.setattr(store.remote, "call", disconnected)
    ctx = Ctx()
    write = call("project_write", path="index.html", content="<h1>Bonjour</h1>", message="Création")
    agent = scripted(tmp_path, [write, "</think>Enregistré."])
    run = canvas_work.run_new(agent, plan(), req, ctx, user_sent="Un site", words="Un site", system="Bird",
                              history=[], lang="fr")
    assert run and run.report["project_error"] == ("store_error" if case == "lost_ack" else "quota")
    assert not any(e["type"] == "project" for e in ctx.events)
    assert store.usage(OWNER)["projects"] == int(case != "quota")
    assert len(db.objects) == int(case == "lost_ack")
    assert db.calls.count("delete") == int(case == "quota")


PAGE = ('<!doctype html><html lang="fr"><head><meta charset="utf-8"><title>Tondeuse</title>'
        "<style>body{margin:0;font:16px system-ui}</style></head><body><h1>Tondeuse</h1>"
        "<p id=\"etat\">Pelouse à tondre</p></body></html>\n")


@pytest.mark.parametrize("first", ["...", "<!doctype html>"])
def test_a_first_page_refused_as_incomplete_keeps_the_project_for_the_next_write(tmp_path, monkeypatch, first):
    """Live 17/12/2026 (« un jeu 3d de tondeuse à gazon »): the first project_write was refused as incomplete and the
    turn ended at once with « Ce projet n'est plus sur le serveur » (the refusal had wiped the private reservation,
    tests/test_codegit_store.py). The model is told why and its next write is saved and sent."""
    from tests.test_work_new_project import checked, script_checks

    db = FakeSupabase()
    store = instance(db, tmp_path)
    monkeypatch.setattr(codegit_web, "STORE", store)
    monkeypatch.setattr(canvas_work, "_page_prompt", lambda *a: "")
    seen = script_checks(monkeypatch, [checked()])
    req, _ = patch_request()
    ctx = Ctx()
    agent = scripted(tmp_path, [call("project_write", path="index.html", content=first, message="Début"),
                                call("project_write", path="index.html", content=PAGE, message="Crée la page"),
                                *["</think>La page de la tondeuse est prête."] * 6])
    run = canvas_work.run_new(agent, plan(), req, ctx, user_sent="Une page tondeuse", words="Une page tondeuse",
                              system="Bird", history=[], lang="fr")
    assert "plus sur le serveur" not in run.answer and "project_error" not in run.report
    assert "incomplete_html" in agent.llm.prompts[1]  # the refusal reached the model, with its reason
    row = next(iter(db.rows.values()))
    assert row["version"] >= 1 and len(db.rows) == 1
    token = run.canvas["project"]["id"]
    assert instance(db, tmp_path, "other").open(token).files_at()["index.html"] == PAGE.encode()
    assert len(seen) <= 1
