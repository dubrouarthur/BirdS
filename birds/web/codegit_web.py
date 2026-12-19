"""Code projects with real versioning (docs/CODE_PROJECTS.md): each project of the code canvas is a git repository
kept by the server, opened by a capability the browser holds, and these routes read it, commit to it, compare and
restore its versions, branch it, export it (.zip, git bundle), import one (a .zip, a bundle, a public git URL) and
publish it on GitHub with the person's own connection.

- **Isolation**: a project is found by an unguessable capability (``cp_`` + 128 random bits) that only the browser
  which made or imported it holds; on disk its folder is named by an HMAC of it under the server's secret, so the
  folder names say nothing and cannot be turned back into a capability. Nothing of a project is ever executed on
  this server: its code runs only on Bird Runner, with its limits (``codegit_tools.py``).
- **Storage**: ``BIRD_CODE_DIR`` (a persistent folder: Bird local, a VPS, a mounted volume); without it, a folder
  under the system's temporary directory, which a serverless host may empty: the page then says the project is
  gone and offers to start it again from the canvas's files, or from a bundle it exported (« persistent » false in
  every state). Projects untouched for ``BIRD_CODE_TTL_DAYS`` (30) are removed.
- **Commit messages** are written by the model and validated (``birds/canvas/commitmsg.py``), with a message built
  from the changes when the model is absent.
- **GitHub**: only through the person's token (sealed, ``codegit_github.py``), after a confirmation card that the
  server signs (repository, branch, files, warnings) and the push re-checks.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import hashlib
import hmac
import io
import json
import logging
import os
import re
import secrets
import shutil
import tempfile
import threading
import time
import unicodedata
import zipfile
from contextlib import contextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from pydantic import BaseModel, Field, field_validator

from birds.canvas import commitmsg, gitremote, gitrepo
from birds.canvas.gitrepo import GitError

from . import codegit_account, publish_git, tokens
from . import codegit_github as gh

_LOG = logging.getLogger("birds.codegit")

TOKEN = re.compile(r"^cp_[0-9a-f]{32}$")
MAX_IMPORT_B64 = 4_300_000  # a .zip or a bundle of ~3.2 MB (the host's request limit is 4.5 MB)
MAX_ZIP_ENTRIES = 4000
MAX_OPEN = 16  # files opened in the canvas at once (= birds/canvas/code.py MAX_FILES)
MAX_TEXT_FILE = 60_000  # a file shown in the canvas (= code.MAX_FILE)
CONFIRM_TTL = 600
SKIP_DIRS = {".git", "node_modules", "__MACOSX", ".venv", "venv", "__pycache__", ".DS_Store", ".idea", ".vs"}
MESSAGES = {
    "not_found": ("Ce projet n'est plus sur le serveur.", "This project is no longer on the server."),
    "conflict": ("Le projet a changé entre-temps : rechargez l'historique.",
                 "The project changed in the meantime: reload the history."),
    "too_large": ("Le projet dépasse la taille permise.", "The project is over the allowed size."),
    "quota": ("Votre espace de projets de code est plein : supprimez-en un ou exportez-le.",
              "Your code projects space is full: delete one or export it."),
    "store_error": ("Le stockage des projets ne répond pas : réessayez dans un instant.",
                    "The projects storage is not answering: try again in a moment."),
    "too_many_files": ("Le projet a trop de fichiers.", "The project has too many files."),
    "bad_path": ("Un nom de fichier n'est pas valide.", "A file name is not valid."),
    "bad_branch": ("Nom de branche invalide.", "Invalid branch name."),
    "private": ("Ce dépôt est privé ou introuvable : un dépôt public seulement, ou passez par votre connexion GitHub.",
                "This repository is private or missing: public repositories only, or go through your GitHub "
                "connection."),
    "blocked": ("Adresse refusée par la politique de sécurité de Bird.", "Address refused by Bird's security policy."),
    "bad_url": ("Une adresse https d'un dépôt git est attendue (https://github.com/propriétaire/dépôt).",
                "An https address of a git repository is expected (https://github.com/owner/repo)."),
}  # fmt: skip


def msg(code: str, lang: str) -> str:
    fr, en = MESSAGES.get(code, ("Opération impossible.", "Operation not possible."))
    return en if lang == "en" else fr


def fail(status: int, code: str, message: str = "", **extra) -> HTTPException:
    return HTTPException(status, {"code": code, "message": message or code, **extra})


def lang_of(v) -> str:
    return "en" if v == "en" else "fr"


# ------------------------------------------------------------------ the store


class Store:
    """Projects on disk, one bare git repository each, plus ``bird.json`` (name, source, dates)."""

    def __init__(self, root: str | os.PathLike | None, secret: bytes, ttl_days: float = 30.0):
        self.persistent = bool(root)
        self.root = Path(root) if root else Path(tempfile.gettempdir()) / "bird-code"
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self._key = hmac.new(secret, b"bird-code-projects:v1", hashlib.sha256).digest()
        self.ttl = ttl_days * 86400
        self._locks: dict[str, threading.Lock] = {}
        self._guard = threading.Lock()
        self._swept = 0.0

    def _dir(self, token: str) -> Path:
        if not TOKEN.match(token or ""):
            raise GitError("not_found")
        return self.root / hmac.new(self._key, token.encode(), hashlib.sha256).hexdigest()[:40]

    @contextmanager
    def lock(self, token: str):
        """One write at a time per project. Never waits: a second write while one runs (a model writing the
        message) is refused as ``conflict`` (waiting here would hold the event loop the first one needs)."""
        with self.lock_project_id(self._dir(token).name):
            yield

    @contextmanager
    def lock_project_id(self, pid: str):
        """Shared with the account library, whose signed references also cover legacy projects."""
        with self._guard:
            lk = self._locks.setdefault(pid, threading.Lock())
        if not lk.acquire(blocking=False):
            raise GitError("conflict", "busy")
        try:
            yield
        finally:
            lk.release()

    def new(self, name: str, source: dict, owner: str = "") -> tuple[str, gitrepo.Repo]:
        self.sweep()
        nonce = secrets.token_hex(16)
        token = self.account_token(owner, nonce) if owner.startswith("user:") else "cp_" + nonce
        d = self._dir(token)
        repo = gitrepo.Repo.init(d)
        meta = {"name": clean_name(name), "source": source, "created": int(time.time())}
        if owner:
            meta["owner"] = owner
            if owner.startswith("user:"):
                meta["account_nonce"] = nonce
        self.write_meta(token, meta)
        return token, repo

    def account_token(self, owner: str, nonce: str) -> str:
        """Recover the capability for an owned disk project without storing it in the repository."""
        return "cp_" + hmac.new(self._key, f"account|{owner}|{nonce}".encode(), hashlib.sha256).hexdigest()[:32]

    @contextmanager
    def canvas_seed(self, name: str, owner: str, *, seeded: bool = False):
        """One first canvas commit. Do not expose the new capability until this context returns."""
        source = {"kind": "canvas", "seeded": True} if seeded else {"kind": "canvas"}
        token, repo = self.new(name, source, owner=owner)
        try:
            with self.lock(token):
                yield token, repo
        except GitError as error:
            # Only an explicit refusal is final. A timeout can mean the commit went through.
            if error.code in ("quota", "too_large"):
                try:
                    self.release_refused_seed(token, owner)
                except (GitError, OSError):
                    pass  # keep the original error and let the normal expiry sweep handle this reservation
            raise

    def release_refused_seed(self, token: str, owner: str) -> None:
        """The disk store has no reservation quota. In particular never remove a local commit."""

    def open(self, token: str) -> gitrepo.Repo:
        d = self._dir(token)
        repo = gitrepo.Repo(d)  # GitError not_found when absent
        os.utime(d / "HEAD")  # « last used », for the sweep
        return repo

    def owner(self, token: str) -> str:
        """Who made the project: « user:<id> » (a signed-in person), « anon:<hash> » (a visitor), or "" (older)."""
        return str(self.meta(token).get("owner") or "")

    def allowed(self, token: str, who: str) -> bool:
        """The capability opens a project; one made by a signed-in person opens for that person only."""
        owner = self.owner(token)
        return not owner.startswith("user:") or hmac.compare_digest(owner, who or "")

    def usage(self, owner: str) -> dict | None:
        return None  # on disk: no per-owner quota (Bird local, a VPS)

    def meta(self, token: str) -> dict:
        try:
            return json.loads((self._dir(token) / "bird.json").read_text())
        except (OSError, ValueError):
            return {}

    def write_meta(self, token: str, meta: dict) -> None:
        (self._dir(token) / "bird.json").write_text(json.dumps(meta, ensure_ascii=False))

    def drop(self, token: str) -> None:
        shutil.rmtree(self._dir(token), ignore_errors=True)

    def _pristine(self, token: str, original: dict) -> bool:
        repo = gitrepo.Repo(self._dir(token))
        return (bool(original) and repo.head_branch() == gitrepo.BRANCH and not repo.branches()
                and not repo.shallow() and self.meta(token) == original)

    def discard_empty(self, token: str, original: dict) -> bool:
        """Release only a still-unused project created for this turn. Check all branches under the write lock."""
        with self.lock(token):
            if not self._pristine(token, original):
                return False
            self.drop(token)
            return True

    def sweep(self, now: float | None = None) -> int:
        """Remove projects untouched for longer than the TTL (at most once an hour)."""
        now = now or time.time()
        if now - self._swept < 3600:
            return 0
        self._swept, n = now, 0
        for d in self.root.iterdir():
            try:
                if d.is_dir() and now - (d / "HEAD").stat().st_mtime > self.ttl:
                    shutil.rmtree(d, ignore_errors=True)
                    n += 1
            except OSError:
                continue
        return n


def clean_name(raw) -> str:
    s = " ".join(str(raw or "").split())[:80]
    return re.sub(r"[\x00-\x1f<>]", "", s) or "Projet"


def repo_slug(raw) -> str:
    s = re.sub(r"[^A-Za-z0-9._-]+", "-", str(raw or "").strip()).strip("-.")[:90]
    return s or "bird-project"


def archive_response(repo, title, fmt, rev=None):
    """Same export for a project capability and a read-only account snapshot."""
    title = unicodedata.normalize("NFD", str(title or ""))
    name = repo_slug("".join(c for c in title if not unicodedata.combining(c)))
    if fmt == "zip":
        data, skipped = repo.zip(rev, root=name)
        mime, fname = "application/zip", f"{name}.zip"
        extra = {"X-Bird-Skipped": str(len(skipped))}
    else:
        data, mime, fname, extra = repo.bundle(), "application/x-git-bundle", f"{name}.bundle", {}
    return Response(data, media_type=mime, headers={"Content-Disposition": f'attachment; filename="{fname}"',
                                                    "Cache-Control": "no-store", "Vary": "Cookie", **extra})  # fmt: skip


def text_or_none(data: bytes) -> str | None:
    if gitrepo.is_binary(data):
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


# ------------------------------------------------------------------ project views


def state(store: Store, token: str, repo: gitrepo.Repo, log_limit: int = 30) -> dict:
    meta = store.meta(token)
    head = repo.ref()
    files = []
    if head:
        tree = repo.read_tree(repo.commit_of(head).tree)
        for path in sorted(tree):
            mode, sha = tree[path]
            size = None
            if mode in (gitrepo.MODE_FILE, gitrepo.MODE_EXEC):
                size = len(repo.get(sha)[1])
            files.append({"path": path, "mode": mode, "size": size,
                          "kind": "submodule" if mode == gitrepo.MODE_GITLINK else "link" if mode == gitrepo.MODE_LINK
                          else "file"})  # fmt: skip
    log = [dict(c.public(), source=(meta.get("sources") or {}).get(c.sha, "")) for c in repo.log(limit=log_limit)]
    return {"project": token, "name": meta.get("name") or "Projet", "source": meta.get("source") or {},
            "branch": repo.head_branch(), "branches": repo.branches(), "head": head, "files": files, "log": log,
            "shallow": bool(repo.shallow()), "persistent": store.persistent,
            "github": meta.get("github") or None}  # fmt: skip


def auto_projects(store, env=None) -> bool:
    """Whether a page of the code canvas becomes a project by itself: only where projects are kept (a persistent
    store: ``BIRD_CODE_DIR``, Bird's Supabase; or a server that stays up, not a serverless instance that empties its
    temporary folder). ``BIRD_CODE_AUTO=0`` turns it off; the page then behaves as before (« Créer le projet »)."""
    env = os.environ if env is None else env
    if (env.get("BIRD_CODE_AUTO") or "").strip().lower() in ("0", "off", "false", "no"):
        return False
    return bool(getattr(store, "persistent", False) or not env.get("VERCEL"))


def files_in(raw: list) -> dict[str, bytes]:
    out = {}
    for f in raw:
        path = gitrepo.clean_path(f.get("path") if isinstance(f, dict) else None)
        text = f.get("text")
        if not isinstance(text, str):
            raise GitError("bad_file", path)
        out[path] = text.encode("utf-8")
    return out


def zip_files(data: bytes) -> tuple[dict[str, tuple[str, bytes]], list[str]]:
    """The files of an uploaded .zip: its single top folder removed, .git / node_modules / OS litter skipped,
    links skipped (a link is never followed nor stored), every size checked before it is read."""
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise GitError("bad_zip") from None
    infos = [i for i in z.infolist() if not i.is_dir()]
    if len(infos) > MAX_ZIP_ENTRIES:
        raise GitError("too_many_files")
    names = [i.filename.replace("\\", "/") for i in infos]
    tops = {n.split("/", 1)[0] for n in names}
    strip = len(tops) == 1 and all("/" in n for n in names)
    out, skipped, total = {}, [], 0
    for info, name in zip(infos, names, strict=True):
        path = name.split("/", 1)[1] if strip else name
        parts = path.split("/")
        if any(p in SKIP_DIRS for p in parts) or parts[-1] in (".DS_Store", "Thumbs.db"):
            skipped.append(path)
            continue
        mode = gitrepo.mode_of_zip(info)
        if mode == gitrepo.MODE_LINK or gitrepo.safe_path(path) is None:
            skipped.append(path)
            continue
        if info.file_size > gitrepo.MAX_FILE_BYTES:
            raise GitError("file_too_large", path[:80])
        total += info.file_size
        if total > gitrepo.MAX_TOTAL_BYTES:
            raise GitError("too_large")
        with z.open(info) as fh:
            body = fh.read(gitrepo.MAX_FILE_BYTES + 1)  # the header's size is a claim: read at most the limit
        if len(body) > gitrepo.MAX_FILE_BYTES:
            raise GitError("file_too_large", path[:80])
        out[path] = (mode, body)
    if len(out) > gitrepo.MAX_FILES:
        raise GitError("too_many_files")
    if not out:
        raise GitError("empty_zip")
    return out, skipped[:100]


# ------------------------------------------------------------------ request bodies


class Ref(BaseModel):
    project: str = Field(max_length=40)
    lang: str = "fr"


class NewBody(BaseModel):
    name: str = Field(default="", max_length=200)
    files: list[dict] = Field(max_length=gitrepo.MAX_FILES)
    words: str = Field(default="", max_length=2000)
    lang: str = "fr"


class FileBody(Ref):
    paths: list[str] = Field(max_length=MAX_OPEN)
    rev: str | None = Field(default=None, max_length=100)
    media: bool = False


class CommitBody(Ref):
    files: list[dict] = Field(default_factory=list, max_length=200)  # changed or added files (text)
    remove: list[str] = Field(default_factory=list, max_length=200)
    expect: str | None = Field(default=None, max_length=40)  # the head the browser started from
    message: str | None = Field(default=None, max_length=gitrepo.MAX_MESSAGE)  # typed by the person
    words: str = Field(default="", max_length=2000)  # the request that produced the change (for the model)
    source: str = Field(default="bird", max_length=10)  # bird | manual


class DiffBody(Ref):
    rev: str = Field(max_length=100)
    base: str | None = Field(default=None, max_length=100)
    path: str | None = Field(default=None, max_length=gitrepo.MAX_PATH)


class RestoreBody(Ref):
    rev: str = Field(max_length=100)


class BranchBody(Ref):
    name: str = Field(max_length=100)
    switch: bool = True


class ExportBody(Ref):
    format: str = Field(pattern="^(zip|bundle)$")
    rev: str | None = Field(default=None, max_length=100)


class ImportBody(BaseModel):
    kind: str = Field(pattern="^(zip|bundle|url)$")
    name: str = Field(default="", max_length=200)
    content: str = Field(default="", max_length=MAX_IMPORT_B64)
    url: str = Field(default="", max_length=400)
    branch: str | None = Field(default=None, max_length=100)
    lang: str = "fr"


class GhConnectBody(BaseModel):
    token: str | None = Field(default=None, max_length=400)
    sealed: str | None = Field(default=None, max_length=10_000)
    lang: str = "fr"


class GhPrepareBody(Ref):
    sealed: str = Field(max_length=10_000)
    mode: str = Field(pattern="^(new|existing)$")
    repo: str = Field(max_length=140)  # « name » (new) or « owner/name » (existing)
    branch: str = Field(default="main", max_length=100)
    base: str = Field(default="main", max_length=100)
    private: bool = True
    pr: bool = False


class GhPublishBody(GhPrepareBody):
    confirm: str = Field(max_length=4000)
    ack: list[str] = Field(default_factory=list, max_length=4)


class GhReposBody(BaseModel):
    sealed: str = Field(max_length=10_000)
    query: str = Field(default="", max_length=100)
    lang: str = "fr"


# « owner/name » as GitHub spells them; a name of dots alone (« . », « .. ») is refused too: it would turn the
# address the server builds (and sends the person's token to) into another path on github.com
_GH_REPO = r"^[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}$"


class GhBranchesBody(BaseModel):
    sealed: str = Field(max_length=10_000)
    repo: str = Field(max_length=140, pattern=_GH_REPO)
    lang: str = "fr"

    @field_validator("repo")
    @classmethod
    def _no_dot_name(cls, v: str) -> str:
        if not v.split("/", 1)[1].strip("."):
            raise ValueError("not a repository name")
        return v


class GhAttachBody(GhBranchesBody):
    branch: str | None = Field(default=None, max_length=100)


def _b64(raw: str) -> bytes:
    try:
        return base64.b64decode(raw, validate=True)
    except (binascii.Error, ValueError):
        raise fail(422, "bad_file", "not valid base64") from None


# ------------------------------------------------------------------ routes


def register(app: FastAPI, settings, *, guard_request, check_access, rate_allow, backend=None, egress_cfg=None,
             http_factory=None, store: Store | None = None, client_ip=None) -> Store:  # fmt: skip
    """``rate_allow(request)``: the app's limiter alone (the OAuth return is a cross-site navigation, so it cannot
    pass ``guard_request``'s same-origin check). ``http_factory()``: a fresh httpx client for clones (tests: a mock
    transport). ``egress_cfg``: the guard's config for clones. ``client_ip(request)``: the visitor's address (behind
    the trusted proxies), for the owner of a visitor's projects (quotas only). The store: ``codegit_store.store_from``
    (on disk, or Bird's Supabase on a serverless host)."""
    if store is None:
        from .codegit_store import store_from

        store = store_from(settings)
    app.state.code_projects = store
    global STORE
    STORE = store
    secret = settings.signing_secret

    if egress_cfg is None:
        from birds.harness import Config

        egress_cfg = Config(workspace=Path("."), audit_file=None, pin_dns=getattr(settings, "pin_dns", True))

    def gate(request: Request) -> None:
        guard_request(request)
        check_access(request)

    def who(request: Request) -> str:
        """The owner of the projects this request makes: the signed-in person, else an HMAC of the visitor's
        network (it only counts the quotas: a visitor's project opens with its capability alone, as always)."""
        from . import quota as quota_mod
        from .studio import identity

        ident = identity.current(request)
        if ident.user_id:
            return f"user:{ident.user_id}"
        ip = client_ip(request) if client_ip else (request.client.host if request.client else "")
        return "anon:" + hmac.new(secret, ("code-owner:" + quota_mod.network(ip or "")).encode(),
                                  hashlib.sha256).hexdigest()[:16]  # fmt: skip

    def opened(token: str, lang: str, request: Request):
        try:
            repo = store.open(token)
        except GitError as e:
            if e.code == "store_error":
                raise refuse(e, lang) from None
            raise fail(404, "not_found", msg("not_found", lang)) from None
        if not store.allowed(token, who(request)):  # another person's project: as if it did not exist
            raise fail(404, "not_found", msg("not_found", lang))
        return repo

    def refuse(e: GitError, lang: str) -> HTTPException:
        status = 409 if e.code == "conflict" else 404 if e.code == "not_found" else 503 if e.code == "store_error" \
            else 413 if e.code in ("too_large", "file_too_large", "too_many_files", "too_many_objects", "quota") \
            else 422  # fmt: skip
        return fail(status, e.code, msg(e.code, lang), detail=e.detail[:120])

    def remember(token: str, sha: str, source: str) -> None:
        meta = store.meta(token)
        src = meta.setdefault("sources", {})
        src[sha] = source
        if len(src) > 400:
            for k in list(src)[: len(src) - 400]:
                src.pop(k, None)
        store.write_meta(token, meta)

    def author(lang: str) -> tuple[str, str]:
        return ("Bird", "bird@askbird.io")

    def write_message(changes, excerpt, words, lang, first=False) -> tuple[str, str]:
        return commitmsg.write(backend, changes, excerpt, words=words, lang=lang, first=first)

    # ---- projects

    from . import codegit_library

    codegit_library.register(app, store, secret, gate, refuse)

    @app.post("/api/code/project/config")
    def project_config(request: Request) -> dict:
        """« auto »: the canvas makes a project by itself for each page it writes, as Claude Code would (no click):
        its first version is the first commit, every later one a commit, « Annuler » a restore."""
        gate(request)
        from . import publish_vercel

        # « publish »: only present once « Publier » is set up (docs/PUBLISH.md); absent, the canvas shows nothing new
        return {"auto": auto_projects(store), **({"publish": True} if publish_vercel.open_to(request) else {})}

    @app.post("/api/code/project/new")
    async def project_new(body: NewBody, request: Request) -> dict:
        """A new project from the canvas's files: its first commit."""
        gate(request)
        lang = lang_of(body.lang)
        try:
            files = files_in(body.files)
            if not files:
                raise GitError("empty")
            with store.canvas_seed(body.name, who(request)) as (token, repo):
                message = "Première version du projet" if lang == "fr" else "First version of the project"
                sha, _ = repo.commit(files, message, author=author(lang))
                remember(token, sha, "first")
                return state(store, token, repo)
        except GitError as e:
            raise refuse(e, lang) from None

    @app.post("/api/code/project/state")
    def project_state(body: Ref, request: Request) -> dict:
        gate(request)
        lang = lang_of(body.lang)
        repo = opened(body.project, lang, request)
        try:
            return state(store, body.project, repo)
        except GitError as e:
            raise refuse(e, lang) from None

    @app.post("/api/code/project/files")
    def project_files(body: FileBody, request: Request) -> dict:
        """Text files to open, plus a bounded set of local pictures when the canvas asks for them."""
        gate(request)
        lang = lang_of(body.lang)
        repo = opened(body.project, lang, request)
        try:
            paths = [gitrepo.clean_path(p) for p in body.paths]
            rev = repo.resolve(body.rev)
            got = repo.files_at(rev, paths=paths)
        except GitError as e:
            raise refuse(e, lang) from None
        out = []
        for p in paths:
            data = got.get(p)
            text = text_or_none(data) if data is not None else None
            out.append({"path": p, "text": text if text is not None and len(text) <= MAX_TEXT_FILE else None,
                        "size": len(data) if data is not None else None,
                        "why": None if text is not None and len(text) <= MAX_TEXT_FILE else
                        "missing" if data is None else "binary" if text is None else "large"})  # fmt: skip
        result = {"files": out, "head": repo.ref()}
        if body.media:
            from . import project_media

            try:
                result.update(project_media.collect(repo, rev, out))
            except GitError as e:
                raise refuse(e, lang) from None
        return result

    @app.post("/api/code/project/commit")
    async def project_commit(body: CommitBody, request: Request) -> dict:
        """The canvas's new version as a commit: the files changed / added / removed on top of the head; its
        message is the person's, or the model's (validated), or one built from the changes."""
        gate(request)
        lang = lang_of(body.lang)
        repo = opened(body.project, lang, request)
        try:
            with store.lock(body.project):
                head = repo.ref()
                if body.expect and head != body.expect:
                    raise GitError("conflict")
                tree = repo.read_tree(repo.commit_of(head).tree) if head else {}
                # every file of the head as it is (mode kept: an executable stays one, a link stays a link)
                files: dict = {p: (m, repo.get(s)[1]) for p, (m, s) in tree.items()
                               if m in (gitrepo.MODE_FILE, gitrepo.MODE_EXEC, gitrepo.MODE_LINK)}  # fmt: skip
                for p, d in files_in(body.files).items():
                    files[p] = (files.get(p, (gitrepo.MODE_FILE,))[0], d)
                for p in body.remove:
                    files.pop(gitrepo.clean_path(p), None)
                # submodule links cannot be rebuilt from bytes: a project with one keeps it through write_tree
                gitlinks = {p: v for p, v in tree.items() if v[0] == gitrepo.MODE_GITLINK}
                preview = _preview(repo, files, gitlinks)
                if preview == (repo.commit_of(head).tree if head else None):
                    return {"commit": None, "changes": [], "state": state(store, body.project, repo)}
                changes = _changes_between(repo, head, preview)
                excerpt = _excerpt(repo, head, preview)
                if body.message and body.message.strip():
                    message, source = gitrepo.clean_message(body.message), "person"
                else:
                    message, source = await asyncio.to_thread(write_message, changes, excerpt, body.words, lang)
                sha = repo._commit_tree(preview, [head] if head else [], message, author(lang), repo.head_branch(),
                                        head)  # fmt: skip
                # a change the person made by hand is theirs in the history, whoever wrote its message
                remember(body.project, sha, "person" if body.source == "manual" else source)
                return {"commit": repo.commit_of(sha).public(), "message_source": source, "changes": changes,
                        "state": state(store, body.project, repo)}  # fmt: skip
        except GitError as e:
            raise refuse(e, lang) from None

    @app.post("/api/code/project/diff")
    def project_diff(body: DiffBody, request: Request) -> dict:
        gate(request)
        lang = lang_of(body.lang)
        repo = opened(body.project, lang, request)
        try:
            target = repo.resolve(body.rev)
            c = repo.commit_of(target)
            base = repo.resolve(body.base) if body.base else (c.parents[0] if c.parents and repo.has(c.parents[0])
                                                              else None)  # fmt: skip
            changes = repo.changes(base, target)
            text, cut = repo.patch(base, target, gitrepo.clean_path(body.path) if body.path else None)
        except GitError as e:
            raise refuse(e, lang) from None
        return {"commit": c.public(), "base": base, "changes": changes, "patch": text, "cut": cut}

    @app.post("/api/code/project/restore")
    def project_restore(body: RestoreBody, request: Request) -> dict:
        """« Restaurer » a version: a new commit with that version's files (the history keeps everything)."""
        gate(request)
        lang = lang_of(body.lang)
        repo = opened(body.project, lang, request)
        try:
            with store.lock(body.project):
                c = repo.commit_of(repo.resolve(body.rev))
                text = (f"Restaure la version « {c.subject[:50]} » ({c.sha[:7]})" if lang == "fr"
                        else f"Restore the version “{c.subject[:50]}” ({c.sha[:7]})")  # fmt: skip
                sha = repo.restore(c.sha, text, author=author(lang))
                remember(body.project, sha, "restore")
                return {"commit": repo.commit_of(sha).public(), "state": state(store, body.project, repo)}
        except GitError as e:
            raise refuse(e, lang) from None

    @app.post("/api/code/project/branch")
    def project_branch(body: BranchBody, request: Request) -> dict:
        """Create a branch at the head (and switch to it), or switch to an existing one."""
        gate(request)
        lang = lang_of(body.lang)
        repo = opened(body.project, lang, request)
        try:
            with store.lock(body.project):
                name = gitrepo.clean_branch(body.name)
                if repo.ref(name) is None:
                    repo.create_branch(name)
                if body.switch:
                    repo.set_head(name)
                return state(store, body.project, repo)
        except GitError as e:
            raise refuse(e, lang) from None

    @app.post("/api/code/project/export")
    def project_export(body: ExportBody, request: Request):
        gate(request)
        lang = lang_of(body.lang)
        repo = opened(body.project, lang, request)
        try:
            return archive_response(repo, store.meta(body.project).get("name"), body.format, body.rev)
        except GitError as e:
            raise refuse(e, lang) from None

    async def cloned(token: str, repo: gitrepo.Repo, url: str, branch: str | None, source: dict,
                     auth: str | None = None) -> dict:
        """One version of a remote repository into a project just made (``gitremote.clone``, through the egress
        guard), its size checked, its source noted; the caller drops the project on a GitError."""

        def run():
            http = http_factory() if http_factory else __import__("httpx").Client(trust_env=False)
            try:
                return gitremote.clone(url, repo, http, egress_cfg, branch, auth=auth)
            finally:
                http.close()

        with store.lock(token):
            got = await asyncio.to_thread(run)
            files = repo.read_tree(repo.commit_of(got["head"]).tree)
            gitrepo.check_files({p: b"" for p in files})
            total = sum(len(repo.get(s)[1]) for m, s in files.values() if m != gitrepo.MODE_GITLINK)
            if total > gitrepo.MAX_TOTAL_BYTES:
                raise GitError("too_large")
            meta = store.meta(token)
            meta["source"] = {**source, "branch": got["branch"], "submodules": got["submodules"], "lfs": got["lfs"]}
            if source.get("kind") == "github":  # « Publier sur GitHub » then proposes the same repository and branch
                meta["github"] = {"full_name": source["full_name"], "branch": got["branch"], "at": int(time.time()),
                                  "url": f"https://github.com/{source['full_name']}/tree/{got['branch']}",
                                  "head": got["head"], "sha": got["head"]}  # fmt: skip
            store.write_meta(token, meta)
            remember(token, got["head"], "import")
            return {**state(store, token, repo), "skipped": [], "submodules": got["submodules"],
                    "lfs": got["lfs"]}  # fmt: skip

    @app.post("/api/code/project/import")
    async def project_import(body: ImportBody, request: Request) -> dict:
        """A project from a .zip, a git bundle (the whole history comes back) or a public git URL (one version,
        through the egress guard). Nothing of it runs here."""
        gate(request)
        lang = lang_of(body.lang)
        token = None
        try:
            if body.kind == "url":
                url = gitremote.normalize_url(body.url)
                token, repo = store.new(body.name or url.rsplit("/", 1)[-1].removesuffix(".git"),
                                        {"kind": "url", "url": url}, owner=who(request))  # fmt: skip
                return await cloned(token, repo, url, body.branch, {"kind": "url", "url": url})
            data = _b64(body.content)
            if body.kind == "bundle":
                refs, head, pack, _pre = gitrepo.read_bundle(data)
                token, repo = store.new(body.name or "Projet", {"kind": "bundle"}, owner=who(request))
                with store.lock(token):
                    gitrepo.read_pack(pack, repo)
                    for b, sha in refs.items():
                        if repo.has(sha):
                            repo.set_ref(b, sha)
                    cur = next((b for b, s in refs.items() if s == head), None) or next(iter(refs))
                    repo.set_head(cur)
                    gitrepo.mark_shallow(repo)
                    repo.commit_of(repo.resolve(None))
                    return {**state(store, token, repo), "skipped": []}
            files, skipped = zip_files(data)
            token, repo = store.new(body.name or "Projet", {"kind": "zip"}, owner=who(request))
            with store.lock(token):
                message = "Importe le projet" if lang == "fr" else "Import the project"
                sha, _ = repo.commit(files, message, author=author(lang))
                remember(token, sha, "import")
                return {**state(store, token, repo), "skipped": skipped}
        except GitError as e:
            if token:
                store.drop(token)
            raise refuse(e, lang) from None

    # ---- GitHub, with the person's own connection

    def studio_key() -> bytes:
        cfg = getattr(app.state, "studio", None)
        if cfg is not None:
            return cfg.key
        from .studio import seal

        return seal.key_from_env(secret)

    def owner_of(request: Request) -> str:
        from .studio import identity

        return identity.current(request).owner

    async def github_token(sealed: str, request: Request) -> str:
        me, cfg = await asyncio.to_thread(codegit_account.current, request)
        if sealed == "account":
            # The sentinel selects the caller's connector, never a user id or a URL supplied by the page.
            if cfg is None:
                raise fail(401, "github_lost", "the GitHub connection must be made again")
            try:
                sealed = await asyncio.to_thread(codegit_account.credential, me, cfg) or ""
            except Exception:  # noqa: BLE001 - a store outage is not a request to forget a connection
                raise fail(503, "github_store", "the GitHub connection is temporarily unavailable") from None
            key = cfg.key
        else:
            key = studio_key()
        try:
            token = gh.token_of(sealed, me.owner, key)
        except gh.GithubError:
            raise fail(401, "github_lost", "the GitHub connection must be made again") from None
        # A sealed OAuth MCP bundle must never reach git as a bearer token, even in a concurrent replacement.
        if not re.fullmatch(r"[A-Za-z0-9._-]{1,4096}", token):
            raise fail(401, "github_lost", "the GitHub connection must be made again")
        return token

    async def github(sealed: str, request: Request, lang: str) -> gh.Github:
        token = await github_token(sealed, request)
        return gh.Github(token, policy=_policy(), lang=lang, http=http_factory() if http_factory else None)

    def gh_fail(e: gh.GithubError) -> HTTPException:
        return fail(409 if e.code == "conflict" else 401 if e.code in ("credentials", "unauthorized") else 429 if e.code == "rate"
                    else 502 if e.code not in ("scope", "not_found", "exists", "invalid", "protected")
                    else 422, f"github_{e.code}", e.hint or e.code)  # fmt: skip

    @app.get("/api/code/github/config")
    def github_config(request: Request, response: Response) -> dict:
        guard_request(request)
        response.headers["Cache-Control"] = "private, no-store"
        result = {"oauth": _oauth_cfg() is not None}
        me, cfg = codegit_account.current(request)
        if cfg is not None:
            result["signed"] = True
            try:
                if codegit_account.connected(me, cfg):
                    result["account"] = True
            except Exception:  # noqa: BLE001 - never disclose a database error or suggest replacing the secret
                raise fail(503, "github_store", "the GitHub connection is temporarily unavailable") from None
        return result

    @app.post("/api/code/github/connect")
    async def github_connect(body: GhConnectBody, request: Request) -> dict:
        """Check a GitHub connection: a token typed now (sealed at once, the browser keeps only the sealed value),
        or a sealed value kept earlier. Answers the account's login, never the token."""
        gate(request)
        lang = lang_of(body.lang)
        if body.token and body.sealed == "account":
            raise fail(422, "github_token_format", "select one GitHub connection")
        if body.token:
            tok = body.token.strip()
            if not re.fullmatch(r"[A-Za-z0-9_\-]{20,255}", tok):
                raise fail(422, "github_token_format", "this does not look like a GitHub token")
            sealed = gh.seal_token(tok, await asyncio.to_thread(owner_of, request), studio_key())
        elif body.sealed:
            sealed = body.sealed
        else:
            raise fail(422, "github_token_required", "a token is needed")
        client = await github(sealed, request, lang)
        try:
            me = await asyncio.to_thread(client.me)
        except gh.GithubError as e:
            raise gh_fail(e) from None
        finally:
            client.close()
        return {"login": me["login"], "name": me["name"], "url": me["url"], "sealed": sealed}

    @app.post("/api/code/github/repos")
    async def github_repos(body: GhReposBody, request: Request) -> dict:
        gate(request)
        lang = lang_of(body.lang)
        client = await github(body.sealed, request, lang)
        try:
            me = await asyncio.to_thread(client.me)
            repos = await asyncio.to_thread(client.repos, me["login"], body.query)
        except gh.GithubError as e:
            raise gh_fail(e) from None
        finally:
            client.close()
        return {"login": me["login"], "repos": repos, "source": "GitHub"}

    @app.post("/api/code/github/branches")
    async def github_branches(body: GhBranchesBody, request: Request) -> dict:
        """The branches of one of the person's repositories, for « Connecter un dépôt » (the default one first)."""
        gate(request)
        lang = lang_of(body.lang)
        owner, name = body.repo.split("/", 1)
        client = await github(body.sealed, request, lang)
        try:
            names = await asyncio.to_thread(client.branches, owner, name)
        except gh.GithubError as e:
            raise gh_fail(e) from None
        finally:
            client.close()
        return {"repo": body.repo, "branches": names, "source": "GitHub"}

    @app.post("/api/code/github/attach")
    async def github_attach(body: GhAttachBody, request: Request) -> dict:
        """« Connecter un dépôt » before a conversation: one version of the person's repository (private ones too,
        with their own token, sent to github.com only) copied into a Bird code project the conversation then works
        on (read, search, change = commit on that branch); nothing goes back to GitHub without « Publier »."""
        gate(request)
        lang = lang_of(body.lang)
        tok = await github_token(body.sealed, request)
        url = f"https://github.com/{body.repo}"
        token = None
        try:
            branch = gitrepo.clean_branch(body.branch) if body.branch else None
            token, repo = store.new(body.repo.split("/", 1)[1], {"kind": "github", "full_name": body.repo},
                                    owner=who(request))  # fmt: skip
            out = await cloned(token, repo, url, branch, {"kind": "github", "full_name": body.repo, "url": url},
                               auth=tok)  # fmt: skip
        except GitError as e:
            if token:
                store.drop(token)
            raise refuse(e, lang) from None
        _LOG.info("github repository attached: %d files", len(out["files"]))  # no names, no URL
        return out

    def plan(body: GhPrepareBody, repo: gitrepo.Repo, lang: str) -> dict:
        head = repo.ref()
        if not head:
            raise GitError("empty_repo")
        tree = repo.read_tree(repo.commit_of(head).tree)
        files = {p: (m, repo.get(s)[1]) for p, (m, s) in tree.items() if m in (gitrepo.MODE_FILE, gitrepo.MODE_EXEC)}
        report = gh.scan(files)
        branch = gitrepo.clean_branch(body.branch)
        base = gitrepo.clean_branch(body.base)
        if body.mode == "new":
            name = repo_slug(body.repo)
            target = {"mode": "new", "repo": name, "branch": "main", "base": "main", "private": body.private,
                      "pr": False}  # fmt: skip
        else:
            if not re.fullmatch(_GH_REPO, body.repo) or not body.repo.split("/")[1].strip("."):
                raise GitError("bad_repo")
            target = {"mode": "existing", "repo": body.repo, "branch": branch, "base": base,
                      "private": None, "pr": bool(body.pr and branch != base)}  # fmt: skip
        c = repo.commit_of(head)
        pushable = sorted(p for p in files if p not in report["binary"])
        digest = hashlib.sha256("\n".join(f"{p}:{tree[p][1]}" for p in pushable).encode()).hexdigest()[:32]
        return {"target": target, "head": head, "subject": c.subject, "report": report, "files": pushable,
                "digest": digest, "ack": gh.needs_ack(report)}  # fmt: skip

    def project_key(token: str) -> str:
        return hmac.new(secret, ("code-project:" + token).encode(), hashlib.sha256).hexdigest()[:24]

    @app.post("/api/code/github/prepare")
    async def github_prepare(body: GhPrepareBody, request: Request) -> dict:
        """What a push would do, for the confirmation card: repository, branch, files, warnings, the last commit's
        message, and a signed confirmation (10 minutes) bound to exactly that."""
        gate(request)
        lang = lang_of(body.lang)
        repo = opened(body.project, lang, request)
        try:
            p = plan(body, repo, lang)
        except GitError as e:
            raise refuse(e, lang) from None
        if len(p["files"]) > gh.MAX_PUSH_FILES or p["report"]["bytes"] > gh.MAX_PUSH_BYTES:
            raise fail(413, "github_too_large", "too many files or bytes for one push")
        if not p["files"]:
            raise fail(422, "nothing_to_push", "Aucun fichier texte à envoyer." if lang == "fr" else "No text to push.")
        client = await github(body.sealed, request, lang)
        try:
            me = await asyncio.to_thread(client.me)
            target = p["target"]
            refs = None
            if target["mode"] == "existing":
                refs = await asyncio.to_thread(client.review_refs, *target["repo"].split("/"),
                                               target["branch"], target["base"])
        except gh.GithubError as e:
            raise gh_fail(e) from None
        finally:
            client.close()
        t = p["target"]
        owner = me["login"] if t["mode"] == "new" else t["repo"].split("/", 1)[0]
        full = f"{me['login']}/{t['repo']}" if t["mode"] == "new" else t["repo"]
        confirm = tokens.sign({"k": "gh_publish", "p": project_key(body.project), "head": p["head"], "t": t,
                               "login": me["login"], "account": body.sealed == "account",
                               "full": full, "refs": refs, "d": p["digest"], "ack": p["ack"]}, secret, CONFIRM_TTL)  # fmt: skip
        last = repo.log(limit=1)
        changes = repo.changes(last[0].parents[0] if last and last[0].parents and repo.has(last[0].parents[0])
                               else None, p["head"])  # fmt: skip
        return {"login": me["login"], "owner": owner, "full_name": full, "target": t, "head": p["head"][:7],
                "message": p["subject"], "files": p["files"][:200], "count": len(p["files"]),
                "bytes": p["report"]["bytes"], "report": p["report"], "ack": p["ack"],
                "last_changes": changes[:30], "refs": refs, "confirm": confirm, "expires_in": CONFIRM_TTL}  # fmt: skip

    @app.post("/api/code/github/publish")
    async def github_publish(body: GhPublishBody, request: Request) -> dict:
        """The push the person confirmed: the signed card is checked against the project as it is now (same head,
        same files, same target) and every warning must have been ticked."""
        gate(request)
        lang = lang_of(body.lang)
        repo = opened(body.project, lang, request)
        try:
            card = tokens.verify(body.confirm, secret)
        except tokens.TokenError:
            raise fail(400, "confirm_invalid", "this confirmation expired or is not valid: prepare again") from None
        try:
            p = plan(body, repo, lang)
        except GitError as e:
            raise refuse(e, lang) from None
        if (card.get("k") != "gh_publish" or card.get("p") != project_key(body.project) or card.get("head") != p["head"]
                or card.get("account") is not (body.sealed == "account")
                or card.get("t") != p["target"] or card.get("d") != p["digest"]):  # fmt: skip
            raise fail(409, "confirm_stale", "the project or the target changed since the confirmation: prepare again")
        missing = [k for k in card.get("ack") or [] if k not in body.ack]
        if missing:
            raise fail(409, "ack_required", "tick the warnings first", missing=missing)
        t = p["target"]
        files = repo.files_at(p["head"], paths=p["files"])
        texts = {k: v for k, v in files.items() if text_or_none(v) is not None}
        message = repo.commit_of(p["head"]).message.strip()
        client = await github(body.sealed, request, lang)

        def run() -> dict:
            me = client.me()
            if not me["login"] or card.get("login") != me["login"]:
                raise fail(409, "confirm_stale", "the GitHub account changed: prepare again")
            out: dict = {"login": me["login"]}
            if t["mode"] == "new":
                owner, name = me["login"], t["repo"]
                client.create_repo(owner, name, bool(t["private"]), f"{store.meta(body.project).get('name') or ''} — Bird")
                full = f"{owner}/{name}"
                branch = "main"
            else:
                owner, name = t["repo"].split("/", 1)
                full, branch = t["repo"], t["branch"]
                refs = client.review_refs(owner, name, branch, t["base"])
                if refs != card.get("refs"):
                    raise fail(409, "confirm_stale", "the remote branch changed, review before pushing")
                out["branch_created"] = refs["branch"] is None
                if out["branch_created"]:
                    client.create_branch(owner, name, branch, t["base"], refs["base"])
            pushed = client.push(owner, name, branch, texts, message)
            out.update(full_name=full, branch=branch, sha=pushed["sha"],
                       url=f"https://github.com/{full}/tree/{branch}", files=len(texts))  # fmt: skip
            if t["pr"]:
                body_text = ("Publié depuis Bird." if lang == "fr" else "Published from Bird.") + "\n\n" + message
                try:
                    title = message.split("\n", 1)[0]
                    out["pr"] = client.open_pr(owner, name, branch, t["base"], title, body_text)
                except gh.GithubError:
                    # The commit is durable even if the second operation failed or its receipt was lost.
                    out["pr_unconfirmed"] = True
                    out["compare"] = f"https://github.com/{full}/compare/{t['base']}...{branch}"
            return out

        try:
            got = await asyncio.to_thread(run)
        except gh.GithubError as e:
            raise gh_fail(e) from None
        finally:
            client.close()
        try:
            with store.lock(body.project):
                meta = store.meta(body.project)
                # the commit GitHub made and what the repository then holds: « Publier » reads them before it pushes
                # there again (birds/web/publish_git.py)
                meta["github"] = {"full_name": got["full_name"], "branch": got["branch"], "url": got["url"],
                                  "at": int(time.time()), "head": p["head"],
                                  **publish_git.after_standalone_push(repo, p["head"], got["sha"], texts,
                                                                      new=t["mode"] == "new")}  # fmt: skip
                store.write_meta(body.project, meta)
        except GitError:
            pass  # pushed all the same: only the « published » mark of the project is missing
        _LOG.info("code project published: %d files, pr=%s", got["files"], bool(got.get("pr")))  # no names, no URL
        return {**got, "skipped_binary": p["report"]["binary"]}

    # ---- GitHub OAuth (optional: BIRD_GITHUB_CLIENT_ID + BIRD_GITHUB_CLIENT_SECRET)

    def oauth_binding(nonce: str, owner: str) -> str:
        # GitHub receives the signed state, so keep the Bird account id out of it.
        return hmac.new(secret, f"gh_oauth:{nonce}:{owner}".encode(), hashlib.sha256).hexdigest()

    @app.get("/api/code/github/oauth/start")
    def github_oauth_start(request: Request):
        guard_request(request)
        cfg = _oauth_cfg()
        if cfg is None:
            raise fail(404, "oauth_off", "GitHub sign-in is not set up on this deployment")
        nonce = secrets.token_urlsafe(18)
        state_tok = tokens.sign({"k": "gh_oauth", "n": oauth_binding(nonce, owner_of(request))}, secret, 600)
        from urllib.parse import urlencode

        url = "https://github.com/login/oauth/authorize?" + urlencode(
            {"client_id": cfg[0], "redirect_uri": _callback(request), "scope": "repo read:user", "state": state_tok,
             "allow_signup": "true"})  # fmt: skip
        r = RedirectResponse(url, status_code=302)
        r.set_cookie("bird_gh_oauth", nonce, max_age=600, httponly=True, samesite="lax",
                     secure=request.url.scheme == "https", path="/api/code/github/oauth")  # fmt: skip
        return r

    @app.get("/api/code/github/oauth/callback")
    async def github_oauth_callback(request: Request, code: str = "", state: str = ""):
        if not rate_allow(request):
            raise fail(429, "rate_limited", "too many requests")
        cfg = await asyncio.to_thread(_oauth_cfg)  # the sealed settings may read the database: never on the loop
        if cfg is None:
            raise fail(404, "oauth_off", "GitHub sign-in is not set up on this deployment")
        nonce = request.cookies.get("bird_gh_oauth") or ""
        try:
            st = tokens.verify(state, secret)
        except tokens.TokenError:
            return _oauth_page("", "state")
        me, account = await asyncio.to_thread(codegit_account.current, request)
        if st.get("k") != "gh_oauth" or not nonce or not hmac.compare_digest(st.get("n", ""), oauth_binding(nonce, me.owner)):
            return _oauth_page("", "state")
        if not re.fullmatch(r"[A-Za-z0-9_-]{8,100}", code):
            return _oauth_page("", "code")
        try:
            token = await asyncio.to_thread(_exchange, cfg, code, _callback(request), egress_cfg, http_factory)
        except Exception:  # noqa: BLE001 - GitHub refused or was unreachable: the page says so, no detail
            return _oauth_page("", "exchange")
        sealed = gh.seal_token(token, me.owner, account.key if account is not None else studio_key())
        if account is None:
            return _oauth_page(sealed, "")
        try:
            count = await asyncio.to_thread(codegit_account.save, me, account, sealed)
        except Exception:  # noqa: BLE001 - never fall back to exposing the account's sealed value in the browser
            return _oauth_page("", "store")
        return _oauth_page("account", "", count=count)

    global WHO
    WHO = who
    return store


STORE: Store | None = None  # the app's store (one app per process), for the turn's tools (backends.py)
WHO = None  # the app's « who owns what this request makes » (register), for vet_canvas


def vet_canvas(canvas, request):
    """The canvas of a chat turn without its code project when that project is another person's (``Store.allowed``):
    the turn's tools then never reach it. Anything else (no project, an unknown one) is left to ``turn_tools``."""
    proj = canvas.get("project") if isinstance(canvas, dict) else None
    token = proj.get("id") if isinstance(proj, dict) else None
    if STORE is None or WHO is None or not isinstance(token, str) or not TOKEN.match(token):
        return canvas
    try:
        STORE.open(token)
        ok = STORE.allowed(token, WHO(request))
    except GitError:
        return canvas
    return canvas if ok else {k: v for k, v in canvas.items() if k != "project"}


REPO_TREE_MAX = 40  # lines of the attached repository's tree in the turn's note
REPO_README_CHARS = 1200
_README = re.compile(r"^readme(\.(md|markdown|rst|txt))?$", re.I)
REPO_NOTE = {
    "fr": ("[Dépôt de code attaché à cette conversation par la personne : « {name} », branche {branch}, {n} fichiers"
           "{gh}. Ses outils de projet (project_files, project_read, project_search, project_edit) agissent sur ce "
           "dépôt quand la demande le concerne ; chaque modification est une version (commit) sur cette branche, "
           "dans la copie de Bird : rien ne part sur GitHub sans « Publier ».]"),
    "en": ("[Code repository the person attached to this conversation: « {name} », branch {branch}, {n} files{gh}. "
           "Its project tools (project_files, project_read, project_search, project_edit) act on this repository "
           "when the request is about it; every change is a version (commit) on that branch, in Bird's copy: nothing "
           "goes to GitHub without « Publish ».]"),
}
REPO_LABELS = {"fr": ("Arborescence (extrait) :", "Début du README :", "[Fin du dépôt.]"),
               "en": ("Tree (excerpt):", "Start of the README:", "[End of the repository.]")}  # fmt: skip


def repo_summary(paths: list[str], limit: int = REPO_TREE_MAX) -> list[str]:
    """The tree in a few lines: the top-level files, each top-level folder with its file count (« src/ (12) »)."""
    dirs: dict[str, int] = {}
    files = []
    for path in sorted(paths):
        top, _, rest = path.partition("/")
        if rest:
            dirs[top] = dirs.get(top, 0) + 1
        else:
            files.append(path)
    rows = [f"{d}/ ({n})" for d, n in sorted(dirs.items())] + files
    return rows[:limit] + ([f"… +{len(rows) - limit}"] if len(rows) > limit else [])


def repo_note(store, token: str, lang: str) -> dict | None:
    """The attached repository for the turn's system message: Bird's own framing line (name, branch, size, where
    changes go), then, as quoted external data, a short tree and the README's first lines. None when the project
    cannot be read (gone, empty)."""
    from birds.harness import guard

    lang = "en" if lang == "en" else "fr"
    try:
        repo = store.open(token)
        head = repo.ref()
        if not head:
            return None
        tree = repo.read_tree(repo.commit_of(head).tree)
        meta = store.meta(token)
        branch = repo.head_branch() or "main"
        readme = next((p for p in sorted(tree, key=len) if _README.match(p)), None)
        text = ""
        if readme and tree[readme][0] in (gitrepo.MODE_FILE, gitrepo.MODE_EXEC):
            data = repo.get(tree[readme][1])[1][: REPO_README_CHARS * 4]
            text = (text_or_none(data) or "").strip()[:REPO_README_CHARS]
    except GitError:
        return None
    src = meta.get("source") or {}
    full = src.get("full_name") if src.get("kind") == "github" and isinstance(src.get("full_name"), str) else ""
    name = " ".join(clean_name(meta.get("name")).translate(str.maketrans({c: " " for c in "«»\"[]"})).split())
    gh_part = f", GitHub {full}" if full else ""
    head_line = REPO_NOTE[lang].format(name=name, branch=re.sub(r"[^\w./-]", "", branch)[:100], n=len(tree), gh=gh_part)
    tree_label, readme_label, end = REPO_LABELS[lang]
    quoted = "\n".join("> " + guard.defang(r) for r in repo_summary(list(tree)))
    parts = [head_line, guard.UNTRUSTED_NOTE[lang], tree_label, quoted]
    if text:
        parts += [f"{readme_label} ({readme})", "\n".join("> " + guard.defang(x) if x else ">" for x in text.split("\n"))]
    parts.append(end)
    return {"id": token, "name": name, "branch": branch, "files": len(tree), "github": full or None,
            "note": "\n".join(parts)}  # fmt: skip


def turn_repo(raw, request, lang: str) -> dict | None:
    """The repository attached to the conversation (``{"id": cp_…, "head"?}``, sent with each turn), when it opens
    for this person (``Store.allowed``): its note for the system message and its id for the project tools; None
    otherwise (the turn then runs as an ordinary one, it never fails for it)."""
    from .codegit_tools import ref_in

    ref = ref_in(raw)
    if STORE is None or ref is None:
        return None
    if WHO is None:  # no « who » to check against (the app did not register the routes): nothing opens
        return None
    try:
        STORE.open(ref["id"])
        if not STORE.allowed(ref["id"], WHO(request)):
            return None
    except GitError:
        return None
    return repo_note(STORE, ref["id"], lang)


def repo_note_for(canvas, repo: dict | None, tools: list) -> str | None:
    """The attached repository's note for the system message, only when the turn's project tools are that
    repository's (a code project open in the canvas comes first: its tools, no note about another repository)."""
    if not tools or not isinstance(repo, dict) or not isinstance(repo.get("note"), str):
        return None
    proj = canvas.get("project") if isinstance(canvas, dict) else None
    return None if proj else repo["note"]


def turn_tools(canvas, lang: str, cfg, repo: dict | None = None, free_code: bool = True) -> list:
    """The tools of a code project open in the canvas (``canvas["project"]``), else of the repository attached to
    the conversation (``repo``, ``turn_repo``), or []: an unknown project, a store that lost it, or no project at
    all leaves the turn as it was. A project Bird made by itself (``auto``) adds its tools only for the model that
    codes freely (Bird 35B): Bird S 4B's turn stays exactly as it was."""
    proj = (canvas or {}).get("project") if isinstance(canvas, dict) else None
    if isinstance(proj, dict) and proj.get("auto") and not free_code:
        return []
    token = proj["id"] if proj else (repo or {}).get("id") if isinstance(repo, dict) else None
    if STORE is None or not token:
        return []
    from .codegit_tools import tools

    return tools(STORE, token, lang="en" if lang == "en" else "fr", cfg=cfg)


def confirm_reason(tool: str, lang: str) -> str | None:
    """The confirmation card's sentence for a project tool that asks first (``project_run``)."""
    if tool != "project_run":
        return None
    return ("Bird veut lancer cette commande sur son ordinateur distant isolé (sans réseau), dans une copie du "
            "projet : rien ne s'exécute sur le serveur de Bird ni sur votre ordinateur." if lang != "en" else
            "Bird wants to run this command on its isolated remote computer (no network), in a copy of the project: "
            "nothing runs on Bird's server or on your computer.")  # fmt: skip


def _preview(repo, files, gitlinks) -> str:
    entries = {p: (m, repo.put("blob", d)) for p, (m, d) in files.items()}
    entries.update(gitlinks)
    gitrepo.check_files({p: d for p, (m, d) in files.items()})
    return repo.write_tree(entries) if entries else repo.put("tree", b"")


def _tree_changes(repo, old: dict, new: dict) -> list[dict]:
    import difflib

    out = []
    for path in sorted(set(old) | set(new)):
        o, n = old.get(path), new.get(path)
        if o == n:
            continue
        od, nd = repo._blob_or_empty(o), repo._blob_or_empty(n)
        plus = minus = 0
        binary = gitrepo.is_binary(od) or gitrepo.is_binary(nd)
        if not binary:
            sm = difflib.SequenceMatcher(None, od.decode("utf-8", "replace").splitlines(),
                                         nd.decode("utf-8", "replace").splitlines(), autojunk=False)  # fmt: skip
            for tag, i1, i2, j1, j2 in sm.get_opcodes():
                minus += (i2 - i1) if tag in ("replace", "delete") else 0
                plus += (j2 - j1) if tag in ("replace", "insert") else 0
        out.append({"path": path, "status": "added" if o is None else "removed" if n is None else "changed",
                    "plus": plus, "minus": minus, "binary": binary})  # fmt: skip
    return out


def _changes_between(repo, head: str | None, tree: str) -> list[dict]:
    old = repo.read_tree(repo.commit_of(head).tree) if head else {}
    return _tree_changes(repo, old, repo.read_tree(tree))


def _excerpt(repo, head: str | None, tree: str, limit: int = commitmsg.EXCERPT) -> str:
    import difflib

    old = repo.read_tree(repo.commit_of(head).tree) if head else {}
    new = repo.read_tree(tree)
    out = []
    for path in sorted(set(old) | set(new)):
        if old.get(path) == new.get(path):
            continue
        od, nd = repo._blob_or_empty(old.get(path)), repo._blob_or_empty(new.get(path))
        if gitrepo.is_binary(od) or gitrepo.is_binary(nd):
            continue
        out.extend(difflib.unified_diff(od.decode("utf-8", "replace").splitlines(),
                                        nd.decode("utf-8", "replace").splitlines(), path, path, n=1, lineterm=""))
        if sum(len(x) + 1 for x in out) > limit:
            break
    return "\n".join(out)[:limit]


def _policy():
    from .studio import mcp

    return mcp.Policy(dev_origin=mcp.dev_origin(os.environ.get("BIRD_STUDIO_DEV_MCP")))


def _oauth_cfg() -> tuple[str, str] | None:
    """The GitHub app: the environment first, else the values sealed in the console (birds/web/vault.py)."""
    from . import vault

    cid, sec = vault.setting("BIRD_GITHUB_CLIENT_ID"), vault.setting("BIRD_GITHUB_CLIENT_SECRET")
    return (cid, sec) if cid and sec else None


def _callback(request: Request) -> str:
    base = (os.environ.get("BIRD_PUBLIC_URL") or str(request.base_url)).rstrip("/")
    return base + "/api/code/github/oauth/callback"


def _exchange(cfg, code: str, redirect: str, egress_cfg, http_factory) -> str:
    """The OAuth code for the person's token (GitHub's token endpoint, through the guard). Never logged."""
    import httpx

    from birds.harness import guard

    url = "https://github.com/login/oauth/access_token"
    ips = guard.check_url(url, egress_cfg)
    http = http_factory() if http_factory else httpx.Client(trust_env=False)
    deadline = guard._Deadline(15.0)
    try:
        with guard.pinned_stream(http, "POST", httpx.URL(url), ips, pin=egress_cfg.pin_dns,
                                 headers={"Accept": "application/json", "User-Agent": "Bird"},
                                 extensions={"trace": deadline.trace}, timeout=15.0, deadline=deadline,
                                 data={"client_id": cfg[0], "client_secret": cfg[1], "code": code,
                                       "redirect_uri": redirect}) as r:  # fmt: skip
            if r.status_code != 200:
                raise ValueError("exchange failed")
            body = r.read()[:20_000]
    finally:
        deadline.cancel()
        http.close()
    response = json.loads(body)
    if not isinstance(response, dict) or response.get("error"):
        raise ValueError("exchange failed")
    tok = response.get("access_token")
    if not isinstance(tok, str) or not re.fullmatch(r"[A-Za-z0-9_\-]{20,255}", tok):
        raise ValueError("no token")
    return tok


def _oauth_page(sealed: str, error: str, *, count: int | None = None) -> HTMLResponse:
    """Return only 'account' for server storage, or the browser connector's sealed value for local storage."""
    import html

    size = f' data-count="{count}"' if count is not None else ""
    page = ('<!doctype html><html lang="fr"><head><meta charset="utf-8"><title>GitHub · Bird</title>'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<meta name="bird-github" content="{html.escape(sealed)}" data-error="{html.escape(error)}" '
            f'data-connector="{codegit_account.GITHUB_ID}"{size}>'
            '<script type="module" src="/static/github-done.js"></script></head><body>'
            '<p role="status">Connexion à GitHub… / Connecting to GitHub…</p></body></html>')  # fmt: skip
    response = HTMLResponse(page, headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})
    response.delete_cookie("bird_gh_oauth", path="/api/code/github/oauth")
    return response
