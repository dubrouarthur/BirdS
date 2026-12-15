"""Private project catalogue. Optional SQL cases use a disposable BIRD_TEST_PG and a mock Storage bucket."""

import io
import json
import os
import zipfile
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import httpx
import pytest

from birds.canvas import gitrepo
from birds.web import codegit_web, tokens
from tests.test_codegit_store import SECRET, FakeSupabase, app_for, instance, people  # noqa: F401
from tests.test_subscriptions_sql import SERVICE, sql

PG = pytest.mark.skipif(not os.getenv("BIRD_TEST_PG"), reason="requires disposable PostgreSQL")
PATH = "/api/code/project/"
NAME = "Châteaux de la Loire"


class RealRPC(FakeSupabase):
    def __call__(self, request):
        if request.url.path.startswith("/rest/v1/rpc/"):
            fn = request.url.path.split("/")[-1]
            assert fn in {"bird_code", "bird_code_account"}
            body = json.loads(request.content)
            return httpx.Response(200, json=rpc(fn, body["op"], body["args"]))
        return super().__call__(request)


def rpc(fn, op, args):
    return json.loads(sql(SERVICE + f"select public.{fn}(:'op', :'body'::jsonb);", op=op, body=json.dumps(args)))


@pytest.fixture(params=["disk", pytest.param("pg", marks=PG)])
def library(request, people, tmp_path):  # noqa: F811
    a, b = str(uuid4()), str(uuid4())
    people["id"] = a
    if request.param == "disk":
        store = codegit_web.Store(tmp_path / "local", SECRET)
        yield app_for(store, people), store, people, a, b, None
        return
    sql("insert into auth.users(id,email) values (:'a',:'a'||'@example.invalid'),(:'b',:'b'||'@example.invalid');", a=a, b=b)
    db = RealRPC()
    store = instance(db, tmp_path, max_projects=2)
    try:
        yield app_for(store, people), store, people, a, b, db
    finally:
        sql("delete from bird.code_projects where user_id in (:'a',:'b');"
            "delete from auth.users where id in (:'a',:'b');", a=a, b=b)


def create(client):
    result = client.post(PATH + "new", json={"name": NAME, "files": [{"path": "index.html", "text": "<h1>A</h1>"}]})
    assert result.status_code == 200, result.text
    return result.json()["project"]


def listing(client, projects=()):
    r = client.post(PATH + "list", json={"projects": list(projects)})
    assert r.status_code == 200 and "no-store" in r.headers["cache-control"]
    return r.json()


def test_own_inventory_across_workers_and_revision_bound_removal(library, tmp_path):
    c, store, users, a, b, db = library
    token = create(c)
    cold = instance(db, tmp_path, "cold", max_projects=2) if db else codegit_web.Store(store.root, SECRET)
    client = app_for(cold, users)
    data = listing(client)
    assert data["usage"]["count"] == 1 and not data["pending"]
    row, = data["projects"]
    assert row["name"] == NAME and row["files_count"] == 1 and row["project"] == token
    assert row["bytes"] > 0 and row["updated"] > 0 and row["branch"] == "main"
    assert client.post(PATH + "identify", json={"ref": row["ref"]}).json()["name"] == NAME
    if db:
        raw = sql("select body from bird.code_project_cards where id=:'pid';", pid=store._dir(token).name)
        assert raw and NAME not in raw and token not in raw
        assert data["usage"]["max_count"] == 2
    assert client.post(PATH + "rename", json={"project": token, "name": "  Rapport  "}).json()["name"] == "Rapport"
    assert c.post(PATH + "delete", json={"ref": row["ref"], "confirm": True}).status_code == 409
    updated, = listing(c)["projects"]
    assert updated["name"] == "Rapport" and updated["code"] == row["code"]
    remove = {"ref": updated["ref"], "confirm": True}
    for confirmation in (False, "true", 1, None):
        assert c.post(PATH + "delete", json={**remove, "confirm": confirmation}).status_code in (400, 422)
    assert c.post(PATH + "delete", json={**remove, "ref": "x." + remove["ref"]}).status_code == 404
    users["id"] = b
    assert listing(c, [token])["projects"] == []
    assert c.post(PATH + "rename", json={"project": token, "name": "X"}).status_code == 404
    assert c.post(PATH + "delete", json=remove).status_code == 404
    assert c.post(PATH + "identify", json={"ref": row["ref"]}).status_code == 404
    users["id"] = None
    assert c.post(PATH + "list", json={}).status_code == 401
    assert c.post(PATH + "delete", json=remove).status_code == 401
    users["id"] = a
    assert c.post(PATH + "delete", json=remove, headers={"X-Bird-Workspace": "stale"}).status_code == 412
    assert c.post(PATH + "delete", json=remove).json() == {"ok": True}
    assert listing(client)["usage"]["count"] == 0
    assert client.post(PATH + "state", json={"project": token}).status_code == 404
    assert not db or not db.objects


def test_reservations_cannot_be_removed_and_expired_links_are_rejected(library, monkeypatch):
    c, store, _, a, _, db = library
    token, _ = store.new("Réservé", {"kind": "bird"}, owner="user:" + a)
    known = create(c)
    data = listing(c, [token])
    assert data["pending"] == 1 and data["usage"]["count"] == 2 and len(data["projects"]) == 1
    assert data["projects"][0]["project"] == known
    assert c.post(PATH + "rename", json={"project": token, "name": "Test"}).status_code == 404
    if db:
        args = {"id": store._dir(token).name, "version": 0, "owner": "user:" + a}
        assert not rpc("bird_code_account", "remove", args)["ok"]
    now = tokens.time.time()
    with monkeypatch.context() as mp:
        mp.setattr(tokens.time, "time", lambda: now + 1900)
        assert c.post(PATH + "delete", json={"ref": data["projects"][0]["ref"], "confirm": True}).status_code == 404
    assert listing(c)["usage"]["count"] == 2


def test_legacy_projects_identified_on_demand_and_safe_source_only(library):
    c, store, users, a, b, db = library
    token, repo = store.new("Privé", {"kind": "github", "full_name": "demo/site", "url": "private-url"}, owner="user:" + a)
    with store.lock(token):
        repo.commit({"a.txt": b"a"}, "Ajout")
        meta = store.meta(token)
        meta.pop("account_nonce", None)
        store.write_meta(token, meta)
    if db:
        sql("delete from bird.code_project_cards where id=:'pid';", pid=store._dir(token).name)
    unknown, = listing(c)["projects"]
    assert unknown["project"] is None
    data = c.post(PATH + "identify", json={"ref": unknown["ref"]}).json()
    assert data["name"] == "Privé" and data["source"] == {"kind": "github", "full_name": "demo/site"}
    assert "private-url" not in json.dumps(data)
    assert listing(c, [token])["projects"][0]["project"] == token
    assert data["project"] is None
    body = {"ref": data["ref"], "format": "zip"}
    route = PATH + "export_by_ref"
    response = c.post(route, json=body)
    assert response.status_code == 200 and "no-store" in response.headers["cache-control"]
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        assert archive.read("Prive/a.txt") == b"a"
    bundle = c.post(route, json={**body, "format": "bundle"})
    assert bundle.status_code == 200 and gitrepo.read_bundle(bundle.content)[1] == repo.ref()
    assert c.post(route, json={**body, "rev": "main"}).status_code == 422
    assert c.post(PATH + "rename", json={"ref": data["ref"], "name": "Other"}).status_code == 422
    users["id"] = b
    assert c.post(route, json=body).status_code == 404
    users["id"] = a
    assert c.post(PATH + "rename", json={"project": token, "name": "Updated"}).status_code == 200
    assert c.post(route, json=body).status_code == 409


@pytest.mark.parametrize("library", [pytest.param("pg", marks=PG)], indirect=True)
def test_sql_permissions_and_racing_owner_byte_limit(library):
    _, store, _, a, b, db = library
    assert db
    for role in ("anon", "authenticated", "service_role"):
        assert sql("select has_function_privilege(:'r','public.bird_code_account(text,jsonb)','execute');",
                   r=role) == ("t" if role == "service_role" else "f")
        assert sql("select has_table_privilege(:'r','bird.code_project_cards','select,insert,update,delete');", r=role) == "f"
    owner = "user:" + a
    args = []
    for _ in range(2):
        token, _ = store.new("N", {}, owner=owner)
        pid = store._dir(token).name
        args.append({"id": pid, "owner": owner, "version": 0, "path": f"{pid}/1-abcdef1234567890.bin", "key_id": "k1",
                     "head": "b" * 40, "size": 6, "max_owner_bytes": 10, "max_project_bytes": 10, "card": "x" * 80})
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda p: rpc("bird_code_account", "commit", p), args))
    assert sorted(r.get("code", "ok") for r in results) == ["ok", "quota"]
    got = rpc("bird_code_account", "list", {"owner": owner})
    row, = got["projects"]
    assert got["bytes"] == 6 and got["pending"] == 1
    assert not rpc("bird_code_account", "remove", {**row, "owner": "user:" + b})["ok"]
    assert not rpc("bird_code_account", "remove", {**row, "owner": owner, "version": 0})["ok"]
