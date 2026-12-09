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
    GET  /healthz  -> {"ok": true, "version": 4, "network": "isolated" | "open", "user": "sandbox" | "same",
                       "stream": true}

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
- a session whose folder grows past its quota is emptied; a slow or silent client is dropped after 30 s;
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
import hashlib
import hmac
import json
import os
import pwd
import queue
import re
import resource
import shutil
import signal
import stat
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

VERSION = 4  # 4: "stream": true on /v1/exec (the output while the program runs)
TOKEN = os.environ.get("RUNNER_TOKEN", "")
ROOT = Path(os.environ.get("RUNNER_WORK", "/work"))
MAX_BODY = 200_000  # bytes of a request that runs code
MAX_FILE = int(os.environ.get("RUNNER_TRANSFER_MB", "20")) * 1024 * 1024  # one file put in or read back
MAX_UPLOAD_BODY = MAX_FILE * 4 // 3 + 4096  # its base64, in JSON
NAME = re.compile(r"[A-Za-z0-9À-ÿ_][A-Za-z0-9À-ÿ._ ()+,=@-]{0,119}")  # a plain file name: no folder, no leading dot
STRICT = os.environ.get("RUNNER_STRICT", "0").lower() in ("1", "true", "on")
MAX_OUT = 64_000  # characters of stdout, and of stderr
STREAM_OUT = 32_000  # characters of each sent while the program runs ("stream": true); the result has the whole cut
MAX_TIMEOUT = float(os.environ.get("RUNNER_MAX_TIMEOUT_S", "60"))
CPU_S = int(os.environ.get("RUNNER_CPU_S", "30"))
MEM_BYTES = int(os.environ.get("RUNNER_MEM_MB", "1024")) * 1024 * 1024
FILE_BYTES = int(os.environ.get("RUNNER_FILE_MB", "50")) * 1024 * 1024
SESSION_BYTES = int(os.environ.get("RUNNER_SESSION_MB", "200")) * 1024 * 1024
SESSION_TTL = float(os.environ.get("RUNNER_SESSION_TTL_S", "1800"))
SLOTS = threading.BoundedSemaphore(int(os.environ.get("RUNNER_CONCURRENCY", "4")))
WANT_NET = os.environ.get("RUNNER_NETWORK", "off").lower() in ("on", "open", "1", "true")
ENV = {"PATH": "/usr/local/bin:/usr/bin:/bin", "LANG": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1",
       "MPLBACKEND": "Agg", "PYTHONIOENCODING": "utf-8"}  # fmt: skip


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


def _limits():
    resource.setrlimit(resource.RLIMIT_CPU, (CPU_S, CPU_S + 1))
    resource.setrlimit(resource.RLIMIT_AS, (MEM_BYTES, MEM_BYTES))
    resource.setrlimit(resource.RLIMIT_FSIZE, (FILE_BYTES, FILE_BYTES))
    resource.setrlimit(resource.RLIMIT_NOFILE, (256, 256))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    try:
        resource.setrlimit(resource.RLIMIT_NPROC, (256, 256))
    except (ValueError, OSError):
        pass
    if IDS:
        os.setgroups([])
        os.setgid(IDS[1])
        os.setuid(IDS[0])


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
# $1 is the folder that holds the sessions, $2 this session's folder, $3 the spare folder.
_SEPARATE = ('mount -t tmpfs -o size=1m tmpfs "$3" && mkdir "$3/s" && mount --bind "$2" "$3/s" '
             '&& mount -t tmpfs -o size=1m,mode=711 tmpfs "$1" && mkdir "$2" && mount --bind "$3/s" "$2" '
             '&& umount "$3/s" && umount "$3" && cd "$2" && unset OLDPWD && shift 3 && exec unshare --user --map-root-user -- "$@"')  # fmt: skip
SPARE = next((d for d in ("/mnt", "/media", "/srv") if os.path.isdir(d)), "/tmp")


def _separate_prefix() -> list[str]:
    """The command prefix that hides the other sessions' folders and processes, or [] when it is not available."""
    exe = shutil.which("unshare")
    if not exe or not NO_NET:
        return []
    prefix = [exe, "--user", "--map-root-user", "--net", "--mount", "--pid", "--fork", "--mount-proc", "--"]
    probe = ROOT / ".probe"
    try:
        probe.mkdir(parents=True, exist_ok=True)
        if IDS:
            os.chown(probe, *IDS)
        got = subprocess.run([*prefix, "/bin/sh", "-c", _SEPARATE, "sh", str(ROOT), str(probe), SPARE, "ls", "-A", str(ROOT)],
                             cwd=probe, capture_output=True, timeout=10, preexec_fn=_limits, env=ENV)  # fmt: skip
        ok = got.returncode == 0 and got.stdout.split() == [b".probe"]
    except (OSError, subprocess.SubprocessError):
        ok = False
    finally:
        shutil.rmtree(probe, ignore_errors=True)
    return prefix if ok else []


SEPARATE: list[str] = []  # set by main(), once the work folder exists


def session_dir(session: str) -> Path:
    name = hashlib.sha256(("bird-runner:" + session).encode()).hexdigest()[:32]
    d = ROOT / name
    d.mkdir(parents=True, exist_ok=True)
    if IDS:
        os.chown(d, *IDS)
    os.chmod(d, 0o700)
    os.utime(d)
    return d


def _size(d: Path) -> int:
    total = 0
    for base, _, files in os.walk(d):
        for f in files:
            try:
                total += os.lstat(os.path.join(base, f)).st_size
            except OSError:
                pass
    return total


def _snapshot(d: Path) -> dict[str, tuple[int, int]]:
    out = {}
    for p in d.iterdir():
        if p.is_file() and not p.is_symlink() and not p.name.startswith("."):
            st = p.stat()
            out[p.name] = (st.st_size, st.st_mtime_ns)
    return out


def _listing(d: Path, before: dict[str, tuple[int, int]]) -> list[dict]:
    """The plain files of the session folder; ``changed``: written or rewritten since ``before`` was taken."""
    now = _snapshot(d)
    return [{"name": n, "bytes": now[n][0], "changed": before.get(n) != now[n]} for n in sorted(now)][:50]


def _clip(b: bytes) -> tuple[str, bool]:
    s = b.decode("utf-8", "replace")
    return (s[: MAX_OUT // 2] + "\n…\n" + s[-MAX_OUT // 2 :], True) if len(s) > MAX_OUT else (s, False)


def _write(d: Path, name: str, data: bytes) -> None:
    """``data`` as the plain file ``name`` of the session folder, never through a link the code left there."""
    fd = os.open(d, os.O_RDONLY | os.O_DIRECTORY)
    try:
        try:
            os.unlink(name, dir_fd=fd)
        except FileNotFoundError:
            pass
        out = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=fd)
        try:
            if IDS:
                os.fchown(out, *IDS)
            view = memoryview(data)
            while view:
                view = view[os.write(out, view):]
        finally:
            os.close(out)
    finally:
        os.close(fd)


def put_file(session: str, name: str, data: bytes) -> dict:
    d = session_dir(session)
    if _size(d) + len(data) > SESSION_BYTES:
        return {"ok": False, "error": "session_full", "message": "this session's folder is full"}
    try:
        if (d / name).is_dir() and not (d / name).is_symlink():
            return {"ok": False, "error": "bad_request", "message": "a folder has this name"}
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
import builtins, os, sys, warnings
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
with open(".bird_run.py", encoding="utf-8") as _f:
    _code = compile(_f.read(), ".bird_run.py", "exec")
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


def execute(session: str, kind: str, code: str, timeout: float, on_chunk=None) -> dict:
    """``on_chunk(name, text)``: called with what the program prints while it runs ("stream": true)."""
    d = session_dir(session)
    if _size(d) > SESSION_BYTES:
        return {"ok": False, "error": "session_full", "message": "this session's folder is full"}
    if kind == "python":
        _write(d, ".bird_run.py", code.encode("utf-8"))
        # when the output is sent as it comes, a printed line is not held back until the program ends
        live = "import sys\nsys.stdout.reconfigure(line_buffering=True)\n" if on_chunk else ""
        cmd = [sys.executable, "-I", "-X", "utf8", "-c", live + _LAUNCH]
    else:
        cmd = ["/bin/sh", "-c", code]
    wrap = [*SEPARATE, "/bin/sh", "-c", _SEPARATE, "sh", str(ROOT), str(d), SPARE] if SEPARATE else NO_NET
    started, before = time.monotonic(), _snapshot(d)
    p = subprocess.Popen([*wrap, *cmd], cwd=d, env={**ENV, "HOME": str(d), "TMPDIR": str(d)},
                         stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         start_new_session=True, preexec_fn=_limits)  # fmt: skip
    timed_out = False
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
    so, t1 = _clip(out)
    se, t2 = _clip(err)
    if _size(d) > SESSION_BYTES:  # the run filled its folder past the quota: nothing of it is kept
        shutil.rmtree(d, ignore_errors=True)
        return {"ok": False, "error": "session_full", "message": "the run wrote more than this session may keep"}
    return {"ok": True, "exit_code": p.returncode, "stdout": so, "stderr": se, "timed_out": timed_out,
            "truncated": t1 or t2, "duration_ms": int((time.monotonic() - started) * 1000), "files": _listing(d, before),
            "network": NETWORK}  # fmt: skip


def janitor() -> None:
    while True:
        time.sleep(60)
        now = time.time()
        try:
            for d in ROOT.iterdir():
                if d.is_dir() and now - d.stat().st_mtime > SESSION_TTL:
                    shutil.rmtree(d, ignore_errors=True)
        except OSError:
            pass


class Handler(BaseHTTPRequestHandler):
    server_version = "BirdRunner/2"
    timeout = 30  # seconds a client may stay silent on its connection

    def log_message(self, fmt, *args):  # one line per request, never a body, never the token
        sys.stderr.write(f"{self.command} {self.path.split('?')[0]} {args[1] if len(args) > 1 else ''}\n")

    def _send(self, status: int, body: dict) -> None:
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

    def _stream(self, session: str, kind: str, code: str, timeout: float) -> None:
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
            out = execute(session, kind, code, timeout,
                          on_chunk=lambda name, text: self._line({"stream": name, "text": text}))  # fmt: skip
        except OSError as e:
            out = {"ok": False, "error": "runner_error", "message": type(e).__name__}
        try:
            self._line(out)
        except OSError:
            pass  # the client went away

    def do_GET(self):
        if self.path == "/healthz":
            self._send(200, {"ok": True, "version": VERSION, "network": NETWORK, "user": "sandbox" if IDS else "same",
                             "sessions": "separated" if SEPARATE else "shared", "ready": not REFUSE,
                             "stream": True})
        else:
            self._send(404, {"ok": False, "error": "not_found"})

    def do_POST(self):
        if self.path not in ("/v1/exec", "/v1/files", "/v1/file"):
            return self._send(404, {"ok": False, "error": "not_found"})
        given = self.headers.get("Authorization", "")
        if not hmac.compare_digest(given.encode(), ("Bearer " + TOKEN).encode()):
            return self._send(401, {"ok": False, "error": "unauthorized"})
        try:
            n = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            n = -1
        if not 0 < n <= (MAX_UPLOAD_BODY if self.path == "/v1/files" else MAX_BODY):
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
                return self._stream(session, kind, code, timeout)
            if self.path == "/v1/exec":
                out = execute(session, kind, code, timeout)
            elif self.path == "/v1/files":
                out = put_file(session, name, data)
            else:
                out = get_file(session, name)
            self._send(200 if out.get("ok") or out.get("error") == "session_full" else
                       {"not_found": 404, "too_large": 413}.get(out.get("error"), 400), out)  # fmt: skip
        except OSError as e:
            self._send(500, {"ok": False, "error": "runner_error", "message": type(e).__name__})
        finally:
            SLOTS.release()


def main() -> None:
    if len(TOKEN) < 24:
        sys.exit("RUNNER_TOKEN is missing or shorter than 24 characters: refusing to start")
    ROOT.mkdir(parents=True, exist_ok=True)
    os.chmod(ROOT, 0o711)  # a session reaches its own folder by name; nobody lists the others
    global SEPARATE
    SEPARATE = _separate_prefix()
    threading.Thread(target=janitor, daemon=True).start()
    port = int(os.environ.get("PORT", "8080"))
    sys.stderr.write(f"Bird Runner v{VERSION} on :{port} · network {NETWORK} · user {'sandbox' if IDS else 'same'} · "
                     f"sessions {'separated' if SEPARATE else 'shared'}{' · REFUSING: no network isolation' if REFUSE else ''}\n")
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()  # noqa: S104 - a container's own interface


if __name__ == "__main__":
    main()
