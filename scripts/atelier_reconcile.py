"""Reconcile expired Atelier registrations, never the VMs. Operator-only, no background scheduler.

Run from the checkout with `python -m scripts.atelier_reconcile --limit 10`. This default simulation
reads PostgreSQL and makes read-only Railway status queries. Review the counts and confirm that this
database and the Railway sandbox environment belong together before repeating with `--apply`. A token
for a different environment can make valid IDs look absent. Do not use during environment changes.

Use a protected maintenance host with psql and the deployment's BIRD_ATELIER_RAILWAY_TOKEN (project
token), BIRD_ATELIER_RAILWAY_ENVIRONMENT and BIRD_ATELIER_IDLE_MIN. Supply PGHOST, PGDATABASE, PGUSER,
optionally PGPORT and PGPASSFILE through the environment. TCP uses verify-full, optionally PGSSLROOTCERT.
The maintenance role needs SELECT on bird.environment_machines with row visibility, and for --apply
UPDATE on state, machine_id, url, updated_at. The regular Supabase service role has no direct table
access. Do not widen its privileges. No secrets, connection strings or identifiers on the command line.

Only the oldest ready records beyond both the idle setting and two minutes' grace are considered.
Preparing machines and the unassigned pool are outside scope. A live or failed machine is left alone.
For writes every absent machine is checked twice. Provider uncertainty aborts the batch before writes.
The single conditional update skips a touched or replaced registration. Batches do not paginate past
persistent live records. Increase --limit up to 25 if necessary. After an interrupted database command
repeat the simulation to verify the result. No task, project, policy, file or quota is modified.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess

from birds.workshop import lifecycle, railway

# Opaque per-version compare-and-set. Include the nonce, machine id, activity timestamps and xmin
# (even a heartbeat writing the same values creates a new version). No row lock during provider I/O.
_VERSION = """encode(sha256(convert_to(jsonb_build_array(
    m.owner, m.ws, m.nonce, m.machine_id, m.updated_at, m.last_used_at, m.kept_at, m.xmin::text
)::text, 'UTF8')), 'hex')"""
_PG_KEYS = ("PGHOST", "PGPORT", "PGDATABASE", "PGUSER", "PGPASSFILE", "PGPASSWORD", "PGSSLROOTCERT", "PATH")


def _psql(sql: str):
    env = {k: os.environ[k] for k in _PG_KEYS if os.environ.get(k)}
    if not all(env.get(k) for k in ("PGHOST", "PGDATABASE", "PGUSER")):
        raise ValueError("missing database configuration")
    if "," in env["PGHOST"] or not re.fullmatch(r"[a-zA-Z0-9_.-]+", env["PGDATABASE"]):
        raise ValueError("one database and one host required")
    if not env["PGHOST"].startswith("/"):  # Unix sockets do not use TLS, TCP always does.
        env["PGSSLMODE"] = "verify-full"
    env.update(PGCONNECT_TIMEOUT="5", PGCLIENTENCODING="UTF8")
    result = subprocess.run(
        ["psql", "-X", "-w", "-qAt", "-v", "ON_ERROR_STOP=1"], input=sql, text=True, env=env,
        timeout=20, capture_output=True,
    )
    if result.returncode:
        raise RuntimeError("database unavailable")
    return json.loads(result.stdout)


def reconcile(driver, idle_min: int, *, limit: int = 10, apply: bool = False, query=_psql) -> dict:
    if (type(idle_min) is not int or not 1 <= idle_min <= 120 or type(limit) is not int
            or not 1 <= limit <= 25 or type(apply) is not bool):
        raise ValueError("invalid bounds")
    eligible = f"""m.state = 'ready' AND m.machine_id IS NOT NULL
        AND greatest(m.last_used_at, m.kept_at, m.updated_at) < now() - interval '{idle_min + 2} minutes'"""
    setup = "SET LOCAL TIME ZONE 'UTC'; SET LOCAL statement_timeout = '8s'; SET LOCAL lock_timeout = '2s';"
    candidates = query(f"""
        BEGIN READ ONLY; {setup}
        SELECT coalesce(json_agg(candidate), '[]'::json) FROM (
            SELECT m.machine_id, {_VERSION} AS revision FROM bird.environment_machines m
            WHERE {eligible} ORDER BY m.last_used_at, m.ws LIMIT {limit}
        ) candidate;
        COMMIT;
    """)
    if not isinstance(candidates, list) or len(candidates) > limit:
        raise ValueError("unexpected rows")
    report = dict(simulation=not apply, candidates=len(candidates), retained=0, absent=0, stored=0, changed=0)
    revisions = []
    for row in candidates:
        mid, revision = row["machine_id"], row["revision"]
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,120}", mid) or not re.fullmatch(r"[a-f0-9]{64}", revision):
            raise ValueError("invalid candidate")
        for _ in range(2 if apply else 1):
            info = driver.status(mid)
            if info.id != mid or info.status not in (lifecycle.GONE, lifecycle.RUNNING, lifecycle.CREATING, lifecycle.FAILED):
                raise lifecycle.DriverError("bad_answer")
            if info.status != lifecycle.GONE:
                report["retained"] += 1
                break
        else:
            revisions.append(f"'{revision}'")  # strictly hex, no database or provider strings in SQL
    report["absent"] = len(revisions)
    if apply and revisions:
        count = query(f"""
            BEGIN; {setup}
            WITH changed AS (
                UPDATE bird.environment_machines m
                   SET state = 'stored', machine_id = NULL, url = NULL, updated_at = now()
                 WHERE {eligible} AND {_VERSION} IN ({','.join(revisions)})
                RETURNING 1
            ) SELECT count(*) FROM changed;
            COMMIT;
        """)
        if type(count) is not int or not 0 <= count <= len(revisions):
            raise ValueError("unexpected row count")
        report.update(stored=count, changed=len(revisions) - count)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
                                     allow_abbrev=False)
    parser.add_argument("--apply", action="store_true", help="Update only verified absent, unchanged registrations.")
    parser.add_argument("--limit", type=int, default=10, help="Maximum registrations per batch (1–25).")
    args = parser.parse_args(argv)
    try:
        driver = railway.RailwayDriver(os.environ[railway.TOKEN_VAR], os.environ[railway.ENVIRONMENT_VAR], timeout=6)
        report = reconcile(driver, int(os.environ["BIRD_ATELIER_IDLE_MIN"]), limit=args.limit, apply=args.apply)
    except lifecycle.DriverError:
        print('{"error":"provider_unconfirmed"}')
        return 2
    except (OSError, KeyError, TypeError, ValueError, RuntimeError, subprocess.SubprocessError):
        print('{"error":"check_configuration_and_database"}')
        return 2
    print(json.dumps(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
