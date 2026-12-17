"""Code projects kept in Bird's Supabase (docs/CODE_PROJECTS.md § Stockage), for a serverless host: no lasting disk,
instances that come and go, several at once. Selected by ``BIRD_CODE_STORE=supabase`` (``auto``: on Vercel when
Supabase and ``BIRD_DATA_KEY`` are set and ``BIRD_CODE_DIR`` is not).

- **Where**: one row per project in ``bird.code_projects`` (``public.bird_code(op, args)``,
  ``deploy/supabase/migrations/0015_code_projects.sql``: id, owner, version, head, size, storage path) and the
  repository itself as one object of the private Storage bucket ``code-projects``: a tar of the bare repository,
  sealed with ``BIRD_DATA_KEY`` (AES-256-GCM, associated data = owner, id, version), exactly like the synced
  workspace (docs/SYNC.md § Chiffrement). No key, no Supabase store: never an archive in clear.
- **Cache**: each instance hydrates a project into its temporary folder the first time it is used, and keeps it as
  long as the row's version has not moved (one small RPC per request checks it; a new version downloads again).
- **Writes**: every write (``Store.lock``) ends by sending the new archive under a NEW path, then a compare-and-swap
  of the row on its version. Lost (another instance wrote first): the newer archive is downloaded, this write's
  objects are copied into it, its commits are replayed on top of the other's (same message, same author, same
  date; the files this write changed, over the other's), its project settings are merged, and the send is tried
  again. A commit is never lost; the older archive is removed once the new version is in place.
- **Ownership and quotas**: the capability (``cp_…``) still opens a project, as on disk; a project made by a
  signed-in person is moreover refused to anybody else (``not_found``). Projects per owner, bytes per owner and per
  project are capped in the database (``BIRD_CODE_MAX_PROJECTS``, ``BIRD_CODE_QUOTA_MB``, ``BIRD_CODE_PROJECT_MB``).
- **Lifetime**: projects untouched for ``BIRD_CODE_TTL_DAYS`` are deleted with their archive (at most once an hour,
  when a project is made); a deleted account's projects go the same way.
"""

from __future__ import annotations

import hmac
import io
import json
import logging
import os
import re
import secrets
import shutil
import tarfile
import tempfile
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote

from birds.canvas import gitrepo
from birds.canvas.gitrepo import GitError

from .codegit_web import Store
from .workspace import crypto

_LOG = logging.getLogger("birds.codegit.store")

BUCKET = "code-projects"
OPS = ("get", "create", "commit", "delete", "expired", "usage")
MAX_ARCHIVE = 50 * 1024 * 1024  # the bucket's own limit
MAX_PLAIN = 400 * 1024 * 1024  # an archive once inflated (a zlib bomb stops here)
MAX_MEMBERS = 400_000
ATTEMPTS = 6  # sends of one write before it is refused as « conflict » (each loss replays on the newer version)
_PATH = re.compile(r"^[0-9a-f]{40}/[0-9]{1,12}-[0-9a-f]{8,32}\.bin$")


class RemoteError(RuntimeError):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class SupabaseCode:
    """``public.bird_code`` and the ``code-projects`` bucket, with the secret key (this server only)."""

    def __init__(self, url: str, key: str, *, bucket: str = BUCKET, client=None, timeout: float = 20.0):
        if not url.lower().startswith("https://") or not key:
            raise ValueError("the code store needs an https URL and a secret key")
        self.url, self._key, self.bucket, self.timeout, self._client = url.rstrip("/"), key, bucket, timeout, client

    def __repr__(self) -> str:  # never the key
        return f"SupabaseCode({self.url!r}, bucket={self.bucket!r})"

    def _http(self):
        if self._client is None:
            import httpx

            self._client = httpx.Client(timeout=self.timeout, follow_redirects=False, trust_env=False)
        return self._client

    def _headers(self, **extra) -> dict:
        return {"apikey": self._key, "Authorization": f"Bearer {self._key}", **extra}

    def call(self, op: str, args: dict) -> dict:
        account = op in ("account_list", "account_remove", "account_commit")
        if not account and op not in OPS:
            raise RemoteError("bad_request")
        route = "bird_code_account" if account else "bird_code"
        r = self._http().post(self.url + "/rest/v1/rpc/" + route, json={"op": op.removeprefix("account_"), "args": args},
                              headers=self._headers(), timeout=self.timeout)  # fmt: skip
        if r.status_code != 200:
            raise RemoteError("store_error")
        out = r.json()
        if not isinstance(out, dict):
            raise RemoteError("store_error")
        return out

    def _object(self, path: str) -> str:
        if not _PATH.match(path or ""):
            raise RemoteError("bad_path")
        return f"{self.url}/storage/v1/object/{quote(self.bucket)}/{path}"

    def put(self, path: str, data: bytes) -> None:
        r = self._http().post(self._object(path), content=data, timeout=max(self.timeout, 60.0),
                              headers=self._headers(**{"Content-Type": "application/octet-stream",
                                                       "x-upsert": "false", "Cache-Control": "no-store"}))  # fmt: skip
        if r.status_code not in (200, 201):
            raise RemoteError("store_error")

    def get(self, path: str) -> bytes:
        r = self._http().get(self._object(path), headers=self._headers(), timeout=max(self.timeout, 60.0))
        if r.status_code == 404 or (r.status_code == 400 and b"not_found" in r.content.lower().replace(b" ", b"_")):
            raise RemoteError("not_found")
        if r.status_code != 200:
            raise RemoteError("store_error")
        if len(r.content) > MAX_ARCHIVE:
            raise RemoteError("too_large")
        return r.content

    def delete(self, paths: list[str]) -> None:
        paths = [p for p in paths if p and _PATH.match(p)]
        if not paths:
            return
        r = self._http().request("DELETE", f"{self.url}/storage/v1/object/{quote(self.bucket)}",
                                 json={"prefixes": paths}, headers=self._headers(), timeout=self.timeout)  # fmt: skip
        if r.status_code not in (200, 204):
            raise RemoteError("store_error")


# ------------------------------------------------------------------ archives


def pack(d: Path) -> bytes:
    """A tar of the bare repository (lock files and half-written objects left out), entries sorted."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.PAX_FORMAT) as tar:
        for p in sorted(d.rglob("*")):
            rel = p.relative_to(d).as_posix()
            if p.name.endswith(".lock") or p.name.startswith(".tmp-") or p.is_symlink():
                continue
            if p.is_dir():
                info = tarfile.TarInfo(rel)
                info.type, info.mode = tarfile.DIRTYPE, 0o700
                tar.addfile(info)
            elif p.is_file():
                data = p.read_bytes()
                info = tarfile.TarInfo(rel)
                info.size, info.mode, info.mtime = len(data), 0o600, int(p.stat().st_mtime)
                tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def unpack(data: bytes, dest: Path) -> None:
    """The archive into ``dest`` (new): regular files and folders only, never outside it."""
    dest.mkdir(parents=True, mode=0o700)
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as tar:
        members = tar.getmembers()
        if len(members) > MAX_MEMBERS:
            raise GitError("too_many_objects")
        for m in members:
            if not (m.isfile() or m.isdir()):
                raise GitError("bad_archive")
        tar.extractall(dest, filter="data")


# ------------------------------------------------------------------ what a write changed, and its replay


@dataclass
class Snap:
    """A project as this instance last read it from the database: the base a write is compared with."""

    version: int
    owner: str
    path: str | None = None
    key_id: str | None = None
    refs: dict = field(default_factory=dict)
    head: str = gitrepo.BRANCH
    meta: dict = field(default_factory=dict)
    shallow: set = field(default_factory=set)


def _read_meta(d: Path) -> dict:
    try:
        return json.loads((d / "bird.json").read_text())
    except (OSError, ValueError):
        return {}


def read_snap(d: Path, version: int, owner: str, path=None, key_id=None) -> Snap:
    repo = gitrepo.Repo(d)
    return Snap(version, owner, path, key_id, {b["name"]: b["head"] for b in repo.branches()}, repo.head_branch(),
                _read_meta(d), repo.shallow())  # fmt: skip


def changed(d: Path, base: Snap) -> bool:
    now = read_snap(d, base.version, base.owner)
    return (now.refs, now.head, now.meta, now.shallow) != (base.refs, base.head, base.meta, base.shallow)


_STATE = ("HEAD", "packed-refs", "shallow", "bird.json")
_TREES = ("objects", "refs")


@dataclass
class _Before:
    """A version-zero repository as a write found it: its small files (HEAD, branches, shallow marks, settings) and
    every path under objects/ and refs/ (a fresh reservation has almost none)."""

    files: dict[str, bytes]
    paths: set[str]


def _state_of(d: Path) -> _Before:
    files = {name: (d / name).read_bytes() for name in _STATE if (d / name).is_file()}
    paths = set()
    for top in _TREES:
        for p in (d / top).rglob("*"):
            rel = p.relative_to(d).as_posix()
            paths.add(rel)
            if top == "refs" and p.is_file() and not p.name.endswith(".lock"):
                files[rel] = p.read_bytes()
    return _Before(files, paths)


def _restore_state(d: Path, before: _Before) -> None:
    """Undo a write on ``d``: what it added goes (objects, branches, their folders, a lock left behind), so nothing of
    it is kept or packed into a later archive; HEAD, branches, shallow marks and settings get their content back,
    each replaced at once (a reader never sees a file half written)."""
    for top in _TREES:
        for p in sorted((d / top).rglob("*"), key=lambda q: len(q.parts), reverse=True):
            if p.relative_to(d).as_posix() in before.paths:
                continue
            if p.is_dir() and not p.is_symlink():
                try:
                    p.rmdir()  # only an empty folder: its new files went first (deepest paths first)
                except OSError:
                    pass
            else:
                p.unlink(missing_ok=True)
    for name in _STATE:
        if name not in before.files:
            (d / name).unlink(missing_ok=True)
    for rel, data in before.files.items():
        f = d / rel
        try:
            if f.read_bytes() == data:
                continue
        except OSError:
            pass
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_name(f".tmp-{secrets.token_hex(6)}")
        tmp.write_bytes(data)
        os.replace(tmp, f)


def _copy_objects(src: Path, dst: Path) -> None:
    root = src / "objects"
    for f in root.glob("[0-9a-f][0-9a-f]/*"):
        if f.name.startswith(".tmp-") or not f.is_file():
            continue
        to = dst / "objects" / f.parent.name / f.name
        if not to.exists():
            to.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(f, to)


def _ours(repo: gitrepo.Repo, tip: str, base: str | None, theirs: set[str]) -> list[str] | None:
    """The commits of this write on a branch, oldest first (first parents from ``tip`` down to ``base`` or to a
    commit the other side already has); None when the chain is too long or not linear enough to replay."""
    out, sha = [], tip
    while sha and sha != base and sha not in theirs:
        if len(out) >= 500:
            return None
        c = repo.commit_of(sha)
        if len(c.parents) > 1:
            return None
        out.append(sha)
        sha = c.parents[0] if c.parents else None
    return list(reversed(out))


def _ancestors(repo: gitrepo.Repo, tip: str | None, limit: int = 5000) -> set[str]:
    out, stack = set(), [tip] if tip else []
    while stack and len(out) < limit:
        sha = stack.pop()
        if sha in out or not repo.has(sha):
            continue
        out.add(sha)
        stack.extend(repo.commit_of(sha).parents)
    return out


def replay(repo: gitrepo.Repo, commits: list[str], onto: str | None, branch: str) -> dict[str, str]:
    """Each commit's own changes (by path) over ``onto``, as new commits on ``branch``: {old sha: new sha}."""
    mapping, tip = {}, onto
    for sha in commits:
        c = repo.commit_of(sha)
        before = repo.read_tree(repo.commit_of(c.parents[0]).tree) if c.parents and repo.has(c.parents[0]) else {}
        after = repo.read_tree(c.tree)
        files = repo.read_tree(repo.commit_of(tip).tree) if tip else {}
        for p, v in after.items():
            if before.get(p) != v:
                files[p] = v
        for p in before:
            if p not in after:
                files.pop(p, None)
        # a path that is now both a file and a folder (one side made « a », the other « a/b »): ours wins
        for p in [p for p in files if any(q.startswith(p + "/") for q in after) and p not in after]:
            files.pop(p, None)
        tree = repo.write_tree(files) if files else repo.put("tree", b"")
        tip = repo._commit_tree(tree, [tip] if tip else [], c.message, (c.author, c.email), branch,
                                repo.ref(branch), when=c.time)  # fmt: skip
        mapping[sha] = tip
    return mapping


def reconcile(local: Path, base: Snap, remote: Path) -> dict[str, str]:
    """Bring this write (``local``, read from ``base``) into the newer version in ``remote``: its objects, its
    branches (moved, or replayed on top when the other side moved them too), its HEAD, its settings, its shallow
    marks. Returns {old sha: replayed sha}."""
    mine, theirs = gitrepo.Repo(local), gitrepo.Repo(remote)
    _copy_objects(local, remote)
    mapping: dict[str, str] = {}
    for b in mine.branches():
        name, tip = b["name"], b["head"]
        if not tip or tip == base.refs.get(name):
            continue  # this write did not move it
        other = theirs.ref(name)
        if other in (None, base.refs.get(name)) or other == tip:
            theirs.set_ref(name, tip)
            continue
        seen = _ancestors(theirs, other)
        if tip in seen:
            continue  # already there
        chain = _ours(theirs, tip, base.refs.get(name), seen)
        if chain is None:  # not replayable: kept whole on a branch of its own, never dropped
            theirs.set_ref(f"bird-recovered-{tip[:7]}", tip)
            continue
        mapping.update(replay(theirs, chain, other, name))
    if mine.head_branch() != base.head and theirs.ref(mine.head_branch()):
        theirs.set_head(mine.head_branch())
    sh = mine.shallow() - base.shallow
    if sh:
        (remote / "shallow").write_text("".join(f"{x}\n" for x in sorted(theirs.shallow() | sh)))
    meta_l, meta_r = _read_meta(local), _read_meta(remote)
    for k, v in meta_l.items():
        if k == "sources":
            src = dict(meta_r.get("sources") or {})
            for sha, why in (v or {}).items():
                if (base.meta.get("sources") or {}).get(sha) != why:
                    src[mapping.get(sha, sha)] = why
            meta_r["sources"] = src
        elif base.meta.get(k) != v:
            meta_r[k] = v
    (remote / "bird.json").write_text(json.dumps(meta_r, ensure_ascii=False))
    return mapping


# ------------------------------------------------------------------ the store


class RemoteStore(Store):
    """``Store`` with the projects in Supabase and a cache in this instance's temporary folder."""

    def __init__(self, remote, ring: crypto.Keyring, secret: bytes, ttl_days: float = 30.0, *,
                 cache: str | os.PathLike | None = None, max_projects: int = 500, max_owner_bytes: int = 200_000_000,
                 max_project_bytes: int = 45_000_000):  # fmt: skip
        if ring is None:
            raise ValueError("the Supabase code store needs BIRD_DATA_KEY")
        super().__init__(cache or Path(tempfile.gettempdir()) / "bird-code-cache", secret, ttl_days)
        self.persistent = True  # the page's « persistent »: the project survives this instance
        self.remote, self.ring = remote, ring
        self.max_projects, self.max_owner_bytes = max_projects, max_owner_bytes
        self.max_project_bytes = min(max_project_bytes, MAX_ARCHIVE)
        self._snaps: dict[str, Snap] = {}
        self._held: set[str] = set()
        self._sync_locks: dict[str, threading.RLock] = {}

    # ---- the database

    def _call(self, op: str, args: dict) -> dict:
        try:
            return self.remote.call(op, args)
        except RemoteError as e:
            _LOG.warning("code store: %s failed (%s)", op, e.code)  # never an id, never a name
            raise GitError("store_error") from None
        except Exception as e:  # noqa: BLE001 - the network: the page says « try again », no detail
            _LOG.warning("code store: %s failed (%s)", op, type(e).__name__)
            raise GitError("store_error") from None

    def _sync_lock(self, pid: str) -> threading.RLock:
        with self._guard:
            return self._sync_locks.setdefault(pid, threading.RLock())

    def _rid(self, pid: str, version: int) -> str:
        return f"{pid}:{version}"

    def _download(self, pid: str, row: dict, dest: Path) -> None:
        import httpx

        try:
            blob = self.remote.get(row["path"])
            data = crypto.open_bytes(self.ring, row["key_id"], blob, uid=row["owner"], kind="code",
                                     rid=self._rid(pid, int(row["version"])), limit=MAX_PLAIN)  # fmt: skip
        except (RemoteError, httpx.TransportError) as e:
            # The row exists. A concurrent publish can retire its object between the
            # lookup and the GET. Let a resume reread the row once, never recreate it.
            _LOG.warning("code store: download failed (%s)", e.code if isinstance(e, RemoteError) else type(e).__name__)
            raise GitError("store_error") from None
        except crypto.SealError:
            _LOG.error("code store: an archive does not open with BIRD_DATA_KEY")
            raise GitError("store_error") from None
        unpack(data, dest)

    def _swap(self, d: Path, new: Path) -> None:
        old = d.with_name(d.name + ".old-" + secrets.token_hex(4))
        if d.exists():
            os.replace(d, old)
        os.replace(new, d)
        shutil.rmtree(old, ignore_errors=True)

    def _sync(self, token: str, *, reservation: str = "") -> Snap:
        """The project as the database has it now, in the cache (downloaded only when its version moved)."""
        d = self._dir(token)
        pid = d.name
        with self._sync_lock(pid):
            if pid in self._held and pid in self._snaps and d.is_dir():
                return self._snaps[pid]  # a write in progress here: its own copy is the truth until it is sent
            row = self._call("get", {"id": pid})
            if not row.get("ok"):
                self._forget(pid, d)
                raise GitError("not_found")
            version = int(row["version"])
            snap = self._snaps.get(pid)
            if snap is not None and snap.version == version and d.is_dir():
                return snap
            if version == 0:  # made by another instance, not written yet (or a creation that failed)
                self._forget(pid, d)
                if reservation and reservation == row.get("owner") and reservation.startswith("user:"):
                    # An authenticated Atelier receipt can recover an unpublished first edit.
                    # Never create a remote project, persist the prompt or overwrite an archive.
                    repo = gitrepo.Repo.init(d)
                    self._snaps[pid] = Snap(0, reservation, head=repo.head_branch())
                    self._write_file(token, {"name": "Bird", "source": {"kind": "bird"}, "created": int(time.time())})
                    return self._snaps[pid]
                raise GitError("not_found")
            tmp = d.with_name(d.name + ".new-" + secrets.token_hex(4))
            try:
                self._download(pid, row, tmp)
                snap = read_snap(tmp, version, row["owner"], row["path"], row["key_id"])
                self._swap(d, tmp)
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
            self._snaps[pid] = snap
            return snap

    def _forget(self, pid: str, d: Path) -> None:
        self._snaps.pop(pid, None)
        shutil.rmtree(d, ignore_errors=True)

    def _push(self, token: str, *, replay: bool = True) -> None:
        """Send this write: a new archive under a new path, then compare-and-swap on the version; lost, replay it on
        the newer version and send again."""
        d = self._dir(token)
        pid = d.name
        with self._sync_lock(pid):
            base = self._snaps[pid]
            if not changed(d, base):
                return
            for _ in range(ATTEMPTS):
                version = base.version + 1
                key_id, blob = crypto.seal_bytes(self.ring, pack(d), uid=base.owner, kind="code",
                                                 rid=self._rid(pid, version))  # fmt: skip
                if len(blob) > self.max_project_bytes:
                    raise GitError("too_large")
                path = f"{pid}/{version}-{secrets.token_hex(8)}.bin"
                repo = gitrepo.Repo(d)
                args = {"id": pid, "version": base.version, "path": path, "key_id": key_id,
                        "head": repo.ref() or "", "size": len(blob), "max_project_bytes": self.max_project_bytes,
                        "max_owner_bytes": self.max_owner_bytes}
                if base.owner.startswith("user:"):
                    from .codegit_library import seal_card

                    args.update(owner=base.owner, card=seal_card(self, repo, token, base.owner, pid, version))
                try:
                    self.remote.put(path, blob)
                except RemoteError as e:
                    _LOG.warning("code store: upload failed (%s)", e.code)
                    raise GitError("store_error") from None
                except Exception as e:  # noqa: BLE001 - the network (a timeout, a reset): « try again », the write undone
                    _LOG.warning("code store: upload failed (%s)", type(e).__name__)
                    raise GitError("store_error") from None
                got = self._call("account_commit" if "card" in args else "commit", args)
                if got.get("ok"):
                    self._snaps[pid] = read_snap(d, int(got["version"]), base.owner, path, key_id)
                    self._delete_objects([got.get("old_path")])
                    return
                self._delete_objects([path])
                code = got.get("code") or "conflict"
                if code != "conflict":
                    refused = GitError(code if code in ("quota", "too_large") else "not_found")
                    # what the refused version weighs, as the store counts it: the room a first version needs
                    # (project_space.first_version_refused); never in the message the model reads
                    refused.size = len(blob)
                    raise refused
                if not replay:  # a late recovery must never overwrite a person's intervening edit
                    raise GitError("conflict")
                # another instance wrote first: its version, with this write replayed on top
                row = self._call("get", {"id": pid})
                if not row.get("ok"):
                    raise GitError("not_found")
                tmp = d.with_name(d.name + ".new-" + secrets.token_hex(4))
                try:
                    self._download(pid, row, tmp)
                    newer = read_snap(tmp, int(row["version"]), row["owner"], row["path"], row["key_id"])
                    mapping = reconcile(d, base, tmp)
                    self._swap(d, tmp)
                finally:
                    shutil.rmtree(tmp, ignore_errors=True)
                if mapping:
                    _LOG.info("code store: a concurrent write, %d commit(s) replayed", len(mapping))
                base = newer
                self._snaps[pid] = base
            raise GitError("conflict")

    def _delete_objects(self, paths: list) -> None:
        try:
            self.remote.delete([p for p in paths if p])
        except Exception as e:  # noqa: BLE001 - an orphan archive costs space, never a project
            _LOG.warning("code store: delete failed (%s)", type(e).__name__)

    # ---- Store

    @contextmanager
    def lock(self, token: str, *, replay: bool = True):
        """One write at a time per project in this instance (a second one is ``conflict``, as on disk); across
        instances, the compare-and-swap at the end of the write. A write that fails is undone: the next use reads
        the database's version again, except for a reservation not sent yet (version 0), which exists only in this
        instance: its state from before the write is put back. Forgetting it lost the project for the rest of the
        turn (« Ce projet n'est plus sur le serveur » after a first page refused as incomplete, 17/12/2026)."""
        d = self._dir(token)
        pid = d.name
        with self._guard:
            lk = self._locks.setdefault(pid, threading.Lock())
        if not lk.acquire(blocking=False):
            raise GitError("conflict", "busy")
        try:
            before = None
            # the read, the state kept for an undo and the mark « being written » at once: a concurrent read either
            # comes first (this write then starts from its version) or finds the mark and keeps out of the folder
            with self._sync_lock(pid):
                if self._sync(token).version == 0:
                    try:
                        before = _state_of(d)
                    except OSError:
                        before = None  # not readable: undone like any other write (forgotten)
                self._held.add(pid)
            try:
                yield
            except BaseException:
                if not self._put_back(pid, d, before):
                    snap = self._snaps.get(pid)
                    try:
                        dirty = snap is None or snap.version == 0 or changed(d, snap)
                    except GitError:
                        dirty = True
                    if dirty:
                        self._forget(pid, d)  # a write left half-done is never sent: the next use downloads again
                raise
            try:
                self._push(token, replay=replay)
            except BaseException:
                if not self._put_back(pid, d, before):
                    self._snaps.pop(pid, None)  # the cache is ahead of the database: read it again next time
                raise
        finally:
            self._held.discard(pid)
            lk.release()

    def _put_back(self, pid: str, d: Path, before: _Before | None) -> bool:
        """Undo a failed write on a reservation still at version 0 here, as it was before the write (``_Before``).
        If the send went through after all, the database's newer version is downloaded at the next use, like any
        version that moved."""
        with self._sync_lock(pid):
            snap = self._snaps.get(pid)
            if before is None or snap is None or snap.version != 0:
                return False
            try:
                _restore_state(d, before)
            except OSError:
                return False
            return True

    def new(self, name: str, source: dict, owner: str = "") -> tuple[str, gitrepo.Repo]:
        self.sweep()
        if not owner:
            raise GitError("store_error", "no owner")
        token = "cp_" + secrets.token_hex(16)
        d = self._dir(token)
        got = self._call("create", {"id": d.name, "owner": owner, "max_projects": self.max_projects})
        if not got.get("ok"):
            raise GitError("quota" if got.get("code") == "quota" else "store_error")
        shutil.rmtree(d, ignore_errors=True)
        repo = gitrepo.Repo.init(d)
        self._snaps[d.name] = Snap(0, owner, head=repo.head_branch())
        self._write_file(token, {"name": _clean(name), "source": source, "created": int(time.time())})
        return token, repo

    def open_reserved(self, token: str, owner: str) -> gitrepo.Repo:
        snap = self._sync(token, reservation=owner)
        if snap.owner != owner:
            raise GitError("not_found")
        return gitrepo.Repo(self._dir(token))

    def recovery_lock(self, token: str):
        return self.lock(token, replay=False)

    def published_ref(self, token: str) -> tuple[str, str, str] | None:
        """Read the acknowledged owner, branch and commit. A local Git ref can be ahead of storage."""
        pid = self._dir(token).name
        with self._sync_lock(pid):
            if pid in self._held:
                return None  # the cached worktree is being written here
            row = self._call("get", {"id": pid})
            if not row.get("ok"):
                raise GitError("not_found")
            if not row["version"]:
                return None  # reserved, not yet published
            snap = self._snaps.get(pid)
            if snap is None or snap.version != row["version"]:
                snap = self._sync(token)
            if (snap.version != row["version"] or snap.owner != row["owner"]
                    or snap.refs.get(snap.head) != row["head"]):
                raise GitError("conflict")
            return snap.owner, snap.head, row["head"]

    def published_settings(self, token: str, owner: str) -> dict:
        """Only use settings from a confirmed revision, even inside a long-running write lock."""
        pid = self._dir(token).name
        with self._sync_lock(pid):
            snap = self._sync(token)
            if not snap.version or snap.owner != owner:
                raise GitError("not_found")
            if pid in self._held:
                row = self._call("get", {"id": pid})
                if not row.get("ok") or row["owner"] != owner or row["version"] != snap.version:
                    raise GitError("conflict")
            return {**snap.meta, "owner": snap.owner}

    def open(self, token: str) -> gitrepo.Repo:
        self._sync(token)
        return gitrepo.Repo(self._dir(token))

    def owner(self, token: str) -> str:
        snap = self._snaps.get(self._dir(token).name)
        return snap.owner if snap else ""

    def allowed(self, token: str, who: str) -> bool:
        # A concurrent write failure can invalidate the cache just after open().
        # Unlike a legacy disk repository, a remote project always has an owner.
        owner = self.owner(token)
        return owner.startswith("anon:") or (owner.startswith("user:") and hmac.compare_digest(owner, who or ""))

    def meta(self, token: str) -> dict:
        d = self._dir(token)
        if not d.is_dir():
            try:
                self._sync(token)
            except GitError:
                return {}
        return _read_meta(d)

    def _write_file(self, token: str, meta: dict) -> None:
        (self._dir(token) / "bird.json").write_text(json.dumps(meta, ensure_ascii=False))

    def write_meta(self, token: str, meta: dict) -> None:
        pid = self._dir(token).name
        if pid in self._held:
            self._write_file(token, meta)
            return
        with self.lock(token):  # alone: sent at once, like any other write
            self._write_file(token, meta)

    def drop(self, token: str) -> None:
        d = self._dir(token)
        try:
            got = self._call("delete", {"id": d.name})
            self._delete_objects([got.get("path")])
        except GitError:
            pass  # the sweep removes it later
        self._forget(d.name, d)

    def release_refused_seed(self, token: str, owner: str) -> None:
        """Only for a private first save. Its token has never been sent to any other writer.
        A rejected upload may have invalidated the cache. Verify the untouched reservation in the DB.
        """
        d = self._dir(token)
        with super().lock(token), self._sync_lock(d.name):
            row = self._call("get", {"id": d.name})
            pristine = {"ok": True, "id": d.name, "owner": owner, "version": 0, "size": 0,
                        "path": None, "head": None, "key_id": None}
            if all(key in row and type(row[key]) is type(value) and row[key] == value for key, value in pristine.items()):
                self._call("delete", {"id": d.name})
                self._forget(d.name, d)

    def discard_empty(self, token: str, original: dict) -> bool:
        """Only this instance can open a version-zero reservation (_sync). Never delete a published project.
        Use the same local write lock as lock(), without publishing an empty archive on exit."""
        d = self._dir(token)
        with super().lock(token), self._sync_lock(d.name):
            if self._sync(token).version != 0 or not self._pristine(token, original):
                return False
            got = self._call("delete", {"id": d.name})
            self._forget(d.name, d)
            return bool(got.get("ok"))

    def usage(self, owner: str) -> dict:
        got = self._call("usage", {"owner": owner})
        return {"projects": int(got.get("projects") or 0), "bytes": int(got.get("bytes") or 0),
                "max_projects": self.max_projects, "max_bytes": self.max_owner_bytes}  # fmt: skip

    def sweep(self, now: float | None = None) -> int:
        """Projects untouched for longer than the TTL (and those of deleted accounts), with their archives; this
        instance's cache of projects unused for a day. At most once an hour."""
        now = now or time.time()
        if now - self._swept < 3600:
            return 0
        self._swept = now
        for d in self.root.iterdir():
            try:
                if d.is_dir() and d.name not in self._held and now - (d / "HEAD").stat().st_mtime > 86400:
                    self._forget(d.name, d)
            except OSError:
                continue
        try:
            got = self._call("expired", {"days": max(1, int(self.ttl / 86400)), "limit": 200})
        except GitError:
            return 0
        paths = [p for p in got.get("paths") or [] if isinstance(p, str)]
        self._delete_objects(paths)
        return len(paths)


def _clean(name) -> str:
    from .codegit_web import clean_name

    return clean_name(name)


def _env_num(env, name: str, default: float) -> float:
    try:
        v = float(env.get(name) or default)
    except ValueError:
        return default
    return v if v > 0 else default


def kind_from(env, settings) -> str:
    """« supabase » or « disk »: ``BIRD_CODE_STORE`` (supabase | disk), else automatic — Supabase on Vercel when it
    and ``BIRD_DATA_KEY`` are set and no ``BIRD_CODE_DIR`` is given."""
    want = (env.get("BIRD_CODE_STORE") or "auto").strip().lower()
    if want in ("disk", "local"):
        return "disk"
    ready = bool(getattr(settings, "supabase_url", None) and getattr(settings, "supabase_secret_key", None)
                 and crypto.Keyring.from_env() is not None)  # fmt: skip
    if want == "supabase":
        if not ready:
            _LOG.error("BIRD_CODE_STORE=supabase needs BIRD_SUPABASE_URL, BIRD_SUPABASE_SECRET_KEY and BIRD_DATA_KEY: "
                       "code projects stay in this instance's temporary folder")  # fmt: skip
        return "supabase" if ready else "disk"
    return "supabase" if ready and env.get("VERCEL") and not env.get("BIRD_CODE_DIR") else "disk"


def store_from(settings, env=None) -> Store:
    """The app's code store, from the environment (``codegit_web.register``)."""
    env = os.environ if env is None else env
    ttl = _env_num(env, "BIRD_CODE_TTL_DAYS", 30.0)
    if kind_from(env, settings) == "supabase":
        mb = 1_000_000
        return RemoteStore(SupabaseCode(settings.supabase_url, settings.supabase_secret_key),
                           crypto.Keyring.from_env(), settings.signing_secret, ttl,
                           max_projects=int(_env_num(env, "BIRD_CODE_MAX_PROJECTS", 500)),
                           max_owner_bytes=int(_env_num(env, "BIRD_CODE_QUOTA_MB", 200) * mb),
                           max_project_bytes=int(_env_num(env, "BIRD_CODE_PROJECT_MB", 45) * mb))  # fmt: skip
    return Store(env.get("BIRD_CODE_DIR") or None, settings.signing_secret, ttl)
