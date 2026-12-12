"""Contract of 0027 on a throwaway PostgreSQL with the migration applied (BIRD_TEST_PG, see test_workshop.py)."""

from __future__ import annotations

import json
import os
import shlex
import subprocess
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest

PG = os.getenv("BIRD_TEST_PG", "")
pytestmark = pytest.mark.skipif(not PG, reason="no BIRD_TEST_PG")
RPC = "public.bird_academy_progress"
SAMPLE = {"v": 1, "seen": {}, "done": ["bases.la-machine"], "receipts": {}, "exam": ""}


def sql(statement: str, *, service: bool = False) -> str:
    if service:
        statement = "set role service_role; " + statement
    result = subprocess.run(
        ["psql", *shlex.split(PG), "-XqtA", "-v", "ON_ERROR_STOP=1", "-c", statement],
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


def test_academy_sql_access_conflict_erase_and_cascade():
    for role in ("anon", "authenticated"):
        assert sql(f"select has_function_privilege('{role}', '{RPC}(uuid,text,bigint,bigint,jsonb)', 'execute')") == "f"
        assert (
            sql(f"select has_table_privilege('{role}', 'bird.academy_progress', 'select,insert,update,delete')") == "f"
        )
    assert sql("select relrowsecurity from pg_class where oid = 'bird.academy_progress'::regclass") == "t"

    uid, other = uuid4(), uuid4()
    owners = f"('{uid}','{other}')"

    def call(op="get", rev=0, epoch=0, owner=uid):
        data = f"'{json.dumps(SAMPLE)}'::jsonb" if op == "put" else "null"
        return json.loads(sql(f"select {RPC}('{owner}','{op}',{rev},{epoch},{data})", service=True))

    def count():
        return sql(f"select count(*) from bird.academy_progress where user_id in {owners}")

    sql(f"insert into auth.users(id) values ('{uid}'), ('{other}')")
    try:
        assert call() == dict(rev=0, epoch=0, progress=None, conflict=False)
        assert count() == "0"
        with ThreadPoolExecutor(max_workers=2) as pool:
            writes = list(pool.map(call, ("put", "put")))
        assert sorted(row["conflict"] for row in writes) == [False, True]
        assert all(row["rev"] == 1 and row["progress"] == SAMPLE for row in writes)
        assert call("delete") == dict(rev=1, epoch=0, progress=SAMPLE, conflict=True)
        assert call("delete", 1) == dict(rev=2, epoch=1, progress=None, conflict=False)
        assert call("put", 2, 0) == dict(rev=2, epoch=1, progress=None, conflict=True)
        assert call("put", 2, 1) == dict(rev=3, epoch=1, progress=SAMPLE, conflict=False)
        assert call(owner=other)["progress"] is None
        assert call("delete", owner=other) == dict(rev=1, epoch=1, progress=None, conflict=False)
        assert call("put", owner=other)["conflict"]
        assert call()["progress"] == SAMPLE
        assert count() == "2"
    finally:
        sql(f"delete from auth.users where id in {owners}")
    assert count() == "0"
