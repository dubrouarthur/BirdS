"""Private project settings. No live network, database or credentials."""
import base64
import json

import pytest

from birds.web import project_http
from birds.web.studio import identity
from birds.workshop.project_env import runtime
from tests import test_codegit_store as stores
from tests.test_atelier_public_web import USER
from tests.test_atelier_public_web import project as project
from tests.test_session_panel_web import new_project, panel_plan

API = "/api/session/environment"
OWNER = "user:" + USER.user_id
URL = "https://api.example.org/v1/books"
TICKET = {"auth": "bearer", "url": URL, "value": "test-field-495782"}
KEY = "test:" + base64.urlsafe_b64encode(b"k" * 32).decode()


def test_single_save_scoped_private_settings_and_rotation(project, monkeypatch):
    client, store, pid = project
    monkeypatch.setenv("BIRD_DATA_KEY", KEY)
    other = new_project(client, 1)
    read = client.post(API, json={"project": pid}).json()
    assert read["secret_storage"] and not any(read[k] for k in ("variables", "ports", "secrets"))
    change = {"project": pid, "revision": read["revision"], "variables": {"SITE_TITLE": "Conférence"},
              "mode": "hosts", "hosts": ["api.example.org"], "packages": False, "ports": [5173, 3000],
              "secrets": {"BOOKS": TICKET}}
    saved = client.post(API, json=change)
    assert saved.status_code == 200 and saved.json()["variables"] == ["SITE_TITLE"]
    data = saved.json()
    assert not data["package_access"] and data["public_web"]["hosts"] == ["api.example.org"]
    assert data["secrets"] == [{"name": "BOOKS", "auth": "bearer", "url": URL}]
    assert data["ports"] == [5173, 3000] and data["revision"] != read["revision"]
    assert runtime(store.meta(pid)).variables == {"SITE_TITLE": "Conférence"}
    assert "Conférence" not in saved.text and TICKET["value"] not in json.dumps(store.meta(pid))
    assert TICKET["value"] not in saved.text
    snapshot = client.post("/api/session/state", json={"project": pid}).text
    assert all(v not in snapshot for v in ("Conférence", TICKET["value"], "BOOKS", URL))
    assert project_http.resolve(store, pid, OWNER, URL) == ("Authorization", "Bearer " + TICKET["value"])
    assert project_http.resolve(store, pid, OWNER, URL + "?more=1") is None
    assert project_http.resolve(store, pid, OWNER, URL + "/latest") is None
    assert project_http.resolve(store, pid, "user:other", URL) is None
    assert project_http.resolve(store, other, OWNER, URL) is None
    store.write_meta(other, store.meta(pid))
    assert project_http.resolve(store, other, OWNER, URL) is None
    assert client.post(API, json=change).status_code == 409
    rotate = client.post(API, json={"project": pid, "revision": data["revision"],
                                    "secrets": {"BOOKS": dict(TICKET, auth="x-api-key", value="next-demo")}})
    assert rotate.status_code == 200 and "next-demo" not in rotate.text
    assert project_http.resolve(store, pid, OWNER, URL) == ("X-API-Key", "next-demo")
    off = client.post(API, json={"project": pid, "revision": rotate.json()["revision"], "mode": "off"})
    assert project_http.resolve(store, pid, OWNER, URL) is None
    gone = client.post(API, json={"project": pid, "revision": off.json()["revision"], "mode": "ask",
                                  "secrets": {"BOOKS": None}, "variables": {"SITE_TITLE": None}, "ports": []}).json()
    assert not any(gone[k] for k in ("variables", "ports", "secrets"))
    assert project_http.resolve(store, pid, OWNER, URL) is None


@pytest.mark.parametrize("patch", [
    {"ports": [22]}, {"ports": [3128]}, {"ports": [8080]}, {"ports": [47613]}, {"ports": [True]},
    {"ports": [3000, 3000]}, {"ports": [10000] * 6}, {"ports": [65536]},
    {"variables": {"BIRD_API_KEY": "secret"}}, {"variables": {"NODE_OPTIONS": "no"}},
    {"variables": {"TEST": "Bearer abcdefghij"}}, {"variables": {"ENV": "/tmp/start"}},
    {"variables": {"TEST": "line1\nline2"}}, {"variables": {"GH_TOKEN": "test"}},
    {"variables": {"GIT_CONFIG": "test"}}, {"variables": {"PORT": "2222"}},
    {"secrets": {"BOOKS": dict(TICKET, value="x\ny")}}, {"secrets": {"BOOKS": dict(TICKET, auth="cookie")}},
    *[{"secrets": {"BOOKS": dict(TICKET, url=url)}} for url in (
        "https://example.com/data?key=x", "http://example.org", "https://api.example.com/#foo",
        "https://localhost/", "https://u:pw@example.com/data", "https://127.0.0.1/admin",
        "https://example.org/../", "https://example.org/%2f", "https://example.org:8443/a")],
])
def test_bad_entry_does_not_apply_the_other_controls(project, monkeypatch, patch):
    client, store, pid = project
    monkeypatch.setenv("BIRD_DATA_KEY", KEY)
    revision = client.post(API, json={"project": pid}).json()["revision"]
    prior = store.meta(pid)
    result = client.post(API, json={"project": pid, "revision": revision, "packages": False, **patch})
    assert result.status_code == 400
    assert store.meta(pid) == prior and TICKET["value"] not in result.text


def test_no_key_no_storage_and_no_settings_for_another_account_or_shared(project, monkeypatch):
    client, store, pid = project
    monkeypatch.delenv("BIRD_DATA_KEY", raising=False)
    initial = client.post(API, json={"project": pid}).json()
    assert not initial["secret_storage"]
    response = client.post(API, json={"project": pid, "revision": initial["revision"], "secrets": {"BOOKS": TICKET}})
    assert response.status_code == 400 and response.json()["detail"]["code"] == "secret_storage"
    assert project_http.KEY not in store.meta(pid)
    panel_plan(client, USER.user_id, "free")
    assert client.post(API, json={"project": pid}).status_code == 404
    other = identity.Identity("21111111-1111-4111-8111-111111111111", USER.email, None)
    monkeypatch.setattr(identity, "current", lambda _: other)
    panel_plan(client, other.user_id, "pro")
    assert client.post(API, json={"project": pid}).status_code == 404


def test_remote_revocation_during_running_project_fails_closed(tmp_path, monkeypatch):
    monkeypatch.setenv("BIRD_DATA_KEY", KEY)
    remote = stores.FakeSupabase()
    remote.users.add(USER.user_id)
    a, b = [stores.instance(remote, tmp_path, name) for name in ("a", "b")]
    pid = stores.make(a, owner=OWNER)
    with a.lock(pid):
        meta = a.meta(pid)
        meta[project_http.KEY] = project_http.changes(meta, {"BOOKS": TICKET}, pid, OWNER)
        a.write_meta(pid, meta)
    with b.lock(pid):
        assert project_http.resolve(b, pid, OWNER, URL)
        with a.lock(pid):
            a.write_meta(pid, {**a.meta(pid), project_http.KEY: {}})
        assert project_http.resolve(b, pid, OWNER, URL) is None
    assert project_http.resolve(b, pid, OWNER, URL) is None


def test_settings_are_readable_but_not_overwritten_during_a_task(project, monkeypatch):
    client, store, pid = project
    read = client.post(API, json={"project": pid}).json()
    meta = store.meta(pid)
    monkeypatch.setattr(store, "published_settings", lambda token, owner: meta if token == pid and owner == OWNER else None,
                        raising=False)
    with store.lock(pid):
        assert client.post(API, json={"project": pid}).json() == read
        assert client.post(API, json={"project": pid, "ports": [3000], "revision": read["revision"]}).status_code == 409
    assert client.post(API, json={"project": pid}).json() == read
