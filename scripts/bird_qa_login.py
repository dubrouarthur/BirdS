"""Operator-run Bird test session. No private login API, stored identity or token file.

Use a dedicated address containing +bird-qa and a one-time email code. Imports
for live probes use qa_session(address, read_code) as a context manager. Never
log the client, request, response or headers. No real account in offline CI.
"""

import getpass
import re
import ssl
import sys
from collections.abc import Callable
from contextlib import contextmanager

import httpx

ORIGIN = "https://www.askbird.io"
_ADDRESS = re.compile(r"[a-z0-9._-]+\+bird-qa(?:-[a-z0-9]+)?@[a-z0-9.-]+\.[a-z]{2,}")


class ProbeError(RuntimeError):
    """Contains the failed step only, not a server message or personal data."""


def _call(client, step, data=None):
    try:
        path = "/api/auth/" + step
        r = client.get(path) if data is None else client.post(path, json=data)
        if r.status_code != 200:
            raise ProbeError(f"{step} (HTTP {r.status_code})")
        result = r.json()
        if not isinstance(result, dict):
            raise ProbeError(step)
        return result
    except (httpx.HTTPError, ValueError):
        raise ProbeError(step) from None


def _host_only(request):
    if (request.url.scheme, request.url.host, request.url.port) != ("https", "www.askbird.io", None):
        raise ProbeError("origin")


@contextmanager
def qa_session(address: str, read_code: Callable[[], str], *, transport=None, already_sent=False):
    """One user-initiated login, no resend, always close the session after verification."""
    address = address.strip().lower()
    if not _ADDRESS.fullmatch(address):
        raise ProbeError("dedicated QA email required")
    with httpx.Client(base_url=ORIGIN, headers={"Origin": ORIGIN}, timeout=45, transport=transport,
                      trust_env=False, verify=ssl.create_default_context(), follow_redirects=False,
                      event_hooks={"request": [_host_only]}) as client:
        if not already_sent and _call(client, "start", {"email": address}).get("ok") is not True:
            raise ProbeError("start")
        code = read_code().strip()
        if not re.fullmatch(r"(?:[0-9]{6,10}|[a-f0-9]{56})", code):
            raise ProbeError("code format")
        signed_in = False
        try:
            verified = _call(client, "verify", {"email": address, "code": code})
            del code
            cookies = [c for c in client.cookies.jar if c.name == "bird_s"]
            if len(cookies) != 1 or not (cookies[0].secure and cookies[0].path == "/api"
                                        and cookies[0].has_nonstandard_attr("HttpOnly")
                                        and not cookies[0].domain_specified):
                raise ProbeError("session cookie")
            for receipt in (verified, _call(client, "me")):
                member = receipt.get("account")
                if not isinstance(member, dict) or member.get("email") != address:
                    raise ProbeError("account mismatch")
            signed_in = True
            yield client
        finally:
            if "bird_s" in client.cookies:
                if _call(client, "logout", {}).get("ok") is not True or "bird_s" in client.cookies:
                    raise ProbeError("logout")
            if signed_in and _call(client, "me").get("account", False) is not None:
                raise ProbeError("logout not confirmed")


if __name__ == "__main__":
    if not sys.stdin.isatty():
        raise SystemExit("Interactive terminal required")
    try:
        with qa_session(getpass.getpass("QA email: "), lambda: getpass.getpass("One-time code: ")):
            print("Bird QA login verified")
        print("Bird QA logout verified")
    except ProbeError as exc:
        raise SystemExit(str(exc)) from None
