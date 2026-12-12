"""Bird's engine in the Atelier's golden image (docs/ENGINE.md « Image »): the image step, its proof, and a layered
capture on top of an existing golden checkpoint.

Used by ``scripts/atelier_golden.py --engine`` (a full build), or on its own to ADD the engine to a checkpoint that
already has the runner and the toolbox (minutes instead of the toolbox's 40):

    .venv/bin/python scripts/atelier_engine_image.py --layer-on bird-runner-v10-<sha>-toolbox [--bundle FILE] [--keep]

(in a session whose proxy injects the Railway project token). Steps, all as root inside a throw-away machine of
« bird-atelier » / « sandboxes »: ``deploy/atelier/engine`` (+ the engine's LICENSE and NOTICE, + Bird's build
``--bundle`` when given) unpacked in /opt/bird-atelier/engine → ``install.sh`` (Bird's build, else the pinned stand-in
from the npm registry, NOW, never at session time) → the boot check (``verify.sh``: the seal) → the launcher's own
proof FROM A SESSION (``bird-engine-turn --check``: the engine answers, no model call) → a tampered byte breaks the
seal (then restored) → captured as ``<base>-e<sha8>`` (sha8 of the engine's files). Prints one JSON line
``ATELIER-ENGINE {…}``; never a token. The machine is destroyed whatever happens.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import secrets
import sys
import tarfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

ENGINE_DIR = ROOT / "deploy/atelier/engine"
LEGAL = {"LICENSE": ROOT / "engine/LICENSE", "NOTICE": ROOT / "engine/NOTICE"}
DEST = "/opt/bird-atelier/engine"


def engine_tar(bundle: Path | None = None) -> bytes:
    """``deploy/atelier/engine`` + the engine's LICENSE / NOTICE (+ ``bundle.tgz``), reproducible."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        items = [(f, str(f.relative_to(ENGINE_DIR))) for f in sorted(ENGINE_DIR.rglob("*"))
                 if f.is_file() and "__pycache__" not in f.parts]  # fmt: skip
        items.append((ENGINE_DIR.parent / "start.sh", "start.sh"))
        items += [(p, name) for name, p in LEGAL.items() if p.is_file()]
        if bundle is not None:
            items.append((bundle, "bundle.tgz"))
        for f, arc in items:
            info = tar.gettarinfo(str(f), arcname=arc)
            info.mtime, info.uid, info.gid, info.uname, info.gname = 0, 0, 0, "", ""
            info.mode = 0o755 if os.access(f, os.X_OK) else 0o644
            tar.addfile(info, f.open("rb"))
    return buf.getvalue()


def engine_hash(bundle: Path | None = None) -> str:
    return hashlib.sha256(engine_tar(bundle)).hexdigest()[:8]


def install(drv, sid: str, out: dict, bundle: Path | None = None) -> None:
    """The image step on machine ``sid`` (root): unpack, install.sh, read its lines and the manifest."""
    from atelier_golden import detached, run, upload

    t = time.monotonic()
    upload(drv, sid, "/opt/bird-atelier/engine.tar", engine_tar(bundle))
    run(drv, sid, f"rm -rf {DEST} && mkdir -p {DEST} && cd {DEST} && tar -xf ../engine.tar && rm ../engine.tar")
    run(drv, sid, f"install -m 755 {DEST}/start.sh /opt/bird-atelier/start.sh")
    detached(drv, sid, f"sh {DEST}/install.sh > /tmp/atelier_engine_steps.txt", "engine", 900, 5)
    lines = [ln.split() for ln in drv.exec(sid, "cat /tmp/atelier_engine_steps.txt", 10)["stdout"].splitlines()]
    steps = {w[0]: w[1] for w in lines if len(w) == 2}
    out["engine_mb"] = int(steps.pop("engine_mb", 0) or 0)
    out["engine_install"] = steps
    out["engine_install_s"] = round(time.monotonic() - t, 1)
    failed = [k for k, v in steps.items() if v != "ok"]
    if failed:
        log = drv.exec(sid, "tail -c 1500 /var/log/bird-engine-install.log", 10)["stdout"]
        raise SystemExit("engine install failed: " + json.dumps({"failed": failed, "log": log[-1500:]}))
    man = json.loads(drv.exec(sid, "cat /opt/bird-engine/manifest.json", 10)["stdout"] or "{}")
    out["engine_manifest"] = {k: man.get(k) for k in ("build", "version", "sha256", "files", "bytes", "features")}


def prove(drv, sid: str, out: dict) -> None:
    """The boot check and the launcher from a real session (its uid, its jail), then a tampered byte refused."""
    from atelier_golden import run

    t = time.monotonic()
    out["engine_verify"] = drv.exec(sid, "/opt/bird-engine/verify.sh", 60)["stdout"].strip()
    body = json.dumps({"session": "engine-proof", "kind": "shell", "code": "bird-engine-turn --check", "timeout": 60})
    run(drv, sid, f"printf %s '{body}' > /tmp/atelier_engine_check.json")
    call = ("curl -sS -m 90 -H \"Authorization: Bearer $RUNNER_TOKEN\" -H 'content-type: application/json' "
            "--data-binary @/tmp/atelier_engine_check.json http://127.0.0.1:8080/v1/exec")  # fmt: skip
    got = json.loads(drv.exec(sid, call, 100)["stdout"] or "{}")
    line = next((ln for ln in str(got.get("stdout") or "").splitlines() if '"bird_check"' in ln), "{}")
    out["engine_check"] = json.loads(line)
    out["engine_check_s"] = round(time.monotonic() - t, 1)
    # a changed byte in the engine's tree: the seal goes, the launcher refuses (69); then the byte goes back
    entry = json.loads(drv.exec(sid, "cat /opt/bird-engine/manifest.json", 10)["stdout"])["entry"]
    run(drv, sid, f"cp -p '{entry}' /tmp/atelier_entry.bak && printf '\\n//x' >> '{entry}'")
    tampered = drv.exec(sid, "/opt/bird-engine/verify.sh; test -f /opt/bird-engine/.verified && echo SEAL || echo NOSEAL", 60)
    refused = json.loads(drv.exec(sid, call, 100)["stdout"] or "{}")
    run(drv, sid, f"cp -p /tmp/atelier_entry.bak '{entry}' && rm /tmp/atelier_entry.bak")
    again = drv.exec(sid, "/opt/bird-engine/verify.sh", 60)["stdout"].strip()
    out["engine_tamper"] = {"seal": "NOSEAL" not in tampered["stdout"] and "SEAL" in tampered["stdout"],
                            "launcher_exit": refused.get("exit_code"), "restored": again}  # fmt: skip
    if out["engine_check"].get("ok") is not True or out["engine_verify"] != "engine-verified":
        raise SystemExit("engine proof failed: " + json.dumps({k: out.get(k) for k in ("engine_verify", "engine_check")}))
    if out["engine_tamper"]["seal"] or out["engine_tamper"]["launcher_exit"] != 69 or again != "engine-verified":
        raise SystemExit("engine seal proof failed: " + json.dumps(out["engine_tamper"]))


def main(argv=None) -> int:
    from atelier_golden import CHECKPOINT, CHECKPOINTS, CLEAN, ENVIRONMENT, PROFILE, client

    from birds.workshop import railway
    from birds.workshop.lifecycle import MachineSpec

    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--layer-on", required=True, help="the golden checkpoint to add the engine to")
    ap.add_argument("--bundle", default="", help="Bird's engine build (engine/build.sh output, a .tgz)")
    ap.add_argument("--environment", default=os.environ.get(railway.ENVIRONMENT_VAR) or ENVIRONMENT)
    ap.add_argument("--memory-gb", type=float, default=railway.DEFAULT_MEMORY_GB)
    ap.add_argument("--keep", action="store_true", help="install and prove, capture nothing")
    a = ap.parse_args(argv)
    import httpx

    bundle = Path(a.bundle) if a.bundle else None
    drv = railway.RailwayDriver(os.environ.get(railway.TOKEN_VAR) or "proxy-injected", a.environment,
                                checkpoint=a.layer_on, memory_gb=a.memory_gb, client=client(httpx))  # fmt: skip
    out: dict = {"base": a.layer_on, "bundle": bool(bundle)}
    t0 = time.monotonic()
    spec = MachineSpec("bird-golden-engine", {**PROFILE, "RUNNER_TOKEN": secrets.token_hex(32)}, idle_min=15, packages=True)
    name = f"{a.layer_on}-e{engine_hash(bundle)}"
    checkpoints = drv._gql(CHECKPOINTS, {"environmentId": a.environment})["sandboxCheckpoints"]
    if any(c["key"] == name for c in checkpoints):
        print("ATELIER-ENGINE already verified", name)
        return 0
    if not any(c["key"] == a.layer_on for c in checkpoints):
        raise SystemExit("Atelier base checkpoint missing")
    print("Atelier checkpoint build", name, flush=True)
    info = drv.create(spec)
    sid = info.id
    try:
        while info.status == "creating":
            time.sleep(0.5)
            info = drv.status(sid)
        if info.status != "running":
            raise SystemExit(f"sandbox {info.status}")
        out["running_s"] = round(time.monotonic() - t0, 1)
        drv.start(sid, spec)
        install(drv, sid, out, bundle)
        prove(drv, sid, out)
        if a.keep:
            out["checkpoint"] = None
            return 0
        drv.exec(sid, CLEAN, 30)

        t = time.monotonic()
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
    finally:
        drv.destroy(sid)
        out["total_s"] = round(time.monotonic() - t0, 1)
        sys.stdout.write("ATELIER-ENGINE " + json.dumps(out, separators=(",", ":")) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
