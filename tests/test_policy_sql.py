"""20261218090000_policy_incidents.sql on a disposable BIRD_TEST_PG with auth.users and the Supabase roles (see
test_academy_programs_sql.py). Never a real database."""

from __future__ import annotations

import json
import os
import shlex
import subprocess
from pathlib import Path
from uuid import uuid4

import pytest

PG = os.getenv("BIRD_TEST_PG", "")
pytestmark = pytest.mark.skipif(not PG, reason="no BIRD_TEST_PG")
RPC = "public.bird_incident"
ROOT = Path(__file__).resolve().parents[1]
MIGRATION = ROOT / "deploy" / "supabase" / "migrations" / "20261218090000_policy_incidents.sql"
SMOKE = ROOT / "deploy" / "supabase" / "smoke" / "20261218090000_policy_incidents_smoke.sql"


def query(statement, **variables):
    args = ["psql", *shlex.split(PG), "-XqtA", "-v", "ON_ERROR_STOP=1"]
    for key, value in variables.items():
        args.extend(["-v", key + "=" + str(value)])
    response = subprocess.run(args, input=statement, capture_output=True, text=True, timeout=20)
    assert response.returncode == 0, response.stderr
    return response.stdout.strip()


def fails(statement, **variables) -> str:
    args = ["psql", *shlex.split(PG), "-XqtA", "-v", "ON_ERROR_STOP=1"]
    for key, value in variables.items():
        args.extend(["-v", key + "=" + str(value)])
    response = subprocess.run(args, input=statement, capture_output=True, text=True, timeout=20)
    assert response.returncode != 0
    return response.stderr


def rpc(op, **args):
    return json.loads(query(f"set role service_role; select {RPC}(:'op', :'args'::jsonb);", op=op,
                            args=json.dumps(args)))  # fmt: skip


@pytest.fixture(scope="module", autouse=True)
def applied():
    query(MIGRATION.read_text(encoding="utf-8"))  # idempotent: applying again changes nothing
    query("delete from bird.policy_incidents")
    yield
    query("delete from bird.policy_incidents")


def add(category="attack", **extra):
    row = {"id": str(uuid4()), "category": category, "surface": "chat", "mode": "server", "detector": "model", **extra}
    return rpc("add", **row)


def test_grants_rls_and_the_smoke_file():
    for role in ("anon", "authenticated"):
        assert query(f"select has_function_privilege('{role}', '{RPC}(text,jsonb)', 'execute')") == "f"
        assert query(f"select has_table_privilege('{role}', 'bird.policy_incidents', 'select,insert')") == "f"
    assert query(f"select has_function_privilege('service_role', '{RPC}(text,jsonb)', 'execute')") == "t"
    assert query("select relrowsecurity from pg_class where oid = 'bird.policy_incidents'::regclass") == "t"
    assert query("select count(*) from pg_policies where tablename = 'policy_incidents'") == "0"
    assert query(SMOKE.read_text(encoding="utf-8")).splitlines()[-1] == "t"


def test_bad_op_and_bad_rows_are_refused():
    assert "bad op" in fails(f"set role service_role; select {RPC}('drop', '{{}}');")
    assert "bad incident" in fails(f"set role service_role; select {RPC}('add', '{{\"category\": \"spam\"}}');")
    bad = json.dumps({"id": str(uuid4()), "category": "attack", "severity": "grave", "surface": "chat",
                      "mode": "server", "detector": "model"})  # fmt: skip
    assert "bad incident" in fails(f"set role service_role; select {RPC}('add', :'a'::jsonb);", a=bad)
    surface = json.dumps({"id": str(uuid4()), "category": "attack", "surface": "mail", "mode": "server",
                          "detector": "model"})  # fmt: skip
    assert "check" in fails(f"set role service_role; select {RPC}('add', :'a'::jsonb);", a=surface)


def test_receipt_dedupe_within_the_hour_and_never_an_excerpt_for_an_attack():
    subject = uuid4().hex
    first = add(subject=subject, key_id="k1", excerpt="c2VhbGVk")
    assert first["ok"] is True and first["new"] is True and first["hits"] == 1
    again = add(subject=subject)
    assert (again["id"], again["hits"], again["new"]) == (first["id"], 2, False)
    other = add("severe_weapons", subject=subject, key_id="k1", excerpt="c2VhbGVk")
    assert other["id"] != first["id"]  # another category: another row
    assert query("select excerpt is null and key_id is null from bird.policy_incidents where id = :'i'",
                 i=first["id"]) == "t"  # fmt: skip
    listed = rpc("list", lim=50)
    assert "c2VhbGVk" not in json.dumps(listed) and listed["open_grave"] >= 1
    row = next(r for r in listed["rows"] if r["id"] == other["id"])
    assert row["has_excerpt"] is True and row["severity"] == "grave" and "excerpt" not in row
    assert rpc("excerpt", id=other["id"])["excerpt"] == "c2VhbGVk"
    assert rpc("review", id=other["id"], status="actioned") == {"ok": True}
    assert rpc("count")["open_grave"] == listed["open_grave"] - 1


def test_retention_horizons():
    old, mid, fresh = add(), add("severe_weapons", key_id="k1", excerpt="eA==", visitor="ab" * 8), add(visitor="cd" * 8)
    query("update bird.policy_incidents set created_at = now() - interval '91 days' where id = :'i'", i=old["id"])
    query("update bird.policy_incidents set created_at = now() - interval '31 days' where id = :'i'", i=mid["id"])
    got = rpc("purge")
    assert got["deleted"] >= 1 and got["excerpts"] >= 1 and got["visitors"] >= 1
    assert query("select count(*) from bird.policy_incidents where id = :'i'", i=old["id"]) == "0"
    assert query("select excerpt is null and visitor is null from bird.policy_incidents where id = :'i'",
                 i=mid["id"]) == "t"  # fmt: skip
    assert query("select visitor from bird.policy_incidents where id = :'i'", i=fresh["id"]) == "cd" * 8


def test_account_deletion_keeps_the_record_anonymised():
    uid = str(uuid4())
    query("insert into auth.users (id) values (:'u')", u=uid)
    got = add(user_id=uid)
    query("delete from auth.users where id = :'u'", u=uid)
    assert query("select user_id is null from bird.policy_incidents where id = :'i'", i=got["id"]) == "t"
