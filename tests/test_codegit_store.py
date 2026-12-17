"""Code projects kept in Bird's Supabase (birds/web/codegit_store.py, 0015_code_projects.sql) against a fake Supabase
(the SQL function's contract and the Storage bucket, in memory, over a mock transport: no network). Two stores with
two cache folders are two serverless instances: hydrate, cache by version, concurrent commits (nothing lost),
ownership, TTL, quotas, encryption at rest, and the choice of the store."""

from __future__ import annotations

import base64
import json
import os
import re
import time
import uuid

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from birds.canvas import gitrepo
from birds.canvas.gitrepo import GitError
from birds.web import codegit_store as cs
from birds.web import codegit_web
from birds.web.studio import identity
from birds.web.workspace import crypto

SECRET = b"s" * 32
URL = "https://db.example.supabase.co"
KEY = "sb_secret_test"
RING = crypto.Keyring([("k1", b"\x07" * 32)])
ALICE = str(uuid.UUID(int=1))
BOB = str(uuid.UUID(int=2))


class FakeSupabase:
    """``public.bird_code`` (same rules as the SQL) and the private bucket, behind the REST and Storage endpoints."""

    def __init__(self):
        self.rows: dict[str, dict] = {}
        self.objects: dict[str, bytes] = {}
        self.users = {ALICE, BOB}
        self.now = time.time()
        self.calls: list[str] = []
        self.gets = 0
        self.before_commit = None  # a hook: another instance writes between this one's upload and its swap

    def __call__(self, request: httpx.Request) -> httpx.Response:
        assert request.headers["apikey"] == KEY and request.headers["authorization"] == f"Bearer {KEY}"
        path = request.url.path
        if path in ("/rest/v1/rpc/bird_code", "/rest/v1/rpc/bird_code_account"):
            body = json.loads(request.content)
            self.calls.append(body["op"])
            return httpx.Response(200, json=self.rpc(body["op"], body["args"]))
        m = re.fullmatch(r"/storage/v1/object/code-projects(?:/(.+))?", path)
        assert m, path
        if request.method == "POST":
            assert request.headers["x-upsert"] == "false" and m.group(1) not in self.objects
            self.objects[m.group(1)] = request.content
            return httpx.Response(200, json={"Key": "code-projects/" + m.group(1)})
        if request.method == "GET":
            self.gets += 1
            if m.group(1) not in self.objects:
                return httpx.Response(400, json={"statusCode": "404", "error": "not_found"})
            return httpx.Response(200, content=self.objects[m.group(1)])
        if request.method == "DELETE":
            for p in json.loads(request.content)["prefixes"]:
                self.objects.pop(p, None)
            return httpx.Response(200, json=[])
        raise AssertionError(request.method)

    def rpc(self, op, a):  # noqa: C901 - one branch per operation, like the SQL
        r = self.rows.get(a.get("id"))
        gone = r is not None and r["owner"].startswith("user:") and r["user_id"] is None
        if op == "get":
            if r is None or gone:
                return {"ok": False, "code": "not_found"}
            r["used"] = self.now
            return {"ok": True, **{k: r[k] for k in ("id", "owner", "version", "head", "path", "key_id", "size")}}
        if op == "create":
            assert re.fullmatch(r"[0-9a-f]{40}", a["id"]) and re.fullmatch(r"(user:[0-9a-f-]{36}|anon:[0-9a-f]{16})",
                                                                             a["owner"])  # fmt: skip
            uid = a["owner"][5:] if a["owner"].startswith("user:") else None
            if uid and uid not in self.users:
                return {"ok": False, "code": "not_found"}
            if sum(x["owner"] == a["owner"] for x in self.rows.values()) >= a["max_projects"]:
                return {"ok": False, "code": "quota"}
            if r is not None:
                return {"ok": False, "code": "exists"}
            self.rows[a["id"]] = {
                "id": a["id"],
                "owner": a["owner"],
                "user_id": uid,
                "version": 0,
                "head": None,
                "path": None,
                "key_id": None,
                "size": 0,
                "created": self.now,
                "used": self.now,
            }
            return {"ok": True, "version": 0}
        if op == "commit":
            if self.before_commit:
                hook, self.before_commit = self.before_commit, None
                hook()
                r = self.rows.get(a["id"])
            if r is None or gone:
                return {"ok": False, "code": "not_found"}
            if r["version"] != a["version"]:
                return {"ok": False, "code": "conflict", "version": r["version"]}
            if a["size"] > a["max_project_bytes"]:
                return {"ok": False, "code": "too_large", "version": r["version"]}
            used = sum(x["size"] for x in self.rows.values() if x["owner"] == r["owner"] and x["id"] != r["id"])
            if used + a["size"] > a["max_owner_bytes"]:
                return {"ok": False, "code": "quota", "version": r["version"]}
            assert re.fullmatch(r"[0-9a-f]{40}/[0-9]{1,12}-[0-9a-f]{8,32}\.bin", a["path"])
            old = r["path"]
            r.update(version=r["version"] + 1, path=a["path"], key_id=a["key_id"], head=a["head"] or None,
                     size=a["size"], used=self.now)  # fmt: skip
            return {"ok": True, "version": r["version"], "old_path": old}
        if op == "delete":
            r = self.rows.pop(a["id"], None)
            return {"ok": r is not None, "path": r and r["path"]}
        if op == "usage":
            mine = [x for x in self.rows.values() if x["owner"] == a["owner"]]
            return {"ok": True, "projects": len(mine), "bytes": sum(x["size"] for x in mine)}
        if op == "expired":
            paths = []
            for k, x in list(self.rows.items()):
                if (x["used"] < self.now - a["days"] * 86400 or (x["owner"].startswith("user:") and x["user_id"] is None)
                        or (x["version"] == 0 and x["created"] < self.now - 86400)):  # fmt: skip
                    del self.rows[k]
                    if x["path"]:
                        paths.append(x["path"])
            return {"ok": True, "paths": paths}
        raise AssertionError(op)


def instance(fake, tmp_path, name="a", **kw) -> cs.RemoteStore:
    client = httpx.Client(transport=httpx.MockTransport(fake))
    return cs.RemoteStore(cs.SupabaseCode(URL, KEY, client=client), RING, SECRET, 30.0, cache=tmp_path / name, **kw)


OWNER = "anon:" + "0" * 16


def make(store, files=None, owner=OWNER):
    token, repo = store.new("Ma page", {"kind": "canvas"}, owner=owner)
    with store.lock(token):
        sha, _ = repo.commit(files or {"index.html": b"<h1>Bonjour</h1>\n"}, "Premiere version")
        meta = store.meta(token)
        meta.setdefault("sources", {})[sha] = "first"
        store.write_meta(token, meta)
    return token


def commit(store, token, files, message, remove=()):
    repo = store.open(token)
    with store.lock(token):
        head = repo.ref()
        tree = repo.read_tree(repo.commit_of(head).tree)
        cur = {p: repo.get(s)[1] for p, (m, s) in tree.items()}
        cur.update(files)
        for p in remove:
            cur.pop(p, None)
        sha, _ = repo.commit(cur, message)
        meta = store.meta(token)
        meta.setdefault("sources", {})[sha] = message
        store.write_meta(token, meta)
    return sha


def files_of(store, token):
    return store.open(token).files_at(None)


def test_discard_empty_releases_only_an_unpublished_reservation_under_lock(tmp_path):
    fake = FakeSupabase()
    a, b = instance(fake, tmp_path, "a"), instance(fake, tmp_path, "b")
    token, _ = a.new("Minuteur", {"kind": "bird"}, owner=OWNER)
    original = a.meta(token)
    with pytest.raises(GitError, match="not_found"):
        b.open(token)  # a zero-version reservation is private to the creating instance
    with a.lock(token):
        with pytest.raises(GitError, match="conflict"):
            a.discard_empty(token, original)
    assert not a.discard_empty(token, original)  # the lock published version 1, even without files
    assert not b.open(token).ref()
    assert len(fake.rows) == 1 and len(fake.objects) == 1

    empty, _ = a.new("Autre", {"kind": "bird"}, owner=OWNER)
    assert a.discard_empty(empty, a.meta(empty))
    assert len(fake.rows) == 1 and len(fake.objects) == 1
    assert fake.calls.count("commit") == 1  # no upload and no publication for a discarded project


def test_a_project_made_on_one_instance_opens_on_another_and_is_cached_by_version(tmp_path):
    fake = FakeSupabase()
    a, b = instance(fake, tmp_path, "a"), instance(fake, tmp_path, "b")
    token = make(a)
    row = next(iter(fake.rows.values()))
    assert row["version"] == 1 and row["owner"] == OWNER and len(fake.objects) == 1
    # the database and the bucket never see the capability
    assert token[3:] not in json.dumps(fake.rows) and all(token[3:] not in p for p in fake.objects)
    assert files_of(b, token) == {"index.html": b"<h1>Bonjour</h1>\n"}
    assert b.meta(token)["name"] == "Ma page" and b.persistent
    n = fake.gets
    b.open(token)
    assert codegit_web.state(b, token, b.open(token))["persistent"]
    assert fake.gets == n  # same version: no second download
    sha = commit(a, token, {"a.txt": b"A"}, "Ajoute a")
    assert b.open(token).ref() == sha and fake.gets == n + 1  # a new version: downloaded once
    assert len(fake.objects) == 1  # the older archive is removed once the new one is in place


def test_two_instances_committing_at_once_keep_both_commits(tmp_path):
    fake = FakeSupabase()
    a, b = instance(fake, tmp_path, "a"), instance(fake, tmp_path, "b")
    token = make(a)
    first = b.open(token).ref()
    repo_b = b.open(token)
    with b.lock(token):  # B writes on version 1 ...
        b_sha, _ = repo_b.commit({"index.html": b"<h1>Bonjour</h1>\n", "b.txt": b"B"}, "Ajoute b")
        meta = b.meta(token)
        meta.setdefault("sources", {})[b_sha] = "person"
        b.write_meta(token, meta)
        a_sha = commit(a, token, {"a.txt": b"A"}, "Ajoute a")  # ... while A sends version 2
    # B lost the compare-and-swap: its commit was replayed on top of A's, nothing lost
    log = b.open(token).log()
    assert [c.subject for c in log] == ["Ajoute b", "Ajoute a", "Premiere version"]
    assert log[1].sha == a_sha and log[2].sha == first and log[0].sha != b_sha
    assert files_of(b, token) == {"index.html": b"<h1>Bonjour</h1>\n", "a.txt": b"A", "b.txt": b"B"}
    # A sees the same project, and the settings of both writes are kept (the replayed sha takes B's source)
    assert a.open(token).ref() == log[0].sha
    src = a.meta(token)["sources"]
    assert src[a_sha] == "Ajoute a" and src[log[0].sha] == "person"
    assert fake.rows[next(iter(fake.rows))]["version"] == 3 and len(fake.objects) == 1


def test_a_conflict_on_the_same_file_keeps_both_versions_in_the_history(tmp_path):
    fake = FakeSupabase()
    a, b = instance(fake, tmp_path, "a"), instance(fake, tmp_path, "b")
    token = make(a)
    repo_b = b.open(token)
    with b.lock(token):
        repo_b.commit({"index.html": b"<h1>B</h1>\n"}, "Titre B")
        commit(a, token, {"index.html": b"<h1>A</h1>\n", "x.css": b"x"}, "Titre A")
    repo = a.open(token)
    assert [c.subject for c in repo.log()] == ["Titre B", "Titre A", "Premiere version"]
    assert repo.files_at(None) == {"index.html": b"<h1>B</h1>\n", "x.css": b"x"}  # B's file over A's, A's other kept
    assert repo.files_at(repo.log()[1].sha)["index.html"] == b"<h1>A</h1>\n"  # A's version is in the history


def test_a_branch_made_on_one_instance_while_the_other_commits(tmp_path):
    fake = FakeSupabase()
    a, b = instance(fake, tmp_path, "a"), instance(fake, tmp_path, "b")
    token = make(a)
    repo_b = b.open(token)
    with b.lock(token):
        repo_b.create_branch("essai")
        repo_b.set_head("essai")
        commit(a, token, {"a.txt": b"A"}, "Ajoute a")
    repo = a.open(token)
    assert repo.head_branch() == "essai" and {x["name"] for x in repo.branches()} == {"essai", "main"}
    assert repo.files_at("main")["a.txt"] == b"A"


def test_a_lost_race_at_the_database_itself_is_replayed(tmp_path):
    """The other instance writes between this one's upload and its compare-and-swap."""
    fake = FakeSupabase()
    a, b = instance(fake, tmp_path, "a"), instance(fake, tmp_path, "b")
    token = make(a)
    b.open(token)
    fake.before_commit = lambda: commit(a, token, {"a.txt": b"A"}, "Ajoute a")
    commit(b, token, {"b.txt": b"B"}, "Ajoute b")
    assert sorted(files_of(a, token)) == ["a.txt", "b.txt", "index.html"]
    assert len(fake.objects) == 1  # the archive of the lost send is removed


def test_a_write_that_fails_sends_nothing(tmp_path):
    fake = FakeSupabase()
    a = instance(fake, tmp_path)
    token = make(a)
    repo = a.open(token)
    version = fake.rows[next(iter(fake.rows))]["version"]
    with pytest.raises(GitError), a.lock(token):
        repo.commit({"index.html": b"half"}, "Moitie")
        raise GitError("bad_edit")
    assert fake.rows[next(iter(fake.rows))]["version"] == version
    assert files_of(a, token) == {"index.html": b"<h1>Bonjour</h1>\n"}  # downloaded again, clean


def test_a_refused_first_write_keeps_the_new_project_and_the_next_write_is_sent(tmp_path):
    """Live 17/12/2026 (a 3D lawnmower game): the first page was refused as incomplete inside the lock, the lock
    forgot the version-zero reservation, which exists only in this instance, and the next read ended the turn with
    « Ce projet n'est plus sur le serveur »."""
    fake = FakeSupabase()
    a = instance(fake, tmp_path)
    token, repo = a.new("Tondeuse", {"kind": "bird"}, owner=OWNER)
    original = a.meta(token)
    with pytest.raises(GitError, match="incomplete_html"), a.lock(token):
        raise GitError("incomplete_html", "index.html stops before </html>")
    assert not a.open(token).ref() and a.meta(token) == original
    # a half-done write (a commit on two branches, its settings) is undone too: nothing of it is kept or sent
    with pytest.raises(GitError, match="bad_edit"), a.lock(token):
        sha, _ = repo.commit({"index.html": b"<p>moitie</p>"}, "Moitie")
        repo.create_branch("essai/un", sha)
        a.write_meta(token, {**a.meta(token), "sources": {sha: "model"}})
        raise GitError("bad_edit")
    assert not a.open(token).ref() and not a.open(token).branches() and a.meta(token) == original
    assert not fake.objects and "commit" not in fake.calls and next(iter(fake.rows.values()))["version"] == 0
    d = a._dir(token)
    assert not any(p.is_file() for p in (d / "objects").rglob("*")) and not (d / "refs" / "heads" / "essai").exists()
    with a.lock(token):
        repo.commit({"index.html": b"<h1>Tondeuse</h1>\n"}, "Premiere version")
    other = instance(fake, tmp_path, "b")
    assert files_of(other, token) == {"index.html": b"<h1>Tondeuse</h1>\n"}
    assert not other.open(token).has(sha)  # the undone commit was never packed into the published archive
    assert instance(fake, tmp_path, "c").meta(token)["name"] == "Tondeuse"


def test_a_refused_first_write_still_lets_an_unused_reservation_be_released(tmp_path):
    fake = FakeSupabase()
    a = instance(fake, tmp_path)
    token, _ = a.new("Vide", {"kind": "bird"}, owner=OWNER)
    original = a.meta(token)
    with pytest.raises(GitError, match="placeholder"), a.lock(token):
        raise GitError("placeholder")
    assert a.discard_empty(token, original) and not fake.rows and not fake.objects


@pytest.mark.parametrize("limit", ["max_project_bytes", "max_owner_bytes"])
def test_a_first_send_refused_for_its_size_leaves_nothing_behind_for_a_smaller_retry(tmp_path, limit):
    fake = FakeSupabase()
    a = instance(fake, tmp_path, **{limit: 20_000})
    token, repo = a.new("Gros", {"kind": "bird"}, owner=OWNER)
    with pytest.raises(GitError, match="too_large" if limit == "max_project_bytes" else "quota"), a.lock(token):
        repo.commit({"photo.bin": os.urandom(40_000)}, "Trop gros")
    with a.lock(token):
        repo.commit({"index.html": b"<h1>Petit</h1>\n"}, "Petit")
    assert files_of(instance(fake, tmp_path, "b"), token) == {"index.html": b"<h1>Petit</h1>\n"}


@pytest.mark.parametrize("version", [0, 1])
@pytest.mark.parametrize("error", [httpx.WriteTimeout("upload timed out"), httpx.ConnectError("reset")])
def test_an_upload_cut_by_the_network_is_a_store_error_and_the_write_is_undone(tmp_path, monkeypatch, version, error):
    fake = FakeSupabase()
    a = instance(fake, tmp_path)
    if version:
        token = make(a)
        repo = a.open(token)
    else:
        token, repo = a.new("Jeu", {"kind": "bird"}, owner=OWNER)
    put = a.remote.put

    def cut(path, data):
        raise error

    monkeypatch.setattr(a.remote, "put", cut)
    with pytest.raises(GitError, match="store_error"), a.lock(token):
        repo.commit({"index.html": b"<h1>Jamais envoye</h1>\n"}, "Perdu")
    monkeypatch.setattr(a.remote, "put", put)
    # this instance shows what the database has, never the unsent write
    assert files_of(a, token) == {"index.html": b"<h1>Bonjour</h1>\n"} if version else not a.open(token).ref()
    assert next(iter(fake.rows.values()))["version"] == version
    with a.lock(token):
        a.open(token).commit({"index.html": b"<h1>Envoye</h1>\n"}, "Envoye")
    assert files_of(instance(fake, tmp_path, "b"), token) == {"index.html": b"<h1>Envoye</h1>\n"}


def test_a_concurrent_read_never_swaps_the_folder_of_a_write_being_undone(tmp_path, monkeypatch):
    """Inside one instance: while a write enters on a version-zero reservation, another instance publishes version 1
    (the Atelier recovery) and a thread of this instance opens the project. The read waits for the write's entry,
    keeps out of its folder, and the version-1 commit is still there for the next write."""
    import threading

    fake = FakeSupabase()
    a, b = instance(fake, tmp_path, "a"), instance(fake, tmp_path, "b")
    owner = "user:" + ALICE
    token, _ = a.new("Jeu", {"kind": "bird"}, owner=owner)
    state_of, done = cs._state_of, threading.Event()

    def entered(d):
        before = state_of(d)
        if d.parent == a.root:
            cold = b.open_reserved(token, owner)
            with b.recovery_lock(token):
                cold.commit({"main.py": b"vm"}, "recovery")
            threading.Thread(target=lambda: (a.open(token), done.set())).start()
            assert not done.wait(0.3)  # the read waits for this write's entry
        return before

    monkeypatch.setattr(cs, "_state_of", entered)
    with pytest.raises(GitError, match="incomplete_html"), a.lock(token):
        raise GitError("incomplete_html")
    assert done.wait(5)
    monkeypatch.setattr(cs, "_state_of", state_of)
    local = a.open(token)
    with a.lock(token):
        local.commit({**local.files_at(local.ref()), "index.html": b"<h1>Jeu</h1>\n"}, "Page")
    published = instance(fake, tmp_path, "c").open(token)
    assert [c.subject for c in published.log()] == ["Page", "recovery"]
    assert set(published.files_at()) == {"index.html", "main.py"}


@pytest.mark.parametrize("case", ["upload", "rpc", "lost_ack"])
def test_a_first_send_that_fails_keeps_the_reservation_for_a_retry(tmp_path, monkeypatch, case):
    """The first send of a new project fails: the write is undone, the project stays open here (the turn goes on);
    when the send went through after all, the next read gets the database's version."""
    fake = FakeSupabase()
    a = instance(fake, tmp_path)
    token, repo = a.new("Jeu", {"kind": "bird"}, owner=OWNER)
    original = a.meta(token)
    put, rpc = a.remote.put, a.remote.call

    def upload(path, data):
        raise cs.RemoteError("timeout")

    def call(op, args):
        if op == "commit" and case == "lost_ack":
            rpc(op, args)
        if op == "commit":
            raise cs.RemoteError("timeout")
        return rpc(op, args)

    monkeypatch.setattr(a.remote, "put", upload if case == "upload" else put)
    monkeypatch.setattr(a.remote, "call", call if case != "upload" else rpc)
    with pytest.raises(GitError, match="store_error"), a.lock(token):
        repo.commit({"index.html": b"<h1>Jeu</h1>\n"}, "Premiere version")
    monkeypatch.setattr(a.remote, "put", put)
    monkeypatch.setattr(a.remote, "call", rpc)
    if case == "lost_ack":
        assert files_of(a, token) == {"index.html": b"<h1>Jeu</h1>\n"}  # it went through: read back, never lost
        return
    assert not a.open(token).ref() and a.meta(token) == original
    with a.lock(token):
        repo.commit({"index.html": b"<h1>Jeu</h1>\n"}, "Premiere version")
    assert files_of(instance(fake, tmp_path, "b"), token) == {"index.html": b"<h1>Jeu</h1>\n"}


def test_archives_are_sealed_with_the_data_key_and_bound_to_their_project_and_version(tmp_path):
    fake = FakeSupabase()
    a = instance(fake, tmp_path)
    t1 = make(a, {"secret.txt": b"TOP-SECRET-CONTENT"})
    t2 = make(a, {"other.txt": b"other"})
    blob = next(iter(fake.objects.values()))
    assert b"TOP-SECRET" not in blob and b"Ma page" not in blob and blob[:1] == crypto.VERSION
    assert "Ma page" not in json.dumps(fake.rows)
    # another project's archive swapped under this row does not open (associated data: owner, id, version)
    r1, r2 = (fake.rows[a._dir(t).name] for t in (t1, t2))
    r1["path"], r1["key_id"] = r2["path"], r2["key_id"]
    fresh = instance(fake, tmp_path, "c")
    with pytest.raises(GitError) as e:
        fresh.open(t1)
    assert e.value.code == "store_error"
    with pytest.raises(ValueError):
        cs.RemoteStore(cs.SupabaseCode(URL, KEY), None, SECRET)


def test_projects_per_owner_and_bytes_are_capped(tmp_path):
    fake = FakeSupabase()
    a = instance(fake, tmp_path, max_projects=2)
    make(a)
    make(a)
    with pytest.raises(GitError) as e:
        make(a)
    assert e.value.code == "quota"
    make(a, owner="anon:" + "1" * 16)  # someone else's count
    small = instance(fake, tmp_path, "s", max_owner_bytes=3000)
    token = make(small, owner="anon:" + "2" * 16)
    version = fake.rows[small._dir(token).name]["version"]
    with pytest.raises(GitError) as e:
        commit(small, token, {"big.bin": os.urandom(20_000)}, "Gros fichier")
    assert e.value.code == "quota" and fake.rows[small._dir(token).name]["version"] == version
    assert "big.bin" not in files_of(small, token)  # the cache is read again: the refused write is not there
    assert small.usage("anon:" + "2" * 16)["projects"] == 1
    tiny = instance(fake, tmp_path, "t", max_project_bytes=500)
    with pytest.raises(GitError) as e:
        make(tiny, {"a.bin": os.urandom(5000)}, owner="anon:" + "3" * 16)
    assert e.value.code == "too_large"


def test_untouched_projects_expire_with_their_archive_and_a_deleted_account_takes_its_projects(tmp_path):
    fake = FakeSupabase()
    a = instance(fake, tmp_path)
    old = make(a)
    kept = make(a, owner=f"user:{ALICE}")
    fake.rows[a._dir(old).name]["used"] = fake.now - 31 * 86400
    a._swept = 0
    assert a.sweep(now=time.time()) == 1
    assert a._dir(old).name not in fake.rows and len(fake.objects) == 1
    with pytest.raises(GitError):
        instance(fake, tmp_path, "b").open(old)
    # an account deleted: its project is refused at once, then swept
    fake.rows[a._dir(kept).name]["user_id"] = None
    with pytest.raises(GitError) as e:
        instance(fake, tmp_path, "c").open(kept)
    assert e.value.code == "not_found"
    a._swept = 0
    assert a.sweep(now=time.time()) == 1 and not fake.objects
    # a store that cannot be reached: « try again », never a crash
    broken = cs.RemoteStore(cs.SupabaseCode(URL, KEY, client=httpx.Client(transport=httpx.MockTransport(
        lambda r: httpx.Response(503)))), RING, SECRET, cache=tmp_path / "x")  # fmt: skip
    with pytest.raises(GitError) as e:
        broken.open(kept)
    assert e.value.code == "store_error"


# ------------------------------------------------------------------ over HTTP, two instances, two people


class Settings:
    signing_secret = SECRET
    pin_dns = False


def app_for(store, who):
    app = FastAPI()
    codegit_web.register(app, Settings(), guard_request=lambda r: None, check_access=lambda r: None,
                         rate_allow=lambda r: True, store=store, client_ip=lambda r: "203.0.113.9")  # fmt: skip
    return TestClient(app)


@pytest.fixture
def people(monkeypatch):
    who = {"id": None}
    monkeypatch.setattr(
        identity, "current", lambda request: identity.Identity(who["id"]) if who["id"] else identity.ANONYMOUS
    )
    return who


def test_routes_on_two_instances_and_the_owners_rule(tmp_path, people):
    fake = FakeSupabase()
    ca, cb = app_for(instance(fake, tmp_path, "a"), people), app_for(instance(fake, tmp_path, "b"), people)
    people["id"] = ALICE
    st = ca.post("/api/code/project/new", json={"name": "Site", "files": [{"path": "index.html", "text": "x"}]})
    assert st.status_code == 200, st.text
    st = st.json()
    pid = st["project"]
    assert st["persistent"] and fake.rows[next(iter(fake.rows))]["owner"] == f"user:{ALICE}"
    got = cb.post("/api/code/project/commit", json={"project": pid, "expect": st["head"], "message": "Deux",
                                                    "files": [{"path": "b.txt", "text": "B"}]})  # fmt: skip
    assert got.status_code == 200, got.text
    st2 = ca.post("/api/code/project/state", json={"project": pid}).json()
    assert [x["subject"] for x in st2["log"]] == ["Deux", "Première version du projet"]
    assert st2["log"][0]["source"] == "person"
    br = cb.post("/api/code/project/branch", json={"project": pid, "name": "essai"}).json()
    assert ca.post("/api/code/project/state", json={"project": pid}).json()["branch"] == br["branch"] == "essai"
    bundle = ca.post("/api/code/project/export", json={"project": pid, "format": "bundle"}).content
    imp = cb.post("/api/code/project/import", json={"kind": "bundle", "content": base64.b64encode(bundle).decode()})
    assert imp.status_code == 200 and {x["name"] for x in imp.json()["branches"]} == {"essai", "main"}
    # another person, or a visitor, holding the capability: as if the project did not exist
    for other in (BOB, None):
        people["id"] = other
        r = cb.post("/api/code/project/state", json={"project": pid})
        assert r.status_code == 404 and r.json()["detail"]["code"] == "not_found"
        assert cb.post("/api/code/project/commit", json={"project": pid, "files": []}).status_code == 404
        assert codegit_web.vet_canvas({"kind": "code", "project": {"id": pid}}, object()) == {"kind": "code"}
    people["id"] = ALICE
    assert codegit_web.vet_canvas({"kind": "code", "project": {"id": pid}}, object())["project"] == {"id": pid}
    # a visitor's project opens with its capability alone, as on disk; its owner counts the quota per network
    people["id"] = None
    vis = cb.post("/api/code/project/new", json={"files": [{"path": "a.txt", "text": "a"}]}).json()["project"]
    people["id"] = BOB
    assert ca.post("/api/code/project/state", json={"project": vis}).status_code == 200
    assert fake.rows[instance(fake, tmp_path)._dir(vis).name]["owner"].startswith("anon:")


def test_the_quota_and_an_unreachable_store_have_their_own_messages(tmp_path, people):
    fake = FakeSupabase()
    c = app_for(instance(fake, tmp_path, max_projects=1), people)
    assert c.post("/api/code/project/new", json={"files": [{"path": "a", "text": "a"}]}).status_code == 200
    r = c.post("/api/code/project/new", json={"files": [{"path": "a", "text": "a"}], "lang": "en"})
    assert r.status_code == 413 and r.json()["detail"]["code"] == "quota"
    assert r.json()["detail"]["message"].startswith("Your code projects space is full")
    down = cs.RemoteStore(cs.SupabaseCode(URL, KEY, client=httpx.Client(transport=httpx.MockTransport(
        lambda r: httpx.Response(500)))), RING, SECRET, cache=tmp_path / "down")  # fmt: skip
    r = app_for(down, people).post("/api/code/project/state", json={"project": "cp_" + "a" * 32})
    assert r.status_code == 503 and r.json()["detail"]["code"] == "store_error"


def test_the_disk_store_keeps_the_owners_rule_too(tmp_path, people):
    c = app_for(codegit_web.Store(tmp_path / "disk", SECRET), people)
    people["id"] = ALICE
    pid = c.post("/api/code/project/new", json={"files": [{"path": "a", "text": "a"}]}).json()["project"]
    people["id"] = BOB
    assert c.post("/api/code/project/state", json={"project": pid}).status_code == 404
    people["id"] = ALICE
    assert c.post("/api/code/project/state", json={"project": pid}).status_code == 200


# ------------------------------------------------------------------ which store


class S:
    signing_secret = SECRET
    supabase_url = URL
    supabase_secret_key = KEY


def test_which_store(tmp_path, monkeypatch):
    key = "k1:" + base64.urlsafe_b64encode(b"\x01" * 32).decode()
    monkeypatch.delenv("BIRD_DATA_KEY", raising=False)
    assert cs.kind_from({"VERCEL": "1"}, S) == "disk"  # no data key: never an archive in clear
    assert cs.kind_from({"BIRD_CODE_STORE": "supabase"}, S) == "disk"
    monkeypatch.setenv("BIRD_DATA_KEY", key)
    assert cs.kind_from({"VERCEL": "1"}, S) == "supabase"
    assert cs.kind_from({}, S) == "disk"  # Bird local, a VPS: the disk
    assert cs.kind_from({"VERCEL": "1", "BIRD_CODE_DIR": "/data"}, S) == "disk"
    assert cs.kind_from({"VERCEL": "1", "BIRD_CODE_STORE": "disk"}, S) == "disk"
    assert cs.kind_from({"BIRD_CODE_STORE": "supabase"}, S) == "supabase"

    class NoDb(S):
        supabase_url = None

    assert cs.kind_from({"VERCEL": "1"}, NoDb) == "disk"
    st = cs.store_from(S, {"BIRD_CODE_STORE": "supabase", "BIRD_CODE_MAX_PROJECTS": "7", "BIRD_CODE_QUOTA_MB": "10",
                           "BIRD_CODE_TTL_DAYS": "5"})  # fmt: skip
    assert isinstance(st, cs.RemoteStore) and st.max_projects == 7 and st.max_owner_bytes == 10_000_000
    assert st.ttl == 5 * 86400 and KEY not in repr(st.remote)
    disk = cs.store_from(S, {"BIRD_CODE_DIR": str(tmp_path / "d")})
    assert type(disk) is codegit_web.Store and disk.persistent


def test_the_migration_keeps_browsers_out():
    sql = open(os.path.join(os.path.dirname(__file__), "..", "deploy", "supabase", "migrations",
                            "0015_code_projects.sql")).read()  # fmt: skip
    assert (
        "enable row level security" in sql
        and "revoke all on bird.code_projects from public, anon, authenticated" in sql
    )
    assert "grant execute on function public.bird_code(text, jsonb) to service_role" in sql
    assert re.search(r"values \('code-projects', 'code-projects', false", sql)
    assert "as restrictive for all to anon, authenticated" in sql
    assert set(re.findall(r"'(\w+)'", re.search(r"if op not in \(([^)]*)\)", sql).group(1))) == set(cs.OPS)


def test_pack_and_unpack_refuse_links(tmp_path):
    import io
    import tarfile

    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        info = tarfile.TarInfo("HEAD")
        info.type, info.linkname = tarfile.SYMTYPE, "/etc/passwd"
        tar.addfile(info)
    with pytest.raises(GitError):
        cs.unpack(buf.getvalue(), tmp_path / "x")
    repo = gitrepo.Repo.init(tmp_path / "r")
    repo.commit({"a": b"1"}, "un")
    cs.unpack(cs.pack(tmp_path / "r"), tmp_path / "copy")
    assert gitrepo.Repo(tmp_path / "copy").files_at(None) == {"a": b"1"}


def test_invalidated_cache_never_turns_an_account_project_into_an_anonymous_one(tmp_path):
    remote = instance(FakeSupabase(), tmp_path)
    owner = "user:" + ALICE
    token = make(remote, owner=owner)
    remote.open(token)
    assert remote.allowed(token, owner) and not remote.allowed(token, "user:" + BOB)
    # A refused write clears the snapshot before another request checks access.
    remote._snaps.clear()
    assert not remote.allowed(token, "user:" + BOB) and not remote.allowed(token, "")
    remote.open(token)
    assert remote.allowed(token, owner) and not remote.allowed(token, "user:" + BOB)


def test_detached_recovery_reservation_is_owner_only_and_cannot_replay_over_an_edit(tmp_path):
    fake = FakeSupabase()
    a, b = instance(fake, tmp_path, "first"), instance(fake, tmp_path, "cold")
    owner = "user:" + ALICE
    token, repo = a.new("A", {"kind": "bird"}, owner=owner)
    with pytest.raises(GitError, match="not_found"):
        b.open_reserved(token, "user:" + BOB)
    cold = b.open_reserved(token, owner)
    assert not cold.ref() and not fake.objects

    def intervening_edit():
        with a.lock(token):
            repo.commit({"main.py": b"human version"}, "first human edit")

    fake.before_commit = intervening_edit
    with pytest.raises(GitError, match="conflict"), b.recovery_lock(token):
        cold.commit({"main.py": b"vm version"}, "recovery")
    assert files_of(b, token) == {"main.py": b"human version"}
    assert len(fake.objects) == 1
