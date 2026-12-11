"""Build the Atelier's golden checkpoint on Railway: a Sandbox with the Bird Runner installed, proven, then captured.

Every Atelier machine boots from this checkpoint (``BIRD_ATELIER_CHECKPOINT``) and only runs ``start.sh`` once
(docs/ATELIER.md « Machine dorée »). One checkpoint per runner version; the machine used to build it is destroyed.

    BIRD_ATELIER_RAILWAY_TOKEN=<project token> .venv/bin/python scripts/atelier_golden.py [--region R] [--prune]

(in a session whose proxy injects the token, give ``proxy-injected``). Steps, all through ``RailwayDriver``:

1. create a fresh Sandbox (standard image, Ubuntu) with a published domain on 8080 and a throw-away runner token;
2. install the system Python, pip, Node.js and npm that the runner's jailed runs find on ``/usr/bin`` (the image's own
   tools live under /root, out of reach of a session's uid), the ``sandbox`` user, and lift Ubuntu's « externally
   managed » marker (installs only ever happen inside a session's folder, through the gate);
3. copy ``deploy/runner/runner.py``, ``deploy/atelier/start.sh`` and ``deploy/atelier/selftest.py`` (gzip + base64,
   15 000-character commands: 34 000 is refused);
4. ``start.sh`` then ``selftest.py`` against the machine's own PUBLIC domain: refuses to capture unless ``"ok": true``;
5. stop the runner, empty /work, drop the kernel rule, capture ``bird-runner-v<VERSION>-<hash>``; destroy the machine;
6. ``--prune``: delete the other checkpoints of the environment.

Prints one JSON line (timings, checkpoint name, the self-test's verdict); never a token.
"""

from __future__ import annotations

import argparse
import base64
import gzip
import hashlib
import json
import os
import re
import secrets
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from birds.workshop import railway  # noqa: E402
from birds.workshop.lifecycle import MachineSpec  # noqa: E402

FILES = {"/opt/bird-runner/runner.py": ROOT / "deploy/runner/runner.py",
         "/opt/bird-atelier/start.sh": ROOT / "deploy/atelier/start.sh",
         "/opt/bird-atelier/selftest.py": ROOT / "deploy/atelier/selftest.py"}  # fmt: skip
PROFILE = {"PORT": "8080", "RUNNER_PACKAGES": "pypi,npm", "RUNNER_STRICT": "1", "RUNNER_WORK": "/work",
           "RUNNER_SESSION_TTL_S": "86400", "RUNNER_SESSION_MB": "1500", "RUNNER_PACKAGE_MB": "600",
           "RUNNER_MAX_TIMEOUT_S": "600", "RUNNER_SESSION_RUN_S": "3600", "RUNNER_BG_MAX_S": "7200",
           "PYTHONUNBUFFERED": "1"}  # fmt: skip
INSTALL = ("export DEBIAN_FRONTEND=noninteractive; apt-get update -qq && apt-get install -y -qq --no-install-recommends "
           "python3 python3-pip nodejs npm util-linux procps curl nftables && apt-get clean; "
           "rm -f /usr/lib/python3*/EXTERNALLY-MANAGED; id sandbox >/dev/null 2>&1 || useradd --create-home --uid 10001 sandbox; "
           "mkdir -p /opt/bird-runner /opt/bird-atelier /work")  # fmt: skip
CLEAN = ('pkill -x -f "/usr/bin/python3 -I /opt/bird-runner/runner.py"; sleep 1; rm -rf /work/* /work/.[!.]* '
         "/var/log/bird-runner.log /tmp/atelier_* ; nft delete table inet bird 2>/dev/null; true")  # fmt: skip
CHECKPOINT = ("mutation sandboxCheckpointCreate($environmentId: String!, $name: String!, $sandboxId: String!) "
              "{ sandboxCheckpointCreate(environmentId: $environmentId, name: $name, sandboxId: $sandboxId) { id key createdAt } }")  # fmt: skip
CHECKPOINTS = "query sandboxCheckpoints($environmentId: String!) { sandboxCheckpoints(environmentId: $environmentId) { id key createdAt } }"
CHECKPOINT_DELETE = ("mutation sandboxCheckpointDelete($environmentId: String!, $id: ID!) "
                     "{ sandboxCheckpointDelete(environmentId: $environmentId, id: $id) }")  # fmt: skip
ENVIRONMENT = "7c63619a-f7e4-4c9e-8883-63dd4fafd923"  # « bird-atelier » / « sandboxes »: nothing else lives there


def checkpoint_name() -> str:
    version = re.search(r"^VERSION = (\d+)", FILES["/opt/bird-runner/runner.py"].read_text(), re.M).group(1)
    h = hashlib.sha256(b"".join(p.read_bytes() for p in FILES.values())).hexdigest()[:8]
    return f"bird-runner-v{version}-{h}"


def run(drv, sid: str, command: str, timeout: int = 60) -> dict:
    got = drv.exec(sid, command, timeout)
    if got["exit_code"] != 0:
        raise SystemExit(f"step failed ({got['exit_code']}): {command[:60]}… {(got['stdout'] + got['stderr'])[-300:]}")
    return got


def upload(drv, sid: str, dest: str, src: Path, chunk: int = 15000) -> None:
    data = base64.b64encode(gzip.compress(src.read_bytes(), 9, mtime=0)).decode()
    run(drv, sid, f"rm -f {dest}.b64")
    for i in range(0, len(data), chunk):
        run(drv, sid, f"printf %s '{data[i:i + chunk]}' >> {dest}.b64")
    got = run(drv, sid, f"base64 -d {dest}.b64 | gunzip > {dest} && rm {dest}.b64 && sha256sum {dest}")
    if got["stdout"].split()[0] != hashlib.sha256(src.read_bytes()).hexdigest():
        raise SystemExit(f"copy of {dest} differs")


def client(httpx):
    """With the placeholder « proxy-injected », the header is left out: the session's proxy adds the real one."""

    def drop_placeholder(request):
        if request.headers.get("project-access-token") == "proxy-injected":
            del request.headers["project-access-token"]

    return httpx.Client(timeout=120, trust_env=True, event_hooks={"request": [drop_placeholder]})


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--environment", default=os.environ.get(railway.ENVIRONMENT_VAR) or ENVIRONMENT)
    ap.add_argument("--region", default=railway.DEFAULT_REGION)
    ap.add_argument("--prune", action="store_true", help="delete the environment's other checkpoints")
    a = ap.parse_args(argv)
    import httpx

    drv = railway.RailwayDriver(os.environ.get(railway.TOKEN_VAR) or "proxy-injected", a.environment, region=a.region,
                                client=client(httpx))  # fmt: skip
    out, t0 = {"region": a.region}, time.monotonic()
    spec = MachineSpec("bird-golden", {**PROFILE, "RUNNER_TOKEN": secrets.token_hex(32)}, idle_min=15, packages=True)
    info = drv.create(spec)
    sid = info.id
    try:
        while info.status == "creating":
            time.sleep(0.5)
            info = drv.status(sid)
        out["running_s"] = round(time.monotonic() - t0, 1)
        if info.status != "running":
            raise SystemExit(f"sandbox {info.status}")
        t = time.monotonic()  # the install, detached and polled: a command held ~100 s comes back without an answer
        run(drv, sid, f"(setsid sh -c '{INSTALL} > /tmp/atelier_install.log 2>&1; echo $? > /tmp/atelier_install.done' "
                      ">/dev/null 2>&1 </dev/null &)")  # fmt: skip
        while True:
            got = drv.exec(sid, "cat /tmp/atelier_install.done 2>/dev/null", 10)
            if got["stdout"].strip():
                break
            if time.monotonic() - t > 600:
                raise SystemExit("install did not finish in 10 minutes")
            time.sleep(5)
        if got["stdout"].strip() != "0":
            raise SystemExit("install failed: " + drv.exec(sid, "tail -5 /tmp/atelier_install.log", 10)["stdout"])
        out["install_s"] = round(time.monotonic() - t, 1)
        t = time.monotonic()
        for dest, src in FILES.items():
            upload(drv, sid, dest, src)
        run(drv, sid, "chmod -R a+rX,go-w /opt/bird-runner /opt/bird-atelier && chmod 755 /opt/bird-atelier/start.sh")
        out["copy_s"] = round(time.monotonic() - t, 1)
        t = time.monotonic()
        drv.start(sid, spec)
        out["start_s"] = round(time.monotonic() - t, 1)
        got = drv.exec(sid, "cd /tmp && ATELIER_SELFTEST_SESSION=golden ATELIER_URL=https://$RAILWAY_PUBLIC_DOMAIN_8080 "
                            "/usr/bin/python3 -I /opt/bird-atelier/selftest.py", 90)  # fmt: skip
        line = next((ln for ln in got["stdout"].splitlines() if ln.startswith("ATELIER-SELFTEST ")), "")
        verdict = json.loads(line.split(" ", 1)[1]) if line else {}
        out["selftest"] = {k: verdict.get(k) for k in ("ok", "health", "auth")} | {
            "pip": (verdict.get("pip") or {}).get("ok"), "npm": (verdict.get("npm") or {}).get("ok"),
            "egress": {k: (verdict.get("egress") or {}).get(k) for k in ("other_host_refused", "direct_refused")}}  # fmt: skip
        if verdict.get("ok") is not True:
            raise SystemExit("self-test failed: " + json.dumps(out["selftest"]))
        run(drv, sid, CLEAN)
        name = checkpoint_name()
        t = time.monotonic()
        got = drv._gql(CHECKPOINT, {"environmentId": a.environment, "name": name, "sandboxId": sid})["sandboxCheckpointCreate"]
        out["checkpoint"], out["checkpoint_s"] = got["key"], round(time.monotonic() - t, 1)
        if a.prune:
            old = [c["id"] for c in drv._gql(CHECKPOINTS, {"environmentId": a.environment})["sandboxCheckpoints"]
                   if c["key"] != name]  # fmt: skip
            for cid in old:
                drv._gql(CHECKPOINT_DELETE, {"environmentId": a.environment, "id": cid})
            out["pruned"] = old
    finally:
        drv.destroy(sid)
    out["total_s"] = round(time.monotonic() - t0, 1)
    sys.stdout.write("ATELIER-GOLDEN " + json.dumps(out, separators=(",", ":")) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
