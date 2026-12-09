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
import secrets

import httpx

MAX_CODE = 60_000  # characters sent to the runner
CONNECT_S = 5.0


class RunnerError(Exception):
    """The runner could not run the code (unreachable, refused, busy). The message is safe to show the model."""


def configured(cfg) -> bool:
    return bool(getattr(cfg, "runner_url", None) and getattr(cfg, "runner_token", None))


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


def execute(cfg, code: str, *, kind: str = "python", timeout: float = 10.0, session: str = "", client=None) -> dict:
    """Run ``code`` on the runner: {exit_code, stdout, stderr, timed_out, truncated, duration_ms, files}."""
    if not configured(cfg):
        raise RunnerError("no remote computer is configured on this deployment")
    if len(code) > MAX_CODE:
        raise RunnerError(f"the code is longer than {MAX_CODE} characters")
    url = str(cfg.runner_url).rstrip("/") + "/v1/exec"
    body = {"session": session or session_of(cfg), "kind": kind, "code": code, "timeout": timeout}
    headers = {"Authorization": f"Bearer {cfg.runner_token}"}
    wait = httpx.Timeout(timeout + 15.0, connect=CONNECT_S)
    try:
        post = client.post if client is not None else httpx.post
        kw = {} if client is not None else {"follow_redirects": False}
        r = post(url, json=body, headers=headers, timeout=wait, **kw)
    except httpx.HTTPError as e:
        raise RunnerError(f"the remote computer did not answer ({type(e).__name__})") from None
    if r.status_code == 429:
        raise RunnerError("the remote computer is busy; try again in a moment")
    if r.status_code in (401, 403):
        raise RunnerError("the remote computer refused the connection (configuration)")
    try:
        out = r.json()
    except ValueError:
        out = None
    if r.status_code != 200 or not isinstance(out, dict) or not out.get("ok"):
        why = (out or {}).get("message") or (out or {}).get("error") or f"HTTP {r.status_code}"
        raise RunnerError(f"the remote computer could not run the code ({str(why)[:80]})")
    return out


MAX_TRANSFER = 20 * 1024 * 1024  # bytes of one file sent to, or read back from, the runner


def _call(cfg, route: str, body: dict, what: str, wait: float, client=None) -> dict:
    headers = {"Authorization": f"Bearer {cfg.runner_token}"}
    try:
        post = client.post if client is not None else httpx.post
        kw = {} if client is not None else {"follow_redirects": False}
        r = post(str(cfg.runner_url).rstrip("/") + route, json=body, headers=headers,
                 timeout=httpx.Timeout(wait, connect=CONNECT_S), **kw)  # fmt: skip
    except httpx.HTTPError as e:
        raise RunnerError(f"the remote computer did not answer ({type(e).__name__})") from None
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
