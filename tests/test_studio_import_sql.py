"""Atomic imports on a disposable BIRD_TEST_PG with 0003, 20261213033000 and 20261213040000.

The SQL tests run as service_role. The API bridge replaces only the PostgREST transport.
"""

from __future__ import annotations

import json
import subprocess

import httpx
import pytest

from birds.web.studio import identity, spec, store
from tests.test_project_concurrency_sql import PG, query
from tests.test_project_concurrency_sql import accounts as accounts
from tests.test_studio_concurrency_sql import CALL, command, overlap, pending, rpc
from tests.test_studio_import import ACK, EMAIL, PATH, payload
from tests.test_studio_import import studio as studio

pytestmark = pytest.mark.skipif(not PG, reason="no BIRD_TEST_PG")
IMPORT = "library_import"


def batch():
    return spec.clean_import(payload())


def test_api_to_database_preserves_order_and_never_confirms_partial_transfer(accounts, studio, monkeypatch):
    client, _ = studio
    uid = str(accounts[0])
    monkeypatch.setattr(identity, "current", lambda request: identity.Identity(uid, EMAIL))
    calls = []

    def transport(request):
        assert request.url == "https://example.invalid/rest/v1/rpc/bird_studio"
        body = json.loads(request.content)
        assert body["owner"] == uid and body["op"] == IMPORT
        assert set(body["args"]) == {"agents", "skills"}
        calls.append(body["op"])
        pg = subprocess.run(
            command(**body), input="set role service_role; " + CALL, text=True, capture_output=True, timeout=12
        )
        if pg.returncode:
            assert "import_conflict" in pg.stderr, pg.stderr
            return httpx.Response(400, json={"message": "import_conflict"})
        return httpx.Response(200, json=json.loads(pg.stdout))

    with httpx.Client(transport=httpx.MockTransport(transport)) as channel:
        client.app.state.studio.store = store.SupabaseStore("https://example.invalid", "fixture", client=channel)
        assert client.post(PATH, json=payload()).json() == ACK
        before = rpc(uid, "library", {})
        assert client.post(PATH, json=payload()).json() == ACK
        change = payload()
        change["agents"][0]["id"] = "new-agent"
        change["agents"][1]["name"] = "Different"
        result = client.post(PATH, json=change)
        assert result.status_code == 409 and result.json()["detail"]["code"] == "import_conflict"
    assert calls == [IMPORT] * 3
    assert rpc(uid, "library", {}) == before
    assert {agent["version"] for agent in before["agents"]} == {1}
    assert not before["servers"]
    assert query("select count(*) from studio.agent_skills where owner = :'owner'", owner=uid) == "3"
    assert len(rpc(uid, "agent_versions", {"id": "agent-z"})["versions"]) == 1


def test_partial_previous_transfer_is_completed_without_overwriting(accounts):
    uid, _ = accounts
    data = batch()
    agent = data["agents"][0]
    for _ in range(2):
        rpc(uid, "agent_save", {"agent": agent})
    assert query("select count(*) from studio.agent_skills where owner = :'uid'", uid=uid) == "0"
    assert rpc(uid, IMPORT, data) == ACK
    assert query("select count(*) from studio.agent_skills where owner = :'uid'", uid=uid) == "3"
    assert len(rpc(uid, "agent_versions", {"id": agent["id"]})["versions"]) == 2
    changed = batch()
    changed["skills"][1]["license"] = "Different"
    rpc(uid, IMPORT, changed, refusal="import_conflict")
    assert {s["license"] for s in rpc(uid, "library", {})["skills"]} == {"MIT"}


def test_uncommitted_import_is_private_and_does_not_block_another_account(accounts):
    uid, other = accounts
    with pending(uid, IMPORT, batch()) as receipt:
        assert receipt == ACK
        assert rpc(uid, "library", {}) == {"agents": [], "skills": [], "servers": []}
        second = batch()
        second["agents"][0]["name"] = "Other owner"
        assert rpc(other, IMPORT, second) == ACK
    assert {a["name"] for a in rpc(uid, "library", {})["agents"]} == {"Réunion"}
    assert "Other owner" in {a["name"] for a in rpc(other, "library", {})["agents"]}


@pytest.mark.parametrize("first", ["agent_save", "skill_save", IMPORT])
def test_a_competing_import_cannot_replace_an_existing_record(accounts, first):
    uid, _ = accounts
    data = batch()
    if first == "agent_save":
        before = {"agent": {**data["agents"][1], "name": "Already here"}}
    elif first == "skill_save":
        before = {"skill": {**data["skills"][1], "body": "Already here"}}
    else:
        before = batch()
        before["agents"][1]["name"] = "Already here"
    overlap(uid, (first, before), (IMPORT, data), refusal="import_conflict")
    got = rpc(uid, "library", {})
    if first == "agent_save":
        assert [a["name"] for a in got["agents"]] == ["Already here"] and not got["skills"]
    elif first == "skill_save":
        assert [s["body"] for s in got["skills"]] == ["Already here"] and not got["agents"]
    else:
        assert "Already here" in {a["name"] for a in got["agents"]}
        assert all(a["version"] == 1 for a in got["agents"])


def test_parallel_identical_requests_share_a_single_version(accounts):
    uid, _ = accounts
    assert overlap(uid, (IMPORT, batch()), (IMPORT, batch())) == ACK
    assert {a["version"] for a in rpc(uid, "library", {})["agents"]} == {1}


@pytest.mark.parametrize("kind", ["agent", "skill"])
def test_limit_on_the_last_row_rolls_back_the_whole_request(accounts, kind):
    uid, _ = accounts
    total = 49 if kind == "agent" else 99
    query(
        "set role service_role; select public.bird_studio(:'kind' || '_save', :'uid', "
        "jsonb_build_object(:'kind', jsonb_build_object('id', 'prior_'||i, 'name', 'prior-'||i, "
        "'description', 'Existing', 'body', 'Body'))) from generate_series(1, :'total'::int) i;",
        uid=uid,
        kind=kind,
        total=total,
    )
    before = rpc(uid, "library", {})
    rpc(uid, IMPORT, batch(), refusal="limit_" + kind + "s")
    assert rpc(uid, "library", {}) == before


def test_database_rejects_out_of_scope_objects(accounts):
    uid, _ = accounts
    for field, value in [("mcp", [{"server": "server-a"}]), ("knowledge", [{"id": "kb"}]), ("token", "fixture")]:
        data = batch()
        data["agents"][1][field] = value
        rpc(uid, IMPORT, data, refusal="bad_request")
    data = batch()
    for extra in [
        {"servers": []},
        {"agents": []},
        {"agents": data["agents"][1:]},
        {"skills": data["skills"][1:]},
        {"agents": data["agents"] * 2},
        {"skills": data["skills"] * 2},
    ]:
        rpc(uid, IMPORT, data | extra, refusal="bad_request")
    assert rpc(uid, "library", {}) == {"agents": [], "skills": [], "servers": []}
