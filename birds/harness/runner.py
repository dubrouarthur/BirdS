"""Client of Bird Runner, the remote computer the harness sends code to (deploy/runner/runner.py).

``run_python`` was trained as « run Python code in a sandbox » and stayed switched off: the application's own
machine holds conversations and keys, and a child process there is not a sandbox. With a runner configured
(``BIRD_RUNNER_URL`` + ``BIRD_RUNNER_TOKEN``), the code runs on a separate, disposable machine that holds nothing,
and the tool is offered. The address is the operator's own setting (like the search engine's), never a value from
the model or from a page; the token goes in a header, never in a log, never to the model.
"""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import time

import httpx

MAX_CODE = 60_000  # characters sent to the runner
CONNECT_S = 5.0
# A runner that sleeps (a container started on demand) refuses its first connection or answers 502 / 503 / 504 from
# the host's gateway while it starts: the request is sent again, a little later each time, for about ten seconds.
# Only when nothing can have run: no connection was made, or the answer is not the runner's own JSON.
WAKE_WAITS = (1.0, 3.0, 6.0)
_sleep = time.sleep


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
        return not (isinstance(r.json(), dict) and "ok" in r.json())
    except (ValueError, httpx.HTTPError, RuntimeError):
        return True


class RunnerError(Exception):
    """The runner could not run the code (unreachable, refused, busy). The message is safe to show the model."""


class RunnerDown(RunnerError):
    """The runner did not answer at all: nothing else is worth sending to it in this run."""


def configured(cfg) -> bool:
    return bool(getattr(cfg, "runner_url", None) and getattr(cfg, "runner_token", None))


# Files only Bird's remote computer can open (an archive, an old Office or OpenDocument file, a database): accepted
# as attachments when a runner is configured (birds/web/server.py), never read as text (read_file), worked on in the
# console (run_command) or by a file job (office_to_pdf takes the Office ones)
COMPUTER_FILES = (".zip", ".tar", ".gz", ".tgz", ".odt", ".ods", ".odp", ".rtf", ".doc", ".xls", ".ppt", ".db",
                  ".sqlite", ".epub")  # fmt: skip


def computer_only(name: str) -> bool:
    return str(name).lower().endswith(COMPUTER_FILES)


def session_of(cfg, ctx=None) -> str:
    """One working folder per conversation (so a follow-up finds the files of the step before), named by a hash:
    the runner never sees a conversation id. Without one, a folder for this run only."""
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
            on_output=None, join: str = "") -> dict:  # fmt: skip
    """Run ``code`` on the runner: {exit_code, stdout, stderr, timed_out, truncated, duration_ms, files}.
    ``on_output({"stream", "text"})`` is called with what the program prints while it runs (a runner that cannot
    stream answers once, as before); the result is the same either way. ``join``: a running background task of the
    session (v8), whose namespaces the run shares (its loopback: the server it started)."""
    if not configured(cfg):
        raise RunnerError("no remote computer is configured on this deployment")
    if len(code) > MAX_CODE:
        raise RunnerError(f"the code is longer than {MAX_CODE} characters")
    url = str(cfg.runner_url).rstrip("/") + "/v1/exec"
    body = {"session": session or session_of(cfg), "kind": kind, "code": code, "timeout": timeout}
    if join:
        body["join"] = join
    headers = {"Authorization": f"Bearer {cfg.runner_token}"}
    wait = httpx.Timeout(timeout + 15.0, connect=CONNECT_S)
    kw = {} if client is not None else {"follow_redirects": False}
    out = None
    for pause in (*WAKE_WAITS, None):
        try:
            if on_output is not None:
                stream = client.stream if client is not None else httpx.stream
                with stream("POST", url, json={**body, "stream": True}, headers=headers, timeout=wait, **kw) as r:
                    if r.status_code == 200 and "ndjson" in r.headers.get("content-type", ""):
                        out = _read_stream(r, on_output)
                    else:  # refused before it ran, or a runner from before the stream: one JSON answer
                        r.read()
            else:
                post = client.post if client is not None else httpx.post
                r = post(url, json=body, headers=headers, timeout=wait, **kw)
        except (httpx.ConnectError, httpx.ConnectTimeout) as e:
            if pause is None:
                raise RunnerDown(f"the remote computer did not answer ({type(e).__name__})") from None
            _sleep(pause)  # nothing was sent: the runner may be starting
            continue
        except httpx.HTTPError as e:
            raise RunnerDown(f"the remote computer did not answer ({type(e).__name__})") from None
        if pause is None or not _asleep(r):
            break
        _sleep(pause)
    if r.status_code == 429:
        if _error_of(r) == "session_quota":  # v5: this conversation used its computing time for the hour
            raise RunnerError("this conversation used its computing time on the remote computer for this hour; say so "
                              "and offer to continue later, or do the rest without it")  # fmt: skip
        raise RunnerError("the remote computer is busy; try again in a moment")
    if r.status_code in (401, 403):
        raise RunnerError("the remote computer refused the connection (configuration)")
    if out is None:
        try:
            out = r.json()
        except (ValueError, httpx.HTTPError, RuntimeError):  # RuntimeError: a stream that ended without its result
            out = None
    if isinstance(out, dict) and out.get("error") == "session_quota":  # said on the last line of a streamed answer
        raise RunnerError("this conversation used its computing time on the remote computer for this hour; say so "
                          "and offer to continue later, or do the rest without it")  # fmt: skip
    if r.status_code != 200 or not isinstance(out, dict) or not out.get("ok"):
        why = (out or {}).get("message") or (out or {}).get("error") or f"HTTP {r.status_code}"
        raise RunnerError(f"the remote computer could not run the code ({str(why)[:80]})")
    return out


MAX_TRANSFER = 20 * 1024 * 1024  # bytes of one file sent to, or read back from, the runner


def _call(cfg, route: str, body: dict, what: str, wait: float, client=None) -> dict:
    headers = {"Authorization": f"Bearer {cfg.runner_token}"}
    post = client.post if client is not None else httpx.post
    kw = {} if client is not None else {"follow_redirects": False}
    for pause in (*WAKE_WAITS, None):
        try:
            r = post(str(cfg.runner_url).rstrip("/") + route, json=body, headers=headers,
                     timeout=httpx.Timeout(wait, connect=CONNECT_S), **kw)  # fmt: skip
        except (httpx.ConnectError, httpx.ConnectTimeout) as e:
            if pause is None:
                raise RunnerDown(f"the remote computer did not answer ({type(e).__name__})") from None
            _sleep(pause)
            continue
        except httpx.HTTPError as e:
            raise RunnerDown(f"the remote computer did not answer ({type(e).__name__})") from None
        if pause is None or not _asleep(r):
            break
        _sleep(pause)
    try:
        out = r.json()
    except ValueError:
        out = None
    if r.status_code != 200 or not isinstance(out, dict) or not out.get("ok"):
        why = (out or {}).get("message") or (out or {}).get("error") or f"HTTP {r.status_code}"
        raise RunnerError(f"the remote computer could not {what} ({str(why)[:80]})")
    return out


def put_file(cfg, session: str, name: str, data: bytes, client=None) -> dict:
    """Put ``data`` as the file ``name`` in the session's folder on the runner: {name, bytes}."""
    if len(data) > MAX_TRANSFER:
        raise RunnerError(f"the file {name} is larger than {MAX_TRANSFER // 1048576} MB")
    body = {"session": session, "name": name, "data": base64.b64encode(data).decode("ascii")}
    return _call(cfg, "/v1/files", body, "take the file", 60.0, client)


def get_file(cfg, session: str, name: str, client=None) -> bytes:
    """The bytes of the session's file ``name`` on the runner."""
    out = _call(cfg, "/v1/file", {"session": session, "name": name}, "give the file back", 60.0, client)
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
    if not configured(cfg):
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
    if not configured(cfg):
        return None
    try:
        get = client.get if client is not None else httpx.get
        r = get(str(cfg.runner_url).rstrip("/") + "/healthz", timeout=CONNECT_S)
        return r.json() if r.status_code == 200 else None
    except (httpx.HTTPError, ValueError):
        return None
