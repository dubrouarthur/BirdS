"""Office pairing on a disposable BIRD_TEST_PG with 20261213153000 applied."""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest

PG = os.getenv("BIRD_TEST_PG", "")
pytestmark = pytest.mark.skipif(not PG, reason="no BIRD_TEST_PG")
PSQL = ["psql", *shlex.split(PG), "-XqtA", "-v", "ON_ERROR_STOP=1"]
RPC = "public.bird_office_pair(text,text,text)"


def query(sql, *, invalid=False, **params):
    args = [item for k, v in params.items() for item in ("-v", f"{k}={v}")]
    result = subprocess.run([*PSQL, *args], input=sql, capture_output=True, text=True, timeout=12)
    if invalid:
        assert result.returncode and "bad_request" in result.stderr, result.stderr
        return
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


@pytest.fixture
def digest():
    key = uuid4().hex + uuid4().hex
    try:
        yield key
    finally:
        query("delete from bird.office_pairing where digest = :'key';", key=key)


def rpc(op, key, sealed=None, *, app="office_qa"):
    value = "null" if sealed is None else ":'sealed'"
    return json.loads(query(
        "set application_name = :'app'; set lock_timeout = '8s'; set role service_role; "
        f"select public.bird_office_pair(:'op', :'key', {value});",
        app=app, op=op, key=key, sealed=sealed,
    ))


def test_office_access_only_through_service_rpc():
    for role in ("anon", "authenticated", "service_role"):
        assert query("select has_function_privilege(:'role', :'rpc', 'execute');", role=role, rpc=RPC) == (
            "t" if role == "service_role" else "f"
        )
        assert query("select has_table_privilege(:'role', 'bird.office_pairing', "
                     "'select,insert,update,delete,truncate,references,trigger');", role=role) == "f"
    assert query("select relrowsecurity from pg_class where oid = 'bird.office_pairing'::regclass;") == "t"
    assert query("select prosecdef and 'search_path=\"\"' = any(proconfig) from pg_proc "
                 "where oid = :'rpc'::regprocedure;", rpc=RPC) == "t"


def test_pending_creates_nothing_and_duplicate_never_overwrites_or_rearms(digest):
    assert rpc("take", digest) == {"status": "pending"}
    assert query("select count(*) from bird.office_pairing where digest = :'key';", key=digest) == "0"
    sample = "A" * 2048
    assert rpc("approve", digest, sample) == {"status": "approved"}
    assert rpc("approve", digest, "Qg==") == {"status": "used"}
    assert rpc("take", digest) == {"status": "ready", "sealed": sample}
    assert query("select ciphertext is null from bird.office_pairing where digest = :'key';", key=digest) == "t"
    assert rpc("approve", digest, "Qw==") == {"status": "used"}
    assert rpc("take", digest) == {"status": "used"}


def test_bad_calls_cannot_consume_or_create_a_grant(digest):
    for args in (
        "'approve', null, 'QQ=='", "'approve', repeat('A',64), 'QQ=='", "'approve', repeat('f',63), 'QQ=='",
        "'approve', repeat('0',65), 'QQ=='", "'approve', repeat('g',64), 'QQ=='", "'approve', :'key', null",
        "'approve', :'key', ''", "'approve', :'key', '   '", "'approve', :'key', repeat('a',2049)",
    ):
        query(f"set role service_role; select public.bird_office_pair({args});", key=digest, invalid=True)
    assert rpc("approve", digest, "QQ==") == {"status": "approved"}
    for args in ("'take', :'key', ''", "'take', :'key', 'QQ=='", "null, :'key', null", "'other', :'key', null"):
        query(f"set role service_role; select public.bird_office_pair({args});", key=digest, invalid=True)
    assert rpc("take", digest) == {"status": "ready", "sealed": "QQ=="}


def test_expiry_erases_the_grant_but_keeps_a_marker_until_sweep(digest):
    assert rpc("approve", digest, "QQ==") == {"status": "approved"}
    query("update bird.office_pairing set approved_at = now() - interval '3 minutes' where digest = :'key';", key=digest)
    assert rpc("take", digest) == {"status": "used"}
    assert query("select ciphertext is null from bird.office_pairing where digest = :'key';", key=digest) == "t"
    assert rpc("approve", digest, "Qg==") == {"status": "used"}
    query("update bird.office_pairing set approved_at = now() - interval '10 minutes' where digest = :'key';", key=digest)
    new = uuid4().hex + uuid4().hex
    try:
        assert rpc("approve", new, "Qw==") == {"status": "approved"}
        assert rpc("take", digest) == {"status": "pending"}
        assert rpc("take", new) == {"status": "ready", "sealed": "Qw=="}
    finally:
        query("delete from bird.office_pairing where digest = :'key';", key=new)


@pytest.mark.parametrize("op", ["approve", "take"])
def test_competing_instances_only_one_wins(digest, op):
    if op == "take":
        assert rpc("approve", digest, "QQ==") == {"status": "approved"}
    first = "'QQ=='" if op == "approve" else "null"
    app = "office_" + uuid4().hex
    with ThreadPoolExecutor(max_workers=1) as pool, subprocess.Popen(
        [*PSQL, "-v", f"key={digest}"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    ) as writer:
        try:
            writer.stdin.write(
                "begin; set local idle_in_transaction_session_timeout = '10s'; set local role service_role; "
                f"select public.bird_office_pair('{op}', :'key', {first});\n"
            )
            writer.stdin.flush()
            got = json.loads(writer.stdout.readline())
            assert got == ({"status": "approved"} if op == "approve" else {"status": "ready", "sealed": "QQ=="})
            other = pool.submit(rpc, op, digest, "Qg==" if op == "approve" else None, app=app)
            deadline = time.monotonic() + 5
            while query("select exists(select 1 from pg_stat_activity where application_name = :'app' "
                        "and wait_event_type = 'Lock');", app=app) != "t":
                assert not other.done(), f"second instance did not wait: {other.result()}"
                assert time.monotonic() < deadline, "second instance did not reach the lock"
                time.sleep(0.02)
            _, err = writer.communicate("commit;\n", timeout=10)
            assert writer.returncode == 0, err
            assert other.result() == {"status": "used"}
        finally:
            if writer.poll() is None:
                writer.communicate("rollback;\n", timeout=10)
    if op == "approve":
        assert rpc("take", digest) == {"status": "ready", "sealed": "QQ=="}
    assert rpc("take", digest) == {"status": "used"}
