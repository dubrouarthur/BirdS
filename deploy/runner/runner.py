"""Bird Runner: a small remote computer for Bird's harness. Standard library only.

Bird's harness sends a piece of Python or a shell command; this service runs it in a working folder of its own and
returns what it printed. It is meant to live in a disposable container away from the Bird application (Railway, a
VPS, any Docker host): the application holds users' conversations and keys, this machine holds nothing.

    POST /v1/exec     Authorization: Bearer <RUNNER_TOKEN>
                      {"session": "abc123", "kind": "python" | "shell", "code": "...", "timeout": 10}
                   -> {"ok": true, "exit_code": 0, "stdout": "...", "stderr": "...", "timed_out": false,
                       "truncated": false, "duration_ms": 41, "files": [{"name": "plot.png", "bytes": 18211, "changed": true}],
                       "network": "isolated" | "open"}
                      with "stream": true, the answer is one JSON object per line (application/x-ndjson):
                      {"stream": "stdout" | "stderr", "text": "..."} while the program prints, then the same
                      result object as above on the last line. Same limits, same result; without it, one answer.
    POST /v1/files    {"session": "abc123", "name": "scan.pdf", "data": "<base64>"}   put a file in the session
                   -> {"ok": true, "name": "scan.pdf", "bytes": 48211}
    POST /v1/file     {"session": "abc123", "name": "page-1.jpg"}                    read a file of the session
                   -> {"ok": true, "name": "page-1.jpg", "bytes": 91022, "data": "<base64>"}
    POST /v1/check-page  {"session": "abc123", "doc": {"kind": "code", "code": {"files": [...]}},
                          "bundler": {"canvas-code.js": ..., "canvas-vendor.js": ..., "manifest.js": ...},
                          "frame": {"html": FRAME_HTML, "csp": FRAME_CSP}, "widths": [360, 1280], "shot": 1280,
                          "timeout": 15, "shots": [360, 1280], "dark": true}
                   -> {"ok": true, "rendered": true, "widths": {"360": {"overflow_px": 0, "painted": 0.2, ...}},
                       "errors": [{"text", "file", "line", "width", "phase"}] (5 at most), "csp_blocked": [...],
                       "network_blocked": [...], "clicks": {"tried", "clicked", "errors"}, "shot": {...} | null,
                       "shots": [{"width", "scheme": "light" | "dark", "jpeg": "<base64>"}] (v7, when asked),
                       "timed_out": false, "duration_ms": 3100, "three": "0.187.0"}
                      v6: a page of Bird's code canvas run in headless Chromium inside the session's sandbox
                      (check_page.cjs), counted in its computing time; docs/RUNNER.md « Vérifier une page ».
                      v7: « shots » and « dark » ask for screenshots the model looks at (a v6 runner ignores them).
    POST /v1/bg       {"session": "abc123", "action": "start", "code": "npm run dev", "timeout": 600}
                   -> {"ok": true, "id": "b1f2e3d4", "status": "running", "timeout_s": 600}
                      {"action": "read", "id": "b1f2e3d4", "offset": 0, "limit": 64000}
                   -> {"ok": true, "id", "status": "running" | "done" | "stopped" | "timed_out", "exit_code",
                       "text", "offset", "next", "size", "dropped", "duration_ms"}
                      {"action": "stop", "id": …} (same answer, no text) · {"action": "list"} -> {"tasks": [...]}
                      v8: a long command (a dev server, a long test suite) started in the background, read by pages,
                      stopped; at most RUNNER_BG_PER_SESSION running per session, RUNNER_BG_MAX_S each, counted in
                      the session's computing time. /v1/exec with "join": "<id>" runs the command inside that task's
                      namespaces (its loopback: the server it started answers there). A v7 runner answers 404.
    POST /v1/look-site  {"session": "abc123", "html": "<!doctype html>…", "widths": [360, 1280], "timeout": 15}
                   -> {"ok": true, "widths": {"1280": {"overflow_px", "height", "text"}, ...},
                       "shots": {"1280": "<jpeg base64>", "360": ..., "tall": ...}, "facts": {...}, "timed_out": false,
                       "duration_ms": 3400}
                      v9: a public page Bird's server fetched (its HTML, same-site stylesheets inlined) drawn offline in
                      headless Chromium, the site's scripts off, inside the session's sandbox (look_site.cjs): its
                      screenshots and the design facts the browser computes; docs/LOOK_AT_SITE.md.
    GET  /healthz  -> {"ok": true, "version": 9, "network": "isolated" | "open", "user": "sandbox" | "same",
                       "stream": true, "browser": true | false, "check": {"max_s", "three", "widths", "chromium"},
                       "look": true | false}

What protects what:
- the token (constant-time comparison) keeps strangers out; without RUNNER_TOKEN the service refuses to start;
- each session works in its own folder with an unguessable name, kept RUNNER_SESSION_TTL_S after its last use so a
  conversation can build on its files, then deleted; the parent folder cannot be listed;
- the child gets an empty environment (no token, no platform variable), a CPU, memory, file-size, process and
  open-file ceiling, its own process group (killed whole at the deadline) and, when the service runs as root, the
  unprivileged user ``sandbox``;
- where the kernel allows it, the child also gets its own process and mount namespaces: it sees no other process,
  and the folders of the other sessions are not mounted in its view at all ("sessions": "separated" in /healthz);
- the service never follows a link the code left behind: its own script, an uploaded file and a file read back are
  opened with O_NOFOLLOW inside the session folder, and only plain files with a plain name are exchanged;
- a foreground quota incident restores earlier files and trims new exports; a slow or silent client is dropped after 30 s;
- RUNNER_NETWORK=off (the default) runs the child in a network namespace with no interface, when the kernel lets an
  unprivileged user create one; /healthz says which of "isolated" or "open" is true, so nobody has to guess.

With RUNNER_STRICT=1 (the Dockerfile's default) the service refuses to run anything when the network isolation it
was asked for is not available, instead of running the code with the network open.

What it is not: a boundary between two sessions as strong as two machines. Sessions share one kernel and one user.
For a machine per conversation, put a per-session sandbox service behind the same routes.
"""

from __future__ import annotations

import base64
import binascii
import codecs
import errno
import hashlib
import hmac
import ipaddress
import json
import os
import pwd
import queue
import re
import resource
import shutil
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import contextmanager, nullcontext
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import NamedTuple

VERSION = 10  # 10: acceptance checks in the page check ("accept": steps a person would do and the change expected, stated by the model, observed by the browser; backwards compatible). 9: the look at a site (POST /v1/look-site: a fetched page drawn offline, its design facts). 8: background tasks (POST /v1/bg; "join" on /v1/exec; backwards compatible). 7: screenshots for the model in the page check ("shots", "dark"; backwards compatible). 6: the page check (POST /v1/check-page, headless Chromium in the session's sandbox). 5: a working computer: loopback, private /tmp, files in subfolders, one uid per session, quotas,
# the package registries through a filtered gate (opt-in). 4: "stream": true on /v1/exec
TOKEN = os.environ.get("RUNNER_TOKEN", "")
ROOT = Path(os.environ.get("RUNNER_WORK", "/work"))
MAX_BODY = 200_000  # bytes of a request that runs code
MAX_FILE = int(os.environ.get("RUNNER_TRANSFER_MB", "20")) * 1024 * 1024  # one file put in or read back
MAX_UPLOAD_BODY = MAX_FILE * 4 // 3 + 4096  # its base64, in JSON
NAME = re.compile(r"[A-Za-z0-9À-ÿ_][A-Za-z0-9À-ÿ._ ()+,=@-]{0,119}")  # a plain file name: no folder, no leading dot
STRICT = os.environ.get("RUNNER_STRICT", "0").lower() in ("1", "true", "on")
MAX_OUT = 64_000  # characters of stdout, and of stderr
STREAM_OUT = 32_000  # characters of each sent while the program runs ("stream": true); the result has the whole cut
# v5 (10/12/2026): a build (tsc, npm install, pytest) takes longer than a calculation; the harness asks for what the
# model's profile allows (birds/harness/models.py), this is the ceiling (docs/RUNNER.md, « Limites mesurées »)
MAX_TIMEOUT = float(os.environ.get("RUNNER_MAX_TIMEOUT_S", "120"))
CPU_S = int(os.environ.get("RUNNER_CPU_S", "60"))  # CPU seconds of each process of a run
MEM_BYTES = int(os.environ.get("RUNNER_MEM_MB", "1024")) * 1024 * 1024
# v5: the address-space ceiling; under 1 GB of it (v4) Node.js could not even run npm (measured 10/12/2026: npm
# install express aborts at 1 GB, works at 2 GB; WebAssembly needs 12 GB of reserved, never used, addresses)
AS_BYTES = max(MEM_BYTES, int(os.environ.get("RUNNER_AS_MB", "16384")) * 1024 * 1024)
FILE_BYTES = int(os.environ.get("RUNNER_FILE_MB", "50")) * 1024 * 1024
SESSION_BYTES = int(os.environ.get("RUNNER_SESSION_MB", "500")) * 1024 * 1024  # a project with its node_modules
SESSION_TTL = float(os.environ.get("RUNNER_SESSION_TTL_S", "1800"))
# seconds of runs one session may use per hour: what bounds a conversation that would keep the machine busy
# (mining, a loop sent again and again) beyond each run's own limits
SESSION_RUN_S = float(os.environ.get("RUNNER_SESSION_RUN_S", "900"))
SESSION_WINDOW_S = 3600.0
SESSION_SLOTS = int(os.environ.get("RUNNER_SESSION_CONCURRENCY", "2"))  # runs of one session at the same time
TMP_MB = int(os.environ.get("RUNNER_TMP_MB", "128"))  # each run's own /tmp, /var/tmp and /dev/shm (memory)
SLOTS = threading.BoundedSemaphore(int(os.environ.get("RUNNER_CONCURRENCY", "4")))
WANT_NET = os.environ.get("RUNNER_NETWORK", "off").lower() in ("on", "open", "1", "true")
ENV = {"PATH": "/usr/local/bin:/usr/bin:/bin", "LANG": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1",
       "MPLBACKEND": "Agg", "PYTHONIOENCODING": "utf-8"}  # fmt: skip

# The package registries (RUNNER_PACKAGES=pypi,npm; off by default): reached only through the gate of this service
# (a Unix socket in the session's folder, the one door of a network namespace that has no interface), by name, port
# 443, to public addresses, within quotas; every tunnel logged. Never the rest of the Internet.
REGISTRIES = {"pypi": ("pypi.org", "files.pythonhosted.org"), "npm": ("registry.npmjs.org",)}
PACKAGES = tuple(r for r in REGISTRIES if r in re.split(r"[\s,]+", os.environ.get("RUNNER_PACKAGES", "").lower()))
PKG_HOSTS = frozenset(h for r in PACKAGES for h in REGISTRIES[r])
PKG_DOWN = int(os.environ.get("RUNNER_PACKAGE_MB", "300")) * 1024 * 1024  # bytes downloaded per session
PKG_UP = int(os.environ.get("RUNNER_PACKAGE_UP_KB", "1024")) * 1024  # bytes sent out per session (requests only)
PKG_TUNNEL_UP = int(os.environ.get("RUNNER_PACKAGE_TUNNEL_UP_KB", "256")) * 1024  # bytes sent out by one tunnel
PKG_RATE = int(os.environ.get("RUNNER_PACKAGE_RATE", "120"))  # tunnels opened per minute per session
PKG_OPEN = 16  # tunnels of one session open at the same time
PKG_PORT = 3128  # where the run finds the gate, on its own loopback

# The page check (v6, POST /v1/check-page): a page of Bird's code canvas run in headless Chromium inside the session's
# sandbox, by check_page.cjs (docs/RUNNER.md « Vérifier une page »). Offered only when the browser, the driver and the
# checker are all here ("browser": true in /healthz).
HERE = Path(__file__).resolve().parent
CHECK_JS = Path(os.environ.get("RUNNER_CHECK_JS", str(HERE / "check_page.cjs")))
CHROMIUM = os.environ.get("RUNNER_CHROMIUM", "/usr/bin/chromium")
PLAYWRIGHT = os.environ.get("RUNNER_PLAYWRIGHT", str(HERE / "node_modules" / "playwright-core"))
WEB = Path(os.environ.get("RUNNER_WEB", str(HERE / "web")))  # Bird's vendored libraries (vendor/three/), read-only
NODE = shutil.which("node") or ""
CHECK_S = min(15.0, float(os.environ.get("RUNNER_CHECK_S", "15")))  # a check's wall time, browser start included
CHECK_RATE = int(os.environ.get("RUNNER_CHECKS_PER_MIN", "12"))  # checks per session per minute (12 since v10: a page check and its acceptance run are two)
CHECK_MEM_BYTES = int(os.environ.get("RUNNER_CHECK_MEM_MB", "1024")) * 1024 * 1024  # written memory, per process
MAX_CHECK_BODY = 3_000_000  # bytes of a check request: the page's files, the bundler, the frame
CHECK_WIDTHS = (360, 768, 1280)
# The look at a site (v9, POST /v1/look-site): the HTML Bird's server fetched (stylesheets inlined), drawn offline with
# the site's scripts off, by look_site.cjs. Offered with the browser ("look": true in /healthz).
LOOK_JS = Path(os.environ.get("RUNNER_LOOK_JS", str(HERE / "look_site.cjs")))
MAX_LOOK_BODY = 3_500_000  # bytes of a look request: the page and its stylesheets (Bird's server caps them first)
LOOK_WIDTHS = (360, 1280)


def _sandbox_ids() -> tuple[int, int] | None:
    """(uid, gid) of the unprivileged user the children run as, when this service is root."""
    if os.geteuid() != 0:
        return None
    try:
        p = pwd.getpwnam(os.environ.get("RUNNER_USER", "sandbox"))
    except KeyError:
        return None
    return p.pw_uid, p.pw_gid


IDS = _sandbox_ids()
# One unprivileged uid per session (v5), when this service is root: the folders of two conversations then belong to
# two users (0700), a process limit counts per session, and what escaped one session's namespaces would still meet
# another user's permissions. The uid comes from the folder's name (a hash), in a range no account of the image uses.
UID_BASE = int(os.environ.get("RUNNER_UID_BASE", "200000"))
UID_POOL = int(os.environ.get("RUNNER_UID_POOL", "50000"))
PER_UID = os.geteuid() == 0 and os.environ.get("RUNNER_SESSION_UIDS", "1").lower() not in ("0", "off", "false")


def ids_for(d: Path | None) -> tuple[int, int] | None:
    """(uid, gid) the runs of the session folder ``d`` use (None: the service's own user)."""
    if PER_UID:
        n = UID_BASE + (int(d.name[:8], 16) % UID_POOL if d is not None and re.fullmatch(r"[0-9a-f]{8,}", d.name) else 0)
        return n, n
    return IDS


def _limits_for(ids, browser: bool = False, keep_user: bool = False):
    """``browser``: a page check (v6). Chromium reserves address space by the terabyte at start (V8's sandbox, its
    allocator's pools) and never fills it: no address-space ceiling then, the memory it really writes stays bounded
    (RLIMIT_DATA, CHECK_MEM_BYTES per process), and the check's whole run by its 15 s deadline."""

    def apply():
        resource.setrlimit(resource.RLIMIT_CPU, (CPU_S, CPU_S + 1))
        # memory a process may really use (its private writable pages: heap, arrays, buffers); the address space
        # gets a wider ceiling, since Node.js reserves large ranges it never fills (npm, tsc, WebAssembly)
        mem = CHECK_MEM_BYTES if browser else MEM_BYTES
        resource.setrlimit(resource.RLIMIT_DATA, (mem, mem))
        if not browser:
            resource.setrlimit(resource.RLIMIT_AS, (AS_BYTES, AS_BYTES))
        resource.setrlimit(resource.RLIMIT_FSIZE, (FILE_BYTES, FILE_BYTES))
        resource.setrlimit(resource.RLIMIT_NOFILE, (256, 256))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        try:
            resource.setrlimit(resource.RLIMIT_NPROC, (256, 256))
        except (ValueError, OSError):
            pass
        if ids and not keep_user:  # keep_user: a run that joins a task (nsenter becomes the session's user itself)
            os.setgroups([])
            os.setgid(ids[1])
            os.setuid(ids[0])

    return apply


_limits = _limits_for(ids_for(None))


def _netns_prefix() -> list[str]:
    """The command prefix that gives a child no network, or [] when this kernel does not allow it."""
    exe = shutil.which("unshare")
    if not exe:
        return []
    prefix = [exe, "--user", "--map-root-user", "--net", "--"]
    try:
        ok = subprocess.run([*prefix, "true"], capture_output=True, timeout=5, preexec_fn=_limits, env=ENV).returncode == 0
    except (OSError, subprocess.SubprocessError):
        ok = False
    return prefix if ok else []


NO_NET = [] if WANT_NET else _netns_prefix()
NETWORK = "open" if WANT_NET or not NO_NET else "isolated"
REFUSE = STRICT and not WANT_NET and not NO_NET  # asked for no network, cannot give it: run nothing

# Inside the child's own user, mount and process namespaces: this session's folder is first held aside (on an empty
# filesystem over $3, a spare folder), every session folder then disappears under another empty filesystem, and the
# folder held aside is mounted back at its own place, alone; /proc shows this run's processes only.
# v5: /tmp, /var/tmp and /dev/shm are the run's own (an empty filesystem each, $4 large; a folder that holds the
# sessions is left as it is), so nothing passes from one conversation to another through them; the loopback is up (a
# server the run starts answers on 127.0.0.1, from the run itself only: the namespace has no other interface) and,
# when the package registries are allowed, the run's door to the gate listens there ($5 python, $6 the helper below,
# $7 the gate's socket or « - »).
# $1 is the folder that holds the sessions, $2 this session's folder, $3 the spare folder.
_SEPARATE = ('mount -t tmpfs -o size=1m tmpfs "$3" && mkdir "$3/s" && mount --bind "$2" "$3/s" '
             '&& mount -t tmpfs -o size=1m,mode=711 tmpfs "$1" && mkdir "$2" && mount --bind "$3/s" "$2" '
             '&& umount "$3/s" && umount "$3" '
             '&& for t in /tmp /var/tmp /dev/shm; do case "$1/" in "$t"/*) continue;; esac; '
             '[ ! -d "$t" ] || mount -t tmpfs -o "size=$4,mode=1777" tmpfs "$t" || exit 70; done '
             '&& cd "$2" && unset OLDPWD && { "$5" -I -S -c "$6" "$7" || :; } '
             '&& shift 7 && exec unshare --user --map-root-user -- "$@"')  # fmt: skip
SPARE = next((d for d in ("/mnt", "/media", "/srv") if os.path.isdir(d)), "/tmp")

# Run inside the namespace before the program: the loopback goes up (a namespace starts with it down); with a socket
# path, a small door then listens on 127.0.0.1:PKG_PORT and hands each connection, byte for byte, to the gate of the
# service (``Gate``), the only way out. It leaves the run's output alone and dies with the run.
_NETUP = r"""
import fcntl, os, socket, struct, sys, threading
try:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    flags = struct.unpack_from("H", fcntl.ioctl(s, 0x8913, struct.pack("16sH22x", b"lo", 0)), 16)[0]
    fcntl.ioctl(s, 0x8914, struct.pack("16sH22x", b"lo", flags | 1))
except OSError:
    sys.exit(0)
if len(sys.argv) < 2 or sys.argv[1] == "-":
    sys.exit(0)
path = sys.argv[1]
srv = socket.socket()
srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
srv.bind(("127.0.0.1", PORT))
srv.listen(32)
if os.fork():
    os._exit(0)
null = os.open(os.devnull, os.O_RDWR)
for fd in (0, 1, 2):
    os.dup2(null, fd)
def pipe(a, b):
    try:
        while True:
            data = a.recv(65536)
            if not data:
                break
            b.sendall(data)
    except OSError:
        pass
    for x in (a, b):
        try:
            x.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
def serve(c):
    u = socket.socket(socket.AF_UNIX)
    try:
        u.connect(path)
    except OSError:
        c.close()
        return
    threading.Thread(target=pipe, args=(u, c), daemon=True).start()
    pipe(c, u)
while True:
    c, _ = srv.accept()
    threading.Thread(target=serve, args=(c,), daemon=True).start()
""".replace("PORT", str(PKG_PORT))


def _separate_prefix() -> list[str]:
    """The command prefix that hides the other sessions' folders and processes, or [] when it is not available."""
    exe = shutil.which("unshare")
    if not exe or not NO_NET:
        return []
    prefix = [exe, "--user", "--map-root-user", "--net", "--mount", "--pid", "--fork", "--mount-proc", "--"]
    probe = ROOT / ".probe"
    try:
        probe.mkdir(parents=True, exist_ok=True)
        if ids_for(None):
            os.chown(probe, *ids_for(None))
        got = subprocess.run([*prefix, "/bin/sh", "-c", _SEPARATE, "sh", *_separate_args(probe), "ls", "-A", str(ROOT)],
                             cwd=probe, capture_output=True, timeout=10, preexec_fn=_limits, env=ENV)  # fmt: skip
        ok = got.returncode == 0 and got.stdout.split() == [b".probe"]
    except (OSError, subprocess.SubprocessError):
        ok = False
    finally:
        shutil.rmtree(probe, ignore_errors=True)
    return prefix if ok else []


SEPARATE: list[str] = []  # set by main(), once the work folder exists


def _separate_args(d: Path, gate: str = "-") -> list[str]:
    """$1 to $7 of ``_SEPARATE`` for the session folder ``d`` (``gate``: the path of its gate's socket, or « - »)."""
    return [str(ROOT), str(d), SPARE, f"{TMP_MB}m", sys.executable, _NETUP, gate]


def session_dir(session: str) -> Path:
    name = hashlib.sha256(("bird-runner:" + session).encode()).hexdigest()[:32]
    d = ROOT / name
    d.mkdir(parents=True, exist_ok=True)
    if ids_for(d):
        os.chown(d, *ids_for(d))
    os.chmod(d, 0o700)
    os.utime(d)
    return d


def _size(d: Path, *, replacing: str = "") -> int:
    total = 0
    for base, _, files in os.walk(d):
        for f in files:
            if f == replacing and base == str(d):
                continue  # just the entry being replaced, never a namesake in a subfolder
            try:
                total += os.lstat(os.path.join(base, f)).st_size
            except OSError:
                pass
    return total


# folders a listing does not walk: what a package manager or an interpreter fills (thousands of files nobody asked
# for), and every hidden one (.git, .local, .npm, .cache); they still count in the session's quota (_size)
SKIP_DIRS = frozenset({"node_modules", "__pycache__", "site-packages", "dist-packages", "venv", "bower_components"})
WALK_FILES = 4000  # files looked at by one listing
WALK_DEPTH = 6  # folders deep
LIST_TOP, LIST_NESTED = 50, 40  # entries of a result: the files at the top, then those changed in subfolders


def _snapshot(d: Path) -> dict[str, tuple[int, int]]:
    """{path: (bytes, mtime)} of the plain files of the session folder, those of its subfolders as « site/index.html »
    (v5: a project lives in folders). Never through a link, never in a skipped or hidden folder."""
    out: dict[str, tuple[int, int]] = {}
    for base, dirs, files in os.walk(d):  # os.walk never enters a link to a folder
        rel = os.path.relpath(base, d)
        depth = 0 if rel == "." else rel.count(os.sep) + 1
        dirs[:] = sorted(x for x in dirs if depth < WALK_DEPTH and not x.startswith(".") and x not in SKIP_DIRS)
        for f in sorted(files):
            if f.startswith("."):
                continue
            try:
                st = os.lstat(os.path.join(base, f))
            except OSError:
                continue
            if stat.S_ISREG(st.st_mode):
                out[f if rel == "." else f"{rel}/{f}".replace(os.sep, "/")] = (st.st_size, st.st_mtime_ns)
                if len(out) >= WALK_FILES:
                    return out
    return out


def _copy_bytes(source: int, target: int, offset: int, size: int) -> None:
    """Copy exactly the measured range, without bringing the entire file into RAM."""
    while size:
        try:
            copied = os.sendfile(target, source, offset, size)
        except OSError as exc:
            if exc.errno not in (errno.EINVAL, errno.ENOSYS, errno.EOPNOTSUPP):
                raise
            copied = os.write(target, os.pread(source, min(size, 1024 * 1024), offset))
        if not copied:
            raise OSError("incomplete session file")
        offset += copied
        size -= copied


def _walk_error(error):
    raise error


def _inventory(d: Path):
    """Full inventory for recovery, independent of the short list shown to the model."""
    start = len(str(d)) + 1
    for folder, _, files, parent in os.fwalk(d, onerror=_walk_error, follow_symlinks=False):
        prefix = folder[start:]
        if prefix:
            prefix += os.sep
        for name in files:
            try:
                info = os.stat(name, dir_fd=parent, follow_symlinks=False)
            except FileNotFoundError:
                continue
            yield prefix + name, parent, name, info


@contextmanager
def _parent_folder(d: Path, path: str, *, create=False):
    """Reopen a relative path from our inventory, never following a link in a replaced parent."""
    fd = os.open(d, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        *dirs, name = path.split(os.sep)
        for folder in dirs:
            flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
            try:
                child = os.open(folder, flags, dir_fd=fd)
            except FileNotFoundError:
                if not create:
                    raise
                os.mkdir(folder, 0o700, dir_fd=fd)
                if ids := ids_for(d):
                    os.chown(folder, *ids, dir_fd=fd, follow_symlinks=False)
                child = os.open(folder, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd, name
    finally:
        os.close(fd)


class _Original(NamedTuple):
    offset: int
    size: int
    mode: int
    identity: tuple | None
    upload_id: int = 0


class _SessionFull(OSError):
    pass


def _identity(info):
    return info.st_dev, info.st_ino, info.st_ctime_ns, info.st_mtime_ns, info.st_size, info.st_mode, info.st_nlink


def _move_key(identity):
    # A rename can change ctime. Never infer a move from a multiply linked file.
    device, inode, _, modified, size, mode, links = identity
    return (device, inode, modified, size, mode) if links == 1 else None


def _project_files(root):
    used = 0
    for path, parent, name, info in _inventory(root):
        used += info.st_size
        if used > SESSION_BYTES:
            raise _SessionFull()
        if not stat.S_ISREG(info.st_mode) or path in (CHECK_INPUT, CHECK_IMAGES, LOOK_INPUT, LOOK_OUTPUT):
            continue
        if not path.startswith(".bird_check_tmp/"):
            yield path, parent, name, info


# At most two recent, sizable projects. Recheck *every* entry before reusing any byte.
_WARM: dict[Path, tuple[float, _Checkpoint]] = {}


class _Checkpoint:
    """Private, anonymous file for a group of overlapping foreground runs."""

    def __init__(self, d: Path):
        self.root = d
        self.files: dict[str, _Original] = {}
        self.size = 0
        self.upload_id = 0
        self.archive = tempfile.TemporaryFile(dir=d.parent, buffering=0)

    def release(self):
        if not (256 <= len(self.files) <= 25_000 and self.archive.tell() <= min(SESSION_BYTES, 64 << 20)):
            self.archive.close()
            return
        with _USAGE_LOCK:
            if len(_WARM) >= 2:
                _WARM.pop(next(iter(_WARM)))[1].archive.close()
            _WARM[self.root] = (time.monotonic(), self)

    def _save(self, path, parent, name, info):
        old = self.files.get(path)
        identity = _identity(info)
        if old and old.identity == identity:
            return old
        offset = self.archive.tell()
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
        try:
            if not stat.S_ISREG(info.st_mode) or _identity(os.fstat(fd)) != identity:
                raise OSError("session changed during checkpoint")
            _copy_bytes(fd, self.archive.fileno(), 0, info.st_size)
            if _identity(os.fstat(fd)) != identity:
                raise OSError("session changed during checkpoint")
        finally:
            os.close(fd)
        return _Original(offset, info.st_size, info.st_mode & 0o777, identity)

    def capture(self) -> None:
        # Includes hidden folders and dependencies, even beyond the model's listing limit.
        files, size = {}, 0
        for path, parent, name, info in _project_files(self.root):
            files[path] = self._save(path, parent, name, info)
            size += info.st_size
        self.files, self.size = files, size

    def _same_bytes(self, old, new):
        # Inodes can be reused. Compare stable ranges in the private archive, not live project files.
        if old.size != new.size or old.mode != new.mode:
            return False
        fd = self.archive.fileno()
        block = 1024 * 1024
        for offset in range(0, old.size, block):
            size = min(block, old.size - offset)
            data = os.pread(fd, size, old.offset + offset)
            if len(data) != size or data != os.pread(fd, size, new.offset + offset):
                return False
        return True

    def _moved(self, before, saved, initial_upload_id):
        """Only retire an old file if the run preserved it at one new path."""
        added = {}
        for path, new in saved.items():
            if path not in before and path not in self.files and (key := _move_key(new.identity)):
                added[key] = new if key not in added else None  # ambiguous during the walk
        if not added:
            return
        for path, old in self.files.items():
            start = before.get(path)
            # Even a byte-identical upload acknowledged later belongs at its own path.
            if path in saved or not start or old.upload_id > initial_upload_id:
                continue
            if old.identity is not None and old.identity != start:
                continue
            if not (new := added.get(_move_key(start))):
                continue
            try:
                with _parent_folder(self.root, path) as (parent, name):
                    # The former file name may now be a directory holding new work.
                    if not stat.S_ISDIR(os.stat(name, dir_fd=parent, follow_symlinks=False).st_mode):
                        continue
            except FileNotFoundError:
                pass
            except OSError:
                continue  # a replaced parent or inaccessible entry is not proof of a move
            if self._same_bytes(old, new):
                yield path

    def confirm(self, before, initial_upload_id):
        """Preserve acknowledged parallel edits, including changes omitted from the UI's short listing."""
        saved = {}
        size = self.size
        if self.archive.tell() > SESSION_BYTES:
            self._compact()
        for path, parent, name, info in _project_files(self.root):
            if before.get(path) == _identity(info):
                continue
            size += info.st_size - (self.files[path].size if path in self.files else 0)
            saved[path] = self._save(path, parent, name, info)
        moved = list(self._moved(before, saved, initial_upload_id))
        size -= sum(self.files[path].size for path in moved)
        if size > SESSION_BYTES:
            raise OSError("concurrent edit cannot be confirmed")
        for path in moved:
            del self.files[path]
        self.files.update(saved)
        self.size = size

    def _compact(self):
        # Bound storage when the same upload is replaced repeatedly during a long command.
        archive = tempfile.TemporaryFile(dir=self.root.parent, buffering=0)
        files = {}
        try:
            for path, item in self.files.items():
                files[path] = item._replace(offset=archive.tell())
                _copy_bytes(self.archive.fileno(), archive.fileno(), item.offset, item.size)
        except BaseException:
            archive.close()
            raise
        self.archive.close()
        self.archive, self.files = archive, files

    def upload(self, name: str, data: bytes) -> bool:
        old = self.files.get(name)
        size = self.size + len(data) - (old.size if old else 0)
        if size > SESSION_BYTES:
            return False
        if self.archive.tell() + len(data) > 2 * SESSION_BYTES:
            self._compact()
        offset = self.archive.tell()
        # Only publish the new baseline once the upload itself has been committed.
        try:
            _write_all(self.archive.fileno(), data)
            _write(self.root, name, data)
        except OSError:
            self.archive.seek(offset)
            self.archive.truncate()
            raise
        self.upload_id += 1
        self.files[name] = _Original(offset, len(data), 0o600, None, self.upload_id)
        self.size = size
        return True

    def restore(self) -> None:
        """Fit new exports to the balance, keeping small receipts, then restore earlier files."""
        current = {path: info for path, _, _, info in _inventory(self.root) if stat.S_ISREG(info.st_mode)}
        new = [(v.st_size, path) for path, v in current.items() if path not in self.files]
        # Count non-regular entries too. The old file sizes are already included in self.size.
        extra = _size(self.root) - sum(v.st_size for v in current.values())
        excess = self.size + extra + sum(size for size, _ in new) - SESSION_BYTES
        for size, path in sorted(new, reverse=True):
            if excess <= 0:
                break
            with _parent_folder(self.root, path) as (parent, name):
                now = os.stat(name, dir_fd=parent, follow_symlinks=False)
                if not os.path.samestat(now, current[path]) or now.st_ctime_ns != current[path].st_ctime_ns:
                    raise OSError("export changed during recovery")
                os.unlink(name, dir_fd=parent)
            excess -= size
        failed = False
        for path, item in self.files.items():
            now = current.get(path)
            if now and item.identity == _identity(now):
                continue
            try:
                with _parent_folder(self.root, path, create=True) as (parent, name):
                    with _publish(self.root, parent, name) as out:
                        _copy_bytes(self.archive.fileno(), out, item.offset, item.size)
                        os.fchmod(out, item.mode)
            except OSError:
                failed = True  # a path conflict must not prevent recovery of unrelated originals
        if failed or _size(self.root) > SESSION_BYTES:
            raise OSError("session still full after recovery")


def _recover(u: dict) -> bool:
    # Only called under the session upload lock. A transient I/O error must not discard the only backup.
    if pending := u.get("recovery"):
        try:
            pending.restore()
        except (OSError, RecursionError):
            return False
        u.pop("recovery").archive.close()
    return True


_RECOVERY_ERROR = {"ok": False, "error": "recovery_pending",
                   "message": "session file recovery is incomplete; no new operation started"}


def _listing(d: Path, before: dict[str, tuple[int, int]]) -> tuple[list[dict], dict]:
    """The plain files of the session folder (``changed``: written or rewritten since ``before`` was taken): those at
    its top, then those of its subfolders this run changed; and {"changed", "files"}: how many of the subfolders'
    files the run changed, of how many."""
    now = _snapshot(d)
    top = [n for n in sorted(now) if "/" not in n][:LIST_TOP]
    nested = [n for n in sorted(now) if "/" in n]
    moved = [n for n in nested if before.get(n) != now[n]]
    rows = [{"name": n, "bytes": now[n][0], "changed": before.get(n) != now[n]} for n in [*top, *moved[:LIST_NESTED]]]
    return rows, {"changed": len(moved), "files": len(nested)}


def _clip(b: bytes) -> tuple[str, bool]:
    s = b.decode("utf-8", "replace")
    return (s[: MAX_OUT // 2] + "\n…\n" + s[-MAX_OUT // 2 :], True) if len(s) > MAX_OUT else (s, False)


@contextmanager
def _publish(d: Path, fd: int, name: str):
    # Publish on the same volume, outside the session until the replacement is complete.
    with tempfile.TemporaryDirectory(dir=d.parent, prefix=".bird-upload-", ignore_cleanup_errors=True) as staging:
        pending = Path(staging) / "part"
        out = os.open(pending, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        try:
            yield out
            if ids := ids_for(d):
                os.fchown(out, *ids)
            os.fsync(out)
        finally:
            os.close(out)
        os.replace(pending, name, dst_dir_fd=fd)


def _write_all(out: int, data: bytes) -> None:
    view = memoryview(data)
    while view:
        written = os.write(out, view)
        if not written:
            raise OSError("file write made no progress")
        view = view[written:]


def _write(d: Path, name: str, data: bytes) -> None:
    """Publish a complete file in one rename, never opening the old file or following a link."""
    fd = os.open(d, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        with _publish(d, fd, name) as out:
            _write_all(out, data)
    finally:
        os.close(fd)


def put_file(session: str, name: str, data: bytes) -> dict:
    d = session_dir(session)
    # Check and commit one upload at a time in this session. Charge the size after replacement.
    u = usage(d.name)
    with u["uploads"]:
        if not _recover(u):
            return _RECOVERY_ERROR.copy()
        try:
            old = (d / name).lstat()
        except FileNotFoundError:
            old = None
        if old and stat.S_ISDIR(old.st_mode):
            return {"ok": False, "error": "bad_request", "message": "a folder has this name"}
        if _size(d, replacing=name) + len(data) > SESSION_BYTES:
            return {"ok": False, "error": "session_full", "message": "this session's folder is full"}
        try:
            if checkpoint := u.get("checkpoint"):
                if not checkpoint.upload(name, data):
                    return {"ok": False, "error": "session_full", "message": "this session's folder is full"}
            else:
                _write(d, name, data)
        except IsADirectoryError:
            return {"ok": False, "error": "bad_request", "message": "a folder has this name"}
    return {"ok": True, "name": name, "bytes": len(data)}


def get_file(session: str, name: str) -> dict:
    d = session_dir(session)
    try:
        fd = os.open(d / name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return {"ok": False, "error": "not_found", "message": "no such file in this session"}
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            return {"ok": False, "error": "not_found", "message": "no such file in this session"}
        if st.st_size > MAX_FILE:
            return {"ok": False, "error": "too_large", "message": f"the file is larger than {MAX_FILE // 1048576} MB"}
        chunks, left = [], st.st_size
        while left > 0:
            b = os.read(fd, min(left, 1 << 20))
            if not b:
                break
            chunks.append(b)
            left -= len(b)
    finally:
        os.close(fd)
    raw = b"".join(chunks)
    return {"ok": True, "name": name, "bytes": len(raw), "data": base64.b64encode(raw).decode("ascii")}


# How a Python program is started: as the main program, with its own line numbers in an error, and with the
# figures it left open and never saved written as figure-N.png (plt.show() draws nothing here:
# there is no screen). The pictures then come back like any file the run wrote.
_LAUNCH = r"""
import builtins, linecache, os, sys, warnings
# v5: what the session installed (pip, in its own folder) and the modules it wrote next to the program can be
# imported, AFTER the image's own libraries (a file named « json.py » never hides the real one)
_user = os.path.join(os.environ.get("PYTHONUSERBASE", ""), "lib", "python%d.%d" % sys.version_info[:2], "site-packages")
sys.path += [p for p in (_user, os.getcwd()) if os.path.isdir(p)]
_saved, _import = set(), builtins.__import__
def _watch(*a, **k):
    m = _import(*a, **k)
    fig = sys.modules.get("matplotlib.figure")
    if fig is not None and hasattr(fig, "Figure"):
        builtins.__import__ = _import
        _real = fig.Figure.savefig
        def savefig(self, *a, **k):
            _saved.add(id(self))
            return _real(self, *a, **k)
        fig.Figure.savefig = savefig
    return m
builtins.__import__ = _watch
def _figures():
    plt = sys.modules.get("matplotlib.pyplot")
    if plt is None: return
    try:
        k = 0
        for n in plt.get_fignums():
            f = plt.figure(n)
            if id(f) in _saved or not f.get_axes() or k >= 6: continue
            k += 1
            f.savefig("figure-%d.png" % k, dpi=130, bbox_inches="tight")
    except Exception as e:
        print("figures not saved: %s" % e, file=sys.stderr)
warnings.filterwarnings("ignore", message=".*non-interactive.*")
sys.argv = [".bird_run.py"]
_source = sys.stdin.buffer.read().decode("utf-8")
with open(os.devnull, "rb") as _empty:
    os.dup2(_empty.fileno(), 0)
linecache.cache[".bird_run.py"] = (len(_source), None, _source.splitlines(True), ".bird_run.py")
_code = compile(_source, ".bird_run.py", "exec")
try:
    exec(_code, {"__name__": "__main__", "__file__": ".bird_run.py"})
except SystemExit:
    _figures()
    raise
except BaseException:
    import traceback
    _t, _v, _tb = sys.exc_info()
    traceback.print_exception(_t, _v, _tb.tb_next)
    _figures()
    sys.exit(1)
_figures()
"""


def _kill(p) -> None:
    try:
        os.killpg(p.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        p.kill()


def _pump(p, timeout: float, on_chunk) -> tuple[bytes, bytes, bool]:
    """What ``communicate`` does, telling ``on_chunk(name, text)`` what the program prints as it comes (a few times
    a second, whole characters, STREAM_OUT of each stream at most): (stdout, stderr, timed out). The process group
    is killed at the deadline, and at once when ``on_chunk`` fails (the client went away: nobody waits)."""
    q: queue.Queue = queue.Queue()

    def read(name: str, pipe) -> None:
        try:
            while b := os.read(pipe.fileno(), 8192):
                q.put((name, b))
        except (OSError, ValueError):
            pass
        finally:
            q.put((name, None))

    for name, pipe in (("stdout", p.stdout), ("stderr", p.stderr)):
        threading.Thread(target=read, args=(name, pipe), daemon=True).start()
    keep = 4 * MAX_OUT  # bytes kept of each end of a stream: what _clip shows of it, and more
    bufs = {"stdout": bytearray(), "stderr": bytearray()}
    decode = {n: codecs.getincrementaldecoder("utf-8")("replace") for n in bufs}
    pending, sent = {n: "" for n in bufs}, {n: 0 for n in bufs}
    deadline, last, still_open, timed_out, listening = time.monotonic() + timeout, time.monotonic(), 2, False, True

    def flush() -> None:
        nonlocal listening
        for n in pending:
            text, pending[n] = pending[n][: STREAM_OUT - sent[n]], ""
            if not text or not listening:
                continue
            sent[n] += len(text)
            try:
                on_chunk(n, text)
            except OSError:
                listening = False
                _kill(p)

    while still_open:
        now = time.monotonic()
        if now >= deadline and not timed_out:
            timed_out = True
            _kill(p)
        if now >= deadline + 3:  # something of the run left its group and holds the pipes: not waited for
            break
        try:
            name, b = q.get(timeout=0.05)
        except queue.Empty:
            flush()
            continue
        if b is None:
            still_open -= 1
            continue
        buf = bufs[name]
        buf += b
        if len(buf) > 2 * keep + 65536:
            del buf[keep:-keep]
        pending[name] += decode[name].decode(b)
        if now - last >= 0.25 or len(pending[name]) >= 4096:  # else at the next pause of the program (50 ms)
            last = now
            flush()
    flush()
    if still_open:
        p.kill()
    p.wait()
    return bytes(bufs["stdout"]), bytes(bufs["stderr"]), timed_out


# ---------------------------------------------------------------- per-session accounting (v5)

_USAGE: dict[str, dict] = {}  # session folder name -> its run seconds, runs in progress, registry traffic, blocks
_USAGE_LOCK = threading.Lock()


def usage(name: str) -> dict:
    with _USAGE_LOCK:
        if name not in _USAGE:
            _USAGE[name] = {"runs": [], "running": 0, "up": 0, "down": 0, "opened": [], "blocked": "",
                            "uploads": threading.Lock()}
        return _USAGE[name]


def _log(line: str) -> None:
    sys.stderr.write(line + "\n")  # the operator's log: a session is named by 8 characters of its folder's hash


# ---------------------------------------------------------------- the gate to the package registries (v5, opt-in)


def _resolve(host: str) -> list[str]:
    try:
        return sorted({i[4][0] for i in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)}, key=lambda a: ":" in a)
    except OSError:
        return []


def _dial(address: str):
    """The connection to a registry, by the address just checked (never its name again: no second lookup)."""
    return socket.create_connection((address, 443), timeout=10)


def _public(address: str) -> bool:
    """An address on the Internet: never this machine, the host's private network, a link-local or reserved one (a
    registry name made to point inside, « DNS rebinding », goes nowhere)."""
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    return ip.is_global and not ip.is_multicast


class Gate:
    """The way out to the package registries for ONE run: a Unix socket in the session's folder, which the run's door
    (``_NETUP``, on the run's own loopback) reaches. Each connection must begin with ``CONNECT <host>:443``; the host
    must be one of PKG_HOSTS and resolve to public addresses only; the session's quotas (tunnels per minute, tunnels
    at once, bytes in and out) hold across its runs. Going over the outbound limit is abuse: every tunnel closes, the
    run is killed and the session stays blocked. Every tunnel, allowed or not, is logged and counted in the result."""

    def __init__(self, d: Path, on_abuse=None):
        self.d, self.name, self.path = d, d.name, str(d / ".bird_pkg.sock")
        self.on_abuse = on_abuse or (lambda: None)
        self.seen: dict[str, dict] = {}  # host -> {"up", "down", "tunnels", "denied"}: this run's traffic
        self.open: set = set()
        self.lock = threading.Lock()
        self.closed = False
        self.sock = None

    def start(self) -> bool:
        if len(self.path.encode()) > 100:  # a Unix socket's path is short: no gate rather than a wrong one
            return False
        try:
            os.unlink(self.path)
        except FileNotFoundError:
            pass
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.bind(self.path)
        os.chmod(self.path, 0o600)
        if ids_for(self.d):
            os.chown(self.path, *ids_for(self.d))
        s.listen(32)
        s.settimeout(0.3)
        self.sock = s
        threading.Thread(target=self._accept, daemon=True).start()
        return True

    def close(self) -> None:
        self.closed = True
        with self.lock:
            conns = list(self.open)
        for c in conns:
            _shut(c)
        if self.sock is not None:
            self.sock.close()
        try:
            os.unlink(self.path)
        except OSError:
            pass

    def summary(self) -> list[dict]:
        with self.lock:
            return [{"host": h, **v} for h, v in sorted(self.seen.items())][:12]

    def _accept(self) -> None:
        while not self.closed:
            try:
                c, _ = self.sock.accept()
            except TimeoutError:
                continue
            except OSError:
                return
            threading.Thread(target=self._tunnel, args=(c,), daemon=True).start()

    def _count(self, host: str, **kw) -> dict:
        with self.lock:
            row = self.seen.setdefault(host, {"up": 0, "down": 0, "tunnels": 0, "denied": 0})
            for k, v in kw.items():
                row[k] += v
            return row

    def _refuse(self, c, host: str, why: str) -> None:
        self._count(host[:80] or "?", denied=1)
        _log(f"pkg {self.name[:8]} DENIED {host[:80] or '?'} ({why})")
        text = (f"Bird Runner: {why}. Only the package registries are reachable from here "
                f"({', '.join(sorted(PKG_HOSTS))}), and only on port 443.\n").encode()  # fmt: skip
        try:
            c.sendall(b"HTTP/1.1 403 Forbidden\r\nContent-Type: text/plain\r\nConnection: close\r\n"
                      b"Content-Length: " + str(len(text)).encode() + b"\r\n\r\n" + text)  # fmt: skip
        except OSError:
            pass
        _shut(c)

    def abuse(self, why: str) -> None:
        u = usage(self.name)
        with _USAGE_LOCK:
            u["blocked"] = u["blocked"] or why
        _log(f"pkg {self.name[:8]} ABUSE {why}: tunnels closed, run killed, session blocked")
        with self.lock:
            conns = list(self.open)
        for c in conns:
            _shut(c)
        self.on_abuse()

    def _tunnel(self, c) -> None:
        c.settimeout(10)
        head = b""
        try:
            while b"\r\n\r\n" not in head and len(head) < 4096:
                b = c.recv(4096)
                if not b:
                    break
                head += b
        except OSError:
            return _shut(c)
        line = head.split(b"\r\n", 1)[0].decode("latin-1", "replace")
        m = re.fullmatch(r"CONNECT ([A-Za-z0-9.-]{1,253}):(\d{1,5}) HTTP/1\.[01]", line)
        host = m.group(1).lower().rstrip(".") if m else (line.split(" ")[1] if line.count(" ") >= 2 else "")[:80]
        u, now = usage(self.name), time.monotonic()
        with _USAGE_LOCK:
            u["opened"] = [t for t in u["opened"] if now - t < 60]
            why = ("this session is blocked: " + u["blocked"] if u["blocked"]
                   else "only HTTPS tunnels (CONNECT) go out" if not m
                   else "this host is not a package registry" if host not in PKG_HOSTS
                   else "only port 443 is open" if m.group(2) != "443"
                   else "too many connections this minute" if len(u["opened"]) >= PKG_RATE
                   else "too many connections at once" if len(self.open) >= PKG_OPEN
                   else "the download quota of this session is spent" if u["down"] >= PKG_DOWN
                   else "")  # fmt: skip
            if not why:
                u["opened"].append(now)
        if why:
            return self._refuse(c, host, why)
        addresses = _resolve(host)
        if not addresses or not all(_public(a) for a in addresses):
            return self._refuse(c, host, "the registry's name does not lead to a public address")
        try:
            out = _dial(addresses[0])
        except OSError:
            return self._refuse(c, host, "the registry did not answer")
        rest = head.split(b"\r\n\r\n", 1)[1] if b"\r\n\r\n" in head else b""
        with self.lock:
            self.open |= {c, out}
        self._count(host, tunnels=1)
        started, sent = time.monotonic(), [0, 0]
        try:
            c.sendall(b"HTTP/1.1 200 Connection established\r\n\r\n")
            if rest:
                out.sendall(rest)
            t = threading.Thread(target=self._pipe, args=(out, c, host, False, sent), daemon=True)
            t.start()
            self._pipe(c, out, host, True, sent)
            t.join(timeout=5)
        except OSError:
            pass
        finally:
            with self.lock:
                self.open -= {c, out}
            _shut(c)
            _shut(out)
        _log(f"pkg {self.name[:8]} {host}:443 up={sent[0]} down={sent[1]} {int((time.monotonic() - started) * 1000)}ms")

    def _pipe(self, a, b, host: str, outbound: bool, sent: list) -> None:
        """Bytes from ``a`` to ``b``, counted against the session's quotas (``outbound``: what the run sends out)."""
        a.settimeout(60)  # a tunnel silent for a minute is closed
        u = usage(self.name)
        try:
            while True:
                data = a.recv(65536)
                if not data:
                    break
                with _USAGE_LOCK:
                    if outbound:
                        u["up"] += len(data)
                        over = ("it sent more than a package download needs"
                                if u["up"] > PKG_UP or sent[0] + len(data) > PKG_TUNNEL_UP else "")  # fmt: skip
                    else:
                        u["down"] += len(data)
                        over = "download quota spent" if u["down"] > PKG_DOWN else ""
                sent[0 if outbound else 1] += len(data)
                self._count(host, **{"up" if outbound else "down": len(data)})
                if over and outbound:
                    return self.abuse(over)
                if over:
                    _log(f"pkg {self.name[:8]} QUOTA {host}: {over}")
                    break
                b.sendall(data)
        except OSError:
            pass
        _shut(b)


def _shut(s) -> None:
    try:
        s.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass
    try:
        s.close()
    except OSError:
        pass


PKG_ENV = {  # the run's environment when the gate is open: the tools find the door, nothing runs at install time
    "HTTPS_PROXY": f"http://127.0.0.1:{PKG_PORT}", "HTTP_PROXY": f"http://127.0.0.1:{PKG_PORT}",
    "https_proxy": f"http://127.0.0.1:{PKG_PORT}", "http_proxy": f"http://127.0.0.1:{PKG_PORT}",
    "NO_PROXY": "localhost,127.0.0.1,::1", "no_proxy": "localhost,127.0.0.1,::1",
    "PIP_ONLY_BINARY": ":all:",  # wheels only: no package's setup.py runs while installing
    "NPM_CONFIG_IGNORE_SCRIPTS": "true",  # no package's install script runs
    "NPM_CONFIG_REGISTRY": "https://registry.npmjs.org/", "NPM_CONFIG_AUDIT": "false", "NPM_CONFIG_FUND": "false",
    "NPM_CONFIG_UPDATE_NOTIFIER": "false", "PIP_DISABLE_PIP_VERSION_CHECK": "1", "PIP_NO_INPUT": "1",
    "PIP_ROOT_USER_ACTION": "ignore",  # « root » only inside the run's own namespace
}  # fmt: skip


def _env(d: Path, gate: bool) -> dict[str, str]:
    """The run's environment: nothing of the service's (no token, no platform variable); the session's own folder as
    home, its own installed tools first on the path."""
    # temporary files go to the run's own /tmp when it has one (Node.js's compile cache, a build's scratch), never
    # among the session's files
    env = {**ENV, "HOME": str(d), "TMPDIR": "/tmp" if SEPARATE else str(d), "PYTHONUSERBASE": str(d / ".local"),
           "NPM_CONFIG_PREFIX": str(d / ".local"), "NPM_CONFIG_CACHE": str(d / ".npm"),
           "PATH": f"{d}/.local/bin:{d}/node_modules/.bin:{ENV['PATH']}"}  # fmt: skip
    return {**env, **PKG_ENV} if gate else env


def execute(session: str, kind: str, code: str, timeout: float, on_chunk=None, join: str = "") -> dict:
    """``on_chunk(name, text)``: called with what the program prints while it runs ("stream": true). ``join``: the id
    of a running background task of the session, whose namespaces the run joins (v8)."""
    d = session_dir(session)
    u = usage(d.name)
    with _USAGE_LOCK:
        now = time.monotonic()
        u["runs"] = [(t, s) for t, s in u["runs"] if now - t < SESSION_WINDOW_S]
        used = sum(s for _, s in u["runs"])
        if used >= SESSION_RUN_S:
            return {"ok": False, "error": "session_quota",
                    "message": f"this session used its {SESSION_RUN_S:g} s of computing time for this hour"}  # fmt: skip
        if u["running"] >= SESSION_SLOTS:
            return {"ok": False, "error": "busy", "message": "this session already has runs in progress"}
        u["running"] += 1
        timeout = min(timeout, max(1.0, SESSION_RUN_S - used))
    result = None
    started = False
    try:
        into = join_prefix(d, join) if join and kind == "shell" else None
        if join and into is None:
            return {"ok": False, "error": "not_running", "message": "this background task is not running"}
        with u["uploads"]:
            if not _recover(u):
                return _RECOVERY_ERROR.copy()
            if u.get("overflow"):
                return {"ok": False, "error": "session_full", "message": "this session's folder is full"}
            # Never take a later snapshot of another command's half-written export.
            if "checkpoint" in u:
                try:
                    before = {path: _identity(info) for path, _, _, info in _project_files(d)}
                except _SessionFull:
                    return {"ok": False, "error": "session_full", "message": "this session's folder is full"}
            else:
                with _USAGE_LOCK:
                    _, checkpoint = _WARM.pop(d, (None, None))
                try:
                    checkpoint = checkpoint or _Checkpoint(d)
                    checkpoint.capture()
                    before = {path: item.identity for path, item in checkpoint.files.items()}
                    u["checkpoint"] = checkpoint
                except (OSError, RecursionError) as exc:
                    if checkpoint:
                        checkpoint.archive.close()
                    if isinstance(exc, _SessionFull):
                        return {"ok": False, "error": "session_full", "message": "this session's folder is full"}
                    return {"ok": False, "error": "checkpoint_failed",
                            "message": "could not preserve existing files; the command did not start"}
            initial_upload_id = u["checkpoint"].upload_id
        started = True
        result = _execute(d, u, kind, code, timeout, on_chunk, into)
        return result
    finally:
        with u["uploads"]:
            with _USAGE_LOCK:
                u["running"] -= 1
                last = not u["running"]
            if started and result is None and _size(d) > SESSION_BYTES:
                u["overflow"] = True  # interrupted output stream
            if result and result.get("ok") and not last and result.get("exit_code") == 0 and not result.get("timed_out"):
                try:
                    u["checkpoint"].confirm(before, initial_upload_id)
                except _SessionFull:
                    u["overflow"] = True
                    result.update(ok=False, error="session_full", message="check saved files before retrying any command")
                except (OSError, RecursionError):
                    result.update(ok=False, error="checkpoint_failed",
                                  message="command ran but concurrent changes could not be preserved; check saved files")
            if last and (checkpoint := u.pop("checkpoint", None)):
                if u.pop("overflow", False):
                    u["recovery"] = checkpoint
                    if not _recover(u) and result is not None:
                        result.update(ok=False, error="recovery_pending",
                                      message="command ran but session file recovery is incomplete; check saved files")
                else:
                    checkpoint.release()


def _execute(d: Path, u: dict, kind: str, code: str, timeout: float, on_chunk=None, into=None) -> dict:
    if kind == "python":
        # when the output is sent as it comes, a printed line is not held back until the program ends
        live = "import sys\nsys.stdout.reconfigure(line_buffering=True)\n" if on_chunk else ""
        cmd = [sys.executable, "-I", "-X", "utf8", "-c", live + _LAUNCH]
    elif kind == "check":  # v6: the page check (``code``: its input file in the session folder); never via /v1/exec
        cmd = [NODE, str(CHECK_JS), code]
    elif kind == "look":  # v7: the look at a site (``code``: its input file in the session folder); never via /v1/exec
        cmd = [NODE, str(LOOK_JS), code]
    else:
        cmd = ["/bin/sh", "-c", code]
    holder: list = []
    gate = (Gate(d, on_abuse=lambda: holder and _kill(holder[0]))
            if PACKAGES and SEPARATE and not u["blocked"] and kind not in ("check", "look") else None)  # fmt: skip
    if into is not None:
        gate = None  # a run inside a background task: the task's own namespaces (and its gate, if it has one)
    if gate is not None and not gate.start():
        gate = None
    wrap = (([*SEPARATE, "/bin/sh", "-c", _SEPARATE, "sh", *_separate_args(d, gate.path if gate else "-")]
             if SEPARATE else NO_NET) if into is None else into)  # fmt: skip
    started, before = time.monotonic(), _snapshot(d)
    timed_out = False
    try:
        env = {**_env(d, gate is not None), **(_check_env(d) if kind in ("check", "look") else {})}
        # A private anonymous file per launch. Concurrent programs can neither overwrite each other's
        # source nor leave it in the project on timeout. Even large scripts stay off the command line.
        with (tempfile.TemporaryFile(dir=d) if kind == "python" else nullcontext(subprocess.DEVNULL)) as source:
            if kind == "python":
                source.write(code.encode("utf-8"))
                source.seek(0)
            p = subprocess.Popen([*wrap, *cmd], cwd=d, env=env,
                                 stdin=source, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                 start_new_session=True, preexec_fn=_limits_for(ids_for(d), kind in ("check", "look"), bool(into)))  # fmt: skip
        holder.append(p)
        try:
            if on_chunk is not None:
                out, err, timed_out = _pump(p, timeout, on_chunk)
            else:
                out, err = p.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                p.kill()
            out, err = p.communicate()
        finally:
            try:
                os.killpg(p.pid, signal.SIGKILL)  # whatever the command left running in the background
            except (ProcessLookupError, PermissionError):
                pass
    finally:
        if gate is not None:
            gate.close()
        with _USAGE_LOCK:
            u["runs"].append((time.monotonic(), time.monotonic() - started))
    so, t1 = _clip(out)
    se, t2 = _clip(err)
    with u["uploads"]:
        if _size(d) > SESSION_BYTES:
            u["overflow"] = True
        if u.get("overflow"):
            # The session is shared. Preserve the actual exit status without
            # certifying a missing output or blaming an unrelated command.
            return {"ok": False, "error": "session_full", "exit_code": p.returncode, "timed_out": timed_out,
                    "message": "the session exceeded its file quota; check saved files before retrying any command"}
    files, nested = _listing(d, before)
    got = {"ok": True, "exit_code": p.returncode, "stdout": so, "stderr": se, "timed_out": timed_out,
           "truncated": t1 or t2, "duration_ms": int((time.monotonic() - started) * 1000), "files": files,
           "nested": nested, "network": NETWORK, "loopback": bool(SEPARATE), "packages": gate is not None}  # fmt: skip
    if gate is not None:
        got["egress"] = gate.summary()
    if u["blocked"]:
        got["blocked"] = u["blocked"]
    return got


# ---------------------------------------------------------------- background tasks (v8)
# A long command (a dev server, a long test suite, a build) started now and read later, page by page, while the
# session's other runs go on (idea from Kimi Code's background tasks, MIT: start, read the new output, stop). Its
# output is kept here, in memory (its end past BG_KEEP), never in the session's folder; it runs in the same sandbox
# as a run (namespaces, uid, limits) and counts in the session's computing time. A run of the same session may ask
# to « join » a running task: it then runs inside the task's own namespaces (its loopback, where the server the
# task started answers; its /tmp), and nowhere else.

BG_MAX_S = float(os.environ.get("RUNNER_BG_MAX_S", "900"))  # the longest a background task may run
BG_PER_SESSION = int(os.environ.get("RUNNER_BG_PER_SESSION", "3"))  # running at the same time, per session
BG_KEEP = int(os.environ.get("RUNNER_BG_KEEP_KB", "1024")) * 1024  # bytes of a task's output kept (its end)
BG_PAGE = 64_000  # bytes of output one read gives at most
BG_ID = re.compile(r"b[0-9a-f]{8}")
# a run joins a task's namespaces only when this service is root: it enters them itself, then becomes the session's
# user (entering the task's nested user namespace would leave it without the right to its network namespace)
JOIN = os.geteuid() == 0 and bool(shutil.which("nsenter"))


class BgTask:
    """One background task: its process, its output (stdout and stderr together, in order), its state."""

    def __init__(self, d: Path, u: dict, code: str, timeout: float):
        self.d, self.u, self.code, self.timeout = d, u, code, timeout
        self.id = "b" + os.urandom(4).hex()
        self.buf, self.base = bytearray(), 0  # the bytes kept, and how many were dropped before them
        self.lock = threading.Lock()
        self.status, self.exit_code = "running", None  # running | done | stopped | timed_out
        self.started = time.monotonic()
        self.ended: float | None = None
        self.gate = None
        self.p = None

    def start(self) -> None:
        holder: list = []
        gate = (Gate(self.d, on_abuse=lambda: holder and _kill(holder[0]))
                if PACKAGES and SEPARATE and not self.u["blocked"] else None)  # fmt: skip
        if gate is not None and not gate.start():
            gate = None
        self.gate = gate
        wrap = ([*SEPARATE, "/bin/sh", "-c", _SEPARATE, "sh", *_separate_args(self.d, gate.path if gate else "-")]
                if SEPARATE else NO_NET)  # fmt: skip
        self.p = subprocess.Popen([*wrap, "/bin/sh", "-c", self.code], cwd=self.d, env=_env(self.d, gate is not None),
                                  stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                  start_new_session=True, preexec_fn=_limits_for(ids_for(self.d)))  # fmt: skip
        holder.append(self.p)
        threading.Thread(target=self._read, daemon=True).start()
        threading.Thread(target=self._watch, daemon=True).start()

    def _read(self) -> None:
        fd = self.p.stdout.fileno()
        while True:
            try:
                b = os.read(fd, 65536)
            except OSError:
                break
            if not b:
                break
            with self.lock:
                self.buf += b
                if len(self.buf) > BG_KEEP:
                    cut = len(self.buf) - BG_KEEP
                    del self.buf[:cut]
                    self.base += cut

    def _watch(self) -> None:
        try:
            code = self.p.wait(timeout=max(0.1, self.started + self.timeout - time.monotonic()))
        except subprocess.TimeoutExpired:
            self._end("timed_out")
            code = self.p.wait()
        time.sleep(0.2)  # what it printed last is read before the end is told
        with self.lock:
            if self.status == "running":
                self.exit_code = code
        self._end("done")
        try:
            os.killpg(self.p.pid, signal.SIGKILL)  # whatever it left running holds no pipe, no port
        except (ProcessLookupError, PermissionError):
            pass

    def _end(self, status: str) -> None:
        with self.lock:
            if self.status != "running":
                return
            self.status, self.ended = status, time.monotonic()
        if status != "done":
            _kill(self.p)
        if self.gate is not None:
            self.gate.close()
        with _USAGE_LOCK:
            self.u["runs"].append((time.monotonic(), self.ended - self.started))
            self.u["bg"] = max(0, self.u.get("bg", 0) - 1)

    def stop(self) -> None:
        self._end("stopped")

    def view(self, offset: int | None = None, limit: int = BG_PAGE) -> dict:
        """The task's state and its output from ``offset`` (bytes since its start; None: its last ``limit`` bytes)."""
        with self.lock:
            base, size = self.base, self.base + len(self.buf)
            start = max(base, size - limit) if offset is None else max(base, min(int(offset), size))
            # At an explicit cursor, allow one complete character to fit even in a 1–3 byte request.
            span = max(4, limit) if offset is not None and limit else limit
            chunk = bytes(self.buf[start - base : start - base + span])
            status, code, ended = self.status, self.exit_code, self.ended
        # Only the actual end of a finished stream is final. Count source bytes, even for invalid
        # input or a literal replacement character. A partial live character waits for more data.
        n = min(limit, len(chunk))
        while True:
            text, used = codecs.utf_8_decode(chunk[:n], "replace", status != "running" and start + n == size)
            if used or n == len(chunk):
                break
            n += 1
        if used > limit and len(text) > 1:
            # A malformed prefix was followed by a separate byte. Leave it for the next read.
            text, used = text[:1], used - len(text) + 1
        return {"ok": True, "id": self.id, "status": status, "exit_code": code, "text": text, "offset": start,
                "next": start + used, "size": size, "dropped": base,
                "duration_ms": int(((ended or time.monotonic()) - self.started) * 1000)}  # fmt: skip

    def inside(self) -> int | None:
        """The host pid of a process inside the task's namespaces, while it runs (None: it does not run)."""
        if self.status != "running" or self.p is None:
            return None
        if not SEPARATE:
            return self.p.pid  # « unshare --net » runs the command itself in the new namespace (no --fork)
        try:
            kids = Path(f"/proc/{self.p.pid}/task/{self.p.pid}/children").read_text().split()
        except OSError:
            return None
        return int(kids[0]) if kids else None


_BG: dict[str, dict[str, BgTask]] = {}  # session folder name -> its tasks by id
_BG_LOCK = threading.Lock()


def _session_name(session: str) -> str:
    return hashlib.sha256(("bird-runner:" + session).encode()).hexdigest()[:32]


def bg_start(session: str, code: str, timeout: float) -> dict:
    d = session_dir(session)
    u = usage(d.name)
    with u["uploads"]:
        if not _recover(u):
            return _RECOVERY_ERROR.copy()
        if _size(d) > SESSION_BYTES:
            return {"ok": False, "error": "session_full", "message": "this session's folder is full"}
    with _USAGE_LOCK:
        now = time.monotonic()
        u["runs"] = [(t, s) for t, s in u["runs"] if now - t < SESSION_WINDOW_S]
        used = sum(s for _, s in u["runs"])
        if used >= SESSION_RUN_S:
            return {"ok": False, "error": "session_quota",
                    "message": f"this session used its {SESSION_RUN_S:g} s of computing time for this hour"}  # fmt: skip
        if u.get("bg", 0) >= BG_PER_SESSION:
            return {"ok": False, "error": "bg_full",
                    "message": f"this session already has {BG_PER_SESSION} background tasks running"}  # fmt: skip
        u["bg"] = u.get("bg", 0) + 1
        timeout = min(timeout, BG_MAX_S, max(1.0, SESSION_RUN_S - used))
    task = BgTask(d, u, code, timeout)
    try:
        task.start()
    except OSError:
        with _USAGE_LOCK:
            u["bg"] = max(0, u.get("bg", 0) - 1)
        raise
    with _BG_LOCK:
        tasks = _BG.setdefault(d.name, {})
        done = [k for k, t in tasks.items() if t.status != "running"]
        for k in done[: max(0, len(tasks) - 16)]:
            tasks.pop(k, None)  # the oldest finished ones, past 16
        tasks[task.id] = task
    return {"ok": True, "id": task.id, "status": "running", "timeout_s": timeout}


def bg_task(session: str, tid: str) -> BgTask | None:
    with _BG_LOCK:
        return _BG.get(_session_name(session), {}).get(tid) if BG_ID.fullmatch(tid or "") else None


def bg_request(session: str, req: dict) -> dict:
    """POST /v1/bg: {"action": "start", "code", "timeout"} | {"action": "read", "id", "offset"?, "limit"?} |
    {"action": "stop", "id"} | {"action": "list"}."""
    action = req.get("action")
    if action == "start":
        return bg_start(session, str(req["code"]), min(max(float(req.get("timeout", 600)), 1.0), BG_MAX_S))
    if action == "list":
        with _BG_LOCK:
            tasks = list(_BG.get(_session_name(session), {}).values())
        rows = [{k: v[k] for k in ("id", "status", "exit_code", "size", "duration_ms")}
                for v in (t.view(limit=0) for t in tasks)]  # fmt: skip
        return {"ok": True, "tasks": rows}
    task = bg_task(session, str(req.get("id") or ""))
    if task is None:
        return {"ok": False, "error": "not_found", "message": "no such background task in this session"}
    if action == "stop":
        task.stop()
        return task.view(limit=0)
    off = req.get("offset")
    off = int(off) if isinstance(off, int) and not isinstance(off, bool) and off >= 0 else None
    lim = req.get("limit")
    lim = min(BG_PAGE, int(lim)) if isinstance(lim, int) and not isinstance(lim, bool) and lim >= 0 else BG_PAGE
    return task.view(off, lim)


def join_prefix(d: Path, tid: str) -> list[str] | None:
    """The prefix that runs a command inside the namespaces of the session's running task ``tid``: [] when the runs
    have no namespace of their own (nothing to join); None when the task does not run."""
    with _BG_LOCK:
        task = _BG.get(d.name, {}).get(tid) if BG_ID.fullmatch(tid or "") else None
    pid = task.inside() if task is not None else None
    if pid is None or (NO_NET and not JOIN):
        return None
    if not NO_NET:
        return []
    # entered by this service (root: JOIN), then the session's own uid; the command itself in a user namespace of
    # its own, like a run's program (it may not undo the mounts that hide the other sessions)
    ids = ids_for(d)
    who = ["-S", str(ids[0]), "-G", str(ids[1])] if ids else []
    return [shutil.which("nsenter") or "nsenter", "-t", str(pid), "-n", *(["-m", "-p"] if SEPARATE else []), *who,
            "--", "/bin/sh", "-c", 'cd "$1" && shift && exec unshare --user --map-root-user -- "$@"', "sh", str(d)]  # fmt: skip


def bg_janitor() -> None:
    """The tasks of a session folder gone (its TTL) stopped and forgotten; finished tasks forgotten after the TTL."""
    now = time.monotonic()
    with _BG_LOCK:
        items = [(name, dict(tasks)) for name, tasks in _BG.items()]
    for name, tasks in items:
        gone = not (ROOT / name).is_dir()
        for tid, t in tasks.items():
            if gone and t.status == "running":
                t.stop()
            if gone or (t.ended is not None and now - t.ended > SESSION_TTL):
                with _BG_LOCK:
                    _BG.get(name, {}).pop(tid, None)
        with _BG_LOCK:
            if not _BG.get(name, True):
                _BG.pop(name, None)


# ---------------------------------------------------------------- the page check (v6)


def _three_version() -> str:
    try:
        m = re.search(r'THREE_VERSION\s*=\s*"([\w.-]{1,20})"', (WEB / "vendor" / "three" / "manifest.js").read_text())
    except OSError:
        return ""
    return m.group(1) if m else ""


def _browser_ready() -> bool:
    """Chromium, its driver, the checker and node are all on this machine (the page check is then offered)."""
    return bool(NODE) and CHECK_JS.is_file() and os.access(CHROMIUM, os.X_OK) and Path(PLAYWRIGHT).is_dir() \
        and (WEB / "vendor" / "three" / "manifest.js").is_file()  # fmt: skip


BROWSER = _browser_ready()
LOOK = BROWSER and LOOK_JS.is_file()
THREE_VERSION = _three_version()
try:  # written by the image's build (« Chromium 143.0.7499.109 built on Debian … »)
    CHROMIUM_VERSION = (HERE / "chromium-version.txt").read_text()[:80].strip()
except OSError:
    CHROMIUM_VERSION = ""


def _check_env(d: Path) -> dict[str, str]:
    """What the checker needs beside the run's environment: where the browser, its driver and Bird's libraries are;
    the browser's profile, caches and home in the run's own /tmp (never among the session's files)."""
    tmp = "/tmp" if SEPARATE else str(d / ".bird_check_tmp")
    if not SEPARATE:
        os.makedirs(tmp, exist_ok=True)
        if ids_for(d):
            os.chown(tmp, *ids_for(d))
    return {"BIRD_CHROMIUM": CHROMIUM, "BIRD_PLAYWRIGHT": PLAYWRIGHT, "BIRD_WEB": str(WEB), "HOME": tmp, "TMPDIR": tmp,
            "XDG_CONFIG_HOME": tmp, "XDG_CACHE_HOME": tmp, "XDG_DATA_HOME": tmp, "FONTCONFIG_PATH": "/etc/fonts"}  # fmt: skip


CHECK_INPUT = ".bird_check.json"
CHECK_IMAGES = ".bird_check_images.json"  # v7: the checker's pictures, beside its input (stdout keeps 64 000 chars)
CHECK_IMAGES_BYTES = 2_000_000


def _text(v, cap: int) -> str:
    if not isinstance(v, str) or len(v) > cap:
        raise ValueError
    return v


# v10: acceptance checks (check_page.cjs ``acceptOne``). The model that wrote the page states them; here they are
# data with a fixed shape: a verb out of four, a key name, short strings. Nothing in them is run as code: a target is
# looked up in the page (a CSS selector or a visible name), inside the session's sandbox like the page itself.
ACCEPT_MAX = 6
ACCEPT_STEPS = 8
_KEY = re.compile(r"[A-Za-z0-9]|F[0-9]{1,2}|Arrow(?:Up|Down|Left|Right)|Enter|Space|Escape|Tab|Backspace|Delete|Home|End|"
                  r"PageUp|PageDown|Shift|Control|Alt|Key[A-Z]|Digit[0-9]|[-+=,./;'\[\]]")


_PAGE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_./-]{0,79}\.html?")  # a page of the document a check plays on (a file name, never an address)


def accept_request(raw) -> list[dict]:
    """``accept`` of a check request, every field checked (ValueError: refused)."""
    if raw is None:
        return []
    if not isinstance(raw, list) or len(raw) > ACCEPT_MAX:
        raise ValueError
    out = []
    for c in raw:
        if not isinstance(c, dict) or set(c) - {"name", "steps", "expect", "page"}:
            raise ValueError
        page = c.get("page", "")
        if not isinstance(page, str) or (page and not _PAGE.fullmatch(page)) or ".." in page:
            raise ValueError
        steps = c.get("steps") or []
        if not isinstance(steps, list) or len(steps) > ACCEPT_STEPS:
            raise ValueError
        clean = []
        for st in steps:
            if not isinstance(st, dict) or st.get("do") not in ("press", "click", "type", "wait"):
                raise ValueError
            if st["do"] == "press":
                key = "Space" if st.get("key") == " " else st.get("key")
                times = st.get("times", 1)
                if not isinstance(key, str) or not _KEY.fullmatch(key) or isinstance(times, bool) \
                        or not isinstance(times, int) or not 1 <= times <= 20:  # fmt: skip
                    raise ValueError
                clean.append({"do": "press", "key": key, "times": times})
            elif st["do"] == "wait":
                ms = st.get("ms", 300)
                if isinstance(ms, bool) or not isinstance(ms, int) or not 0 <= ms <= 1500:
                    raise ValueError
                clean.append({"do": "wait", "ms": ms})
            else:
                step = {"do": st["do"], "target": _text(st.get("target", ""), 120)}
                if st["do"] == "type":
                    step["text"] = _text(st.get("text", ""), 200)
                    if not isinstance(st.get("enter", False), bool):
                        raise ValueError
                    step["enter"] = bool(st.get("enter", False))
                elif not step["target"].strip():
                    raise ValueError
                clean.append(step)
        ex = c.get("expect") or {}
        if not isinstance(ex, dict) or set(ex) - {"text", "gone", "changed", "moving"} \
                or not isinstance(ex.get("changed", False), bool) or not isinstance(ex.get("moving", False), bool):
            raise ValueError
        expect = {k: _text(ex[k], 120) for k in ("text", "gone") if ex.get(k)}
        if ex.get("changed"):
            expect["changed"] = True
        if "moving" in ex:
            expect["moving"] = ex["moving"]
        out.append({"name": _text(c.get("name", ""), 80), "steps": clean, "expect": expect, **({"page": page} if page else {})})
    return out


def check_request(req: dict) -> dict:
    """The checker's input from a request, every field checked (ValueError: refused). The page's files are data: the
    bundler that reads them and the frame that runs them are Bird's own, sent with each check, so the page is built
    exactly as the preview builds it."""
    doc = req["doc"]
    if not isinstance(doc, dict) or not isinstance(doc.get("code"), dict):
        raise ValueError
    files = doc["code"].get("files")
    if not isinstance(files, list) or not 1 <= len(files) <= 60:
        raise ValueError
    for f in files:
        # names are keys of the page's files (never paths on this machine: nothing is written under them), plain
        # all the same: folders of plain names, no « .. », no absolute path
        parts = str(f.get("name", "")).split("/") if isinstance(f, dict) else [""]
        if len(parts) > 4 or any(not NAME.fullmatch(x) for x in parts):
            raise ValueError
        _text(f.get("text", ""), 1_000_000)
    bundler = req.get("bundler") or {}
    if not isinstance(bundler, dict) or set(bundler) - {"canvas-code.js", "canvas-vendor.js", "manifest.js"}:
        raise ValueError
    for v in bundler.values():
        _text(v, 300_000)
    frame = req["frame"]
    if not isinstance(frame, dict):
        raise ValueError
    widths = req.get("widths") or [360, 1280]
    if not isinstance(widths, list) or not 1 <= len(widths) <= 3 or any(w not in CHECK_WIDTHS for w in widths):
        raise ValueError
    shot = req.get("shot") or 0
    if shot not in (0, *CHECK_WIDTHS):
        raise ValueError
    shots = req.get("shots") or []  # v7: screenshots for the model, one per width (a subset of the checked widths)
    if not isinstance(shots, list) or len(shots) > 3 or any(w not in widths for w in shots):
        raise ValueError
    dark = req.get("dark", False)
    after_shot = req.get("after_shot", False)
    if not isinstance(dark, bool) or not isinstance(after_shot, bool):
        raise ValueError
    timeout = min(max(float(req.get("timeout", CHECK_S)), 3.0), CHECK_S)
    return {"doc": {"kind": "code", "code": {"files": [{"name": str(f["name"]), "text": str(f.get("text", ""))}
                                                       for f in files]}},
            "bundler": {k: str(v) for k, v in bundler.items()},
            "frame": {"html": _text(frame.get("html"), 100_000), "csp": _text(frame.get("csp"), 4_000)},
            "widths": [int(w) for w in widths], "shot": int(shot), "clicks": req.get("clicks") is not False,
            "shots": sorted({int(w) for w in shots}), "dark": dark and bool(shots),
            **({"after_shot": True} if after_shot and 1280 in shots else {}),
            "accept": accept_request(req.get("accept")),
            "budget_s": max(3.0, timeout - 1.0)}  # fmt: skip


def check_page(session: str, spec: dict) -> dict:
    """One check of a page (``spec``: ``check_request``'s), in the session's sandbox, counted in its computing time:
    {"ok", "rendered", "widths", "errors", "csp_blocked", "clicks", "shot", "duration_ms", "timed_out"...}."""
    if not BROWSER:
        return {"ok": False, "error": "no_browser", "message": "this runner has no browser for page checks"}
    return _browser_job(session, spec, look=False)


def _browser_job(session: str, spec: dict, *, look: bool) -> dict:
    """Reserve this session's browser files from the first write through the final cleanup.

    Both tools use the same Chromium scratch directory. Never wait behind a running check,
    replay its actions or tie up the other sessions' slots. A refusal costs no check.
    """
    d = session_dir(session)
    u = usage(d.name)
    paths = (LOOK_INPUT, LOOK_OUTPUT) if look else (CHECK_INPUT, CHECK_IMAGES)
    with _USAGE_LOCK:
        if u.get("browser_active"):
            return {"ok": False, "error": "busy", "message": "this session already has a browser check in progress"}
        now = time.monotonic()
        u["checks"] = [t for t in u.get("checks", ()) if now - t < 60]
        if len(u["checks"]) >= CHECK_RATE:
            return {"ok": False, "error": "busy", "message": "too many page checks this minute"}
        u["checks"].append(now)
        u["browser_active"] = True
    try:
        return _look(session, spec, d) if look else _check(session, spec, d)
    finally:
        try:
            for name in paths:
                try:
                    os.unlink(d / name)
                except OSError:
                    pass
            shutil.rmtree(d / ".bird_check_tmp", ignore_errors=True)
        finally:
            with _USAGE_LOCK:
                u.pop("browser_active", None)


def _check(session: str, spec: dict, d: Path) -> dict:
    try:
        os.unlink(d / CHECK_IMAGES)  # never one left by an earlier check
    except OSError:
        pass
    _write(d, CHECK_INPUT, json.dumps({**spec, "images_to": CHECK_IMAGES}, ensure_ascii=False).encode("utf-8"))
    got = execute(session, "check", CHECK_INPUT, spec["budget_s"] + 1.0)
    if not got.get("ok"):
        return got
    images = _check_images(d)
    line = next((x for x in reversed(got.get("stdout", "").splitlines()) if x.strip().startswith("{")), "")
    try:
        out = json.loads(line) if line else None
    except ValueError:
        out = None
    if not isinstance(out, dict):
        # killed at the deadline before it could answer: the page kept the browser busy (an endless loop)
        if got.get("timed_out"):
            return {"ok": True, "timed_out": True, "rendered": False, "widths": {}, "errors": [], "errors_total": 0,
                    "csp_blocked": [], "clicks": {"tried": 0, "clicked": 0, "errors": 0}, "shot": None, "shots": [],
                    "duration_ms": got.get("duration_ms"), "three": THREE_VERSION}  # fmt: skip
        return {"ok": False, "error": "check_failed", "message": (got.get("stderr") or "")[-200:]}
    if got.get("timed_out"):
        out["timed_out"] = True  # a partial line cannot overrule the process deadline
    out["duration_ms"] = got.get("duration_ms", out.get("duration_ms"))
    out["three"] = THREE_VERSION
    out.pop("images_file", None)
    out["shot"] = images.get("shot") if isinstance(images.get("shot"), dict) else None
    out["shots"] = [x for x in images.get("shots") or [] if isinstance(x, dict)][:4] if spec.get("shots") else []
    return out


def look_request(req: dict) -> dict:
    """The look's input from a request, every field checked (ValueError: refused). The page is data: drawn with its
    scripts off, under a CSP that allows only its inline styles, never given a network."""
    html = _text(req.get("html"), MAX_LOOK_BODY)
    if not html.strip():
        raise ValueError
    widths = req.get("widths") or [360, 1280]
    if not isinstance(widths, list) or not 1 <= len(widths) <= 2 or any(w not in LOOK_WIDTHS for w in widths):
        raise ValueError
    timeout = min(max(float(req.get("timeout", CHECK_S)), 3.0), CHECK_S)
    quality = int(req.get("quality") or 70)
    if not 30 <= quality <= 90:
        raise ValueError
    return {"html": html, "widths": [int(w) for w in widths], "quality": quality, "budget_s": max(3.0, timeout - 1.0)}


LOOK_INPUT = ".bird_look.json"
LOOK_OUTPUT = LOOK_INPUT + ".out"  # written by look_site.cjs: its screenshots are larger than what stdout keeps
MAX_LOOK_OUT = 4_000_000  # bytes of that answer read back (three JPEGs of 900 kB at most, and the facts)


def _read(d: Path, name: str, cap: int) -> bytes | None:
    """The plain file ``name`` of the session folder (never through a link), at most ``cap`` bytes, or None."""
    fd = os.open(d, os.O_RDONLY | os.O_DIRECTORY)
    try:
        try:
            f = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
        except OSError:
            return None
        try:
            st = os.fstat(f)
            if not stat.S_ISREG(st.st_mode) or st.st_size > cap:
                return None
            chunks, left = [], cap + 1
            while left > 0:
                b = os.read(f, min(1 << 20, left))
                if not b:
                    break
                chunks.append(b)
                left -= len(b)
            data = b"".join(chunks)
            return data if len(data) <= cap else None
        finally:
            os.close(f)
    finally:
        os.close(fd)


def look_site(session: str, spec: dict) -> dict:
    """One look at a fetched page (``spec``: ``look_request``'s), in the session's sandbox, counted in its computing
    time and in its page checks of the minute: {"ok", "widths", "shots", "facts", "timed_out", "duration_ms"}."""
    if not LOOK:
        return {"ok": False, "error": "no_browser", "message": "this runner has no browser to look at a site"}
    return _browser_job(session, spec, look=True)


def _look(session: str, spec: dict, d: Path) -> dict:
    _write(d, LOOK_INPUT, json.dumps(spec, ensure_ascii=False).encode("utf-8"))
    _write(d, LOOK_OUTPUT, b"")  # never an answer left there before this look
    got = execute(session, "look", LOOK_INPUT, spec["budget_s"] + 1.0)
    if not got.get("ok"):
        return got
    line = next((x for x in reversed(got.get("stdout", "").splitlines()) if x.strip().startswith("{")), "")
    try:
        out = json.loads(line) if line else None
        if isinstance(out, dict) and out.get("file") is True:
            raw = _read(d, LOOK_OUTPUT, MAX_LOOK_OUT)
            out = json.loads(raw.decode("utf-8")) if raw else None
    except ValueError:
        out = None
    if not isinstance(out, dict):
        if got.get("timed_out"):
            return {"ok": True, "timed_out": True, "widths": {}, "shots": {}, "facts": None,
                    "duration_ms": got.get("duration_ms")}  # fmt: skip
        return {"ok": False, "error": "look_failed", "message": (got.get("stderr") or "")[-200:]}
    if got.get("timed_out"):
        out["timed_out"] = True
    out["duration_ms"] = got.get("duration_ms", out.get("duration_ms"))
    return out


def _check_images(d: Path) -> dict:
    """The pictures the checker wrote beside its input (a plain file, never followed through a link, 2 MB at
    most), or {}."""
    try:
        fd = os.open(d / CHECK_IMAGES, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return {}
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_size > CHECK_IMAGES_BYTES:
            return {}
        raw = b""
        while len(raw) < st.st_size:
            b = os.read(fd, 1 << 20)
            if not b:
                break
            raw += b
    finally:
        os.close(fd)
    try:
        got = json.loads(raw.decode("utf-8"))
    except ValueError:
        return {}
    return got if isinstance(got, dict) else {}


def _expire_sessions(now: float) -> None:
    with _USAGE_LOCK:
        for d, (saved, _) in list(_WARM.items()):
            if time.monotonic() - saved >= 60:
                _WARM.pop(d)[1].archive.close()
    for d in ROOT.iterdir():
        if d.name.startswith(".") or not d.is_dir() or now - d.stat().st_mtime <= SESSION_TTL:
            continue
        # Detach an idle project atomically. Never remove an active run or a private staging directory.
        with _USAGE_LOCK:
            u = _USAGE.get(d.name)
            if u and (u["running"] or u.get("browser_active") or u.get("bg") or u["uploads"].locked()):
                continue
            if now - d.stat().st_mtime <= SESSION_TTL:
                continue
            trash = ROOT / (".expired-" + os.urandom(16).hex())
            d.rename(trash)
            _USAGE.pop(d.name, None)
            if d in _WARM:
                _WARM.pop(d)[1].archive.close()
            if u and "recovery" in u:
                u.pop("recovery").archive.close()
        shutil.rmtree(trash, ignore_errors=True)


def janitor() -> None:
    while True:
        time.sleep(60)
        bg_janitor()
        try:
            _expire_sessions(time.time())
        except OSError:
            pass


def _check_event(status: int, started: float, body: dict, actions: tuple[bool, ...]) -> str:
    """Fixed aggregate only. No request values, session keys, page messages or error text."""
    def count(value):
        return value if type(value) is int and 0 <= value <= 10000 else 0

    widths = body.get("widths")
    measured = 0
    if isinstance(widths, dict):
        for width in CHECK_WIDTHS:
            row = widths.get(str(width))
            if isinstance(row, dict) and type(row.get("rendered")) is bool and not row.get("error"):
                measured += 1
    clicks = body.get("clicks") if isinstance(body.get("clicks"), dict) else {}
    errors = len(body["errors"]) if isinstance(body.get("errors"), list) else 0
    errors = max(errors, count(body.get("errors_total")), count(clicks.get("errors")))
    timeout = body.get("timed_out") is True
    ran = 0
    # Each 'ran' is a scenario started, not a count of individual keystrokes or planned steps.
    # Exclude passive baselines. Generic clicks are counted separately, only when completed.
    if isinstance(body.get("accept"), list):
        for action, row in zip(actions, body["accept"], strict=False):
            if isinstance(row, dict):
                timeout |= row.get("timeout") is True
                ran += action and row.get("ran") is True
    return json.dumps({"event": "check_page", "status": status, "ms": int((time.monotonic() - started) * 1000),
                       "widths": measured, "timeout": timeout, "action_checks": ran,
                       "clicks": count(clicks.get("clicked")), "js_errors": errors}, separators=(",", ":"))


class Handler(BaseHTTPRequestHandler):
    server_version = "BirdRunner/2"
    timeout = 30  # seconds a client may stay silent on its connection

    def log_message(self, fmt, *args):  # one line per request, never a body, never the token
        if self.command == "POST" and self.path == "/v1/check-page":
            return  # the aggregate below replaces the usual access line
        sys.stderr.write(f"{self.command} {self.path.split('?')[0]} {args[1] if len(args) > 1 else ''}\n")

    def _send(self, status: int, body: dict) -> None:
        if (started := getattr(self, "_check_started", None)) is not None:
            self._check_started = None  # a broken connection can cause a second _send
            _log(_check_event(status, started, body, self._action_checks))
        raw = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _line(self, obj: dict) -> None:
        self.wfile.write(json.dumps(obj, ensure_ascii=False).encode() + b"\n")
        self.wfile.flush()

    def _stream(self, session: str, kind: str, code: str, timeout: float, join: str = "") -> None:
        """/v1/exec with "stream": true: the output line by line while the program runs, then the result. The
        connection closes at the end (no length is known in advance)."""
        self.close_connection = True
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Accel-Buffering", "no")
        self.send_header("Connection", "close")
        self.end_headers()
        try:
            out = execute(session, kind, code, timeout, join=join,
                          on_chunk=lambda name, text: self._line({"stream": name, "text": text}))  # fmt: skip
        except OSError as e:
            out = {"ok": False, "error": "runner_error", "message": type(e).__name__}
        try:
            self._line(out)
        except OSError:
            pass  # the client went away

    def do_GET(self):
        if self.path == "/healthz":
            self._send(200, {"ok": True, "version": VERSION, "network": NETWORK, "user": _user_kind(),
                             "sessions": "separated" if SEPARATE else "shared", "ready": not REFUSE,
                             "stream": True, "loopback": bool(SEPARATE), "tmp": "private" if SEPARATE else "shared",
                             "packages": list(PACKAGES) if SEPARATE else [],
                             "background": {"max_s": BG_MAX_S, "per_session": BG_PER_SESSION, "join": JOIN or not NO_NET,
                                            "keep_kb": BG_KEEP >> 10},
                             "browser": BROWSER, "look": LOOK, **({"check": {"max_s": CHECK_S, "three": THREE_VERSION,
                                                               "widths": list(CHECK_WIDTHS), "shots": True,
                                                               "accept": {"max": ACCEPT_MAX, "steps": ACCEPT_STEPS},
                                                               "chromium": CHROMIUM_VERSION}} if BROWSER else {}),
                             "limits": {"timeout_s": MAX_TIMEOUT, "cpu_s": CPU_S, "mem_mb": MEM_BYTES >> 20,
                                        "session_mb": SESSION_BYTES >> 20, "transfer_mb": MAX_FILE >> 20,
                                        "session_run_s_per_hour": SESSION_RUN_S}})  # fmt: skip
        else:
            self._send(404, {"ok": False, "error": "not_found"})

    def do_POST(self):
        if self.path == "/v1/check-page":
            self._check_started = time.monotonic()
            self._action_checks = ()
        if self.path not in ("/v1/exec", "/v1/files", "/v1/file", "/v1/check-page", "/v1/bg", "/v1/look-site"):
            return self._send(404, {"ok": False, "error": "not_found"})
        given = self.headers.get("Authorization", "")
        if not hmac.compare_digest(given.encode(), ("Bearer " + TOKEN).encode()):
            return self._send(401, {"ok": False, "error": "unauthorized"})
        try:
            n = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            n = -1
        cap = {"/v1/files": MAX_UPLOAD_BODY, "/v1/check-page": MAX_CHECK_BODY,
               "/v1/look-site": MAX_LOOK_BODY + 4096}.get(self.path, MAX_BODY)  # fmt: skip
        if not 0 < n <= cap:
            return self._send(413, {"ok": False, "error": "too_large"})
        try:
            req = json.loads(self.rfile.read(n))
            session = str(req["session"])
            if not 1 <= len(session) <= 128:
                raise ValueError
            if self.path == "/v1/exec":
                kind, code = str(req.get("kind", "python")), str(req["code"])
                timeout = min(max(float(req.get("timeout", 10)), 1.0), MAX_TIMEOUT)
                if kind not in ("python", "shell") or not code.strip():
                    raise ValueError
                stream = req.get("stream") is True
                join = str(req.get("join") or "")
                if join and (kind != "shell" or not BG_ID.fullmatch(join)):
                    raise ValueError
            elif self.path == "/v1/bg":
                if req.get("action") not in ("start", "read", "stop", "list"):
                    raise ValueError
                if req.get("action") == "start" and not str(req.get("code") or "").strip():
                    raise ValueError
            elif self.path == "/v1/check-page":
                spec = check_request(req)
                self._action_checks = tuple(any(step["do"] != "wait" for step in row["steps"])
                                            for row in spec["accept"])
            elif self.path == "/v1/look-site":
                spec = look_request(req)
            else:
                name = str(req["name"])
                if not NAME.fullmatch(name) or name in (".", ".."):
                    raise ValueError
                data = base64.b64decode(str(req["data"]), validate=True) if self.path == "/v1/files" else b""
                if len(data) > MAX_FILE:
                    return self._send(413, {"ok": False, "error": "too_large"})
        except (ValueError, KeyError, TypeError, binascii.Error):
            return self._send(400, {"ok": False, "error": "bad_request"})
        if REFUSE:
            return self._send(503, {"ok": False, "error": "not_isolated",
                                    "message": "network isolation is not available on this machine"})  # fmt: skip
        if not SLOTS.acquire(timeout=5):
            return self._send(429, {"ok": False, "error": "busy"})
        try:
            if self.path == "/v1/exec" and stream:
                return self._stream(session, kind, code, timeout, join)
            if self.path == "/v1/exec":
                out = execute(session, kind, code, timeout, join=join)
            elif self.path == "/v1/bg":
                out = bg_request(session, req)
            elif self.path == "/v1/check-page":
                out = check_page(session, spec)
            elif self.path == "/v1/look-site":
                out = look_site(session, spec)
            elif self.path == "/v1/files":
                out = put_file(session, name, data)
            else:
                out = get_file(session, name)
            self._send(200 if out.get("ok") or out.get("error") == "session_full" else
                       {"not_found": 404, "too_large": 413, "busy": 429, "session_quota": 429, "bg_full": 429, "no_browser": 503,
                        "not_running": 409, "checkpoint_failed": 503, "recovery_pending": 503}.get(out.get("error"), 400),
                       out)  # fmt: skip
        except OSError as e:
            self._send(500, {"ok": False, "error": "runner_error", "message": type(e).__name__})
        finally:
            SLOTS.release()


def _user_kind() -> str:
    """Who the runs are: « per_session » (one unprivileged uid per session), « sandbox » (one for all), « same »."""
    return "per_session" if PER_UID else "sandbox" if IDS else "same"


def warm_browser() -> bool:
    """Start Chromium once at boot, so that the first page check of a fresh machine does not pay the cold start
    (seen in production on 11/12/2026: the first check after a deploy answered « chromium did not start » within
    its 8 s launch limit). No page is loaded and a failed warm-up never blocks the service."""
    if not BROWSER:
        return False
    # Chromium 156 can keep --dump-dom about:blank alive for the entire 45 s, starving the
    # first check of renderer threads. Explicitly close the empty browser with the check's driver.
    warm = """const [driver, executablePath, ...args] = process.argv.slice(1);
      require(driver).chromium.launch({executablePath, args, headless: true})
        .then(browser => browser.close()).catch(() => { process.exitCode = 1; });"""
    start = time.monotonic()
    try:
        result = subprocess.run(
            [NODE, "-e", warm, "--", PLAYWRIGHT, CHROMIUM, "--no-sandbox", "--disable-gpu",
             "--disable-dev-shm-usage", "--host-resolver-rules=MAP * ~NOTFOUND"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, timeout=45,
            env={"HOME": "/tmp", "PATH": os.environ.get("PATH", "/usr/bin:/bin")}, check=False,
        )
        ready = result.returncode == 0
    except (OSError, subprocess.SubprocessError):
        ready = False
    elapsed = round((time.monotonic() - start) * 1000)
    sys.stderr.write(f"Chromium warm-up {'completed' if ready else 'failed'} in {elapsed} ms\n")
    return ready


def main() -> None:
    if len(TOKEN) < 24:
        sys.exit("RUNNER_TOKEN is missing or shorter than 24 characters: refusing to start")
    ROOT.mkdir(parents=True, exist_ok=True)
    os.chmod(ROOT, 0o711)  # a session reaches its own folder by name; nobody lists the others
    global SEPARATE
    SEPARATE = _separate_prefix()
    threading.Thread(target=janitor, daemon=True).start()
    threading.Thread(target=warm_browser, daemon=True).start()
    port = int(os.environ.get("PORT", "8080"))
    sys.stderr.write(f"Bird Runner v{VERSION} on :{port} · network {NETWORK} · user {_user_kind()} · "
                     f"sessions {'separated' if SEPARATE else 'shared'} · packages "
                     f"{','.join(PACKAGES) if PACKAGES and SEPARATE else 'off'}"
                     f"{' · REFUSING: no network isolation' if REFUSE else ''}\n")  # fmt: skip
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()  # noqa: S104 - a container's own interface


if __name__ == "__main__":
    main()
