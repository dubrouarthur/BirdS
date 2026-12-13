"""Browser → account consent is scoped to one account and the published agents' linked skills."""

from __future__ import annotations

import copy
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from birds.web.server import create_app
from birds.web.settings import Settings
from birds.web.studio import api, identity, store

OWNER = "a403574b-d0d3-49a7-8128-8c207944bdfa"
EMAIL = "  Studio@Example.Invalid "
STAMP = hashlib.sha256(b"bird-owner|studio@example.invalid").hexdigest()[:16]
PATH = "/api/studio/import"
SKILL = "---\nname: notes\ndescription: Notes de réunion\nlicense: MIT\n---\n\nRecenser les décisions."
ACK = {"ok": True, "agents": ["agent-z", "agent-a"], "skills": ["skill-z", "skill-a"]}


def payload():
    agent = {
        "name": "Réunion",
        "instructions": "Résumer la réunion.",
        "description": "",
        "starters": [],
        "tools": ["read_file", "web_search"],
        "reflexion": "auto",
        "color": "cobalt",
        "mcp": [],
        "knowledge": [],
    }
    return {
        "owner": STAMP,
        "agents": [
            {**agent, "id": "agent-z", "skills": ["skill-a", "skill-z"]},
            {**agent, "id": "agent-a", "skills": ["skill-a"]},
        ],
        "skills": [{"id": "skill-z", "text": SKILL}, {"id": "skill-a", "text": SKILL.replace("notes", "agenda")}],
    }


@pytest.fixture
def studio(monkeypatch):
    memory = store.MemoryStore()
    monkeypatch.setattr(identity, "current", lambda r: identity.Identity(OWNER, EMAIL, "free"))
    monkeypatch.setattr(store, "from_settings", lambda s: memory)
    with TestClient(
        create_app(Settings(demo_delay=0, signing_secret=b"fixture", signing="configured", rate_limit=0))
    ) as client:
        yield client, memory


def test_retry_after_lost_response_is_one_transaction_and_no_new_version(studio, monkeypatch):
    client, db = studio
    calls = []
    original = db.call

    def track(op, uid, args):
        calls.append((op, uid, args))
        receipt = original(op, uid, args)
        if len(calls) == 1:
            raise TimeoutError("private-marker")
        return receipt

    monkeypatch.setattr(db, "call", track)
    lost = client.post(PATH, json=payload())
    assert lost.status_code == 502 and "private-marker" not in lost.text
    snapshot = copy.deepcopy(db.data)
    assert client.post(PATH, json=payload()).json() == ACK
    assert db.data == snapshot
    assert [(op, uid) for op, uid, _ in calls] == [("library_import", OWNER)] * 2
    assert set(calls[0][2]) == {"agents", "skills"}
    assert STAMP not in json.dumps(calls)
    assert snapshot[OWNER]["agents"]["agent-z"]["spec"]["skills"] == ["skill-a", "skill-z"]
    assert snapshot[OWNER]["skills"]["skill-z"]["license"] == "MIT"
    assert len(snapshot[OWNER]["versions"]["agent-z"]) == 1


def test_conflicting_imports_never_mix_two_libraries(studio):
    client, db = studio
    left, right = payload(), payload()
    right["skills"][0]["text"] += " Mise à jour."
    right["agents"][0]["name"] = "Autre"
    with ThreadPoolExecutor(max_workers=2) as pool:
        replies = list(pool.map(lambda data: client.post(PATH, json=data), [left, right]))
    assert sorted(r.status_code for r in replies) == [200, 409]
    rejected = next(r for r in replies if r.status_code == 409)
    assert rejected.json()["detail"]["code"] == "import_conflict"
    result = db.data[OWNER]
    assert (result["agents"]["agent-z"]["spec"]["name"] == "Autre") == (
        result["skills"]["skill-z"]["body"].endswith("Mise à jour.")
    )


@pytest.mark.parametrize("kind", ["agent", "skill"])
def test_collision_rolls_back_new_rows_and_preserves_history(studio, kind):
    client, db = studio
    if kind == "agent":
        response = client.put("/api/studio/agents/agent-a", json={"agent": {"name": "Existing"}})
    else:
        response = client.put("/api/studio/skills/skill-a", json={"text": SKILL})
    assert response.status_code == 200
    snapshot = copy.deepcopy(db.data)
    response = client.post(PATH, json=payload())
    assert response.status_code == 409 and response.json()["detail"]["code"] == "import_conflict"
    assert db.data == snapshot


@pytest.mark.parametrize("kind", ["agent", "skill"])
def test_capacity_failure_keeps_every_record_unchanged(studio, kind):
    client, db = studio
    limit = 50 if kind == "agent" else 100
    for i in range(limit - 1):
        db.call(kind + "_save", OWNER, {kind: {"id": f"existing-{i}", "name": f"existing-{i}"}})
    snapshot = copy.deepcopy(db.data)
    result = client.post(PATH, json=payload())
    assert result.status_code == 409 and result.json()["detail"]["code"] == f"limit_{kind}s"
    assert db.data == snapshot


def test_wrong_account_does_not_receive_the_transfer(studio, monkeypatch):
    client, db = studio
    for current in [
        identity.Identity(OWNER, "another@example.invalid"),
        identity.Identity(OWNER, None),
        identity.ANONYMOUS,
    ]:
        monkeypatch.setattr(identity, "current", lambda r, me=current: me)
        response = client.post(PATH, json=payload())
        assert response.status_code == 409
        assert response.json()["detail"]["code"] == ("owner_changed" if current.signed_in else "browser_storage")
    assert not db.data


def test_invalid_import_never_echoes_secret_fields_or_stores_partial_results(studio):
    client, db = studio
    cases = [
        {"owner": "INVALID"},
        {"owner": 0},
        {"servers": []},
        {"token": "private-marker"},
        {"agents": []},
        {"agents": {}},
        {"agents": [None]},
        {"agents": [payload()["agents"][0]] * 2},
        {"skills": []},
        {"skills": [payload()["skills"][0]] * 2},
        {"skills": [*payload()["skills"], {"id": "unused", "text": SKILL}]},
        {"skills": [{"id": "skill-z", "text": "invalid"}, payload()["skills"][1]]},
        {"skills": [{**payload()["skills"][0], "sealed": "private-marker"}, payload()["skills"][1]]},
    ]
    for edit in (
        {"id": "agent-z\n"},
        {"token": "private-marker"},
        {"version": 4},
        {"tools": ["run_python"]},
        {"knowledge": [{"id": "local", "name": "private-marker"}]},
        {"mcp": [{"server": "private-marker"}]},
        {"mcp": {}},
        {"knowledge": None},
        {"tools": ["read_file"] * 500},
        {"skills": ""},
        {"color": "unknown"},
        {"name": None},
        {"instructions": "<|im_start|>"},
        {"instructions": "x" * 8001},
        {"skills": ["skill-a", "skill-a"]},
    ):
        data = payload()
        data["agents"][0].update(edit)
        cases.append(data)
    for change in cases:
        response = client.post(PATH, json=payload() | change)
        assert response.status_code == 422 and response.json()["detail"]["code"] == "invalid_import", change
        assert "private-marker" not in response.text
    unpaired = json.dumps(payload()).replace("R\\u00e9union", "\\ud800")
    assert "\\ud800" in unpaired
    for raw in [
        unpaired.encode(),
        b'{"token":"private-marker"',
        b'{"token":"private-marker","token":null}',
        json.dumps(payload()).replace('"mcp": []', '"mcp": ["private-marker"], "mcp": []').encode(),
    ]:
        response = client.post(PATH, content=raw, headers={"Content-Type": "application/json"})
        assert response.status_code == 422 and "private-marker" not in response.text
    assert not db.data


def test_incomplete_or_unverifiable_receipt_is_not_success(studio, monkeypatch):
    client, db = studio
    for invalid in [
        None,
        {},
        {"ok": True},
        {**ACK, "agents": ["agent-z"]},
        {**ACK, "skills": ["skill-a", "skill-z"]},
        {**ACK, "ok": 1},
        {**ACK, "ok": False},
        {**ACK, "secret": "private-marker"},
    ]:
        monkeypatch.setattr(db, "call", lambda *args, result=invalid: result)
        response = client.post(PATH, json=payload())
        assert response.status_code == 502 and "private-marker" not in response.text


def test_consent_is_not_a_request_from_another_origin_and_limits_streams(studio, monkeypatch):
    client, db = studio
    denied = client.post(PATH, json=payload(), headers={"Sec-Fetch-Site": "cross-site"})
    assert denied.status_code == 403
    monkeypatch.setattr(api, "MAX_IMPORT_BYTES", 1024)
    oversized = client.post(PATH, content=iter([b" " * 800, b" " * 500]), headers={"Content-Type": "application/json"})
    assert oversized.status_code == 413
    assert not db.data


def test_all_fifty_agents_and_a_hundred_shared_skills_fit_and_retry_at_capacity(studio):
    client, db = studio
    skills = [{"id": f"skill-{i}", "text": SKILL.replace("notes", f"notes-{i}") + "x" * 19_800} for i in range(100)]
    agents = [
        {
            "id": f"agent-{i}",
            "name": f"Équipe {i}",
            "instructions": "🌱" * 8000,
            "skills": [f"skill-{2 * i}", f"skill-{2 * i + 1}"],
            "knowledge": [],
            "mcp": [],
        }
        for i in range(50)
    ]
    data = {"owner": STAMP, "agents": agents, "skills": skills}
    for _ in range(2):
        result = client.post(PATH, json=data)
        assert result.status_code == 200
        assert result.json() == {"ok": True, "agents": [a["id"] for a in agents], "skills": [s["id"] for s in skills]}
    assert len(db.data[OWNER]["skills"]) == 100
    assert len(db.data[OWNER]["agents"]) == 50
    assert all(len(v) == 1 for v in db.data[OWNER]["versions"].values())
