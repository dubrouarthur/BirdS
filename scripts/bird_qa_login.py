"""Operator-run Bird test session. No stored identity or token file.

Use a dedicated address containing +bird-qa and a one-time code or a password in the timed QA window. Imports
for live probes use qa_session(address, read_code) as a context manager. Never
log the client, request, response or headers. No real account in offline CI.
"""

import argparse
import getpass
import hashlib
import re
import secrets
import ssl
import sys
import warnings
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
def qa_session(address: str, read_code: Callable[[], str], *, transport=None, already_sent=False, password=False):
    """One user-initiated login, no resend, always close the session after verification."""
    if not isinstance(password, bool) or (password and already_sent):
        raise ProbeError("choose a single QA login method")
    address = address.strip().lower()
    if not _ADDRESS.fullmatch(address):
        raise ProbeError("dedicated QA email required")
    with httpx.Client(base_url=ORIGIN, headers={"Origin": ORIGIN}, timeout=45, transport=transport,
                      trust_env=False, verify=ssl.create_default_context(), follow_redirects=False,
                      event_hooks={"request": [_host_only]}) as client:
        signed_in = False
        try:
            if password:
                # The callback supplies the secret only at use time. Never fall back
                # to sending mail or creating an account on a failed password.
                secret = read_code()
                if not isinstance(secret, str) or not 1 <= len(secret) <= 512:
                    raise ProbeError("password format")
                try:
                    verified = _call(client, "qa/password", {"email": address, "password": secret})
                finally:
                    del secret
            else:
                if not already_sent and _call(client, "start", {"email": address}).get("ok") is not True:
                    raise ProbeError("start")
                code = read_code().strip()
                if not re.fullmatch(r"(?:[0-9]{6,10}|[a-f0-9]{56})", code):
                    raise ProbeError("code format")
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


def sandbox_probe(client):
    """Test a disposable project on the verified QA account. No real API call, VM or plan change."""
    header = {}

    def request(path, body=None, status=200):
        try:
            response = client.request("GET" if body is None else "POST", "/api/" + path,
                                      headers=header, **({} if body is None else {"json": body}))
            if response.status_code != status:
                raise ProbeError(f"{path} (HTTP {response.status_code})")
            data = response.json()
            if not isinstance(data, dict) or sample in response.text:
                raise ProbeError("unsafe response")
            return data
        except (httpx.HTTPError, ValueError):
            raise ProbeError(path) from None

    sample = secrets.token_urlsafe(27)
    account = request("auth/me").get("account") or {}
    email = str(account.get("email") or "").strip().lower()
    if not _ADDRESS.fullmatch(email) or request("health").get("quota", {}).get("plan", {}).get("id") != "pro":
        raise ProbeError("verified Premium QA account required")
    header["X-Bird-Workspace"] = hashlib.sha256(("bird-owner|" + email).encode()).hexdigest()[:16]
    cloud = request("session/cloud", {})
    if cloud.get("private_chat") is not True or cloud.get("projects") is not True:
        raise ProbeError("private projects required")
    name = "QA sandbox " + secrets.token_hex(10)
    new = request("code/project/new", {"name": name, "files": [{"path": "README.md", "text": "# " + name}]})
    project = new.get("project")
    if not re.fullmatch(r"cp_[0-9a-f]{32}", project or "") or new.get("name") != name:
        raise ProbeError("creation not confirmed")

    def find():
        items = request("code/project/list", {"projects": [project]}).get("projects")
        if not isinstance(items, list):
            raise ProbeError("inventory")
        return [r for r in items if r.get("project") == project]

    def owned():
        rows = find()
        if len(rows) != 1 or rows[0].get("name") != name or not rows[0].get("ref"):
            raise ProbeError("cannot confirm disposable project")
        return rows[0]["ref"]

    def settings(**changes):
        return request("session/environment", {"project": project, **changes})

    try:
        owned()
        initial = settings()
        if not initial.get("secret_storage") or not initial.get("public_web") or not initial.get("revision"):
            raise ProbeError("web or key storage unavailable")
        api = {"url": "https://api.example.org/report", "auth": "x-api-key"}
        hosts = ["api.example.org"]
        updated = settings(revision=initial["revision"], mode="hosts", hosts=hosts, packages=False,
                           secrets={"REPORT": {**api, "value": sample}}, variables={"REGION": "QA"},
                           ports=[5173], instructions="Verify the report.")
        expected = {"package_access": False, "ports": [5173], "variables": ["REGION"],
                    "secrets": [{"name": "REPORT", **api}], "instructions": "Verify the report."}
        web = updated.get("public_web", {})
        if (web.get("mode") != "hosts" or web.get("hosts") != hosts or updated != settings()
                or not updated.get("revision") or any(updated.get(k) != v for k, v in expected.items())):
            raise ProbeError("sandbox readback")
        request("session/environment", {"project": project, "revision": initial["revision"], "mode": "off"}, 409)
        if settings() != updated:
            raise ProbeError("stale revision accepted")
        settings(revision=updated["revision"], mode="off", secrets={"REPORT": None},
                 variables={"REGION": None}, ports=[], instructions="")
        final = settings()
        if (final.get("public_web", {}).get("mode") != "off"
                or any(final.get(k) != [] for k in ("secrets", "ports", "variables"))):
            raise ProbeError("revocation")
    finally:
        # A fresh signed reference covers only this probe's randomly named repository.
        result = request("code/project/delete", {"ref": owned(), "confirm": True})
        if result.get("ok") is not True or result.get("archive_removed") is False or find():
            raise ProbeError("cleanup not confirmed")


class _QAParser(argparse.ArgumentParser):
    def error(self, message):
        # argparse echoes malformed arguments, which may contain a pasted password.
        self.exit(2, "Use --password or --sandbox without values. Enter credentials at the prompts only.\n")


def _masked(prompt):
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        try:
            return getpass.getpass(prompt)
        except (getpass.GetPassWarning, EOFError, OSError):
            raise ProbeError("secure interactive input unavailable") from None


if __name__ == "__main__":
    parser = _QAParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--sandbox", action="store_true", help="Create, verify and remove one Premium QA project")
    parser.add_argument("--password", action="store_true", help="Prompt for the QA password without sending email")
    args = parser.parse_args()
    if not sys.stdin.isatty():
        raise SystemExit("Interactive terminal required")
    try:
        prompt = "QA password: " if args.password else "One-time code: "
        with qa_session(_masked("QA email: "), lambda: _masked(prompt), password=args.password) as client:
            print("Bird QA login verified")
            if args.sandbox:
                sandbox_probe(client)
                print("Sandbox settings, stale revision, revocation and cleanup verified")
        print("Bird QA logout verified")
    except ProbeError as exc:
        raise SystemExit(str(exc)) from None
