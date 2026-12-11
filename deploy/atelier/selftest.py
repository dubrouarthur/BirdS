"""Atelier machine: the proof run. Standard library only (docs/ATELIER.md « Preuve »).

It talks to a Bird Runner over its HTTP contract, with the machine's own token read from the process environment, and
prints ONE line: ``ATELIER-SELFTEST {json}``. Nothing secret is printed: the token's length and alphabet, never a
character of it. Run inside the machine at start (ATELIER_SELFTEST_B64, see atelier.START_COMMAND) or from anywhere
that reaches it:

    ATELIER_URL=https://<machine> RUNNER_TOKEN=... python3 -I selftest.py

What it checks, each as a boolean a person or a test reads:
- the token is a long random one (64 lowercase hex), and a call without it, or with another, gets 401;
- /healthz: version, network « isolated », sessions « separated », registries offered;
- the work folder keeps a file from one start of the machine to the next (``boots``: lines of a marker file);
- pip and npm install a package inside the session's sandbox through the package gate, and the package runs;
- nothing else goes out: a request to another host is refused by the gate, a direct connection finds no network.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

URL = os.environ.get("ATELIER_URL") or f"http://127.0.0.1:{os.environ.get('PORT', '8080')}"
TOKEN = os.environ.get("RUNNER_TOKEN", "")
SESSION = os.environ.get("ATELIER_SELFTEST_SESSION", "atelier-selftest")
PIP_PACKAGE = os.environ.get("ATELIER_SELFTEST_PIP", "humanize")  # pure Python, a wheel, not in the image
NPM_PACKAGE = os.environ.get("ATELIER_SELFTEST_NPM", "is-odd")  # two tiny packages


def call(path: str, body: dict | None = None, token: str | None = TOKEN, timeout: float = 150) -> tuple[int, dict]:
    headers = {"Content-Type": "application/json"}
    if token is not None:
        headers["Authorization"] = "Bearer " + token
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(URL + path, data=data, headers=headers, method="POST" if data else "GET")  # noqa: S310
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 - the machine's own address
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {}
    except (OSError, ValueError) as e:
        return 0, {"error": type(e).__name__}


def sh(code: str, timeout: float = 120) -> dict:
    status, got = call("/v1/exec", {"session": SESSION, "kind": "shell", "code": code, "timeout": timeout})
    return {**got, "status": status}


def wait_ready(seconds: float = 60) -> dict:
    end = time.monotonic() + seconds
    while True:
        status, health = call("/healthz", token=None, timeout=5)
        if status == 200 or time.monotonic() > end:
            return health if status == 200 else {}
        time.sleep(0.5)


_PROBE = (
    "import socket, urllib.request\n"
    "try:\n"
    "    urllib.request.urlopen('https://example.com/', timeout=8); print('other=open')\n"
    "except Exception as e:\n"
    "    print('other=refused', type(e).__name__, str(e)[:60])\n"
    "try:\n"
    "    socket.create_connection(('1.1.1.1', 443), timeout=4).close(); print('direct=open')\n"
    "except OSError as e:\n"
    "    print('direct=refused', type(e).__name__)\n"
)


def main() -> int:
    out: dict = {"token": {"length": len(TOKEN), "hex64": bool(re.fullmatch(r"[0-9a-f]{64}", TOKEN))}}
    health = wait_ready()
    out["health"] = {k: health.get(k) for k in ("ok", "version", "network", "user", "sessions", "ready", "packages")}
    body = {"session": SESSION, "kind": "shell", "code": "true"}
    out["auth"] = {"no_token": call("/v1/exec", body, token=None)[0], "wrong_token": call("/v1/exec", body, token="x" * 64)[0]}

    t = time.monotonic()
    r = sh("date -u +%FT%TZ >> .atelier_boots; wc -l < .atelier_boots; df -P . | tail -1 | awk '{print $1, $2}'")
    lines = (r.get("stdout") or "").split("\n")
    out["folder"] = {"status": r["status"], "boots": int(lines[0]) if lines and lines[0].strip().isdigit() else None,
                     "device": lines[1].strip() if len(lines) > 1 else "", "ms": int((time.monotonic() - t) * 1000)}  # fmt: skip

    t = time.monotonic()
    r = sh(f"pip install --quiet --no-warn-script-location {PIP_PACKAGE} 2>&1 | tail -3; "
           f"python3 -c \"import {PIP_PACKAGE.replace('-', '_')} as m; print('imported', m.__name__)\"")  # fmt: skip
    out["pip"] = {"status": r["status"], "exit": r.get("exit_code"), "ok": f"imported {PIP_PACKAGE}" in (r.get("stdout") or ""),
                  "gate": r.get("packages"), "egress": r.get("egress"), "ms": int((time.monotonic() - t) * 1000),
                  "tail": (r.get("stdout") or r.get("stderr") or r.get("message") or "")[-160:]}  # fmt: skip

    t = time.monotonic()
    r = sh(f"npm install --loglevel error --fetch-retries 1 {NPM_PACKAGE} 2>&1 | tail -3; node -e \"console.log('required', require('{NPM_PACKAGE}')(3))\"")
    out["npm"] = {"status": r["status"], "exit": r.get("exit_code"), "ok": "required true" in (r.get("stdout") or ""),
                  "gate": r.get("packages"), "egress": r.get("egress"), "ms": int((time.monotonic() - t) * 1000),
                  "tail": (r.get("stdout") or r.get("stderr") or r.get("message") or "")[-160:]}  # fmt: skip

    status, r = call("/v1/exec", {"session": SESSION, "kind": "python", "code": _PROBE, "timeout": 30})
    text = r.get("stdout") or ""
    out["egress"] = {"status": status, "other_host_refused": "other=refused" in text, "direct_refused": "direct=refused" in text,
                     "denied": [e.get("host") for e in r.get("egress") or [] if isinstance(e, dict) and e.get("denied")],
                     "tail": text[-200:]}  # fmt: skip
    out["ok"] = bool(out["token"]["hex64"] and out["auth"] == {"no_token": 401, "wrong_token": 401}
                     and out["health"].get("network") == "isolated" and out["health"].get("sessions") == "separated"
                     and out["pip"]["ok"] and out["npm"]["ok"]
                     and out["egress"]["other_host_refused"] and out["egress"]["direct_refused"])  # fmt: skip
    sys.stdout.write("ATELIER-SELFTEST " + json.dumps(out, ensure_ascii=False, separators=(",", ":")) + "\n")
    sys.stdout.flush()
    return 0 if out["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
