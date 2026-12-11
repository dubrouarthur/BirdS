"""Measure the Atelier's warm pool on Railway, through Bird's own ``Manager`` (docs/ATELIER.md « Réserve chaude »).

    .venv/bin/python scripts/atelier_pool_live.py --checkpoint bird-runner-v10-35126aab-browser [--check-page]

(in a session whose proxy injects the project token: nothing to give, the placeholder « proxy-injected » is used).

1. WITHOUT pool: ``ensure`` for a new account + project -> a machine created from the checkpoint, runner started and
   checked: time until « ready »;
2. WITH a pool of 1: ``refill`` (time until the pool machine is ready), then ``ensure`` for another account: the pool
   machine is taken (one heartbeat + one ``/healthz``): time until « ready »; ``keepalive`` rate limit checked;
3. ``--check-page``: on the taken machine, a real ``/v1/check-page`` (Chromium) with MemAvailable sampled meanwhile;
4. EVERYTHING is destroyed (both accounts' machines, the pool), and the environment is listed to prove it.

The store is ``MemoryStore`` (the server's SQL function is not needed to time a machine). ``/healthz`` is read from
INSIDE the machine on its own public domain (``sandboxExec`` + curl), as tests/test_workshop_railway_live.py does.
Prints one JSON line; never a token, never an address.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from birds.workshop import RUNNER_ENV, lifecycle, policy, railway, store  # noqa: E402

sys.path.insert(0, str(ROOT / "scripts"))
from atelier_golden import CHECK, ENVIRONMENT, check_body, client, upload  # noqa: E402

LIST = "query($e: String!) { sandboxes(environmentId: $e) { edges { node { id status } } } }"


def rig(checkpoint: str, environment: str):
    import httpx

    drv = railway.RailwayDriver(os.environ.get(railway.TOKEN_VAR) or "proxy-injected", environment,
                                checkpoint=checkpoint, client=client(httpx))  # fmt: skip
    by_url: dict[str, str] = {}
    status = drv.status

    def remember(machine_id):
        info = status(machine_id)
        if info.url:
            by_url[info.url] = machine_id
        return info

    drv.status = remember
    create = drv.create

    def created(spec):
        info = create(spec)
        if info.url:
            by_url[info.url] = info.id
        return info

    drv.create = created

    def health(url, token):
        mid = by_url.get(url)
        if not mid:
            return None
        try:
            got = drv.exec(mid, f"curl -fsS -m 5 -H 'Authorization: Bearer {token}' {url}/healthz", 15)
        except lifecycle.DriverError:
            return None
        try:
            return json.loads(got["stdout"]) if got["exit_code"] == 0 else None
        except ValueError:
            return None

    return drv, by_url, health


def auth(drv, mid: str, url: str, token: str) -> str:
    """HTTP status of a tiny /v1/exec on the machine's public domain with ``token`` (200: opened; 401: refused)."""
    body = '{"session":"pool-auth","kind":"shell","code":"echo ok","timeout":10}'
    cmd = (f"curl -s -o /dev/null -w '%{{http_code}}' -m 20 -X POST -H 'Authorization: Bearer {token}' "
           f"-H 'content-type: application/json' --data '{body}' {url}/v1/exec")
    return drv.exec(mid, cmd, 30)["stdout"].strip()


def live(drv) -> list[str]:
    edges = drv._gql(LIST, {"e": drv.environment_id})["sandboxes"]["edges"]
    return [e["node"]["id"] for e in edges if e["node"]["status"] not in ("DESTROYED", "DESTROYING")]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--environment", default=os.environ.get(railway.ENVIRONMENT_VAR) or ENVIRONMENT)
    ap.add_argument("--checkpoint", required=True)
    ap.add_argument("--check-page", action="store_true")
    a = ap.parse_args(argv)
    drv, by_url, health = rig(a.checkpoint, a.environment)
    db = store.MemoryStore()
    secret = os.urandom(32)
    pol = policy.BUILTIN["atelier"]
    mk = dict(health=health, idle_min=10, wait_s=90, poll_s=0.5, runner_env=RUNNER_ENV)
    cold_m = lifecycle.Manager(db, drv, secret, pool=0, **mk)
    pool_m = lifecycle.Manager(db, drv, secret, pool=1, **mk)
    out: dict = {"checkpoint": a.checkpoint, "memory_gb": drv.memory_gb, "before": len(live(drv))}
    alice, bob = f"user:{store.new_account()}", f"user:{store.new_account()}"
    try:
        t = time.monotonic()
        got = cold_m.ensure(alice, "proj", pol)
        out["cold"] = {"ready": got.ready, "s": round(time.monotonic() - t, 1), "pooled": got.pooled}
        t = time.monotonic()
        filled = pool_m.refill(wait_s=90)
        out["refill"] = {**filled, "s": round(time.monotonic() - t, 1)}
        t = time.monotonic()
        got = pool_m.ensure(bob, "proj", pol)
        out["pooled"] = {"ready": got.ready, "s": round(time.monotonic() - t, 2), "pooled": got.pooled}
        if got.ready:  # the pool token opens THIS machine for this account; any other token is refused
            out["pooled"]["auth"] = {"own": auth(drv, by_url[got.url], got.url, got.token),
                                     "other": auth(drv, by_url[got.url], got.url, "0" * 64)}  # fmt: skip
        beats = []
        real_keepalive = drv.keepalive
        drv.keepalive = lambda mid: beats.append(mid) or real_keepalive(mid)
        kept = [pool_m.keepalive(bob, "proj") for _ in range(3)]  # just after the claim's own heartbeat
        pool_m._beats.clear()  # as if keepalive_s had passed: the row's kept_at still holds it back
        kept.append(pool_m.keepalive(bob, "proj"))
        out["keepalive"] = {"answers": kept, "provider_calls_for_4_asks": len(beats)}
        if a.check_page and got.ready:
            mid = by_url[got.url]
            upload(drv, mid, "/tmp/atelier_check.json", check_body("pool-check"))
            lines = drv.exec(mid, CHECK, 60)["stdout"].strip().splitlines()
            try:
                res = json.loads(lines[0]) if lines else {}
            except ValueError:
                res = {"raw": lines[0][:200]}
            mem = lines[-1].split() if lines else []
            out["check"] = {k: res.get(k) for k in ("ok", "rendered", "errors", "duration_ms", "error", "raw") if k in res}
            out["check_mem"] = dict(zip(mem[0::2], mem[1::2], strict=False))
            got2 = drv.exec(mid, "awk '/MemTotal|MemAvailable/{print $1,$2}' /proc/meminfo; "
                                 "cat /sys/fs/cgroup/memory.max 2>/dev/null; cat /sys/fs/cgroup/memory.peak 2>/dev/null", 15)  # fmt: skip
            out["mem_after"] = " ".join(got2["stdout"].split())
    finally:
        out["destroyed"] = [cold_m.destroy(alice, "proj"), pool_m.destroy(bob, "proj")]
        pool_m.pool = 0
        out["pool_emptied"] = pool_m.refill(wait_s=1)["dropped"]
        for mid in by_url.values():  # anything this run made and lost track of
            cold_m._destroy_quietly(mid)
        time.sleep(3)
        out["after"] = len(live(drv))
    sys.stdout.write("ATELIER-POOL " + json.dumps(out, separators=(",", ":"), ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
