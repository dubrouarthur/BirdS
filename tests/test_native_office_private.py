"""HTTP edits use the verified sandbox only for optional rendering. All services are simulated."""
import io
import json
import zipfile

import httpx
import pytest
from fastapi.testclient import TestClient

from birds.harness import runner
from birds.web import accounts, atelier_turn
from tests.test_account_plan_quota import Plans
from tests.test_accounts import EMAIL, make, sign_in
from tests.test_atelier_access import UID, private_rollout  # noqa: F401
from tests.test_native_office import PATH, encoded, package
from tests.test_project_runner import machine  # noqa: F401


@pytest.fixture
def edit(monkeypatch, machine, request):  # noqa: F811
    shared = {} if getattr(request, "param", True) is False else {
        "runner_url": "https://shared.invalid", "runner_token": "shared-key"}
    app, db = make(Plans(), runner_ask=True, **shared)
    db.users[UID] = {"id": UID, "email": EMAIL}
    db.plan["access"] = {**db.plan["access"], "sandbox": True, "sandbox_limit": 3}
    calls, archive = [], io.BytesIO()
    with zipfile.ZipFile(archive, "w") as buf:
        buf.writestr("page-1.jpg", b"page")
        buf.writestr("pages.json", json.dumps({"pages": 1, "text": ["Après"]}))

    def handle(req):
        body = json.loads(req.content)
        calls.append((req.url.host, req.url.path, body, req.headers["authorization"], bool(machine[4])))
        return httpx.Response(200, json={"ok": True, "exit_code": 0, "data": encoded(archive.getvalue())})

    with TestClient(app) as client, httpx.Client(transport=httpx.MockTransport(handle)) as http:
        monkeypatch.setattr(runner, "_client", lambda: http)
        assert sign_in(client).status_code == 200
        db.operations.clear()
        yield client, db, calls


def patch(client, ext="docx"):
    body = {"name": "Bilan." + ext, "data": encoded(package(ext)), "runner_ask": False}
    opened = client.post(PATH, json=body).json()
    block = next(b for b in opened["blocks"] if b.get("text") == "Avant")
    return {**body, "sha256": opened["sha256"], "edits": [{"id": block["id"], "text": "Après"}]}


@pytest.mark.parametrize(("edit", "ext"), [(True, "docx"), (False, "pptx")], indirect=["edit"])
def test_native_render_respects_authorisation_and_private_account_cap(edit, ext, machine):  # noqa: F811
    client, db, calls = edit
    body = patch(client, ext)
    assert client.post(PATH, json={**body, "sha256": "0" * 64}).status_code == 409
    assert "preview" not in client.post(PATH, json={**body, "runner_ask": True}).json()
    assert not db.operations and not calls and not machine[3]
    saved = client.post(PATH, json=body).json()
    assert saved["preview"]["kind"] == saved["kind"]
    assert [op[1:3] for op in db.operations] == [(0, 0)]
    assert len(machine[3]) == 1 and not machine[4] and atelier_turn.manager_for(None).cap == 3
    assert [c[1] for c in calls] == ["/v1/files", "/v1/exec", "/v1/file"]
    assert all(c[0] == "private.invalid" and c[3] == "Bearer hidden-machine-auth" and c[4] for c in calls)
    assert calls[0][2]["data"] == saved["data"] != body["data"]
    assert len({c[2]["session"] for c in calls}) == 1


@pytest.mark.parametrize("reason", ["missing", "health", "outage", "stale", "files"])
def test_private_failure_never_exports_to_shared_or_loses_edit(edit, reason, monkeypatch):
    client, db, calls = edit
    body = patch(client)
    if reason == "health":
        monkeypatch.setattr(runner, "health", lambda _: {"ok": True, "ready": True, "network": "public"})
    elif reason == "missing":
        monkeypatch.setattr(atelier_turn, "manager_for", lambda _: None)
    elif reason == "stale":
        client.cookies.clear()
        client.cookies.set(accounts.COOKIE, "stale")
    elif reason == "files":
        db.plan["access"]["files"] = False
    else:
        db.down = True
    saved = client.post(PATH, json=body).json()
    assert saved["data"] != body["data"] and any(b["text"] == "Après" for b in saved["blocks"])
    assert "preview" not in saved and not calls


def test_render_rereads_the_current_plan_without_charging_the_member(edit, machine):  # noqa: F811
    client, db, calls = edit
    body = patch(client)
    for strict in (False, True):
        db.plan["access"]["sandbox"] = strict
        assert "preview" in client.post(PATH, json=body).json()
        assert len(machine[3]) == int(strict)
    assert [c[0] for c in calls] == ["shared.invalid"] * 3 + ["private.invalid"] * 3
    assert [op[1:3] for op in db.operations] == [(0, 0), (0, 0)]
