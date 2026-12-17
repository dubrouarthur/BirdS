"""Bird's environment policies, server side (docs/ENVIRONMENTS-POLICY.md).

An environment is a saved policy; « Calcul » is today's shared Bird Runner (no network); « Atelier » is one
isolated machine per account + project, same HTTP contract, its own token, the only level where packages install.
The work loop stays on the web server: this package only says WHERE a call runs and UNDER WHICH policy.

    policy     the named policy of an account: its fields, everything that is refused
    store      where policies and machine rows live (Supabase function ``bird_environments``; memory for tests)
    lifecycle  ensure / sleep / destroy / reap of Atelier machines behind a ``Driver`` (``FakeDriver`` for tests)
    railway    the Railway Sandboxes driver (names confirmed against Railway on 11/12/2026, see its header)
    resolver   (account, project, needs) -> runner address + token + policy, falling back to « Calcul »
    facts      what the Session panel is told

Decision: docs/audit/2026-12-11/env-DECISION.md. Built on ``birds/envs`` (model, route), which it does not change.
"""

from __future__ import annotations

import os

from . import facts, lifecycle, policy, resolver, store

__all__ = ["facts", "lifecycle", "policy", "resolver", "store", "build", "SETTINGS"]

# every variable this package reads (to declare in birds/web/settings.py when that file is free)
SETTINGS = {
    "BIRD_ATELIER": "0 | owner | 1 — who gets the Atelier: nobody, the operator, every SIGNED-IN account (never a "
                    "visitor: resolver.atelier_open); default 0",
    "BIRD_ATELIER_RAILWAY_TOKEN": "project token of the environment that holds the machines and nothing else (secret)",
    "BIRD_ATELIER_RAILWAY_ENVIRONMENT": "id of that environment",
    "BIRD_ATELIER_CHECKPOINT": "name of the golden checkpoint the machines boot from (scripts/atelier_golden.py)",
    "BIRD_ATELIER_REGION": "region of a machine made without a checkpoint; default europe-west4-drams3a",
    "BIRD_ATELIER_CAP": "machines alive per account; default 2",
    "BIRD_ATELIER_FLEET_CAP": "machines alive in all; default 40 (the plan allows 50 per environment)",
    "BIRD_ATELIER_IDLE_MIN": "minutes without activity before a machine is put away; default 30 (1–120)",
    "BIRD_ATELIER_POOL": "machines kept started and unassigned, ready to be taken (warm pool); default 0 (off). A pool "
                         "is filled only by a scheduled reap (scripts/atelier_reap.py, every 5 minutes): set it with one",
    "BIRD_ATELIER_MEMORY_GB": "memory ceiling of a machine; default 4 (1–8: the plan's maximum is 8); billed on use",
    "BIRD_ATELIER_MAX": "1 opts in to on-demand 8 GB / 4 foreground slots for verified Max accounts; default off",
}

# the runner's own settings inside a machine (one tenant): to be tuned with runner v11 (WP-E6).
# Memory (railway.DEFAULT_MEMORY_GB, measured): a 4 GB machine lets programs hold ≈ 3.9 GB. Two runs at a time, each
# process at most 1.5 GB written (RLIMIT_DATA), their /tmp in memory 128 MB each: ≈ 3.3 GB at worst, under the
# machine's limit, so a greedy run meets its own ceiling (MemoryError) before the kernel has to kill anything; if a
# run of many processes still exhausts the machine, the kernel kills the largest process, a run, not the runner
# (≈ 40 MB). The page check's browser has its own ceiling (RUNNER_CHECK_MEM_MB, 1 GB per process).
# The toolbox (deploy/atelier/toolbox, 11/12/2026): a session's own Chromium (bird-shot, Playwright) reserves address
# space by the terabyte and never fills it, like the page check's: no address-space ceiling then (RUNNER_AS_MB, 64
# TiB = none in practice); what a process really writes stays bounded by RUNNER_MEM_MB and the machine. A build, an
# install or a dev server of two hours needs more than the shared runner's 60 CPU seconds per process; the hour's
# computing time per session (RUNNER_SESSION_RUN_S) bounds the whole, as atelier.variables() already said.
RUNNER_ENV = {"RUNNER_STRICT": "1", "RUNNER_NETWORK": "off", "RUNNER_MAX_TIMEOUT_S": "600",
              "RUNNER_SESSION_TTL_S": "86400", "RUNNER_SESSION_MB": "1500", "RUNNER_BG_MAX_S": "7200",
              "RUNNER_MEM_MB": "1536", "RUNNER_CONCURRENCY": "2", "RUNNER_CHECK_MEM_MB": "1024",
              "RUNNER_AS_MB": "67108864", "RUNNER_CPU_S": "1800", "RUNNER_SESSION_RUN_S": "3600",
              "RUNNER_PACKAGE_MB": "600"}  # fmt: skip


def _int(env, name: str, default: int, lo: int, hi: int) -> int:
    try:
        return max(lo, min(hi, int(str(env.get(name) or default).strip())))
    except ValueError:
        return default


def build(settings, *, env=None, driver=None, db=None, resources=None, **kw) -> lifecycle.Manager | None:
    """The Atelier manager of this deployment, or None: switch at 0, no database, no key, or no fleet configured.
    None is not an error: the resolver then serves every turn on « Calcul »."""
    from birds.envs import route

    env = os.environ if env is None else env
    if route.switch("BIRD_ATELIER", env) == "0":
        return None
    secret = getattr(settings, "signing_secret", None)
    db = db if db is not None else store.from_settings(settings)
    if not secret or db is None:
        return None
    enhanced = resources is lifecycle.Resources.MAX and env.get("BIRD_ATELIER_MAX") == "1"
    runner_env = RUNNER_ENV
    if enhanced:
        # Both semaphores must allow the fourth foreground run. Keep the existing per-process,
        # session and file ceilings, isolation and CPU allocation. No extra background allowance.
        runner_env = {**RUNNER_ENV, "RUNNER_CONCURRENCY": "4", "RUNNER_SESSION_CONCURRENCY": "4",
                      "RUNNER_BG_MAX_S": "1800"}
    if driver is None:
        from . import railway

        try:
            driver = railway.RailwayDriver.from_env(env, memory_gb=8) if enhanced else railway.RailwayDriver.from_env(env)
        except (ValueError, lifecycle.DriverError):
            driver = None
    if driver is None:
        return None
    return lifecycle.Manager(db, driver, secret, cap=_int(env, "BIRD_ATELIER_CAP", 2, 1, 10),
                             fleet_cap=_int(env, "BIRD_ATELIER_FLEET_CAP", 40, 1, 100),
                             idle_min=_int(env, "BIRD_ATELIER_IDLE_MIN", 30, 1, 120),
                             pool=_int(env, "BIRD_ATELIER_POOL", 0, 0, 10),
                             runner_env=runner_env, resources=resources if enhanced else None, **kw)  # fmt: skip
