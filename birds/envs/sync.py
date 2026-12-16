"""A project's files between Bird's git (the truth) and its working copy on a machine (env-DECISION § 3.5,
docs/audit/2026-12-11/qwencode-atelier-PLAN.md § 3, docs/ATELIER.md « Synchronisation »).

The repository on Bird's server holds the project; a machine (« Atelier », or the shared « Calcul ») holds a working
copy in its session folder, ``project/``, plus what only lives there (``node_modules``, ``.venv``, builds, caches).
A machine is a cache: Railway destroys it after its idle time, and the next one starts from the repository.

    server -> machine  before a command: ``plan_push`` sends only the paths that changed since the machine's copy
                       (a full copy the first time, or when the machine is new or its copy is not the expected one:
                       the machine says so with exit code 97 and the server sends everything once)
    machine -> server  after a command: the machine lists what the command created, changed or deleted in
                       ``project/`` (ignored folders aside), the server ``accept``s it as ONE commit
                       « Commande : `…` »; nothing when nothing changed

Conflicts (plan § 3.3): the version already in git wins (the model's edit, the person's commit: it was shown); a
machine version that lost is committed on a side branch ``bird/machine/<n>`` and the result says so. A file the
machine never received is never deleted by a push; a deletion on the machine is taken only for a file git had.

What never goes to git: ignored folders (``node_modules``, ``.venv``, ``dist``…), links, files over
``gitrepo.MAX_FILE_BYTES``; they are listed « on the machine only ».

The machine's half is ``MACHINE``: a Python program (standard library) sent inline with each command, run by the
session's own python3 inside the runner's jail. It trusts nothing it reads from the session folder but its own
manifest; the server trusts nothing the machine sends: every path is checked again, every blob re-hashed.
"""

from __future__ import annotations

import fnmatch
import io
import json
import secrets
import shlex
import zipfile
from dataclasses import dataclass, field

from birds.canvas import gitrepo
from birds.canvas.coderepair import incomplete_html

PUSH_NAME = "bird_sync.zip"  # plain names: the runner's /v1/files and /v1/file take nothing else
HARVEST_JSON = "bird_harvest.json"
HARVEST_ZIP = "bird_harvest.zip"
STALE_CODE, STALE_MARK = 97, "BIRD-SYNC-STALE"
FAILED_CODE, FAILED_MARK = 96, "BIRD-SYNC-FAILED"
CLEAN_MARK = "BIRD-SYNC-CLEAN"
PROJECT = "project"
MAX_FILE = gitrepo.MAX_FILE_BYTES
MAX_HARVEST = 20_000_000  # bytes of one harvest (the runner gives back 20 MB per file)
MAX_PUSH = 18 * 1024 * 1024  # bytes of one push archive (the runner takes 20 MB per file)
# folders a command fills that git never gets (the same list on both sides; plus the project's .gitignore)
IGNORED_DIRS = ("node_modules", ".venv", "venv", "env", "__pycache__", ".cache", ".npm", ".pnpm-store", ".git",
                ".bird", "dist", "build", "out", ".next", ".nuxt", ".svelte-kit", ".vite", ".turbo", ".parcel-cache",
                ".pytest_cache", ".mypy_cache", ".ruff_cache", ".ipynb_checkpoints", "coverage", ".tox",
                "site-packages", ".gradle", "target")  # fmt: skip
IGNORED_SUFFIXES = (".log", ".pyc", ".pyo", ".swp", ".tmp")
OUTPUT_DIRS = ("dist", "build", "out")  # a build's output: not in git, read back as a preview when asked

# The machine's half. Modes: « push » (apply bird_sync.zip), « harvest » (list and pack what changed). Exit 97: the
# copy is not the one the server expects (the server then sends everything); 96: anything else went wrong.
MACHINE = r'''
import hashlib, json, os, random, shutil, stat, sys, zipfile, fnmatch
R = os.getcwd(); P = os.path.join(R, "project"); B = os.path.join(R, ".bird")
IGN = set(IGNORED); SUF = tuple(SUFFIXES); MAXF = MAX_FILE; MAXH = MAX_HARVEST
def blob(b):
    return hashlib.sha1(b"blob %d\0" % len(b) + b).hexdigest()
def jload(p, d):
    try:
        with open(p) as f:
            return json.load(f)
    except (OSError, ValueError):
        return d
def jsave(p, v):
    with open(p + ".new", "w") as f:
        json.dump(v, f)
    os.replace(p + ".new", p)
def fail(code, mark, why):
    sys.stderr.write(mark + " " + str(why)[:200] + "\n"); sys.exit(code)
def inside(rel, make=True):
    parts = rel.split("/")
    if not rel or rel.startswith("/") or any(x in ("", ".", "..", ".git") for x in parts):
        raise ValueError("bad path " + rel[:80])
    cur = P
    for x in parts[:-1]:
        cur = os.path.join(cur, x)
        if os.path.islink(cur) or (os.path.exists(cur) and not os.path.isdir(cur)):
            if not make:
                return None
            os.unlink(cur)
        if not os.path.isdir(cur):
            if not make:
                return None
            os.mkdir(cur)
    return os.path.join(cur, parts[-1])
def on_disk(path):
    try:
        st = os.lstat(path)
    except OSError:
        return None
    if stat.S_ISLNK(st.st_mode):
        return "link"
    if not stat.S_ISREG(st.st_mode):
        return "other"
    with open(path, "rb") as f:
        return blob(f.read())
def keep_conflict(rel, path):
    dst = os.path.join(B, "conflicts", rel)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.copyfile(path, dst)
def ignored(rel, pats):
    parts = rel.split("/")
    if any(p in IGN for p in parts[:-1]) or rel.endswith(SUF):
        return True
    for pat in pats:
        if pat.endswith("/"):
            if any(fnmatch.fnmatch(p, pat[:-1]) for p in parts[:-1]):
                return True
        elif "/" in pat.strip("/"):
            if fnmatch.fnmatch(rel, pat.strip("/")):
                return True
        elif any(fnmatch.fnmatch(p, pat) for p in parts):
            return True
    return False
def patterns():
    try:
        with open(os.path.join(P, ".gitignore")) as f:
            return [ln.strip() for ln in f if ln.strip() and not ln.startswith(("#", "!"))][:200]
    except OSError:
        return []
def push():
    z = zipfile.ZipFile(os.path.join(R, "bird_sync.zip"))
    meta = json.loads(z.read("delta.json"))
    os.makedirs(B, exist_ok=True); os.makedirs(P, exist_ok=True)
    try:
        with open(os.path.join(B, "head")) as f:
            head = f.read().strip()
    except OSError:
        head = ""
    man = jload(os.path.join(B, "manifest.json"), {})
    if not meta.get("full"):
        if head != meta.get("expect"):
            fail(97, "BIRD-SYNC-STALE", "copy " + (head or "none"))
        if meta.get("ack"):
            pend = jload(os.path.join(B, "pending", meta["ack"] + ".json"), None)
            if pend is None:
                fail(97, "BIRD-SYNC-STALE", "pending " + meta["ack"])
            man = pend
            shutil.rmtree(os.path.join(B, "conflicts"), ignore_errors=True)
    files = meta.get("files") or {}
    gone = list(meta.get("removed") or [])
    if meta.get("full"):
        gone += [p for p in man if p not in files]
    wrote = same = 0
    for rel, (mode, sha) in files.items():
        path = inside(rel)
        cur = on_disk(path)
        if cur == sha:
            same += 1
        else:
            if cur not in (None, "link", "other") and rel in man and cur != man[rel]:
                keep_conflict(rel, path)
            if cur == "other":
                shutil.rmtree(path, ignore_errors=True)
            elif cur is not None:
                os.unlink(path)
            with open(path, "wb") as f:
                f.write(z.read("f/" + rel))
            wrote += 1
        os.chmod(path, 0o755 if mode == "100755" else 0o644)
        man[rel] = sha
    for rel in gone:
        try:
            path = inside(rel, False)
        except ValueError:
            continue
        if path is None:
            man.pop(rel, None)
            continue
        cur = on_disk(path)
        if cur not in (None, "link", "other") and cur != man.get(rel):
            keep_conflict(rel, path)
        if cur not in (None, "other"):
            os.unlink(path)
        man.pop(rel, None)
    jsave(os.path.join(B, "manifest.json"), man)
    with open(os.path.join(B, "head"), "w") as f:
        f.write(meta["mark"])
    shutil.rmtree(os.path.join(B, "pending"), ignore_errors=True)
    z.close(); os.unlink(os.path.join(R, "bird_sync.zip"))
def harvest():
    for n in ("bird_harvest.json", "bird_harvest.zip"):
        try:
            os.unlink(os.path.join(R, n))
        except OSError:
            pass
    if not os.path.isdir(P) or not os.path.isdir(B):
        fail(96, "BIRD-SYNC-FAILED", "missing project copy")
    man = jload(os.path.join(B, "manifest.json"), None)
    if man is None:
        fail(96, "BIRD-SYNC-FAILED", "missing project manifest")
    cache = jload(os.path.join(B, "stat.json"), {})
    pats = patterns()
    found, skipped, seen = {}, [], 0
    def scan_error(exc):
        raise exc  # a folder we could not read is not a deletion
    for base, dirs, names in os.walk(P, onerror=scan_error):
        rel_base = os.path.relpath(base, P)
        rel_base = "" if rel_base == "." else rel_base.replace(os.sep, "/") + "/"
        dirs[:] = sorted(d for d in dirs if d not in IGN and not os.path.islink(os.path.join(base, d))
                         and rel_base.count("/") < 15 and not ignored(rel_base + d + "/x", pats))
        for n in sorted(names):
            rel = rel_base + n
            if ignored(rel, pats):
                continue
            seen += 1
            if seen > 5000:
                # Never turn a truncated scan into deletions of the unvisited files.
                fail(96, "BIRD-SYNC-FAILED", "project scan limit exceeded")
            path = os.path.join(base, n)
            st = os.lstat(path)
            if stat.S_ISLNK(st.st_mode):
                skipped.append({"path": rel, "why": "link"}); continue
            if not stat.S_ISREG(st.st_mode):
                continue
            if st.st_size > MAXF:
                skipped.append({"path": rel, "bytes": st.st_size, "why": "large"}); continue
            c = cache.get(rel)
            if c and c[0] == st.st_size and c[1] == st.st_mtime_ns:
                sha = c[2]
            else:
                with open(path, "rb") as f:
                    sha = blob(f.read())
                cache[rel] = [st.st_size, st.st_mtime_ns, sha]
            found[rel] = (sha, "100755" if st.st_mode & 0o100 else "100644", st.st_size)
    cache = {k: v for k, v in cache.items() if k in found}
    jsave(os.path.join(B, "stat.json"), cache)
    held = {s["path"] for s in skipped}
    changed = [r for r in sorted(found) if man.get(r) != found[r][0]]
    removed = [r for r in sorted(man) if r not in found and r not in held and not ignored(r, pats)]
    conf_root = os.path.join(B, "conflicts")
    conflicts = []
    for base, _, names in os.walk(conf_root):
        for n in names:
            conflicts.append(os.path.relpath(os.path.join(base, n), conf_root).replace(os.sep, "/"))
    if not changed and not removed and not conflicts and not skipped:
        print("BIRD-SYNC-CLEAN")
        return
    total, rows = 0, []
    hid = "%08x" % random.getrandbits(32)
    # strict_timestamps off: a file dated before 1980 (a starter copied with its dates, an unpacked archive) is
    # stored as of 1980 instead of failing the whole harvest (seen live 12/12/2026: « bird-new » files of 1970)
    with zipfile.ZipFile(os.path.join(R, "bird_harvest.zip.new"), "w", zipfile.ZIP_DEFLATED,
                         strict_timestamps=False) as z:
        for rel in changed:
            sha, mode, size = found[rel]
            if total + size > MAXH:
                skipped.append({"path": rel, "bytes": size, "why": "total"}); continue
            z.write(os.path.join(P, rel), "f/" + rel)
            total += size
            rows.append({"path": rel, "sha": sha, "mode": mode, "bytes": size})
        for rel in conflicts[:50]:
            z.write(os.path.join(conf_root, rel), "c/" + rel)
    os.replace(os.path.join(R, "bird_harvest.zip.new"), os.path.join(R, "bird_harvest.zip"))
    pend = dict(man)
    for r in rows:
        pend[r["path"]] = r["sha"]
    for rel in removed:
        pend.pop(rel, None)
    os.makedirs(os.path.join(B, "pending"), exist_ok=True)
    jsave(os.path.join(B, "pending", hid + ".json"), pend)
    try:
        with open(os.path.join(B, "head")) as f:
            mark = f.read().strip()
    except OSError:
        mark = ""
    jsave(os.path.join(R, "bird_harvest.json"), {"v": 1, "id": hid, "mark": mark, "changed": rows,
                                                  "removed": removed, "skipped": skipped[:100],
                                                  "conflicts": conflicts[:50]})
try:
    {"push": push, "harvest": harvest}[sys.argv[1]]()
except SystemExit:
    raise
except Exception as e:
    fail(96, "BIRD-SYNC-FAILED", type(e).__name__ + ": " + str(e))
'''
MACHINE = (MACHINE.replace("IGNORED", repr(list(IGNORED_DIRS))).replace("SUFFIXES", repr(list(IGNORED_SUFFIXES)))
           .replace("MAX_FILE", str(MAX_FILE)).replace("MAX_HARVEST", str(MAX_HARVEST)))  # fmt: skip
SHELL_FN = "bird_sync() { python3 -I -c " + shlex.quote(MACHINE) + ' "$@"; }'


# ------------------------------------------------------------------ the server's half


def ignored(rel: str, patterns: list[str] | tuple = ()) -> bool:
    """Same rule as the machine's: an ignored folder anywhere above, an ignored suffix, a .gitignore pattern."""
    parts = rel.split("/")
    if any(p in IGNORED_DIRS for p in parts[:-1]) or rel.endswith(IGNORED_SUFFIXES):
        return True
    for pat in patterns:
        if pat.endswith("/"):
            if any(fnmatch.fnmatch(p, pat[:-1]) for p in parts[:-1]):
                return True
        elif "/" in pat.strip("/"):
            if fnmatch.fnmatch(rel, pat.strip("/")):
                return True
        elif any(fnmatch.fnmatch(p, pat) for p in parts):
            return True
    return False


def gitignore(files: dict) -> list[str]:
    raw = files.get(".gitignore")
    data = raw[1] if isinstance(raw, tuple) else raw
    if not isinstance(data, bytes | bytearray):
        return []
    lines = data.decode("utf-8", "replace").splitlines()
    return [ln.strip() for ln in lines if ln.strip() and not ln.startswith(("#", "!"))][:200]


def new_state(machine: str = "") -> dict:
    """What the server remembers of one machine's copy (a dict: it lives in the turn's JSON state).
    machine: who holds the copy (its address); mark: the copy's own label (.bird/head); commit: the version it
    equals; pending: a harvest the server committed, to acknowledge with the next push; resend: paths whose version
    in git differs from the machine's although its commit says otherwise (git won a conflict, or changed meanwhile)."""
    return {"machine": machine, "mark": "", "commit": "", "pending": "", "resend": []}


@dataclass
class Push:
    data: bytes  # the archive to put as PUSH_NAME
    mark: str  # the copy's label once applied
    head: str  # the version it brings
    full: bool
    files: int
    removed: int
    bytes: int


def _tree(repo: gitrepo.Repo, rev: str | None) -> dict[str, tuple[str, str]]:
    if not rev:
        return {}
    return {p: v for p, v in repo.read_tree(repo.commit_of(rev).tree).items()
            if v[0] in (gitrepo.MODE_FILE, gitrepo.MODE_EXEC)}  # fmt: skip


def plan_push(repo: gitrepo.Repo, state: dict | None, head: str | None, machine: str) -> Push | None:
    """What to send before a command so that the machine's copy equals ``head``; None: it already does (the command
    still checks the copy's label). Links and submodules are never sent (a session's folder takes plain files)."""
    st = state or {}
    full = not st or st.get("machine") != machine or not st.get("mark")
    resend = set(st.get("resend") or [])
    if not full and st.get("commit") == (head or "") and not st.get("pending") and not resend:
        return None
    target = _tree(repo, head)
    if full:
        files, removed = target, []
    else:
        before = _tree(repo, st.get("commit") or None)
        files = {p: v for p, v in target.items() if before.get(p) != v or p in resend}
        removed = sorted(p for p in set(before) | resend if p not in target)
    mark = (head or "empty")[:12] + "-" + secrets.token_hex(4)
    meta = {"v": 1, "full": full, "expect": None if full else st.get("mark"), "ack": None if full else st.get("pending") or None,
            "mark": mark, "files": {p: [m, s] for p, (m, s) in sorted(files.items())}, "removed": removed}  # fmt: skip
    buf, size = io.BytesIO(), 0
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("delta.json", json.dumps(meta))
        for p, (_m, sha) in sorted(files.items()):
            data = repo.get(sha)[1]
            size += len(data)
            z.writestr("f/" + p, data)
    out = buf.getvalue()
    if len(out) > MAX_PUSH:
        raise gitrepo.GitError("too_large", f"the project is too large to send to the machine ({len(out) >> 20} MB)")
    return Push(out, mark, head or "", full, len(files), len(removed), size)


def check_line(mark: str) -> str:
    return (f'[ "$(cat .bird/head 2>/dev/null)" = {shlex.quote(mark)} ] || '
            f"{{ echo {STALE_MARK} >&2; exit {STALE_CODE}; }}")


def shell(command: str, *, push: Push | None, mark: str, directory: str = "", harvest: bool = True,
          background: bool = False) -> str:
    """The code a runner session runs: the copy brought to the expected version (or checked), then ``command`` in
    ``project/<directory>`` (a subshell: an ``exit`` or a ``cd`` of the command ends there), then the harvest
    (never for a background task: the next command's harvest, or an explicit one, takes what it wrote)."""
    where = PROJECT + ("/" + gitrepo.clean_path(directory) if directory else "")
    head = [SHELL_FN, "bird_sync push || exit $?" if push is not None else check_line(mark),
            f"mkdir -p {shlex.quote(where)}"]
    if background:
        return "\n".join([*head, f"cd {shlex.quote(where)} && {command}\n"])
    body = f"( cd {shlex.quote(where)} && {command}\n)\n__bird_rc=$?"
    # the harvest's failure line stays on stderr (``harvest_failed``); the exit code stays the command's
    tail = ["bird_sync harvest >/dev/null", "exit $__bird_rc"] if harvest else ["exit $__bird_rc"]
    return "\n".join([*head, body, *tail])


def harvest_only(mark: str = "") -> str:
    """A command that only takes what the session's commands left (after a timeout, a background task's end)."""
    return "\n".join([SHELL_FN, check_line(mark) if mark else "", "bird_sync harvest"])


def stale(result: dict) -> bool:
    """Did the command stop before running because the copy was not the expected one?"""
    return result.get("exit_code") == STALE_CODE and STALE_MARK in str(result.get("stderr") or "")


def failed(result: dict) -> str:
    """The sync's own failure, said by the machine (empty when it did not fail)."""
    if result.get("exit_code") != FAILED_CODE:
        return ""
    for line in str(result.get("stderr") or "").splitlines():
        if line.startswith(FAILED_MARK):
            return line[len(FAILED_MARK):].strip()[:200]
    return ""


def harvest_failed(result: dict) -> str:
    """The harvest's own failure AFTER the command ran (empty when it did not fail): what the command wrote stays on
    the machine, the next harvest tries again; the command's exit code is still its own."""
    if result.get("exit_code") == FAILED_CODE:
        return ""
    for line in reversed(str(result.get("stderr") or "").splitlines()):
        if line.startswith(FAILED_MARK):
            return line[len(FAILED_MARK):].strip()[:200]
    return ""


def clean_output(text: str) -> str:
    """A command's output without the sync's own lines (the model reads the command's, never the harness's)."""
    if STALE_MARK not in text and FAILED_MARK not in text:
        return text
    return "\n".join(ln for ln in text.split("\n") if not ln.startswith((STALE_MARK, FAILED_MARK)))


def harvested(result: dict) -> bool:
    """Does the runner's answer list a fresh harvest (its file listing)?"""
    return any(isinstance(f, dict) and f.get("name") == HARVEST_JSON for f in result.get("files") or [])


WHY_FR = {"link": "lien", "large": "trop gros pour l'historique", "total": "au-delà de la récolte",
          "unreadable": "illisible", "incomplete_html": "page HTML incomplète, réécrire la page entière"}  # fmt: skip
WHY_EN = {"link": "link", "large": "too large for the history", "total": "beyond the harvest", "unreadable": "unreadable",
          "incomplete_html": "incomplete HTML, write the whole page again"}  # fmt: skip


@dataclass
class Accepted:
    sha: str | None  # the commit made, None when nothing was taken
    changed: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    skipped: list[dict] = field(default_factory=list)  # « on the machine only »: {path, bytes?, why}
    conflicts: list[str] = field(default_factory=list)  # machine versions kept on ``branch``
    branch: str = ""
    id: str = ""  # the harvest's id, acknowledged by the next push
    resend: list[str] = field(default_factory=list)  # paths the machine must get again from git (git's won)

    def note(self, lang: str = "fr") -> str:
        """The facts the model reads after its command (harness words, never the machine's)."""
        fr = lang != "en"
        bits = []
        if self.sha:
            n = len(self.changed) + len(self.removed)
            names = ", ".join([*self.changed[:6], *(f"-{p}" for p in self.removed[:3])])
            bits.append((f"Fichiers du projet enregistrés par la commande ({n}) : {names}" if fr else
                         f"Project files saved from the command ({n}): {names}") + f" — version {self.sha[:7]}.")  # fmt: skip
        if self.skipped:
            whys = WHY_FR if fr else WHY_EN
            names = ", ".join(f"{s['path']} ({whys.get(s['why'], s['why'])})" for s in self.skipped[:5])
            bits.append(("Sur la machine seulement (non enregistrés) : " if fr else "On the machine only (not saved): ")
                        + names + ".")  # fmt: skip
        if self.conflicts:
            bits.append((f"Modifiés aussi par la machine, versions de la machine gardées sur la branche {self.branch} : "
                         if fr else f"Also changed on the machine; its versions are kept on branch {self.branch}: ")
                        + ", ".join(self.conflicts[:5]) + ".")  # fmt: skip
        return "\n".join(bits)


def _first_page(blob: bytes, layout: str) -> dict[str, bytes]:
    """Split only a new standalone entry, before publishing its first Git tree. Never transform a revision."""
    from birds.canvas import code, webfiles

    if len(blob) > code.MAX_FILE * 4 or gitrepo.is_binary(blob):
        return {}
    try:
        entry = {"name": "index.html", "lang": "html", "text": blob.decode("utf-8")}
        organized = [entry] if layout == "single" else webfiles.organize([entry], "", force_split=layout == "split")
        organized = webfiles.protect_hidden(organized)
        if organized == [entry]:
            return {}
        data = {f["name"]: f["text"].encode("utf-8") for f in organized}
        gitrepo.check_files(data)
    except (ValueError, AssertionError):
        return {}  # preserve an unconventional page as the CLI wrote it
    return data


def accept(repo: gitrepo.Repo, meta: dict, data: bytes, *, base: str | None, message: str, page_layout: str = "",
           author: tuple[str, str] = ("Bird · commande", "bird@askbird.io")) -> Accepted:  # fmt: skip
    """Take a harvest (``meta``: bird_harvest.json, ``data``: bird_harvest.zip) into the repository as one commit on
    the current head. ``base``: the version the machine's copy equaled when the command started. Call under the
    project's lock. Every path is checked, every blob re-hashed; a file git changed since ``base`` keeps git's
    version (the machine's goes to a side branch)."""
    if not isinstance(meta, dict) or meta.get("v") != 1:
        raise gitrepo.GitError("bad_harvest", "unknown format")
    for key in ("changed", "removed", "skipped", "conflicts"):
        rows = meta.get(key, [])
        if not isinstance(rows, list) or len(rows) > gitrepo.MAX_FILES:
            raise gitrepo.GitError("bad_harvest", "incomplete project snapshot")
    out = Accepted(None, id=str(meta.get("id") or "")[:16])
    try:
        z = zipfile.ZipFile(io.BytesIO(data)) if data else None
    except zipfile.BadZipFile:
        raise gitrepo.GitError("bad_harvest", "unreadable archive") from None
    head = repo.ref()
    tree = repo.read_tree(repo.commit_of(head).tree) if head else {}
    files = {p: v for p, v in tree.items()}
    pats = gitignore({p: repo.get(v[1])[1] for p, v in tree.items() if p == ".gitignore"})
    # what git changed since the version the machine started from (a person's commit meanwhile, an edit of the model
    # while a background task ran): git's version stands, and the machine gets it again with the next push
    moved: set[str] = set()
    if base != head:  # an initially empty project may also have been edited in the meantime
        base_tree = _tree(repo, base)
        now = {p: v for p, v in tree.items() if v[0] in (gitrepo.MODE_FILE, gitrepo.MODE_EXEC)}
        moved = {p for p in set(base_tree) | set(now) if base_tree.get(p) != now.get(p)}
    side: dict[str, bytes] = {}
    out.skipped = [s for s in (meta.get("skipped") or []) if isinstance(s, dict) and gitrepo.safe_path(s.get("path"))][:20]
    total = 0
    for row in (meta.get("changed") or [])[: gitrepo.MAX_FILES]:
        path = gitrepo.safe_path(row.get("path") if isinstance(row, dict) else None)
        if path is None or ignored(path, pats):
            continue
        try:
            blob = z.read("f/" + path) if z else None
        except KeyError:
            blob = None
        if blob is None or gitrepo.object_sha("blob", blob) != row.get("sha"):
            out.skipped.append({"path": path, "why": "unreadable"})
            continue
        if len(blob) > MAX_FILE or total + len(blob) > gitrepo.MAX_TOTAL_BYTES:
            out.skipped.append({"path": path, "bytes": len(blob), "why": "large"})
            continue
        total += len(blob)
        if path in moved:
            side[path] = blob
            continue
        # A native CLI writes straight into the VM, outside the project tools.
        # Keep the last working entry and restore it on the next sync.
        if path.lower() in ("index.html", "index.htm") and incomplete_html(path, blob):
            out.skipped.append({"path": path, "why": "incomplete_html"})
            moved.add(path)
            continue
        mode = gitrepo.MODE_EXEC if row.get("mode") == gitrepo.MODE_EXEC else gitrepo.MODE_FILE
        if files.get(path, ("",))[0] == gitrepo.MODE_GITLINK:
            continue
        if (page_layout in ("auto", "split", "single") and not head and not base and path == "index.html"
                and mode == gitrepo.MODE_FILE and len(meta["changed"]) == 1
                and not any(meta.get(k) for k in ("conflicts", "skipped", "removed"))):
            organized = _first_page(blob, page_layout)
            if organized:
                # Store only the resulting blobs. Refresh the VM from this tree on its next push.
                files = {p: (gitrepo.MODE_FILE, repo.put("blob", body)) for p, body in organized.items()}
                out.changed = list(files)
                moved.update(files)
                continue
        entry = (mode, repo.put("blob", blob))
        if files.get(path) != entry:  # a file already as git has it (a harvest seen again) is no change
            files[path] = entry
            out.changed.append(path)
    for raw in (meta.get("removed") or [])[: gitrepo.MAX_FILES]:
        path = gitrepo.safe_path(raw)
        if path is None or path in moved or path not in files or files[path][0] not in (gitrepo.MODE_FILE, gitrepo.MODE_EXEC):
            continue
        files.pop(path)
        out.removed.append(path)
    for raw in (meta.get("conflicts") or [])[:50]:  # versions the machine had when a push replaced them
        path = gitrepo.safe_path(raw)
        if path is None:
            continue
        try:
            side[path] = z.read("c/" + path) if z else b""
        except KeyError:
            continue
    if out.changed or out.removed:
        gitrepo.check_files({p: b"" for p in files})
        new_tree = repo.write_tree(files) if files else repo.put("tree", b"")
        if not head or new_tree != repo.commit_of(head).tree:
            out.sha = repo._commit_tree(new_tree, [head] if head else [], message, author, repo.head_branch(), head)
    if side:
        n = sum(1 for b in repo.branches() if str(b.get("name", "")).startswith("bird/machine/")) + 1
        out.branch = f"bird/machine/{n}"
        at = base or head
        base_files = {p: v for p, v in (repo.read_tree(repo.commit_of(at).tree).items() if at else [])}
        for p, blob in side.items():
            if len(blob) <= MAX_FILE:
                base_files[p] = (gitrepo.MODE_FILE, repo.put("blob", blob))
        t = repo.write_tree(base_files)
        repo._commit_tree(t, [at] if at else [], f"Versions de la machine : {', '.join(sorted(side)[:5])}", author,
                          out.branch, None)  # fmt: skip
        out.conflicts = sorted(side)
    out.resend = sorted(moved)
    return out
