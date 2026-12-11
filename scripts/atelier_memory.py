"""Measure what memory a Railway Sandbox really gets for a requested size (docs/ATELIER.md « Mémoire »).

For each requested ``memoryGB`` (and ``cpu``), create a bare machine (no checkpoint: the size does not depend on the
image), read ``MemTotal`` / ``MemAvailable`` / ``nproc`` and the cgroup limit inside it, try to allocate a given
number of MiB, then destroy it. A request above the plan's maximum is refused by Railway: its error is printed
(shortened, nothing of the request).

    .venv/bin/python scripts/atelier_memory.py --sizes 0.5,1,2,4 [--alloc 600,900,1400]

(in a session whose proxy injects the project token, nothing to give: the placeholder « proxy-injected » is used).
Prints one JSON line per size; never a token.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from birds.workshop import railway  # noqa: E402
from birds.workshop.lifecycle import DriverError, MachineSpec  # noqa: E402

sys.path.insert(0, str(ROOT / "scripts"))
from atelier_golden import ENVIRONMENT, client  # noqa: E402

READ = ("awk '/MemTotal|MemAvailable/{print $1,$2}' /proc/meminfo; echo nproc $(nproc); "
        "echo cg $(cat /sys/fs/cgroup/memory.max 2>/dev/null || echo none)")  # fmt: skip
# one block of n MiB: the kernel's heuristic overcommit refuses a single block larger than what it sees now (the
# machine starts with about half its size and grows to it: memory is added as it is used)
ALLOC = "python3 -c \"b=bytearray({n}*1024*1024); b[::4096]=b'x'*len(b[::4096]); print('ok')\" 2>&1 | tail -1"
# blocks of 50 MiB written page by page until the machine's limit, detached (a command held ~100 s returns nothing):
# the memory a program can really use, then MemTotal after it and the kernel's verdict
GROW = ("import time\nk=[]\nwhile len(k) < {cap}:\n  b=bytearray(50<<20); b[::4096]=b'x'*len(b[::4096]); k.append(b)\n"
        "  open('/tmp/g','w').write(str(len(k)*50))\n")
GROW_READ = ("echo rc $(cat /tmp/g.rc) held_mb $(cat /tmp/g); awk '/MemTotal/{print \"memtotal_kb\",$2}' /proc/meminfo; "
             "dmesg | grep -ci 'killed process'")  # fmt: skip


def probe(drv, mem: float, cpu: float, allocs: list[int]) -> dict:
    drv.memory_gb, drv.cpu = mem, cpu
    out: dict = {"asked_gb": mem, "asked_cpu": cpu}
    t0 = time.monotonic()
    try:
        info = drv.create(MachineSpec("bird-memory-probe", {}, idle_min=5))
    except DriverError as e:
        return out | {"refused": e.code, "detail": e.detail}
    sid = info.id
    try:
        while info.status == "creating":
            time.sleep(0.5)
            info = drv.status(sid)
        out["running_s"] = round(time.monotonic() - t0, 1)
        if info.status != "running":
            return out | {"status": info.status}
        got = drv.exec(sid, READ, 20)["stdout"]
        for line in got.splitlines():
            k, _, v = line.partition(" ")
            out[k.rstrip(":")] = v.strip()
        for k in ("MemTotal", "MemAvailable"):
            if out.get(k, "").isdigit():
                out[k + "_mb"] = round(int(out.pop(k)) / 1024)
        # python3 of the image (mise) lives under /root; any python3 on PATH works for a byte array
        out["alloc"] = {n: drv.exec(sid, ALLOC.format(n=n), 30)["stdout"].strip()[-40:] for n in allocs}
        code = base64.b64encode(GROW.format(cap=int(mem * 1000 / 50) + 10).encode()).decode()
        drv.exec(sid, f"echo {code} | base64 -d > /tmp/g.py; (setsid python3 /tmp/g.py >/dev/null 2>&1; echo $? > /tmp/g.rc)"
                      " >/dev/null 2>&1 </dev/null &", 20)  # fmt: skip
        for _ in range(40):
            time.sleep(2)
            if drv.exec(sid, "cat /tmp/g.rc 2>/dev/null", 10)["stdout"].strip():
                break
        out["grow"] = " ".join(drv.exec(sid, GROW_READ, 10)["stdout"].split())
    finally:
        drv.destroy(sid)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--environment", default=os.environ.get(railway.ENVIRONMENT_VAR) or ENVIRONMENT)
    ap.add_argument("--sizes", default="1,2,4")
    ap.add_argument("--cpu", type=float, default=2)
    ap.add_argument("--alloc", default="600,900,1400")
    a = ap.parse_args(argv)
    import httpx

    drv = railway.RailwayDriver(os.environ.get(railway.TOKEN_VAR) or "proxy-injected", a.environment,
                                client=client(httpx))  # fmt: skip
    allocs = [int(x) for x in a.alloc.split(",") if x.strip()]
    for size in a.sizes.split(","):
        res = probe(drv, float(size), a.cpu, allocs)
        sys.stdout.write("ATELIER-MEMORY " + json.dumps(res, separators=(",", ":")) + "\n")
        sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
