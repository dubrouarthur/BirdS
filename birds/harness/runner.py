"""Client of Bird Runner, the remote computer the harness sends code to (deploy/runner/runner.py).

``run_python`` was trained as « run Python code in a sandbox » and stayed switched off: the application's own
machine holds conversations and keys, and a child process there is not a sandbox. With a runner configured
(``BIRD_RUNNER_URL`` + ``BIRD_RUNNER_TOKEN``), the code runs on a separate, disposable machine that holds nothing,
and the tool is offered. The address is the operator's own setting (like the search engine's), never a value from
the model or from a page; the token goes in a header, never in a log, never to the model.
"""

from __future__ import annotations

import atexit
import base64
import hashlib
import json
import secrets
import threading
import time

import httpx

MAX_CODE = 60_000  # characters sent to the runner
CONNECT_S = 5.0
# A sleeping deployment can refuse a connection before a request is sent. Once sent, a generic
# gateway timeout cannot tell us whether the runner already changed the file or launched a task.
WAKE_WAITS = (1.0, 3.0, 6.0)
_sleep = time.sleep

_POOL_LOCK = threading.Lock()
_HTTP: httpx.Client | None = None


def _client() -> httpx.Client:
    """Share only HTTP connections. httpx pools by origin; each call supplies its own URL, token and body."""
    global _HTTP
    with _POOL_LOCK:
        if _HTTP is None:
            from http.cookiejar import CookieJar, DefaultCookiePolicy

            # Reject cookies at insertion. Clearing a common jar after a call races with parallel file uploads.
            _HTTP = httpx.Client(
                cookies=CookieJar(policy=DefaultCookiePolicy(allowed_domains=())),
                trust_env=False, follow_redirects=False,
                limits=httpx.Limits(max_connections=48, max_keepalive_connections=8, keepalive_expiry=15.0),
            )
        return _HTTP


@atexit.register
def _close_client() -> None:
    """Release our pool at process exit, never a caller's injected client."""
    global _HTTP
    with _POOL_LOCK:
        if _HTTP is not None:
            _HTTP.close()
            _HTTP = None


def _error_of(r) -> str:
    """The runner's own error code in a refusal ("busy", "session_quota"…), or ""."""
    try:
        got = r.json()
    except (ValueError, httpx.HTTPError, RuntimeError):
        return ""
    return str(got.get("error") or "") if isinstance(got, dict) else ""


def _asleep(r) -> bool:
    """A gateway's answer while the runner starts (never the runner's own refusal, which is JSON with "ok")."""
    if r.status_code not in (502, 503, 504):
        return False
    try:
        body = r.json()
        return not (isinstance(body, dict) and "ok" in body)
    except (ValueError, httpx.HTTPError, RuntimeError):
        return True


class RunnerError(Exception):
    """The runner could not run the code (unreachable, refused, busy). The message is safe to show the model."""


class RunnerDown(RunnerError):
    """The runner did not answer at all: nothing else is worth sending to it in this run."""


class RunnerLost(RunnerDown):
    """The request was sent and its reply was lost: the command may have run, or may still be running. It is never
    replayed here, and the message says so (it must not read as « nothing happened, try again »)."""


# What the model reads when a reply is lost mid-command. It does not start with toolerrors.RUNNER_SAID on purpose: the
# calm « is not answering, try again » sentence would invite a blind second run of a command that may have completed.
LOST_REPLY = ("the reply was lost after the command was sent ({why}): it may have run, or may still be running. Do NOT "
              "run it again as is: first inspect the working folder (ls, the expected output or file), then run only "
              "what is missing")
QUOTA_HOUR = ("this conversation used its computing time on the remote computer for this hour; say so "
              "and offer to continue later, or do the rest without it")
WHY_CHARS = 240  # of the runner's own fixed refusal sentence (never program output), cut at a word


def _why(text) -> str:
    """The runner's refusal as the model reads it: whole when short, else cut at a word with « … »."""
    s = " ".join(str(text).split())
    if len(s) <= WHY_CHARS:
        return s
    return s[:WHY_CHARS].rsplit(" ", 1)[0].rstrip(",;:") + "…"


def configured(cfg) -> bool:
    return bool(getattr(cfg, "runner_lease", None)
                or (getattr(cfg, "runner_url", None) and getattr(cfg, "runner_token", None)))


def kind_of(cfg) -> str | None:
    """Route of a completed runner call, without resolving another lease or exposing its address."""
    if not configured(cfg):
        return None
    # Same precedence as endpoint(). A preview-only lease cannot relabel a shell command.
    target = getattr(cfg, "runner_lease", None) or cfg
    kind = getattr(target, "runner_kind", None)
    return kind if kind in ("private", "shared") else None


def endpoint(cfg):
    """Resolve only on use. A failed private lease never falls back to deployment credentials."""
    lease = getattr(cfg, "runner_lease", None)
    if lease is None:
        return cfg
    target = lease.acquire()
    if not target or not target.runner_url or not target.runner_token:
        raise RunnerDown("the private computer is unavailable for this request")
    return target


def _doubt(cfg) -> None:
    """Tell a lease that its machine did not answer (see RunnerLease.doubt). Never raises."""
    tell = getattr(getattr(cfg, "runner_lease", None), "doubt", None)
    if callable(tell):
        try:
            tell()
        except Exception:  # noqa: BLE001 - reporting a dead machine must never hide the failure itself
            pass


# Files only Bird's remote computer can open (an archive, an old Office or OpenDocument file, a database): accepted
# as attachments when a runner is configured (birds/web/server.py), never read as text (read_file), worked on in the
# console (run_command) or by a file job (office_to_pdf takes the Office ones)
COMPUTER_FILES = (".zip", ".tar", ".gz", ".tgz", ".odt", ".ods", ".odp", ".rtf", ".doc", ".ppt", ".db",
                  ".sqlite", ".epub")  # fmt: skip


def computer_only(name: str) -> bool:
    return str(name).lower().endswith(COMPUTER_FILES)


def session_of(cfg, ctx=None) -> str:
    """One working folder per conversation (so a follow-up finds the files of the step before), named by a hash:
    the runner never sees a conversation id. Without one, a folder for this run only."""
    if lease := getattr(cfg, "runner_lease", None):
        return lease.session
    seed = getattr(cfg, "cache_salt", None) or getattr(cfg, "runner_session", None)
    if not seed:
        seed = getattr(ctx, "_runner_session", None) or secrets.token_hex(16)
        if ctx is not None:
            try:
                ctx._runner_session = seed
            except AttributeError:
                pass
    return hashlib.sha256(("bird-session:" + str(seed)).encode()).hexdigest()[:40]


MAX_STREAM_LINE = 400_000  # bytes of one line of a streamed answer (the last one is the whole result)


def _read_stream(r, on_output) -> dict | None:
    """The runner's streamed answer (``"stream": true``): one JSON object per line, {"stream": "stdout" | "stderr",
    "text": "…"} while the program prints, then the result (the object a plain call answers). ``on_output`` gets
    each piece; if it fails once it is no longer called, and the run goes on to its result."""
    out, tell = None, on_output
    for line in r.iter_lines():
        if not line.strip() or len(line) > MAX_STREAM_LINE:
            continue
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if not isinstance(item, dict):
            continue
        if "ok" in item:
            out = item
        elif tell is not None and item.get("stream") in ("stdout", "stderr") and isinstance(item.get("text"), str):
            try:
                tell({"stream": item["stream"], "text": item["text"]})
            except Exception:  # noqa: BLE001 - showing the output must never break the run
                tell = None
    return out


def execute(cfg, code: str, *, kind: str = "python", timeout: float = 10.0, session: str = "", client=None,
            on_output=None, join: str = "", optional_check: bool = False) -> dict:  # fmt: skip
    """Run ``code`` on the runner: {exit_code, stdout, stderr, timed_out, truncated, duration_ms, files}.
    ``on_output({"stream", "text"})`` is called with what the program prints while it runs (a runner that cannot
    stream answers once, as before); the result is the same either way. ``join``: a running background task of the
    session (v8), whose namespaces the run shares (its loopback: the server it started)."""
    if not configured(cfg):
        raise RunnerError("no remote computer is configured on this deployment")
    if len(code) > MAX_CODE:
        raise RunnerError(f"the code is longer than {MAX_CODE} characters")
    body = {"session": session or session_of(cfg), "kind": kind, "code": code, "timeout": timeout}
    leased = cfg
    cfg = endpoint(cfg)
    url = str(cfg.runner_url).rstrip("/") + "/v1/exec"
    if join:
        body["join"] = join
    headers = {"Authorization": f"Bearer {cfg.runner_token}"}
    wait = httpx.Timeout(timeout + 15.0, connect=CONNECT_S, pool=CONNECT_S)
    if optional_check:
        # A late browser review must not consume the time needed to return a saved revision.
        wait = httpx.Timeout(2.0, read=timeout + 2.0)
    http = client if client is not None else _client()
    out = None
    waking = False
    for pause in ((None,) if optional_check else (*WAKE_WAITS, None)):
        try:
            if on_output is not None:
                with http.stream("POST", url, json={**body, "stream": True}, headers=headers, timeout=wait) as r:
                    if r.status_code == 200 and "ndjson" in r.headers.get("content-type", ""):
                        out = _read_stream(r, on_output)
                    else:  # refused before it ran, or a runner from before the stream: one JSON answer
                        r.read()
            else:
                r = http.post(url, json=body, headers=headers, timeout=wait)
        except (httpx.ConnectError, httpx.ConnectTimeout) as e:
            if pause is None:
                _doubt(leased)
                raise RunnerDown(f"the remote computer did not answer ({type(e).__name__})") from None
            waking = True
            _sleep(pause)  # nothing was sent: the runner may be starting
            continue
        except httpx.HTTPError as e:
            # Sent, then lost: the machine may have completed it (and goes on if it has not). Never replayed here.
            _doubt(leased)
            raise RunnerLost(LOST_REPLY.format(why=type(e).__name__)) from None
        # Preserve the existing cold-start handshake (connection refused, then the host's
        # specific startup page). Never replay code after an ambiguous error on a live connection.
        if (pause is None or not waking or r.status_code != 502 or not _asleep(r)
                or b"Application failed to respond" not in r.content[:4096]):
            break
        waking = False
        _sleep(pause)
    if r.status_code == 429:
        if _error_of(r) == "session_quota":  # v5: this conversation used its computing time for the hour
            raise RunnerError(QUOTA_HOUR)
        raise RunnerError("the remote computer is busy; try again in a moment")
    if r.status_code in (401, 403):
        raise RunnerError("the remote computer refused the connection (configuration)")
    if out is None:
        try:
            out = r.json()
        except (ValueError, httpx.HTTPError, RuntimeError):  # RuntimeError: a stream that ended without its result
            out = None
    if isinstance(out, dict) and out.get("error") == "session_quota":  # said on the last line of a streamed answer
        raise RunnerError(QUOTA_HOUR)
    if r.status_code != 200 or not isinstance(out, dict) or not out.get("ok"):
        why = (out or {}).get("message") or (out or {}).get("error") or f"HTTP {r.status_code}"
        raise RunnerError(f"the remote computer could not run the code ({_why(why)})")
    return _early_stop(out, timeout, cfg, http)


EARLY_STOP_S = 2.0  # a run the runner stopped this much before the limit it was asked was not stopped by that limit


def _early_stop(out: dict, asked: float, cfg, http) -> dict:
    """A run the runner stopped well before the limit it was asked: the runner only shortens a run to its own ceiling
    or to what is left of the session's computing time for the hour. When its ceiling (its own /healthz statement)
    allowed the limit asked, the hour's allowance is the cause: ``quota: "session_run"`` and ``limit_s`` (the seconds
    the run really had, by the runner's clock) are added. Nothing is added when this cannot be established."""
    took = out.get("duration_ms")
    if not out.get("timed_out") or isinstance(took, bool) or not isinstance(took, (int, float)):
        return out
    if took / 1000.0 > asked - EARLY_STOP_S:
        return out
    try:
        ceiling = ((health(cfg, http) or {}).get("limits") or {}).get("timeout_s")
    except Exception:  # noqa: BLE001 - a statement that cannot be read establishes nothing
        return out
    if isinstance(ceiling, bool) or not isinstance(ceiling, (int, float)) or ceiling < asked:
        return out
    return {**out, "quota": "session_run", "limit_s": round(took / 1000.0, 1)}


MAX_TRANSFER = 20 * 1024 * 1024  # bytes of one file sent to, or read back from, the runner


def _call(cfg, route: str, body: dict, what: str, wait: float, client=None, *, optional_check=False) -> dict:
    leased = cfg
    cfg = endpoint(cfg)
    headers = {"Authorization": f"Bearer {cfg.runner_token}"}
    http = client if client is not None else _client()
    read_only = route == "/v1/file" or (route == "/v1/bg" and body.get("action") in ("read", "list"))
    for pause in ((None,) if optional_check else (*WAKE_WAITS, None)):
        try:
            r = http.post(str(cfg.runner_url).rstrip("/") + route, json=body, headers=headers,
                          timeout=httpx.Timeout(wait, connect=CONNECT_S, pool=CONNECT_S))  # fmt: skip
        except (httpx.ConnectError, httpx.ConnectTimeout) as e:
            if pause is None:
                _doubt(leased)
                raise RunnerDown(f"the remote computer did not answer ({type(e).__name__})") from None
            _sleep(pause)
            continue
        except httpx.HTTPError as e:
            _doubt(leased)
            raise RunnerDown(f"the remote computer did not answer ({type(e).__name__})") from None
        if pause is None or not read_only or not _asleep(r):
            break
        _sleep(pause)
    try:
        out = r.json()
    except ValueError:
        out = None
    if r.status_code != 200 or not isinstance(out, dict) or not out.get("ok"):
        why = (out or {}).get("message") or (out or {}).get("error") or f"HTTP {r.status_code}"
        raise RunnerError(f"the remote computer could not {what} ({_why(why)})")
    return out


def put_file(cfg, session: str, name: str, data: bytes, client=None, *, optional_check=False) -> dict:
    """Put ``data`` as the file ``name`` in the session's folder on the runner: {name, bytes}."""
    if len(data) > MAX_TRANSFER:
        raise RunnerError(f"the file {name} is larger than {MAX_TRANSFER // 1048576} MB")
    body = {"session": session, "name": name, "data": base64.b64encode(data).decode("ascii")}
    return _call(cfg, "/v1/files", body, "take the file", 6.0 if optional_check else 60.0, client,
                 optional_check=optional_check)


def get_file(cfg, session: str, name: str, client=None, *, optional_check=False) -> bytes:
    """The bytes of the session's file ``name`` on the runner."""
    out = _call(cfg, "/v1/file", {"session": session, "name": name}, "give the file back",
                6.0 if optional_check else 60.0, client, optional_check=optional_check)
    try:
        return base64.b64decode(str(out.get("data") or ""), validate=True)
    except ValueError:
        raise RunnerError("the remote computer sent an unreadable file") from None


# ---------------------------------------------------------------- background tasks (runner v8)
# A long command (a dev server, a long test suite) started now, read later by pages, stopped (idea from Kimi Code's
# background tasks, MIT). Offered only by a runner that says so in /healthz: an older runner keeps the feature off.

_FEATURES: dict[str, tuple[float, dict]] = {}  # runner address -> (when read, what /healthz said)
FEATURES_TTL = 300.0


def background_offered(cfg, client=None) -> dict | None:
    """The runner's background tasks ({"max_s", "per_session", "join"}), or None (a runner from before v8, or one
    that does not answer): read from /healthz, kept FEATURES_TTL seconds."""
    if not configured(cfg) or getattr(cfg, "runner_lease", None):
        return None
    key = str(cfg.runner_url)
    now = time.monotonic()
    got = _FEATURES.get(key)
    if got is None or now - got[0] > FEATURES_TTL:
        h = health(cfg, client) or {}
        got = (now, h)
        if h:  # a runner asleep is asked again next time, never remembered as « without »
            _FEATURES[key] = got
    bg = got[1].get("background") if isinstance(got[1], dict) else None
    return bg if isinstance(bg, dict) and int(got[1].get("version") or 0) >= 8 else None


def background(cfg, session: str, action: str, client=None, **kw) -> dict:
    """One call to the runner's background tasks: start (``code``, ``timeout``), read (``id``, ``offset``,
    ``limit``), stop (``id``), list. The runner's answer; RunnerError when it refused (its reason, said safely)."""
    body = {"session": session, "action": action, **{k: v for k, v in kw.items() if v is not None}}
    if action == "start" and len(str(body.get("code") or "")) > MAX_CODE:
        raise RunnerError(f"the command is longer than {MAX_CODE} characters")
    what = {"start": "start the background task", "read": "read the background task",
            "stop": "stop the background task", "list": "list the background tasks"}.get(action, action)  # fmt: skip
    return _call(cfg, "/v1/bg", body, what, 30.0, client)


def health(cfg, client=None) -> dict | None:
    """The runner's own statement (network isolated or open, user), or None when it does not answer."""
    if not configured(cfg) or getattr(cfg, "runner_lease", None):
        return None
    try:
        http = client if client is not None else _client()
        r = http.get(str(cfg.runner_url).rstrip("/") + "/healthz", timeout=CONNECT_S)
        return r.json() if r.status_code == 200 else None
    except (httpx.HTTPError, ValueError):
        return None
