"""0028 + 0029 on a disposable BIRD_TEST_PG with auth.users and Supabase roles (see test_workshop.py)."""

from __future__ import annotations

import json
import os
import shlex
import subprocess
from uuid import uuid4

import pytest

PG = os.getenv("BIRD_TEST_PG", "")
pytestmark = pytest.mark.skipif(not PG, reason="no BIRD_TEST_PG")
RPC = "public.bird_academy_programs"
LOGO = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGNgYGD4DwABBAEAHnOcQAAAAABJRU5ErkJggg=="


def query(statement, **variables):
    args = ["psql", *shlex.split(PG), "-XqtA", "-v", "ON_ERROR_STOP=1"]
    for key, value in variables.items():
        args.extend(["-v", key + "=" + str(value)])
    response = subprocess.run(args, input=statement, capture_output=True, text=True, timeout=10)
    assert response.returncode == 0, response.stderr
    return response.stdout.strip()


def rpc(op, uid=None, **args):
    return json.loads(
        query(
            f"set role service_role; select {RPC}(:'op', nullif(:'uid','')::uuid, :'args'::jsonb);",
            op=op,
            uid=uid or "",
            args=json.dumps(args),
        )
    )


def test_program_access_and_immutable_description():
    for role in ("anon", "authenticated"):
        assert query(f"select has_function_privilege('{role}', '{RPC}(text,uuid,jsonb)', 'execute')") == "f"
        for table in ("bird.academy_programs", "bird.academy_enrollments"):
            assert query(f"select relrowsecurity from pg_class where oid = '{table}'::regclass") == "t"
            assert query(f"select has_table_privilege('{role}', '{table}', 'select,insert,update,delete')") == "f"
    assert query("select has_table_privilege('service_role', 'bird.academy_programs', 'delete')") == "f"
    for field in ("partner", "title", "logo", "courses"):
        assert query(f"select has_column_privilege('service_role','bird.academy_programs','{field}','update')") == "f"


def test_program_create_rotate_enroll_counts_issue_pause_revoke_leave_and_account_cascade():
    one, two = str(uuid4()), str(uuid4())
    old, new, second = (uuid4().hex * 2 for _ in range(3))
    fixture = dict(partner="Fictive Lab", title="Essai", logo=LOGO, courses=["usage", "decouvrir"])
    pids = []
    query("insert into auth.users(id) values (:'one'),(:'two')", one=one, two=two)
    try:
        p = rpc("create", hash=old, **fixture)["program"]
        pid = p["id"]
        pids.append(pid)
        assert p["active"] and p["has_code"] and not p["enrolled"]
        assert p["courses"] == fixture["courses"] and "code_hash" not in p
        assert rpc("mine", one) == {"program": None}
        assert rpc("issue", one, id=pid) == {"error": "not_enrolled"}
        public = rpc("join", one, hash=old)
        assert public == {"program": {**fixture, "id": pid, "active": True, "self_service": False}}
        assert rpc("join", one, hash=old) == public == rpc("mine", one) == rpc("issue", one, id=pid)
        other = rpc("create", hash=second, **fixture)["program"]["id"]
        pids.append(other)
        assert rpc("join", one, hash=second) == {"error": "already_enrolled"}
        assert rpc("leave", one, id=other) == {"error": "not_enrolled"}
        assert rpc("rotate", id=pid, hash=new)["program"]["enrolled"] == 1
        assert rpc("join", two, hash=old) == {"error": "invalid_code"}
        assert not rpc("pause", id=pid)["program"]["active"]
        assert rpc("join", two, hash=new) == {"error": "invalid_code"}
        assert rpc("issue", one, id=pid) == {"error": "program_inactive"}
        assert rpc("verify", id=pid)["program"]["courses"] == fixture["courses"]
        assert rpc("resume", id=pid)["program"]["active"]
        assert rpc("join", two, hash=new) == public
        listing = rpc("list", offset=0)
        assert listing["total"] >= 2
        assert not any(token in str(listing) for token in [one, two, old, new, second, "code_hash"])
        assert next(row for row in listing["programs"] if row["id"] == pid)["enrolled"] == 2
        assert not rpc("revoke", id=pid)["program"]["has_code"]
        assert rpc("issue", one, id=pid) == public
        assert rpc("leave", one, id=pid) == {"program": None}
        assert rpc("join", one, hash=new) == {"error": "invalid_code"}
        assert rpc("issue", one, id=pid) == {"error": "not_enrolled"}
        query("delete from auth.users where id=:'two'", two=two)
        assert rpc("pause", id=pid)["program"]["enrolled"] == 0
    finally:
        query("delete from auth.users where id in (:'one',:'two')", one=one, two=two)
        for pid in pids:
            query("delete from bird.academy_programs where id=:'pid'", pid=pid)
