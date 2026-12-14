"""Use the current server-side assignment for chat, Office and Session. No machine is provisioned."""

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from birds.web import atelier_resume, atelier_turn, canvas_work, workspace_access
from birds.web.studio import identity
from tests.test_account_plan_quota import Plans
from tests.test_accounts import MSG, Model, make, sign_in
from tests.test_session_panel_web import Settings, new_project, panel_plan
from tests.test_session_panel_web import make as make_panel
from tests.test_work_loop import call, fake_runner  # noqa: F401
from tests.test_work_new_project import Ctx, Req, agent_for, plan, store  # noqa: F401

UID = "11111111-1111-4111-8111-111111111111"
PAID = ("essential", "plus", "pro", "max")


@pytest.fixture(autouse=True)
def private_rollout(monkeypatch):
    monkeypatch.setenv("BIRD_ATELIER", "1")
    monkeypatch.setenv("BIRD_ENGINE_MODES", "atelier,work-docs")
    monkeypatch.setenv("BIRD_ATELIER_RAILWAY_ENVIRONMENT", atelier_turn.ENVIRONMENT)
    monkeypatch.setenv("BIRD_WORK_BG", "0")
    monkeypatch.setattr(atelier_turn, "manager_for", lambda *a, **k: pytest.fail("unexpected machine lookup"))


@pytest.mark.parametrize("plan_id", [*PAID, "free", "anon", "unknown", "PRO", "", None, True, []])
def test_only_known_paid_assignments_are_eligible(plan_id):
    for given in (plan_id, SimpleNamespace(id=plan_id, tier="pro"), {"plan_id": plan_id}):
        assert workspace_access.private_eligible(given) is (plan_id in PAID)


def test_chat_uses_the_same_plan_snapshot_as_the_charge_even_after_downgrade(monkeypatch):
    app, db = make(Plans())
    original, seen = Model.run, []

    def observe(self, request, ctx):
        seen.append((callable(request.atelier_turn), hasattr(request.atelier_turn, "office")))
        original(self, request, ctx)

    monkeypatch.setattr(Model, "run", observe)
    # A local, scripted hosted backend with the same profile as the relay.
    app.state.hosted.extra["bird-35b"] = Model()
    app.state.engine_profile = "bird-35b"
    monkeypatch.setattr(app.state.hosted, "choose", lambda *_: ("bird-35b", None))
    monkeypatch.setattr(app.state.hosted, "for_turn", lambda *_: Model())
    monkeypatch.setattr(atelier_resume, "for_request", lambda *_: None)
    with TestClient(app) as client:
        assert sign_in(client).status_code == 200
        db.operations.clear()
        for key in ("free", *PAID, "free"):
            db.plan.update(id=key, tier="free" if key == "free" else "pro")
            response = client.post("/api/chat", json=MSG, headers={"x-plan": "max"})
            assert response.status_code == 200
            assert seen[-1] == (key in PAID, key in PAID)
    assert [operation[1:3] for operation in db.operations] == [(1, 0)] * 6


@pytest.mark.parametrize("failure", ["free", "missing", "other", "outage"])
def test_an_old_dedicated_project_cannot_reopen_private_web_or_its_machine(tmp_path, monkeypatch, failure):
    monkeypatch.setenv("BIRD_ENVIRONMENTS", "1")
    # A stale tier and even operator credentials do not override the assignment.
    monkeypatch.setattr(identity, "current", lambda _: identity.Identity(UID, "owner@example.com", "pro"))
    client, projects = make_panel(tmp_path)
    panel_plan(client, UID if failure != "other" else "other", None if failure == "missing" else
               "free" if failure == "free" else "pro")
    if failure == "outage":
        def down(*a, **kw):
            raise TimeoutError
        client.app.state.accounts.usage = down
    pid = new_project(client, 1)
    projects.write_meta(pid, {**projects.meta(pid), "env": {"id": "atelier", "network": {"level": "packages"}}})
    before = projects.meta(pid)
    response = client.post("/api/session/state", json={"project": pid})
    assert response.status_code == 200
    env = response.json()["environment"]
    assert env["id"] == "calcul" and env["network"]["level"] == "none" and "public_web" not in env
    assert client.post("/api/session/public-web", json={"project": pid, "mode": "auto"}).status_code == 404
    assert projects.meta(pid) == before


@pytest.mark.usefixtures("store")
def test_free_keeps_the_shared_code_loop_and_never_uses_a_private_workspace(tmp_path, monkeypatch, fake_runner):  # noqa: F811
    monkeypatch.setattr(identity, "current", lambda _: identity.Identity(UID, tier="pro"))
    web = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(engine_profile="bird-35b")))
    request = Req()
    grant = workspace_access.Grant
    for invalid in (None, grant(UID, "free"), grant("other", "pro")):
        request.atelier_turn = atelier_turn.bind(web, Settings, "bird-35b", invalid)
        assert request.atelier_turn is None
    commands = [call("project_write", path="test.py", content="assert 2 + 2 == 4\n", message="Vérifie le calcul"),
                call("project_run", command="python test.py"), "</think>Le test est passé."]
    words = "Écris un test Python et exécute-le."
    run = canvas_work.run_new(agent_for(tmp_path, commands), plan(), request, Ctx(), user_sent=words,
                              words=words, system="Tu es Bird.", history=[], lang="fr")
    assert fake_runner.calls == ["python test.py"]
    assert run.canvas and run.report.get("engine_mode") != "atelier"


def test_holding_an_anonymous_project_link_is_not_private_workspace_ownership(tmp_path, monkeypatch):
    client, projects = make_panel(tmp_path)
    monkeypatch.setattr(identity, "current", lambda _: identity.ANONYMOUS)
    pid = new_project(client, 1)
    assert projects.owner(pid).startswith("anon:")
    monkeypatch.setattr(identity, "current", lambda _: identity.Identity(UID))
    panel_plan(client, UID, "pro")
    response = client.post("/api/session/state", json={"project": pid})
    assert response.status_code == 200
    env = response.json()["environment"]
    assert env["id"] == "calcul" and env["project"]["name"] == "Mon café"
    assert client.post("/api/session/public-web", json={"project": pid, "mode": "auto"}).status_code == 404
