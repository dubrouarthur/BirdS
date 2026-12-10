"""A real git repository for a code project of the canvas, written in Python (no git binary, no library): the web
server runs on hosts that have neither, and nothing here ever runs a hook, a filter, a submodule or any code of the
repository. The bytes on disk are git's own format (loose objects, refs, HEAD, ``shallow``), so ``git log``,
``git fsck`` or ``git clone`` read a project kept by Bird as they read any other repository (tests check it with the
real git when it is installed).

What it does: blobs, nested trees and commits; branches; the history of a branch (first parent); the files of a
version; the changes between two versions, with a unified diff; « restaurer » (a new commit that brings back an
older tree: nothing is lost); a .zip of a version; a git bundle (v2) of the whole history; reading a pack (clone,
bundle) with its deltas.

Limits are checked everywhere (files, sizes, paths, objects), so a hostile archive or pack costs a refusal, never the
server: see the constants below. A path is a plain relative path: no ``..``, no absolute path, no ``.git``
component, no control character, no backslash.
"""

from __future__ import annotations

import difflib
import hashlib
import io
import os
import re
import secrets
import stat
import time
import zipfile
import zlib
from dataclasses import dataclass
from pathlib import Path

MAX_FILES = 2000  # files in one version
MAX_FILE_BYTES = 2_000_000  # one file
MAX_TOTAL_BYTES = 25_000_000  # one version, all files
MAX_PATH = 240
MAX_DEPTH = 16
MAX_OBJECTS = 60_000  # one pack (clone, bundle)
MAX_INFLATED = 120_000_000  # bytes inflated while reading one pack
MAX_MESSAGE = 4000
MAX_LOG = 200
MAX_DIFF_CHARS = 60_000
BRANCH = "main"

MODE_FILE, MODE_EXEC, MODE_LINK, MODE_DIR, MODE_GITLINK = "100644", "100755", "120000", "40000", "160000"
_SHA = re.compile(r"^[0-9a-f]{40}$")
_BAD_PATH_CHARS = re.compile(r"[\x00-\x1f\x7f\\:*?\"<>|]")
_BRANCH = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,99}$")
EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"


class GitError(ValueError):
    """A refusal with a stable code (shown to the person in their language by the web layer)."""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(code + (f": {detail}" if detail else ""))
        self.code = code
        self.detail = detail


# ------------------------------------------------------------------ names


def clean_path(raw: object) -> str:
    """A safe relative path (``src/app.js``), or GitError ``bad_path``."""
    s = str(raw or "")
    if not s or len(s) > MAX_PATH or _BAD_PATH_CHARS.search(s) or s.startswith("/") or s.endswith("/"):
        raise GitError("bad_path", s[:80])
    parts = s.split("/")
    if len(parts) > MAX_DEPTH:
        raise GitError("bad_path", s[:80])
    for p in parts:
        if p in ("", ".", "..") or p.lower() == ".git" or p.strip() != p or p.endswith("."):
            raise GitError("bad_path", s[:80])
    return s


def safe_path(raw: object) -> str | None:
    try:
        return clean_path(raw)
    except GitError:
        return None


def clean_branch(raw: object) -> str:
    """A branch name git accepts (a subset of ``git check-ref-format``)."""
    s = str(raw or "").strip()
    if (not _BRANCH.fullmatch(s) or ".." in s or "//" in s or s.endswith(("/", ".", ".lock")) or "/." in s
            or "@{" in s):  # fmt: skip
        raise GitError("bad_branch", s[:60])
    return s


def clean_message(raw: object) -> str:
    """A commit message: text only, control characters removed (newlines and tabs kept), trimmed, not empty."""
    s = str(raw or "").replace("\r\n", "\n").replace("\r", "\n")
    s = "".join(ch for ch in s if ch in "\n\t" or ord(ch) >= 32 and ord(ch) != 0x7F)
    s = re.sub(r"\n{3,}", "\n\n", s).strip()[:MAX_MESSAGE]
    if not s:
        raise GitError("empty_message")
    return s + "\n"


# ------------------------------------------------------------------ objects


def object_sha(kind: str, data: bytes) -> str:
    return hashlib.sha1(f"{kind} {len(data)}\0".encode() + data, usedforsecurity=False).hexdigest()


def tree_bytes(entries: list[tuple[str, str, str]]) -> bytes:
    """A tree object's body from (mode, name, sha) entries, in git's order (a directory sorts as ``name/``)."""
    def key(e):
        return e[1].encode() + (b"/" if e[0] == MODE_DIR else b"")

    out = bytearray()
    for mode, name, sha in sorted(entries, key=key):
        out += f"{mode} {name}\0".encode() + bytes.fromhex(sha)
    return bytes(out)


def parse_tree(data: bytes) -> list[tuple[str, str, str]]:
    out, i = [], 0
    while i < len(data):
        sp = data.index(b" ", i)
        nul = data.index(b"\0", sp)
        mode = data[i:sp].decode()
        name = data[sp + 1 : nul].decode("utf-8", "surrogateescape")
        sha = data[nul + 1 : nul + 21].hex()
        if len(sha) != 40:
            raise GitError("bad_object", "tree")
        out.append((mode, name, sha))
        i = nul + 21
    return out


@dataclass
class Commit:
    sha: str
    tree: str
    parents: list[str]
    author: str
    email: str
    time: int
    message: str

    @property
    def subject(self) -> str:
        return self.message.split("\n", 1)[0].strip()

    @property
    def body(self) -> str:
        return self.message.split("\n", 1)[1].strip() if "\n" in self.message.strip() else ""

    def public(self) -> dict:
        return {"sha": self.sha, "short": self.sha[:7], "subject": self.subject[:200], "body": self.body[:1000],
                "author": self.author[:80], "time": self.time, "parents": list(self.parents)}  # fmt: skip


def parse_commit(sha: str, data: bytes) -> Commit:
    head, _, message = data.decode("utf-8", "replace").partition("\n\n")
    tree, parents, author, email, when = "", [], "", "", 0
    for line in head.split("\n"):
        key, _, value = line.partition(" ")
        if key == "tree":
            tree = value.strip()
        elif key == "parent":
            parents.append(value.strip())
        elif key == "author":
            m = re.match(r"^(.*?) <([^>]*)> (\d+)", value)
            if m:
                author, email, when = m.group(1), m.group(2), int(m.group(3))
    if not _SHA.match(tree):
        raise GitError("bad_object", "commit")
    return Commit(sha, tree, parents, author, email, when, message)


def _ident(name: str, email: str) -> tuple[str, str]:
    name = re.sub(r"[<>\n\r\x00]", "", str(name or "Bird"))[:80].strip() or "Bird"
    email = re.sub(r"[<>\s\x00]", "", str(email or "bird@askbird.io"))[:120] or "bird@askbird.io"
    return name, email


# ------------------------------------------------------------------ the repository


class Repo:
    """A bare git repository in ``path`` (created by ``init``). Not thread-safe across processes for the same
    repository beyond the ref update, which is compare-and-swap through a lock file."""

    def __init__(self, path: str | os.PathLike):
        self.path = Path(path)
        if not (self.path / "HEAD").is_file() or not (self.path / "objects").is_dir():
            raise GitError("not_found")

    # ---- creation

    @classmethod
    def init(cls, path: str | os.PathLike, branch: str = BRANCH) -> Repo:
        p = Path(path)
        branch = clean_branch(branch)
        (p / "objects" / "info").mkdir(parents=True, exist_ok=True)
        (p / "objects" / "pack").mkdir(parents=True, exist_ok=True)
        (p / "refs" / "heads").mkdir(parents=True, exist_ok=True)
        (p / "refs" / "tags").mkdir(parents=True, exist_ok=True)
        (p / "HEAD").write_text(f"ref: refs/heads/{branch}\n")
        (p / "config").write_text("[core]\n\trepositoryformatversion = 0\n\tfilemode = true\n\tbare = true\n")
        (p / "description").write_text("A code project of Bird's canvas.\n")
        return cls(p)

    # ---- objects

    def _opath(self, sha: str) -> Path:
        if not _SHA.match(sha):
            raise GitError("bad_sha")
        return self.path / "objects" / sha[:2] / sha[2:]

    def has(self, sha: str) -> bool:
        return _SHA.match(sha or "") is not None and self._opath(sha).is_file()

    def put(self, kind: str, data: bytes) -> str:
        sha = object_sha(kind, data)
        p = self._opath(sha)
        if not p.is_file():
            p.parent.mkdir(exist_ok=True)
            tmp = p.parent / f".tmp-{secrets.token_hex(6)}"
            tmp.write_bytes(zlib.compress(f"{kind} {len(data)}\0".encode() + data, 1))
            os.replace(tmp, p)
        return sha

    def get(self, sha: str) -> tuple[str, bytes]:
        p = self._opath(sha)
        try:
            raw = zlib.decompress(p.read_bytes())
        except (OSError, zlib.error) as e:
            raise GitError("missing_object", sha[:12]) from e
        head, _, data = raw.partition(b"\0")
        kind, _, size = head.decode().partition(" ")
        if int(size) != len(data):
            raise GitError("bad_object", sha[:12])
        return kind, data

    def commit_of(self, sha: str) -> Commit:
        kind, data = self.get(sha)
        if kind != "commit":
            raise GitError("not_a_commit", sha[:12])
        return parse_commit(sha, data)

    # ---- refs

    def _ref_file(self, name: str) -> Path:
        return self.path / "refs" / "heads" / clean_branch(name)

    def _packed(self) -> dict[str, str]:
        out = {}
        f = self.path / "packed-refs"
        if f.is_file():
            for line in f.read_text().splitlines():
                parts = line.split(" ", 1)
                if len(parts) == 2 and _SHA.match(parts[0]) and parts[1].startswith("refs/heads/"):
                    out[parts[1][len("refs/heads/") :]] = parts[0]
        return out

    def head_branch(self) -> str:
        text = (self.path / "HEAD").read_text().strip()
        if not text.startswith("ref: refs/heads/"):
            raise GitError("detached_head")
        return clean_branch(text[len("ref: refs/heads/") :])

    def ref(self, branch: str | None = None) -> str | None:
        branch = branch or self.head_branch()
        f = self._ref_file(branch)
        if f.is_file():
            sha = f.read_text().strip()
            return sha if _SHA.match(sha) else None
        return self._packed().get(branch)

    def set_ref(self, branch: str, sha: str, old: str | None = "*") -> None:
        """Point ``branch`` at ``sha``; with ``old`` given (None: the branch must not exist), only if it still points
        there (two tabs committing at once: the second gets ``conflict``, never a lost commit)."""
        if not self.has(sha):
            raise GitError("missing_object", sha[:12])
        f = self._ref_file(branch)
        f.parent.mkdir(parents=True, exist_ok=True)
        lock = f.with_name(f.name + ".lock")
        try:
            fd = os.open(lock, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
        except FileExistsError:
            raise GitError("conflict", "locked") from None
        try:
            if old != "*" and self.ref(branch) != old:
                raise GitError("conflict", branch)
            os.write(fd, (sha + "\n").encode())
            os.close(fd)
            fd = -1
            os.replace(lock, f)
        finally:
            if fd >= 0:
                os.close(fd)
            if lock.exists():
                lock.unlink()

    def set_head(self, branch: str) -> None:
        (self.path / "HEAD").write_text(f"ref: refs/heads/{clean_branch(branch)}\n")

    def branches(self) -> list[dict]:
        names = set(self._packed())
        base = self.path / "refs" / "heads"
        for f in base.rglob("*"):
            if f.is_file() and not f.name.endswith(".lock"):
                names.add(f.relative_to(base).as_posix())
        head = self.head_branch()
        out = []
        for n in sorted(names):
            try:
                out.append({"name": n, "head": self.ref(n), "current": n == head})
            except GitError:
                continue
        return out

    def create_branch(self, name: str, at: str | None = None) -> str:
        name = clean_branch(name)
        sha = at or self.ref()
        if not sha:
            raise GitError("empty_repo")
        self.set_ref(name, sha, old=None)
        return name

    def shallow(self) -> set[str]:
        f = self.path / "shallow"
        return {x for x in f.read_text().split() if _SHA.match(x)} if f.is_file() else set()

    # ---- trees

    def write_tree(self, files: dict[str, tuple[str, str]]) -> str:
        """A tree for {path: (mode, blob sha)}, sub-trees written as needed."""
        root: dict = {}
        for path, (mode, sha) in files.items():
            parts = clean_path(path).split("/")
            node = root
            for p in parts[:-1]:
                nxt = node.setdefault(p, {})
                if not isinstance(nxt, dict):
                    raise GitError("bad_path", path[:80])
                node = nxt
            if parts[-1] in node:
                raise GitError("bad_path", path[:80])
            node[parts[-1]] = (mode, sha)

        def write(node: dict) -> str:
            entries = []
            for name, v in node.items():
                if isinstance(v, dict):
                    entries.append((MODE_DIR, name, write(v)))
                else:
                    entries.append((v[0], name, v[1]))
            return self.put("tree", tree_bytes(entries))

        return write(root)

    def read_tree(self, sha: str, *, limit: int = MAX_FILES * 4) -> dict[str, tuple[str, str]]:
        """{path: (mode, sha)} of every file of a tree (submodule links included, as mode 160000)."""
        out: dict[str, tuple[str, str]] = {}
        stack = [("", sha, 0)]
        while stack:
            prefix, tsha, depth = stack.pop()
            if depth > MAX_DEPTH:
                raise GitError("too_deep")
            kind, data = self.get(tsha)
            if kind != "tree":
                raise GitError("bad_object", "tree")
            for mode, name, esha in parse_tree(data):
                path = f"{prefix}{name}"
                if mode == MODE_DIR:
                    stack.append((path + "/", esha, depth + 1))
                else:
                    out[path] = (mode.rjust(6, "0") if mode != MODE_GITLINK else mode, esha)
                    if len(out) > limit:
                        raise GitError("too_many_files")
        return out

    def files_at(self, rev: str | None = None, *, paths: list[str] | None = None) -> dict[str, bytes]:
        """{path: bytes} of the regular files of a version (links and submodules left out)."""
        tree = self.read_tree(self.commit_of(self.resolve(rev)).tree)
        want = set(paths) if paths is not None else None
        out = {}
        for path, (mode, sha) in tree.items():
            if mode not in (MODE_FILE, MODE_EXEC) or (want is not None and path not in want):
                continue
            out[path] = self.get(sha)[1]
        return out

    def resolve(self, rev: str | None) -> str:
        """A commit sha from a branch name, a full sha or a unique prefix of at least 7 characters (None: HEAD)."""
        if rev is None or rev == "HEAD":
            sha = self.ref()
            if not sha:
                raise GitError("empty_repo")
            return sha
        rev = str(rev)
        if _SHA.match(rev):
            if not self.has(rev):
                raise GitError("not_found", rev[:12])
            return rev
        try:
            sha = self.ref(rev)
        except GitError:
            sha = None
        if sha:
            return sha
        if re.fullmatch(r"[0-9a-f]{7,39}", rev):
            d = self.path / "objects" / rev[:2]
            hits = [rev[:2] + f.name for f in d.iterdir() if f.name.startswith(rev[2:])] if d.is_dir() else []
            if len(hits) == 1:
                return hits[0]
        raise GitError("not_found", rev[:40])

    # ---- commits

    def commit(self, files: dict[str, bytes | tuple[str, bytes]], message: str, *, author: tuple[str, str] =
               ("Bird", "bird@askbird.io"), branch: str | None = None, expect: str | None = "*",
               when: int | None = None, allow_empty: bool = False) -> tuple[str, bool]:  # fmt: skip
        """Commit the whole set of files (paths → bytes, or (mode, bytes)) as the new version of ``branch`` (HEAD's
        by default). Returns (sha, created): an unchanged tree makes no commit (created False, the head's sha)."""
        branch = branch or self.head_branch()
        check_files(files)
        entries = {}
        for path, v in files.items():
            mode, data = v if isinstance(v, tuple) else (MODE_FILE, v)
            if mode not in (MODE_FILE, MODE_EXEC, MODE_LINK):
                raise GitError("bad_mode", path[:80])
            entries[clean_path(path)] = (mode, self.put("blob", data))
        tree = self.write_tree(entries) if entries else self.put("tree", b"")
        parent = self.ref(branch)
        if expect != "*" and parent != expect:
            raise GitError("conflict", branch)
        if parent and not allow_empty and self.commit_of(parent).tree == tree:
            return parent, False
        return self._commit_tree(tree, [parent] if parent else [], message, author, branch, parent, when), True

    def _commit_tree(self, tree, parents, message, author, branch, old, when=None) -> str:
        name, email = _ident(*author)
        ts = int(when if when is not None else time.time())
        head = f"tree {tree}\n" + "".join(f"parent {p}\n" for p in parents)
        head += f"author {name} <{email}> {ts} +0000\ncommitter {name} <{email}> {ts} +0000\n"
        sha = self.put("commit", (head + "\n" + clean_message(message)).encode())
        self.set_ref(branch, sha, old=old)
        return sha

    def restore(self, rev: str, message: str, *, author=("Bird", "bird@askbird.io"), branch: str | None = None) -> str:
        """A new commit on ``branch`` whose files are those of ``rev``: the history keeps every version."""
        branch = branch or self.head_branch()
        target = self.commit_of(self.resolve(rev))
        parent = self.ref(branch)
        if parent and self.commit_of(parent).tree == target.tree:
            return parent
        return self._commit_tree(target.tree, [parent] if parent else [], message, author, branch, parent)

    def log(self, rev: str | None = None, limit: int = 50) -> list[Commit]:
        """The history from ``rev`` (first parent), newest first. A shallow clone stops where its history stops."""
        out = []
        sha = self.resolve(rev) if (rev or self.ref()) else None
        shallow = self.shallow()
        while sha and len(out) < min(limit, MAX_LOG):
            if not self.has(sha):
                break
            c = self.commit_of(sha)
            out.append(c)
            sha = c.parents[0] if c.parents and sha not in shallow else None
        return out

    # ---- changes

    def changes(self, a: str | None, b: str) -> list[dict]:
        """Per file between two versions (``a`` None: the first version): {path, status: added | changed | removed,
        plus, minus, binary}."""
        old = self.read_tree(self.commit_of(self.resolve(a)).tree) if a else {}
        new = self.read_tree(self.commit_of(self.resolve(b)).tree)
        out = []
        for path in sorted(set(old) | set(new)):
            o, n = old.get(path), new.get(path)
            if o == n:
                continue
            status = "added" if o is None else "removed" if n is None else "changed"
            od = self._blob_or_empty(o)
            nd = self._blob_or_empty(n)
            binary = is_binary(od) or is_binary(nd)
            plus = minus = 0
            if not binary:
                sm = difflib.SequenceMatcher(None, od.decode("utf-8", "replace").splitlines(),
                                             nd.decode("utf-8", "replace").splitlines(), autojunk=False)  # fmt: skip
                for tag, i1, i2, j1, j2 in sm.get_opcodes():
                    if tag in ("replace", "delete"):
                        minus += i2 - i1
                    if tag in ("replace", "insert"):
                        plus += j2 - j1
            out.append({"path": path, "status": status, "plus": plus, "minus": minus, "binary": binary,
                        **({"mode": n[0]} if n and o and n[0] != o[0] else {})})  # fmt: skip
        return out

    def _blob_or_empty(self, entry) -> bytes:
        if entry is None or entry[0] not in (MODE_FILE, MODE_EXEC, MODE_LINK):
            return b""
        return self.get(entry[1])[1]

    def patch(self, a: str | None, b: str, path: str | None = None, limit: int = MAX_DIFF_CHARS) -> tuple[str, bool]:
        """A unified diff (git's ``a/`` ``b/`` headers) between two versions, cut at ``limit`` characters:
        (text, cut)."""
        old = self.read_tree(self.commit_of(self.resolve(a)).tree) if a else {}
        new = self.read_tree(self.commit_of(self.resolve(b)).tree)
        parts, size, cut = [], 0, False
        for p in sorted(set(old) | set(new)):
            if path and p != path:
                continue
            o, n = old.get(p), new.get(p)
            if o == n:
                continue
            od, nd = self._blob_or_empty(o), self._blob_or_empty(n)
            head = f"diff --git a/{p} b/{p}\n"
            if is_binary(od) or is_binary(nd):
                chunk = head + f"Binary files {'/dev/null' if o is None else 'a/' + p} and " \
                               f"{'/dev/null' if n is None else 'b/' + p} differ\n"  # fmt: skip
            else:
                lines = difflib.unified_diff(
                    od.decode("utf-8", "replace").splitlines(keepends=True),
                    nd.decode("utf-8", "replace").splitlines(keepends=True),
                    "/dev/null" if o is None else f"a/{p}", "/dev/null" if n is None else f"b/{p}", n=3)  # fmt: skip
                chunk = head + "".join(x if x.endswith("\n") else x + "\n\\ No newline at end of file\n"
                                       for x in lines)  # fmt: skip
            if size + len(chunk) > limit:
                parts.append(chunk[: max(0, limit - size)])
                cut = True
                break
            parts.append(chunk)
            size += len(chunk)
        return "".join(parts), cut

    # ---- export

    def zip(self, rev: str | None = None, root: str = "") -> tuple[bytes, list[str]]:
        """A .zip of a version (executable bits kept) and the paths left out (links, submodules)."""
        tree = self.read_tree(self.commit_of(self.resolve(rev)).tree)
        buf, skipped = io.BytesIO(), []
        prefix = (re.sub(r"[^A-Za-z0-9._-]+", "-", root).strip("-.")[:60] + "/") if root else ""
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for path in sorted(tree):
                mode, sha = tree[path]
                if mode not in (MODE_FILE, MODE_EXEC):
                    skipped.append(path)
                    continue
                info = zipfile.ZipInfo(prefix + path, date_time=(2026, 1, 1, 0, 0, 0))
                info.external_attr = ((0o100755 if mode == MODE_EXEC else 0o100644) & 0xFFFF) << 16
                info.compress_type = zipfile.ZIP_DEFLATED
                z.writestr(info, self.get(sha)[1])
        return buf.getvalue(), skipped

    def reachable(self) -> list[str]:
        """Every object reachable from the branches (commits, trees, blobs), each once."""
        seen: set[str] = set()
        order: list[str] = []
        shallow = self.shallow()
        todo = [b["head"] for b in self.branches() if b["head"]]
        while todo:
            sha = todo.pop()
            if sha in seen or not self.has(sha):
                continue
            seen.add(sha)
            order.append(sha)
            kind, data = self.get(sha)
            if kind == "commit":
                c = parse_commit(sha, data)
                todo.append(c.tree)
                if sha not in shallow:
                    todo.extend(c.parents)
            elif kind == "tree":
                todo.extend(s for m, _, s in parse_tree(data) if m != MODE_GITLINK)
            if len(order) > MAX_OBJECTS:
                raise GitError("too_many_objects")
        return order

    def bundle(self) -> bytes:
        """A git bundle (v2) of every branch: ``git clone project.bundle`` gives the whole history back."""
        heads = [b for b in self.branches() if b["head"]]
        if not heads:
            raise GitError("empty_repo")
        if self.shallow():
            # git needs the prerequisites of a shallow history: v2 has no way to say « shallow »; we list the
            # cut-off commits' missing parents as prerequisites, which is what git itself writes
            pre = []
            for s in sorted(self.shallow()):
                if self.has(s):
                    pre += [f"-{p}\n" for p in self.commit_of(s).parents]
        else:
            pre = []
        head = "# v2 git bundle\n" + "".join(pre)
        cur = self.head_branch()
        cur_sha = self.ref(cur)
        if cur_sha:
            head += f"{cur_sha} HEAD\n"
        head += "".join(f"{b['head']} refs/heads/{b['name']}\n" for b in heads) + "\n"
        return head.encode() + write_pack(self, self.reachable())


def is_binary(data: bytes) -> bool:
    return b"\0" in data[:8000]


def check_files(files: dict) -> None:
    if len(files) > MAX_FILES:
        raise GitError("too_many_files", str(len(files)))
    total = 0
    for path, v in files.items():
        clean_path(path)
        data = v[1] if isinstance(v, tuple) else v
        if not isinstance(data, bytes | bytearray):
            raise GitError("bad_file", str(path)[:80])
        if len(data) > MAX_FILE_BYTES:
            raise GitError("file_too_large", str(path)[:80])
        total += len(data)
        if total > MAX_TOTAL_BYTES:
            raise GitError("too_large")


# ------------------------------------------------------------------ packs (bundle out, clone and bundle in)

_TYPES = {1: "commit", 2: "tree", 3: "blob", 4: "tag"}
_CODES = {v: k for k, v in _TYPES.items()}


def write_pack(repo: Repo, shas: list[str]) -> bytes:
    """A pack (version 2) holding ``shas`` whole (no delta): simple, and what git reads from any writer."""
    out = bytearray(b"PACK" + (2).to_bytes(4, "big") + len(shas).to_bytes(4, "big"))
    for sha in shas:
        kind, data = repo.get(sha)
        size = len(data)
        byte = (_CODES[kind] << 4) | (size & 0x0F)
        size >>= 4
        head = bytearray()
        while size:
            head.append(byte | 0x80)
            byte = size & 0x7F
            size >>= 7
        head.append(byte)
        out += head + zlib.compress(data, 6)
    out += hashlib.sha1(out, usedforsecurity=False).digest()
    return bytes(out)


def _apply_delta(base: bytes, delta: bytes) -> bytes:
    def varint(i):
        n = shift = 0
        while True:
            b = delta[i]
            i += 1
            n |= (b & 0x7F) << shift
            shift += 7
            if not b & 0x80:
                return n, i

    src, i = varint(0)
    dst, i = varint(i)
    if src != len(base):
        raise GitError("bad_pack", "delta base size")
    if dst > MAX_FILE_BYTES * 8:
        raise GitError("bad_pack", "delta too large")
    out = bytearray()
    while i < len(delta):
        op = delta[i]
        i += 1
        if op & 0x80:
            off = size = 0
            for k in range(4):
                if op & (1 << k):
                    off |= delta[i] << (8 * k)
                    i += 1
            for k in range(3):
                if op & (1 << (4 + k)):
                    size |= delta[i] << (8 * k)
                    i += 1
            size = size or 0x10000
            if off + size > len(base):
                raise GitError("bad_pack", "delta copy")
            out += base[off : off + size]
        elif op:
            out += delta[i : i + op]
            i += op
        else:
            raise GitError("bad_pack", "delta opcode")
        if len(out) > dst:
            raise GitError("bad_pack", "delta size")
    if len(out) != dst:
        raise GitError("bad_pack", "delta size")
    return bytes(out)


def read_pack(data: bytes, store, *, max_objects: int = MAX_OBJECTS, max_inflated: int = MAX_INFLATED) -> int:
    """Read a pack (``git pack-objects`` / ``upload-pack`` output, deltas included) into ``store`` (a Repo, or
    anything with ``put`` / ``get`` / ``has``). Returns the number of objects. A thin pack (a delta on an object we
    do not have) is refused."""
    if len(data) < 32 or data[:4] != b"PACK" or int.from_bytes(data[4:8], "big") not in (2, 3):
        raise GitError("bad_pack", "header")
    if hashlib.sha1(data[:-20], usedforsecurity=False).digest() != data[-20:]:
        raise GitError("bad_pack", "checksum")
    count = int.from_bytes(data[8:12], "big")
    if count > max_objects:
        raise GitError("too_many_objects", str(count))
    pos, end = 12, len(data) - 20
    mv = memoryview(data)
    by_offset: dict[int, tuple[str, bytes]] = {}
    pending: list[tuple[int, str, object, bytes]] = []  # (offset, how, base, delta)
    inflated = 0
    for _ in range(count):
        start = pos
        if pos >= end:
            raise GitError("bad_pack", "truncated")
        b = data[pos]
        pos += 1
        kind, size, shift = (b >> 4) & 7, b & 0x0F, 4
        while b & 0x80:
            b = data[pos]
            pos += 1
            size |= (b & 0x7F) << shift
            shift += 7
        base: object = None
        if kind == 6:  # OFS_DELTA: a negative offset to an earlier object
            b = data[pos]
            pos += 1
            off = b & 0x7F
            while b & 0x80:
                b = data[pos]
                pos += 1
                off = ((off + 1) << 7) | (b & 0x7F)
            base = start - off
        elif kind == 7:  # REF_DELTA: the base's sha
            base = data[pos : pos + 20].hex()
            pos += 20
        elif kind not in _TYPES:
            raise GitError("bad_pack", f"type {kind}")
        if size > MAX_FILE_BYTES * 8:
            raise GitError("bad_pack", "object too large")
        # inflate in 64 kB slices, never more than the size the header announced (a bomb stops at size + 1)
        d = zlib.decompressobj()
        out = bytearray()
        p = pos
        try:
            while not d.eof:
                if p >= end:
                    raise GitError("bad_pack", "truncated")
                chunk = mv[p : min(end, p + 65536)]
                p += len(chunk)
                out += d.decompress(chunk, size + 1 - len(out))
                if d.unconsumed_tail or len(out) > size:
                    raise GitError("bad_pack", "object size")
        except zlib.error as e:
            raise GitError("bad_pack", "zlib") from e
        if len(out) != size:
            raise GitError("bad_pack", "object size")
        body = bytes(out)
        pos = p - len(d.unused_data)
        inflated += size
        if inflated > max_inflated:
            raise GitError("too_large", "pack")
        if kind in _TYPES:
            by_offset[start] = (_TYPES[kind], body)
            store.put(_TYPES[kind], body)
        else:
            pending.append((start, "ofs" if kind == 6 else "ref", base, body))
    if pos != end:
        raise GitError("bad_pack", "trailing data")
    # deltas: resolved in passes (a delta's base may itself be a delta that comes later in a REF_DELTA chain)
    sha_cache: dict[str, tuple[str, bytes]] = {}
    for _ in range(64):
        if not pending:
            break
        left = []
        for start, how, base, delta in pending:
            got = None
            if how == "ofs":
                got = by_offset.get(base)  # type: ignore[arg-type]
            else:
                got = sha_cache.get(base)  # type: ignore[arg-type]
                if got is None and store.has(base):
                    got = store.get(base)
            if got is None:
                left.append((start, how, base, delta))
                continue
            data_out = _apply_delta(got[1], delta)
            inflated += len(data_out)
            if inflated > max_inflated:
                raise GitError("too_large", "pack")
            by_offset[start] = (got[0], data_out)
            sha = store.put(got[0], data_out)
            sha_cache[sha] = (got[0], data_out)
        if len(left) == len(pending):
            raise GitError("thin_pack")
        pending = left
    if pending:
        raise GitError("bad_pack", "delta chain")
    return count


def read_bundle(data: bytes) -> tuple[dict[str, str], str | None, bytes, list[str]]:
    """({branch: sha}, HEAD's sha or None, pack, prerequisites) of a git bundle (v2 or v3). Prerequisites
    (``-<sha>``: commits the bundle does not hold, e.g. the cut of a shallow history) are returned: the importer
    marks the commits that need them as shallow (``mark_shallow``)."""
    if not (data.startswith(b"# v2 git bundle\n") or data.startswith(b"# v3 git bundle\n")):
        raise GitError("bad_bundle", "header")
    nl = data.find(b"\n\n")
    if nl < 0 or nl > 200_000:
        raise GitError("bad_bundle", "refs")
    lines = data[:nl].decode("utf-8", "replace").split("\n")[1:]
    refs, head, pre = {}, None, []
    for line in lines:
        if line.startswith("@"):  # v3 capabilities: object-format=sha1 only
            if line.startswith("@object-format=") and line != "@object-format=sha1":
                raise GitError("bad_bundle", "sha256")
            continue
        if line.startswith("-"):
            if _SHA.match(line[1:41]):
                pre.append(line[1:41])
            continue
        sha, _, name = line.partition(" ")
        if not _SHA.match(sha):
            raise GitError("bad_bundle", "ref")
        name = name.split(" ")[0]
        if name == "HEAD":
            head = sha
        elif name.startswith("refs/heads/"):
            try:
                refs[clean_branch(name[len("refs/heads/") :])] = sha
            except GitError:
                continue
    if not refs:
        raise GitError("bad_bundle", "no branch")
    return refs, head, data[nl + 2 :], pre


def mark_shallow(repo: Repo) -> list[str]:
    """Record as shallow (git's ``shallow`` file) every reachable commit whose parent is not in the repository: a
    history that starts at an import, read and exported like git's own shallow clones."""
    cut, seen = set(repo.shallow()), set()
    todo = [b["head"] for b in repo.branches() if b["head"]]
    while todo:
        sha = todo.pop()
        if sha in seen or not repo.has(sha) or len(seen) > MAX_OBJECTS:
            continue
        seen.add(sha)
        c = repo.commit_of(sha)
        if any(not repo.has(p) for p in c.parents):
            cut.add(sha)
        else:
            todo.extend(c.parents)
    if cut:
        (repo.path / "shallow").write_text("".join(f"{s}\n" for s in sorted(cut)))
    return sorted(cut)


def mode_of_zip(info: zipfile.ZipInfo) -> str:
    unix = info.external_attr >> 16
    if stat.S_ISLNK(unix):
        return MODE_LINK
    return MODE_EXEC if unix & 0o111 else MODE_FILE
