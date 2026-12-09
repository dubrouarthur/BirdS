"""Bird Runner: a small remote computer for Bird's harness. Standard library only.

Bird's harness sends a piece of Python or a shell command; this service runs it in a working folder of its own and
returns what it printed. It is meant to live in a disposable container away from the Bird application (Railway, a
VPS, any Docker host): the application holds users' conversations and keys, this machine holds nothing.

    POST /v1/exec     Authorization: Bearer <RUNNER_TOKEN>
                      {"session": "abc123", "kind": "python" | "shell", "code": "...", "timeout": 10}
                   -> {"ok": true, "exit_code": 0, "stdout": "...", "stderr": "...", "timed_out": false,
                       "truncated": false, "duration_ms": 41, "files": [{"name": "plot.png", "bytes": 18211}],
                       "network": "isolated" | "open"}
    GET  /healthz  -> {"ok": true, "version": 1, "network": "isolated" | "open", "user": "sandbox" | "same"}

What protects what:
- the token (constant-time comparison) keeps strangers out; without RUNNER_TOKEN the service refuses to start;
- each session works in its own folder with an unguessable name, kept RUNNER_SESSION_TTL_S after its last use so a
  conversation can build on its files, then deleted; the parent folder cannot be listed;
- the child gets an empty environment (no token, no platform variable), a CPU, memory, file-size, process and
  open-file ceiling, its own process group (killed whole at the deadline) and, when the service runs as root, the
  unprivileged user ``sandbox``;
- RUNNER_NETWORK=off (the default) runs the child in a network namespace with no interface, when the kernel lets an
  unprivileged user create one; /healthz says which of "isolated" or "open" is true, so nobody has to guess.

What it is not: a boundary between two sessions as strong as two machines. Sessions share one kernel and one user.
For a machine per conversation, put a per-session sandbox service behind the same two routes.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import pwd
import resource
import shutil
import signal
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

VERSION = 1
TOKEN = os.environ.get("RUNNER_TOKEN", "")
ROOT = Path(os.environ.get("RUNNER_WORK", "/work"))
MAX_BODY = 200_000  # bytes of a request
MAX_OUT = 64_000  # characters of stdout, and of stderr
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


def _listing(d: Path) -> list[dict]:
    out = []
    for p in sorted(d.iterdir()):
        if p.is_file() and not p.is_symlink() and not p.name.startswith("."):
            out.append({"name": p.name, "bytes": p.stat().st_size})
    return out[:50]


def _clip(b: bytes) -> tuple[str, bool]:
    s = b.decode("utf-8", "replace")
    return (s[: MAX_OUT // 2] + "\n…\n" + s[-MAX_OUT // 2 :], True) if len(s) > MAX_OUT else (s, False)


def execute(session: str, kind: str, code: str, timeout: float) -> dict:
    d = session_dir(session)
    if _size(d) > SESSION_BYTES:
        return {"ok": False, "error": "session_full", "message": "this session's folder is full"}
    if kind == "python":
        script = d / ".bird_run.py"
        script.write_text(code, "utf-8")
        if IDS:
            os.chown(script, *IDS)
        cmd = [sys.executable, "-I", "-X", "utf8", str(script)]
    else:
        cmd = ["/bin/sh", "-c", code]
    started = time.monotonic()
    p = subprocess.Popen([*NO_NET, *cmd], cwd=d, env={**ENV, "HOME": str(d), "TMPDIR": str(d)},
                         stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         start_new_session=True, preexec_fn=_limits)  # fmt: skip
    timed_out = False
    try:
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
    return {"ok": True, "exit_code": p.returncode, "stdout": so, "stderr": se, "timed_out": timed_out,
            "truncated": t1 or t2, "duration_ms": int((time.monotonic() - started) * 1000), "files": _listing(d),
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
    server_version = "BirdRunner/1"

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

    def do_GET(self):
        if self.path == "/healthz":
            self._send(200, {"ok": True, "version": VERSION, "network": NETWORK, "user": "sandbox" if IDS else "same"})
        else:
            self._send(404, {"ok": False, "error": "not_found"})

    def do_POST(self):
        if self.path != "/v1/exec":
            return self._send(404, {"ok": False, "error": "not_found"})
        given = self.headers.get("Authorization", "")
        if not hmac.compare_digest(given.encode(), ("Bearer " + TOKEN).encode()):
            return self._send(401, {"ok": False, "error": "unauthorized"})
        try:
            n = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            n = -1
        if not 0 < n <= MAX_BODY:
            return self._send(413, {"ok": False, "error": "too_large"})
        try:
            req = json.loads(self.rfile.read(n))
            session, kind, code = str(req["session"]), str(req.get("kind", "python")), str(req["code"])
            timeout = min(max(float(req.get("timeout", 10)), 1.0), MAX_TIMEOUT)
        except (ValueError, KeyError, TypeError):
            return self._send(400, {"ok": False, "error": "bad_request"})
        if kind not in ("python", "shell") or not code.strip() or not 1 <= len(session) <= 128:
            return self._send(400, {"ok": False, "error": "bad_request"})
        if not SLOTS.acquire(timeout=5):
            return self._send(429, {"ok": False, "error": "busy"})
        try:
            self._send(200, execute(session, kind, code, timeout))
        except OSError as e:
            self._send(500, {"ok": False, "error": "runner_error", "message": type(e).__name__})
        finally:
            SLOTS.release()


def main() -> None:
    if len(TOKEN) < 24:
        sys.exit("RUNNER_TOKEN is missing or shorter than 24 characters: refusing to start")
    ROOT.mkdir(parents=True, exist_ok=True)
    os.chmod(ROOT, 0o711)  # a session reaches its own folder by name; nobody lists the others
    threading.Thread(target=janitor, daemon=True).start()
    port = int(os.environ.get("PORT", "8080"))
    sys.stderr.write(f"Bird Runner v{VERSION} on :{port} · network {NETWORK} · user {'sandbox' if IDS else 'same'}\n")
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()  # noqa: S104 - a container's own interface


if __name__ == "__main__":
    main()
