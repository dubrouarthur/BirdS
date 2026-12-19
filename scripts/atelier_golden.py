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

``--chromium``: also the page check (``/v1/check-page``): playwright-core from ``deploy/runner/package-lock.json``
(``npm ci --ignore-scripts``), Playwright's « chrome-headless-shell » build (Ubuntu's ``chromium`` is a snap, which a
Sandbox cannot run) and its libraries, linked as ``/usr/bin/chromium``, Bird's three.js (``deploy/runner/web``) and the
checker. The self-test then also asks the runner for a real page check, and the machine's memory is sampled during it
(``check_mem``: lowest MemAvailable, in MiB). The checkpoint's name carries ``-browser``.

``--toolbox`` (implies ``--chromium``): the Atelier's toolbox (``deploy/atelier/toolbox``, docs/ATELIER.md « Boîte à
outils »): Python's scientific stack, notebooks, LibreOffice, pandoc, ffmpeg, ImageMagick, PostgreSQL on demand,
git, sqlite3, build-essential, jq, ripgrep, pnpm, Playwright for Python, Bird's commands (bird-shot, bird-convert,
bird-postgres, bird-new) and the offline Vite + React starter. Each install group says ok or FAILED; then
``toolbox/check.py`` proves every tool FROM A SESSION (a real task each) and the checkpoint is captured only when all
pass. The checkpoint's name carries ``-toolbox``.

Prints one JSON line (timings, checkpoint name, the self-test's verdict); never a token.
"""

from __future__ import annotations

import argparse
import base64
import gzip
import hashlib
import io
import json
import os
import re
import secrets
import sys
import tarfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from birds.workshop import RUNNER_ENV, railway  # noqa: E402
from birds.workshop.lifecycle import MachineSpec  # noqa: E402

FILES = {"/opt/bird-runner/runner.py": ROOT / "deploy/runner/runner.py",
         "/opt/bird-atelier/start.sh": ROOT / "deploy/atelier/start.sh",
         "/opt/bird-atelier/selftest.py": ROOT / "deploy/atelier/selftest.py"}  # fmt: skip
RUNNER = ROOT / "deploy/runner"
TOOLBOX = ROOT / "deploy/atelier/toolbox"
BROWSER_FILES = {f"/opt/bird-runner/{n}": RUNNER / n
                 for n in ("package.json", "package-lock.json", "check_page.cjs", "page_probe.cjs", "look_site.cjs")}
# the browser, detached: the driver exactly as locked, Playwright's headless shell (a snap cannot run here), its
# libraries (Playwright's own list for this system, else the usual ones), the fonts; then the link the runner expects
BROWSER = ("set -e; export DEBIAN_FRONTEND=noninteractive PLAYWRIGHT_BROWSERS_PATH=/opt/bird-runner/browsers; "
           "cd /opt/bird-runner && /usr/bin/npm ci --omit=dev --ignore-scripts --no-fund --no-audit && /usr/bin/npm cache clean --force; "
           "/usr/bin/node node_modules/playwright-core/cli.js install chromium-headless-shell; "
           "/usr/bin/node node_modules/playwright-core/cli.js install-deps chromium-headless-shell || "
           "apt-get install -y -qq --no-install-recommends libnss3 libnspr4 libatk1.0-0t64 libatk-bridge2.0-0t64 libcups2t64 "
           "libxkbcommon0 libxcomposite1 libxdamage1 libxfixes3 libxrandr2 libgbm1 libpango-1.0-0 libcairo2 libasound2t64 "
           "libdrm2 libxshmfence1; apt-get install -y -qq --no-install-recommends fonts-dejavu-core fonts-liberation; apt-get clean; "
           "ln -sf \"$(ls -d /opt/bird-runner/browsers/chromium_headless_shell-*/chrome-headless-shell-linux64/chrome-headless-shell | head -1)\" /usr/bin/chromium; "
           "/usr/bin/chromium --version > /opt/bird-runner/chromium-version.txt")  # fmt: skip
# the machine's runner settings: the very ones an Atelier machine gets from the manager (workshop.RUNNER_ENV), so that
# the proofs run under the limits a person's session will have
PROFILE = {"PORT": "8080", "RUNNER_PACKAGES": "pypi,npm", "RUNNER_WORK": "/work", "PYTHONUNBUFFERED": "1",
           **RUNNER_ENV}  # fmt: skip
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


def web_tar() -> bytes:
    """``deploy/runner/web`` (Bird's three.js) as a tar, reproducible: same files, same bytes."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        for f in sorted((RUNNER / "web").rglob("*")):
            if f.is_file():
                info = tar.gettarinfo(str(f), arcname=str(f.relative_to(RUNNER)))
                info.mtime, info.uid, info.gid, info.uname, info.gname, info.mode = 0, 0, 0, "", "", 0o644
                tar.addfile(info, f.open("rb"))
    return buf.getvalue()


def toolbox_tar() -> bytes:
    """``deploy/atelier/toolbox`` as a tar, reproducible (the commands keep their mode)."""
    needed = ("install.sh", "check.py", "bird-shot.cjs", "bird-convert")
    missing = [name for name in needed if not (TOOLBOX / name).is_file() or (TOOLBOX / name).is_symlink()]
    if missing:
        raise SystemExit("Incomplete deploy/atelier/toolbox, missing required sources: " + ", ".join(missing))
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        for f in sorted(TOOLBOX.rglob("*")):
            if f.is_file() and "__pycache__" not in f.parts and "node_modules" not in f.parts:
                info = tar.gettarinfo(str(f), arcname=str(f.relative_to(TOOLBOX)))
                info.mtime, info.uid, info.gid, info.uname, info.gname = 0, 0, 0, "", ""
                info.mode = 0o755 if os.access(f, os.X_OK) else 0o644
                tar.addfile(info, f.open("rb"))
    return buf.getvalue()


def checkpoint_name(browser: bool = False, toolbox: bool = False) -> str:
    version = re.search(r"^VERSION = (\d+)", FILES["/opt/bird-runner/runner.py"].read_text(), re.M).group(1)
    parts = [p.read_bytes() for p in FILES.values()]
    if browser or toolbox:
        parts += [p.read_bytes() for p in BROWSER_FILES.values()] + [web_tar()]
    if toolbox:
        parts += [toolbox_tar(), json.dumps(PROFILE, sort_keys=True).encode()]
    h = hashlib.sha256(b"".join(parts)).hexdigest()[:8]
    return f"bird-runner-v{version}-{h}" + ("-toolbox" if toolbox else "-browser" if browser else "")


def run(drv, sid: str, command: str, timeout: int = 60) -> dict:
    got = drv.exec(sid, command, timeout)
    if got["exit_code"] != 0:
        raise SystemExit(f"step failed ({got['exit_code']}): {command[:60]}… {(got['stdout'] + got['stderr'])[-300:]}")
    return got


def upload(drv, sid: str, dest: str, src, chunk: int = 15000) -> None:
    raw = src if isinstance(src, bytes) else src.read_bytes()
    data = base64.b64encode(gzip.compress(raw, 9, mtime=0)).decode()
    run(drv, sid, f"rm -f {dest}.b64")
    for i in range(0, len(data), chunk):
        run(drv, sid, f"printf %s '{data[i:i + chunk]}' >> {dest}.b64")
    got = run(drv, sid, f"base64 -d {dest}.b64 | gunzip > {dest} && rm {dest}.b64 && sha256sum {dest}")
    if got["stdout"].split()[0] != hashlib.sha256(raw).hexdigest():
        raise SystemExit(f"copy of {dest} differs")


def detached(drv, sid: str, script: str, name: str, limit_s: int = 600, poll_s: float = 5) -> None:
    """A long root command, detached and polled (a command held ~100 s comes back without an answer). ``poll_s``:
    every read is one Railway API call (1 000 an hour): a long step reads less often."""
    # the script in its own group: a redirection of its own (« > steps.txt ») wins over the log's (measured 12/12/2026:
    # without it, « cmd > a > log » sent everything to the log and the step lines were never read)
    run(drv, sid, f"(setsid sh -c '({script}) > /tmp/atelier_{name}.log 2>&1; echo $? > /tmp/atelier_{name}.done' "
                  ">/dev/null 2>&1 </dev/null &)")  # fmt: skip
    t = time.monotonic()
    while True:
        got = drv.exec(sid, f"cat /tmp/atelier_{name}.done 2>/dev/null", 10)
        if got["stdout"].strip():
            break
        if time.monotonic() - t > limit_s:
            raise SystemExit(f"{name} did not finish in {limit_s} s")
        time.sleep(poll_s)
    if got["stdout"].strip() != "0":
        raise SystemExit(f"{name} failed: " + drv.exec(sid, f"tail -8 /tmp/atelier_{name}.log", 10)["stdout"])


def check_body(token_session: str) -> bytes:
    """A real page check (a small page and its button), as Bird's server sends it."""
    from birds.canvas import pagecheck
    from birds.web.canvas_web import FRAME_CSP, FRAME_HTML

    page = {"index.html": "<!doctype html><title>t</title><h1 id=t>Bonjour</h1><button id=b>+</button>"
                          "<script>document.getElementById('b').onclick=()=>{document.getElementById('t').textContent='ok'}</script>"}  # fmt: skip
    files = [{"name": n, "text": t} for n, t in page.items()]
    return json.dumps({"session": token_session, "doc": {"kind": "code", "code": {"files": files}},
                       "bundler": pagecheck.bundler(), "frame": {"html": FRAME_HTML, "csp": FRAME_CSP},
                       "widths": [360, 1280], "shot": 0, "timeout": 15}).encode()  # fmt: skip


# the page check from inside the machine, MemAvailable sampled every 0.1 s meanwhile (lowest, MiB)
CHECK = ("(while :; do awk '/MemAvailable/{print $2}' /proc/meminfo; sleep 0.1; done) >/tmp/atelier_mem.log 2>&1 </dev/null & "
         "MP=$!; "
         "B=$(awk '/MemAvailable/{print $2}' /proc/meminfo); "
         "curl -sS -m 40 -H \"Authorization: Bearer $RUNNER_TOKEN\" -H 'content-type: application/json' "
         "--data-binary @/tmp/atelier_check.json http://127.0.0.1:8080/v1/check-page | /usr/bin/python3 -c "
         "'import json,sys; d=json.load(sys.stdin); print(json.dumps({k: d.get(k) for k in "
         "(\"ok\", \"rendered\", \"errors\", \"duration_ms\", \"error\", \"message\", \"timed_out\") if k in d}))'; "
         "kill $MP; "
         "echo mem_before_mb $((B/1024)) mem_low_mb $(( $(sort -n /tmp/atelier_mem.log | head -1) / 1024 )) "
         "memtotal_mb $(( $(awk '/MemTotal/{print $2}' /proc/meminfo) / 1024 ))")  # fmt: skip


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
    ap.add_argument("--chromium", action="store_true", help="add the page check's browser (see above)")
    ap.add_argument("--toolbox", action="store_true", help="add the toolbox (see above); implies --chromium")
    ap.add_argument("--engine", action="store_true", help="add Bird's engine (scripts/atelier_engine_image.py, "
                                                          "docs/ENGINE.md); implies --toolbox")
    ap.add_argument("--engine-bundle", default="", help="Bird's engine build (.tgz); else the pinned stand-in")
    ap.add_argument("--memory-gb", type=float, default=railway.DEFAULT_MEMORY_GB)
    ap.add_argument("--keep", action="store_true", help="build and prove, but capture nothing (a trial)")
    a = ap.parse_args(argv)
    a.toolbox = a.toolbox or a.engine
    a.chromium = a.chromium or a.toolbox
    # Assemble before allocating a billable machine and reuse the exact bytes for upload.
    toolbox = toolbox_tar() if a.toolbox else None
    import httpx

    drv = railway.RailwayDriver(os.environ.get(railway.TOKEN_VAR) or "proxy-injected", a.environment, region=a.region,
                                memory_gb=a.memory_gb, client=client(httpx))  # fmt: skip
    out, t0 = {"region": a.region, "memory_gb": a.memory_gb, "browser": a.chromium, "toolbox": a.toolbox}, time.monotonic()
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
        t = time.monotonic()
        detached(drv, sid, INSTALL, "install")
        out["install_s"] = round(time.monotonic() - t, 1)
        t = time.monotonic()
        for dest, src in FILES.items():
            upload(drv, sid, dest, src)
        if a.chromium:
            for dest, src in BROWSER_FILES.items():
                upload(drv, sid, dest, src)
            upload(drv, sid, "/opt/bird-runner/web.tar", web_tar())
            run(drv, sid, "cd /opt/bird-runner && tar -xf web.tar && rm web.tar")
        if a.toolbox:
            upload(drv, sid, "/opt/bird-atelier/toolbox.tar", toolbox)
            run(drv, sid, "rm -rf /opt/bird-atelier/toolbox && mkdir -p /opt/bird-atelier/toolbox && cd /opt/bird-atelier/toolbox "
                          "&& tar -xf ../toolbox.tar && rm ../toolbox.tar")  # fmt: skip
        out["copy_s"] = round(time.monotonic() - t, 1)
        if a.chromium:
            t = time.monotonic()
            detached(drv, sid, BROWSER.replace("'", "'\\''"), "browser", 900)
            out["browser_s"] = round(time.monotonic() - t, 1)
            out["chromium"] = drv.exec(sid, "cat /opt/bird-runner/chromium-version.txt; du -sm /opt/bird-runner | cut -f1",
                                       10)["stdout"].split("\n")[:2]  # fmt: skip
        if a.toolbox:  # after the browser: the commands drive /usr/bin/chromium with the runner's playwright-core
            t = time.monotonic()
            disk0 = drv.exec(sid, "df -Pm / | awk 'NR==2{print $3}'", 10)["stdout"].strip()
            detached(drv, sid, "sh /opt/bird-atelier/toolbox/install.sh > /tmp/atelier_toolbox_steps.txt", "toolbox", 2400, 15)
            steps = drv.exec(sid, "cat /tmp/atelier_toolbox_steps.txt", 10)["stdout"].split("\n")
            out["toolbox_s"] = round(time.monotonic() - t, 1)
            out["toolbox_install"] = {w[0]: w[1] for w in (ln.split() for ln in steps) if len(w) == 2}
            out["disk_mb"] = {"before": int(disk0 or 0), "after": int(out["toolbox_install"].pop("disk_used_mb", 0) or 0)}
            out["toolbox_manifest"] = json.loads(drv.exec(sid, "cat /opt/bird-atelier/toolbox.json", 10)["stdout"] or "{}")
            failed = [k for k, v in out["toolbox_install"].items() if v != "ok"]
            if failed:
                log = drv.exec(sid, "tail -c 1500 /var/log/bird-toolbox.log", 10)["stdout"]
                raise SystemExit("toolbox install failed: " + json.dumps({"failed": failed, "log": log[-1500:]}))
        run(drv, sid, "chmod -R a+rX,go-w /opt/bird-runner /opt/bird-atelier && chmod 755 /opt/bird-atelier/start.sh")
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
        if a.chromium:
            health = json.loads(run(drv, sid, "curl -fsS -m 5 http://127.0.0.1:8080/healthz")["stdout"] or "{}")
            out["health_browser"] = {k: health.get(k) for k in ("browser", "look", "check")}
            if health.get("browser") is not True:
                raise SystemExit("the runner found no browser: " + json.dumps(out))
            upload(drv, sid, "/tmp/atelier_check.json", check_body("golden-check"))
            got = drv.exec(sid, CHECK, 60)["stdout"].strip().splitlines()
            answer, mem = (got[0] if got else ""), (got[-1].split() if got else [])
            try:
                res = json.loads(answer)
            except ValueError:
                res = {"raw": answer[:200]}
            out["check"] = {k: res.get(k) for k in ("ok", "rendered", "errors", "duration_ms", "error", "raw") if k in res}
            out["check_mem"] = dict(zip(mem[0::2], mem[1::2], strict=False))
            if res.get("ok") is not True:
                raise SystemExit("page check failed: " + json.dumps(out))
        if a.toolbox:  # every tool, from a real session, under the session's own limits
            t = time.monotonic()
            # « ; true »: a failed check is read below, with each tool's verdict (its exit code says only « not ok »)
            detached(drv, sid, "cd /tmp && /usr/bin/python3 -I /opt/bird-atelier/toolbox/check.py "
                               "> /tmp/atelier_toolbox_check.txt; true", "toolcheck", 900, 10)  # fmt: skip
            line = next((ln for ln in drv.exec(sid, "cat /tmp/atelier_toolbox_check.txt", 15)["stdout"].splitlines()
                         if ln.startswith("ATELIER-TOOLBOX ")), "")  # fmt: skip
            out["toolbox_check"] = json.loads(line.split(" ", 1)[1]) if line else {}
            out["toolbox_check_s"] = round(time.monotonic() - t, 1)
        if a.toolbox and out["toolbox_check"].get("ok") is not True:
            log = "" if out["toolbox_check"] else drv.exec(sid, "tail -c 800 /tmp/atelier_toolcheck.log", 10)["stdout"]
            raise SystemExit("toolbox check failed: " + json.dumps(out["toolbox_check"]) + log)
        if a.engine:  # Bird's engine, installed, sealed and proven from a session (docs/ENGINE.md « Image »)
            from atelier_engine_image import install as engine_install
            from atelier_engine_image import prove as engine_prove

            engine_install(drv, sid, out, Path(a.engine_bundle) if a.engine_bundle else None)
            engine_prove(drv, sid, out)
        if a.keep:  # a trial: nothing is captured, the machine goes
            out["checkpoint"], out["total_s"] = None, round(time.monotonic() - t0, 1)
            sys.stdout.write("ATELIER-GOLDEN " + json.dumps(out, separators=(",", ":")) + "\n")
            return 0
        run(drv, sid, CLEAN)
        name = checkpoint_name(a.chromium, a.toolbox)
        if a.engine:
            from atelier_engine_image import engine_hash

            name += "-e" + engine_hash(Path(a.engine_bundle) if a.engine_bundle else None)
        t = time.monotonic()
        # a machine with the toolbox (≈ 4 GB written) takes longer to capture than a call waits (measured 12/12/2026:
        # the answer did not come in 120 s, the point was there): wait longer, then ask the list before giving up
        try:
            got = drv._gql(CHECKPOINT, {"environmentId": a.environment, "name": name, "sandboxId": sid},
                           600)["sandboxCheckpointCreate"]  # fmt: skip
        except railway.DriverError:
            got = {}
            for _ in range(60):
                got = next((c for c in drv._gql(CHECKPOINTS, {"environmentId": a.environment})["sandboxCheckpoints"]
                            if c["key"] == name), {})  # fmt: skip
                if got:
                    break
                time.sleep(10)
            if not got:
                raise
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
