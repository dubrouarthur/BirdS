"""Account-only catalogue of private code projects. No listing by IP or by a visitor capability.

The account index travels in the same transaction as the archive reference. A card contains only
the project's capability and display fields, encrypted with a different record id from its archive.
Old archives can be identified individually without downloading a user's entire account.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
import shutil
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated

from fastapi import Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field, StrictBool

from birds.canvas.gitrepo import GitError, Repo

from . import codegit_web as web
from . import tokens
from .codegit_store import RemoteStore, _read_meta
from .studio import identity
from .workspace import crypto

_PID = re.compile(r"[0-9a-f]{40}")
Project = Annotated[str, Field(pattern=r"^cp_[0-9a-f]{32}$")]


class ListBody(BaseModel):
    projects: list[Project] = Field(default_factory=list, max_length=100)
    lang: str = "fr"


class RenameBody(BaseModel):
    project: Project
    name: str = Field(min_length=1, max_length=80)
    lang: str = "fr"


class Reference(BaseModel):
    ref: str = Field(min_length=1, max_length=1024)
    lang: str = "fr"


class DeleteBody(Reference):
    confirm: StrictBool


class ExportByRef(Reference, extra="forbid"):
    format: str = Field(pattern=r"^(zip|bundle)$")


def _card(repo, meta, token):
    head = repo.ref()
    source = meta.get("source") or {}
    kind = source.get("kind")
    if kind not in ("github", "zip", "bundle", "url", "bird", "canvas"):
        kind = "bird"
    safe = {"kind": kind}
    if kind == "github" and source.get("full_name"):
        safe["full_name"] = str(source["full_name"])[:200]
    return {"project": token, "name": web.clean_name(meta.get("name")), "source": safe,
            "branch": repo.head_branch(), "files_count": len(repo.read_tree(repo.commit_of(head).tree)) if head else 0}


def seal_card(store, repo, token, owner, pid, version):
    card = _card(repo, store.meta(token), token)
    _, body = crypto.seal(store.ring, card, uid=owner, kind="code", rid=f"card:{pid}:{version}")
    return base64.b64encode(body).decode("ascii")


def _remote_card(store, owner, row):
    try:
        box = base64.b64decode(row["card"], validate=True)
        card = crypto.open_(store.ring, row["key_id"], box, uid=owner, kind="code",
                            rid=f"card:{row['id']}:{row['version']}")
        if isinstance(card, dict) and store._dir(card["project"]).name == row["id"]:
            return card
    except (KeyError, TypeError, ValueError, GitError):
        pass
    return None  # an old revision or unavailable key must never hide the other projects


def _disk_project(store, owner, pid):
    path = store.root / pid
    if not path.is_dir() or path.is_symlink():
        raise GitError("not_found")
    meta = _read_meta(path)
    if meta.get("owner") != owner:
        raise GitError("not_found")
    repo = Repo(path)
    if not repo.ref() and not repo.branches():
        return None  # still being created
    token = store.account_token(owner, meta.get("account_nonce", ""))
    card = _card(repo, meta, token if store._dir(token).name == pid else None)
    changed = (path / "bird.json").stat().st_mtime_ns
    version = tokens.digest([changed, card["branch"], repo.branches()])
    files = [p.stat() for p in path.rglob("*") if not p.is_symlink() and p.is_file()]
    updated = max([changed, *(f.st_mtime_ns for f in files)]) // 1_000_000
    return {"id": pid, "bytes": sum(f.st_size for f in files), "version": version, "updated": updated, "card": card}


def _inventory(store, owner):
    if isinstance(store, RemoteStore):
        raw = store._call("account_list", {"owner": owner})
        if raw.get("ok") is not True:
            raise GitError("store_error")
        for row in raw["projects"]:
            row["card"] = _remote_card(store, owner, row) if row.get("card") else None
        return raw
    rows, pending = [], 0
    for path in store.root.iterdir():
        if not _PID.fullmatch(path.name):
            continue
        try:
            row = _disk_project(store, owner, path.name)
        except (GitError, OSError):
            continue
        if row:
            rows.append(row)
        else:
            pending += 1
    rows.sort(key=lambda r: r["updated"], reverse=True)
    return {"projects": rows, "pending": pending, "count": len(rows) + pending, "bytes": sum(r["bytes"] for r in rows)}


def _item(row, key, known):
    pid, version = row["id"], row["version"]
    if not _PID.fullmatch(pid) or not version:
        raise GitError("store_error")
    card = row["card"] or {"name": None, "branch": None, "files_count": None, "source": {}}
    card = {**card, "project": card.get("project") or known.get(pid)}
    ref = tokens.sign({"id": pid, "version": version, "updated": row["updated"], "bytes": row["bytes"],
                       "project": card["project"]}, key, 1800)
    return {**card, "ref": ref, "bytes": row["bytes"], "updated": row["updated"], "version": version,
            "code": hmac.new(key, pid.encode(), hashlib.sha256).hexdigest()[:10]}


def _verify(ref, key):
    try:
        row = tokens.verify(ref, key)
    except tokens.TokenError:
        raise GitError("not_found") from None
    if not _PID.fullmatch(row.get("id", "")) or not row.get("version"):
        raise GitError("not_found")
    return row


@contextmanager
def _snapshot(store, owner, row):
    pid = row["id"]

    def checked():
        info = store._call("get", {"id": pid})
        if not info.get("ok") or info.get("owner") != owner:
            raise GitError("not_found")
        if info.get("version") != row["version"]:
            raise GitError("conflict")
        return info

    if isinstance(store, RemoteStore):
        with tempfile.TemporaryDirectory(dir=store.root) as tmp:
            d = Path(tmp) / "archive"
            store._download(pid, checked(), d)
            yield Repo(d), _read_meta(d)
            checked()  # another worker may have changed the account's revision during the download
    else:
        with store.lock_project_id(pid):
            latest = _disk_project(store, owner, pid)
            if not latest or latest["version"] != row["version"]:
                raise GitError("conflict")
            yield Repo(store.root / pid), _read_meta(store.root / pid)


def _identify(store, owner, row, key):
    with _snapshot(store, owner, row) as (repo, meta):
        row["card"] = _card(repo, meta, row["project"])
    return _item(row, key, {})


def _remove(store, owner, row):
    pid = row["id"]
    with store.lock_project_id(pid):
        if isinstance(store, RemoteStore):
            with store._sync_lock(pid):
                result = store._call("account_remove", {"owner": owner, "id": pid, "version": row["version"]})
                if result.get("ok") is not True:
                    raise GitError("conflict" if result.get("code") == "conflict" else "not_found")
                store._forget(pid, store.root / pid)
            try:
                store.remote.delete([result["path"]])
            except Exception:  # noqa: BLE001 - the row is gone but object storage did not acknowledge the delete
                return {"ok": True, "archive_removed": False}
        else:
            latest = _disk_project(store, owner, pid)
            if not latest or latest["version"] != row["version"]:
                raise GitError("conflict")
            shutil.rmtree(store.root / pid)
    return {"ok": True}


def register(app, store, secret, gate, refuse):
    def manage(request, lang, action):
        gate(request)
        me = identity.current(request)
        if not me.user_id:
            raise web.fail(401, "signed_out")
        expected = request.headers.get("x-bird-workspace")
        if expected is not None:
            tag = hashlib.sha256(("bird-owner|" + (me.email or "").strip().lower()).encode()).hexdigest()[:16]
            if expected != tag:
                raise web.fail(412, "account_changed")
        key = hmac.new(secret, ("code-library|" + me.owner).encode(), hashlib.sha256).digest()
        try:
            result = action(me.owner, key)
        except GitError as e:
            raise refuse(e, web.lang_of(lang)) from None
        except OSError:
            raise refuse(GitError("store_error"), web.lang_of(lang)) from None
        if isinstance(result, Response):
            return result
        return JSONResponse(result, headers={"Cache-Control": "private, no-store", "Vary": "Cookie"})

    @app.post("/api/code/project/list")
    def project_list(body: ListBody, request: Request):
        def read(owner, key):
            known = {store._dir(t).name: t for t in body.projects}
            data = _inventory(store, owner)
            return {"projects": [_item(row, key, known) for row in data["projects"]], "pending": data["pending"],
                    "usage": {"bytes": data["bytes"], "count": data["count"],
                              "max_bytes": getattr(store, "max_owner_bytes", None),
                              "max_count": getattr(store, "max_projects", None)}}

        return manage(request, body.lang, read)

    @app.post("/api/code/project/identify")
    def identify(body: Reference, request: Request):
        return manage(request, body.lang, lambda who, key: _identify(store, who, _verify(body.ref, key), key))

    @app.post("/api/code/project/export_by_ref")
    def export_by_ref(body: ExportByRef, request: Request):
        def download(owner, key):
            with _snapshot(store, owner, _verify(body.ref, key)) as (repo, meta):
                return web.archive_response(repo, meta.get("name"), body.format)

        return manage(request, body.lang, download)

    @app.post("/api/code/project/rename")
    def rename(body: RenameBody, request: Request):
        def apply(owner, _key):
            token = body.project
            repo = store.open(token)
            if store.owner(token) != owner or (not repo.ref() and not repo.branches()):
                raise GitError("not_found")
            if not body.name.strip():
                raise GitError("bad_request")
            with store.lock(token):
                store.write_meta(token, {**store.meta(token), "name": web.clean_name(body.name)})
            return web.state(store, token, repo)

        return manage(request, body.lang, apply)

    @app.post("/api/code/project/delete")
    def remove(body: DeleteBody, request: Request):
        def confirmed(owner, key):
            if not body.confirm:
                raise web.fail(400, "confirmation_required")
            return _remove(store, owner, _verify(body.ref, key))

        return manage(request, body.lang, confirmed)
